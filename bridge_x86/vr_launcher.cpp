#include <windows.h>
#include <d3d11.h>
#include <winrt/Windows.Foundation.h>
#include <winrt/Windows.Graphics.Capture.h>
#include <winrt/Windows.Graphics.DirectX.Direct3D11.h>
#include <windows.graphics.capture.interop.h>
#include <windows.graphics.directx.direct3d11.interop.h>
#include <cstdio>
#include <filesystem>
#include <memory>
#include <string>
#include "ttf_vr_ipc.h"

namespace {
namespace fs = std::filesystem;
using namespace ttf::vr;
using namespace winrt;
using namespace winrt::Windows::Graphics::Capture;
using namespace winrt::Windows::Graphics::DirectX;
using SurfaceAccess = ::Windows::Graphics::DirectX::Direct3D11::IDirect3DDxgiInterfaceAccess;

fs::path full(const fs::path& path) {
    std::wstring buffer(32768, L'\0');
    DWORD length = GetFullPathNameW(path.c_str(), static_cast<DWORD>(buffer.size()), buffer.data(), nullptr);
    if (!length || length >= buffer.size()) throw_last_error();
    buffer.resize(length);
    return buffer;
}

fs::path findGame(const fs::path& dir) {
    auto local = dir.parent_path() / L"Tachyon.exe";
    if (fs::is_regular_file(local)) return local;
    const auto steamGame = LR"(steamapps\common\Tachyon The Fringe\Tachyon.exe)";
    for (auto hive : {HKEY_CURRENT_USER, HKEY_LOCAL_MACHINE}) {
        wchar_t root[MAX_PATH]{};
        DWORD bytes = sizeof(root);
        if (RegGetValueW(hive, L"Software\\Valve\\Steam",
                hive == HKEY_CURRENT_USER ? L"SteamPath" : L"InstallPath",
                RRF_RT_REG_SZ, nullptr, root, &bytes) == ERROR_SUCCESS) {
            auto game = fs::path(root) / steamGame;
            if (fs::is_regular_file(game)) return game;
        }
    }
    for (auto key : {L"ProgramFiles(x86)", L"ProgramFiles"}) {
        wchar_t root[MAX_PATH]{};
        DWORD length = GetEnvironmentVariableW(key, root, MAX_PATH);
        if (length && length < MAX_PATH) {
            auto game = fs::path(root) / L"Steam" / steamGame;
            if (fs::is_regular_file(game)) return game;
        }
    }
    return fs::path(L"C:\\Steam") / steamGame;
}

// Quote one argument according to the Windows CRT's backslash and quote rules.
std::wstring quote(std::wstring_view arg) {
    if (!arg.empty() && arg.find_first_of(L" \t\n\v\"") == std::wstring_view::npos)
        return std::wstring(arg);
    std::wstring out = L"\"";
    size_t slashes = 0;
    for (wchar_t ch : arg) {
        if (ch == L'\\') { ++slashes; continue; }
        out.append(ch == L'"' ? 2 * slashes + 1 : slashes, L'\\');
        slashes = 0;
        out += ch;
    }
    return out.append(2 * slashes, L'\\') + L'"';
}

handle spawn(const fs::path& exe, std::wstring arguments) {
    auto command = quote(exe.native()) + arguments;
    STARTUPINFOW startup{};
    startup.cb = sizeof(startup);
    PROCESS_INFORMATION pi{};
    check_bool(CreateProcessW(exe.c_str(), command.data(), nullptr, nullptr, FALSE, 0,
                              nullptr, exe.parent_path().c_str(), &startup, &pi));
    CloseHandle(pi.hThread);
    return handle(pi.hProcess);
}

struct Channel {
    handle file{CreateFileMappingW(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE, 0,
                                   sizeof(SharedMemoryBlock), kShmName)};
    SharedMemoryBlock* block{};

    Channel() {
        if (!file) throw_last_error();
        if (GetLastError() == ERROR_ALREADY_EXISTS) return; // Existing producer owns the channel.
        block = static_cast<SharedMemoryBlock*>(MapViewOfFile(file.get(), FILE_MAP_ALL_ACCESS,
                                                            0, 0, sizeof(SharedMemoryBlock)));
        if (!block) throw_last_error();
        block->structSize = sizeof(*block);
        block->version = kIpcVersion;
        std::atomic_ref(block->magic).store(kIpcMagic, std::memory_order_release);
    }

