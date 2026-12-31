"""Mako (Sable 18) pressurized courier cabin. Coordinates are glTF metres.

blender -b -P cockpits/generators/mako_vr.py -- --output cockpits/dist/mako_vr.glb
"""

import argparse
from math import cos, radians, sin, sqrt
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
sys.dont_write_bytecode = True
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "cockpits/schema")]
import locate_remastered  # noqa: E402
import cockpit_kit as kit  # noqa: E402
import cockpit_schema as schema  # noqa: E402
import remaster_bake as bake  # noqa: E402
import remaster_materials as finishes  # noqa: E402

STYLE = "mercenary"
SIDES = (-1, 1)
LIVE = ("BTN_", "LED_", "MFD_", "CANOPY_GLAZING", "Placard", "VIEWSCREEN_CURVED")


def meshes():
    return [o for o in bpy.context.scene.objects if o.type == "MESH"]


def box(name, pos, size, mat, parent=None, r=0.004, normal=None):
    return kit._box(name, pos, size, mat, parent, r, normal, segments=1)


def prepare_study(forward, p):
    # The study has 1,396 sub-millimetre fasteners (106,096 triangles alone).
    # Use each original head's perimeter and crown to make a five-facet cap.
    # No rivet instances, plate outlines or profile folds are discarded.
    for obj in forward:
        mesh = obj.data
        if obj.name.startswith("Rivet"):
            rim = [mesh.vertices[i].co.copy() for i in range(10, 20, 2)]
            tip = sum((v.co for v in mesh.vertices[30:]), Vector()) / 10
            mesh.clear_geometry()
            mesh.from_pydata(rim + [tip], [], [(i, (i + 1) % 5, 5) for i in range(5)])
            mesh.update()
        elif obj.name.startswith(("Column", "Plotter", "Corner post", "Head cover", "Module rack")):
            continue
        elif obj.name.startswith("Rolled edge") and max(abs(v.co.x) for v in mesh.vertices) < 1.33:
            continue
        else:
            # Keep the authored loft. Sub-pixel edge wear comes from the Cycles finish.
            obj.modifiers.clear()
        if mesh.materials[0].name == "Pip violet":
            mesh.materials[0] = p["Pip amber"]

    # Place the live plot in front of the original graticule but inside its
    # bezel. Use the actual clipped, tapered glass perimeter, including tilt.
    glass = bpy.data.objects["Plotter glass"]
    face = max(glass.data.polygons, key=lambda f: f.normal.z * f.area)
    ring = [
        glass.matrix_local @ glass.data.vertices[i].co + face.normal * 0.0012 for i in face.vertices
    ]
    center = sum(ring, Vector()) / len(ring)
    uv = []
    for v in ring:
        # Perspective-correct coordinates on the study's projected 62 x 82 plot.
        u = (320 - 686.21 * v.x / v.z - 278) / 62
        t = (470 - 240 - 686.21 * v.y / v.z) / 82
        uv.append(tuple(min(1, max(0, x)) for x in (u, t)))
    kit._mesh(
        "MFD_RADAR",
        [v - center for v in ring],
        [tuple(range(len(ring)))],
        kit._material("Green phosphor", (0.017, 0.042, 0.006), 0.1, 0.24, True),
        center,
        uv=uv,
    )

    colors = [(0.65, 0.018, 0.006), (0.74, 0.26, 0.012), (0.68, 0.42, 0.032), (0.07, 0.52, 0.075)]
    for index, suffix, color in zip((2, 7, 12, 17), schema.LEDS, colors):
        cell = bpy.data.objects[f"Circuit cell.{index:03d}"]
        forward.remove(cell)
        cell.name = "LED_" + suffix
        cell.data.materials[0] = kit._material(cell.name + " lens", color, 0.1, 0.22, True)
        center = sum((v.co for v in cell.data.vertices), Vector()) / len(cell.data.vertices)
        for v in cell.data.vertices:
            v.co -= center
        cell.location = center
        cell.modifiers.new("Lens facets", "TRIANGULATE")


