# Developer Guide — `tachyon-remastered-vr`

Technical reference for building, testing, extending, and baking 3D VR cockpits for `tachyon-remastered-vr`.

> Looking for the player-facing setup guide? See **[README.md](README.md)**.
> Looking for copy-paste AI/LLM setup instructions? See **[LLM_SETUP_GUIDE.md](LLM_SETUP_GUIDE.md)**.
> Collaborating on development, shaders, or cockpits? Join our **[Development Discord Server](https://discord.gg/ZZjtRbU9t)**.

---

## 1. System Architecture (32-bit Sim + 64-bit OpenXR Sidecar)

The default launcher starts 32-bit `Tachyon.exe` and a Windows Graphics Capture worker. The worker publishes a shared DXGI texture to the 64-bit companion. This mode provides video with normal game controls.

The diagram shows the separate **in-process bridge mode** for a cooperative host that starts the DLL. In this mode the game publishes directly to the companion.

```text
┌──────────────────────────────────────────────────────────┐
│  Process 1: Tachyon.exe (32-bit x86 + tachyon-remastered)│
│  • Owns: missions, AI, physics, saves, audio, OpenGL     │
│  • Additive x86 DLL: bridge_x86/ttf_vr_bridge.dll        │
│    1. Zero-copy GPU capture (WGL_NV_DX_interop2 DXGI     │
│       shared handle; CpuStaging fallback if unsupported) │
│    2. Ship (0..10) & GameMode probe -> TTF_VR_SHM_V1     │
│    3. In-process DirectInput8/legacy + Win32 mouse       │
│       injector (zero kernel driver / no vJoy required!)  │
└─────────────────────────▲────────────────────────────────┘
                          │ Shared Memory (448-byte lock-free seqlock)
                          │ + DXGI Shared Texture Handle
┌─────────────────────────▼────────────────────────────────┐
│  Process 2: TachyonVR.exe (64-bit x64 Native OpenXR App) │
│  • C++20 + CMake + MSVC x64 + D3D11 + OpenXR 1.1 + cgltf │
│  • Decoupled 72/90/120 Hz stereo head tracking           │
│  • D3D11 4x MSAA HDR (R16G16B16A16_FLOAT) renderer:      │
│    - Cook-Torrance GGX PBR + packed ORM (AO/Rough/Metal) │
│    - Procedural prefiltered specular IBL + BRDF LUT      │
│    - Two-pass alpha-blended grazing-Fresnel canopy glass │
│    - Stationary 360° comfort-safe deep-space dome        │
│    - Selective emissive bloom + ACES Filmic tone mapping │
│    - Dynamic viewscreen ambient bounce lighting          │
│    - Procedural PCM cockpit foley + OpenXR haptics       │
│  • Desktop / Headless Mock-HMD (--mock-hmd --screenshot) │
└──────────────────────────────────────────────────────────┘
```

Deep-dive docs:
- [docs/architecture.md](docs/architecture.md)
- [docs/comfort-design.md](docs/comfort-design.md)
- [docs/remastered-bridge-spec.md](docs/remastered-bridge-spec.md)
- [docs/fleet-audit.md](docs/fleet-audit.md)

---

## 2. Repository Layout

```text
tachyon-remastered-vr/
├── CMakeLists.txt              # Dual-arch root (auto-selects x64 runtime vs x86 bridge)
├── CMakePresets.json           # x64-debug, x64-release, x86-debug, x86-release (Ninja)
├── Play-Tachyon-VR.cmd         # End-user launcher (OpenXR, Mock-HMD, Starbase, Installer)
├── include/
│   └── ttf_vr_ipc.h            # Shared 32/64-bit POD IPC contract (static_assert ABI!)
├── config/
│   ├── action_map.json         # 25 retail TACHMAN.PDF key/DIK/joystick bindings
│   └── comfort_presets.json    # ultra_comfort, balanced_pod, immersion
├── bridge_x86/                 # 32-bit x86 game bridge DLL (ttf_vr_bridge.dll)
│   ├── vr_launcher.cpp         # Game discovery, process launch and Windows Graphics Capture
│   ├── dllmain.cpp             # SwapBuffers IAT hook, IPC loop, exported telemetry API
│   ├── frame_capture.cpp/.h    # WGL_NV_DX_interop2 zero-copy DXGI export + fallback
│   ├── state_probe.cpp/.h      # 11-ship pillars.h material/PAK detector & MFD UV crops
│   └── dinput_inject.cpp/.h    # In-process DirectInput + Win32 menu mouse injector
├── runtime_x64/                # 64-bit x64 OpenXR + D3D11 VR runtime (TachyonVR.exe)
│   ├── main.cpp                # CLI, OpenXR/Mock-HMD loop, IPC, live ship hot-switching
│   ├── vr_types.h              # Shared right-handed glTF math & frame types
│   ├── vr_control_types.h      # Shared control/haptic enums & outputs
│   ├── openxr_session.cpp/.h   # OpenXR 1.0/1.1 D3D11 stereo loop, controllers, haptics
│   ├── mock_hmd.cpp/.h         # Windowed & offscreen headless Mock-HMD + WIC PNG capture
│   ├── gltf_cockpit.cpp/.h     # cgltf + WIC loader, ORM/normal/emissive/glazing, node anim
│   ├── d3d11_renderer.cpp/.h   # 4x MSAA HDR GGX PBR, prefiltered IBL, bloom, ACES
│   ├── viewport_screen.cpp/.h  # 360° space dome, soft-feathered screen, Starbase, laser
│   ├── comfort.cpp/.h          # Presets, recenter, Flight<->Starbase transition, vignette
│   ├── vr_stick_throttle.cpp/.h# Virtual HOTAS stick & split throttle w/ AB detent
│   ├── vr_buttons_mfd.cpp/.h   # 12 physical 6mm-travel buttons & live MFD UV routing
│   ├── vr_controls.cpp/.h      # Ray-cylinder Starbase laser, calibration menu & facade
│   └── audio_haptics.cpp/.h    # Procedural PCM cockpit foley & OpenXR telemetry haptics
├── cockpits/
│   ├── schema/
│   │   ├── cockpit_schema.py   # Strict glTF 2.0 + 360° enclosure validator & 6-angle renderer
│   │   ├── cockpit_kit.py      # Shared military aerospace VR hardware & 360° enclosure kit
│   │   ├── remaster_materials.py# Procedural Cycles finishes & GalSpan/Bora/Mercenary emblems
│   │   └── remaster_bake.py    # Read-only source.blend importer & Cycles GPU PBR baker
│   ├── generators/             # 11 ship generators + starbase_hangar_vr.py + pilot_gloves_vr.py
│   └── dist/                   # Exported validated .glb assets (11 ships + hangar + 2 gloves)
├── tests/                      # Cross-arch IPC loopback tests
└── tools/
    ├── build.ps1               # Auto-discovers VS x64/x86, CMake, Ninja; builds & runs CTest
    ├── locate_remastered.py    # Read-only sibling tachyon-remastered discovery
    ├── test_ipc_cross_arch.ps1 # Live 32-bit <-> 64-bit shared memory verification
    ├── verify_wave4.ps1        # Full dual-arch + live x86->DXGI->x64 latency benchmark
    ├── verify_all_cockpits.py  # 5-gate 11-ship audit, contact sheets, live IPC switch, privacy
    └── installer.py            # Non-destructive Steam vr_companion/ installer + self-test
```

---

## 3. Prerequisites & Quick Build on Windows

### Toolchain Requirements
- **Visual Studio Build Tools 2022/2026** (or full Visual Studio) with **Desktop development with C++**, **MSVC x64 & x86 tools**, **Windows 10/11 SDK**, **CMake 3.25+**, and **Ninja** (bundled inside VS Build Tools — `tools/build.ps1` finds them automatically via `vswhere.exe`).
- **Python 3.10+** (`pip install Pillow` for contact-sheet generation in `verify_all_cockpits.py`).
- **Blender 3.3.1** *(only needed if regenerating/rebaking `.glb` cockpits — pre-baked `.glb`s are already in `cockpits/dist/`!)*
  - An NVIDIA GPU with CUDA accelerates 2048² Cycles PBR baking (~60–90s per ship); CPU Cycles works as automatic fallback.
- **Read-only sibling `tachyon-remastered` checkout** *(only needed when regenerating cockpits from `source.blend`)* — resolved from:
  1. `TACHYON_REMASTERED_ROOT` environment variable,
  2. Sibling folder `../tachyon-remastered`, or
  3. `.vr-config.json` (`{"tachyon_remastered_root": "..."}`, gitignored).

### Build & Test Commands (PowerShell 5.1+)

```powershell
# 1. Build BOTH x64 (TachyonVR.exe) and x86 (ttf_vr_bridge.dll and ttf_vr_launch_x86.exe) in Release + run all CTests
powershell -ExecutionPolicy Bypass -File tools/build.ps1 -Arch all -Config Release -Test

# Optional: Debug builds or single-arch builds
powershell -ExecutionPolicy Bypass -File tools/build.ps1 -Arch x64 -Config Debug -Test
powershell -ExecutionPolicy Bypass -File tools/build.ps1 -Arch x86 -Config Debug -Test

# 2. Prove real 32-bit <-> 64-bit shared memory ABI (100k pairs, 0 torn reads)
powershell -ExecutionPolicy Bypass -File tools/test_ipc_cross_arch.ps1 -Count 50000

# 3. Full live x86 OpenGL -> WGL_NV_DX_interop2 DXGI -> x64 D3D11 benchmark & QA
powershell -ExecutionPolicy Bypass -File tools/verify_wave4.ps1 -Config Release

# 4. Installer safety self-test (isolated mock directory, never touches Steam)
python tools/installer.py --self-test

# 5. Full 5-gate 11-ship visual, schema, preset, live IPC switch & clean-room audit
python tools/verify_all_cockpits.py --out .local/wave7_audit
```

### Launch and capture

Run `.\Play-Tachyon-VR.cmd` from the checkout or the installed `vr_companion` folder. Use `--game "D:\Games\Tachyon The Fringe\Tachyon.exe"` to select retail Steam or a folder with Remastered installed. Use `--companion-only` to start just `TachyonVR.exe --allow-fallback`.

`ttf_vr_launch_x86.exe` looks one directory up, then checks the Steam registry and standard install roots. It sets the working directory to the executable's parent. Arguments after `--` are forwarded to the child. The default launcher returns after starting a capture worker. Use `--wait-exit` to capture in the foreground and forward the child's exit code. Use `--attach-pid PID` for window capture from a running 32-bit `Tachyon.exe`. Window capture requires Windows 10 1903+ and a visible, capturable window. The IPC producer PID identifies the worker. Ship ID and game mode stay unknown.

`--bridge DLL` selects the path advertised to cooperative child hosts through `TTF_VR_BRIDGE_PATH`. The launcher checks the file and respects the installed disabled state. A cooperative host must load the DLL and call `TtfVrBridgeStart` outside the loader lock before opening its window. The bridge prefers DLL-relative `config\action_map.json`, then the working directory. It checks for Glide immediately and every 100 ms until hooked. Early frames can precede the first successful poll. Call `TtfVrBridgeStop` on the render thread before destroying the GL context or unloading the bridge. Use one producer per session.

`test_bridge_launcher` passes the DLL path as an argument to the existing cooperative hidden OpenGL host. The host loads the DLL and checks swap capture, IPC, pixel orientation, and shutdown. This test does not exercise Windows Graphics Capture or a retail game.

Pinned x64 CMake dependencies (fetched automatically with SHA-256 verification on first configure):
- Khronos **OpenXR-SDK** `release-1.1.43` (static loader)
- **cgltf** `v1.15`
- **nlohmann/json** `v3.11.3`

---

## 4. 3D Cockpit Pipeline (Import → Extend 360° → Cycles Bake → Validate)

Every ship cockpit generator (`cockpits/generators/<ship>_vr.py`) follows the same deterministic 4-stage pipeline:

1. **Read-Only Import (`remaster_bake.import_remaster_cabin`):**
   - Loads authentic metric forward cabin geometry (`eye = (0,0,0)`, forward `-Z`) from `TACHYON_REMASTERED_ROOT/assets/studies/.../cabin/(wide/)source.blend`.
   - Wraps imported meshes under a `+90° X` root Empty so `ShaderNodeTexCoord.Object` stays bit-for-bit identical during Cycles baking while exporting cleanly with glTF `export_yup=True` (`< 1e-6 m` round-trip error).
2. **360° Sealed *Squadrons* Extension (`cockpit_kit.py` + `remaster_materials.py`):**
   - Adds faction-matched armored sidewalls (ribs, fuse bays, clamped conduits, canopy locking latches), sculpted perimeter canopy bows + dark `Seal` gaskets tucking all `VIEWSCREEN_CURVED` edges behind metalwork, continuous overhead arch & ribbed spine, grazing-Fresnel glazing (`alphaMode = BLEND`), armored rear pressure bulkhead & headrest, military HOTAS stick, split throttle rail, 12 reachable backlit stencil `BTN_*` switches, 4 telemetry `LED_*`s, live `MFD_*` screens, and unbaked sharp faction insignia placards (`create_faction_emblem_material`).
3. **Cycles PBR Baking (`remaster_bake.bake_atlas_group`):**
   - Bakes procedural `cabin.py`/`galspan_cabin.py`/`sable_cabin.py`/`bora_cockpit.py` shaders (`Noise`, `AO`, `Bevel` edge rub, `Bump`) into 2048² glTF 2.0 atlases: `BaseColor` (sRGB), packed `ORM` (`R=AO, G=Roughness, B=Metallic` via Blender 3.3 `Separate Color`), Tangent-Space `Normal`, and `Emissive` (sRGB).
4. **Strict Automated Schema & 6-Angle Verification (`cockpit_schema.py`):**
   - Enforces `25,000 <= tris <= 95,000`, max texture `<= 2048`, all 4 quadrants enclosed (`port`, `starboard`, `overhead`, `rear`), `perimeter_framed = True`, `0` gunnery cone obstructions, all 12 buttons within `[0.32 m, 0.68 m]` reach & `>= 22 mm` clearance.

### Rebuilding a Single Ship Cockpit

```powershell
# Verify read-only tachyon-remastered ship paths first
python tools/locate_remastered.py --verify

# Rebuild and bake a single ship (example: Orion or Warhammer)
& "C:\Program Files\Blender Foundation\Blender 3.3\blender.exe" --background --python cockpits/generators/orion_vr.py -- --output cockpits/dist/orion_vr.glb

# Validate schema + render 6 seated-VR Blender angles
python cockpits/schema/cockpit_schema.py cockpits/dist/orion_vr.glb --render-previews .local/orion_check --report .local/orion_check/report.json

# Inspect in real-time D3D11 Mock-HMD
.\build\x64-release\runtime_x64\TachyonVR.exe --mock-hmd --cockpit cockpits/dist/orion_vr.glb --test-pattern --mode flight --yaw 0 --pitch 0 --screenshot .local/orion_check/mock.png
```

---

## 5. Useful Runtime CLI Flags (`TachyonVR.exe`)

| Flag | Description |
|---|---|
| `--mock-hmd` | Run desktop/offscreen D3D11 preview without an OpenXR headset |
| `--allow-fallback` | Try OpenXR first; fall back cleanly to desktop Mock-HMD if no runtime is active |
| `--cockpit <path.glb>` | Lock a specific cockpit `.glb` (disables automatic `activeShipId` hot-switching) |
| `--ship <0..10>` | Starting ship ID (`0=Orion .. 10=Claymore`, matching `pillars.h`) |
| `--mode <flight\|starbase\|menu>` | Simulated mode when game bridge is not attached |
| `--preset <ultra_comfort\|balanced_pod\|immersion>` | Select comfort preset |
| `--control-mode <hybrid\|vr-hands\|hotas>` | Select initial flight control mode |
| `--width <N> --height <N>` | Mock-HMD resolution (default `1280 720`) |
| `--yaw <deg> --pitch <deg> --fov <deg>` | Mock-HMD camera orientation & vertical FOV |
| `--test-pattern` | Force built-in space viewport + dark-phosphor MFD test feed |
| `--simulate-laser` | Render simulated right tactical glove & laser beam in Starbase mode |
| `--screenshot <path.png>` | Capture offscreen PNG (auto-mutes audio) and exit `0` |
| `--benchmark-frames <N>` | Run N frames and log D3D11 / IPC / total ms min/avg/p95/max |
| `--mute-audio` | Disable procedural cockpit foley audio output |
