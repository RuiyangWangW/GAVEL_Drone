"""The person's activities: Rocketbox animations played on the spot (assets/person, built by
assets/person/build_activities.py).

An activity stores one skin matrix per bone per frame. Here the frames are skinned, mapped onto the vertices of
assets/human.glb and written as one GLB with one mesh per frame that reuses human.glb's materials, with its
textures scaled down to TEXTURE pixels (cached under outputs/cache/person). The renderers load that GLB as an
assembly whose parts slide on prismatic joints: the current frame sits at 0, the others far below the floor.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import struct
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[2]
ASSETS = REPO / "assets" / "person"
HUMAN_GLB = REPO / "assets" / "human.glb"
CACHE = REPO / "outputs" / "cache" / "person"
STAND = "stand"          # the static human.glb, no animation
# Each frame is a part of one assembly on a vertical prismatic joint. hyperlux allows 256 joint coordinates in
# an assembly, so frame k uses coordinate k % 256 and two banks share them: bank 0 (frames 0-255) slides
# along +z from the floor, bank 1 (frames 256-511) waits HIDDEN m below the floor and slides along -z. A
# coordinate at 0 shows its bank-0 frame, at -HIDDEN its bank-1 frame, at -HIDDEN/2 neither (both wait
# HIDDEN/2 m below the floor).
COORDINATES = 256
HIDDEN = 100.0           # m
# hyperlux uploads a part's textures once per part: human.glb's three 2048x2048 textures would take 48 MB per
# frame, 21 GB for 442 frames. At 256x256 they take 0.75 MB per frame.
TEXTURE = 256            # pixels


@dataclass
class Activity:
    name: str
    fps: float
    skin: np.ndarray        # (K, B, 3, 4)
    head_top: np.ndarray    # (K,) m above the soles of frame 0 (person frame: x forward, y left, z up)
    head: np.ndarray        # (K, 3)
    chest: np.ndarray       # (K, 3)
    pelvis: np.ndarray      # (K, 3)
    seated: bool
    seat_height: float | None = None    # m, where the buttocks rest above the soles
    back_offset: float | None = None    # m, the back behind the pelvis

    @property
    def frames(self) -> int:
        return len(self.skin)

    def frame(self, t: float) -> int:
        """The frame shown at time t (s) of the flight: the clip loops."""
        return int(math.floor(t * self.fps)) % self.frames

    def feet(self) -> np.ndarray:
        """(K, 3): per frame, the centre of the soles (the vertices within 3 cm of the lowest), person frame."""
        return _feet(self.name)

    def body(self, k: int, p) -> np.ndarray:
        """World points of frame k for person p: the top of the head (above the head bone) and the soles."""
        c, s = math.cos(p.yaw), math.sin(p.yaw)
        rot = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
        top = np.array([self.head[k][0], self.head[k][1], self.head_top[k]])
        base = np.array([p.position[0], p.position[1], p.floor_z + p.z_offset])
        return base + np.stack([top, self.feet()[k]]) @ rot.T

    def glb(self, first_only: bool = False) -> Path:
        """The GLB of every frame (or of frame 0 alone, for the static scene the world is computed in)."""
        return _write_glb(self.name, first_only)


def names() -> list[str]:
    return sorted(p.stem for p in ASSETS.glob("*.npz") if p.stem != "skin")


@lru_cache(maxsize=None)
def load(name: str) -> Activity:
    z = np.load(ASSETS / f"{name}.npz")
    seated = bool(z["seated"])
    return Activity(name, float(z["fps"]), z["skin"], z["head_top"], z["head"], z["chest"], z["pelvis"], seated,
                    float(z["seat_height"]) if seated else None, float(z["back_offset"]) if seated else None)


@lru_cache(maxsize=None)
def _feet(name: str) -> np.ndarray:
    out = []
    for m in load(name).skin:
        v = skin_vertices(m)
        out.append(v[v[:, 2] < v[:, 2].min() + 0.03].mean(0))
    return np.array(out)


# --- skinning -----------------------------------------------------------------------------------------------
@lru_cache(maxsize=1)
def _skin():
    z = np.load(ASSETS / "skin.npz")
    return {k: z[k] for k in ("rest", "bone_index", "bone_weight", "faces", "reference")}


def skin_vertices(mats: np.ndarray) -> np.ndarray:
    """Linear blend skinning of the avatar's rest vertices with (B, 3, 4) matrices -> (V, 3)."""
    s = _skin()
    m = mats[s["bone_index"]]                                         # (V, 4, 3, 4)
    p = np.einsum("vkij,vj->vki", m[..., :3], s["rest"]) + m[..., 3]
    return (p * s["bone_weight"][..., None]).sum(1)


