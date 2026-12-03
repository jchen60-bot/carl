"""Rig the spirit girl built by build_character.py.

Run after build_character.py, with a Python that has `bpy`:
    python rig_character.py [--no-render]

Reads spirit_girl.blend and writes:
    spirit_girl_rigged.blend   armature + skinned meshes + "Idle_Float" action
    spirit_girl_rigged.glb     same, for game engines (skin + animation)
    renders/pose_test_*.png    a test pose to check the deformation

Joint positions mirror the constants in build_character.py (metres, faces -Y, +X is her left).
"""
import math
import os
import sys

import bpy
import bmesh
from mathutils import Matrix, Vector, kdtree

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "spirit_girl.blend")
OUT_BLEND = os.path.join(HERE, "spirit_girl_rigged.blend")
OUT_GLB = os.path.join(HERE, "spirit_girl_rigged.glb")
RENDER_DIR = os.path.join(HERE, "renders")
DO_RENDER = "--no-render" not in sys.argv
pi = math.pi


def deg(d):
    return d * pi / 180


bpy.ops.wm.open_mainfile(filepath=SRC)
scene = bpy.context.scene
coll = bpy.data.collections["SpiritGirl"]
BODY = bpy.data.objects["Body"]
SKEL = bpy.data.objects["Skeleton"]
ORB = bpy.data.objects["HeartOrb"]
FACE = bpy.data.objects["Face_Features"]
HAIR_BASE = bpy.data.objects["Hair_Base"]
HAIR_LOCKS = bpy.data.objects["Hair_Locks"]

# --------------------------------------------------------------------------
# joint positions (right = +X side as built, named .L because +X is her left)
# --------------------------------------------------------------------------
V = Vector
SH, EL, WR = V((0.112, 0, 1.228)), V((0.240, 0.0, 1.000)), V((0.334, -0.010, 0.826))
ARM_DIR = V((0.677, 0, -0.736))
PERP = V((0.736, 0, 0.677))
KNUCKLE = WR + ARM_DIR * 0.050
FINGERS = [("Index", -0.0170, 0.042, -11), ("Middle", -0.0057, 0.048, -3.5), ("Ring", 0.0057, 0.044, 4),
           ("Pinky", 0.0170, 0.034, 12)]
THUMB_A = WR + ARM_DIR * 0.014 - PERP * 0.016
THUMB_D = (ARM_DIR * 0.74 - PERP * 0.67).normalized()
HIP, KN, AN = V((0.080, 0.006, 0.868)), V((0.037, -0.004, 0.552)), V((0.027, 0.006, 0.172))
BALL, TOE = V((0.027, -0.024, 0.060)), V((0.027, -0.038, 0.004))


def finger_dir(a):
    return (ARM_DIR * math.cos(deg(a)) + PERP * math.sin(deg(a))).normalized()


# bone: name -> (head, tail, parent, deform)
B = {}


def bone(name, head, tail, parent=None, deform=True):
    B[name] = (V(head), V(tail), parent, deform)


bone("Root", (0, 0, 0), (0, 0.25, 0), None, False)
bone("Hips", (0, 0.020, 0.870), (0, 0.025, 0.955), "Root")
bone("Spine", (0, 0.025, 0.955), (0, 0.020, 1.060), "Hips")
bone("Spine1", (0, 0.020, 1.060), (0, 0.022, 1.160), "Spine")
bone("Chest", (0, 0.022, 1.160), (0, 0.006, 1.255), "Spine1")
bone("Neck", (0, 0.006, 1.255), (0, -0.010, 1.375), "Chest")
bone("Head", (0, -0.010, 1.375), (0, -0.020, 1.610), "Neck")
SIDE = []  # .L bones, mirrored to .R
SIDE.append(("Shoulder", (0.020, 0.0, 1.235), SH, "Chest"))
SIDE.append(("UpperArm", SH, EL, "Shoulder"))
SIDE.append(("ForeArm", EL, WR, "UpperArm"))
SIDE.append(("Hand", WR, KNUCKLE, "ForeArm"))
for nm, o, ln, a in FINGERS:
    k = KNUCKLE + PERP * o
    d = finger_dir(a)
    SIDE.append((nm + "1", k, k + d * ln * 0.5, "Hand"))
    SIDE.append((nm + "2", k + d * ln * 0.5, k + d * ln, nm + "1"))
