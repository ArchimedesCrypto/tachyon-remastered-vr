"""Blender 3.3 cockpit builders. All public positions, offsets, sizes and
directions use glTF metres (+X right, +Y up, -Z forward). Blender is Z-up.
Run blender -b -P cockpit_kit.py -- --smoke-test .local/kit_smoke
"""

import math
from math import cos, sin
import os
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.dont_write_bytecode = True
if __package__:
    from . import remaster_materials as finishes
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import remaster_materials as finishes

PI = math.pi


def gltf_to_blender(x, y, z):
    """Inverse of export_yup=True, which exports Blender (X,Y,Z) as (X,Z,-Y)."""
    return (x, -z, y)


def place_gltf(obj, gltf_pos, parent=None, normal_dir=None):
    """Positions are parent-local if parent is supplied. Local glTF +Z faces out."""
    obj.parent = parent
    obj.location = gltf_to_blender(*gltf_pos)
    if normal_dir is not None:
        n = Vector(gltf_to_blender(*normal_dir))
        if n.length < 1e-7:
            raise ValueError("Zero normal")
        obj.rotation_mode = "QUATERNION"
        obj.rotation_quaternion = n.to_track_quat("-Y", "Z")
    return obj


def _material(name, rgb, metal=0.3, rough=0.4, glow=False):
    mat = bpy.data.materials.get(name)
    if mat:
        return mat
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    inputs = mat.node_tree.nodes["Principled BSDF"].inputs
    inputs["Base Color"].default_value = (*rgb, 1)
    inputs["Metallic"].default_value = metal
    inputs["Roughness"].default_value = rough
    if glow:
        inputs["Emission"].default_value = (*rgb, 1)
    return mat


def palette(style):
    """Keep the kit roles stable across the procedural Cycles finishes."""
    recipes = {
        "orion": (finishes.ensure_orion_palette, "Gunmetal", "Slate"),
        "galspan": (finishes.ensure_galspan_palette, "Brushed teal", "Panel"),
        "bora": (finishes.ensure_bora_palette, "Trim", "Panel"),
        "mercenary": (finishes.ensure_mercenary_palette, "Bronze", "Weathered dark"),
    }
    recipe, metal, plate = recipes[style.lower()]
    p = recipe()
    gear = finishes.ensure_glove_palette()
    return dict(
        metal=p[metal],
        carbon=p["Charcoal"],
        plate=p[plate],
        glass=p["Well"],
        light=p["Amber low"],
        accent=p["Seal"],
        legend=p["Amber"],
        steel=p["Raw steel"],
        rubber=gear["Grip rubber"],
        fabric=gear["Nomex"],
    )


def _object(name, data, pos, parent=None, normal=None):
    obj = bpy.data.objects.new(name, data)
    bpy.context.collection.objects.link(obj)
    return place_gltf(obj, pos, parent, normal)


def _mesh(
    name, verts, faces, mat, pos=(0, 0, 0), parent=None, normal=None, bevel=0, uv=None, segments=2
):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata([gltf_to_blender(*p) for p in verts], [], faces)
    mesh.update()
    mesh.materials.append(mat)
    layer = mesh.uv_layers.new()
    for face in mesh.polygons:
        axis = max(range(3), key=lambda i: abs(face.normal[i]))
        for j in face.loop_indices:
            i = mesh.loops[j].vertex_index
            x, y, z = verts[i]
            layer.data[j].uv = uv[i] if uv else ((z, y), (x, y), (x, z))[axis]
    obj = _object(name, mesh, pos, parent, normal)
    if bevel:
        mod = obj.modifiers.new("Edge radius", "BEVEL")
        mod.width = bevel
        mod.segments = segments
        mod.harden_normals = True
        mesh.use_auto_smooth = True
        obj.modifiers.new("Face normals", "WEIGHTED_NORMAL")
    obj.modifiers.new("Tangent triangles", "TRIANGULATE").keep_custom_normals = True
    return obj


def _box(name, pos, size, mat, parent=None, r=0.003, normal=None, segments=2):
    verts = [
        (x * size[0] / 2, y * size[1] / 2, z * size[2] / 2)
        for z in (-1, 1)
        for y in (-1, 1)
        for x in (-1, 1)
    ]
    faces = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    return _mesh(
        name, verts, faces, mat, pos, parent, normal, min(r, min(size) * 0.45), segments=segments
    )


def _drum(name, pos, radius, height, mat, parent=None, n=16, axis=(0, 1, 0), rim=0.001):
    # Lathed cylinder, local glTF +Y is the shaft.
    sections = [(radius, -height / 2), (radius, height / 2)]
    if rim:
        b = min(rim, height * 0.4, radius * 0.4)
        sections = [
            (radius - b, -height / 2),
            (radius, b - height / 2),
            (radius, height / 2 - b),
            (radius - b, height / 2),
        ]
    verts = [
        (r * math.cos(i * 2 * PI / n), y, -r * math.sin(i * 2 * PI / n))
        for r, y in sections
        for i in range(n)
    ]
    faces = [tuple(reversed(range(n))), tuple(range(len(verts) - n, len(verts)))]
    for j in range(0, len(verts) - n, n):
        for i in range(n):
            a, b = j + i, j + (i + 1) % n
            faces.append((a, b, b + n, a + n))
    obj = _mesh(name, verts, faces, mat, pos, parent)
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(
        Vector(gltf_to_blender(*axis)).normalized()
    )
    return obj


def _quad(name, pos, w, h, mat, parent=None):
    # Blender bottom-left (0,0) becomes top-left (0,0) in exported glTF.
    return _mesh(
        name,
        [(-w / 2, -h / 2, 0), (w / 2, -h / 2, 0), (w / 2, h / 2, 0), (-w / 2, h / 2, 0)],
        [(0, 1, 2, 3)],
        mat,
        pos,
        parent,
        uv=[(0, 0), (1, 0), (1, 1), (0, 1)],
    )


def create_seat_eye_anchor():
    return _object("SEAT_EYE_ANCHOR", None, (0, 0, 0))


