#pragma once
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <cstdint>
#include "ttf_vr_ipc.h"

namespace ttf::vr::bridge {

struct FrameObservation {
    HWND hwnd = nullptr;
    uint32_t width = 0;
    uint32_t height = 0;
    uint32_t frameIndex = 0;
    bool isFullscreen = false;
    const char* activePakHint = nullptr;
    uint64_t textureTagHint = 0;
    uint32_t textureWidth = 0;
    uint32_t textureHeight = 0;
    bool textureBlended = false;
    bool has3dFlightDraws = false;
    bool hasHudInstrumentDraws = false;
    bool hasStarbaseMenuDraws = false;
    bool isPaused = false;
    float canopyShakeX = 0.0f;
    float canopyShakeY = 0.0f;
    float canopyRollRate = 0.0f;
    float boostSignal = 0.0f;
    float throttleSignal = 0.5f;
    float speedSignal = 0.0f;
    uint32_t telemetryFlags = 0;
};

class StateProbe {
public:
    void reset();
    static ShipId shipFromPakName(const char* pakName) noexcept;
    static ShipId shipFromMaterialTag(uint64_t fnv1aTag, uint32_t width, uint32_t height, bool blended) noexcept;
    void observeFrame(const FrameObservation& obs, const VrToGameInput& vrInput, GameToVrState& outState);
    static void fillDefaultUvRects(ShipId ship, uint32_t frameW, uint32_t frameH,
                                   bool canopy2dSuppressed, GameToVrState& outState) noexcept;

private:
    ShipId ship_ = ShipId::None;
    GameMode mode_ = GameMode::Unknown;
    GameMode pending_ = GameMode::Unknown;
    unsigned consecutive_ = 0;
};

} // namespace ttf::vr::bridge
