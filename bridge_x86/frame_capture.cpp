#include "frame_capture.h"

#include <GL/gl.h>
#include <d3d11.h>
#include <wrl/client.h>
#include <bit>
#include <cstdio>
#include <cstring>
#include <vector>

using Microsoft::WRL::ComPtr;

#ifndef TTF_CAPTURE_SMOKE_TEST
namespace ttf::vr::bridge {
namespace {
constexpr GLenum readFbo = 0x8CA8, drawFbo = 0x8CA9;
constexpr GLenum readBinding = 0x8CAA, drawBinding = 0x8CA6;
constexpr GLenum complete = 0x8CD5, color0 = 0x8CE0;
constexpr GLenum packBuffer = 0x88EB, packBinding = 0x88ED;
constexpr GLenum framebufferSrgb = 0x8DB9;
constexpr GLenum writeDiscard = 0x0002; // WGL_ACCESS_WRITE_DISCARD_NV

template<class T>
T resolve(const char* name) {
    const auto p = wglGetProcAddress(name);
    const auto addr = reinterpret_cast<uintptr_t>(p);
    return addr <= 3 || addr == UINTPTR_MAX ? nullptr : std::bit_cast<T>(p);
}

struct GlApi {
    using Extensions = const char* (WINAPI*)(HDC);
    using Open = HANDLE (WINAPI*)(void*);
    using Close = BOOL (WINAPI*)(HANDLE);
    using Register = HANDLE (WINAPI*)(HANDLE, void*, GLuint, GLenum, GLenum);
    using Unregister = BOOL (WINAPI*)(HANDLE, HANDLE);
    using Lock = BOOL (WINAPI*)(HANDLE, GLint, HANDLE*);
    using Bind = void (APIENTRY*)(GLenum, GLuint);
    using Gen = void (APIENTRY*)(GLsizei, GLuint*);
    using Delete = void (APIENTRY*)(GLsizei, const GLuint*);
    using Attach = void (APIENTRY*)(GLenum, GLenum, GLenum, GLuint, GLint);
    using Status = GLenum (APIENTRY*)(GLenum);
    using Blit = void (APIENTRY*)(GLint, GLint, GLint, GLint, GLint, GLint, GLint, GLint,
                                  GLbitfield, GLenum);

    Open open = resolve<Open>("wglDXOpenDeviceNV");
    Close close = resolve<Close>("wglDXCloseDeviceNV");
    Register registerObject = resolve<Register>("wglDXRegisterObjectNV");
    Unregister unregisterObject = resolve<Unregister>("wglDXUnregisterObjectNV");
    Lock lock = resolve<Lock>("wglDXLockObjectsNV");
    Lock unlock = resolve<Lock>("wglDXUnlockObjectsNV");
    Bind bindFbo = resolve<Bind>("glBindFramebuffer");
    Bind bindBuffer = resolve<Bind>("glBindBuffer");
    Gen gen = resolve<Gen>("glGenFramebuffers");
    Delete destroy = resolve<Delete>("glDeleteFramebuffers");
    Attach attach = resolve<Attach>("glFramebufferTexture2D");
    Status status = resolve<Status>("glCheckFramebufferStatus");
    Blit blit = resolve<Blit>("glBlitFramebuffer");

    bool available(HDC dc) const {
        auto extensions = resolve<Extensions>("wglGetExtensionsStringARB");
        const char* list = extensions ? extensions(dc) : nullptr;
        return list && std::strstr(list, "WGL_NV_DX_interop2") && open && close &&
            registerObject && unregisterObject && lock && unlock && bindFbo && gen &&
            destroy && attach && status && blit;
    }
};

// GL_READ_BUFFER belongs to the read FBO. Save the default framebuffer's
// selection only after switching away from any private game FBO.
struct BackBuffer {
    const GlApi& api;
    GLint read{}, draw{}, selection{};

    explicit BackBuffer(const GlApi& gl) : api(gl) {
        if (api.bindFbo && api.blit) {
            glGetIntegerv(readBinding, &read);
            glGetIntegerv(drawBinding, &draw);
            api.bindFbo(readFbo, 0);
        }
        glGetIntegerv(GL_READ_BUFFER, &selection);
        glReadBuffer(GL_BACK);
    }
    ~BackBuffer() {
        glReadBuffer(selection);
        if (api.bindFbo && api.blit) {
            api.bindFbo(readFbo, read);
            api.bindFbo(drawFbo, draw);
        }
    }
};
} // namespace

struct FrameCapture::Impl {
    GlApi gl;
    HGLRC rc = wglGetCurrentContext();
    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11DeviceContext> context;
    ComPtr<ID3D11Texture2D> texture;
    HANDLE shared{}, interop{}, object{};
    GLuint name{}, fbo{};
    uint32_t width{}, height{};
    std::vector<unsigned char> pixels;
    CaptureMethod method = CaptureMethod::None;

