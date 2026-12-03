"""Build the translucent "spirit girl" character procedurally in Blender.

Run with a Python that has the `bpy` module (or `blender -b -P build_character.py`):
    python build_character.py [--no-render]

Outputs (next to this file):
    spirit_girl.blend, spirit_girl.glb, renders/front.png, side.png, back.png

Units are metres, character is 1.6 m tall, faces -Y, Z is up.
"""
import math
import os
import random
import sys

import bpy
import bmesh
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
OUT_BLEND = os.path.join(HERE, "spirit_girl.blend")
OUT_GLB = os.path.join(HERE, "spirit_girl.glb")
RENDER_DIR = os.path.join(HERE, "renders")
DO_RENDER = "--no-render" not in sys.argv
random.seed(7)
pi = math.pi


# --------------------------------------------------------------------------
# geometry helpers
# --------------------------------------------------------------------------
class Geo:
    def __init__(self):
        self.v, self.f, self.mi = [], [], []

    def add(self, vf, mat=0):
        verts, faces = vf
        off = len(self.v)
        self.v += [tuple(p) for p in verts]
        self.f += [tuple(i + off for i in f) for f in faces]
        self.mi += [mat] * len(faces)

    def mirrored(self):
        g = Geo()
        g.v = [(-x, y, z) for x, y, z in self.v]
        g.f = [tuple(reversed(f)) for f in self.f]
        g.mi = list(self.mi)
        return g

    def merge(self, other):
        off = len(self.v)
        self.v += other.v
        self.f += [tuple(i + off for i in f) for f in other.f]
        self.mi += other.mi

    def to_obj(self, name, mats, coll, smooth=True, fix_normals=True):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        me.update()
        for m in mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", self.mi)
        if fix_normals:
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            bm.to_mesh(me)
            bm.free()
        if smooth:
            me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()
        ob = bpy.data.objects.new(name, me)
        coll.objects.link(ob)
        return ob


def loft(path, radii, seg=16, wdir=(1, 0, 0), cap=True):
    """Tube through `path`; radii = r or (r_width, r_thick) per point.
    r_width is measured along `wdir` (made perpendicular to the path)."""
    wdir = Vector(wdir)
    n = len(path)
    path = [Vector(p) for p in path]
    verts, faces, prev = [], [], None
    for i, p in enumerate(path):
        t = (path[min(i + 1, n - 1)] - path[max(i - 1, 0)]).normalized()
        w = wdir - t * wdir.dot(t)
        if w.length < 1e-4:
            w = prev.copy() if prev else t.orthogonal()
        w.normalize()
        if prev and w.dot(prev) < 0:
            w = -w
        prev = w
        u = t.cross(w)
        r = radii[i]
        rw, rt = r if isinstance(r, (tuple, list)) else (r, r)
        for k in range(seg):
            a = 2 * pi * k / seg
            verts.append(p + w * rw * math.cos(a) + u * rt * math.sin(a))
    for i in range(n - 1):
        for k in range(seg):
            k2 = (k + 1) % seg
            faces.append((i * seg + k, i * seg + k2, (i + 1) * seg + k2, (i + 1) * seg + k))
    if cap:
        faces.append(tuple(reversed(range(seg))))
        faces.append(tuple(range((n - 1) * seg, n * seg)))
    return verts, faces


def ellipsoid(c, r, seg=20, rings=10, tilt_y=0.0):
    c = Vector(c)
    cs, sn = math.cos(tilt_y), math.sin(tilt_y)
    verts, faces = [], []

    def put(x, y, z):
        x, z = x * cs + z * sn, -x * sn + z * cs
        verts.append(c + Vector((x, y, z)))

    put(0, 0, r[2])
    for i in range(1, rings):
        ph = pi * i / rings
        for k in range(seg):
            th = 2 * pi * k / seg
            put(r[0] * math.sin(ph) * math.cos(th), r[1] * math.sin(ph) * math.sin(th), r[2] * math.cos(ph))
    put(0, 0, -r[2])
    last = len(verts) - 1
    for k in range(seg):
        faces.append((0, 1 + k, 1 + (k + 1) % seg))
        faces.append((last, 1 + (rings - 2) * seg + (k + 1) % seg, 1 + (rings - 2) * seg + k))
    for i in range(rings - 2):
        for k in range(seg):
            k2 = (k + 1) % seg
            faces.append((1 + i * seg + k, 1 + (i + 1) * seg + k, 1 + (i + 1) * seg + k2, 1 + i * seg + k2))
    return verts, faces


