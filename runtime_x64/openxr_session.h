#pragma once

#include "vr_types.h"
#include <d3d11.h>
#include <memory>

namespace ttf::vr::rt {

class OpenXrSession {
public:
    OpenXrSession();
    ~OpenXrSession();
    bool init(std::string& error);
    ID3D11Device* device() const;
    ID3D11DeviceContext* context() const;

    // Idle and Exit require no endFrame. Runtime errors throw std::runtime_error.
    enum class Frame { Idle, Render, Exit };
    Frame beginFrame(EyeView (&eyes)[2], HandPose (&hands)[2]);
    void acquireEyeTarget(int eye, ID3D11RenderTargetView** rtv, ID3D11DepthStencilView** dsv);
    void releaseEyeTarget(int eye);
    void endFrame();
    void applyHaptic(bool isRightHand, float amplitude, float durationSec, float frequencyHz);

private:
    struct Impl;
    std::unique_ptr<Impl> impl_;
};

} // namespace ttf::vr::rt