def create_curved_viewscreen(
    distance=1.18, arc_deg=106.0, height=0.86, segs_x=48, segs_y=16, style="galspan"
):
    """Cylindrical screen. Exported TEXCOORD_0 runs left to right, top to bottom."""
    arc = math.radians(arc_deg)

    def strip(name, radius, low, high, ny, mat):
        verts, uv, faces = [], [], []
        for j in range(ny + 1):
            for i in range(segs_x + 1):
                u, v = i / segs_x, j / ny
                a = (u - 0.5) * arc
                verts.append((radius * math.sin(a), low + v * (high - low), -radius * math.cos(a)))
                uv.append((u, v))
                k = len(verts) - 1
                if i and j:
                    faces.append((k - segs_x - 2, k - segs_x - 1, k, k - 1))
        return _mesh(name, verts, faces, mat, uv=uv)

    h = height / 2
    return strip(
        "VIEWSCREEN_CURVED", distance, -h, h, segs_y, _material("Projection", (0.002, 0.002, 0.003))
    )


def create_pilot_seat(style, gltf_pos=(0, -0.66, 0.02)):
    m = palette(style)
    seat = _box("Bucket", gltf_pos, (0.49, 0.095, 0.465), m["metal"], r=0.036)
    for i in range(5):
        _box(
            "Seat pad",
            (0, 0.063, 0.155 - 0.082 * i),
            (0.355, 0.065, 0.079),
            m["fabric"],
            seat,
            0.022,
        )
        _box(
            "Spine pad",
            (0, 0.16 + 0.102 * i, 0.151),
            (0.345, 0.099, 0.077),
            m["fabric"],
            seat,
            0.024,
        )
    _box("Seat back", (0, 0.405, 0.214), (0.43, 0.83, 0.084), m["plate"], seat, 0.035)
    _box("Headrest", (0, 0.682, 0.143), (0.302, 0.212, 0.092), m["fabric"], seat, 0.039)
    _box("Suspension", (0, -0.133, 0), (0.285, 0.202, 0.31), m["plate"], seat, 0.015)
    for s in (-1, 1):
        _box("Runner", (s * 0.125, -0.242, 0), (0.059, 0.047, 0.57), m["metal"], seat)
        _box("Bolster", (s * 0.204, 0.265, 0.105), (0.085, 0.43, 0.155), m["fabric"], seat, 0.034)
        _box("Harness guide", (s * 0.11, 0.522, 0.104), (0.092, 0.045, 0.021), m["metal"], seat)
        _box("Slot", (s * 0.11, 0.522, 0.091), (0.071, 0.024, 0.011), m["glass"], seat)
        _box(
            "Hip bolster", (s * 0.204, 0.091, -0.065), (0.068, 0.09, 0.31), m["fabric"], seat, 0.029
        )
        _box(
            "Ejection guide", (s * 0.19, 0.41, 0.252), (0.028, 0.79, 0.055), m["metal"], seat, 0.007
        )
    return seat


def create_flight_stick(style, base_gltf_pos=(0, -0.60, -0.38), mount="center"):
    """Place the pivot at base_gltf_pos. Grip center is 19 cm above it."""
    if mount not in ("center", "sidestick"):
        raise ValueError(mount)
    m = palette(style)
    pivot = _object("STICK_PIVOT", None, base_gltf_pos)
    base = _box("Gimbal mount", base_gltf_pos, (0.133, 0.052, 0.145), m["plate"], r=0.012)
    _drum("Collar", (0, 0.028, 0), 0.061, 0.018, m["metal"], base, 24)
    for i in range(6):
        a = PI * (i + 0.5) / 3
        _drum(
            "Gimbal bolt",
            (0.054 * cos(a), 0.038, 0.054 * sin(a)),
            0.004,
            0.005,
            m["steel"],
            base,
            6,
        )
    for i in range(5):
        _drum(
            "Bellows",
            (0, 0.042 + i * 0.011, 0),
            0.048 - i * 0.005,
            0.012,
            m["rubber"],
            pivot,
            18,
            rim=0.004,
        )
    _drum("Shaft", (0, 0.109, 0), 0.018, 0.065, m["steel"], pivot)
    # Elliptical sections roll back into the heel, then flare at the crown.
    sections = [
        (-0.068, 0.023, 0.026, 0.006),
        (-0.052, 0.027, 0.031, 0.007),
        (-0.02, 0.024, 0.03, 0.005),
        (0.012, 0.022, 0.028, 0),
        (0.036, 0.025, 0.031, -0.005),
        (0.052, 0.031, 0.034, -0.006),
    ]
    points = [
        (w * cos(i * PI / 8), y, z - d * sin(i * PI / 8))
        for y, w, d, z in sections
        for i in range(16)
    ]
    faces = [tuple(reversed(range(16))), tuple(range(len(points) - 16, len(points)))]
    for row in range(0, len(points) - 16, 16):
        for i in range(16):
            a, b = row + i, row + (i + 1) % 16
            faces.append((a, b, b + 16, a + 16))
    grip = _mesh("STICK_GRIP", points, faces, m["rubber"], (0, 0.19, 0), pivot)
    for f in list(grip.data.polygons)[2:]:
        f.use_smooth = True
    _box("Palm shelf", (0, -0.061, 0.008), (0.079, 0.018, 0.086), m["carbon"], grip, 0.008)
    for i in range(3):
        _box(
            "Finger rib",
            (0, i * 0.019 - 0.042, -0.022),
            (0.044, 0.011, 0.019),
            m["rubber"],
            grip,
            0.005,
        )
    _box("Control crown", (-0.006, 0.066, -0.003), (0.086, 0.058, 0.081), m["plate"], grip, 0.018)
    _box("Control face", (-0.006, 0.067, 0.037), (0.075, 0.047, 0.012), m["carbon"], grip, 0.005)
    for i in range(2):
        _box(
            "Trigger stage",
            (0, 0.034 - i * 0.014, -0.045 + i * 0.004),
            (0.024, 0.017, 0.015),
            m["steel"],
            grip,
            0.005,
        )
    _box("Trigger bow", (0, 0.031, -0.065), (0.014, 0.058, 0.009), m["metal"], grip, 0.004)
    for y in (0.004, 0.056):
        _box("Guard return", (0, y, -0.047), (0.014, 0.009, 0.041), m["metal"], grip, 0.004)
    for w, h in ((0.03, 0.012), (0.012, 0.03)):
        _box("Castle hat", (-0.022, 0.068, 0.048), (w, h, 0.015), m["metal"], grip, 0.003)
    for title, z, radius, depth, mat in (
        ("Pickle collar", 0.047, 0.013, 0.011, m["metal"]),
        ("Recess", 0.052, 0.010, 0.003, m["glass"]),
        ("Weapon release", 0.054, 0.008, 0.005, _material("Oxide red", (0.29, 0.01, 0.005))),
    ):
        _drum(title, (0.013, 0.072, z), radius, depth, mat, grip, axis=(0, 0, 1))
    if mount == "sidestick":
        _box("Side plinth", (0, -0.096, 0), (0.146, 0.16, 0.2), m["carbon"], base, 0.017)
    return pivot