def sphere(c, r, seg=14, rings=8):
    return ellipsoid(c, (r, r, r), seg, rings)


def lerp(a, b, t):
    return a + (b - a) * t


def catmull(pts, n):
    pts = [Vector(p) for p in pts]
    P = [pts[0]] + pts + [pts[-1]]
    segs = len(pts) - 1
    out = []
    for j in range(n + 1):
        u = j / n * segs
        i = min(int(u), segs - 1)
        t = u - i
        p0, p1, p2, p3 = P[i], P[i + 1], P[i + 2], P[i + 3]
        out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                          + (-p0 + 3 * p1 - 3 * p2 + p3) * t ** 3))
    return out


def bone(a, b, r_mid, r_end, seg=10):
    """Stylised long bone: thin shaft, rounded knobs at both ends."""
    a, b = Vector(a), Vector(b)
    prof = [(0.0, 0.55), (0.04, 0.95), (0.10, 1.0), (0.18, 0.7), (0.3, 0.0), (0.5, 0.0),
            (0.7, 0.0), (0.82, 0.7), (0.90, 1.0), (0.96, 0.95), (1.0, 0.55)]
    path = [a.lerp(b, s) for s, _ in prof]
    radii = [r_mid + (r_end - r_mid) * k for _, k in prof]
    return loft(path, radii, seg, wdir=(b - a).orthogonal())


def tube(points, r, seg=8, n=None, wdir=None):
    pts = catmull(points, n) if n else [Vector(p) for p in points]
    if wdir is None:
        wdir = (pts[-1] - pts[0]).orthogonal()
    radii = r if isinstance(r, list) else [r] * len(pts)
    return loft(pts, radii, seg, wdir=wdir)


# --------------------------------------------------------------------------
# materials
# --------------------------------------------------------------------------
def make_mat(name, color, alpha=1.0, emit=0.0, emit_color=None, rough=0.7, rim_alpha=None):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (400, 0)
    b = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(b.outputs["BSDF"], out.inputs["Surface"])
    rgba = (*color, 1.0)
    b.inputs["Base Color"].default_value = rgba
    b.inputs["Roughness"].default_value = rough
    b.inputs["Alpha"].default_value = alpha
    b.inputs["Emission Color"].default_value = (*(emit_color or color), 1.0)
    b.inputs["Emission Strength"].default_value = emit
    for key in ("Specular IOR Level",):
        if key in b.inputs:
            b.inputs[key].default_value = 0.15
    if rim_alpha is not None:
        # glassy look: nearly clear when facing the camera, denser at the silhouette
        lw = nt.nodes.new("ShaderNodeLayerWeight")
        lw.location = (-500, -200)
        lw.inputs["Blend"].default_value = 0.4
        mr = nt.nodes.new("ShaderNodeMapRange")
        mr.location = (-250, -200)
        mr.inputs["To Min"].default_value = alpha
        mr.inputs["To Max"].default_value = rim_alpha
        nt.links.new(lw.outputs["Facing"], mr.inputs["Value"])
        nt.links.new(mr.outputs["Result"], b.inputs["Alpha"])
    m.diffuse_color = (*color, alpha if rim_alpha is None else 0.5)
    if alpha < 1.0 or rim_alpha is not None:
        for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
            try:
                setattr(m, attr, val)
            except Exception:
                pass
    return m


# --------------------------------------------------------------------------
# scene reset
# --------------------------------------------------------------------------
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
coll = bpy.data.collections.new("SpiritGirl")
scene.collection.children.link(coll)

