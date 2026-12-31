"""Build Pegasus from the GalSpan cabin study with Blender 3.3 and Cycles.

blender -b -P cockpits/generators/pegasus_vr.py -- [--output FILE]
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
    # The return at either end curves back inside the deep shoulder hoods.
    # Trace the lower cutout around the silver nose arch. The runtime projects
    # its panorama independently behind the complete cabin.
    verts, uv, faces = [], [], []
    profile = [
        (0, 1.04, -0.135, 0.456),
        (4, 1.04, -0.139, 0.316),
        (8, 1.04, -0.156, 0.243),
        (12, 1.04, -0.186, 0.225),
        (16, 1.04, -0.241, 0.192),
        (20, 1.02, -0.326, 0.119),
        (24, 0.98, -0.39, 0.042),
        (28, 0.91, -0.39, 0.068),
        (32, 0.80, -0.39, 0.106),
        (36, 0.71, -0.39, 0.134),
        (40, 0.86, -0.39, 0.34),
        (44, 0.9, -0.39, 0.36),
        (48, 0.93, -0.39, 0.36),
    ]
    for i in range(-12, 13):
        angle, radius, low, high = profile[abs(i)]
        a = radians(angle if i >= 0 else -angle)
        for y in (low, high):
            verts.append((radius * sin(a), y, -radius * cos(a)))
            uv.append(((i + 12) / 24, (y + 0.39) / 0.846))
        if i > -12:
            j = len(verts) - 2
            faces.append((j - 2, j, j + 1, j - 1))
    kit._mesh(
        "VIEWSCREEN_CURVED",
        verts,
        faces,
        kit._material("Projection", (0.002, 0.002, 0.003)),
        uv=uv,
    )


def instruments(forward):
    # Preserve the source scope, including its fixed phosphor marks. The
    # live raster sits just above the marks and inside the raised bezel.
    for obj in forward:
        if obj.name.startswith("Stud"):
            obj.modifiers.new("Distant rivet heads", "DECIMATE").ratio = 0.18
        if obj.name.startswith(
            (
                "Hood plank",
                "Keystone",
                "Cowl",
                "Arch rim",
                "Glazing land",
                "End trim",
                "End seal",
            )
        ):
            for mod in list(obj.modifiers):
                if mod.type == "BEVEL":
                    obj.modifiers.remove(mod)
    glass = bpy.data.objects["Scope glass"]
    face = max(glass.data.polygons, key=lambda f: f.area * f.normal.z)
    ring = [glass.matrix_local @ glass.data.vertices[i].co for i in face.vertices]
    n = len(ring)
    center = sum(ring, Vector()) / len(ring)
    points = [p - center for p in ring]
    rx, ry = max(abs(p.x) for p in points), max(abs(p.y) for p in points)
    print("Scope center", center, "projected radii", rx, ry)
    uv = [(0.5 + 0.5 * p.x / rx, 0.5 + 0.5 * p.y / ry) for p in points]
    faces = [(n, i, (i + 1) % n) for i in range(n)]
    kit._mesh(
        "MFD_RADAR",
        points + [(0, 0, 0)],
        faces,
        kit._material("Scope", (0.004, 0.006, 0.008)),
        center + Vector((0, 0, 0.00065)),
        uv=uv + [(0.5, 0.5)],
    )


def box(name, pos, size, mat, parent=None, r=0.004, normal=None):
    return kit._box(name, pos, size, mat, parent, r, normal, segments=1)


def switch_bank(side, p):
    center = Vector((side * 0.237, -0.460, -0.414))
    normal = Vector((-side * 0.31, 0.74, 0.63)).normalized()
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


def badge(p, pos, normal, size):
    plate = box(
        "Crown mount",
        pos,
        (size + 0.015, size + 0.015, 0.024),
        p["Rubbed teal"],
        r=0.008,
        normal=normal,
    )
    kit._quad(
        "GalSpan crest",
        (0, 0, 0.0125),
        size,
        size,
        finishes.create_faction_emblem_material("galspan"),
        plate,
    )
    return plate


def stencil(parent, pos, width):
    mat = kit._legend("GALSPAN / PEGASUS", (0.62, 0.74, 0.69))
    img = next(n.image for n in mat.node_tree.nodes if n.type == "TEX_IMAGE")
    if img.size[0] > 2048:
        img.scale(2048, round(2048 * img.size[1] / img.size[0]))
        img.pack()
    kit._quad("GalSpan stencil", pos, width, width * 0.117, mat, parent)


def controls(p):
    kit.create_throttle_assembly(
        STYLE, (-0.37, -0.398, -0.125), (-0.37, -0.398, -0.299)
    )
    kit.create_flight_stick(STYLE, (0.385, -0.521, -0.28), mount="sidestick")
    for side in SIDES:
        box(
            "Hip console",
            (side * 0.371, -0.716, -0.126),
            (0.24, 0.391, 0.69),
            p["Teal dark"],
            r=0.023,
        )
        box(
            "Deck gasket", (side * 0.37, -0.52, -0.11), (0.231, 0.023, 0.621), p["Seal"]
        )
        box(
            "Arm deck",
            (side * 0.37, -0.508, -0.11),
            (0.22, 0.018, 0.607),
            p["Brushed teal"],
        )
        box(
            "Elbow pad",
            (side * 0.374, -0.48, 0.069),
            (0.16, 0.045, 0.21),
            p["Blue key"],
            r=0.016,
        )
        switch_bank(side, p)
        box(
            "Knee console",
            (side * 0.303, -0.661, -0.592),
            (0.315, 0.222, 0.38),
            p["Teal dark"],
            r=0.032,
        )
        box(
            "Console wing",
            (side * 0.395, -0.54, -0.781),
            (0.4, 0.213, 0.28),
            p["Teal steel"],
            r=0.016,
        )
        for z in (-0.32, -0.17, -0.02, 0.13):
            box(
                "Deck lock", (side * 0.468, -0.495, z), (0.014, 0.008, 0.046), p["Seal"]
            )
        kit.create_cable_bundle(
            STYLE,
            [(side * 0.506, -0.462, -0.376 + i * 0.038) for i in range(14)],
            0.006,
        )
    for name, x, y, z, w, h in (
        ("STATUS", -0.276, -0.377, -0.682, 0.174, 0.112),
        ("COMMS", -0.473, -0.388, -0.605, 0.137, 0.1),
        ("TARGET", 0.308, -0.388, -0.67, 0.226, 0.141),
    ):
        unit = kit.create_mfd_unit("MFD_" + name, (x, y, z), (w, h), True, STYLE)
        box(
            "Display plinth",
            (0, 0, -0.106),
            (w + 0.015, h + 0.015, 0.134),
            p["Teal steel"],
            unit,
            0.012,
        )
    box(
        "Master caution panel",
        (0.006, -0.414, -0.94),
        (0.183, 0.048, 0.046),
        p["Teal dark"],
    )
    colors = [
        (0.48, 0.016, 0.005),
        (0.46, 0.18, 0.01),
        (0.03, 0.09, 0.24),
        (0.025, 0.24, 0.05),
    ]
    kit.create_led_cluster(
        [
            dict(
                name="LED_" + suffix,
                gltf_pos=(0.006 + (i - 1.5) * 0.04, -0.414, -0.917),
                accent_rgb=color,
            )
            for i, (suffix, color) in enumerate(zip(schema.LEDS, colors))
        ],
        STYLE,
    )
    badge(p, (0.006, -0.502, -0.92), (0, 0.44, 1), 0.084)


def tub(p):
    kit.create_pilot_seat(STYLE, (0, -0.66, 0.134))
    box("Footwell", (0, -0.95, -0.34), (1.96, 0.07, 2.02), p["Charcoal"])

    box("Firewall", (0, -0.731, -1.16), (1.96, 0.592, 0.125), p["Teal dark"], r=0.022)
    box(
        "Instrument trunk",
        (0.006, -0.671, -1.028),
        (0.278, 0.51, 0.164),
        p["Teal steel"],
        r=0.017,
    )
    box(
        "Caution bracket",
        (0.006, -0.461, -1.036),
        (0.199, 0.1, 0.071),
        p["Rubbed teal"],
    )
    box(
        "Scope foot",
        (0.006, -0.44, -0.98),
        (0.21, 0.072, 0.099),
        p["Teal dark"],
        r=0.01,
    )
    box(
        "Center console fascia",
        (0.006, -0.584, -0.944),
        (0.227, 0.273, 0.039),
        p["Brushed teal"],
        r=0.018,
    )
    for i in range(6):
        box(
            "Avionics vent",
            (0.006, -0.588 - i * 0.017, -0.922),
            (0.154, 0.009, 0.008),
            p["Seal"],
            r=0.002,
        )
    for side in SIDES:
        box(
            "Fascia rail",
            (0.006 + side * 0.119, -0.58, -0.935),
            (0.018, 0.299, 0.04),
            p["Rubbed teal"],
        )
        for i in range(6):
            box(
                "Floor anti-slip",
                (side * 0.087, -0.912, -0.198 - 0.043 * i),
                (0.154, 0.009, 0.023),
                p["Teal dark"],
            )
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


def sidewalls(p):
    for side in SIDES:
        kit.create_armored_side_bulkhead(
            side, STYLE, mats=p, z_front=-1.18, y_floor=-0.94, y_sill=-0.018
        )

        # Taper the sill into a continuous forward return under the arch.
        box(
            "Footwell return",
            (side * 0.795, -0.696, -1.109),
            (0.525, 0.562, 0.185),
            p["Teal dark"],
            r=0.014,
        )
        plate = badge(p, (side * 0.525, -0.183, 0.269), (-side, 0, 0), 0.158)
        box(
            "Insignia boss",
            (0, 0, -0.036),
            (0.191, 0.186, 0.052),
            p["Teal dark"],
            plate,
            0.012,
        )
        box(
            "Data plate",
            (0, -0.108, -0.012),
            (0.203, 0.037, 0.049),
            p["Brushed teal"],
            plate,
        )
        stencil(plate, (0, -0.108, 0.013), 0.187)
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
                        (0.5 + x / 0.214, 0.5 + y / 0.036)
                        if face.normal.z > 0.99
                        else (0, 0)
                    )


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

    spine = [
        (0, 0.472, -0.956),
        (0, 0.53, -0.56),
        (0, 0.557, -0.31),
        (0, 0.56, 0.19),
        (0, 0.523, 0.538),
    ]
    kit._sweep("Dorsal beam", spine, 0.096, 0.078, p["Teal steel"], (1, 0, 0))
    kit._sweep(
        "Spine recess",
        [(x, y - 0.04, z) for x, y, z in spine],
        0.069,
        0.013,
        p["Seal"],
        (1, 0, 0),
    )
    for i in range(12):
        box(
            "Cooling vane",
            (0, 0.506, -0.302 + i * 0.046),
            (0.074, 0.021, 0.026),
            p["Rubbed teal"],
        )
    badge(p, (0, 0.405, -0.865), (0, -0.43, 1), 0.102)
    for side in SIDES:

        def path(points):
            return [(side * x, y, z) for x, y, z in points]

        arch = path(
            [
                (
                    0.964 * sin(radians(a)),
                    0.465 - 0.068 * (a / 60) ** 2,
                    -0.964 * cos(radians(a)),
                )
                for a in range(0, 61, 5)
            ]
        )
        kit._sweep("Canopy header", arch, 0.176, 0.112, p["Teal steel"], (0, 1, 0))
        for off, w, d, key in (
            (-0.086, 0.022, 0.114, "Seal"),
            (-0.061, 0.028, 0.128, "Rubbed teal"),
            (0.083, 0.035, 0.116, "Teal dark"),
        ):
            kit._sweep(
                "Header trim",
                [(x, y + off, z) for x, y, z in arch],
                w,
                d,
                p[key],
                (0, 1, 0),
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

        # Continue the shoulder hoods around the aft quarter and into the
        # roll hoop. The clear roof panes run along both sides of the keel.
        quarter = path(
            [
                (0.581, -0.02, 0.27),
                (0.58, 0.135, 0.27),
                (0.543, 0.27, 0.27),
                (0.475, 0.386, 0.27),
                (0.367, 0.467, 0.27),
                (0.177, 0.528, 0.27),
                (0, 0.55, 0.27),
            ]
        )
        kit._sweep("Roll hoop", quarter, 0.098, 0.082, p["Teal steel"], (0, 0, 1))
        kit._sweep(
            "Hoop flange",
            [(x, y, z - 0.04) for x, y, z in quarter],
            0.032,
            0.091,
            p["Rubbed teal"],
            (0, 0, 1),
        )
        pane(quarter, [(x, y, 0.535) for x, y, z in quarter])
        pane(bow + [arch[10], arch[8]], quarter)
        rail = path(
            [
                (0.148, 0.423, -0.956),
                (0.15, 0.477, -0.56),
                (0.153, 0.504, -0.31),
                (0.172, 0.53, 0.19),
                (0.177, 0.515, 0.53),
            ]
        )
        pane(rail, spine)
        kit._sweep("Skylight seal", rail, 0.03, 0.037, p["Seal"], (1, 0, 0))
        for x, y, z in quarter[1:6]:
            kit._drum(
                "Hoop lock",
                (x, y, z - 0.06),
                0.012,
                0.013,
                p["Pale steel"],
                n=6,
                axis=(0, 0, 1),
            )


def aft(p):
    kit.create_rear_pressure_bulkhead(STYLE, mats=p, y_floor=-0.94)
    for side in SIDES:
        box(
            "Breathing manifold",
            (side * 0.276, 0.255, 0.448),
            (0.087, 0.089, 0.147),
            p["Teal dark"],
            r=0.012,
        )
        kit._drum(
            "Hose coupling",
            (side * 0.276, 0.255, 0.376),
            0.031,
            0.032,
            p["Pale steel"],
            n=10,
            axis=(0, 0, 1),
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
        if obj.name.startswith(
            ("STICK_", "THROTTLE_", "BTN_", "MFD_", "LED_", "GalSpan ")
        ):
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
        "--output", type=Path, default=ROOT / "cockpits/dist/pegasus_vr.glb"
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
    source = repo / "assets/studies/pegasus/r01/cabin/source.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _, forward, _ = bake.import_remaster_cabin(
        source, bevel_segments=1, hero_bevel_segments=1, wrap_y_up_to_z_up=True
    )
    kit.create_seat_eye_anchor()
    aperture()
    instruments(forward)
    p = finishes.ensure_galspan_palette()
    p.update(
        Slate=p["Teal steel"],
        Gunmetal=p["Rubbed teal"],
        Charcoal=p["Teal dark"],
        **{"Raw steel": p["Pale steel"]},
    )
    previous = set(meshes())
    controls(p)
    hardware = [
        o
        for o in meshes()
        if o not in previous
        and not o.name.startswith(("BTN_", "MFD_", "LED_", "GalSpan "))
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
    print(
        "Triangles",
        [bake._triangles(g) for g in (forward, hardware, shell, pressure, live)],
        flush=True,
    )
    bake.configure_cycles_gpu(samples=32, prefer_optix=False)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="pegasus-") as tmp:
        for label, group in (
            ("forward", forward),
            ("controls", hardware),
            ("tub", shell),
            ("pressure", pressure),
        ):
            images = bake.bake_atlas_group(
                group,
                "pegasus_" + label + "_atlas",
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
