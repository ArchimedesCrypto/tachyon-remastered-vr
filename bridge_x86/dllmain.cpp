#include "frame_capture.h"
#include "state_probe.h"
#include "dinput_inject.h"

#include <atomic>
#include <cstring>
#include <filesystem>
#include <mutex>
#include <thread>

// Keep the stdcall ABI and also provide plain GetProcAddress names on x86.
#pragma comment(linker, "/export:TtfVrBridgeStart=_TtfVrBridgeStart@4")
#pragma comment(linker, "/export:TtfVrBridgeStop=_TtfVrBridgeStop@0")
#pragma comment(linker, "/export:TtfVrBridgeGetCaptureMethod=_TtfVrBridgeGetCaptureMethod@0")
#pragma comment(linker, "/export:TtfVrBridgePushTelemetry=_TtfVrBridgePushTelemetry@28")
#pragma comment(linker, "/export:TtfVrBridgePushRemasteredTelemetry=_TtfVrBridgePushTelemetry@28")

namespace {
using namespace ttf::vr;
using namespace ttf::vr::bridge;

BOOL WINAPI onSwap(HDC dc);
HMODULE gSelfModule{};

// Only replace a GDI import that still points at the system function. This
// also handles images without an original thunk table and leaves other hooks alone.
struct SwapPatch {
    HMODULE module{};
    DWORD* slot{};

    static bool replace(DWORD* address, DWORD expected, DWORD desired) {
        DWORD protection{};
        if (!VirtualProtect(address, sizeof(*address), PAGE_READWRITE, &protection)) return false;
        const auto old = InterlockedCompareExchange(reinterpret_cast<LONG*>(address),
            static_cast<LONG>(desired), static_cast<LONG>(expected));
        DWORD unused{};
        VirtualProtect(address, sizeof(*address), protection, &unused);
        return static_cast<DWORD>(old) == expected;
    }

    bool install(const wchar_t* moduleName) {
        if (slot) return true;
        if (!GetModuleHandleExW(0, moduleName, &module)) return false;
        auto base = reinterpret_cast<BYTE*>(module);
        auto dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(base);
        if (dos->e_magic != IMAGE_DOS_SIGNATURE || dos->e_lfanew <= 0) {
            remove();
            return false;
        }
        auto nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(base + dos->e_lfanew);
        if (nt->Signature != IMAGE_NT_SIGNATURE ||
            nt->OptionalHeader.NumberOfRvaAndSizes <= IMAGE_DIRECTORY_ENTRY_IMPORT) {
            remove();
            return false;
        }
        const auto& dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
        const auto size = nt->OptionalHeader.SizeOfImage;
        if (dir.VirtualAddress && dir.VirtualAddress < size && dir.Size <= size - dir.VirtualAddress) {
            auto imports = reinterpret_cast<const IMAGE_IMPORT_DESCRIPTOR*>(base + dir.VirtualAddress);
            for (DWORD i = 0; i < dir.Size / sizeof(*imports) && imports[i].Name; ++i) {
                const auto& entry = imports[i];
                if (entry.FirstThunk % alignof(DWORD) || entry.Name > size - sizeof("gdi32.dll") ||
                    _strnicmp(reinterpret_cast<const char*>(base + entry.Name),
                              "gdi32.dll", sizeof("gdi32.dll")) != 0) continue;
                for (DWORD off = entry.FirstThunk; off && off <= size - sizeof(DWORD); off += sizeof(DWORD)) {
                    auto address = reinterpret_cast<DWORD*>(base + off);
                    if (!*address) break;
                    const auto original = reinterpret_cast<DWORD>(&SwapBuffers);
                    if (*address == original && replace(address, original, reinterpret_cast<DWORD>(&onSwap))) {
                        slot = address;
                        return true;
                    }
                }
            }
        }
        remove();
        return false;
    }

    void remove() {
        if (slot) replace(slot, reinterpret_cast<DWORD>(&onSwap), reinterpret_cast<DWORD>(&SwapBuffers));
        slot = nullptr;
        if (module) FreeLibrary(module);
        module = nullptr;
    }
};

struct Mapping {
    HANDLE file{};
    SharedMemoryBlock* block{};