M_BODY = make_mat("Body_Glass", (0.93, 0.70, 0.90), alpha=0.16, rim_alpha=0.72, emit=0.25, rough=0.35)
M_BONE = make_mat("Bone_Glow", (1.0, 0.90, 0.66), emit=1.25, emit_color=(1.0, 0.86, 0.58))
M_ORB = make_mat("Heart_Orb", (1.0, 0.95, 0.75), emit=4.0, emit_color=(1.0, 0.93, 0.70))
M_HAIR_D = make_mat("Hair_Dark", (0.25, 0.13, 0.19), alpha=0.92, emit=0.25)
M_HAIR_M = make_mat("Hair_Mauve", (0.40, 0.23, 0.32), alpha=0.82, emit=0.3)
M_HAIR_L = make_mat("Hair_Lilac", (0.58, 0.42, 0.58), alpha=0.5, emit=0.35)
M_LASH = make_mat("Face_Lash", (0.24, 0.11, 0.18), emit=0.2)
M_LIP = make_mat("Face_Lip", (0.80, 0.36, 0.48), emit=0.3)
M_BLUSH = make_mat("Face_Blush", (0.98, 0.55, 0.70), alpha=0.35, emit=0.3)
M_SPARK = make_mat("Face_Sparkle", (1.0, 1.0, 1.0), emit=3.0)

# --------------------------------------------------------------------------
# BODY  (closed overlapping parts -> voxel remesh union -> smooth)
# --------------------------------------------------------------------------
body = Geo()

torso = [  # z, rx, ry, y-centre
    (0.800, 0.060, 0.050, 0.000), (0.840, 0.098, 0.062, 0.005), (0.890, 0.107, 0.068, 0.008),
    (0.950, 0.088, 0.058, 0.004), (1.010, 0.056, 0.045, 0.000), (1.070, 0.066, 0.052, -0.004),
    (1.130, 0.080, 0.062, -0.010), (1.180, 0.086, 0.066, -0.012), (1.220, 0.088, 0.058, -0.006),
    (1.245, 0.070, 0.045, 0.000), (1.265, 0.035, 0.030, 0.000),
]
body.add(loft([(0, y, z) for z, _, _, y in torso], [(rx, ry) for _, rx, ry, _ in torso], seg=32))
body.add(loft([(0, 0.0, 1.235), (0, -0.002, 1.29), (0, -0.005, 1.345)], [0.025, 0.022, 0.023], seg=16))
# head: skull + cheeks + chin + nose
body.add(ellipsoid((0, -0.005, 1.455), (0.097, 0.108, 0.132), 32, 20))
body.add(ellipsoid((0, -0.022, 1.402), (0.093, 0.086, 0.076), 32, 16))
body.add(sphere((0, -0.062, 1.347), 0.030, 16, 10))
body.add(sphere((0, -0.110, 1.408), 0.009, 10, 6))

side = Geo()  # right side (+X), mirrored afterwards
side.add(sphere((0.118, 0, 1.222), 0.032, 16, 10))
leg = [  # x, y, z, rx, ry
    (0.055, 0.008, 0.860, 0.054, 0.058), (0.056, 0.004, 0.780, 0.054, 0.058),
    (0.052, 0.000, 0.660, 0.045, 0.048), (0.047, -0.002, 0.540, 0.035, 0.037),
    (0.045, -0.004, 0.490, 0.032, 0.034), (0.044, 0.000, 0.440, 0.031, 0.034),
    (0.044, 0.008, 0.370, 0.034, 0.038), (0.042, 0.008, 0.280, 0.026, 0.028),
    (0.040, 0.006, 0.200, 0.019, 0.021), (0.040, -0.004, 0.150, 0.024, 0.025),
    (0.040, -0.020, 0.090, 0.028, 0.019), (0.040, -0.035, 0.040, 0.027, 0.014),
    (0.040, -0.045, 0.006, 0.020, 0.009),
]
side.add(loft([p[:3] for p in leg], [(p[3], p[4]) for p in leg], seg=24))
side.add(sphere((0.040, 0.020, 0.185), 0.020, 12, 8))  # heel
ARM = [(0.118, 0, 1.222), (0.150, 0, 1.160), (0.236, 0.0, 0.990), (0.280, -0.005, 0.910), (0.332, -0.010, 0.814)]
side.add(loft(ARM, [0.030, 0.028, 0.023, 0.022, 0.015], seg=20, wdir=(0, 1, 0)))
ARM_DIR = Vector((0.677, 0, -0.736))
# palm (flat: wide along Y, thin in the arm plane)
side.add(loft([(0.332, -0.010, 0.814), (0.352, -0.012, 0.785), (0.372, -0.014, 0.757)],
              [(0.016, 0.014), (0.029, 0.012), (0.031, 0.011)], seg=16, wdir=(0, 1, 0)))