def create_throttle_assembly(
    style, rail_start_gltf=(-0.34, -0.385, -0.26), rail_end_gltf=(-0.34, -0.385, -0.45)
):
    """Endpoints describe grip travel. The track lies 82 mm below the grip."""
    m = palette(style)
    a, b = Vector(rail_start_gltf), Vector(rail_end_gltf)
    mid = (a + b) * 0.5
    length = (b - a).length
    _object("THROTTLE_RAIL_START", None, a)
    _object("THROTTLE_RAIL_END", None, b)
    root = _object("Fixed quadrant", None, mid, normal=a - b)
    _box("Track bed", (0, -0.1, 0), (0.133, 0.045, length + 0.105), m["plate"], root, 0.009)
    _box("Track slot", (0, -0.077, 0), (0.054, 0.01, length + 0.046), m["glass"], root)
    for s in (-1, 1):
        _drum(
            "Guide", (s * 0.035, -0.072, 0), 0.006, length + 0.048, m["steel"], root, axis=(0, 0, 1)
        )
    for i in range(11):
        _box(
            "Scale",
            (0.052, -0.076, length * (i / 10 - 0.5)),
            (0.015 if i % 5 == 0 else 0.008, 0.002, 0.003),
            m["legend"] if i % 5 == 0 else m["light"],
            root,
            0,
        )
    grip = _box("THROTTLE_GRIP", (0, 0, 0), (0.023, 0.025, 0.028), m["metal"], root, 0.006)
    for s in (-1, 1):
        for t in (-1, 1):
            _drum(
                "Bed lock",
                (s * 0.053, -0.076, t * (length / 2 + 0.036)),
                0.005,
                0.005,
                m["steel"],
                root,
                6,
            )
            _box(
                "Detent cheek",
                (s * 0.033, -0.067, -length * 0.39 + t * 0.009),
                (0.019, 0.014, 0.011),
                m["metal"],
                root,
            )
        _box("Slider", (s * 0.014, -0.051, 0), (0.018, 0.06, 0.04), m["metal"], grip)
        handle = _box(
            "Power lever",
            (s * 0.032, 0, 0),
            (0.061, 0.063, 0.08),
            m["metal"],
            grip,
            0.017,
            segments=3,
        )
        _box("Grip insert", (0, 0.024, 0), (0.05, 0.021, 0.064), m["rubber"], handle, 0.009)
        for i in range(4):
            _box(
                "Grip tread",
                (0, 0.034, (i - 1.5) * 0.012),
                (0.042, 0.004, 0.005),
                m["carbon"],
                handle,
                0.001,
            )
        _box("Index", (0, 0.007, 0.04), (0.021, 0.003, 0.002), m["light"], handle, 0)
    for z in (-0.017, 0.012):
        _drum("Thumb hat", (0.063, 0, z), 0.01, 0.014, m["metal"], grip, axis=(1, 0, 0))
    _drum("Tension dial", (-0.042, -0.065, length * 0.55), 0.018, 0.028, m["metal"], root, 24)
    _box("Witness", (-0.042, -0.05, length * 0.55), (0.003, 0.003, 0.015), m["light"], root)
    return grip


def create_mfd_unit(name, gltf_pos, size=(0.17, 0.14), tilt_to_eye=True, style="galspan"):
    m = palette(style)
    w, h = size
    screen = _quad(
        name, gltf_pos, w, h, _material("Smoked glass", (0.004, 0.005, 0.006), 0.08, 0.18)
    )
    if tilt_to_eye:
        place_gltf(screen, gltf_pos, normal_dir=-Vector(gltf_pos))
    _box("Display tub", (0, 0, -0.026), (w + 0.043, h + 0.043, 0.048), m["plate"], screen, 0.012)
    for s in (-1, 1):
        _box(
            "Bezel", (s * (w / 2 + 0.009), 0, 0.002), (0.018, h + 0.03, 0.019), m["carbon"], screen
        )
        _box(
            "Bezel", (0, s * (h / 2 + 0.009), 0.002), (w + 0.01, 0.018, 0.019), m["carbon"], screen
        )
        for t in (-1, 1):
            p = (s * (w / 2 + 0.01), t * (h / 2 + 0.01), 0.013)
            _drum("Hex lock", p, 0.005, 0.005, m["metal"], screen, 6, (0, 0, 1))
            _drum("Socket", (*p[:2], 0.016), 0.0025, 0.001, m["glass"], screen, 6, (0, 0, 1), 0)
    _box("Sun shield", (0, h / 2 + 0.018, 0.013), (w + 0.048, 0.011, 0.046), m["metal"], screen)
    _box("Data link", (0, -h / 2 - 0.009, 0.013), (w * 0.28, 0.003, 0.002), m["light"], screen, 0)
    return screen


