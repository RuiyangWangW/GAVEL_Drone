"""Bake Rocketbox animations into compact skinning data for the person's activities (see assets/SOURCES.md).

Writes, next to this file:
- skin.npz: the avatar's rest vertices (world, z up), its four strongest bone weights per vertex, its triangles,
  and `reference`: the bone skin matrices of the pose assets/human.glb was built from (m_idle_neutral_01
  frame 1 with build_human.py's normalisation), so the runtime can map human.glb's vertices to these.
- <activity>.npz: one 3x4 skin matrix per bone per frame (the activity's normalisation folded in: the person
  faces +x, the frame-0 pelvis is above the origin, the frame-0 soles are at z = 0, height scale 0.9304), the
  frame rate, and per frame the head top, head, chest and pelvis in that frame. Seated activities also store
  the height the buttocks rest at and how far the back is behind the pelvis.

Run with Blender as a Python module (bpy 4.5.4):
    python -I build_activities.py ROCKETBOX_DIR [ACTIVITY ...]
where ROCKETBOX_DIR holds Male_Adult_06/Export/Male_Adult_06.fbx and Animations/<clip>.max.fbx. With activity
names it bakes only those (skin.npz is always written).
"""
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = sys.argv[1]
OUT = os.path.dirname(os.path.abspath(__file__))
AVATAR = os.path.join(ROOT, "Male_Adult_06", "Export", "Male_Adult_06.fbx")
FPS = 15                  # frames kept per second of animation (the clips are 30 fps)
SCALE = 0.9304            # build_human.py: the standing avatar scaled to 1.70 m
LEG_RATIO = 1.0093        # avatar / animation skeleton pelvis-to-foot length, from the standing idle clip
BONES = 4                 # strongest bone weights kept per vertex
# activity -> (clip, seated, arm clip). With an arm clip the body holds the clip's first frame and the right arm
# (the clavicle and the bones below it) plays the arm clip, turned to the body's facing.
ACTIVITIES = {
    "wave": ("m_wave_01", False, None),
    "dance": ("m_dancing_cool", False, None),
    "cheer": ("m_cheer_01", False, None),
    "clap": ("m_claphands_01", False, None),
    "stretch": ("m_idle_stretch_arms_01", False, None),
    "phone": ("m_cell_phone_talk_01", False, None),
    "talk": ("m_gestic_talk_excited_01", False, None),
    "sit": ("m_sit_chair_idle_look_around", True, None),
    "sit_wave": ("m_sit_chair_idle_look_around", True, "m_wave_01"),
}
RIGHT_ARM = ("Bip01 R Clavicle", "Bip01 R UpperArm", "Bip01 R Forearm", "Bip01 R Hand", "Bip01 R Finger")


def import_clip(clip):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.fbx(filepath=os.path.join(ROOT, "Animations", clip + ".max.fbx"))
    anim = next(o for o in bpy.data.objects if o not in before and o.type == "ARMATURE")
    act = anim.animation_data.action
    return anim, (int(act.frame_range[0]), int(act.frame_range[1]))


