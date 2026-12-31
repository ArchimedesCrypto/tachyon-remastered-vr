#pragma once

#include <algorithm>
#include <atomic>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <type_traits>

namespace ttf::vr {
using std::int32_t;
using std::uint32_t;
using std::uint64_t;

inline constexpr const wchar_t* kShmName = L"Local\\TachyonRemasteredVR_SHM_V1";
inline constexpr const char* kShmNameUtf8 = "Local\\TachyonRemasteredVR_SHM_V1";
inline constexpr uint32_t kIpcMagic = 0x54565231u;
inline constexpr uint32_t kIpcVersion = 1u;

enum class ShipId : int32_t {
    None = -1,
    Orion = 0,      // ORN_VC.PAK   kite
    Mako = 1,       // WASPCPIT.PAK sable
    Phoenix = 2,    // PHOXCPIT.PAK phoenix
    Mace = 3,       // MACECPIT.PAK mace
    Warhammer = 4,  // WHCPIT.PAK   warhammer
    Poseidon = 5,   // CLAW_VC.PAK  poseidon
    Pegasus = 6,    // BL_CPIT.PAK  pegasus
    Archangel = 7,  // PEGAS_VC.PAK archangel
    Cutlass = 8,    // CUT_CAN.PAK  cutlass
    Battleaxe = 9,  // MHCPIT.PAK   battleaxe
    Claymore = 10,  // SCB_C.PAK    claymore
    Count = 11
};

enum class GameMode : uint32_t {
    Unknown = 0, Menu = 1, Starbase = 2, Briefing = 3, Intro = 4,
    Flight = 5, LaunchLand = 6, JumpTunnel = 7, Paused = 8
};

enum class CaptureMethod : uint32_t {
    None = 0, DxgiSharedHandle = 1, WgcWindow = 2, CpuStaging = 3
};

namespace TelemetryFlags {
inline constexpr uint32_t Afterburner = 1u << 0;
inline constexpr uint32_t HullWarning = 1u << 1;
inline constexpr uint32_t ShieldWarning = 1u << 2;
inline constexpr uint32_t TargetLocked = 1u << 3;
inline constexpr uint32_t WeaponFiredPulse = 1u << 4;
inline constexpr uint32_t Canopy2dSuppressed = 1u << 5;
inline constexpr uint32_t IncomingMissile = 1u << 6;
inline constexpr uint32_t InDockingBay = 1u << 7;
}

namespace AxisOverrideMask {
inline constexpr uint32_t Pitch = 1u << 0;
inline constexpr uint32_t Roll = 1u << 1;
inline constexpr uint32_t Yaw = 1u << 2;
inline constexpr uint32_t Throttle = 1u << 3;
inline constexpr uint32_t SlideX = 1u << 4;
inline constexpr uint32_t SlideY = 1u << 5;
}

namespace RequestedFlags {
inline constexpr uint32_t Suppress2dCanopy = 1u << 0;
inline constexpr uint32_t RequestRecenter = 1u << 1;
}

enum class ActionBit : uint32_t {
    FirePrimary = 0,
    FireSecondary = 1,
    Afterburner = 2,
    MatchSpeed = 3,
    TargetNearest = 4,
    TargetReticle = 5,
    TargetHostile = 6,
    CyclePrimary = 7,
    CycleSecondary = 8,
    Chaff = 9,
    Autopilot = 10,
    Comms = 11,
    NavMap = 12,
    SlideLeft = 13,
    SlideRight = 14,
    SlideUp = 15,
    SlideDown = 16,
    RecenterVr = 17,
    CycleComfortMode = 18,
    PauseMenu = 19,
    ReverseThrust = 20,
    FullThrottle = 21,
    ZeroThrottle = 22,
    TargetNext = 23,
    TargetPrev = 24,
};

#pragma pack(push, 8)
struct UvRect {
    float u0, v0, u1, v1;
};

struct GameToVrState {
    uint32_t frameCounter, gameMode;
    uint64_t qpcTimestamp;
    int32_t activeShipId;
    uint32_t captureMethod;
    uint64_t dxgiSharedHandle; // Zero-extend 32-bit handles.
    uint32_t texWidth, texHeight, dxgiFormat, gameHwnd;
    float throttleNorm, speedNorm, boostIntensity, shakeX, shakeY, rollRate;
    uint32_t flags, bridgePid;
    UvRect viewport, mfdRadar, mfdTarget, mfdStatus, mfdComms;
    uint32_t reserved[8];
};

struct VrToGameInput {
    uint32_t seq, vrActive;
    uint64_t qpcTimestamp;
    float pitch, roll, yaw, throttle, slideX, slideY;
    uint32_t axisOverrideMask, requestedFlags; // Unset axes pass through physical input.
    uint64_t actionButtonsHeld, actionButtonsPulse;
    uint32_t mouseActive, mouseButtons; // bit 0 left, bit 1 right
    float mouseNormX, mouseNormY;
    uint32_t runtimePid, reserved[7];
};

#ifdef _MSC_VER
#pragma warning(push)
#pragma warning(disable: 4324) // Intentional cache-line padding pinned below.
#endif
struct SharedMemoryBlock {
    uint32_t magic, version, structSize, headerReserved;
    alignas(64) volatile uint64_t gameToVrSeq;
    GameToVrState gameToVr;
    alignas(64) volatile uint64_t vrToGameSeq;
    VrToGameInput vrToGame;
};

#ifdef _MSC_VER
#pragma warning(pop)
#endif
#pragma pack(pop)

static_assert(alignof(SharedMemoryBlock) == 64);
static_assert(std::is_standard_layout_v<SharedMemoryBlock>);
static_assert(std::is_trivially_copyable_v<SharedMemoryBlock>);
static_assert(sizeof(UvRect) == 16);
static_assert(offsetof(UvRect, u0) == 0);
static_assert(offsetof(UvRect, v0) == 4);
static_assert(offsetof(UvRect, u1) == 8);
static_assert(offsetof(UvRect, v1) == 12);

static_assert(sizeof(GameToVrState) == 192);
static_assert(offsetof(GameToVrState, frameCounter) == 0);
static_assert(offsetof(GameToVrState, gameMode) == 4);
static_assert(offsetof(GameToVrState, qpcTimestamp) == 8);
static_assert(offsetof(GameToVrState, activeShipId) == 16);
static_assert(offsetof(GameToVrState, captureMethod) == 20);
static_assert(offsetof(GameToVrState, dxgiSharedHandle) == 24);
static_assert(offsetof(GameToVrState, texWidth) == 32);
static_assert(offsetof(GameToVrState, texHeight) == 36);
static_assert(offsetof(GameToVrState, dxgiFormat) == 40);
static_assert(offsetof(GameToVrState, gameHwnd) == 44);
static_assert(offsetof(GameToVrState, throttleNorm) == 48);
static_assert(offsetof(GameToVrState, speedNorm) == 52);
static_assert(offsetof(GameToVrState, boostIntensity) == 56);
static_assert(offsetof(GameToVrState, shakeX) == 60);
static_assert(offsetof(GameToVrState, shakeY) == 64);
static_assert(offsetof(GameToVrState, rollRate) == 68);
static_assert(offsetof(GameToVrState, flags) == 72);
static_assert(offsetof(GameToVrState, bridgePid) == 76);
static_assert(offsetof(GameToVrState, viewport) == 80);
static_assert(offsetof(GameToVrState, mfdRadar) == 96);
static_assert(offsetof(GameToVrState, mfdTarget) == 112);
static_assert(offsetof(GameToVrState, mfdStatus) == 128);
static_assert(offsetof(GameToVrState, mfdComms) == 144);
static_assert(offsetof(GameToVrState, reserved) == 160);

static_assert(sizeof(VrToGameInput) == 112);
static_assert(offsetof(VrToGameInput, seq) == 0);
static_assert(offsetof(VrToGameInput, vrActive) == 4);
static_assert(offsetof(VrToGameInput, qpcTimestamp) == 8);
static_assert(offsetof(VrToGameInput, pitch) == 16);
static_assert(offsetof(VrToGameInput, roll) == 20);
static_assert(offsetof(VrToGameInput, yaw) == 24);
static_assert(offsetof(VrToGameInput, throttle) == 28);
static_assert(offsetof(VrToGameInput, slideX) == 32);
static_assert(offsetof(VrToGameInput, slideY) == 36);
static_assert(offsetof(VrToGameInput, axisOverrideMask) == 40);
static_assert(offsetof(VrToGameInput, requestedFlags) == 44);
static_assert(offsetof(VrToGameInput, actionButtonsHeld) == 48);
static_assert(offsetof(VrToGameInput, actionButtonsPulse) == 56);
static_assert(offsetof(VrToGameInput, mouseActive) == 64);
static_assert(offsetof(VrToGameInput, mouseButtons) == 68);
static_assert(offsetof(VrToGameInput, mouseNormX) == 72);
static_assert(offsetof(VrToGameInput, mouseNormY) == 76);
static_assert(offsetof(VrToGameInput, runtimePid) == 80);
static_assert(offsetof(VrToGameInput, reserved) == 84);

static_assert(sizeof(SharedMemoryBlock) == 448);
static_assert(offsetof(SharedMemoryBlock, magic) == 0);
static_assert(offsetof(SharedMemoryBlock, version) == 4);
static_assert(offsetof(SharedMemoryBlock, structSize) == 8);
static_assert(offsetof(SharedMemoryBlock, headerReserved) == 12);
static_assert(offsetof(SharedMemoryBlock, gameToVrSeq) == 64);
static_assert(offsetof(SharedMemoryBlock, gameToVr) == 72);
static_assert(offsetof(SharedMemoryBlock, vrToGameSeq) == 320);
static_assert(offsetof(SharedMemoryBlock, vrToGame) == 328);

namespace detail {
// Use only lock-free scalar accesses. A library lock would be process-local,
// and a plain memcpy racing a writer would have undefined behavior.
template<bool Writing, typename T>
    requires std::is_arithmetic_v<T>
inline void transfer(T& dst, const T& src) noexcept {
    static_assert(std::atomic_ref<T>::is_always_lock_free);
    static_assert(std::atomic_ref<T>::required_alignment <= alignof(T));
    if constexpr (Writing) {
        std::atomic_ref<T>(dst).store(src, std::memory_order_relaxed);
    } else {
        dst = std::atomic_ref<const T>(src).load(std::memory_order_relaxed);
    }
}

template<bool Writing, std::size_t N>
inline void transfer(uint32_t (&dst)[N], const uint32_t (&src)[N]) noexcept {
    for (std::size_t i = 0; i < N; ++i) transfer<Writing>(dst[i], src[i]);
}

template<bool Writing>
inline void transfer(UvRect& dst, const UvRect& src) noexcept {
    transfer<Writing>(dst.u0, src.u0);
    transfer<Writing>(dst.v0, src.v0);
    transfer<Writing>(dst.u1, src.u1);
    transfer<Writing>(dst.v1, src.v1);
}

template<bool Writing>
inline void transfer(GameToVrState& dst, const GameToVrState& src) noexcept {
    transfer<Writing>(dst.frameCounter, src.frameCounter);
    transfer<Writing>(dst.gameMode, src.gameMode);
    transfer<Writing>(dst.qpcTimestamp, src.qpcTimestamp);
    transfer<Writing>(dst.activeShipId, src.activeShipId);
    transfer<Writing>(dst.captureMethod, src.captureMethod);
    transfer<Writing>(dst.dxgiSharedHandle, src.dxgiSharedHandle);
    transfer<Writing>(dst.texWidth, src.texWidth);
    transfer<Writing>(dst.texHeight, src.texHeight);
    transfer<Writing>(dst.dxgiFormat, src.dxgiFormat);
    transfer<Writing>(dst.gameHwnd, src.gameHwnd);
    transfer<Writing>(dst.throttleNorm, src.throttleNorm);
    transfer<Writing>(dst.speedNorm, src.speedNorm);
    transfer<Writing>(dst.boostIntensity, src.boostIntensity);
    transfer<Writing>(dst.shakeX, src.shakeX);
    transfer<Writing>(dst.shakeY, src.shakeY);
    transfer<Writing>(dst.rollRate, src.rollRate);
    transfer<Writing>(dst.flags, src.flags);
    transfer<Writing>(dst.bridgePid, src.bridgePid);
    transfer<Writing>(dst.viewport, src.viewport);
    transfer<Writing>(dst.mfdRadar, src.mfdRadar);
    transfer<Writing>(dst.mfdTarget, src.mfdTarget);
    transfer<Writing>(dst.mfdStatus, src.mfdStatus);
    transfer<Writing>(dst.mfdComms, src.mfdComms);
    transfer<Writing>(dst.reserved, src.reserved);
}

template<bool Writing>
inline void transfer(VrToGameInput& dst, const VrToGameInput& src) noexcept {
    transfer<Writing>(dst.seq, src.seq);
    transfer<Writing>(dst.vrActive, src.vrActive);
    transfer<Writing>(dst.qpcTimestamp, src.qpcTimestamp);
    transfer<Writing>(dst.pitch, src.pitch);
    transfer<Writing>(dst.roll, src.roll);
    transfer<Writing>(dst.yaw, src.yaw);
    transfer<Writing>(dst.throttle, src.throttle);
    transfer<Writing>(dst.slideX, src.slideX);
    transfer<Writing>(dst.slideY, src.slideY);
    transfer<Writing>(dst.axisOverrideMask, src.axisOverrideMask);
    transfer<Writing>(dst.requestedFlags, src.requestedFlags);
    transfer<Writing>(dst.actionButtonsHeld, src.actionButtonsHeld);
    transfer<Writing>(dst.actionButtonsPulse, src.actionButtonsPulse);
    transfer<Writing>(dst.mouseActive, src.mouseActive);
    transfer<Writing>(dst.mouseButtons, src.mouseButtons);
    transfer<Writing>(dst.mouseNormX, src.mouseNormX);
    transfer<Writing>(dst.mouseNormY, src.mouseNormY);
    transfer<Writing>(dst.runtimePid, src.runtimePid);
    transfer<Writing>(dst.reserved, src.reserved);
}

// Exactly one writer per direction. Both peers map read/write, since an
// atomic 64-bit load on x86 may use a compare-exchange instruction.
template<typename T>
inline void publish(volatile uint64_t& counter, T& slot, const T& value) noexcept {
    std::atomic_ref<uint64_t> seq(const_cast<uint64_t&>(counter));
    const auto start = seq.load(std::memory_order_relaxed);
    seq.store(start + 1, std::memory_order_relaxed);
    std::atomic_thread_fence(std::memory_order_release);
    transfer<true>(slot, value);
    seq.store(start + 2, std::memory_order_release);
}

// One bounded attempt. On contention retain the caller's previous snapshot.
template<typename T>
inline bool snapshot(const volatile uint64_t& counter, const T& slot, T& out) noexcept {
    std::atomic_ref<const uint64_t> seq(const_cast<const uint64_t&>(counter));
    const auto before = seq.load(std::memory_order_acquire);
    if (before & 1u) return false;
    T candidate;
    transfer<false>(candidate, slot);
    std::atomic_thread_fence(std::memory_order_acquire);
    if (seq.load(std::memory_order_relaxed) != before) return false;
    out = candidate;
    return true;
}
} // namespace detail

// Optional producer-side normalization. Transport preserves exact wire values.
inline void clampInput(VrToGameInput& input) noexcept {
    const auto axis = [](float value, float low = -1.0f) {
        return std::isfinite(value) ? std::clamp(value, low, 1.0f) : 0.0f;
    };
    input.pitch = axis(input.pitch);
    input.roll = axis(input.roll);
    input.yaw = axis(input.yaw);
    input.throttle = axis(input.throttle, 0.0f);
    input.slideX = axis(input.slideX);
    input.slideY = axis(input.slideY);
    input.mouseNormX = axis(input.mouseNormX, 0.0f);
    input.mouseNormY = axis(input.mouseNormY, 0.0f);
}

// Initialize the header and zero both sequences before sharing the mapping.
// Pass process-local payloads to these functions, never the mapped slots.
inline void writeGameToVr(SharedMemoryBlock& block, const GameToVrState& value) noexcept {
    detail::publish(block.gameToVrSeq, block.gameToVr, value);
}

inline bool readGameToVr(const SharedMemoryBlock& block, GameToVrState& out) noexcept {
    return detail::snapshot(block.gameToVrSeq, block.gameToVr, out);
}

inline void writeVrToGame(SharedMemoryBlock& block, const VrToGameInput& value) noexcept {
    detail::publish(block.vrToGameSeq, block.vrToGame, value);
}

inline bool readVrToGame(const SharedMemoryBlock& block, VrToGameInput& out) noexcept {
    return detail::snapshot(block.vrToGameSeq, block.vrToGame, out);
}
} // namespace ttf::vr
