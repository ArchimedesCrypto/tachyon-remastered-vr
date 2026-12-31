"""Linear Cycles finishes for the remaster cabins, station and flight gear.

Recipes follow studio/cabin.py, galspan_cabin.py, sable_cabin.py and
bulkhead.py. Materials are cached by recipe, since factions reuse names
such as Panel and Phosphor with different values. Use the returned mapping.
"""
import bpy
import numpy as np


def _existing(key):
    return next((m for m in bpy.data.materials if m.get("remaster_recipe") == key), None)


def _lamp(name, color, power):
    """An indicator cap. Its glow stays on the cap and its immediate socket."""
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*(c * 0.025 for c in color), 1)
    shader.inputs["Roughness"].default_value = 0.45
    shader.inputs["Specular"].default_value = 0.12
    shader.inputs["Emission"].default_value = (*color, 1)
    shader.inputs["Emission Strength"].default_value = power
    return mat


def _finish(name, color, metal, rough, grime=0.5, wear=0.5):
    """Old service metal with stains, soot in the corners and bare, rubbed edges."""
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    nodes, connect = mat.node_tree.nodes, mat.node_tree.links.new
    shader = nodes.get("Principled BSDF")
    shader.inputs["Specular"].default_value = 0.5 if wear else 0.16
    coords = nodes.new("ShaderNodeTexCoord")

    def noise(scale, detail, stretch=(1, 1, 1), rough=0.66):
        mapping = nodes.new("ShaderNodeMapping")
        mapping.inputs["Scale"].default_value = stretch
        connect(coords.outputs["Object"], mapping.inputs[0])
        node = nodes.new("ShaderNodeTexNoise")
        node.inputs["Scale"].default_value = scale
        node.inputs["Detail"].default_value = detail
        node.inputs["Roughness"].default_value = rough
        connect(mapping.outputs[0], node.inputs["Vector"])
        return node.outputs["Fac"]

    def shaped(value, low, high, start=0.0, end=1.0):
        node = nodes.new("ShaderNodeValToRGB")
        for item, at, level in zip(node.color_ramp.elements, (low, high), (start, end)):
            item.position = at
            item.color = (level, level, level, 1)
        connect(value, node.inputs[0])
        return node.outputs[0]

    def mix(kind, amount, a, b):
        node = nodes.new("ShaderNodeMixRGB")
        node.blend_type = kind
        for slot, value in zip(("Fac", "Color1", "Color2"), (amount, a, b)):
            if isinstance(value, (int, float)):
                node.inputs[slot].default_value = value
            elif isinstance(value, tuple):
                node.inputs[slot].default_value = (*value, 1)
            else:
                connect(value, node.inputs[slot])
        return node.outputs[0]

    # Neighboring plates came from different batches.
    batch = nodes.new("ShaderNodeObjectInfo")
    tone = mix("MULTIPLY", 1.0, color, shaped(batch.outputs["Random"], 0, 1, 0.84, 1.0))
    broad = shaped(noise(17, 8, rough=0.7), 0.3, 0.72, 1 - 0.6 * grime, 1.0)
    tone = mix("MULTIPLY", 1.0, tone, broad)
    tone = mix("MULTIPLY", grime, tone, shaped(noise(150, 9, rough=0.8), 0.36, 0.66, 0.4, 1.0))
    streak = shaped(noise(70, 7, (2.4, 0.16, 2.4), 0.72), 0.5, 0.68, 0, 0.75 * grime)
    tone = mix("MULTIPLY", streak, tone, (0.36, 0.31, 0.27))
    corner = nodes.new("ShaderNodeAmbientOcclusion")
    corner.samples = 6
    corner.inputs["Distance"].default_value = 0.014
    tone = mix("MULTIPLY", min(1.0, grime + 0.3), tone, shaped(corner.outputs["AO"], 0.3, 0.95, 0.16, 1.0))
    shine = shaped(noise(39, 7, rough=0.74), 0.27, 0.73, rough * 0.72, min(1.0, rough * 1.42))
    shell = (metal,) * 3
    if wear:
        # A rounded normal differs from the true face only beside an edge.
        soft = nodes.new("ShaderNodeBevel")
        soft.samples = 6
        soft.inputs["Radius"].default_value = 0.0013
        face = nodes.new("ShaderNodeNewGeometry")
        same = nodes.new("ShaderNodeVectorMath")
        same.operation = "DOT_PRODUCT"
        connect(soft.outputs[0], same.inputs[0])
        connect(face.outputs["Normal"], same.inputs[1])
        rubbed = mix(
            "MULTIPLY",
            1.0,
            shaped(same.outputs["Value"], 0.86, 0.985, 1, 0),
            shaped(noise(112, 8, rough=0.78), 0.4, 0.6),
        )
        # Fine scores across the faces, always sparse.
        score = shaped(noise(31, 9, (0.7, 6.5, 6.5), 0.82), 0.63, 0.67, 0, 0.5)
        bare = mix("MULTIPLY", 1.0, mix("LIGHTEN", 1.0, rubbed, score), (wear,) * 3)
        tone = mix("MIX", bare, tone, tuple(0.12 + 0.72 * c for c in color))
        shine = mix("MIX", bare, shine, (0.32,) * 3)
        shell = mix("MIX", bare, shell, (0.86,) * 3)
    for slot, value in (("Metallic", shell), ("Roughness", shine), ("Base Color", tone)):
        if isinstance(value, tuple):
            shader.inputs[slot].default_value = value[0]
        else:
            connect(value, shader.inputs[slot])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.17
    bump.inputs["Distance"].default_value = 0.0005
    connect(mix("MIX", 0.45, noise(140, 6), noise(870, 3)), bump.inputs["Height"])
    connect(bump.outputs[0], shader.inputs["Normal"])
    return mat


