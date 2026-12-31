#include "audio_haptics.h"
#include <windows.h>
#include <mmsystem.h>
#include <atomic>
#include <mutex>
#include <stdexcept>
#include <thread>

namespace ttf::vr::rt {
namespace {
using namespace std::chrono_literals;

struct Sound {
    unsigned ms;
    float bodyHz, ringHz, body, ring, noise;
};

// Two damped resonances and a short burst of contact noise per strike.
constexpr Sound sounds[] = {
    {18,  910, 4250, .22f, .24f, .23f},
    {12, 1580, 5530, .14f, .18f, .14f},
    {28,  390, 2100, .30f, .18f, .25f},
    {40,  140, 1310, .38f, .16f, .22f},
    {22,  300,  810, .10f, .05f, .08f},
    {20, 1620, 2420, .10f, .03f, .01f},
    {70,  740, 1110, .09f, .04f, .00f}
};
static_assert(std::size(sounds) == size_t(Foley::Count));

std::vector<int16_t> synthesize(Foley id) {
    const auto& s = sounds[size_t(id)];
    constexpr auto rate = AudioHapticsEngine::sampleRate;
    std::vector<int16_t> pcm((rate * s.ms + 500) / 1000);
    uint32_t seed = 19779;
    for (size_t i = 0; i < pcm.size(); ++i) {
        seed = 1664525u * seed + 1013904223u;
        const float noise = float(seed >> 8) / 8388608.f - 1.f;
        const float t = float(i) / rate;
        auto strike = [&](float seconds) {
            const float phase = 2 * kPi * seconds;
            const float decay = seconds * 1000 / float(s.ms);
            return s.body * std::sin(phase * s.bodyHz) * std::exp(-4 * decay)
                 + s.ring * std::sin(phase * s.ringHz) * std::exp(-10 * decay)
                 + s.noise * noise * std::exp(-1050 * seconds);
        };
        float sample = strike(t);
        // Lever hits its stop after the spring breaks over.
        if (id == Foley::ToggleSnap && t >= .008f) sample += .8f * strike(t - .008f);
        const float attack = id == Foley::WarningChime ? .003f : .00012f;
        sample *= std::min(1.f, t / attack) * std::min(1.f, float(pcm.size() - 1 - i) / 64.f);
        if (!std::isfinite(sample) || std::abs(sample) >= 1.f)
            throw std::runtime_error("Invalid synthesized cockpit sample");
        pcm[i] = int16_t(std::lround(sample * 32767));
    }
    return pcm;
}

struct Mixer {
    std::array<std::span<const int16_t>, 16> voices{};
    size_t next{};

    void start(std::span<const int16_t> clip) {
        for (auto& voice : voices) {
            if (voice.empty()) {
                voice = clip;
                return;
            }
        }
        voices[next++ % voices.size()] = clip;
    }

    bool mix(std::span<int16_t> block) {
        if (std::ranges::all_of(voices, [](auto v) { return v.empty(); })) return false;
        for (auto& sample : block) {
            int sum = 0;
            for (auto& voice : voices) {
                if (voice.empty()) continue;
                sum += voice.front();
                voice = voice.subspan(1);
            }
            // Linear for quiet signals, asymptotic to +/-32000 for busy mixes.
            const int excess = std::max(0, std::abs(sum) - 24000);
            const int peak = 24000 + int(8000LL * excess / (8000 + excess));
            sample = int16_t(std::clamp(sum, -peak, peak));
        }
        return true;
    }
};
} // namespace

struct AudioHapticsEngine::Output {
    struct Block {
        WAVEHDR header{};
        int16_t samples[220]{};
    };
    std::array<Block, 4> blocks{};
    HANDLE wake = CreateEventW(nullptr, FALSE, FALSE, nullptr);
    HWAVEOUT device{};
    Mixer mixer;
    std::mutex mutex;
    std::thread worker;
    std::atomic_bool stopping{};