    ~Impl() {
        releaseInterop();
        if (interop) gl.close(interop);
    }

    void releaseInterop() {
        const bool current = rc == wglGetCurrentContext();
        if (current && fbo) gl.destroy(1, &fbo);
        if (object) gl.unregisterObject(interop, object);
        if (current && name) glDeleteTextures(1, &name);
        fbo = name = 0;
        object = nullptr;
    }

    bool resize(uint32_t w, uint32_t h) {
        releaseInterop();
        texture.Reset();
        shared = nullptr; // Legacy DXGI handles are owned by the texture.
        D3D11_TEXTURE2D_DESC desc{};
        desc.Width = w;
        desc.Height = h;
        desc.ArraySize = desc.MipLevels = desc.SampleDesc.Count = 1;
        desc.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
        desc.BindFlags = D3D11_BIND_RENDER_TARGET | D3D11_BIND_SHADER_RESOURCE;
        desc.MiscFlags = D3D11_RESOURCE_MISC_SHARED;
        ComPtr<IDXGIResource> resource;
        if (FAILED(device->CreateTexture2D(&desc, nullptr, &texture)) ||
            FAILED(texture.As(&resource)) || FAILED(resource->GetSharedHandle(&shared)) ||
            !shared) return false;
        width = w;
        height = h;
        if (interop) {
            glGenTextures(1, &name);
            object = gl.registerObject(interop, texture.Get(), name, GL_TEXTURE_2D, writeDiscard);
            if (object) gl.gen(1, &fbo);
        }
        return true;
    }

    bool copyGpu() {
        if (!object || !fbo || !gl.lock(interop, 1, &object)) return false;
        const auto scissor = glIsEnabled(GL_SCISSOR_TEST);
        const auto srgb = glIsEnabled(framebufferSrgb);
        glDisable(GL_SCISSOR_TEST);
        glDisable(framebufferSrgb);
        gl.bindFbo(drawFbo, fbo);
        gl.attach(drawFbo, color0, GL_TEXTURE_2D, name, 0);
        glDrawBuffer(color0);
        bool ok = gl.status(drawFbo) == complete;
        if (ok) {
            gl.blit(0, 0, width, height, 0, height, width, 0, GL_COLOR_BUFFER_BIT, GL_NEAREST);
            ok = glGetError() == GL_NO_ERROR;
        }
        gl.bindFbo(drawFbo, 0);
        if (scissor) glEnable(GL_SCISSOR_TEST);
        if (srgb) glEnable(framebufferSrgb);
        return gl.unlock(interop, 1, &object) && ok;
    }

