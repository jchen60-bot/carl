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
        self.v, self.f, self.mi, self.uv = [], [], [], []

    def add(self, vf, mat=0, fuv=None):
        verts, faces = vf
        off = len(self.v)
        self.v += [tuple(p) for p in verts]
        self.f += [tuple(i + off for i in f) for f in faces]
        self.mi += [mat] * len(faces)
        self.uv += fuv if fuv is not None else [[(0.0, 0.0)] * len(f) for f in faces]

    def mirrored(self):
        g = Geo()
        g.v = [(-x, y, z) for x, y, z in self.v]
        g.f = [tuple(reversed(f)) for f in self.f]
        g.mi = list(self.mi)
        g.uv = [list(reversed(u)) for u in self.uv]
        return g

    def merge(self, other):
        off = len(self.v)
        self.v += other.v
        self.f += [tuple(i + off for i in f) for f in other.f]
        self.mi += other.mi
        self.uv += other.uv

    def to_obj(self, name, mats, coll, smooth=True, fix_normals=True):
        me = bpy.data.meshes.new(name)
        me.from_pydata(self.v, [], self.f)
        me.update()
        for m in mats:
            me.materials.append(m)
        me.polygons.foreach_set("material_index", self.mi)
        uvl = me.uv_layers.new(name="UVMap")
        flat = [c for face in self.uv for uv in face for c in uv]
        uvl.data.foreach_set("uv", flat)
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