def _scanned(mat):
    """Dim the corners of a tube and break its glow into raster lines."""
    tree = mat.node_tree
    shader = tree.nodes.get("Principled BSDF")
    glow = shader.inputs["Emission Strength"].default_value
    coords = tree.nodes.new("ShaderNodeTexCoord")
    lines = tree.nodes.new("ShaderNodeTexWave")
    lines.bands_direction = "Y"
    lines.inputs["Scale"].default_value = 110
    corner = tree.nodes.new("ShaderNodeAmbientOcclusion")
    corner.samples = 8
    corner.inputs["Distance"].default_value = 0.022
    shade = tree.nodes.new("ShaderNodeMapRange")
    for slot, value in (("From Min", 0.5), ("From Max", 1.0), ("To Min", 0.15), ("To Max", glow)):
        shade.inputs[slot].default_value = value * (glow if slot == "To Min" else 1)
    raster = tree.nodes.new("ShaderNodeMapRange")
    raster.inputs["To Min"].default_value = 0.62
    gain = tree.nodes.new("ShaderNodeMath")
    gain.operation = "MULTIPLY"
    connect = tree.links.new
    connect(coords.outputs["Object"], lines.inputs["Vector"])
    connect(lines.outputs["Fac"], raster.inputs["Value"])
    connect(corner.outputs["AO"], shade.inputs["Value"])
    connect(shade.outputs["Result"], gain.inputs[0])
    connect(raster.outputs["Result"], gain.inputs[1])
    connect(gain.outputs["Value"], shader.inputs["Emission Strength"])


def _palette(recipes, base=None):
    result = {} if base is None else base
    for builder, name, *args in recipes:
        key = repr((builder.__name__, name, args))
        mat = _existing(key)
        if mat is None:
            mat = builder(name, *args)
            mat["remaster_recipe"] = key
        result[name] = mat
    return result


def _crt(name, color, power):
    mat = _lamp(name, color, power)
    _scanned(mat)
    return mat