FINGERS = [(-0.024, 0.052), (-0.008, 0.062), (0.008, 0.058), (0.024, 0.044)]  # y offset, length
KNUCKLE = Vector((0.372, -0.014, 0.757))
for dy, ln in FINGERS:
    a = KNUCKLE + Vector((0, dy, 0)) - ARM_DIR * 0.006
    d = (ARM_DIR + Vector((0, dy * 6.0, 0))).normalized()
    side.add(loft([a, a + d * ln * 0.5, a + d * ln], [0.0072, 0.0066, 0.0050], seg=10, wdir=(0, 1, 0)))
THUMB_A = Vector((0.346, -0.034, 0.797))
THUMB_D = Vector((0.45, -0.55, -0.70)).normalized()
side.add(loft([THUMB_A, THUMB_A + THUMB_D * 0.022, THUMB_A + THUMB_D * 0.044], [0.0085, 0.0078, 0.0058], seg=10,
              wdir=(0, 0, 1)))
body.merge(side)
body.merge(side.mirrored())

raw = body.to_obj("Body_raw", [M_BODY], coll, smooth=False)
rm = raw.modifiers.new("Remesh", "REMESH")
rm.mode = "VOXEL"
rm.voxel_size = 0.0035
rm.use_smooth_shade = True
sm = raw.modifiers.new("Smooth", "SMOOTH")
sm.factor = 0.5
sm.iterations = 12
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
body_me = bpy.data.meshes.new_from_object(raw.evaluated_get(dg))
body_me.name = "Body"
bpy.data.objects.remove(raw)
body_me.polygons.foreach_set("use_smooth", [True] * len(body_me.polygons))
if not body_me.materials:
    body_me.materials.append(M_BODY)
BODY = bpy.data.objects.new("Body", body_me)
coll.objects.link(BODY)
print("body faces:", len(body_me.polygons))

# --------------------------------------------------------------------------
# SKELETON (glowing, sits inside the glass body)
# --------------------------------------------------------------------------
sk = Geo()


def spine_y(z):
    keys = [(0.92, 0.030), (1.01, 0.020), (1.13, 0.024), (1.20, 0.022), (1.27, 0.006), (1.34, 0.0)]
    for (z0, y0), (z1, y1) in zip(keys, keys[1:]):
        if z <= z1:
            return lerp(y0, y1, max(0.0, (z - z0) / (z1 - z0)))
    return keys[-1][1]


z = 0.945
while z < 1.335:
    neck = z > 1.245
    r = 0.0085 if neck else 0.0115
    sk.add(ellipsoid((0, spine_y(z), z), (r, r, r * 0.62), 12, 6))
    z += 0.0175 if neck else 0.0225
sk.add(tube([(0, spine_y(zz), zz) for zz in (0.94, 1.01, 1.10, 1.20, 1.27, 1.335)], 0.0042, n=24))

# rib cage
RIBS = [  # z at spine, half-width, half-depth, sweep (fraction of pi)
    (1.213, 0.044, 0.033, 0.93), (1.192, 0.055, 0.039, 0.93), (1.171, 0.061, 0.042, 0.93),
    (1.150, 0.064, 0.043, 0.93), (1.129, 0.063, 0.042, 0.90), (1.108, 0.058, 0.039, 0.72),
    (1.088, 0.050, 0.035, 0.58),
]
ribs = Geo()
for zz, a, b, sweep in RIBS:
    yc = spine_y(zz) - b
    pts = []
    for i in range(21):
        t = sweep * pi * i / 20
        pts.append((a * math.sin(t), yc + b * math.cos(t), zz - 0.024 * (1 - math.cos(t)) / 2))
    rr = [0.0052 - 0.0012 * (i / 20) for i in range(21)]
    ribs.add(loft(pts, rr, seg=8, wdir=(0, 0, 1)))
