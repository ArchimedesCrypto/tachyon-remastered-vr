#include "dinput_inject.h"

#include <bit>
#include <charconv>
#include <fstream>
#include <map>
#include <string>
#include <string_view>

#pragma comment(lib, "dxguid.lib")

namespace ttf::vr::bridge {
namespace {

struct RetailAction {
    std::string_view name;
    ActionBinding binding;
};

#define ACTION(name, ...) {#name, {ActionBit::name, __VA_ARGS__}}
constexpr RetailAction retail[] = {
    ACTION(FirePrimary, 32, 57, 0),
    ACTION(FireSecondary, 88, 45, 1),
    ACTION(Afterburner, 9, 15),
    ACTION(MatchSpeed, 57, 10),
    ACTION(TargetNearest, 190, 52),
    ACTION(TargetReticle, 13, 28, 2),
    ACTION(TargetHostile, 191, 53),
    ACTION(CyclePrimary, 49, 2),
    ACTION(CycleSecondary, 50, 3),
    ACTION(Chaff, 67, 46),
    ACTION(Autopilot, 65, 30, -1, true),
    ACTION(Comms, 120, 67, -1, true),
    ACTION(NavMap, 115, 62, -1, true),
    ACTION(SlideLeft, 83, 31),
    ACTION(SlideRight, 68, 32),
    ACTION(SlideUp, 0, 0),
    ACTION(SlideDown, 0, 0),
    ACTION(RecenterVr, 0, 0, -1, false, true),
    ACTION(CycleComfortMode, 0, 0, -1, false, true),
    ACTION(PauseMenu, 19, 197, -1, true),
    ACTION(ReverseThrust, 90, 44),
    ACTION(FullThrottle, 8, 14),
    ACTION(ZeroThrottle, 48, 11),
    ACTION(TargetNext, 221, 27),
    ACTION(TargetPrev, 219, 26)
};
#undef ACTION

constexpr uint64_t bitOf(ActionBit bit) noexcept {
    return uint64_t{1} << static_cast<uint32_t>(bit);
}

using Bindings = std::array<ActionBinding, std::size(retail)>;
constexpr Bindings defaults() {
    Bindings result{};
    for (const auto& action : retail)
        result[static_cast<size_t>(action.binding.bit)] = action.binding;
    return result;
}

// Read only the map schema. Metadata (including nested remap arrays) is skipped
// structurally so words in comments, display labels or command strings never bind.
class MapReader {
    std::string_view rest;

