"""Validate a static GLB cockpit in glTF metres (+X right, +Y up, -Z forward).

Run with standard Python. Only preview generation requires Blender.
"""

import argparse
import itertools
import json
import math
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys

BUTTONS = "AFTERBURNER MATCH_SPEED TARGET_NEAREST TARGET_RETICLE CYCLE_PRIMARY CYCLE_SECONDARY CHAFF AUTOPILOT COMMS NAVMAP RECENTER COMFORT_MODE".split()
LEDS = "WARNING_HULL WARNING_SHIELD AFTERBURNER TARGET_LOCK".split()
MFDS = ["MFD_RADAR", "MFD_TARGET", "MFD_STATUS"]
EYE = "SEAT_EYE_ANCHOR"
SCREEN = "VIEWSCREEN_CURVED"
RAIL = ["THROTTLE_RAIL_START", "THROTTLE_RAIL_END", "THROTTLE_GRIP"]
SHOULDER = (0, -0.22, 0.08)
ORIGIN = (0, 0, 0)
MAX_TRIANGLES = 95_000
VIEWS = {
    "center_forward": (0, 0),
    "look_down_controls": (0, -38),
    "look_left_90": (85, -8),
    "look_right_90": (-85, -8),
    "look_up_canopy": (0, 58),
    "look_back_bulkhead": (170, -5),
}


def require(test, message):
    if not test:
        raise ValueError(message)


def at(items, i):
    require(
        type(i) is int and 0 <= i < len(items), f"Invalid index {i} for array of size {len(items)}"
    )
    return items[i]


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    x, y, z = a
    u, v, w = b
    return (y * w - z * v, z * u - x * w, x * v - y * u)


def transform(node):
    # Column-major affine transform, represented by three rows.
    if "matrix" in node:
        m = node["matrix"]
        require(
            len(m) == 16
            and m[3::4] == [0, 0, 0, 1]
            and not {"translation", "rotation", "scale"}.intersection(node),
            "Invalid node matrix/TRS",
        )
        return [m[i::4] for i in range(3)]
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    require(abs(x * x + y * y + z * z + w * w - 1) < 0.001, "Invalid quaternion")
    s = node.get("scale", (1, 1, 1))
    t = node.get("translation", ORIGIN)
    require(len(s) == len(t) == 3, "Invalid TRS")
    r = (
        (1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)),
        (2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)),
        (2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)),
    )
    return [[v * s[j] for j, v in enumerate(row)] + [t[i]] for i, row in enumerate(r)]


def compose(parent, local):
    # Apply parent rotation/scale to the local basis and transform the origin.
    basis = list(zip(*local))[:3]
    origin = point(parent, (local[0][3], local[1][3], local[2][3]))
    return [[dot(row[:3], axis) for axis in basis] + [t] for row, t in zip(parent, origin)]


def point(m, p):
    x, y, z = p
    return tuple(a * x + b * y + c * z + d for a, b, c, d in m)


def dimensions(data, mime):
    if mime == "image/png":
        require(data[:8] == b"\x89PNG\r\n\x1a\n" and data[12:16] == b"IHDR", "Bad PNG")
        return struct.unpack_from(">II", data, 16)
    require(mime == "image/jpeg" and data[:2] == b"\xff\xd8", "Expected embedded PNG/JPEG")
    i = 2
    while i < len(data):
        require(data[i] == 255, "Bad JPEG marker")
        while data[i] == 255:
            i += 1
        marker = data[i]
        i += 1
        (length,) = struct.unpack_from(">H", data, i)
        require(2 <= length <= len(data) - i, "Bad JPEG segment")
        if marker in (192, 193, 194, 195, 197, 198, 199, 201, 202, 203, 205, 206, 207):
            h, w = struct.unpack_from(">HH", data, i + 3)
            return w, h
        i += length
    raise ValueError("Missing JPEG dimensions")


