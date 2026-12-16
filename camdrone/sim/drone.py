"""The drone's body in the videos: hyperdrone's x500, or a CAD model coloured here, with propellers that turn.

The CAD model's OBJ is one mesh in millimetres, x forward (the camera window), z up. It names its materials but the
.mtl file that held the colours is not there, so each material gets a colour here by what the part is. Change COLOURS
to recolour the drone. The coloured GLB is cached in outputs/cache/drone/.
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path

import numpy as np

from ..config import REPO

CACHE = REPO / "outputs" / "cache" / "drone"
PROP, PLASTIC, PRINT = 0, 2, 4       # materials of the propellers; of all plastic parts; of the logo, label and shafts
MOTOR = {4, 11, 12, 13, 14}          # the materials of a motor, shaft included
CREASE = np.cos(np.radians(35))      # faces that meet at a larger angle keep a sharp edge

# what: (sRGB colour, metallic, roughness)
COLOURS = {
    "shell": ("#e8e8e4", 0.0, 0.5),          # both halves, the propeller guards and the ends of the battery tray
    "inner plastic": ("#2a2c30", 0.0, 0.6),  # camera and sensor holders, frame, cables
    "propeller": ("#1b1c1f", 0.0, 0.4),
    "logo": ("#33363b", 0.0, 0.5),
    "glass": ("#08090b", 0.0, 0.08),         # camera window, sensor windows
    "steel": ("#b4b7bc", 0.9, 0.35),         # shafts, screws, pins, USB-C port
    "motor": ("#4b4e54", 0.8, 0.4),
    "motor cap": ("#8f939a", 0.9, 0.35),
    "button": ("#4b4e54", 0.0, 0.5),
    "battery": ("#3d5a80", 0.0, 0.5),
    "board": ("#14402b", 0.0, 0.5),
    "chip": ("#1d1f22", 0.0, 0.4),
    "capacitor": ("#a98c66", 0.0, 0.5),
    "connector": ("#d9d6cc", 0.0, 0.5),
}
MATERIALS = {0: "propeller", 1: "connector", 3: "glass", 5: "steel", 6: "battery", 7: "connector", 8: "connector", 9: "battery",
             10: "logo", 12: "motor cap", 13: "motor", 14: "board", 15: "inner plastic", 16: "board", 19: "capacitor",
             21: "steel", 22: "steel", 25: "capacitor", 30: "capacitor", 32: "steel", 35: "steel", 36: "steel", 37: "glass"}


def read_obj(path: Path):
    """Vertices (mm), triangles, the material number of each triangle."""
    v, f, m, mat = [], [], [], -1
    with open(path) as lines:
        for line in lines:
            if line.startswith("v "):
                v.append([float(x) for x in line.split()[1:4]])
            elif line.startswith("f "):
                f.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
                m.append(mat)
            elif line.startswith("usemtl"):
                mat = int(line.rsplit("Material", 1)[1])
    return np.array(v), np.array(f), np.array(m)


def components(v, f):
    """The connected part each triangle belongs to (vertices at the same place are one)."""
    _, same = np.unique(np.round(v, 4), axis=0, return_inverse=True)
    g = same.ravel()[f]
    label = np.arange(g.max() + 1)
    while True:
        low, new = label[g].min(1), label.copy()
        for k in range(3):
            np.minimum.at(new, g[:, k], low)
        new = new[new]
        if (new == label).all():
            return np.unique(label[g[:, 0]], return_inverse=True)[1]
        label = new


def part_name(material: int, lo, hi, motor: bool) -> str:
    """What a piece of one material in one connected part (with bounds lo, hi in mm) is."""
    if material == PLASTIC:
        outside = max(hi[:2] - lo[:2]) > 95 or hi[2] > 12
        return "shell" if outside else "inner plastic"
    if material == PRINT:
        return "logo" if max(hi[:2] - lo[:2]) > 6 and hi[2] - lo[2] < 0.5 else "steel"
    if material == 11:
        return "motor" if motor else "button" if hi[0] < -46 else "chip"
    return MATERIALS.get(material, "chip")


def corners(v, f):
    """Vertices, triangles and normals with hard edges where faces meet at more than the crease angle."""
    _, same = np.unique(np.round(v[f].reshape(-1, 3), 4), axis=0, return_inverse=True)
    same = same.ravel()
    t = v[f]
    area = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    unit = area / np.maximum(np.linalg.norm(area, axis=1, keepdims=True), 1e-12)
    face = np.repeat(np.arange(len(f)), 3)
    order = np.argsort(same, kind="stable")
    start = np.searchsorted(same[order], np.arange(same.max() + 2))
    count = np.diff(start)
    n = np.zeros((len(same), 3))
    for k in range(count.max()):                # every corner with the k-th face around its vertex
        has = count[same] > k
        other = face[order[start[same[has]] + k]]
        near = (unit[face[has]] * unit[other]).sum(1) > CREASE
        n[np.flatnonzero(has)[near]] += area[other[near]]
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    rows, first, index = np.unique(np.column_stack([same, np.round(n * 200)]).astype(np.int64), axis=0,
                                   return_index=True, return_inverse=True)
    return v[f].reshape(-1, 3)[first], index.reshape(-1, 3), n[first]


def model(path: Path):
    """[(node name, {part name: (vertices in m, triangles, normals)})], body first, and the propeller hubs (4, 2)."""
    v, f, m = read_obj(path)
    c = components(v, f)
    bounds = lambda sel: (v[f[sel]].reshape(-1, 3).min(0), v[f[sel]].reshape(-1, 3).max(0))
    body, props, shafts = {}, [], []
    for k in range(c.max() + 1):
        of_part = c == k
        mats = set(np.unique(m[of_part]))
        motor = mats == MOTOR
        for mat in mats:
            sel = of_part & (m == mat)
            lo, hi = bounds(sel)
            if mat == PROP:
                props.append((sel, (lo + hi)[:2] / 2))
                continue
            if motor and mat == PRINT:
                shafts.append((lo + hi)[:2] / 2)
            name = part_name(mat, lo, hi, motor)
            body[name] = body.get(name, False) | sel
    if len(props) != 4 or len(shafts) != 4:
        raise RuntimeError(f"{path.name}: {len(props)} propellers and {len(shafts)} motors found, expected four of each")
    mesh = lambda sel: corners(v / 1000, f[sel])
    nodes = [("body", {name: mesh(sel) for name, sel in body.items()})]
    hubs = []
    for i, (sel, centre) in enumerate(props):
        nodes.append((f"prop_{i}", {"propeller": mesh(sel)}))
        hubs.append(min(shafts, key=lambda s: np.linalg.norm(s - centre)) / 1000)
    return nodes, np.array(hubs)


def write_glb(nodes, hubs, out: Path):
    blob, g = bytearray(), {"asset": {"version": "2.0", "extras": {"hubs": hubs.tolist()}}, "scene": 0, "nodes": [], "meshes": [],
                            "materials": [], "accessors": [], "bufferViews": []}
    linear = lambda c: c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    names = list(COLOURS)
    for name in names:
        colour, metallic, roughness = COLOURS[name]
        rgb = [linear(int(colour[i:i + 2], 16) / 255) for i in (1, 3, 5)]
        g["materials"].append({"name": name, "doubleSided": True, "pbrMetallicRoughness":
                               {"baseColorFactor": [*rgb, 1.0], "metallicFactor": metallic, "roughnessFactor": roughness}})

    def add(a, kind: str, component: int, target: int) -> int:
        g["bufferViews"].append({"buffer": 0, "byteOffset": len(blob), "byteLength": a.nbytes, "target": target})
        blob.extend(a.tobytes())
        accessor = {"bufferView": len(g["bufferViews"]) - 1, "componentType": component, "count": len(a), "type": kind}
        if kind == "VEC3":
            accessor.update(min=a.min(0).tolist(), max=a.max(0).tolist())
        g["accessors"].append(accessor)
        return len(g["accessors"]) - 1

    y_up = lambda a: np.column_stack([a[:, 0], a[:, 2], -a[:, 1]]).astype(np.float32)
    for name, parts in nodes:
        prims = [{"attributes": {"POSITION": add(y_up(v), "VEC3", 5126, 34962), "NORMAL": add(y_up(n), "VEC3", 5126, 34962)},
                  "indices": add(f.astype(np.uint32).ravel(), "SCALAR", 5125, 34963), "material": names.index(part)}
                 for part, (v, f, n) in parts.items()]
        g["meshes"].append({"name": name, "primitives": prims})
        g["nodes"].append({"name": name, "mesh": len(g["meshes"]) - 1})
    g["scenes"] = [{"nodes": list(range(len(nodes)))}]
    g["buffers"] = [{"byteLength": len(blob)}]
    js = json.dumps(g, separators=(",", ":")).encode()
    js += b" " * (-len(js) % 4)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    with open(tmp, "wb") as file:
        file.write(struct.pack("<III", 0x46546C67, 2, 28 + len(js) + len(blob)))
        file.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        file.write(struct.pack("<II", len(blob), 0x004E4942) + bytes(blob))
    tmp.rename(out)


def glb(path: Path) -> Path:
    key = hashlib.sha1(Path(path).read_bytes() + Path(__file__).read_bytes()).hexdigest()[:12]
    out = CACHE / f"{Path(path).stem}_{key}.glb"
    if not out.exists():
        write_glb(*model(Path(path)), out)
    return out


def assembly(body: str):
    """The drone as a hyperlux assembly for hyperdrone.Rotorcraft: part 0 the body, parts 1-4 the propellers. body:
    "x500" or the path of the CAD model, whose propellers turn about their motors' shafts (a three-blade propeller is
    not centred in its bounds)."""
    import hyperlux
    if body == "x500":
        import conta
        from hyperdrone import articulate
        from hyperdrone.examples.data import RIGGED_MODELS
        a = hyperlux.load_assembly(conta.resolve(RIGGED_MODELS["x500"]), fidelity="high")
        articulate(a)
        return a
    file = glb(REPO / body)
    a = hyperlux.load_assembly(str(file), fidelity="high")
    with open(file, "rb") as f:
        f.seek(12)
        hubs = json.loads(f.read(struct.unpack("<II", f.read(8))[0]))["asset"]["extras"]["hubs"]
    for i, hub in enumerate(hubs):
        a.set_joint(i + 1, "revolute", axis=[0.0, 0.0, 1.0], pivot=[*hub, 0.0], coordinate=i)
    return a
