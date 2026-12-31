#include "d3d11_renderer.h"

#include <d3dcompiler.h>
#include <cstring>
#include <DirectXPackedVector.h>

#pragma comment(lib, "d3dcompiler.lib")

namespace ttf::vr::rt {
namespace {
using Microsoft::WRL::ComPtr;

constexpr char shader[] = R"(
cbuffer DrawData : register(b0) {
    column_major float4x4 vp, world;
    float4 eye;      // w = -1 HDR, 0 hardware sRGB, 1 software sRGB
    float4 bounce;
    float4 base;     // w = glTF alpha for glass, face orientation for opaque meshes
    float4 emission; // w = occlusion strength, zero without an AO map
    float4 surface;  // metallic, roughness, normal scale, display mode
    float4 maps;
    float4 rect;
    float4 video;    // half texel, manual decode, unlit
};
Texture2D albedoMap : register(t0);
Texture2D mrMap : register(t1);
Texture2D normalMap : register(t2);
Texture2D glowMap : register(t3);
Texture2D aoMap : register(t4);
Texture2D game : register(t5);
TextureCube envSpec : register(t6);
TextureCube irradiance : register(t7);
Texture2D brdf : register(t8);
SamplerState clamped : register(s1);
SamplerState materialSampler : register(s0);

struct Vertex {
    float3 pos : POSITION;
    float3 normal : NORMAL;
    float4 tangent : TANGENT;
    float2 uv : TEXCOORD0;
};
struct Pixel {
    float4 clip : SV_Position;
    centroid float3 pos : POSITION;
    centroid float3 n : NORMAL;
    float4 t : TANGENT;
    float2 uv : TEXCOORD0;
};
Pixel VS(Vertex v) {
    Pixel p;
    float4 wp = mul(world,float4(v.pos,1));
    p.clip = mul(vp,wp);
    p.pos = wp.xyz;
    // Cofactors give the inverse transpose up to a scale, including mirrored instances.
    float3 x = world._m00_m10_m20, y = world._m01_m11_m21, z = world._m02_m12_m22;
    float flip = dot(x,cross(y,z)) < 0 ? -1 : 1;
    p.n = normalize(v.normal.x*cross(y,z) + v.normal.y*cross(z,x) + v.normal.z*cross(x,y))*flip;
    p.t = float4(mul((float3x3)world,v.tangent.xyz),v.tangent.w*flip);
    p.uv = v.uv;
    return p;
}

float3 encode(float3 c) {
    c = saturate(c);
    return lerp(c*12.92, 1.055*pow(c,1.0/2.4)-0.055, step(0.0031308,c));
}
float3 decode(float3 c) {
    return lerp(c/12.92,pow(abs((c+0.055)/1.055),2.4),step(0.04045,c));
}
float3 film(float3 c) {
    return saturate((c*(2.51*c+0.03))/(c*(2.43*c+0.59)+0.14));
}
float3 fresnel(float3 f0, float cosine) {
    float q = 1-saturate(cosine);
    return f0 + (1-f0)*q*q*q*q*q;
}
float3 direct(float3 n, float3 v, float3 l, float rough, float3 f0, float3 diffuse) {
    const float pi = 3.14159265;
    float3 h = normalize(v+l);
    float nl = saturate(dot(n,l)), nv = max(dot(n,v),0.001);
    float nh = saturate(dot(n,h));
    float a = rough*rough, a2 = a*a;
    float d = nh*nh*(a2-1)+1;
    float D = a2 / (pi*d*d);
    // Height-correlated Smith GGX visibility, including the 1/(4 NoL NoV) term.
    float vis = 0.5/max(0.0001, nl*sqrt(nv*nv*(1-a2)+a2) + nv*sqrt(nl*nl*(1-a2)+a2));
    float3 F = fresnel(f0,dot(v,h));
    return nl*((1-F)*diffuse/pi + D*vis*F);
}
float computeSpecularAO(float nv, float ao, float rough) {
    return saturate(pow(max(0,nv+ao),exp2(-16*rough-1))-1+ao);
}
float3 area(float3 pos, float3 lightPos, float3 aim, float3 power, float radius,
            float3 n, float3 v, float rough, float3 f0, float3 diffuse) {
    float3 delta = lightPos-pos;
    float dist2 = max(1e-5,dot(delta,delta));
    float3 l = delta*rsqrt(dist2);
    float spread = radius*rsqrt(dist2+radius*radius);
    float falloff = saturate(dot(l,normalize(lightPos-aim)))/(dist2+radius*radius);
    // Broaden the GGX lobe by the angular size of the emitter.
    return power*falloff*direct(n,v,l,min(1,sqrt(rough*rough+0.5*spread)),f0,diffuse);
}
float3 surfaceNormal(Pixel p) {
    float3 n = normalize(p.n);
    if (maps.z) {
        float3 t = p.t.xyz-n*dot(p.t.xyz,n);
        float handedness = p.t.w;
        float3 dx = ddx(p.pos), dy = ddy(p.pos);
        float2 du = ddx(p.uv), dv = ddy(p.uv);
        if (dot(t,t)<1e-12) {
            float3 a = cross(dy,n), b = cross(n,dx);
            t = a*du.x+b*dv.x;
            float3 bitangent = a*du.y+b*dv.y;
            handedness = sign(dot(cross(n,t),bitangent));
        }
        t *= rsqrt(max(dot(t,t),1e-24));
        float3 m = normalMap.Sample(materialSampler,p.uv).xyz*2-1;
        n = normalize(n*m.z + (t*m.x + cross(n,t)*handedness*m.y)*surface.z);
    }
    return n;
}
float4 GlassPS(Pixel p) : SV_Target {
    float3 n = surfaceNormal(p), v = normalize(eye.xyz-p.pos);
    if (dot(n,v) < 0) n = -n;
    float coverage = base.w;
    if (maps.x) coverage *= albedoMap.Sample(materialSampler,p.uv).a;
    float rough = surface.y;
    if (maps.y) rough *= mrMap.Sample(materialSampler,p.uv).g;
    rough = clamp(rough,.10,1);
    float F = fresnel(float3(.04,.04,.04),dot(n,v)).x;
    float3 reflection = envSpec.SampleLevel(clamped,reflect(-v,n),rough*5).rgb;
    reflection += area(p.pos,float3(-.2,.62,-.16),float3(0,-.28,-1.03),
                       float3(1,.97,.95)*2.30,.32,n,v,rough,1,0);
    // Limit bright softboxes and keep the view clear even at grazing incidence.
    float3 glass = reflection/(1+reflection)+float3(.045,.08,.12)*coverage*F;
    float opacity = min(saturate(coverage),.055*F);
    if (eye.w >= 0) glass = eye.w ? encode(film(glass)) : film(glass);
    return float4(glass,opacity);
}
float4 shade(Pixel p, bool front) {
    float3 n = surfaceNormal(p), v = normalize(eye.xyz-p.pos);
    if (front == (base.w < 0)) n = -n;
    float3 color = base.rgb;
    if (maps.x) color *= albedoMap.Sample(materialSampler,p.uv).rgb;
    float2 mr = surface.xy;
    if (maps.y) mr *= mrMap.Sample(materialSampler,p.uv).bg;
    float rough = clamp(mr.y,0.06,1);
    float ao = 1;
    if (emission.w) ao = lerp(1,aoMap.Sample(materialSampler,p.uv).r,emission.w);
    float3 glow = emission.rgb;
    if (maps.w) glow *= glowMap.Sample(materialSampler,p.uv).rgb;

    float nv = saturate(dot(n,v));
    float3 f0 = lerp(0.04,color,mr.x), diffuse = color*(1-mr.x);
    float3 r = reflect(-v,n);
    float2 lut = brdf.SampleLevel(clamped,float2(nv,rough),0).rg;
    float3 spec = envSpec.SampleLevel(clamped,r,rough*5).rgb*(f0*lut.x+lut.y);
    float3 indirect = irradiance.SampleLevel(clamped,n,0).rgb*diffuse*(1-fresnel(f0,nv))*ao
                    + spec*computeSpecularAO(nv,ao,rough);

    // cabin.py area lights, with Blender powers scaled to the filmic exposure.
    float3 lit = area(p.pos,float3(-0.2,0.62,-0.16),float3(0,-0.28,-1.03),
                      float3(1,0.97,0.95)*2.30,0.32,n,v,rough,f0,diffuse);
    lit += area(p.pos,float3(0.1,0.24,-1.9),float3(0,-0.2,-1),
                float3(0.86,0.86,1)*0.45,0.19,n,v,rough,f0,diffuse);
    lit += area(p.pos,float3(0.62,0.26,-0.5),float3(0.2,-0.3,-0.98),
                float3(1,0.72,0.5)*0.16,0.15,n,v,rough,f0,diffuse);
    lit += area(p.pos,float3(0,0.02,-0.55),float3(0,0.33,-0.97),
                float3(0.7,0.72,1)*0.055,0.13,n,v,rough,f0,diffuse);
    lit += area(p.pos,float3(0,-0.16,-0.70),float3(0,-0.28,-1.02),
                float3(0.55,0.28,1)*0.01,0.12,n,v,rough,f0,diffuse);
    lit += bounce.rgb*bounce.w*(direct(n,v,float3(0,0,-1),max(rough,0.45),f0,diffuse)
                              + diffuse*ao*saturate(0.35-0.25*n.z));
    // Alpha carries emissive coverage so polished reflections do not bloom.
    return float4((video.w ? color : indirect+lit)+glow,saturate(max(glow.r,max(glow.g,glow.b))));
}
float3 display(float2 uv) {
    // TEXCOORD_0 and the capture both start at top left. Keep filtering inside the crop.
    float2 lo = min(rect.xy,rect.zw), hi = max(rect.xy,rect.zw);
    float2 pad = min(video.xy,(hi-lo)*0.5);
    float2 coord = clamp(lerp(rect.xy,rect.zw,saturate(uv)),lo+pad,hi-pad);
    float3 c = game.SampleLevel(clamped,coord,0).rgb;
    if (video.z) c = decode(c);
    if (surface.w >= 2) {
        float2 edge = min(uv,1-uv);
        float d = surface.w == 3 ? 0.5-length(uv-0.5) : min(edge.x,edge.y);
        float glass = smoothstep(0,0.04,d);
        float lines = cos(uv.y*628.3185)*saturate(1-200*fwidth(uv.y));
        c *= (0.78+0.018*lines)*lerp(0.20,1,glass)*(1-0.32*dot(uv-0.5,uv-0.5));
        c += float3(0.003,0.006,0.009)*saturate(1-uv.y*2.7);
    }
    return c;
}
float4 PS(Pixel p, bool front : SV_IsFrontFace) : SV_Target {
    float4 c;
    [branch] if (surface.w) c = float4(display(p.uv),0);
    else c = shade(p,front);
    c.rgb = clamp(c.rgb,0,65000);
    if (eye.w < 0) return c;
    if (!surface.w) c.rgb = film(c.rgb);
    return float4(eye.w ? encode(c.rgb) : c.rgb,1);
}

// Fullscreen passes reuse t0 for HDR or blur input and t1 for the blurred image.
struct Quad { float4 pos : SV_Position; float2 uv : TEXCOORD0; };
Quad Fullscreen(uint id : SV_VertexID) {
    Quad q;
    q.uv = float2((id<<1)&2,id&2);
    q.pos = float4(q.uv*float2(2,-2)+float2(-1,1),0,1);
    return q;
}
float4 Extract(Quad q) : SV_Target {
    uint w,h;
    albedoMap.GetDimensions(w,h);
    float3 sum = 0;
    [unroll] for (int i=0; i<4; ++i) {
        float2 off = float2(i&1,i>>1)*2-1;
        float4 c = albedoMap.SampleLevel(clamped,q.uv+off/float2(w,h),0);
        float peak = max(c.r,max(c.g,c.b));
        sum += min(c.rgb,12)*c.a*saturate(1-1.0/max(peak,0.001));
    }
    return float4(sum*0.25,1);
}
float4 blur(float2 uv, float2 axis) {
    uint w,h;
    albedoMap.GetDimensions(w,h);
    float2 stepUV = axis/float2(w,h);
    float4 c = albedoMap.SampleLevel(clamped,uv,0)*0.227027;
    [unroll] for (int i=-1;i<=1;i+=2) {
        c += albedoMap.SampleLevel(clamped,uv+i*stepUV*1.384615,0)*0.316216;
        c += albedoMap.SampleLevel(clamped,uv+i*stepUV*3.230769,0)*0.070270;
    }
    return c;
}
float4 BlurX(Quad q) : SV_Target { return blur(q.uv,float2(1,0)); }
float4 BlurY(Quad q) : SV_Target { return blur(q.uv,float2(0,1)); }
float4 CompositeSrgb(Quad q) : SV_Target {
    float3 hdr = albedoMap.SampleLevel(clamped,q.uv,0).rgb;
    return float4(film(hdr+0.12*mrMap.SampleLevel(clamped,q.uv,0).rgb),1);
}
float4 Composite(Quad q) : SV_Target { return float4(encode(CompositeSrgb(q).rgb),1); }
)";

bool srgb(DXGI_FORMAT format) {
    return format == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB ||
           format == DXGI_FORMAT_B8G8R8A8_UNORM_SRGB || format == DXGI_FORMAT_B8G8R8X8_UNORM_SRGB;
}

Vec4 pack(Vec3 v, float w = 1.f) { return {v.x,v.y,v.z,w}; }

// Tangent-space Hammersley samples. For the specular prefilter V=N, so
// each reflected direction and its cosine weight can be reused across a mip.
constexpr unsigned sampleCount = 512;
std::array<Vec3,sampleCount> hemisphere(float roughness, bool diffuse, unsigned count = sampleCount) {
    std::array<Vec3,sampleCount> samples{};
    const float a = roughness*roughness;
    for (unsigned i = 0; i < count; ++i) {
        float u = 0, bit = .5f;
        for (unsigned j = i; j; j >>= 1, bit *= .5f) u += bit * (j & 1);
        const float phi = 2*kPi*i/count;
        const float z = std::sqrt(diffuse ? 1-u : (1-u)/(1+(a*a-1)*u));
        const float r = std::sqrt(std::max(0.f,1-z*z));
        samples[i] = {r*std::cos(phi), r*std::sin(phi), z};
    }
    return samples;
}

Vec3 cubeDirection(UINT face, float u, float v) {
    const Vec3 directions[] = {{1,-v,-u},{-1,-v,u},{u,1,v},{u,-1,-v},{u,-v,1},{-u,-v,-1}};
    return normalize(directions[face]);
}

Vec3 environment(Vec3 d) {
    // Softbox directions are measured from the instrument panel toward each light.
    const auto strip = [d](Vec3 axis, Vec3 side, float width, float height) {
        const float z = dot(d,axis);
        if (z < .85f) return 0.f;
        const float edge = std::max(std::abs(dot(d,side))-width*z,
                                    std::abs(dot(d,cross(axis,side)))-height*z);
        return std::clamp(.5f-edge*50.f,0.f,1.f);
    };
    Vec3 radiance = lerp({.032f,.030f,.034f},{.009f,.012f,.021f},std::clamp(.5f+d.y*2,0.f,1.f));
    radiance = radiance + Vec3{1,.97f,.95f} * (4.8f*strip({-.158f,.710f,.686f},{.975f,0,.224f},.36f,.12f));
    radiance = radiance + Vec3{.86f,.86f,1} * (2.f*strip({.099f,.437f,-.894f},{.994f,0,.11f},.35f,.06f));
    return radiance + Vec3{1,.72f,.5f} * (.85f*strip({.495f,.660f,.566f},{.753f,0,-.659f},.18f,.18f));
}

constexpr DXGI_FORMAT hdrFormat = DXGI_FORMAT_R16G16B16A16_FLOAT;
HRESULT buildCube(ID3D11Device* device, bool diffuse, ID3D11ShaderResourceView** srv) {
    using DirectX::PackedVector::XMHALF4;
    D3D11_TEXTURE2D_DESC desc{};
    desc.Width = desc.Height = diffuse ? 32 : 128;
    desc.ArraySize = 6;
    desc.MipLevels = diffuse ? 1 : 6;
    desc.Format = hdrFormat;
    desc.SampleDesc.Count = 1;
    desc.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    desc.MiscFlags = D3D11_RESOURCE_MISC_TEXTURECUBE;
    desc.Usage = D3D11_USAGE_IMMUTABLE;
    std::vector<std::vector<XMHALF4>> pixels(desc.ArraySize*desc.MipLevels);
    std::vector<D3D11_SUBRESOURCE_DATA> data(pixels.size());
    for (UINT mip = 0; mip < desc.MipLevels; ++mip) {
        const UINT size = desc.Width >> mip;
        // Narrow lobes on the larger mips need fewer directions.
        const unsigned count = mip == 1 ? 128 : mip == 2 ? 256 : sampleCount;
        auto directions = hemisphere(mip/5.f,diffuse,count);
        float weight = 0;
        for (unsigned i = 0; i < count; ++i) {
            auto& h = directions[i];
            if (!diffuse) h = h*(2*h.z)-Vec3{0,0,1};
            weight += diffuse ? 1.f : std::max(0.f,h.z);
        }
        for (UINT face = 0; face < 6; ++face) {
            const UINT index = D3D11CalcSubresource(mip,face,desc.MipLevels);
            auto& texels = pixels[index];
            texels.reserve(size*size);
            for (UINT y = 0; y < size; ++y) for (UINT x = 0; x < size; ++x) {
                const Vec3 n = cubeDirection(face,(2*x+1.f)/size-1,(2*y+1.f)/size-1);
                Vec3 c{};
                if (!diffuse && mip == 0) {
                    c = environment(n);
                } else {
                    const Vec3 t = normalize(cross(std::abs(n.y)<.99f ? Vec3{0,1,0} : Vec3{1,0,0},n));
                    const Vec3 b = cross(n,t);
                    for (unsigned i = 0; i < count; ++i) {
                        const Vec3& l = directions[i];
                        if (l.z <= 0) continue;
                        c = c + environment(t*l.x + b*l.y + n*l.z)*(diffuse ? 1.f : l.z);
                    }
                    c = c/weight; // cosine-weighted diffuse stores irradiance / pi
                }
                texels.emplace_back(c.x,c.y,c.z,1.f);
            }
            data[index] = {texels.data(),UINT(size*sizeof(XMHALF4)),0};
        }
    }
    ComPtr<ID3D11Texture2D> tex;
    HRESULT hr = device->CreateTexture2D(&desc,data.data(),&tex);
    return FAILED(hr) ? hr : device->CreateShaderResourceView(tex.Get(),nullptr,srv);
}

HRESULT buildBrdf(ID3D11Device* device, ID3D11ShaderResourceView** srv) {
    using DirectX::PackedVector::XMHALF2;
    constexpr UINT size = 128;
    std::vector<XMHALF2> lut;
    lut.reserve(size*size);
    for (UINT y = 0; y < size; ++y) {
        const float rough = (y+.5f)/size, k = rough*rough*.5f;
        const auto samples = hemisphere(rough,false);
        const auto smith = [k](float cosine) { return cosine/(cosine*(1-k)+k); };
        for (UINT x = 0; x < size; ++x) {
            const float nv = (x+.5f)/size;
            const Vec3 v{std::sqrt(1-nv*nv),0,nv};
            float scale = 0, bias = 0;
            for (const Vec3& h : samples) {
                const float vh = std::clamp(dot(v,h),0.f,1.f);
                const float nl = 2*vh*h.z-nv;
                if (nl <= 0) continue;
                const float visibility = smith(nv)*smith(nl)*vh/(h.z*nv);
                const float q = 1-vh, fc = q*q*q*q*q;
                scale += (1-fc)*visibility;
                bias += fc*visibility;
            }
            lut.emplace_back(scale/sampleCount,bias/sampleCount);
        }
    }
    D3D11_TEXTURE2D_DESC desc{};
    desc.Width = desc.Height = size;
    desc.ArraySize = desc.MipLevels = desc.SampleDesc.Count = 1;
    desc.Format = DXGI_FORMAT_R16G16_FLOAT;
    desc.BindFlags = D3D11_BIND_SHADER_RESOURCE;
    desc.Usage = D3D11_USAGE_IMMUTABLE;
    D3D11_SUBRESOURCE_DATA data{lut.data(),size*sizeof(XMHALF2),0};
    ComPtr<ID3D11Texture2D> tex;
    HRESULT hr = device->CreateTexture2D(&desc,&data,&tex);
    return FAILED(hr) ? hr : device->CreateShaderResourceView(tex.Get(),nullptr,srv);
}

} // namespace

