#pragma once

#include "ttf_vr_ipc.h"
#include "vr_types.h"
#include <d3d11.h>
#include <wrl/client.h>

namespace ttf::vr::rt {

class ViewportScreen {
public:
    bool init(ID3D11Device* device, ID3D11DeviceContext* context, std::string& outError);
    void shutdown();
    ID3D11ShaderResourceView* testPatternSrv() const noexcept;
    // Offline atlas uses the same four UVs as VrButtonsMfd::resolveMfdUvs.
    ID3D11ShaderResourceView* mfdTestPatternSrv() const noexcept;
    // Stationary 360-degree starfield and muted Fringe nebula behind the flight cockpit.
    void renderSpaceDome(const EyeView& eye, const ViewportRenderState& state);
    void renderViewscreen(const EyeView& eye, ID3D11ShaderResourceView* gameTextureSrv,
                          const UvRect& viewportUv, const ViewportRenderState& state);
    void renderStarbaseEnvironment(const EyeView& eye, const ViewportRenderState& state);
    void renderComfortVignette(const EyeView& eye, float vignetteStrength);
    Vec3 estimateAmbientBounce(ID3D11DeviceContext* context, ID3D11Texture2D* sourceTex) const;

private:
    template<class T> using Ptr = Microsoft::WRL::ComPtr<T>;
    struct Constants;
    void begin(const Constants& data, ID3D11VertexShader* vs, ID3D11PixelShader* ps);
    bool updateMesh(const Vec4& dimensions);

    Ptr<ID3D11Device> device_;
    Ptr<ID3D11DeviceContext> context_;
    Ptr<ID3D11VertexShader> screenVs_, fullVs_, laserVs_;
    Ptr<ID3D11PixelShader> screenPs_, domePs_, hangarPs_, vignettePs_, laserPs_;
    Ptr<ID3D11ComputeShader> downsample_;
    Ptr<ID3D11InputLayout> layout_;
    Ptr<ID3D11Buffer> constants_, vertices_, indices_;
    Ptr<ID3D11SamplerState> sampler_;
    Ptr<ID3D11RasterizerState> raster_;
    Ptr<ID3D11BlendState> alpha_;
    Ptr<ID3D11DepthStencilState> noDepth_, readDepth_;
    Ptr<ID3D11ShaderResourceView> pattern_, mfdPattern_;
    Vec4 dimensions_{};

    Ptr<ID3D11Texture2D> small_, staging_;
    Ptr<ID3D11UnorderedAccessView> smallUav_;
    mutable Ptr<ID3D11ShaderResourceView> sourceView_;
    mutable bool pending_ = false;
    mutable Vec3 bounce_{.10f, .18f, .30f};
};

} // namespace ttf::vr::rt