# clavicle, scapula
ribs.add(tube([(0.010, -0.042, 1.224), (0.055, -0.040, 1.232), (0.108, -0.006, 1.228)], 0.0052, n=10))
ribs.add(ellipsoid((0.058, 0.036, 1.172), (0.027, 0.006, 0.036), 14, 8, tilt_y=0.25))
sk.merge(ribs)
sk.merge(ribs.mirrored())
sk.add(loft([(0, -0.036, 1.222), (0, -0.046, 1.19), (0, -0.050, 1.15), (0, -0.047, 1.108)],
            [(0.011, 0.005), (0.010, 0.005), (0.009, 0.005), (0.006, 0.004)], seg=10))

# pelvis
pel = Geo()
pel.add(ellipsoid((0.050, 0.012, 0.905), (0.040, 0.015, 0.037), 20, 10, tilt_y=-0.35))
pel.add(ellipsoid((0.026, 0.000, 0.856), (0.020, 0.011, 0.017), 14, 8, tilt_y=0.3))
sk.merge(pel)
sk.merge(pel.mirrored())
sk.add(ellipsoid((0, 0.030, 0.905), (0.018, 0.012, 0.032), 14, 8))

limb = Geo()
# arm
SH, EL, WR = Vector((0.118, 0, 1.222)), Vector((0.236, 0, 0.990)), Vector((0.332, -0.010, 0.814))
limb.add(sphere(SH, 0.0145))
limb.add(bone(SH, EL, 0.0065, 0.0115))
limb.add(sphere(EL, 0.0105))
for dy in (-0.0065, 0.0065):
    limb.add(bone(EL + Vector((0, dy, 0)), WR + Vector((0, dy * 0.9, 0)), 0.0036, 0.0058, seg=8))
limb.add(ellipsoid(WR + ARM_DIR * 0.012, (0.008, 0.012, 0.008), 10, 6))
for dy, ln in FINGERS:
    a = WR + ARM_DIR * 0.02 + Vector((0, dy * 0.45, 0))
    k = KNUCKLE + Vector((0, dy, 0))
    d = (ARM_DIR + Vector((0, dy * 6.0, 0))).normalized()
    limb.add(tube([a, k], [0.0030, 0.0030], seg=6))
    limb.add(tube([k, k + d * (ln - 0.008)], [0.0030, 0.0022], seg=6))
    limb.add(sphere(k, 0.0040, 8, 5))
    limb.add(sphere(k + d * ln * 0.45, 0.0033, 8, 5))
limb.add(tube([WR + ARM_DIR * 0.012 + Vector((0, -0.008, 0)), THUMB_A + THUMB_D * 0.006,
               THUMB_A + THUMB_D * 0.038], [0.0032, 0.0032, 0.0024], seg=6))
limb.add(sphere(THUMB_A + THUMB_D * 0.006, 0.0040, 8, 5))
# leg
HIP, KN, AN = Vector((0.064, 0.006, 0.868)), Vector((0.045, -0.004, 0.490)), Vector((0.040, 0.006, 0.205))
limb.add(sphere(HIP, 0.0155))
limb.add(bone(HIP, KN + Vector((0, 0, 0.012)), 0.0088, 0.0150))
limb.add(sphere(KN + Vector((0, -0.016, 0.0)), 0.0105))  # knee cap
limb.add(bone(KN + Vector((-0.003, 0, -0.012)), AN + Vector((-0.003, 0, 0)), 0.0066, 0.0115))
limb.add(bone(KN + Vector((0.013, 0.006, -0.020)), AN + Vector((0.009, 0.004, 0.004)), 0.0034, 0.0052, seg=8))
limb.add(ellipsoid((0.040, 0.004, 0.170), (0.012, 0.014, 0.017), 12, 8))
for dx in (-0.014, -0.007, 0.0, 0.007, 0.014):
    a = Vector((0.040 + dx * 0.45, -0.006, 0.146))
    m_ = Vector((0.040 + dx * 0.85, -0.026, 0.070))
    b = Vector((0.040 + dx, -0.042, 0.018))
    limb.add(tube([a, m_], [0.0034, 0.0030], seg=6))
    limb.add(tube([m_, b], [0.0030, 0.0022], seg=6))
    limb.add(sphere(m_, 0.0038, 8, 5))
