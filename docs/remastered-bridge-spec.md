# Optional remastered bridge hook

Tachyon Remastered VR works out of the box without patching
`tachyon-remastered`. In flight, `StateProbe` crops the captured frame to the
forward opening and samples the original HUD separately. The optional
`LabVrCleanViewport` switch would recover the full field of view and provide
authoritative per-frame telemetry. Default it off.

## Existing fallback

- An active player PAK wins over material evidence. The bare slug `pegasus` is
  ship 6. The retail hull `PEGASUS.PAK` is ship 7. Match P8 tags and palette
  remaps by dimensions and blend state. Shared keys such as
  `0x9e8ac1fefffd030b` return `None` and leave the last known ship intact.
- For a swap with no draw hints, the probe checks the host against the PE
  fingerprint in `tools/glide/materials.cpp` and reads the local player model
  using the checks in `engine_bridge::playerShipPak`. A recognized player
  suggests flight. Missing evidence defaults to menu. A swap alone cannot
  distinguish a retained player object in a station, a cutscene or a pause.
  Draw-based mode changes require three consecutive observations after startup.
- `TTF_VR_FORCE_SHIP=0..10` and `TTF_VR_FORCE_MODE=0..8` override probe output
  for testing. The DLL applies explicit pushed IDs after the probe.
- The HUD stays centered in the 640 × 480 safe area in both layouts. Set
  `TTF_VR_PILLARBOX=1` for a 4:3 world inside a 16:9 capture. The default uses
  native width since dimensions alone cannot distinguish these presentations.
  Radar, target and status use the GalSpan, Mako and Bora dial rectangles.
  Comms uses an estimated top 96 rows and the message widths in
  `docs/hud-inventory.md`. Static crops clear the stationary forward plates.
  Narrow openings reduce field of view, and bank or sway may move trim into view.

## Proposed changes in tools/glide

1. On the render thread, find the running bridge with
   `GetModuleHandleA("ttf_vr_bridge.dll")` and resolve the plain export
   `TtfVrBridgePushTelemetry` via `GetProcAddress`. Use the existing x86 ABI.

   ```cpp
   using Push = void (__stdcall *)(int32_t shipId, uint32_t gameMode, float boost,
                                   float shakeX, float shakeY, float rollRate,
                                   uint32_t flags);
   ```

   Never load the DLL or retain a pointer across unload. Read the existing
   `kShmName` mapping with read/write access for x86 atomic snapshots. Check
   magic, version and size, then call `readVrToGame`. Require a fresh QPC
   sample (at most 500 ms old), `vrActive` and
   `requestedFlags & RequestedFlags::Suppress2dCanopy`. Missing bridge, stale
   input or failed snapshot leaves rendering unchanged.

2. In `canopy.cpp`, keep recognition, staging, pose recovery, HUD registration
   and wide projection. With the switch and request active, skip only the
   painted plate in `display` for a confirmed forward cockpit, including
   `resume`. Preserve world, instruments and reticle. Set
   `TelemetryFlags::Canopy2dSuppressed` only when the plate was omitted and
   no retail cockpit was replayed. Clear it every frame before drawing.

3. Collect the registered cockpit index (0–10) before `canopy::present` resets
   it. Fall back to `engine_bridge::playerShipPak()` for the player hull.
   Use `Motion::kickX/kickY` only on a confirmed kick. Derive roll rate from
   successive roll samples and elapsed time, resetting on camera changes.
   Use valid player propulsion from `engine_bridge.cpp` for boost (0 or 1)
   and `TelemetryFlags::Afterburner`. A kick alone does not identify boost.

4. Push once just before each swap, including frames with no cockpit.
   Report `Flight` (5) for the main flight view even when an inset target MFD
   draws. Use `Starbase` (2) for a station or full-screen station MFD.
   Use the IPC enum for menu, briefing, intro, launch/land, jump and pause.
   Do not let an inset draw select the active ship. Send -1 for an unknown
   ship, 0 for unknown mode and zero unavailable signals. Send a final cleared
   sample when disabling the hook so the DLL drops any retained suppression.
