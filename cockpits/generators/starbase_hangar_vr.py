"""Run with Blender 3.3 -b -t 8 -P starbase_hangar_vr.py. Units are metres,
Blender +Y is forward. The glove generator reuses the mesh and bake helpers.
"""
from pathlib import Path
from math import cos, sin, pi
import bpy
import bmesh
from mathutils import Vector, Matrix

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'cockpits/dist'
TMP = ROOT / '.local/art4_starbase'
# Linear reflectance, roughness, metal fraction, emitted radiance
SLATE = ((.066, .066, .073), .42, .55)
GUN = ((.105, .104, .108), .40, .68)
DARK = ((.027, .027, .031), .48, .35)
STEEL = ((.29, .285, .275), .34, .82)
SEAL = ((.008, .008, .010), .62, .02)
PAINT = ((.42, .244, .037), .57, .27)
AMBER = ((.024, .011, .002), .45, 0, (.84, .42, .095))
GREEN = ((.006, .015, .01), .45, 0, (.078, .36, .18))
RED = ((.017, .003, .002), .45, 0, (.23, .019, .006))


def setup():
    OUT.mkdir(exist_ok=True)
    TMP.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    prefs = bpy.context.preferences.addons['cycles'].preferences
    try:
        prefs.compute_device_type = 'CUDA'
        prefs.get_devices()
        for dev in prefs.devices:
            dev.use = dev.type == 'CUDA'
            if dev.use:
                print('Cycles CUDA:', dev.name, flush=True)
                scene.cycles.device = 'GPU'
    except TypeError:
        scene.cycles.device = 'CPU'
    scene.cycles.samples = 4
    scene.render.bake.margin = 3
    scene.render.bake.margin_type = 'EXTEND'
    return scene


class Parts:
    def __init__(self):
        self.bm = bmesh.new()
        self.finishes = []

    def surface(self, verts, faces, finish, bevel=0, smooth=False):
        bm = self.bm
        if finish not in self.finishes:
            self.finishes.append(finish)
        points = [bm.verts.new(v) for v in verts]
        group = [bm.faces.new([points[i] for i in face]) for face in faces]
        bmesh.ops.recalc_face_normals(bm, faces=group)
        for f in group:
            f.material_index = self.finishes.index(finish)
            f.smooth = smooth
        if bevel:
            edges = list({e for f in group for e in f.edges})
            bmesh.ops.bevel(bm, geom=edges, offset=bevel, segments=1, affect='EDGES')

    def box(self, center, size, finish, bevel=0, angle=0, axis='Y'):
        rot = Matrix.Rotation(angle, 3, axis)
        x, y, z = (a / 2 for a in size)
        verts = [Vector(center) + rot @ Vector((u, v, w))
                 for w in (-z, z) for u, v in ((-x,-y),(x,-y),(x,y),(-x,y))]
        self.surface(verts, [(0,1,2,3),(4,5,6,7)] +
                     [(i,(i+1)%4,4+(i+1)%4,4+i) for i in range(4)], finish, bevel)

    def bolt(self, center, radius, axis, finish=STEEL, n=6):
        rot = Vector((0,0,1)).rotation_difference(Vector(axis))
        verts = [Vector(center) + rot @ Vector((r*cos(i*2*pi/n), r*sin(i*2*pi/n), h))
                 for r,h in [(radius,0),(.76*radius,.4*radius)] for i in range(n)]
        self.surface(verts, [tuple(range(n)), tuple(range(n,2*n))] +
                     [(i,(i+1)%n,n+(i+1)%n,n+i) for i in range(n)], finish)

    def object(self, name):
        mesh = bpy.data.meshes.new(name)
        bmesh.ops.triangulate(self.bm, faces=list(self.bm.faces))
        self.bm.to_mesh(mesh)
        self.bm.free()
        print(name, len(mesh.polygons), 'tris', flush=True)
        # Use float corner attributes to maintain sharp material boundaries.
        for label, idx in [('albedo',0), ('surface',1), ('light',3)]:
            layer = mesh.color_attributes.new(name=label, type='FLOAT_COLOR', domain='CORNER')
            data = []
            for f in mesh.polygons:
                m = self.finishes[f.material_index]
                rgb = (1,m[1],m[2]) if idx == 1 else m[idx] if idx < len(m) else (0,0,0)
                data.extend((*rgb,1)*3)
            layer.data.foreach_set('color',data)
        mesh.polygons.foreach_set('material_index', [0]*len(mesh.polygons))
        obj = bpy.data.objects.new(name, mesh)
        bpy.context.collection.objects.link(obj)
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(angle_limit=1.17, island_margin=.002 if 'glove' in name else .0009, scale_to_bounds=True)
        bpy.ops.object.mode_set(mode='OBJECT')
        print('UV ready', flush=True)
        return obj


