#pragma once
#ifndef DIRECTINPUT_VERSION
#define DIRECTINPUT_VERSION 0x0800
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <dinput.h>
#include <cstdint>
#include "ttf_vr_ipc.h"

#include <array>
#include <mutex>

namespace ttf::vr::bridge {

struct ActionBinding {
    ActionBit bit = ActionBit::FirePrimary;
    uint32_t vk = 0;
    uint32_t dik = 0;
    int32_t joyButton = -1;
    bool isToggle = false;
    bool isVrLocal = false;
};

class DInputInjector {
public:
    DInputInjector();
    ~DInputInjector();

    bool loadActionMap(const wchar_t* jsonPath);
    bool installHooks(HWND targetHwnd);
    void removeHooks();
    void setTargetHwnd(HWND hwnd) noexcept;
    void updateFromVrInput(const VrToGameInput& input);

    void setAxisRange(LONG minVal, LONG maxVal) noexcept;
    void mergeJoyState(DIJOYSTATE& physicalAndOut) const noexcept;
    void mergeJoyState2(DIJOYSTATE2& physicalAndOut) const noexcept;
    void mergeKeyboardState(uint8_t dikState256[256]) const noexcept;
    bool computeMenuMouse(const VrToGameInput& input, uint32_t clientW, uint32_t clientH,
                          int32_t& outX, int32_t& outY, uint32_t& outButtonMask) const noexcept;

    // Binding pointers remain valid until the next loadActionMap. Load before polling.
    const ActionBinding* findBinding(ActionBit bit) const noexcept;

private:
    friend struct DInputHooks;
    static constexpr size_t actionCount = static_cast<size_t>(ActionBit::TargetPrev) + 1;
    struct Range { LONG low = 0, high = 65535; };
    using Ranges = std::array<Range, 8>; // X, Y, Z, Rx, Ry, Rz, slider 0, slider 1
    template<class State> void mergeJoy(State& state, const Ranges* device) const noexcept;
    uint64_t activeButtons() const noexcept;
    void postMouse(int32_t x, int32_t y, uint32_t buttons) noexcept;

    mutable std::mutex mutex_;
    std::array<ActionBinding, actionCount> bindings_{};
    std::array<uint64_t, actionCount> pulseUntil_{};
    VrToGameInput input_{};
    Range fallback_{};
    HWND target_{};
    LPARAM mousePos_{};
    uint32_t mouseButtons_{};
};

} // namespace ttf::vr::bridge
