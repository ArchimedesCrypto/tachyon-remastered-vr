"""Build Cutlass 26 (ship 8) around its original Bora cabin with Blender 3.3 and Cycles.

blender -b -P cockpits/generators/cutlass_vr.py -- [--output FILE]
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
    """Map the study's three clear lights and two quarter lights to one cylinder.

    Coordinates are sight lines in the original 640 x 480 camera. Each row
    spans the clear glass between castings, including the two raked posts.
    """
    vertices, faces, uv = [], [], []

    def light(rows, side=1, segments=2):
        stride = segments + 1
        for j, (y, left, right) in enumerate(rows):
            for i in range(stride):
                u = side * (left + (right - left) * i / segments)
                a = atan(u / 686.21)
                d = 1.34 * cos(a)
                vertices.append((1.34 * sin(a), d * (240 - y) / 686.21, -d))
                uv.append((0.5 + a / radians(92), (420 - y) / 340))
                if i and j:
                    k = len(vertices) - 1
                    quad = (k - stride - 1, k - 1, k, k - stride)
                    faces.append(quad if side > 0 else quad[::-1])

    light(
        [
            (111, -201, 205),
            (173, -165, 166),
            (240, -125, 125),
            (294, -94, 91),
            (326, -76, 71),
        ]
    )
    for s in SIDES:
        light(
            [
                (145, 284, 291),
                (179, 262, 318),
                (240, 215, 347),
                (310, 163, 340),
                (325, 151, 322),
                (345, 138, 302),
                (383, 150, 169),
            ],
            s,
            2,
        )
        light(
            [(134, 502, 611), (167, 491, 710), (214, 495, 710), (245, 507, 676)], s, 1
        )
    kit._mesh(
        "VIEWSCREEN_CURVED",
        vertices,
        faces,
        kit._material("Projection", (0.002, 0.002, 0.003)),
        uv=uv,
    )


def instruments(forward):
    # Match the inner lip of the large sweep tube. The original glass and
    # reticle remain behind the runtime surface.
    tube = bpy.data.objects["Phosphor tube"]
    xs, ys, zs = zip(*(tube.matrix_local @ v.co for v in tube.data.vertices))
    kit._quad(
        "MFD_RADAR",
        ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2, max(zs) + 0.001),
        max(xs) - min(xs),
        max(ys) - min(ys),
        kit._material("Plotter CRT", (0.004, 0.009, 0.003)),
    )
    colors = [
        (0.4, 0.021, 0.009),
        (0.42, 0.18, 0.01),
        (0.34, 0.12, 0.009),
        (0.052, 0.25, 0.02),
    ]
    for index, suffix, color in zip((0, 1, 4, 5), schema.LEDS, colors):
        cell = bpy.data.objects["Button cap" + (f".{index:03d}" if index else "")]
        forward.remove(cell)
        cell.name = "LED_" + suffix
        cell.data.materials[0] = kit._material(
            cell.name + " lens", color, 0.12, 0.28, True
        )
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
        # The auxiliary CRTs ride below the crash bolster.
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
    stencil(carrier, "BORA / CUTLASS", (0, -0.055, 0.018), 0.158, 0.021)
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
        insignia(p, (s * 0.503, -0.16, 0.262), (-s, 0, 0))
        box(
            "Badge socket",
            (s * 0.551, -0.16, 0.262),
            (0.082, 0.176, 0.21),
            p["Hide dark"],
            r=0.012,
        )
        box(
            "Latch caution",
            (s * 0.512, -0.038, -0.372),
            (0.045, 0.041, 0.224),
            p["Hazard"],
        )
        box(
            "Pressure return",
            (s * 0.552, -0.56, -0.815),
            (0.109, 0.77, 0.51),
            p["Hide dark"],
            r=0.013,
        )
        box(
            "Knee armor",
            (s * 0.494, -0.628, -0.681),
            (0.08, 0.57, 0.46),
            p["Hide"],
            r=0.018,
        )
        kit._sweep(
            "Quarter sill",
            [
                (s * 0.57, -0.035, -0.59),
                (s * 0.536, -0.095, -0.747),
                (s * 0.48, -0.165, -0.89),
            ],
            0.092,
            0.122,
            p["Hide"],
            (0, 1, 0),
        )
        box(
            "Quarter armor",
            (s * 0.584, -0.302, -0.724),
            (0.154, 0.439, 0.313),
            p["Hide dark"],
            r=0.026,
        )
        kit._beam(
            "Sill stiffener",
            (s * 0.489, -0.198, -0.819),
            (s * 0.511, -0.128, -0.585),
            0.042,
            0.087,
            p["Hide"],
        )
        for i in range(3):
            kit._drum(
                "Knee socket",
                (s * 0.447, -0.385, -0.78 + 0.079 * i),
                0.012,
                0.016,
                p["Trim"],
                n=6,
                axis=(-s, 0, 0),
            )
        box(
            "Access cover",
            (s * 0.455, -0.497, -0.689),
            (0.041, 0.169, 0.251),
            p["Panel"],
            r=0.014,
        )
        for i in range(6):
            box(
                "Access louvre",
                (s * 0.432, -0.44 - 0.02 * i, -0.689),
                (0.015, 0.012, 0.202),
                p["Hide dark"],
            )
        # Recess the wide-study louvres between the end of the switch bank
        # and the return post. The casting rides just over the crash bolster.
        vent = box(
            "Vent housing",
            (s * 0.454, -0.194, -0.813),
            (0.128, 0.082, 0.042),
            p["Hide"],
            r=0.007,
            normal=(-s * 0.44, 0.1, 1),
        )
        box("Vent inset", (0, 0, 0.021), (0.103, 0.063, 0.007), p["Seal"], vent)
        for i in range(5):
            box(
                "Vent lip",
                (0, 0.022 - i * 0.011, 0.026),
                (0.088, 0.005, 0.006),
                p["Trim"],
                vent,
                0.001,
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
            [(i, i + 1, i + n + 1, i + n) for i in range(n - 1)],
            glass,
        )

    # Bridge the split skylight to the aft hoop with a vented gearbox.
    spine = [
        (0, 0.449, -1.157),
        (0, 0.512, -0.818),
        (0, 0.556, -0.43),
        (0, 0.556, 0.205),
        (0, 0.54, 0.522),
    ]
    kit._sweep("Dorsal casting", spine, 0.196, 0.079, p["Hide"], (1, 0, 0))
    kit._sweep(
        "Heat exchanger",
        [(0, y - 0.04, z) for _, y, z in spine],
        0.146,
        0.021,
        p["Channel"],
        (1, 0, 0),
    )
    for i in range(12):
        box(
            "Cooling vane",
            (0, 0.501, -0.361 + 0.049 * i),
            (0.133, 0.026, 0.025),
            p["Hide dark"],
            r=0.006,
        )
    insignia(p, (0, 0.367, -0.789), (0, -0.44, 1))
    box(
        "Brow mount", (0, 0.401, -0.952), (0.177, 0.136, 0.295), p["Hide dark"], r=0.022
    )
    for s in SIDES:
        box(
            "Cooling duct border",
            (s * 0.089, 0.515, -0.074),
            (0.018, 0.021, 0.654),
            p["Trim"],
        )
        box(
            "Spine warning",
            (s * 0.089, 0.502, -0.078),
            (0.019, 0.008, 0.19),
            p["Hazard"],
        )

        def path(points):
            return [(x * s, y, z) for x, y, z in points]

        # Wide cabin's flared outer post runs up to the imported latch.
        post = path(
            [
                (0.524, -0.214, -0.794),
                (0.455, 0.016, -0.786),
                (0.446, 0.232, -0.87),
                (0.425, 0.312, -0.92),
            ]
        )
        for name, d, w, t, key in [
            ("Return post", 0, 0.078, 0.062, "Hide"),
            ("Rubber lip", -0.039, 0.015, 0.055, "Seal"),
            ("Iron rib", 0.007, 0.025, 0.073, "Trim"),
            ("Outer seal", 0.039, 0.016, 0.057, "Seal"),
        ]:
            kit._sweep(
                name,
                [(x + s * d, y, z + d * 0.45) for x, y, z in post],
                w,
                t,
                p[key],
                (s, 0, 0.45),
            )
        for y in (-0.093, 0.087, 0.182):
            x, z = (
                (0.455 - y * 0.30, -0.787)
                if y < 0
                else (0.458 - y * 0.065, -0.78 - y * 0.4)
            )
            kit._drum(
                "Return bolt",
                (x * s, y, z + 0.033),
                0.007,
                0.012,
                p["Bright trim"],
                n=6,
                axis=(-s * 0.45, 0, 1),
            )
        box(
            "Corner steel",
            (s * 0.547, 0.296, -0.884),
            (0.289, 0.238, 0.087),
            p["Hide dark"],
            r=0.027,
        )
        # Broad shoulder bow spans the adjustable projection edge.
        bow = path(
            [
                (0.639, -0.119, -0.586),
                (0.65, 0.066, -0.583),
                (0.642, 0.218, -0.59),
                (0.591, 0.337, -0.647),
                (0.489, 0.435, -0.746),
            ]
        )
        for name, d, w, t, key in [
            ("Shoulder casting", 0, 0.207, 0.107, "Hide dark"),
            ("Windshield seal", -0.069, 0.032, 0.123, "Seal"),
            ("Cage flange", -0.033, 0.05, 0.14, "Hide"),
            ("Weld rail", 0.012, 0.018, 0.12, "Trim"),
            ("Quarter seal", 0.066, 0.029, 0.125, "Seal"),
        ]:
            kit._sweep(
                name,
                [(x + s * d, y, z + d) for x, y, z in bow],
                w,
                t,
                p[key],
                (s, 0, 1),
            )
        for x, y, z in bow[1:-1]:
            kit._drum(
                "Bow stud",
                (x - s * 0.08, y, z + 0.018),
                0.011,
                0.014,
                p["Trim"],
                n=6,
                axis=(-s, 0, 1),
            )
        crown = path(
            [
                (0, 0.407, -1.135),
                (0.287, 0.407, -1.135),
                (0.393, 0.386, -0.989),
                (0.489, 0.435, -0.746),
            ]
        )
        kit._sweep("Roof return", crown, 0.119, 0.102, p["Hide dark"], (0, 1, 0))
        kit._sweep(
            "Brow seal",
            [(x, y - 0.059, z) for x, y, z in crown],
            0.027,
            0.105,
            p["Seal"],
            (0, 1, 0),
        )
        kit._sweep(
            "Latch cross tie",
            [post[2], (s * 0.489, 0.236, -0.77), bow[2]],
            0.062,
            0.071,
            p["Hide"],
            (0, 1, 0),
        )
        rail = path(
            [
                (0.489, 0.435, -0.746),
                (0.415, 0.478, -0.624),
                (0.356, 0.516, -0.43),
                (0.356, 0.516, 0.205),
                (0.39, 0.493, 0.522),
            ]
        )
        kit._sweep("Canopy rail", rail, 0.082, 0.081, p["Hide"], (1, 0, 0))
        kit._sweep(
            "Rail gasket",
            [(x - s * 0.039, y - 0.024, z) for x, y, z in rail],
            0.022,
            0.036,
            p["Seal"],
            (1, 0, 0),
        )
        for x, y, z in rail[1:4]:
            box("Rail saddle", (x, y, z), (0.106, 0.103, 0.09), p["Hide dark"], r=0.012)
            kit._drum(
                "Saddle bolt", (x, y - 0.053, z), 0.011, 0.01, p["Bright trim"], n=6
            )
        hoop = path(
            [
                (0.58, -0.035, 0.331),
                (0.58, 0.106, 0.331),
                (0.547, 0.271, 0.304),
                (0.475, 0.408, 0.266),
                (0.356, 0.516, 0.205),
            ]
        )
        kit._sweep("Roll cage", hoop + [spine[3]], 0.09, 0.077, p["Hide"], (0, 0, 1))
        kit._sweep(
            "Cage reinforcement",
            [(x, y, z - 0.042) for x, y, z in hoop],
            0.021,
            0.08,
            p["Hide dark"],
            (0, 0, 1),
        )
        pane(hoop, [(x, y, 0.522) for x, y, z in hoop])
        pane(bow, hoop)
        pane(rail[:2], [rail[3], rail[2]])
        pane(rail[2:], spine[2:])
        pane(crown, [spine[0], spine[1], spine[2], rail[2]])
        pane([post[3], post[2], post[1], post[0]], [bow[4], bow[3], bow[1], bow[0]])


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
        "--output", type=Path, default=ROOT / "cockpits/dist/cutlass_vr.glb"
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
    source = repo / "assets/studies/cutlass/r01/cabin/source.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _, forward, _ = bake.import_remaster_cabin(
        source, bevel_segments=1, hero_bevel_segments=1, wrap_y_up_to_z_up=True
    )
    kit.create_seat_eye_anchor()
    aperture()
    instruments(forward)
    p = finishes.ensure_bora_palette()
    p.update(Slate=p["Hide"], Gunmetal=p["Hide dark"], Charcoal=p["Hide dark"])
    p["Raw steel"] = p["Trim"]
    p["Amber low"] = p["Pilot yellow"]
    p["Red low"] = p["Pilot red"]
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
            ("Breaker", "Latch grip", "Power lever", "Headrest cheek", "Trim plate")
        ):
            obj.data.materials[0] = p["Oxide"]
        elif obj.name.startswith(
            ("Seat back", "Bucket", "Hip console", "Pressure plating", "Display tub")
        ):
            obj.data.materials[0] = p["Hide"]
        elif obj.name.startswith(("Latch handle", "Tank strap", "Heel stop")):
            obj.data.materials[0] = p["Hazard"]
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
    with TemporaryDirectory(prefix="cutlass-") as tmp:
        for label, group in (
            ("forward", forward),
            ("controls", hardware),
            ("tub", shell),
            ("pressure", pressure),
        ):
            images = bake.bake_atlas_group(
                group,
                "cutlass_" + label + "_atlas",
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