def bake(obj, size):
    fabric = size == 1024
    mat = bpy.data.materials.new(obj.name)
    obj.data.materials.append(mat)
    mat.use_nodes = True
    tree = mat.node_tree
    nodes, link = tree.nodes, tree.links.new
    nodes.clear()

    def node(kind, *inputs):
        n = nodes.new('ShaderNode' + kind)
        for slot, value in inputs:
            if isinstance(value, bpy.types.NodeSocket):
                link(value,n.inputs[slot])
            else:
                n.inputs[slot].default_value = value
        return n

    def attr(name):
        a = node('VertexColor')
        a.layer_name = name
        return a.outputs[0]

    def mix(a, b, fac, op='MULTIPLY'):
        n = node('MixRGB',(0,fac),(1,a),(2,b))
        n.blend_type = op
        return n.outputs[0]

    coords = node('TexCoord').outputs['Object']
    def noise(scale, stretch):
        vector = mix(coords, (*stretch,1), 1)
        return node('TexNoise', ('Vector',vector), ('Scale',scale), ('Detail',5),
                    ('Roughness',.73)).outputs[0]

    grime = noise(185 if fabric else 3.5, (1,1,.23))
    grain = noise(1100 if fabric else 46, (1,1,1))
    ao = node('AmbientOcclusion', ('Distance', .011 if fabric else .31))
    ao.samples = 5
    occlusion = ao.outputs['AO']
    stains = node('MapRange',(0,grime),(1,.32),(2,.68),(3,.17),(4,1)).outputs[0]
    tone = mix(attr('albedo'), stains, .76)
    tone = mix(tone, occlusion, .35)
    # Brighten rubbed edges, leaving woven surfaces matte.
    if not fabric:
        soft = node('Bevel', ('Radius',.019))
        soft.samples = 4
        dot = node('VectorMath',(0,soft.outputs[0]),(1,node('NewGeometry').outputs['Normal']))
        dot.operation = 'DOT_PRODUCT'
        wear = node('MapRange',(0,dot.outputs['Value']),(1,.83),(2,.995),(3,.55),(4,0))
        tone = mix(tone, (.17,.155,.133,1), mix(wear.outputs[0],grain,1), 'MIX')
    values = node('SeparateRGB',(0,attr('surface')))
    rough = mix(values.outputs[1], grain, .33, 'MIX')
    orm = node('CombineRGB',(0,occlusion),(1,rough),(2,values.outputs[2])).outputs[0]
    bump = node('Bump',('Strength',.55),('Distance',.00041 if fabric else .04),('Height',grain))
    normal = node('BsdfPrincipled', ('Normal',bump.outputs[0]))
    output = node('OutputMaterial')
    textures = {}
    for name, src in [('BaseColor',tone),('ORM',orm),('Normal',None),('Emissive',attr('light'))]:
        im = bpy.data.images.new(name,size,size,alpha=False)
        if name in ('ORM','Normal'):
            im.colorspace_settings.name = 'Non-Color'
        target = node('TexImage')
        target.image = im
        shader = normal if src is None else node('Emission',(0,src))
        link(shader.outputs[0],output.inputs[0])
        nodes.active = target
        print('Bake',name, flush=True)
        bpy.ops.object.bake(type='NORMAL' if src is None else 'EMIT', normal_space='TANGENT')
        im.filepath_raw = str(TMP / (obj.name + '_' + name + '.png'))
        im.file_format = 'PNG'
        im.save()
        textures[name] = im

    nodes.clear()
    def texture(name):
        n = node('TexImage')
        n.image = textures[name]
        return n.outputs[0]

    channels = node('SeparateColor',(0,texture('ORM')))
    group = bpy.data.node_groups.new('glTF Settings','ShaderNodeTree')
    group.inputs.new('NodeSocketFloat','Occlusion')
    settings = node('Group')
    settings.node_tree = group
    link(channels.outputs[0],settings.inputs[0])
    nmap = node('NormalMap',('Color',texture('Normal')))
    pbr = node('BsdfPrincipled',('Base Color',texture('BaseColor')),
               ('Emission',texture('Emissive')),('Normal',nmap.outputs[0]),
               ('Roughness',channels.outputs[1]),('Metallic',channels.outputs[2]))
    node('OutputMaterial',(0,pbr.outputs[0]))
    for a in list(obj.data.color_attributes):
        obj.data.color_attributes.remove(a)


