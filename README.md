<img src="assets/icon.svg" width="64" height="64" alt="Tachyon Remastered VR">

# Tachyon: The Fringe VR (`tachyon-remastered-vr`)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform: Windows PCVR](https://img.shields.io/badge/Platform-Windows%20x64%20%2B%20x86-lightgrey.svg)](DEVELOPMENT.md)
[![OpenXR 1.0/1.1](https://img.shields.io/badge/VR-OpenXR%20(Quest%20%7C%20VD%20%7C%20SteamVR)-green.svg)](#headset-setup)
[![Discord Dev Server](https://img.shields.io/badge/Discord-Join%20Dev%20Server-5865F2.svg?logo=discord&logoColor=white)](https://discord.gg/ZZjtRbU9t)

**Sit inside all 11 flyable starfighters from *Tachyon: The Fringe* in 6-DoF PCVR** — sealed 360° *Star Wars: Squadrons*-style cockpits with Cycles-baked PBR finishes, faction logos & liveries, interactive *VTOL VR*-style virtual controls, physical HOTAS passthrough, and a comfort-first curved panoramic viewscreen.

**One-click window capture for retail Steam and `tachyon-remastered` (4K OpenGLide).** After building or installing, double-click `Play-Tachyon-VR.cmd` to start the game and VR companion. The x86 launcher shares the visible game window through Windows Graphics Capture. No game files are patched and no vJoy driver is needed. Use your normal game controls. VR hand input and automatic ship detection require a host that loads the bridge DLL.

> **Using an AI assistant (ChatGPT, Claude, Gemini, Cursor, Codex)?**
> Copy-paste our ready-made prompt in **[LLM_SETUP_GUIDE.md](LLM_SETUP_GUIDE.md)** and your AI will walk you through setup, headset runtime selection, control remapping, and troubleshooting step by step.
>
> **Building from source, modding cockpits, or contributing?**
> Read the **[Developer Guide (DEVELOPMENT.md)](DEVELOPMENT.md)**, **[CONTRIBUTING.md](CONTRIBUTING.md)**, and join our **[Development Discord Server](https://discord.gg/ZZjtRbU9t)**!

---

## Fleet Gallery — All 11 Flyable Ships + Starbase Hangar

*All renders captured live from `TachyonVR.exe` (D3D11 4× MSAA HDR + GGX PBR + IBL + ACES Filmic).*

### Seated Forward Cockpit Views (11 Ships + Starbase Theater)
![All 11 Flyable Ship Cockpits and Starbase Hangar Forward Views](assets/fleet_11_ships_forward.jpg)

### Interactive Control Decks (HOTAS, Split Throttle, Backlit Buttons & Starbase Laser)
![All 11 Flyable Ship Control Decks and Starbase Tactical Glove Laser](assets/fleet_11_ships_controls.jpg)

| Faction | Ships Included | Authentic Cockpit Identity |
|---|---|---|
| **GalSpan** | Orion, Phoenix, Poseidon, Pegasus, Archangel | Slate-teal corporate steel, pressed keystones, GalSpan crowned-horns emblems (center stick on Orion/Phoenix/Poseidon; right-hand sidestick on Pegasus/Archangel) |
| **Bora** | Mace, Warhammer, Cutlass, Battleaxe, Claymore | Weathered bronze-brown armored plating, yellow/black hazard trim, rust-vermilion panels, Bora chevron/bar emblems |
| **Mercenary** | Mako | Riveted bronze-tan canopy hoops, dark phosphor scope, weathered Fringe Mercenary crest |
| **Starbase / Menus** | Industrial Starbase Hangar + Tactical Flight Gloves | Weathered riveted hangar bay, floating curved terminal screen, precision laser pointer so you never need to remove your headset between missions |

---

## Why This Feels Comfortable in VR (No Motion Sickness)

Fast 360° rolling space dogfights can trigger VR nausea if the whole world spins in your peripheral vision. `tachyon-remastered-vr` uses a **Comfort-First Flight Pod**:

- **Stationary 360° Sealed Cockpit Frame:** Your physical 3D cockpit stays rock-solid around you, anchoring your peripheral vision like sitting in a real fighter pod.
- **Full 6-DoF Free Look:** Lean in to read MFDs, glance down at your stick/throttle/buttons, look 90° out the side windows, or check over your shoulder at the rear bulkhead.
- **Head Rotation NEVER Steers the 2D Game Camera:** Your head never yanks the forward viewport sideways.
- **3 Built-In Comfort Presets** (switchable in-cockpit via the **CMFT** button or calibration menu):

| Preset | Launch Flag | Screen Distance / Arc | Roll / Boost Vignette |
|---|---|---|---|
| **Ultra Comfort** *(default)* | `ultra_comfort` | 1.25 m / 95° | 35% / 25% |
| **Balanced Pod** | `balanced_pod` | 1.12 m / 108° | 18% / 12% |
| **Immersion** | `immersion` | 1.00 m / 118° | Off |

---

## 5-Minute Gamer Setup

### What You Need
- **Windows 10 (1903+) or Windows 11 (64-bit)** with a Direct3D 11 GPU.
- A **legally owned copy of *Tachyon: The Fringe*** (Steam) — optionally paired with the sibling `tachyon-remastered` 4K mod.
- Any PCVR OpenXR headset (**Meta Quest 2 / 3 / Pro** via Quest Link, Air Link, or Virtual Desktop; **Valve Index / Vive / Bigscreen Beyond** via SteamVR; or **WMR**).
- *(Optional)* A desktop monitor alone works too using `--mock-hmd` mode to preview any ship without a headset!

### Step 1 — Try Any Cockpit Right Now (No Headset Required!)
Open **PowerShell** in this repository folder and run:

```powershell
# Preview the Orion cockpit on your desktop monitor
.\Play-Tachyon-VR.cmd --mock-hmd

# Jump straight into any of the 11 ships!
.\Play-Tachyon-VR.cmd --mock-hmd --ship warhammer --preset balanced_pod
.\Play-Tachyon-VR.cmd --mock-hmd --ship archangel --preset ultra_comfort

# Preview the industrial Starbase hangar + tactical glove laser
.\Play-Tachyon-VR.cmd --starbase
```

*(If the launcher says `TachyonVR.exe` has not been built yet, build once from source via **[DEVELOPMENT.md](DEVELOPMENT.md#quick-build-on-windows)** or ask your AI assistant using **[LLM_SETUP_GUIDE.md](LLM_SETUP_GUIDE.md)**.)*

**Desktop Preview Controls:** Drag mouse to look around · `W/A/S/D` lean head · `R` recenter · `C` cycle comfort preset · `M` toggle Flight / Starbase Hangar · `K` calibration menu · `1/2/3` switch Hybrid / VR Hands / HOTAS · `Esc` quit.

### Step 2 — Connect Your VR Headset

| Headset / Runtime | Quick Checklist Before Launching |
|---|---|
| **Meta Quest (Link / Air Link)** | Connect USB cable or Air Link → enter Rift/Link desktop inside Quest → in the Meta Quest Link PC app go to **Settings → General → OpenXR Runtime** and click **Set Meta Quest Link as active**. |
| **Meta Quest (Virtual Desktop)** | Launch Virtual Desktop Streamer on PC and connect from Quest. Set **OpenXR Runtime** to **VDXR** (fastest, no SteamVR needed) or **SteamVR** (start SteamVR first). |
| **Valve Index / SteamVR Headsets** | Launch **SteamVR**, confirm headset & controllers are tracking, and verify **SteamVR** is the active OpenXR runtime under **SteamVR Settings → OpenXR**. |

### Step 3 — Launch in VR
Double-click **`Play-Tachyon-VR.cmd`**. The launcher checks the parent of the installed bundle for `Tachyon.exe`, then standard Steam locations. It starts the game in its own directory so the installed renderer and data files are used. Keep the game window visible. If you see a blank feed in exclusive fullscreen, try windowed mode.

```powershell
# Select a different Steam library or a specific Remastered installation
.\Play-Tachyon-VR.cmd --game "D:\Games\Tachyon The Fringe\Tachyon.exe"

# Start only the headset app, for example when a bridge is already running
.\Play-Tachyon-VR.cmd --companion-only
```

If the game is missing or the installed bridge is disabled, the companion still opens. The space scene appears until live frames arrive. If OpenXR is unavailable, the companion opens on the desktop. Sit facing forward and press **CTR** to recenter.

### Optional sidecar installation

From the source checkout, run these commands after building both architectures.

```powershell
python tools/installer.py --status
python tools/installer.py --install --config Release
python tools/installer.py --verify
```

For a custom location, add `--game-dir "D:\Games\Tachyon The Fringe"` to each installer command. Run **`vr_companion\Play-Tachyon-VR.cmd`** from the resulting folder. The bundle includes `ttf_vr_launch_x86.exe`, the bridge, the runtime, settings and cockpit assets. From the checkout, use `--disable` to skip game launch in that bundle, `--enable` to restore it, or `--uninstall` to remove managed files.

Window capture shows the whole game window, including the original cockpit. A host with the in-process bridge can crop the view and report telemetry. The [optional upstream Remastered hook](docs/remastered-bridge-spec.md) proposes suppressing the painted 2D canopy for an uncropped forward view.

---

## Flying Controls (VR Hands, Physical HOTAS, or Both!)

The following game controls require a host that starts `ttf_vr_bridge.dll`. With window capture, fly using the game's normal keyboard, mouse or physical controller.

Switch modes anytime in the in-VR Calibration Menu (left controller **Menu** button):

1. **Hybrid Mode *(default)*:** Fly with your physical HOTAS/joystick/gamepad **AND** reach out with VR hands to poke physical cockpit buttons, grab the throttle, or click Starbase menus with the laser pointer. Neither fights the other.
2. **VR Hands Mode (*VTOL VR* style):**
   - **Right Hand Grip:** Grab the virtual flight stick (tilt/twist wrist for pitch/roll/yaw; **Trigger** fires primary; **Primary button** fires secondary; **Thumbstick** slides/strafes).
   - **Left Hand Grip:** Grab and slide the split throttle lever. Push past the tactile **85% detent bump** to engage **Afterburner** (~90%+).
   - **Index Finger:** Poke any of the **12 illuminated cockpit buttons** (`AB`, `MATCH`, `NEAR`, `RET`, `PRI`, `SEC`, `CHAFF`, `AUTO`, `COM`, `NAV`, `CTR`, `CFT`) with tactile click audio and haptics.
3. **Physical HOTAS / Gamepad Mode (*Elite Dangerous* style):** Pure passthrough to your real flight stick/gamepad while sitting inside the 3D VR cockpit.
4. **Starbase & Menus (Headset Stays On!):** When docked or in menus, the scene smoothly transitions to the industrial Starbase hangar with a curved holographic terminal. Aim your right tactical glove laser, squeeze **Trigger** to left-click, **Grip** to right-click.

### Customizing Keybinds
All cockpit buttons and stick actions map to retail *Tachyon: The Fringe* defaults in **[config/action_map.json](config/action_map.json)**. Edit `key`, `vk`, and `dik` together if you use custom in-game bindings.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| Opens in a desktop window instead of your headset | No active OpenXR runtime was detected. Set Quest Link, Virtual Desktop (VDXR) or SteamVR as the active OpenXR runtime. If the game and capture are still running, reopen with `--companion-only`. |
| You see the built-in space nebula test scene instead of the live game | Check the game path, restore the game window, and look for `Window capture` and `Bridge PID ... DXGI` in the console. Use `--game` for a nonstandard library. |
| You feel seated too high, low, or off-center | Relax your shoulders looking straight ahead and poke **CTR** (`BTN_RECENTER`) on the lower-right button bank, or open the Calibration Menu. |
| Want less motion or a smaller/larger screen | Poke **CFT** (`BTN_COMFORT_MODE`) to cycle **Ultra Comfort → Balanced Pod → Immersion**, or adjust screen distance and curvature live inside the Calibration Menu. |

---

## Documentation & Links

- **[Development Discord Server](https://discord.gg/ZZjtRbU9t)** — Join the community & dev team for live setup help, VR comfort feedback, cockpit modding, and development updates.
- **[LLM_SETUP_GUIDE.md](LLM_SETUP_GUIDE.md)** — Copy-paste AI assistant instructions to help anyone install, build, and troubleshoot effortlessly.
- **[DEVELOPMENT.md](DEVELOPMENT.md)** — Architecture, dual-arch C++20 CMake builds, Blender 3.3.1 Cycles PBR baking pipeline, and automated verification.
- **[CONTRIBUTING.md](CONTRIBUTING.md)** — Clean-room rules, PR checklist, and how to contribute.
- **[docs/fleet-audit.md](docs/fleet-audit.md)** — Full 11-ship measurements, schema checks, and live IPC switching report.
- **[docs/architecture.md](docs/architecture.md)** · **[docs/comfort-design.md](docs/comfort-design.md)** · **[docs/remastered-bridge-spec.md](docs/remastered-bridge-spec.md)** · **[docs/wave4-orion-checklist.md](docs/wave4-orion-checklist.md)**

---

## Legal & Clean-Room Notice

`tachyon-remastered-vr` is an independent, non-commercial, open-source VR companion released under the **[MIT License](LICENSE)**. It contains **no** copyrighted game executables, retail `.pak` archives, textures, or audio from *Tachyon: The Fringe* (NovaLogic / THQ Nordic). You must own a legitimate copy of *Tachyon: The Fringe* to play.