def load(clip, arm_clip=None):
    """The avatar retargeted to a clip: world rotations of every bone and the pelvis position (scaled)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.fbx(filepath=AVATAR)
    arm = next(o for o in bpy.data.objects if o.type == "ARMATURE")
    mesh = next(o for o in bpy.data.objects if o.type == "MESH")
    anim, frames = import_clip(clip)
    source = anim
    if arm_clip:
        bpy.context.scene.frame_set(frames[0])
        yaw = facing_yaw(anim)
        anim.animation_data.action = None              # the body keeps the first frame's pose
        source, frames = import_clip(arm_clip)
        bpy.context.scene.frame_set(frames[0])
        source.matrix_world = Matrix.Rotation(yaw - facing_yaw(source), 4, "Z") @ source.matrix_world
    for pb in arm.pose.bones:
        if pb.name in anim.pose.bones:
            c = pb.constraints.new("COPY_ROTATION")
            c.target, c.subtarget = (source if pb.name.startswith(RIGHT_ARM) else anim), pb.name
            c.target_space = c.owner_space = "WORLD"
            c.mix_mode = "REPLACE"
    holder = bpy.data.objects.new("pelvis_target", None)
    bpy.context.collection.objects.link(holder)
    c = arm.pose.bones["Bip01 Pelvis"].constraints.new("COPY_LOCATION")
    c.target = holder
    c.target_space = c.owner_space = "WORLD"
    return arm, mesh, anim, holder, frames


def set_frame(arm, anim, holder, f):
    bpy.context.scene.frame_set(f)
    holder.location = (anim.matrix_world @ anim.pose.bones["Bip01 Pelvis"].head) * LEG_RATIO
    bpy.context.view_layer.update()


def skin_matrices(arm, names):
    """World-space skin matrix per bone: arm.mw @ pose @ bind^-1 @ arm.mw^-1."""
    mw, mwi = arm.matrix_world, arm.matrix_world.inverted()
    return [mw @ arm.pose.bones[n].matrix @ arm.data.bones[n].matrix_local.inverted() @ mwi for n in names]


def evaluated(mesh):
    dg = bpy.context.evaluated_depsgraph_get()
    ev = mesh.evaluated_get(dg)
    me = ev.to_mesh()
    v = np.array([mesh.matrix_world @ x.co for x in me.vertices])
    ev.to_mesh_clear()
    return v


def bone(arm, n):
    return arm.matrix_world @ arm.pose.bones[n].head


def facing_yaw(arm):
    """build_human.py's facing: hips, shoulders and nose, snapped to a quarter turn within 5 deg."""
    up = Vector((0, 0, 1))
    h = lambda v: Vector((v.x, v.y, 0)).normalized()
    fwd = (h(bone(arm, "Bip01 L Thigh") - bone(arm, "Bip01 R Thigh")).cross(up)
           + h(bone(arm, "Bip01 L UpperArm") - bone(arm, "Bip01 R UpperArm")).cross(up)
           + h(bone(arm, "Bip01 MNose") - bone(arm, "Bip01 Head"))).normalized()
    yaw = math.atan2(fwd.y, fwd.x)
    snap = round(yaw / (math.pi / 2)) * (math.pi / 2)
    return snap if abs(yaw - snap) < math.radians(5) else yaw


def as_np(mats, norm):
    return np.array([[list(r) for r in (norm @ m)][:3] for m in mats], np.float32)


# --- the avatar: rest mesh, weights, triangles, and human.glb's reference pose ------------------------------
arm, mesh, anim, holder, (f0, f1) = load("m_idle_neutral_01")
names = [b.name for b in arm.data.bones]
me = mesh.data
rest = np.array([mesh.matrix_world @ v.co for v in me.vertices], np.float32)
group_bone = {g.index: names.index(g.name) for g in mesh.vertex_groups if g.name in names}
idx = np.zeros((len(me.vertices), BONES), np.int16)
wts = np.zeros((len(me.vertices), BONES), np.float32)
for v in me.vertices:
    gw = sorted(((g.weight, group_bone[g.group]) for g in v.groups if g.group in group_bone and g.weight > 0), reverse=True)[:BONES]
    total = sum(w for w, _ in gw)
    for k, (w, b) in enumerate(gw):
        idx[v.index, k], wts[v.index, k] = b, w / total
me.calc_loop_triangles()
faces = np.array([t.vertices[:] for t in me.loop_triangles], np.int32)
# human.glb: frame 1, facing +x, scaled to 1.70 m, the soles' centre at the origin (build_human.py)
set_frame(arm, anim, holder, f0)
yaw = facing_yaw(arm)
v = evaluated(mesh) @ np.array(Matrix.Rotation(-yaw, 3, "Z")).T
s = 1.70 / np.ptp(v[:, 2])
v *= s
soles = v[v[:, 2] < v[:, 2].min() + 0.03]
centre = ((soles[:, 0].min() + soles[:, 0].max()) / 2, (soles[:, 1].min() + soles[:, 1].max()) / 2, v[:, 2].min())
ref_norm = Matrix.Translation(Vector(centre) * -1) @ Matrix.Scale(s, 4) @ Matrix.Rotation(-yaw, 4, "Z")
reference = as_np(skin_matrices(arm, names), ref_norm)
np.savez_compressed(os.path.join(OUT, "skin.npz"), rest=rest, bone_index=idx, bone_weight=wts, faces=faces,
                    reference=reference, bones=np.array(names))
