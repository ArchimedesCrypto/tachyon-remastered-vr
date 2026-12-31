#include "ttf_vr_ipc.h"
#include <windows.h>

#include <charconv>
#include <cstdio>
#include <cstring>
#include <limits>
#include <new>
#include <stdexcept>
#include <string>
#include <string_view>

namespace {
using namespace ttf::vr;
constexpr auto arch = sizeof(void*) == 4 ? "x86" : "x64";

// Keep test coordination outside the wire ABI. Zero-filled by CreateFileMapping.
struct TestMapping {
    SharedMemoryBlock block;
    uint32_t ready;
    uint32_t acknowledged;
    uint32_t padding[14];
};

struct Mapping {
    HANDLE handle{};
    TestMapping* view{};
    ~Mapping() {
        if (view) UnmapViewOfFile(view);
        if (handle) CloseHandle(handle);
    }
};

void require(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

void waitForPeer(ULONGLONG deadline) {
    require(GetTickCount64() < deadline, "peer timed out");
    SwitchToThread();
}

uint64_t pattern(uint32_t n) {
    return (~static_cast<uint64_t>(n) << 32) | n;
}

GameToVrState gameFrame(uint32_t n) {
    const float t = (n % 257) / 256.0f;
    GameToVrState g{};
    g.frameCounter = n;
    g.gameMode = n % 9;
    g.qpcTimestamp = pattern(n);
    g.activeShipId = static_cast<int32_t>((n - 1) % static_cast<uint32_t>(ShipId::Count));
    g.captureMethod = n % 4;
    g.dxgiSharedHandle = pattern(n ^ 0xabcdef01u);
    g.texWidth = 1920 + n;
    g.texHeight = 1080 + n;
    g.dxgiFormat = 28 + n % 2;
    g.gameHwnd = 0x80000000u | n;
    g.throttleNorm = t;
    g.speedNorm = 1 - t;
    g.boostIntensity = t / 2;
    g.shakeX = -t;
    g.shakeY = t - 1;
    g.rollRate = 2 * t - 1;
    g.flags = n & 255;
    g.bridgePid = 3000 + n;
    g.viewport = {0, 0, 1, 1};
    g.mfdRadar = {0, t / 4, t, 1};
    g.mfdTarget = {t / 4, 0, 1, t};
    g.mfdStatus = {0, 0, t / 2, t};
    g.mfdComms = {t / 2, t / 4, 1, 1};
    for (uint32_t i = 0; i < 8; ++i) g.reserved[i] = n ^ (0xf00d0000u + i);
    return g;
}

VrToGameInput inputFrame(uint32_t n) {
    const float t = (n % 129) / 128.0f;
    VrToGameInput v{};
    v.seq = n;
    v.vrActive = n & 1;
    v.qpcTimestamp = pattern(~n);
    v.pitch = 1 - 2 * t;
    v.roll = -t;
    v.yaw = 2 * t - 1;
    v.throttle = t;
    v.slideX = t / 2;
    v.slideY = -t / 2;
    v.axisOverrideMask = n & 63;
    v.requestedFlags = n & 3;
    v.actionButtonsHeld = pattern(n + 7);
    v.actionButtonsPulse = pattern(n ^ 0xaaaaaaaa);
    v.mouseActive = (n >> 1) & 1;
    v.mouseButtons = (n >> 2) & 3;
    v.mouseNormX = 1 - t;
    v.mouseNormY = t / 4;
    v.runtimePid = 7000 + n;
    for (uint32_t i = 0; i < 7; ++i) v.reserved[i] = ~n + i;
    return v;
}

void publishFrame(SharedMemoryBlock& b, uint32_t n) {
    writeGameToVr(b, gameFrame(n));
    writeVrToGame(b, inputFrame(n));
}

// Payloads contain no padding (see the field offsets in ttf_vr_ipc.h).
// Validate even repeated frames while the other process starts its next write.
bool verifyFrame(const SharedMemoryBlock& b, uint32_t n) {
    GameToVrState g{};
    VrToGameInput v{};
    const bool gotGame = readGameToVr(b, g);
    const bool gotInput = readVrToGame(b, v);
    if (gotGame) {
        const auto expected = g.frameCounter ? gameFrame(g.frameCounter) : GameToVrState{};
        require(g.frameCounter >= n - 1 && g.frameCounter <= n &&
                std::memcmp(&g, &expected, sizeof(g)) == 0, "torn or unexpected game snapshot");
    }
    if (gotInput) {
        const auto expected = v.seq ? inputFrame(v.seq) : VrToGameInput{};
        require(v.seq >= n - 1 && v.seq <= n &&
                std::memcmp(&v, &expected, sizeof(v)) == 0, "torn or unexpected input snapshot");
    }
    return gotGame && gotInput && g.frameCounter == n && v.seq == n;
}

void selfTest(SharedMemoryBlock& b, uint32_t count) {
    VrToGameInput input{};
    input.pitch = -2;
    input.roll = 2;
    input.yaw = std::numeric_limits<float>::quiet_NaN();
    input.throttle = -1;
    input.slideX = 3;
    input.slideY = -3;
    input.mouseNormX = -0.5f;
    input.mouseNormY = 1.5f;
    clampInput(input);
    require(input.pitch == -1 && input.roll == 1 && input.yaw == 0 && input.throttle == 0 &&
            input.slideX == 1 && input.slideY == -1 && input.mouseNormX == 0 &&
            input.mouseNormY == 1 && input.axisOverrideMask == 0, "clamp failed");

    GameToVrState game{};
    game.frameCounter = input.seq = 42;
    b.gameToVrSeq = 1;
    b.vrToGameSeq = 1;
    require(!readGameToVr(b, game) && !readVrToGame(b, input) &&
            game.frameCounter == 42 && input.seq == 42, "unstable read changed output");
    constexpr uint64_t start = 0xfffffffeu;
    b.gameToVrSeq = start;
    b.vrToGameSeq = start;
    for (uint32_t n = 1; n <= count; ++n) {
        publishFrame(b, n);
        require(verifyFrame(b, n), "self-test missed frame");
        require(b.gameToVrSeq == start + 2 * n && b.vrToGameSeq == start + 2 * n,
                "sequence mismatch");
    }
    std::printf("%s ABI sizes %zu/%zu/%zu/%zu, block offsets %zu/%zu/%zu/%zu\n", arch,
                sizeof(UvRect), sizeof(GameToVrState), sizeof(VrToGameInput), sizeof(b),
                offsetof(SharedMemoryBlock, gameToVrSeq), offsetof(SharedMemoryBlock, gameToVr),
                offsetof(SharedMemoryBlock, vrToGameSeq), offsetof(SharedMemoryBlock, vrToGame));
}

void run(std::string_view mode, const char* name, uint32_t count) {
    Mapping mapping;
    const bool reader = mode == "--reader";
    const auto deadline = GetTickCount64() + 30000;
    if (reader) {
        while (!(mapping.handle = OpenFileMappingA(FILE_MAP_ALL_ACCESS, FALSE, name))) {
            require(GetLastError() == ERROR_FILE_NOT_FOUND, "OpenFileMapping failed");
            waitForPeer(deadline);
            Sleep(1);
        }
    } else {
        mapping.handle = CreateFileMappingA(INVALID_HANDLE_VALUE, nullptr, PAGE_READWRITE,
                                            0, sizeof(TestMapping), name);
        require(mapping.handle && GetLastError() != ERROR_ALREADY_EXISTS, "cannot create unique mapping");
    }
    mapping.view = static_cast<TestMapping*>(
        MapViewOfFile(mapping.handle, FILE_MAP_ALL_ACCESS, 0, 0, sizeof(TestMapping)));
    require(mapping.view != nullptr, "MapViewOfFile failed");
    auto& shared = *::new (mapping.view) TestMapping;
    auto& b = shared.block;
    std::atomic_ref ready(shared.ready);
    std::atomic_ref ack(shared.acknowledged);
    if (reader) {
        while (!ready.load()) waitForPeer(deadline);
        require(ready.load() == count, "peer count mismatch");
    } else {
        b.magic = kIpcMagic;
        b.version = kIpcVersion;
        b.structSize = sizeof(b);
        ready.store(count);
    }
    require(b.magic == kIpcMagic && b.version == kIpcVersion && b.structSize == sizeof(b) &&
            b.headerReserved == 0, "header mismatch");

    if (mode == "--self-test") {
        selfTest(b, count);
    } else {
        for (uint32_t n = 1; n <= count; ++n) {
            const auto frameDeadline = GetTickCount64() + 30000;
            if (reader) {
                while (!verifyFrame(b, n)) waitForPeer(frameDeadline);
                ack.store(n);
            } else {
                publishFrame(b, n);
                while (ack.load() != n) waitForPeer(frameDeadline);
            }
        }
    }
    std::printf("%s %s PASS: %u pairs, 0 torn reads\n", arch, mode.data(), count);
}
} // namespace

int main(int argc, char** argv) {
    try {
        if (argc == 2 && std::string_view(argv[1]) == "--self-test") {
            const auto name = "Local\\TachyonVR_Test_" + std::to_string(GetCurrentProcessId());
            run(argv[1], name.c_str(), 1000);
        } else {
            require(argc == 5 && (std::string_view(argv[1]) == "--reader" ||
                    std::string_view(argv[1]) == "--writer") && std::string_view(argv[3]) == "--count",
                    "usage: --self-test | (--writer|--reader) <shmName> --count <N>");
            uint32_t count{};
            const auto end = argv[4] + std::strlen(argv[4]);
            const auto parsed = std::from_chars(argv[4], end, count);
            require(parsed.ec == std::errc{} && parsed.ptr == end && count && count < UINT32_MAX,
                    "invalid count");
            run(argv[1], argv[2], count);
        }
        return 0;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "%s FAIL: %s\n", arch, e.what());
        return 1;
    }
}
