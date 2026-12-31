#pragma once

#include "vr_types.h"
#include <d3d11.h>
#include <wrl/client.h>
#include <unordered_map>
#include <vector>

namespace ttf::vr::rt {

class GltfCockpit {
public:
    bool load(ID3D11Device* device, const std::wstring& glbPath, std::string& outError);
    void release();
    bool isLoaded() const noexcept { return vertices_ != nullptr; }
    uint32_t totalTriangles() const noexcept { return triangles_; }
    uint32_t nodeCount() const noexcept { return static_cast<uint32_t>(nodes_.size()); }
    void applyAnimation(const CockpitAnimState& anim);
    bool getNodeWorldPose(const char* name, Mat4& outWorld) const;
    bool getButtonWorldPos(CockpitButtonId id, Vec3& outPos, Vec3& outNormal) const;
    bool getStickRestPose(Vec3& outPivotPos, Vec3& outGripPos) const;
    bool getThrottleRail(Vec3& outStart, Vec3& outEnd) const;

private:
    friend class D3d11Renderer;

    struct Vertex {
        Vec3 position, normal;
        Vec4 tangent;
        Vec2 uv;
    };
    struct Node {
        Mat4 local, rest, world;
        int parent = -1, button = -1, led = -1, mfd = -1;
    };
    struct Material {
        Vec4 base{1,1,1,1};
        Vec3 emissive{};
        float metallic = 1, roughness = 1, normalScale = 1;
        float occlusionStrength = 1, emissiveStrength = 1;
        bool doubleSided = false, transparent = false;
        std::array<Microsoft::WRL::ComPtr<ID3D11ShaderResourceView>, 5> maps;
    };
    struct Draw {
        int node;
        size_t material;
        uint32_t first, count;
    };
    static void buildTangents(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                              size_t start, size_t first, bool hasNormals, bool hasTangents);
    int find(const char* name) const;
    void updateWorld(const CockpitAnimState& anim, const Vec3& throttleOffset);

    std::unordered_map<std::string, int> names_;
    std::vector<Node> nodes_;
    std::vector<int> order_;
    std::vector<Draw> draws_;
    size_t opaqueCount_ = 0;
    std::vector<Material> materials_;
    Microsoft::WRL::ComPtr<ID3D11Buffer> vertices_, indices_;
    uint32_t triangles_ = 0;
    int seat_ = -1, screen_ = -1, pivot_ = -1, stick_ = -1;
    int start_ = -1, end_ = -1, throttle_ = -1, carriage_ = -1;
    std::array<int, kCockpitButtonNames.size()> buttons_{};
};

} // namespace ttf::vr::rt
