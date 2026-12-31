#pragma once

#include "vr_types.h"
#include <windows.h>
#include <d3d11.h>
#include <wrl/client.h>

namespace ttf::vr::rt {

class MockHmd {
public:
    MockHmd() = default;
    ~MockHmd();
    MockHmd(const MockHmd&) = delete;
    MockHmd& operator=(const MockHmd&) = delete;

    bool init(UINT width, UINT height, bool offscreen, std::string& error);
    bool pumpEvents(float dtSeconds);
    EyeView eyeView() const;
    bool present();
    bool saveScreenshotPng(const std::wstring& pngPath, std::string& outError);

    ID3D11Device* device() const { return device_.Get(); }
    ID3D11DeviceContext* context() const { return context_.Get(); }
    ID3D11RenderTargetView* rtv() const { return rtv_.Get(); }
    ID3D11DepthStencilView* dsv() const { return dsv_.Get(); }

    float yawDeg = 0, pitchDeg = 0, rollDeg = 0, fovYDeg = 72;
    Vec3 posOffset{};
    bool cyclePreset = false, toggleMode = false;

private:
    static LRESULT CALLBACK windowProc(HWND, UINT, WPARAM, LPARAM);
    HWND window_ = nullptr;
    POINT cursor_{};
    UINT width_ = 0, height_ = 0;
    Microsoft::WRL::ComPtr<ID3D11Device> device_;
    Microsoft::WRL::ComPtr<ID3D11DeviceContext> context_;
    Microsoft::WRL::ComPtr<IDXGISwapChain> swap_;
    Microsoft::WRL::ComPtr<ID3D11Texture2D> color_;
    Microsoft::WRL::ComPtr<ID3D11RenderTargetView> rtv_;
    Microsoft::WRL::ComPtr<ID3D11DepthStencilView> dsv_;
};

} // namespace ttf::vr::rt
