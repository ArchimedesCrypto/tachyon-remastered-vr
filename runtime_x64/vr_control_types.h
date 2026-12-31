#pragma once

#include <array>
#include <cstdint>
#include <string>
#include "ttf_vr_ipc.h"
#include "vr_types.h"

namespace ttf::vr::rt {

enum class ControlMode : uint32_t {
    Hybrid = 0,   // Physical HOTAS/gamepad + interactive VR controls simultaneously
    VrHands = 1,  // Virtual stick, throttle, and cockpit buttons drive flight
    HotasOnly = 2 // Physical HOTAS drives flight; VR hands only poke buttons / menus
};

enum class HapticCue : uint32_t {
    None = 0,
    ButtonHover = 1,
    ButtonPress = 2,
    ButtonRelease = 3,
    StickGrab = 4,
    ThrottleGrab = 5,
    AfterburnerDetent = 6,
    MenuLaserClick = 7,
    WeaponFire = 8,
    HullImpact = 9
};

struct HapticEvent {
    bool isRightHand = true;
    HapticCue cue = HapticCue::None;
    float amplitude = 0.0f;    // 0..1
    float durationSec = 0.02f; // seconds
    float frequencyHz = 160.0f;
};

struct VrLocalControlEvents {
    bool recenterRequested = false;
    bool cycleComfortRequested = false;
    bool toggleCalibrationMenu = false;
    float screenDistanceDeltaMeters = 0.0f;
    float screenArcDeltaDegrees = 0.0f;
    bool controlModeChanged = false;
    ControlMode newControlMode = ControlMode::Hybrid;
};

struct StickThrottleOutput {
    float pitch = 0.0f;
    float roll = 0.0f;
    float yaw = 0.0f;
    float throttle = 0.5f;
    float slideX = 0.0f;
    float slideY = 0.0f;
    uint32_t axisOverrideMask = 0;
    uint64_t actionsHeld = 0;
    uint64_t actionsPulse = 0;
    bool stickGrabbed = false;
    bool stickHandIsRight = true;
    bool throttleGrabbed = false;
    bool throttleHandIsRight = false;
    bool afterburnerActive = false;
    HandPose snappedHands[2] = {};
    bool handSnapped[2] = {false, false};
    std::array<HapticEvent, 4> haptics = {};
    uint32_t hapticCount = 0;
};

struct ButtonsMfdOutput {
    uint64_t actionsHeld = 0;
    uint64_t actionsPulse = 0;
    std::array<UvRect, 4> mfdUvs = {
        UvRect{0.0f, 0.0f, 1.0f, 1.0f},
        UvRect{0.0f, 0.0f, 1.0f, 1.0f},
        UvRect{0.0f, 0.0f, 1.0f, 1.0f},
        UvRect{0.0f, 0.0f, 1.0f, 1.0f}
    };
    bool liveMfdsEnabled = false;
    bool recenterRequested = false;
    bool cycleComfortRequested = false;
    std::array<HapticEvent, 4> haptics = {};
    uint32_t hapticCount = 0;
};

} // namespace ttf::vr::rt