struct D3d11Renderer::Constants {
    Mat4 vp, world;
    Vec4 eye, bounce, base, emission;
    Vec4 surface{0,0.54f,1,0}, maps{0,0,0,0};
    UvRect rect{};
    Vec4 video{0,0,0,0};
};

bool D3d11Renderer::init(ID3D11Device* device, ID3D11DeviceContext* context, std::string& outError) {
    shutdown();
    outError.clear();
    if (!device || !context) {
        outError = "Missing D3D11 device or context";
        return false;
    }
    const auto check = [&](HRESULT hr, const char* operation) {
        if (SUCCEEDED(hr)) return true;
        outError = std::string(operation) + " HRESULT " + std::to_string(hr);
        shutdown();
        return false;
    };
    const auto compile = [&](const char* entry, const char* profile, ID3DBlob** code) {
        ComPtr<ID3DBlob> errors;
        HRESULT hr = D3DCompile(shader, sizeof(shader)-1, "cockpit", nullptr, nullptr, entry, profile,
            D3DCOMPILE_ENABLE_STRICTNESS | D3DCOMPILE_WARNINGS_ARE_ERRORS, 0, code, &errors);
        if (check(hr, entry)) return true;
        if (errors) outError += static_cast<const char*>(errors->GetBufferPointer());
        return false;
    };
    ComPtr<ID3DBlob> vs,ps;
    if (!compile("VS","vs_5_0",&vs) || !compile("PS","ps_5_0",&ps)) return false;
    if (!check(device->CreateVertexShader(vs->GetBufferPointer(), vs->GetBufferSize(), nullptr, &vs_), "VS") ||
        !check(device->CreatePixelShader(ps->GetBufferPointer(), ps->GetBufferSize(), nullptr, &ps_), "PS"))
        return false;
    ComPtr<ID3DBlob> quad;
    const auto pixelShader = [&](const char* name, ID3D11PixelShader** output) {
        ComPtr<ID3DBlob> code;
        return compile(name,"ps_5_0",&code) &&
               check(device->CreatePixelShader(code->GetBufferPointer(),code->GetBufferSize(),nullptr,output),name);
    };
    if (!compile("Fullscreen","vs_5_0",&quad) ||
        !check(device->CreateVertexShader(quad->GetBufferPointer(),quad->GetBufferSize(),nullptr,&fullscreen_),"Fullscreen") ||
        !pixelShader("GlassPS",&glassPs_) ||
        !pixelShader("Extract",&extract_) || !pixelShader("BlurX",&blurX_) || !pixelShader("BlurY",&blurY_) ||
        !pixelShader("Composite",&composite_) || !pixelShader("CompositeSrgb",&compositeSrgb_)) return false;

    D3D11_DEPTH_STENCIL_DESC depth{};
    depth.DepthEnable = TRUE;
    depth.DepthWriteMask = D3D11_DEPTH_WRITE_MASK_ZERO;
    depth.DepthFunc = D3D11_COMPARISON_LESS_EQUAL;
    // Preserve the HDR target's emissive bloom mask underneath the glass.
    D3D11_BLEND_DESC blend{};
    blend.RenderTarget[0] = {TRUE, D3D11_BLEND_SRC_ALPHA, D3D11_BLEND_INV_SRC_ALPHA, D3D11_BLEND_OP_ADD,
                             D3D11_BLEND_ZERO, D3D11_BLEND_ONE, D3D11_BLEND_OP_ADD,
                             D3D11_COLOR_WRITE_ENABLE_ALL};
    if (!check(device->CreateDepthStencilState(&depth,&glassDepth_),"Glass depth") ||
        !check(device->CreateBlendState(&blend,&glassBlend_),"Glass blend")) return false;

    using Vertex = GltfCockpit::Vertex;
    const D3D11_INPUT_ELEMENT_DESC layout[] = {
        {"POSITION",0,DXGI_FORMAT_R32G32B32_FLOAT,0,offsetof(Vertex,position),D3D11_INPUT_PER_VERTEX_DATA,0},
        {"NORMAL",0,DXGI_FORMAT_R32G32B32_FLOAT,0,offsetof(Vertex,normal),D3D11_INPUT_PER_VERTEX_DATA,0},
        {"TANGENT",0,DXGI_FORMAT_R32G32B32A32_FLOAT,0,offsetof(Vertex,tangent),D3D11_INPUT_PER_VERTEX_DATA,0},
        {"TEXCOORD",0,DXGI_FORMAT_R32G32_FLOAT,0,offsetof(Vertex,uv),D3D11_INPUT_PER_VERTEX_DATA,0}
    };
    if (!check(device->CreateInputLayout(layout,4,vs->GetBufferPointer(),vs->GetBufferSize(),&layout_),
               "Cockpit layout")) return false;

    D3D11_SAMPLER_DESC samp{};
    samp.Filter = D3D11_FILTER_ANISOTROPIC;
    samp.MaxAnisotropy = 8;
    samp.AddressU = samp.AddressV = samp.AddressW = D3D11_TEXTURE_ADDRESS_WRAP;
    samp.MaxLOD = D3D11_FLOAT32_MAX;
    samp.ComparisonFunc = D3D11_COMPARISON_NEVER;
    D3D11_RASTERIZER_DESC rs{};
    rs.FillMode = D3D11_FILL_SOLID;
    rs.CullMode = D3D11_CULL_NONE;
    rs.FrontCounterClockwise = TRUE;
    rs.DepthClipEnable = TRUE;
    rs.MultisampleEnable = TRUE;
    if (!check(device->CreateSamplerState(&samp,&sampler_),"Cockpit sampler") ||
        !check(device->CreateRasterizerState(&rs,&raster_),"Cockpit rasterizer")) return false;

    samp.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
    samp.AddressU = samp.AddressV = samp.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
    rs.CullMode = D3D11_CULL_BACK;
    if (!check(device->CreateSamplerState(&samp,&clamp_),"Clamp sampler") ||
        !check(device->CreateRasterizerState(&rs,&backCull_),"Back culling")) return false;
    rs.FrontCounterClockwise = FALSE;
    if (!check(device->CreateRasterizerState(&rs,&mirroredCull_),"Mirrored culling") ||
        !check(buildCube(device,false,&specular_),"Specular IBL") ||
        !check(buildCube(device,true,&irradiance_),"Diffuse IBL") ||
        !check(buildBrdf(device,&brdf_),"GGX LUT")) return false;

    static_assert(sizeof(Constants) == 256);
    D3D11_BUFFER_DESC desc{};
    desc.ByteWidth = sizeof(Constants);
    desc.Usage = D3D11_USAGE_DYNAMIC;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
    desc.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
    if (!check(device->CreateBuffer(&desc,nullptr,&constants_),"Cockpit constants")) return false;

    // Reuse one indexed unit sphere for the glove, joint armor and fingertip lights.
    constexpr UINT rings = 12, slices = 20;
    std::vector<Vertex> vertices;
    std::vector<uint32_t> indices;
    for (UINT i = 0; i <= rings; ++i) {
        const float a = kPi * i / rings;
        for (UINT j = 0; j < slices; ++j) {
            const float b = 2*kPi * j / slices;
            Vec3 n{std::sin(a)*std::cos(b),std::cos(a),std::sin(a)*std::sin(b)};
            vertices.push_back({n,n,{-std::sin(b),0,std::cos(b),1},{}});
            if (i == rings) continue;
            const UINT u = i*slices+j, v = i*slices+(j+1)%slices;
            indices.insert(indices.end(), {u,v,u+slices,v,v+slices,u+slices});
        }
    }
    handCount_ = static_cast<UINT>(indices.size());
    desc.Usage = D3D11_USAGE_IMMUTABLE;
    desc.CPUAccessFlags = 0;
    desc.ByteWidth = static_cast<UINT>(vertices.size()*sizeof(Vertex));
    desc.BindFlags = D3D11_BIND_VERTEX_BUFFER;
    D3D11_SUBRESOURCE_DATA initData{vertices.data(),0,0};
    if (!check(device->CreateBuffer(&desc,&initData,&handVertices_),"Glove vertices")) return false;
    desc.ByteWidth = handCount_*sizeof(uint32_t);
    desc.BindFlags = D3D11_BIND_INDEX_BUFFER;
    initData.pSysMem = indices.data();
    if (!check(device->CreateBuffer(&desc,&initData,&handIndices_),"Glove indices")) return false;
    device_ = device;
    context_ = context;
    return true;
}

