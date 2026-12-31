"""Build Poseidon from the r01 cabin and wide shoulder study with Blender 3.3 and Cycles.

blender -b -P cockpits/generators/poseidon_vr.py -- [--output FILE]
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


def cabin(repo):
    source = locate_remastered.get_ship_refs(5, repo)["cabin_blend"]
    root, forward, stats = bake.import_remaster_cabin(source, hero_bevel_segments=1)
    if stats["roundtrip_error_m"] > 1e-6:
        raise ValueError("Poseidon source transforms changed")

    # The saved scene is 4:3. Build just the two extra sill plates from
    # the wide render recipe, reusing the imported materials and eye frame.
    sys.path.insert(0, str(repo))
    from tools.studio import cabin as studio, poseidon_cabin as study

    studio.COLORS.update({m.name: m for m in bpy.data.materials})
    original = set(forward)
    study.shoulders()
    for obj in meshes():
        if obj not in original:
            obj.parent = root
            forward.append(obj)
    for obj in forward:
        # Keep the pressed profiles and the bevel on the scope. The small
        # studs keep their original centres but need fewer radial facets.
        if obj.name.startswith("Stud"):
            obj.modifiers.new("Rivet LOD", "DECIMATE").ratio = 0.24
        for mod in list(obj.modifiers):
            if mod.type == "BEVEL" and not obj.name.startswith(
                ("Scope bezel", "Head face")
            ):
                obj.modifiers.remove(mod)
    bpy.context.view_layer.update()
    return forward, study


def aperture():
    # Eye-relative slopes along the inner hoop, cut back at the hood
    # and the two shoulder plates. Continue into the seals outside 35°.
    profile = [
        (0, -0.157, 0.262),
        (4, -0.157, 0.262),
        (7, -0.18, 0.262),
        (11, -0.26, 0.262),
        (15, -0.305, 0.289),
        (19, -0.31, 0.316),
        (23, -0.31, 0.294),
        (27, -0.263, 0.243),
        (30, -0.197, 0.18),
        (32, -0.153, 0.125),
        (34, -0.107, 0.061),
        (35, -0.086, 0.023),
        (36, -0.155, 0.034),
        (40, -0.20, 0.13),
        (48, -0.31, 0.22),
    ]
    vertices, uv, faces = [], [], []
    for angle, low, high in [(-a, b, c) for a, b, c in profile[:0:-1]] + profile:
        a = radians(angle)
        depth = 1.25 * cos(a)
        j = len(vertices)
        for slope in (low, high):
            y = slope * depth
            vertices.append((1.25 * sin(a), y, -depth))
            uv.append((angle / 96 + 0.5, 0.5 + y / 0.9))
        if j:
            faces.append((j - 2, j, j + 1, j - 1))
    kit._mesh(
        "VIEWSCREEN_CURVED",
        vertices,
        faces,
        kit._material("Projection", (0.002, 0.002, 0.003)),
        uv=uv,
    )


def instruments(forward):
    # Retain the complete study (including the fixed phosphor marks)
    # under a live face traced from the original elliptical tube.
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
        center + Vector((0, 0, 0.00045)),
        uv=uv + [(0.5, 0.5)],
    )
    colors = [
        (0.38, 0.012, 0.005),
        (0.46, 0.16, 0.01),
        (0.03, 0.09, 0.24),
        (0.025, 0.24, 0.05),
    ]
    for index, suffix, color in zip((2, 4, 7, 11), schema.LEDS, colors):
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
    center = Vector((side * 0.329, -0.453, -0.372))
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
    box(
        "Stick plinth",
        (0, -0.759, -0.38),
        (0.145, 0.29, 0.155),
        p["Teal steel"],
        r=0.018,
    )
    box(
        "Boot flange",
        (0, -0.897, -0.38),
        (0.196, 0.035, 0.221),
        p["Brushed teal"],
        r=0.009,
    )
    for side in SIDES:
        box(
            "Hip console",
            (side * 0.37, -0.711, -0.108),
            (0.242, 0.412, 0.666),
            p["Teal steel"],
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
            p["Brushed teal"],
        )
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
            (side * 0.395, -0.474, -0.785),
            (0.337, 0.142, 0.148),
            p["Teal steel"],
            r=0.018,
        )
        # Cant the twin instrument pods inboard under the shoulder plates.
        for name, x, y, z, w, h in (
            [
                ("STATUS", 0.202, -0.446, -0.641, 0.15, 0.106),
                ("COMMS", 0.384, -0.439, -0.559, 0.119, 0.091),
            ]
            if side < 0
            else [("TARGET", 0.327, -0.443, -0.609, 0.238, 0.143)]
        ):
            unit = kit.create_mfd_unit(
                "MFD_" + name, (side * x, y, z), (w, h), True, STYLE
            )
            box(
                "Display plinth",
                (0, 0, -0.106),
                (w + 0.015, h + 0.015, 0.134),
                p["Teal steel"],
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
            [(side * 0.504, -0.439, -0.376 + i * 0.038) for i in range(14)],
            0.006,
        )
    # A guarded bank of knurled rotary selectors beside the starboard elbow.
    tray = box(
        "Trim plate", (0.365, -0.481, -0.155), (0.156, 0.016, 0.255), p["Teal steel"]
    )
    for i in range(3):
        z = -0.077 + i * 0.077
        kit._drum("Recess", (-0.019, 0.008, z), 0.031, 0.006, p["Seal"], tray)
        kit._drum("Trim", (-0.019, 0.02, z), 0.021, 0.025, p["Blue key"], tray, 12)
        box(
            "Witness",
            (-0.019, 0.033, z - 0.01),
            (0.003, 0.002, 0.014),
            p["Pale steel"],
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
    box("Firewall", (0, -0.688, -1.136), (1.47, 0.54, 0.08), p["Teal steel"], r=0.024)
    box("Knee bay", (0, -0.512, -0.872), (0.57, 0.14, 0.36), p["Charcoal"], r=0.017)
    # Recessed avionics drawer and shrouded cooling slots below the tube.
    drawer = box(
        "Scope supply",
        (0, -0.48, -0.831),
        (0.316, 0.091, 0.325),
        p["Teal dark"],
        r=0.023,
        normal=(0, -0.17, 1),
    )
    box("Air intake", (0, 0.046, 0), (0.26, 0.008, 0.18), p["Seal"], drawer)
    for i in range(8):
        box(
            "Louvre",
            (0, 0.055, i * 0.02 - 0.07),
            (0.241, 0.015, 0.011),
            p["Brushed teal"],
            drawer,
        )
    kit._quad(
        "GalSpan supply ID", (0, 0, 0.163), 0.177, 0.038, stencil("GS / 05"), drawer
    )
    for side in SIDES:
        for i in range(2):
            kit._drum(
                "Drawer fastener",
                (side * 0.127, 0.017 * (2 * i - 1), 0.163),
                0.006,
                0.006,
                p["Rubbed teal"],
                drawer,
                6,
                (0, 0, 1),
            )
        pedal = box(
            "Rudder pedal",
            (side * 0.147, -0.772, -0.729),
            (0.123, 0.201, 0.032),
            p["Brushed teal"],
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
            "Heel stop",
            (0, -0.092, 0.028),
            (0.12, 0.015, 0.053),
            p["Pale steel"],
            pedal,
        )
        for i in range(4):
            box(
                "Foot rail",
                (side * (0.095 + i * 0.034), -0.914, -0.628),
                (0.019, 0.009, 0.421),
                p["Brushed teal"],
            )


def stencil(label):
    mat = kit._legend(label, (0.74, 0.57, 0.31))
    tex = next(n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE")
    if tex.size[0] > 2048:
        tex.scale(2048, round(2048 * tex.size[1] / tex.size[0]))
        tex.pack()
    return mat


def sidewalls(p):
    for s in SIDES:
        kit.create_armored_side_bulkhead(
            s, STYLE, mats=p, z_front=-0.78, y_floor=-0.94, y_sill=-0.018
        )
        box(
            "Chine",
            (s * 0.68, -0.655, -0.933),
            (0.19, 0.59, 0.445),
            p["Teal dark"],
            r=0.022,
        )
        box(
            "Floor return",
            (s * 0.657, -0.95, -0.927),
            (0.21, 0.07, 0.46),
            p["Console steel"],
        )
        # A continuous stepped sill locks the outboard ends of the two
        # pressed shoulder plates into the flared pressure shell.
        path = [
            (s * 0.511, -0.141, -0.488),
            (s * 0.545, -0.173, -0.592),
            (s * 0.546, -0.281, -0.77),
            (s * 0.514, -0.39, -0.887),
            (s * 0.346, -0.475, -1.12),
        ]
        kit._sweep("Sill casting", path, 0.102, 0.158, p["Teal steel"], (0, 1, 0))
        kit._sweep(
            "Sill gasket",
            [(x, y + 0.047, z) for x, y, z in path],
            0.021,
            0.114,
            p["Seal"],
            (0, 1, 0),
        )
        box(
            "Sill backing",
            (s * 0.541, -0.366, -0.655),
            (0.196, 0.312, 0.405),
            p["Teal dark"],
            r=0.026,
        )

        plate = box(
            "Registry carrier",
            (s * 0.535, -0.175, 0.284),
            (0.211, 0.263, 0.078),
            p["Rubbed teal"],
            r=0.015,
            normal=(-s, 0, 0),
        )
        box("Registry gasket", (0, 0, 0.039), (0.194, 0.247, 0.009), p["Seal"], plate)
        kit._quad("GalSpan crest", (0, 0.024, 0.044), 0.176, 0.176, p["emblem"], plate)
        kit._quad(
            "GalSpan registry",
            (0, -0.089, 0.044),
            0.185,
            0.032,
            stencil("GALSPAN / POSEIDON"),
            plate,
        )

    # Direct UVs keep the kit placards legible independently of wall atlas density.
    for obj in meshes():
        if obj.name.startswith("Sill placard"):
            label = "CANOPY LOCK" if obj.location.x < 0 else "O2 / BUS"
            obj.data.materials[0] = stencil(label)
            for face in obj.data.polygons:
                for j in face.loop_indices:
                    x, y, _ = obj.data.vertices[obj.data.loops[j].vertex_index].co
                    obj.data.uv_layers.active.data[j].uv = (
                        (0.5 + x / 0.214, 0.5 + y / 0.036)
                        if face.normal.z > 0.99
                        else (0, 0)
                    )


def canopy(p, study):
    glass = kit._glazing()

    def skin(name, a, b, mat):
        n = len(a)
        assert n == len(b)
        kit._mesh(
            name, a + b, [(i, i + 1, i + n + 1, i + n) for i in range(n - 1)], mat
        )

    # The forehead guard is centred on the study's 7.9 mm offset seam.
    header = box(
        "Crown seat",
        (study.MIDDLE, 0.186, -0.578),
        (0.064, 0.064, 0.043),
        p["Rubbed teal"],
        r=0.006,
        normal=(0, -0.32, 1),
    )
    kit._quad("GalSpan crest", (0, 0, 0.022), 0.057, 0.057, p["emblem"], header)
    spine = [
        (0, 0.396, -0.832),
        (0, 0.422, -0.56),
        (0, 0.514, -0.298),
        (0, 0.546, -0.151),
        (0, 0.546, 0.241),
        (0, 0.535, 0.52),
    ]
    kit._sweep("Dorsal spar", spine, 0.177, 0.074, p["Teal steel"], (1, 0, 0))
    kit._sweep(
        "Heat exchanger",
        [(x, y - 0.037, z) for x, y, z in spine],
        0.132,
        0.021,
        p["Channel"],
        (1, 0, 0),
    )
    kit._sweep(
        "Header bridge",
        [(0, 0.214, -0.613), (0, 0.319, -0.55), (0, 0.448, -0.392)],
        0.165,
        0.1,
        p["Teal dark"],
        (1, 0, 0),
    )
    for i in range(10):
        box(
            "Cooling vane",
            (0, 0.493, -0.138 + i * 0.041),
            (0.113, 0.026, 0.023),
            p["Brushed teal"],
            r=0.005,
        )
    for s in SIDES:

        def mirror(line):
            return [(s * x, y, z) for x, y, z in line]

        # Extend the exact remaster hoop into a deep pressure flange.
        # Use the traced spline for the front edge, including the folded header.
        rim, crown = study.smooth(4, study.traced(study.RIM), study.traced(study.CROWN))
        if s > 0:
            rim, crown = [study.reflect(edge, study.MIDDLE) for edge in (rim, crown)]
        crown += [
            Vector((study.MIDDLE + s * 0.089, 0.234, -0.59)),
            Vector((study.MIDDLE, 0.234, -0.59)),
        ]
        kit._sweep(
            "Windshield seal",
            [(x, y, z - 0.005) for x, y, z in rim],
            0.009,
            0.01,
            p["Seal"],
            (0, 0, 1),
        )
        kit._sweep("Crown bead", crown, 0.024, 0.022, p["Rubbed teal"], (0, 0, 1))
        # Profile stations run from the sill up to the central spine.
        bow = mirror(
            [
                (0.58, -0.49, -0.29),
                (0.58, -0.16, -0.29),
                (0.58, -0.016, -0.29),
                (0.562, 0.163, -0.29),
                (0.521, 0.291, -0.29),
                (0.447, 0.391, -0.29),
                (0.345, 0.458, -0.29),
                (0.172, 0.501, -0.29),
                (0, 0.514, -0.29),
            ]
        )

        def station(t):
            k = min(int(t), len(bow) - 2)
            return Vector(bow[k]).lerp(Vector(bow[k + 1]), t - k)

        # Match the flange to the crown by arc length, without stretching
        # the tight bend where the side folds into the central beam.
        lengths = [0.0]
        for a, b in zip(crown, crown[1:]):
            lengths.append(lengths[-1] + (b - a).length)
        outer = [station(8 * d / lengths[-1]) for d in lengths]
        skin("Pressed canopy apron", crown, outer, p["Teal steel"])
        kit._sweep("Forward arch", bow, 0.084, 0.072, p["Brushed teal"], (0, 0, 1))
        kit._sweep(
            "Arch liner",
            [(x, y, z + 0.04) for x, y, z in bow],
            0.022,
            0.053,
            p["Seal"],
            (0, 0, 1),
        )
        for i in (3, 4, 5, 6, 7):
            x, y, z = bow[i]
            kit._drum(
                "Arch pin",
                (x, y, z + 0.043),
                0.01,
                0.009,
                p["Pale steel"],
                n=6,
                axis=(0, 0, 1),
            )
        # Cross braces at the crown transfer loads to the aft roll hoop.
        middle = mirror(
            [
                (0.58, -0.018, 0.196),
                (0.58, 0.173, 0.196),
                (0.537, 0.312, 0.196),
                (0.449, 0.426, 0.196),
                (0.341, 0.494, 0.196),
                (0.173, 0.532, 0.196),
                (0, 0.546, 0.196),
            ]
        )
        back = mirror(
            [
                (0.58, -0.018, 0.52),
                (0.58, 0.21, 0.52),
                (0.51, 0.38, 0.52),
                (0.39, 0.492, 0.52),
                (0.31, 0.516, 0.52),
                (0.173, 0.54, 0.52),
                (0, 0.54, 0.52),
            ]
        )
        kit._sweep("Canopy rib", middle, 0.068, 0.067, p["Teal steel"], (0, 0, 1))
        kit._sweep("Aft seal", back, 0.05, 0.048, p["Seal"], (0, 0, 1))
        skin("CANOPY_GLAZING", bow[2:], middle, glass)
        skin("CANOPY_GLAZING", middle, back, glass)
        rail = [bow[6], middle[4], back[4]]
        kit._sweep("Crown rail", rail, 0.076, 0.075, p["Teal dark"], (1, 0, 0))
        kit._sweep(
            "Rail piping",
            [(x - s * 0.032, y - 0.029, z) for x, y, z in rail],
            0.02,
            0.025,
            p["Rubbed teal"],
            (1, 0, 0),
        )
        for x, y, z in rail:
            box(
                "Rail anchor",
                (x, y, z),
                (0.112, 0.093, 0.107),
                p["Teal steel"],
                r=0.013,
            )
            kit._drum(
                "Anchor bolt", (x, y - 0.05, z), 0.012, 0.012, p["Pale steel"], n=6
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
        box(
            "Headrest cheek",
            (side * 0.17, 0.013, 0.298),
            (0.055, 0.245, 0.124),
            p["Teal steel"],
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
    parser.add_argument(
        "--output", type=Path, default=ROOT / "cockpits/dist/poseidon_vr.glb"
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
    bpy.ops.wm.read_factory_settings(use_empty=True)
    forward, study = cabin(repo)
    kit.create_seat_eye_anchor()
    aperture()
    instruments(forward)
    p = finishes.ensure_galspan_palette()
    p.update(
        {
            "Slate": p["Teal steel"],
            "Gunmetal": p["Brushed teal"],
            "Charcoal": p["Console steel"],
            "Raw steel": p["Pale steel"],
            "emblem": finishes.create_faction_emblem_material("galspan"),
        }
    )
    previous = set(meshes())
    controls(p)
    hardware = [
        o
        for o in meshes()
        if o not in previous and not o.name.startswith(("BTN_", "MFD_"))
    ]
    previous = set(meshes())
    tub(p)
    shell = [
        o for o in meshes() if o not in previous and not o.name.startswith("GalSpan ")
    ]
    previous = set(meshes())
    sidewalls(p)
    canopy(p, study)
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
    print("Evaluated triangles", bake._triangles(meshes()), flush=True)
    bake.configure_cycles_gpu(samples=32, prefer_optix=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    work = ROOT / ".local/wave5_poseidon"
    work.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="poseidon-", dir=work) as tmp:
        for label, group in (
            ("forward", forward),
            ("controls", hardware),
            ("tub", shell),
            ("pressure", pressure),
        ):
            images = bake.bake_atlas_group(
                group,
                "poseidon_" + label + "_atlas",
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
