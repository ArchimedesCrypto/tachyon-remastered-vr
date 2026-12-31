#include "state_probe.h"

#include <algorithm>
#include <cmath>
#include <string_view>

namespace ttf::vr::bridge {
namespace {
struct ShipNames {
    ShipId id;
    const char* cockpit;
    const char* hull;
    const char* slug;
    const char* alias;
};

// Retail cockpit names from pillars.h, player hulls from canopy::hintPlayerShip.
constexpr ShipNames names[] = {
    {ShipId::Orion,     "orn_vc",   "orion",    "kite",      "orion"},
    {ShipId::Mako,      "waspcpit", "wasp",     "sable",     "mako"},
    {ShipId::Phoenix,   "phoxcpit", "phoenix",  "phoenix",   "phx"},
    {ShipId::Mace,      "macecpit", "mace",     "mace",      ""},
    {ShipId::Warhammer, "whcpit",   "warhammr", "warhammer", ""},
    {ShipId::Poseidon,  "claw_vc",  "claw",     "poseidon",  ""},
    {ShipId::Pegasus,   "bl_cpit",  "blade",    "pegasus",   ""},
    {ShipId::Archangel, "pegas_vc", "pegasus",  "archangel", ""},
    {ShipId::Cutlass,   "cut_can",  "cutless",  "cutlass",   ""},
    {ShipId::Battleaxe, "mhcpit",   "mohawk",   "battleaxe", ""},
    {ShipId::Claymore,  "scb_c",    "scarab",   "claymore",  ""},
};

bool equalName(std::string_view name, std::string_view lower) noexcept {
    return std::equal(name.begin(), name.end(), lower.begin(), lower.end(), [](char a, char b) {
        return (a >= 'A' && a <= 'Z' ? a + ('a' - 'A') : a) == b;
    });
}

struct Material {
    ShipId ship;
    uint32_t width, height;
    bool blended;
    uint64_t tags[4]; // FNV-1a of the P8 mip, then up to three sector palette remaps.
};

// Data snapshot of tools/glide/pillars.h, canopy::inventory. Keep shared rows.
constexpr Material materials[] = {
    // ORN_VC.PAK
    {ShipId::Orion, 64, 64, false, {0x9e8ac1fefffd030bULL}}, // OCPTRIM
    {ShipId::Orion, 128, 32, false, {0xa4367f3576854516ULL, 0xc2bc939a6335788fULL}}, // OSPAN01
    {ShipId::Orion, 128, 64, false, {0x09c693774d79d9d9ULL, 0x3b7b330e3c967833ULL}}, // CORN61
    {ShipId::Orion, 64, 64, false, {0x41d64f008f9be6c4ULL, 0xbeb82d9bc38fdf88ULL}}, // OCPTRIM2
    {ShipId::Orion, 256, 128, true, {0x1bcf39b6f4399943ULL, 0xd74377f194bdcc74ULL}}, // CORN65
    // WASPCPIT.PAK
    {ShipId::Mako, 64, 64, false, {0x7a274029181759d9ULL, 0x5cd73a6e81131feeULL, 0xcec4763246bcaa48ULL}}, // OCPWALL
    {ShipId::Mako, 32, 32, false, {0x1e27f185a142e0c0ULL, 0x27630ea646c2e55cULL, 0x2b0c454ac7f94cc0ULL}}, // OPODTOPH
    {ShipId::Mako, 64, 128, false, {0x603610d7db382b87ULL, 0xbd4178af573bf0fbULL, 0xdaf67c3e8b2fd003ULL}}, // OCPITPAN
    {ShipId::Mako, 64, 32, false, {0x89d3b9aa64951a51ULL, 0x428964c75ce9e7caULL, 0x8cea21bca59a7b12ULL}}, // OCPEDGE
    {ShipId::Mako, 64, 64, false, {0xb812df04b351e2c7ULL, 0x59441b912c960657ULL, 0x5e7cb380f57bad81ULL, 0xc6fd54dec6ffb899ULL}}, // OBSEMTLH
    {ShipId::Mako, 64, 64, true, {0xc6e6683b63ddb32eULL, 0xee84a318a20132f1ULL}}, // OCPGLAS
    {ShipId::Mako, 32, 128, true, {0x37da304ce35ed488ULL, 0x2eedb1f8a5b58433ULL, 0xc1deaccce16adf77ULL}}, // OTOPGLAS
    // PHOXCPIT.PAK
    {ShipId::Phoenix, 64, 64, false, {0x9e8ac1fefffd030bULL}}, // OCPTRIM
    {ShipId::Phoenix, 64, 64, false, {0x41d64f008f9be6c4ULL, 0xbeb82d9bc38fdf88ULL}}, // OCPTRIM2
    {ShipId::Phoenix, 64, 64, false, {0xa1cd62c9532e7f29ULL, 0x1ed2506eb2481378ULL}}, // OCPTRIM3
    {ShipId::Phoenix, 128, 32, false, {0x2b9c227dabb71c27ULL, 0xba6aa662983f5bd6ULL}}, // OSPAN01
    {ShipId::Phoenix, 64, 32, false, {0x7da57975a534ff4dULL}}, // OCWAL01
    {ShipId::Phoenix, 64, 64, false, {0x523e95144789cc61ULL}}, // OCPTRIM4
    {ShipId::Phoenix, 256, 256, true, {0xe222dd448b8ba169ULL, 0x1fa168a40994936aULL}}, // OCPGLAS
    // MACECPIT.PAK
    {ShipId::Mace, 128, 64, false, {0xe452f2f5be143d0dULL, 0x30d2ca25ba888f6eULL, 0xb427b2fe10d0bafdULL}}, // ITOPFNTH
    {ShipId::Mace, 32, 32, false, {0xf2ebe91923ae8081ULL, 0x6396ea5b8f7af33dULL}}, // ICPITMTL
    {ShipId::Mace, 8, 8, false, {0x69a0449d52bb5242ULL, 0x99a67ae4b293d56dULL}}, // IYELOL
    {ShipId::Mace, 64, 128, false, {0xf3deb8144d50ae96ULL, 0x5c73a5e7610b796bULL, 0x8ee2d28975a7d938ULL}}, // IRUTRH
    {ShipId::Mace, 128, 128, false, {0x889de92123dd4d41ULL, 0x166d4b99a4a1fd54ULL, 0x73841f870bcb1175ULL, 0x9674bc151658a4ccULL}}, // ICONBTMH
    {ShipId::Mace, 64, 32, false, {0x0ae0f3039935605dULL, 0x18df4b2a5b92bc41ULL, 0x5d364088dc6e1d01ULL}}, // IRALGRVH
    {ShipId::Mace, 128, 64, false, {0x110336e9c553a43fULL, 0x7c3eab12843f1434ULL, 0xff10e15b1b56d2dfULL}}, // ICONTOPH
    {ShipId::Mace, 128, 32, false, {0xc7cd43bd5d41ed01ULL, 0x0f5620a0b94f80acULL}}, // ISIDPANH
    {ShipId::Mace, 128, 64, false, {0x9427e82a6ed75ff7ULL, 0x86b58331adb7e9fdULL}}, // ICPFLRH
    {ShipId::Mace, 64, 32, false, {0x04913cfaccd559a4ULL, 0x0befa17fe92c3cfaULL, 0x41afe24f57f9dacaULL}}, // IRALBAKH
    {ShipId::Mace, 128, 64, false, {0xa37a64556d58be39ULL, 0x7fb4a3d5d1dbda35ULL}}, // IRERPANH
    {ShipId::Mace, 64, 128, true, {0x7cf4e994fd7d73f9ULL, 0x8becbd810786e9fdULL}}, // IGLASFNT
    {ShipId::Mace, 128, 128, true, {0x5563f3e268287034ULL, 0xf5c9733e9b208c16ULL}}, // IGLASSID
    // WHCPIT.PAK
    {ShipId::Warhammer, 32, 32, false, {0xc97f267235ecb797ULL, 0x65728adb62b42193ULL}}, // ICPML01
    {ShipId::Warhammer, 64, 64, false, {0xb46784e5e45d6c9cULL, 0x2116b67ff722ece8ULL}}, // ICWAL01
    {ShipId::Warhammer, 64, 64, false, {0x250594b64c5f15f1ULL}}, // OCPONGH
    {ShipId::Warhammer, 64, 32, false, {0xe95c1f11fb3a4083ULL, 0x0731c6fb285800fcULL, 0xe91330140d40c5b2ULL}}, // IRALGRVH
    {ShipId::Warhammer, 128, 32, false, {0x12d46ad676e3d33bULL, 0x5cfa55a046725043ULL, 0x963cbdfa7320c9d5ULL}}, // OSIDPANH
    {ShipId::Warhammer, 128, 64, false, {0x627d9b2f41f87edeULL, 0x255baa0d1e6ecdc4ULL, 0x990ad0bcb84388b2ULL}}, // OFNTPANH
    {ShipId::Warhammer, 32, 128, false, {0xbddf82711adeb586ULL, 0xbfbbae29949b3957ULL}}, // OFNTRALH
    {ShipId::Warhammer, 128, 128, true, {0x4622e186088bd1c4ULL, 0x082b31ddbf2ae684ULL}}, // OGLSTOPH
    {ShipId::Warhammer, 128, 128, true, {0x5da203c03c11b14fULL, 0x567d07da54745ca2ULL}}, // IREFFRNT
    {ShipId::Warhammer, 128, 64, true, {0xf745a6d949ef5604ULL, 0xdfd80b4a619fdc31ULL}}, // IREFSIDE
    // CLAW_VC.PAK
    {ShipId::Poseidon, 64, 64, false, {0x9e8ac1fefffd030bULL}}, // DCLAWVC2
    {ShipId::Poseidon, 64, 64, false, {0xa2573e4c3397d05cULL}}, // DCLAWVC3
    {ShipId::Poseidon, 64, 128, false, {0x82fc739c0ef1ea00ULL, 0x002ecc0045df8369ULL}}, // DCLAWVC1
    {ShipId::Poseidon, 64, 128, true, {0xbcec3ea41caa16fcULL, 0x62419c837885edacULL}}, // DCLAWVC5
    {ShipId::Poseidon, 256, 256, true, {0x8cf9a618b9a0b7a2ULL, 0xa714c360c746bb0fULL}}, // DCLAWVC4
    // BL_CPIT.PAK
    {ShipId::Pegasus, 128, 128, false, {0xe5a7e934b481d250ULL, 0x9f2e6abb9bc8f703ULL}}, // KBLCOCK2
    {ShipId::Pegasus, 128, 128, false, {0x96e98eb46c082938ULL}}, // KBLCOCK4
    {ShipId::Pegasus, 128, 128, false, {0xe06c489f3e89bc7dULL, 0x703715b89d4aa1e7ULL}}, // KBLCOCK3
    {ShipId::Pegasus, 128, 128, false, {0x4ff3f86905a8ddc0ULL, 0x0d6f79e074f07705ULL}}, // KBLCOCK1
    {ShipId::Pegasus, 256, 256, true, {0x95c5bcdadd255a65ULL, 0x873293a2439612c6ULL}}, // KBLGLASS
    // PEGAS_VC.PAK
    {ShipId::Archangel, 128, 128, false, {0xe5a7e934b481d250ULL, 0x9f2e6abb9bc8f703ULL}}, // PEGPIT2
    {ShipId::Archangel, 64, 32, false, {0x9ef0be272083b490ULL}}, // CPMTL
    {ShipId::Archangel, 128, 128, false, {0x31513c856e3ce0a6ULL, 0x3b6e82b8c2e4ab08ULL}}, // CPANFNT
    {ShipId::Archangel, 128, 32, false, {0x8e1c9ee4d0ff1757ULL, 0xdfc65e73efedac43ULL}}, // SPANFNT
    {ShipId::Archangel, 128, 32, false, {0xa4367f3576854516ULL, 0xc2bc939a6335788fULL}}, // SPANBAK
    {ShipId::Archangel, 128, 64, false, {0xfb99fb89f682c3b7ULL, 0x9903ff88b6a26ce4ULL}}, // CPFLOOR
    {ShipId::Archangel, 256, 256, true, {0x821ba28673b87bcdULL, 0xca3a087800de064fULL}}, // CPGLASS
    {ShipId::Archangel, 64, 128, true, {0x0804b4b463aa9df8ULL, 0xf41a9ac5b5ebdefeULL}}, // CPGLASS2
    // CUT_CAN.PAK
    {ShipId::Cutlass, 128, 32, false, {0x6b65dc8363368a94ULL, 0x8925809f764e232dULL, 0xf11c6f08cf0f8febULL}}, // ISPAN01
    {ShipId::Cutlass, 64, 64, false, {0x315cb986fe7df00fULL, 0x11b06e14f2f69116ULL}}, // ICANO03
    {ShipId::Cutlass, 64, 128, false, {0x3807f60d164b1b4cULL, 0x702c753abad033d4ULL, 0xbb96ca376da0faa6ULL}}, // ICRAIL01
    {ShipId::Cutlass, 64, 64, false, {0xa61bddb6c31f7607ULL, 0x5c6299013de39437ULL}}, // ICWAL01
    {ShipId::Cutlass, 128, 64, false, {0x965b6e352d864cf2ULL, 0x9a3c6159dbd2cc83ULL, 0xd4a584cb78c37596ULL}}, // IFPAN01
    {ShipId::Cutlass, 64, 64, false, {0xbed792a1d34bbb25ULL}}, // ICANO02
    {ShipId::Cutlass, 128, 32, false, {0xa52d12efe89d9321ULL, 0x1a060fb35ba2fd98ULL}}, // ISPAN02
    {ShipId::Cutlass, 128, 128, false, {0xdb148fde2e12fc61ULL, 0xe4d9384707e8e8a6ULL}}, // ITRAIL01
    {ShipId::Cutlass, 64, 64, false, {0xe1cfecf4a73ed04bULL, 0x98c4fddb33ea0e99ULL}}, // ITRAIL02
    {ShipId::Cutlass, 128, 128, true, {0x2f3dcad4261c005aULL, 0x531a3aa9289e5a8cULL}}, // IREF02
    {ShipId::Cutlass, 64, 128, true, {0x9cf37c425d431f82ULL, 0x2ba1839a47d1b3ceULL}}, // IREF03
    {ShipId::Cutlass, 64, 64, true, {0xc7d1d5c2e2badef7ULL, 0x09e8b38e60f44c8fULL}}, // IREF01
    // MHCPIT.PAK
    {ShipId::Battleaxe, 128, 64, false, {0x9427e82a6ed75ff7ULL, 0x86b58331adb7e9fdULL}}, // ICPFLRH
    {ShipId::Battleaxe, 128, 64, false, {0xf2110c07d0a2ada2ULL, 0x92d95b91ec2791feULL, 0xb00a60f566dd8304ULL}}, // ICONPANH
    {ShipId::Battleaxe, 128, 32, false, {0xa52d12efe89d9321ULL, 0x1a060fb35ba2fd98ULL}}, // ISPAN02
    {ShipId::Battleaxe, 32, 32, false, {0xf2ebe91923ae8081ULL, 0x6396ea5b8f7af33dULL}}, // ICPITMTL
    {ShipId::Battleaxe, 32, 128, false, {0x8a91b8777b170a3aULL, 0x5ae99108f0b2f6e4ULL}}, // IRALSIDH
    {ShipId::Battleaxe, 64, 32, false, {0xf64cbf7494988809ULL, 0xb39720ea32ba85c8ULL, 0xff3bbe883d201f2cULL}}, // IRALTOPH
    {ShipId::Battleaxe, 128, 128, true, {0x8fad062656aab858ULL, 0x6edf68a20e94836bULL}}, // IGBTSIDH
    {ShipId::Battleaxe, 128, 128, true, {0x0bd7e1d59f13ed5eULL, 0xf074fd258d34fe0bULL}}, // IGTPSIDH
    {ShipId::Battleaxe, 128, 32, true, {0x97444265ffc4ece7ULL, 0xecc272a72729c085ULL}}, // IGTOPH
    // SCB_C.PAK
    {ShipId::Claymore, 32, 32, false, {0xf2ebe91923ae8081ULL, 0x6396ea5b8f7af33dULL}}, // ICPITMTL
    {ShipId::Claymore, 128, 64, false, {0xf6e7c60880600eb8ULL, 0x3cb39d059cc31ee1ULL, 0x7edeea3acb1ff97cULL, 0x85277617c0681f3bULL}}, // ICONPANH
    {ShipId::Claymore, 128, 64, false, {0x9427e82a6ed75ff7ULL, 0x86b58331adb7e9fdULL}}, // ICPFLRH
    {ShipId::Claymore, 128, 32, false, {0xab8e155c112992a0ULL, 0xd01cf6b937df61ceULL, 0xe1771e360a733b57ULL}}, // ISIDPANH
    {ShipId::Claymore, 128, 32, false, {0x47c71e9123f1f78cULL, 0xab3727a8f40df3fcULL, 0xcfe0c03c6b9a282bULL}}, // IFNTPANH
    {ShipId::Claymore, 128, 64, false, {0xcbfdc5a413bc0dabULL, 0x52b9a570c3250626ULL, 0x7829add2081c5e06ULL}}, // ICONSIDH
    {ShipId::Claymore, 64, 32, false, {0xa67920ad7d11d9fcULL, 0x42e6d1117556da06ULL, 0xa4ec371fce49c6e8ULL}}, // IRALGRVH
    {ShipId::Claymore, 64, 128, true, {0xcaf18fe8dabeff28ULL, 0x0cd590a1a9749375ULL}}, // ITOPGLSH
    {ShipId::Claymore, 128, 64, true, {0xba1b3dee6b0952c0ULL, 0x76ee1aa4fc2af2e3ULL}}, // ISIDGLSH
};

// Read the process environment each frame so a test can change overrides live.
int overrideValue(const char* name, int maximum) noexcept {
    char digits[3]{};
    const DWORD n = GetEnvironmentVariableA(name, digits, sizeof digits);
    if (!n || n >= sizeof digits) return -1;
    int value = 0;
    for (DWORD i = 0; i < n; ++i) {
        if (digits[i] < '0' || digits[i] > '9') return -1;
        value = value * 10 + digits[i] - '0';
    }
    return value <= maximum ? value : -1;
}

// A bare SwapBuffers observation has no draw hints. Match the PE checks in
// glide/materials.cpp::pinned before using engine_bridge.cpp::playerShipPak's
// layout. Only inspect our own process, and tolerate a model being unloaded.
bool knownRetailHost() noexcept {
    const auto base = reinterpret_cast<uintptr_t>(GetModuleHandleW(nullptr));
    if (base != 0x400000) return false;
    const auto* dos = reinterpret_cast<const IMAGE_DOS_HEADER*>(base);
    const auto* nt = reinterpret_cast<const IMAGE_NT_HEADERS*>(base + dos->e_lfanew);
    return nt->FileHeader.TimeDateStamp == 0x63732172 && nt->OptionalHeader.SizeOfImage == 0x2cb000;
}

ShipId retailPlayerShip() noexcept {
    static const bool supported = knownRetailHost();
    if (!supported) return ShipId::None;
    const auto read = [](uintptr_t address, auto& value) {
        return ReadProcessMemory(GetCurrentProcess(), reinterpret_cast<const void*>(address),
                                 &value, sizeof value, nullptr) != FALSE;
    };
    uint32_t player{};
    struct { uint32_t model, type, self; } fields{};
    char pak[32]{};
    if (!read(0x5b3300, player) || player < 0x10000 || player > UINT32_MAX - 0x64 ||
        !read(player + 0x58, fields) || fields.self != player || fields.type != 0x452e40 ||
        fields.model < 0x10000 || fields.model > UINT32_MAX - 0x90 ||
        !read(fields.model + 0x70, pak)) return ShipId::None;
    for (char ch : pak) {
        if (!ch) return StateProbe::shipFromPakName(pak);
        if (ch < 32 || ch > 126) break;
    }
    return ShipId::None;
}

GameMode classify(const FrameObservation& obs, ShipId observedShip) noexcept {
    if (obs.isPaused) return GameMode::Paused;
    if (obs.hasStarbaseMenuDraws) {
        return obs.hasHudInstrumentDraws && !obs.has3dFlightDraws ? GameMode::Briefing : GameMode::Starbase;
    }
    if (obs.telemetryFlags & TelemetryFlags::InDockingBay) {
        return obs.has3dFlightDraws ? GameMode::LaunchLand : GameMode::Starbase;
    }
    if (obs.hasHudInstrumentDraws) return GameMode::Flight;
    if (!obs.has3dFlightDraws) return observedShip == ShipId::None ? GameMode::Menu : GameMode::Flight;

    // HUD-free 3D passes are ambiguous. Use current evidence, never a cached hull.
    if (obs.speedSignal >= 0.95f &&
        (obs.boostSignal > 0.5f || (obs.telemetryFlags & TelemetryFlags::Afterburner)))
        return GameMode::JumpTunnel;
    return observedShip == ShipId::None ? GameMode::Intro : GameMode::Flight;
}

float finiteOrZero(float signal) noexcept {
    return std::isfinite(signal) ? signal : 0.0f;
}

float unit(float signal) noexcept {
    return std::clamp(finiteOrZero(signal), 0.0f, 1.0f);
}

struct Opening {
    float halfWidth, top, bottom;
};

// Centered clear spans measured on the r01 forward.png alpha masks at rest.
// CAB1/CAB3 band boundaries are y=48 and 312. Full plates also have side ribs.
Opening opening(ShipId ship) noexcept {
    switch (ship) {
    case ShipId::Phoenix:    return {300,  88, 304};
    case ShipId::Mace:       return { 72, 152, 276};
    case ShipId::Warhammer:  return {160,  64, 304};
    case ShipId::Poseidon:   return {392,  88, 304};
    case ShipId::Pegasus:    return {260, 116, 304};
    case ShipId::Archangel:  return {248,  88, 304};
    case ShipId::Cutlass:    return {100, 148, 276};
    case ShipId::Battleaxe:  return {144, 144, 276};
    case ShipId::Claymore:   return {112, 128, 304};
    default:                 return {427,  64, 304};
    }
}
} // namespace

void StateProbe::reset() {
    *this = StateProbe{};
}

ShipId StateProbe::shipFromPakName(const char* pakName) noexcept {
    if (!pakName) return ShipId::None;
    std::string_view file(pakName);
    const auto slash = file.find_last_of("/\\");
    if (slash != file.npos) file.remove_prefix(slash + 1);
    const auto dot = file.rfind('.');
    const auto stem = file.substr(0, dot);
    if (stem.empty()) return ShipId::None;
    // PEGASUS.PAK is the Archangel hull. Bare "pegasus" is the Pegasus slug.
    if (dot != file.npos && equalName(file.substr(dot), ".pak") && equalName(stem, "pegasus"))
        return ShipId::Archangel;
    for (const auto& entry : names) {
        if (equalName(stem, entry.cockpit) || equalName(stem, entry.hull) ||
            equalName(stem, entry.slug) || equalName(stem, entry.alias)) return entry.id;
    }
    return ShipId::None;
}

ShipId StateProbe::shipFromMaterialTag(uint64_t fnv1aTag, uint32_t width, uint32_t height,
                                       bool blended) noexcept {
    if (!fnv1aTag) return ShipId::None;
    ShipId match = ShipId::None;
    for (const auto& m : materials) {
        if (m.width != width || m.height != height || m.blended != blended) continue;
        for (const auto tag : m.tags) {
            if (tag != fnv1aTag) continue;
            if (match != ShipId::None && match != m.ship) return ShipId::None;
            match = m.ship;
            break;
        }
    }
    return match;
}

void StateProbe::observeFrame(const FrameObservation& obs, const VrToGameInput& /*vrInput*/,
                              GameToVrState& outState) {
    auto observed = shipFromPakName(obs.activePakHint);
    if (observed == ShipId::None)
        observed = shipFromMaterialTag(obs.textureTagHint, obs.textureWidth, obs.textureHeight, obs.textureBlended);
    if (observed == ShipId::None && obs.hwnd && !obs.activePakHint && !obs.textureTagHint &&
        !obs.hasStarbaseMenuDraws && !obs.isPaused && !obs.hasHudInstrumentDraws && !obs.has3dFlightDraws)
        observed = retailPlayerShip();
    if (observed != ShipId::None) ship_ = observed;

    const auto candidate = classify(obs, observed);
    if (pending_ != candidate) {
        pending_ = candidate;
        consecutive_ = 0;
    }
    if (consecutive_ < 3) ++consecutive_;
    if (mode_ == GameMode::Unknown || consecutive_ >= 3) mode_ = candidate;

    const int forcedShip = overrideValue("TTF_VR_FORCE_SHIP", 10);
    const int forcedMode = overrideValue("TTF_VR_FORCE_MODE", 8);
    const auto ship = forcedShip >= 0 ? ShipId(forcedShip) : ship_;
    const auto mode = forcedMode >= 0 ? GameMode(forcedMode) : mode_;
    outState.activeShipId = static_cast<int32_t>(ship);
    outState.gameMode = static_cast<uint32_t>(mode);
    outState.throttleNorm = unit(obs.throttleSignal);
    outState.speedNorm = unit(obs.speedSignal);
    outState.boostIntensity = unit(obs.boostSignal);
    outState.shakeX = finiteOrZero(obs.canopyShakeX);
    outState.shakeY = finiteOrZero(obs.canopyShakeY);
    outState.rollRate = finiteOrZero(obs.canopyRollRate);
    outState.flags = obs.telemetryFlags;

    // A request alone cannot confirm that this captured frame is clean.
    const bool suppressed = (outState.flags & TelemetryFlags::Canopy2dSuppressed) != 0;
    fillDefaultUvRects(ship, obs.width, obs.height, suppressed, outState);
    if (mode != GameMode::Flight && mode != GameMode::LaunchLand && mode != GameMode::JumpTunnel)
        outState.viewport = {0, 0, 1, 1};
}

void StateProbe::fillDefaultUvRects(ShipId ship, uint32_t frameW, uint32_t frameH,
                                    bool canopy2dSuppressed, GameToVrState& outState) noexcept {
    // layout.h keeps the 640x480 HUD centered even in a native wide world pass.
    // A 16:9 capture alone cannot tell us whether the side columns contain bars.
    const float aspect = frameW && frameH ? float(frameW) / float(frameH) : 4.f / 3;
    const float rasterWidth = std::clamp(480.f * aspect, 640.f, 2560.f / 3);
    const float worldWidth = overrideValue("TTF_VR_PILLARBOX", 1) == 1 ? 640.f : rasterWidth;
    const auto rect = [rasterWidth](float left, float top, float right, float bottom) {
        return UvRect{unit(.5f + (left - 320) / rasterWidth), top / 480,
                      unit(.5f + (right - 320) / rasterWidth), bottom / 480};
    };
    const auto crop = opening(ship);
    const float half = canopy2dSuppressed ? worldWidth / 2 : std::min(worldWidth / 2, crop.halfWidth);
    outState.viewport = rect(320 - half, canopy2dSuppressed ? 0 : crop.top,
                             320 + half, canopy2dSuppressed ? 480 : crop.bottom);

    // Pixel edges of the radar backing, target bay and shield/meter group.
    if (ship == ShipId::Mako) { // courier_dials.h
        outState.mfdRadar = rect(150, 361, 279, 448);
        outState.mfdTarget = rect(539, 348, 631, 464);
        outState.mfdStatus = rect(286, 362, 524, 448);
    } else if (ship == ShipId::Mace || ship == ShipId::Warhammer || ship == ShipId::Cutlass ||
               ship == ShipId::Battleaxe || ship == ShipId::Claymore) { // bora_dials.h
        outState.mfdRadar = rect(258, 376, 383, 459);
        outState.mfdTarget = rect(5, 360, 105, 443);
        outState.mfdStatus = rect(381, 371, 625, 472);
    } else { // instruments.h
        outState.mfdRadar = rect(257, 379, 386, 466);
        outState.mfdTarget = rect(5, 355, 94, 446);
        outState.mfdStatus = rect(396, 364, 628, 463);
    }
    // hud-inventory.md records message widths but no fixed comms height.
    const float margin = ship == ShipId::Poseidon ? 120.f : 20.f;
    outState.mfdComms = rect(margin, 0, 640 - margin, 96);
}

} // namespace ttf::vr::bridge