void D3d11Renderer::shutdown() { *this = D3d11Renderer{}; }

bool D3d11Renderer::Scene::create(ID3D11Device* device, UINT w, UINT h, UINT count) {
    width = w;
    height = h;
    samples = count;
    D3D11_TEXTURE2D_DESC desc{};
    desc.Width = w;
    desc.Height = h;
    desc.ArraySize = desc.MipLevels = 1;
    desc.SampleDesc.Count = count;
    desc.Format = DXGI_FORMAT_D24_UNORM_S8_UINT;
    desc.BindFlags = D3D11_BIND_DEPTH_STENCIL;
    ComPtr<ID3D11Texture2D> z;
    if (FAILED(device->CreateTexture2D(&desc,nullptr,&z)) ||
        FAILED(device->CreateDepthStencilView(z.Get(),nullptr,&depth))) return false;

    desc.Format = hdrFormat;
    const auto allocate = [&](Target& target, UINT flags) {
        desc.BindFlags = flags;
        if (FAILED(device->CreateTexture2D(&desc,nullptr,&target.texture))) return false;
        if ((flags & D3D11_BIND_RENDER_TARGET) &&
            FAILED(device->CreateRenderTargetView(target.texture.Get(),nullptr,&target.rtv))) return false;
        return !(flags & D3D11_BIND_SHADER_RESOURCE) ||
               SUCCEEDED(device->CreateShaderResourceView(target.texture.Get(),nullptr,&target.srv));
    };
    constexpr UINT both = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
    if (!allocate(color,count == 1 ? both : UINT(D3D11_BIND_RENDER_TARGET))) return false;
    desc.SampleDesc.Count = 1;
    if (count > 1 && !allocate(resolved,D3D11_BIND_SHADER_RESOURCE)) return false;
    desc.Width = (w+3)/4;
    desc.Height = (h+3)/4;
    return allocate(bloom[0],both) && allocate(bloom[1],both);
}