def aperture():
    # Project the outer lip of both intersecting rings onto the cylinder.
    # The narrowest opening at each azimuth is the clear part of the feed.
    def slope(a, x, depth, r, height):
        d = r * r - (x * cos(a) - depth * sin(a)) ** 2
        return height / (x * sin(a) + depth * cos(a) + sqrt(d)) if d >= 0 else 1

    points, uv, faces = [], [], []
    radius = 1.34
    for i in range(-48, 49):
        a = radians(abs(i))
        lower = min(slope(a, 0, 0.895, 0.409, 0.2435), slope(a, 1.073, 0.90, 0.604, 0.353))
        upper = min(slope(a, 0, 0.723, 0.471, 0.343), slope(a, 1.062, 0.8, 0.609, 0.397))
        # Ease across the near-tangent junction of the two overhead lips.
        if 25 <= abs(i) <= 27:
            upper = min(upper, 0.324 - (abs(i) - 25) * 0.019)
        for y in (-lower + 0.010, upper - 0.009):
            points.append((radius * sin(radians(i)), radius * y, -radius * cos(a)))
            uv.append(((i + 48) / 96, (y + 0.26) / 0.61))
        if i > -48:
            j = len(points) - 2
            faces.append((j - 2, j, j + 1, j - 1))
    kit._mesh(schema.SCREEN, points, faces, kit._material("Projection", (0.002,) * 3), uv=uv)


def badge(p, pos, normal, size):
    base = box(
        "Crest mount",
        pos,
        (size + 0.016, size + 0.016, 0.023),
        p["Violet steel"],
        r=0.006,
        normal=normal,
    )
    kit._quad(
        "Placard mercenary",
        (0, 0, 0.012),
        size,
        size,
        finishes.create_faction_emblem_material("mercenary"),
        base,
    )


def label(text, pos, w, h, parent=None, normal=None):
    mat = kit._legend(text, (0.70, 0.42, 0.15))
    plate = kit._quad("Placard " + text, pos, w, h, mat, parent)
    if normal:
        kit.place_gltf(plate, pos, parent, normal)


def switch_bank(s, p):
    center = Vector((s * 0.331, -0.442, -0.378))
    n = Vector((-s * 0.27, 0.81, 0.56)).normalized()
    panel = box(
        "Breaker console",
        center - n * 0.035,
        (0.212, 0.132, 0.05),
        p["Bronze worn"],
        r=0.011,
        normal=n,
    )
    box("Knee wedge", (0, 0, -0.065), (0.198, 0.126, 0.115), p["Column steel"], panel, 0.012)
    box("Fascia", (0, 0, 0.025), (0.198, 0.115, 0.009), p["Charcoal"], panel)
    for x in SIDES:
        for y in SIDES:
            kit._drum(
                "Lock",
                (x * 0.09, y * 0.048, 0.031),
                0.004,
                0.004,
                p["Raw steel"],
                panel,
                6,
                (0, 0, 1),
                0,
            )
    labels = "AB MATCH NEAR RET PRI SEC CHAFF AUTO COM NAV CTR CFT".split()
    for k in range(6):
        i = k if s < 0 else k + 6
        offset = panel.rotation_quaternion @ Vector(
            ((k % 3 - 1) * 0.058, 0, 0.023 if k < 3 else -0.023)
        )
        position = center + Vector((offset.x, offset.z, -offset.y))
        color = (0.88, 0.085, 0.028) if i in (0, 6) else (0.89, 0.46, 0.075)
        key = kit.create_cockpit_button(
            "BTN_" + schema.BUTTONS[i], labels[i], position, n, STYLE, accent_rgb=color
        )
        key.parent.data.materials[0] = p["Weathered dark"]


