#pragma once

#include "vr_buttons_mfd.h"
#include "vr_stick_throttle.h"

#include <vector>

namespace ttf::vr::rt {

class GltfCockpit;

struct LaserHit {
    bool hit = false;
    Vec3 hitPoint = {};
    Vec2 uv = {0.5f, 0.5f};
    float distance = 0.0f;
};

struct CalibrationMenuState {
    enum Item : uint32_t {
        RecenterSeat, ComfortPreset, ScreenDistance, ScreenCurvature, ControlMode, Count
    };

    bool open = false;
    uint32_t selectedIndex = RecenterSeat;
    rt::ControlMode controlMode = rt::ControlMode::Hybrid;

    // Empty while closed. The selected row has a leading ">".
    std::vector<std::string> describeOverlayLines(const rt::ComfortPreset& preset) const;
};

class VrControls {
public:
    struct FrameResult {
        VrToGameInput input{};
        std::array<UvRect, 4> mfdUvs{};
        bool liveMfdsEnabled = false;
        VrLocalControlEvents localEvents{};
        HandPose renderedHands[2]{};
        std::array<HapticEvent, 8> haptics{};
        uint32_t hapticCount = 0;
    };

    static LaserHit intersectCurvedScreen(const Vec3& rayOrigin, const Vec3& rayDir,
                                         float radius, float arcDeg, float height,
                                         float centerY = 0.0f) noexcept;

    bool init(const std::wstring& actionMapJsonPath, std::string& outError);
    void reset();
    void setControlMode(ControlMode mode) noexcept;
    ControlMode controlMode() const noexcept;
    const CalibrationMenuState& calibrationMenu() const noexcept;
    void toggleCalibrationMenu() noexcept;

    FrameResult update(float dtSeconds, uint32_t frameSeq, uint64_t qpcTimestamp, uint32_t runtimePid,
                       const HandPose rawHands[2], const GltfCockpit& cockpit,
                       const GameToVrState& telemetry, bool hasLiveGameFeed,
                       ViewportRenderState& inOutViewport, CockpitAnimState& inOutAnim);

private:
    void updateLaser(float dt, const HandPose hands[2], ViewportRenderState& viewport, FrameResult& result);
    void updateMenu(float dt, const HandPose hands[2], VrLocalControlEvents& events);

    VrStickThrottle stick_;
    VrButtonsMfd buttons_;
    CalibrationMenuState menu_;
    bool menuButtonDown_ = false;
    bool togglePending_ = false;
    bool activateDown_ = false;
    bool waitForRelease_ = false;
    int repeatDirection_ = 0;
    float repeatSeconds_ = 0.0f;
    bool flightActive_ = false;
    int laserHand_ = -1;
    Vec2 laserUv_{};
    uint32_t laserButtons_ = 0;
};

} // namespace ttf::vr::rt
