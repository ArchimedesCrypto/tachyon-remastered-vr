#include "vr_controls.h"
#include "gltf_cockpit.h"

#include <format>
#include <utility>

namespace ttf::vr::rt {
namespace {

constexpr float triggerClick = 0.55f;

template<class Output>
void appendHaptics(VrControls::FrameResult& result, const Output& source) {
    for (uint32_t i = 0; i < source.hapticCount && i < source.haptics.size() &&
                         result.hapticCount < result.haptics.size(); ++i) {
        result.haptics[result.hapticCount++] = source.haptics[i];
    }
}

} // namespace

LaserHit VrControls::intersectCurvedScreen(const Vec3& rayOrigin, const Vec3& rayDir,
                                          float radius, float arcDeg, float height,
                                          float centerY) noexcept {
    if (!(radius > 0 && arcDeg > 0 && height > 0) ||
        !std::isfinite(radius) || !std::isfinite(arcDeg) || !std::isfinite(height)) return {};

    // Solve a*t^2 + 2*b*t + c = 0 in the horizontal plane. A ray starting
    // outside the cylinder can pass through its back before reaching the screen.
    const double x = rayOrigin.x, z = rayOrigin.z, dx = rayDir.x, dz = rayDir.z;
    const double a = dx*dx + dz*dz;
    const double b = x*dx + z*dz;
    const double c = x*x + z*z - double(radius)*radius;
    const double disc = b*b - a*c;
    if (!(a > 0 && disc >= 0) || !std::isfinite(disc)) return {};
    const double root = std::sqrt(disc);
    const double arc = arcDeg * kDegToRad;
    for (double t : {(-b-root)/a, (-b+root)/a}) {
        if (!(t > 0)) continue;
        const Vec3 p{float(x+t*dx), float(rayOrigin.y+t*rayDir.y), float(z+t*dz)};
        if (!(p.z < 0)) continue;
        const float u = float(0.5 + std::atan2(double(p.x), -double(p.z))/arc);
        const float v = 0.5f - (p.y-centerY)/height;
        // Allow float roundoff at the four inclusive mesh boundaries.
        constexpr float eps = 1e-6f;
        if (!(u >= -eps && u <= 1+eps && v >= -eps && v <= 1+eps)) continue;
        return {true, p, {std::clamp(u, 0.f, 1.f), std::clamp(v, 0.f, 1.f)}, length(p-rayOrigin)};
    }
    return {};
}

void VrControls::updateLaser(float dt, const HandPose hands[2], ViewportRenderState& viewport,
                             FrameResult& result) {
    const int index = hands[1].tracked ? 1 : 0;
    const auto& hand = hands[index];
    const float radius = viewport.starbaseDistanceMeters;
    const float arc = viewport.starbaseArcDegrees;
    const float height = viewport.starbaseHeightMeters;
    const Vec3 direction = rotateVec(normalize(hand.orientation), {0, 0, -1});
    const LaserHit hit = intersectCurvedScreen(hand.position, direction, radius, arc, height);
    if (!hand.tracked || !hit.hit) {
        laserHand_ = -1;
        return;
    }

    if (laserHand_ != index) {
        laserHand_ = index;
        laserUv_ = hit.uv;
        laserButtons_ = 0;
    } else {
        // Slow small movements during a squeeze, but catch up on deliberate sweeps.
        const float du = hit.uv.x - laserUv_.x, dv = hit.uv.y - laserUv_.y;
        const float motion = std::min(1.f, std::hypot(du, dv) / 0.12f);
        const float rate = std::lerp(hand.trigger > 0.15f ? 5.f : 24.f, 85.f, motion);
        const float gain = 1.f - std::exp(-rate*dt);
        laserUv_.x += gain*du;
        laserUv_.y += gain*dv;
    }

    // Reproject the filtered cursor using ViewportScreen::updateMesh so the
    // visible beam terminates at exactly the UV sent to the game.
    const float angle = (laserUv_.x - 0.5f)*arc*kDegToRad;
    viewport.laserActive = true;
    viewport.laserOrigin = hand.position;
    viewport.laserHitPoint = {radius*std::sin(angle), (0.5f-laserUv_.y)*height, -radius*std::cos(angle)};
    viewport.laserUv = laserUv_;
    auto& input = result.input;
    input.mouseActive = 1;
    input.mouseNormX = laserUv_.x;
    input.mouseNormY = laserUv_.y;
    input.mouseButtons = (hand.trigger >= triggerClick ? 1u : 0u) |
                         (hand.secondaryButton || hand.grip >= 0.65f ? 2u : 0u);
    if (input.mouseButtons & ~laserButtons_) {
        result.haptics[result.hapticCount++] = {index == 1, HapticCue::MenuLaserClick, 0.4f, 0.025f, 180.f};
    }
    laserButtons_ = input.mouseButtons;
}

std::vector<std::string> CalibrationMenuState::describeOverlayLines(const rt::ComfortPreset& preset) const {
    if (!open) return {};
    std::string name = preset.name;
    if (name == "ultra_comfort") name = "Ultra Comfort";
    else if (name == "balanced_pod") name = "Balanced Pod";
    else if (name == "immersion") name = "Immersion";
    const char* mode = controlMode == rt::ControlMode::Hybrid ? "Hybrid" :
                       controlMode == rt::ControlMode::VrHands ? "VR Hands" : "HOTAS Only";
    std::vector<std::string> lines{
        "  Recenter seat",
        "  Comfort preset  " + name,
        std::format("  Screen distance  {:.2f} m", preset.screenDistanceMeters),
        std::format("  Screen curvature  {:.0f} deg", preset.screenArcDegrees),
        std::format("  Control mode  {}", mode)
    };
    if (selectedIndex < lines.size()) lines[selectedIndex][0] = '>';
    return lines;
}

void VrControls::toggleCalibrationMenu() noexcept {
    menu_.open = !menu_.open;
    togglePending_ = !togglePending_;
    repeatDirection_ = 0;
}

void VrControls::updateMenu(float dt, const HandPose hands[2], VrLocalControlEvents& events) {
    if (hands[0].menuButton && !menuButtonDown_) toggleCalibrationMenu();
    menuButtonDown_ = hands[0].menuButton;
    events.toggleCalibrationMenu = std::exchange(togglePending_, false);
    const bool down = hands[0].primaryButton || hands[1].primaryButton ||
                      hands[0].trigger >= triggerClick || hands[1].trigger >= triggerClick;
    const bool click = down && !activateDown_;
    activateDown_ = down;
    // A held selection must not fire a weapon or click through on dismissal.
    const bool released = !down && hands[0].trigger < 0.5f && hands[1].trigger < 0.5f;
    waitForRelease_ = !released && (menu_.open || waitForRelease_);
    if (!menu_.open) return;

    // Either stick can navigate. Use just the dominant axis so a diagonal
    // movement cannot both change rows and edit the new row.
    Vec2 stick = hands[0].thumbstick;
    const Vec2 right = hands[1].thumbstick;
    if (std::hypot(right.x, right.y) > std::hypot(stick.x, stick.y)) stick = right;
    const bool vertical = std::abs(stick.y) >= std::abs(stick.x);
    const float axis = vertical ? -stick.y : stick.x;
    const int direction = (axis > 0 ? 1 : -1) * (vertical ? 2 : 1);
    int step = 0;
    if (std::abs(axis) < 0.35f) {
        repeatDirection_ = 0;
    } else if (std::abs(axis) >= 0.6f) {
        repeatSeconds_ -= dt;
        if (repeatDirection_ != direction || repeatSeconds_ <= 0) {
            repeatSeconds_ = repeatDirection_ == direction ? 0.12f : 0.38f;
            repeatDirection_ = direction;
            step = axis > 0 ? 1 : -1;
        }
    }
    using Menu = CalibrationMenuState;
    if (vertical && step) {
        menu_.selectedIndex = uint32_t((int(menu_.selectedIndex) + int(Menu::Count) + step) % int(Menu::Count));
        return;
    }
    if (!click && !step) return;
    if (!step) step = 1;
    switch (menu_.selectedIndex) {
    case Menu::RecenterSeat:
        events.recenterRequested = click;
        break;
    case Menu::ComfortPreset:
        events.cycleComfortRequested = true;
        break;
    case Menu::ScreenDistance:
        events.screenDistanceDeltaMeters = 0.05f * float(step);
        break;
    case Menu::ScreenCurvature:
        events.screenArcDeltaDegrees = 5.f * float(step);
        break;
    case Menu::ControlMode:
        setControlMode(static_cast<ControlMode>((int(controlMode()) + 3 + step) % 3));
        events.controlModeChanged = true;
        events.newControlMode = controlMode();
        break;
    }
}

bool VrControls::init(const std::wstring& actionMapJsonPath, std::string& outError) {
    reset();
    return buttons_.loadActionMap(actionMapJsonPath, outError);
}

void VrControls::reset() {
    stick_.reset();
    buttons_.reset();
    menu_ = {};
    menu_.controlMode = stick_.controlMode();
    menuButtonDown_ = togglePending_ = activateDown_ = waitForRelease_ = flightActive_ = false;
    repeatDirection_ = 0;
    laserHand_ = -1;
}

void VrControls::setControlMode(ControlMode mode) noexcept {
    stick_.setControlMode(mode);
    menu_.controlMode = stick_.controlMode();
}

ControlMode VrControls::controlMode() const noexcept { return stick_.controlMode(); }

const CalibrationMenuState& VrControls::calibrationMenu() const noexcept { return menu_; }

VrControls::FrameResult VrControls::update(float dtSeconds, uint32_t frameSeq, uint64_t qpcTimestamp,
                                          uint32_t runtimePid, const HandPose rawHands[2],
                                          const GltfCockpit& cockpit, const GameToVrState& telemetry,
                                          bool hasLiveGameFeed, ViewportRenderState& viewport,
                                          CockpitAnimState& anim) {
    FrameResult result{};
    auto& input = result.input;
    input.seq = frameSeq;
    input.qpcTimestamp = qpcTimestamp;
    input.runtimePid = runtimePid;
    input.vrActive = 1;
    result.renderedHands[0] = rawHands[0];
    result.renderedHands[1] = rawHands[1];
    viewport.laserActive = false;
    const float dt = std::isfinite(dtSeconds) ? std::max(0.f, dtSeconds) : 0.f;
    updateMenu(dt, rawHands, result.localEvents);
    const bool theater = viewport.theaterBlend > 0.5f;
    const bool calibrating = menu_.open || waitForRelease_;
    if (theater) {
        if (flightActive_) {
            stick_.reset();
            buttons_.reset();
            flightActive_ = false;
        }
        if (calibrating) laserHand_ = -1;
        else updateLaser(dt, rawHands, viewport, result);
    } else {
        input.requestedFlags = RequestedFlags::Suppress2dCanopy;
        laserHand_ = -1;
        flightActive_ = true;
        // During calibration, release grabs and pokes without losing the
        // throttle setting, latched button lights, or live instrument displays.
        const HandPose idle[2]{};
        const auto* hands = calibrating ? idle : rawHands;
        Vec3 pivot{}, grip{}, start{}, end{};
        StickThrottleOutput flight{};
        if (cockpit.getStickRestPose(pivot, grip) && cockpit.getThrottleRail(start, end)) {
            flight = stick_.update(dt, hands, pivot, grip, start, end, anim);
        } else {
            stick_.reset();
        }
        const auto panel = buttons_.update(dt, hands, flight.handSnapped, cockpit,
                                           telemetry, hasLiveGameFeed, anim);
        result.mfdUvs = panel.mfdUvs;
        result.liveMfdsEnabled = panel.liveMfdsEnabled;
        if (calibrating) return result;
        for (int i = 0; i < 2; ++i) {
            if (flight.handSnapped[i]) result.renderedHands[i] = flight.snappedHands[i];
        }
        input.pitch = flight.pitch;
        input.roll = flight.roll;
        input.yaw = flight.yaw;
        input.throttle = flight.throttle;
        input.slideX = flight.slideX;
        input.slideY = flight.slideY;
        input.axisOverrideMask = flight.axisOverrideMask;
        input.actionButtonsHeld = flight.actionsHeld | panel.actionsHeld;
        input.actionButtonsPulse = flight.actionsPulse | panel.actionsPulse;
        result.localEvents.recenterRequested = panel.recenterRequested;
        result.localEvents.cycleComfortRequested = panel.cycleComfortRequested;
        appendHaptics(result, flight);
        appendHaptics(result, panel);
    }
    clampInput(input);
    return result;
}

} // namespace ttf::vr::rt