SIDE.append(("Thumb1", THUMB_A, THUMB_A + THUMB_D * 0.020, "Hand"))
SIDE.append(("Thumb2", THUMB_A + THUMB_D * 0.020, THUMB_A + THUMB_D * 0.040, "Thumb1"))
SIDE.append(("Thigh", HIP, KN, "Hips"))
SIDE.append(("Shin", KN, AN, "Thigh"))
SIDE.append(("Foot", AN, BALL, "Shin"))
SIDE.append(("Toe", BALL, TOE, "Foot"))
for nm, h, t, par in SIDE:
    pl = par + ".L" if par not in ("Chest", "Hips") else par
    pr = par + ".R" if par not in ("Chest", "Hips") else par
    bone(nm + ".L", h, t, pl)
    bone(nm + ".R", V(h) * V((-1, 1, 1)), V(t) * V((-1, 1, 1)), pr)

# hair: chains hanging down the back, fanned like the locks (radial = (sin th, cos th))
HAIR_CHAINS = []
HAIR_ANGLES = (-84, -60, -36, -12, 12, 36, 60, 84)
HAIR_Z = [1.380, 1.250, 1.110, 0.980, 0.850]
for i, th_deg in enumerate(HAIR_ANGLES):
    th = deg(th_deg)
    rad = V((math.sin(th), math.cos(th), 0))
    R = [0.150, 0.190, 0.250, 0.300, 0.330]
    Z = [1.380, 1.250, 1.110, 0.980, 0.850]
    pts = [V((0, 0.06, 0)) * (k > 0) + rad * R[k] + V((0, 0.03, Z[k])) for k in range(5)]
    names = []
    for k in range(4):
        nm = "Hair%d_%d" % (i, k + 1)
        bone(nm, pts[k], pts[k + 1], "Head" if k == 0 else names[-1])
        names.append(nm)
    HAIR_CHAINS.append(names)

# --------------------------------------------------------------------------
# armature
# --------------------------------------------------------------------------
arm_data = bpy.data.armatures.new("SpiritGirl_Rig")
arm_data.display_type = "STICK"
ARM = bpy.data.objects.new("SpiritGirl_Rig", arm_data)
coll.objects.link(ARM)
ARM.show_in_front = True
bpy.context.view_layer.objects.active = ARM
for o in bpy.context.view_layer.objects:
    o.select_set(False)
ARM.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
eb = arm_data.edit_bones
for name, (h, t, par, deform) in B.items():
    e = eb.new(name)
    e.head, e.tail = h, t
    e.use_deform = deform
# limbs: roll so the joints bend the natural way; then parents (connected where heads meet tails)
for name in B:
    e = eb[name]
    if name.startswith(("UpperArm", "ForeArm", "Hand", "Index", "Middle", "Ring", "Pinky", "Thumb")):
        e.align_roll(V((0, -1, 0)))           # local Z faces forward: bend = rotate around X
    elif name.startswith(("Thigh", "Shin", "Foot", "Toe")):
        e.align_roll(V((0, -1, 0)))
    else:
        e.align_roll(V((0, -1, 0)) if abs(e.vector.z) > abs(e.vector.y) else V((0, 0, 1)))
for name, (h, t, par, deform) in B.items():
    if par:
        e = eb[name]
        e.parent = eb[par]
        e.use_connect = (eb[par].tail - e.head).length < 1e-5
bpy.ops.object.mode_set(mode="OBJECT")
DEFORM = [n for n, b in B.items() if b[3]]
BODY_BONES = [n for n in DEFORM if not n.startswith("Hair")]
print("bones:", len(B))


def seg_dist(p, a, b):
    ab = b - a
    t = max(0.0, min(1.0, (p - a).dot(ab) / ab.length_squared))
    return (p - (a + ab * t)).length


def bone_segs(names):
    return [(n, B[n][0], B[n][1]) for n in names]


def blend_weights(p, segs, k=3, power=4.0):
    """Smooth weights from the k nearest bone segments (inverse distance)."""
    ds = sorted(((seg_dist(p, a, b), n) for n, a, b in segs))[:k]
    if ds[0][0] < 1e-6:
        return {ds[0][1]: 1.0}
    w = {n: 1.0 / (d ** power) for d, n in ds}
    tot = sum(w.values())
    return {n: x / tot for n, x in w.items() if x / tot > 0.01}


def set_weights(ob, vert_weights):
    """vert_weights: list (per vertex) of {bone: weight}."""
    ob.vertex_groups.clear()
    groups = {}
    for vi, ws in enumerate(vert_weights):
        for n, w in ws.items():
            g = groups.get(n) or ob.vertex_groups.new(name=n)
            groups[n] = g
            g.add([vi], w, "REPLACE")