class GLB:
    def __init__(self, path):
        raw = memoryview(Path(path).read_bytes())
        require(struct.unpack_from("<4sII", raw) == (b"glTF", 2, len(raw)), "Invalid GLB header")
        chunks = []
        i = 12
        while i < len(raw):
            size, kind = struct.unpack_from("<I4s", raw, i)
            i += 8
            require(size % 4 == 0 and i + size <= len(raw), "Invalid GLB chunk")
            chunks.append((kind, raw[i : i + size]))
            i += size
        require([k for k, _ in chunks[:2]] == [b"JSON", b"BIN\0"], "Expected JSON and BIN chunks")
        self.doc = d = json.loads(bytes(chunks[0][1]))
        require(d["asset"]["version"] == "2.0", "Expected glTF 2.0")
        (buf,) = d["buffers"]
        n = buf["byteLength"]
        require("uri" not in buf and 0 <= len(chunks[1][1]) - n <= 3, "Invalid embedded buffer")
        self.bin = chunks[1][1][:n]
        for key in (
            "nodes",
            "scenes",
            "meshes",
            "buffers",
            "bufferViews",
            "accessors",
            "materials",
        ):
            require(isinstance(d.get(key), list) and d[key], f"Expected nonempty {key} array")
        self.cache = {}
        for i in range(len(d["bufferViews"])):
            self.view(i)

    def view(self, index):
        view = at(self.doc["bufferViews"], index)
        start, size = view.get("byteOffset", 0), view["byteLength"]
        require(
            view["buffer"] == 0 and start >= 0 and size > 0 and start + size <= len(self.bin),
            f"Out of bounds bufferView {index}",
        )
        return self.bin[start : start + size]

    def read(self, index, kind=None):
        a = at(self.doc["accessors"], index)
        if kind:
            require(a["type"] == kind, f"Accessor {index} must be {kind}")
        if index in self.cache:
            return self.cache[index]
        fmt = {5120: "b", 5121: "B", 5122: "h", 5123: "H", 5125: "I", 5126: "f"}[a["componentType"]]
        count = a["count"]
        width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}[a["type"]]
        unpack = struct.Struct("<" + fmt * width)
        data = self.view(a["bufferView"])
        offset = a.get("byteOffset", 0)
        stride = self.doc["bufferViews"][a["bufferView"]].get("byteStride", unpack.size)
        require(
            "sparse" not in a
            and count > 0
            and offset >= 0
            and stride >= unpack.size
            and offset + (count - 1) * stride + unpack.size <= len(data),
            f"Bad or sparse accessor {index}",
        )
        values = [unpack.unpack_from(data, offset + i * stride) for i in range(count)]
        require(all(math.isfinite(v) for row in values for v in row), f"Nonfinite accessor {index}")
        if a.get("normalized"):
            scale = {"b": 127, "B": 255, "h": 32767, "H": 65535}[fmt]
            values = [tuple(max(-1, v / scale) for v in row) for row in values]
        self.cache[index] = values
        return values

    def scene(self):
        d = self.doc
        seen = set()

        def walk(index, parent, ancestors):
            require(index not in seen, f"Cycle or repeated scene node {index}")
            seen.add(index)
            node = at(d["nodes"], index)
            name = node.get("name", f"#{index}")
            world = compose(parent, transform(node))
            require(all(math.isfinite(x) for row in world for x in row), "Invalid world transform")
            yield name, node, world, ancestors
            for child in node.get("children", []):
                yield from walk(child, world, ancestors + [name])

        for root in at(d["scenes"], d.get("scene", 0))["nodes"]:
            yield from walk(root, transform({}), [])

    def primitives(self, node, world):
        d = self.doc
        if "mesh" not in node:
            return
        for p in at(d["meshes"], node["mesh"])["primitives"]:
            attrs = p["attributes"]
            pos = self.read(attrs["POSITION"], "VEC3")
            a = d["accessors"][attrs["POSITION"]]
            for key, op in [("min", min), ("max", max)]:
                require(
                    len(a[key]) == 3
                    and all(
                        math.isclose(x, op(axis), abs_tol=1e-6, rel_tol=1e-6)
                        for x, axis in zip(a[key], zip(*pos))
                    ),
                    f"Incorrect POSITION {key}",
                )
            for index in attrs.values():
                require(len(self.read(index)) == len(pos), "Attribute count mismatch")
            require(a["componentType"] == 5126, "Expected float POSITION")
            vertices = [point(world, v) for v in pos]
            require(all(math.isfinite(x) for v in vertices for x in v), "Nonfinite world position")
            ids = range(len(pos))
            if "indices" in p:
                require(
                    at(d["accessors"], p["indices"])["componentType"] in (5121, 5123, 5125),
                    "Invalid index component type",
                )
                ids = [v for (v,) in self.read(p["indices"], "SCALAR")]
                require(all(type(i) is int and 0 <= i < len(pos) for i in ids), "Bad mesh indices")
            mode = p.get("mode", 4)
            require(len(ids) >= 3 and mode in (4, 5, 6), "Expected triangles, strip or fan")
            if mode == 4:
                require(len(ids) % 3 == 0, "Incomplete triangle")
                faces = zip(*[iter(ids)] * 3)
            elif mode == 5:
                faces = (
                    (ids[i + i % 2], ids[i + 1 - i % 2], ids[i + 2]) for i in range(len(ids) - 2)
                )
            else:
                faces = ((ids[0], ids[i], ids[i + 1]) for i in range(1, len(ids) - 1))
            require("material" in p, "Primitive lacks PBR material")
            mat = at(d["materials"], p["material"])
            uv = self.read(attrs["TEXCOORD_0"], "VEC2") if "TEXCOORD_0" in attrs else []
            yield mat, uv, [(vertices[i], vertices[j], vertices[k]) for i, j, k in faces]


