#include "mock_hmd.h"
#include <windowsx.h>
#include <wincodec.h>
#include <stdexcept>

namespace ttf::vr::rt {
using Microsoft::WRL::ComPtr;
namespace {
void check(HRESULT hr, const char* operation) {
    if (FAILED(hr)) throw std::runtime_error(std::string(operation) + " failed (HRESULT " + std::to_string(hr) + ")");
}
}

MockHmd::~MockHmd() {
    if (window_) DestroyWindow(window_);
}

LRESULT CALLBACK MockHmd::windowProc(HWND hwnd, UINT msg, WPARAM key, LPARAM data) {
    if (msg == WM_NCCREATE) {
        auto create = reinterpret_cast<CREATESTRUCTW*>(data);
        SetWindowLongPtrW(hwnd, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(create->lpCreateParams));
    }
    auto self = reinterpret_cast<MockHmd*>(GetWindowLongPtrW(hwnd, GWLP_USERDATA));
    if (!self) return DefWindowProcW(hwnd, msg, key, data);
    switch (msg) {
    case WM_DESTROY:
        self->window_ = nullptr;
        return 0;
    case WM_LBUTTONDOWN:
        self->cursor_ = {GET_X_LPARAM(data), GET_Y_LPARAM(data)};
        SetCapture(hwnd);
        return 0;
    case WM_LBUTTONUP:
        if (GetCapture() == hwnd) ReleaseCapture();
        return 0;
    case WM_MOUSEMOVE:
        if (GetCapture() == hwnd) {
            POINT p{GET_X_LPARAM(data), GET_Y_LPARAM(data)};
            self->yawDeg -= (p.x - self->cursor_.x) * 0.15f;
            self->pitchDeg = std::clamp(self->pitchDeg - (p.y - self->cursor_.y) * 0.15f, -89.f, 89.f);
            self->cursor_ = p;
        }
        return 0;
    case WM_KEYDOWN:
        if (data & (1L << 30)) return 0;
        switch (key) {
        case VK_ESCAPE: DestroyWindow(hwnd); break;
        case 'R':
            self->yawDeg = self->pitchDeg = self->rollDeg = 0;
            self->posOffset = {};
            break;
        case 'M': self->toggleMode = true; break;
        case 'C': self->cyclePreset = true; break;
        }
        return 0;
    }
    return DefWindowProcW(hwnd, msg, key, data);
}

bool MockHmd::init(UINT width, UINT height, bool offscreen, std::string& error) try {
    width_ = width;
    height_ = height;
    constexpr auto format = DXGI_FORMAT_B8G8R8A8_UNORM;
    DXGI_SWAP_CHAIN_DESC desc{};
    if (!offscreen) {
        WNDCLASSW wc{};
        wc.lpfnWndProc = windowProc;
        wc.hInstance = GetModuleHandleW(nullptr);
        wc.lpszClassName = L"TachyonVRMockHmd";
        wc.hCursor = LoadCursorW(nullptr, MAKEINTRESOURCEW(32512));
        if (!RegisterClassW(&wc) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS)
            throw std::runtime_error("Failed to register preview window");
        constexpr DWORD style = WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU | WS_MINIMIZEBOX;
        RECT rect{0, 0, LONG(width), LONG(height)};
        AdjustWindowRect(&rect, style, FALSE);
        window_ = CreateWindowW(wc.lpszClassName, L"Tachyon VR | Drag to look, WASD move, R reset, C comfort, M mode",
            style, CW_USEDEFAULT, CW_USEDEFAULT, rect.right - rect.left, rect.bottom - rect.top,
            nullptr, nullptr, wc.hInstance, this);
        if (!window_) throw std::runtime_error("Failed to create preview window");
        desc.BufferDesc = {width, height, {}, format};
        desc.BufferUsage = DXGI_USAGE_RENDER_TARGET_OUTPUT;
        desc.BufferCount = 2;
        desc.SampleDesc.Count = 1;
        desc.OutputWindow = window_;
        desc.Windowed = TRUE;
    }
    HRESULT hr = E_FAIL;
    for (auto driver : {D3D_DRIVER_TYPE_HARDWARE, D3D_DRIVER_TYPE_WARP}) {
        constexpr D3D_FEATURE_LEVEL level = D3D_FEATURE_LEVEL_11_0;
        hr = D3D11CreateDeviceAndSwapChain(nullptr, driver, nullptr, D3D11_CREATE_DEVICE_BGRA_SUPPORT,
            &level, 1, D3D11_SDK_VERSION, offscreen ? nullptr : &desc, offscreen ? nullptr : swap_.ReleaseAndGetAddressOf(),
            device_.ReleaseAndGetAddressOf(), nullptr, context_.ReleaseAndGetAddressOf());
        if (SUCCEEDED(hr)) break;
    }
    check(hr, "D3D11 hardware and WARP device creation");
    D3D11_TEXTURE2D_DESC tex{width, height, 1, 1, format, {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_RENDER_TARGET};
    if (swap_) check(swap_->GetBuffer(0, IID_PPV_ARGS(&color_)), "GetBuffer");
    else check(device_->CreateTexture2D(&tex, nullptr, &color_), "Offscreen texture");
    check(device_->CreateRenderTargetView(color_.Get(), nullptr, &rtv_), "Preview RTV");
    tex.Format = DXGI_FORMAT_D24_UNORM_S8_UINT;
    tex.BindFlags = D3D11_BIND_DEPTH_STENCIL;
    ComPtr<ID3D11Texture2D> depth;
    check(device_->CreateTexture2D(&tex, nullptr, &depth), "Depth buffer");
    check(device_->CreateDepthStencilView(depth.Get(), nullptr, &dsv_), "Preview DSV");
    if (window_) ShowWindow(window_, SW_SHOW);
    return true;
} catch (const std::exception& ex) {
    error = ex.what();
    return false;
}

bool MockHmd::pumpEvents(float dtSeconds) {
    cyclePreset = toggleMode = false;
    if (!swap_) return true;
    MSG msg{};
    while (PeekMessageW(&msg, nullptr, 0, 0, PM_REMOVE)) {
        if (msg.message == WM_QUIT) return false;
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    if (!window_) return false;
    if (GetForegroundWindow() == window_) {
        auto key = [](int k) { return GetKeyState(k) < 0 ? 1.f : 0.f; };
        const float step = 0.25f * dtSeconds;
        posOffset.x = std::clamp(posOffset.x + step * (key('D') - key('A')), -0.3f, 0.3f);
        posOffset.z = std::clamp(posOffset.z + step * (key('S') - key('W')), -0.3f, 0.3f);
    }
    return true;
}

EyeView MockHmd::eyeView() const {
    EyeView eye;
    eye.width = width_;
    eye.height = height_;
    eye.eyePos = posOffset;
    eye.view = Mat4::inverseRigid(posOffset, quatFromYawPitchRoll(yawDeg*kDegToRad, pitchDeg*kDegToRad, rollDeg*kDegToRad));
    eye.proj = Mat4::perspectiveFovRhD3d(fovYDeg*kDegToRad, float(width_) / float(height_), 0.02f, 1000.f);
    return eye;
}

bool MockHmd::present() {
    return !swap_ || SUCCEEDED(swap_->Present(1, 0));
}

// The calling thread initializes COM before loading assets or encoding PNGs.
bool MockHmd::saveScreenshotPng(const std::wstring& pngPath, std::string& outError) try {
    if (!color_) throw std::runtime_error("No preview texture");
    D3D11_TEXTURE2D_DESC desc{};
    color_->GetDesc(&desc);
    desc.Usage = D3D11_USAGE_STAGING;
    desc.CPUAccessFlags = D3D11_CPU_ACCESS_READ;
    desc.BindFlags = desc.MiscFlags = 0;
    ComPtr<ID3D11Texture2D> copy;
    check(device_->CreateTexture2D(&desc, nullptr, &copy), "Screenshot staging texture");
    context_->CopyResource(copy.Get(), color_.Get());

    ComPtr<IWICImagingFactory> wic;
    check(CoCreateInstance(CLSID_WICImagingFactory, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&wic)), "WIC factory");
    ComPtr<IWICStream> stream;
    check(wic->CreateStream(&stream), "WIC stream");
    check(stream->InitializeFromFilename(pngPath.c_str(), GENERIC_WRITE), "Open PNG output");
    ComPtr<IWICBitmapEncoder> encoder;
    check(wic->CreateEncoder(GUID_ContainerFormatPng, nullptr, &encoder), "PNG encoder");
    check(encoder->Initialize(stream.Get(), WICBitmapEncoderNoCache), "Initialize PNG");
    ComPtr<IWICBitmapFrameEncode> frame;
    check(encoder->CreateNewFrame(&frame, nullptr), "PNG frame");
    check(frame->Initialize(nullptr), "Initialize frame");
    check(frame->SetSize(width_, height_), "PNG size");
    auto format = GUID_WICPixelFormat32bppBGRA;
    check(frame->SetPixelFormat(&format), "PNG format");
    if (format != GUID_WICPixelFormat32bppBGRA) throw std::runtime_error("PNG encoder lacks BGRA support");
    D3D11_MAPPED_SUBRESOURCE pixels{};
    check(context_->Map(copy.Get(), 0, D3D11_MAP_READ, 0, &pixels), "Screenshot readback");
    HRESULT hr = frame->WritePixels(height_, pixels.RowPitch, pixels.RowPitch * height_, static_cast<BYTE*>(pixels.pData));
    context_->Unmap(copy.Get(), 0);
    check(hr, "Write PNG pixels");
    check(frame->Commit(), "Commit PNG frame");
    check(encoder->Commit(), "Commit PNG");
    return true;
} catch (const std::exception& ex) {
    outError = ex.what();
    return false;
}

} // namespace ttf::vr::rt
