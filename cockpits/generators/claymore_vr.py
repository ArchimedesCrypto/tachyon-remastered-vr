"""Build Claymore 10 from the original Bora splayed canopy and three-piece console with Blender 3.3 and Cycles.

blender -b -P cockpits/generators/claymore_vr.py -- [--output FILE]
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
    # Separate cylindrical spans for the windscreen and both quarter lights.
    # Coordinates are the Remaster 480-line eye projection, relative to the
    # principal point. The imported solid spars occupy the intervening arcs.
    vertices, uv, faces = [], [], []

    def pane(columns):
        for j, (x, bottom, top) in enumerate(columns):
            angle = atan(x / 686.21)
            depth = 1.34 * cos(angle)
            i = len(vertices)
            for h in (bottom, top):
                vertices.append((1.34 * sin(angle), h * depth / 686.21, -depth))
                uv.append((0.5 + angle / radians(96), (h + 175) / 470))
            if j:
                faces.append((i - 2, i, i + 1, i - 1))

    pane(
        [
            (x, max(-94, -94 + (abs(x - 5) - 115) * 4.2), 282)
            for x in (-195, -155, -115, -95, -55, -15, 0, 25, 65, 105, 125, 165, 205)
        ]
    )
    for side in SIDES:
        rim = [
            (245, -109, -97),
            (265, -112, -68),
            (300, -120, -26),
            (340, -130, 20),
            (362, -134, 47),
        ]
        # The wide-study upright divides each quarter light from its return.
        pane([(side * x, lo, hi) for x, lo, hi in rim[::side]])
        rim = [
            (493, -84, 196),
            (510, -78, 221),
            (550, -39, 257),
            (590, -5, 275),
            (640, 20, 280),
            (690, 28, 280),
            (735, 32, 280),
            (760, 32, 280),
        ]
        pane([(side * x, lo, hi) for x, lo, hi in rim[::side]])
    kit._mesh(
        "VIEWSCREEN_CURVED",
        vertices,
        faces,
        kit._material("Projection", (0.002, 0.002, 0.003)),
        uv=uv,
    )


def instruments(forward):
    # Preserve the graticule underneath the live surface, inside the tube lip.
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
        kit._material("Scope", (0.024, 0.054, 0.003)),
        center + face.normal * 0.00062,
        uv=uv + [(0.5, 0.5)],
    )
    colors = [
        (0.38, 0.012, 0.005),
        (0.46, 0.16, 0.01),
        (0.20, 0.26, 0.014),
        (0.025, 0.24, 0.05),
    ]
    for index, suffix, color in zip((1, 3, 0, 2), schema.LEDS, colors):
        cell = bpy.data.objects[f"Button cap.{index:03d}" if index else "Button cap"]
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
    center = Vector((side * 0.324, -0.447, -0.376))
    normal = Vector((-side * 0.22, 0.84, 0.55)).normalized()
    panel = box(
        "Switch cassette",
        center - 0.032 * normal,
        (0.245, 0.127, 0.046),
        p["Slate"],
        r=0.011,
        normal=normal,
    )
    box("Panel wedge", (0, 0, -0.062), (0.19, 0.12, 0.095), p["Charcoal"], panel, 0.012)
    box("Inset plate", (0, 0, 0.023), (0.228, 0.108, 0.006), p["Charcoal"], panel)
    for x in SIDES:
        for y in SIDES:
            kit._drum(
                "Captive screw",
                (0.105 * x, 0.046 * y, 0.027),
                0.004,
                0.003,
                p["Raw steel"],
                panel,
                6,
                (0, 0, 1),
                0,
            )
    # Two hinged, open safety hoods per cassette, flanking the live keys.
    for sign in SIDES:
        x = sign * 0.096
        box("Arming slot", (x, 0, 0.027), (0.024, 0.068, 0.005), p["Seal"], panel)
        kit._drum(
            "Arming spindle",
            (x, 0.028, 0.035),
            0.006,
            0.032,
            p["Trim"],
            panel,
            8,
            (1, 0, 0),
            0,
        )
        hood = box(
            "Flip up cover",
            (x, 0.037, 0.061),
            (0.029, 0.008, 0.056),
            p["Guard red"],
            panel,
        )
        hood.rotation_euler.x = radians(-18)
        for edge in SIDES:
            box(
                "Guard wing",
                (edge * 0.013, -0.006, 0),
                (0.004, 0.016, 0.053),
                p["Guard red"],
                hood,
            )
        box(
            "Safety band",
            (0, -0.005, 0.017),
            (0.025, 0.003, 0.009),
            p["Ochre"],
            hood,
            0,
        )
        kit._drum(
            "Toggle stem",
            (x, -0.011, 0.04),
            0.004,
            0.026,
            p["Trim"],
            panel,
            8,
            (0, 0, 1),
            0,
        )
        box("Arm toggle", (x, -0.011, 0.054), (0.014, 0.013, 0.014), p["Oxide"], panel)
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
            else (0.78, 0.22, 0.035)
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
        # Seat all three display shrouds below the wear pads.
        displays = (
            [
                ("STATUS", 0.148, -0.418, -0.651, 0.139, 0.092),
                ("COMMS", 0.329, -0.425, -0.593, 0.118, 0.087),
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
        "Instrument backing",
        (0, -0.473, -0.847),
        (0.99, 0.245, 0.137),
        p["Hide dark"],
        r=0.018,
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
    stencil(carrier, "BORA / CLAYMORE", (0, -0.055, 0.018), 0.158, 0.021)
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
            s, STYLE, mats=p, z_front=-0.73, y_floor=-0.94, y_sill=-0.034
        )
        insignia(p, (s * 0.516, -0.158, 0.271), (-s, 0, 0))
        box(
            "Badge socket",
            (s * 0.554, -0.158, 0.271),
            (0.058, 0.175, 0.207),
            p["Hide dark"],
            r=0.012,
        )
        # Reconstruct the wide study's outer uprights, beyond the original
        # 4:3 spars. A pair of scarfed sill returns rises to the canopy lock.
        foot = (s * 0.484, -0.19, -0.763)
        head = (s * 0.454, 0.31, -0.754)
        for name, dx, width, depth, key in [
            ("Quarter casting", 0, 0.066, 0.072, "Hide"),
            ("Inboard gasket", -0.03, 0.017, 0.068, "Seal"),
            ("Reinforcement", 0.012, 0.013, 0.082, "Trim"),
        ]:
            kit._sweep(
                name,
                [(x + s * dx, y, z) for x, y, z in (foot, head)],
                width,
                depth,
                p[key],
                (1, 0, 0),
            )
        for i in range(6):
            pt = Vector(foot).lerp(Vector(head), (i + 0.5) / 6)
            kit._drum(
                "Casting rivet",
                pt + Vector((-s * 0.013, 0, 0.037)),
                0.006,
                0.005,
                p["Trim"],
                n=6,
                axis=(0, 0, 1),
                rim=0,
            )
        toe = (s * 0.58, -0.034, -0.522)
        for key, dy, w in [("Hide dark", 0, 0.08), ("Seal", 0.04, 0.018)]:
            kit._sweep(
                "Sill return",
                [(x, y + dy, z) for x, y, z in (foot, toe)],
                w,
                0.09,
                p[key],
                (0, 1, 0),
            )
        kit._mesh(
            "Side armor",
            [foot, toe, (s * 0.58, -0.93, -0.52), (s * 0.484, -0.93, -0.763)],
            [(0, 1, 2, 3)],
            p["Hide dark"],
        )
        box(
            "Wing console return",
            (s * 0.491, -0.60, -0.829),
            (0.174, 0.647, 0.24),
            p["Hide dark"],
            r=0.014,
        )
        box(
            "Cheek reinforcement",
            (s * 0.513, -0.26, -0.658),
            (0.063, 0.3, 0.21),
            p["Hide dark"],
            r=0.018,
        )
        box(
            "Cheek inset", (s * 0.482, -0.273, -0.656), (0.009, 0.145, 0.161), p["Seal"]
        )
        for i in range(5):
            box(
                "Plenum vane",
                (s * 0.473, -0.322 + 0.024 * i, -0.656),
                (0.022, 0.012, 0.143),
                p["Hide"],
            )
        box(
            "Fuse stripe",
            (s * 0.525, -0.178, -0.05),
            (0.006, 0.015, 0.278),
            p["Hazard"],
        )
        box(
            "Latch warning",
            (s * 0.432, -0.010, -0.151),
            (0.009, 0.033, 0.061),
            p["Hazard"],
        )
        box(
            "Breech panel",
            (s * 0.536, -0.177, -0.408),
            (0.035, 0.211, 0.176),
            p["Panel"],
            r=0.012,
        )
        for i in range(3):
            z = -0.46 + 0.051 * i
            box("Fuse carrier", (s * 0.514, -0.18, z), (0.021, 0.142, 0.035), p["Hide"])
            box(
                "Squib cap",
                (s * 0.497, -0.15, z),
                (0.018, 0.057, 0.028),
                p["Guard red"],
            )
            box("Index", (s * 0.486, -0.14, z), (0.005, 0.009, 0.024), p["Ochre"], r=0)
        stencil(
            box(
                "Fuse label",
                (s * 0.51, -0.26, -0.409),
                (0.165, 0.035, 0.012),
                p["Seal"],
                normal=(-s, 0, 0),
            ),
            "ORD / SAFE",
            (0, 0, 0.007),
            0.15,
            0.024,
        )
    for obj in meshes():
        if obj.name.startswith("Sill placard"):
            label = "CANOPY LOCK" if obj.location.x < 0 else "O2 / BUS"
            obj.data.materials[0] = p["Panel"]
            plate = kit._object("Sill lettering", None, (0, 0, 0), obj)
            plate.rotation_euler.x = -radians(90)
            stencil(plate, label, (0, 0, 0.0035), 0.21, 0.033)


def canopy(p):
    kit.create_canopy_arch_and_bows(
        STYLE, mats=p, bow_azimuth_deg=48, shoulder_y=-0.034
    )
    box("Header casting", (0, 0.41, -0.808), (0.974, 0.159, 0.161), p["Hide"], r=0.031)
    box("Header seal", (0, 0.339, -0.819), (0.903, 0.034, 0.127), p["Seal"])
    release = box(
        "Jettison socket",
        (0, 0.49, -0.165),
        (0.208, 0.13, 0.024),
        p["Panel"],
        normal=(0, -1, 0.001),
    )
    stencil(release, "JETTISON", (0, 0.037, 0.013), 0.149, 0.024)
    for s in SIDES:
        box(
            "Release hinge",
            (s * 0.073, -0.016, 0.03),
            (0.027, 0.052, 0.052),
            p["Guard red"],
            release,
        )
    kit._drum(
        "Pull handle",
        (0, -0.016, 0.053),
        0.014,
        0.154,
        p["Hazard"],
        release,
        10,
        (1, 0, 0),
        0,
    )
    insignia(p, (0, 0.392, -0.699), (0, -0.48, 1))
    for s in SIDES:
        kit._beam(
            "Header knee",
            (s * 0.45, 0.36, -0.77),
            (s * 0.525, 0.306, -0.633),
            0.092,
            0.094,
            p["Hide dark"],
        )
        box("Header recess", (s * 0.24, 0.401, -0.725), (0.26, 0.097, 0.024), p["Seal"])
        for i in range(8):
            box(
                "Defog vane",
                (s * (0.143 + 0.028 * i), 0.402, -0.706),
                (0.016, 0.074, 0.023),
                p["Trim"],
                r=0.003,
            )
        box(
            "Header caution",
            (s * 0.24, 0.352, -0.712),
            (0.221, 0.014, 0.009),
            p["Hazard"],
        )
        kit._beam(
            "Spine stringer",
            (s * 0.078, 0.521, -0.427),
            (s * 0.078, 0.521, 0.44),
            0.04,
            0.046,
            p["Hide"],
        )
        for i in range(5):
            box(
                "Dorsal clamp",
                (s * 0.078, 0.501, -0.345 + 0.156 * i),
                (0.054, 0.025, 0.04),
                p["Trim"],
            )


def aft(p):
    kit.create_rear_pressure_bulkhead(STYLE, mats=p, y_floor=-0.94)
    patch = box(
        "Seat patch",
        (0, 0.019, 0.230),
        (0.13, 0.046, 0.004),
        p["Panel"],
        normal=(0, 0, -1),
    )
    stencil(patch, "BORA / 10", (0, 0, 0.0025), 0.106, 0.021)
    for s in SIDES:
        for i in range(10):
            box(
                "Cushion stitch",
                (s * 0.092, 0.083 - 0.014 * i, 0.231),
                (0.002, 0.008, 0.002),
                p["Hide"],
                r=0,
            )
        label = box(
            "Regulator tag",
            (s * 0.312, -0.004, 0.33),
            (0.082, 0.049, 0.008),
            p["Panel"],
            normal=(-s, 0, -1),
        )
        stencil(label, "O2", (0, 0, 0.005), 0.045, 0.025)
        box(
            "Cylinder warning",
            (0, -0.018, 0.005),
            (0.076, 0.008, 0.002),
            p["Hazard"],
            label,
            0,
        )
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
        "--output", type=Path, default=ROOT / "cockpits/dist/claymore_vr.glb"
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
    source = repo / "assets/studies/claymore/r01/cabin/source.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _, forward, _ = bake.import_remaster_cabin(
        source, bevel_segments=1, hero_bevel_segments=1, wrap_y_up_to_z_up=True
    )
    kit.create_seat_eye_anchor()
    aperture()
    instruments(forward)
    p = finishes.ensure_bora_palette()
    p.update(Slate=p["Hide"], Gunmetal=p["Hide dark"], Charcoal=p["Panel"])
    p["Raw steel"] = p["Trim"]
    previous = set(meshes())
    controls(p)
    hardware = [
        o
        for o in meshes()
        if o not in previous and not o.name.startswith(("BTN_", "MFD_", "Placard"))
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
    # Keep all 220 stud locations and all four rings of each domed head.
    # Six facets per ring suffice at the original sub-millimetre radius.
    for obj in forward:
        if obj.name.startswith("Stud"):
            mesh = obj.data
            assert len(mesh.vertices) == 48
            vertices = [v.co.copy() for v in mesh.vertices if v.index % 2 == 0]
            faces = [
                (j + i, j + (i + 1) % 6, j + 6 + (i + 1) % 6, j + 6 + i)
                for j in (0, 6, 12)
                for i in range(6)
            ]
            faces.extend([tuple(reversed(range(6))), tuple(range(18, 24))])
            mesh.clear_geometry()
            mesh.from_pydata(vertices, [], faces)
            mesh.update()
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
    with TemporaryDirectory(prefix="claymore-") as tmp:
        for label, group in (
            ("forward", forward),
            ("controls", hardware),
            ("tub", shell),
            ("pressure", pressure),
        ):
            images = bake.bake_atlas_group(
                group,
                "claymore_" + label + "_atlas",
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