def clip(poly, normal, bias=0):
    """Keep the positive half-space of a polygon, including crossing edges."""
    result = []
    a = poly[-1]
    da = dot(a, normal) + bias
    for b in poly:
        db = dot(b, normal) + bias
        if (da < 0) != (db < 0):
            result.append(tuple(x + (y - x) * da / (da - db) for x, y in zip(a, b)))
        if db >= 0:
            result.append(b)
        a, da = b, db
    return result


def sightlines(screen, opaque, eye):
    # Intersect the truncated gunnery frustum with each screen triangle's
    # pyramid. This catches thin struts even when all their vertices lie outside.
    tx, ty = (math.tan(math.radians(a)) for a in (35, 18))
    planes = [(1, 0, -tx), (-1, 0, -tx), (0, 1, -ty), (0, -1, -ty)]
    pyramids = []
    far = 0
    for face in screen:
        a, b, c = [sub(p, eye) for p in face]
        n = cross(sub(b, a), sub(c, a))
        d = dot(a, n)
        if abs(d) < 1e-12:
            continue
        sign = 1 if d > 0 else -1
        sides = [tuple(sign * x for x in cross(u, v)) for u, v in ((a, b), (b, c), (c, a))]
        pyramids.append((sides, tuple(-sign * x for x in n), abs(d) * 0.99999))
        far = max(far, -a[2], -b[2], -c[2])
    blocked = set()
    for name, face in opaque:
        if name in blocked:
            continue
        poly = [sub(p, eye) for p in face]
        if any(all(dot(p, n) < 0 for p in poly) for n in planes):
            continue
        for normal, bias in [((0, 0, -1), -0.0001), ((0, 0, 1), far)] + [(n, 0) for n in planes]:
            poly = clip(poly, normal, bias)
            if not poly:
                break
        if not poly:
            continue
        for sides, normal, bias in pyramids:
            piece = clip(poly, normal, bias)
            for side in sides:
                if not piece:
                    break
                piece = clip(piece, side)
            if piece:
                blocked.add(name)
                break
    return sorted(blocked)


def _section(poly, axis, level):
    """Intersect a convex polygon with an axis-aligned plane."""
    a = poly[-1]
    for b in poly:
        if b[axis] == level:
            yield b
        if min(a[axis], b[axis]) < level < max(a[axis], b[axis]):
            t = (level - a[axis]) / (b[axis] - a[axis])
            yield tuple(x + t * (y - x) for x, y in zip(a, b))
        a = b


def _covers(intervals, start, end):
    # Permit a millimetre for exported seams, not gaps between isolated fittings.
    for lo, hi in sorted(intervals):
        if lo > start + 0.001:
            break
        start = max(start, hi)
    return start >= end - 0.001


