#include "viewport_screen.h"

#include <chrono>
#include <cstring>
#include <d3dcompiler.h>
#include <stdexcept>

namespace ttf::vr::rt {
namespace {
constexpr unsigned columns = 64, rows = 24;
struct Vertex { Vec3 position; Vec2 uv; };

constexpr char shaders[] = R"(
cbuffer Scene : register(b0) {
    float4x4 viewProj;
    float4x4 camera;
    float4 projection;
    float4 crop;
    float4 params; // nominal width, height, theater opacity, time
    float4 origin;
    float4 hit;
};
Texture2D<float4> image : register(t0);
SamplerState linearClamp : register(s0);
RWTexture2D<float4> outputTex : register(u0);

[numthreads(8,8,1)]
void Downsample(uint3 id : SV_DispatchThreadID) {
    outputTex[id.xy] = image.SampleLevel(linearClamp, (id.xy + .5)/16, 0);
}

struct Varying { float4 pos : SV_Position; float2 uv : TEXCOORD; };

Varying ScreenVS(float3 p : POSITION, float2 uv : TEXCOORD) {
    Varying o;
    o.pos = mul(float4(p,1), viewProj);
    o.uv = uv;
    return o;
}

float4 ScreenPS(Varying i) : SV_Target {
    float3 rgb = image.Sample(linearClamp, lerp(crop.xy, crop.zw, i.uv)).rgb;
    float2 margin = min(i.uv, 1-i.uv);
    if (params.z == 0)
        return float4(rgb,smoothstep(0,.04,margin.x)*smoothstep(0,.04,margin.y));
    float2 border = margin * params.xy;
    float d = min(border.x,border.y);
    float aa = max(.0005,fwidth(d));
    float frame = 1-smoothstep(.009,.009+aa,d);
    float rim = 1-smoothstep(.0008,.0008+aa,abs(d-.005));
    float3 edge = min(border.x,border.y)<.01 && max(border.x,border.y)<.11
        ? float3(.62,.31,.082) : float3(.16,.32,.39);
    float3 steel = float3(.024,.029,.036)+.018*saturate(d*100);
    return float4(lerp(rgb,lerp(steel,edge,rim),frame),1);
}

Varying FullVS(uint id : SV_VertexID) {
    Varying o;
    o.uv = float2((id<<1)&2,id&2);
    o.pos = float4(o.uv*float2(2,-2)+float2(-1,1),0,1);
    return o;
}

float2 tangentRay(float2 uv) {
    return (uv*float2(2,-2)+float2(-1,1)+projection.zw)/projection.xy;
}

float4 hashCell(float3 cell) {
    float4 p = frac(cell.xyzx*float4(.1031,.1030,.0973,.1099));
    p += dot(p,p.wzxy+33.33);
    return frac((p.xxyz+p.yzzw)*p.zywx);
}
float cloudNoise(float3 p) {
    float3 cell = floor(p), f = frac(p);
    f *= f*(3-2*f);
    float4 corners = 0;
    // Interpolate the eight lattice corners in direction space, without a UV seam.
    [unroll] for (int i=0; i<4; ++i) {
        float3 a = cell+float3(0,i&1,i>>1);
        corners[i] = lerp(hashCell(a).x,hashCell(a+float3(1,0,0)).x,f.x);
    }
    float2 yz = lerp(corners.xz,corners.yw,f.y);
    return lerp(yz.x,yz.y,f.z);
}
float3 starLayer(float3 ray, float grid, float radius, float pixelWidth) {
    // Project jittered cell centers in a thin shell onto the unit sphere.
    // The inset keeps the star footprint inside its cell after projection.
    float3 cell = floor(ray*grid);
    float4 seed = hashCell(cell);
    float3 center = cell+.28+.44*seed.xyz;
    float shell = 1-smoothstep(.06,.12,abs(length(center)-grid));
    float3 delta = ray-normalize(center);
    // Widen subpixel stars with a Gaussian pixel filter, conserving energy.
    float variance = radius*radius+.12*pixelWidth*pixelWidth;
    float glow = exp(-.5*dot(delta,delta)/variance)*radius*radius/variance;
    float3 tint = lerp(float3(.66,.81,1),float3(1,.86,.72),seed.y);
    return tint*(shell*glow*seed.w*seed.w);
}
float4 DomePS(Varying i) : SV_Target {
    // Analytic inverse projection and inverse view rotation. Ignore translation
    // so both eyes see the same sky at infinity even as the pilot leans.
    float3 ray = normalize(mul(float4(tangentRay(i.uv),-1,0),camera).xyz);
    float pixelWidth = max(length(ddx(ray)),length(ddy(ray)));
    float broad = cloudNoise(ray*2.7+13);
    float clouds = .55*broad+.30*cloudNoise(ray*6.1+5)+.15*cloudNoise(ray*13.5);
    float band = 3.6*dot(ray,float3(.24,.91,-.34))+1.8*(broad-.5);
    float dust = exp(-band*band)*smoothstep(.24,.79,clouds);
    float3 nebula = lerp(float3(.009,.012,.043),float3(.034,.017,.043),broad);
    float3 sky = float3(.008,.011,.022)+(nebula+.012*saturate(params.rgb))*(.15*clouds+dust);
    sky += .4*(.48*starLayer(ray,65.37,.00078,pixelWidth)
              +1.45*starLayer(ray,26.61,.00125,pixelWidth));
    return float4(sky,1);
}
float4 VignettePS(Varying i) : SV_Target {
    // Center on the optical axis even with an asymmetric eye frustum.
    float r = length(tangentRay(i.uv)*projection.xy);
    return float4(0,0,0,params.z*smoothstep(.48,1.10,r));
}

float4 HangarPS(Varying i) : SV_Target {
    float3 ray = normalize(mul(float4(tangentRay(i.uv),-1,0),camera).xyz);
    float3 eye = camera[3].xyz;
    // Exit faces of an enclosed bay, with a continuous chamfer at the roof.
    float3 center = float3(0,1.125,0);
    float3 ext = float3(4.6,2.575,5.2);
    float3 dist = (ext-sign(ray)*(eye-center))/max(abs(ray),.00001);
    float roof = (7.05-eye.y-sign(ray.x)*eye.x)/max(.00001,abs(ray.x)+ray.y);
    float t = min(roof,min(dist.x,min(dist.y,dist.z)));
    float3 p = eye+t*ray;
    float3 metal = float3(.024,.026,.032);
    float3 amber = float3(.64,.30,.068);
    float bay = abs(frac(p.z/2.4+.5)-.5)*2.4;
    float3 rgb = metal*(.47+.48*smoothstep(.03,.19,bay));
    if (t==dist.z) {
        // Split blast door, four recessed leaves on either side.
        float u = abs(p.x);
        float v = abs(frac((p.y+1.45)/1.04)-.5);
        float seam = min(min(u-.11,3.29-u),.46-v);
        rgb = metal*(.39+.47*smoothstep(0,.06,seam)+.33*exp(-abs(seam)*72));
        rgb += amber*step(u,3)*step(.14,u)*exp(-22*abs(p.y-2.92));
    } else if (t==dist.y && ray.y<0) {
        float lane = abs(p.x);
        float grate = abs(frac(9*p.z)-.5);
        rgb *= .66+.3*step(.02,abs(frac(p.z+.5)-.5));
        if (lane>2.2 && lane<2.82) rgb *= .22+.66*smoothstep(.15,.3,grate);
        rgb += amber*.53*step(.32,bay)*exp(-42*abs(lane-2));
        if (abs(p.z)>4.34 && abs(p.z)<4.68 && lane<3.3)
            rgb = lerp(metal*.33,amber*.24,step(.5,frac(2.6*lane+p.z*2)));
    } else {
        float light = abs(p.y-2.38);
        rgb *= .6+.23*saturate(p.y+.6)+.35*exp(-55*abs(bay-.18));
        rgb += amber*smoothstep(.37,.44,bay)*(.65*exp(-25*light)+.052*exp(-3*light));
        if (t==dist.y) rgb += amber*.76*step(abs(abs(p.x)-1.7),.84)*exp(-18*bay);
    }
    return float4(rgb,params.z);
}

// Two camera-facing quads, one along the beam and one at its endpoint.
Varying LaserVS(uint id : SV_VertexID) {
    uint k = id%6;
    float2 uv = float2(k==1 || k==4 || k==5, k==2 || k==3 || k==5);
    float3 right = camera[0].xyz, up = camera[1].xyz;
    float3 tip = hit.xyz + .006*normalize(camera[3].xyz-hit.xyz);
    float3 side = cross(tip-origin.xyz,camera[3].xyz-origin.xyz);
    side = dot(side,side)>.0000001 ? normalize(side) : right;
    float3 p = lerp(origin.xyz,tip,uv.y)+side*(uv.x-.5)*.0032;
    if (id>=6) p = tip+((uv.x-.5)*right+(uv.y-.5)*up)*.017;
    return ScreenVS(p, float2(uv.x*2-1,id>=6 ? uv.y*2-1 : 2));
}
float4 LaserPS(Varying i) : SV_Target {
    if (i.uv.y>1.5)
        return float4(.26,.52,.61,.46*(1-smoothstep(.16,1,abs(i.uv.x))));
    float r = length(i.uv);
    return float4(.91,.54,.16,.96*(1-smoothstep(.42,.88,r)));
}
)";

constexpr char patternShader[] = R"(
RWTexture2D<float4> instruments : register(u1);
RWTexture2D<float4> outputTex : register(u0);
float hash(float2 p) {
    float3 q = frac(p.xyx*float3(.1031,.1030,.0973));
    q += dot(q,q.yzx+33.33);
    return frac((q.x+q.y)*q.z);
}
float noise(float2 p) {
    float2 a = floor(p), f = frac(p);
    f *= f*(3-2*f);
    return lerp(lerp(hash(a),hash(a+float2(1,0)),f.x),
                lerp(hash(a+float2(0,1)),hash(a+1),f.x),f.y);
}
float clouds(float2 p) {
    float n = 0, w = .55;
    [unroll] for(int j=0;j<6;++j) {
        n += w*noise(p);
        p = mul(float2x2(1.7,1.2,-1.2,1.7),p)+7;
        w *= .52;
    }
    return n;
}
float stroke(float d) { return saturate(1.5-abs(d)); }
float box(float2 p,float2 halfSize) {
    float2 d = abs(p)-halfSize;
    return max(d.x,d.y);
}
float segment(float2 p,float2 a,float2 b) {
    float2 ab = b-a;
    return saturate(1.4-length(p-a-ab*saturate(dot(p-a,ab)/dot(ab,ab))));
}
float3 stars(float2 p,float s) {
    // Rotate each star layer away from screen-aligned pixel rows.
    p = mul(float2x2(.883,.469,-.469,.883),p);
    float2 cell = floor(p/s);
    float seed = hash(cell);
    float2 diff = (frac(p/s)-.2-.6*float2(hash(cell+5),hash(cell-4)))*s;
    float d = dot(diff,diff);
    float glow = exp(-d*1.86)+.035*exp(-d*.19);
    if(seed>.996) glow += .21*exp(-abs(diff.x*diff.y)*2-d*.03);
    return pow(smoothstep(.77,1,seed),3)*glow*lerp(float3(.5,.8,1),float3(1,.87,.72),hash(cell-9));
}
[numthreads(8,8,1)]
void Pattern(uint3 id : SV_DispatchThreadID) {
    float2 p = id.xy+.5, q = p-float2(640,360);
    float neb = clouds(p/185);
    float band = (q.y+.34*q.x)/132+1.95*neb-.75;
    float dust = pow(saturate(1.6*neb-.39),2)*exp(-band*band);
    float3 c = float3(.001,.002,.006)+float3(.005,.006,.018)*neb;
    c += lerp(float3(.024,.09,.245),float3(.221,.055,.19),clouds(p/312+19))*dust;
    c *= 1-.66*smoothstep(.53,.81,clouds(p/71+neb));
    c += stars(p,13)*.48+stars(p+78,37)*1.45;
    float2 planet = (p-float2(944,232))/138;
    float r = length(planet);
    float3 normal = float3(planet,sqrt(saturate(1-r*r)));
    float light = saturate(dot(normal,float3(-.82,-.42,.38)));
    c += float3(.14,.23,.45)*exp(-abs(r-1)*23)*light;
    if(r<1) {
        float lat = planet.y+.21*planet.x+.16*normal.z;
        float eddies = clouds(float2(planet.x*6,lat*19));
        lat += .045*eddies+.008*noise(planet*130);
        float stripes = .65*noise(float2(1,lat*16))+.21*noise(float2(7,lat*69))
                      + .13*sin(lat*124)+.14*eddies;
        float3 gas = lerp(float3(.21,.069,.043),float3(.83,.63,.42),saturate(stripes));
        c = float3(.004,.004,.012)+gas*light+float3(.22,.35,.57)*light*exp((r-1)*34);
    }

    float2 a = abs(q);
    float rad = length(q);
    float sight = saturate(1.1-abs(rad-22))*step(6,min(a.x,a.y));
    sight += step(min(a.x,a.y),1)*step(17,rad)*step(rad,31)+step(rad,1.3);
    outputTex[id.xy] = float4(lerp(c,float3(.32,.62,.46),sight),1);

    // Separate dark phosphor atlas. Preserve the offline panel UV layout.
    float3 phosphor = float3(.135,.52,.285), amber = float3(.69,.366,.085);
    c = float3(.003,.009,.007);
    float2 z = a-float2(488,264);
    float d = box(z,float2(126,74));
    if(d<2) {
        c += phosphor*stroke(d)*(.25+.7*step(104,abs(z.x)));
        float2 local = p-float2(q.x<0 ? 152 : 1128,q.y<0 ? 96 : 624);
        if(local.y< -56 && abs(local.x)<111) {
            c += phosphor*step(abs(local.y+62),2)*step(local.x,45);
            c += amber*step(abs(local.y+62),3)*step(68,local.x)*step(fmod(local.x,11),7);
        }
        local.y -= 7;
        if(q.y>0 && q.x<0) {
            float rr = length(local);
            if(rr<63) {
                c += phosphor*(.44*stroke(rr-60)+.22*stroke(rr-40)+.2*stroke(rr-20));
                c += phosphor*(.25*step(min(abs(local.x),abs(local.y)),1)+.24*exp(-abs(local.y+.55*local.x)*.18));
                c += amber*step(length(local-float2(28,-20)),4);
                c += phosphor*step(length(local+float2(37,16)),3);
            } else if(abs(local.x)>81 && abs(local.x)<102 && abs(local.y)<48)
                c += phosphor*step(fmod(local.y+48,8),4)*.65;
        } else if(q.y>0) {
            float2 t = float2(abs(local.x),local.y);
            c += amber*stroke(box(t,float2(73,46)))*step(1,max(t.x/52,abs(t.y)/31));
            // Mirror one swept wing, engine nacelle and half fuselage.
            float hull = segment(t,float2(0,-39),float2(10,-8))
                       + segment(t,float2(10,-8),float2(58,18))
                       + segment(t,float2(58,18),float2(59,29))
                       + segment(t,float2(59,29),float2(24,19))
                       + segment(t,float2(24,19),float2(10,28))
                       + segment(t,float2(10,28),float2(0,28));
            float detail = segment(t,float2(10,-8),float2(10,28))
                         + segment(t,float2(0,-17),float2(5,6))
                         + segment(t,float2(5,6),float2(0,15))
                         + segment(t,float2(10,5),float2(59,29))
                         + stroke(box(t-float2(22,17),float2(5,14)));
            c += phosphor*saturate(hull+.54*detail);
            c += amber*segment(t,float2(18,35),float2(26,35));
        } else if(abs(local.x)<106 && abs(local.y)<48) {
            if(q.x<0) {
                float bar = floor((local.y+48)/19);
                c += (bar==3 ? amber : phosphor)*step(fmod(local.y+48,19),10)*
                    step(fmod(local.x+106,10),7)*(.14+.78*step(local.x,24+72*hash(bar.xx)));
            } else {
                float wave = noise(float2(floor(local.x/6),3));
                c += phosphor*step(abs(local.y),4+43*wave)*step(fmod(local.x+106,6),4);
            }
        }
    }
    instruments[id.xy] = float4(c*(.945+.055*cos(p.y*3.14159)),1);
}
)";

