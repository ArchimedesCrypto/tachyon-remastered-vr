"""Build Archangel (GalSpan, ship 7) from its r01 cabin study with Blender 3.3 and Cycles.

blender -b -P cockpits/generators/archangel_vr.py -- [--output FILE]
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

STYLE = "galspan"
SIDES = (-1, 1)


def aperture():
    # Sample the clear opening at two-degree intervals. At the inner
    # hoop the flanges curl down while the shoulder rises under the glass.
    upper = (0.39,) * 7 + (0.34, 0.31, 0.267, 0.228, 0.175, 0.15, 0.15, 0.19, 0.28)
    lower = (0.235,) * 7 + (
        0.222,
        0.214,
        0.212,
        0.21,
        0.193,
        0.161,
        0.145,
        0.14,
        0.133,
        0.126,
        0.118,
        0.11,
        0.10,
        0.084,
        0.06,
        0.044,
    )
    vertices, uv, faces = [], [], []
    for angle in range(-48, 49, 2):
        a = radians(angle)
        u = abs(angle) // 2
        top = upper[u] if u < len(upper) else 0.385
        bottom = -lower[u] if u < len(lower) else -0.03
        for y in (bottom, top):
            vertices.append((1.005 * sin(a), y, -1.005 * cos(a)))
            uv.append((angle / 96 + 0.5, (y + 0.44) / 0.88))
        if angle > -48:
            j = len(vertices) - 2
            faces.append((j - 2, j, j + 1, j - 1))
    kit._mesh(
        "VIEWSCREEN_CURVED",
        vertices,
        faces,
        kit._material("Projection", (0.002, 0.002, 0.003)),
        uv=uv,
    )


def instruments(forward):
    # Keep the original phosphor blocks beneath the dynamic radar. Project
    # the glass outline just above the blocks, still recessed in the bezel.
    glass = bpy.data.objects["Scope glass"]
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
        center + Vector((0, 0, 0.00046)),
        uv=uv + [(0.5, 0.5)],
    )
    colors = [(0.38, 0.012, 0.005), (0.46, 0.16, 0.01), (0.03, 0.09, 0.24), (0.025, 0.24, 0.05)]
    for cell, suffix, color in zip(
        [o for o in forward if o.name.startswith("Pilot lamp")], schema.LEDS, colors
    ):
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
        p["Teal steel"],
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
                p["Pale steel"],
                panel,
                6,
                (0, 0, 1),
                0,
            )
    labels = "AB MATCH NEAR RET PRI SEC CHAFF AUTO COM NAV CTR CFT".split()
    for k in range(6):
        i = k + (6 if side > 0 else 0)
        offset = panel.rotation_quaternion @ Vector(
            ((k % 3 - 1) * 0.057, 0, 0.023 if k < 3 else -0.023)
        )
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
    kit.create_flight_stick(STYLE, (0.345, -0.515, -0.255), mount="sidestick")
    for side in SIDES:
        box(
            "Hip console",
            (side * 0.37, -0.711, -0.108),
            (0.242, 0.412, 0.666),
            p["Teal steel"],
            r=0.024,
        )
        box("Deck gasket", (side * 0.37, -0.510, -0.096), (0.227, 0.024, 0.59), p["Seal"])
        box("Arm deck", (side * 0.37, -0.501, -0.069), (0.219, 0.019, 0.515), p["Brushed teal"])
        switch_bank(side, p)
        box(
            "Knee console",
            (side * 0.405, -0.658, -0.61),
            (0.31, 0.30, 0.41),
            p["Teal dark"],
            r=0.032,
        )
        box(
            "Elbow rest",
            (side * 0.365, -0.48, 0.116),
            (0.178, 0.05, 0.182),
            p["Teal dark"],
            r=0.021,
        )
        for z in (-0.32, -0.17, -0.02, 0.13):
            box("Deck lock", (side * 0.468, -0.482, z), (0.014, 0.008, 0.046), p["Pale steel"])
        for i in range(6):
            box(
                "Trim key",
                (side * 0.439, -0.486, -0.318 + i * 0.048),
                (0.022, 0.014, 0.031),
                p["Blue key"],
            )
    # A shallow triptych below the plated step leaves the original switch
    # modules visible and keeps the target picture in the pilot's centerline.
    for name, x, z, w, h in [
        ("TARGET", 0, -0.769, 0.201, 0.126),
        ("STATUS", -0.228, -0.713, 0.157, 0.104),
        ("COMMS", 0.228, -0.713, 0.157, 0.104),
    ]:
        unit = kit.create_mfd_unit("MFD_" + name, (x, -0.392, z), (w, h), True, STYLE)
        box(
            "Display plinth",
            (0, 0, -0.102),
            (w + 0.024, h + 0.02, 0.125),
            p["Teal steel"],
            unit,
            0.014,
        )
        box(
            "Bezel inlay",
            (0, -h / 2 - 0.019, 0.001),
            (w + 0.013, 0.004, 0.01),
            p["Pale steel"],
            unit,
            0.001,
        )


def tub(p):
    kit.create_pilot_seat(STYLE, (0, -0.66, 0.134))
    box("Footwell", (0, -0.95, -0.45), (1.38, 0.07, 2.04), p["Teal dark"])
    box("Firewall", (0, -0.672, -1.435), (1.38, 0.565, 0.095), p["Teal steel"], r=0.015)
    box("Knee bay", (0, -0.55, -1.11), (0.68, 0.22, 0.56), p["Teal dark"], r=0.024)
    for side in SIDES:
        pedal = box(
            "Rudder pedal",
            (side * 0.147, -0.772, -0.729),
            (0.123, 0.201, 0.032),
            p["Rubbed teal"],
            r=0.011,
            normal=(0, 0.49, 1),
        )
        box("Actuator", (side * 0.147, -0.788, -0.845), (0.076, 0.078, 0.213), p["Charcoal"])
        for i in range(7):
            box(
                "Tread", (0, 0.07 - i * 0.023, 0.016), (0.107, 0.011, 0.01), p["Seal"], pedal, 0.002
            )
        box("Heel stop", (0, -0.092, 0.028), (0.12, 0.015, 0.053), p["Pale steel"], pedal)
        for i in range(4):
            box(
                "Foot rail",
                (side * (0.095 + i * 0.034), -0.914, -0.628),
                (0.019, 0.009, 0.421),
                p["Rubbed teal"],
            )


def insignia(p, pos, normal, size):
    # The emblem and type have their own UVs. Keep them independent of
    # the much lower texel density of the surrounding structural panels.
    plate = box(
        "Insignia surround",
        pos,
        (size * 1.31, size * 1.31, 0.018),
        p["Rubbed teal"],
        r=0.008,
        normal=normal,
    )
    kit._quad(
        "GalSpan crown",
        (0, 0.091 * size, 0.010),
        size,
        size,
        finishes.create_faction_emblem_material("galspan"),
        plate,
    )
    mat = kit._legend("GALSPAN / ARCHANGEL", (0.75, 0.74, 0.60))
    tex = next(n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE")
    if tex.size[0] > 2048:
        tex.scale(2048, round(2048 * tex.size[1] / tex.size[0]))
        tex.pack()
    kit._quad("GalSpan stencil", (0, -0.51 * size, 0.010), 1.21 * size, 0.151 * size, mat, plate)


def sidewalls(p):
    for side in SIDES:
        kit.create_armored_side_bulkhead(
            side, STYLE, mats=p, z_front=-0.773, y_floor=-0.94, y_sill=-0.006
        )
        inward = (-side, 0, 0)
        box(
            "Registry bay",
            (side * 0.551, -0.151, -0.397),
            (0.066, 0.246, 0.206),
            p["Teal dark"],
            r=0.016,
        )
        insignia(p, (side * 0.512, -0.148, -0.397), inward, 0.146)
        # Full-depth returns behind the foreshortened study console ends.
        armor = box(
            "Forward armor",
            (side * 0.643, -0.562, -1.034),
            (0.09, 0.772, 0.855),
            p["Teal steel"],
            r=0.013,
        )
        shoulder = box(
            "Console shoulder",
            (side * 0.478, -0.352, -1.055),
            (0.334, 0.22, 0.76),
            p["Teal dark"],
            r=0.018,
        )
        # Follow the r01 rail between the outer corner and the scope.
        # Its projected drop is (425 - 240) / 686.21, easing 0.12 m
        # per metre outboard. Keep the floor edge level.
        for panel in (armor, shoulder):
            for vertex in panel.data.vertices:
                if vertex.co.z > 0:
                    x, depth, height = panel.location + vertex.co
                    sill = -0.278 * depth + 0.12 * abs(x) - 0.012
                    vertex.co.z += min(0, sill - height)
            panel.data.update()
        path = [
            (side * x, y, z)
            for x, y, z in [
                (0.377, -0.218, -0.642),
                (0.5, -0.187, -0.607),
                (0.602, -0.123, -0.586),
                (0.661, -0.035, -0.569),
            ]
        ]
        kit._sweep("Raised shoulder", path, 0.121, 0.121, p["Teal steel"], (0, 0, 1))
        kit._sweep(
            "Shoulder seal",
            [(x, y + 0.048, z) for x, y, z in path],
            0.126,
            0.036,
            p["Seal"],
            (0, 0, 1),
        )
        box(
            "Bow footing",
            (side * 0.538, -0.328, -0.677),
            (0.315, 0.318, 0.146),
            p["Brushed teal"],
            r=0.016,
        )
        kit._beam(
            "Flange support",
            (side * 0.563, -0.257, -0.922),
            (side * 0.658, -0.168, -0.628),
            0.116,
            0.112,
            p["Rubbed teal"],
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
        kit._mesh(
            "CANOPY_GLAZING", a + b, [(i, i + 1, i + 1 + n, i + n) for i in range(n - 1)], glass
        )

    # The outer header follows the projection cylinder. A chamfered lip
    # carries its weight down to each shoulder outside the traced hoop.
    arc = [(0.94 * sin(radians(a)), 0.457, -0.94 * cos(radians(a))) for a in range(-56, 57, 4)]
    for name, drop, w, d, key in [
        ("Header", 0, 0.198, 0.104, "Teal steel"),
        ("Compression seal", 0.099, 0.021, 0.11, "Seal"),
        ("Header step", 0.069, 0.041, 0.122, "Rubbed teal"),
        ("Crown bead", -0.079, 0.032, 0.116, "Teal dark"),
    ]:
        kit._sweep(name, [(x, y - drop, z) for x, y, z in arc], w, d, p[key], (0, 1, 0))
    spine = [
        (0, 0.492, -0.924),
        (0, 0.544, -0.61),
        (0, 0.564, -0.315),
        (0, 0.564, 0.20),
        (0, 0.54, 0.52),
    ]
    kit._sweep("Dorsal beam", spine, 0.188, 0.087, p["Teal steel"], (1, 0, 0))
    kit._sweep(
        "Spine channel",
        [(x, y - 0.044, z) for x, y, z in spine],
        0.132,
        0.013,
        p["Seal"],
        (1, 0, 0),
    )
    for i in range(10):
        box(
            "Vent vane",
            (0, 0.511, -0.306 + i * 0.052),
            (0.127, 0.022, 0.03),
            p["Brushed teal"],
            r=0.006,
        )
    box(
        "Crown saddle",
        (0, 0.444, -0.83),
        (0.222, 0.132, 0.158),
        p["Teal dark"],
        r=0.023,
        normal=(0, -0.5, 1),
    )
    insignia(p, (0, 0.407, -0.758), (0, -0.5, 1), 0.113)
    for side in SIDES:

        def path(points):
            return [(side * x, y, z) for x, y, z in points]

        bow = path(
            [
                (0.64, -0.21, -0.634),
                (0.684, 0.018, -0.60),
                (0.704, 0.184, -0.594),
                (0.708, 0.335, -0.592),
                (0.696, 0.47, -0.594),
                (0.65, 0.506, -0.661),
            ]
        )
        for name, offset, w, d, key in [
            ("Quarter pillar", 0, 0.20, 0.114, "Teal steel"),
            ("Windshield gasket", -0.071, 0.022, 0.121, "Seal"),
            ("Inboard lip", -0.049, 0.04, 0.133, "Rubbed teal"),
            ("Quarter channel", 0.003, 0.076, 0.123, "Teal dark"),
            ("Outer lip", 0.044, 0.026, 0.129, "Brushed teal"),
            ("Glass gasket", 0.067, 0.021, 0.116, "Seal"),
        ]:
            kit._sweep(
                name,
                [(x + side * offset, y, z + offset) for x, y, z in bow],
                w,
                d,
                p[key],
                (side, 0, 1),
            )
        for x, y, z in bow[1:5]:
            kit._drum(
                "Quarter stud",
                (x - side * 0.044, y, z + 0.044),
                0.01,
                0.012,
                p["Pale steel"],
                n=6,
                axis=(-side, 0, 1),
                rim=0,
            )
        rail = path(
            [
                (0.566, 0.49, -0.754),
                (0.44, 0.518, -0.61),
                (0.373, 0.532, -0.315),
                (0.373, 0.532, 0.20),
                (0.39, 0.492, 0.52),
            ]
        )
        kit._sweep("Roof longeron", rail, 0.086, 0.089, p["Teal steel"], (1, 0, 0))
        for sign in SIDES:
            kit._sweep(
                "Rail bead",
                [(x + sign * 0.036, y - 0.026, z) for x, y, z in rail],
                0.017,
                0.033,
                p["Rubbed teal"],
                (1, 0, 0),
            )
        for x, y, z in rail[1:4]:
            box("Knuckle", (x, y, z), (0.105, 0.105, 0.084), p["Brushed teal"], r=0.013)
            kit._drum("Rail bolt", (x, y - 0.054, z), 0.012, 0.009, p["Pale steel"], n=6, rim=0)
        quarter = path(
            [
                (0.58, 0.0, 0.33),
                (0.58, 0.094, 0.33),
                (0.556, 0.24, 0.311),
                (0.51, 0.35, 0.284),
                (0.456, 0.448, 0.245),
                (0.373, 0.532, 0.20),
            ]
        )
        arch = quarter + [(side * 0.22, 0.559, 0.20), spine[3]]
        kit._sweep("Quarter arch", arch, 0.088, 0.073, p["Teal steel"], (0, 0, 1))
        kit._sweep(
            "Arch gasket",
            [(x, y, z - 0.04) for x, y, z in arch],
            0.018,
            0.072,
            p["Seal"],
            (0, 0, 1),
        )
        pane(quarter, [(x, y, 0.52) for x, y, z in quarter])
        pane(bow[1:] + [rail[0]], quarter)
        pane(rail[:2], [rail[3], rail[2]])
        pane(rail, spine)
        pane(
            [(x, 0.50, z) for x, y, z in arc[14::side][:11]],
            [Vector(spine[0]).lerp(Vector(rail[0]), i / 10) for i in range(11)],
        )


def aft(p):
    kit.create_rear_pressure_bulkhead(STYLE, mats=p, y_floor=-0.94)
    # The hatch carries the ship number above the ejection rails.
    box("Hatch data plate", (0, 0.289, 0.401), (0.31, 0.084, 0.022), p["Teal steel"], r=0.009)
    stencil = kit._quad(
        "GalSpan registry",
        (0, 0.289, 0.389),
        0.262,
        0.050,
        kit._legend("GS / 07", (0.59, 0.64, 0.60)),
    )
    kit.place_gltf(stencil, (0, 0.289, 0.389), normal_dir=(0, 0, -1))
    for side in SIDES:
        cylinder = (side * 0.366, -0.018, 0.309)
        box("Bottle label seat", cylinder, (0.103, 0.055, 0.015), p["Teal dark"], r=0.006)
        pos = (cylinder[0], cylinder[1], 0.300)
        tag = kit._quad("GalSpan oxygen", pos, 0.077, 0.038, kit._legend("O2", (0.61, 0.72, 0.84)))
        kit.place_gltf(tag, pos, normal_dir=(0, 0, -1))
        for i in range(3):
            box(
                "Restraint stripe",
                (side * 0.168, 0.087 + i * 0.009, 0.235),
                (0.031, 0.004, 0.004),
                p["Amber low"],
                r=0.001,
            )
        box(
            "Headrest cheek",
            (side * 0.17, 0.013, 0.298),
            (0.055, 0.245, 0.124),
            p["Rubbed teal"],
            r=0.019,
        )
        for y in (-0.049, 0.057):
            kit._drum(
                "Cage stud",
                (side * 0.168, y, 0.233),
                0.009,
                0.01,
                p["Pale steel"],
                n=6,
                axis=(0, 0, 1),
            )


def meshes():
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def merge_static(group, label):
    """Collapse draw calls only after the object-space materials are baked."""
    # Keep the animation chain and every named child outside the join.
    keep = set()
    for obj in bpy.context.scene.objects:
        if obj.name.startswith(("STICK_", "THROTTLE_", "BTN_", "MFD_", "GalSpan ")):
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
    parser.add_argument("--output", type=Path, default=ROOT / "cockpits/dist/archangel_vr.glb")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    output = args.output.resolve()
    repo = locate_remastered.find_remastered_root()
    if output.suffix.lower() != ".glb" or any(
        output.is_relative_to(base)
        for base in (repo, (ROOT.parent / "tachyon-remastered").resolve())
    ):
        parser.error("Choose a .glb file outside the Remastered checkout")
    source = repo / "assets/studies/archangel/r01/cabin/source.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _, forward, _ = bake.import_remaster_cabin(
        source, bevel_segments=1, hero_bevel_segments=1, wrap_y_up_to_z_up=True
    )
    # Preserve each imported part. Submillimeter bevels on the lamps,
    # stud heads and trim add tens of thousands of subpixel triangles.
    for obj in forward:
        if obj.name.startswith(
            (
                "Stud",
                "Lamp segment",
                "Keystone",
                "Flange step",
                "Outer flange",
                "Fold bead",
                "Lip bead",
                "Console screw",
                "Switch cap",
                "Key cap",
            )
        ):
            for mod in list(obj.modifiers):
                if mod.type == "BEVEL":
                    obj.modifiers.remove(mod)
    kit.create_seat_eye_anchor()
    aperture()
    instruments(forward)
    p = finishes.ensure_galspan_palette()
    p.update(
        {
            "Slate": p["Teal steel"],
            "Gunmetal": p["Rubbed teal"],
            "Charcoal": p["Teal dark"],
            "Raw steel": p["Pale steel"],
        }
    )
    previous = set(meshes())
    controls(p)
    hardware = [
        o for o in meshes() if o not in previous and not o.name.startswith(("BTN_", "MFD_"))
    ]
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
        if o not in previous
        and not o.name.startswith(("Sill placard", "CANOPY_GLAZING", "GalSpan "))
    ]
    # Small machined bevels are subpixel at the seated viewpoint.
    for obj in hardware + shell + pressure:
        for mod in obj.modifiers:
            if mod.type == "BEVEL":
                mod.segments = 1
    # Commit bevels on unbaked nodes before export.
    static = set(forward + hardware + shell + pressure)
    live = [o for o in meshes() if o not in static]
    bpy.ops.object.select_all(action="DESELECT")
    for obj in live:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = live[0]
    bpy.ops.object.convert(target="MESH")
    print(
        "Triangle counts",
        [bake._triangles(g) for g in (forward, hardware, shell, pressure, live)],
        flush=True,
    )
    bake.configure_cycles_gpu(samples=32, prefer_optix=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="archangel-") as tmp:
        for label, group in (
            ("forward", forward),
            ("controls", hardware),
            ("tub", shell),
            ("pressure", pressure),
        ):
            images = bake.bake_atlas_group(
                group,
                "archangel_" + label + "_atlas",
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
