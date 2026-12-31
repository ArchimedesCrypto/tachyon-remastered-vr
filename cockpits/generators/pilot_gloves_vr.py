"""Blender 3.3 -b -P pilot_gloves_vr.py. Profiles below are in millimetres."""
import sys
from pathlib import Path
from math import pi, cos, sin
import bpy
from mathutils import Vector, Matrix

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from starbase_hangar_vr import (Parts, setup, bake, export, preview, area, SLATE,
                                SEAL, STEEL, GUN, AMBER, DARK)

NOMEX = ((.043,.042,.04),.84,.01)
HIDE = ((.025,.024,.023),.68,.01)
PAD = ((.014,.015,.017),.61,.01)
PIPING = ((.098,.087,.068),.76,.02)


def glove():
    parts = Parts()

    def block(x,y,z,w,d,h,material,b=0,angle=0):
        parts.box((x*.001,y*.001,z*.001),(w*.001,d*.001,h*.001),material,b*.001,angle,'X')

    def loft(profile, mat, count=12, exponent=.81):
        # Parallel cross sections through palm or along each flexing digit.
        verts, faces = [], []
        centers = [Vector(p[:3]) for p in profile]
        def rounded(v):
            return abs(v)**exponent * (-1 if v<0 else 1)
        for i, (x,y,z,w,h) in enumerate(profile):
            tangent = (centers[min(i+1,len(profile)-1)] - centers[max(i-1,0)]).normalized()
            up = Vector((1,0,0)).cross(tangent).normalized()
            right = tangent.cross(up)
            for j in range(count):
                a = 2*pi*j/count
                verts.append(.001*(centers[i]+right*w*rounded(cos(a))+up*h*rounded(sin(a))))
                if i:
                    k = i*count+j
                    l = i*count+(j+1)%count
                    faces.append((k-count,l-count,l,k))
        faces.extend([tuple(range(count)), tuple(range(len(verts)-count,len(verts)))])
        parts.surface(verts,faces,mat,smooth=True)

    loft([(25,-99,-7,30,19),(25,-77,-6,32,18),(25,-62,-5,35,19),
          (24,-40,-4,40,20),(26,-18,-3,40,17),(26,-7,-3,39,15),
          (24,2,-4,35,11),(19,6,-6,27,8)],NOMEX,16)
    # Tip is centered on the controller ray. Last section is square to +Y.
    loft([(0,-10,0,11,12),(0,4,1,11,11),(0,20,1,10,10),
          (0,26,1,9,9),(0,30,1,10,10),(0,43,0,9,9),(0,48,0,8,8),
          (0,52,0,9,9),(0,66,0,8,8),(0,72,0,6,6),(0,75,0,3,3)],HIDE)
    for y,z,w,d in [(11,11,16,19),(37,9,14,14),(59,8,13,13)]:
        block(0,y,z,w,d,4,PAD,1.8)
    for y in (24,28,47,50):
        block(0,y,10 if y<40 else 9,12,2,2,NOMEX,.7)
    block(0,62,-7,12,19,4,PAD,1.9)
    for i in range(3):
        x = 21+i*18
        y = -i*4
        r = 10-i*.76
        k = 1-i*.129
        loft([(x,-12+y,-3,r+1,r+2),(x,4+y,-6,r,r+1),
              (x,y+18*k,-14,r,r),(x,y+24*k,-25*k,r-.7,r),
              (x,y+25*k,-36*k,r+.1,r+.3),(x,y+19*k,-49*k,r-.6,r),
              (x,y+10*k,-54*k,r-1,r-1),(x,y-2*k,-54*k,r-1,r),
              (x,y-12*k,-49*k,r-2,r-2),(x,y-16*k,-45*k,r-5,r-5)],HIDE)
        block(x,y+15*k,-6,15-i,21*k,6,PAD,2.6,-.73)
        block(x,y+33*k,-34*k,14-i,16*k,5,PAD,2,-1.63)
        for j in range(3):
            block(x,y+26*k+j*2,-17*k-j*3,13-i,2.4,3,NOMEX,.9,-1.01)
        block(x,y+6*k,-61*k,13-i,15*k,4,PAD,1.8,.14)
    loft([(0,-66,-11,13,13),(-8,-52,-14,17,16),(-17,-38,-18,15,14),
          (-22,-22,-21,13,12),(-22,-10,-23,11,11),(-19,1,-26,11,11),
          (-14,10,-30,10,10),(-9,15,-33,7,7),(-7,17,-34,4,4)],HIDE)
    block(-22,-21,-11,17,22,6,PAD,2.7,-.22)
    block(-18,0,-17,14,16,5,PAD,2,-.4)
    # Hidden palm heel and metacarpal pads, raised dorsal impact guards.
    for x,y,z,w,d in [(6,-46,-22,26,37),(41,-43,-22,30,41),(32,-14,-18,49,14)]:
        block(x,y,z,w,d,7,PAD,3.4)
    loft([(24,-66,9,19,4),(24,-57,11,27,5),(24,-29,12,34,6),
          (24,-19,12,34,5),(24,-13,11,26,3)],HIDE)
    for i in range(4):
        x,y,z = (0,20,39,56)[i], -7-i*2, (12,13,12,9)[i]
        block(x,y,z,18-i,23,11,PAD,4.9,-.18)
        block(x,y,z+5,13-i,15,4,DARK,1.8,-.18)
    for j in range(3):
        block(24,-31-j*6,17.7,31-j*4,3,3,PAD,1.1)
    # Index emitter with a recessed aperture and a status telltale.
    block(0,6,15,11,16,7,GUN,2)
    for y,r,m in [(14,3.8,STEEL),(15.4,2.9,SEAL),(16.5,1.5,AMBER)]:
        parts.bolt((0,y*.001,.015),r*.001,(0,1,0),m,10)
    for y,dy,w,h,m in [(-104,22,37,24,SEAL),(-106,13,39,25,GUN),(-91,6,38,24,DARK),
                       (-80,14,37,23,SLATE),(-71,4,35,21,PAD)]:
        loft([(25,y-dy/2,-6,w-2,h-2),(25,y-dy*.3,-6,w,h),
              (25,y+dy*.3,-6,w,h),(25,y+dy/2,-6,w-2,h-2)],m,16,.72)
    block(25,-89,18,47,29,9,GUN,3.8)
    block(25,-89,22,35,18,4,SEAL,1.9)
    block(21,-89,24,17,4,1,AMBER)
    for x in (34,38):
        block(x,-89,24,2,5,1,SLATE)
    for x in (5,45):
        parts.bolt((x*.001,-.089,.022),.002,(0,0,1))
    for y in (-64,-60):
        block(25,y,16,38,1.5,1.5,PIPING)
    return parts.object('pilot_glove_right_vr')


if __name__ == '__main__':
    setup()
    right = glove()
    bake(right,1024)
    export(right,'pilot_glove_right_vr')
    right.select_set(False)
    left = right.copy()
    left.data = right.data.copy()
    bpy.context.collection.objects.link(left)
    left.data.transform(Matrix.Diagonal((-1,1,1,1)))
    left.data.flip_normals()
    left.select_set(True)
    bpy.context.view_layer.objects.active = left
    export(left,'pilot_glove_left_vr')
    for obj, side in [(left,-1),(right,1)]:
        obj.location.x = side*.057
        obj.rotation_euler.z = -side*.16
    area((-.14,.06,.26),(0,0,0),2,.21,(.74,.84,1))
    area((.17,.21,.09),(0,0,0),3,.15)
    area((.07,-.24,.18),(0,0,0),1,.23,(1,.92,.83))
    preview('gloves',(.09,-.34,.49),(0,-.027,0),53)