void check(HRESULT hr, const char* operation) {
    if (FAILED(hr)) throw std::runtime_error(std::string(operation) + " failed, HRESULT " + std::to_string(hr));
}

Microsoft::WRL::ComPtr<ID3DBlob> compile(const char* source, const char* entry, const char* profile) {
    Microsoft::WRL::ComPtr<ID3DBlob> code, log;
    const auto hr = D3DCompile(source, std::strlen(source), "viewport_screen", nullptr, nullptr,
                               entry, profile, D3DCOMPILE_ENABLE_STRICTNESS | D3DCOMPILE_WARNINGS_ARE_ERRORS,
                               0, &code, &log);
    if (FAILED(hr) && log) throw std::runtime_error(static_cast<const char*>(log->GetBufferPointer()));
    check(hr, entry);
    return code;
}
} // namespace

struct ViewportScreen::Constants {
    Mat4 viewProj, camera;
    Vec4 projection;
    UvRect crop{0,0,1,1};
    Vec4 params, origin, hit;

    explicit Constants(const EyeView& eye)
        : viewProj(Mat4::transpose(Mat4::multiply(eye.proj, eye.view))),
          camera(eye.view), projection{eye.proj.m[0], eye.proj.m[5], eye.proj.m[8], eye.proj.m[9]} {
        // Rotation in view is already the transpose of camera-to-world.
        camera.m[12] = camera.m[13] = camera.m[14] = 0;
        camera.m[3] = eye.eyePos.x;
        camera.m[7] = eye.eyePos.y;
        camera.m[11] = eye.eyePos.z;
    }
};

