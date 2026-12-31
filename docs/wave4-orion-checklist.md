# Wave 4 · Orion seated flight check

## Before putting on the headset

- [ ] From the repository root, run `.\Play-Tachyon-VR.cmd --mock-hmd`. Confirm Orion and its four instrument displays appear. Drag to look, use WASD to move, R to reset and C to cycle presets. K opens or closes calibration and prints its rows in the console. Keys 1, 2 and 3 select Hybrid, VR Hands and HOTAS.
- [ ] Press M to switch between flight and Starbase, or launch `.\Play-Tachyon-VR.cmd --starbase`. Check the simulated right hand, beam and cursor. Both previews use the test pattern. Press Esc to close.
- [ ] If builds are missing, run `powershell -ExecutionPolicy Bypass -File tools/verify_wave4.ps1` with the live bridge closed. This builds and tests Release and Debug. Use `-Config Release` or `-Config Debug` for one configuration. The default capture and benchmark use Release.

## Connect and center

- [ ] Select the active OpenXR runtime for your connection. Use Meta OpenXR for Quest Link or Air Link, VDXR or SteamVR for Virtual Desktop, or SteamVR OpenXR for a SteamVR headset. Connect both controllers and sit with room to reach forward and to either side.
- [ ] Run `.\Play-Tachyon-VR.cmd`. A desktop window means OpenXR fell back to Mock-HMD. Check the connection and active runtime, then relaunch.
- [ ] For live flight, start Tachyon from Steam with a game setup that loads and starts the x86 bridge DLL. The launcher only starts the sidecar and leaves the installation untouched. Confirm a bridge PID and DXGI dimensions appear in the console and the viewscreen follows the game. Mark live checks untested if the pattern remains.
- [ ] Face forward with relaxed shoulders. Poke Recenter, or use left Menu if bound, then trigger on the first row and close Menu. Check that the cockpit stays still as you turn and lean. Does the game camera stay independent? Are both hands aligned after recentering?

## Compare the same short flight in each preset

Use the Comfort Mode button to cycle. For calibration, left Menu opens the controls, either thumbstick moves up/down or adjusts left/right, and trigger selects. The menu text appears on the PC console. Close the menu to resume flight inputs.

| Preset | Distance | Arc | Roll / boost vignette | Comfort 0–10 and notes |
| --- | ---: | ---: | ---: | --- |
| Ultra Comfort | 1.25 m | 95° | 35% / 25% | |
| Balanced Pod | 1.12 m | 108° | 18% / 12% | |
| Immersion | 1.00 m | 118° | Off | |

- [ ] Can you focus on the reticle and read both edges without leaning? Which distance feels natural? Which curvature causes edge stretch or hides information behind the canopy?
- [ ] Roll gently and boost briefly. Does the vignette reduce discomfort, obscure alerts or linger after leveling out? Stop if uncomfortable and record which maneuver and preset triggered it.
- [ ] Grip the right stick. Can your elbow rest naturally and your wrist stay neutral? Check pitch, roll, twist, trigger and spring return. Record preferred height and reach changes in centimeters.
- [ ] Sweep the left throttle from idle to full and back. Can you reach both ends? Is the 85% shelf distinct, with one haptic cue as you push through and afterburner near 90%? Check that Hybrid holds throttle on release and HOTAS restores physical control.
- [ ] Read and poke all 12 buttons. Which labels blur or require leaning? Can your fingertip reach each without touching a neighbor? Note any missing press or release cues.
- [ ] Check radar, target, status and comms separately. Are the crops upright, legible and updating? In Starbase, aim at each corner, trigger to click and grip for right click. Does the dot stay under the beam without jumping on squeeze?

Record headset, connection, refresh rate, control mode, preferred preset, discomfort onset and the first change you want before Waves 5–6.

## Reading the automated results

The four 1280×720 views are in `.local/wave4_orion/mock_hmd/`. The separate red-over-blue `bridge_readback.png` verifies a hidden x86 OpenGL source rendered through the bridge. The latency log covers 120 offscreen frames including the first frame. D3D11 measures submission through GPU completion, IPC measures local polling and input publication, and frame time includes controls and rendering. The nearest-rank p95 excludes no samples. These timings exclude presentation, headset streaming and motion-to-photon latency.
