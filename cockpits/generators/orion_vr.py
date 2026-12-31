"""Build Orion from the wide cabin study with Blender 3.3 and Cycles.

blender -b -P cockpits/generators/orion_vr.py -- [--output FILE]
Positions and dimensions below are glTF metres (+Y up, -Z forward).
"""

import argparse
from math import cos, sin, radians
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "cockpits/schema")]
# Blender scripts run outside the package. Resolve local imports via ROOT above.
import locate_remastered  # noqa: E402
import cockpit_kit as kit  # noqa: E402
import cockpit_schema as schema  # noqa: E402
import remaster_bake as bake  # noqa: E402
import remaster_materials as finishes  # noqa: E402

STYLE = "orion"
SIDES = (-1, 1)


def aperture():
    # The GLB screen follows the clear opening between the hood, pod brows
    # and visor. The runtime independently projects the full panorama behind it.
    radius = 1.34
    vertices, uv, faces = [], [], []
    for i in range(0, 97, 4):
        a = radians(i - 48)
        angle = abs(i - 48)
        # Sample the lower edge in four-degree steps across the radar
        # cowl, wing decks, raised side pods and finally the side windows.
        if angle <= 6:
            bottom = -0.18
        elif angle <= 12:
            bottom = -0.235
        elif angle < 24:
            bottom = -0.29
        elif angle <= 36:
            bottom = -0.248
        else:
            bottom = -0.40
        # Leave the original visor and pod silhouettes clear. Carry the
        # unobstructed intermediate spans up behind the eyebrow casting.
        if angle <= 8:
            top = 0.375
        elif 24 <= angle <= 36:
            top = 0.30
        else:
            top = 0.54
        for y in (bottom, top):
            vertices.append((radius * sin(a), y, -radius * cos(a)))
            uv.append((i / 96, (y + 0.4) / 0.94))
        if i:
            j = len(vertices) - 2
            faces.append((j - 2, j, j + 1, j - 1))
    kit._mesh(
        "VIEWSCREEN_CURVED", vertices, faces, kit._material("Projection", (0.002, 0.002, 0.003)), uv=uv
    )


def instruments(forward):
    # The glass is a slanted, slightly asymmetric ellipse. Reuse its outer
    # face verbatim instead of fitting a disk or layering a second surface.
    glass = bpy.data.objects["Radar glass"]
    face = max(glass.data.polygons, key=lambda f: f.area * f.normal.z)
    ring = [glass.matrix_local @ glass.data.vertices[i].co for i in face.vertices]
    assert len(ring) == 72
    center = sum(ring, Vector()) / len(ring)
    points = [p - center for p in ring]
    rx, ry = max(abs(p.x) for p in points), max(abs(p.y) for p in points)
    print("Scope center", center, "projected radii", rx, ry)
    uv = [(0.5 + 0.5 * p.x / rx, 0.5 + 0.5 * p.y / ry) for p in points]
    faces = [(72, i, (i + 1) % 72) for i in range(72)]
    kit._mesh(
        "MFD_RADAR",
        points + [(0, 0, 0)],
        faces,
        kit._material("Scope", (0.004, 0.006, 0.008)),
        center,
        uv=uv + [(0.5, 0.5)],
    )
    forward.remove(glass)
    bpy.data.objects.remove(glass, do_unlink=True)
    colors = [(0.38, 0.012, 0.005), (0.46, 0.16, 0.01), (0.03, 0.09, 0.24), (0.025, 0.24, 0.05)]
    for index, suffix, color in zip((2, 4, 7, 11), schema.LEDS, colors):
        cell = bpy.data.objects[f"Annunciator cell.{index:03d}"]
        forward.remove(cell)
        cell.name = "LED_" + suffix
        cell.data.materials[0] = kit._material(cell.name + " lens", color, 0.12, 0.28, True)
        # Store the pivot at the lens center in the imported Y-up coordinates.
        center = sum((v.co for v in cell.data.vertices), Vector()) / len(cell.data.vertices)
        for v in cell.data.vertices:
            v.co -= center
        cell.location = center