def _legend(label, color):
    # The kit exports directly, so use authored UVs instead of Generated coordinates.
    mat = finishes.create_backlit_stencil_material("Stencil " + label, label, color, power=0.48)
    tree = mat.node_tree
    tex = next(n for n in tree.nodes if n.type == "TEX_IMAGE")
    for socket in (tex.inputs["Vector"], tree.nodes["Principled BSDF"].inputs["Emission Strength"]):
        for link in list(socket.links):
            tree.links.remove(link)
    inputs = tree.nodes["Principled BSDF"].inputs
    inputs["Emission Strength"].default_value = 0.48
    # Use core glTF dielectric reflectance. Blender 3.3 can import the specular
    # extension on these dark keys as NaN, washing out the emissive legends.
    inputs["Specular"].default_value = 0.5
    inputs["IOR"].default_value = 1.5
    return mat


def create_cockpit_button(name, label, gltf_pos, normal_dir, style, kind="push", accent_rgb=None):
    """Local -Z presses the cap into its stationary metal socket."""
    if kind not in ("push", "toggle"):
        raise ValueError(kind)
    m = palette(style)
    frame = _box(
        "Switch well", gltf_pos, (0.049, 0.036, 0.016), m["metal"], normal=normal_dir, segments=1
    )
    frame.location += frame.rotation_quaternion @ Vector((0, 0.009, 0))
    _box("Gasket", (0, 0, 0.008), (0.045, 0.032, 0.004), m["accent"], frame, 0.001, segments=1)
    mat = _legend(label, accent_rgb if accent_rgb is not None else (0.83, 0.4, 0.08))
    cap = _box(name, (0, 0, 0.009), (0.04, 0.027, 0.012), mat, frame, 0.003, segments=1)
    # Reserve black border texels for sides and bevels. The emissive map is
    # attached to the animated node so the hover gain applies to the legend.
    mesh = cap.data
    for face in mesh.polygons:
        for j in face.loop_indices:
            x, _, z = mesh.vertices[mesh.loops[j].vertex_index].co
            mesh.uv_layers.active.data[j].uv = (
                (0.5 + x / 0.04, 0.5 + z / 0.023) if face.normal.y < -0.99 else (0.02, 0.02)
            )
    if kind == "toggle":
        _box("Toggle tab", (0, -0.01, 0.007), (0.026, 0.004, 0.006), m["accent"], cap, 0.001)
    return cap


def create_button_panel(buttons_spec, style):
    """Iterable of dicts matching create_cockpit_button, excluding style."""
    return [create_cockpit_button(style=style, **spec) for spec in buttons_spec]


def create_led_cluster(leds_spec, style):
    """Dicts with name, gltf_pos, optional normal_dir and accent_rgb."""
    m = palette(style)
    result = []
    for spec in leds_spec:
        name = spec["name"]
        case = _box(
            "Indicator guard",
            spec["gltf_pos"],
            (0.034, 0.019, 0.018),
            m["carbon"],
            normal=spec.get("normal_dir", (0, 0, 1)),
        )
        _box("Lens rim", (0, 0, 0.009), (0.029, 0.015, 0.006), m["metal"], case)
        color = spec.get("accent_rgb", (1, 0.19, 0.025))
        result.append(
            _box(
                name,
                (0, 0, 0.013),
                (0.024, 0.01, 0.006),
                _material(name + "_lens", color, 0.1, 0.22, True),
                case,
                0.002,
            )
        )
    return result


def create_console_shell(style, gltf_pos, size, normal_dir=(0, 0, 1)):
    """Beveled enclosure with inset face, inlaid rails and fasteners."""
    m = palette(style)
    w, h, d = size
    shell = _box("Monocoque", gltf_pos, size, m["plate"], r=0.018, normal=normal_dir, segments=3)
    _box("Inset", (0, 0, d / 2), (w - 0.024, h - 0.024, 0.009), m["carbon"], shell)
    for s in (-1, 1):
        _box("Rail", (0, s * (h / 2 - 0.008), d / 2), (w - 0.044, 0.007, 0.006), m["metal"], shell)
        for t in (-1, 1):
            _drum(
                "Lock",
                (s * (w / 2 - 0.021), t * (h / 2 - 0.017), d / 2 + 0.005),
                0.0045,
                0.004,
                m["metal"],
                shell,
                6,
                (0, 0, 1),
            )
    if style.lower() == "bora":
        for i in range(int((w - 0.06) / 0.018)):
            stripe = _box(
                "Caution",
                (-w / 2 + 0.035 + i * 0.018, h / 2 - 0.022, d / 2 + 0.005),
                (0.009, 0.014, 0.001),
                m["legend"],
                shell,
                0,
            )
            stripe.rotation_euler.y = -0.45
    return shell


def create_rivet_strip(style, start, end, count=8, normal_dir=(0, 0, 1)):
    m = palette(style)
    return [
        _drum(
            "Rivet",
            Vector(start).lerp(Vector(end), i / max(1, count - 1)),
            0.005,
            0.004,
            m["metal"],
            n=8,
            axis=normal_dir,
        )
        for i in range(count)
    ]


def create_cable_bundle(style, points, radius=0.005, count=3):
    """Swept insulated cables along a glTF polyline, with staggered braid."""
    return _loom(palette(style), points, radius, count)


def _loom(m, points, radius, count):
    path = [Vector(p) for p in points]
    result = []
    for k in range(count):
        verts, faces = [], []
        for j, p in enumerate(path):
            axis = (path[min(j + 1, len(path) - 1)] - path[max(0, j - 1)]).normalized()
            if not j:
                u = axis.orthogonal().normalized()
            v = axis.cross(u).normalized()
            u = v.cross(axis)
            angle = k * 2 * PI / count + j * 0.32
            center = p + (u * math.cos(angle) + v * math.sin(angle)) * radius * count * 0.39
            for i in range(8):
                a = i * PI / 4
                verts.append(center + radius * (u * math.cos(a) + v * math.sin(a)))
                if j:
                    b, c = j * 8 + i, j * 8 + (i + 1) % 8
                    faces.append((b - 8, c - 8, c, b))
        result.append(_mesh("Loom", verts, faces, m["accent" if k == 0 else "carbon"]))
    return result


