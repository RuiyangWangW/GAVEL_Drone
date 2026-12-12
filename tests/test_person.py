"""The person's activities (assets/person, sim/person.py) and seat finding, without a renderer."""
import json
import math
from pathlib import Path

import numpy as np
import pytest

from camdrone.config import load_config
from camdrone.sim import person as P
from camdrone.sim.scene import seat_candidates, world_dir
from camdrone.world import World

FIX = Path(__file__).parent / "fixtures"


def test_activities_load_and_loop():
    names = P.names()
    assert {"dance", "wave", "sit"} <= set(names)
    for n in names:
        a = P.load(n)
        assert a.frames > 10 and a.fps == 15.0 and a.skin.shape[1:] == (80, 3, 4)
        assert a.frame(0.0) == 0 and a.frame(a.frames / a.fps) == 0 and a.frame(1.0 / a.fps) == 1
        if a.seated:
            assert 1.3 < a.head_top[0] < 1.5 and 0.38 < a.seat_height < 0.5 and 0.1 < a.back_offset < 0.3
        else:
            assert a.head_top[0] == pytest.approx(1.70, abs=0.01)       # the standing avatar's height


def test_skinning_reproduces_human_glb():
    """The reference pose skinned here lands on assets/human.glb's vertices (the mapping raises otherwise)."""
    gltf, _, maps = P._template()
    assert len(maps) == len(gltf["meshes"][0]["primitives"])
    v = P.skin_vertices(P._skin()["reference"])
    assert v[:, 2].min() == pytest.approx(0.0, abs=1e-3) and np.ptp(v[:, 2]) == pytest.approx(1.70, abs=1e-3)


def test_activity_glb_has_one_mesh_per_frame():
    a = P.load("wave")
    gltf, binary = P._read_glb(a.glb())
    assert len(gltf["meshes"]) == a.frames and len(gltf["nodes"]) == a.frames
    _, _, maps = P._template()
    v = P.skin_vertices(a.skin[5])
    pos = P._accessor(gltf, binary, gltf["meshes"][5]["primitives"][0]["attributes"]["POSITION"])
    assert np.allclose(pos, P._yup(v[maps[0]]), atol=1e-6)
    first, _ = P._read_glb(a.glb(first_only=True))
    assert len(first["meshes"]) == 1


def test_activity_hair_keeps_its_colour():
    """The scaled hair texture keeps the colour of its transparent texels: hyperlux shows them (person.py)."""
    from io import BytesIO
    from PIL import Image
    gltf, binary = P._read_glb(P.load("wave").glb(first_only=True))
    im = next(i for i in gltf["images"] if i["mimeType"] == "image/png")
    bv = gltf["bufferViews"][im["bufferView"]]
    s = bv.get("byteOffset", 0)
    a = np.asarray(Image.open(BytesIO(binary[s:s + bv["byteLength"]])))
    assert a.shape == (P.TEXTURE, P.TEXTURE, 4)
    clear = a[..., 3] == 0
    assert clear.any() and a[clear][:, :3].mean() > 15     # human.glb: 27; premultiplied resizing made them 0


def _heights(frames: int, k: int) -> np.ndarray:
    """Where each frame's part sits (m, along z) when the coordinates show frame k."""
    c = P.coordinates(frames, k)
    j = np.arange(frames)
    bank = j // P.COORDINATES
    return -P.HIDDEN * bank + np.where(bank, -1.0, 1.0) * c[j % P.COORDINATES]


def test_coordinates_show_one_frame():
    for frames, k in ((5, 2), (442, 7), (442, 300), (479, 478)):
        z = _heights(frames, k)
        assert z[k] == 0.0 and (np.delete(z, k) <= -P.HIDDEN / 2).all()


def test_seat_candidates_on_a_chair():
    """A 0.45 m seat at 0.45 m with a backrest behind it (-x): faces +x, the backrest edge behind the centre."""
    cfg = load_config()
    g = np.arange(-0.6, 0.6, 0.05) + 0.025
    xy = np.array([(x, y) for x in g for y in g])
    h = np.full(len(xy), 0.0)
    inst = np.zeros(len(xy), int)
    seat = (np.abs(xy[:, 0]) < 0.225) & (np.abs(xy[:, 1]) < 0.225)
    back = (xy[:, 0] > -0.30) & (xy[:, 0] < -0.225) & (np.abs(xy[:, 1]) < 0.225)
    h[seat], inst[seat] = 0.45, 7
    h[back], inst[back] = 0.90, 7
    (c,) = seat_candidates(xy, h, inst, [7], cfg["scene"])
    assert c["height"] == pytest.approx(0.45) and c["facing"] == pytest.approx([1.0, 0.0], abs=1e-6)
    assert -0.27 < c["back"] < -0.2 and 0.15 < c["front"] < 0.25 and c["width"] == pytest.approx(0.40, abs=0.01)
    h[back] = 0.55                                        # no backrest: not a seat for the pose
    assert seat_candidates(xy, h, inst, [7], cfg["scene"]) == []


def test_world_keeps_the_activity():
    w = World.load(FIX / "world_open.json")
    p = w.persons["person_1"]
    assert p.activity == "stand" and p.z_offset == 0.0           # worlds written before activities
    p.activity, p.z_offset = "sit", 0.03
    q = World.from_dict(json.loads(json.dumps(w.to_dict()))).persons["person_1"]
    assert q.activity == "sit" and q.z_offset == 0.03


def test_activity_worlds_have_their_own_folder():
    assert world_dir("S", "open", 0).name == "open_s0"
    assert world_dir("S", "seat", 1, "sit").name == "seat_sit_s1"


def test_body_points_of_a_seated_frame():
    """Seated: the soles are in front of the pelvis on the floor, the head top above the pelvis's spot."""
    from types import SimpleNamespace
    a = P.load("sit")
    p = SimpleNamespace(position=(1.0, 2.0), floor_z=0.5, z_offset=0.02, yaw=math.pi / 2)
    top, feet = a.body(0, p)
    assert top[2] == pytest.approx(0.52 + a.head_top[0])
    assert feet[2] == pytest.approx(0.52, abs=0.03)
    assert feet[1] - 2.0 > 0.3 and abs(feet[0] - 1.0) < 0.1           # facing +y: the feet are ahead in +y


def test_toes_on_floor_not_on_an_ottoman():
    """Toes over bare floor or a rug pass; over a 0.4 m ottoman they fail unless only a small share is under it."""
    from camdrone.sim.scene import toes_on_floor
    heights = np.zeros((20, 20))
    toes = np.array([[0.5, 0.5, 0.05], [0.5, 0.5, 0.08], [0.52, 0.48, 0.0], [0.2, 0.2, 0.01]])
    ok = lambda share=0.0: toes_on_floor(toes, heights, (0.0, 0.0), 0.05, 0.03, share)
    assert ok()
    heights[8:13, 8:13] = 0.4
    assert not ok() and not ok(0.5) and ok(0.75)                    # 3 of the 4 points are under it
    heights[8:13, 8:13] = 0.02                                      # a rug
    assert ok()
