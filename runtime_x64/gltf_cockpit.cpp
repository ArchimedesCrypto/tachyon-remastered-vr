#include "gltf_cockpit.h"

#include <algorithm>
#include <filesystem>
#include <fstream>
#include <memory>
#include <stdexcept>
#include <wincodec.h>

#pragma comment(lib, "windowscodecs.lib")
#pragma comment(lib, "ole32.lib")

#pragma warning(push, 0)
#define CGLTF_IMPLEMENTATION
#include <cgltf.h>
#pragma warning(pop)

namespace ttf::vr::rt {
namespace {
using Microsoft::WRL::ComPtr;

void check(HRESULT hr, const char* operation) {
    if (FAILED(hr)) throw std::runtime_error(std::string(operation) + " HRESULT " + std::to_string(hr));
}

struct Apartment {
    HRESULT result = CoInitializeEx(nullptr, COINIT_MULTITHREADED);
    ~Apartment() { if (SUCCEEDED(result)) CoUninitialize(); }
};

ComPtr<ID3D11ShaderResourceView> decode(ID3D11Device* device, IWICImagingFactory* factory,
                                       const cgltf_image& image, bool srgb) {
    const auto* view = image.buffer_view;
    if (!view || !view->size || view->size > UINT32_MAX)
        throw std::runtime_error("Expected embedded PNG/JPEG bufferView");

    ComPtr<IWICStream> stream;
    ComPtr<IWICBitmapDecoder> decoder;
    ComPtr<IWICBitmapFrameDecode> frame;
    ComPtr<IWICFormatConverter> rgba;
    check(factory->CreateStream(&stream), "WIC stream");
    check(stream->InitializeFromMemory(const_cast<BYTE*>(cgltf_buffer_view_data(view)),
                                       static_cast<DWORD>(view->size)), "WIC image data");
    check(factory->CreateDecoderFromStream(stream.Get(), nullptr, WICDecodeMetadataCacheOnDemand,
                                           &decoder), "WIC decoder");
    check(decoder->GetFrame(0, &frame), "WIC frame");
    check(factory->CreateFormatConverter(&rgba), "WIC converter");
    check(rgba->Initialize(frame.Get(), GUID_WICPixelFormat32bppRGBA, WICBitmapDitherTypeNone,
                           nullptr, 0, WICBitmapPaletteTypeCustom), "WIC RGBA");
    D3D11_TEXTURE2D_DESC desc{};
    check(rgba->GetSize(&desc.Width, &desc.Height), "WIC dimensions");
    if (!desc.Width || !desc.Height || desc.Width > D3D11_REQ_TEXTURE2D_U_OR_V_DIMENSION ||
        desc.Height > D3D11_REQ_TEXTURE2D_U_OR_V_DIMENSION)
        throw std::runtime_error("Invalid cockpit texture dimensions");

    const UINT pitch = desc.Width * 4;
    std::vector<BYTE> pixels(pitch * desc.Height);
    check(rgba->CopyPixels(nullptr, pitch, static_cast<UINT>(pixels.size()), pixels.data()), "WIC pixels");
    desc.ArraySize = desc.SampleDesc.Count = 1;
    desc.Format = srgb ? DXGI_FORMAT_R8G8B8A8_UNORM_SRGB : DXGI_FORMAT_R8G8B8A8_UNORM;
    desc.BindFlags = D3D11_BIND_SHADER_RESOURCE | D3D11_BIND_RENDER_TARGET;
    desc.MiscFlags = D3D11_RESOURCE_MISC_GENERATE_MIPS;
    ComPtr<ID3D11Texture2D> texture;
    ComPtr<ID3D11ShaderResourceView> srv;
    ComPtr<ID3D11DeviceContext> context;
    device->GetImmediateContext(&context);
    check(device->CreateTexture2D(&desc, nullptr, &texture), "Cockpit texture");
    check(device->CreateShaderResourceView(texture.Get(), nullptr, &srv), "Cockpit SRV");
    context->UpdateSubresource(texture.Get(), 0, nullptr, pixels.data(), pitch, 0);
    context->GenerateMips(srv.Get());
    return srv;
}

Vec3 front(const Mat4& m) {
    return normalize(m.transformDirection({0,0,1}));
}

} // namespace

void GltfCockpit::buildTangents(std::vector<Vertex>& vertices, std::vector<uint32_t>& indices,
                                size_t start, size_t first, bool hasNormals, bool hasTangents) {
    if (hasNormals && hasTangents) return;
    struct Accum {
        Vec3 tangent, bitangent;
        int orientation = 0;
        uint32_t mirror = UINT32_MAX;
    };
    std::vector<Accum> basis(vertices.size() - start);
    if (!hasNormals) {
        for (size_t i = first; i < indices.size(); i += 3) {
            const Vec3 a = vertices[indices[i]].position;
            const Vec3 face = cross(vertices[indices[i+1]].position - a, vertices[indices[i+2]].position - a);
            for (size_t j = i; j < i+3; ++j) {
                auto& n = vertices[indices[j]].normal;
                n = n + face;
            }
        }
    }
    for (size_t i = first; i < indices.size(); i += 3) {
        const auto& a = vertices[indices[i]];
        const auto& b = vertices[indices[i+1]];
        const auto& c = vertices[indices[i+2]];
        const Vec3 e = b.position - a.position, f = c.position - a.position;
        const float u = b.uv.x - a.uv.x, v = b.uv.y - a.uv.y;
        const float s = c.uv.x - a.uv.x, t = c.uv.y - a.uv.y;
        const float det = u*t - s*v;
        if (hasTangents || std::abs(det) < 1e-10f) continue;
        const int orientation = det < 0 ? -1 : 1;
        const Vec3 du = normalize((e*t - f*v) / det), dv = normalize((f*u - e*s) / det);
        for (size_t j = 0; j < 3; ++j) {
            auto& index = indices[i+j];
            const auto k = index-start;
            // Opposite UV orientations must not cancel at shared mirror seams.
            if (basis[k].orientation && basis[k].orientation != orientation) {
                if (basis[k].mirror == UINT32_MAX) {
                    if (vertices.size() >= UINT32_MAX / sizeof(Vertex))
                        throw std::runtime_error("Too many mirrored vertices");
                    basis[k].mirror = static_cast<uint32_t>(vertices.size());
                    vertices.push_back(vertices[index]);
                    basis.emplace_back();
                }
                index = basis[k].mirror;
            }
            auto& sum = basis[index-start];
            sum.orientation = orientation;
            const Vec3 p = vertices[index].position;
            const Vec3 left = vertices[indices[i+(j+1)%3]].position - p;
            const Vec3 right = vertices[indices[i+(j+2)%3]].position - p;
            const float angle = std::atan2(length(cross(left,right)),dot(left,right));
            sum.tangent = sum.tangent + du*angle;
            sum.bitangent = sum.bitangent + dv*angle;
        }
    }
    for (size_t i = start; i < vertices.size(); ++i) {
        auto& vertex = vertices[i];
        Vec3 n = normalize(vertex.normal);
        if (length(n) == 0) n = {0,0,1};
        vertex.normal = n;
        if (hasTangents) continue;
        Vec3 t = basis[i-start].tangent;
        t = normalize(t - n * dot(n,t));
        vertex.tangent = {t.x,t.y,t.z, dot(cross(n,t),basis[i-start].bitangent) < 0 ? -1.f : 1.f};
    }
}

bool GltfCockpit::load(ID3D11Device* device, const std::wstring& glbPath, std::string& outError) {
    release();
    outError.clear();
    try {
        if (!device) throw std::runtime_error("Missing D3D11 device");
        std::ifstream file(std::filesystem::path(glbPath), std::ios::binary | std::ios::ate);
        const std::streamoff bytes = file.tellg();
        if (bytes <= 0 || bytes > UINT32_MAX) throw std::runtime_error("Cannot open GLB or invalid length");
        std::vector<char> blob(static_cast<size_t>(bytes));
        if (!file.seekg(0).read(blob.data(), bytes)) throw std::runtime_error("Cannot read GLB");

        cgltf_options options{};
        options.type = cgltf_file_type_glb;
        cgltf_data* raw = nullptr;
        if (cgltf_parse(&options, blob.data(), blob.size(), &raw) != cgltf_result_success)
            throw std::runtime_error("GLB parse failed");
        std::unique_ptr<cgltf_data, decltype(&cgltf_free)> data(raw, cgltf_free);
        if (data->buffers_count != 1 || data->buffers[0].uri || !data->bin ||
            cgltf_load_buffers(&options, raw, nullptr) != cgltf_result_success ||
            cgltf_validate(raw) != cgltf_result_success)
            throw std::runtime_error("Invalid or non-embedded GLB buffers");

        Apartment apartment;
        if (apartment.result != RPC_E_CHANGED_MODE) check(apartment.result, "COM initialization");
        ComPtr<IWICImagingFactory> factory;
        check(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER,
                               IID_PPV_ARGS(&factory)), "WIC factory");
        // An image can be reused by color and data slots with different transfer functions.
        std::vector<ComPtr<ID3D11ShaderResourceView>> cache(data->images_count * 2);
        materials_.resize(data->materials_count + 1);
        for (size_t i = 0; i < data->materials_count; ++i) {
            const auto& src = data->materials[i];
            const auto& pbr = src.pbr_metallic_roughness;
            auto& mat = materials_[i];
            const auto* b = pbr.base_color_factor;
            mat.base = {b[0],b[1],b[2],b[3]};
            mat.metallic = pbr.metallic_factor;
            mat.roughness = pbr.roughness_factor;
            mat.normalScale = src.normal_texture.scale;
            const auto* e = src.emissive_factor;
            mat.emissive = {e[0],e[1],e[2]};
            mat.emissiveStrength = src.has_emissive_strength ? src.emissive_strength.emissive_strength : 1.f;
            mat.occlusionStrength = src.occlusion_texture.texture ? src.occlusion_texture.scale : 1.f;
            mat.doubleSided = src.double_sided != 0;
            mat.transparent = src.alpha_mode == cgltf_alpha_mode_blend;
            const cgltf_texture_view* slots[] = {&pbr.base_color_texture, &pbr.metallic_roughness_texture,
                                                 &src.normal_texture, &src.emissive_texture,
                                                 &src.occlusion_texture};
            for (size_t j = 0; j < mat.maps.size(); ++j) {
                if (!slots[j]->texture) continue;
                const auto* image = slots[j]->texture->image;
                if (!image || slots[j]->texcoord != 0) throw std::runtime_error("Unsupported cockpit texture");
                const bool srgb = j == 0 || j == 3;
                auto& srv = cache[2 * cgltf_image_index(raw, image) + srgb];
                if (!srv) srv = decode(device, factory.Get(), *image, srgb);
                mat.maps[j] = srv;
            }
        }

        // Breadth-first traversal keeps parents before children regardless of exporter order.
        nodes_.resize(data->nodes_count);
        const auto enqueue = [&](const cgltf_node* n) {
            order_.push_back(static_cast<int>(cgltf_node_index(raw, n)));
        };
        const auto* scene = data->scene ? data->scene : data->scenes_count ? data->scenes : nullptr;
        if (scene) {
            for (size_t i = 0; i < scene->nodes_count; ++i) enqueue(scene->nodes[i]);
        } else {
            for (size_t i = 0; i < data->nodes_count; ++i)
                if (!data->nodes[i].parent) enqueue(&data->nodes[i]);
        }
        std::vector<bool> visited(nodes_.size());
        std::vector<Vertex> vertices;
        std::vector<uint32_t> indices;
        for (size_t i = 0; i < order_.size(); ++i) {
            const int id = order_[i];
            if (visited[id]) throw std::runtime_error("Repeated GLB scene node");
            visited[id] = true;
            const auto& src = data->nodes[id];
            auto& node = nodes_[id];
            if (src.name) names_.emplace(src.name, id);
            if (src.parent) node.parent = static_cast<int>(cgltf_node_index(raw, src.parent));
            cgltf_node_transform_local(&src, node.local.m);
            node.rest = node.parent < 0 ? node.local : Mat4::multiply(nodes_[node.parent].rest, node.local);
            for (size_t j = 0; j < src.children_count; ++j) enqueue(src.children[j]);
            if (!src.mesh) continue;

            for (size_t j = 0; j < src.mesh->primitives_count; ++j) {
                const auto& p = src.mesh->primitives[j];
                const auto* pos = cgltf_find_accessor(&p, cgltf_attribute_type_position, 0);
                const auto* norm = cgltf_find_accessor(&p, cgltf_attribute_type_normal, 0);
                const auto* tan = cgltf_find_accessor(&p, cgltf_attribute_type_tangent, 0);
                const auto* uv = cgltf_find_accessor(&p, cgltf_attribute_type_texcoord, 0);
                if (!pos || p.type != cgltf_primitive_type_triangles)
                    throw std::runtime_error("Expected triangle mesh with positions");
                const size_t start = vertices.size(), first = indices.size();
                const size_t count = p.indices ? p.indices->count : pos->count;
                if (!count || count % 3 || count + first > UINT32_MAX / sizeof(uint32_t) ||
                    start + pos->count > UINT32_MAX / sizeof(Vertex))
                    throw std::runtime_error("Invalid cockpit geometry size");
                for (size_t k = 0; k < pos->count; ++k) {
                    const auto read = [k](const cgltf_accessor* attr, cgltf_type type) {
                        float v[4]{};
                        if (attr && (attr->type != type || !cgltf_accessor_read_float(attr, k, v, 4)))
                            throw std::runtime_error("Invalid GLB vertex attribute");
                        return Vec4{v[0],v[1],v[2],v[3]};
                    };
                    const auto pt = read(pos, cgltf_type_vec3), n = read(norm, cgltf_type_vec3);
                    const auto tc = read(uv, cgltf_type_vec2);
                    vertices.push_back({{pt.x,pt.y,pt.z}, {n.x,n.y,n.z}, read(tan,cgltf_type_vec4), {tc.x,tc.y}});
                }
                for (size_t k = 0; k < count; ++k) {
                    const size_t index = p.indices ? cgltf_accessor_read_index(p.indices,k) : k;
                    if (index >= pos->count) throw std::runtime_error("Invalid GLB index");
                    indices.push_back(static_cast<uint32_t>(start + index));
                }
                buildTangents(vertices, indices, start, first, norm != nullptr, tan != nullptr);
                draws_.push_back({id, p.material ? cgltf_material_index(raw,p.material) : data->materials_count,
                                  static_cast<uint32_t>(first), static_cast<uint32_t>(count)});
            }
        }
        if (indices.empty()) throw std::runtime_error("Empty cockpit scene");
        // Group once at load time, preserving exporter order within each pass.
        const auto glass = std::stable_partition(draws_.begin(), draws_.end(), [this](const Draw& draw) {
            return !materials_[draw.material].transparent;
        });
        opaqueCount_ = static_cast<size_t>(glass - draws_.begin());
        triangles_ = static_cast<uint32_t>(indices.size()/3);
        const auto upload = [&](const auto& values, UINT bind, ID3D11Buffer** buffer) {
            D3D11_BUFFER_DESC desc{};
            desc.ByteWidth = static_cast<UINT>(values.size() * sizeof(values[0]));
            desc.BindFlags = bind;
            desc.Usage = D3D11_USAGE_IMMUTABLE;
            D3D11_SUBRESOURCE_DATA init{values.data(),0,0};
            check(device->CreateBuffer(&desc,&init,buffer), "Cockpit geometry");
        };
        upload(vertices, D3D11_BIND_VERTEX_BUFFER, vertices_.GetAddressOf());
        upload(indices, D3D11_BIND_INDEX_BUFFER, indices_.GetAddressOf());

        seat_ = find("SEAT_EYE_ANCHOR");
        screen_ = find("VIEWSCREEN_CURVED");
        pivot_ = find("STICK_PIVOT");
        stick_ = find("STICK_GRIP");
        start_ = find("THROTTLE_RAIL_START");
        end_ = find("THROTTLE_RAIL_END");
        throttle_ = find("THROTTLE_GRIP");
        carriage_ = throttle_;
        if (throttle_ >= 0 && nodes_[throttle_].parent == find("Throttle carriage") &&
            nodes_[throttle_].parent >= 0) carriage_ = nodes_[throttle_].parent;
        for (size_t i = 0; i < buttons_.size(); ++i) {
            buttons_[i] = find(kCockpitButtonNames[i]);
            if (buttons_[i] >= 0) nodes_[buttons_[i]].button = static_cast<int>(i);
        }
        for (size_t i = 0; i < kCockpitLedNames.size(); ++i)
            if (int id = find(kCockpitLedNames[i]); id >= 0) nodes_[id].led = static_cast<int>(i);
        for (size_t i = 0; i < kCockpitMfdNames.size(); ++i)
            if (int id = find(kCockpitMfdNames[i]); id >= 0) nodes_[id].mfd = static_cast<int>(i);
        applyAnimation({});
        return true;
    } catch (const std::exception& e) {
        outError = e.what();
        release();
        return false;
    }
}