def controls(p):
    kit.create_flight_stick(STYLE, mount="center")
    box("Gimbal tower", (0, -0.758, -0.38), (0.148, 0.31, 0.167), p["Column steel"], r=0.018)
    grip = kit.create_throttle_assembly(STYLE, (-0.36, -0.398, -0.08), (-0.36, -0.398, -0.241))
    for part in grip.children_recursive:
        if part.name.startswith(("Power lever", "Slider")):
            part.data.materials[0] = p["Raw steel"]
    for s in SIDES:
        box("Console", (s * 0.37, -0.707, -0.11), (0.24, 0.41, 0.69), p["Weathered dark"], r=0.022)
        box("Deck seal", (s * 0.37, -0.504, -0.084), (0.229, 0.024, 0.55), p["Seal"])
        box("Armrest", (s * 0.37, -0.499, -0.06), (0.217, 0.02, 0.51), p["Violet steel"])
        switch_bank(s, p)
        box(
            "Instrument shelf",
            (s * 0.355, -0.649, -0.625),
            (0.39, 0.275, 0.38),
            p["Column steel"],
            r=0.022,
        )
    for name, x, z, w, h in (
        ("STATUS", -0.205, -0.688, 0.157, 0.107),
        ("COMMS", -0.401, -0.594, 0.14, 0.101),
        ("TARGET", 0.279, -0.649, 0.215, 0.136),
    ):
        mfd = kit.create_mfd_unit("MFD_" + name, (x, -0.423, z), (w, h), True, STYLE)
        box("Scope cradle", (0, 0, -0.105), (w + 0.02, h + 0.024, 0.14), p["Charcoal"], mfd, 0.012)

    for s in SIDES:
        for j in range(5):
            box(
                "Console louvre",
                (s * 0.33, -0.509, -0.469 - j * 0.014),
                (0.129, 0.012, 0.007),
                p["Violet steel"],
                r=0.002,
            )
        kit.create_cable_bundle(
            STYLE,
            [(s * 0.492, -0.478 + 0.013 * sin(i * 0.32), -0.54 + i * 0.04) for i in range(13)],
            0.006,
        )
    tray = box("Trim board", (0.358, -0.48, -0.149), (0.161, 0.021, 0.257), p["Column steel"])
    for i in range(3):
        z = (i - 1) * 0.077
        kit._drum("Selector well", (-0.019, 0.011, z), 0.032, 0.006, p["Seal"], tray, rim=0)
        kit._drum("Selector", (-0.019, 0.026, z), 0.023, 0.031, p["Bronze"], tray, 12)
        box("Witness", (-0.019, 0.042, z - 0.009), (0.003, 0.002, 0.015), p["Chips"], tray, 0)
        for j in range(3):
            box(
                "Scale",
                (0.041, 0.012, z + (j - 1) * 0.012),
                (0.027, 0.003, 0.006),
                p["Pip green" if i == j else "Seal"],
                tray,
                0,
            )


def tub(p):
    kit.create_pilot_seat(STYLE, (0, -0.66, 0.134))
    box("Footwell", (0, -0.946, -0.506), (1.32, 0.08, 2.11), p["Charcoal"])
    box("Firewall", (0, -0.782, -1.17), (1.3, 0.4, 0.18), p["Weathered dark"])
    box("Column support", (0, -0.494, -1.087), (0.183, 0.27, 0.162), p["Column steel"], r=0.013)
    box("Rectifier", (0, -0.468, -0.979), (0.159, 0.172, 0.036), p["Charcoal"], r=0.011)
    for i in range(7):
        box(
            "Heat sink",
            (0, -0.404 - i * 0.019, -0.954),
            (0.14, 0.008, 0.023),
            p["Weathered"],
            r=0.002,
        )
    for s in SIDES:
        pedal = box(
            "Pedal",
            (s * 0.143, -0.784, -0.76),
            (0.122, 0.193, 0.036),
            p["Violet steel"],
            normal=(0, 0.49, 1),
        )
        box("Push rod", (s * 0.143, -0.801, -0.95), (0.068, 0.09, 0.39), p["Column steel"])
        for i in range(6):
            box("Tread", (0, 0.067 - i * 0.024, 0.018), (0.11, 0.011, 0.009), p["Seal"], pedal, 0)
        box("Heel stop", (0, -0.089, 0.021), (0.118, 0.012, 0.047), p["Raw steel"], pedal)

    kit.create_rear_pressure_bulkhead(STYLE, mats=p, y_floor=-0.94)
    for s in SIDES:
        box(
            "Ejection cheek",
            (s * 0.171, 0.014, 0.297),
            (0.053, 0.236, 0.12),
            p["Bronze worn"],
            r=0.016,
        )
        for y in (-0.068, 0.081):
            kit._socket((s * 0.17, y, 0.235), (0, 0, -1), kit.palette(STYLE))
        for y in (0.046, 0.032, 0.018):
            box("Escape stripe", (s * 0.171, y, 0.236), (0.045, 0.006, 0.003), p["Amber low"], r=0)
        label("O2", (s * 0.366, -0.011, 0.308), 0.072, 0.039, normal=(0, 0, -1))
    box("Harness bridge", (0, -0.138, 0.236), (0.15, 0.049, 0.019), p["Weathered dark"])
    label("EJECT", (0, -0.138, 0.225), 0.116, 0.034, normal=(0, 0, -1))