def box(name, pos, size, mat, parent=None, r=0.004, normal=None):
    return kit._box(name, pos, size, mat, parent, r, normal, segments=1)


def switch_bank(side, p):
    center = Vector((side * 0.334, -0.457, -0.382))
    normal = Vector((-side * 0.22, 0.84, 0.55)).normalized()
    panel = box(
        "Switch cassette",
        center - 0.032 * normal,
        (0.205, 0.127, 0.046),
        p["Slate"],
        r=0.011,
        normal=normal,
    )
    box("Panel wedge", (0, 0, -0.062), (0.19, 0.12, 0.095), p["Charcoal"], panel, 0.012)
    box("Inset plate", (0, 0, 0.023), (0.188, 0.108, 0.006), p["Charcoal"], panel)
    for x in SIDES:
        for y in SIDES:
            kit._drum(
                "Captive screw",
                (0.087 * x, 0.046 * y, 0.027),
                0.004,
                0.003,
                p["Raw steel"],
                panel,
                6,
                (0, 0, 1),
                0,
            )
    labels = "AB MATCH NEAR RET PRI SEC CHAFF AUTO COM NAV CTR CFT".split()
    for k in range(6):
        i = k + (6 if side > 0 else 0)
        offset = panel.rotation_quaternion @ Vector(((k % 3 - 1) * 0.057, 0, 0.023 if k < 3 else -0.023))
        position = center + Vector((offset.x, offset.z, -offset.y))
        color = (
            (0.72, 0.055, 0.022)
            if i in (0, 6)
            else (0.75, 0.65, 0.46)
            if i >= 10
            else (0.87, 0.41, 0.085)
        )
        kit.create_cockpit_button(
            "BTN_" + schema.BUTTONS[i], labels[i], position, normal, STYLE, accent_rgb=color
        )


def controls(p):
    # Rail endpoints are grip centers. Both stops clear the canted switch bank.
    kit.create_throttle_assembly(STYLE, (-0.36, -0.398, -0.075), (-0.36, -0.398, -0.25))
    kit.create_flight_stick(STYLE)
    box("Stick plinth", (0, -0.759, -0.38), (0.145, 0.29, 0.155), p["Slate"], r=0.018)
    box("Boot flange", (0, -0.897, -0.38), (0.196, 0.035, 0.221), p["Gunmetal"], r=0.009)
    for side in SIDES:
        box("Hip console", (side * 0.37, -0.711, -0.108), (0.242, 0.412, 0.666), p["Slate"], r=0.024)
        box("Deck gasket", (side * 0.37, -0.510, -0.096), (0.227, 0.024, 0.59), p["Seal"])
        box("Arm deck", (side * 0.37, -0.501, -0.069), (0.219, 0.019, 0.515), p["Gunmetal"])
        switch_bank(side, p)
        box("Knee console", (side * 0.373, -0.658, -0.61), (0.332, 0.206, 0.353), p["Charcoal"], r=0.032)
        box("Wing return", (side * 0.395, -0.418, -0.785), (0.337, 0.142, 0.148), p["Slate"], r=0.018)
        # Extend the lower instrument stack down from the original wing decks.
        for name, x, y, z, w, h in (
            [
                ("STATUS", 0.271, -0.409, -0.636, 0.166, 0.105),
                ("COMMS", 0.459, -0.407, -0.58, 0.131, 0.09),
            ]
            if side < 0
            else [("TARGET", 0.344, -0.416, -0.606, 0.221, 0.139)]
        ):
            unit = kit.create_mfd_unit("MFD_" + name, (side * x, y, z), (w, h), True, STYLE)
            box("Display plinth", (0, 0, -0.106), (w + 0.015, h + 0.015, 0.134), p["Slate"], unit, 0.012)

        for z in (-0.32, -0.17, -0.02, 0.13):
            box("Deck lock", (side * 0.468, -0.482, z), (0.014, 0.008, 0.046), p["Charcoal"])
        box("Service trough", (side * 0.517, -0.471, -0.107), (0.067, 0.059, 0.54), p["Seal"])
        kit.create_cable_bundle(
            STYLE, [(side * 0.504, -0.439, -0.376 + i * 0.038) for i in range(14)], 0.006
        )
    # A guarded bank of knurled rotary selectors beside the starboard elbow.
    tray = box("Trim plate", (0.365, -0.481, -0.155), (0.156, 0.016, 0.255), p["Slate"])
    for i in range(3):
        z = -0.077 + i * 0.077
        kit._drum("Recess", (-0.019, 0.008, z), 0.031, 0.006, p["Seal"], tray)
        kit._drum("Trim", (-0.019, 0.02, z), 0.021, 0.025, p["Gunmetal"], tray, 12)
        box("Witness", (-0.019, 0.033, z - 0.01), (0.003, 0.002, 0.014), p["Raw steel"], tray, 0)
        for j in range(3):
            box(
                "Scale",
                (0.04, 0.009, z + 0.011 * (j - 1)),
                (0.027, 0.002, 0.005),
                p["Amber low" if i == j else "Seal"],
                tray,
                0,
            )