    void space() {
        while (!rest.empty() && std::string_view(" \t\r\n").find(rest.front()) != rest.npos)
            rest.remove_prefix(1);
    }
    bool take(std::string_view token) {
        space();
        if (!rest.starts_with(token)) return false;
        rest.remove_prefix(token.size());
        return true;
    }
    bool string(std::string_view& value) {
        if (!take("\"")) return false;
        for (size_t i = 0; i < rest.size(); ++i) {
            if (static_cast<unsigned char>(rest[i]) < 32) return false;
            if (rest[i] == '\\') {
                if (++i == rest.size()) return false;
            } else if (rest[i] == '"') {
                value = rest.substr(0, i);
                rest.remove_prefix(i + 1);
                return true;
            }
        }
        return false;
    }
    bool number(uint32_t& value) {
        space();
        const auto [end, ec] = std::from_chars(rest.data(), rest.data() + rest.size(), value);
        if (ec != std::errc{}) return false;
        rest.remove_prefix(end - rest.data());
        return true;
    }
    template<class Read>
    bool object(Read read) {
        if (!take("{")) return false;
        if (take("}")) return true;
        do {
            std::string_view key;
            if (!string(key) || !take(":") || !read(key)) return false;
        } while (take(","));
        return take("}");
    }
    bool skip(unsigned depth = 0) {
        if (depth > 16) return false;
        if (take("[")) {
            if (take("]")) return true;
            do { if (!skip(depth + 1)) return false; } while (take(","));
            return take("]");
        }
        if (rest.starts_with("{"))
            return object([&](auto) { return skip(depth + 1); });
        std::string_view ignored;
        if (string(ignored) || take("null") || take("true") || take("false")) return true;
        double n{};
        const auto [end, ec] = std::from_chars(rest.data(), rest.data() + rest.size(), n);
        if (ec != std::errc{}) return false;
        rest.remove_prefix(end - rest.data());
        return true;
    }
    bool actions(Bindings& result) {
        if (!take("[")) return false;
        std::array<bool, std::size(retail)> seen{};
        do {
            ActionBinding b{};
            uint32_t index = UINT32_MAX;
            std::string_view name, type;
            if (!object([&](std::string_view key) {
                if (key == "bit") return number(index);
                if (key == "actionBit") return string(name);
                if (key == "type") return string(type);
                if (key == "vk" || key == "dik") {
                    auto& code = key == "vk" ? b.vk : b.dik;
                    return take("null") || (number(code) && code <= 255);
                }
                if (key != "joystick") return skip();
                if (take("null")) return true;
                std::string_view joy;
                if (!string(joy) || !joy.starts_with("JoyBtn")) return false;
                const auto end = joy.data() + joy.size();
                const auto parsed = std::from_chars(joy.data() + 6, end, b.joyButton);
                return parsed.ec == std::errc{} && parsed.ptr == end &&
                       b.joyButton >= 0 && b.joyButton < 32;
            })) return false;
            if (index >= result.size() || seen[index] || name != retail[index].name) return false;
            b.bit = static_cast<ActionBit>(index);
            b.isToggle = type == "toggle";
            b.isVrLocal = type == "vr_local";
            if (!b.isToggle && !b.isVrLocal && type != "momentary") return false;
            result[index] = b;
            seen[index] = true;
        } while (take(","));
        return take("]") && std::find(seen.begin(), seen.end(), false) == seen.end();
    }
public:
    explicit MapReader(std::string_view json) : rest(json) {}
    bool read(Bindings& result) {
        take("\xef\xbb\xbf");
        bool found = false;
        if (!object([&](std::string_view key) {
            if (key != "actions") return skip();
            if (found) return false;
            found = true;
            return actions(result);
        })) return false;
        space();
        return found && rest.empty();
    }
};

bool readMap(const wchar_t* path, Bindings& result) {
    if (!path) return false;
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    const std::streamoff length = file.tellg();
    if (length <= 0 || length > 1024 * 1024) return false;
    std::string data(static_cast<size_t>(length), '\0');
    return file.seekg(0).read(data.data(), static_cast<std::streamsize>(length)) &&
           MapReader(data).read(result);
}

} // namespace

DInputInjector::DInputInjector() : bindings_(defaults()) {}
DInputInjector::~DInputInjector() { removeHooks(); }

bool DInputInjector::loadActionMap(const wchar_t* path) {
    Bindings parsed{};
    const bool loaded = readMap(path, parsed);
    std::lock_guard lock(mutex_);
    bindings_ = loaded ? parsed : defaults();
    return loaded;
}

const ActionBinding* DInputInjector::findBinding(ActionBit bit) const noexcept {
    const auto index = static_cast<size_t>(bit);
    return index < bindings_.size() ? &bindings_[index] : nullptr;
}

bool DInputInjector::computeMenuMouse(const VrToGameInput& input, uint32_t w, uint32_t h,
                                     int32_t& x, int32_t& y, uint32_t& buttons) const noexcept {
    if (!input.vrActive || !input.mouseActive || !w || !h || w > INT32_MAX || h > INT32_MAX)
        return false;
    auto normalized = input;
    clampInput(normalized);
    x = std::lround(double(normalized.mouseNormX) * (w - 1));
    y = std::lround(double(normalized.mouseNormY) * (h - 1));
    buttons = input.mouseButtons & 3u;
    return true;
}

void DInputInjector::postMouse(int32_t x, int32_t y, uint32_t buttons) noexcept {
    if (!target_) return;
    if (x >= 0) {
        mousePos_ = MAKELPARAM(x, y);
        PostMessageW(target_, WM_MOUSEMOVE, mouseButtons_, mousePos_);
    }
    // MK_LBUTTON and MK_RBUTTON have the same bits as the IPC mask.
    for (uint32_t bit : {MK_LBUTTON, MK_RBUTTON}) {
        if (!((mouseButtons_ ^ buttons) & bit)) continue;
        const UINT down = bit == MK_LBUTTON ? WM_LBUTTONDOWN : WM_RBUTTONDOWN;
        const UINT up = bit == MK_LBUTTON ? WM_LBUTTONUP : WM_RBUTTONUP;
        const uint32_t next = mouseButtons_ ^ bit;
        if (PostMessageW(target_, (buttons & bit) ? down : up, next, mousePos_))
            mouseButtons_ = next;
    }
}

void DInputInjector::setTargetHwnd(HWND hwnd) noexcept {
    std::lock_guard lock(mutex_);
    if (target_ == hwnd) return;
    postMouse(-1, -1, 0);
    mouseButtons_ = 0;
    target_ = hwnd;
}

void DInputInjector::updateFromVrInput(const VrToGameInput& input) {
    std::lock_guard lock(mutex_);
    if (!input.vrActive) {
        pulseUntil_.fill(0);
    } else if (!input_.vrActive || input.seq != input_.seq ||
               input.qpcTimestamp != input_.qpcTimestamp ||
               input.actionButtonsPulse != input_.actionButtonsPulse) {
        const auto until = GetTickCount64() + 60;
        for (size_t i = 0; i < pulseUntil_.size(); ++i)
            if (input.actionButtonsPulse & (uint64_t{1} << i)) pulseUntil_[i] = until;
    }
    input_ = input;
    clampInput(input_);
    RECT rect{};
    int32_t x{}, y{};
    uint32_t buttons{};
    if (target_ && GetClientRect(target_, &rect) &&
        computeMenuMouse(input_, rect.right, rect.bottom, x, y, buttons))
        postMouse(x, y, buttons);
    else if (mouseButtons_)
        postMouse(-1, -1, 0);
}

uint64_t DInputInjector::activeButtons() const noexcept {
    uint64_t buttons = input_.actionButtonsHeld;
    const auto now = GetTickCount64();
    for (size_t i = 0; i < pulseUntil_.size(); ++i)
        if (now < pulseUntil_[i]) buttons |= uint64_t{1} << i;
    return buttons;
}

void DInputInjector::setAxisRange(LONG low, LONG high) noexcept {
    std::lock_guard lock(mutex_);
    if (low < high) fallback_ = {low, high};
}

template<class State>
void DInputInjector::mergeJoy(State& state, const Ranges* device) const noexcept {
    std::lock_guard lock(mutex_);
    if (!input_.vrActive) return;
    const auto axis = [&](size_t index, double fraction) {
        const auto range = device ? (*device)[index] : fallback_;
        const double span = double(range.high) - range.low;
        return static_cast<LONG>(std::floor(range.low + span * fraction));
    };
    const auto mask = input_.axisOverrideMask;
    if (mask & AxisOverrideMask::Roll) state.lX = axis(0, (input_.roll + 1.0) / 2);
    if (mask & AxisOverrideMask::Pitch) state.lY = axis(1, (input_.pitch + 1.0) / 2);
    if (mask & AxisOverrideMask::Yaw) state.lRz = axis(5, (input_.yaw + 1.0) / 2);
    if (mask & AxisOverrideMask::Throttle) {
        // Flight controls use the minimum value for full forward and maximum for idle.
        state.lZ = axis(2, 1.0 - input_.throttle);
        state.rglSlider[0] = axis(6, 1.0 - input_.throttle);
    }
    const auto buttons = activeButtons();
    for (const auto& b : bindings_)
        if (!b.isVrLocal && b.joyButton >= 0 && (buttons & bitOf(b.bit)))
            state.rgbButtons[b.joyButton] |= 0x80;
}

void DInputInjector::mergeJoyState(DIJOYSTATE& state) const noexcept { mergeJoy(state, nullptr); }
void DInputInjector::mergeJoyState2(DIJOYSTATE2& state) const noexcept { mergeJoy(state, nullptr); }

void DInputInjector::mergeKeyboardState(uint8_t keys[256]) const noexcept {
    std::lock_guard lock(mutex_);
    if (!input_.vrActive || !keys) return;
    const auto buttons = activeButtons();
    for (const auto& b : bindings_)
        if (!b.isVrLocal && b.dik && (buttons & bitOf(b.bit))) keys[b.dik] |= 0x80;
}

// All supported ANSI/Wide interfaces share these COM slots. Only image-backed
// tables are patched: no borrowed object pointers are dereferenced on teardown.
// The hook mutex protects registration and the owner's lifetime. Never hold it
// across a call into DirectInput (which can call back through a second table).
struct DInputHooks {
    enum Slot : size_t {
        Release = 2, CreateDevice = 3, GetProperty = 5, SetProperty = 6,
        CreateDeviceEx = 9, GetDeviceState = 9
    };
    struct Patch {
        void** slot;
        void* original;
        void* hook;
    };