def export(obj, name):
    obj.name = name
    bpy.ops.export_scene.gltf(filepath=str(OUT / (name+'.glb')), export_format='GLB',
                              use_selection=True, export_yup=True, export_tangents=True,
                              export_colors=False, export_image_format='AUTO')


def area(pos, target, power, width, color=(1,.72,.46)):
    bpy.ops.object.light_add(type='AREA',location=pos)
    lamp = bpy.context.object
    lamp.rotation_euler = (Vector(target)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
    lamp.data.energy = power
    lamp.data.size = width
    lamp.data.color = color


def preview(name, pos, target, lens):
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new('Studio')
    scene.world.color = (.033,.04,.054)
    bpy.ops.object.camera_add(location=pos)
    cam = bpy.context.object
    cam.rotation_euler = (Vector(target)-Vector(pos)).to_track_quat('-Z','Y').to_euler()
    cam.data.lens = lens
    cam.data.clip_start = .001
    scene.camera = cam
    scene.cycles.samples = 24
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 1280, 800
    scene.render.filepath = str(TMP / (name+'_preview.png'))
    bpy.ops.render.render(write_still=True)


def hangar():
    parts = Parts()
    box, bolt = parts.box, parts.bolt
    box((0,0,-1.59),(9.6,11,.24),SEAL)
    box((0,0,3.97),(9.6,11,.2),DARK)
    box((0,-5.43,1),(9.6,.2,6),SLATE)
    box((0,5.42,1),(9.6,.22,6),SEAL)
    for s in (-1,1):
        box((s*4.76,0,1),(.2,11,6),DARK)
        for i in range(10):
            y = i-4.5
            box((s*.93,y,-1.485),(1.845,.982,.07), SLATE if i%3 else GUN,.009)
            box((s*3.73,y,-1.485),(1.83,.982,.07),SLATE)
            box((s*2.01,y,-1.455),(.27,.98,.046),DARK)
            box((s*2.01,y,-1.43),(.12,.8,.014),SEAL)
            box((s*2.01,y,-1.421),(.058,.64,.012),GREEN if i in (3,6,9) else AMBER)
            for x in (2.18,2.79):
                box((s*x,y,-1.453),(.056,.99,.058),GUN)
            # Open crossbars over a second, recessed longitudinal grate.
            for k in range(10):
                box((s*2.485,y-.45+k*.1,-1.46),(.57,.052,.058),GUN)
            for x in (.14,1.69):
                bolt((s*x,y-.38,-1.451),.026,(0,0,1),GUN)
        for k in range(6):
            box((s*(2.235+k*.1),0,-1.49),(.027,10,.034),SLATE)
        for y in (-4,-2,0,2,4):
            for z in (-.58,1.05,2.68):
                box((s*4.56,y,z),(.22,1.96,1.58),SLATE,.052)
            for z in (-.99,1.68,1.82):
                box((s*4.39,y,z),(.14,2,.09),GUN)
            for k in range(6):
                box((s*4.425,y,.67+k*.123),(.08,1.27,.077),DARK)
            box((s*4.34,y,2.06),(.24,1.59,.25),DARK,.055)
            box((s*4.21,y,2.04),(.05,1.34,.089),AMBER)
            box((s*2.35,y,3.79),(3.95,1.94,.23),SLATE,.05)
        # Five portal frames with layered gussets and exposed fasteners.
        for y in (-4.84,-2.45,0,2.45,4.84):
            for offset, depth, finish in [(0,.51,DARK),(.09,.31,GUN),(.18,.13,SLATE)]:
                box((s*(4.13-offset),y,.31),(.4,depth,3.54),finish,.032)
                box((s*(3.44-offset),y,2.57-offset),(.41,depth,2.21),finish,.026,-s*pi/4)
                box((s*1.39,y,3.33-offset),(2.84,depth,.4),finish,.035)
            box((s*4.02,y,-.98),(.91,.83,.94),GUN,.1)
            box((s*3.91,y,1.63),(.55,.65,.58),SLATE,.06)
            for z in (-1.21,-.83,1.5,1.76):
                for dy in (-.19,.19):
                    bolt((s*(3.56 if z<0 else 3.625),y+dy,z),.049,(-s,0,0))
            for z in (-.23,.06,.35):
                box((s*3.745,y,z),(.04,.155,.105),PAINT,0,.36,'X')
            box((s*1.52,y,2.94),(1.72,.43,.16),SEAL,.04)
            box((s*1.52,y,2.854),(1.48,.19,.028),AMBER)
        # Split pressure door, inner armor leaves and outer locking dogs.
        for end in (-1,1):
            box((s*1.82,end*5.24,.83),(3.59,.16,4.61),DARK,.04)
            for k in range(4):
                z = -.91+k*1.07
                box((s*1.6,end*5.127,z),(2.98,.13,1.035),SLATE,.055)
                box((s*1.59,end*5.05,z),(2.64,.066,.74),DARK,.03)
                box((s*1.59,end*5.009,z),(2.46,.04,.58),SLATE)
                box((s*3.22,end*4.96,z),(.51,.49,.71),GUN,.064)
                for dz in (-.19,.19):
                    bolt((s*3.22,end*4.711,z+dz),.055,(0,-end,0))
                if k in (1,2):
                    box((s*3.22,end*4.706,z),(.25,.022,.081),RED)
            box((s*.09, end*4.955,.64),(.141,.15,4.12),GUN,.024)
            box((s*1.54,end*4.83,2.54),(3.08,.53,.46),GUN,.06)
            box((s*1.54,end*4.55,2.5),(2.57,.087,.24),SEAL,.032)
            for x in (.94,2.14):
                box((s*x,end*4.49,2.49),(1.1,.045,.111),AMBER)
            box((s*1.53,end*4.33,-1.395),(3.06,.39,.04),SEAL)
            for i in range(7):
                box((s*(.23+.43*i),end*4.33,-1.372),(.195,.332,.012),PAINT,0,s*.54,'Z')
    # Armored projector plinth with cooling vanes and inset emitter rail.
    for z,w,d,h,m in [(-1.34,1.88,.87,.22,GUN),(-1.191,1.67,.71,.12,SEAL),
                      (-1.04,1.42,.57,.27,SLATE),(-.89,1.71,.72,.122,GUN),
                      (-.812,1.54,.57,.05,SEAL),(-.78,1.37,.27,.045,STEEL)]:
        box((0,2.2,z),(w,d,h),m,h*.31)
    for i in range(17):
        box((.06*(i-8),1.91,-1.036),(.029,.054,.156),DARK,0,.27)
    for s in (-1,1):
        box((s*.62,1.905,-1.052),(.12,.09,.34),GUN,.021)
        for y in (2.02,2.38):
            bolt((s*.69,y,-.787),.038,(0,0,1))
        box((s*.34,2.2,-.754),(.629,.066,.016),AMBER)
        box((s*.64,1.831,-.89),(.214,.019,.036),GREEN)
    return parts.object('starbase_hangar_vr')


if __name__ == '__main__':
    setup()
    bay = hangar()
    bake(bay,2048)
    export(bay,'starbase_hangar_vr')
    for s in (-1,1):
        area((s*1.53,4.21,2.35),(s*1.26,5,.38),132,1.8)
        area((s*1.52,2.4,2.68),(s*3.2,2,-1.4),240,1.8)
        area((s*3.62,3.75,.8),(s*3.85,2.3,0),86,1.4,(.64,.76,1))
    area((0,-1,1.9),(0,2,-1),380,3,(.65,.76,1))
    preview('hangar',(0,-.56,.1),(0,4,.26),15)