def _armor(style, mats):
    """Accept either kit roles or a full remaster recipe palette."""
    m = palette(style)
    m["red"] = finishes.ensure_orion_palette()["Red low"]
    for key, role in {
        "Slate": "plate",
        "Gunmetal": "metal",
        "Charcoal": "carbon",
        "Raw steel": "steel",
        "Seal": "accent",
        "Amber low": "light",
        "Red low": "red",
        "Well": "glass",
    }.items():
        if mats and key in mats:
            m[role] = mats[key]
    if mats:
        m.update(mats)
    return m


def _beam(name, a, b, width, height, mat):
    a, b = Vector(a), Vector(b)
    return _box(
        name,
        (a + b) / 2,
        (width, height, (b - a).length),
        mat,
        normal=b - a,
        r=min(width, height) * 0.18,
        segments=1,
    )


def _sweep(name, points, width, thickness, mat, across):
    """Continuous chamfered rail. Project a reference axis onto each joint plane."""
    points = list(map(Vector, points))
    verts, faces = [], [tuple(reversed(range(8)))]
    profile = [
        (-0.7, -1),
        (0.7, -1),
        (1, -0.7),
        (1, 0.7),
        (0.7, 1),
        (-0.7, 1),
        (-1, 0.7),
        (-1, -0.7),
    ]
    for j, p in enumerate(points):
        tangent = (points[min(j + 1, len(points) - 1)] - points[max(0, j - 1)]).normalized()
        v = tangent.cross(Vector(across)).normalized()
        u = v.cross(tangent)
        verts.extend(p + u * (x * width / 2) + v * (y * thickness / 2) for x, y in profile)
        if j:
            for i in range(8):
                a, b = j * 8 + i, j * 8 + (i + 1) % 8
                faces.append((a - 8, b - 8, b, a))
    faces.append(tuple(range(len(verts) - 8, len(verts))))
    return _mesh(name, verts, faces, mat)


def _socket(pos, normal, m):
    _drum("Socket recess", pos, 0.012, 0.004, m["accent"], n=10, axis=normal, rim=0)
    _drum(
        "Hex bolt", Vector(pos) + Vector(normal) * 0.003, 0.007, 0.005, m["steel"], n=6, axis=normal
    )


def create_armored_side_bulkhead(
    side, style, *, mats=None, x_wall=0.58, z_front=-0.88, z_back=0.52, y_floor=-0.76, y_sill=0.08
):
    """Build one side from the deck to the window seal. Return its backing plate."""
    if side not in (-1, 1):
        raise ValueError("side must be -1 (port) or +1 (starboard)")
    m = _armor(style, mats)
    inward = (-side, 0, 0)

    def at(depth, drop, z):
        return (side * (x_wall - depth), y_sill - drop, z)

    knee = max(z_front + 0.01, -0.60)
    height = y_sill - y_floor
    wall = _box(
        "Pressure plating",
        at(-0.032, height / 2, (knee + z_back) / 2),
        (0.07, height, z_back - knee + 0.018),
        m["plate"],
        r=0.013,
        segments=1,
    )
    # Flare outboard along the visor instead of crossing the sightline at the nose.
    flare = (knee - z_front) * 0.89
    _beam(
        "Shoulder armor",
        at(-0.028, height / 2, knee + 0.022),
        at(-flare - 0.028, height / 2, z_front),
        0.072,
        height,
        m["plate"],
    )
    sill = [
        at(-flare, 0, z_front),
        at(-0.045, 0, knee - 0.05),
        at(0, 0, knee + 0.025),
        at(0, 0, z_back),
    ]
    _sweep("Armored sill", sill, 0.088, 0.106, m["metal"], (0, 1, 0))
    _sweep(
        "Compression gasket",
        [(x, y + 0.045, z) for x, y, z in sill],
        0.016,
        0.062,
        m["accent"],
        (0, 1, 0),
    )
    for z in (knee + 0.055, -0.285, 0.16, z_back - 0.11):
        for depth, width, key in ((0.012, 0.081, "carbon"), (0.03, 0.048, "metal")):
            _beam(
                "Sloped rib flange",
                at(depth, 0.03, z),
                at(depth, height, z + 0.085),
                0.028,
                width,
                m[key],
            )
        for t in (0.10, 0.54, 0.88):
            _socket(at(0.045, height * t, z + 0.085 * t), inward, m)
    # Deep well, raised door surround and a recessed breaker row.
    for name, d, h, w, key in (
        ("Fuse well", 0.017, 0.226, 0.361, "accent"),
        ("Service door", 0.032, 0.198, 0.334, "metal"),
        ("Breaker inset", 0.045, 0.078, 0.28, "glass"),
    ):
        _box(name, at(d, 0.19, -0.05), (0.022, h, w), m[key], r=0.009, segments=1)
    for z in (-0.19, 0.09):
        _box(
            "Quarter turn catch", at(0.05, 0.266, z), (0.019, 0.017, 0.035), m["steel"], segments=1
        )
    for i in range(7):
        z = -0.164 + 0.038 * i
        _box("Breaker", at(0.06, 0.199, z), (0.022, 0.038, 0.026), m["plate"], segments=1)
        _box(
            "Bus indicator",
            at(0.072, 0.186, z),
            (0.004, 0.008, 0.016),
            m["red" if i == 5 else "light"],
            r=0,
        )
    _sweep(
        "Toggle guard",
        [
            at(0.05, 0.22, -0.195),
            at(0.087, 0.22, -0.177),
            at(0.087, 0.22, 0.077),
            at(0.05, 0.22, 0.095),
        ],
        0.012,
        0.012,
        m["steel"],
        (0, 1, 0),
    )
    _loom(
        m,
        [at(0.062, 0.364 + 0.013 * sin(i * PI / 18), -0.5 + 0.048 * i) for i in range(19)],
        0.011,
        3,
    )
    for z in (-0.5, -0.27, 0.145, 0.364):
        for radius, length, key in ((0.029, 0.034, "accent"), (0.033, 0.016, "steel")):
            _drum(
                "Hose collar",
                at(0.062, 0.364 + 0.013 * sin((z + 0.5) * PI / 0.864), z),
                radius,
                length,
                m[key],
                axis=(0, 0, 1),
                n=10,
                rim=0,
            )
        _box("P clamp foot", at(0.03, 0.364, z), (0.06, 0.08, 0.018), m["steel"], segments=1)
    _box("Lock gasket", at(0.056, 0.009, -0.066), (0.022, 0.094, 0.27), m["accent"], segments=1)
    _box("Canopy lock", at(0.075, 0.008, -0.066), (0.036, 0.076, 0.248), m["plate"], r=0.009)
    _drum("Striker pin", at(0.099, 0, 0.015), 0.025, 0.057, m["steel"], axis=inward, n=12)
    _beam("Latch handle", at(0.11, 0, 0.015), at(0.135, 0.026, -0.162), 0.031, 0.036, m["metal"])
    _box("Latch grip", at(0.138, 0.023, -0.15), (0.037, 0.052, 0.077), m["carbon"], r=0.009)
    label = "CANOPY LOCK" if side < 0 else "O2 / BUS"
    stencil = finishes.create_backlit_stencil_material(
        "Plate " + label, label, (0.58, 0.39, 0.19), power=0.08
    )
    # Stencil uses Blender local XY with +Z facing the observer.
    plate = _box("Sill placard", at(0.046, 0.118, -0.05), (0.214, 0.006, 0.036), stencil, r=0)
    plate.rotation_euler = (PI / 2, 0, -side * PI / 2)
    return wall