    static inline std::mutex mutex;
    static inline DInputInjector* owner{};
    static inline std::map<void*, DInputInjector::Ranges> ranges;
    // Keep the original targets available to callbacks racing removal.
    static inline std::array<Patch, 128> patches{};
    static inline size_t count{};
    static inline void* factories[4]{};

    static void** table(void* object) noexcept { return *static_cast<void***>(object); }

    static bool replace(void** slot, void* expected, void* replacement) noexcept {
        MEMORY_BASIC_INFORMATION info{};
        if (!VirtualQuery(slot, &info, sizeof(info)) || info.Type != MEM_IMAGE ||
            info.State != MEM_COMMIT || (info.Protect & (PAGE_NOACCESS | PAGE_GUARD))) return false;
        DWORD previous{};
        if (!VirtualProtect(slot, sizeof(void*), PAGE_READWRITE, &previous)) return false;
        const auto old = InterlockedCompareExchangePointer(slot, replacement, expected);
        DWORD ignored{};
        VirtualProtect(slot, sizeof(void*), previous, &ignored);
        return old == expected;
    }

    static bool patch(void** slot, void* hook) noexcept {
        const auto original = *slot;
        if (!original) return false;
        for (size_t i = 0; i < count; ++i) {
            auto& p = patches[i];
            if (p.slot != slot) continue;
            if (original == hook) return p.hook == hook;
            if (p.hook != hook || original != p.original) return false;
            return replace(slot, original, hook);
        }
        if (count == patches.size() || original == hook || !replace(slot, original, hook)) return false;
        patches[count++] = {slot, original, hook};
        return true;
    }

