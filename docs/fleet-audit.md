# Fleet cockpit audit

Run the audit from the repository root on Windows with 64-bit Python, Pillow, the built GLBs and the x64 Release runtime. Close the game first so the named bridge mapping is free.

```powershell
python tools/verify_all_cockpits.py --out .local/wave7_audit
```

The default run checks all five gates. Use `--skip-ipc` for a partial run only. A skipped gate is marked `SKIP` in `audit.json`. The ignored output directory also contains individual PNGs and the two 5120 × 2364 sheets, `fleet_11_ships_forward.png` and `fleet_11_ships_controls.png`.

## Fleet measurements

IDs, factions and retail PAK names come from the ship manifest. The PAK names are references only. Texture counts include all embedded images used by PBR materials, including emissive legends and decals. Glass counts distinct translucent canopy meshes. Reach is measured from the schema shoulder to the centers of the twelve button meshes in metres. Stick placement uses the world-space X coordinate of `STICK_GRIP`.

| ID | Ship | Faction | Retail PAK | Triangles | Textures | Glass | Reach (m) | Stick | Schema |
|---:|---|---|---|---:|---:|---:|---|---|---|
| 00 | Orion | GalSpan | ORN_VC.PAK | 84,406 | 30 | 10 | 0.5955-0.6444 | center | PASS |
| 01 | Mako | Mercenary | WASPCPIT.PAK | 90,002 | 39 | 10 | 0.5890-0.6309 | center | PASS |
| 02 | Phoenix | GalSpan | PHOXCPIT.PAK | 92,570 | 33 | 12 | 0.5955-0.6444 | center | PASS |
| 03 | Mace | Bora | MACECPIT.PAK | 86,530 | 33 | 10 | 0.5955-0.6444 | center | PASS |
| 04 | Warhammer | Bora | WHCPIT.PAK | 88,580 | 34 | 16 | 0.5252-0.5801 | center | PASS |
| 05 | Poseidon | GalSpan | CLAW_VC.PAK | 82,510 | 34 | 4 | 0.5837-0.6328 | center | PASS |
| 06 | Pegasus | GalSpan | BL_CPIT.PAK | 87,934 | 33 | 6 | 0.5896-0.6106 | sidestick | PASS |
| 07 | Archangel | GalSpan | PEGAS_VC.PAK | 91,604 | 35 | 10 | 0.5955-0.6444 | sidestick | PASS |
| 08 | Cutlass | Bora | CUT_CAN.PAK | 82,156 | 33 | 12 | 0.5955-0.6444 | center | PASS |
| 09 | Battleaxe | Bora | MHCPIT.PAK | 92,932 | 33 | 10 | 0.5955-0.6444 | center | PASS |
| 10 | Claymore | Bora | SCB_C.PAK | 91,682 | 37 | 10 | 0.5821-0.6306 | center | PASS |

All eleven passed with zero warnings, errors or gunnery obstructions. Each passed the continuous span tests for port, starboard, overhead and rear enclosure, plus the viewscreen perimeter check. The largest texture dimension was 2048 px. All 132 button centers fell within 0.32–0.68 m. Pegasus and Archangel have right sidesticks at X = 0.385 m and 0.345 m respectively. The hangar and both pilot gloves passed the binary glTF 2.0 container and embedded buffer checks.

## Mock-HMD proof

The fleet uses the balanced pod preset, 72° FOV, zero yaw and 1280 × 720 tiles. Pitch is 0° for the forward view and −36° for controls. Both hangar tiles face forward so the second sheet shows the simulated laser and cursor on screen. Labels sit outside the original pixels.

### Live switch method

Each transition gets one 15-frame process, with the previous cockpit selected at startup. The producer publishes the new ID after the runtime replies on the 448-byte V1 mapping. The audit requires the exact switch log, 15 replies plus the final release from that process, successful exit and a matching destination image. The largest per-channel mean absolute error must be at most 0.01 on a 0–255 scale. This allows small GPU rounding differences. The audit also compares downsampled images to catch duplicates.

The IPC runs omit `--cockpit` and `--test-pattern` because the former locks the model and the latter disables bridge polling. With no shared texture handle, flight mode still renders the built-in test scene. This exercises live ship selection independently of retail game capture. It does not measure swap latency or headset comfort.

## Verified results

| Gate | Result | Evidence |
|---|---|---|
| Schema | PASS | 11 ships, 44 enclosure zones, 11 framed screens, 3 auxiliary GLBs |
| Fleet | PASS | 22 flight views and 2 hangar views. Laser hit at UV (0.425094, 0.407016) with 26/26 beam samples |
| Orion presets | PASS | Distinct 1280 × 720 images for `ultra_comfort`, `balanced_pod` and `immersion` |
| IPC | PASS | 0 → 1 → 5 → 4 → 10 → 2 → 3 → 6 → 7 → 8 → 9 → 0. Eleven switches, 165 frames, 11 clean releases, zero crashes |
| Clean room | PASS | Zero private home paths, retail assets or tracked PNG/Blend files. The sibling checkout was clean |

Visual review found distinct canopy frames and instrument layouts with clear reticles and no visible gaps into an unrendered background. Both right sidesticks are visible in the controls sheet. Bora ships carry angular badges and hazard stripes, Mako uses gold insignia and several GalSpan ships display blue emblems. Orion has a GalSpan sheet label, but no obvious in-cockpit emblem in these two views. The enclosure tests cover sampled spans, so this review does not establish visibility at every possible head pose.

The privacy scan covers tracked and non-ignored untracked source and documentation. The retail scan also walks ignored directories for PAK, SMK, WAV and the retail executable. The scratch check uses the Git index. The sibling check runs Git status with optional locks disabled. The local JSON records schema metrics, runtime output, RGB hashes, IPC process IDs and image comparisons.
