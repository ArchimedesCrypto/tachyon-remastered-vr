#include "openxr_session.h"
#include <openxr/openxr.h>
#include <openxr/openxr_platform.h>
#include <wrl/client.h>
#include <vector>
#include <stdexcept>

namespace ttf::vr::rt {
using Microsoft::WRL::ComPtr;
namespace {
constexpr auto stereo = XR_VIEW_CONFIGURATION_TYPE_PRIMARY_STEREO;
constexpr XrPosef identity{{0, 0, 0, 1}, {}};

void check(XrResult result, const char* operation) {
    if (XR_FAILED(result)) {
        std::string detail = "OpenXR result " + std::to_string(result);
        if (result == XR_ERROR_RUNTIME_UNAVAILABLE) detail = "no active OpenXR runtime";
        if (result == XR_ERROR_FORM_FACTOR_UNAVAILABLE) detail = "no connected headset";
        if (result == XR_ERROR_EXTENSION_NOT_PRESENT) detail = "runtime lacks D3D11 support";
        throw std::runtime_error(std::string(operation) + " failed (" + detail + ")");
    }
}
void check(HRESULT hr, const char* operation) {
    if (FAILED(hr)) throw std::runtime_error(std::string(operation) + " failed (HRESULT " + std::to_string(hr) + ")");
}
Vec3 position(const XrPosef& p) { return {p.position.x, p.position.y, p.position.z}; }
Quat rotation(const XrPosef& p) { return {p.orientation.x, p.orientation.y, p.orientation.z, p.orientation.w}; }
}

struct OpenXrSession::Impl {
    XrInstance instance{};
    XrSystemId system{};
    XrSession session{};
    XrSpace local{}, view{};
    ComPtr<ID3D11Device> device;
    ComPtr<ID3D11DeviceContext> context;
    struct Target {
        XrSwapchain swap{};
        std::vector<ComPtr<ID3D11RenderTargetView>> colors;
        ComPtr<ID3D11DepthStencilView> depth;
        bool acquired = false;
    } targets[2];
    XrCompositionLayerProjectionView projection[2]{};
    XrTime time{};
    bool running = false, focused = false;

    XrActionSet actions{};
    XrPath user[2]{};
    XrAction pose{}, aim{}, trigger{}, squeeze{}, stick{}, primary{}, secondary{}, click{}, menu{}, vibration{};
    XrSpace gripSpace[2]{}, aimSpace[2]{};

