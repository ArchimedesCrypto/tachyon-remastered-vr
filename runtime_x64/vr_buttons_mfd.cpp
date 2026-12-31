#include "vr_buttons_mfd.h"
#include "gltf_cockpit.h"

#include <algorithm>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <stdexcept>
#include <string_view>
#include <nlohmann/json.hpp>

namespace ttf::vr::rt {
namespace {

// Validate both fields so a remap cannot silently send a different IPC bit.
constexpr std::string_view actionNames[] = {
    "FirePrimary", "FireSecondary", "Afterburner", "MatchSpeed", "TargetNearest",
    "TargetReticle", "TargetHostile", "CyclePrimary", "CycleSecondary", "Chaff",
    "Autopilot", "Comms", "NavMap", "SlideLeft", "SlideRight", "SlideUp", "SlideDown",
    "RecenterVr", "CycleComfortMode", "PauseMenu", "ReverseThrust", "FullThrottle",
    "ZeroThrottle", "TargetNext", "TargetPrev"
};
static_assert(std::size(actionNames) == static_cast<size_t>(ActionBit::TargetPrev) + 1);

// Pattern shader in viewport_screen.cpp, excluding the two-pixel outer fringe.
constexpr UvRect panel(float x, float y) noexcept {
    return {(x - 126) / 1280, (y - 74) / 720, (x + 126) / 1280, (y + 74) / 720};
}

float falloff(float distance, float inner, float outer) noexcept {
    if (distance <= inner) return 1;
    if (distance >= outer) return 0;
    const float t = (outer - distance) / (outer - inner);
    return t * t * (3 - 2 * t);
}

void emit(ButtonsMfdOutput& out, HapticEvent event) noexcept {
    if (out.hapticCount < out.haptics.size()) out.haptics[out.hapticCount++] = event;
}

} // namespace

VrButtonsMfd::VrButtonsMfd()
    : bindings_{{
        {ActionBit::Afterburner, Kind::Momentary},
        {ActionBit::MatchSpeed, Kind::Momentary},
        {ActionBit::TargetNearest, Kind::Momentary},
        {ActionBit::TargetReticle, Kind::Momentary},
        {ActionBit::CyclePrimary, Kind::Momentary},
        {ActionBit::CycleSecondary, Kind::Momentary},
        {ActionBit::Chaff, Kind::Momentary},
        {ActionBit::Autopilot, Kind::Toggle},
        {ActionBit::Comms, Kind::Toggle},
        {ActionBit::NavMap, Kind::Toggle},
        {ActionBit::RecenterVr, Kind::Local},
        {ActionBit::CycleComfortMode, Kind::Local}
    }} {}

bool VrButtonsMfd::loadActionMap(const std::wstring& jsonPath, std::string& outError) {
    outError.clear();
    try {
        std::ifstream file{std::filesystem::path(jsonPath)};
        if (!file) throw std::runtime_error("Cannot open cockpit action map");
        const auto root = nlohmann::json::parse(file);
        const auto& actions = root.at("actions").get_ref<const nlohmann::json::array_t&>();
        decltype(bindings_) next{};
        std::array<bool, kCockpitButtonNames.size()> seen{};
        for (const auto& entry : actions) {
            if (!entry.contains("cockpitNode") || entry.at("cockpitNode").is_null()) continue;
            const auto& node = entry.at("cockpitNode").get_ref<const std::string&>();
            if (!node.starts_with("BTN_")) continue;
            const auto it = std::find(kCockpitButtonNames.begin(), kCockpitButtonNames.end(), node);
            if (it == kCockpitButtonNames.end()) throw std::runtime_error("Unknown button " + node);
            const auto i = static_cast<size_t>(it - kCockpitButtonNames.begin());
            if (seen[i]) throw std::runtime_error("Duplicate binding for " + node);
            seen[i] = true;

            const auto& bit = entry.at("bit");
            const auto& name = entry.at("actionBit").get_ref<const std::string&>();
            if (!bit.is_number_unsigned() || bit >= std::size(actionNames) ||
                actionNames[bit.get<size_t>()] != name)
                throw std::runtime_error("Invalid action bit for " + node);
            const auto action = static_cast<ActionBit>(bit.get<uint32_t>());
            const auto& type = entry.at("type");
            Kind kind;
            if (type == "momentary") kind = Kind::Momentary;
            else if (type == "toggle") kind = Kind::Toggle;
            else if (type == "vr_local") kind = Kind::Local;
            else throw std::runtime_error("Invalid action type for " + node);
            const bool local = action == ActionBit::RecenterVr || action == ActionBit::CycleComfortMode;
            if (local != (kind == Kind::Local)) throw std::runtime_error("Invalid local binding for " + node);
            next[i] = {action, kind};
        }
        for (size_t i = 0; i < seen.size(); ++i) {
            if (!seen[i]) throw std::runtime_error(std::string("Missing binding for ") + kCockpitButtonNames[i]);
        }
        bindings_ = next;
        reset();
        return true;
    } catch (const std::exception& e) {
        outError = e.what();
        return false;
    }
}

void VrButtonsMfd::setConfig(const ButtonPokeConfig& cfg) noexcept {
    cfg_ = cfg;
}

void VrButtonsMfd::reset() noexcept {
    states_ = {};
}

bool VrButtonsMfd::isValidUvRect(const UvRect& r) noexcept {
    constexpr float minArea = 0.0001f;
    return 0 <= r.u0 && r.u0 < r.u1 && r.u1 <= 1 &&
           0 <= r.v0 && r.v0 < r.v1 && r.v1 <= 1 &&
           (r.u1 - r.u0) * (r.v1 - r.v0) >= minArea;
}

std::array<UvRect, 4> VrButtonsMfd::resolveMfdUvs(const GameToVrState& t, bool hasLiveGameFeed) noexcept {
    if (hasLiveGameFeed) {
        const std::array live{t.mfdRadar, t.mfdTarget, t.mfdStatus, t.mfdComms};
        if (std::all_of(live.begin(), live.end(), isValidUvRect)) return live;
    }
    return {panel(152, 624), panel(1128, 624), panel(152, 96), panel(1128, 96)};
}

ButtonsMfdOutput VrButtonsMfd::update(
    float dtSeconds, const HandPose hands[2], const bool handBusy[2],
    const GltfCockpit& cockpit, const GameToVrState& telemetry,
    bool hasLiveGameFeed, CockpitAnimState& inOutAnim) noexcept {
    std::array<Vec3, 12> positions{}, normals{};
    for (size_t i = 0; i < positions.size(); ++i) {
        if (cockpit.getButtonWorldPos(static_cast<CockpitButtonId>(i), positions[i], normals[i])) {
            // getButtonWorldPos includes the previous frame's animated travel.
            positions[i] = positions[i] + normals[i] * states_[i].depth;
        }
    }
    return updateWithButtonPoses(dtSeconds, hands, handBusy, positions, normals,
                                 telemetry, hasLiveGameFeed, inOutAnim);
}

ButtonsMfdOutput VrButtonsMfd::updateWithButtonPoses(
    float dtSeconds, const HandPose hands[2], const bool handBusy[2],
    const std::array<Vec3, 12>& buttonPositions, const std::array<Vec3, 12>& buttonNormals,
    const GameToVrState& telemetry, bool hasLiveGameFeed, CockpitAnimState& inOutAnim) noexcept {
    ButtonsMfdOutput out{};
    out.mfdUvs = resolveMfdUvs(telemetry, hasLiveGameFeed);
    out.liveMfdsEnabled = true; // The renderer samples the pattern texture when offline.

    const float dt = std::max(0.f, dtSeconds);
    const float spring = std::exp(-80.f * dt);
    Vec3 tips[2]{};
    bool active[2]{}, hoverCue[2]{};
    for (int hand = 0; hand < 2; ++hand) {
        active[hand] = hands[hand].tracked && !handBusy[hand];
        if (active[hand]) {
            tips[hand] = hands[hand].position +
                rotateVec(hands[hand].orientation, {0, 0, -cfg_.fingertipForwardOffsetMeters});
        }
    }

    for (size_t i = 0; i < states_.size(); ++i) {
        auto& state = states_[i];
        const auto binding = bindings_[i];
        state.cooldown = std::max(0.0, state.cooldown - dt);
        const Vec3 normal = normalize(buttonNormals[i]);
        float glow = 0, depth = 0;
        for (int hand = 0; hand < 2; ++hand) {
            if (!active[hand] || dot(normal, normal) < .5f) {
                state.hovering[hand] = false;
                continue;
            }
            const Vec3 delta = tips[hand] - buttonPositions[i];
            const float h = dot(delta, normal);
            const float r = length(delta - normal * h);
            const float intensity = falloff(r, cfg_.buttonFaceRadiusMeters, cfg_.hoverRadiusMeters) *
                falloff(std::abs(h), h < 0 ? .020f : .030f, cfg_.hoverRadiusMeters);
            if (intensity > 0 && !state.hovering[hand]) hoverCue[hand] = true;
            state.hovering[hand] = intensity > 0;
            glow = std::max(glow, intensity);

            if (r <= cfg_.buttonFaceRadiusMeters && h <= .004f && h >= -.025f) {
                const float travel = std::min(.004f - h, cfg_.maxPressDepthMeters);
                if (travel > depth) {
                    depth = travel;
                    if (travel >= cfg_.releaseDepthMeters) state.rightHand = hand == 1;
                }
            }
        }

        // Use physical contact for switching. Only the visible return is damped.
        state.depth = depth > 0 ? depth : state.depth * spring;
        const uint64_t mask = uint64_t{1} << static_cast<uint32_t>(binding.action);
        if (state.pressed && depth < cfg_.releaseDepthMeters) {
            state.pressed = false;
            state.cooldown = cfg_.debounceSeconds;
            emit(out, {state.rightHand, HapticCue::ButtonRelease, .16f, .014f, 130.f});
        } else if (!state.pressed && state.cooldown <= 0 && depth >= cfg_.actuateDepthMeters) {
            state.pressed = true;
            emit(out, {state.rightHand, HapticCue::ButtonPress, .44f, .024f, 180.f});
            if (binding.kind == Kind::Local) {
                if (binding.action == ActionBit::RecenterVr) out.recenterRequested = true;
                else out.cycleComfortRequested = true;
            } else {
                out.actionsPulse |= mask;
                if (binding.kind == Kind::Toggle) state.latched = !state.latched;
            }
        }
        if (state.pressed && binding.kind == Kind::Momentary) out.actionsHeld |= mask;
        inOutAnim.buttonPressDepthMeters[i] = state.depth;
        inOutAnim.buttonHoverGlow[i] = state.latched ? .22f + .78f * glow : glow;
    }
    // Neighboring hover zones can overlap. Reserve event capacity for clicks first.
    for (int hand = 0; hand < 2; ++hand) {
        if (hoverCue[hand]) emit(out, {hand == 1, HapticCue::ButtonHover, .07f, .012f, 110.f});
    }
    return out;
}

} // namespace ttf::vr::rt
