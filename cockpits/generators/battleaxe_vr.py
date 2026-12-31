"""Build the Bora Battleaxe (ship 9) from the r01 double arch and isolated binnacle.

blender -b -P cockpits/generators/battleaxe_vr.py -- [--output FILE]
Dimensions are glTF metres (+Y up, -Z forward).
"""

import argparse
from math import atan, radians, sqrt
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
    # The original double arch separates the main light, the narrow lower
    # light over the instrument hood and the two pairs of quarter lights.
    # Sample their clear outlines in the study's 640 x 480 camera space.
    # One cylindrical UV field across all lights keeps the feed continuous.
    vertices, uv, faces = [], [], []

    def light(columns):
        for index, (x, top, bottom) in enumerate(columns):
            slope = (x - 320) / 686.21
            depth = 1.34 / sqrt(1 + slope * slope)
            for y in (bottom, top):
                h = depth * (240 - y) / 686.21
                vertices.append((slope * depth, h, -depth))
                uv.append((0.5 + atan(slope) / radians(100), 0.5 + h / 1.2))
            if index:
                j = len(vertices) - 2
                faces.append((j - 2, j, j + 1, j - 1))

    light(
        [
            (130, 89, 103),
            (174, 89, 299),
            (220, 89, 299),
            (270, 89, 299),
            (320, 89, 299),
            (370, 89, 299),
            (420, 89, 299),
            (464, 89, 299),
            (507, 89, 103),
        ]
    )
    light(
        [
            (167, 377, 412),
            (187, 359, 407),
            (250, 359, 407),
            (320, 359, 407),
            (390, 359, 407),
            (452, 359, 407),
            (473, 377, 412),
        ]
    )
    light([(7, 253, 264), (64, 135, 363), (92, 233, 405), (122, 338, 349)])
    light([(525, 338, 348), (553, 232, 401), (582, 138, 350), (633, 248, 260)])
    for side in SIDES:
        # Beyond the stock crop the visor curves back to the side post.
        light(
            sorted(
                (320 + side * x, t, b)
                for x, t, b in [
                    (330, 45, 84),
                    (380, 32, 93),
                    (415, 24, 70),
                    (485, 7, 40),
                    (590, -12, 27),
                    (700, -36, 5),
                ]
            )
        )
    kit._mesh(
        "VIEWSCREEN_CURVED",
        vertices,
        faces,
        kit._material("Projection", (0.002, 0.002, 0.003)),
        uv=uv,
    )


