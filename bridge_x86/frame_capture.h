#pragma once

#include "ttf_vr_ipc.h"
#include <windows.h>
#include <memory>

namespace ttf::vr::bridge {
struct CaptureResult {
    CaptureMethod method = CaptureMethod::None;
    uint64_t dxgiSharedHandle = 0;
    uint32_t width = 0;
    uint32_t height = 0;
    uint32_t dxgiFormat = 0;
    double lastCaptureMs = 0.0;
};

// Use on the render thread with the source context current, including shutdown.
class FrameCapture {
public:
    explicit FrameCapture(bool allowInterop = true);
    ~FrameCapture();

    bool init(HDC glDc, HWND hwnd);
    void shutdown();
    bool captureOpenGlFrame(HDC glDc, uint32_t width, uint32_t height, CaptureResult& outResult);
    CaptureMethod activeMethod() const noexcept;

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
    bool allowInterop_;
};
} // namespace ttf::vr::bridge