bool ViewportScreen::init(ID3D11Device* device, ID3D11DeviceContext* context, std::string& outError) {
    shutdown();
    outError.clear();
    if (!device || !context) {
        outError = "ViewportScreen requires a D3D11 device and context";
        return false;
    }
    device_ = device;
    context_ = context;
    try {
        auto vs = [&](const char* entry, Ptr<ID3D11VertexShader>& shader) {
            auto code = compile(shaders, entry, "vs_5_0");
            check(device->CreateVertexShader(code->GetBufferPointer(), code->GetBufferSize(), nullptr, &shader), entry);
            return code;
        };
        auto ps = [&](const char* entry, Ptr<ID3D11PixelShader>& shader) {
            auto code = compile(shaders, entry, "ps_5_0");
            check(device->CreatePixelShader(code->GetBufferPointer(), code->GetBufferSize(), nullptr, &shader), entry);
        };
        auto cs = [&](const char* source, const char* entry, Ptr<ID3D11ComputeShader>& shader) {
            auto code = compile(source, entry, "cs_5_0");
            check(device->CreateComputeShader(code->GetBufferPointer(), code->GetBufferSize(), nullptr, &shader), entry);
        };
        const auto meshCode = vs("ScreenVS", screenVs_);
        vs("FullVS", fullVs_);
        vs("LaserVS", laserVs_);
        ps("ScreenPS", screenPs_);
        ps("DomePS", domePs_);
        ps("HangarPS", hangarPs_);
        ps("LaserPS", laserPs_);
        ps("VignettePS", vignettePs_);
        cs(shaders, "Downsample", downsample_);
        Ptr<ID3D11ComputeShader> patternCs;
        cs(patternShader, "Pattern", patternCs);
        const D3D11_INPUT_ELEMENT_DESC elements[] = {
            {"POSITION",0,DXGI_FORMAT_R32G32B32_FLOAT,0,0,D3D11_INPUT_PER_VERTEX_DATA,0},
            {"TEXCOORD",0,DXGI_FORMAT_R32G32_FLOAT,0,12,D3D11_INPUT_PER_VERTEX_DATA,0}
        };
        check(device->CreateInputLayout(elements, 2, meshCode->GetBufferPointer(), meshCode->GetBufferSize(),
                                        &layout_), "screen layout");
        static_assert(sizeof(Constants)%16 == 0);
        D3D11_BUFFER_DESC buffer{};
        buffer.ByteWidth = sizeof(Constants);
        buffer.BindFlags = D3D11_BIND_CONSTANT_BUFFER;
        check(device->CreateBuffer(&buffer, nullptr, &constants_), "scene constants");
        buffer.ByteWidth = sizeof(Vertex)*(columns+1)*(rows+1);
        buffer.BindFlags = D3D11_BIND_VERTEX_BUFFER;
        buffer.Usage = D3D11_USAGE_DYNAMIC;
        buffer.CPUAccessFlags = D3D11_CPU_ACCESS_WRITE;
        check(device->CreateBuffer(&buffer, nullptr, &vertices_), "screen vertices");
        std::array<UINT, columns*rows*6> indices{};
        size_t next = 0;
        for (UINT y = 0; y < rows; ++y) {
            for (UINT x = 0; x < columns; ++x) {
                const UINT a = y*(columns+1)+x, b = a+columns+1;
                for (UINT index : {a,a+1,b,b,a+1,b+1}) indices[next++] = index;
            }
        }
        buffer = {};
        buffer.ByteWidth = sizeof(indices);
        buffer.BindFlags = D3D11_BIND_INDEX_BUFFER;
        buffer.Usage = D3D11_USAGE_IMMUTABLE;
        D3D11_SUBRESOURCE_DATA initial{indices.data(),0,0};
        check(device->CreateBuffer(&buffer, &initial, &indices_), "screen indices");
        D3D11_RASTERIZER_DESC raster{};
        raster.CullMode = D3D11_CULL_NONE;
        raster.FillMode = D3D11_FILL_SOLID;
        raster.DepthClipEnable = TRUE;
        check(device->CreateRasterizerState(&raster, &raster_), "rasterizer");
        D3D11_SAMPLER_DESC sampler{};
        sampler.Filter = D3D11_FILTER_MIN_MAG_MIP_LINEAR;
        sampler.AddressU = sampler.AddressV = sampler.AddressW = D3D11_TEXTURE_ADDRESS_CLAMP;
        sampler.MaxLOD = D3D11_FLOAT32_MAX;
        sampler.ComparisonFunc = D3D11_COMPARISON_NEVER;
        check(device->CreateSamplerState(&sampler, &sampler_), "screen sampler");
        D3D11_BLEND_DESC blend{};
        blend.RenderTarget[0] = {TRUE, D3D11_BLEND_SRC_ALPHA, D3D11_BLEND_INV_SRC_ALPHA, D3D11_BLEND_OP_ADD,
                                 D3D11_BLEND_ONE, D3D11_BLEND_INV_SRC_ALPHA, D3D11_BLEND_OP_ADD,
                                 D3D11_COLOR_WRITE_ENABLE_ALL};
        check(device->CreateBlendState(&blend, &alpha_), "alpha blend");
        D3D11_DEPTH_STENCIL_DESC depth{};
        depth.DepthFunc = D3D11_COMPARISON_LESS_EQUAL;
        check(device->CreateDepthStencilState(&depth, &noDepth_), "overlay depth");
        depth.DepthEnable = TRUE;
        check(device->CreateDepthStencilState(&depth, &readDepth_), "laser depth");

        D3D11_TEXTURE2D_DESC tex{};
        tex.Width = 1280;
        tex.Height = 720;
        tex.ArraySize = tex.MipLevels = tex.SampleDesc.Count = 1;
        tex.BindFlags = D3D11_BIND_UNORDERED_ACCESS | D3D11_BIND_SHADER_RESOURCE;
        auto makePattern = [&](Ptr<ID3D11ShaderResourceView>& srv) {
            Ptr<ID3D11Texture2D> pattern;
            Ptr<ID3D11UnorderedAccessView> output;
            check(device->CreateTexture2D(&tex, nullptr, &pattern), "pattern texture");
            check(device->CreateUnorderedAccessView(pattern.Get(), nullptr, &output), "pattern output");
            check(device->CreateShaderResourceView(pattern.Get(), nullptr, &srv), "pattern SRV");
            return output;
        };
        // Half float preserves fine shadow gradients through the linear HDR pass.
        tex.Format = DXGI_FORMAT_R16G16B16A16_FLOAT;
        auto flight = makePattern(pattern_);
        tex.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
        auto panels = makePattern(mfdPattern_);
        ID3D11UnorderedAccessView* outputs[] = {flight.Get(), panels.Get()};
        context->CSSetShader(patternCs.Get(), nullptr, 0);
        context->CSSetUnorderedAccessViews(0, 2, outputs, nullptr);
        context->Dispatch(tex.Width/8, tex.Height/8, 1);
        ID3D11UnorderedAccessView* empty[2]{};
        context->CSSetUnorderedAccessViews(0, 2, empty, nullptr);
        context->CSSetShader(nullptr, nullptr, 0);

        tex.Width = tex.Height = 16;
        tex.BindFlags = D3D11_BIND_UNORDERED_ACCESS;
        check(device->CreateTexture2D(&tex, nullptr, &small_), "ambient texture");
        check(device->CreateUnorderedAccessView(small_.Get(), nullptr, &smallUav_), "ambient output");
        tex.Usage = D3D11_USAGE_STAGING;
        tex.BindFlags = 0;
        tex.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
        check(device->CreateTexture2D(&tex, nullptr, &staging_), "ambient readback");
        return true;
    } catch (const std::exception& e) {
        outError = e.what();
        shutdown();
        return false;
    }
}

