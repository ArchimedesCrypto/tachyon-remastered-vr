"""Build Phoenix 52 from its original GalSpan instrument head, rails and hoops with Blender 3.3 and Cycles.

blender -b -P cockpits/generators/phoenix_vr.py -- [--output FILE]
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
    # Tangents of elevation along the rolled rim and the upper edge of the
    # nose arch / padded rails, sampled from the Y-up study every two degrees.
    # The port and starboard profiles differ because the hood is off center.
    profiles = (
        (
            [
                0.375,
                0.375,
                0.372,
                0.367,
                0.360,
                0.347,
                0.338,
                0.325,
                0.304,
                0.289,
                0.264,
                0.239,
                0.216,
                0.187,
                0.157,
                0.125,
                0.090,
                0.054,
                0.018,
                -0.016,
                -0.045,
                -0.06,
                -0.04,
                0.02,
                0.04,
            ],
            [
                0.164,
                0.164,
                0.170,
                0.183,
                0.206,
                0.239,
                0.280,
                0.297,
                0.284,
                0.269,
                0.257,
                0.240,
                0.229,
                0.212,
                0.196,
                0.182,
                0.168,
                0.145,
                0.131,
                0.119,
                0.105,
                0.09,
                0.08,
                0.08,
                0.08,
            ],
        ),
        (
            [
                0.375,
                0.373,
                0.366,
                0.359,
                0.351,
                0.341,
                0.323,
                0.310,
                0.287,
                0.269,
                0.245,
                0.226,
                0.196,
                0.163,
                0.131,
                0.098,
                0.065,
                0.027,
                -0.008,
                -0.035,
                -0.06,
                -0.062,
                -0.04,
                0.02,
                0.04,
            ],
            [
                0.164,
                0.165,
                0.173,
                0.190,
                0.215,
                0.252,
                0.299,
                0.296,
                0.282,
                0.267,
                0.254,
                0.240,
                0.226,
                0.210,
                0.198,
                0.177,
                0.162,
                0.147,
                0.135,
                0.119,
                0.105,
                0.09,
                0.08,
                0.08,
                0.08,
            ],
        ),
    )
    vertices, uv, faces = [], [], []
    for angle in range(-48, 49, 2):
        a = radians(angle)
        upper, lower = profiles[angle > 0]
        i = abs(angle) // 2
        for h in (-lower[i], upper[i]):
            vertices.append((1.25 * sin(a), 1.25 * h, -1.25 * cos(a)))
            uv.append(((angle + 48) / 96, (h + 0.32) / 0.72))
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
    # Trace the front cap. Leave all 47 original etched marks under the
    # dynamic face, recessed below the raised bezel.
    glass = bpy.data.objects["Scope glass"]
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
        (0.03, 0.09, 0.24),
        (0.025, 0.24, 0.05),
    ]
    for index, suffix, color in zip((2, 9, 40, 48), schema.LEDS, colors):
        cell = bpy.data.objects[f"Lamp segment.{index:03d}"]
        forward.remove(cell)
        cell.name = "LED_" + suffix
        cell.data.materials[0] = kit._material(
            cell.name + " lens", color, 0.12, 0.28, True
        )
        # Store the pivot at the lens center in the imported Y-up coordinates.
        center = sum((v.co for v in cell.data.vertices), Vector()) / len(
            cell.data.vertices
        )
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
            "BTN_" + schema.BUTTONS[i],
            labels[i],
            position,
            normal,
            STYLE,
            accent_rgb=color,
        )


def controls(p):
    # Rail endpoints are grip centers. Both stops clear the canted switch bank.
    kit.create_throttle_assembly(STYLE, (-0.36, -0.398, -0.075), (-0.36, -0.398, -0.25))
    kit.create_flight_stick(STYLE, mount="center")
    box("Stick plinth", (0, -0.759, -0.38), (0.145, 0.29, 0.155), p["Slate"], r=0.018)
    box(
        "Boot flange", (0, -0.897, -0.38), (0.196, 0.035, 0.221), p["Gunmetal"], r=0.009
    )
    for side in SIDES:
        box(
            "Hip console",
            (side * 0.37, -0.711, -0.108),
            (0.242, 0.412, 0.666),
            p["Slate"],
            r=0.024,
        )
        box(
            "Deck gasket",
            (side * 0.37, -0.510, -0.096),
            (0.227, 0.024, 0.59),
            p["Seal"],
        )
        box(
            "Arm deck",
            (side * 0.37, -0.501, -0.069),
            (0.219, 0.019, 0.515),
            p["Gunmetal"],
        )
        switch_bank(side, p)
        box(
            "Knee console",
            (side * 0.373, -0.658, -0.61),
            (0.332, 0.206, 0.353),
            p["Charcoal"],
            r=0.032,
        )
        # Keep the sightline through the small nose arch clear.
        displays = (
            [
                ("STATUS", 0.151, -0.418, -0.651, 0.139, 0.092),
                ("COMMS", 0.310, -0.425, -0.593, 0.118, 0.087),
            ]
            if side < 0
            else [("TARGET", 0.218, -0.425, -0.625, 0.209, 0.134)]
        )
        for name, x, y, z, w, h in displays:
            unit = kit.create_mfd_unit(
                "MFD_" + name, (side * x, y, z), (w, h), True, STYLE
            )
            box(
                "Display plinth",
                (0, 0, -0.115),
                (w + 0.018, h + 0.024, 0.155),
                p["Teal dark"],
                unit,
                0.012,
            )
        for z in (-0.32, -0.17, -0.02, 0.13):
            box(
                "Deck lock",
                (side * 0.468, -0.482, z),
                (0.014, 0.008, 0.046),
                p["Charcoal"],
            )
        box(
            "Service trough",
            (side * 0.517, -0.471, -0.107),
            (0.067, 0.059, 0.54),
            p["Seal"],
        )
        kit.create_cable_bundle(
            STYLE,
            [(side * 0.504, -0.439, -0.376 + i * 0.0988) for i in range(6)],
            0.006,
            count=2,
        )
    box(
        "Bus fascia",
        (0, -0.44, -0.707),
        (0.138, 0.134, 0.075),
        p["Teal steel"],
        r=0.009,
        normal=(0, 0.58, 1),
    )
    for i in range(5):
        box(
            "Cooling slot",
            (0, -0.44 + 0.016 * i, -0.662 - 0.009 * i),
            (0.105, 0.008, 0.009),
            p["Channel"],
            r=0,
            normal=(0, 0.58, 1),
        )
    # A guarded bank of knurled rotary selectors beside the starboard elbow.
    tray = box("Trim plate", (0.365, -0.481, -0.155), (0.156, 0.016, 0.255), p["Slate"])
    for i in range(3):
        z = -0.077 + i * 0.077
        kit._drum("Recess", (-0.019, 0.008, z), 0.031, 0.006, p["Seal"], tray)
        kit._drum("Trim", (-0.019, 0.02, z), 0.021, 0.025, p["Gunmetal"], tray, 12)
        box(
            "Witness",
            (-0.019, 0.033, z - 0.01),
            (0.003, 0.002, 0.014),
            p["Raw steel"],
            tray,
            0,
        )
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
    box("Firewall", (0, -0.674, -1.035), (1.17, 0.526, 0.211), p["Slate"], r=0.024)
    box("Knee bay", (0, -0.526, -0.849), (0.64, 0.242, 0.24), p["Charcoal"], r=0.017)
    for side in SIDES:
        pedal = box(
            "Rudder pedal",
            (side * 0.147, -0.772, -0.729),
            (0.123, 0.201, 0.032),
            p["Gunmetal"],
            r=0.011,
            normal=(0, 0.49, 1),
        )
        box(
            "Actuator",
            (side * 0.147, -0.788, -0.845),
            (0.076, 0.078, 0.213),
            p["Charcoal"],
        )
        for i in range(7):
            box(
                "Tread",
                (0, 0.07 - i * 0.023, 0.016),
                (0.107, 0.011, 0.01),
                p["Seal"],
                pedal,
                0.002,
            )
        box(
            "Heel stop", (0, -0.092, 0.028), (0.12, 0.015, 0.053), p["Raw steel"], pedal
        )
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
        p["Rubbed teal"],
        r=0.012,
        normal=normal,
    )
    box("Badge rebate", (0, 0, 0.013), (0.173, 0.145, 0.008), p["Channel"], carrier)
    kit._quad(
        "Placard GalSpan",
        (0, 0.014, 0.018),
        0.111,
        0.111,
        finishes.create_faction_emblem_material("galspan"),
        carrier,
    )
    stencil(carrier, "GALSPAN / PHOENIX", (0, -0.055, 0.018), 0.158, 0.021)
    for s in SIDES:
        for h in (-0.028, 0.053):
            kit._drum(
                "Badge stud",
                (s * 0.071, h, 0.018),
                0.005,
                0.004,
                p["Pale steel"],
                carrier,
                6,
                (0, 0, 1),
                0,
            )


def sidewalls(p):
    for s in SIDES:
        kit.create_armored_side_bulkhead(
            s, STYLE, mats=p, z_front=-0.73, y_floor=-0.94, y_sill=-0.034
        )
        insignia(p, (s * 0.516, -0.158, 0.271), (-s, 0, 0))
        box(
            "Badge socket",
            (s * 0.554, -0.158, 0.271),
            (0.058, 0.175, 0.207),
            p["Teal dark"],
            r=0.012,
        )
        box(
            "Recessed shoulder panel",
            (s * 0.56, -0.478, -0.73),
            (0.084, 0.37, 0.46),
            p["Teal dark"],
            r=0.015,
        )
        kit._beam(
            "Shoulder rib",
            (s * 0.5, -0.201, -0.347),
            (s * 0.5, -0.374, -0.885),
            0.047,
            0.044,
            p["Rubbed teal"],
        )
        # Close the gap between each padded rail and the outboard sill.
        # A sloping flange runs just under the roll, down to the firewall.
        rail = [
            (s * 0.354, -0.096, -0.325),
            (s * 0.318, -0.216, -0.592),
            (s * 0.248, -0.386, -1.068),
        ]
        kit._sweep("Rail gasket", rail, 0.037, 0.052, p["Seal"], (0, 1, 0))
        bottom = [(s * 0.531, y - 0.126, z) for x, y, z in rail]
        kit._mesh(
            "Nose return", rail + bottom, [(0, 1, 4, 3), (1, 2, 5, 4)], p["Teal dark"]
        )
        box(
            "Sill shoulder",
            (s * 0.546, -0.254, -0.441),
            (0.128, 0.327, 0.294),
            p["Teal steel"],
            r=0.022,
        )
        box(
            "Sill knuckle",
            (s * 0.452, -0.065, -0.359),
            (0.273, 0.082, 0.135),
            p["Brushed teal"],
            r=0.021,
        )
        box(
            "Deck fillet",
            (s * 0.544, -0.68, -0.665),
            (0.12, 0.51, 0.667),
            p["Teal dark"],
            r=0.016,
        )
    for obj in meshes():
        if obj.name.startswith("Sill placard"):
            label = "CANOPY LOCK" if obj.location.x < 0 else "O2 / BUS"
            obj.data.materials[0] = p["Console face"]
            plate = kit._object("Sill lettering", None, (0, 0, 0), obj)
            plate.rotation_euler.x = -radians(90)
            stencil(plate, label, (0, 0, 0.0035), 0.21, 0.033)


def canopy(p):
    # Forward roof fairing above the pressed hoop.
    kit._sweep(
        "Header fairing",
        [(0, 0.373, -0.835), (0, 0.346, -0.71), (0, 0.319, -0.548)],
        0.418,
        0.064,
        p["Teal dark"],
        (1, 0, 0),
    )
    glass = kit._glazing()

    def pane(a, b):
        n = len(a)
        kit._mesh(
            "CANOPY_GLAZING",
            a + b,
            [(i, i + 1, i + 1 + n, i + n) for i in range(n - 1)],
            glass,
        )

    spine = [
        (0, 0.316, -0.562),
        (0, 0.436, -0.411),
        (0, 0.515, -0.245),
        (0, 0.551, -0.065),
        (0, 0.551, 0.194),
        (0, 0.533, 0.528),
    ]
    kit._sweep("Dorsal casing", spine, 0.218, 0.077, p["Teal steel"], (1, 0, 0))
    kit._sweep(
        "Vent channel",
        [(x, y - 0.038, z) for x, y, z in spine],
        0.154,
        0.018,
        p["Channel"],
        (1, 0, 0),
    )
    for i in range(9):
        box(
            "Dorsal baffle",
            (0, 0.50, -0.066 + 0.044 * i),
            (0.143, 0.028, 0.024),
            p["Brushed teal"],
            r=0.005,
        )
    insignia(p, (0, 0.36, -0.405), (0, -0.75, 1))
    for s in SIDES:

        def path(points):
            return [(s * x, y, z) for x, y, z in points]

        # Back the imported keystone flange. The outer lip overlaps the
        # quarter-light casting while the dark bead meets the glass.
        crown = path(
            [
                (0, 0.32, -0.563),
                (0.17, 0.299, -0.539),
                (0.31, 0.234, -0.506),
                (0.394, 0.154, -0.469),
                (0.456, 0.058, -0.428),
                (0.475, -0.044, -0.393),
            ]
        )
        kit._sweep("Crown seat", crown, 0.094, 0.078, p["Teal dark"], (0, 1, -1))
        kit._sweep(
            "Crown seal",
            [(x, y + 0.03, z) for x, y, z in crown],
            0.052,
            0.082,
            p["Seal"],
            (0, 1, -1),
        )
        pillar = path(
            [
                (0.43, -0.102, -0.37),
                (0.445, 0.042, -0.373),
                (0.429, 0.164, -0.384),
                (0.386, 0.257, -0.414),
                (0.319, 0.317, -0.451),
                (0.251, 0.36, -0.462),
            ]
        )
        for name, d, w, t, key in [
            ("Quarter pillar", 0, 0.154, 0.078, "Teal steel"),
            ("Glass compression bead", 0.047, 0.029, 0.094, "Seal"),
            ("Bow rib", 0.021, 0.033, 0.105, "Rubbed teal"),
            ("Inboard seal", -0.047, 0.03, 0.096, "Seal"),
        ]:
            kit._sweep(
                name,
                [(x + s * d, y, z + d) for x, y, z in pillar],
                w,
                t,
                p[key],
                (s, 0, 1),
            )
        rail = path(
            [
                (0.251, 0.36, -0.462),
                (0.302, 0.417, -0.367),
                (0.344, 0.485, -0.237),
                (0.363, 0.51, -0.065),
                (0.363, 0.51, 0.194),
                (0.39, 0.496, 0.528),
            ]
        )
        kit._sweep("Canopy rail", rail, 0.079, 0.075, p["Brushed teal"], (1, 0, 0))
        kit._sweep(
            "Rail seal",
            [(x - s * 0.035, y - 0.025, z) for x, y, z in rail],
            0.024,
            0.034,
            p["Seal"],
            (1, 0, 0),
        )
        for x, y, z in rail[1:-1]:
            box("Rail joint", (x, y, z), (0.106, 0.093, 0.074), p["Teal steel"], r=0.01)
            kit._drum(
                "Rail bolt", (x, y - 0.048, z), 0.012, 0.008, p["Pale steel"], n=6
            )
        hoop = path(
            [
                (0.58, -0.034, 0.336),
                (0.58, 0.095, 0.336),
                (0.553, 0.24, 0.309),
                (0.498, 0.357, 0.281),
                (0.436, 0.446, 0.244),
                (0.363, 0.51, 0.194),
            ]
        )
        kit._sweep(
            "Quarter hoop", hoop + [spine[4]], 0.082, 0.074, p["Teal steel"], (0, 0, 1)
        )
        pane(hoop, [(x, y, 0.528) for x, y, z in hoop])
        pane(pillar, hoop)
        pane(rail[:3], [rail[4], rail[3], rail[2]])
        pane(rail, spine)
        pane(crown[:4], [spine[0], rail[0], pillar[4], pillar[3]])
        pane(crown[3:], pillar[2::-1])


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
    parser.add_argument(
        "--output", type=Path, default=ROOT / "cockpits/dist/phoenix_vr.glb"
    )
    args = parser.parse_args(
        sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    )
    output = args.output.resolve()
    repo = locate_remastered.find_remastered_root()
    if output.suffix.lower() != ".glb" or any(
        output.is_relative_to(base)
        for base in (repo, (ROOT.parent / "tachyon-remastered").resolve())
    ):
        parser.error("Choose a .glb file outside the Remastered checkout")
    source = repo / "assets/studies/phoenix/r01/cabin/source.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _, forward, _ = bake.import_remaster_cabin(
        source, bevel_segments=1, hero_bevel_segments=1, wrap_y_up_to_z_up=True
    )
    kit.create_seat_eye_anchor()
    aperture()
    instruments(forward)
    p = finishes.ensure_galspan_palette()
    p.update(Slate=p["Teal steel"], Gunmetal=p["Rubbed teal"], Charcoal=p["Teal dark"])
    p["Raw steel"] = p["Pale steel"]
    previous = set(meshes())
    controls(p)
    hardware = [
        o
        for o in meshes()
        if o not in previous and not o.name.startswith(("BTN_", "MFD_"))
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
    # The source lamp blocks are millimetres across. Keep each polygonal
    # lens at full size without tessellating the hairline bevel.
    for obj in forward:
        if obj.name.startswith("Lamp segment"):
            obj.modifiers.clear()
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
            obj.data.materials[0] = p["Blue key"]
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
    with TemporaryDirectory(prefix="phoenix-") as tmp:
        for label, group in (
            ("forward", forward),
            ("controls", hardware),
            ("tub", shell),
            ("pressure", pressure),
        ):
            images = bake.bake_atlas_group(
                group,
                "phoenix_" + label + "_atlas",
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