def ensure_orion_palette():
    return _palette([
        (_finish, "Slate", (0.066, 0.066, 0.073), 0.55, 0.42, 0.6, 0.55),
        (_finish, "Gunmetal", (0.105, 0.104, 0.108), 0.68, 0.40, 0.65, 0.65),
        (_finish, "Charcoal", (0.027, 0.027, 0.031), 0.35, 0.48, 0.5, 0.4),
        (_finish, "Raw steel", (0.29, 0.285, 0.275), 0.82, 0.34, 0.6, 0.5),
        (_finish, "Seal", (0.008, 0.008, 0.010), 0.02, 0.62, 0.2, 0),
        (_finish, "Well", (0.0035, 0.0035, 0.0045), 0.05, 0.55, 0, 0),
        (_lamp, "Red low", (0.36, 0.008, 0.004), 0.05),
        (_lamp, "Red", (0.66, 0.012, 0.006), 0.09),
        (_lamp, "Red high", (0.92, 0.035, 0.012), 0.16),
        (_lamp, "Amber", (0.92, 0.36, 0.045), 0.55),
        (_lamp, "Amber low", (0.62, 0.17, 0.015), 0.16),
        (_lamp, "Blue low", (0.06, 0.12, 0.30), 0.22),
    ])


def ensure_galspan_palette():
    return _palette([
        (_finish, "Teal steel", (0.066, 0.094, 0.092), 0.55, 0.46, 0.85, 0.6),
        (_finish, "Teal dark", (0.046, 0.066, 0.065), 0.5, 0.48, 0.85, 0.55),
        (_finish, "Rubbed teal", (0.125, 0.155, 0.148), 0.7, 0.42, 0.7, 0.5),
        (_finish, "Brushed teal", (0.074, 0.090, 0.086), 0.45, 0.54, 0.7, 0.5),
        (_finish, "Pale steel", (0.27, 0.295, 0.29), 0.45, 0.42, 0.7, 0.5),
        (_finish, "Grey steel", (0.105, 0.108, 0.114), 0.45, 0.5, 0.75, 0.55),
        (_finish, "Panel", (0.040, 0.041, 0.045), 0.4, 0.5, 0.75, 0.5),
        (_finish, "Console steel", (0.028, 0.029, 0.031), 0.35, 0.52, 0.75, 0.45),
        (_finish, "Console face", (0.0095, 0.010, 0.0105), 0.2, 0.55, 0.75, 0.32),
        (_finish, "Channel", (0.013, 0.018, 0.018), 0.3, 0.55, 0.5, 0.35),
        (_finish, "Blue key", (0.010, 0.013, 0.034), 0.15, 0.4, 0.4, 0.3),
        (_lamp, "Yellow", (0.80, 0.50, 0.02), 0.15),
        (_lamp, "Orange", (0.90, 0.13, 0.015), 0.17),
        (_lamp, "Green low", (0.03, 0.20, 0.05), 0.20),
    ], ensure_orion_palette())


def ensure_mercenary_palette():
    return _palette([
        (_finish, "Bronze", (0.200, 0.146, 0.098), 0.5, 0.46, 0.75, 0.75),
        (_finish, "Bronze worn", (0.25, 0.188, 0.132), 0.5, 0.45, 0.8, 0.8),
        (_finish, "Chips", (0.36, 0.305, 0.255), 0.45, 0.45, 0.8, 0.8),
        (_finish, "Weathered", (0.105, 0.093, 0.082), 0.48, 0.46, 0.85, 0.75),
        (_finish, "Weathered dark", (0.058, 0.052, 0.049), 0.48, 0.46, 0.8, 0.7),
        (_finish, "Violet steel", (0.110, 0.098, 0.108), 0.55, 0.42, 0.7, 0.55),
        (_finish, "Column steel", (0.036, 0.032, 0.030), 0.55, 0.42, 0.75, 0.6),
        (_finish, "Well steel", (0.19, 0.165, 0.152), 0.6, 0.42, 0.7, 0.4),
        (_lamp, "Phosphor", (0.21, 0.32, 0.012), 0.005),
        (_lamp, "Trace", (0.46, 0.60, 0.04), 0.036),
        (_lamp, "Trace low", (0.30, 0.44, 0.03), 0.012),
        (_lamp, "Pip violet", (0.55, 0.10, 0.50), 0.05),
        (_lamp, "Pip green", (0.08, 0.55, 0.12), 0.05),
        (_lamp, "Pip amber", (0.75, 0.30, 0.04), 0.06),
    ], ensure_orion_palette())