    ~Channel() {
        if (block) {
            writeGameToVr(*block, {});
            UnmapViewOfFile(block);
        }
    }
};

struct WindowSearch {
    DWORD pid;
    HWND window{};
    static BOOL CALLBACK visit(HWND hwnd, LPARAM data) {
        auto& search = *reinterpret_cast<WindowSearch*>(data);
        DWORD owner{};
        GetWindowThreadProcessId(hwnd, &owner);
        RECT rect{};
        if (owner != search.pid || !IsWindowVisible(hwnd) || IsIconic(hwnd) ||
            !GetClientRect(hwnd, &rect) || rect.right < 128 || rect.bottom < 96) return TRUE;
        search.window = hwnd;
        return FALSE;
    }
};

// The texture belongs to this process. Windows supplies only the game window.
void capture(HANDLE game, HWND hwnd, SharedMemoryBlock& block) {
    auto factory = get_activation_factory<GraphicsCaptureItem, IGraphicsCaptureItemInterop>();
    GraphicsCaptureItem item{nullptr};
    check_hresult(factory->CreateForWindow(hwnd, guid_of<GraphicsCaptureItem>(), put_abi(item)));
    com_ptr<ID3D11Device> device;
    com_ptr<ID3D11DeviceContext> context;
    check_hresult(D3D11CreateDevice(nullptr, D3D_DRIVER_TYPE_HARDWARE, nullptr,
        D3D11_CREATE_DEVICE_BGRA_SUPPORT, nullptr, 0, D3D11_SDK_VERSION, device.put(), nullptr, context.put()));
    com_ptr<::IInspectable> inspectable;
    check_hresult(CreateDirect3D11DeviceFromDXGIDevice(device.as<IDXGIDevice>().get(), inspectable.put()));
    auto gpu = inspectable.as<Direct3D11::IDirect3DDevice>();
    constexpr auto format = DirectXPixelFormat::B8G8R8A8UIntNormalized;
    auto size = item.Size();
    auto pool = Direct3D11CaptureFramePool::CreateFreeThreaded(gpu, format, 2, size);
    auto session = pool.CreateCaptureSession(item);
    session.StartCapture();
    com_ptr<ID3D11Texture2D> texture;
    GameToVrState state{};
    state.activeShipId = static_cast<int32_t>(ShipId::None);
    state.viewport = {0, 0, 1, 1};
    state.bridgePid = GetCurrentProcessId();
    state.gameHwnd = reinterpret_cast<uintptr_t>(hwnd);
    state.captureMethod = static_cast<uint32_t>(CaptureMethod::DxgiSharedHandle);
    ULONGLONG lastPublish{};
    while (WaitForSingleObject(game, 8) == WAIT_TIMEOUT && IsWindowVisible(hwnd)) {
        auto frame = pool.TryGetNextFrame();
        if (!frame) {
            // Static menus can stop producing frames. Keep the last texture
            // available through the runtime's two-second producer timeout.
            if (texture && !IsIconic(hwnd) && GetTickCount64() - lastPublish >= 500) {
                LARGE_INTEGER stamp{};
                QueryPerformanceCounter(&stamp);
                state.qpcTimestamp = stamp.QuadPart;
                writeGameToVr(block, state);
                lastPublish = GetTickCount64();
            }
            continue;
        }
        const auto next = frame.ContentSize();
        if (next.Width <= 0 || next.Height <= 0) continue;
        if (next.Width != size.Width || next.Height != size.Height) {
            frame.Close();
            size = next;
            pool.Recreate(gpu, format, 2, size);
            texture = nullptr;
            continue;
        }
        com_ptr<ID3D11Texture2D> source;
        check_hresult(frame.Surface().as<SurfaceAccess>()->GetInterface(IID_PPV_ARGS(source.put())));
        if (!texture) {
            D3D11_TEXTURE2D_DESC desc{};
            source->GetDesc(&desc);
            desc.BindFlags = D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_RENDER_TARGET;
            desc.MiscFlags = D3D11_RESOURCE_MISC_SHARED;
            desc.Usage = D3D11_USAGE_DEFAULT;
            desc.CPUAccessFlags = 0;
            check_hresult(device->CreateTexture2D(&desc, nullptr, texture.put()));
            HANDLE shared{};
            check_hresult(texture.as<IDXGIResource>()->GetSharedHandle(&shared));
            state.dxgiSharedHandle = reinterpret_cast<uintptr_t>(shared);
            state.texWidth = desc.Width;
            state.texHeight = desc.Height;
            state.dxgiFormat = desc.Format;
            std::printf("Window capture %lux%lu via shared DXGI texture\n", desc.Width, desc.Height);
        }
        context->CopyResource(texture.get(), source.get());
        context->Flush();
        LARGE_INTEGER now{};
        QueryPerformanceCounter(&now);
        state.qpcTimestamp = now.QuadPart;
        ++state.frameCounter;
        writeGameToVr(block, state);
        lastPublish = GetTickCount64();
    }
    session.Close();
    pool.Close();
}

int follow(HANDLE game) {
    init_apartment();
    std::unique_ptr<Channel> channel;
    while (WaitForSingleObject(game, 100) == WAIT_TIMEOUT) {
        WindowSearch search{GetProcessId(game)};
        EnumWindows(WindowSearch::visit, reinterpret_cast<LPARAM>(&search));
        if (!search.window) continue;
        if (!channel) channel = std::make_unique<Channel>();
        if (!channel->block) {
            std::puts("VR channel already in use. Leaving the existing producer active.");
            channel.reset();
            break;
        }
        capture(game, search.window, *channel->block);
        writeGameToVr(*channel->block, {});
    }
    if (WaitForSingleObject(game, INFINITE) != WAIT_OBJECT_0) throw_last_error();
    DWORD code{};
    check_bool(GetExitCodeProcess(game, &code));
    return static_cast<int>(code);
}
} // namespace

