"""Build Warhammer 71 from its original Bora forward cabin with Blender 3.3 and Cycles.

blender -b -P cockpits/generators/warhammer_vr.py -- [--output FILE]
Positions and dimensions below are glTF metres (+Y up, -Z forward).
"""

import argparse
from math import radians, sqrt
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


def aperture(p):
    """Wrap the five clear lights around the eye, with one continuous UV field.

    The source is traced in pinhole coordinates. Use the same x/depth and
    y/depth here so the hydraulic braces pass BETWEEN the projected lights.
    Dark returns lap behind each light and terminate inside the metal rim.
    """
    verts, uv, faces = [], [], []
    glass = kit._glazing()

    def at(x, y, radius):
        d = radius / sqrt(1 + x * x)
        return (x * d, y * d, -d)

    def light(bottom, top, cols):
        rows = 2
        start = len(verts)
        for j in range(rows + 1):
            v = j / rows
            left, right, y = [a + (b - a) * v for a, b in zip(bottom, top)]
            for i in range(cols + 1):
                x = left + (right - left) * i / cols
                k = len(verts)
                verts.append(at(x, y, 1.27))
                uv.append((0.5 + x / 2.16, (y + 0.26) / 0.60))
                if j and i:
                    faces.append((k - cols - 2, k - cols - 1, k, k - 1))
        # Overlap the screen a few millimetres from behind, then flare out
        # to the studded windshield trim. Each edge owns a continuous seal.
        for edge in range(4):
            # The outer jamb needs a deeper return down to the bench.
            outer = max(abs(x) for x in top[:2]) > 1
            width = 0.109 if outer else 0.061
            lower = 0.23 if outer else 0.081
            upper = 0.059
            layers = ((-0.003, 1.295), (0.008, 1.291), (None, 1.34))
            rings = [[] for _ in layers]
            for t in range(13):
                u = t / 12
                if edge < 2:
                    x = bottom[edge] * (1 - u) + top[edge] * u
                    y = bottom[2] * (1 - u) + top[2] * u
                else:
                    row = bottom if edge == 2 else top
                    x = row[0] * (1 - u) + row[1] * u
                    y = row[2]
                for ring, (d, radius) in zip(rings, layers):
                    # Interpolate all four corners of each expanded frame.
                    left, right = (-width, width) if d is None else (-d, d)
                    low, high = (-lower, upper) if d is None else (-d, d)
                    dx = (left, right)[edge] if edge < 2 else left * (1 - u) + right * u
                    dy = (
                        (low, high)[edge - 2] if edge >= 2 else low * (1 - u) + high * u
                    )
                    ring.append(at(x + dx, y + dy, radius))
            for a, b, key in zip(rings, rings[1:], ("Seal", "Hide dark")):
                kit._mesh(
                    "Windshield return",
                    a + b,
                    [(i, i + 1, i + 14, i + 13) for i in range(12)],
                    p[key],
                )
        if cols < 12:
            kit._mesh(
                "CANOPY_GLAZING",
                verts[start:],
                [tuple(i - start for i in f) for f in faces[-rows * cols :]],
                glass,
            )

    light((-0.216, 0.226, -0.163), (-0.38, 0.392, 0.301), 12)
    for s in SIDES:

        def row(a, b, y):
            return (a, b, y) if s == 1 else (-b, -a, y)

        light(row(0.366, 0.565, -0.213), row(0.54, 0.565, 0.294), 3)
        light(row(0.72, 1.07, -0.115), row(0.72, 1.07, 0.282), 3)
    kit._mesh(
        schema.SCREEN,
        verts,
        faces,
        kit._material("Projection", (0.002, 0.002, 0.003)),
        uv=uv,
    )