    bool open() {
        file = CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0,
                                  sizeof(SharedMemoryBlock), kShmName);
        if (!file) return false;
        const bool created = GetLastError() != ERROR_ALREADY_EXISTS;
        block = static_cast<SharedMemoryBlock*>(MapViewOfFile(file, FILE_MAP_ALL_ACCESS,
                                                             0, 0, sizeof(SharedMemoryBlock)));
        if (!block) return false;
        if (created) {
            // Page-file backed mappings start zeroed, including both sequence counters.
            block->structSize = sizeof(*block);
            block->version = kIpcVersion;
            std::atomic_ref(block->magic).store(kIpcMagic, std::memory_order_release);
        }
        return std::atomic_ref(block->magic).load(std::memory_order_acquire) == kIpcMagic &&
               block->version == kIpcVersion && block->structSize == sizeof(*block);
    }

    ~Mapping() {
        if (block) UnmapViewOfFile(block);
        if (file) CloseHandle(file);
    }
};

struct Bridge {
    Mapping mapping;
    SwapPatch host, glide;
    FrameCapture capture;
    StateProbe probe;
    DInputInjector injector;
    HWND target{};
    uint32_t frame{};
    CaptureMethod method{};
    VrToGameInput input{};
    FrameObservation telemetry{};
    ShipId ship = ShipId::None;
    GameMode mode = GameMode::Unknown;
    std::atomic_bool stopping{};
    HANDLE wake{};
    std::thread watcher;

    ~Bridge() {
        stopping.store(true);
        if (wake) SetEvent(wake);
        if (watcher.joinable()) watcher.join();
        if (wake) CloseHandle(wake);
        host.remove();
        glide.remove();
        injector.removeHooks();
    }

    bool patchImports() {
        host.install(nullptr);
        return glide.install(L"glide2x.dll");
    }

    bool startCapture() {
        if (patchImports()) return true;
        wake = CreateEventW(nullptr, TRUE, FALSE, nullptr);
        if (!wake) return false;
        // Only this thread touches the patches until Stop joins it. Never
        // take the presentation mutex here, since Stop holds it while joining.
        watcher = std::thread([this] {
            while (WaitForSingleObject(wake, 100) == WAIT_TIMEOUT && !stopping.load())
                if (patchImports()) break;
        });
        return true;
    }

    void loadBindings() {
        constexpr auto relative = L"config\\action_map.json";
        std::wstring path(32768, L'\0');
        const DWORD length = GetModuleFileNameW(gSelfModule, path.data(), static_cast<DWORD>(path.size()));
        if (length && length < path.size()) {
            path.resize(length);
            const auto local = std::filesystem::path(path).parent_path() / relative;
            if (injector.loadActionMap(local.c_str())) return;
        }
        injector.loadActionMap(relative);
    }

    void present(HDC dc) {
        HWND hwnd = WindowFromDC(dc);
        RECT rect{};
        if (!hwnd || (target && target != hwnd) || !GetClientRect(hwnd, &rect)) return;
        auto obs = telemetry;
        telemetry.telemetryFlags &= ~TelemetryFlags::WeaponFiredPulse;
        obs.hwnd = hwnd;
        obs.frameIndex = ++frame;
        obs.width = rect.right;
        obs.height = rect.bottom;
        MONITORINFO monitor{};
        monitor.cbSize = sizeof(monitor);
        if (GetMonitorInfoW(MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST), &monitor)) {
            POINT origin{};
            if (ClientToScreen(hwnd, &origin)) {
                OffsetRect(&rect, origin.x, origin.y);
                obs.isFullscreen = EqualRect(&rect, &monitor.rcMonitor) != FALSE;
            }
        }

        CaptureResult result;
        if (!capture.captureOpenGlFrame(dc, obs.width, obs.height, result) && obs.width && obs.height)
            result.method = CaptureMethod::WgcWindow;
        method = result.method;

        readVrToGame(*mapping.block, input);
        LARGE_INTEGER now{}, freq{};
        QueryPerformanceCounter(&now);
        QueryPerformanceFrequency(&freq);
        const auto timestamp = static_cast<uint64_t>(now.QuadPart);
        // Release overrides after half a second without a fresh producer sample.
        if (timestamp - input.qpcTimestamp > static_cast<uint64_t>(freq.QuadPart / 2)) input = {};
        injector.setTargetHwnd(hwnd);
        injector.updateFromVrInput(input);