bool D3d11Renderer::beginScenePass(uint32_t width, uint32_t height, const float clearColor[4]) {
    if (!context_ || active_ || !width || !height || !clearColor) return false;
    if (scene_.width != width || scene_.height != height) {
        UINT colorLevels = 0, depthLevels = 0, support = 0;
        const bool msaa = SUCCEEDED(device_->CheckMultisampleQualityLevels(hdrFormat,4,&colorLevels)) &&
            SUCCEEDED(device_->CheckMultisampleQualityLevels(DXGI_FORMAT_D24_UNORM_S8_UINT,4,&depthLevels)) &&
            SUCCEEDED(device_->CheckFormatSupport(hdrFormat,&support)) &&
            (support & D3D11_FORMAT_SUPPORT_MULTISAMPLE_RESOLVE) && colorLevels && depthLevels;
        scene_ = {};
        if (!msaa || !scene_.create(device_.Get(),width,height,4)) {
            scene_ = {};
            if (!scene_.create(device_.Get(),width,height,1)) {
                scene_ = {};
                return false;
            }
        }
    }
    active_ = true;
    const D3D11_VIEWPORT viewport{0,0,float(width),float(height),0,1};
    context_->RSSetViewports(1,&viewport);
    context_->OMSetRenderTargets(1,scene_.color.rtv.GetAddressOf(),sceneDsv());
    context_->ClearRenderTargetView(sceneRtv(),clearColor);
    context_->ClearDepthStencilView(sceneDsv(),D3D11_CLEAR_DEPTH|D3D11_CLEAR_STENCIL,1,0);
    return true;
}