    template<class Fn>
    static Fn original(void* object, Slot index) noexcept {
        std::lock_guard lock(mutex);
        const auto slot = table(object) + index;
        for (size_t i = 0; i < count; ++i)
            if (patches[i].slot == slot) return std::bit_cast<Fn>(patches[i].original);
        return nullptr;
    }

    static HRESULT WINAPI state(void* self, DWORD size, void* data) noexcept {
        const auto call = original<decltype(&state)>(self, GetDeviceState);
        if (!call) return DIERR_GENERIC;
        const HRESULT hr = call(self, size, data);
        if (FAILED(hr) || !data) return hr;
        std::lock_guard lock(mutex);
        if (!owner) return hr;
        if (size == 256) {
            owner->mergeKeyboardState(static_cast<uint8_t*>(data));
        } else {
            const auto it = ranges.find(self);
            const auto* limits = it == ranges.end() ? nullptr : &it->second;
            if (size == sizeof(DIJOYSTATE)) owner->mergeJoy(*static_cast<DIJOYSTATE*>(data), limits);
            if (size == sizeof(DIJOYSTATE2)) owner->mergeJoy(*static_cast<DIJOYSTATE2*>(data), limits);
        }
        return hr;
    }

    static HRESULT WINAPI property(void* self, REFGUID id, LPCDIPROPHEADER header) noexcept {
        const auto call = original<decltype(&property)>(self, SetProperty);
        if (!call) return DIERR_GENERIC;
        const HRESULT hr = call(self, id, header);
        // DIPROP_* identifiers are small pointer values, not readable GUIDs.
        if (FAILED(hr) || &id != &DIPROP_RANGE || !header || header->dwSize < sizeof(DIPROPRANGE))
            return hr;
        const auto& value = *reinterpret_cast<const DIPROPRANGE*>(header);
        if (value.lMin >= value.lMax) return hr;
        DInputInjector::Ranges updates{};
        const DInputInjector::Range limit{value.lMin, value.lMax};
        // A zero-width entry denotes an axis this property didn't change.
        updates.fill({0, 0});
        if (header->dwHow == DIPH_DEVICE) {
            updates.fill(limit);
        } else if (header->dwHow == DIPH_BYOFFSET) {
            const auto index = header->dwObj / sizeof(LONG);
            if (index >= updates.size() || header->dwObj % sizeof(LONG)) return hr;
            updates[index] = limit;
        } else {
            // Object IDs and HID usages aren't data offsets. Ask the device
            // for its effective ranges in the selected joystick data format.
            using Query = HRESULT(WINAPI*)(void*, REFGUID, LPDIPROPHEADER);
            const auto query = std::bit_cast<Query>(table(self)[GetProperty]);
            for (DWORD i = 0; i < updates.size(); ++i) {
                DIPROPRANGE r{{sizeof(r), sizeof(r.diph), i * sizeof(LONG), DIPH_BYOFFSET}, 0, 0};
                if (SUCCEEDED(query(self, DIPROP_RANGE, &r.diph)) && r.lMin < r.lMax)
                    updates[i] = {r.lMin, r.lMax};
            }
        }
        std::lock_guard lock(mutex);
        if (!owner) return hr;
        try {
            auto [it, inserted] = ranges.try_emplace(self);
            if (inserted) {
                std::lock_guard inputLock(owner->mutex_);
                it->second.fill(owner->fallback_);
            }
            for (size_t i = 0; i < updates.size(); ++i)
                if (updates[i].low < updates[i].high) it->second[i] = updates[i];
        } catch (const std::bad_alloc&) {
            // Preserve the game's successful SetProperty on allocation failure.
        }
        return hr;
    }