sk.merge(limb)
sk.merge(limb.mirrored())
SKEL = sk.to_obj("Skeleton", [M_BONE], coll)

orb = Geo()
orb.add(sphere((0, -0.046, 1.168), 0.019, 24, 14))
ORB = orb.to_obj("HeartOrb", [M_ORB], coll)

# --------------------------------------------------------------------------
# HAIR: scalp cap + dark core mass + wavy flat locks ending in curls
# --------------------------------------------------------------------------
cap = Geo()
cv, cf = ellipsoid((0, 0.008, 1.470), (0.106, 0.120, 0.128), 40, 24)
keep = []
for f in cf:
    c = sum((Vector(cv[i]) for i in f), Vector()) / len(f)
    hairline = 1.540 - 0.75 * abs(c.x)        # centre parting, curtain shape
    if c.y < -0.020 and c.z < hairline:
        continue
    keep.append(f)
cap.add((cv, keep), 1)

core_rings = [  # z, rx, ry (front edge stays behind the back)
    (1.42, 0.085, 0.060, 0.035), (1.32, 0.150, 0.090, 0.045), (1.20, 0.215, 0.130, 0.070),
    (1.08, 0.260, 0.160, 0.072), (0.96, 0.270, 0.170, 0.072), (0.86, 0.220, 0.140, 0.080),
    (0.80, 0.120, 0.080, 0.100),
]
cap.add(loft([(0, fy + ry, z) for z, rx, ry, fy in core_rings], [(rx, ry) for z, rx, ry, fy in core_rings], seg=36), 0)
HAIR_BASE = cap.to_obj("Hair_Base", [M_HAIR_D, M_HAIR_M, M_HAIR_L], coll)

locks = Geo()


def make_lock(th_e, r_scale, z_tip, mat, curl=0.045, width=1.0, wave=1.0, y_shift=0.0):
    th_r = max(-2.75, min(2.75, th_e * 1.80))
    th_m = lerp(th_r, th_e, 0.55)
    R5 = (0.330 + 0.075 * math.cos(th_e)) * r_scale
    cy = 0.10 + y_shift
    frac = (1.60 - z_tip) / 0.85

    def ring(R, th, z_, c=cy):
        return Vector((R * math.sin(th), c + R * math.cos(th), z_))

    P = [
        Vector((0.014 * math.sin(th_r), 0.045 * math.cos(th_r) - 0.010, 1.594)),
        Vector((0.110 * math.sin(th_r), 0.003 + 0.123 * math.cos(th_r), 1.500)),
        Vector((0.145 * math.sin(th_m), 0.030 + 0.150 * math.cos(th_m), 1.360)),
        ring(R5 * 0.62, th_e, lerp(1.36, z_tip, 0.32), cy - 0.02),
        ring(R5 * 0.88, th_e, lerp(1.36, z_tip, 0.68)),
        ring(R5, th_e, z_tip),
    ]
    n = 44
    pts = catmull(P, n)
    tang = Vector((math.cos(th_e), -math.sin(th_e), 0))
    radial = Vector((math.sin(th_e), math.cos(th_e), 0))
    ph1, ph2 = random.uniform(0, 2 * pi), random.uniform(0, 2 * pi)
    cyc = random.uniform(1.6, 2.4) * frac
    path, radii = [], []
    for i, p in enumerate(pts):
        s = i / n
        env = max(0.0, (s - 0.25) / 0.75) ** 0.8
        p = p + tang * 0.030 * wave * env * math.sin(2 * pi * cyc * s + ph1)
        p = p + radial * 0.018 * wave * env * math.sin(2 * pi * cyc * s * 0.8 + ph2)
        path.append(p)
        w = lerp(0.022, 0.058, min(1.0, s / 0.35)) * width
        t = lerp(0.012, 0.022, min(1.0, s / 0.35))
        if s > 0.8:
            w *= lerp(1.0, 0.8, (s - 0.8) / 0.2)
        radii.append((w, t))
    if curl > 0:
        tip = path[-1]
        c = tip + radial * curl
        turns, m = random.uniform(1.25, 1.6), 30
        w0, t0 = radii[-1]
        for j in range(1, m + 1):
            q = j / m
            ph = pi + 2 * pi * turns * q
            r = curl * (1 - 0.74 * q)
            path.append(c + r * (math.cos(ph) * radial + math.sin(ph) * Vector((0, 0, 1))))
            radii.append((w0 * (1 - 0.72 * q), t0 * (1 - 0.6 * q)))
    locks.add(loft(path, radii, seg=12, wdir=tang), mat)