void D3d11Renderer::endScenePassAndResolve(ID3D11RenderTargetView* targetRtv, uint32_t width,
                                           uint32_t height, bool targetIsSrgb) {
    if (!active_) return;
    active_ = false;
    auto* ctx = context_.Get();
    ctx->OMSetRenderTargets(0,nullptr,nullptr);
    if (!targetRtv || !width || !height) return;
    auto* hdr = scene_.color.srv.Get();
    if (scene_.samples > 1) {
        ctx->ResolveSubresource(scene_.resolved.texture.Get(),0,scene_.color.texture.Get(),0,hdrFormat);
        hdr = scene_.resolved.srv.Get();
    }
    ctx->IASetInputLayout(nullptr);
    ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    ctx->VSSetShader(fullscreen_.Get(),nullptr,0);
    ctx->GSSetShader(nullptr,nullptr,0);
    ctx->PSSetSamplers(1,1,clamp_.GetAddressOf());
    ctx->RSSetState(raster_.Get());
    ctx->OMSetBlendState(nullptr,nullptr,UINT32_MAX);
    ctx->OMSetDepthStencilState(nullptr,0);
    const auto pass = [&](ID3D11RenderTargetView* out, ID3D11PixelShader* ps,
                          ID3D11ShaderResourceView* input, ID3D11ShaderResourceView* glow = nullptr) {
        ID3D11ShaderResourceView* views[]{input,glow};
        ctx->OMSetRenderTargets(1,&out,nullptr);
        ctx->PSSetShaderResources(0,2,views);
        ctx->PSSetShader(ps,nullptr,0);
        ctx->Draw(3,0);
        ID3D11ShaderResourceView* clear[2]{};
        ctx->PSSetShaderResources(0,2,clear);
    };
    const D3D11_VIEWPORT bloomViewport{0,0,float((scene_.width+3)/4),float((scene_.height+3)/4),0,1};
    ctx->RSSetViewports(1,&bloomViewport);
    auto& a = scene_.bloom[0];
    auto& b = scene_.bloom[1];
    pass(a.rtv.Get(),extract_.Get(),hdr);
    pass(b.rtv.Get(),blurX_.Get(),a.srv.Get());
    pass(a.rtv.Get(),blurY_.Get(),b.srv.Get());
    const D3D11_VIEWPORT full{0,0,float(width),float(height),0,1};
    ctx->RSSetViewports(1,&full);
    D3D11_RENDER_TARGET_VIEW_DESC desc{};
    targetRtv->GetDesc(&desc);
    pass(targetRtv,(targetIsSrgb || srgb(desc.Format)) ? compositeSrgb_.Get() : composite_.Get(),hdr,a.srv.Get());
}