def instruments(forward):
    # Register to the octagonal front caps, just clear of the etched traces
    # and still inside the raised steel lips. Preserve the originals beneath.
    smoked = kit._material("Smoked phosphor", (0.004, 0.009, 0.003), 0.08, 0.18)
    for i, role in enumerate(("RADAR", "STATUS", "TARGET")):
        obj = bpy.data.objects["Phosphor tube" + (f".{i:03}" if i else "")]
        face = max(obj.data.polygons, key=lambda f: f.area * f.normal.z)
        ring = [obj.matrix_local @ obj.data.vertices[k].co for k in face.vertices]
        center = sum(ring, Vector()) / len(ring)
        pts = [v - center for v in ring]
        rx, ry = max(abs(v.x) for v in pts), max(abs(v.y) for v in pts)
        kit._mesh(
            "MFD_" + role,
            pts,
            [tuple(range(len(pts)))],
            smoked,
            center + face.normal * 0.00056,
            uv=[(0.5 + 0.5 * v.x / rx, 0.5 + 0.5 * v.y / ry) for v in pts],
        )
    colors = [
        (0.42, 0.014, 0.003),
        (0.48, 0.17, 0.006),
        (0.65, 0.25, 0.01),
        (0.04, 0.31, 0.015),
    ]
    for idx, suffix, color in zip((8, 11, 16, 19), schema.LEDS, colors):
        cell = bpy.data.objects[f"Readout mark.{idx:03}"]
        forward.remove(cell)
        cell.name = "LED_" + suffix
        cell.data.materials[0] = kit._material(
            cell.name + " lens", color, 0.1, 0.26, True
        )
        center = sum((v.co for v in cell.data.vertices), Vector()) / len(
            cell.data.vertices
        )
        for v in cell.data.vertices:
            v.co -= center
        cell.location += center


def box(name, pos, size, mat, parent=None, r=0.004, normal=None):
    return kit._box(name, pos, size, mat, parent, r, normal, segments=1)