def ensure_bora_palette():
    return _palette([
        (_finish, "Hide", (0.128, 0.094, 0.064), 0.42, 0.50, 0.85, 0.6),
        (_finish, "Hide dark", (0.088, 0.064, 0.044), 0.42, 0.52, 0.85, 0.55),
        (_finish, "Channel", (0.022, 0.019, 0.015), 0.3, 0.55, 0.5, 0.35),
        (_finish, "Panel", (0.044, 0.037, 0.030), 0.45, 0.48, 0.75, 0.5),
        (_finish, "Key", (0.020, 0.019, 0.018), 0.3, 0.42, 0.4, 0.7),
        (_finish, "Trim", (0.235, 0.215, 0.19), 0.72, 0.42, 0.7, 0.5),
        (_finish, "Bright trim", (0.40, 0.395, 0.38), 0.85, 0.33, 0.55, 0.5),
        (_finish, "Oxide", (0.150, 0.040, 0.007), 0.12, 0.58, 0.75, 0.25),
        (_finish, "Ochre", (0.40, 0.27, 0.022), 0.12, 0.52, 0.8, 0.4),
        (_finish, "Guard red", (0.24, 0.022, 0.012), 0.1, 0.45, 0.6, 0.4),
        (_finish, "Planks", (0.022, 0.025, 0.028), 0.35, 0.55, 0.7, 0.45),
        (_crt, "Phosphor", (0.20, 0.40, 0.004), 0.17),
        (_lamp, "Trace", (0.34, 0.62, 0.03), 0.16),
        (_lamp, "Pilot yellow", (0.80, 0.62, 0.03), 0.22),
        (_lamp, "Pilot green", (0.08, 0.20, 0.03), 0.10),
        (_lamp, "Pilot red", (0.22, 0.035, 0.025), 0.10),
        (_hazard, "Hazard", (0.40, 0.27, 0.022), 0.024),
    ], ensure_orion_palette())


def _tint(mat, mask, color):
    """Apply a pattern to the worn base while preserving existing surface detail."""
    tree = mat.node_tree
    base = tree.nodes.get("Principled BSDF").inputs["Base Color"]
    tint = tree.nodes.new("ShaderNodeMixRGB")
    tint.blend_type = "MULTIPLY"
    tint.inputs[2].default_value = (*color, 1)
    tree.links.new(mask, tint.inputs[0])
    tree.links.new(base.links[0].from_socket, tint.inputs[1])
    tree.links.new(tint.outputs[0], base)


def _hazard(name, color, pitch):
    mat = _finish(name, color, 0.1, 0.55, 0.8, 0.4)
    tree = mat.node_tree
    coords = tree.nodes.new("ShaderNodeTexCoord")
    axis = tree.nodes.new("ShaderNodeVectorMath")
    axis.operation = "DOT_PRODUCT"
    axis.inputs[1].default_value = (1 / pitch, 0.5 / pitch, 0.5 / pitch)
    frac = tree.nodes.new("ShaderNodeMath")
    frac.operation = "FRACT"
    stripe = tree.nodes.new("ShaderNodeMath")
    stripe.operation = "LESS_THAN"
    stripe.inputs[1].default_value = 0.5
    tree.links.new(coords.outputs["Object"], axis.inputs[0])
    tree.links.new(axis.outputs["Value"], frac.inputs[0])
    tree.links.new(frac.outputs[0], stripe.inputs[0])
    _tint(mat, stripe.outputs[0], (0.04, 0.06, 0.38))
    return mat


def _deck(name, color, spacing, grate):
    """Staggered steel fasteners or rows of recessed catwalk perforations."""
    mat = _finish(name, color, 0.78, 0.46, 0.75, 0.6)
    tree = mat.node_tree
    grid = tree.nodes.new("ShaderNodeTexVoronoi")
    grid.voronoi_dimensions = "2D"
    grid.inputs["Scale"].default_value = 1 / spacing
    grid.inputs["Randomness"].default_value = 0
    tree.links.new(tree.nodes.new("ShaderNodeTexCoord").outputs["Object"], grid.inputs[0])
    mask = tree.nodes.new("ShaderNodeMath")
    mask.operation = "LESS_THAN"
    mask.inputs[1].default_value = 0.34 if grate else 0.055
    tree.links.new(grid.outputs["Distance"], mask.inputs[0])
    _tint(mat, mask.outputs[0], (0.07,) * 3 if grate else (1.65,) * 3)
    normal = tree.nodes.get("Principled BSDF").inputs["Normal"]
    bump = tree.nodes.new("ShaderNodeBump")
    bump.invert = grate
    bump.inputs["Distance"].default_value = 0.002
    tree.links.new(normal.links[0].from_socket, bump.inputs["Normal"])
    tree.links.new(mask.outputs[0], bump.inputs["Height"])
    tree.links.new(bump.outputs[0], normal)
    return mat