void D3d11Renderer::begin(const EyeView& eye, ID3D11Buffer* vertices, ID3D11Buffer* indices, Constants& data) {
    auto* ctx = context_.Get();
    data.eye = pack(eye.eyePos,-1.f);
    if (!active_) {
        ComPtr<ID3D11RenderTargetView> target;
        ctx->OMGetRenderTargets(1,&target,nullptr);
        D3D11_RENDER_TARGET_VIEW_DESC desc{};
        if (target) target->GetDesc(&desc);
        data.eye.w = srgb(desc.Format) ? 0.f : 1.f;
    }
    data.vp = Mat4::multiply(eye.proj,eye.view);
    const D3D11_VIEWPORT viewport{0,0,static_cast<float>(eye.width),static_cast<float>(eye.height),0,1};
    ctx->RSSetViewports(1,&viewport);
    ctx->RSSetState(raster_.Get());
    ctx->OMSetDepthStencilState(nullptr,0);
    ctx->OMSetBlendState(nullptr,nullptr,UINT32_MAX);
    ctx->IASetInputLayout(layout_.Get());
    ctx->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    const UINT stride = sizeof(GltfCockpit::Vertex), offset = 0;
    ctx->IASetVertexBuffers(0,1,&vertices,&stride,&offset);
    ctx->IASetIndexBuffer(indices,DXGI_FORMAT_R32_UINT,0);
    ctx->VSSetShader(vs_.Get(),nullptr,0);
    ctx->GSSetShader(nullptr,nullptr,0);
    ctx->PSSetShader(ps_.Get(),nullptr,0);
    ctx->VSSetConstantBuffers(0,1,constants_.GetAddressOf());
    ctx->PSSetConstantBuffers(0,1,constants_.GetAddressOf());
    ID3D11SamplerState* samplers[]{sampler_.Get(),clamp_.Get()};
    ctx->PSSetSamplers(0,2,samplers);
    ID3D11ShaderResourceView* ibl[]{specular_.Get(),irradiance_.Get(),brdf_.Get()};
    ctx->PSSetShaderResources(6,3,ibl);
}

