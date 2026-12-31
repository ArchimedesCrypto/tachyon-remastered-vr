"""Blender 3.3 Cycles atlas baking for remaster cabins and VR hardware.

Call in Object mode. Baking commits evaluated mesh geometry, replaces UVs and
materials on the supplied objects, and preserves node names and transforms.
Pass output_dir explicitly or set the scene render path to a directory.
"""
import argparse
import json
import math
import os
from pathlib import Path
import struct
import sys
import time

import bpy
from mathutils import Matrix, Vector
import numpy as np

UV = "UVMap_Bake"


def configure_cycles_gpu(samples=32, prefer_optix=True):
    """Return the selected backend. Enable only GPUs on that backend."""
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.samples = samples
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for backend in (("OPTIX", "CUDA") if prefer_optix else ("CUDA", "OPTIX")):
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
        except (TypeError, RuntimeError):
            continue
        devices = [d for d in prefs.devices if d.type == backend]
        if devices:
            for d in prefs.devices:
                d.use = d.type == backend
            scene.cycles.device = "GPU"
            print(backend, [d.name for d in devices], flush=True)
            return backend
    scene.cycles.device = "CPU"
    return "CPU"


def _select(objects):
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = objects[0]


def _triangles(objects):
    graph = bpy.context.evaluated_depsgraph_get()
    total = 0
    for obj in objects:
        evaluated = obj.evaluated_get(graph)
        mesh = evaluated.to_mesh()
        mesh.calc_loop_triangles()
        total += len(mesh.loop_triangles)
        evaluated.to_mesh_clear()
    return total


def import_remaster_cabin(blend_path, *, exclude_collections=("08  |  Cabin illumination and camera",),
                          bevel_segments=1, hero_keywords=("Radar", "Cradle", "Scope", "Visor", "Cowl", "Arch"),
                          hero_bevel_segments=2, wrap_y_up_to_z_up=True):
    """Append the source scene temporarily to retain collection membership.

    Flatten source parenting into the wrapper without transforming vertices.
    Leave mesh modifiers editable until bake_atlas_group.
    """
    with bpy.data.libraries.load(str(Path(blend_path).resolve()), link=False) as (src, dst):
        dst.scenes = src.scenes[:1]
    source = dst.scenes[0]
    excluded = {o for c in source.collection.children_recursive
                if c.name in exclude_collections for o in c.all_objects}
    objects = [o for o in source.objects if o.type in {"MESH", "CURVE"} and o not in excluded]
    collection = bpy.context.scene.collection
    root = bpy.data.objects.new("REMASTER_IMPORT_ROOT", None)
    collection.objects.link(root)
    if wrap_y_up_to_z_up:
        root.rotation_euler.x = math.pi / 2
    transforms = [o.matrix_world.copy() for o in objects]
    for obj, transform in zip(objects, transforms):
        for group in tuple(obj.users_collection):
            group.objects.unlink(obj)
        collection.objects.link(obj)
        obj.parent = root
        obj.matrix_parent_inverse.identity()
        obj.matrix_basis = transform
    bpy.data.scenes.remove(source)
    before = _triangles(objects)
    curves = []
    for obj in objects:
        hero = any(word.casefold() in obj.name.casefold() for word in hero_keywords)
        segments = hero_bevel_segments if hero else bevel_segments
        for mod in obj.modifiers:
            if mod.type == "BEVEL" and segments is not None:
                mod.segments = min(mod.segments, segments)
        if obj.type == "CURVE":
            curves.append(obj)
            if segments is not None:
                obj.data.bevel_resolution = min(obj.data.bevel_resolution, segments)
    if curves:
        _select(curves)
        bpy.ops.object.convert(target="MESH")
    bpy.context.view_layer.update()
    inverse = Matrix.Rotation(-math.pi / 2, 4, "X") if wrap_y_up_to_z_up else Matrix.Identity(4)
    error = max(((inverse @ o.matrix_world @ v.co) - (mat @ v.co)).length
                for o, mat in zip(objects, transforms) for v in o.data.vertices)
    stats = dict(objects=len(objects), curves=len(curves), original_triangles=before,
                 triangles=_triangles(objects), roundtrip_error_m=error)
    print("Import", stats, flush=True)
    return root, objects, stats