def _glazing():
    glass = _material("Canopy glazing", (0.55, 0.65, 0.72), metal=0, rough=0.06)
    glass.blend_method = "BLEND"
    glass.show_transparent_back = False
    glass.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.045
    return glass


def create_canopy_arch_and_bows(
    style,
    *,
    mats=None,
    viewscreen_dist=1.34,
    bow_azimuth_deg=44.0,
    shoulder_y=0.08,
    crown_y=0.56,
    z_back=0.52,
    add_center_spine=True,
    add_glazing=True,
):
    """Fit a forward hoop, longerons and quarter lights. Return glazing to exclude from baking."""
    m = _armor(style, mats)
    glass = _glazing() if add_glazing else None
    panes = []

    def pane(a, b):
        if glass:
            n = len(a)
            panes.append(
                _mesh(
                    "CANOPY_GLAZING",
                    a + b,
                    [(i, i + 1, i + 1 + n, i + n) for i in range(n - 1)],
                    glass,
                )
            )

    # Follow the projection's measured elevation when a screen is already installed.
    screen = bpy.data.objects.get("VIEWSCREEN_CURVED")
    slope = 0.43 / viewscreen_dist
    if screen:
        bpy.context.view_layer.update()
        points = [screen.matrix_world @ v.co for v in screen.data.vertices]
        slope = max(z / math.hypot(x, y) for x, y, z in points)
    nose = -0.95 * viewscreen_dist
    bow_z = -0.58 / math.tan(math.radians(bow_azimuth_deg))

    # Keep the gasket over the projection edge even as the visor curves back.
    # At least 18 degrees plus clearance for the rail depth and seal lip.
    def visor_height(x, z):
        return max(math.hypot(x, z) * slope + 0.012, -0.325 * z + 0.057)

    top = visor_height(0, nose)
    spine = [
        (0, top, nose),
        (0, crown_y - 0.05, -0.66),
        (0, crown_y, -0.40),
        (0, crown_y, 0.19),
        (0, crown_y - 0.014, z_back),
    ]
    if add_center_spine:
        _sweep("Overhead spine", spine, 0.123, 0.068, m["metal"], (1, 0, 0))
        _sweep(
            "Spine channel",
            [(x, y - 0.034, z) for x, y, z in spine],
            0.079,
            0.014,
            m["accent"],
            (1, 0, 0),
        )
        for i in range(9):
            _box(
                "Spine stiffener",
                (0, crown_y - 0.044, -0.35 + i * 0.078),
                (0.106, 0.016, 0.032),
                m["plate"],
                segments=1,
            )
    for s in (-1, 1):
        # Matched stations define the rails and the edges of every pane.
        bow = [
            (s * 0.58, shoulder_y - 0.045, bow_z),
            (s * 0.58, 0.205, bow_z),
            (s * 0.557, 0.295, bow_z - 0.033),
            (s * 0.51, 0.319, bow_z - 0.103),
            (s * 0.44, visor_height(0.44, bow_z - 0.185), bow_z - 0.185),
        ]
        visor = [
            bow[-1],
            (s * 0.334, visor_height(0.334, nose + 0.10), nose + 0.10),
            (s * 0.18, visor_height(0.18, nose + 0.025), nose + 0.025),
            spine[0],
        ]
        _sweep("Visor arch", visor, 0.061, 0.073, m["metal"], (0, 1, 0))
        _sweep(
            "Visor seal",
            [(x, y - 0.029, z) for x, y, z in visor],
            0.019,
            0.061,
            m["accent"],
            (0, 1, 0),
        )
        _sweep("Canopy bow", bow, 0.068, 0.076, m["metal"], (1, 0, 0))
        _sweep(
            "Bow seal",
            [(x - s * 0.029, y, z - 0.018) for x, y, z in bow],
            0.019,
            0.066,
            m["accent"],
            (1, 0, 0),
        )
        rail = [
            bow[-1],
            (s * 0.40, crown_y - 0.084, -0.61),
            (s * 0.37, crown_y - 0.034, -0.4),
            (s * 0.37, crown_y - 0.034, 0.19),
            (s * 0.39, crown_y - 0.058, z_back),
        ]
        _sweep("Roof longeron", rail, 0.066, 0.061, m["plate"], (1, 0, 0))
        _sweep(
            "Window bead",
            [(x - s * 0.026, y - 0.018, z) for x, y, z in rail],
            0.02,
            0.025,
            m["accent"],
            (1, 0, 0),
        )
        # Fill the curved triangular eyebrow, then the skylight and side windows.
        pane(visor, [Vector(rail[1]).lerp(Vector(spine[1]), i / 3) for i in range(4)])
        pane(rail[1:], spine[1:])
        quarter = [
            (s * 0.58, shoulder_y, 0.34),
            (s * 0.555, 0.22, 0.315),
            (s * 0.51, 0.34, 0.275),
            (s * 0.45, crown_y - 0.13, 0.23),
            rail[3],
        ]
        _sweep("Quarter mullion", quarter, 0.071, 0.067, m["metal"], (0, 0, 1))
        _sweep(
            "Aft roof hoop",
            [rail[3], (s * 0.25, crown_y - 0.004, 0.19), spine[3]],
            0.069,
            0.057,
            m["metal"],
            (0, 0, 1),
        )
        rear = [
            (s * 0.58, shoulder_y, z_back),
            (s * 0.57, 0.22, z_back),
            (s * 0.53, 0.35, z_back),
            (s * 0.47, crown_y - 0.12, z_back),
            rail[-1],
        ]
        pane(quarter, rear)
        pane(bow, quarter)
        pane(rail[:2], [rail[3], rail[2]])
        for p in (rail[2], rail[3]):
            _box("Canopy splice", p, (0.094, 0.085, 0.085), m["metal"], r=0.012, segments=1)
            _socket(Vector(p) + Vector((0, -0.043, 0)), (0, -1, 0), m)
    return panes