void D3d11Renderer::draw(const Constants& data, uint32_t count, uint32_t first) {
    D3D11_MAPPED_SUBRESOURCE mapped{};
    if (FAILED(context_->Map(constants_.Get(),0,D3D11_MAP_WRITE_DISCARD,0,&mapped))) return;
    std::memcpy(mapped.pData,&data,sizeof(data));
    context_->Unmap(constants_.Get(),0);
    context_->DrawIndexed(count,first,0);
}

void D3d11Renderer::renderCockpit(const GltfCockpit& cockpit, const RenderParams& params) {
    renderGeometry(cockpit,params,nullptr,false);
}

void D3d11Renderer::renderModel(const GltfCockpit& model, const EyeView& eye, const Mat4& worldTransform,
                                const Vec3& ambientColor, float ambientIntensity, bool isUnlitOrBoosted) {
    RenderParams params{};
    params.eye = eye;
    params.ambientBounceColor = ambientColor;
    params.ambientBounceIntensity = ambientIntensity;
    renderGeometry(model,params,&worldTransform,isUnlitOrBoosted);
}

void D3d11Renderer::renderGeometry(const GltfCockpit& cockpit, const RenderParams& params,
                                   const Mat4* transform, bool unlit) {
    if (!context_ || !cockpit.isLoaded()) return;
    Constants data{};
    begin(params.eye,cockpit.vertices_.Get(),cockpit.indices_.Get(),data);
    data.bounce = pack(params.ambientBounceColor,params.ambientBounceIntensity);
    if (params.gameTextureSrv) {
        D3D11_SHADER_RESOURCE_VIEW_DESC desc{};
        params.gameTextureSrv->GetDesc(&desc);
        ComPtr<ID3D11Resource> resource;
        ComPtr<ID3D11Texture2D> texture;
        params.gameTextureSrv->GetResource(&resource);
        if (SUCCEEDED(resource.As(&texture))) {
            D3D11_TEXTURE2D_DESC tex{};
            texture->GetDesc(&tex);
            data.video = {0.5f/tex.Width,0.5f/tex.Height,srgb(desc.Format) ? 0.f : 1.f,0};
        }
    }
    data.video.w = unlit ? 1.f : 0.f;
    context_->PSSetShaderResources(5,1,&params.gameTextureSrv);
    const auto& anim = params.anim;
    const bool active[] = {anim.ledWarningHull,anim.ledWarningShield,anim.ledAfterburner,anim.ledTargetLock};
    constexpr Vec3 lights[] = {{1,0.01f,0.003f},{1,0.38f,0.008f},{0.01f,0.78f,1},{0.03f,1,0.09f}};
    size_t previous = SIZE_MAX;
    for (size_t index = 0; index < cockpit.draws_.size(); ++index) {
        if (index == cockpit.opaqueCount_) {
            context_->OMSetDepthStencilState(glassDepth_.Get(),0);
            context_->OMSetBlendState(glassBlend_.Get(),nullptr,UINT32_MAX);
            context_->RSSetState(raster_.Get());
            context_->PSSetShader(glassPs_.Get(),nullptr,0);
        }
        const auto& drawCall = cockpit.draws_[index];
        const bool screen = drawCall.node == cockpit.screen_;
        if (screen && params.skipViewscreenMesh) continue;
        const auto& node = cockpit.nodes_[drawCall.node];
        const auto& mat = cockpit.materials_[drawCall.material];
        data.world = transform ? Mat4::multiply(*transform,node.world) : node.world;
        data.base = mat.base;
        Vec3 emission = mat.emissive * mat.emissiveStrength;
        data.surface = {mat.metallic,mat.roughness,mat.normalScale,0};
        if (!transform && node.button >= 0) {
            const float glow = std::clamp(anim.buttonHoverGlow[node.button],0.f,1.f);
            emission = emission + Vec3{0.03f,0.55f,1.2f}*glow;
        }
        if (!transform && node.led >= 0) {
            data.base = pack(lights[node.led]*0.11f);
            emission = lights[node.led]*(active[node.led] ? 3.2f : 0.018f);
        }
        if (!mat.transparent) {
            const auto& m = data.world;
            const bool reflected = dot(m.transformDirection({1,0,0}),
                                       cross(m.transformDirection({0,1,0}),m.transformDirection({0,0,1}))) < 0;
            context_->RSSetState(mat.doubleSided ? raster_.Get() : reflected ? mirroredCull_.Get() : backCull_.Get());
            data.base.w = mat.doubleSided && reflected ? -1.f : 1.f;
        }
        data.emission = pack(emission,mat.maps[4] ? mat.occlusionStrength : 0.f);
        if (params.gameTextureSrv && (screen || (node.mfd >= 0 && params.liveMfdsEnabled))) {
            data.surface.w = screen ? 1.f : node.mfd == 0 ? 3.f : 2.f;
            data.rect = screen ? params.viewportUv : params.mfdUvs[node.mfd];
        }
        if (previous != drawCall.material) {
            previous = drawCall.material;
            ID3D11ShaderResourceView* views[5]{};
            for (size_t i = 0; i < mat.maps.size(); ++i) views[i] = mat.maps[i].Get();
            data.maps = {views[0] ? 1.f : 0.f,views[1] ? 1.f : 0.f,
                         views[2] ? 1.f : 0.f,views[3] ? 1.f : 0.f};
            context_->PSSetShaderResources(0,5,views);
        }
        draw(data,drawCall.count,drawCall.first);
    }
    if (cockpit.opaqueCount_ < cockpit.draws_.size()) {
        context_->OMSetDepthStencilState(nullptr,0);
        context_->OMSetBlendState(nullptr,nullptr,UINT32_MAX);
    }
    ID3D11ShaderResourceView* clear[9]{};
    context_->PSSetShaderResources(0,9,clear);
}