    bool open() {
        WAVEFORMATEX format{WAVE_FORMAT_PCM, 1, sampleRate, sampleRate * 2, 2, 16, 0};
        if (!wake || waveOutOpen(&device, WAVE_MAPPER, &format, reinterpret_cast<DWORD_PTR>(wake),
                                 0, CALLBACK_EVENT) != MMSYSERR_NOERROR) return false;
        for (auto& block : blocks) {
            auto& h = block.header;
            h.lpData = reinterpret_cast<char*>(block.samples);
            h.dwBufferLength = sizeof(block.samples);
            if (waveOutPrepareHeader(device, &h, sizeof(h)) != MMSYSERR_NOERROR) return false;
        }
        worker = std::thread([this] { pump(); });
        return true;
    }

    void pump() {
        size_t next = 0;
        while (WaitForSingleObject(wake, INFINITE) == WAIT_OBJECT_0 && !stopping) {
            // Both new voices and completed WinMM buffers signal the same event.
            while (!stopping) {
                auto& block = blocks[next];
                auto& h = block.header;
                if (h.dwFlags & WHDR_INQUEUE) break;
                {
                    std::lock_guard lock(mutex);
                    if (!mixer.mix(block.samples)) break;
                }
                if (waveOutWrite(device, &h, sizeof(h)) != MMSYSERR_NOERROR) return;
                next = (next + 1) % blocks.size();
            }
        }
    }

    ~Output() {
        if (worker.joinable()) {
            stopping = true;
            SetEvent(wake);
            worker.join();
        }
        if (device) {
            waveOutReset(device);
            for (auto& block : blocks) {
                auto& h = block.header;
                if (h.dwFlags & WHDR_PREPARED) waveOutUnprepareHeader(device, &h, sizeof(h));
            }
            waveOutClose(device);
        }
        if (wake) CloseHandle(wake);
    }
};

AudioHapticsEngine::AudioHapticsEngine() = default;
AudioHapticsEngine::~AudioHapticsEngine() = default;

void AudioHapticsEngine::init(bool muted) {
    output_.reset();
    previousFlags_ = 0;
    nextWarning_ = nextRumble_ = {};
    for (size_t i = 0; i < clips_.size(); ++i) clips_[i] = synthesize(Foley(i));
    setMuted(muted);
}

void AudioHapticsEngine::setMuted(bool muted) {
    if (muted) output_.reset();
    else if (!output_) {
        auto out = std::make_unique<Output>();
        if (out->open()) output_ = std::move(out);
    }
}

std::span<const int16_t> AudioHapticsEngine::clip(Foley sound) const {
    return clips_.at(size_t(sound));
}

void AudioHapticsEngine::play(std::span<const Foley> cues) {
    if (!output_ || cues.empty()) return;
    {
        std::lock_guard lock(output_->mutex);
        for (auto sound : cues) output_->mixer.start(clip(sound));
    }
    SetEvent(output_->wake);
}

void AudioHapticsEngine::dispatchControlHaptics(std::span<const HapticEvent> controls) {
    for (const auto& event : controls) {
        const auto emit = [&](Foley sound, float amplitude, float duration, float hz) {
            frame_.sounds.push_back(sound);
            frame_.pulses.push_back({event.isRightHand, event.cue, amplitude, duration, hz});
        };
        switch (event.cue) {
        case HapticCue::ButtonHover: emit(Foley::LaserClick, .07f, .010f, 110); break;
        case HapticCue::ButtonPress: emit(Foley::SwitchClickDown, .44f, .024f, 180); break;
        case HapticCue::ButtonRelease: emit(Foley::SwitchClickUp, .16f, .014f, 230); break;
        case HapticCue::StickGrab: emit(Foley::StickGrab, .45f, .035f, 105); break;
        case HapticCue::ThrottleGrab: emit(Foley::ToggleSnap, .40f, .035f, 120); break;
        case HapticCue::AfterburnerDetent:
            if (event.amplitude > 0 && event.amplitude < .5f)
                emit(Foley::ThrottleDetent, .30f, .018f, 100);
            else emit(Foley::ThrottleDetent, .80f, .030f, 90);
            break;
        case HapticCue::MenuLaserClick: emit(Foley::LaserClick, .40f, .025f, 180); break;
        case HapticCue::WeaponFire: emit(Foley::ToggleSnap, .45f, .035f, 140); break;
        case HapticCue::HullImpact: emit(Foley::WarningChime, .55f, .060f, 210); break;
        case HapticCue::None: break;
        }
    }
}

void AudioHapticsEngine::updateTelemetryHaptics(const GameToVrState& game, Clock::time_point now) {
    using namespace TelemetryFlags;
    const uint32_t rising = game.flags & ~previousFlags_;
    previousFlags_ = game.flags;
    const auto both = [&](HapticCue cue, float amplitude, float duration, float hz) {
        for (bool right : {false, true})
            frame_.pulses.push_back({right, cue, amplitude, duration, hz});
    };
    const float boost = std::isfinite(game.boostIntensity) ? std::clamp(game.boostIntensity, 0.f, 1.f) : 0.f;
    if (!(game.flags & Afterburner) && boost <= .25f) {
        nextRumble_ = {};
    } else if (now >= nextRumble_) {
        both(HapticCue::AfterburnerDetent, .14f + .14f * boost, .090f, 60);
        nextRumble_ = now + 120ms;
    }

    constexpr auto urgent = HullWarning | IncomingMissile;
    if (rising & (urgent | ShieldWarning)) frame_.sounds.push_back(Foley::WarningChime);
    if (rising & ShieldWarning) both(HapticCue::HullImpact, .35f, .045f, 170);
    if (rising & WeaponFiredPulse) both(HapticCue::WeaponFire, .45f, .035f, 140);
    if ((game.flags & urgent) && ((rising & urgent) || now >= nextWarning_)) {
        both(HapticCue::HullImpact, .55f, .060f, 210);
        nextWarning_ = now + 360ms;
    }
}

const AudioHapticsEngine::Frame& AudioHapticsEngine::update(
    std::span<const HapticEvent> controls, const GameToVrState& game, Clock::time_point now) {
    frame_.pulses.clear();
    frame_.sounds.clear();
    dispatchControlHaptics(controls);
    updateTelemetryHaptics(game, now);
    // OpenXR replaces an existing pulse on the same hand. Submit strongest last.
    std::ranges::sort(frame_.pulses, {}, &HapticEvent::amplitude);
    return frame_;
}

} // namespace ttf::vr::rt