def _perimeter(screen, faces, eye):
    """Test ray fans within six degrees of the actual curved screen edges."""
    points = [sub(p, eye) for face in screen for p in face]
    angles = [math.atan2(x, -z) for x, y, z in points]
    top = max(math.atan2(y, math.hypot(x, z)) for x, y, z in points)
    depth = max(math.hypot(x, z) for x, y, z in points) + 0.04

    def framed(angle, vertical):
        # Intersect each triangle with the fan plane, then clip the segment
        # against both bounding rays. A thin bow need not hit a fixed ray.
        axis = 1 if vertical else 0
        lo, hi = (math.tan(angle + math.radians(d)) for d in (-6, 6))
        for face in faces:
            values = [p[axis] + p[2] * lo for p in face]
            if max(values) < 0 or min(p[axis] + p[2] * hi for p in face) > 0:
                continue
            line = list(_section(face, 1 - axis, 0))
            for normal, bias in [
                ((0, 0, -1), -0.01),
                ((0, 0, 1), depth),
                ((1 - axis, axis, lo), 0),
                ((axis - 1, -axis, -hi), 0),
            ]:
                if not line:
                    break
                line = clip(line, normal, bias)
            if line:
                return True
        return False

    return framed(min(angles), False) and framed(max(angles), False) and framed(top, True)


def enclosure(screen, opaque, eye, glazing, check):
    """Count triangles intersecting each zone and test continuous opaque spans."""
    result = dict(canopy_glazing_meshes=glazing)
    faces = [[sub(p, eye) for p in tri] for _, tri in opaque]
    # Planes in eye-relative metres. Sample below the glazed side windows.
    zones = {
        "port": [((-1, 0, 0), -0.34)],
        "starboard": [((1, 0, 0), -0.34)],
        "overhead": [((0, 1, 0), -0.28), ((0, 0, 1), 0.80), ((0, 0, -1), 0.45)],
        "rear": [
            ((0, 0, 1), -0.22),
            ((0, 1, 0), 0.50),
            ((0, -1, 0), 0.45),
            ((1, 0, 0), 0.45),
            ((-1, 0, 0), 0.45),
        ],
    }
    for side in ("port", "starboard"):
        zones[side].extend(
            [((0, 1, 0), 0.55), ((0, -1, 0), 0.18), ((0, 0, 1), 0.60), ((0, 0, -1), 0.35)]
        )
    for zone, planes in zones.items():
        if zone == "overhead":
            axis, start, end, heights = 2, -0.80, 0.45, [None]
        elif zone == "rear":
            axis, start, end, heights = 0, -0.45, 0.45, [-0.48, -0.24, 0, 0.22, 0.43]
        else:
            axis, start, end, heights = 2, -0.60, 0.35, [-0.53, -0.30, -0.05]
        spans = {h: [] for h in heights}
        count = 0
        for poly in faces:
            for normal, bias in planes:
                distances = [dot(p, normal) + bias for p in poly]
                if max(distances) < 0:
                    break
                if min(distances) < 0:
                    poly = clip(poly, normal, bias)
            else:
                count += 1
                for h in heights:
                    section = poly if h is None else _section(poly, 1, h)
                    values = [p[axis] for p in section]
                    if values:
                        spans[h].append((min(values), max(values)))
        result[zone + "_tris"] = count
        check(
            all(_covers(row, start, end) for row in spans.values()), f"Incomplete {zone} enclosure"
        )
    result["perimeter_framed"] = bool(screen) and _perimeter(screen, faces, eye)
    check(result["perimeter_framed"], "Missing left, right or top viewscreen framing")
    return result