def switch_bank(side, p):
    center = Vector((side * 0.310, -0.354, -0.354))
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
    kit.create_throttle_assembly(
        STYLE, (-0.333, -0.387, -0.075), (-0.333, -0.387, -0.25)
    )
    kit.create_flight_stick(STYLE, mount="center")
    box("Stick plinth", (0, -0.759, -0.38), (0.145, 0.29, 0.155), p["Slate"], r=0.018)
    box(
        "Boot flange", (0, -0.897, -0.38), (0.196, 0.035, 0.221), p["Gunmetal"], r=0.009
    )
    for side in SIDES:
        box(
            "Hip console",
            (side * 0.344, -0.711, -0.108),
            (0.242, 0.412, 0.666),
            p["Slate"],
            r=0.024,
        )
        box(
            "Deck gasket",
            (side * 0.344, -0.510, -0.096),
            (0.227, 0.024, 0.59),
            p["Seal"],
        )
        box(
            "Arm deck",
            (side * 0.344, -0.501, -0.069),
            (0.219, 0.019, 0.515),
            p["Gunmetal"],
        )
        switch_bank(side, p)
        box(
            "Knee console",
            (side * 0.373, -0.658, -0.61),
            (0.32, 0.36, 0.416),
            p["Hide dark"],
            r=0.022,
        )
        box(
            "Switch pedestal",
            (side * 0.31, -0.46, -0.355),
            (0.18, 0.13, 0.15),
            p["Panel"],
            r=0.011,
        )
        box(
            "Bench skirt",
            (side * 0.628, -0.65, -0.18),
            (0.39, 0.512, 1.32),
            p["Hide dark"],
            r=0.02,
        )
        box(
            "Hazard guard",
            (side * 0.31, -0.389, -0.293),
            (0.173, 0.022, 0.015),
            p["Hazard"],
            r=0.002,
        )
    comm = kit.create_mfd_unit(
        "MFD_COMMS", (0.152, -0.389, -0.759), (0.151, 0.092), True, STYLE
    )
    box(
        "Radio pedestal",
        (0, 0, -0.109),
        (0.186, 0.151, 0.163),
        p["Hide dark"],
        comm,
        0.012,
    )
    box(
        "Radio rack", (0.166, -0.54, -0.849), (0.22, 0.25, 0.2), p["Hide dark"], r=0.015
    )

    # A guarded bank of knurled rotary selectors beside the starboard elbow.
    tray = box("Trim plate", (0.333, -0.481, -0.155), (0.156, 0.016, 0.255), p["Slate"])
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
    box("Footwell", (0, -0.95, -0.34), (1.94, 0.07, 2.1), p["Charcoal"])
    box("Firewall", (0, -0.674, -1.159), (1.96, 0.696, 0.211), p["Slate"], r=0.024)
    box("Knee bay", (0, -0.541, -0.95), (0.64, 0.242, 0.24), p["Charcoal"], r=0.017)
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
    if pos[0] == 0:
        carrier.scale = (0.68,) * 3
    box("Badge rebate", (0, 0, 0.013), (0.173, 0.145, 0.008), p["Channel"], carrier)
    kit._quad(
        "Placard Bora",
        (0, 0.014, 0.018),
        0.111,
        0.111,
        finishes.create_faction_emblem_material("bora"),
        carrier,
    )
    stencil(carrier, "BORA / WARHAMMER", (0, -0.055, 0.018), 0.158, 0.021)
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
            s,
            STYLE,
            mats=p,
            x_wall=0.91,
            z_front=-0.82,
            z_back=0.55,
            y_floor=-0.94,
            y_sill=-0.045,
        )
        box(
            "Forward chine",
            (s * 0.94, -0.61, -0.886),
            (0.105, 0.68, 0.51),
            p["Hide dark"],
        )
        # Raked jamb at the outside of the original 16:9 composition.
        jamb = [(s * 0.412, -0.216, -0.602), (s * 0.419, 0.269, -0.644)]
        kit._sweep("Jamb core", jamb, 0.063, 0.057, p["Seal"], (1, 0, 0))
        kit._sweep(
            "Quarter jamb",
            [(x, y, z + 0.015) for x, y, z in jamb],
            0.042,
            0.055,
            p["Hide"],
            (1, 0, 0),
        )
        kit._sweep(
            "Hydraulic return",
            [(x + s * 0.012, y, z + 0.044) for x, y, z in jamb],
            0.006,
            0.006,
            p["Trim"],
            (1, 0, 0),
        )
        for y in (-0.175, -0.078, 0.025, 0.128, 0.223):
            box(
                "Jamb clamp",
                (s * (0.415 + 0.015 * y), y, -0.576 - 0.089 * y),
                (0.05, 0.011, 0.009),
                p["Panel"],
                r=0.001,
            )
        kit._beam(
            "Sill extension",
            (s * 0.405, -0.184, -0.638),
            (s * 0.925, -0.049, -0.811),
            0.063,
            0.058,
            p["Hide"],
        )
        box(
            "Side return",
            (s * 0.881, -0.176, -0.707),
            (0.11, 0.26, 0.242),
            p["Hide dark"],
        )
        # Armoured latch post and its seal bridge the gap to the roof rail.
        box(
            "Lock post",
            (s * 0.872, 0.14, 0.222),
            (0.092, 0.434, 0.241),
            p["Hide dark"],
            r=0.02,
        )
        box("Post flange", (s * 0.822, 0.139, 0.222), (0.026, 0.38, 0.214), p["Panel"])
        insignia(p, (s * 0.797, 0.104, 0.222), (-s, 0, 0))
        box(
            "Lock caution", (s * 0.806, 0.216, 0.222), (0.01, 0.033, 0.188), p["Hazard"]
        )
        box("Latch stop", (s * 0.805, -0.045, -0.285), (0.05, 0.085, 0.146), p["Oxide"])
        box(
            "Latch caution",
            (s * 0.779, -0.044, -0.285),
            (0.008, 0.047, 0.13),
            p["Hazard"],
        )
        box("Sill infill", (s * 0.912, -0.20, 0.254), (0.07, 0.34, 0.55), p["Hide"])
        for z in (-0.49, -0.407, 0.37, 0.449):
            kit._drum(
                "Rail nut",
                (s * 0.85, -0.051, z),
                0.015,
                0.017,
                p["Trim"],
                n=6,
                axis=(1, 0, 0),
            )
    for obj in meshes():
        if obj.name.startswith("Sill placard"):
            label = "CANOPY LOCK" if obj.location.x < 0 else "O2 / BUS"
            obj.data.materials[0] = p["Panel"]
            plate = kit._object("Sill lettering", None, (0, 0, 0), obj)
            plate.rotation_euler.x = -radians(90)
            stencil(plate, label, (0, 0, 0.0035), 0.21, 0.033)