def tub(p):
    kit.create_pilot_seat(STYLE, (0, -0.66, 0.134))
    box("Footwell", (0, -0.95, -0.34), (1.24, 0.07, 1.80), p["Charcoal"])
    box("Firewall", (0, -0.648, -1.035), (1.17, 0.578, 0.211), p["Slate"], r=0.024)
    box("Knee bay", (0, -0.412, -0.872), (0.48, 0.117, 0.15), p["Charcoal"], r=0.017)
    for side in SIDES:
        pedal = box(
            "Rudder pedal",
            (side * 0.147, -0.772, -0.729),
            (0.123, 0.201, 0.032),
            p["Gunmetal"],
            r=0.011,
            normal=(0, 0.49, 1),
        )
        box("Actuator", (side * 0.147, -0.788, -0.845), (0.076, 0.078, 0.213), p["Charcoal"])
        for i in range(7):
            box("Tread", (0, 0.07 - i * 0.023, 0.016), (0.107, 0.011, 0.01), p["Seal"], pedal, 0.002)
        box("Heel stop", (0, -0.092, 0.028), (0.12, 0.015, 0.053), p["Raw steel"], pedal)
        for i in range(4):
            box(
                "Foot rail",
                (side * (0.095 + i * 0.034), -0.914, -0.628),
                (0.019, 0.009, 0.421),
                p["Gunmetal"],
            )