def walls(p):
    for s in SIDES:
        kit.create_armored_side_bulkhead(
            s, STYLE, mats=p, z_front=-0.77, y_floor=-0.94, y_sill=-0.015
        )
        badge(p, (s * 0.548, -0.186, -0.39), (-s, 0, 0), 0.14)
        box(
            "Lock bridge",
            (s * 0.58, -0.185, -0.39),
            (0.074, 0.172, 0.172),
            p["Column steel"],
            r=0.014,
        )
        kit._beam(
            "Chine",
            (s * 0.61, -0.68, -0.58),
            (s * 0.91, -0.68, -1.4),
            0.135,
            0.52,
            p["Weathered dark"],
        )
        box("Deck extension", (s * 0.98, -0.94, -1.13), (0.8, 0.09, 1.07), p["Charcoal"])
        box("Well return", (s * 0.565, -0.719, -1.33), (0.565, 0.536, 0.167), p["Column steel"])
        kit._sweep(
            "Sill return",
            [(s * 0.64, -0.04, -0.633), (s * 0.75, -0.17, -0.78), (s * 0.83, -0.34, -0.95)],
            0.116,
            0.133,
            p["Bronze"],
            (1, 0, 0),
        )
    for obj in meshes():
        if obj.name.startswith("Sill placard"):
            s = 1 if obj.location.x > 0 else -1
            bpy.data.objects.remove(obj, do_unlink=True)
            label(
                "LOCK / P" if s < 0 else "O2 / BUS",
                (s * 0.53, -0.133, -0.05),
                0.209,
                0.036,
                normal=(-s, 0, 0),
            )