@lru_cache(maxsize=None)
def _frames(name: str) -> tuple:
    if name == STAND:
        return (skin_vertices(_skin()["reference"]).astype(np.float32),)
    return tuple(skin_vertices(m).astype(np.float32) for m in load(name).skin)


def body_points(p, frame: int) -> np.ndarray:
    """World points of the surface of person p at a frame of the activity (the avatar's vertices)."""
    return _to_world(_frames(p.activity)[frame], p)


def reach(name: str) -> float:
    """How far the body reaches from its vertical axis during the activity (m)."""
    return max(float(np.linalg.norm(v[:, :2], axis=1).max()) for v in _frames(name))


def motion_cloud(p, step: float) -> np.ndarray:
    """World points covering every place the body of person p is in during the activity, about `step` apart."""
    v = np.concatenate(_frames(p.activity))
    _, first = np.unique(np.floor(v / step).astype(np.int32), axis=0, return_index=True)
    return _to_world(v[first], p)


def _to_world(v: np.ndarray, p) -> np.ndarray:
    c, s = math.cos(p.yaw), math.sin(p.yaw)
    rot = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
    return v @ rot.T + (p.position[0], p.position[1], p.floor_z + p.z_offset)


def vertex_normals(v: np.ndarray) -> np.ndarray:
    f = _skin()["faces"]
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])     # area weighted
    n = np.zeros_like(v)
    for k in range(3):
        np.add.at(n, f[:, k], fn)
    return n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)


# --- GLB ----------------------------------------------------------------------------------------------------
def _read_glb(path: Path):
    data = path.read_bytes()
    n = struct.unpack_from("<I", data, 12)[0]
    gltf = json.loads(data[20:20 + n])
    m = struct.unpack_from("<I", data, 20 + n)[0]
    return gltf, data[28 + n: 28 + n + m]


def _accessor(gltf, binary, i) -> np.ndarray:
    a = gltf["accessors"][i]
    bv = gltf["bufferViews"][a["bufferView"]]
    width = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}[a["type"]]
    dtype = {5126: np.float32, 5125: np.uint32, 5123: np.uint16}[a["componentType"]]
    start = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    return np.frombuffer(binary, dtype, a["count"] * width, start).reshape(a["count"], width)


def _yup(v):     # Blender z up -> glTF y up
    return np.column_stack([v[:, 0], v[:, 2], -v[:, 1]]).astype(np.float32)


@lru_cache(maxsize=1)
def _template():
    """human.glb and, per primitive, the avatar vertex each of its vertices is (nearest in the reference pose)."""
    gltf, binary = _read_glb(HUMAN_GLB)
    ref = skin_vertices(_skin()["reference"])
    maps = []
    for prim in gltf["meshes"][0]["primitives"]:
        p = _accessor(gltf, binary, prim["attributes"]["POSITION"])
        p = np.column_stack([p[:, 0], -p[:, 2], p[:, 1]])                  # glTF y up -> z up
        d = np.linalg.norm(p[:, None] - ref[None], axis=2)
        k = d.argmin(1)
        if d[np.arange(len(k)), k].max() > 1e-3:
            raise RuntimeError("human.glb does not match the avatar's reference pose")
        maps.append(k)
    return gltf, binary, maps