def add_armature_mod(ob):
    for m in list(ob.modifiers):
        if m.type == "ARMATURE":
            ob.modifiers.remove(m)
    m = ob.modifiers.new("Armature", "ARMATURE")
    m.object = ARM
    m.use_vertex_groups = True
    ob.parent = ARM
    ob.matrix_parent_inverse = ARM.matrix_world.inverted()


# --------------------------------------------------------------------------
# skin weights
# --------------------------------------------------------------------------
# Body: Blender's bone-heat automatic weights (hair bones switched off so they don't grab the back)
for n in B:
    arm_data.bones[n].use_deform = n in BODY_BONES
for o in bpy.context.view_layer.objects:
    o.select_set(False)
BODY.select_set(True)
ARM.select_set(True)
bpy.context.view_layer.objects.active = ARM
heat_ok = True
try:
    bpy.ops.object.parent_set(type="ARMATURE_AUTO")
except Exception as e:  # noqa
    heat_ok = False
    print("bone heat failed:", e)
empty_groups = [g.name for g in BODY.vertex_groups]
if heat_ok:
    # check every vertex got weights; fall back per vertex where heat failed
    bm_ws = [0.0] * len(BODY.data.vertices)
    for v in BODY.data.vertices:
        bm_ws[v.index] = sum(g.weight for g in v.groups)
    missing = [i for i, s in enumerate(bm_ws) if s < 1e-4]
    print("body verts without heat weights:", len(missing), "of", len(bm_ws))
    if missing:
        segs = bone_segs(BODY_BONES)
        idx = {g.name: g for g in BODY.vertex_groups}
        for vi in missing:
            for n, w in blend_weights(BODY.data.vertices[vi].co, segs).items():
                g = idx.get(n) or BODY.vertex_groups.new(name=n)
                idx[n] = g
                g.add([vi], w, "REPLACE")
else:
    segs = bone_segs(BODY_BONES)
    set_weights(BODY, [blend_weights(v.co, segs) for v in BODY.data.vertices])
    add_armature_mod(BODY)
for n in B:
    arm_data.bones[n].use_deform = B[n][3]
# head vertices follow the head rigidly (keeps the face shape and the projected face features aligned)
hg = BODY.vertex_groups.get("Head") or BODY.vertex_groups.new(name="Head")
for v in BODY.data.vertices:
    if v.co.z > 1.40:
        for g in list(v.groups):
            BODY.vertex_groups[g.group].remove([v.index])
        hg.add([v.index], 1.0, "REPLACE")

# Glowing skeleton: copy the skin's weights (nearest skin vertex) so the bones always stay inside the
# glass body. Small pieces (vertebrae, knuckles, ribs) take one averaged weight set and move rigidly.
gname = {g.index: g.name for g in BODY.vertex_groups}
body_w = [{gname[g.group]: g.weight for g in v.groups if g.weight > 1e-4} for v in BODY.data.vertices]
kd = kdtree.KDTree(len(BODY.data.vertices))
for v in BODY.data.vertices:
    kd.insert(v.co, v.index)
kd.balance()


def skin_weights_at(p, k=6):
    acc, tot = {}, 0.0
    for co, idx, d in kd.find_n(p, k):
        w = 1.0 / max(d, 1e-4) ** 2
        tot += w
        for n, x in body_w[idx].items():
            acc[n] = acc.get(n, 0.0) + x * w
    return {n: x / tot for n, x in acc.items()}


def normalized(ws, keep=4):
    top = sorted(ws.items(), key=lambda kv: -kv[1])[:keep]
    tot = sum(x for _, x in top) or 1.0
    return {n: x / tot for n, x in top if x / tot > 0.01}


me = SKEL.data
bm = bmesh.new()
bm.from_mesh(me)
bm.verts.ensure_lookup_table()
seen, islands = set(), []
for v in bm.verts:
    if v.index in seen:
        continue
    stack, isl = [v], []
    seen.add(v.index)
    while stack:
        x = stack.pop()
        isl.append(x.index)
        for e in x.link_edges:
            y = e.other_vert(x)
            if y.index not in seen:
                seen.add(y.index)
                stack.append(y)
    islands.append(isl)
