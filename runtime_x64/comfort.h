#pragma once

#include "ttf_vr_ipc.h"
#include "vr_types.h"

namespace ttf::vr::rt {

class ComfortEngine {
public:
    ComfortEngine();
    bool loadPresets(const std::wstring& jsonPath, std::string& outError);
    bool setPresetByName(const std::string& name);
    const std::string& cyclePreset();
    const ComfortPreset& activePreset() const noexcept;

    void requestRecenter(const Vec3& currentHmdPos, const Quat& currentHmdRot);
    // Returns the HMD pose in seated space (local to world).
    Mat4 applySeatedRecenter(const Vec3& hmdPos, const Quat& hmdRot) const noexcept;
    void adjustScreenDistance(float deltaMeters);
    void adjustScreenArc(float deltaDegrees);
    ViewportRenderState update(float dtSeconds, GameMode mode, const GameToVrState& telemetry);

private:
    std::array<ComfortPreset, 3> presets_{};
    size_t active_ = 0;
    Vec3 origin_{};
    Quat inverseYaw_{};
    float theater_ = 0;
    float vignette_ = 0;
};

} // namespace ttf::vr::rt
