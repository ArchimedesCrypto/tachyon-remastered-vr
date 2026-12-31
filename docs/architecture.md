# Architecture

Tachyon runs in a 32-bit Windows process. The design keeps the bridge in that
process and gives a separate 64-bit executable ownership of the OpenXR session.

| Component | Planned responsibility |
| --- | --- |
| `bridge_x86/ttf_vr_bridge.dll` | Publish frame information, ship identity and telemetry. Apply explicit input overrides while VR is active. |
| `runtime_x64/TachyonVR.exe` | Acquire the forward image, load the cockpit, track the headset, render both eyes and submit frames to OpenXR. |

## Shared state

Both builds consume [the IPC header](../include/ttf_vr_ipc.h) through
`ttf_vr_headers`. The versioned Windows shared memory block has one channel
per direction. Each channel has a sequence counter so a reader can detect a
write in progress. The fixed-width layout is checked at compile time in both
architectures. Peers must agree on the magic, version and block size before
using the payloads.

The bridge describes the image using capture metadata, dimensions and regions
for the viewport and instruments. Pixel transfer is separate from the state
block. The sidecar sends requested actions and an axis mask back to the bridge.
Unselected axes retain physical input. Inactive or stale VR input should release
overrides. Head pose stays local to the sidecar in the default flight pod.

## Build boundaries

Run `tools/build.ps1 -Arch all -Config Debug -Test` from PowerShell. The four
Ninja presets separate architecture and configuration. CMake checks the
compiler's pointer size against the preset and includes only the matching
component. Tests can build on both sides without a headset.

The x64 runtime enables `TTF_VR_FETCH_DEPS` by default when its CMake project
exists. The pinned sources supply the static OpenXR 1.1.43 loader, cgltf 1.15
and nlohmann/json 3.11.3. To use installed dependencies, configure the x64
preset with `-DTTF_VR_FETCH_DEPS=OFF` in an x64 developer shell with OpenXR
and nlohmann_json CMake packages and `cgltf.h` on the search path. The x86
build never fetches them.

## Asset references

[Discovery](../tools/locate_remastered.py) maps ship IDs 0 through 10 to the
Remastered cockpit inventory. Orion uses the `kite` exterior and a separate
`assets/studies/cabin/r01/source.blend`. Mako uses the `sable` study. All
other cabin sources also live under their own exterior study's `r01/cabin/`.

`find_remastered_root()` returns a checkout path. `SHIP_MANIFEST` holds ordered
ship records. `get_ship_refs(id_or_slug)` returns metadata, paths and verification
status for one ship. `verify_all_ships()` returns those dictionaries in ID order.
The sibling repository is a read-only input to the asset pipeline.
