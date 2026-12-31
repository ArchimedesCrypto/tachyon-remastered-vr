#pragma once

#include "gltf_cockpit.h"
#include "ttf_vr_ipc.h"

namespace ttf::vr::rt {

class D3d11Renderer {
public:
    struct RenderParams {
        EyeView eye;
        ID3D11ShaderResourceView* gameTextureSrv = nullptr;
        UvRect viewportUv = {0.0f, 0.0f, 1.0f, 1.0f};
        std::array<UvRect, 4> mfdUvs = {
            UvRect{0.0f, 0.0f, 1.0f, 1.0f},
            UvRect{0.0f, 0.0f, 1.0f, 1.0f},
            UvRect{0.0f, 0.0f, 1.0f, 1.0f},
            UvRect{0.0f, 0.0f, 1.0f, 1.0f}
        };
        bool liveMfdsEnabled = false;
        bool skipViewscreenMesh = false;
        Vec3 ambientBounceColor = {0.10f, 0.18f, 0.30f};
        float ambientBounceIntensity = 0.45f;
        CockpitAnimState anim{};
    };
    bool init(ID3D11Device* device, ID3D11DeviceContext* context, std::string& outError);
    void shutdown();
    // One linear HDR pass per eye. The views are borrowed until resolve.
    bool beginScenePass(uint32_t width, uint32_t height, const float clearColor[4]);
    void endScenePassAndResolve(ID3D11RenderTargetView* targetRtv, uint32_t width, uint32_t height,
                                bool targetIsSrgb = false);
    ID3D11RenderTargetView* sceneRtv() const noexcept { return active_ ? scene_.color.rtv.Get() : nullptr; }
    ID3D11DepthStencilView* sceneDsv() const noexcept { return active_ ? scene_.depth.Get() : nullptr; }
    void renderModel(const GltfCockpit& model, const EyeView& eye, const Mat4& worldTransform,
                     const Vec3& ambientColor = {0.06f, 0.07f, 0.09f}, float ambientIntensity = 0.35f,
                     bool isUnlitOrBoosted = false);
    void renderCockpit(const GltfCockpit& cockpit, const RenderParams& params);
    void renderHandProxy(const EyeView& eye, const HandPose& hand, bool isRightHand);

private:
    template<class T> using Ptr = Microsoft::WRL::ComPtr<T>;
    struct Target {
        Ptr<ID3D11Texture2D> texture;
        Ptr<ID3D11RenderTargetView> rtv;
        Ptr<ID3D11ShaderResourceView> srv;
    };
    struct Scene {
        UINT width = 0, height = 0, samples = 1;
        Target color, resolved, bloom[2];
        Ptr<ID3D11DepthStencilView> depth;
        bool create(ID3D11Device* device, UINT w, UINT h, UINT count);
    };
    Scene scene_;
    bool active_ = false;
    Ptr<ID3D11Device> device_;
    Ptr<ID3D11VertexShader> fullscreen_;
    Ptr<ID3D11PixelShader> extract_, blurX_, blurY_, composite_, compositeSrgb_;
    Ptr<ID3D11SamplerState> clamp_;
    Ptr<ID3D11RasterizerState> backCull_, mirroredCull_;
    Ptr<ID3D11ShaderResourceView> specular_, irradiance_, brdf_;
    struct Constants;
    void renderGeometry(const GltfCockpit& model, const RenderParams& params, const Mat4* transform, bool unlit);
    void begin(const EyeView& eye, ID3D11Buffer* vertices, ID3D11Buffer* indices, Constants& data);
    void draw(const Constants& data, uint32_t count, uint32_t first);

    Ptr<ID3D11DeviceContext> context_;
    Ptr<ID3D11InputLayout> layout_;
    Ptr<ID3D11VertexShader> vs_;
    Ptr<ID3D11PixelShader> ps_, glassPs_;
    Ptr<ID3D11DepthStencilState> glassDepth_;
    Ptr<ID3D11BlendState> glassBlend_;
    Ptr<ID3D11SamplerState> sampler_;
    Ptr<ID3D11RasterizerState> raster_;
    Ptr<ID3D11Buffer> constants_, handVertices_, handIndices_;
    uint32_t handCount_ = 0;
};

} // namespace ttf::vr::rt