        GameToVrState state{};
        probe.observeFrame(obs, input, state);
        // Explicit game telemetry can identify modes that a swap alone cannot.
        if (ship != ShipId::None || mode != GameMode::Unknown) {
            if (ship != ShipId::None) state.activeShipId = static_cast<int32_t>(ship);
            if (mode != GameMode::Unknown) state.gameMode = static_cast<uint32_t>(mode);
            StateProbe::fillDefaultUvRects(static_cast<ShipId>(state.activeShipId), obs.width, obs.height,
                (state.flags & TelemetryFlags::Canopy2dSuppressed) != 0, state);
            const auto current = static_cast<GameMode>(state.gameMode);
            if (current != GameMode::Flight && current != GameMode::LaunchLand && current != GameMode::JumpTunnel)
                state.viewport = {0, 0, 1, 1};
        }
        state.frameCounter = frame;
        state.qpcTimestamp = timestamp;
        state.bridgePid = GetCurrentProcessId();
        state.gameHwnd = reinterpret_cast<uintptr_t>(hwnd);
        state.texWidth = obs.width;
        state.texHeight = obs.height;
        state.dxgiFormat = result.dxgiFormat;
        state.dxgiSharedHandle = result.dxgiSharedHandle;
        state.captureMethod = static_cast<uint32_t>(method);
        writeGameToVr(*mapping.block, state);
    }
};

// No process-detach destructor for GL, D3D or input resources. The host calls
// Stop on its render thread before destroying the GL context or unloading us.
std::mutex guard;
Bridge* active{};

BOOL WINAPI onSwap(HDC dc) {
    const DWORD error = GetLastError();
    try {
        std::unique_lock lock(guard, std::try_to_lock);
        if (lock && active) active->present(dc);
    } catch (...) {
        // A bridge failure must never prevent the game's presentation.
    }
    SetLastError(error);
    return SwapBuffers(dc);
}
} // namespace

extern "C" __declspec(dllexport) int __stdcall TtfVrBridgeStart(HWND optionalHwnd) {
    try {
        std::lock_guard lock(guard);
        if (active) {
            if (optionalHwnd) active->target = optionalHwnd;
            return 1;
        }
        auto instance = std::make_unique<Bridge>();
        if (!instance->mapping.open()) return 0;
        instance->target = optionalHwnd;
        instance->probe.reset();
        instance->loadBindings();
        // GL-only hosts have no DirectInput imports. Keep capture and mouse
        // messages available even when no DirectInput factory was found.
        instance->injector.installHooks(optionalHwnd);
        if (!instance->startCapture()) return 0;
        active = instance.release();
        return 1;
    } catch (...) {
        return 0;
    }
}

extern "C" __declspec(dllexport) void __stdcall TtfVrBridgeStop() {
    std::lock_guard lock(guard);
    if (!active) return;
    GameToVrState stopped{};
    stopped.activeShipId = static_cast<int32_t>(ShipId::None);
    writeGameToVr(*active->mapping.block, stopped);
    delete active;
    active = nullptr;
}

extern "C" __declspec(dllexport) void __stdcall TtfVrBridgePushTelemetry(
    int32_t shipId, uint32_t gameMode, float boost, float shakeX, float shakeY,
    float rollRate, uint32_t flags) {
    std::lock_guard lock(guard);
    if (!active) return;
    active->ship = shipId >= 0 && shipId < static_cast<int32_t>(ShipId::Count) ?
        static_cast<ShipId>(shipId) : ShipId::None;
    active->mode = gameMode <= static_cast<uint32_t>(GameMode::Paused) ?
        static_cast<GameMode>(gameMode) : GameMode::Unknown;
    auto& obs = active->telemetry;
    obs.boostSignal = boost;
    obs.canopyShakeX = shakeX;
    obs.canopyShakeY = shakeY;
    obs.canopyRollRate = rollRate;
    obs.telemetryFlags = flags;
    obs.isPaused = active->mode == GameMode::Paused;
    obs.has3dFlightDraws = active->mode == GameMode::Flight;
    obs.hasHudInstrumentDraws = obs.has3dFlightDraws;
    obs.hasStarbaseMenuDraws = active->mode == GameMode::Starbase;
}

extern "C" __declspec(dllexport) uint32_t __stdcall TtfVrBridgeGetCaptureMethod() {
    std::lock_guard lock(guard);
    return static_cast<uint32_t>(active ? active->method : CaptureMethod::None);
}

BOOL WINAPI DllMain(HINSTANCE module, DWORD reason, LPVOID) {
    if (reason == DLL_PROCESS_ATTACH) gSelfModule = module;
    return TRUE;
}