def _batch(name):
    """Cycles 3.3 non-instanced Object Info Random, hash_uint2(hash_string(name), 0)."""
    h = 0
    for byte in name.encode():
        h = (37 * h + byte) & 0xffffffff
    seed = 0xdeadbeef + 8 + 13
    words = [(seed + h) & 0xffffffff, seed, seed]
    for i, shift in enumerate((14, 11, 25, 16, 4, 14, 24)):
        j = (i + 2) % 3
        y = words[j - 1]
        rot = (y << shift) | (y >> (32 - shift))
        words[j] = ((words[j] ^ y) - rot) & 0xffffffff
    return words[2] / 0xffffffff


def _proxy(objects, margin):
    """Join disposable copies for one Cycles dispatch per pass, retaining local
    coordinates and batch IDs as attributes. Copy UVs back by source corner.
    """
    copies = []
    count = 0
    for obj in objects:
        dup = obj.copy()
        mesh = dup.data = obj.data.copy()
        bpy.context.scene.collection.objects.link(dup)
        copies.append(dup)
        if UV in mesh.uv_layers:
            mesh.uv_layers[UV].name = "_previous_uv"
        mesh.attributes.new("_batch", "FLOAT", "POINT").data.foreach_set(
            "value", np.full(len(mesh.vertices), _batch(obj.name), np.float32))
        xyz = np.empty(3 * len(mesh.vertices), np.float32)
        mesh.vertices.foreach_get("co", xyz)
        mesh.attributes.new("_local", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", xyz)
        points = xyz.reshape(-1, 3)
        extent = np.ptp(points, axis=0)
        generated = (points - points.min(axis=0)) / np.where(extent > 0, extent, 1)
        mesh.attributes.new("_generated", "FLOAT_VECTOR", "POINT").data.foreach_set(
            "vector", generated.ravel())
        end = count + len(mesh.loops)
        mesh.attributes.new("_corner", "INT", "CORNER").data.foreach_set(
            "value", np.arange(count, end, dtype=np.int32))
        count = end
        obj.hide_render = True
    _select(copies)
    proxy = copies[0]
    if len(copies) > 1:
        bpy.ops.object.join()
    mesh = proxy.data
    layer = mesh.uv_layers.new(name=UV, do_init=False)
    mesh.uv_layers.active = layer
    layer.active_render = True
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.reveal()
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=margin,
                             correct_aspect=False, scale_to_bounds=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    order = np.empty(count, np.int32)
    mesh.attributes["_corner"].data.foreach_get("value", order)
    values = np.empty(2 * count, np.float32)
    mesh.uv_layers[UV].data.foreach_get("uv", values)
    coords = np.empty((count, 2), np.float32)
    coords[order] = values.reshape(-1, 2)
    start = 0
    for obj in objects:
        dest = obj.data
        while dest.uv_layers:
            dest.uv_layers.remove(dest.uv_layers[0])
        end = start + len(dest.loops)
        dest.uv_layers.new(name=UV).data.foreach_set("uv", coords[start:end].ravel())
        start = end
    print("Packed", count, "corners", flush=True)
    return proxy


def _source(mat, image, distance):
    tree = mat.node_tree
    nodes = tree.nodes
    output = next(n for n in nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output)
    surface = output.inputs["Surface"]
    shader = surface.links[0].from_node
    if shader.type != "BSDF_PRINCIPLED":
        raise ValueError(f"{mat.name} requires a Principled BSDF surface")
    for node in list(nodes):
        for kind, key, attr, socket in (("TEX_COORD", "Object", "_local", "Vector"),
                                         ("TEX_COORD", "Generated", "_generated", "Vector"),
                                         ("OBJECT_INFO", "Random", "_batch", "Fac")):
            if node.type == kind and node.outputs[key].is_linked:
                replacement = nodes.new("ShaderNodeAttribute")
                replacement.attribute_name = attr
                for link in list(node.outputs[key].links):
                    tree.links.new(replacement.outputs[socket], link.to_socket)
    ao = nodes.new("ShaderNodeAmbientOcclusion")
    ao.inputs["Distance"].default_value = distance
    emit = nodes.new("ShaderNodeEmission")
    target = nodes.new("ShaderNodeTexImage")
    target.image = image
    nodes.active = target

    def wire(channel):
        if channel in ("Normal", "Emissive"):
            tree.links.new(shader.outputs[0], surface)
            return
        tree.links.new(emit.outputs[0], surface)
        color = emit.inputs["Color"]
        for link in list(color.links):
            tree.links.remove(link)
        if channel == "AO":
            tree.links.new(ao.outputs["AO"], color)
        else:
            source = shader.inputs[channel]
            if source.is_linked:
                tree.links.new(source.links[0].from_socket, color)
            else:
                value = source.default_value
                color.default_value = (value, value, value, 1) if isinstance(value, float) else value
    return wire


def _save(name, pixels, linear, directory):
    """Encode scene-linear RGB once, bypassing Filmic and render exposure."""
    path = directory / (name + ".png")
    rgb = np.clip(pixels, 0, 1)
    if not linear:
        rgb = np.where(rgb <= .0031308, rgb * 12.92, 1.055 * rgb ** (1 / 2.4) - .055)
    rgba = np.ones((*rgb.shape[:2], 4), np.float32)
    rgba[:, :, :3] = rgb
    image = bpy.data.images.new(name, rgb.shape[1], rgb.shape[0], alpha=False)
    image.colorspace_settings.name = "Non-Color"
    image.pixels.foreach_set(rgba.ravel())
    image.filepath_raw = str(path)
    image.file_format = "PNG"
    image.save()
    bpy.data.images.remove(image)
    image = bpy.data.images.load(str(path), check_existing=False)
    image.colorspace_settings.name = "Non-Color" if linear else "sRGB"
    image.pack()
    return image


def _material(name, images):
    mat = bpy.data.materials.new(name + "_Baked")
    mat.use_nodes = True
    tree = mat.node_tree
    nodes, link = tree.nodes, tree.links.new
    shader = nodes.get("Principled BSDF")
    shader.inputs["Emission Strength"].default_value = 1
    def texture(key, y):
        node = nodes.new("ShaderNodeTexImage")
        node.image = images[key]
        node.location = (-900, y)
        return node.outputs["Color"]
    link(texture("BaseColor", 500), shader.inputs["Base Color"])
    link(texture("Emissive", -500), shader.inputs["Emission"])
    # Blender 3.3 glTF recognizes Separate Color in RGB mode only.
    # The legacy SeparateRGB node silently exports R into all three channels.
    split = nodes.new("ShaderNodeSeparateColor")
    split.mode = "RGB"
    split.location = (-510, 150)
    link(texture("ORM", 160), split.inputs[0])
    link(split.outputs["Green"], shader.inputs["Roughness"])
    link(split.outputs["Blue"], shader.inputs["Metallic"])
    group = bpy.data.node_groups.get("glTF Material Output")
    if group is None:
        group = bpy.data.node_groups.new("glTF Material Output", "ShaderNodeTree")
        group.inputs.new("NodeSocketFloat", "Occlusion")
    settings = nodes.new("ShaderNodeGroup")
    settings.node_tree = group
    settings.location = (-300, 350)
    link(split.outputs["Red"], settings.inputs["Occlusion"])
    normal = nodes.new("ShaderNodeNormalMap")
    normal.location = (-480, -200)
    link(texture("Normal", -170), normal.inputs["Color"])
    link(normal.outputs[0], shader.inputs["Normal"])
    return mat


def bake_atlas_group(objects, atlas_name, resolution=2048, samples=32, ao_distance=0.15,
                     margin_px=6, smart_uv_margin=0.004, *, output_dir=None):
    """Bake separate meshes or one static mesh. Return four packed Blender images."""
    objects = list(dict.fromkeys(objects))
    if not objects or any(o.type != "MESH" or not o.data.polygons for o in objects):
        raise ValueError("Select one or more nonempty meshes for the atlas")
    for obj in objects:
        if not obj.material_slots or any(not slot.material or not slot.material.use_nodes
                                         for slot in obj.material_slots):
            raise ValueError(f"{obj.name} needs node materials in every slot")
        if obj.data.users > 1:
            obj.data = obj.data.copy()
    scene = bpy.context.scene
    directory = Path(output_dir or bpy.path.abspath(scene.render.filepath)).resolve()
    directory.mkdir(exist_ok=True, parents=True)
    configure_cycles_gpu(samples, prefer_optix=False)
    _select(objects)
    # Blender 3.3's tangent exporter rejects n-gons. Triangulate only
    # those faces, after weighted normals and before UV projection.
    for obj in objects:
        tri = obj.modifiers.new("glTF tangent faces", "TRIANGULATE")
        tri.min_vertices = 5
        tri.keep_custom_normals = True
    bpy.ops.object.convert(target="MESH")
    visibility = [obj.hide_render for obj in objects]
    proxy = scratch = None
    materials = []
    images = {}
    try:
        proxy = _proxy(objects, smart_uv_margin)
        scratch = bpy.data.images.new("Bake float", resolution, resolution, float_buffer=True)
        scratch.colorspace_settings.name = "Non-Color"
        wires = []
        for slot in proxy.material_slots:
            mat = slot.material.copy()
            materials.append(mat)
            slot.material = mat
            wires.append(_source(mat, scratch, ao_distance))
        pixels = np.empty((resolution, resolution, 4), dtype=np.float32)
        orm = np.empty_like(pixels[:, :, :3])
        channels = ("AO", "Roughness", "Metallic")
        for key in ("Base Color", *channels, "Normal", "Emissive"):
            start = time.perf_counter()
            for wire in wires:
                wire(key)
            result = bpy.ops.object.bake(type="NORMAL" if key == "Normal" else "EMIT",
                use_clear=True, use_selected_to_active=False, margin=margin_px, margin_type="EXTEND",
                normal_space="TANGENT", normal_r="POS_X", normal_g="POS_Y", normal_b="POS_Z", uv_layer=UV)
            if "FINISHED" not in result:
                raise RuntimeError(f"Bake failed for {key}")
            scratch.pixels.foreach_get(pixels.ravel())
            if key in channels:
                orm[:, :, channels.index(key)] = pixels[:, :, 0]
            else:
                label = key.replace(" ", "")
                images[label] = _save(atlas_name + "_" + label, pixels[:, :, :3], key == "Normal", directory)
            print(key, "seconds", time.perf_counter() - start, flush=True)
        images["ORM"] = _save(atlas_name + "_ORM", orm, True, directory)
    finally:
        for obj, hidden in zip(objects, visibility):
            obj.hide_render = hidden
        if proxy:
            data = proxy.data
            bpy.data.objects.remove(proxy, do_unlink=True)
            bpy.data.meshes.remove(data)
        for mat in materials:
            bpy.data.materials.remove(mat)
        if scratch:
            bpy.data.images.remove(scratch)
    mat = _material(atlas_name, images)
    for obj in objects:
        obj.data.materials.clear()
        obj.data.materials.append(mat)
    _select(objects)
    return images


def export_baked_glb(filepath):
    """Export the scene including named interactive nodes and tangent frames."""
    result = bpy.ops.export_scene.gltf(filepath=str(Path(filepath).resolve()), export_format="GLB",
        export_yup=True, export_texcoords=True, export_normals=True, export_tangents=True,
        export_materials="EXPORT", export_image_format="AUTO", export_cameras=False, export_lights=False)
    if "FINISHED" not in result:
        raise RuntimeError("GLB export failed")


def verify_baked_textures(baked_images_dict):
    """Measure encoded PNG samples. Require spatial variation except for unlit emission."""
    stats = {}
    # Exclude unpainted texels. Otherwise a constant panel against the
    # black gutters would still appear to have spatial variation.
    orm = baked_images_dict["ORM"]
    samples = np.empty((orm.size[0] * orm.size[1], 4), np.float32)
    orm.pixels.foreach_get(samples.ravel())
    occupied = np.any(samples[:, :3] > 0, axis=1)
    if not np.any(occupied):
        raise AssertionError("Empty ORM bake")
    del samples
    for name, image in baked_images_dict.items():
        pixels = np.empty((image.size[0] * image.size[1], 4), np.float32)
        image.pixels.foreach_get(pixels.ravel())
        pixels = pixels[occupied]
        planes = zip(("AO", "Roughness", "Metallic"), pixels.T[:3]) if name == "ORM" else [(name, pixels[:, :3])]
        for key, values in planes:
            stats[key] = dict(mean=float(values.mean(dtype=np.float64)),
                              std=float(values.std(axis=0, dtype=np.float64).mean()),
                              min=float(values.min()), max=float(values.max()))
    print("Texture stats", json.dumps(stats), flush=True)
    for key in ("BaseColor", "AO", "Roughness", "Metallic", "Normal"):
        if not stats[key]["std"] > 1e-6:
            raise AssertionError(f"Flat {key} bake")
    return stats


def _check_glb(path, objects):
    from mathutils import Quaternion
    from mathutils.kdtree import KDTree
    data = path.read_bytes()
    size = struct.unpack_from("<I", data, 12)[0]
    doc = json.loads(data[20:20 + size])
    binary = memoryview(data)[28 + size:]
    mat = doc["materials"][0]
    pbr = mat["pbrMetallicRoughness"]
    assert "baseColorTexture" in pbr and "normalTexture" in mat and "emissiveTexture" in mat
    orm = [doc["textures"][t["index"]]["source"] for t in
           (pbr["metallicRoughnessTexture"], mat["occlusionTexture"])]
    assert orm[0] == orm[1] and len(doc["images"]) == 4
    for image in doc["images"]:
        view = doc["bufferViews"][image["bufferView"]]
        offset = view.get("byteOffset", 0)
        png = path.with_name(image["name"] + ".png")
        assert binary[offset:offset + view["byteLength"]] == png.read_bytes(), image["name"]
    nodes = {n["name"]: n for n in doc["nodes"]}
    root = nodes["REMASTER_IMPORT_ROOT"]
    def matrix(node):
        x, y, z, w = node.get("rotation", [0, 0, 0, 1])
        return Matrix.LocRotScale(Vector(node.get("translation", [0]*3)),
                                  Quaternion((w, x, y, z)), Vector(node.get("scale", [1]*3)))
    error = 0
    triangles = 0
    for obj in objects:
        node = nodes[obj.name]
        transform = matrix(root) @ matrix(node)
        tree = KDTree(len(obj.data.vertices))
        for v in obj.data.vertices:
            tree.insert(v.co, v.index)  # Orion stores original Y-up coordinates directly.
        tree.balance()
        for primitive in doc["meshes"][node["mesh"]]["primitives"]:
            assert "TANGENT" in primitive["attributes"]
            triangles += doc["accessors"][primitive["indices"]]["count"] // 3
            accessor = doc["accessors"][primitive["attributes"]["POSITION"]]
            view = doc["bufferViews"][accessor["bufferView"]]
            offset = view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
            for i in range(accessor["count"]):
                point = Vector(struct.unpack_from("<3f", binary, offset + i * view.get("byteStride", 12)))
                error = max(error, tree.find(transform @ point)[2])
    print("GLB", triangles, "triangles, roundtrip metres", error, flush=True)
    assert error < 1e-5 and 25000 <= triangles <= 75000


def _smoke(directory):
    start = time.perf_counter()
    directory = directory.resolve()
    repo = Path(os.environ.get("TACHYON_REMASTERED_ROOT", Path(__file__).resolve().parents[3] / "tachyon-remastered"))
    source = repo / "assets/studies/cabin/r01/wide/source.blend"
    bpy.ops.wm.read_factory_settings(use_empty=True)
    root, objects, stats = import_remaster_cabin(source)
    assert stats["roundtrip_error_m"] < 1e-5 and stats["triangles"] < stats["original_triangles"]
    images = bake_atlas_group(objects, "orion_forward", smart_uv_margin=0.001, output_dir=directory)
    verify_baked_textures(images)
    path = directory / "orion_forward_baked.glb"
    export_baked_glb(path)
    _check_glb(path, objects)
    print("Through GLB seconds", time.perf_counter() - start, flush=True)
    scene = bpy.context.scene
    for obj in list(bpy.data.objects):
        if obj.type in {"LIGHT", "CAMERA"}:
            scene.collection.objects.link(obj)
            obj.parent = root
            if obj.type == "CAMERA":
                scene.camera = obj
                obj.data.lens = 28.95
    scene.world = bpy.data.worlds["Night flight"]
    scene.view_settings.view_transform = "Filmic"
    scene.view_settings.look = "Medium High Contrast"
    scene.view_settings.exposure = -0.2
    scene.cycles.seed = 27
    scene.cycles.max_bounces = 5
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 3840, 2160
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(directory / "baked_forward_preview.png")
    bpy.ops.render.render(write_still=True)
    print("Total seconds", time.perf_counter() - start, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-orion", type=Path, required=True)
    _smoke(parser.parse_args(sys.argv[sys.argv.index("--") + 1:]).smoke_orion)