def canopy(p):
    # Crown, sloping shoulders and lower rails share the same stations as
    # the glazing so no seams open between the panes when the pilot leans.
    glass = kit._glazing()
    stations = [
        (-0.755, 0.28),
        (-0.64, 0.329),
        (-0.34, 0.457),
        (-0.10, 0.51),
        (0.258, 0.51),
        (0.56, 0.493),
    ]
    spine = [(0, y, z) for z, y in stations]
    kit._sweep("Dorsal casting", spine, 0.208, 0.079, p["Hide"], (1, 0, 0))
    kit._sweep(
        "Dorsal duct",
        [(0, y - 0.04, z) for z, y in stations[2:]],
        0.145,
        0.024,
        p["Channel"],
        (1, 0, 0),
    )
    for i in range(12):
        z = -0.275 + i * 0.052
        y = 0.451 + min(z + 0.10, 0) * 0.22
        box(
            "Spine baffle",
            (0, y, z),
            (0.134, 0.025, 0.025),
            p["Trim" if i in (0, 11) else "Hide dark"],
        )
    box(
        "Header backing",
        (0, 0.296, -0.773),
        (1.82, 0.076, 0.079),
        p["Hide dark"],
        r=0.009,
    )
    box("Header seal", (0, 0.259, -0.789), (1.846, 0.014, 0.037), p["Seal"])
    insignia(p, (0, 0.274, -0.55), (0, -0.82, 1))
    for s in SIDES:
        ribs = []
        for z, y in stations:
            rib = [
                (0, y, z),
                (s * 0.32, y - 0.024, z),
                (s * 0.56, y - 0.048, z),
                (s * 0.754, y - 0.115, z),
                (s * 0.905, y - 0.217, z),
                (s * 0.91, -0.049, z),
            ]
            if z == -0.755:
                rib = [(s * x, 0.273, z) for x in (0, 0.32, 0.56, 0.754, 0.905)] + [
                    (s * 0.91, -0.065, z)
                ]
            ribs.append(rib)
            if z in (-0.755, -0.10, 0.258, 0.56):
                kit._sweep("Gunship bow", rib, 0.085, 0.073, p["Hide"], (0, 0, 1))
                kit._sweep(
                    "Bow seal",
                    [(x, h, k - 0.039) for x, h, k in rib],
                    0.017,
                    0.063,
                    p["Seal"],
                    (0, 0, 1),
                )
                kit._sweep(
                    "Bow wear strip",
                    [(x, h - 0.036, k) for x, h, k in rib[:4]],
                    0.022,
                    0.014,
                    p["Trim"],
                    (0, 0, 1),
                )
        for a, b in zip(ribs, ribs[1:]):
            kit._mesh(
                "CANOPY_GLAZING",
                a + b,
                [(i, i + 1, i + 7, i + 6) for i in range(5)],
                glass,
            )
        for idx in (1, 3, 4):
            rail = [r[idx] for r in ribs]
            kit._sweep("Roof stringer", rail, 0.078, 0.054, p["Hide dark"], (1, 0, 0))
            kit._sweep(
                "Rail gasket",
                [(x + s * 0.038, y, z) for x, y, z in rail],
                0.018,
                0.042,
                p["Seal"],
                (1, 0, 0),
            )
            for x, y, z in rail[2:5]:
                box("Arch saddle", (x, y, z), (0.093, 0.086, 0.085), p["Hide"], r=0.012)
                kit._drum(
                    "Arch lock", (x, y - 0.046, z), 0.013, 0.009, p["Bright trim"], n=6
                )
        for z in (-0.1, 0.258):
            box(
                "Roof caution",
                (s * 0.205, 0.446, z),
                (0.161, 0.014, 0.052),
                p["Hazard"],
            )
        # Fill the sill wedge between the outer bow and the inboard jamb.
        points = [
            (s * 0.405, -0.18, -0.64),
            (s * 0.91, -0.045, -0.795),
            (s * 0.91, -0.36, -0.795),
            (s * 0.405, -0.256, -0.64),
        ]
        box(
            "Jamb shoe",
            (s * 0.411, -0.21, -0.609),
            (0.09, 0.114, 0.121),
            p["Hide dark"],
            r=0.014,
        )
        box(
            "Jamb shoe lip",
            (s * 0.411, -0.181, -0.548),
            (0.078, 0.029, 0.008),
            p["Trim"],
            r=0.002,
        )
        kit._beam(
            "Quarter tie",
            (s * 0.417, 0.249, -0.641),
            (s * 0.458, 0.279, -0.763),
            0.081,
            0.061,
            p["Hide"],
        )
        kit._mesh("Quarter sill", points, [(0, 1, 2, 3)], p["Hide dark"])
        kit._mesh(
            "CANOPY_GLAZING",
            points[:2] + [(s * 0.91, 0.273, -0.755), (s * 0.418, 0.254, -0.641)],
            [(0, 1, 2, 3)],
            glass,
        )