void ViewportScreen::shutdown() {
    *this = ViewportScreen{};
}

ID3D11ShaderResourceView* ViewportScreen::testPatternSrv() const noexcept {
    return pattern_.Get();
}

ID3D11ShaderResourceView* ViewportScreen::mfdTestPatternSrv() const noexcept {
    return mfdPattern_.Get();
}

bool ViewportScreen::updateMesh(const Vec4& d) {
    if (std::abs(dimensions_.x-d.x) <= 1e-4f && std::abs(dimensions_.y-d.y) <= 1e-4f &&
        std::abs(dimensions_.z-d.z) <= 1e-4f && std::abs(dimensions_.w-d.w) <= 1e-4f) return true;

    D3D11_MAPPED_SUBRESOURCE mapped{};
    if (FAILED(context_->Map(vertices_.Get(), 0, D3D11_MAP_WRITE_DISCARD, 0, &mapped))) return false;
    auto* vertex = static_cast<Vertex*>(mapped.pData);
    // Radius and arc fix the physical span. Nominal width sets aspect and frame scale.
    for (UINT x = 0; x <= columns; ++x) {
        const float u = float(x)/columns;
        const float angle = (u-.5f)*d.w*kDegToRad;
        const float px = d.x*std::sin(angle), pz = -d.x*std::cos(angle);
        for (UINT y = 0; y <= rows; ++y) {
            const float v = float(y)/rows;
            vertex[y*(columns+1)+x] = {{px,(.5f-v)*d.z,pz},{u,v}};
        }
    }
    context_->Unmap(vertices_.Get(), 0);
    dimensions_ = d;
    return true;
}