def canopy(p):
    glass = kit._glazing()

    def pane(row, other):
        n = len(row)
        assert len(other) == n
        kit._mesh(
            "CANOPY_GLAZING",
            row + other,
            [(i, i + 1, i + n + 1, i + n) for i in range(n - 1)],
            glass,
        )

    # Close the space behind the alternating lips. Keep the return flanges
    # beyond the outermost Remastered shoulder hoops so their outlines survive.
    for name, y, height in (("Upper return", 0.875, 0.23), ("Lower return", -0.96, 0.78)):
        path = [(2.06 * sin(radians(a)), y, -2.06 * cos(radians(a))) for a in range(-50, 51, 5)]
        kit._sweep(name, path, height, 0.074, p["Weathered dark"], (0, 1, 0))
    # Close the recess between the overhead and shoulder hoops. The flange
    # steps down behind each outboard arch, clear of the forward profile.
    for s in SIDES:
        flange = [
            (s * 2.04 * sin(radians(a)), y, -2.04 * cos(radians(a)))
            for a, y in (
                (26, 0.866),
                (30, 0.795),
                (34, 0.736),
                (39, 0.702),
                (44, 0.691),
                (49, 0.686),
                (53, 0.686),
            )
        ]
        kit._sweep("Shoulder return", flange, 0.37, 0.092, p["Charcoal"], (0, 1, 0))
    for center, depth, radius, y, reach in (
        (0, 0.895, 0.419, -0.259, 126),
        (0, 0.723, 0.483, 0.356, 90),
    ):
        path = [
            (center + radius * sin(radians(a)), y, -depth - radius * cos(radians(a)))
            for a in range(-reach, reach + 1, 6)
        ]
        kit._sweep("Lip seal", path, 0.021, 0.021, p["Seal"], (0, 1, 0))

    spine = [
        (0, 0.487, -1.085),
        (0, 0.534, -0.82),
        (0, 0.562, -0.47),
        (0, 0.576, -0.15),
        (0, 0.575, 0.185),
        (0, 0.54, 0.52),
    ]
    kit._sweep("Keel", spine, 0.154, 0.074, p["Bronze"], (1, 0, 0))
    kit._sweep(
        "Air duct", [(0, y - 0.038, z) for x, y, z in spine], 0.108, 0.019, p["Seal"], (1, 0, 0)
    )
    for j in range(11):
        box(
            "Duct vane",
            (0, 0.52, -0.443 + j * 0.052),
            (0.103, 0.03, 0.028),
            p["Weathered"],
            r=0.005,
        )
    badge(p, (0, 0.454, -0.892), (0, -0.76, 0.65), 0.15)
    label("MAKO 18", (0, 0.474, -0.702), 0.14, 0.041, normal=(0, -0.95, 0.31))
    for s in SIDES:
        for x, d, r, y in ((1.073, 0.90, 0.614, -0.369), (1.062, 0.80, 0.621, 0.411)):
            kit._sweep(
                "Shoulder bead",
                [
                    (s * (x + r * sin(radians(a))), y, -d - r * cos(radians(a)))
                    for a in range(-100, 101, 8)
                ],
                0.023,
                0.023,
                p["Seal"],
                (0, 1, 0),
            )
        bow = [
            (s * x, y, z)
            for x, y, z in (
                (0.737, -0.325, -0.701),
                (0.775, -0.06, -0.661),
                (0.783, 0.154, -0.65),
                (0.765, 0.277, -0.662),
                (0.708, 0.383, -0.697),
                (0.618, 0.472, -0.772),
            )
        ]
        across = (s * 0.66, 0, 0.75)
        for name, shift, w, t, key in (
            ("Pressure bow", 0, 0.236, 0.119, "Weathered dark"),
            ("Glass seal", -0.116, 0.026, 0.128, "Seal"),
            ("Bow edge", -0.089, 0.044, 0.144, "Violet steel"),
            ("Bow web", -0.016, 0.081, 0.151, "Bronze"),
            ("Side seal", 0.112, 0.027, 0.129, "Seal"),
        ):
            kit._sweep(
                name, [Vector(v) + shift * Vector(across) for v in bow], w, t, p[key], across
            )
        for x, y, z in bow[1:-1]:
            kit._drum(
                "Bow bolt",
                (x - s * 0.065, y, z + 0.038),
                0.012,
                0.017,
                p["Raw steel"],
                n=6,
                axis=(-s, 0, 1),
                rim=0,
            )
        arch = [
            (s * x, y, z)
            for x, y, z in (
                (0, 0.502, -1.07),
                (0.197, 0.492, -1.03),
                (0.387, 0.477, -0.948),
                (0.536, 0.46, -0.834),
                (0.626, 0.455, -0.77),
            )
        ]
        kit._sweep("Crown", arch, 0.154, 0.138, p["Weathered dark"], (0, 1, 0))
        kit._sweep(
            "Skylight gasket",
            [(x, y + 0.067, z) for x, y, z in arch],
            0.033,
            0.155,
            p["Seal"],
            (0, 1, 0),
        )
        rail = [
            bow[-1],
            (s * 0.485, 0.487, -0.614),
            (s * 0.41, 0.501, -0.47),
            (s * 0.37, 0.525, -0.15),
            (s * 0.37, 0.525, 0.185),
            (s * 0.39, 0.501, 0.52),
        ]
        kit._sweep("Stringer", rail, 0.083, 0.083, p["Violet steel"], (1, 0, 0))
        kit._sweep(
            "Stringer seal",
            [(x - s * 0.036, y - 0.035, z) for x, y, z in rail],
            0.023,
            0.022,
            p["Seal"],
            (1, 0, 0),
        )
        for x, y, z in rail[1:5]:
            box("Splice", (x, y, z), (0.101, 0.098, 0.073), p["Bronze"], r=0.01)
            kit._drum("Nut", (x, y - 0.05, z), 0.012, 0.012, p["Raw steel"], n=6, rim=0)
        # The wide study ends outside the forward camera. Enclose its
        # shoulder ends in a curved quarter-light header with a rolled lip.
        header = [
            (s * 0.76, 0.293, -0.65),
            (s * 0.664, 0.252, -0.486),
            (s * 0.595, 0.217, -0.298),
            (s * 0.575, 0.197, -0.193),
        ]
        kit._sweep("Quarter header", header, 0.192, 0.074, p["Column steel"], (0, 1, 0))
        kit._sweep(
            "Header trim",
            [(x, y - 0.085, z) for x, y, z in header],
            0.042,
            0.086,
            p["Violet steel"],
            (0, 1, 0),
        )
        kit._sweep(
            "Header bead",
            [(x, y - 0.108, z) for x, y, z in header],
            0.017,
            0.081,
            p["Seal"],
            (0, 1, 0),
        )
        kit._sweep(
            "Lock spar",
            [(s * 0.59, 0, -0.215), header[-1], (s * 0.535, 0.353, -0.19), rail[3]],
            0.067,
            0.069,
            p["Bronze"],
            (0, 0, 1),
        )
        for x, y, z in header[1:]:
            kit._drum(
                "Header lock",
                (x - s * 0.036, y, z),
                0.013,
                0.024,
                p["Raw steel"],
                n=6,
                axis=(-s, 0, 0),
                rim=0,
            )
        kit._sweep(
            "Arch shoe",
            [
                (s * 0.294, 0.445, -0.723),
                (s * 0.40, 0.415, -0.681),
                (s * 0.533, 0.408, -0.646),
                (s * 0.652, 0.38, -0.658),
            ],
            0.147,
            0.114,
            p["Weathered"],
            (0, 1, 0),
        )
        for x, y, z in ((0.334, 0.429, -0.701), (0.56, 0.401, -0.65)):
            box("Shoe clamp", (s * x, y, z), (0.055, 0.158, 0.152), p["Violet steel"], r=0.009)
            kit._drum(
                "Shoe stud",
                (s * x, y, z + 0.078),
                0.013,
                0.012,
                p["Raw steel"],
                n=6,
                axis=(0, 0, 1),
                rim=0.001,
            )
        quarter = [
            (s * 0.58, -0.015, 0.327),
            (s * 0.575, 0.111, 0.32),
            (s * 0.55, 0.25, 0.307),
            (s * 0.507, 0.36, 0.264),
            (s * 0.45, 0.45, 0.227),
            rail[4],
        ]
        kit._sweep(
            "Quarter bow",
            quarter + [(s * 0.23, 0.56, 0.185), spine[4]],
            0.076,
            0.082,
            p["Bronze"],
            (0, 0, 1),
        )
        pane(quarter, [(x, y, 0.52) for x, y, z in quarter])
        pane(bow, quarter)
        pane(rail[:3], [rail[4], rail[3], rail[2]])
        pane(rail[1:], spine[1:])
        pane(arch, [Vector(spine[1]).lerp(Vector(rail[1]), i / 4) for i in range(5)])


