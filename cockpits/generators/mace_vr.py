"""Build Mace from the Mace 44 cabin study with Blender 3.3 and Cycles.

blender -b -P cockpits/generators/mace_vr.py -- [--output FILE]
Positions and dimensions below are glTF metres (+Y up, -Z forward).
"""

import argparse
from math import atan, cos, sin, radians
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

STYLE = "bora"
SIDES = (-1, 1)


def aperture():
    # Trace the three clear panes in the original 686.21-pixel focal plane.
    # Project the strips radially so the V-struts and shoulders remain outside
    # the active image. The two outboard lights terminate in the 95-degree bow.
    vertices, uv, faces = [], [], []

    def pane(rows, segments):
        for j, (y, left, right) in enumerate(rows):
            for i in range(segments + 1):
                a = atan((left + (right - left) * i / segments) / 686.21)
                h = y * cos(a) / 686.21
                vertices.append((1.25 * sin(a), 1.25 * h, -1.25 * cos(a)))
                uv.append((0.5 + a / radians(95), 0.5 + h / 0.88))
                if i and j:
                    n = len(vertices) - 1
                    faces.append((n - segments - 2, n - segments - 1, n, n - 1))

    pane([(-101, -37, 37), (0, -94, 94), (215, -215, 215)], 6)
    for s in SIDES:

        def mirrored(rows):
            return [(y, *sorted((s * left, s * right))) for y, left, right in rows]

        pane(
            mirrored(
                [
                    (-156, 90, 142),
                    (-135, 78, 176),
                    (-115, 75, 219),
                    (-76, 99, 354),
                    (0, 156, 337),
                    (163, 275, 279),
                ]
            ),
            3,
        )
        pane(mirrored([(-62, 508, 748), (0, 490, 748), (285, 490, 748)]), 3)
    kit._mesh(
        "VIEWSCREEN_CURVED",
        vertices,
        faces,
        kit._material("Projection", (0.002, 0.002, 0.003)),
        uv=uv,
    )


def instruments(forward):
    # Trace the front cap. Leave the original etched marks under the
    # dynamic face, recessed below the raised bezel.
    glass = bpy.data.objects["Phosphor tube"]
    face = max(glass.data.polygons, key=lambda f: f.area * f.normal.z)
    ring = [glass.matrix_local @ glass.data.vertices[i].co for i in face.vertices]
    center = sum(ring, Vector()) / len(ring)
    points = [v - center for v in ring]
    rx, ry = max(abs(v.x) for v in points), max(abs(v.y) for v in points)
    uv = [(0.5 + 0.5 * v.x / rx, 0.5 + 0.5 * v.y / ry) for v in points]
    n = len(points)
    kit._mesh(
        "MFD_RADAR",
        points + [(0, 0, 0)],
        [(n, i, (i + 1) % n) for i in range(n)],
        kit._material("Scope", (0.004, 0.006, 0.008)),
        center + face.normal * 0.0007,
        uv=uv + [(0.5, 0.5)],
    )
    colors = [
        (0.38, 0.012, 0.005),
        (0.46, 0.16, 0.01),
        (0.53, 0.25, 0.015),
        (0.025, 0.24, 0.05),
    ]
    for index, suffix, color in zip(range(4), schema.LEDS, colors):
        cell = bpy.data.objects["Pilot lamp" + (f".{index:03d}" if index else "")]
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
    kit.create_flight_stick(STYLE, mount="center")
    box("Stick plinth", (0, -0.759, -0.38), (0.145, 0.29, 0.155), p["Slate"], r=0.018)
    box("Boot flange", (0, -0.897, -0.38), (0.196, 0.035, 0.221), p["Gunmetal"], r=0.009)
    for side in SIDES:
        box(
            "Hip console", (side * 0.37, -0.711, -0.108), (0.242, 0.412, 0.666), p["Slate"], r=0.024
        )
        box("Deck gasket", (side * 0.37, -0.510, -0.096), (0.227, 0.024, 0.59), p["Seal"])
        box("Arm deck", (side * 0.37, -0.501, -0.069), (0.219, 0.019, 0.515), p["Gunmetal"])
        switch_bank(side, p)
        box(
            "Knee console",
            (side * 0.373, -0.658, -0.61),
            (0.332, 0.206, 0.353),
            p["Charcoal"],
            r=0.032,
        )
        box(
            "Wing return",
            (side * 0.395, -0.418, -0.785),
            (0.337, 0.142, 0.148),
            p["Slate"],
            r=0.018,
        )
        # Extend the lower instrument stack down from the original wing decks.
        for name, x, y, z, w, h in (
            [
                ("STATUS", 0.271, -0.409, -0.636, 0.166, 0.105),
                ("COMMS", 0.454, -0.449, -0.559, 0.119, 0.09),
            ]
            if side < 0
            else [("TARGET", 0.339, -0.435, -0.606, 0.221, 0.139)]
        ):
            unit = kit.create_mfd_unit("MFD_" + name, (side * x, y, z), (w, h), True, STYLE)
            box(
                "Display plinth",
                (0, 0, -0.106),
                (w + 0.015, h + 0.015, 0.134),
                p["Slate"],
                unit,
                0.012,
            )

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
    box("Knee bay", (0, -0.451, -0.899), (0.48, 0.185, 0.15), p["Charcoal"], r=0.017)
    column = box(
        "Plotter pedestal",
        (0, -0.462, -0.805),
        (0.253, 0.236, 0.178),
        p["Hide"],
        r=0.021,
        normal=(0, 0.46, 1),
    )
    box("Column gasket", (0, 0, 0.09), (0.217, 0.214, 0.014), p["Seal"], column)
    box("Column access", (0, 0, 0.10), (0.204, 0.201, 0.014), p["Hide dark"], column)
    box("Column stripe", (0, 0.076, 0.108), (0.159, 0.024, 0.004), p["Hazard"], column)
    for i in range(6):
        box(
            "Plotter exhaust",
            (0, 0.042 - i * 0.022, 0.109),
            (0.156, 0.012, 0.013),
            p["Panel"],
            column,
        )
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
            box(
                "Tread", (0, 0.07 - i * 0.023, 0.016), (0.107, 0.011, 0.01), p["Seal"], pedal, 0.002
            )
        box("Heel stop", (0, -0.092, 0.028), (0.12, 0.015, 0.053), p["Raw steel"], pedal)
        for i in range(4):
            box(
                "Foot rail",
                (side * (0.095 + i * 0.034), -0.914, -0.628),
                (0.019, 0.009, 0.421),
                p["Gunmetal"],
            )