void ViewportScreen::begin(const Constants& data, ID3D11VertexShader* vs, ID3D11PixelShader* ps) {
    context_->UpdateSubresource(constants_.Get(), 0, nullptr, &data, 0, 0);
    context_->VSSetConstantBuffers(0, 1, constants_.GetAddressOf());
    context_->PSSetConstantBuffers(0, 1, constants_.GetAddressOf());
    context_->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
    context_->IASetInputLayout(vs == screenVs_.Get() ? layout_.Get() : nullptr);
    context_->RSSetState(raster_.Get());
    context_->VSSetShader(vs, nullptr, 0);
    context_->PSSetShader(ps, nullptr, 0);
    context_->GSSetShader(nullptr, nullptr, 0);
    const bool mesh = vs == screenVs_.Get();
    const bool opaque = ps == domePs_.Get() || (mesh && data.params.z > .5f);
    context_->OMSetBlendState(opaque ? nullptr : alpha_.Get(), nullptr, ~0u);
    context_->OMSetDepthStencilState(mesh ? nullptr : vs == laserVs_.Get() ? readDepth_.Get() : noDepth_.Get(), 0);
}

void ViewportScreen::renderSpaceDome(const EyeView& eye, const ViewportRenderState& state) {
    if (!context_ || state.isStarbaseTheater || state.theaterBlend > .5f) return;
    Constants data(eye);
    const auto& tint = state.ambientBounceColor;
    data.params = {tint.x,tint.y,tint.z,0};
    begin(data, fullVs_.Get(), domePs_.Get());
    context_->Draw(3, 0);
    context_->OMSetDepthStencilState(nullptr, 0);
}