void D3d11Renderer::renderHandProxy(const EyeView& eye, const HandPose& hand, bool isRightHand) {
    if (!context_ || !hand.tracked) return;
    Constants data{};
    begin(eye,handVertices_.Get(),handIndices_.Get(),data);
    const Mat4 pose = Mat4::trs(hand.position,hand.orientation,{isRightHand ? 1.f : -1.f,1,1});
    struct Finish { Vec3 color; float metal, roughness; };
    const Finish glove{{.024f,.027f,.032f},0,.83f}, armor{{.095f,.105f,.12f},.62f,.48f};
    const Vec3 accent = isRightHand ? Vec3{0.02f,0.71f,1} : Vec3{1,0.38f,0.05f};
    const float grip = std::clamp(hand.grip,0.f,1.f), trigger = std::clamp(hand.trigger,0.f,1.f);
    const auto part = [&](Vec3 center, Vec3 radius, Finish finish, Vec3 light = {}, float yaw = 0.f) {
        data.world = Mat4::multiply(pose,Mat4::trs(center,quatFromAxisAngle({0,1,0},yaw),radius));
        data.base = pack(finish.color,isRightHand ? 1.f : -1.f);
        data.emission = pack(light*.42f,0);
        data.surface = {finish.metal,finish.roughness,1,0};
        draw(data,handCount_,0);
    };
    part({0,0,0},{.041f,.025f,.055f},glove);
    part({0,.018f,0},{.034f,.011f,.038f},armor);
    part({0,0,.043f},{.043f,.029f,.023f},armor);
    part({0,.001f,.041f},{.044f,.030f,.006f},glove,accent*(.15f+grip));
    part({-.041f,-.006f,-.017f},{.014f,.015f,.036f},glove,{},.52f);
    for (int i = 0; i < 3; ++i) {
        const float x = -.006f + i*.018f;
        part({x,-.009f-grip*.012f,-.043f},{.010f,.018f,.026f-grip*.009f},glove);
        part({x,.005f-grip*.012f,-.044f},{.009f,.010f,.015f},armor);
    }
    part({-.024f,.002f,-.068f},{.011f,.012f,.047f},glove);
    part({-.024f,.009f,-.076f},{.009f,.007f,.023f},armor);
    part({-.024f,.002f,-.110f},{.009f,.009f,.009f},glove,accent*(.38f+trigger*1.8f));
    ID3D11ShaderResourceView* clear[3]{};
    context_->PSSetShaderResources(6,3,clear);
}

} // namespace ttf::vr::rt