def merge_static(group, name):
    # Keep animation hierarchies intact and retain every direct-UV quad's mount.
    keep = set()
    for obj in bpy.context.scene.objects:
        if obj.name.startswith(("STICK_", "THROTTLE_GRIP")):
            keep.update(obj.children_recursive)
        if obj.name.startswith(LIVE + ("STICK_", "THROTTLE_")):
            while obj:
                keep.add(obj)
                obj = obj.parent
    parts = [obj for obj in group if obj not in keep]
    bpy.ops.object.select_all(action="DESELECT")
    worlds = [obj.matrix_world.copy() for obj in parts]
    for obj, world in zip(parts, worlds):
        obj.parent = None
        obj.matrix_world = world
        obj.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.context.view_layer.update()
    bpy.ops.object.join()
    parts[0].name = "Mako " + name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "cockpits/dist/mako_vr.glb")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else [])
    output = args.output.resolve()
    repo = locate_remastered.find_remastered_root()
    if output.suffix.lower() != ".glb" or any(
        output.is_relative_to(base)
        for base in (repo, (ROOT.parent / "tachyon-remastered").resolve())
    ):
        parser.error("Choose a .glb file outside the Remastered checkout")
    source = locate_remastered.get_ship_refs(1, repo)["cabin_blend"].parent / "wide/source.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _, forward, _ = bake.import_remaster_cabin(
        source, bevel_segments=1, hero_bevel_segments=1, wrap_y_up_to_z_up=True
    )
    p = finishes.ensure_mercenary_palette()
    prepare_study(forward, p)
    kit.create_seat_eye_anchor()
    aperture()
    groups = {"forward": forward}
    for builder in (controls, tub, walls, canopy):
        before = set(meshes())
        builder(p)
        group = [o for o in meshes() if o not in before and not o.name.startswith(LIVE)]
        for obj in group:
            for mod in obj.modifiers:
                if mod.type == "BEVEL" and mod.width < 0.011:
                    mod.segments = 1
        groups[builder.__name__] = group
    live = [o for o in meshes() if o.name.startswith(LIVE)]
    bake._select(live)
    bpy.ops.object.convert(target="MESH")
    counts = {k: bake._triangles(v) for k, v in groups.items()}
    counts["live"] = bake._triangles(live)
    print("Mako triangles", counts, sum(counts.values()), flush=True)
    if sum(counts.values()) > schema.MAX_TRIANGLES:
        raise ValueError("Mako exceeds the triangle budget")
    bake.configure_cycles_gpu(samples=32, prefer_optix=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="mako-") as tmp:
        for name, group in groups.items():
            images = bake.bake_atlas_group(
                group,
                "mako_" + name + "_atlas",
                resolution=2048,
                samples=32,
                output_dir=tmp,
                smart_uv_margin=0.001 if name == "forward" else 0.003,
            )
            bake.verify_baked_textures(images)
            merge_static(group, name)
        bake.export_baked_glb(output)


if __name__ == "__main__":
    main()
