#pragma once

#include "vr_control_types.h"

namespace ttf::vr::rt {

class GltfCockpit;

struct ButtonPokeConfig {
    float fingertipForwardOffsetMeters = 0.075f;
    float hoverRadiusMeters = 0.068f;
    float buttonFaceRadiusMeters = 0.024f;
    float maxPressDepthMeters = 0.006f;
    float actuateDepthMeters = 0.0042f;
    float releaseDepthMeters = 0.0020f;
    float debounceSeconds = 0.12f;
};

class VrButtonsMfd {
public:
    VrButtonsMfd();
    bool loadActionMap(const std::wstring& jsonPath, std::string& outError);
    void setConfig(const ButtonPokeConfig& cfg) noexcept;
    void reset() noexcept;

    // Left hand first. Gripping a flight control inhibits pokes for that hand.
    ButtonsMfdOutput update(
        float dtSeconds, const HandPose hands[2], const bool handBusy[2],
        const GltfCockpit& cockpit, const GameToVrState& telemetry,
        bool hasLiveGameFeed, CockpitAnimState& inOutAnim) noexcept;

    // Supply unpressed world-space positions and outward normals. Zero normals disable nodes.
    ButtonsMfdOutput updateWithButtonPoses(
        float dtSeconds, const HandPose hands[2], const bool handBusy[2],
        const std::array<Vec3, 12>& buttonPositions, const std::array<Vec3, 12>& buttonNormals,
        const GameToVrState& telemetry, bool hasLiveGameFeed, CockpitAnimState& inOutAnim) noexcept;

    static std::array<UvRect, 4> resolveMfdUvs(const GameToVrState& telemetry, bool hasLiveGameFeed) noexcept;
    static bool isValidUvRect(const UvRect& r) noexcept;

private:
    enum class Kind { Momentary, Toggle, Local };
    struct Binding {
        ActionBit action;
        Kind kind;
    };
    struct ButtonState {
        float depth = 0;
        double cooldown = 0; // Avoid accumulating float rounding over multiple frames.
        bool hovering[2] = {};
        bool pressed = false;
        bool latched = false;
        bool rightHand = false;
    };

    ButtonPokeConfig cfg_;
    std::array<Binding, kCockpitButtonNames.size()> bindings_;
    std::array<ButtonState, kCockpitButtonNames.size()> states_{};
};

} // namespace ttf::vr::rt