    ~Impl();
    void initialize();
    void createTargets();
    void createActions();
    void locateHand(int index, HandPose& hand);
    XrPath path(const std::string& text) const;
    void submit(bool render);
};

OpenXrSession::Impl::~Impl() {
    if (context) context->ClearState();
    for (int i = 0; i < 2; ++i) {
        if (gripSpace[i]) xrDestroySpace(gripSpace[i]);
        if (aimSpace[i]) xrDestroySpace(aimSpace[i]);
        targets[i].colors.clear();
        if (targets[i].swap) xrDestroySwapchain(targets[i].swap);
    }
    if (local) xrDestroySpace(local);
    if (view) xrDestroySpace(view);
    if (session) xrDestroySession(session);
    if (actions) xrDestroyActionSet(actions);
    if (instance) xrDestroyInstance(instance);
}

void OpenXrSession::Impl::initialize() {
    const char* extension = XR_KHR_D3D11_ENABLE_EXTENSION_NAME;
    XrInstanceCreateInfo info{XR_TYPE_INSTANCE_CREATE_INFO};
    strcpy_s(info.applicationInfo.applicationName, "Tachyon VR");
    info.applicationInfo.apiVersion = XR_MAKE_VERSION(1, 0, 0);
    info.enabledExtensionCount = 1;
    info.enabledExtensionNames = &extension;
    check(xrCreateInstance(&info, &instance), "xrCreateInstance");
    XrSystemGetInfo systemInfo{XR_TYPE_SYSTEM_GET_INFO};
    systemInfo.formFactor = XR_FORM_FACTOR_HEAD_MOUNTED_DISPLAY;
    check(xrGetSystem(instance, &systemInfo, &system), "xrGetSystem");

    PFN_xrGetD3D11GraphicsRequirementsKHR getRequirements{};
    check(xrGetInstanceProcAddr(instance, "xrGetD3D11GraphicsRequirementsKHR",
        reinterpret_cast<PFN_xrVoidFunction*>(&getRequirements)), "D3D11 extension lookup");
    if (!getRequirements) throw std::runtime_error("Missing D3D11 graphics requirements function");
    XrGraphicsRequirementsD3D11KHR req{XR_TYPE_GRAPHICS_REQUIREMENTS_D3D11_KHR};
    check(getRequirements(instance, system, &req), "xrGetD3D11GraphicsRequirementsKHR");
    ComPtr<IDXGIFactory1> factory;
    check(CreateDXGIFactory1(IID_PPV_ARGS(&factory)), "CreateDXGIFactory1");
    ComPtr<IDXGIAdapter1> adapter;
    for (UINT i = 0; ; ++i) {
        HRESULT hr = factory->EnumAdapters1(i, adapter.ReleaseAndGetAddressOf());
        if (hr == DXGI_ERROR_NOT_FOUND) throw std::runtime_error("OpenXR headset graphics adapter unavailable");
        check(hr, "EnumAdapters1");
        DXGI_ADAPTER_DESC1 desc{};
        check(adapter->GetDesc1(&desc), "Adapter description");
        if (desc.AdapterLuid.HighPart == req.adapterLuid.HighPart && desc.AdapterLuid.LowPart == req.adapterLuid.LowPart) break;
    }
    D3D_FEATURE_LEVEL level = std::max(req.minFeatureLevel, D3D_FEATURE_LEVEL_11_0);
    check(D3D11CreateDevice(adapter.Get(), D3D_DRIVER_TYPE_UNKNOWN, nullptr, D3D11_CREATE_DEVICE_BGRA_SUPPORT,
        &level, 1, D3D11_SDK_VERSION, &device, nullptr, &context), "OpenXR D3D11 device");
    XrGraphicsBindingD3D11KHR binding{XR_TYPE_GRAPHICS_BINDING_D3D11_KHR};
    binding.device = device.Get();
    XrSessionCreateInfo create{XR_TYPE_SESSION_CREATE_INFO};
    create.next = &binding;
    create.systemId = system;
    check(xrCreateSession(instance, &create, &session), "xrCreateSession");
    XrReferenceSpaceCreateInfo space{XR_TYPE_REFERENCE_SPACE_CREATE_INFO};
    space.poseInReferenceSpace = identity;
    space.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_LOCAL;
    check(xrCreateReferenceSpace(session, &space, &local), "LOCAL space");
    space.referenceSpaceType = XR_REFERENCE_SPACE_TYPE_VIEW;
    check(xrCreateReferenceSpace(session, &space, &view), "VIEW space");
    createTargets();
    createActions();
}

void OpenXrSession::Impl::createTargets() {
    uint32_t count{};
    check(xrEnumerateSwapchainFormats(session, 0, &count, nullptr), "Swapchain format count");
    std::vector<int64_t> formats(count);
    check(xrEnumerateSwapchainFormats(session, count, &count, formats.data()), "Swapchain formats");
    DXGI_FORMAT format = DXGI_FORMAT_UNKNOWN;
    for (auto f : {DXGI_FORMAT_R8G8B8A8_UNORM_SRGB, DXGI_FORMAT_R8G8B8A8_UNORM}) {
        if (std::find(formats.begin(), formats.end(), f) != formats.end()) {
            format = f;
            break;
        }
    }
    if (format == DXGI_FORMAT_UNKNOWN) throw std::runtime_error("OpenXR requires an RGBA8 swapchain");
    XrViewConfigurationView views[2]{{XR_TYPE_VIEW_CONFIGURATION_VIEW}, {XR_TYPE_VIEW_CONFIGURATION_VIEW}};
    check(xrEnumerateViewConfigurationViews(instance, system, stereo, 2, &count, views), "Stereo view configuration");
    if (count != 2) throw std::runtime_error("Expected two OpenXR views");
    for (int i = 0; i < 2; ++i) {
        auto& target = targets[i];
        XrSwapchainCreateInfo info{XR_TYPE_SWAPCHAIN_CREATE_INFO};
        info.usageFlags = XR_SWAPCHAIN_USAGE_COLOR_ATTACHMENT_BIT;
        info.format = format;
        info.sampleCount = info.arraySize = info.faceCount = info.mipCount = 1;
        info.width = views[i].recommendedImageRectWidth;
        info.height = views[i].recommendedImageRectHeight;
        check(xrCreateSwapchain(session, &info, &target.swap), "xrCreateSwapchain");
        projection[i].type = XR_TYPE_COMPOSITION_LAYER_PROJECTION_VIEW;
        projection[i].subImage.swapchain = target.swap;
        projection[i].subImage.imageRect.extent = {int32_t(info.width), int32_t(info.height)};
        check(xrEnumerateSwapchainImages(target.swap, 0, &count, nullptr), "Swapchain image count");
        std::vector<XrSwapchainImageD3D11KHR> images(count, {XR_TYPE_SWAPCHAIN_IMAGE_D3D11_KHR});
        check(xrEnumerateSwapchainImages(target.swap, count, &count,
            reinterpret_cast<XrSwapchainImageBaseHeader*>(images.data())), "Swapchain images");
        target.colors.resize(count);
        D3D11_RENDER_TARGET_VIEW_DESC rtv{format, D3D11_RTV_DIMENSION_TEXTURE2D};
        for (uint32_t j = 0; j < count; ++j)
            check(device->CreateRenderTargetView(images[j].texture, &rtv, &target.colors[j]), "XR color view");
        D3D11_TEXTURE2D_DESC desc{info.width, info.height, 1, 1, DXGI_FORMAT_D24_UNORM_S8_UINT,
            {1, 0}, D3D11_USAGE_DEFAULT, D3D11_BIND_DEPTH_STENCIL};
        ComPtr<ID3D11Texture2D> depth;
        check(device->CreateTexture2D(&desc, nullptr, &depth), "XR depth texture");
        check(device->CreateDepthStencilView(depth.Get(), nullptr, &target.depth), "XR depth view");
    }
}

XrPath OpenXrSession::Impl::path(const std::string& text) const {
    XrPath value{};
    check(xrStringToPath(instance, text.c_str(), &value), text.c_str());
    return value;
}

void OpenXrSession::Impl::createActions() {
    XrActionSetCreateInfo info{XR_TYPE_ACTION_SET_CREATE_INFO};
    strcpy_s(info.actionSetName, "cockpit");
    strcpy_s(info.localizedActionSetName, "Cockpit");
    check(xrCreateActionSet(instance, &info, &actions), "xrCreateActionSet");
    const std::string roots[]{"/user/hand/left", "/user/hand/right"};
    for (int i = 0; i < 2; ++i) user[i] = path(roots[i]);
    auto action = [&](XrActionType type, const char* name) {
        XrActionCreateInfo create{XR_TYPE_ACTION_CREATE_INFO};
        strcpy_s(create.actionName, name);
        strcpy_s(create.localizedActionName, name);
        create.actionType = type;
        create.countSubactionPaths = 2;
        create.subactionPaths = user;
        XrAction handle{};
        check(xrCreateAction(actions, &create, &handle), name);
        return handle;
    };
    pose = action(XR_ACTION_TYPE_POSE_INPUT, "grip_pose");
    aim = action(XR_ACTION_TYPE_POSE_INPUT, "aim_pose");
    trigger = action(XR_ACTION_TYPE_FLOAT_INPUT, "trigger");
    squeeze = action(XR_ACTION_TYPE_FLOAT_INPUT, "grip");
    stick = action(XR_ACTION_TYPE_VECTOR2F_INPUT, "thumbstick");
    primary = action(XR_ACTION_TYPE_BOOLEAN_INPUT, "primary");
    secondary = action(XR_ACTION_TYPE_BOOLEAN_INPUT, "secondary");
    click = action(XR_ACTION_TYPE_BOOLEAN_INPUT, "stick_click");
    menu = action(XR_ACTION_TYPE_BOOLEAN_INPUT, "menu");
    vibration = action(XR_ACTION_TYPE_VIBRATION_OUTPUT, "haptic");

    enum Profile { Touch, Index, Motion, Simple };
    const char* profiles[]{"oculus/touch_controller", "valve/index_controller",
                           "microsoft/motion_controller", "khr/simple_controller"};
    for (auto profile : {Touch, Index, Motion, Simple}) {
        std::vector<XrActionSuggestedBinding> bindings;
        for (int i = 0; i < 2; ++i) {
            auto bind = [&](XrAction handle, const char* suffix) {
                bindings.push_back({handle, path(roots[i] + suffix)});
            };
            bind(pose, "/input/grip/pose");
            bind(aim, "/input/aim/pose");
            bind(vibration, "/output/haptic");
            if (profile == Simple || profile == Motion || (profile == Touch && i == 0))
                bind(menu, "/input/menu/click");
            // Simple controllers only have Select and Menu. OpenXR converts click to float.
            if (profile == Simple) {
                bind(trigger, "/input/select/click");
                bind(primary, "/input/select/click");
                bind(secondary, "/input/menu/click");
                continue;
            }
            bind(trigger, "/input/trigger/value");
            bind(squeeze, profile == Motion ? "/input/squeeze/click" : "/input/squeeze/value");
            bind(stick, "/input/thumbstick");
            bind(click, "/input/thumbstick/click");
            if (profile == Motion) {
                bind(primary, "/input/trackpad/click");
                bind(secondary, "/input/menu/click");
            } else {
                bool xy = profile == Touch && i == 0;
                bind(primary, xy ? "/input/x/click" : "/input/a/click");
                bind(secondary, xy ? "/input/y/click" : "/input/b/click");
            }
        }
        XrInteractionProfileSuggestedBinding suggested{XR_TYPE_INTERACTION_PROFILE_SUGGESTED_BINDING};
        suggested.interactionProfile = path(std::string("/interaction_profiles/") + profiles[profile]);
        suggested.countSuggestedBindings = uint32_t(bindings.size());
        suggested.suggestedBindings = bindings.data();
        auto result = xrSuggestInteractionProfileBindings(instance, &suggested);
        if (result != XR_ERROR_PATH_UNSUPPORTED) check(result, profiles[profile]);
    }

    XrSessionActionSetsAttachInfo attach{XR_TYPE_SESSION_ACTION_SETS_ATTACH_INFO};
    attach.countActionSets = 1;
    attach.actionSets = &actions;
    check(xrAttachSessionActionSets(session, &attach), "xrAttachSessionActionSets");
    for (int i = 0; i < 2; ++i) {
        XrActionSpaceCreateInfo space{XR_TYPE_ACTION_SPACE_CREATE_INFO};
        space.subactionPath = user[i];
        space.poseInActionSpace = identity;
        space.action = pose;
        check(xrCreateActionSpace(session, &space, &gripSpace[i]), "Grip space");
        space.action = aim;
        check(xrCreateActionSpace(session, &space, &aimSpace[i]), "Aim space");
    }
}

void OpenXrSession::Impl::locateHand(int index, HandPose& hand) {
    XrActionStateGetInfo get{XR_TYPE_ACTION_STATE_GET_INFO};
    get.subactionPath = user[index];
    auto locate = [&](XrAction action, XrSpace space) {
        get.action = action;
        XrActionStatePose state{XR_TYPE_ACTION_STATE_POSE};
        check(xrGetActionStatePose(session, &get, &state), "Pose state");
        if (!state.isActive) return false;
        XrSpaceLocation loc{XR_TYPE_SPACE_LOCATION};
        check(xrLocateSpace(space, local, time, &loc), "Locate hand");
        constexpr auto valid = XR_SPACE_LOCATION_POSITION_VALID_BIT | XR_SPACE_LOCATION_ORIENTATION_VALID_BIT;
        if ((loc.locationFlags & valid) != valid) return false;
        hand.position = position(loc.pose);
        hand.orientation = rotation(loc.pose);
        return true;
    };
    // HandPose contains a single transform. Prefer the physical grip for proxies.
    hand.tracked = locate(pose, gripSpace[index]) || locate(aim, aimSpace[index]);
    auto scalar = [&](XrAction action) {
        get.action = action;
        XrActionStateFloat state{XR_TYPE_ACTION_STATE_FLOAT};
        check(xrGetActionStateFloat(session, &get, &state), "Analog state");
        return state.isActive ? state.currentState : 0.f;
    };
    auto button = [&](XrAction action) {
        get.action = action;
        XrActionStateBoolean state{XR_TYPE_ACTION_STATE_BOOLEAN};
        check(xrGetActionStateBoolean(session, &get, &state), "Button state");
        return state.isActive && state.currentState;
    };
    hand.trigger = scalar(trigger);
    hand.grip = scalar(squeeze);
    hand.primaryButton = button(primary);
    hand.secondaryButton = button(secondary);
    hand.thumbstickClick = button(click);
    hand.menuButton = button(menu);
    get.action = stick;
    XrActionStateVector2f xy{XR_TYPE_ACTION_STATE_VECTOR2F};
    check(xrGetActionStateVector2f(session, &get, &xy), "Thumbstick state");
    if (xy.isActive) hand.thumbstick = {xy.currentState.x, xy.currentState.y};
}

OpenXrSession::OpenXrSession() = default;
OpenXrSession::~OpenXrSession() = default;
bool OpenXrSession::init(std::string& error) try {
    auto state = std::make_unique<Impl>();
    state->initialize();
    impl_ = std::move(state);
    return true;
} catch (const std::exception& ex) {
    error = ex.what();
    return false;
}

ID3D11Device* OpenXrSession::device() const { return impl_ ? impl_->device.Get() : nullptr; }
ID3D11DeviceContext* OpenXrSession::context() const { return impl_ ? impl_->context.Get() : nullptr; }

OpenXrSession::Frame OpenXrSession::beginFrame(EyeView (&eyes)[2], HandPose (&hands)[2]) {
    auto& s = *impl_;
    for (;;) {
        XrEventDataBuffer event{XR_TYPE_EVENT_DATA_BUFFER};
        const auto result = xrPollEvent(s.instance, &event);
        if (result == XR_EVENT_UNAVAILABLE) break;
        check(result, "xrPollEvent");
        if (event.type == XR_TYPE_EVENT_DATA_INSTANCE_LOSS_PENDING) return Frame::Exit;
        if (event.type != XR_TYPE_EVENT_DATA_SESSION_STATE_CHANGED) continue;
        const auto& change = reinterpret_cast<const XrEventDataSessionStateChanged&>(event);
        s.focused = change.state == XR_SESSION_STATE_FOCUSED;
        if (change.state == XR_SESSION_STATE_READY && !s.running) {
            XrSessionBeginInfo begin{XR_TYPE_SESSION_BEGIN_INFO};
            begin.primaryViewConfigurationType = stereo;
            check(xrBeginSession(s.session, &begin), "xrBeginSession");
            s.running = true;
        } else if (change.state == XR_SESSION_STATE_STOPPING && s.running) {
            check(xrEndSession(s.session), "xrEndSession");
            s.running = false;
        } else if (change.state == XR_SESSION_STATE_EXITING || change.state == XR_SESSION_STATE_LOSS_PENDING) {
            return Frame::Exit;
        }
    }
    if (!s.running) {
        Sleep(10);
        return Frame::Idle;
    }
    XrFrameWaitInfo wait{XR_TYPE_FRAME_WAIT_INFO};
    XrFrameState frame{XR_TYPE_FRAME_STATE};
    check(xrWaitFrame(s.session, &wait, &frame), "xrWaitFrame");
    s.time = frame.predictedDisplayTime;
    XrFrameBeginInfo begin{XR_TYPE_FRAME_BEGIN_INFO};
    check(xrBeginFrame(s.session, &begin), "xrBeginFrame");
    XrActiveActionSet active{s.actions, XR_NULL_PATH};
    XrActionsSyncInfo sync{XR_TYPE_ACTIONS_SYNC_INFO};
    sync.countActiveActionSets = 1;
    sync.activeActionSets = &active;
    const auto synced = xrSyncActions(s.session, &sync);
    check(synced, "xrSyncActions");
    if (!frame.shouldRender) {
        s.submit(false);
        return Frame::Idle;
    }
    XrViewLocateInfo locate{XR_TYPE_VIEW_LOCATE_INFO};
    locate.viewConfigurationType = stereo;
    locate.displayTime = s.time;
    locate.space = s.local;
    XrViewState state{XR_TYPE_VIEW_STATE};
    XrView views[2]{{XR_TYPE_VIEW}, {XR_TYPE_VIEW}};
    uint32_t count{};
    check(xrLocateViews(s.session, &locate, &state, 2, &count, views), "xrLocateViews");
    constexpr auto valid = XR_VIEW_STATE_POSITION_VALID_BIT | XR_VIEW_STATE_ORIENTATION_VALID_BIT;
    if (count != 2 || (state.viewStateFlags & valid) != valid) {
        s.submit(false);
        return Frame::Idle;
    }
    for (int i = 0; i < 2; ++i) {
        auto& layer = s.projection[i];
        layer.pose = views[i].pose;
        const auto& f = layer.fov = views[i].fov;
        auto& eye = eyes[i];
        eye.eyeIndex = i;
        eye.width = layer.subImage.imageRect.extent.width;
        eye.height = layer.subImage.imageRect.extent.height;
        eye.eyePos = position(layer.pose);
        eye.view = Mat4::inverseRigid(eye.eyePos, rotation(layer.pose));
        eye.proj = Mat4::perspectiveAsymmetricRhD3d(f.angleLeft, f.angleRight, f.angleDown, f.angleUp, .02f, 1000.f);
        hands[i] = {};
        if (synced == XR_SUCCESS) s.locateHand(i, hands[i]);
    }
    return Frame::Render;
}

void OpenXrSession::acquireEyeTarget(int eye, ID3D11RenderTargetView** rtv, ID3D11DepthStencilView** dsv) {
    if (eye < 0 || eye > 1 || !rtv || !dsv) throw std::invalid_argument("Invalid eye target");
    auto& target = impl_->targets[eye];
    if (target.acquired) throw std::logic_error("Eye target already acquired");
    uint32_t index{};
    XrSwapchainImageAcquireInfo acquire{XR_TYPE_SWAPCHAIN_IMAGE_ACQUIRE_INFO};
    check(xrAcquireSwapchainImage(target.swap, &acquire, &index), "xrAcquireSwapchainImage");
    XrSwapchainImageWaitInfo wait{XR_TYPE_SWAPCHAIN_IMAGE_WAIT_INFO};
    wait.timeout = XR_INFINITE_DURATION;
    check(xrWaitSwapchainImage(target.swap, &wait), "xrWaitSwapchainImage");
    target.acquired = true;
    *rtv = target.colors.at(index).Get();
    *dsv = target.depth.Get();
}

void OpenXrSession::releaseEyeTarget(int eye) {
    if (eye < 0 || eye > 1 || !impl_->targets[eye].acquired) throw std::logic_error("Eye target not acquired");
    auto& target = impl_->targets[eye];
    impl_->context->OMSetRenderTargets(0, nullptr, nullptr);
    XrSwapchainImageReleaseInfo release{XR_TYPE_SWAPCHAIN_IMAGE_RELEASE_INFO};
    check(xrReleaseSwapchainImage(target.swap, &release), "xrReleaseSwapchainImage");
    target.acquired = false;
}

void OpenXrSession::Impl::submit(bool render) {
    XrCompositionLayerProjection layer{XR_TYPE_COMPOSITION_LAYER_PROJECTION};
    layer.space = local;
    layer.viewCount = 2;
    layer.views = projection;
    auto base = reinterpret_cast<const XrCompositionLayerBaseHeader*>(&layer);
    XrFrameEndInfo end{XR_TYPE_FRAME_END_INFO};
    end.displayTime = time;
    end.environmentBlendMode = XR_ENVIRONMENT_BLEND_MODE_OPAQUE;
    end.layerCount = render ? 1 : 0;
    end.layers = render ? &base : nullptr;
    check(xrEndFrame(session, &end), "xrEndFrame");
}

void OpenXrSession::endFrame() { impl_->submit(true); }

void OpenXrSession::applyHaptic(bool isRightHand, float amplitude, float durationSec, float frequencyHz) {
    if (!impl_ || !impl_->focused) return;
    XrHapticActionInfo action{XR_TYPE_HAPTIC_ACTION_INFO};
    action.action = impl_->vibration;
    action.subactionPath = impl_->user[isRightHand ? 1 : 0];
    if (!(amplitude > 0 && durationSec > 0)) {
        check(xrStopHapticFeedback(impl_->session, &action), "xrStopHapticFeedback");
        return;
    }
    XrHapticVibration pulse{XR_TYPE_HAPTIC_VIBRATION};
    pulse.amplitude = std::min(1.f, amplitude);
    pulse.duration = std::max<XrDuration>(1, XrDuration(std::min(durationSec, 60.f) * 1e9));
    pulse.frequency = std::isfinite(frequencyHz) && frequencyHz > 0 ? frequencyHz : XR_FREQUENCY_UNSPECIFIED;
    check(xrApplyHapticFeedback(impl_->session, &action,
        reinterpret_cast<const XrHapticBaseHeader*>(&pulse)), "xrApplyHapticFeedback");
}
} // namespace ttf::vr::rt