def validate(path, allow_low_tri=False):
    errors, warnings = [], []
    metrics = dict(triangles=0, textures=[], button_reach_m={}, nodes={})

    def check(ok, message):
        if not ok:
            errors.append(message)

    try:
        file = GLB(path)
        d = file.doc
        for i, img in enumerate(d.get("images", [])):
            w, h = dimensions(file.view(img["bufferView"]), img["mimeType"])
            metrics["textures"].append(dict(name=img.get("name", str(i)), width=w, height=h))
            check(0 < w <= 2048 and 0 < h <= 2048, f"Image {i} exceeds texture budget or is empty")
        for tex in d.get("textures", []):
            at(d["images"], tex["source"])
        metrics["materials"] = len(d["materials"])
        for i, mat in enumerate(d["materials"]):
            pbr = mat.get("pbrMetallicRoughness")
            check(isinstance(pbr, dict), f"Material {i} missing pbrMetallicRoughness")
            for slot, key, n in ((mat, "emissiveFactor", 3), (pbr or {}, "baseColorFactor", 4)):
                if key in slot:
                    check(
                        len(slot[key]) == n and all(0 <= x <= 1 for x in slot[key]),
                        f"Bad {key} in material {i}",
                    )
            for slot in (mat, pbr or {}):
                for key, value in slot.items():
                    if key.endswith("Texture"):
                        at(d["textures"], value["index"])
            for key in ("roughnessFactor", "metallicFactor"):
                check(0 <= (pbr or {}).get(key, 1) <= 1, f"Invalid material {i} {key}")
        required = [
            EYE,
            SCREEN,
            "STICK_PIVOT",
            "STICK_GRIP",
            *RAIL,
            *MFDS,
            *("BTN_" + s for s in BUTTONS),
            *("LED_" + s for s in LEDS),
        ]
        scene = list(file.scene())
        nodes = metrics["nodes"]
        for name, node, world, parents in scene:
            if name in required or name.startswith(("BTN_", "MFD_", "LED_")):
                check(name not in nodes, f"Duplicate node {name}")
                nodes[name] = point(world, ORIGIN)
                if name == "STICK_GRIP":
                    check("STICK_PIVOT" in parents, "STICK_GRIP must descend from STICK_PIVOT")
        for name in required:
            check(name in nodes, f"Missing {name}")
        if "MFD_COMMS" not in nodes:
            warnings.append("Optional MFD_COMMS absent")
        eye = nodes.get(EYE, ORIGIN)
        check(math.dist(eye, ORIGIN) <= 0.001, "SEAT_EYE_ANCHOR must be at origin")

        def reach(name, pos):
            r = math.dist(pos, SHOULDER)
            check(0.32 - 1e-7 <= r <= 0.68 + 1e-7, f"{name} outside seated reach ({r:.4f} m)")
            return r

        if "STICK_GRIP" in nodes:
            grip = nodes["STICK_GRIP"]
            metrics["stick_reach_m"] = reach("STICK_GRIP", grip)
            check(
                -0.5500001 <= grip[1] <= -0.2499999 and -0.5800001 <= grip[2] <= -0.2499999,
                "STICK_GRIP outside Y/Z limits",
            )
        if all(k in nodes for k in RAIL):
            a, b, g = map(nodes.get, RAIL)
            check(
                all(-0.4800001 <= p[0] <= -0.1799999 for p in (a, b, g)),
                "Throttle outside left rail range",
            )
            length = metrics["stroke_m"] = math.dist(a, b)
            check(0.1399999 <= length <= 0.2500001, "Throttle stroke out of range")
            metrics["throttle_reach_m"] = reach(RAIL[2], g)
            delta = sub(b, a)
            t = min(1, max(0, dot(sub(g, a), delta) / max(length**2, 1e-12)))
            gap = math.dist(g, [x + t * y for x, y in zip(a, delta)])
            metrics["rail_offset_m"] = gap
            check(gap <= 0.06, "THROTTLE_GRIP more than 6 cm from rail")
        buttons, opaque, screen = {}, [], []
        glazing = set()
        for name, node, world, parents in scene:
            parts = list(file.primitives(node, world))
            faces = [tri for _, _, tris in parts for tri in tris]
            metrics["triangles"] += len(faces)
            display = name == SCREEN or name.startswith("MFD_")
            if display or name.startswith(("BTN_", "LED_")):
                check(bool(faces), f"{name} requires a mesh")
            if not faces:
                continue
            if name != SCREEN:
                for mat, _, tris in parts:
                    alpha = mat.get("pbrMetallicRoughness", {}).get("baseColorFactor", [1] * 4)[3]
                    if mat.get("alphaMode") == "BLEND" and alpha <= 0.1:
                        glazing.add(node["mesh"])
                    else:
                        opaque.extend((name, tri) for tri in tris)
            if name.startswith("LED_"):
                check(
                    any(
                        max(m.get("emissiveFactor", [0])) > 0 or "emissiveTexture" in m
                        for m, _, _ in parts
                    ),
                    f"{name} must emit light",
                )
            if not (display or name.startswith("BTN_")):
                continue
            points = [v for face in faces for v in face]
            center = tuple((min(axis) + max(axis)) / 2 for axis in zip(*points))
            require(
                any(math.hypot(*cross(sub(b, a), sub(c, a))) > 1e-12 for a, b, c in faces),
                f"{name} mesh is degenerate",
            )
            if name.startswith("BTN_"):
                buttons[name] = center
                metrics["button_reach_m"][name] = reach(name, center)
                continue
            for _, uv, _ in parts:
                check(
                    bool(uv)
                    and all(-1e-6 <= x <= 1.000001 for pair in uv for x in pair)
                    and all(max(axis) > min(axis) for axis in zip(*uv)),
                    f"{name} invalid TEXCOORD_0",
                )
            if name != SCREEN:
                normal = tuple(map(sum, zip(*(cross(sub(b, a), sub(c, a)) for a, b, c in faces))))
                toward = sub(eye, center)
                check(
                    dot(normal, toward) > 0.5 * math.hypot(*normal) * math.hypot(*toward),
                    f"{name} must face the eye within 60 degrees",
                )
                continue
            screen = faces
            angles = [math.degrees(math.atan2(x - eye[0], eye[2] - z)) for x, y, z in points]
            span = metrics["screen_span_deg"] = max(angles) - min(angles)
            check(
                89.9999 <= span <= 125.0001 and min(angles) < 0 < max(angles), "Invalid screen span"
            )
            # Horizontal cross-section through the eye, including interpolated edges.
            section = []
            for face in faces:
                for a, b in zip(face, face[1:] + face[:1]):
                    if a[1] <= eye[1] <= b[1] and b[1] > a[1]:
                        t = (eye[1] - a[1]) / (b[1] - a[1])
                        section.append((a[0] + t * (b[0] - a[0]), a[2] + t * (b[2] - a[2])))
            require(
                section and min(section)[0] < eye[0] < max(section)[0], "Screen misses eye level"
            )
            left, right = min(section), max(section)
            a = max(p for p in section if p[0] <= eye[0])
            b = min(p for p in section if p[0] >= eye[0])

            def interpolate(a, b):
                return a[1] + (b[1] - a[1]) * (eye[0] - a[0]) / max(1e-12, b[0] - a[0])

            depth = metrics["screen_distance_m"] = eye[2] - interpolate(a, b)
            sag = metrics["screen_curvature_m"] = abs(interpolate(left, right) - interpolate(a, b))
            check(0.999999 <= depth <= 1.350001, "Screen center distance out of range")
            check(sag > 0.0001, "Flat viewscreen")
        pairs = [
            (math.dist(buttons[a], buttons[b]), a, b) for a, b in itertools.combinations(buttons, 2)
        ]
        if pairs:
            gap, a, b = min(pairs)
            metrics["min_button_clearance_m"] = gap
            check(gap >= 0.022 - 1e-7, f"{a} and {b} too close")
        check(
            (allow_low_tri or metrics["triangles"] >= 25000)
            and metrics["triangles"] <= MAX_TRIANGLES,
            f"Triangle budget violated ({metrics['triangles']})",
        )
        metrics["enclosure"] = enclosure(screen, opaque, eye, len(glazing), check)
        if screen:
            blocked = metrics["obstructions"] = sightlines(screen, opaque, eye)
            check(not blocked, "Gunnery cone obstructed by " + ", ".join(blocked))
    except (
        OSError,
        LookupError,
        TypeError,
        ValueError,
        AttributeError,
        ArithmeticError,
        struct.error,
        RecursionError,
    ) as exc:
        errors.append(f"Invalid GLB ({type(exc).__name__}) {exc}")
    return dict(
        file=str(path), passed=not errors, errors=errors, warnings=warnings, metrics=metrics
    )