def aft(p):
    kit.create_rear_pressure_bulkhead(
        STYLE, mats=p, z_back=0.55, half_width=0.95, y_floor=-0.94, crown_y=0.55
    )
    for s in SIDES:
        for x in (0.59, 0.754):
            box(
                "Rear reinforcement",
                (s * x, -0.073, 0.502),
                (0.086, 0.94, 0.08),
                p["Hide dark"],
                r=0.012,
            )
            box(
                "Egress warning",
                (s * x, 0.207, 0.457),
                (0.067, 0.133, 0.015),
                p["Hazard"],
            )
        box(
            "Headrest cheek",
            (s * 0.17, 0.013, 0.298),
            (0.055, 0.245, 0.124),
            p["Hide"],
            r=0.019,
        )
        box(
            "Restraint guard",
            (s * 0.17, 0.072, 0.233),
            (0.044, 0.059, 0.009),
            p["Hazard"],
        )
        tag = box(
            "Oxygen collar",
            (s * 0.366, -0.045, 0.335),
            (0.121, 0.075, 0.034),
            p["Channel"],
            normal=(0, 0, -1),
        )
        stencil(tag, "O2 / 71", (0, 0, 0.018), 0.107, 0.039)
    tag = box(
        "Headrest tag",
        (0, 0.025, 0.221),
        (0.202, 0.054, 0.017),
        p["Panel"],
        normal=(0, 0, -1),
    )
    stencil(tag, "BORA / WARHAMMER", (0, 0, 0.009), 0.19, 0.035)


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
        "--output", type=Path, default=ROOT / "cockpits/dist/warhammer_vr.glb"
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
    source = repo / "assets/studies/warhammer/r01/cabin/source.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _, forward, _ = bake.import_remaster_cabin(
        source, bevel_segments=1, hero_bevel_segments=1, wrap_y_up_to_z_up=True
    )
    kit.create_seat_eye_anchor()
    instruments(forward)
    p = finishes.ensure_bora_palette()
    p.update(Slate=p["Hide"], Gunmetal=p["Hide dark"], Charcoal=p["Panel"])
    p["Raw steel"] = p["Trim"]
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
    aperture(p)
    sidewalls(p)
    canopy(p)
    aft(p)
    pressure = [
        o
        for o in meshes()
        if o not in previous
        and not o.name.startswith(("Placard", "CANOPY_GLAZING", schema.SCREEN))
    ]
    # Preserve decal world transforms through the static carrier joins.
    bpy.context.view_layer.update()
    for obj in meshes():
        if obj.name.startswith("Placard"):
            world = obj.matrix_world.copy()
            obj.parent = None
            obj.matrix_world = world
    # Keep every source mesh and its layout. Limit extra bevel geometry
    # to the primary silhouette, castings and CRT rims.
    for obj in forward:
        if not obj.name.startswith(
            (
                "Pillar plate",
                "Beam plate",
                "Damper band",
                "Glare hood",
                "Tube lip",
                "Monitor surround",
                "Sill plate",
            )
        ):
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
    with TemporaryDirectory(prefix="warhammer-") as tmp:
        for label, group in (
            ("forward", forward),
            ("controls", hardware),
            ("tub", shell),
            ("pressure", pressure),
        ):
            images = bake.bake_atlas_group(
                group,
                "warhammer_" + label + "_atlas",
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