#ifdef TTF_AUDIO_HAPTICS_TEST
#include <cstdio>
#include <limits>

int main() try {
    using namespace ttf::vr;
    using namespace ttf::vr::rt;
    using namespace std::chrono_literals;
    using enum HapticCue;
    using namespace TelemetryFlags;
    auto check = [](bool ok, const char* message) {
        if (!ok) throw std::runtime_error(message);
    };
    AudioHapticsEngine engine;
    engine.init(true);
    constexpr unsigned counts[]{794, 529, 1235, 1764, 970, 882, 3087};
    static_assert(std::size(counts) == size_t(Foley::Count));
    for (size_t i = 0; i < std::size(counts); ++i) {
        const auto pcm = engine.clip(Foley(i));
        check(pcm.size() == counts[i], "PCM duration");
        check(pcm.front() == 0 && pcm.back() == 0, "PCM endpoints");
        double energy = 0;
        for (auto sample : pcm) {
            check(std::abs(int(sample)) < 32767, "PCM clipping");
            energy += double(sample) * sample;
        }
        check(std::sqrt(energy / double(pcm.size())) > 10, "Silent PCM");
    }
    Mixer mixer;
    for (size_t i = 0; i < mixer.voices.size(); ++i) mixer.start(engine.clip(Foley::ThrottleDetent));
    int16_t block[220]{};
    int peak = 0;
    for (int i = 0; i < 9; ++i) {
        check(mixer.mix(block), "Short mix");
        for (int sample : block) peak = std::max(peak, std::abs(sample));
    }
    check(peak > 24000 && peak < 32000 && !mixer.mix(block), "Overlapping voice limiter or drain");

    AudioHapticsEngine::Clock::time_point now{};
    GameToVrState game{};
    const auto verify = [&](const HapticEvent& event, bool right, HapticCue cue, float amp, float sec, float hz) {
        check(event.isRightHand == right && event.cue == cue, "Hand or cue");
        check(std::abs(event.amplitude - amp) < .00001f && event.durationSec == sec &&
              event.frequencyHz == hz, "Pulse tuning");
    };
    const auto control = [&](HapticCue cue, Foley sound, float amp, float sec, float hz) {
        for (bool right : {false, true}) {
            const HapticEvent input{right, cue, amp};
            const auto& frame = engine.update({&input, 1}, game, now);
            check(frame.pulses.size() == 1 && frame.sounds == std::vector{sound}, "Control mapping");
            verify(frame.pulses.front(), right, cue, amp, sec, hz);
            engine.play(frame.sounds);
        }
    };
    control(ButtonHover, Foley::LaserClick, .07f, .010f, 110);
    control(ButtonPress, Foley::SwitchClickDown, .44f, .024f, 180);
    control(ButtonRelease, Foley::SwitchClickUp, .16f, .014f, 230);
    control(StickGrab, Foley::StickGrab, .45f, .035f, 105);
    control(ThrottleGrab, Foley::ToggleSnap, .40f, .035f, 120);
    control(AfterburnerDetent, Foley::ThrottleDetent, .80f, .030f, 90);
    control(AfterburnerDetent, Foley::ThrottleDetent, .30f, .018f, 100);
    control(MenuLaserClick, Foley::LaserClick, .40f, .025f, 180);
    control(WeaponFire, Foley::ToggleSnap, .45f, .035f, 140);
    control(HullImpact, Foley::WarningChime, .55f, .060f, 210);

    const auto quiet = [&] {
        const HapticEvent none{};
        const auto& frame = engine.update({&none, 1}, game, now);
        check(frame.pulses.empty() && frame.sounds.empty(), "Unexpected retrigger");
    };
    const auto dual = [&](HapticCue cue, float amp, float sec, float hz, bool chime = false) {
        const auto& frame = engine.update({}, game, now);
        check(frame.pulses.size() == 2, "Expected dual pulse");
        check(chime ? frame.sounds == std::vector{Foley::WarningChime} : frame.sounds.empty(), "Warning edge");
        verify(frame.pulses[0], !frame.pulses[1].isRightHand, cue, amp, sec, hz);
        verify(frame.pulses[1], !frame.pulses[0].isRightHand, cue, amp, sec, hz);
    };
    quiet();
    for (int cycle = 0; cycle < 2; ++cycle) {
        game.flags = WeaponFiredPulse;
        dual(WeaponFire, .45f, .035f, 140);
        quiet();
        game.flags = ShieldWarning;
        dual(HullImpact, .35f, .045f, 170, true);
        quiet();
        game.flags = HullWarning;
        dual(HullImpact, .55f, .060f, 210, true);
        now += 359ms;
        quiet();
        now += 1ms;
        dual(HullImpact, .55f, .060f, 210);
        game.flags |= IncomingMissile;
        dual(HullImpact, .55f, .060f, 210, true);
        game.flags = IncomingMissile;
        quiet();
        now += 360ms;
        dual(HullImpact, .55f, .060f, 210);
        game.flags = 0;
        quiet();
    }
    game.boostIntensity = .25f;
    quiet();
    game.boostIntensity = .5f;
    dual(AfterburnerDetent, .21f, .090f, 60);
    now += 119ms;
    quiet();
    now += 1ms;
    game.boostIntensity = 2.f;
    dual(AfterburnerDetent, .28f, .090f, 60);
    game.boostIntensity = std::numeric_limits<float>::quiet_NaN();
    quiet();
    game.flags = Afterburner;
    dual(AfterburnerDetent, .14f, .090f, 60);
    now += 2s;
    game.flags |= HullWarning | ShieldWarning | WeaponFiredPulse | IncomingMissile;
    const HapticEvent inputs[]{{true, ButtonPress}, {false, ButtonRelease}};
    const auto& combined = engine.update(inputs, game, now);
    check(combined.pulses.size() == 10 && combined.pulses.back().amplitude == .55f &&
          combined.sounds == std::vector{Foley::SwitchClickDown, Foley::SwitchClickUp, Foley::WarningChime},
          "Combined telemetry and controls");
    quiet();
    std::puts("7 PCM clips, overlapping playback mix, controls and telemetry passed");
    return 0;
} catch (const std::exception& ex) {
    std::fprintf(stderr, "Audio/haptics test failed: %s\n", ex.what());
    return 1;
}
#endif
