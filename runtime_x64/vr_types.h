#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <string>

namespace ttf::vr::rt {

inline constexpr float kPi = 3.14159265358979323846f;
inline constexpr float kDegToRad = kPi / 180.0f;
inline constexpr float kRadToDeg = 180.0f / kPi;

struct Vec2 {
    float x = 0.0f;
    float y = 0.0f;
};

struct Vec3 {
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;

    constexpr Vec3 operator+(const Vec3& r) const noexcept { return {x + r.x, y + r.y, z + r.z}; }
    constexpr Vec3 operator-(const Vec3& r) const noexcept { return {x - r.x, y - r.y, z - r.z}; }
    constexpr Vec3 operator-() const noexcept { return {-x, -y, -z}; }
    constexpr Vec3 operator*(float s) const noexcept { return {x * s, y * s, z * s}; }
    constexpr Vec3 operator/(float s) const noexcept { return {x / s, y / s, z / s}; }
};

struct Vec4 {
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float w = 1.0f;
};

struct Quat {
    float x = 0.0f;
    float y = 0.0f;
    float z = 0.0f;
    float w = 1.0f;
};

inline float dot(const Vec3& a, const Vec3& b) noexcept {
    return a.x * b.x + a.y * b.y + a.z * b.z;
}

inline Vec3 cross(const Vec3& a, const Vec3& b) noexcept {
    return {
        a.y * b.z - a.z * b.y,
        a.z * b.x - a.x * b.z,
        a.x * b.y - a.y * b.x
    };
}

inline float length(const Vec3& v) noexcept {
    return std::sqrt(dot(v, v));
}

inline Vec3 normalize(const Vec3& v) noexcept {
    const float len = length(v);
    if (len <= 1e-7f) return {0.0f, 0.0f, 0.0f};
    return v / len;
}

inline Vec3 lerp(const Vec3& a, const Vec3& b, float t) noexcept {
    return a + (b - a) * t;
}

inline Quat normalize(const Quat& q) noexcept {
    const float len = std::sqrt(q.x * q.x + q.y * q.y + q.z * q.z + q.w * q.w);
    if (len <= 1e-7f) return {0.0f, 0.0f, 0.0f, 1.0f};
    return {q.x / len, q.y / len, q.z / len, q.w / len};
}

inline Quat conjugate(const Quat& q) noexcept {
    return {-q.x, -q.y, -q.z, q.w};
}

inline Quat multiply(const Quat& a, const Quat& b) noexcept {
    return {
        a.w * b.x + a.x * b.w + a.y * b.z - a.z * b.y,
        a.w * b.y - a.x * b.z + a.y * b.w + a.z * b.x,
        a.w * b.z + a.x * b.y - a.y * b.x + a.z * b.w,
        a.w * b.w - a.x * b.x - a.y * b.y - a.z * b.z
    };
}

inline Quat quatFromAxisAngle(const Vec3& axis, float angleRad) noexcept {
    const Vec3 n = normalize(axis);
    const float half = angleRad * 0.5f;
    const float s = std::sin(half);
    return normalize({n.x * s, n.y * s, n.z * s, std::cos(half)});
}

inline Quat quatFromYawPitchRoll(float yawRad, float pitchRad, float rollRad) noexcept {
    const Quat qy = quatFromAxisAngle({0.0f, 1.0f, 0.0f}, yawRad);
    const Quat qx = quatFromAxisAngle({1.0f, 0.0f, 0.0f}, pitchRad);
    const Quat qz = quatFromAxisAngle({0.0f, 0.0f, 1.0f}, rollRad);
    return normalize(multiply(multiply(qy, qx), qz));
}

inline Vec3 rotateVec(const Quat& q, const Vec3& v) noexcept {
    const Vec3 u{q.x, q.y, q.z};
    const Vec3 t = cross(u, v) * 2.0f;
    return v + t * q.w + cross(u, t);
}

// Column-major 4x4 matrix (element at row r, col c is m[c * 4 + r]).
// Right-handed glTF coordinates: +X right, +Y up, -Z forward.
// D3D11 NDC depth range: [0, 1].
struct Mat4 {
    float m[16] = {
        1.0f, 0.0f, 0.0f, 0.0f,
        0.0f, 1.0f, 0.0f, 0.0f,
        0.0f, 0.0f, 1.0f, 0.0f,
        0.0f, 0.0f, 0.0f, 1.0f
    };

    static Mat4 identity() noexcept { return {}; }