def ensure_starbase_palette():
    return _palette([
        (_deck, "Bulkhead steel", (0.135, 0.129, 0.125), 0.24, False),
        (_deck, "Catwalk iron", (0.052, 0.052, 0.056), 0.045, True),
        (_hazard, "Hazard", (0.62, 0.37, 0.012), 0.18),
        (_lamp, "Work light", (0.99, 0.56, 0.21), 0.82),
    ], ensure_orion_palette())


def ensure_glove_palette():
    return _palette([
        (_finish, "Nomex", (0.028, 0.028, 0.032), 0, 0.81, 0.42, 0),
        (_finish, "Leather", (0.032, 0.028, 0.025), 0, 0.64, 0.5, 0),
        (_finish, "Grip rubber", (0.012, 0.012, 0.014), 0, 0.73, 0.36, 0),
        (_finish, "Wrist cuff", (0.076, 0.078, 0.081), 0.56, 0.58, 0.52, 0.44),
        (_lamp, "Emitter lens", (0.74, 0.24, 0.044), 0.2),
    ])


# Five columns per glyph, least significant bit at the top.
_GLYPHS = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 -+/.&:<>_?",
    """7e0909097e 7f49494936 3e41414122 7f4141221c 7f49494941 7f09090901
    3e4141497a 7f0808087f 00417f4100 2040413f01 7f08142241 7f40404040
    7f020c027f 7f0408107f 3e4141413e 7f09090906 3e4151215e 7f09192946
    2649494932 01017f0101 3f4040403f 1f2040201f 7f2018207f 6314081463
    0304780403 6151494543 3e4549513e 00427f4000 6251494946 2241494936
    1814127f10 2745454539 3e49494932 0171090503 3649494936 264949493e
    0000000000 0808080808 08083e0808 6010080403 0060600000 3649552250
    0036360000 0814224100 0041221408 4040404040 0201510906""".split()))


def create_backlit_stencil_material(name, label, legend_rgb=(0.95, 0.56, 0.14),
                                    bg_rgb=(0.012, 0.013, 0.016), power=0.65):
    """Smoked keycap with an uppercase stencil on its local XY face (+Z outward)."""
    text = label.upper().strip()
    if not text or set(text).difference(_GLYPHS):
        raise ValueError(f"Unsupported stencil legend {label!r}")
    key = repr(("stencil", name, text, legend_rgb, bg_rgb, power))
    cached = _existing(key)
    if cached:
        return cached
    columns = np.frombuffer(b"\0".join(bytes.fromhex(_GLYPHS[c]) for c in text), np.uint8)
    bits = (columns[None, :] >> np.arange(6, -1, -1)[:, None]) & 1
    mask = np.kron(np.pad(bits, ((2, 2), (2, 2))), np.ones((32, 32), np.float32))
    for i, char in enumerate(text):
        if char in "ABDEOPQR04689":
            x = (6 * i + 4) * 32 + 16
            mask[:, x-3:x+3] = 0
    height, width = mask.shape
    rgba = np.ones((height, width, 4), np.float32)
    rgba[:, :, :3] = mask[:, :, None] * legend_rgb
    image = bpy.data.images.new(name + "_legend", width, height, alpha=False)
    image.colorspace_settings.name = "Non-Color"
    image.pixels.foreach_set(rgba.ravel())
    image.pack()
    mat = _lamp(name, legend_rgb, power)
    mat["remaster_recipe"] = key
    tree = mat.node_tree
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*bg_rgb, 1)
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = image
    tex.extension = "CLIP"
    coords = tree.nodes.new("ShaderNodeTexCoord")
    tree.links.new(coords.outputs["Generated"], tex.inputs["Vector"])
    # Generated Z is one on the front and zero on the opposite face.
    xyz = tree.nodes.new("ShaderNodeSeparateXYZ")
    tree.links.new(coords.outputs["Generated"], xyz.inputs[0])
    front = tree.nodes.new("ShaderNodeMath")
    front.operation = "GREATER_THAN"
    front.inputs[1].default_value = 0.49
    tree.links.new(xyz.outputs["Z"], front.inputs[0])
    gain = tree.nodes.new("ShaderNodeMath")
    gain.operation = "MULTIPLY"
    gain.inputs[1].default_value = power
    tree.links.new(front.outputs[0], gain.inputs[0])
    tree.links.new(gain.outputs[0], shader.inputs["Emission Strength"])
    tree.links.new(tex.outputs["Color"], shader.inputs["Emission"])
    return mat