    static ULONG WINAPI release(void* self) noexcept {
        const auto call = original<decltype(&release)>(self, Release);
        if (!call) return 0;
        const auto refs = call(self);
        if (!refs) {
            std::lock_guard lock(mutex);
            ranges.erase(self);
        }
        return refs;
    }

    static HRESULT deviceResult(HRESULT hr, void** out) noexcept {
        if (SUCCEEDED(hr) && out && *out) {
            std::lock_guard lock(mutex);
            if (owner) {
                ranges.erase(*out);
                const auto v = table(*out);
                patch(v + Release, std::bit_cast<void*>(&release));
                patch(v + SetProperty, std::bit_cast<void*>(&property));
                patch(v + GetDeviceState, std::bit_cast<void*>(&state));
            }
        }
        return hr;
    }

    static HRESULT WINAPI createDevice(void* self, REFGUID guid, void** out, IUnknown* outer) noexcept {
        const auto call = original<decltype(&createDevice)>(self, CreateDevice);
        return call ? deviceResult(call(self, guid, out, outer), out) : DIERR_GENERIC;
    }

    static HRESULT WINAPI createDeviceEx(void* self, REFGUID guid, REFIID iid,
                                         void** out, IUnknown* outer) noexcept {
        const auto call = original<decltype(&createDeviceEx)>(self, CreateDeviceEx);
        return call ? deviceResult(call(self, guid, iid, out, outer), out) : DIERR_GENERIC;
    }

    static HRESULT factoryResult(HRESULT hr, void** out, bool version7) noexcept {
        if (SUCCEEDED(hr) && out && *out) {
            std::lock_guard lock(mutex);
            if (owner) {
                const auto v = table(*out);
                patch(v + CreateDevice, std::bit_cast<void*>(&createDevice));
                if (version7) patch(v + CreateDeviceEx, std::bit_cast<void*>(&createDeviceEx));
            }
        }
        return hr;
    }

    template<size_t Index>
    static HRESULT WINAPI create(HINSTANCE module, DWORD version, void** out, IUnknown* outer) noexcept {
        const auto call = std::bit_cast<decltype(&create<Index>)>(factories[Index]);
        return factoryResult(call(module, version, out, outer), out, false);
    }

