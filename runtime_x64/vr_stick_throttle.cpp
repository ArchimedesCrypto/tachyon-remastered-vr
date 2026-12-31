#include "vr_stick_throttle.h"

namespace ttf::vr::rt {
namespace {

constexpr uint64_t bit(ActionBit action) noexcept {
    return uint64_t{1} << static_cast<uint32_t>(action);
}

Quat stickRotation(const CockpitAnimState& anim) noexcept {
    // Match the pivot transform in GltfCockpit::updateWorld.
    const auto pitch = quatFromAxisAngle({1, 0, 0}, anim.stickPitchRad);
    const auto roll = quatFromAxisAngle({0, 0, -1}, anim.stickRollRad);
    const auto yaw = quatFromAxisAngle({0, 1, 0}, anim.stickYawRad);
    return multiply(multiply(pitch, roll), yaw);
}

Vec3 wristRotationVector(Quat delta) noexcept {
    // Shortest-arc quaternion logarithm, in radians. Projecting this vector
    // onto local axes avoids the singularities of Euler angle extraction.
    delta = normalize(delta);
    const Vec3 v{delta.x, delta.y, delta.z};
    const float s = length(v);
    if (s < 1e-7f) return {};
    const float angle = 2.0f * std::atan2(s, std::abs(delta.w));
    return v * (std::copysign(angle, delta.w) / s);
}

float applyDeadzoneExpo(float angle, float limit, const StickThrottleConfig& cfg) noexcept {
    if (limit <= 0.0f) return 0.0f;
    const float magnitude = std::min(std::abs(angle) / limit, 1.0f);
    const float deadzone = std::clamp(cfg.stickDeadzone, 0.0f, 1.0f);
    if (magnitude <= deadzone) return 0.0f;
    const float travel = (magnitude - deadzone) / (1.0f - deadzone);
    return std::copysign(std::pow(travel, std::max(cfg.stickExpo, 0.01f)), angle);
}

struct Grabs {
    int stick = -1;
    int throttle = -1;
};

Grabs chooseGrabs(const HandPose hands[2], Grabs held, const Vec3& stick, const Vec3& throttle,
                  bool validRail, const StickThrottleConfig& cfg) noexcept {
    // Keep existing grabs. For overlapping grab radii, maximize the number
    // of occupied controls, then minimize total reach. Prefer right stick on ties.
    Grabs best = held;
    int bestCount = -1;
    float bestDistance = 0.0f;
    const auto eligible = [&](int i) {
        return hands[i].tracked && hands[i].grip >= cfg.gripEngageThreshold;
    };
    for (int s : {1, 0, -1}) {
        if (held.stick >= 0 && s != held.stick) continue;
        const float ds = s < 0 ? 0.0f : length(hands[s].position - stick);
        if (s >= 0 && held.stick < 0 && (!eligible(s) || ds > cfg.grabRadiusMeters)) continue;
        for (int t : {0, 1, -1}) {
            if (t >= 0 && t == s) continue;
            if (held.throttle >= 0 && t != held.throttle) continue;
            const float dt = t < 0 ? 0.0f : length(hands[t].position - throttle);
            if (t >= 0 && held.throttle < 0 && (!validRail || !eligible(t) || dt > cfg.grabRadiusMeters)) continue;
            const int count = (s >= 0) + (t >= 0);
            if (count > bestCount || (count == bestCount && ds + dt < bestDistance)) {
                best = {s, t};
                bestCount = count;
                bestDistance = ds + dt;
            }
        }
    }
    return best;
}

} // namespace

void VrStickThrottle::setConfig(const StickThrottleConfig& cfg) noexcept { cfg_ = cfg; }
const StickThrottleConfig& VrStickThrottle::config() const noexcept { return cfg_; }
ControlMode VrStickThrottle::controlMode() const noexcept { return mode_; }

void VrStickThrottle::setControlMode(ControlMode mode) noexcept {
    mode_ = mode;
    if (mode == ControlMode::HotasOnly) reset();
}

void VrStickThrottle::reset() noexcept {
    stickHand_ = throttleHand_ = -1;
    grabNeutralRot_ = {};
    stickAxes_ = {};
    previousButtons_ = 0;
    vrThrottleEngaged_ = pastDetent_ = false;
    throttle_ = 0.5f;
}

StickThrottleOutput VrStickThrottle::update(
    float dtSeconds, const HandPose hands[2],
    const Vec3& stickPivotPos, const Vec3& stickRestGripPos,
    const Vec3& throttleRailStart, const Vec3& throttleRailEnd,
    CockpitAnimState& anim) noexcept {
    StickThrottleOutput out{};
    out.snappedHands[0] = hands[0];
    out.snappedHands[1] = hands[1];
    out.throttle = std::clamp(anim.throttleNorm, 0.0f, 1.0f);
    if (mode_ == ControlMode::HotasOnly) return out;

    const auto released = [&](int i) {
        return i >= 0 && (!hands[i].tracked || hands[i].grip < cfg_.gripReleaseThreshold);
    };
    const Vec3 rail = throttleRailEnd - throttleRailStart;
    const float railLength = length(rail);
    const bool validRail = railLength > 1e-6f;
    if (released(stickHand_)) {
        stickHand_ = -1;
        previousButtons_ = 0;
    }
    if (released(throttleHand_) || !validRail) throttleHand_ = -1;
    if (!vrThrottleEngaged_) {
        throttle_ = out.throttle;
        pastDetent_ = throttle_ > cfg_.throttleDetentNorm;
    }

    const Vec3 arm = stickRestGripPos - stickPivotPos;
    const Grabs grabs = chooseGrabs(hands, {stickHand_, throttleHand_},
        stickPivotPos + rotateVec(stickRotation(anim), arm),
        throttleRailStart + rail * throttle_, validRail, cfg_);
    // At most two grabs and one detent crossing per update.
    const auto haptic = [&](int hand, HapticCue cue, float amplitude, float seconds) {
        out.haptics[out.hapticCount++] = {hand == 1, cue, amplitude, seconds};
    };
    if (stickHand_ < 0 && grabs.stick >= 0) {
        stickHand_ = grabs.stick;
        grabNeutralRot_ = normalize(hands[stickHand_].orientation);
        haptic(stickHand_, HapticCue::StickGrab, 0.45f, 0.035f);
    }
    if (throttleHand_ < 0 && grabs.throttle >= 0) {
        throttleHand_ = grabs.throttle;
        vrThrottleEngaged_ = true;
        haptic(throttleHand_, HapticCue::ThrottleGrab, 0.40f, 0.035f);
    }

    const float pitchLimit = cfg_.stickMaxPitchDeg * kDegToRad;
    const float rollLimit = cfg_.stickMaxRollDeg * kDegToRad;
    const float yawLimit = cfg_.stickMaxYawDeg * kDegToRad;
    if (stickHand_ >= 0) {
        out.stickGrabbed = true;
        out.stickHandIsRight = stickHand_ == 1;
        const auto& hand = hands[stickHand_];
        const Vec3 rotation = wristRotationVector(multiply(conjugate(grabNeutralRot_), hand.orientation));
        stickAxes_ = {applyDeadzoneExpo(rotation.x, pitchLimit, cfg_),
                      applyDeadzoneExpo(-rotation.z, rollLimit, cfg_),
                      applyDeadzoneExpo(rotation.y, yawLimit, cfg_)};

        uint64_t buttons = 0;
        if (hand.trigger >= 0.5f) buttons |= bit(ActionBit::FirePrimary);
        if (hand.primaryButton) buttons |= bit(ActionBit::FireSecondary);
        if (hand.secondaryButton || hand.thumbstickClick) buttons |= bit(ActionBit::TargetReticle);
        out.actionsPulse = buttons & ~previousButtons_;
        out.actionsHeld = buttons & ~bit(ActionBit::TargetReticle);
        previousButtons_ = buttons;
        if (std::abs(hand.thumbstick.x) > 0.35f) {
            out.slideX = std::clamp(hand.thumbstick.x, -1.0f, 1.0f);
            out.axisOverrideMask |= AxisOverrideMask::SlideX;
            out.actionsHeld |= bit(out.slideX < 0.0f ? ActionBit::SlideLeft : ActionBit::SlideRight);
        }
    } else {
        const float decay = std::exp(-std::max(0.0f, dtSeconds) * std::max(0.0f, cfg_.stickSpringReturnRate));
        stickAxes_ = stickAxes_ * decay;
        if (length(stickAxes_) < 0.005f) stickAxes_ = {};
    }

    out.pitch = stickAxes_.x;
    out.roll = stickAxes_.y;
    out.yaw = stickAxes_.z;
    if (out.stickGrabbed || dot(stickAxes_, stickAxes_) > 0.0f) {
        out.axisOverrideMask |= AxisOverrideMask::Pitch | AxisOverrideMask::Roll | AxisOverrideMask::Yaw;
    }
    anim.stickPitchRad = out.pitch * pitchLimit;
    anim.stickRollRad = out.roll * rollLimit;
    anim.stickYawRad = out.yaw * yawLimit;
    if (out.stickGrabbed) {
        const Quat rotation = stickRotation(anim);
        out.handSnapped[stickHand_] = true;
        out.snappedHands[stickHand_].position = stickPivotPos + rotateVec(rotation, arm);
        out.snappedHands[stickHand_].orientation = normalize(multiply(rotation, grabNeutralRot_));
    }

    if (throttleHand_ >= 0) {
        out.throttleGrabbed = true;
        out.throttleHandIsRight = throttleHand_ == 1;
        const auto& hand = hands[throttleHand_];
        const float projection = dot(hand.position - throttleRailStart, rail / railLength) / railLength;
        const float detent = cfg_.throttleDetentNorm;
        const float shelfEnd = detent + cfg_.throttleDetentBand;
        float raw = std::clamp(projection, 0.0f, 1.0f);
        // Projecting a point constructed on a diagonal rail can shift an
        // exact threshold by a few floating-point units in either direction.
        for (float boundary : {detent, shelfEnd, cfg_.throttleAfterburnerOn}) {
            if (std::abs(raw - boundary) < 1e-6f) raw = boundary;
        }
        // Forward travel stalls on the shelf, then catches up to the hand.
        // Free travel on the return stroke prevents repeated clicks in the band.
        if (!pastDetent_ && raw > shelfEnd) {
            pastDetent_ = true;
            haptic(throttleHand_, HapticCue::AfterburnerDetent, 0.80f, 0.030f);
        } else if (pastDetent_ && raw < detent) {
            pastDetent_ = false;
            haptic(throttleHand_, HapticCue::AfterburnerDetent, 0.30f, 0.018f);
        }
        throttle_ = pastDetent_ ? raw : std::min(raw, detent);
        out.handSnapped[throttleHand_] = true;
        out.snappedHands[throttleHand_].position = throttleRailStart + rail * throttle_;
        out.afterburnerActive = hand.primaryButton || hand.trigger >= 0.5f;
    }
    if (vrThrottleEngaged_ || mode_ == ControlMode::VrHands) {
        out.axisOverrideMask |= AxisOverrideMask::Throttle;
        out.throttle = anim.throttleNorm = throttle_;
        out.afterburnerActive |= throttle_ >= cfg_.throttleAfterburnerOn;
        if (out.afterburnerActive) out.actionsHeld |= bit(ActionBit::Afterburner);
    }
    return out;
}

} // namespace ttf::vr::rt
