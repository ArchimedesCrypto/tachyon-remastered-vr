#include "comfort.h"

#include <filesystem>
#include <fstream>
#include <nlohmann/json.hpp>

namespace ttf::vr::rt {
namespace {
float unit(float value) {
    return std::isfinite(value) ? std::clamp(value, 0.f, 1.f) : 0.f;
}

float readFloat(const nlohmann::json& config, const char* key, float low, float high) {
    const float value = config.at(key).get<float>();
    if (!std::isfinite(value) || value < low || value > high)
        throw std::runtime_error(std::string("Out of range: ") + key);
    return value;
}
} // namespace

ComfortEngine::ComfortEngine() {
    // ComfortPreset's field defaults supply ultra_comfort and the common theater settings.
    presets_[1] = {"balanced_pod", true, false, 1.12f, 2.15f, 108.f, 1.f, .18f, .12f, .35f};
    presets_[2] = {"immersion", true, false, 1.f, 2.35f, 118.f, 1.f, 0.f, 0.f, .65f};
}

bool ComfortEngine::loadPresets(const std::wstring& jsonPath, std::string& outError) {
    outError.clear();
    try {
        std::ifstream file{std::filesystem::path(jsonPath)};
        if (!file) throw std::runtime_error("Cannot open comfort presets");
        const auto config = nlohmann::json::parse(file);
        const auto initial = config.at("defaultPreset").get<std::string>();
        auto loaded = presets_;
        size_t selected = loaded.size();
        for (size_t i = 0; i < loaded.size(); ++i) {
            auto& p = loaded[i];
            if (initial == p.name) selected = i;
            const auto& j = config.at("presets").at(p.name);
            p.stationaryCockpit = j.at("stationaryCockpit").get<bool>();
            p.coupleHmdToGameCamera = false;
            p.screenDistanceMeters = readFloat(j, "screenDistanceMeters", .95f, 1.45f);
            p.screenWidthMeters = readFloat(j, "screenWidthMeters", .1f, 10.f);
            p.screenArcDegrees = readFloat(j, "screenArcDegrees", 85.f, 125.f);
            p.screenVerticalFovScale = readFloat(j, "screenVerticalFovScale", .1f, 4.f);
            p.vignetteOnRollStrength = readFloat(j, "vignetteOnRollStrength", 0, 1);
            p.vignetteOnBoostStrength = readFloat(j, "vignetteOnBoostStrength", 0, 1);
            p.cockpitShakeScale = readFloat(j, "cockpitShakeScale", 0, 1);
            p.starbaseScreenDistanceMeters = readFloat(j, "starbaseScreenDistanceMeters", .1f, 20.f);
            p.starbaseScreenArcDegrees = readFloat(j, "starbaseScreenArcDegrees", 1, 180);
        }
        if (selected == loaded.size()) throw std::runtime_error("Unknown default preset: " + initial);
        presets_ = std::move(loaded);
        active_ = selected;
        return true;
    } catch (const std::exception& e) {
        outError = e.what();
        return false;
    }
}

bool ComfortEngine::setPresetByName(const std::string& name) {
    for (size_t i = 0; i < presets_.size(); ++i) {
        if (presets_[i].name == name) {
            active_ = i;
            return true;
        }
    }
    return false;
}

const std::string& ComfortEngine::cyclePreset() {
    active_ = (active_ + 1) % presets_.size();
    return activePreset().name;
}

const ComfortPreset& ComfortEngine::activePreset() const noexcept {
    return presets_[active_];
}

void ComfortEngine::requestRecenter(const Vec3& currentHmdPos, const Quat& currentHmdRot) {
    origin_ = currentHmdPos;
    const auto forward = rotateVec(normalize(currentHmdRot), {0, 0, -1});
    // When looking straight up or down, retain the last well-defined heading.
    if (std::hypot(forward.x, forward.z) > 1e-4f)
        inverseYaw_ = quatFromAxisAngle({0, 1, 0}, std::atan2(forward.x, -forward.z));
}

Mat4 ComfortEngine::applySeatedRecenter(const Vec3& hmdPos, const Quat& hmdRot) const noexcept {
    return Mat4::trs(rotateVec(inverseYaw_, hmdPos - origin_), multiply(inverseYaw_, hmdRot), {1, 1, 1});
}

void ComfortEngine::adjustScreenDistance(float deltaMeters) {
    auto& d = presets_[active_].screenDistanceMeters;
    if (std::isfinite(deltaMeters)) d = std::clamp(d + deltaMeters, .95f, 1.45f);
}

void ComfortEngine::adjustScreenArc(float deltaDegrees) {
    auto& a = presets_[active_].screenArcDegrees;
    if (std::isfinite(deltaDegrees)) a = std::clamp(a + deltaDegrees, 85.f, 125.f);
}

ViewportRenderState ComfortEngine::update(float dtSeconds, GameMode mode, const GameToVrState& telemetry) {
    const auto& p = activePreset();
    const bool theater = mode == GameMode::Menu || mode == GameMode::Starbase ||
        mode == GameMode::Briefing || mode == GameMode::Intro || mode == GameMode::Paused;
    const float dt = std::isfinite(dtSeconds) ? std::max(dtSeconds, 0.f) : 0.f;
    theater_ = std::lerp(theater_, theater ? 1.f : 0.f, 1.f - std::exp(-6.f * dt));
    const float boost = (telemetry.flags & TelemetryFlags::Afterburner) ? 1.f : unit(telemetry.boostIntensity);
    const float target = theater ? 0.f : unit(unit(std::abs(telemetry.rollRate)) * p.vignetteOnRollStrength +
                                             boost * p.vignetteOnBoostStrength);
    const float rate = target > vignette_ ? 14.f : 5.f;
    vignette_ = std::lerp(vignette_, target, 1.f - std::exp(-rate * dt));

    ViewportRenderState state;
    state.isStarbaseTheater = theater;
    state.theaterBlend = theater_;
    state.screenDistanceMeters = p.screenDistanceMeters;
    state.screenWidthMeters = p.screenWidthMeters;
    state.screenHeightMeters = p.screenWidthMeters * (9.f / 16.f) * p.screenVerticalFovScale;
    state.screenArcDegrees = p.screenArcDegrees;
    state.starbaseDistanceMeters = p.starbaseScreenDistanceMeters;
    state.starbaseArcDegrees = p.starbaseScreenArcDegrees;
    state.vignetteStrength = vignette_;
    return state;
}

} // namespace ttf::vr::rt
