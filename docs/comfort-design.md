# Comfort-First VR Flight Pod

The default experience is a seated pilot looking around a stereo cabin.
Tachyon supplies one 2D forward image. Both eyes see that image on the same
curved cockpit screen. The screen, controls and canopy stay fixed to the pod.

The [comfort presets](../config/comfort_presets.json) default to
`ultra_comfort`, with a 1.25 m screen distance in flight and 2.2 m at a
starbase. All three presets keep head tracking independent of the game camera.

## Tracking and flight controls

- Apply headset position and orientation to the eye views relative to the
  seat. Never map headset rotation to Tachyon's forward camera by default.
- Keep steering on the player's controls. Looking down at a switch or leaning
  toward an instrument must leave the flight direction unchanged.
- Use the forward image, instruments and configurable vignette for motion
  cues. Scale cockpit shake with the preset and keep it out of the eye pose.
- Recenter only on request. Align the seated eye position and forward direction
  without changing the ship's heading.
- Continue tracking the cabin independently of game frame delivery. If capture
  stalls, keep the screen anchored and indicate the interruption.

## Headset acceptance checks

1. Face forward and recenter. Look left, right and down. The screen should
   leave the field of view naturally while the game camera holds its heading.
2. Lean sideways. Nearby frames should shift relative to the screen, with
   the same game image visible from both eyes.
3. Roll the ship and trigger boost. The cabin should remain stable relative
   to the seat as the image and instrument readings change.
4. Pause the game, turn your head and resume. Tracking should continue through
   the pause without a forced recenter or a steering input.

These are design checks for headset testing. The native loopback test covers
the shared state protocol only.