def deg(d):
    return d * pi / 180


N_OUT = 19
for i in range(N_OUT):                       # outer layer, long, big curls
    th = deg(lerp(-88, 88, i / (N_OUT - 1)) + random.uniform(-3, 3))
    make_lock(th, random.uniform(0.96, 1.05), random.uniform(0.76, 0.93), 1 if i % 3 else 0,
              curl=random.uniform(0.038, 0.055))
N_IN = 13
for i in range(N_IN):                        # inner layer, darker
    th = deg(lerp(-80, 80, i / (N_IN - 1)) + random.uniform(-4, 4))
    make_lock(th, random.uniform(0.74, 0.84), random.uniform(0.82, 1.00), 0, curl=random.uniform(0.025, 0.04),
              width=1.15)
N_TOP = 11
for i in range(N_TOP):                       # translucent lilac overlay, shorter
    th = deg(lerp(-84, 84, i / (N_TOP - 1)) + random.uniform(-5, 5))
    make_lock(th, random.uniform(1.02, 1.10), random.uniform(0.95, 1.15), 2, curl=random.uniform(0.03, 0.045),
              width=1.25, y_shift=0.015)
HAIR_LOCKS = locks.to_obj("Hair_Locks", [M_HAIR_D, M_HAIR_M, M_HAIR_L], coll)

# --------------------------------------------------------------------------
# FACE: closed eyes with lashes, smile, blush, cheek sparkle (projected on head)
# --------------------------------------------------------------------------
bpy.context.view_layer.update()


def proj(x, z_, off):
    hit, loc, nor, _ = BODY.ray_cast(Vector((x, -0.5, z_)), Vector((0, 1, 0)))
    if not hit:
        return Vector((x, -0.10, z_))
    return loc + nor * off


face = Geo()


def strip(pts2d, widths, mat, off=0.0012):
    """Ribbon along 2D (x, z) points drawn on the face."""
    verts, faces = [], []
    n = len(pts2d)
    for i, (x, z_) in enumerate(pts2d):
        ax, az = pts2d[max(i - 1, 0)]
        bx, bz = pts2d[min(i + 1, n - 1)]
        dx, dz = bx - ax, bz - az
        ln = math.hypot(dx, dz) or 1.0
        nx, nz = -dz / ln, dx / ln
        h = widths[i] / 2
        verts.append(proj(x + nx * h, z_ + nz * h, off))
        verts.append(proj(x - nx * h, z_ - nz * h, off))
    for i in range(n - 1):
        faces.append((2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2))
    face.add((verts, faces), mat)


def fan(cx, cz, outline, mat, off):
    verts = [proj(cx, cz, off)] + [proj(x, z_, off) for x, z_ in outline]
    n = len(outline)
    face.add((verts, [(0, 1 + i, 1 + (i + 1) % n) for i in range(n)]), mat)


EYE_Z, EYE_X, EYE_HW, EYE_SAG = 1.416, 0.044, 0.021, 0.0075
for sgn in (-1, 1):
    arc = []
    for i in range(17):
        t = -1 + 2 * i / 16
        arc.append((sgn * (EYE_X + EYE_HW * t), EYE_Z - EYE_SAG * (1 - t * t)))
    strip(arc, [0.0036 * (1 - 0.55 * abs(-1 + 2 * i / 16) ** 2) for i in range(17)], 0)
    for t, ang, ln in ((0.45, -70, 0.0065), (0.75, -45, 0.0080), (1.0, -20, 0.0090)):   # lashes, outer corner
        x0 = EYE_X + EYE_HW * t
        z0 = EYE_Z - EYE_SAG * (1 - t * t)
        dx, dz = math.cos(deg(ang)), math.sin(deg(ang))
        strip([(sgn * x0, z0), (sgn * (x0 + dx * ln * 0.5), z0 + dz * ln * 0.5),
               (sgn * (x0 + dx * ln), z0 + dz * ln)], [0.0024, 0.0016, 0.0004], 0)
    fan(sgn * 0.054, 1.378, [(sgn * 0.054 + 0.017 * math.cos(a * pi / 12), 1.378 + 0.011 * math.sin(a * pi / 12))
                             for a in range(24)], 2, 0.0010)