void GltfCockpit::release() { *this = GltfCockpit{}; }

int GltfCockpit::find(const char* name) const {
    if (!name) return -1;
    const auto it = names_.find(name);
    return it == names_.end() ? -1 : it->second;
}

void GltfCockpit::updateWorld(const CockpitAnimState& anim, const Vec3& throttleOffset) {
    for (int id : order_) {
        auto& n = nodes_[id];
        Mat4 local = n.local;
        if (id == pivot_) {
            const auto pitch = quatFromAxisAngle({1,0,0}, anim.stickPitchRad);
            const auto roll = quatFromAxisAngle({0,0,-1}, anim.stickRollRad);
            const auto yaw = quatFromAxisAngle({0,1,0}, anim.stickYawRad);
            // Insert rotation before any nonuniform glTF scale.
            const Vec3 scale{length(local.transformDirection({1,0,0})),
                             length(local.transformDirection({0,1,0})),
                             length(local.transformDirection({0,0,1}))};
            if (scale.x && scale.y && scale.z) {
                local = Mat4::multiply(local, Mat4::scale({1/scale.x,1/scale.y,1/scale.z}));
                local = Mat4::multiply(local, Mat4::fromQuat(multiply(multiply(pitch,roll),yaw)));
                local = Mat4::multiply(local, Mat4::scale(scale));
            }
        }
        n.world = n.parent < 0 ? local : Mat4::multiply(nodes_[n.parent].world, local);
        if (id == carriage_)
            n.world = Mat4::multiply(Mat4::translation(throttleOffset), n.world);
        if (n.button >= 0) {
            const float depth = std::clamp(anim.buttonPressDepthMeters[n.button], 0.f, 0.006f);
            n.world = Mat4::multiply(Mat4::translation(front(n.world) * -depth), n.world);
        }
    }
}

