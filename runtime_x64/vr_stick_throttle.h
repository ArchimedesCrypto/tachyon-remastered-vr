#pragma once

#include "vr_control_types.h"

namespace ttf::vr::rt {

struct StickThrottleConfig {
    float grabRadiusMeters = 0.14f;
    float gripEngageThreshold = 0.65f;
    float gripReleaseThreshold = 0.35f;
    float stickMaxPitchDeg = 28.0f;
    float stickMaxRollDeg = 28.0f;
    float stickMaxYawDeg = 25.0f;
    float stickDeadzone = 0.05f;
    float stickExpo = 1.6f;
    float stickSpringReturnRate = 10.0f;
    float throttleDetentNorm = 0.85f;
    float throttleDetentBand = 0.04f;
    float throttleAfterburnerOn = 0.90f;
};

class VrStickThrottle {
public:
    void setConfig(const StickThrottleConfig& cfg) noexcept;
    const StickThrottleConfig& config() const noexcept;
    void setControlMode(ControlMode mode) noexcept;
    ControlMode controlMode() const noexcept;
    void reset() noexcept;

    // Hands are left, right. In Hybrid, a grabbed throttle retains its last
    // setting after release until reset() or entry into HotasOnly.
    StickThrottleOutput update(
        float dtSeconds,
        const HandPose hands[2],
        const Vec3& stickPivotPos,
        const Vec3& stickRestGripPos,
        const Vec3& throttleRailStart,
        const Vec3& throttleRailEnd,
        CockpitAnimState& inOutAnim) noexcept;

private:
    StickThrottleConfig cfg_;
    ControlMode mode_ = ControlMode::Hybrid;
    int stickHand_ = -1;
    int throttleHand_ = -1;
    Quat grabNeutralRot_;
    Vec3 stickAxes_; // normalized pitch, roll, yaw
    uint64_t previousButtons_ = 0;
    bool vrThrottleEngaged_ = false;
    bool pastDetent_ = false;
    float throttle_ = 0.5f;
};

} // namespace ttf::vr::rt