smile = [(0.0125 * t, 1.357 - 0.0050 * (1 - t * t)) for t in [-1 + 2 * i / 12 for i in range(13)]]
strip(smile, [0.0028 * (1 - 0.6 * abs(-1 + 2 * i / 12) ** 2) for i in range(13)], 1)
star = []
for i in range(8):
    a = pi / 2 + i * pi / 4
    r = (0.0105 if i % 4 == 0 else 0.0068) if i % 2 == 0 else 0.0022
    star.append((0.063 + r * math.cos(a), 1.396 + r * math.sin(a)))
fan(0.063, 1.396, star, 3, 0.0022)
FACE = face.to_obj("Face_Features", [M_LASH, M_LIP, M_BLUSH, M_SPARK], coll, smooth=False, fix_normals=False)

# --------------------------------------------------------------------------
# world, cameras, render settings
# --------------------------------------------------------------------------
world = bpy.data.worlds.new("PastelWorld")
try:
    world.use_nodes = True
except Exception:
    pass
bg = world.node_tree.nodes.get("Background")
if bg is None:
    world.node_tree.nodes.clear()
    bg = world.node_tree.nodes.new("ShaderNodeBackground")
    wo = world.node_tree.nodes.new("ShaderNodeOutputWorld")
    world.node_tree.links.new(bg.outputs[0], wo.inputs[0])
bg.inputs[0].default_value = (0.93, 0.85, 0.94, 1.0)
bg.inputs[1].default_value = 0.9
scene.world = world


def add_cam(name, loc, rot_z):
    cd = bpy.data.cameras.new(name)
    cd.type = "ORTHO"
    cd.ortho_scale = 1.78
    cam = bpy.data.objects.new(name, cd)
    cam.location = loc
    cam.rotation_euler = (pi / 2, 0, rot_z)
    scene.collection.objects.link(cam)
    return cam


CAMS = {
    "front": add_cam("Cam_Front", (0, -6, 0.80), 0),
    "side": add_cam("Cam_Side", (6, 0.17, 0.80), pi / 2),
    "back": add_cam("Cam_Back", (0, 6, 0.80), pi),
    "three_quarter": add_cam("Cam_3Q", (-3.6, -4.8, 0.80), -0.6435),
}
scene.camera = CAMS["front"]
scene.render.engine = "CYCLES"
scene.cycles.device = "CPU"
scene.cycles.samples = 40
scene.cycles.max_bounces = 3
scene.cycles.transparent_max_bounces = 48
try:
    scene.cycles.use_denoising = True
except Exception:
    pass
scene.render.resolution_x = 760
scene.render.resolution_y = 1080
scene.render.film_transparent = False
try:
    scene.view_settings.view_transform = "Standard"
except Exception:
    pass
scene.render.image_settings.file_format = "PNG"

bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND)
print("saved", OUT_BLEND)

if DO_RENDER:
    os.makedirs(RENDER_DIR, exist_ok=True)
    for name, cam in CAMS.items():
        scene.camera = cam
        scene.render.filepath = os.path.join(RENDER_DIR, name + ".png")
        bpy.ops.render.render(write_still=True)
        print("rendered", name)

# glTF export (constant alpha on the body, the facing-based alpha is Blender-only)
try:
    b = M_BODY.node_tree.nodes["Principled BSDF"]
    for l in list(b.inputs["Alpha"].links):
        M_BODY.node_tree.links.remove(l)
    b.inputs["Alpha"].default_value = 0.4
    bpy.ops.export_scene.gltf(filepath=OUT_GLB, export_format="GLB", export_cameras=False)
    print("exported", OUT_GLB)
except Exception as e:  # noqa
    print("glb export failed:", e)