int wmain(int argc, wchar_t** argv) try {
    wchar_t path[32768]{};
    if (!GetModuleFileNameW(nullptr, path, 32768)) throw_last_error();
    const fs::path self(path);
    fs::path game, bridge = self.parent_path() / L"ttf_vr_bridge.dll";
    DWORD pid{};
    bool wait = false;
    std::wstring args;
    for (int i = 1; i < argc; ++i) {
        const std::wstring_view flag(argv[i]);
        if (flag == L"--help") {
            std::puts("ttf_vr_launch_x86 [--game Tachyon.exe | --attach-pid PID] [--bridge DLL]\n"
                      "                  [--wait-exit] [-- game arguments...]\n"
                      "Captures the game window. Cooperative hosts receive TTF_VR_BRIDGE_PATH.");
            return 0;
        } else if (flag == L"--wait-exit") wait = true;
        else if (flag == L"--") {
            while (++i < argc) args += L" " + quote(argv[i]);
        } else if (i + 1 < argc && flag == L"--game") game = full(argv[++i]);
        else if (i + 1 < argc && flag == L"--bridge") bridge = full(argv[++i]);
        else if (i + 1 < argc && flag == L"--attach-pid") {
            wchar_t* end{};
            pid = wcstoul(argv[++i], &end, 10);
            if (!pid || pid == MAXDWORD || *end || *argv[i] == L'-') return 2;
        } else {
            std::fputs("Invalid arguments. See --help.\n", stderr);
            return 2;
        }
    }
    if (!fs::is_regular_file(bridge)) {
        std::fputs(fs::exists(bridge.wstring() + L".disabled") ?
            "Bridge disabled. Run Play-Tachyon-VR.cmd --enable from the source checkout.\n" :
            "Missing bridge DLL. Check --bridge or rebuild x86.\n", stderr);
        return 1;
    }
    handle process;
    if (pid) {
        if (!game.empty() || !args.empty()) return 2;
        process.attach(OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE, FALSE, pid));
        if (!process) throw_last_error();
        DWORD length = 32768;
        check_bool(QueryFullProcessImageNameW(process.get(), 0, path, &length));
        BOOL x86{};
        check_bool(IsWow64Process(process.get(), &x86));
        if (!x86 || _wcsicmp(fs::path(path).filename().c_str(), L"Tachyon.exe")) {
            std::fputs("Expected a running 32-bit Tachyon.exe.\n", stderr);
            return 2;
        }
    } else {
        if (game.empty()) game = findGame(self.parent_path());
        if (!fs::is_regular_file(game)) {
            std::puts("Tachyon.exe not found. Use --game with the full executable path.");
            return 3;
        }
        check_bool(SetEnvironmentVariableW(L"TTF_VR_BRIDGE_PATH", bridge.c_str()));
        process = spawn(game, args);
        pid = GetProcessId(process.get());
        std::wprintf(L"Launched %ls (PID %lu)\n", game.c_str(), pid);
    }
    if (wait) return follow(process.get());
    spawn(self, L" --wait-exit --attach-pid " + std::to_wstring(pid) + L" --bridge " + quote(bridge.native()));
    return 0;
} catch (const winrt::hresult_error& e) {
    std::fwprintf(stderr, L"Launcher or window capture failed: %ls\n", e.message().c_str());
    return 1;
} catch (const std::exception& e) {
    std::fprintf(stderr, "Launch failed: %s\n", e.what());
    return 1;
}
