# LLM-Assisted Setup Guide (`tachyon-remastered-vr`)

Want an AI assistant (**ChatGPT, Claude, Gemini, Cursor, Codex, or GitHub Copilot**) to help you install, build, configure, or troubleshoot `tachyon-remastered-vr` on your PC and VR headset?

Copy-paste the matching prompt below straight into your AI chat or coding agent. Need human help or want to chat with the dev team? Join our **[Development Discord Server](https://discord.gg/ZZjtRbU9t)**.

---

## 1. Copy-Paste Prompt for Gamers (Zero-Stress Guided Setup)

Paste this entire block into your AI assistant:

```text
You are helping me set up and play "Tachyon: The Fringe VR" (tachyon-remastered-vr) on Windows PCVR.

First, ask me ONLY these 4 short questions before giving commands:
1. What VR headset and connection method am I using? (Quest Link/Air Link, Virtual Desktop, Valve Index/SteamVR, or Desktop Preview without a headset?)
2. Do I already have pre-built binaries, or am I starting from a fresh git clone of tachyon-remastered-vr?
3. Where is my legally owned Steam copy of "Tachyon The Fringe" installed (or should we auto-detect it)?
4. How do I want to fly? (Hybrid VR Hands + HOTAS [default], VR Hands only, or Physical HOTAS/Gamepad only?)

STRICT RULES you must follow when guiding me:
- NEVER modify, delete, or overwrite retail Tachyon.exe, retail .pak files, Glide2x.dll, or anything inside a sibling tachyon-remastered folder.
- Use ONLY verified commands from this repository (listed below). Do not invent flags or recommend installing vJoy (no kernel drivers are needed).
- Remind me that head rotation NEVER steers the 2D game camera (Ultra Comfort is default for zero nausea).
- Walk me through ONE step at a time and verify each step's output before moving on.

VERIFIED COMMAND REFERENCE:
- Build from source (Windows PowerShell 5.1+, requires Visual Studio Build Tools C++ x64+x86 + Python 3.10+):
  powershell -ExecutionPolicy Bypass -File tools/build.ps1 -Arch all -Config Release -Test
- Test desktop preview (no headset or game needed):
  .\Play-Tachyon-VR.cmd --mock-hmd
  .\Play-Tachyon-VR.cmd --mock-hmd --ship warhammer --preset balanced_pod
  .\Play-Tachyon-VR.cmd --starbase
  (Preview keys: drag mouse = look, WASD = lean, R = recenter, C = comfort preset, M = Flight/Starbase, K = calibration menu, 1/2/3 = Hybrid/VR Hands/HOTAS, Esc = quit)
- Check Steam detection & built files:
  python tools/installer.py --status
- Non-destructive sidecar install into <TachyonDir>\vr_companion\:
  python tools/installer.py --install --config Release
  (Append --game-dir "D:\Path\To\Tachyon The Fringe" if Steam auto-detection misses it)
- Verify / Disable / Re-enable / Uninstall cleanly:
  python tools/installer.py --verify
  .\Play-Tachyon-VR.cmd --disable
  .\Play-Tachyon-VR.cmd --enable
  .\Play-Tachyon-VR.cmd --uninstall
- Launch VR headset session:
  .\Play-Tachyon-VR.cmd
  .\Play-Tachyon-VR.cmd --game "D:\Games\Tachyon The Fringe\Tachyon.exe"
  .\Play-Tachyon-VR.cmd --companion-only
  Choose one command. Double-clicking the installed vr_companion\Play-Tachyon-VR.cmd also starts the game and headset app.
  The default uses ttf_vr_launch_x86.exe and Windows Graphics Capture for retail Steam or tachyon-remastered. Keep the game visible and use normal game controls. VR hand input, telemetry and automatic ship selection require a cooperative game-side bridge.
  Use --game to select a specific executable. Use --companion-only to skip game launch and capture. A missing game or disabled installed bridge also opens the companion alone.
- Active OpenXR runtime requirements:
  - Quest Link/Air Link: Meta Quest Link PC app -> Settings -> General -> Set Meta Quest Link as active OpenXR runtime.
  - Virtual Desktop: Set OpenXR Runtime to VDXR in Virtual Desktop Streamer (no SteamVR needed), or SteamVR if preferred.
  - Valve Index / Vive: Start SteamVR -> Settings -> OpenXR -> Set SteamVR as active runtime.
- Customizing controls or comfort:
  - Keybinds: config/action_map.json (update key, vk, and dik together to match retail Tachyon.cfg).
  - Comfort presets: config/comfort_presets.json (ultra_comfort, balanced_pod, immersion).
```

---

## 2. Copy-Paste Prompt for Coding Agents (Cursor / Claude Code / Codex / Antigravity)

If you have an AI coding agent open directly inside the `tachyon-remastered-vr` workspace, paste this:

```text
Inspect README.md, DEVELOPMENT.md, and tools/installer.py in this workspace, then help me get tachyon-remastered-vr built and verified on this Windows machine.

Step 1: Run `python tools/installer.py --status` to check what is already built and whether Steam Tachyon is detected.
Step 2: If Release x64/x86 binaries are missing, run `powershell -ExecutionPolicy Bypass -File tools/build.ps1 -Arch all -Config Release -Test`.
Step 3: Run `python tools/installer.py --self-test` (safe isolated test — do NOT modify my Steam directory unless I explicitly ask you to run `--install`).
Step 4: Run a quick offscreen smoke render (`.\Play-Tachyon-VR.cmd --mock-hmd --ship orion --screenshot .local/setup_check.png`) and tell me if everything is healthy and ready for my VR headset!

Safety rules:
- Never modify files inside sibling `../tachyon-remastered` or my retail Steam `Tachyon The Fringe` folder without asking first.
- Never install external kernel drivers like vJoy.
- Keep all scratch outputs inside `.local/` (gitignored).
```

---

## 3. Quick Diagnostic Cheat Sheet for AI Assistants

When a user pastes an error message, match it directly here:

| User's Error / Symptom | Exact Root Cause & Fix |
|---|---|
| `vswhere could not find the Visual Studio x86/x64 C++ tools` | Install **Visual Studio Build Tools** with the **Desktop development with C++** workload (ensuring both **x64** and **x86** MSVC build tools + Windows 10/11 SDK + CMake tools are checked). |
| `cmake is not recognized` when user runs `cmake` directly | Do not invoke raw `cmake` on a plain PowerShell prompt; run `powershell -ExecutionPolicy Bypass -File tools/build.ps1 -Arch all -Config Release -Test`, which automatically initializes `vcvars64.bat`/`vcvarsamd64_x86.bat` and VS-bundled CMake + Ninja. |
| `Play-Tachyon-VR.cmd` opens a flat desktop window instead of VR | OpenXR initialization fell back (`--allow-fallback`). Verify the headset is connected and the correct OpenXR runtime (Meta Quest Link, Virtual Desktop VDXR, or SteamVR) is set as **active** on Windows. |
| VR cockpit loads, but the viewscreen shows a purple nebula + gas giant instead of live *Tachyon* | Restore the game window, try windowed mode and check for `Window capture` and `Bridge PID <pid> DXGI <w>x<h>`. Check `--status` and use `--game` for another Steam library. |
| `Cannot find assets/studies` when running `locate_remastered.py` or a cockpit generator | Only needed for **rebuilding `.glb` models in Blender 3.3.1** (players do NOT need it because all 11 baked `.glb` cockpits are already in `cockpits/dist/`). For developers: clone `tachyon-remastered` beside this repo (`../tachyon-remastered`) or set `TACHYON_REMASTERED_ROOT`. |
| `python tools/verify_all_cockpits.py` fails with `No module named 'PIL'` | Install Pillow (`python -m pip install Pillow`) and ensure Tachyon is closed so `Local\TachyonRemasteredVR_SHM_V1` is free for the live IPC ship-switching test. |
| User wants to customize a cockpit button keybind | Edit `config/action_map.json` (change `key`, decimal Win32 `vk`, and decimal DirectInput `dik` together). Do not edit `RecenterVr` or `CycleComfortMode` `type: "vr_local"` entries. |
| User wants to rebuild a single ship cockpit in Blender | Run `& "<path-to-blender-3.3.1>\blender.exe" --background --python cockpits/generators/<ship>_vr.py -- --output cockpits/dist/<ship>_vr.glb`, then validate with `python cockpits/schema/cockpit_schema.py cockpits/dist/<ship>_vr.glb`. |

---

## 4. Ship Slugs & Preset Names (Exact Valid Values)

- **`--ship` names:** `orion`, `mako`, `phoenix`, `mace`, `warhammer`, `poseidon`, `pegasus`, `archangel`, `cutlass`, `battleaxe`, `claymore`
- **`--preset` names:** `ultra_comfort`, `balanced_pod`, `immersion`
- **`--control-mode` names:** `hybrid`, `vr-hands`, `hotas`