    static Mat4 translation(const Vec3& t) noexcept {
        Mat4 r{};
        r.m[12] = t.x;
        r.m[13] = t.y;
        r.m[14] = t.z;
        return r;
    }

    static Mat4 scale(const Vec3& s) noexcept {
        Mat4 r{};
        r.m[0] = s.x;
        r.m[5] = s.y;
        r.m[10] = s.z;
        return r;
    }

    static Mat4 fromQuat(const Quat& qIn) noexcept {
        const Quat q = normalize(qIn);
        const float xx = q.x * q.x, yy = q.y * q.y, zz = q.z * q.z;
        const float xy = q.x * q.y, xz = q.x * q.z, yz = q.y * q.z;
        const float wx = q.w * q.x, wy = q.w * q.y, wz = q.w * q.z;

        Mat4 r{};
        r.m[0] = 1.0f - 2.0f * (yy + zz);
        r.m[1] = 2.0f * (xy + wz);
        r.m[2] = 2.0f * (xz - wy);
        r.m[3] = 0.0f;

        r.m[4] = 2.0f * (xy - wz);
        r.m[5] = 1.0f - 2.0f * (xx + zz);
        r.m[6] = 2.0f * (yz + wx);
        r.m[7] = 0.0f;

        r.m[8] = 2.0f * (xz + wy);
        r.m[9] = 2.0f * (yz - wx);
        r.m[10] = 1.0f - 2.0f * (xx + yy);
        r.m[11] = 0.0f;
        return r;
    }

    static Mat4 multiply(const Mat4& a, const Mat4& b) noexcept {
        Mat4 r{};
        for (int c = 0; c < 4; ++c) {
            for (int row = 0; row < 4; ++row) {
                r.m[c * 4 + row] =
                    a.m[0 * 4 + row] * b.m[c * 4 + 0] +
                    a.m[1 * 4 + row] * b.m[c * 4 + 1] +
                    a.m[2 * 4 + row] * b.m[c * 4 + 2] +
                    a.m[3 * 4 + row] * b.m[c * 4 + 3];
            }
        }
        return r;
    }

    static Mat4 trs(const Vec3& t, const Quat& q, const Vec3& s) noexcept {
        return multiply(multiply(translation(t), fromQuat(q)), scale(s));
    }

    static Mat4 transpose(const Mat4& a) noexcept {
        Mat4 r{};
        for (int c = 0; c < 4; ++c) {
            for (int row = 0; row < 4; ++row) {
                r.m[c * 4 + row] = a.m[row * 4 + c];
            }
        }
        return r;
    }

    static Mat4 inverseRigid(const Vec3& t, const Quat& q) noexcept {
        const Quat invQ = conjugate(normalize(q));
        const Vec3 invT = rotateVec(invQ, -t);
        return multiply(translation(invT), fromQuat(invQ));
    }

    // Right-handed projection matrix for D3D11 [0, 1] depth from asymmetric OpenXR FOV angles (radians).
    static Mat4 perspectiveAsymmetricRhD3d(
        float angleLeft, float angleRight, float angleDown, float angleUp,
        float nearZ, float farZ) noexcept {
        const float tanL = std::tan(angleLeft);
        const float tanR = std::tan(angleRight);
        const float tanD = std::tan(angleDown);
        const float tanU = std::tan(angleUp);

        const float w = tanR - tanL;
        const float h = tanU - tanD;

        Mat4 r{};
        for (float& v : r.m) v = 0.0f;
        r.m[0] = 2.0f / w;
        r.m[5] = 2.0f / h;
        r.m[8] = (tanR + tanL) / w;
        r.m[9] = (tanU + tanD) / h;
        r.m[10] = -farZ / (farZ - nearZ);
        r.m[11] = -1.0f;
        r.m[14] = -(farZ * nearZ) / (farZ - nearZ);
        return r;
    }

    static Mat4 perspectiveFovRhD3d(float fovYRad, float aspect, float nearZ, float farZ) noexcept {
        const float halfH = std::tan(fovYRad * 0.5f);
        const float halfW = halfH * aspect;
        return perspectiveAsymmetricRhD3d(
            -std::atan(halfW), std::atan(halfW),
            -std::atan(halfH), std::atan(halfH),
            nearZ, farZ);
    }

    Vec3 transformPoint(const Vec3& p) const noexcept {
        return {
            m[0] * p.x + m[4] * p.y + m[8] * p.z + m[12],
            m[1] * p.x + m[5] * p.y + m[9] * p.z + m[13],
            m[2] * p.x + m[6] * p.y + m[10] * p.z + m[14]
        };
    }