    bool copyCpu() {
        const UINT pitch = width * 4;
        pixels.resize(pitch * (height + 1));
        GLint pbo{}, alignment{}, row{}, rows{}, skip{};
        if (gl.bindBuffer) {
            glGetIntegerv(packBinding, &pbo);
            if (pbo) gl.bindBuffer(packBuffer, 0);
        }
        glGetIntegerv(GL_PACK_ALIGNMENT, &alignment);
        glGetIntegerv(GL_PACK_ROW_LENGTH, &row);
        glGetIntegerv(GL_PACK_SKIP_ROWS, &rows);
        glGetIntegerv(GL_PACK_SKIP_PIXELS, &skip);
        glPixelStorei(GL_PACK_ALIGNMENT, 4);
        glPixelStorei(GL_PACK_ROW_LENGTH, 0);
        glPixelStorei(GL_PACK_SKIP_ROWS, 0);
        glPixelStorei(GL_PACK_SKIP_PIXELS, 0);
        glReadPixels(0, 0, width, height, GL_RGBA, GL_UNSIGNED_BYTE, pixels.data());
        glPixelStorei(GL_PACK_ALIGNMENT, alignment);
        glPixelStorei(GL_PACK_ROW_LENGTH, row);
        glPixelStorei(GL_PACK_SKIP_ROWS, rows);
        glPixelStorei(GL_PACK_SKIP_PIXELS, skip);
        if (pbo) gl.bindBuffer(packBuffer, pbo);
        if (glGetError() != GL_NO_ERROR) return false;

        auto scratch = pixels.data() + pitch * height;
        for (UINT y = 0; y < height / 2; ++y) {
            auto top = pixels.data() + y * pitch;
            auto bottom = pixels.data() + (height - 1 - y) * pitch;
            std::memcpy(scratch, top, pitch);
            std::memcpy(top, bottom, pitch);
            std::memcpy(bottom, scratch, pitch);
        }
        context->UpdateSubresource(texture.Get(), 0, nullptr, pixels.data(), pitch, 0);
        return true;
    }
};

FrameCapture::FrameCapture(bool allowInterop) : allowInterop_(allowInterop) {}
FrameCapture::~FrameCapture() = default;
void FrameCapture::shutdown() { impl_.reset(); }

CaptureMethod FrameCapture::activeMethod() const noexcept {
    return impl_ ? impl_->method : CaptureMethod::None;
}

bool FrameCapture::init(HDC dc, HWND hwnd) {
    if (!dc || !hwnd || !wglGetCurrentContext() || wglGetCurrentDC() != dc) return false;
    if (impl_ && impl_->rc == wglGetCurrentContext()) return true;
    shutdown();
    auto impl = std::make_unique<Impl>();
    for (auto type : {D3D_DRIVER_TYPE_HARDWARE, D3D_DRIVER_TYPE_WARP}) {
        if (SUCCEEDED(D3D11CreateDevice(nullptr, type, nullptr, D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                nullptr, 0, D3D11_SDK_VERSION, &impl->device, nullptr, &impl->context))) {
            if (allowInterop_ && impl->gl.available(dc))
                impl->interop = impl->gl.open(impl->device.Get());
            impl_ = std::move(impl);
            return true;
        }
    }
    return false;
}

bool FrameCapture::captureOpenGlFrame(HDC dc, uint32_t w, uint32_t h, CaptureResult& result) {
    result = {};
    if (!w || !h || w > D3D11_REQ_TEXTURE2D_U_OR_V_DIMENSION ||
        h > D3D11_REQ_TEXTURE2D_U_OR_V_DIMENSION || !init(dc, WindowFromDC(dc))) return false;
    LARGE_INTEGER start{}, end{}, freq{};
    QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&start);
    auto& s = *impl_;
    s.method = CaptureMethod::None;
    if ((!s.shared || w != s.width || h != s.height) && !s.resize(w, h)) return false;
    {
        BackBuffer source(s.gl);
        if (s.copyGpu()) {
            s.method = CaptureMethod::DxgiSharedHandle;
        } else {
            if (s.interop) {
                s.releaseInterop();
                s.gl.close(s.interop);
                s.interop = nullptr;
            }
            if (!s.copyCpu()) return false;
            s.method = CaptureMethod::CpuStaging;
        }
    }
    s.context->Flush();
    if (FAILED(s.device->GetDeviceRemovedReason())) {
        shutdown();
        return false;
    }
    QueryPerformanceCounter(&end);
    result = {s.method, reinterpret_cast<uintptr_t>(s.shared), w, h, DXGI_FORMAT_R8G8B8A8_UNORM,
              1000.0 * static_cast<double>(end.QuadPart - start.QuadPart) / static_cast<double>(freq.QuadPart)};
    return true;
}
} // namespace ttf::vr::bridge
#else

namespace {
using namespace ttf::vr;
using namespace ttf::vr::bridge;

struct HiddenWindow {
    HWND hwnd{};
    HDC dc{};
    HGLRC rc{};

    bool create() {
        WNDCLASSW wc{};
        wc.style = CS_OWNDC;
        wc.lpfnWndProc = DefWindowProcW;
        wc.hInstance = GetModuleHandleW(nullptr);
        wc.lpszClassName = L"TtfCaptureSmoke";
        if (!RegisterClassW(&wc)) return false;
        hwnd = CreateWindowW(wc.lpszClassName, L"", WS_POPUP, 0, 0, 128, 96,
                             nullptr, nullptr, wc.hInstance, nullptr);
        if (!hwnd || !(dc = GetDC(hwnd))) return false;
        PIXELFORMATDESCRIPTOR pfd{};
        pfd.nSize = sizeof(pfd);
        pfd.nVersion = 1;
        pfd.dwFlags = PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER;
        pfd.iPixelType = PFD_TYPE_RGBA;
        pfd.cColorBits = 32;
        const int index = ChoosePixelFormat(dc, &pfd);
        if (!index || !SetPixelFormat(dc, index, &pfd)) return false;
        rc = wglCreateContext(dc);
        return rc && wglMakeCurrent(dc, rc);
    }