def _small_image(im: dict, gltf: dict, binary: bytes, g: dict, blob: bytearray) -> dict:
    """human.glb's image scaled to TEXTURE pixels, appended to blob as a new buffer view of g."""
    from PIL import Image
    bv = gltf["bufferViews"][im["bufferView"]]
    start = bv.get("byteOffset", 0)
    img = Image.open(io.BytesIO(binary[start:start + bv["byteLength"]]))
    out = io.BytesIO()
    png = im["mimeType"] == "image/png"
    # Each channel on its own: Pillow resizes RGBA premultiplied, which blackens the colour of transparent texels.
    # Every hair texel is under the 0.5 alpha cutoff, and hyperlux draws the hair layer behind the first one opaque
    # whatever its alpha, so those colours show (black streaks in the hair).
    small = Image.merge(img.mode, [c.resize((TEXTURE, TEXTURE), Image.LANCZOS) for c in img.split()])
    small.save(out, format="PNG" if png else "JPEG", quality=95)
    while len(blob) % 4:
        blob.append(0)
    g["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": out.tell()})
    blob += out.getvalue()
    return {**im, "bufferView": len(g["bufferViews"]) - 1}


def _write_glb(name: str, first_only: bool) -> Path:
    act = load(name)
    key = hashlib.sha1((ASSETS / f"{name}.npz").read_bytes() + (ASSETS / "skin.npz").read_bytes()
                       + HUMAN_GLB.read_bytes() + f"{COORDINATES} {HIDDEN} {TEXTURE} per-channel".encode()).hexdigest()[:12]
    out = CACHE / f"{name}{'_first' if first_only else ''}_{key}.glb"
    if out.exists():
        return out
    gltf, binary, maps = _template()
    g = {k: v for k, v in gltf.items() if k not in ("meshes", "nodes", "scenes", "scene")}
    g["accessors"], g["bufferViews"] = list(gltf["accessors"]), list(gltf["bufferViews"])
    blob = bytearray(binary)
    g["images"] = [_small_image(im, gltf, binary, g, blob) for im in gltf["images"]]
    prims = gltf["meshes"][0]["primitives"]
    meshes, nodes = [], []
    for k in range(1 if first_only else act.frames):
        v = skin_vertices(act.skin[k])
        n = vertex_normals(v)
        out_prims = []
        for prim, m in zip(prims, maps):
            attrs = dict(prim["attributes"])
            for attr, arr in (("POSITION", _yup(v[m])), ("NORMAL", _yup(n[m]))):
                while len(blob) % 4:
                    blob.append(0)
                g["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": arr.nbytes, "target": 34962})
                blob += arr.tobytes()
                acc = {"bufferView": len(g["bufferViews"]) - 1, "componentType": 5126, "count": len(arr), "type": "VEC3"}
                if attr == "POSITION":
                    acc["min"], acc["max"] = arr.min(0).tolist(), arr.max(0).tolist()
                g["accessors"].append(acc)
                attrs[attr] = len(g["accessors"]) - 1
            out_prims.append({**prim, "attributes": attrs})
        meshes.append({"name": f"frame_{k:04d}", "primitives": out_prims})
        nodes.append({"name": f"frame_{k:04d}", "mesh": k, "translation": [0.0, -HIDDEN * (k // COORDINATES), 0.0]})
    g.update(meshes=meshes, nodes=nodes, scenes=[{"nodes": list(range(len(nodes)))}], scene=0)
    g["buffers"] = [{"byteLength": len(blob)}]
    js = json.dumps(g, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    while len(blob) % 4:
        blob.append(0)
    CACHE.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with open(tmp, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(blob)))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))
    tmp.rename(out)
    return out


def assembly(name: str, fidelity: str):
    """The activity's frames as one hyperlux assembly; part k slides on a prismatic joint (see COORDINATES)."""
    import hyperlux
    a = hyperlux.load_assembly(str(load(name).glb()), fidelity=fidelity)
    assert a.num_parts <= 2 * COORDINATES, f"{name}: {a.num_parts} frames, at most {2 * COORDINATES}"
    for k in range(a.num_parts):
        a.set_joint(k, "prismatic", axis=[0.0, 0.0, -1.0 if k // COORDINATES else 1.0], coordinate=k % COORDINATES)
    return a


def coordinates(frames: int, k: int) -> np.ndarray:
    """Joint coordinates that show frame k of an activity with this many frames."""
    c = np.full(min(frames, COORDINATES), -HIDDEN / 2, np.float32)
    c[k % COORDINATES] = -HIDDEN * (k // COORDINATES)
    return c