def render(path, out, engine, eye):
    import bpy
    import numpy as np
    from mathutils import Vector, Euler

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=path)
    scene = bpy.context.scene
    scene.render.engine = engine
    if engine == "CYCLES":
        scene.cycles.device = "CPU"
        scene.cycles.samples = 16
        scene.cycles.use_denoising = True
    else:
        scene.eevee.taa_render_samples = 16
        scene.eevee.use_gtao = True
    scene.render.resolution_x, scene.render.resolution_y = 1280, 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.world = bpy.data.worlds.new("Deep space")
    scene.world.use_nodes = True
    world = scene.world.node_tree
    sky = world.nodes.new("ShaderNodeTexEnvironment")
    sky.image = bpy.data.images.new("Stellar sky", 4096, 2048, float_buffer=True)
    stars = np.ones((2048, 4096, 4), dtype=np.float32)
    lat, lon = np.ogrid[-1:1:2048j, -math.pi : math.pi : 4096j]
    band = np.exp(-(((lat - 0.32 * np.sin(2 * lon)) / 0.17) ** 2))
    stars[:, :, :3] = (0.002, 0.005, 0.013) + band[:, :, None] * (0.008, 0.014, 0.03)
    rng = np.random.default_rng(42)
    # Uniform solid angle avoids concentrations at the equirectangular poles.
    rows = ((np.arcsin(rng.uniform(-1, 1, 12500)) / math.pi + 0.5) * 2048).astype(int)
    stars[rows, rng.integers(4096, size=len(rows)), :3] = rng.uniform(0.24, 2, (len(rows), 1))
    sky.image.pixels.foreach_set(stars.ravel())
    world.links.new(sky.outputs["Color"], world.nodes["Background"].inputs["Color"])
    for pos, color, power in [
        ((-0.5, 0.1, 0.65), (0.6, 0.8, 1), 24),
        ((0.75, 0.45, 0.25), (1, 0.72, 0.55), 14),
        ((0, -0.15, 0.2), (0.55, 0.75, 1), 9),
    ]:
        bpy.ops.object.light_add(type="AREA", location=pos)
        light = bpy.context.object
        light.data.energy, light.data.color, light.data.size = power, color, 0.75
        light.rotation_euler = (
            (Vector((0, 0.5, -0.4)) - light.location).to_track_quat("-Z", "Y").to_euler()
        )
    bpy.ops.object.light_add(type="AREA", location=(0.08, 0.04, 0.23))
    aft = bpy.context.object
    aft.data.energy, aft.data.color, aft.data.size = 6, (0.78, 0.86, 1), 0.4
    aft.rotation_euler = Vector((0, -1, -0.38)).to_track_quat("-Z", "Y").to_euler()
    pixels = np.ones((1024, 2048, 4), dtype=np.float32)
    y, x = np.mgrid[-512:512, -1024:1024]
    r = np.hypot(x, y)
    pixels[:, :, :3] = (0.15 + np.exp(-(((y - 0.27 * x + 180) / 130) ** 2)))[:, :, None] * np.array(
        [0.014, 0.035, 0.085]
    )
    rng = np.random.default_rng(21)
    pixels[rng.random(r.shape) < 0.002, :3] = 3
    pixels[(abs(r - 65) < 1.6) | ((np.minimum(abs(x), abs(y)) <= 1) & (r > 45) & (r < 88)), :3] = (
        0.15,
        0.9,
        0.8,
    )
    pixels[(abs(y) < 2) & (abs(x) > 120) & (abs(x) < 400) & (x % 80 < 50), :3] = (0.1, 0.55, 0.65)
    image = bpy.data.images.new("Calibration", 2048, 1024, float_buffer=True)
    image.pixels.foreach_set(pixels.ravel())
    mat = bpy.data.materials.new("Calibration")
    mat.use_nodes = True
    tree = mat.node_tree
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = image
    emit = tree.nodes.new("ShaderNodeEmission")
    tree.links.new(tex.outputs[0], emit.inputs[0])
    tree.links.new(emit.outputs[0], tree.nodes.get("Material Output").inputs[0])
    mesh = bpy.data.objects[SCREEN].data
    mesh.materials.clear()
    mesh.materials.append(mat)
    # Distinct calibration patterns expose occlusion, seams and reversed UVs
    # on each display without changing the exported runtime surfaces.
    y, x = np.mgrid[-210:210, -255:255]
    r = np.hypot(x, y)
    for i, name in enumerate((*MFDS, "MFD_COMMS")):
        obj = bpy.data.objects.get(name)
        if not obj:
            continue
        panel = np.ones((420, 510, 4), dtype=np.float32)
        panel[:, :, :3] = (0.003, 0.011, 0.02)
        panel[(x % 60 == 0) | (y % 60 == 0), :3] = (0.01, 0.045, 0.085)
        edge = (abs(x) > 243) | (abs(y) > 198)
        if i == 0:
            lines = ((r % 54 < 2) & (r < 165)) | ((np.minimum(abs(x), abs(y)) < 1.5) & (r < 168))
            for cx, cy in ((30, 80), (-65, 15), (104, -42)):
                panel[np.hypot(x - cx, y - cy) < 7, :3] = (1, 0.36, 0.09)
        elif i == 1:
            lines = (
                ((abs(abs(x) - 130) < 3) & (abs(y) < 125) & (abs(y) > 86))
                | ((abs(abs(y) - 125) < 3) & (abs(x) < 130) & (abs(x) > 86))
                | (abs(r - 42) < 2)
                | (r < 6)
            )
        elif i == 2:
            lines = (
                (abs(y) < 155)
                & ((y + 150) % 60 < 26)
                & (x > -178)
                & (x < 110 + 52 * np.sin((y + 150) // 60 * 4))
                & (x % 21 < 17)
            )
        else:
            lines = (
                (abs(x) < 193)
                & (x % 12 < 6)
                & (abs(y) < 16 + 95 * np.sin(x * 0.053) ** 2 * np.cos(x * 0.014) ** 2)
            )
        panel[lines | edge, :3] = (0.028, 0.57, 0.79)
        test = bpy.data.images.new(name, 510, 420, float_buffer=True)
        test.pixels.foreach_set(panel.ravel())
        face = mat.copy()
        face.node_tree.nodes[tex.name].image = test
        obj.data.materials.clear()
        obj.data.materials.append(face)
    bpy.ops.object.camera_add(location=(eye[0], -eye[2], eye[1]))
    cam = scene.camera = bpy.context.object
    cam.data.angle = math.radians(95)
    cam.data.clip_start = 0.015
    for name, (yaw, pitch) in VIEWS.items():
        cam.rotation_euler = Euler((math.radians(90 + pitch), 0, math.radians(yaw)))
        scene.render.filepath = str(Path(out) / (name + ".png"))
        bpy.ops.render.render(write_still=True)


def previews(path, out, eye):
    exe = (
        os.environ.get("BLENDER_EXE")
        or shutil.which("blender")
        or (r"C:\Program Files\Blender Foundation\Blender 3.3\blender.exe")
    )
    out.mkdir(parents=True, exist_ok=True)
    files = [out / (name + ".png") for name in VIEWS]
    for engine in ("BLENDER_EEVEE", "CYCLES"):
        start = {p: p.stat().st_mtime_ns if p.exists() else None for p in files}
        result = subprocess.run(
            [
                exe,
                "--background",
                "--factory-startup",
                "--python-exit-code",
                "1",
                "--python",
                str(Path(__file__).resolve()),
                "--",
                "--internal-render",
                str(path.resolve()),
                str(out.resolve()),
                engine,
                json.dumps(eye),
            ]
        )
        if result.returncode == 0 and all(
            p.is_file() and p.stat().st_size > 32 and p.stat().st_mtime_ns != start[p]
            for p in files
        ):
            return dict(engine=engine, files=list(map(str, files)))
        print(f"{engine} failed to produce previews", flush=True)
    raise RuntimeError("Both Eevee and CPU Cycles preview renders failed")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("glb", type=Path)
    parser.add_argument("--allow-low-tri", action="store_true", help="Unit tests only")
    parser.add_argument("--report", type=Path)
    parser.add_argument("--render-previews", type=Path)
    args = parser.parse_args(argv)
    report = validate(args.glb, args.allow_low_tri)
    m = report["metrics"]
    if report["passed"] and args.render_previews:
        try:
            report["previews"] = previews(args.glb, args.render_previews, m["nodes"][EYE])
        except (RuntimeError, OSError) as exc:
            report["errors"].append(str(exc))
            report["passed"] = False
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2), encoding="utf8")
    for key in ("warnings", "errors"):
        for msg in report[key]:
            print(key[:-1].upper(), msg)
    print(
        "PASS" if report["passed"] else "FAIL",
        args.glb,
        m["triangles"],
        "triangles,",
        len(m["textures"]),
        "textures,",
        len(m["button_reach_m"]),
        "buttons,",
        len(report["errors"]),
        "errors",
    )
    return int(not report["passed"])


if __name__ == "__main__":
    if "--internal-render" in sys.argv and "--" in sys.argv:
        path, out, engine, eye = sys.argv[sys.argv.index("--internal-render") + 1 :]
        render(path, out, engine, json.loads(eye))
    else:
        sys.exit(main())
