# Contributing to `tachyon-remastered-vr`

Thank you for helping make *Tachyon: The Fringe* shine in 6-DoF PCVR!

Join our **[Development Discord Server](https://discord.gg/ZZjtRbU9t)** to coordinate features, share cockpit renders, and get dev feedback.

## Clean-Room & Legal Rules (Strictly Enforced)

1. **Zero Retail Game Assets:** Never commit `Tachyon.exe`, `.pak` archives, `.smk` videos, retail `.wav` audio, or extracted retail textures/models.
2. **Read-Only Sibling Reference:** Cockpit generators may *read* reference geometry/specs from `TACHYON_REMASTERED_ROOT` (`../tachyon-remastered`) at generation time, but **never modify or write inside `tachyon-remastered`**, and **never bulk-copy `.blend` files** into this repository.
3. **Zero Private Paths or Scratch Blobs:** Never commit user-specific paths (`%USERPROFILE%` / home directories), `build/` outputs, or temporary renders (keep all scratch artifacts in gitignored `.local/`).
4. **Comfort-First Principle:** Never couple HMD head rotation to Tachyon's 2D forward camera by default.

## Pull Request Verification Checklist

Before opening a PR, run the relevant checks from PowerShell 5.1+ at the repository root:

```powershell
# 1. Dual-arch C++20 build & CTest (must compile with zero warnings under /W4 /permissive-)
powershell -ExecutionPolicy Bypass -File tools/build.ps1 -Arch all -Config Release -Test

# 2. Cross-architecture x86 <-> x64 IPC verification (zero torn reads)
powershell -ExecutionPolicy Bypass -File tools/test_ipc_cross_arch.ps1 -Count 50000

# 3. Installer safety self-test
python tools/installer.py --self-test

# 4. If modifying runtime/capture: live x86 -> DXGI -> x64 benchmark
powershell -ExecutionPolicy Bypass -File tools/verify_wave4.ps1 -Config Release

# 5. If modifying cockpits, schema, or docs: full 5-gate fleet & clean-room audit
python tools/verify_all_cockpits.py --out .local/wave7_audit
```

## Cockpit Contribution Standards

Every `.glb` cockpit in `cockpits/dist/` MUST pass `cockpits/schema/cockpit_schema.py` with **0 errors and 0 warnings**:
- **Triangles:** `25,000 – 95,000`
- **Textures:** Cycles-baked glTF 2.0 PBR (`BaseColor`, packed `ORM` [AO/Roughness/Metallic], Tangent-Space `Normal`, `Emissive`), max `2048×2048`
- **360° Sealed Enclosure:** All 4 quadrants (`port`, `starboard`, `overhead`, `rear`) enclosed, `perimeter_framed = True`, `0` gunnery-cone obstructions
- **Interactive Ergonomics:** All 12 `BTN_*` switches within `[0.32 m, 0.68 m]` seated shoulder reach with `>= 22 mm` spacing, valid `STICK_PIVOT`/`STICK_GRIP`, `THROTTLE_RAIL_START`/`END`/`GRIP`, `LED_*`, and `MFD_*` bindings
- **Visual Proof:** Attach forward + controls Mock-HMD captures to your PR.