def _poly_mask(x, y, poly):
    """Signed-like interior mask (True inside convex/simple polygon) using ray casting."""
    inside = np.zeros(x.shape, dtype=bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        cond = ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / ((y2 - y1) + 1e-12) + x1)
        inside ^= cond
    return inside


def create_faction_emblem_material(faction, name=None, size=512, power=0.18):
    """Authentic brushed-metal & stenciled faction insignia placard (GalSpan, Bora, Mercenary).

    Uses UV coordinates [0..1] on a quad facing the pilot. Keep unbaked so insignia stays razor-sharp.
    """
    tag = faction.strip().lower()
    if tag not in ("galspan", "bora", "mercenary"):
        raise ValueError(f"Unsupported faction emblem {faction!r}")
    mat_name = name or f"FactionEmblem_{tag}"
    key = repr(("faction_emblem", mat_name, tag, size, power))
    cached = _existing(key)
    if cached:
        return cached

    # Grid in [-1, 1], y_up = +1 at top of placard (matches Blender image bottom-to-top rows).
    lin = np.linspace(-1.0, 1.0, size, dtype=np.float32)
    xx, yy = np.meshgrid(lin, lin)
    # comm_insignia.py uses y pointing DOWN, so y_dn = -yy.
    y_dn = -yy
    u_abs = np.abs(xx)

    rng = np.random.default_rng({"galspan": 101, "bora": 202, "mercenary": 303}[tag])
    grain = (rng.normal(0.0, 0.015, (size, size)) + rng.normal(0.0, 0.018, (size, 1))).astype(np.float32)

    base = np.zeros((size, size, 3), dtype=np.float32)
    emit = np.zeros((size, size, 3), dtype=np.float32)

    if tag == "galspan":
        # Slate-teal corporate aerospace plate with GalSpan crown + twin swept horns (comm_insignia.py).
        base[:] = np.array([0.042, 0.068, 0.070], dtype=np.float32)
        border = (np.abs(xx) > 0.88) | (np.abs(yy) > 0.88)
        inner_line = ((np.abs(xx) > 0.82) & (np.abs(xx) < 0.85)) | ((np.abs(yy) > 0.82) & (np.abs(yy) < 0.85))
        base[border] = (0.020, 0.032, 0.035)
        base[inner_line] = (0.14, 0.24, 0.25)
        emit[inner_line] = (0.08, 0.22, 0.25)

        sx, sy = xx / 0.64, (y_dn - 0.02) / 0.64
        su = np.abs(sx)
        cap = 0.61 - np.hypot(su, (sy + 0.115) * 0.83)
        foot = _poly_mask(su, sy, [(-0.10, 0.36), (0.14, 0.36), (0.19, 0.74), (-0.10, 0.74)])
        disc = (cap > 0.0) | foot
        outer = 1.0 - np.hypot(su, (sy - 0.16) / 0.82)
        inner = np.hypot(su, (sy + 0.14) / 1.07) - 0.67
        horn = (outer > 0.0) & (inner > 0.0) & ((su - 0.15 - 0.31 * (sy - 0.55)) > 0.0) & ((sy + 0.43 - 0.27 * (su - 0.7)) > 0.0)
        rim = ((cap > -0.045) | ((outer > -0.045) & (inner > -0.045) & ((su - 0.11 - 0.31 * (sy - 0.55)) > 0.0) & ((sy + 0.47 - 0.27 * (su - 0.7)) > 0.0)))
        base[rim] = (0.28, 0.34, 0.34)
        base[horn] = (0.014, 0.024, 0.026)
        base[disc] = (0.030, 0.175, 0.265)
        emit[disc] = (0.06, 0.34, 0.46)
        emit[rim & ~disc & ~horn] = (0.10, 0.20, 0.22)
        metal_val, rough_val = 0.62, 0.36
    elif tag == "bora":
        # Weathered industrial bronze-iron plate with Bora vermilion bars + bone-ochre open chevron crest.
        base[:] = np.array([0.095, 0.072, 0.052], dtype=np.float32)
        # Diagonal hazard corner bars
        stripe = (((xx + yy) * 7.5) % 1.0) < 0.48
        corners = (np.abs(yy) > 0.76) & (np.abs(xx) < 0.90)
        base[corners & stripe] = (0.58, 0.33, 0.020)
        base[corners & ~stripe] = (0.016, 0.014, 0.012)
        # Bora vermilion paint bars flanking crest (comm_insignia.py shoulder tone)
        bars = (u_abs > 0.56) & (u_abs < 0.78) & (np.abs(yy) < 0.52)
        seam_gap = np.abs(yy) < 0.055
        base[bars & ~seam_gap] = (0.64, 0.105, 0.014)
        emit[bars & ~seam_gap] = (0.38, 0.065, 0.010)
        # Open chevron + inner tick (comm_insignia.py collar_mark)
        cx, cy = xx * 62.0, y_dn * 62.0
        arch = _poly_mask(cx, cy, [(-34, 14), (0, -21), (34, 14), (16, 15), (0, -3), (-16, 15)])
        tick = _poly_mask(cx, cy, [(-11, 16), (0, 3), (11, 16)])
        crest = arch | tick
        base[crest] = (0.78, 0.68, 0.46)
        emit[crest] = (0.48, 0.32, 0.10)
        metal_val, rough_val = 0.50, 0.48
    else:
        # Independent / Mercenary weathered charcoal-bronze crest with amber chevron wings.
        base[:] = np.array([0.056, 0.050, 0.044], dtype=np.float32)
        ring = np.abs(np.hypot(xx, yy) - 0.68) < 0.055
        wing = _poly_mask(u_abs, y_dn, [(0.14, 0.20), (0.62, -0.22), (0.58, -0.02), (0.14, 0.38)])
        diamond = (np.abs(xx) + np.abs(y_dn)) < 0.22
        base[ring] = (0.28, 0.22, 0.14)
        base[wing | diamond] = (0.66, 0.36, 0.06)
        emit[wing | diamond] = (0.32, 0.18, 0.03)
        metal_val, rough_val = 0.54, 0.44

    # Subtle grime/wear variation
    base = np.clip(base + grain[:, :, None], 0.0, 1.0)
    # Encode BaseColor in sRGB for Blender sRGB image texture
    base_srgb = np.power(base, 1.0 / 2.2)
    emit_srgb = np.power(np.clip(emit, 0.0, 1.0), 1.0 / 2.2)

    def _pack_img(img_name, rgb):
        rgba = np.ones((size, size, 4), dtype=np.float32)
        rgba[:, :, :3] = rgb
        img = bpy.data.images.new(img_name, size, size, alpha=False)
        img.colorspace_settings.name = "sRGB"
        img.pixels.foreach_set(rgba.ravel())
        img.pack()
        return img

    img_base = _pack_img(mat_name + "_Base", base_srgb)
    img_emit = _pack_img(mat_name + "_Emit", emit_srgb)

    mat = bpy.data.materials.new(mat_name)
    mat["remaster_recipe"] = key
    mat.use_nodes = True
    tree = mat.node_tree
    shader = tree.nodes.get("Principled BSDF")
    shader.inputs["Metallic"].default_value = metal_val
    shader.inputs["Roughness"].default_value = rough_val
    shader.inputs["Emission Strength"].default_value = power

    tex_b = tree.nodes.new("ShaderNodeTexImage")
    tex_b.image = img_base
    tex_e = tree.nodes.new("ShaderNodeTexImage")
    tex_e.image = img_emit
    tree.links.new(tex_b.outputs["Color"], shader.inputs["Base Color"])
    tree.links.new(tex_e.outputs["Color"], shader.inputs["Emission"])
    return mat