def stencil(parent, label, pos, width, height):
    mat = kit._legend(label, (0.82, 0.59, 0.30))
    image = next(n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE")
    if image.size[0] > 2048:
        image.scale(2048, round(2048 * image.size[1] / image.size[0]))
        image.pack()
    kit._quad("Placard " + label, pos, width, height, mat, parent)


def insignia(p, pos, normal):
    carrier = box(
        "Badge carrier",
        pos,
        (0.188, 0.157, 0.027),
        p["Oxide"],
        r=0.012,
        normal=normal,
    )
    box("Badge rebate", (0, 0, 0.013), (0.173, 0.145, 0.008), p["Channel"], carrier)
    kit._quad(
        "Placard Bora",
        (0, 0.014, 0.018),
        0.111,
        0.111,
        finishes.create_faction_emblem_material("bora"),
        carrier,
    )
    stencil(carrier, "BORA / MACE", (0, -0.055, 0.018), 0.158, 0.021)
    for s in SIDES:
        for h in (-0.028, 0.053):
            kit._drum(
                "Badge stud",
                (s * 0.071, h, 0.018),
                0.005,
                0.004,
                p["Trim"],
                carrier,
                6,
                (0, 0, 1),
                0,
            )


def sidewalls(p):
    for s in SIDES:
        kit.create_armored_side_bulkhead(
            s, STYLE, mats=p, z_front=-0.68, y_floor=-0.94, y_sill=-0.035
        )
        insignia(p, (s * 0.516, -0.158, 0.271), (-s, 0, 0))
        box(
            "Badge socket",
            (s * 0.554, -0.158, 0.271),
            (0.058, 0.175, 0.207),
            p["Hide dark"],
            r=0.012,
        )
        box("Safety band", (s * 0.520, -0.070, -0.369), (0.016, 0.035, 0.153), p["Hazard"])
        box("Lock warning", (s * 0.419, -0.058, -0.15), (0.006, 0.031, 0.062), p["Guard red"])
        box(
            "Shoulder reinforcement",
            (s * 0.556, -0.228, -0.439),
            (0.072, 0.357, 0.167),
            p["Hide dark"],
            r=0.016,
        )
        # The imported bench ends at z=-0.35. Fill behind it, right down to
        # the footwell, without extending a wall through the triangular glass.
        box("Bench return", (s * 0.603, -0.597, -0.806), (0.068, 0.648, 0.674), p["Panel"], r=0.015)
        box(
            "Under sill",
            (s * 0.461, -0.167, -0.504),
            (0.251, 0.109, 0.109),
            p["Hide dark"],
            r=0.012,
        )
        box("Knee liner", (s * 0.582, -0.718, -0.778), (0.096, 0.414, 0.579), p["Hide dark"])
        kit._beam(
            "Quarter sill",
            (s * 0.307, -0.131, -0.46),
            (s * 0.566, -0.036, -0.445),
            0.075,
            0.094,
            p["Hide"],
        )
        kit._beam(
            "Quarter bead",
            (s * 0.312, -0.098, -0.459),
            (s * 0.559, -0.005, -0.445),
            0.085,
            0.034,
            p["Seal"],
        )

    for obj in meshes():
        if obj.name.startswith("Sill placard"):
            label = "CANOPY LOCK" if obj.location.x < 0 else "O2 / BUS"
            obj.data.materials[0] = p["Panel"]
            plate = kit._object("Sill lettering", None, (0, 0, 0), obj)
            plate.rotation_euler.x = -radians(90)
            stencil(plate, label, (0, 0, 0.0035), 0.21, 0.033)


def canopy(p):
    glass = kit._glazing()

    def pane(a, b):
        n = len(a)
        kit._mesh(
            "CANOPY_GLAZING", a + b, [(i, i + 1, i + 1 + n, i + n) for i in range(n - 1)], glass
        )

    # Broad cast lintel behind the original shallow hazard beam.
    box("Header casting", (0, 0.241, -0.501), (0.484, 0.120, 0.068), p["Hide dark"], r=0.012)
    box("Header seal", (0, 0.184, -0.533), (0.454, 0.018, 0.024), p["Seal"])
    insignia(p, (0, 0.268, -0.440), (0, -0.5, 1))
    spine = [
        (0, 0.342, -0.854),
        (0, 0.285, -0.485),
        (0, 0.497, -0.238),
        (0, 0.541, -0.065),
        (0, 0.541, 0.302),
        (0, 0.506, 0.524),
    ]
    kit._sweep("Dorsal beam", spine, 0.169, 0.085, p["Hide"], (1, 0, 0))
    kit._sweep(
        "Spine recess",
        [(x, y - 0.043, z) for x, y, z in spine[2:]],
        0.119,
        0.014,
        p["Channel"],
        (1, 0, 0),
    )
    for i in range(9):
        box(
            "Cooling fin", (0, 0.488, -0.046 + i * 0.041), (0.107, 0.026, 0.021), p["Trim"], r=0.004
        )
    for s in SIDES:
        arch = [
            (s * 0.175, 0.238, -0.49),
            (s * 0.315, 0.247, -0.459),
            (s * 0.495, 0.296, -0.449),
            (s * 0.578, 0.308, -0.427),
        ]
        kit._sweep("Brow", arch, 0.145, 0.108, p["Hide"], (0, 1, 0))
        kit._sweep(
            "Brow gasket",
            [(x, y - 0.066, z) for x, y, z in arch],
            0.032,
            0.119,
            p["Seal"],
            (0, 1, 0),
        )
        kit._sweep(
            "Brow trim",
            [(x, y - 0.037, z + 0.05) for x, y, z in arch],
            0.017,
            0.019,
            p["Trim"],
            (0, 1, 0),
        )
        box("Canopy warning", (s * 0.15, 0.227, -0.465), (0.098, 0.034, 0.009), p["Hazard"])
        # Extrude a cover over the study's 4:3 quarter plates.
        rail = [(s * 0.366, -0.144, -0.486), (s * 0.32, 0.013, -0.512), (s * 0.252, 0.192, -0.526)]
        kit._sweep("Quarter plate liner", rail, 0.067, 0.056, p["Hide dark"], (1, 0, 0))
        kit._sweep(
            "Quarter channel",
            [(x + s * 0.03, y, z) for x, y, z in rail],
            0.019,
            0.061,
            p["Seal"],
            (1, 0, 0),
        )
        bow = [(s * 0.528, -0.089, -0.447), (s * 0.532, 0.124, -0.441), (s * 0.520, 0.305, -0.447)]
        for name, offset, width, depth, key in (
            ("Pressure bow", 0, 0.197, 0.107, "Hide dark"),
            ("Windshield gasket", -0.063, 0.029, 0.116, "Seal"),
            ("Cast ridge", -0.034, 0.052, 0.129, "Hide"),
            ("Locking spline", 0.003, 0.023, 0.124, "Trim"),
            ("Side gasket", 0.064, 0.028, 0.114, "Seal"),
        ):
            kit._sweep(
                name,
                [(x + s * offset, y, z + offset) for x, y, z in bow],
                width,
                depth,
                p[key],
                (s, 0, 1),
            )
        pane(rail, bow)
        rail_top = [
            (s * 0.33, 0.277, -0.46),
            (s * 0.35, 0.448, -0.238),
            (s * 0.36, 0.494, -0.065),
            (s * 0.36, 0.494, 0.302),
            (s * 0.38, 0.472, 0.524),
        ]
        kit._sweep("Roof longeron", rail_top, 0.095, 0.084, p["Hide"], (1, 0, 0))
        kit._sweep(
            "Roof seal",
            [(x - s * 0.045, y - 0.02, z) for x, y, z in rail_top],
            0.025,
            0.047,
            p["Seal"],
            (1, 0, 0),
        )
        for x, y, z in rail_top[1:-1]:
            box("Rail shoe", (x, y, z), (0.113, 0.101, 0.079), p["Oxide"], r=0.012)
            kit._drum("Rail bolt", (x, y - 0.052, z), 0.013, 0.011, p["Trim"], n=6)
        rear = [
            (s * 0.58, -0.035, 0.33),
            (s * 0.58, 0.168, 0.33),
            (s * 0.52, 0.342, 0.31),
            rail_top[-2],
        ]
        kit._sweep("Quarter hoop", rear + [spine[-2]], 0.089, 0.089, p["Hide"], (0, 0, 1))
        kit._sweep("Roof brace", [bow[-1], rail_top[0]], 0.092, 0.081, p["Hide"], (0, 0, 1))
        pane(rear, [(x, y, 0.524) for x, y, z in rear])
        pane(bow + [rail_top[0]], rear)
        pane(rail_top[:2], [rail_top[3], rail_top[2]])
        pane(rail_top, spine[1:])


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
        box(
            "Headrest cheek",
            (side * 0.17, 0.013, 0.298),
            (0.055, 0.245, 0.124),
            p["Gunmetal"],
            r=0.019,
        )
        for y in (-0.049, 0.057):
            kit._drum(
                "Cage stud",
                (side * 0.168, y, 0.233),
                0.009,
                0.01,
                p["Raw steel"],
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
    parser.add_argument("--output", type=Path, default=ROOT / "cockpits/dist/mace_vr.glb")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    output = args.output.resolve()
    repo = locate_remastered.find_remastered_root()
    if output.suffix.lower() != ".glb" or any(
        output.is_relative_to(base)
        for base in (repo, (ROOT.parent / "tachyon-remastered").resolve())
    ):
        parser.error("Choose a .glb file outside the Remastered checkout")
    source = repo / "assets/studies/mace/r01/cabin/source.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _, forward, _ = bake.import_remaster_cabin(
        source, bevel_segments=1, hero_bevel_segments=1, wrap_y_up_to_z_up=True
    )
    kit.create_seat_eye_anchor()
    aperture()
    instruments(forward)
    p = finishes.ensure_bora_palette()
    p.update(Slate=p["Hide"], Gunmetal=p["Hide dark"], Charcoal=p["Channel"])
    p["Raw steel"] = p["Trim"]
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
        if o not in previous and not o.name.startswith(("Placard", "CANOPY_GLAZING"))
    ]
    # Preserve decal world transforms through the static carrier joins.
    bpy.context.view_layer.update()
    for obj in meshes():
        if obj.name.startswith("Placard"):
            world = obj.matrix_world.copy()
            obj.parent = None
            obj.matrix_world = world
    # Retain every source part. Reduce the 24-sided rivets and submillimetre
    # edge radii, keeping the cast pillar faces and CRT surrounds bevelled.
    for obj in forward:
        if obj.name.startswith("Stud"):
            obj.modifiers.new("Rivet facets", "DECIMATE").ratio = 0.32
        for mod in list(obj.modifiers):
            if mod.type == "BEVEL" and mod.width < 0.00045:
                obj.modifiers.remove(mod)
    # Small machined bevels are subpixel at the seated viewpoint.
    for obj in hardware + shell + pressure:
        for mod in list(obj.modifiers):
            if mod.type == "BEVEL" and mod.width < 0.01:
                if mod.width <= 0.0031:
                    obj.modifiers.remove(mod)
                else:
                    mod.segments = 1
    for obj in hardware + shell + pressure:
        if obj.name.startswith(("Breaker", "Trim plate", "Grip tread")):
            obj.data.materials[0] = p["Oxide"]
    for group in (forward, hardware, shell, pressure):
        print("Triangles", group[0].name, bake._triangles(group), flush=True)
    print("Total", bake._triangles(meshes()), flush=True)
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
    (ROOT / ".local/wave6_mace").mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=ROOT / ".local/wave6_mace", prefix="mace-") as tmp:
        for label, group in (
            ("forward", forward),
            ("controls", hardware),
            ("tub", shell),
            ("pressure", pressure),
        ):
            images = bake.bake_atlas_group(
                group,
                "mace_" + label + "_atlas",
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