def sidewalls(p):
    for side in SIDES:
        kit.create_armored_side_bulkhead(
            side, STYLE, mats=p, z_front=-0.74, y_floor=-0.94, y_sill=-0.018
        )
        # Carry the flared shoulder down behind the vent pod to the footwell.
        # Its inboard edge stays outside the matched forward camera.
        kit._beam(
            "Cheek armor",
            (side * 0.59, -0.69, -0.58),
            (side * 0.813, -0.69, -1.15),
            0.127,
            0.50,
            p["Slate"],
        )
        box(
            "Firewall return",
            (side * 0.665, -0.69, -1.063),
            (0.30, 0.518, 0.136),
            p["Charcoal"],
            r=0.016,
        )
        box("Footwell flange", (side * 0.665, -0.951, -0.87), (0.31, 0.075, 0.59), p["Slate"])
        kit._sweep(
            "Pod coaming",
            [
                (side * 0.611, -0.292, -0.58),
                (side * 0.694, -0.349, -0.72),
                (side * 0.755, -0.443, -0.92),
                (side * 0.814, -0.496, -1.12),
            ],
            0.116,
            0.142,
            p["Gunmetal"],
            (0, 1, 0),
        )
        # Bridge the sill and coaming with a raked, stepped knee.
        kit._beam(
            "Bow foundation",
            (side * 0.658, -0.174, -0.597),
            (side * 0.851, -0.174, -0.812),
            0.128,
            0.446,
            p["Charcoal"],
        )
        kit._beam(
            "Shoulder fillet",
            (side * 0.643, -0.022, -0.59),
            (side * 0.84, -0.286, -0.805),
            0.121,
            0.109,
            p["Gunmetal"],
        )

    # Direct UVs keep the kit placards legible independently of wall atlas density.
    for obj in meshes():
        if obj.name.startswith("Sill placard"):
            label = "CANOPY LOCK" if obj.location.x < 0 else "O2 / BUS"
            mat = kit._legend(label, (0.64, 0.38, 0.14))
            tex = next(n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE")
            if tex.size[0] > 2048:
                tex.scale(2048, round(2048 * tex.size[1] / tex.size[0]))
                tex.pack()
            obj.data.materials[0] = mat
            for face in obj.data.polygons:
                for j in face.loop_indices:
                    x, y, _ = obj.data.vertices[obj.data.loops[j].vertex_index].co
                    obj.data.uv_layers.active.data[j].uv = (
                        (0.5 + x / 0.214, 0.5 + y / 0.036) if face.normal.z > 0.99 else (0, 0)
                    )


def canopy(p):
    glass = kit._glazing()

    def pane(a, b):
        n = len(a)
        kit._mesh("CANOPY_GLAZING", a + b, [(i, i + 1, i + 1 + n, i + n) for i in range(n - 1)], glass)

    spine = [
        (0, 0.504, -0.956),
        (0, 0.551, -0.56),
        (0, 0.566, -0.31),
        (0, 0.566, 0.20),
        (0, 0.54, 0.515),
    ]
    kit._sweep("Dorsal beam", spine, 0.169, 0.081, p["Gunmetal"], (1, 0, 0))
    kit._sweep(
        "Spine recess", [(x, y - 0.042, z) for x, y, z in spine], 0.116, 0.017, p["Well"], (1, 0, 0)
    )
    for i in range(10):
        box("Cooling vane", (0, 0.512, -0.303 + i * 0.052), (0.112, 0.024, 0.028), p["Slate"], r=0.006)
    for side in SIDES:

        def path(points):
            return [(side * x, y, z) for x, y, z in points]

        # The inner gasket lies clear of the 38.49 degree vertical camera.
        # The deep outer flange masks both 95 and 108 degree runtime cylinders.
        arch = path(
            [
                (0, 0.466, -0.957),
                (0.192, 0.466, -0.957),
                (0.421, 0.452, -0.916),
                (0.562, 0.425, -0.839),
                (0.666, 0.381, -0.694),
            ]
        )
        kit._sweep("Visor casting", arch, 0.186, 0.110, p["Slate"], (0, 1, 0))
        for name, drop, width, depth, key in (
            ("Eyebrow seal", 0.096, 0.022, 0.088, "Seal"),
            ("Visor flange", 0.058, 0.046, 0.138, "Gunmetal"),
            ("Roof seal", -0.086, 0.036, 0.119, "Charcoal"),
        ):
            kit._sweep(name, [(x, y - drop, z) for x, y, z in arch], width, depth, p[key], (0, 1, 0))
        # Follow the wider projection up and around the quarter-light.
        # Overlap the casting at the shoulder so parallax cannot uncover a corner.
        crown = path(
            [(0.965 * sin(radians(a)), 0.511, -0.965 * cos(radians(a))) for a in range(0, 61, 5)]
        )
        kit._sweep("Crown return", crown, 0.168, 0.098, p["Gunmetal"], (0, 1, 0))
        kit._sweep(
            "Skylight seal", [(x, y + 0.074, z) for x, y, z in crown], 0.032, 0.114, p["Seal"], (0, 1, 0)
        )
        kit._sweep(
            "Quarter casting",
            path(
                [
                    (0.735, -0.108, -0.566),
                    (0.765, 0.173, -0.575),
                    (0.758, 0.411, -0.574),
                    (0.725, 0.51, -0.616),
                ]
            ),
            0.196,
            0.119,
            p["Charcoal"],
            (side * 0.6, 0, 0.8),
        )
        for x, y, z in ((0.142, 0.367, -0.935), (0.52, 0.355, -0.889)):
            box("Visor saddle", (side * x, y, z), (0.095, 0.055, 0.091), p["Gunmetal"], r=0.009)
        bow = path(
            [
                (0.701, -0.285, -0.632),
                (0.692, 0.066, -0.632),
                (0.687, 0.224, -0.632),
                (0.673, 0.316, -0.643),
                (0.639, 0.405, -0.705),
            ]
        )
        across = (side, 0, 1)
        kit._sweep("A pillar", bow, 0.164, 0.107, p["Slate"], across)
        for name, offset, width, depth, key in (
            ("Windshield bead", -0.05, 0.024, 0.118, "Seal"),
            ("Bow reinforcement", -0.027, 0.046, 0.145, "Gunmetal"),
            ("Bow channel", 0.013, 0.046, 0.118, "Charcoal"),
            ("Quarter seal", 0.052, 0.026, 0.121, "Seal"),
        ):
            kit._sweep(
                name,
                [(x + side * offset, y, z + offset) for x, y, z in bow],
                width,
                depth,
                p[key],
                across,
            )
        for y in (-0.079, 0.086, 0.203, 0.302):
            kit._drum(
                "Bow fastener",
                (side * 0.659 - 0.058 * y, y, -0.579),
                0.011,
                0.013,
                p["Raw steel"],
                n=6,
                axis=(-side, 0, 1),
                rim=0.001,
            )

        rail = path(
            [
                (0.553, 0.457, -0.859),
                (0.423, 0.515, -0.56),
                (0.373, 0.531, -0.31),
                (0.373, 0.531, 0.20),
                (0.39, 0.498, 0.515),
            ]
        )
        kit._sweep("Roof longeron", rail, 0.085, 0.084, p["Gunmetal"], (1, 0, 0))
        kit._sweep(
            "Roof bead",
            [(x - side * 0.04, y - 0.025, z) for x, y, z in rail],
            0.024,
            0.031,
            p["Seal"],
            (1, 0, 0),
        )
        for x, y, z in rail[1:4]:
            box("Rail joint", (x, y, z), (0.11, 0.103, 0.086), p["Slate"], r=0.013)
            kit._drum("Rail bolt", (x, y - 0.052, z), 0.011, 0.009, p["Raw steel"], n=6)
        quarter = path(
            [
                (0.58, -0.02, 0.33),
                (0.58, 0.094, 0.33),
                (0.556, 0.24, 0.311),
                (0.51, 0.35, 0.284),
                (0.456, 0.448, 0.245),
                (0.373, 0.531, 0.20),
            ]
        )
        kit._sweep("Quarter arch", quarter, 0.083, 0.079, p["Gunmetal"], (0, 0, 1))
        kit._sweep(
            "Roof hoop",
            [rail[3], (side * 0.22, 0.56, 0.20), spine[3]],
            0.086,
            0.073,
            p["Slate"],
            (0, 0, 1),
        )
        pane(quarter, [(x, y, 0.52) for x, y, z in quarter])
        pane(bow + [rail[0]], quarter)
        pane(rail[:2], [rail[3], rail[2]])
        pane(rail[1:], spine[1:])
        pane(
            [(x, y + 0.069, z) for x, y, z in arch[:4]],
            [Vector(spine[1]).lerp(Vector(rail[1]), i / 3) for i in range(4)],
        )


def aft(p):
    kit.create_rear_pressure_bulkhead(STYLE, mats=p, y_floor=-0.94)
    for side in SIDES:
        for i in range(3):
            box(
                "Restraint stripe",
                (side * 0.168, 0.087 + i * 0.009, 0.235),
                (0.031, 0.004, 0.004),
                p["Amber low"],
                r=0.001,
            )
        box("Headrest cheek", (side * 0.17, 0.013, 0.298), (0.055, 0.245, 0.124), p["Gunmetal"], r=0.019)
        for y in (-0.049, 0.057):
            kit._drum(
                "Cage stud", (side * 0.168, y, 0.233), 0.009, 0.01, p["Raw steel"], n=6, axis=(0, 0, 1)
            )


def meshes():
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def merge_static(group, label):
    """Collapse draw calls only after the object-space materials are baked."""
    # Keep the animation chain and every named child outside the join.
    keep = set()
    for obj in bpy.context.scene.objects:
        if obj.name.startswith(("STICK_", "THROTTLE_", "BTN_", "MFD_")):
            keep.update(obj.children_recursive)
            while obj:
                keep.add(obj)
                obj = obj.parent
    pieces = [obj for obj in group if obj not in keep]
    if not pieces:
        return
    bpy.ops.object.select_all(action="DESELECT")
    worlds = [obj.matrix_world.copy() for obj in pieces]
    for obj, world in zip(pieces, worlds):
        obj.parent = None
        obj.matrix_world = world
        obj.select_set(True)
    bpy.context.view_layer.objects.active = pieces[0]
    bpy.context.view_layer.update()
    bpy.ops.object.join()
    pieces[0].name = label + " assembly"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "cockpits/dist/orion_vr.glb")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    output = args.output.resolve()
    repo = locate_remastered.find_remastered_root()
    if output.suffix.lower() != ".glb" or any(
        output.is_relative_to(base) for base in (repo, (ROOT.parent / "tachyon-remastered").resolve())
    ):
        parser.error("Choose a .glb file outside the Remastered checkout")
    source = repo / "assets/studies/cabin/r01/wide/source.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _, forward, _ = bake.import_remaster_cabin(
        source, bevel_segments=1, hero_bevel_segments=1, wrap_y_up_to_z_up=True
    )
    kit.create_seat_eye_anchor()
    aperture()
    instruments(forward)
    p = finishes.ensure_orion_palette()
    previous = set(meshes())
    controls(p)
    hardware = [o for o in meshes() if o not in previous and not o.name.startswith(("BTN_", "MFD_"))]
    previous = set(meshes())
    tub(p)
    shell = [o for o in meshes() if o not in previous]
    previous = set(meshes())
    sidewalls(p)
    canopy(p)
    aft(p)
    pressure = [
        o
        for o in meshes()
        if o not in previous and not o.name.startswith(("Sill placard", "CANOPY_GLAZING"))
    ]
    # Small machined bevels are subpixel at the seated viewpoint.
    for obj in hardware + shell + pressure:
        for mod in obj.modifiers:
            if mod.type == "BEVEL" and mod.width < 0.01:
                mod.segments = 1
    # Commit bevels on unbaked nodes before export.
    static = set(forward + hardware + shell + pressure)
    live = [o for o in meshes() if o not in static]
    bpy.ops.object.select_all(action="DESELECT")
    for obj in live:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = live[0]
    bpy.ops.object.convert(target="MESH")
    bake.configure_cycles_gpu(samples=32, prefer_optix=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="orion-") as tmp:
        for label, group in (
            ("forward", forward),
            ("controls", hardware),
            ("tub", shell),
            ("pressure", pressure),
        ):
            images = bake.bake_atlas_group(
                group,
                "orion_" + label + "_atlas",
                resolution=2048,
                samples=32,
                smart_uv_margin=0.001 if label == "forward" else 0.003,
                output_dir=tmp,
            )
            bake.verify_baked_textures(images)
            merge_static(group, label)
        bake.export_baked_glb(output)


if __name__ == "__main__":
    main()
