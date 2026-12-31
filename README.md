<img src="assets/icon.svg" width="64" height="64" alt="Tachyon Remastered VR">

# Tachyon: The Fringe VR (`tachyon-remastered-vr`)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform: Windows PCVR](https://img.shields.io/badge/Platform-Windows%20x64%20%2B%20x86-lightgrey.svg)](DEVELOPMENT.md)
[![OpenXR 1.0/1.1](https://img.shields.io/badge/VR-OpenXR%20(Quest%20%7C%20VD%20%7C%20SteamVR)-green.svg)](#headset-setup)

**Sit inside all 11 flyable starfighters from *Tachyon: The Fringe* in 6-DoF PCVR** — sealed 360° *Star Wars: Squadrons*-style cockpits with Cycles-baked PBR finishes, faction logos & liveries, interactive *VTOL VR*-style virtual controls, physical HOTAS passthrough, and a comfort-first curved panoramic viewscreen.

> **Using an AI assistant (ChatGPT, Claude, Gemini, Cursor, Codex)?**
> Copy-paste our ready-made prompt in **[LLM_SETUP_GUIDE.md](LLM_SETUP_GUIDE.md)** and your AI will walk you through setup, headset runtime selection, control remapping, and troubleshooting step by step.
>
> **Building from source, modding cockpits, or contributing?**
> Read the **[Developer Guide (DEVELOPMENT.md)](DEVELOPMENT.md)** and **[CONTRIBUTING.md](CONTRIBUTING.md)**.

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
- **Windows 10/11 (64-bit)** with a Direct3D 11 GPU.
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
Double-click **`Play-Tachyon-VR.cmd`** (or run `.\Play-Tachyon-VR.cmd` in PowerShell).

1. Sit comfortably facing forward with room to reach the left throttle and right console.
2. Poke the backlit **CTR** (`Recenter`) button on your lower-right console (or press your controller menu button to open the Calibration Menu).
3. **Connecting Live Gameplay:** `TachyonVR.exe` is the 64-bit OpenXR companion. For live gameplay frames and controls, stage the non-destructive sidecar bundle alongside your Steam install:

```powershell
python tools/installer.py --status
python tools/installer.py --install --config Release
python tools/installer.py --verify
```

This creates an isolated `vr_companion\` folder inside your Tachyon directory without modifying `Tachyon.exe`, retail `.pak` files, or `tachyon-remastered`. Point your game-side DLL loader at `vr_companion\ttf_vr_bridge.dll`, launch Tachyon from Steam, and run `vr_companion\Play-Tachyon-VR.cmd`.

> Want to switch back to flatscreen anytime? Run `.\Play-Tachyon-VR.cmd --disable` (or `--uninstall` to remove the `vr_companion\` folder cleanly with zero residue).

---

## Flying Controls (VR Hands, Physical HOTAS, or Both!)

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
| Opens in a desktop window instead of your headset | No active OpenXR runtime was detected. Make sure Quest Link / Virtual Desktop (VDXR) / SteamVR is running and set as the active OpenXR runtime, then relaunch `Play-Tachyon-VR.cmd`. |
| You see the built-in space nebula test scene instead of the live game | `TachyonVR.exe` is waiting for `ttf_vr_bridge.dll` inside `Tachyon.exe`. Make sure Tachyon is running with `ttf_vr_bridge.dll` loaded (check the console for `Bridge PID ... DXGI`). |
| You feel seated too high, low, or off-center | Relax your shoulders looking straight ahead and poke **CTR** (`BTN_RECENTER`) on the lower-right button bank, or open the Calibration Menu. |
| Want less motion or a smaller/larger screen | Poke **CFT** (`BTN_COMFORT_MODE`) to cycle **Ultra Comfort → Balanced Pod → Immersion**, or adjust screen distance and curvature live inside the Calibration Menu. |

---

## Documentation & Links

- **[LLM_SETUP_GUIDE.md](LLM_SETUP_GUIDE.md)** — Copy-paste AI assistant instructions to help anyone install, build, and troubleshoot effortlessly.
- **[DEVELOPMENT.md](DEVELOPMENT.md)** — Architecture, dual-arch C++20 CMake builds, Blender 3.3.1 Cycles PBR baking pipeline, and automated verification.
- **[CONTRIBUTING.md](CONTRIBUTING.md)** — Clean-room rules, PR checklist, and how to contribute.
- **[docs/fleet-audit.md](docs/fleet-audit.md)** — Full 11-ship measurements, schema checks, and live IPC switching report.
- **[docs/architecture.md](docs/architecture.md)** · **[docs/comfort-design.md](docs/comfort-design.md)** · **[docs/remastered-bridge-spec.md](docs/remastered-bridge-spec.md)** · **[docs/wave4-orion-checklist.md](docs/wave4-orion-checklist.md)**

---

## Legal & Clean-Room Notice

`tachyon-remastered-vr` is an independent, non-commercial, open-source VR companion released under the **[MIT License](LICENSE)**. It contains **no** copyrighted game executables, retail `.pak` archives, textures, or audio from *Tachyon: The Fringe* (NovaLogic / THQ Nordic). You must own a legitimate copy of *Tachyon: The Fringe* to play.