    template<size_t Index>
    static HRESULT WINAPI createEx(HINSTANCE module, DWORD version, REFIID iid,
                                   void** out, IUnknown* outer) noexcept {
        const auto call = std::bit_cast<decltype(&createEx<Index>)>(factories[Index]);
        const HRESULT hr = call(module, version, iid, out, outer);
        const bool version7 = iid == IID_IDirectInput7A || iid == IID_IDirectInput7W;
        if (version7 || iid == IID_IDirectInputA || iid == IID_IDirectInputW ||
            iid == IID_IDirectInput2A || iid == IID_IDirectInput2W ||
            iid == IID_IDirectInput8A || iid == IID_IDirectInput8W)
            return factoryResult(hr, out, version7);
        return hr;
    }

    static bool install() noexcept {
        const auto base = reinterpret_cast<BYTE*>(GetModuleHandleW(nullptr));
        if (!base) return false;
        const auto dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(base);
        if (dos->e_magic != IMAGE_DOS_SIGNATURE) return false;
        const auto nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(base + dos->e_lfanew);
        if (nt->Signature != IMAGE_NT_SIGNATURE) return false;
        const auto& dir = nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT];
        const auto imageSize = nt->OptionalHeader.SizeOfImage;
        if (!dir.VirtualAddress || dir.VirtualAddress >= imageSize ||
            dir.Size > imageSize - dir.VirtualAddress) return false;
        const auto imports = reinterpret_cast<const IMAGE_IMPORT_DESCRIPTOR*>(base + dir.VirtualAddress);
        const char* names[] = {"DirectInputCreateA", "DirectInputCreateW",
                               "DirectInputCreateEx", "DirectInput8Create"};
        void* hooks[] = {std::bit_cast<void*>(&create<0>), std::bit_cast<void*>(&create<1>),
                         std::bit_cast<void*>(&createEx<2>), std::bit_cast<void*>(&createEx<3>)};
        bool installed = false;
        for (size_t i = 0; i < dir.Size / sizeof(*imports) && imports[i].Name; ++i) {
            const auto& entry = imports[i];
            if (entry.Name >= imageSize || imageSize - entry.Name < sizeof("dinput8.dll") ||
                !entry.FirstThunk || entry.FirstThunk >= imageSize ||
                entry.FirstThunk % sizeof(void*)) continue;
            const auto name = reinterpret_cast<const char*>(base + entry.Name);
            const bool modern = _strnicmp(name, "dinput8.dll", sizeof("dinput8.dll")) == 0;
            if (!modern && _strnicmp(name, "dinput.dll", sizeof("dinput.dll")) != 0) continue;
            const auto module = GetModuleHandleA(name);
            if (!module) continue;
            // Match resolved addresses, including ordinal imports and images
            // without OriginalFirstThunk. Leave third-party IAT hooks alone.
            for (size_t n = modern ? 3 : 0; n < (modern ? 4u : 3u); ++n) {
                const auto address = std::bit_cast<void*>(GetProcAddress(module, names[n]));
                if (!address) continue;
                const auto tableSize = (imageSize - entry.FirstThunk) / sizeof(void*);
                const auto first = reinterpret_cast<void**>(base + entry.FirstThunk);
                for (auto slot = first; slot != first + tableSize && *slot; ++slot) {
                    if (*slot != address && *slot != hooks[n]) continue;
                    if (!factories[n]) factories[n] = address;
                    if (patch(slot, hooks[n])) installed = true;
                }
            }
        }
        return installed;
    }
};

bool DInputInjector::installHooks(HWND hwnd) {
    std::lock_guard lock(DInputHooks::mutex);
    if (DInputHooks::owner && DInputHooks::owner != this) return false;
    setTargetHwnd(hwnd);
    // Window messages remain available even if the executable has no DI imports.
    if (!DInputHooks::install()) return false;
    DInputHooks::owner = this;
    return true;
}

void DInputInjector::removeHooks() {
    std::lock_guard lock(DInputHooks::mutex);
    setTargetHwnd(nullptr);
    if (DInputHooks::owner != this) return;
    DInputHooks::owner = nullptr;
    for (size_t i = DInputHooks::count; i; --i) {
        const auto& p = DInputHooks::patches[i - 1];
        DInputHooks::replace(p.slot, p.hook, p.original);
    }
    DInputHooks::ranges.clear();
}

} // namespace ttf::vr::bridge