def create_rear_pressure_bulkhead(
    style, *, mats=None, z_back=0.52, half_width=0.62, y_floor=-0.76, crown_y=0.56
):
    m = _armor(style, mats)
    wall = _box(
        "Aft pressure wall",
        (0, (crown_y + y_floor) / 2, z_back + 0.034),
        (half_width * 2, crown_y - y_floor, 0.08),
        m["plate"],
        r=0.022,
    )
    for y in (-0.45, -0.17, 0.19, crown_y - 0.105):
        _box(
            "Aft stiffener",
            (0, y, z_back - 0.028),
            (half_width * 1.87, 0.055, 0.067),
            m["metal"],
            r=0.012,
            segments=1,
        )
    _box("Hatch seal", (0, 0.094, z_back - 0.061), (0.53, 0.63, 0.052), m["accent"], r=0.018)
    _box("Service hatch", (0, 0.094, z_back - 0.09), (0.49, 0.59, 0.04), m["carbon"], r=0.015)
    for s in (-1, 1):
        hoop = [
            (s * (half_width - 0.05), y_floor, z_back - 0.03),
            (s * (half_width - 0.05), 0.21, z_back - 0.03),
            (s * 0.51, crown_y - 0.18, z_back - 0.03),
            (s * 0.39, crown_y - 0.068, z_back - 0.03),
            (s * 0.22, crown_y - 0.02, z_back - 0.03),
            (0, crown_y - 0.02, z_back - 0.03),
        ]
        _sweep("Roll hoop", hoop, 0.088, 0.097, m["metal"], (0, 0, 1))
        for y in (-0.165, 0.085, 0.35):
            _socket((s * 0.21, y, z_back - 0.111), (0, 0, -1), m)
        x, z = s * 0.366, z_back - 0.131
        _box(
            "Hinge actuator",
            (s * 0.465, 0.285, z_back - 0.105),
            (0.106, 0.19, 0.117),
            m["plate"],
            r=0.015,
        )
        _drum(
            "Hinge trunnion",
            (s * 0.465, 0.339, z_back - 0.168),
            0.039,
            0.033,
            m["steel"],
            axis=(0, 0, 1),
        )
        _drum("Oxygen cylinder", (x, -0.07, z), 0.079, 0.51, m["metal"], rim=0.029)
        for y in (-0.22, 0.074):
            _drum("Tank strap", (x, y, z), 0.083, 0.026, m["steel"], n=12)
        _drum("Regulator", (x, 0.199, z), 0.035, 0.05, m["steel"], n=10)
        _loom(
            m,
            [
                (x - 0.09 * s * t, 0.213 + 0.076 * sin(t * PI) + 0.042 * t, z - 0.046 * sin(t * PI))
                for t in (i / 12 for i in range(13))
            ],
            0.009,
            3,
        )
        _sweep(
            "Headrest cage",
            [
                (s * 0.19, -0.29, z_back - 0.18),
                (s * 0.19, 0.038, z_back - 0.18),
                (s * 0.132, 0.131, z_back - 0.16),
                (0, 0.145, z_back - 0.16),
            ],
            0.049,
            0.052,
            m["metal"],
            (0, 0, 1),
        )
    return wall


def export_cockpit_glb(filepath):
    """Evaluate bevels at export. Mesh dimensions are baked, pivots stay intact."""
    path = Path(filepath).resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.view_layer.update()
    result = bpy.ops.export_scene.gltf(
        filepath=str(path),
        export_format="GLB",
        export_yup=True,
        export_apply=True,
        export_materials="EXPORT",
        export_texcoords=True,
        export_normals=True,
        export_tangents=True,
        export_cameras=False,
        export_lights=False,
    )
    if "FINISHED" not in result:
        raise RuntimeError("GLB export failed")
    return path


