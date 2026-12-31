#pragma once

#include "vr_control_types.h"
#include <chrono>
#include <memory>
#include <span>
#include <vector>

namespace ttf::vr::rt {

enum class Foley {
    SwitchClickDown, SwitchClickUp, ToggleSnap, ThrottleDetent,
    StickGrab, LaserClick, WarningChime, Count
};

class AudioHapticsEngine {
public:
    using Clock = std::chrono::steady_clock;
    static constexpr unsigned sampleRate = 44100;
    struct Frame {
        std::vector<HapticEvent> pulses;
        std::vector<Foley> sounds;
    };

    AudioHapticsEngine();
    ~AudioHapticsEngine();
    void init(bool muted = false);
    void setMuted(bool muted);
    std::span<const int16_t> clip(Foley sound) const;

    // Device-independent. The returned queues remain valid until the next update.
    const Frame& update(std::span<const HapticEvent> controls, const GameToVrState& game,
                        Clock::time_point now);
    void play(std::span<const Foley> sounds);

private:
    void dispatchControlHaptics(std::span<const HapticEvent> controls);
    void updateTelemetryHaptics(const GameToVrState& game, Clock::time_point now);

    Frame frame_;
    uint32_t previousFlags_{};
    Clock::time_point nextRumble_{}, nextWarning_{};
    std::array<std::vector<int16_t>, size_t(Foley::Count)> clips_;
    struct Output;
    std::unique_ptr<Output> output_;
};

} // namespace ttf::vr::rt