    Vec3 transformDirection(const Vec3& d) const noexcept {
        return {
            m[0] * d.x + m[4] * d.y + m[8] * d.z,
            m[1] * d.x + m[5] * d.y + m[9] * d.z,
            m[2] * d.x + m[6] * d.y + m[10] * d.z
        };
    }
};

struct EyeView {
    Mat4 view = Mat4::identity();
    Mat4 proj = Mat4::identity();
    Vec3 eyePos = {};
    uint32_t width = 1280;
    uint32_t height = 720;
    int eyeIndex = 0;
};

struct HandPose {
    bool tracked = false;
    Vec3 position = {};
    Quat orientation = {};
    float trigger = 0.0f;
    float grip = 0.0f;
    Vec2 thumbstick = {};
    bool primaryButton = false;
    bool secondaryButton = false;
    bool thumbstickClick = false;
    bool menuButton = false;
};

enum class CockpitButtonId : uint32_t {
    Afterburner = 0,
    MatchSpeed = 1,
    TargetNearest = 2,
    TargetReticle = 3,
    CyclePrimary = 4,
    CycleSecondary = 5,
    Chaff = 6,
    Autopilot = 7,
    Comms = 8,
    NavMap = 9,
    Recenter = 10,
    ComfortMode = 11,
    Count = 12
};

inline constexpr std::array<const char*, 12> kCockpitButtonNames = {
    "BTN_AFTERBURNER",
    "BTN_MATCH_SPEED",
    "BTN_TARGET_NEAREST",
    "BTN_TARGET_RETICLE",
    "BTN_CYCLE_PRIMARY",
    "BTN_CYCLE_SECONDARY",
    "BTN_CHAFF",
    "BTN_AUTOPILOT",
    "BTN_COMMS",
    "BTN_NAVMAP",
    "BTN_RECENTER",
    "BTN_COMFORT_MODE"
};

inline constexpr std::array<const char*, 4> kCockpitLedNames = {
    "LED_WARNING_HULL",
    "LED_WARNING_SHIELD",
    "LED_AFTERBURNER",
    "LED_TARGET_LOCK"
};

inline constexpr std::array<const char*, 4> kCockpitMfdNames = {
    "MFD_RADAR",
    "MFD_TARGET",
    "MFD_STATUS",
    "MFD_COMMS"
};

struct CockpitAnimState {
    float stickPitchRad = 0.0f;
    float stickRollRad = 0.0f;
    float stickYawRad = 0.0f;
    float throttleNorm = 0.5f;
    std::array<float, 12> buttonPressDepthMeters = {}; // 0.0 .. 0.006
    std::array<float, 12> buttonHoverGlow = {};        // 0.0 .. 1.0
    bool ledWarningHull = false;
    bool ledWarningShield = false;
    bool ledAfterburner = false;
    bool ledTargetLock = false;
    float boostIntensity = 0.0f;
    float shakeX = 0.0f;
    float shakeY = 0.0f;
    float rollRate = 0.0f;
};

struct ComfortPreset {
    std::string name = "ultra_comfort";
    bool stationaryCockpit = true;
    bool coupleHmdToGameCamera = false;
    float screenDistanceMeters = 1.25f;
    float screenWidthMeters = 1.95f;
    float screenArcDegrees = 95.0f;
    float screenVerticalFovScale = 1.0f;
    float vignetteOnRollStrength = 0.35f;
    float vignetteOnBoostStrength = 0.25f;
    float cockpitShakeScale = 0.15f;
    float starbaseScreenDistanceMeters = 2.2f;
    float starbaseScreenArcDegrees = 65.0f;
};

struct ViewportRenderState {
    bool isStarbaseTheater = false;
    float theaterBlend = 0.0f; // 0 = cockpit curved viewscreen, 1 = floating Starbase theater
    float screenDistanceMeters = 1.25f;
    float screenWidthMeters = 1.95f;
    float screenHeightMeters = 1.10f;
    float screenArcDegrees = 95.0f;
    float starbaseDistanceMeters = 2.2f;
    float starbaseWidthMeters = 2.45f;
    float starbaseHeightMeters = 1.38f;
    float starbaseArcDegrees = 65.0f;
    float vignetteStrength = 0.0f;
    Vec3 ambientBounceColor = {0.10f, 0.18f, 0.30f};
    float ambientBounceIntensity = 0.45f;
    bool laserActive = false;
    Vec3 laserOrigin = {};
    Vec3 laserHitPoint = {};
    Vec2 laserUv = {0.5f, 0.5f};
};

} // namespace ttf::vr::rt