def instruments():
    # Float just above the plotter's six etched traces, inside its steel lip.
    tube = bpy.data.objects["Phosphor tube"]
    face = max(tube.data.polygons, key=lambda f: f.area * f.normal.z)
    ring = [tube.matrix_local @ tube.data.vertices[i].co for i in face.vertices]
    center = sum(ring, Vector()) / len(ring)
    points = [v - center for v in ring]
    w, h = [max(abs(v[i]) for v in points) for i in range(2)]
    kit._mesh(
        "MFD_RADAR",
        points,
        [tuple(range(len(points)))],
        kit._material("Sweep glass", (0.005, 0.012, 0.002)),
        center + Vector((0, 0, 0.00065)),
        uv=[(0.5 + 0.5 * v.x / w, 0.5 + 0.5 * v.y / h) for v in points],
    )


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
        # Offset the auxiliary CRTs below the isolated plotter.
        displays = (
            [
                ("STATUS", 0.155, -0.428, -0.664, 0.132, 0.092),
                ("COMMS", 0.341, -0.421, -0.597, 0.132, 0.087),
            ]
            if side < 0
            else [("TARGET", 0.244, -0.425, -0.625, 0.209, 0.134)]
        )
        for name, x, y, z, w, h in displays:
            unit = kit.create_mfd_unit(
                "MFD_" + name, (side * x, y, z), (w, h), True, STYLE
            )
            box(
                "Display plinth",
                (0, 0, -0.115),
                (w + 0.018, h + 0.024, 0.155),
                p["Hide dark"],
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
        p["Hide"],
        r=0.009,
        normal=(0, 0.58, 1),
    )
    for i in range(5):
        box(
            "Cooling slot",
            (0, -0.44 + 0.016 * i, -0.66 - 0.009 * i),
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
    box("Firewall", (0, -0.702, -1.035), (1.17, 0.526, 0.211), p["Slate"], r=0.024)
    box("Knee bay", (0, -0.562, -0.849), (0.64, 0.242, 0.24), p["Charcoal"], r=0.017)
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
        p["Hide"],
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
    stencil(carrier, "BORA / BATTLEAXE", (0, -0.055, 0.018), 0.158, 0.021)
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
            s, STYLE, mats=p, z_front=-0.81, y_floor=-0.94, y_sill=-0.022
        )
        insignia(p, (s * 0.505, -0.161, 0.267), (-s, 0, 0))
        box(
            "Badge socket",
            (s * 0.551, -0.161, 0.267),
            (0.077, 0.173, 0.205),
            p["Hide dark"],
            r=0.012,
        )
        box(
            "Latch caution",
            (s * 0.48, -0.025, -0.063),
            (0.013, 0.039, 0.128),
            p["Hazard"],
        )
        box(
            "Breaker stripe",
            (s * 0.528, -0.287, -0.05),
            (0.009, 0.017, 0.205),
            p["Hazard"],
        )
        box(
            "Knee chute",
            (s * 0.569, -0.598, -0.768),
            (0.124, 0.677, 0.489),
            p["Hide dark"],
            r=0.019,
        )
        # Bridge the ends of the 4:3 kick rails to the flared pressure wall.
        rail = [
            (s * 0.425, -0.245, -0.88),
            (s * 0.47, 0.004, -0.765),
            (s * 0.535, 0.006, -0.694),
            (s * 0.58, -0.024, -0.556),
        ]
        kit._sweep("Sill return", rail, 0.077, 0.085, p["Hide"], (1, 0, 0))
        kit._sweep(
            "Kick bead",
            [(x, y + 0.03, z) for x, y, z in rail],
            0.084,
            0.026,
            p["Seal"],
            (1, 0, 0),
        )
        kit._beam(
            "Shoulder gusset",
            (s * 0.491, -0.288, -0.858),
            (s * 0.591, -0.288, -0.56),
            0.127,
            0.59,
            p["Hide dark"],
        )
        # The wide study continues the crossed spars outside the original
        # frame. A stepped return covers the exposed end of the kick panel.
        brace = [
            (s * 0.342, -0.169, -0.798),
            (s * 0.452, 0.114, -0.764),
            (s * 0.535, 0.19, -0.57),
        ]
        for name, shift, w, h, key in [
            ("Kick extension", 0, 0.042, 0.043, "Hide"),
            ("Kick gasket", 0.021, 0.036, 0.011, "Seal"),
            ("Strike rail", 0, 0.052, 0.009, "Trim"),
        ]:
            kit._sweep(
                name, [(x, y + shift, z) for x, y, z in brace], w, h, p[key], (s, 0, 1)
            )
        kit._mesh(
            "Kick return",
            brace + [(x, -0.12, z) for x, y, z in brace],
            [(0, 1, 4, 3), (1, 2, 5, 4)],
            p["Hide dark"],
        )
        door = box(
            "Outboard relay cover",
            (s * 0.433, -0.155, -0.676),
            (0.138, 0.221, 0.041),
            p["Hide"],
            normal=(-s * 0.57, 0, 1),
            r=0.012,
        )
        box("Relay inset", (0, 0.005, 0.022), (0.112, 0.162, 0.009), p["Channel"], door)
        for i in range(7):
            for j in SIDES:
                box(
                    "Relay tab",
                    (0.024 * j, 0.064 - 0.02 * i, 0.028),
                    (0.045, 0.013, 0.009),
                    p["Trim"],
                    door,
                    0.002,
                )
        box(
            "Relay caution",
            (0, -0.091, 0.022),
            (0.114, 0.015, 0.005),
            p["Hazard"],
            door,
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
            "CANOPY_GLAZING",
            a + b,
            [(i, i + 1, i + 1 + n, i + n) for i in range(n - 1)],
            glass,
        )

    # Deep chamfered brow laps the original lintel. Extend the repeated
    # breaker pairs up the spine, with the crest above the hazard chevrons.
    spine = [
        (0, 0.405, -0.93),
        (0, 0.493, -0.642),
        (0, 0.533, -0.388),
        (0, 0.55, -0.148),
        (0, 0.55, 0.22),
        (0, 0.536, 0.52),
    ]
    kit._sweep("Dorsal armor", spine, 0.238, 0.086, p["Hide"], (1, 0, 0))
    kit._sweep(
        "Air return",
        [(x, y - 0.041, z) for x, y, z in spine],
        0.159,
        0.021,
        p["Channel"],
        (1, 0, 0),
    )
    for i in range(10):
        box(
            "Dorsal baffle",
            (0, 0.492, -0.19 + i * 0.045),
            (0.148, 0.035, 0.025),
            p["Hide dark"],
            r=0.006,
        )
    for z in (-0.254, 0.258, 0.411):
        box("Spine clamp", (0, 0.491, z), (0.255, 0.044, 0.052), p["Trim"], r=0.007)
        box("Clamp caution", (0, 0.467, z), (0.14, 0.006, 0.03), p["Hazard"])
        for s in SIDES:
            kit._drum(
                "Cap nut", (s * 0.101, 0.466, z), 0.011, 0.012, p["Channel"], n=6, rim=0
            )
    insignia(p, (0, 0.328, -0.57), (0, -0.57, 1))
    box(
        "Header badge socket",
        (0, 0.375, -0.608),
        (0.17, 0.112, 0.084),
        p["Hide dark"],
        normal=(0, -0.57, 1),
        r=0.012,
    )
    box(
        "Breaker header",
        (0, 0.454, -0.58),
        (0.696, 0.117, 0.172),
        p["Hide dark"],
        r=0.02,
    )
    for s in SIDES:
        tray = box(
            "Breaker tray",
            (s * 0.205, 0.363, -0.542),
            (0.194, 0.118, 0.038),
            p["Hide"],
            normal=(0, -0.88, 0.55),
            r=0.01,
        )
        box("Breaker recess", (0, 0, 0.018), (0.173, 0.093, 0.008), p["Seal"], tray)
        for i in range(5):
            x = (i - 2) * 0.031
            for j in SIDES:
                box(
                    "Reset paddle",
                    (x, 0.019 * j, 0.027),
                    (0.023, 0.031, 0.016),
                    p["Oxide" if i == 0 else "Trim"],
                    tray,
                )
            box(
                "Reset lamp",
                (x, 0.041, 0.024),
                (0.015, 0.004, 0.004),
                p["Pilot green" if i < 4 else "Amber low"],
                tray,
                0,
            )

        def path(points):
            return [(s * x, y, z) for x, y, z in points]

        brow = path(
            [
                (0, 0.401, -0.989),
                (0.279, 0.401, -0.98),
                (0.404, 0.39, -0.9),
                (0.5, 0.375, -0.785),
                (0.56, 0.353, -0.649),
                (0.562, 0.335, -0.522),
            ]
        )
        kit._sweep("Windshield bow", brow, 0.159, 0.119, p["Hide"], (0, 1, 0))
        for dy, width, depth, key in [
            (-0.081, 0.026, 0.093, "Seal"),
            (-0.039, 0.02, 0.135, "Trim"),
            (0.062, 0.04, 0.126, "Hide dark"),
        ]:
            kit._sweep(
                "Brow seam",
                [(x, y + dy, z) for x, y, z in brow],
                width,
                depth,
                p[key],
                (0, 1, 0),
            )
        post = path(
            [
                (0.575, -0.047, -0.538),
                (0.575, 0.109, -0.538),
                (0.572, 0.246, -0.535),
                (0.555, 0.35, -0.526),
                (0.47, 0.42, -0.532),
                (0.329, 0.474, -0.555),
            ]
        )
        for offset, width, depth, key in [
            (0, 0.198, 0.091, "Hide dark"),
            (-0.081, 0.043, 0.11, "Seal"),
            (0.081, 0.04, 0.107, "Seal"),
            (0.018, 0.085, 0.125, "Hide"),
            (0.024, 0.014, 0.13, "Trim"),
        ]:
            kit._sweep(
                "Quarter post",
                [(x + s * offset * 0.707, y, z + offset * 0.707) for x, y, z in post],
                width,
                depth,
                p[key],
                (s, 0, 1),
            )
        rail = path(
            [
                (0.319, 0.405, -0.919),
                (0.322, 0.475, -0.554),
                (0.34, 0.506, -0.388),
                (0.365, 0.51, -0.148),
                (0.365, 0.51, 0.22),
                (0.391, 0.49, 0.52),
            ]
        )
        kit._sweep("Canopy longeron", rail, 0.089, 0.078, p["Hide"], (1, 0, 0))
        kit._sweep(
            "Canopy seal",
            [(x - s * 0.04, y - 0.019, z) for x, y, z in rail],
            0.021,
            0.043,
            p["Seal"],
            (1, 0, 0),
        )
        for x, y, z in rail[1:-1]:
            box(
                "Splice block",
                (x, y, z),
                (0.106, 0.096, 0.089),
                p["Hide dark"],
                r=0.011,
            )
            for dz in (-0.022, 0.022):
                kit._drum(
                    "Splice stud",
                    (x, y - 0.049, z + dz),
                    0.009,
                    0.009,
                    p["Trim"],
                    n=6,
                    rim=0,
                )
        hoop = path(
            [
                (0.58, -0.022, 0.339),
                (0.58, 0.11, 0.339),
                (0.549, 0.247, 0.316),
                (0.486, 0.383, 0.293),
                (0.426, 0.455, 0.256),
                (0.365, 0.51, 0.22),
            ]
        )
        kit._sweep(
            "Quarter hoop", hoop + [spine[4]], 0.089, 0.072, p["Hide"], (0, 0, 1)
        )
        kit._sweep(
            "Hoop gasket",
            [(x, y, z - 0.033) for x, y, z in hoop],
            0.08,
            0.024,
            p["Seal"],
            (0, 0, 1),
        )
        pane(post, hoop)
        pane(hoop, [(x, y, 0.525) for x, y, z in hoop])
        pane(rail, spine)
        kit._mesh("CANOPY_GLAZING", rail[1:5], [(0, 1, 2), (0, 2, 3)], glass)
        pane(brow[1:], [rail[0], rail[1], post[4], post[3], post[2]])