    ~HiddenWindow() {
        wglMakeCurrent(nullptr, nullptr);
        if (rc) wglDeleteContext(rc);
        if (dc) ReleaseDC(hwnd, dc);
        if (hwnd) DestroyWindow(hwnd);
    }
};

bool checkPixels(const CaptureResult& r, bool green) {
    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11DeviceContext> context;
    ComPtr<ID3D11Texture2D> source, staging;
    for (auto type : {D3D_DRIVER_TYPE_HARDWARE, D3D_DRIVER_TYPE_WARP}) {
        if (SUCCEEDED(D3D11CreateDevice(nullptr, type, nullptr, 0, nullptr, 0,
                D3D11_SDK_VERSION, &device, nullptr, &context)) &&
            SUCCEEDED(device->OpenSharedResource(reinterpret_cast<HANDLE>(
                static_cast<uintptr_t>(r.dxgiSharedHandle)), IID_PPV_ARGS(&source)))) break;
    }
    if (!source) return false;
    D3D11_TEXTURE2D_DESC desc{};
    source->GetDesc(&desc);
    if (desc.Width != r.width || desc.Height != r.height ||
        static_cast<UINT>(desc.Format) != r.dxgiFormat || desc.Format != DXGI_FORMAT_R8G8B8A8_UNORM) return false;
    desc.MiscFlags = desc.BindFlags = 0;
    desc.Usage = D3D11_USAGE_STAGING;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    if (FAILED(device->CreateTexture2D(&desc, nullptr, &staging))) return false;
    context->CopyResource(staging.Get(), source.Get());
    D3D11_MAPPED_SUBRESOURCE map{};
    if (FAILED(context->Map(staging.Get(), 0, D3D11_MAP_READ, 0, &map))) return false;
    bool ok = true;
    for (UINT y = 0; y < r.height && ok; ++y) {
        const auto row = static_cast<const unsigned char*>(map.pData) + y * map.RowPitch;
        const bool top = y < r.height / 2;
        for (UINT x = 0; x < r.width; ++x) {
            const auto p = row + 4 * x;
            if (p[0] != (top && !green ? 255 : 0) || p[1] != (top && green ? 255 : 0) ||
                p[2] != (top ? 0 : 255)) {
                std::printf("Mismatch (%u,%u) RGB=(%u,%u,%u)\n", x, y, p[0], p[1], p[2]);
                ok = false;
                break;
            }
        }
    }
    context->Unmap(staging.Get(), 0);
    return ok;
}

void render(UINT w, UINT h, bool green) {
    glViewport(0, 0, w, h);
    glDisable(GL_SCISSOR_TEST);
    glClearColor(0, 0, 1, 1);
    glClear(GL_COLOR_BUFFER_BIT);
    glEnable(GL_SCISSOR_TEST);
    glScissor(0, h / 2, w, h / 2);
    glClearColor(green ? 0.f : 1.f, green ? 1.f : 0.f, 0, 1);
    glClear(GL_COLOR_BUFFER_BIT);
}

bool run(const HiddenWindow& window, bool automatic) {
    FrameCapture capture(automatic);
    if (!capture.init(window.dc, window.hwnd)) return false;
    uint64_t previous{};
    for (int i = 0; i < 3; ++i) {
        const UINT w = i == 2 ? 96 : 128, h = i == 2 ? 64 : 96;
        const bool green = i == 1;
        if (i == 2 && !SetWindowPos(window.hwnd, nullptr, 0, 0, w, h,
                SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE)) return false;
        render(w, h, green);
        glReadBuffer(GL_FRONT);
        glPixelStorei(GL_PACK_ROW_LENGTH, 150);
        CaptureResult r;
        if (!capture.captureOpenGlFrame(window.dc, w, h, r) || !r.dxgiSharedHandle ||
            r.dxgiSharedHandle > UINT32_MAX || r.width != w || r.height != h ||
            r.method != capture.activeMethod() || (i == 1 && previous != r.dxgiSharedHandle) ||
            (!automatic && r.method != CaptureMethod::CpuStaging)) return false;
        previous = r.dxgiSharedHandle;
        GLint read{}, row{};
        glGetIntegerv(GL_READ_BUFFER, &read);
        glGetIntegerv(GL_PACK_ROW_LENGTH, &row);
        if (read != GL_FRONT || row != 150 || !glIsEnabled(GL_SCISSOR_TEST)) return false;
        const bool ok = checkPixels(r, green);
        std::printf("%s %s %ux%u handle=0x%016llX capture=%.3f ms pixel orientation=%s\n",
            automatic ? "auto" : "forced",
            r.method == CaptureMethod::DxgiSharedHandle ? "DxgiSharedHandle (WGL_NV_DX_interop2)" :
            "CpuStaging (glReadPixels)", w, h, r.dxgiSharedHandle, r.lastCaptureMs, ok ? "PASS" : "FAIL");
        if (!ok) return false;
    }
    capture.shutdown();
    return capture.activeMethod() == CaptureMethod::None;
}
int testSwap(const HiddenWindow& window, const wchar_t* path) {
    // Never write into a live game or sidecar's IPC channel.
    if (HANDLE existing = OpenFileMappingW(FILE_MAP_READ, FALSE, kShmName)) {
        CloseHandle(existing);
        std::puts("IPC channel already in use");
        return 77;
    }
    HMODULE dll = LoadLibraryW(path);
    if (!dll) return 1;
    using Start = int (WINAPI*)(HWND);
    using Stop = void (WINAPI*)();
    using Method = uint32_t (WINAPI*)();
    using Push = void (WINAPI*)(int32_t, uint32_t, float, float, float, float, uint32_t);
    auto start = std::bit_cast<Start>(GetProcAddress(dll, "TtfVrBridgeStart"));
    auto stop = std::bit_cast<Stop>(GetProcAddress(dll, "TtfVrBridgeStop"));
    auto method = std::bit_cast<Method>(GetProcAddress(dll, "TtfVrBridgeGetCaptureMethod"));
    auto push = std::bit_cast<Push>(GetProcAddress(dll, "TtfVrBridgePushTelemetry"));
    if (!start || !stop || !method || !push || !start(window.hwnd)) {
        std::puts("Bridge export or start failed");
        FreeLibrary(dll);
        return 1;
    }
    HANDLE file = OpenFileMappingW(FILE_MAP_ALL_ACCESS, FALSE, kShmName);
    auto block = static_cast<SharedMemoryBlock*>(MapViewOfFile(file, FILE_MAP_ALL_ACCESS,
                                                             0, 0, sizeof(SharedMemoryBlock)));
    push(1, static_cast<uint32_t>(GameMode::Flight), .75f, .25f, 0, 0, TelemetryFlags::Afterburner);
    render(128, 96, false);
    GameToVrState state{};
    bool ok = block && block->magic == kIpcMagic && block->version == kIpcVersion &&
        block->structSize == sizeof(*block) && SwapBuffers(window.dc) && readGameToVr(*block, state) &&
        state.frameCounter == 1 && state.bridgePid == GetCurrentProcessId() &&
        state.gameHwnd == reinterpret_cast<uintptr_t>(window.hwnd) &&
        state.activeShipId == 1 && state.gameMode == static_cast<uint32_t>(GameMode::Flight) &&
        state.shakeX == .25f && state.boostIntensity == .75f && state.flags == TelemetryFlags::Afterburner &&
        state.captureMethod == method() && state.dxgiSharedHandle && state.texWidth == 128 &&
        state.texHeight == 96 && checkPixels({static_cast<CaptureMethod>(method()),
            state.dxgiSharedHandle, state.texWidth, state.texHeight, state.dxgiFormat}, false);
    stop();
    ok = ok && !method() && readGameToVr(*block, state) && !state.dxgiSharedHandle;
    if (block) UnmapViewOfFile(block);
    if (file) CloseHandle(file);
    FreeLibrary(dll);
    ok = ok && SwapBuffers(window.dc);
    std::printf("SwapBuffers hook, IPC, telemetry, pixel orientation and unload=%s\n", ok ? "PASS" : "FAIL");
    return ok ? 0 : 1;
}
} // namespace

int wmain(int argc, wchar_t** argv) {
    HiddenWindow window;
    if (!window.create()) {
        std::printf("OpenGL setup failed (Win32=%lu)\n", GetLastError());
        return 1;
    }
    if (argc == 2) return testSwap(window, argv[1]);
    if (!run(window, true) ||
        !SetWindowPos(window.hwnd, nullptr, 0, 0, 128, 96, SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE) ||
        !run(window, false)) {
        std::printf("Capture smoke failed (Win32=%lu, GL=0x%X)\n", GetLastError(), glGetError());
        return 1;
    }
    return 0;
}
#endif