bm.free()
weights = [None] * len(me.vertices)
for isl in islands:
    pts = [me.vertices[i].co for i in isl]
    lo = V((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = V((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    if (hi - lo).length < 0.10:
        acc = {}
        step = max(1, len(isl) // 40)
        for i in isl[::step]:
            for n, x in skin_weights_at(me.vertices[i].co).items():
                acc[n] = acc.get(n, 0.0) + x
        w = normalized(acc)
        for i in isl:
            weights[i] = w
    else:
        for i in isl:
            weights[i] = normalized(skin_weights_at(me.vertices[i].co))
set_weights(SKEL, weights)
add_armature_mod(SKEL)
print("skeleton islands:", len(islands))

# Heart orb -> chest; face features -> head
set_weights(ORB, [{"Chest": 1.0}] * len(ORB.data.vertices))
add_armature_mod(ORB)
set_weights(FACE, [{"Head": 1.0}] * len(FACE.data.vertices))
add_armature_mod(FACE)

# Hair: scalp follows the head; below it each ribbon follows a fixed blend of the two nearest hair chains
# (chosen once per ribbon, so ribbons never tear), and slides from bone to bone down the chain by height.
def chain_blend(th):
    a = math.degrees(th)
    if a <= HAIR_ANGLES[0]:
        return {0: 1.0}
    if a >= HAIR_ANGLES[-1]:
        return {len(HAIR_ANGLES) - 1: 1.0}
    for i in range(len(HAIR_ANGLES) - 1):
        a0, a1 = HAIR_ANGLES[i], HAIR_ANGLES[i + 1]
        if a0 <= a <= a1:
            t = (a - a0) / (a1 - a0)
            t = t * t * (3 - 2 * t)
            return {i: 1 - t, i + 1: t}


def along_chain(z):
    """Bone index weights along a chain for height z (bone centres blend linearly)."""
    centers = [(HAIR_Z[k] + HAIR_Z[k + 1]) / 2 for k in range(4)]
    if z >= centers[0]:
        return {0: 1.0}
    if z <= centers[-1]:
        return {3: 1.0}
    for k in range(3):
        if centers[k + 1] <= z <= centers[k]:
            t = (centers[k] - z) / (centers[k] - centers[k + 1])
            return {k: 1 - t, k + 1: t}


def hair_weights(p, blend):
    h = max(0.0, min(1.0, (p.z - 1.30) / 0.10))
    h = h * h * (3 - 2 * h)
    ws = {"Head": h} if h > 0 else {}
    if h < 1.0:
        for ci, cw in blend.items():
            for k, kw in along_chain(p.z).items():
                n = HAIR_CHAINS[ci][k]
                ws[n] = ws.get(n, 0.0) + (1 - h) * cw * kw
    return {n: w for n, w in ws.items() if w > 0.005}


def angle_of(p):
    return math.atan2(p.x, p.y - 0.03)


# base: cap + core mass are one smooth surface -> blend per vertex
set_weights(HAIR_BASE, [hair_weights(v.co, chain_blend(angle_of(v.co))) for v in HAIR_BASE.data.vertices])
add_armature_mod(HAIR_BASE)
# locks: one chain blend per ribbon
me = HAIR_LOCKS.data
bm = bmesh.new()
bm.from_mesh(me)
bm.verts.ensure_lookup_table()
seen, lock_isl = set(), []
for v in bm.verts:
    if v.index in seen:
        continue
    stack, isl = [v], []
    seen.add(v.index)
    while stack:
        x = stack.pop()
        isl.append(x.index)
        for e in x.link_edges:
            y = e.other_vert(x)
            if y.index not in seen:
                seen.add(y.index)
                stack.append(y)
    lock_isl.append(isl)
bm.free()
weights = [None] * len(me.vertices)
for isl in lock_isl:
    low = [me.vertices[i].co for i in isl if me.vertices[i].co.z < 1.20] or [me.vertices[i].co for i in isl]
    c = sum(low, V()) / len(low)
    blend = chain_blend(angle_of(c))
    for i in isl:
        weights[i] = hair_weights(me.vertices[i].co, blend)
set_weights(HAIR_LOCKS, weights)
add_armature_mod(HAIR_LOCKS)
print("hair ribbons:", len(lock_isl))

# --------------------------------------------------------------------------
# bone collections (for animators) and an idle "floating" loop
# --------------------------------------------------------------------------
cols = {}
for cname in ("Body", "Fingers", "Hair"):
    cols[cname] = arm_data.collections.new(cname)
for n in B:
    if n.startswith("Hair"):
        cols["Hair"].assign(arm_data.bones[n])
    elif n.startswith(("Index", "Middle", "Ring", "Pinky", "Thumb")):
        cols["Fingers"].assign(arm_data.bones[n])
    else:
        cols["Body"].assign(arm_data.bones[n])

pb = ARM.pose.bones
for p in pb:
    p.rotation_mode = "XYZ"


def key(name, frame, rot=None, loc=None):
    p = pb[name]
    if rot is not None:
        p.rotation_euler = [deg(a) for a in rot]
        p.keyframe_insert("rotation_euler", frame=frame)
    if loc is not None:
        p.location = loc
        p.keyframe_insert("location", frame=frame)


def reset_pose():
    for p in pb:
        p.rotation_euler = (0, 0, 0)
        p.location = (0, 0, 0)
        p.scale = (1, 1, 1)


ARM.animation_data_create()
act = bpy.data.actions.new("Idle_Float")
ARM.animation_data.action = act
FR = 96
for f in (1, 25, 49, 73, 97):
    ph = (f - 1) / FR * 2 * pi
    s, c = math.sin(ph), math.cos(ph)
    key("Root", f, loc=(0, 0, 0.018 * s))   # Root lies along +Y with roll 0, so its local Z is world Z: bob
    key("Head", f, rot=(3 + 2 * s, 0, 4 * c))
    key("Spine1", f, rot=(1.5 * s, 0, 0))
    for sd, sg in ((".L", 1), (".R", -1)):
        key("UpperArm" + sd, f, rot=(0, 0, sg * (4 + 3 * s)))
        key("ForeArm" + sd, f, rot=(6 + 3 * c, 0, 0))
        key("Hand" + sd, f, rot=(8 + 4 * s, 0, 0))
        key("Thigh" + sd, f, rot=(2 * s * sg, 0, 0))
        key("Shin" + sd, f, rot=(3 + 3 * c, 0, 0))
    for i, chain in enumerate(HAIR_CHAINS):
        for k, n in enumerate(chain):
            phase = ph - 0.6 * k - 0.35 * i
            key(n, f, rot=(5 * math.sin(phase) * (1 + 0.3 * k), 0, 4 * math.cos(phase) * (1 + 0.3 * k)))
try:
    for fc in (act.fcurves if hasattr(act, "fcurves") else []):
        fc.modifiers.new("CYCLES")
except Exception as e:  # noqa
    print("cycle modifier skipped:", e)
scene.frame_start, scene.frame_end = 1, FR
scene.render.fps = 24

# --------------------------------------------------------------------------
# test pose render (checks the deformation), then back to the rest pose
# --------------------------------------------------------------------------
ARM.animation_data.action = None
reset_pose()
TEST = {
    "Head": (8, 0, 15), "Neck": (4, 0, 0), "Spine1": (6, 0, -6), "Chest": (4, 0, 0),
    "UpperArm.L": (0, 0, 40), "ForeArm.L": (35, 0, 0), "Hand.L": (25, 0, 0),
    "UpperArm.R": (0, 0, -15), "ForeArm.R": (15, 0, 0),
    "Thigh.L": (-30, 0, 0), "Shin.L": (60, 0, 0), "Foot.L": (10, 0, 0),
    "Index1.L": (35, 0, 0), "Middle1.L": (40, 0, 0), "Ring1.L": (45, 0, 0), "Pinky1.L": (50, 0, 0),
    "Index2.L": (40, 0, 0), "Middle2.L": (40, 0, 0), "Ring2.L": (40, 0, 0), "Pinky2.L": (40, 0, 0),
}
for n, r in TEST.items():
    pb[n].rotation_euler = [deg(a) for a in r]
for i, chain in enumerate(HAIR_CHAINS):
    for k, n in enumerate(chain):
        pb[n].rotation_euler = (deg(-7), 0, deg(5 * math.sin(i)))
bpy.context.view_layer.update()
if DO_RENDER:
    os.makedirs(RENDER_DIR, exist_ok=True)
    scene.render.resolution_x, scene.render.resolution_y = 760, 1080
    for name in ("Cam_Front", "Cam_3Q"):
        scene.camera = bpy.data.objects[name]
        scene.render.filepath = os.path.join(RENDER_DIR, "pose_test_%s.png" % name[4:].lower())
        bpy.ops.render.render(write_still=True)
        print("rendered", scene.render.filepath)
reset_pose()
ARM.animation_data.action = act
scene.frame_set(1)
scene.camera = bpy.data.objects["Cam_Front"]

bpy.ops.wm.save_as_mainfile(filepath=OUT_BLEND)
print("saved", OUT_BLEND)

# glTF: constant alpha on the body (the facing-based alpha is Blender-only)
try:
    M_BODY = bpy.data.materials["Body_Glass"]
    bsdf = M_BODY.node_tree.nodes["Principled BSDF"]
    for l in list(bsdf.inputs["Alpha"].links):
        M_BODY.node_tree.links.remove(l)
    bsdf.inputs["Alpha"].default_value = 0.5
    bpy.ops.export_scene.gltf(filepath=OUT_GLB, export_format="GLB", export_cameras=False, export_skins=True,
                              export_animations=True)
    print("exported", OUT_GLB)
except Exception as e:  # noqa
    print("glb export failed:", e)
