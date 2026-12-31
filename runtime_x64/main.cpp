#ifdef TTF_WAVE4_PRODUCER
// Built only by verify_wave4.ps1 in the x86 bridge build directory. A hidden
// GL window exercises the real DLL's SwapBuffers capture without a game install.
#include "ttf_vr_ipc.h"
#include <windows.h>
#include <GL/gl.h>
#include <cstdio>

extern "C" __declspec(dllimport) int WINAPI TtfVrBridgeStart(HWND);
extern "C" __declspec(dllimport) void WINAPI TtfVrBridgeStop();
extern "C" __declspec(dllimport) void WINAPI TtfVrBridgePushTelemetry(
    int32_t, uint32_t, float, float, float, float, uint32_t);

int wmain(int argc, wchar_t** argv) {
    using namespace ttf::vr;
    static_assert(sizeof(void*) == 4);
    if (argc != 2) return 1;
    HANDLE ready = OpenEventW(EVENT_MODIFY_STATE, FALSE, argv[1]);
    if (!ready) return 2;
    if (HANDLE existing = OpenFileMappingW(FILE_MAP_READ, FALSE, kShmName)) {
        CloseHandle(existing);
        std::fputs("Close the running VR bridge before verification.\n", stderr);
        return 3;
    }
    WNDCLASSW wc{};
    wc.style = CS_OWNDC;
    wc.lpfnWndProc = DefWindowProcW;
    wc.hInstance = GetModuleHandleW(nullptr);
    wc.lpszClassName = L"OrionCapture";
    if (!RegisterClassW(&wc)) return 4;
    HWND window = CreateWindowW(wc.lpszClassName, L"", WS_POPUP, 0, 0, 1280, 720,
                                nullptr, nullptr, wc.hInstance, nullptr);
    if (!window) return 5;
    HDC dc = GetDC(window);
    PIXELFORMATDESCRIPTOR fmt{};
    fmt.nSize = sizeof(fmt);
    fmt.nVersion = 1;
    fmt.dwFlags = PFD_DRAW_TO_WINDOW | PFD_SUPPORT_OPENGL | PFD_DOUBLEBUFFER;
    fmt.cColorBits = 32;
    if (!SetPixelFormat(dc, ChoosePixelFormat(dc, &fmt), &fmt)) return 6;
    HGLRC rc = wglCreateContext(dc);
    if (!rc || !wglMakeCurrent(dc, rc) || !TtfVrBridgeStart(window)) return 7;
    TtfVrBridgePushTelemetry(0, uint32_t(GameMode::Flight), 0, 0, 0, 0, 0);
    HANDLE file = OpenFileMappingW(FILE_MAP_ALL_ACCESS, FALSE, kShmName);
    auto block = static_cast<SharedMemoryBlock*>(MapViewOfFile(file, FILE_MAP_ALL_ACCESS, 0, 0, sizeof(SharedMemoryBlock)));
    if (!block) return 8;
    bool active = false, done = false;
    const auto deadline = GetTickCount64() + 30000;
    while (GetTickCount64() < deadline) {
        glDisable(GL_SCISSOR_TEST);
        glClearColor(0, 0, 1, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        glEnable(GL_SCISSOR_TEST);
        glScissor(0, 360, 1280, 360);
        glClearColor(1, 0, 0, 1);
        glClear(GL_COLOR_BUFFER_BIT);
        if (!SwapBuffers(dc)) break;
        GameToVrState game{};
        if (!readGameToVr(*block, game) || !game.dxgiSharedHandle) break;
        if (game.frameCounter == 1) SetEvent(ready);
        VrToGameInput input{};
        if (readVrToGame(*block, input) && input.runtimePid) {
            if (input.vrActive && (input.requestedFlags & RequestedFlags::Suppress2dCanopy)) active = true;
            if (!input.vrActive && input.seq >= 121 && active) {
                done = true;
                break;
            }
        }
        Sleep(5);
    }
    TtfVrBridgeStop();
    UnmapViewOfFile(block);
    CloseHandle(file);
    CloseHandle(ready);
    wglMakeCurrent(nullptr, nullptr);
    wglDeleteContext(rc);
    ReleaseDC(window, dc);
    DestroyWindow(window);
    return done ? 0 : 9;
}

#else
#include "audio_haptics.h"
#include "comfort.h"
#include "d3d11_renderer.h"
#include "mock_hmd.h"
#include "openxr_session.h"
#include "viewport_screen.h"
#include "vr_controls.h"
#include <d3d11_1.h>
#include <iomanip>
#include <numeric>
#include <chrono>
#include <filesystem>
#include <iostream>
#include <stdexcept>
#include <string_view>

namespace {
using namespace ttf::vr;
using namespace ttf::vr::rt;
using Microsoft::WRL::ComPtr;
namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;

struct Options {
    bool mock = false, fallback = false, pattern = false;
    bool simulateLaser = false, benchmark = false, muteAudio = false;
    ControlMode controlMode = ControlMode::Hybrid;
    fs::path screenshot, cockpit, config = L"config";
    UINT width = 1280, height = 720;
    int ship = 0, frames = 0;
    float yaw = 0, pitch = 0, roll = 0, fov = 72;
    GameMode mode = GameMode::Flight;
    std::string preset;
};

Options parse(int argc, wchar_t** argv) {
    Options o;
    for (int i = 1; i < argc; ++i) {
        const std::wstring_view arg(argv[i]);
        auto value = [&]() -> std::wstring {
            if (++i >= argc || !*argv[i] || std::wstring_view(argv[i]).starts_with(L"--"))
                throw std::invalid_argument("Missing option value");
            return argv[i];
        };
        auto integer = [&](int low, int high) {
            auto str = value();
            size_t end{};
            int n = std::stoi(str, &end);
            if (end != str.size() || n < low || n > high) throw std::invalid_argument("Invalid integer option");
            return n;
        };
        auto angle = [&] {
            auto str = value();
            size_t end{};
            float n = std::stof(str, &end);
            if (!std::isfinite(n) || end != str.size()) throw std::invalid_argument("Invalid angle");
            return n;
        };
        if (arg == L"--mock-hmd") o.mock = true;
        else if (arg == L"--mute-audio") o.muteAudio = true;
        else if (arg == L"--allow-fallback") o.fallback = true;
        else if (arg == L"--test-pattern") o.pattern = true;
        else if (arg == L"--screenshot") o.screenshot = value();
        else if (arg == L"--config-dir") o.config = value();
        else if (arg == L"--cockpit") o.cockpit = value();
        else if (arg == L"--width") o.width = integer(1, 16384);
        else if (arg == L"--height") o.height = integer(1, 16384);
        else if (arg == L"--frames" || arg == L"--benchmark-frames") {
            if (o.frames) throw std::invalid_argument("Specify only one frame count");
            o.benchmark = arg == L"--benchmark-frames";
            o.frames = integer(1, INT_MAX);
        }
        else if (arg == L"--simulate-laser") o.simulateLaser = true;
        else if (arg == L"--control-mode") {
            auto mode = value();
            if (mode == L"hotas") o.controlMode = ControlMode::HotasOnly;
            else if (mode == L"vr-hands") o.controlMode = ControlMode::VrHands;
            else if (mode == L"hybrid") o.controlMode = ControlMode::Hybrid;
            else throw std::invalid_argument("Expected hybrid, vr-hands or hotas");
        }
        else if (arg == L"--ship") o.ship = integer(0, 10);
        else if (arg == L"--yaw") o.yaw = angle();
        else if (arg == L"--pitch") o.pitch = angle();
        else if (arg == L"--roll") o.roll = angle();
        else if (arg == L"--fov") {
            o.fov = angle();
            if (o.fov < 1 || o.fov >= 180) throw std::invalid_argument("Expected 1 <= FOV < 180");
        } else if (arg == L"--preset") o.preset = fs::path(value()).string();
        else if (arg == L"--mode") {
            auto mode = value();
            if (mode == L"starbase") o.mode = GameMode::Starbase;
            else if (mode == L"menu") o.mode = GameMode::Menu;
            else if (mode != L"flight") throw std::invalid_argument("Expected flight, starbase or menu");
            else o.mode = GameMode::Flight;
        } else throw std::invalid_argument("Unknown argument " + fs::path(arg).string());
    }
    if (!o.screenshot.empty()) {
        o.mock = true;
        if (!o.frames) o.frames = 2;
    }
    if (o.simulateLaser && !o.mock) throw std::invalid_argument("--simulate-laser requires --mock-hmd");
    return o;
}

fs::path shipCockpit(int ship) {
    static constexpr const char* ships[]{"orion","mako","phoenix","mace","warhammer","poseidon",
                                         "pegasus","archangel","cutlass","battleaxe","claymore"};
    static_assert(std::size(ships) == size_t(ShipId::Count));
    return fs::path("cockpits/dist") / (std::string(ships[ship]) + "_vr.glb");
}

fs::path findCockpit(const Options& o) {
    if (!o.cockpit.empty()) return o.cockpit;
    for (auto ship : {o.ship, 0}) {
        auto path = shipCockpit(ship);
        if (fs::is_regular_file(path)) return path;
    }
    fs::path demo = ".local/kit_smoke/kit_demo.glb";
    return fs::is_regular_file(demo) ? demo : fs::path{};
}

class Bridge {
public:
    ~Bridge() { detach(); }

    bool poll() {
        const auto now = Clock::now();
        if (!block_) {
            if (now < nextAttempt_) return false;
            nextAttempt_ = now + std::chrono::milliseconds(500);
            HANDLE mapping = OpenFileMappingW(FILE_MAP_ALL_ACCESS, FALSE, kShmName);
            if (!mapping) return false;
            auto block = static_cast<SharedMemoryBlock*>(MapViewOfFile(mapping, FILE_MAP_ALL_ACCESS, 0, 0,
                                                                       sizeof(SharedMemoryBlock)));
            CloseHandle(mapping);
            if (!block) return false;
            if (block->magic != kIpcMagic || block->version != kIpcVersion || block->structSize != sizeof(*block)) {
                UnmapViewOfFile(block);
                return false;
            }
            block_ = block;
            lastChange_ = now;
        }
        GameToVrState snapshot{};
        if (readGameToVr(*block_, snapshot)) {
            if (snapshot.frameCounter != state.frameCounter || snapshot.qpcTimestamp != state.qpcTimestamp)
                lastChange_ = now;
            state = snapshot;
        }
        // Release our view so a stopped producer's named mapping can disappear.
        if (now - lastChange_ > std::chrono::seconds(2)) {
            detach();
            return false;
        }
        return state.bridgePid != 0;
    }

    void publish(const VrToGameInput& input) {
        writeVrToGame(*block_, input);
        seq_ = input.seq;
    }

    ID3D11ShaderResourceView* image(ID3D11Device* device) {
        // CPU staging also uploads to a shareable DXGI texture on the producer.
        const auto method = CaptureMethod(state.captureMethod);
        const auto handle = method == CaptureMethod::DxgiSharedHandle || method == CaptureMethod::CpuStaging
            ? state.dxgiSharedHandle : 0;
        if (handle != handle_ || state.bridgePid != pid_) {
            srv_.Reset();
            texture.Reset();
            handle_ = handle;
            pid_ = state.bridgePid;
        }
        if (!handle || srv_) return srv_.Get();
        HANDLE shared = reinterpret_cast<HANDLE>(handle);
        ComPtr<ID3D11Texture2D> candidate;
        if (FAILED(device->OpenSharedResource(shared, IID_PPV_ARGS(&candidate)))) {
            ComPtr<ID3D11Device1> device1;
            if (FAILED(device->QueryInterface(IID_PPV_ARGS(&device1))) ||
                FAILED(device1->OpenSharedResource1(shared, IID_PPV_ARGS(&candidate)))) return nullptr;
        }
        D3D11_TEXTURE2D_DESC desc{};
        candidate->GetDesc(&desc);
        if (desc.ArraySize != 1 || desc.SampleDesc.Count != 1) return nullptr;
        D3D11_SHADER_RESOURCE_VIEW_DESC view{};
        view.Format = desc.Format;
        if (view.Format == DXGI_FORMAT_R8G8B8A8_TYPELESS) view.Format = DXGI_FORMAT_R8G8B8A8_UNORM;
        if (view.Format == DXGI_FORMAT_B8G8R8A8_TYPELESS) view.Format = DXGI_FORMAT_B8G8R8A8_UNORM;
        view.ViewDimension = D3D11_SRV_DIMENSION_TEXTURE2D;
        view.Texture2D.MipLevels = 1;
        if (FAILED(device->CreateShaderResourceView(candidate.Get(), &view, &srv_))) return nullptr;
        texture = std::move(candidate);
        return srv_.Get();
    }

    GameToVrState state{};
    ComPtr<ID3D11Texture2D> texture;

private:
    void detach() {
        if (!block_) return;
        LARGE_INTEGER timestamp{};
        QueryPerformanceCounter(&timestamp);
        VrToGameInput input{};
        input.seq = ++seq_;
        input.vrActive = 0;
        input.runtimePid = GetCurrentProcessId();
        input.qpcTimestamp = timestamp.QuadPart;
        writeVrToGame(*block_, input);

        UnmapViewOfFile(block_);
        block_ = nullptr;
        state = {};
        srv_.Reset();
        texture.Reset();
    }

    SharedMemoryBlock* block_{};
    Clock::time_point nextAttempt_{}, lastChange_{};
    uint32_t seq_{}, pid_{};
    uint64_t handle_{};
    ComPtr<ID3D11ShaderResourceView> srv_;
};

UvRect region(UvRect r) {
    if (r.u0 >= 0 && r.v0 >= 0 && r.u0 < r.u1 && r.v0 < r.v1 && r.u1 <= 1 && r.v1 <= 1) return r;
    return {0, 0, 1, 1};
}

CockpitAnimState animation(const GameToVrState& state, const ComfortPreset& preset) {
    CockpitAnimState anim;
    anim.throttleNorm = state.throttleNorm;
    anim.boostIntensity = state.boostIntensity;
    anim.shakeX = state.shakeX * preset.cockpitShakeScale;
    anim.shakeY = state.shakeY * preset.cockpitShakeScale;
    anim.rollRate = state.rollRate;
    anim.ledWarningHull = (state.flags & TelemetryFlags::HullWarning) != 0;
    anim.ledWarningShield = (state.flags & TelemetryFlags::ShieldWarning) != 0;
    anim.ledAfterburner = (state.flags & TelemetryFlags::Afterburner) != 0;
    anim.ledTargetLock = (state.flags & TelemetryFlags::TargetLocked) != 0;
    return anim;
}

// ComfortEngine stores the tracking-to-seat translation and yaw. Apply the
// same rigid transform to both eyes and controllers, leaving XR layer poses raw.
void applySeat(const ComfortEngine& comfort, EyeView eyes[2], HandPose hands[2]) {
    const Mat4 seat = comfort.applySeatedRecenter({}, {});
    const Quat yaw = quatFromAxisAngle({0, 1, 0}, std::atan2(seat.m[8], seat.m[10]));
    const Mat4 inverse = Mat4::inverseRigid(seat.transformPoint({}), yaw);
    for (int i = 0; i < 2; ++i) {
        eyes[i].view = Mat4::multiply(eyes[i].view, inverse);
        eyes[i].eyePos = seat.transformPoint(eyes[i].eyePos);
        if (hands[i].tracked) {
            hands[i].position = seat.transformPoint(hands[i].position);
            hands[i].orientation = multiply(yaw, hands[i].orientation);
        }
    }
}

double elapsedMs(Clock::time_point start) {
    return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}

struct Benchmark {
    ComPtr<ID3D11Query> complete;
    std::vector<double> render, ipc, frame;
    size_t liveFrames = 0;

    void init(ID3D11Device* device) {
        D3D11_QUERY_DESC desc{D3D11_QUERY_EVENT, 0};
        if (FAILED(device->CreateQuery(&desc, &complete))) throw std::runtime_error("D3D11 event creation failed");
    }

    void finishRender(ID3D11DeviceContext* context, Clock::time_point start) {
        // Include GPU execution, not just CPU command submission. Only
        // benchmark runs serialize frames and exclude presentation pacing.
        context->End(complete.Get());
        context->Flush();
        HRESULT status;
        while ((status = context->GetData(complete.Get(), nullptr, 0, D3D11_ASYNC_GETDATA_DONOTFLUSH)) == S_FALSE) {
            if (elapsedMs(start) > 10000) throw std::runtime_error("D3D11 event timeout");
            SwitchToThread();
        }
        if (FAILED(status)) throw std::runtime_error("D3D11 event failed");
        render.push_back(elapsedMs(start));
    }

    void report() {
        std::cout << std::fixed << std::setprecision(6)
                  << "frame,d3d11_ms,ipc_ms,frame_ms\n";
        for (size_t i = 0; i < frame.size(); ++i)
            std::cout << i+1 << ',' << render[i] << ',' << ipc[i] << ',' << frame[i] << '\n';
        std::cout << "Benchmark frames=" << frame.size() << " live_texture_frames=" << liveFrames << '\n';
        auto stats = [](const char* label, std::vector<double>& v) {
            std::sort(v.begin(), v.end());
            std::cout << label << " ms min=" << v.front()
                      << " avg=" << std::accumulate(v.begin(), v.end(), 0.0) / double(v.size())
                      << " p95=" << v[(95*v.size()-1)/100] << " max=" << v.back() << '\n';
        };
        stats("D3D11", render);
        stats("IPC poll + publish", ipc);
        stats("Frame", frame);
    }
};

int run(Options o) {
    OpenXrSession xr;
    MockHmd mock;
    std::string error;
    if (!o.mock && !xr.init(error)) {
        if (!o.fallback) throw std::runtime_error(error + ". Use --mock-hmd for desktop preview.");
        std::cerr << error << ". Falling back to desktop Mock-HMD.\n";
        o.mock = true;
    }
    const bool offscreen = !o.screenshot.empty() || o.benchmark;
    AudioHapticsEngine feedback;
    feedback.init(offscreen || o.muteAudio);
    if (o.mock) {
        if (!mock.init(o.width, o.height, offscreen, error)) throw std::runtime_error(error);
        mock.yawDeg = o.yaw;
        mock.pitchDeg = o.pitch;
        mock.rollDeg = o.roll;
        mock.fovYDeg = o.fov;
    }
    auto device = o.mock ? mock.device() : xr.device();
    auto context = o.mock ? mock.context() : xr.context();
    ComfortEngine comfort;
    if (!comfort.loadPresets((o.config / "comfort_presets.json").wstring(), error))
        std::cerr << error << ". Using built-in comfort presets.\n";
    if (!o.preset.empty() && !comfort.setPresetByName(o.preset)) throw std::invalid_argument("Unknown comfort preset");
    VrControls controls;
    if (!controls.init((o.config / "action_map.json").wstring(), error)) throw std::runtime_error(error);
    controls.setControlMode(o.controlMode);
    ViewportScreen screen;
    D3d11Renderer renderer;
    GltfCockpit cockpit;
    if (!screen.init(device, context, error) || !renderer.init(device, context, error)) throw std::runtime_error(error);
    auto path = findCockpit(o);
    if (!path.empty()) {
        if (!cockpit.load(device, path.wstring(), error)) throw std::runtime_error(error);
        std::wcout << L"Loaded " << path << L" (" << cockpit.totalTriangles() << L" triangles)\n";
    } else {
        std::cerr << "No cockpit GLB found. Displaying the viewscreen alone.\n";
    }

    GltfCockpit starbaseHangar, pilotGloveLeft, pilotGloveRight;
    auto loadOptional = [&](GltfCockpit& model, const char* filename) {
        const auto asset = fs::path("cockpits/dist") / filename;
        std::string reason;
        if (!model.load(device, asset.wstring(), reason))
            std::cerr << "Using procedural fallback for " << filename << ". " << reason << '\n';
    };
    loadOptional(starbaseHangar, "starbase_hangar_vr.glb");
    loadOptional(pilotGloveLeft, "pilot_glove_left_vr.glb");
    loadOptional(pilotGloveRight, "pilot_glove_right_vr.glb");

    Benchmark benchmark;
    if (o.benchmark) benchmark.init(device);
    Bridge bridge;
    int lastShip = -1;
    GameMode lastGameMode = GameMode::Unknown;
    bool manualMode = false;
    bool keyDown[4]{};
    if (o.mock && !offscreen)
        std::cout << "R reset | C comfort | M flight/starbase | K calibration | 1 hybrid | 2 VR hands | 3 HOTAS\n";
    auto previous = Clock::now();
    uint64_t frames = 0;
    while (!o.frames || frames < uint64_t(o.frames)) {
        EyeView eyes[2]{};
        HandPose hands[2]{};
        if (!o.mock) {
            auto frame = xr.beginFrame(eyes, hands);
            if (frame == OpenXrSession::Frame::Exit) break;
            if (frame == OpenXrSession::Frame::Idle) continue;
        }
        auto now = Clock::now();
        float dt = std::min(.1f, std::chrono::duration<float>(now - previous).count());
        previous = now;
        if (o.mock) {
            if (!mock.pumpEvents(dt)) break;
            if (mock.cyclePreset) std::cout << "Comfort preset " << comfort.cyclePreset() << '\n';
            if (!offscreen) {
                const HWND active = GetActiveWindow();
                for (int k = 0; k < 4; ++k) {
                    const bool down = active && active == GetForegroundWindow() &&
                                      GetKeyState(k == 3 ? 'K' : '1' + k) < 0;
                    if (down && !keyDown[k]) {
                        if (k == 3) controls.toggleCalibrationMenu();
                        else {
                            controls.setControlMode(ControlMode(k));
                            std::cout << "Control mode " << (k == 0 ? "hybrid" : k == 1 ? "vr-hands" : "hotas") << '\n';
                        }
                    }
                    keyDown[k] = down;
                }
            }
            eyes[0] = mock.eyeView();
        }

        const auto frameStart = Clock::now();
        const bool attached = !o.pattern && bridge.poll();
        double ipcMs = o.pattern ? 0 : elapsedMs(frameStart);
        const auto& game = bridge.state;
        const int ship = attached ? game.activeShipId : -1;
        if (o.cockpit.empty() && ship != lastShip && ship >= 0 && ship < int(ShipId::Count)) {
            auto candidate = shipCockpit(ship);
            std::error_code ec;
            if (candidate != path && fs::is_regular_file(candidate, ec)) {
                GltfCockpit next;
                if (next.load(device, candidate.wstring(), error)) {
                    cockpit = std::move(next);
                    path = candidate;
                    controls.reset();
                    std::wcout << L"Switched cockpit to " << path << L'\n';
                } else std::cerr << "Keeping current cockpit. " << error << '\n';
            }
        }
        lastShip = ship;
        const auto gameMode = attached ? GameMode(game.gameMode) : GameMode::Unknown;
        if (gameMode != lastGameMode) manualMode = false;
        lastGameMode = gameMode;
        auto mode = manualMode || gameMode == GameMode::Unknown ? o.mode : gameMode;
        if (o.mock && mock.toggleMode) {
            const bool theater = comfort.update(0, mode, game).isStarbaseTheater;
            mode = o.mode = theater ? GameMode::Flight : GameMode::Starbase;
            manualMode = true;
        }
        auto live = attached ? bridge.image(device) : nullptr;
        if (live && benchmark.liveFrames == 0)
            std::cout << "Bridge PID " << game.bridgePid << " DXGI " << game.texWidth << 'x' << game.texHeight
                      << " capture=" << game.captureMethod << '\n';
        if (live) ++benchmark.liveFrames;
        auto state = comfort.update(frames ? dt : 2.f, mode, game);
        state.isStarbaseTheater = state.theaterBlend > .5f;
        D3d11Renderer::RenderParams params;
        auto* flightFeedSrv = live ? live : screen.testPatternSrv();
        params.gameTextureSrv = live ? live : screen.mfdTestPatternSrv();
        params.skipViewscreenMesh = true;
        params.anim = attached ? animation(game, comfort.activePreset()) : CockpitAnimState{};

        // Save the raw tracking-space head center and backward axis for recentering.
        const auto& other = eyes[o.mock ? 0 : 1];
        const Vec3 center = (eyes[0].eyePos + other.eyePos) * .5f;
        const float backX = eyes[0].view.m[2] + other.view.m[2];
        const float backZ = eyes[0].view.m[10] + other.view.m[10];
        if (!o.mock) applySeat(comfort, eyes, hands);
        if (o.simulateLaser && state.isStarbaseTheater) {
            hands[1].tracked = true;
            hands[1].position = {.29f, -.19f, -.40f};
            hands[1].orientation = quatFromYawPitchRoll(.26f, .17f, 0);
        }

        LARGE_INTEGER stamp{};
        QueryPerformanceCounter(&stamp);
        const auto previousRow = controls.calibrationMenu().selectedIndex;
        const auto result = controls.update(dt, uint32_t(frames + 1), stamp.QuadPart, GetCurrentProcessId(),
                                            hands, cockpit, game, live != nullptr, state, params.anim);
        if (attached) {
            const auto writeStart = Clock::now();
            bridge.publish(result.input);
            ipcMs += elapsedMs(writeStart);
        }
        const auto& events = result.localEvents;
        if (events.recenterRequested)
            comfort.requestRecenter(center, quatFromAxisAngle({0,1,0}, std::atan2(backX, backZ)));
        if (events.cycleComfortRequested) std::cout << "Comfort preset " << comfort.cyclePreset() << '\n';
        if (events.screenDistanceDeltaMeters) comfort.adjustScreenDistance(events.screenDistanceDeltaMeters);
        if (events.screenArcDeltaDegrees) comfort.adjustScreenArc(events.screenArcDeltaDegrees);
        if (events.toggleCalibrationMenu && !controls.calibrationMenu().open)
            std::cout << "Calibration closed\n";
        if (controls.calibrationMenu().open && (events.toggleCalibrationMenu ||
            controls.calibrationMenu().selectedIndex != previousRow || events.cycleComfortRequested ||
            events.screenDistanceDeltaMeters || events.screenArcDeltaDegrees || events.controlModeChanged)) {
            for (const auto& line : controls.calibrationMenu().describeOverlayLines(comfort.activePreset()))
                std::cout << line << '\n';
        }
        const auto& cues = feedback.update(std::span(result.haptics).first(result.hapticCount),
                                           attached ? game : GameToVrState{}, now);
        feedback.play(cues.sounds);
        if (!o.mock) {
            for (const auto& event : cues.pulses) {
                xr.applyHaptic(event.isRightHand, event.amplitude, event.durationSec, event.frequencyHz);
            }
        }
        if (o.simulateLaser && !frames && state.laserActive && result.input.mouseActive)
            std::cout << "Starbase laser active at UV " << result.input.mouseNormX << ", " << result.input.mouseNormY << '\n';

        const auto renderStart = Clock::now();
        params.mfdUvs = result.mfdUvs;
        params.liveMfdsEnabled = result.liveMfdsEnabled;
        if (live) {
            params.viewportUv = region(game.viewport);
            state.ambientBounceColor = screen.estimateAmbientBounce(context, bridge.texture.Get());
        }
        params.ambientBounceColor = state.ambientBounceColor;
        params.ambientBounceIntensity = state.ambientBounceIntensity;
        if (cockpit.isLoaded() && !state.isStarbaseTheater) cockpit.applyAnimation(params.anim);

        for (int i = 0; i < (o.mock ? 1 : 2); ++i) {
            ID3D11RenderTargetView* rtv = mock.rtv();
            ID3D11DepthStencilView* dsv = mock.dsv();
            if (!o.mock) xr.acquireEyeTarget(i, &rtv, &dsv);
            const auto& eye = eyes[i];
            constexpr float clear[]{.002f, .003f, .009f, 1.f};
            if (!renderer.beginScenePass(eye.width, eye.height, clear)) {
                if (!o.mock) xr.releaseEyeTarget(i);
                throw std::runtime_error("Unable to allocate HDR eye targets");
            }
            if (state.isStarbaseTheater) {
                if (starbaseHangar.isLoaded())
                    renderer.renderModel(starbaseHangar, eye, Mat4::identity());
                else
                    screen.renderStarbaseEnvironment(eye, state);
            } else {
                screen.renderSpaceDome(eye, state);
            }
            screen.renderViewscreen(eye, flightFeedSrv, params.viewportUv, state);
            if (!state.isStarbaseTheater) {
                // Comfort presets can put the panorama closer than the physical dash.
                context->ClearDepthStencilView(renderer.sceneDsv(), D3D11_CLEAR_DEPTH, 1.f, 0);
                if (cockpit.isLoaded()) {
                    params.eye = eye;
                    renderer.renderCockpit(cockpit, params);
                }
            }
            for (int h = 0; h < 2; ++h) {
                const auto& hand = result.renderedHands[h];
                if (!hand.tracked) continue;
                const auto& glove = h ? pilotGloveRight : pilotGloveLeft;
                if (glove.isLoaded())
                    renderer.renderModel(glove, eye, Mat4::trs(hand.position, hand.orientation, {1,1,1}),
                                         params.ambientBounceColor, params.ambientBounceIntensity);
                else
                    renderer.renderHandProxy(eye, hand, h == 1);
            }
            screen.renderComfortVignette(eye, state.vignetteStrength);
            D3D11_RENDER_TARGET_VIEW_DESC target{};
            rtv->GetDesc(&target);
            renderer.endScenePassAndResolve(rtv, eye.width, eye.height,
                                            target.Format == DXGI_FORMAT_R8G8B8A8_UNORM_SRGB);
            if (!o.mock) xr.releaseEyeTarget(i);
        }
        if (o.benchmark) {
            benchmark.finishRender(context, renderStart);
            benchmark.frame.push_back(elapsedMs(frameStart));
            benchmark.ipc.push_back(ipcMs);
        }
        if (!o.mock) xr.endFrame();
        else if (!mock.present()) throw std::runtime_error("Desktop preview presentation failed");
        ++frames;
    }
    context->ClearState();
    if (o.benchmark) {
        if (frames != uint64_t(o.frames)) throw std::runtime_error("Benchmark interrupted");
        benchmark.report();
    }
    if (!o.screenshot.empty()) {
        if (o.screenshot.has_parent_path()) fs::create_directories(o.screenshot.parent_path());
        if (!mock.saveScreenshotPng(o.screenshot.wstring(), error)) throw std::runtime_error(error);
        std::wcout << L"Saved " << o.screenshot << L" after " << frames << L" frames\n";
    }
    cockpit.release();
    renderer.shutdown();
    screen.shutdown();
    return 0;
}
} // namespace

int wmain(int argc, wchar_t** argv) try {
    if (FAILED(CoInitializeEx(nullptr, COINIT_MULTITHREADED))) throw std::runtime_error("COM initialization failed");
    struct ComCleanup { ~ComCleanup() { CoUninitialize(); } } cleanup;
    return run(parse(argc, argv));
} catch (const std::exception& ex) {
    std::cerr << "TachyonVR: " << ex.what() << '\n';
    return 1;
}
#endif