print(f"skin.npz: {len(rest)} vertices, {len(faces)} triangles, {len(names)} bones, reference scale {s:.4f}")


def lbs(mats):
    """Linear blend skinning of the rest vertices with (B, 3, 4) matrices."""
    m = mats[idx]                                            # (V, 4, 3, 4)
    p = np.einsum("vkij,vj->vki", m[..., :3], rest) + m[..., 3]
    return (p * wts[..., None]).sum(1)


head_group = [i for i, n in enumerate(names) if "Head" in n or "Ponytail" in n or "Hair" in n]
head_vertices = np.isin(idx[:, 0], head_group)


# --- activities ----------------------------------------------------------------------------------------------
for activity, (clip, seated, arm_clip) in ACTIVITIES.items():
    if sys.argv[2:] and activity not in sys.argv[2:]:
        continue
    arm, mesh, anim, holder, (f0, f1) = load(clip, arm_clip)
    frames = list(range(f0, f1, round(bpy.context.scene.render.fps / FPS)))   # the clips loop: the last frame repeats the first
    set_frame(arm, anim, holder, f0)
    yaw = facing_yaw(arm)
    pel = bone(arm, "Bip01 Pelvis")
    v0 = evaluated(mesh)
    norm = Matrix.Scale(SCALE, 4) @ Matrix.Rotation(-yaw, 4, "Z") @ Matrix.Translation((-pel.x, -pel.y, -v0[:, 2].min()))
    skins, points, err = [], [], 0.0
    for n, f in enumerate(frames):
        set_frame(arm, anim, holder, f)
        mats = as_np(skin_matrices(arm, names), norm)
        skins.append(mats)
        pts = lbs(mats)
        if n % 25 == 0:                      # the skinning reproduces Blender's armature deformation
            blender = (np.array(norm) @ np.column_stack([evaluated(mesh), np.ones(len(rest))]).T).T[:, :3]
            err = max(err, float(np.abs(pts - blender).max()))
        b = lambda name: np.array(norm @ bone(arm, name))
        points.append([pts[head_vertices, 2].max(), *b("Bip01 Head"), *b("Bip01 Spine2"), *b("Bip01 Pelvis")])
    points = np.array(points, np.float32)
    extra = {}
    if seated:
        pts = lbs(skins[0])
        hips = pts[(np.abs(pts[:, 0]) < 0.12) & (np.abs(pts[:, 1]) < 0.15) & (pts[:, 2] < points[0, 9])]
        torso = pts[(np.abs(pts[:, 1]) < 0.15) & (pts[:, 2] > points[0, 9]) & (pts[:, 2] < points[0, 6])]
        extra = {"seat_height": float(hips[:, 2].min()), "back_offset": float(-torso[:, 0].min())}
    np.savez_compressed(os.path.join(OUT, activity + ".npz"), skin=np.array(skins), fps=np.float32(FPS * 1.0),
                        head_top=points[:, 0], head=points[:, 1:4], chest=points[:, 4:7], pelvis=points[:, 7:10],
                        clip=np.array(clip + (f" + {arm_clip} (right arm)" if arm_clip else "")), seated=np.bool_(seated), **{k: np.float32(v) for k, v in extra.items()})
    lo, hi = points[:, 0].min(), points[:, 0].max()
    print(f"{activity}.npz: {clip}, {len(frames)} frames ({len(frames) / FPS:.1f} s), head top {lo:.2f}-{hi:.2f} m, "
          f"skinning error {err * 1000:.2f} mm" + (f", seat {extra['seat_height']:.3f} m, back {extra['back_offset']:.3f} m" if seated else ""))