def loft_fuv(n, seg, cap=True, u_scale=1.0, v_scale=1.0):
    """Per-face UVs matching loft(): u runs around the tube, v along it."""
    out = []
    for i in range(n - 1):
        v0, v1 = v_scale * i / (n - 1), v_scale * (i + 1) / (n - 1)
        for k in range(seg):
            u0, u1 = u_scale * k / seg, u_scale * (k + 1) / seg
            out.append([(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
    if cap:
        out.append([(0.0, 0.0)] * seg)
        out.append([(0.0, v_scale)] * seg)
    return out


def loft(path, radii, seg=16, wdir=(1, 0, 0), cap=True):
    """Tube through `path`; radii = r or (r_width, r_thick) per point.
    r_width is measured along `wdir` (made perpendicular to the path)."""
    wlist = [Vector(w) for w in wdir] if isinstance(wdir, list) else None
    wdir = Vector((1, 0, 0)) if wlist else Vector(wdir)
    n = len(path)
    path = [Vector(p) for p in path]
    verts, faces, prev = [], [], None
    for i, p in enumerate(path):
        t = (path[min(i + 1, n - 1)] - path[max(i - 1, 0)]).normalized()
        if wlist:
            wdir = wlist[i]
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


def deg(d):
    return d * pi / 180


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
def lin(c):
    return tuple(x ** 2.2 for x in c)


def make_mat(name, color, alpha=1.0, emit=0.0, emit_color=None, rough=0.7, rim_alpha=None, mask_attr=None,
             base=None, rim_color=None):
    """`color` is the on-screen (sRGB) colour; most of it comes from emission so the look stays flat."""
    color = lin(color)
    emit_color = lin(emit_color) if emit_color else None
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
    rgba = (*(base if base is not None else color), 1.0)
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
        if rim_color is not None:
            mc = nt.nodes.new("ShaderNodeMix")
            mc.data_type = "RGBA"
            mc.location = (-250, 200)
            mc.inputs["A"].default_value = (*color, 1.0)
            mc.inputs["B"].default_value = (*lin(rim_color), 1.0)
            nt.links.new(lw.outputs["Facing"], mc.inputs["Factor"])
            nt.links.new(mc.outputs["Result"], b.inputs["Base Color"])
            nt.links.new(mc.outputs["Result"], b.inputs["Emission Color"])
        if mask_attr:
            # vertex mask (head) forces full opacity so the face is solid
            at = nt.nodes.new("ShaderNodeAttribute")
            at.location = (-500, -450)
            at.attribute_name = mask_attr
            mx = nt.nodes.new("ShaderNodeMath")
            mx.operation = "MAXIMUM"
            mx.location = (-50, -250)
            nt.links.new(mr.outputs["Result"], mx.inputs[0])
            nt.links.new(at.outputs["Fac"], mx.inputs[1])
            nt.links.new(mx.outputs[0], b.inputs["Alpha"])
        else:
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

M_BODY = make_mat("Body_Glass", (0.94, 0.82, 0.92), alpha=0.45, rim_alpha=0.92, emit=0.52, rough=0.4,
                  mask_attr="HeadMask", rim_color=(0.82, 0.67, 0.88))
M_BONE = make_mat("Bone_Glow", (1.0, 0.92, 0.70), emit=1.25, base=(0, 0, 0))
M_ORB = make_mat("Heart_Orb", (1.0, 0.96, 0.82), emit=2.2, base=(0, 0, 0))
_nt = M_ORB.node_tree                      # soft ball of light: solid core, edge fades out
_b = _nt.nodes["Principled BSDF"]
_lw = _nt.nodes.new("ShaderNodeLayerWeight")
_lw.inputs["Blend"].default_value = 0.5
_mr = _nt.nodes.new("ShaderNodeMapRange")
_mr.inputs["From Min"].default_value = 0.15
_mr.inputs["From Max"].default_value = 0.85
_mr.inputs["To Min"].default_value = 1.0
_mr.inputs["To Max"].default_value = 0.0
_nt.links.new(_lw.outputs["Facing"], _mr.inputs["Value"])
_nt.links.new(_mr.outputs["Result"], _b.inputs["Alpha"])
for _attr, _val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
    try:
        setattr(M_ORB, _attr, _val)
    except Exception:
        pass


def make_hair_mat(name, root, tip, edge, alpha, edge_alpha, emit=0.5):
    """Painted-hair look: root-to-tip gradient, fine strand streaks, lighter see-through edges."""
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    nt = m.node_tree
    nt.nodes.clear()
    N, L = nt.nodes.new, nt.links.new
    out = N("ShaderNodeOutputMaterial")
    b = N("ShaderNodeBsdfPrincipled")
    L(b.outputs["BSDF"], out.inputs["Surface"])
    b.inputs["Roughness"].default_value = 0.8
    if "Specular IOR Level" in b.inputs:
        b.inputs["Specular IOR Level"].default_value = 0.05
    b.inputs["Emission Strength"].default_value = emit
    # gradient by height (object space): dark at the crown, lighter toward the ends
    tc = N("ShaderNodeTexCoord")
    sep = N("ShaderNodeSeparateXYZ")
    L(tc.outputs["Object"], sep.inputs[0])
    grad = N("ShaderNodeMapRange")
    grad.interpolation_type = "SMOOTHSTEP"
    grad.inputs["From Min"].default_value = 1.55
    grad.inputs["From Max"].default_value = 0.78
    L(sep.outputs["Z"], grad.inputs["Value"])
    col = N("ShaderNodeMix")
    col.data_type = "RGBA"
    col.inputs["A"].default_value = (*lin(root), 1)
    col.inputs["B"].default_value = (*lin(tip), 1)
    L(grad.outputs["Result"], col.inputs["Factor"])
    # strand streaks running along the lock (u = around the lock, v = along it)
    uv = N("ShaderNodeUVMap")
    uv.uv_map = "UVMap"
    mp = N("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (7.0, 0.35, 1.0)
    L(uv.outputs["UV"], mp.inputs["Vector"])
    nz = N("ShaderNodeTexNoise")
    nz.inputs["Scale"].default_value = 1.0
    nz.inputs["Detail"].default_value = 3.0
    L(mp.outputs["Vector"], nz.inputs["Vector"])
    st = N("ShaderNodeMapRange")
    st.inputs["From Min"].default_value = 0.30
    st.inputs["From Max"].default_value = 0.70
    st.inputs["To Min"].default_value = 0.72
    st.inputs["To Max"].default_value = 1.24
    L(nz.outputs["Fac"], st.inputs["Value"])
    mul = N("ShaderNodeVectorMath")
    mul.operation = "SCALE"
    L(col.outputs["Result"], mul.inputs[0])
    L(st.outputs["Result"], mul.inputs["Scale"])
    # edges: lighter and more transparent
    lw = N("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.45
    ec = N("ShaderNodeMix")
    ec.data_type = "RGBA"
    ec.inputs["B"].default_value = (*lin(edge), 1)
    L(mul.outputs["Vector"], ec.inputs["A"])
    ef = N("ShaderNodeMath")
    ef.operation = "MULTIPLY"
    ef.inputs[1].default_value = 0.75
    L(lw.outputs["Facing"], ef.inputs[0])
    L(ef.outputs[0], ec.inputs["Factor"])
    L(ec.outputs["Result"], b.inputs["Base Color"])
    L(ec.outputs["Result"], b.inputs["Emission Color"])
    al = N("ShaderNodeMapRange")
    al.inputs["To Min"].default_value = alpha
    al.inputs["To Max"].default_value = edge_alpha
    L(lw.outputs["Facing"], al.inputs["Value"])
    L(al.outputs["Result"], b.inputs["Alpha"])
    m.diffuse_color = (*lin(root), 1.0)
    for attr, val in (("surface_render_method", "BLENDED"), ("blend_method", "BLEND")):
        try:
            setattr(m, attr, val)
        except Exception:
            pass
    return m


M_HAIR_D = make_hair_mat("Hair_Dark", (0.34, 0.21, 0.27), (0.46, 0.31, 0.42), (0.58, 0.44, 0.56), 0.92, 0.60)
M_HAIR_M = make_hair_mat("Hair_Mauve", (0.42, 0.27, 0.34), (0.56, 0.40, 0.52), (0.70, 0.56, 0.68), 0.84, 0.38)
M_HAIR_L = make_hair_mat("Hair_Lilac", (0.56, 0.41, 0.52), (0.70, 0.58, 0.72), (0.82, 0.72, 0.84), 0.44, 0.12)
M_LASH = make_mat("Face_Lash", (0.33, 0.18, 0.28), emit=0.9)
M_LIP = make_mat("Face_Lip", (0.52, 0.28, 0.40), emit=0.9)
M_BLUSH = make_mat("Face_Blush", (0.98, 0.62, 0.78), alpha=0.13, emit=0.9)
M_SPARK = make_mat("Face_Sparkle", (1.0, 0.98, 0.88), emit=2.2, base=(0, 0, 0))
M_BROW = make_mat("Face_Brow", (0.66, 0.50, 0.63), alpha=0.8, emit=0.9)

# --------------------------------------------------------------------------
# BODY  (closed overlapping parts -> voxel remesh union -> smooth)
# Measurements taken from ref/spirit_turnaround_v1.png (1 px = 2 mm).
# --------------------------------------------------------------------------
HEAD_OPACITY = 0.84   # 1.0 = solid face, lower lets the hair behind show through a little
body = Geo()

torso = [  # z, rx, ry, y-centre
    (0.805, 0.070, 0.055, 0.004), (0.850, 0.120, 0.070, 0.008), (0.900, 0.126, 0.074, 0.010),
    (0.950, 0.105, 0.064, 0.006), (1.006, 0.069, 0.050, 0.000), (1.060, 0.076, 0.056, -0.004),
    (1.100, 0.084, 0.062, -0.008), (1.140, 0.100, 0.068, -0.011), (1.180, 0.106, 0.068, -0.011),
    (1.220, 0.106, 0.060, -0.006), (1.250, 0.082, 0.046, -0.001), (1.270, 0.040, 0.030, 0.000),
]
body.add(loft([(0, y, z) for z, _, _, y in torso], [(rx, ry) for _, rx, ry, _ in torso], seg=36))
body.add(loft([(0, 0.0, 1.235), (0, -0.004, 1.30), (0, -0.012, 1.395)], [0.025, 0.021, 0.022], seg=16))
# head: big round skull + full cheeks + soft chin + tiny nose
HEAD_C = Vector((0, -0.022, 1.487))
body.add(ellipsoid(HEAD_C, (0.100, 0.108, 0.118), 36, 22))
body.add(ellipsoid((0, -0.035, 1.435), (0.101, 0.090, 0.070), 36, 18))
body.add(sphere((0, -0.072, 1.386), 0.028, 16, 10))
body.add(sphere((0, -0.123, 1.416), 0.008, 10, 6))

side = Geo()  # right side (+X), mirrored afterwards
SH = Vector((0.112, 0, 1.228))
side.add(sphere(SH, 0.032, 16, 10))
side.add(ellipsoid((0.100, -0.012, 1.432), (0.010, 0.016, 0.024), 12, 8))  # ear
leg = [  # x, y, z, rx, ry  (legs kept apart below the crotch so the two sides never fuse)
    (0.062, 0.008, 0.870, 0.060, 0.064), (0.066, 0.004, 0.800, 0.058, 0.062),
    (0.056, 0.000, 0.700, 0.047, 0.052), (0.050, -0.002, 0.610, 0.038, 0.041),
    (0.046, -0.004, 0.550, 0.033, 0.035), (0.048, 0.000, 0.500, 0.035, 0.036),
    (0.055, 0.010, 0.425, 0.043, 0.044), (0.052, 0.010, 0.330, 0.036, 0.037),
    (0.043, 0.008, 0.240, 0.026, 0.027), (0.037, 0.006, 0.165, 0.022, 0.023),
    (0.036, -0.004, 0.125, 0.024, 0.025), (0.036, -0.018, 0.080, 0.025, 0.019),
    (0.036, -0.030, 0.035, 0.024, 0.014), (0.036, -0.038, 0.006, 0.018, 0.009),
]
side.add(loft([p[:3] for p in leg], [(p[3], p[4]) for p in leg], seg=24))
side.add(sphere((0.036, 0.020, 0.150), 0.020, 12, 8))  # heel
EL, WR = Vector((0.240, 0.0, 1.000)), Vector((0.334, -0.010, 0.826))
ARM = [SH, (0.146, 0, 1.166), EL, (0.286, -0.005, 0.915), WR]
side.add(loft(ARM, [0.031, 0.030, 0.026, 0.024, 0.017], seg=20, wdir=(0, 1, 0)))
ARM_DIR = Vector((0.677, 0, -0.736))
PERP = Vector((0.736, 0, 0.677))          # across the hand, pointing away from the body
KNUCKLE = WR + ARM_DIR * 0.050
side.add(loft([WR, WR + ARM_DIR * 0.026 - PERP * 0.002, KNUCKLE],
              [(0.0170, 0.0150), (0.0235, 0.0110), (0.0245, 0.0090)], seg=16, wdir=tuple(PERP)))
FINGERS = [(-0.0170, 0.042, -11), (-0.0057, 0.048, -3.5), (0.0057, 0.044, 4), (0.0170, 0.034, 12)]  # offset, length, fan


def finger_dir(a_deg):
    return (ARM_DIR * math.cos(deg(a_deg)) + PERP * math.sin(deg(a_deg))).normalized()


for o, ln, fan_a in FINGERS:
    a = KNUCKLE + PERP * o - ARM_DIR * 0.006
    d = finger_dir(fan_a)
    side.add(loft([a, a + d * ln * 0.5, a + d * ln * 0.85, a + d * ln], [0.0070, 0.0064, 0.0054, 0.0036], seg=10,
                  wdir=tuple(PERP)))
THUMB_A = WR + ARM_DIR * 0.014 - PERP * 0.016
THUMB_D = (ARM_DIR * 0.74 - PERP * 0.67).normalized()
side.add(loft([THUMB_A, THUMB_A + THUMB_D * 0.018, THUMB_A + THUMB_D * 0.032, THUMB_A + THUMB_D * 0.038],
              [0.0082, 0.0074, 0.0060, 0.0040], seg=10, wdir=tuple(PERP)))
body.merge(side)
body.merge(side.mirrored())

raw = body.to_obj("Body_raw", [M_BODY], coll, smooth=False)
rm = raw.modifiers.new("Remesh", "REMESH")
rm.mode = "VOXEL"
rm.voxel_size = 0.0035
rm.use_smooth_shade = True
sm = raw.modifiers.new("Smooth", "SMOOTH")
sm.factor = 0.5
sm.iterations = 8
bpy.context.view_layer.update()
dg = bpy.context.evaluated_depsgraph_get()
body_me = bpy.data.meshes.new_from_object(raw.evaluated_get(dg))
body_me.name = "Body"
bpy.data.objects.remove(raw)
body_me.polygons.foreach_set("use_smooth", [True] * len(body_me.polygons))
if not body_me.materials:
    body_me.materials.append(M_BODY)
mask = body_me.color_attributes.new("HeadMask", "FLOAT_COLOR", "POINT")
for i, v in enumerate(body_me.vertices):
    k = min(1.0, max(0.0, (v.co.z - 1.335) / 0.05))
    k = k * k * (3 - 2 * k) * HEAD_OPACITY
    mask.data[i].color = (k, k, k, 1.0)
BODY = bpy.data.objects.new("Body", body_me)
coll.objects.link(BODY)
print("body faces:", len(body_me.polygons))

# --------------------------------------------------------------------------
# SKELETON (glowing, sits inside the glass body)
# --------------------------------------------------------------------------
sk = Geo()


def spine_y(z):
    keys = [(0.92, 0.032), (1.01, 0.020), (1.13, 0.024), (1.20, 0.022), (1.27, 0.006), (1.38, -0.011)]
    for (z0, y0), (z1, y1) in zip(keys, keys[1:]):
        if z <= z1:
            return lerp(y0, y1, max(0.0, (z - z0) / (z1 - z0)))
    return keys[-1][1]


z = 0.955
while z < 1.368:
    if z > 1.250:
        r, step = 0.0085, 0.0175      # neck
    elif z > 1.065:
        r, step = 0.0105, 0.0225      # behind the ribs
    else:
        r, step = 0.0140, 0.0260      # lumbar, clearly visible below the rib cage
    sk.add(ellipsoid((0, spine_y(z), z), (r, r * 0.9, r * 0.66), 12, 6))
    z += step
sk.add(tube([(0, spine_y(zz), zz) for zz in (0.95, 1.01, 1.10, 1.20, 1.27, 1.368)], 0.0045, n=24))

# rib cage
RIBS = [  # z at spine, half-width, half-depth, sweep (fraction of pi)
    (1.236, 0.050, 0.034, 0.93), (1.211, 0.066, 0.039, 0.93), (1.186, 0.078, 0.042, 0.93),
    (1.161, 0.084, 0.043, 0.93), (1.136, 0.084, 0.042, 0.91), (1.110, 0.074, 0.040, 0.80),
    (1.084, 0.064, 0.036, 0.62),
]
ribs = Geo()
for zz, a, b, sweep in RIBS:
    yc = spine_y(zz) - b
    pts = []
    for i in range(25):
        t = sweep * pi * i / 24
        pts.append((a * math.sin(t), yc + b * math.cos(t), zz - 0.028 * (1 - math.cos(t)) / 2))
    rr = [0.0064 - 0.0014 * (i / 24) for i in range(25)]
    ribs.add(loft(pts, rr, seg=8, wdir=(0, 0, 1)))
# clavicle, scapula
ribs.add(tube([(0.012, -0.034, 1.228), (0.058, -0.030, 1.232), (0.100, -0.004, 1.228)], 0.0055, n=10))
ribs.add(ellipsoid((0.062, 0.036, 1.180), (0.028, 0.006, 0.038), 14, 8, tilt_y=0.25))
sk.merge(ribs)
sk.merge(ribs.mirrored())
sk.add(loft([(0, -0.044, 1.236), (0, -0.056, 1.20), (0, -0.060, 1.15), (0, -0.056, 1.108)],
            [(0.012, 0.005), (0.011, 0.005), (0.010, 0.005), (0.007, 0.004)], seg=10))

# pelvis: two wide wings, sacrum, and the two rings underneath
pel = Geo()
pel.add(ellipsoid((0.058, 0.012, 0.906), (0.046, 0.016, 0.040), 22, 12, tilt_y=-0.38))
ring = [(0.030 + 0.020 * math.cos(a), 0.0, 0.846 + 0.016 * math.sin(a)) for a in [2 * pi * i / 20 for i in range(21)]]
pel.add(loft(ring, [0.0062] * 21, seg=8, wdir=(0, 1, 0), cap=False))
pel.add(tube([(0.004, 0.0, 0.852), (0.014, 0.0, 0.868), (0.030, 0.004, 0.882)], 0.0065, n=8))
sk.merge(pel)
sk.merge(pel.mirrored())
sk.add(ellipsoid((0, 0.030, 0.905), (0.020, 0.012, 0.034), 14, 8))

limb = Geo()
# arm
limb.add(sphere(SH, 0.0160))
limb.add(bone(SH, EL, 0.0080, 0.0130))
limb.add(sphere(EL, 0.0120))
for o in (-0.0085, 0.0085):   # radius + ulna, side by side as seen from the front
    limb.add(bone(EL + PERP * o, WR + PERP * o * 0.75, 0.0042, 0.0066, seg=8))
limb.add(ellipsoid(WR + ARM_DIR * 0.010, (0.012, 0.008, 0.010), 10, 6))
for o, ln, fan_a in FINGERS:
    a = WR + ARM_DIR * 0.018 + PERP * o * 0.5
    k = KNUCKLE + PERP * o
    d = finger_dir(fan_a)
    limb.add(tube([a, k], [0.0032, 0.0032], seg=6))
    limb.add(tube([k, k + d * (ln - 0.010)], [0.0032, 0.0022], seg=6))
    limb.add(sphere(k, 0.0040, 8, 5))
    limb.add(sphere(k + d * ln * 0.45, 0.0033, 8, 5))
limb.add(tube([WR + ARM_DIR * 0.008 - PERP * 0.008, THUMB_A + THUMB_D * 0.006, THUMB_A + THUMB_D * 0.030],
              [0.0034, 0.0034, 0.0024], seg=6))
limb.add(sphere(THUMB_A + THUMB_D * 0.006, 0.0040, 8, 5))
# leg
HIP, KN, AN = Vector((0.080, 0.006, 0.868)), Vector((0.046, -0.004, 0.552)), Vector((0.036, 0.006, 0.172))
limb.add(sphere(HIP, 0.0190))
limb.add(bone(HIP, KN + Vector((0.001, 0, 0.014)), 0.0108, 0.0175))
limb.add(sphere(KN + Vector((0, -0.017, 0.0)), 0.0135))  # knee cap
limb.add(bone(KN + Vector((-0.002, 0, -0.016)), AN + Vector((-0.002, 0, 0)), 0.0090, 0.0140))
limb.add(bone(KN + Vector((0.019, 0.010, -0.030)), AN + Vector((0.012, 0.004, 0.012)), 0.0040, 0.0060, seg=8))
limb.add(ellipsoid((0.036, 0.002, 0.136), (0.014, 0.015, 0.020), 12, 8))
for dx in (-0.016, -0.008, 0.0, 0.008, 0.016):
    a = Vector((0.036 + dx * 0.40, -0.006, 0.114))
    m_ = Vector((0.036 + dx * 0.80, -0.022, 0.060))
    b = Vector((0.036 + dx * 0.85, -0.034, 0.016))
    limb.add(tube([a, m_], [0.0036, 0.0031], seg=6))
    limb.add(tube([m_, b], [0.0031, 0.0023], seg=6))
    limb.add(sphere(m_, 0.0040, 8, 5))
sk.merge(limb)
sk.merge(limb.mirrored())
SKEL = sk.to_obj("Skeleton", [M_BONE], coll)

orb = Geo()
orb.add(sphere((0, -0.040, 1.172), 0.034, 32, 20))
ORB = orb.to_obj("HeartOrb", [M_ORB], coll)

# --------------------------------------------------------------------------
# HAIR: scalp cap with centre parting + core mass + wide wavy ribbons
# --------------------------------------------------------------------------
CAP_C, CAP_R = Vector((0, -0.012, 1.493)), (0.111, 0.123, 0.124)


def hairline(x):
    """Height of the hairline at |x| on the forehead (curtain from the centre parting)."""
    return 1.538 - 0.062 * (abs(x) / 0.085) ** 2.2


def cap_pt(th, z_, lift=0.003):
    s = math.sqrt(max(0.0, 1 - ((z_ - CAP_C.z) / CAP_R[2]) ** 2))
    return Vector(((CAP_R[0] + lift) * s * math.sin(th), CAP_C.y + (CAP_R[1] + lift) * s * math.cos(th), z_))


def cap_front(x, z_, lift=0.004):
    k = max(0.0, 1 - (x / (CAP_R[0] + lift)) ** 2 - ((z_ - CAP_C.z) / (CAP_R[2] + lift)) ** 2)
    return Vector((x, CAP_C.y - (CAP_R[1] + lift) * math.sqrt(k), z_))


cap = Geo()


def cap_point(th, e):
    return Vector((CAP_R[0] * math.cos(e) * math.sin(th), CAP_C.y + CAP_R[1] * math.cos(e) * math.cos(th),
                   CAP_C.z + CAP_R[2] * math.sin(e)))


def in_face(pt):
    return pt.y < -0.030 and pt.z < hairline(pt.x)


NTH, NROW = 120, 30
cv, cf, cuv = [cap_point(0, pi / 2)], [], []
CAP_U = 8.0
for j in range(NTH):
    th = 2 * pi * j / NTH
    lo, hi = deg(-23 - 37 * max(0.0, math.cos(th))), deg(89)   # sides stop at the ears, back goes to the nape
    if any(in_face(cap_point(th, lerp(hi, lo, k / 60))) for k in range(61)):
        for _ in range(30):          # elevation where this column meets the hairline
            mid = (lo + hi) / 2
            if any(in_face(cap_point(th, lerp(hi, mid, k / 30))) for k in range(31)):
                lo = mid
            else:
                hi = mid
        e_min = hi
    else:
        e_min = lo
    for i in range(1, NROW + 1):
        cv.append(cap_point(th, lerp(pi / 2, e_min, i / NROW)))
for j in range(NTH):
    j2 = (j + 1) % NTH
    u0, u1 = CAP_U * j / NTH, CAP_U * (j + 1) / NTH
    cf.append((0, 1 + j * NROW, 1 + j2 * NROW))
    cuv.append([((u0 + u1) / 2, 0.0), (u0, 1 / NROW), (u1, 1 / NROW)])
    for i in range(NROW - 1):
        cf.append((1 + j * NROW + i, 1 + j * NROW + i + 1, 1 + j2 * NROW + i + 1, 1 + j2 * NROW + i))
        cuv.append([(u0, (i + 1) / NROW), (u0, (i + 2) / NROW), (u1, (i + 2) / NROW), (u1, (i + 1) / NROW)])
cap.add((cv, cf), 1, cuv)
core_rings = [  # z, rx, ry, front-edge y (stays behind the back)
    (1.440, 0.085, 0.040, 0.082), (1.320, 0.150, 0.090, 0.048), (1.200, 0.200, 0.125, 0.070),
    (1.080, 0.235, 0.150, 0.074), (0.970, 0.235, 0.150, 0.078), (0.880, 0.170, 0.110, 0.088),
    (0.830, 0.080, 0.060, 0.100),
]
cap.add(loft([(0, fy + ry, z) for z, rx, ry, fy in core_rings], [(rx, ry) for z, rx, ry, fy in core_rings], seg=36), 1,
        loft_fuv(len(core_rings), 36, u_scale=6.0))
HAIR_BASE = cap.to_obj("Hair_Base", [M_HAIR_D, M_HAIR_M, M_HAIR_L], coll)

locks = Geo()


def make_lock(th_e, r_scale, z_tip, mat, curl=0.045, width=1.0, wave=1.0, y_shift=0.0, head_pts=None, turns=None):
    """A flat wavy ribbon: from the parting, over the scalp, down the back, ending in a curl."""
    cy = 0.10 + y_shift
    custom_head = head_pts is not None
    R5 = (0.330 + 0.075 * math.cos(th_e)) * r_scale
    radial = Vector((math.sin(th_e), math.cos(th_e), 0))
    tang = Vector((math.cos(th_e), -math.sin(th_e), 0))
    if head_pts is None:
        th_r = max(-deg(92), min(deg(92), th_e * 1.1))
        y_root = lerp(0.050, -0.060, abs(th_r) / deg(92))
        z_root = CAP_C.z + CAP_R[2] * math.sqrt(max(0.0, 1 - ((y_root - CAP_C.y) / CAP_R[1]) ** 2)) + 0.003
        th_m = lerp(th_r, th_e, 0.6)
        head_pts = [
            Vector((0.006 * (1 if th_e >= 0 else -1), y_root, z_root)),
            cap_pt(th_r, 1.575), cap_pt(th_r, 1.490),
            Vector((0.168 * math.sin(th_m), 0.040 + 0.150 * math.cos(th_m), 1.370)),
        ]
    z0 = head_pts[-1].z

    def ring(R, z_, c=cy):
        return Vector((R * math.sin(th_e), c + R * math.cos(th_e), z_))

    P = list(head_pts) + [ring(R5 * 0.64, lerp(z0, z_tip, 0.34), cy - 0.02), ring(R5 * 0.89, lerp(z0, z_tip, 0.69)),
                          ring(R5, z_tip)]
    n = 48
    pts = catmull(P, n)
    ph1, ph2 = random.uniform(0, 2 * pi), random.uniform(0, 2 * pi)
    cyc = random.uniform(2.2, 3.1) * (1.60 - z_tip) / 0.85
    path, radii, wd = [], [], []
    for i, p in enumerate(pts):
        s = i / n
        env = max(0.0, (s - 0.30) / 0.70) ** 0.8
        p = p + tang * 0.062 * wave * env * math.sin(2 * pi * cyc * s + ph1)
        p = p + radial * 0.034 * wave * env * math.sin(2 * pi * cyc * s * 0.8 + ph2)
        path.append(p)
        g = min(1.0, max(0.0, (s - 0.20) / 0.30))
        w = lerp(0.017, 0.052, g) * (lerp(1.0, width, g))
        if custom_head:
            w = lerp(0.020, 0.052 * width, min(1.0, max(0.0, (s - 0.45) / 0.25)))
        t = lerp(0.007, 0.013, g)
        if s > 0.8:
            w *= lerp(1.0, 0.75, (s - 0.8) / 0.2)
        radii.append((w, t))
    # width direction: lies in the hair surface (perpendicular to the outward normal)
    for i, p in enumerate(path):
        tdir = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
        a = min(1.0, max(0.0, (1.42 - p.z) / 0.15))
        nrm = (p - HEAD_C).normalized().lerp(radial, a).normalized()
        w = tdir.cross(nrm)
        wd.append(w.normalized() if w.length > 1e-5 else tang.copy())
    if curl > 0:
        tip = path[-1]
        c = tip + radial * curl
        turns = turns or random.uniform(1.25, 1.6)
        m = 30
        w0, t0 = radii[-1]
        wl = wd[-1]
        for j in range(1, m + 1):
            q = j / m
            ph = pi + 2 * pi * turns * q
            r = curl * (1 - 0.74 * q)
            path.append(c + r * (math.cos(ph) * radial + math.sin(ph) * Vector((0, 0, 1))))
            radii.append((w0 * (1 - 0.72 * q), t0 * (1 - 0.6 * q)))
            wd.append(wl)
    locks.add(loft(path, radii, seg=12, wdir=wd), mat, loft_fuv(len(path), 12))


def lock_set(count, spread, r_rng, z_rng, mat_fn, curl_rng, width, y_shift=0.0, jitter=3.0):
    for i in range(count):
        th = deg(lerp(-spread, spread, i / (count - 1)) + random.uniform(-jitter, jitter))
        side_lock = abs(th) > deg(40)
        make_lock(th, random.uniform(*r_rng), random.uniform(*z_rng), mat_fn(i),
                  curl=random.uniform(*curl_rng) * (1.0 if side_lock else 0.55),
                  turns=None if side_lock else random.uniform(0.55, 0.8), width=width, y_shift=y_shift)


lock_set(15, 80, (0.72, 0.84), (0.84, 1.00), lambda i: 0, (0.025, 0.040), 1.2, jitter=4)          # inner, dark
lock_set(21, 88, (0.95, 1.05), (0.76, 0.93), lambda i: 1 if i % 3 else 0, (0.038, 0.055), 1.05)   # main, long
lock_set(9, 72, (0.93, 1.01), (0.86, 1.02), lambda i: 2, (0.030, 0.045), 1.0, y_shift=0.012, jitter=5)   # lilac
for sgn in (-1, 1):   # the two curtain locks that follow the hairline and frame the face
    hp = [cap_front(sgn * 0.008, 1.568), cap_front(sgn * 0.044, 1.548), cap_front(sgn * 0.080, 1.500),
          cap_front(sgn * 0.100, 1.452), Vector((sgn * 0.116, -0.024, 1.405)), Vector((sgn * 0.128, 0.006, 1.350)),
          Vector((sgn * 0.160, 0.045, 1.270))]
    make_lock(sgn * deg(84), 0.98, 0.88, 1, curl=0.045, width=0.9, head_pts=hp)
HAIR_LOCKS = locks.to_obj("Hair_Locks", [M_HAIR_D, M_HAIR_M, M_HAIR_L], coll)

# --------------------------------------------------------------------------
# FACE: closed eyes with lashes, brows, smile, blush, cheek diamond (projected on the head)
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


EYE_Z, EYE_X, EYE_HW, EYE_SAG = 1.437, 0.058, 0.029, 0.0095
for sgn in (-1, 1):
    arc = []
    for i in range(21):
        t = -1 + 2 * i / 20
        arc.append((sgn * (EYE_X + EYE_HW * t), EYE_Z - EYE_SAG * (1 - t * t)))
    strip(arc, [0.0042 * (1 - 0.6 * abs(-1 + 2 * i / 20) ** 2) for i in range(21)], 0)
    # lashes hang from the lid, longer toward the outer corner
    for t, ang, ln in ((-0.35, -100, 0.0050), (0.0, -92, 0.0060), (0.3, -80, 0.0070), (0.55, -66, 0.0082),
                       (0.78, -50, 0.0095), (0.96, -30, 0.0105)):
        x0 = EYE_X + EYE_HW * t
        z0 = EYE_Z - EYE_SAG * (1 - t * t)
        dx, dz = math.cos(deg(ang)), math.sin(deg(ang))
        strip([(sgn * x0, z0), (sgn * (x0 + dx * ln * 0.5), z0 + dz * ln * 0.5),
               (sgn * (x0 + dx * ln), z0 + dz * ln)], [0.0026, 0.0017, 0.0004], 0)
    brow = [(sgn * (0.056 + 0.021 * t), 1.497 + 0.004 * (1 - t * t) - 0.002 * t) for t in [-1 + 2 * i / 10 for i in range(11)]]
    strip(brow, [0.0022 * (1 - 0.5 * abs(-1 + 2 * i / 10)) for i in range(11)], 4)
    fan(sgn * 0.058, 1.404, [(sgn * 0.058 + 0.024 * math.cos(a * pi / 12), 1.404 + 0.015 * math.sin(a * pi / 12))
                             for a in range(24)], 2, 0.0010)
smile = [(0.0165 * t, 1.388 - 0.0055 * (1 - t * t)) for t in [-1 + 2 * i / 14 for i in range(15)]]
strip(smile, [0.0026 * (1 - 0.55 * abs(-1 + 2 * i / 14) ** 2) for i in range(15)], 1)
star = []
for i in range(8):   # tall diamond with slightly pinched sides
    a = pi / 2 + i * pi / 4
    r = (0.0150 if i % 4 == 0 else 0.0090) if i % 2 == 0 else 0.0052
    star.append((0.064 + r * math.cos(a), 1.401 + r * math.sin(a)))
fan(0.064, 1.401, star, 3, 0.0024)
FACE = face.to_obj("Face_Features", [M_LASH, M_LIP, M_BLUSH, M_SPARK, M_BROW], coll, smooth=False, fix_normals=False)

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
bg.inputs[0].default_value = (*lin((0.93, 0.86, 0.94)), 1.0)
lp = world.node_tree.nodes.new("ShaderNodeLightPath")
mrw = world.node_tree.nodes.new("ShaderNodeMapRange")
mrw.inputs["To Min"].default_value = 0.50      # strength as a light
mrw.inputs["To Max"].default_value = 1.00      # strength seen by the camera
world.node_tree.links.new(lp.outputs["Is Camera Ray"], mrw.inputs["Value"])
world.node_tree.links.new(mrw.outputs["Result"], bg.inputs[1])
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
    "face": add_cam("Cam_Face", (0, -6, 1.44), 0),
}
CAMS["face"].data.ortho_scale = 0.62
for c in ("front", "side", "back", "three_quarter"):
    CAMS[c].data.ortho_scale = 1.80
    CAMS[c].location.z = 0.82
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

if bpy.app.version >= (5, 0, 0):
    GLOW_OK = True
else:   # Blender 4.x compositor: node tree lives on the scene, glare settings are node properties
    GLOW_OK = False
    try:
        scene.use_nodes = True
        nt_ = scene.node_tree
        nt_.nodes.clear()
        rl = nt_.nodes.new("CompositorNodeRLayers")
        gl = nt_.nodes.new("CompositorNodeGlare")
        co = nt_.nodes.new("CompositorNodeComposite")
        try:
            gl.glare_type = "BLOOM"
        except Exception:
            gl.glare_type = "FOG_GLOW"
        gl.threshold = 1.0
        gl.size = 6
        gl.mix = -0.86
        nt_.links.new(rl.outputs["Image"], gl.inputs["Image"])
        nt_.links.new(gl.outputs[0], co.inputs[0])
    except Exception as e:  # noqa
        print("glow setup (4.x) skipped:", e)
try:
    if not GLOW_OK:
        raise RuntimeError("using the Blender 4.x compositor setup")
    tree = bpy.data.node_groups.new("Glow", "CompositorNodeTree")
    tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    rl = tree.nodes.new("CompositorNodeRLayers")
    gl = tree.nodes.new("CompositorNodeGlare")
    go = tree.nodes.new("NodeGroupOutput")
    gl.inputs["Type"].default_value = "Bloom"
    gl.inputs["Threshold"].default_value = 0.85
    gl.inputs["Strength"].default_value = 0.30
    gl.inputs["Size"].default_value = 0.35
    tree.links.new(rl.outputs["Image"], gl.inputs["Image"])
    tree.links.new(gl.outputs[0], go.inputs[0])
    scene.compositing_node_group = tree
    scene.render.compositor_device = "CPU"
except Exception as e:  # noqa
    print("glow setup skipped:", e)

bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND, compress=True)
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