void GltfCockpit::applyAnimation(const CockpitAnimState& anim) {
    updateWorld(anim, {});
    Vec3 a,b;
    if (throttle_ >= 0 && getThrottleRail(a,b)) {
        const Vec3 target = lerp(a,b,std::clamp(anim.throttleNorm,0.f,1.f));
        updateWorld(anim, target - nodes_[throttle_].world.transformPoint({}));
    }
}

bool GltfCockpit::getNodeWorldPose(const char* name, Mat4& outWorld) const {
    const int id = find(name);
    if (id < 0) return false;
    outWorld = nodes_[id].world;
    return true;
}

bool GltfCockpit::getButtonWorldPos(CockpitButtonId id, Vec3& outPos, Vec3& outNormal) const {
    const size_t i = static_cast<size_t>(id);
    if (nodes_.empty() || i >= buttons_.size() || buttons_[i] < 0) return false;
    const auto& world = nodes_[buttons_[i]].world;
    outPos = world.transformPoint({});
    outNormal = front(world);
    return true;
}

bool GltfCockpit::getStickRestPose(Vec3& outPivotPos, Vec3& outGripPos) const {
    if (pivot_ < 0 || stick_ < 0) return false;
    outPivotPos = nodes_[pivot_].rest.transformPoint({});
    outGripPos = nodes_[stick_].rest.transformPoint({});
    return true;
}

bool GltfCockpit::getThrottleRail(Vec3& outStart, Vec3& outEnd) const {
    if (start_ < 0 || end_ < 0) return false;
    outStart = nodes_[start_].world.transformPoint({});
    outEnd = nodes_[end_].world.transformPoint({});
    return true;
}

} // namespace ttf::vr::rt