void ViewportScreen::renderViewscreen(const EyeView& eye, ID3D11ShaderResourceView* gameTextureSrv,
                                      const UvRect& viewportUv, const ViewportRenderState& state) {
    if (!context_) return;
    const bool theater = state.isStarbaseTheater || state.theaterBlend > .5f;
    const Vec4 d = theater
        ? Vec4{state.starbaseDistanceMeters,state.starbaseWidthMeters,state.starbaseHeightMeters,state.starbaseArcDegrees}
        : Vec4{state.screenDistanceMeters,state.screenWidthMeters,state.screenHeightMeters,state.screenArcDegrees};
    if (!updateMesh(d)) return;
    Constants data(eye);
    if (viewportUv.u1 > viewportUv.u0 && viewportUv.v1 > viewportUv.v0) data.crop = viewportUv;
    using namespace std::chrono;
    const auto ms = duration_cast<milliseconds>(steady_clock::now().time_since_epoch()).count();
    data.params = {d.y,d.z,theater ? 1.f : 0.f,float(ms%31416)*.001f};
    begin(data, screenVs_.Get(), screenPs_.Get());
    UINT stride = sizeof(Vertex), offset = 0;
    context_->IASetVertexBuffers(0, 1, vertices_.GetAddressOf(), &stride, &offset);
    context_->IASetIndexBuffer(indices_.Get(), DXGI_FORMAT_R32_UINT, 0);
    context_->PSSetSamplers(0, 1, sampler_.GetAddressOf());
    auto* srv = gameTextureSrv ? gameTextureSrv : pattern_.Get();
    context_->PSSetShaderResources(0, 1, &srv);
    context_->DrawIndexed(columns*rows*6, 0, 0);
    srv = nullptr;
    context_->PSSetShaderResources(0, 1, &srv);
    if (state.laserActive && length(state.laserHitPoint-eye.eyePos) > .001f) {
        const auto& a = state.laserOrigin;
        const auto& b = state.laserHitPoint;
        data.origin = {a.x,a.y,a.z,1};
        data.hit = {b.x,b.y,b.z,1};
        begin(data, laserVs_.Get(), laserPs_.Get());
        context_->Draw(12, 0);
        context_->OMSetDepthStencilState(nullptr, 0);
    }
    context_->OMSetBlendState(nullptr, nullptr, ~0u);
}