def binnacle(p):
    box(
        "Binnacle foundation",
        (0, -0.54, -1.059),
        (0.544, 0.287, 0.123),
        p["Hide dark"],
        r=0.023,
    )
    box(
        "Lower armor roll", (0, -0.418, -0.995), (0.493, 0.046, 0.06), p["Hide"], r=0.01
    )
    for s in SIDES:
        box(
            "Binnacle caution",
            (s * 0.169, -0.416, -0.963),
            (0.108, 0.021, 0.006),
            p["Hazard"],
        )
    kit.create_led_cluster(
        [
            dict(
                name="LED_" + tag,
                gltf_pos=((i - 1.5) * 0.041, -0.414, -0.962),
                accent_rgb=color,
            )
            for i, (tag, color) in enumerate(
                zip(
                    schema.LEDS,
                    [
                        (0.37, 0.017, 0.006),
                        (0.45, 0.17, 0.016),
                        (0.53, 0.24, 0.025),
                        (0.055, 0.24, 0.018),
                    ],
                )
            )
        ],
        STYLE,
    )


def aft(p):
    kit.create_rear_pressure_bulkhead(STYLE, mats=p, y_floor=-0.94)
    for side in SIDES:
        for i in range(3):
            box(
                "Restraint stripe",
                (side * 0.168, 0.087 + i * 0.009, 0.235),
                (0.031, 0.004, 0.004),
                p["Ochre"],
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
        if obj.name.startswith(("STICK_", "THROTTLE_", "BTN_", "MFD_", "LED_")):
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
        "--output", type=Path, default=ROOT / "cockpits/dist/battleaxe_vr.glb"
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
    source = repo / "assets/studies/battleaxe/r01/cabin/source.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _, forward, _ = bake.import_remaster_cabin(
        source, bevel_segments=1, hero_bevel_segments=1, wrap_y_up_to_z_up=True
    )
    kit.create_seat_eye_anchor()
    aperture()
    instruments()

    p = finishes.ensure_bora_palette()
    p.update(Slate=p["Hide"], Gunmetal=p["Hide dark"], Charcoal=p["Panel"])
    previous = set(meshes())
    controls(p)
    binnacle(p)
    hardware = [
        o
        for o in meshes()
        if o not in previous and not o.name.startswith(("BTN_", "MFD_", "LED_"))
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

    # Preserve all imported parts. Submillimetre trim does not need
    # additional bevel loops at a metre from the eye.
    for obj in forward:
        if obj.name.startswith("Frame plate"):
            for mod in list(obj.modifiers):
                if mod.type == "BEVEL":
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
        if obj.name.startswith(
            ("Breaker.", "Trim plate", "Grip tread", "Latch grip", "Headrest cheek")
        ):
            obj.data.materials[0] = p["Oxide"]
        elif obj.name.startswith(
            ("Display tub", "Gimbal mount", "Bucket", "Seat back", "Throttle base")
        ):
            obj.data.materials[0] = p["Hide"]
    for group in (forward, hardware, shell, pressure):
        print("Triangles", group[0].name, bake._triangles(group), flush=True)
    total = bake._triangles(meshes())
    print("Total", total, flush=True)
    if total > schema.MAX_TRIANGLES:
        raise ValueError("Battleaxe exceeds the cockpit triangle budget")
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
    with TemporaryDirectory(prefix="battleaxe-") as tmp:
        for label, group in (
            ("forward", forward),
            ("controls", hardware),
            ("tub", shell),
            ("pressure", pressure),
        ):
            images = bake.bake_atlas_group(
                group,
                "battleaxe_" + label + "_atlas",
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