def build_demo(style="galspan"):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    create_seat_eye_anchor()
    create_pilot_seat(style, (0, -0.79, 0.106))
    create_curved_viewscreen(style=style)
    for side in (-1, 1):
        create_armored_side_bulkhead(side, style, y_floor=-1.07)
    create_canopy_arch_and_bows(style, viewscreen_dist=1.18)
    create_rear_pressure_bulkhead(style, y_floor=-1.07)
    create_flight_stick(style)
    create_throttle_assembly(style)
    m = palette(style)
    _box("Floor", (0, -1.07, -0.35), (1.28, 0.07, 1.78), m["carbon"], r=0.018)
    _box("Dash", (0, -0.676, -0.803), (1.60, 0.75, 0.144), m["plate"], r=0.026)
    _box("Glare shield", (0, -0.312, -0.816), (1.29, 0.038, 0.14), m["carbon"], r=0.015)
    _box("Pedestal", (0, -0.825, -0.38), (0.144, 0.425, 0.15), m["metal"], r=0.02)
    _box("Boot plate", (0, -1.013, -0.38), (0.22, 0.05, 0.24), m["plate"], r=0.012)
    for i, name in enumerate(("COMMS", "RADAR", "TARGET", "STATUS")):
        x = (i - 1.5) * 0.235
        screen = create_mfd_unit("MFD_" + name, (x, -0.363, -0.65 + abs(x) * 0.215), style=style)
        _box("Display bridge", (0, 0, -0.15), (0.136, 0.104, 0.22), m["carbon"], screen, 0.012)
    for s in (-1, 1):
        _box("Keypad mount", (s * 0.162, -0.473, -0.586), (0.167, 0.106, 0.19), m["metal"], r=0.019)
        _box("Console", (s * 0.407, -0.767, -0.285), (0.247, 0.549, 0.77), m["plate"], r=0.021)
        wall = create_console_shell(
            style, (s * 0.512, -0.295, -0.277), (0.485, 0.191, 0.032), (-s, 0, 0)
        )
        for i in range(12):
            _box(
                "Heat sink",
                (-0.193 + i * 0.018, 0, 0.021),
                (0.008, 0.117, 0.009),
                m["metal"],
                wall,
                0.002,
            )
        for i in range(3):
            _box("Bus", (0.119, 0.043 - i * 0.043, 0.021), (0.151, 0.027, 0.014), m["plate"], wall)
            for j in range(4):
                _box(
                    "Channel",
                    (0.071 + j * 0.029, 0.043 - i * 0.043, 0.029),
                    (0.016, 0.009, 0.003),
                    m["light" if (j + i) % 3 == 0 else "carbon"],
                    wall,
                    0.001,
                )
        create_console_shell(style, (s * 0.405, -0.5, -0.297), (0.244, 0.591, 0.05), (0, 1, 0))
        create_rivet_strip(
            style, (s * 0.49, -0.464, -0.04), (s * 0.49, -0.464, -0.55), 10, (0, 1, 0)
        )
        create_cable_bundle(
            style,
            [
                (s * (0.475 - 0.03 * math.sin(i * 0.3)), -0.28 - 0.012 * i, -0.56 + 0.027 * i)
                for i in range(17)
            ],
        )
        for i in range(10):
            _box(
                "Vent",
                (s * (0.048 + 0.022 * i), -0.582, -0.675),
                (0.012, 0.093, 0.015),
                m["carbon"],
                r=0.005,
            )
    for i in range(4):
        z = -0.16 - i * 0.085
        _drum("Encoder rim", (0.363, -0.46, z), 0.032, 0.018, m["metal"], n=24)
        _drum("Encoder", (0.363, -0.44, z), 0.025, 0.031, m["carbon"], n=24)
        _box("Index", (0.363, -0.424, z - 0.014), (0.004, 0.002, 0.018), m["legend"], r=0)
        for j in range(3):
            _box(
                "Level",
                (0.418, -0.464, z + 0.013 * (j - 1)),
                (0.031, 0.005, 0.006),
                m["light" if j <= i else "glass"],
                r=0.001,
            )
    labels = "AB MATCH NEAR RET PRI SEC CHAFF AUTO COMMS NAV RECENT CMFT".split()
    if __package__:
        from . import cockpit_schema as schema
    else:
        import cockpit_schema as schema
    buttons = []
    for i, (suffix, label) in enumerate(zip(schema.BUTTONS, labels)):
        side = -1 if i < 6 else 1
        center = Vector((side * 0.165, -0.432, -0.464))
        normal = -center.normalized()
        q = Vector(gltf_to_blender(*normal)).to_track_quat("-Y", "Z")
        if i % 6 == 0:
            create_console_shell(style, center - normal * 0.031, (0.211, 0.113, 0.044), normal)
        offset = q @ Vector(((i % 3 - 1) * 0.056, 0, 0.022 if i % 6 < 3 else -0.022))
        pos = center + Vector((offset.x, offset.z, -offset.y))
        buttons.append(dict(name="BTN_" + suffix, label=label, gltf_pos=pos, normal_dir=normal))
    create_button_panel(buttons, style)
    create_led_cluster(
        [
            dict(
                name="LED_" + name,
                gltf_pos=((i - 1.5) * 0.042, -0.277, -0.636),
                normal_dir=(0, 0.4, 1),
                accent_rgb=color,
            )
            for i, (name, color) in enumerate(
                zip(
                    schema.LEDS,
                    [(1, 0.03, 0.01), (1, 0.55, 0.03), (0.04, 0.09, 0.22), (0.04, 0.22, 0.08)],
                )
            )
        ],
        style,
    )


def smoke_test(out):
    if __package__:
        from . import cockpit_schema
    else:
        import cockpit_schema
    if __package__:
        from . import remaster_bake
    else:
        import remaster_bake
    from tempfile import TemporaryDirectory

    build_demo()
    # Bake the preview at reduced resolution so the demo GLB has the same
    # finishes as ship exports even in viewers without Cycles node support.
    hardware = [
        o
        for o in bpy.context.scene.objects
        if o.type == "MESH"
        and o.active_material.blend_method != "BLEND"
        and not o.name.startswith(("BTN_", "LED_", "VIEWSCREEN_", "MFD_"))
    ]
    placards = [o for o in hardware if o.name.startswith("Sill placard")]
    out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="kit-", dir=out.resolve()) as tmp:
        remaster_bake.bake_atlas_group(
            [o for o in hardware if o not in placards],
            "kit",
            resolution=1024,
            samples=8,
            smart_uv_margin=0.0015,
            output_dir=tmp,
        )
        remaster_bake.bake_atlas_group(
            placards, "legends", resolution=512, samples=4, output_dir=tmp
        )
    path = export_cockpit_glb(out / "kit_demo.glb")
    os.environ.setdefault("BLENDER_EXE", bpy.app.binary_path)
    if cockpit_schema.main(
        [
            str(path),
            "--report",
            str(out / "report.json"),
            "--render-previews",
            str(out / "previews"),
        ]
    ):
        raise RuntimeError("Smoke test failed")


if __name__ == "__main__":
    import argparse

    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-test", type=Path, required=True)
    smoke_test(parser.parse_args(sys.argv[sys.argv.index("--") + 1 :]).smoke_test)