void ViewportScreen::renderStarbaseEnvironment(const EyeView& eye, const ViewportRenderState& state) {
    if (!context_ || (!state.isStarbaseTheater && state.theaterBlend <= .001f)) return;
    Constants data(eye);
    data.params = {state.starbaseDistanceMeters,state.starbaseHeightMeters,
                   state.theaterBlend > 0 ? state.theaterBlend : 1.f,0};
    begin(data, fullVs_.Get(), hangarPs_.Get());
    context_->Draw(3, 0);
    context_->OMSetDepthStencilState(nullptr, 0);
    context_->OMSetBlendState(nullptr, nullptr, ~0u);
}

void ViewportScreen::renderComfortVignette(const EyeView& eye, float vignetteStrength) {
    if (!context_ || vignetteStrength <= .001f) return;
    Constants data(eye);
    data.params.z = std::clamp(vignetteStrength, 0.f, 1.f);
    begin(data, fullVs_.Get(), vignettePs_.Get());
    context_->Draw(3, 0);
    context_->OMSetDepthStencilState(nullptr, 0);
    context_->OMSetBlendState(nullptr, nullptr, ~0u);
}

Vec3 ViewportScreen::estimateAmbientBounce(ID3D11DeviceContext* context, ID3D11Texture2D* sourceTex) const {
    constexpr Vec3 fallback{.10f,.18f,.30f};
    if (!context || context != context_.Get() || !sourceTex) return fallback;
    Ptr<ID3D11Resource> previous;
    if (sourceView_) sourceView_->GetResource(&previous);
    if (previous.Get() != sourceTex) {
        D3D11_TEXTURE2D_DESC desc{};
        sourceTex->GetDesc(&desc);
        Ptr<ID3D11Device> owner;
        sourceTex->GetDevice(&owner);
        if (owner.Get() != device_.Get() || desc.SampleDesc.Count != 1 || desc.ArraySize != 1 ||
            !(desc.BindFlags & D3D11_BIND_SHADER_RESOURCE)) return fallback;
        D3D11_SHADER_RESOURCE_VIEW_DESC view{};
        view.Format = desc.Format;
        if (view.Format == DXGI_FORMAT_R8G8B8A8_TYPELESS) view.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
        if (view.Format == DXGI_FORMAT_B8G8R8A8_TYPELESS) view.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
        view.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2D;
        view.Texture2D.MipLevels = 1;
        if (FAILED(device_->CreateShaderResourceView(sourceTex, &view, sourceView_.ReleaseAndGetAddressOf())))
            return fallback;
    }
    // Consume the last completed readback without blocking headset presentation.
    if (pending_) {
        D3D11_MAPPED_SUBRESOURCE map{};
        const HRESULT hr = context->Map(staging_.Get(), 0, D3D11_MAP_READ, D3D11_MAP_FLAG_DO_NOT_WAIT, &map);
        if (hr == DXGI_ERROR_WAS_STILL_DRAWING) return bounce_;
        pending_ = false;
        if (FAILED(hr)) return fallback;
        Vec3 sum{};
        for (UINT y = 0; y < 16; ++y) {
            auto* row = static_cast<const uint8_t*>(map.pData)+y*map.RowPitch;
            for (UINT x = 0; x < 16; ++x) {
                sum.x += row[4*x];
                sum.y += row[4*x+1];
                sum.z += row[4*x+2];
            }
        }
        context->Unmap(staging_.Get(), 0);
        bounce_ = lerp(bounce_, sum/(16*16*255.f), .25f);
    }
    context->CSSetShader(downsample_.Get(), nullptr, 0);
    context->CSSetShaderResources(0, 1, sourceView_.GetAddressOf());
    context->CSSetSamplers(0, 1, sampler_.GetAddressOf());
    context->CSSetUnorderedAccessViews(0, 1, smallUav_.GetAddressOf(), nullptr);
    context->Dispatch(2,2,1);
    ID3D11ShaderResourceView* noSource = nullptr;
    ID3D11UnorderedAccessView* noOutput = nullptr;
    context->CSSetShaderResources(0, 1, &noSource);
    context->CSSetUnorderedAccessViews(0, 1, &noOutput, nullptr);
    context->CSSetShader(nullptr, nullptr, 0);
    context->CopyResource(staging_.Get(), small_.Get());
    pending_ = true;
    return bounce_;
}

} // namespace ttf::vr::rt
