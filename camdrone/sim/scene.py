"""Scene setup: load the house, place the person, compute the affordances, write world.json.

    python -m camdrone.sim.scene --scene ProcTHOR-Train-72 --placement open --seed 0 [--activity dance]

Runs once per (scene, placement, seed, activity); the result is cached under outputs/worlds/. A seated activity
takes the placement "seat": the person sits on a chair or sofa of the scene.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time
from pathlib import Path

import numpy as np

from ..config import load_config
from ..world import ALL_VIEWS, LEVELS, Person, View, World, lattice_from_config, neighbours, pair_key, pick_home
from . import person as person_mod
from .affordance import Geometry, Grid, person_keep_out

REPO = Path(__file__).resolve().parents[2]
HUMAN_GLB = REPO / "assets" / "human.glb"
CACHE = Path(os.environ.get("CAMDRONE_DATA", REPO)) / "cache" / "rl_tools" / "annotations"

# Box mannequin, used only when assets/human.glb is missing. Asset frame: x forward, y left, z up.
MANNEQUIN = [  # (size, centre, colour)
    ((0.14, 0.14, 0.85), (0, 0.10, 0.425), (0.20, 0.25, 0.45)),   # left leg
    ((0.14, 0.14, 0.85), (0, -0.10, 0.425), (0.20, 0.25, 0.45)),  # right leg
    ((0.22, 0.40, 0.60), (0, 0, 1.15), (0.55, 0.55, 0.60)),       # torso
    ((0.10, 0.10, 0.60), (0, 0.25, 1.15), (0.55, 0.55, 0.60)),    # left arm
    ((0.10, 0.10, 0.60), (0, -0.25, 1.15), (0.55, 0.55, 0.60)),   # right arm
    ((0.20, 0.18, 0.24), (0, 0, 1.58), (0.85, 0.70, 0.60)),       # head
    ((0.04, 0.04, 0.04), (0.12, 0, 1.58), (0.90, 0.10, 0.10)),    # nose
    ((0.02, 0.30, 0.30), (0.12, 0, 1.25), (0.90, 0.10, 0.10)),    # chest panel
]


def load_house(name: str, fidelity: str = "high"):
    """ProcTHOR-Train-<n> from hyperlux's procthor.Train200, HSSD-<id> from hssd.Train125 or hssd.Val43."""
    import hyperlux
    ds = hyperlux.datasets
    if name.startswith("HSSD-"):
        sid = name[len("HSSD-"):]
        split = ds.hssd.Train125() if sid in {e.id for e in ds.hssd.Train125()} else ds.hssd.Val43()
        reference = split[sid].reference
    else:
        reference = ds.procthor.Train200()[name].reference
    return hyperlux.load_scene(reference, fidelity=fidelity, preserve_instances=True)


def person_assembly(fidelity: str = "high", activity: str = person_mod.STAND):
    """(assembly, description). The GLB faces +x with its feet at z=0 (assets/SOURCES.md). An activity gives
    its frame 0: the static body the world is computed with."""
    import hyperlux
    if activity != person_mod.STAND:
        act = person_mod.load(activity)
        return (hyperlux.load_assembly(str(act.glb(first_only=True)), fidelity=fidelity),
                f"assets/human.glb posed by assets/person/{activity}.npz ({act.frames} frames at {act.fps:g} fps, frame 0 here)")
    if HUMAN_GLB.exists():
        return hyperlux.load_assembly(str(HUMAN_GLB), fidelity=fidelity), "assets/human.glb (Microsoft Rocketbox Male_Adult_06, MIT)"
    assembly = hyperlux.ObjectAssembly()
    for size, centre, colour in MANNEQUIN:
        assembly.add_part(hyperlux.primitives.box(size=size, color=colour), hyperlux.make_transform(position=centre))
    return assembly, "box mannequin"


def yaw_quaternion(yaw: float):
    return (math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2))


def add_person(scene, world: World, person_id: str = "person_1", fidelity: str = "high") -> tuple[int, int]:
    """Add the person to a loaded house (before renderer.init); returns the instance id range [n0, n1)."""
    import hyperlux
    p = world.persons[person_id]
    assembly, _ = person_assembly(fidelity, p.activity)
    n0 = scene.num_instances
    scene.add_assembly(assembly, person_transform(p))
    return n0, scene.num_instances


def person_transform(p):
    """The person's pose in the world: the body's origin (below the pelvis, at the soles) and its facing."""
    import hyperlux
    return hyperlux.make_transform(position=(p.position[0], p.position[1], p.floor_z + p.z_offset),
                                   orientation_wxyz=yaw_quaternion(p.yaw))


def _open_yaw(dists: np.ndarray, yaws: np.ndarray, window_deg: float) -> float:
    """Facing direction: the yaw whose +-window has the largest minimum horizontal free distance."""
    best, best_yaw = -1.0, 0.0
    for deg in range(0, 360, 5):
        y = math.radians(deg)
        diff = np.abs((yaws - y + math.pi) % (2 * math.pi) - math.pi)
        sel = diff <= math.radians(window_deg)
        score = float(np.min(dists[sel])) if sel.any() else 0.0
        if score > best:
            best, best_yaw = score, y
    return best_yaw


def choose_placement(geo: Geometry, scene, placement: str, seed: int, cfg: dict, reach: float = 0.0) -> dict:
    """Sample free positions, score them by horizontal clearance at 1.5 m, pick the placement. `reach`: how far the
    activity reaches from the body's axis; a random spot has that much room."""
    import hyperlux
    sc = cfg["scene"]
    CACHE.mkdir(parents=True, exist_ok=True)
    fs = hyperlux.FreeSpace(scene, parameters=hyperlux.FreeSpaceParameters(
        min_clearance=sc["freespace_min_clearance"], min_required_positions=sc["freespace_table_size"],
        max_candidates_tested=sc["freespace_max_tested"]), cache_directory=str(CACHE))
    pts = fs.sample(sc["freespace_candidates"], seed=seed)
    xy, first = np.unique(np.round(pts[:, :2], 4), axis=0, return_index=True)
    # floor under each candidate: straight down from the sampled point (free space, so in a house with an
    # upper storey the ray finds the sample's own storey). The scene's floor height is the most common hit
    # height; a candidate whose hit is further from it than floor_tolerance stands on furniture or a step
    down, _ = geo.vertical(np.column_stack([xy, pts[first, 2]]), -1)
    z = pts[first, 2] - down
    heights, counts = np.unique(np.round(z[np.isfinite(z)], 2), return_counts=True)
    on_floor = np.isfinite(z) & (np.abs(z - heights[np.argmax(counts)]) <= sc["floor_tolerance"])
    xy, floor_z = xy[on_floor], z[on_floor]
    h = sc["open_clearance_height"]
    ring, ring_yaw = geo.horizontal(np.column_stack([xy, floor_z + h]))
    hclear = ring.min(axis=1)
    lat = cfg["lattice"]
    r, eye = lat["dist_radius"]["medium"], lat["level_height"]["eye"]
    th = np.radians(np.arange(0, 360, sc["orbit_check_step_deg"]))

    def orbit_clearance(idx):
        """Minimum drone clearance on the medium eye-level circle around each candidate."""
        circle = np.concatenate([np.column_stack([xy[i, 0] + r * np.cos(th), xy[i, 1] + r * np.sin(th),
                                                  np.full(len(th), floor_z[i] + eye)]) for i in idx])
        return geo.clearance(circle).reshape(len(idx), len(th)).min(axis=1)

    if placement == "open":
        # largest horizontal clearance, read as "a full orbit at medium distance fits": among the candidates
        # with room for the medium circle, the one whose medium eye-level circle has the most drone clearance
        room = np.nonzero(hclear >= r + cfg["affordance"]["min_clearance"])[0]
        if len(room) == 0:
            k = int(np.argmax(hclear))
        else:
            k = int(room[np.argmax(orbit_clearance(room))])
    elif placement == "near_wall":
        lo, hi = sc["near_wall_distance"]
        ok = np.nonzero((hclear >= lo) & (hclear <= hi))[0]
        # a full orbit must not fit: something on the medium eye-level circle is closer than the drone clearance
        if len(ok):
            ok = ok[orbit_clearance(ok) < cfg["affordance"]["min_clearance"]]
        if len(ok) == 0:
            raise RuntimeError(f"no candidate {lo}-{hi} m from a wall with the medium orbit blocked")
        # the wall is on one side only: prefer the candidate most open elsewhere (median ray distance)
        openness = np.median(np.minimum(ring[ok], 10.0), axis=1)
        k = int(ok[np.argmax(openness)])
    elif placement == "random":      # any spot on the floor, facing anywhere: the seed decides, nothing is preferred
        rng = np.random.default_rng(seed)
        fits = np.nonzero(hclear >= reach)[0]
        if len(fits) == 0:
            raise RuntimeError(f"no spot with {reach:.2f} m of room for the activity")
        k = int(rng.choice(fits))
        yaw = float(rng.uniform(-math.pi, math.pi))
    else:
        raise ValueError(placement)
    if placement != "random":
        yaw = _open_yaw(ring[k], ring_yaw, sc["facing_window_deg"])
    return {"xy": xy[k].tolist(), "floor_z": float(floor_z[k]), "yaw": yaw, "horizontal_clearance": float(hclear[k]),
            "candidates": int(len(xy)), "candidate_clearance_max": float(hclear.max())}


def seat_candidates(xy: np.ndarray, height: np.ndarray, inst: np.ndarray, seat_ids, sc: dict) -> list[dict]:
    """Seats in a top-down map: xy (N, 2) of rays cast straight down, the height above the floor (N,) and the
    instance (N,) of what each hit first. A seat has a seat surface (heights in seat_band) and a backrest (at
    least seat_backrest_min above it); it faces from the backrest's centre to the seat's centre. `back` is how
    far in front of the seat's centre the backrest's front edge is (negative: behind), `front` the seat's front
    edge, both along the facing; `width` is across it."""
    out = []
    lo, hi = sc["seat_band"]
    for i in seat_ids:
        m = inst == i
        p, h = xy[m], height[m]
        band = (h > lo) & (h < hi)
        if band.sum() < sc["seat_min_pixels"]:
            continue
        seat_h = float(np.median(h[band]))
        back = h > seat_h + sc["seat_backrest_min"]
        if back.sum() < sc["seat_min_pixels"] // 4:
            continue
        cs, cb = p[band].mean(0), p[back].mean(0)
        f = (cs - cb) / np.linalg.norm(cs - cb)
        side = np.array([-f[1], f[0]])
        rel = p[band] - cs
        out.append({"instance": int(i), "height": seat_h, "centre": cs, "facing": f,
                    "back": float(((p[back] - cs) @ f).max()), "front": float((rel @ f).max()),
                    "width": float(np.ptp(rel @ side))})
    return out


def toes_on_floor(toes: np.ndarray, height_map: np.ndarray, origin, res: float, tolerance: float,
                  blocked_max: float) -> bool:
    """toes: (N, 3) world points of the front half of the feet (z above the floor). The top-down map (heights above
    the floor on a grid starting at origin) must show nothing higher than the point, give or take tolerance (a
    rug), under all but a share blocked_max of them."""
    ij = np.round((toes[:, :2] - np.asarray(origin)) / res).astype(int)
    if (ij < 0).any() or (ij >= height_map.shape).any():
        return False
    blocked = height_map[ij[:, 0], ij[:, 1]] >= toes[:, 2] + tolerance
    return bool(blocked.mean() <= blocked_max)


def choose_seat(geo: Geometry, scene, seed: int, cfg: dict, act) -> dict:
    """The seat the seated activity sits on: among the chairs and sofas whose seat height suits the pose, with
    room for the thighs in front of the backrest, for the body across and with open floor under the front half of
    the feet (a seat may overhang the heels; an ottoman, a stool, a desk or the seat's own chaise covers the toes),
    the one with the most open space in front of the person at seated eye height (the seed picks the next ones). The
    pelvis goes where the pose's back meets the backrest. On a seat lower than the pose's the body is lowered by
    the difference; on a higher one it sinks into the cushion and the feet stay on the floor."""
    sc = cfg["scene"]
    b = geo.bounds
    lo, hi = b["center"] - b["half_extent"], b["center"] + b["half_extent"]
    res = sc["seat_map_resolution"]
    gx, gy = np.meshgrid(np.arange(lo[0], hi[0], res), np.arange(lo[1], hi[1], res), indexing="ij")
    xy = np.column_stack([gx.ravel(), gy.ravel()])
    top = lo[2] + sc["seat_map_height"]
    d, inst = geo.vertical(np.column_stack([xy, np.full(len(xy), top)]), -1)
    hit = np.isfinite(d)
    z = np.round(top - d[hit], 2)
    heights, counts = np.unique(z, return_counts=True)
    floor = float(heights[np.argmax(counts)])                  # most of the map is floor
    height = np.where(hit, top - d - floor, np.inf)
    classes = scene.segmentation_classes
    ids = [i for i in range(scene.num_instances)
           if classes.get(scene.object_segmentation_class(scene.instance_object(i))) in sc["seat_classes"]]
    found = seat_candidates(xy, height, inst, ids, sc)
    body = person_mod.skin_vertices(act.skin[0])
    feet = body[body[:, 2] < sc["seat_feet_height"]]
    toes = feet[feet[:, 0] >= np.median(feet[:, 0])]          # the front half of the feet (the pose faces +x)
    good = []
    for c in found:
        lift = c["height"] - act.seat_height
        if (not sc["seat_lift_range"][0] <= lift <= sc["seat_lift_range"][1]
                or c["front"] - c["back"] < sc["seat_min_depth"] or c["width"] < sc["seat_min_width"]):
            continue
        pelvis = c["centre"] + c["facing"] * (c["back"] + act.back_offset)
        yaw = math.atan2(c["facing"][1], c["facing"][0])
        rot = np.array([[math.cos(yaw), -math.sin(yaw)], [math.sin(yaw), math.cos(yaw)]])
        z_offset = min(lift, 0.0)
        world_toes = np.column_stack([toes[:, :2] @ rot.T + pelvis, toes[:, 2] + z_offset])
        if not toes_on_floor(world_toes, height.reshape(gx.shape), lo[:2], res, sc["seat_toe_tolerance"],
                             sc["seat_toes_blocked_max"]):
            continue
        good.append({**c, "z_offset": z_offset, "pelvis": pelvis})
    if not good:
        raise RuntimeError(f"no seat fits the seated pose ({len(ids)} seat objects, {len(found)} with a seat and a backrest)")
    eye = floor + act.seat_height + sc["seat_open_height"]
    ring, ring_yaw = geo.horizontal(np.array([[*g["pelvis"], eye] for g in good]))
    window = math.radians(sc["facing_window_deg"])
    for g, dist in zip(good, ring):
        yaw = math.atan2(g["facing"][1], g["facing"][0])
        ahead = np.abs((ring_yaw - yaw + math.pi) % (2 * math.pi) - math.pi) <= window
        g["openness"] = float(dist[ahead].min())
    good.sort(key=lambda g: -g["openness"])
    g = good[seed % len(good)]
    return {"xy": g["pelvis"].tolist(), "floor_z": floor, "yaw": math.atan2(g["facing"][1], g["facing"][0]),
            "z_offset": g["z_offset"], "seat": {"instance": g["instance"], "class": classes[scene.object_segmentation_class(
                scene.instance_object(g["instance"]))], "height": round(g["height"], 3), "openness": round(g["openness"], 3)},
            "candidates": len(good), "seat_objects": len(ids)}


def arc_points(world: World, pid: str, a: View, b: View, step: float) -> np.ndarray:
    """Samples of the reference segment between two adjacent cells (straight for dist and level, arc for side)."""
    pa, pb = np.array(world.cell_position(pid, a)), np.array(world.cell_position(pid, b))
    if a.side == b.side:
        n = max(2, int(math.ceil(np.linalg.norm(pb - pa) / step)) + 1)
        return pa + np.linspace(0, 1, n)[:, None] * (pb - pa)
    p = world.persons[pid]
    r = world.lattice["dist_radius"][a.dist]
    z = p.floor_z + world.lattice["level_height"][a.level]
    az_a = p.yaw + math.radians(world.lattice["side_azimuth_deg"][a.side])
    delta = (math.radians(world.lattice["side_azimuth_deg"][b.side]) - math.radians(world.lattice["side_azimuth_deg"][a.side]))
    delta = (delta + math.pi) % (2 * math.pi) - math.pi
    n = max(2, int(math.ceil(r * abs(delta) / step)) + 1)
    az = az_a + np.linspace(0, 1, n) * delta
    return np.column_stack([p.position[0] + r * np.cos(az), p.position[1] + r * np.sin(az), np.full(n, z)])


def affordances(world: World, pid: str, geo: Geometry, grid: Grid, component: np.ndarray, cfg: dict) -> dict:
    """free flags, clear pairs and home for one person, written into world.persons[pid]."""
    af = cfg["affordance"]
    body = np.array(list(world.body_points(pid).values()))
    cells = list(ALL_VIEWS)
    pos = np.array([world.cell_position(pid, v) for v in cells])
    clear_m = geo.clearance(pos)
    vis = geo.visible(np.repeat(pos, len(body), axis=0), np.tile(body, (len(pos), 1))).reshape(len(pos), len(body))
    # connected: a grid node within one step of the cell is in the pad's free component (the cell itself
    # has passed the clearance test; its nearest node can sit in tighter space than the cell)
    ij = grid.index(pos)
    connected = np.zeros(len(pos), bool)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            a = np.clip(ij[:, 0] + di, 0, grid.shape[0] - 1)
            b = np.clip(ij[:, 1] + dj, 0, grid.shape[1] - 1)
            connected |= component[a, b]
    free = {}
    detail = {}
    for k, v in enumerate(cells):
        ok_clear = bool(clear_m[k] >= af["min_clearance"])
        ok_vis = int(vis[k].sum()) >= af["min_visible_body_points"]
        free[v] = ok_clear and ok_vis and bool(connected[k])
        detail[v.key()] = {"clearance": round(float(clear_m[k]), 3), "visible_body_points": int(vis[k].sum()),
                           "connected": bool(connected[k])}
    # clear pairs: every sample of the reference segment passes the clearance and visibility tests
    pairs, samples, owners = [], [], []
    for a in cells:
        for b in neighbours(a):
            if a < b and free[a] and free[b]:
                pts = arc_points(world, pid, a, b, af["segment_step"])
                pairs.append((a, b))
                samples.append(pts)
                owners.extend([len(pairs) - 1] * len(pts))
    clear = set()
    if pairs:
        allpts = np.concatenate(samples)
        owners = np.array(owners)
        c = geo.clearance(allpts)
        v = geo.visible(np.repeat(allpts, len(body), axis=0), np.tile(body, (len(allpts), 1))).reshape(len(allpts), len(body))
        ok = (c >= af["min_clearance"]) & (v.sum(axis=1) >= af["min_visible_body_points"])
        for k, (a, b) in enumerate(pairs):
            if ok[owners == k].all():
                clear.add(pair_key(a, b))
    person = world.persons[pid]
    person.free, person.clear, person.home = free, clear, pick_home(free)
    return detail


def build_grid(geo: Geometry, floor_z: float, cfg: dict) -> Grid:
    af = cfg["affordance"]
    b = geo.bounds
    c, h = np.asarray(b["center"], float), np.asarray(b["half_extent"], float)
    lo, hi = c[:2] - h[:2], c[:2] + h[:2]
    res = af["grid_resolution"]
    nx, ny = (int(math.ceil((hi[k] - lo[k]) / res)) + 1 for k in range(2))
    xs, ys = lo[0] + res * np.arange(nx), lo[1] + res * np.arange(ny)
    gx, gy = np.meshgrid(xs, ys, indexing="ij")
    z = floor_z + cfg["lattice"]["level_height"]["eye"]
    pts = np.column_stack([gx.ravel(), gy.ravel(), np.full(gx.size, z)])
    clearance = geo.clearance(pts).reshape(nx, ny)
    _, hit = geo.vertical(pts, -1)
    inside = np.array([h != 0xFFFFFFFF for h in hit]).reshape(nx, ny)
    return Grid((lo[0], lo[1]), res, (nx, ny), clearance, inside, af["min_clearance"])


def _cells_xy(world: World, pid: str) -> np.ndarray:
    return np.array([world.cell_position(pid, v)[:2] for v in ALL_VIEWS])


def _min_distance(xy: np.ndarray, others: np.ndarray) -> np.ndarray:
    return np.linalg.norm(xy[:, None, :] - others[None, :, :], axis=2).min(axis=1)


def choose_pad(geo: Geometry, grid: Grid, component: np.ndarray, world: World, pid: str, cfg: dict):
    """A free floor position at least start_pad_min_distance from the person and clear of the lattice
    cells, in the same connected free space, with a clear take-off column; the one nearest that distance."""
    sc, af = cfg["scene"], cfg["affordance"]
    person = world.persons[pid]
    person_xy, floor_z = person.position, person.floor_z
    ii, jj = np.nonzero(component)
    xy = grid.position(np.column_stack([ii, jj]))
    d = np.linalg.norm(xy - np.asarray(person_xy), axis=1)
    away = _min_distance(xy, _cells_xy(world, pid)) >= sc["pad_cell_distance"]
    key = np.where((d >= sc["start_pad_min_distance"]) & away, d, np.inf)
    order = [k for k in np.argsort(key) if np.isfinite(key[k])][:400]
    if not order:
        raise RuntimeError("no start pad candidate")
    cand = xy[order]
    heights = sc["pad_column_heights"]
    ok = np.ones(len(cand), bool)
    for h in heights:
        ring, _ = geo.horizontal(np.column_stack([cand, np.full(len(cand), floor_z + h)]))
        ok &= ring.min(axis=1) >= af["min_clearance"]
    down, _ = geo.vertical(np.column_stack([cand, np.full(len(cand), floor_z + 1.0)]), -1)
    ok &= np.abs((floor_z + 1.0 - down) - floor_z) <= sc["floor_tolerance"]
    k = int(np.argmax(ok))
    if not ok[k]:
        raise RuntimeError("no start pad with a clear take-off column")
    return (float(cand[k][0]), float(cand[k][1]), float(floor_z + 1.0 - down[k]))


def choose_third_person(geo: Geometry, grid: Grid, world: World, pid: str, cfg: dict) -> dict:
    """A fixed free point about third_person_height high that sees the person and the pad, and most of the free
    eye- and high-level cells inside its frame and in line of sight; among those, the most frontal."""
    sc, af = cfg["scene"], cfg["affordance"]
    p = world.persons[pid]
    z = min(p.floor_z + sc["third_person_height"], world.extra["ceiling_z"] - sc["third_person_ceiling_gap"])
    ii, jj = np.nonzero(grid.free)
    xy = grid.position(np.column_stack([ii, jj]))
    person_xy, pad = np.array(p.position), np.array(world.start_pad)
    d = np.linalg.norm(xy - person_xy, axis=1)
    sel = (d >= sc["third_person_min_distance"]) & (d <= sc["third_person_max_distance"])
    sel &= np.linalg.norm(xy - pad[:2], axis=1) >= sc["third_person_pad_distance"]
    sel &= _min_distance(xy, _cells_xy(world, pid)) >= sc["pad_cell_distance"]
    cand = np.column_stack([xy[sel], np.full(sel.sum(), z)])
    if len(cand) == 0:
        raise RuntimeError("no third-person candidate")
    ok = geo.clearance(cand) >= sc["third_person_min_clearance"]
    body = np.array(list(world.body_points(pid).values()))
    vis = geo.visible(np.repeat(cand, len(body), axis=0), np.tile(body, (len(cand), 1))).reshape(len(cand), len(body))
    ok &= vis.sum(axis=1) >= len(body)
    ok &= geo.line_of_sight(cand, np.tile(pad + (0, 0, 0.3), (len(cand), 1)))
    if not ok.any():
        raise RuntimeError("no third-person point sees both the person and the pad")
    # the person and the pad both inside the frame; among those, the point that sees the person most
    # from the front
    c = cand[ok]
    pv, padv = person_xy - c[:, :2], pad[:2] - c[:, :2]
    ang = np.abs(np.arctan2(pv[:, 0] * padv[:, 1] - pv[:, 1] * padv[:, 0], (pv * padv).sum(axis=1)))
    facing = np.array([math.cos(p.yaw), math.sin(p.yaw)])
    frontness = ((c[:, :2] - person_xy) @ facing) / np.linalg.norm(c[:, :2] - person_xy, axis=1)
    framed = np.nonzero(np.degrees(ang) <= sc["third_person_max_spread_deg"])[0]
    if len(framed) == 0:
        raise RuntimeError("no third-person point frames both the person and the pad")
    look = (np.array([*person_xy, p.floor_z + 1.0]) * 2 + np.array([*pad[:2], p.floor_z + 0.5])) / 3
    # the free eye- and high-level cells, where the drone flies its shots: the share inside the camera's frame
    # and in line of sight
    cells = np.array([world.cell_position(pid, v) for v in ALL_VIEWS if p.free[v] and v.level != "low"]).reshape(-1, 3)
    cf = c[framed]
    if len(cells):
        ex = cfg["executor"]
        tan_v = math.tan(math.radians(ex["third_person_vfov_deg"]) / 2)
        tan_h = tan_v * ex["video_size"][0] / ex["video_size"][1]
        fwd = look - cf
        fwd /= np.linalg.norm(fwd, axis=1, keepdims=True)
        right = np.cross(fwd, (0.0, 0.0, 1.0))
        right /= np.linalg.norm(right, axis=1, keepdims=True)
        up = np.cross(right, fwd)
        rel = cells[None, :, :] - cf[:, None, :]
        depth = np.einsum("nkd,nd->nk", rel, fwd)
        in_frame = ((depth > 0) & (np.abs(np.einsum("nkd,nd->nk", rel, right)) <= tan_h * depth)
                    & (np.abs(np.einsum("nkd,nd->nk", rel, up)) <= tan_v * depth))
        clear = geo.line_of_sight(np.repeat(cf, len(cells), axis=0), np.tile(cells, (len(cf), 1))).reshape(in_frame.shape)
        seen = (in_frame & clear).mean(axis=1)
    else:
        seen = np.zeros(len(cf))
    # the most frontal view of the person among the points that see third_person_min_cells_seen of those cells
    # (or as many as any point sees)
    need = min(sc["third_person_min_cells_seen"], seen.max())
    j = max((i for i in range(len(framed)) if seen[i] >= need), key=lambda i: frontness[framed[i]])
    k = int(framed[j])
    pos = c[k]
    return {"position": pos.tolist(), "look_at": look.tolist(), "angle_person_pad_deg": float(np.degrees(ang[k])),
            "frontness": float(frontness[k]), "cells_in_sight": round(float(seen[j]), 3)}


def _views_still(world: World, pid: str, scene_name: str, out_png: Path, cfg: dict):
    """The person seen from the four medium/eye cells, with its instance mask outlined (M2 check)."""
    import hyperlux
    import imageio.v2 as imageio
    from hyperlux.camera import CameraSpec, RGB, Segmentation
    scene = load_house(scene_name, "high")
    n0, n1 = add_person(scene, world, pid, "high")
    W, H = 320, 480
    r = hyperlux.HyperLux(width=W, height=H, batch_size=4, fidelity="high",
                          cameras=(CameraSpec("c", (RGB("rgba8"), Segmentation())),))
    r.init(scene)
    hfov = math.degrees(2 * math.atan(math.tan(math.radians(cfg["camera"]["vfov_deg"]) / 2) * W / H))
    cams = []
    for side in ("front", "left", "back", "right"):
        v = View("medium", side, "eye")
        cams.append(r.camera(position=world.cell_position(pid, v), look_at=world.aim_point(pid, "medium"), fov=hfov).reshape(12))
    r.set_cameras(np.stack(cams).astype(np.float32))
    r.render()
    rgb = r.outputs[RGB("rgba8")].read()[..., :3].copy()
    seg = r.outputs[Segmentation()].read()
    mask = (seg >= n0) & (seg < n1)
    edge = mask & ~(np.roll(mask, 1, 1) & np.roll(mask, -1, 1) & np.roll(mask, 1, 2) & np.roll(mask, -1, 2))
    rgb[edge] = (0, 255, 0)
    imageio.imwrite(out_png, np.concatenate(list(rgb), axis=1))
    return {"person_pixels": [int(m.sum()) for m in mask], "instance_range": [n0, n1]}


def plot_world(world: World, grid: Grid, path: Path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    p = next(iter(world.persons.values()))
    fig, ax = plt.subplots(figsize=(7, 7))
    ext = [grid.origin[0] - grid.resolution / 2, grid.origin[0] + (grid.shape[0] - 0.5) * grid.resolution,
           grid.origin[1] - grid.resolution / 2, grid.origin[1] + (grid.shape[1] - 0.5) * grid.resolution]
    ax.imshow(np.where(grid.inside, np.where(grid.free, 1.0, 0.45), 0.15).T, origin="lower", extent=ext, cmap="gray", vmin=0, vmax=1)
    for v in ALL_VIEWS:
        x, y, _ = world.cell_position(p.id, v)
        off = {"low": -0.08, "eye": 0.0, "high": 0.08}[v.level]
        ax.plot(x + off, y + off, "o", ms=5, color="tab:green" if p.free.get(v) else "tab:red",
                mec="k" if v == p.home else "none")
    ax.plot(*p.position, "b*", ms=14)
    ax.arrow(p.position[0], p.position[1], 0.6 * math.cos(p.yaw), 0.6 * math.sin(p.yaw), color="b", width=0.03)
    ax.plot(world.start_pad[0], world.start_pad[1], "ks", ms=9)
    tp = (world.extra.get("third_person") or {}).get("position")
    if tp:
        ax.plot(tp[0], tp[1], "m^", ms=10)
    r = 3.8
    ax.set_xlim(min(p.position[0], world.start_pad[0]) - r, max(p.position[0], world.start_pad[0]) + r)
    ax.set_ylim(min(p.position[1], world.start_pad[1]) - r, max(p.position[1], world.start_pad[1]) + r)
    ax.set_aspect("equal")
    nfree = sum(bool(p.free.get(v)) for v in ALL_VIEWS)
    ax.set_title(f"{world.scene} {world.placement} seed {world.seed}: {nfree}/36 cells free (green), "
                 f"home outlined\nperson * faces arrow, pad square, third-person camera triangle", fontsize=9)
    fig.savefig(path, dpi=90, bbox_inches="tight")
    plt.close(fig)


def setup_world(scene_name: str, placement: str, seed: int, cfg: dict, out_dir: Path, high: float | None = None,
                activity: str = person_mod.STAND, pad: tuple | None = None) -> World:
    """pad: where the drone starts; chosen when not given."""
    t0 = time.time()
    out_dir.mkdir(parents=True, exist_ok=True)
    af = cfg["affordance"]
    geo_kwargs = dict(batch=af["probe_batch"], num_probes=af["num_probes"], image=af["visibility_image"],
                      visibility_fov_deg=af["visibility_fov_deg"], ring_half_angle_deg=af["ring_half_angle_deg"])
    # 1. placement, without the person
    house = load_house(scene_name, "low")
    geo = Geometry(house, None, **geo_kwargs)
    act = None if activity == person_mod.STAND else person_mod.load(activity)
    seated = act is not None and act.seated
    if (placement == "seat") != seated:
        raise ValueError(f"placement {placement!r} with activity {activity!r}: seated activities, and only they, take the seat placement")
    place = (choose_seat(geo, house, seed, cfg, act) if seated
             else choose_placement(geo, house, placement, seed, cfg, 0.0 if act is None else person_mod.reach(activity)))
    up, _ = geo.vertical([[*place["xy"], place["floor_z"] + 1.5]], +1)
    ceiling = place["floor_z"] + 1.5 + float(up[0])
    del geo, house
    lattice = lattice_from_config(cfg)
    if high is not None:
        lattice["level_height"]["high"] = high
    lift = place.get("z_offset", 0.0)
    height = cfg["scene"]["person_height"] if act is None else float(act.head_top[0]) + lift
    person = Person(id="person_1", room="house", position=tuple(place["xy"]), floor_z=place["floor_z"],
                    yaw=place["yaw"], height=height, activity=activity, z_offset=lift)
    world = World(scene=scene_name, placement=placement, seed=seed, lattice=lattice, start_pad=(0.0, 0.0, 0.0),
                  persons={"person_1": person})
    # 2. the house with the person
    house = load_house(scene_name, "low")
    person.instance_range = add_person(house, world, "person_1", "low")
    geo = Geometry(house, person.instance_range, **geo_kwargs)
    if act is not None:
        geo.add_body(person_mod.motion_cloud(person, cfg["scene"]["body_cloud_step"]))
    grid = build_grid(geo, person.floor_z, cfg)
    # connectivity on the grid the drone flies: grid paths keep out of the disc around the person
    grid.keep_out(person.position, person_keep_out(cfg))
    near = grid.component(world.cell_position("person_1", View("medium", "front", "eye")))
    if not near.any():   # the home-side cell may be blocked: use the largest component touching the person's ring
        best = np.zeros(grid.shape, bool)
        for v in ALL_VIEWS:
            comp = grid.component(world.cell_position("person_1", v))
            if comp.sum() > best.sum():
                best = comp
        near = best
    world.start_pad = pad or choose_pad(geo, grid, near, world, "person_1", cfg)
    component = grid.component(world.start_pad)
    detail = affordances(world, "person_1", geo, grid, component, cfg)
    world.extra = {"placement": place, "ceiling_z": ceiling, "cells": detail, "grid_file": "grid.npz",
                   "person_model": person_assembly("low", activity)[1]}
    try:
        world.extra["third_person"] = choose_third_person(geo, grid, world, "person_1", cfg)
    except RuntimeError as e:        # only the third-person video needs this camera, the drone does not
        world.extra["third_person"], world.extra["third_person_missing"] = None, str(e)
    grid.save(out_dir / "grid.npz")
    del geo, house      # free the GPU before the high-fidelity renderer of the views still
    world.extra["views_check"] = _views_still(world, "person_1", scene_name, out_dir / "views.png", cfg)
    world.extra["setup_seconds"] = round(time.time() - t0, 1)
    world.save(out_dir / "world.json")
    plot_world(world, grid, out_dir / "world.png")
    return world


def world_dir(scene_name: str, placement: str, seed: int, activity: str = person_mod.STAND) -> Path:
    tag = placement if activity == person_mod.STAND else f"{placement}_{activity}"
    return REPO / "outputs" / "worlds" / scene_name / f"{tag}_s{seed}"


def ensure_world(scene_name: str, placement: str, seed: int, cfg: dict,
                 activity: str = person_mod.STAND) -> tuple[World, Path]:
    """The cached world.json for (scene, placement, seed, activity), computing it when missing. The high level
    is decided on the open placement of the standing person: if no high cell is free there, high = ceiling -
    margin (not below the floor value) for every placement and activity of that scene and seed. A random spot
    decides for itself."""
    d = world_dir(scene_name, placement, seed, activity)
    if (d / "world.json").exists():
        return World.load(d / "world.json"), d
    high = None
    own = placement == "random" or (placement == "open" and activity == person_mod.STAND)
    if not own:
        open_world, _ = ensure_world(scene_name, "open", seed, cfg)
        high = open_world.lattice["level_height"]["high"]
    world = setup_world(scene_name, placement, seed, cfg, d, high, activity)
    if own and not any(world.is_free("person_1", v) for v in ALL_VIEWS if v.level == "high"):
        lat = cfg["lattice"]
        new_high = max(lat["high_min_height"], world.extra["ceiling_z"] - world.persons["person_1"].floor_z - lat["high_ceiling_margin"])
        if new_high < world.lattice["level_height"]["high"]:
            world = setup_world(scene_name, placement, seed, cfg, d, round(new_high, 3), activity)
            world.extra["high_lowered"] = {"from": cfg["lattice"]["level_height"]["high"], "to": round(new_high, 3)}
            world.save(d / "world.json")
    return world, d


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scene", default="ProcTHOR-Train-72")
    ap.add_argument("--placement", default="open", choices=["open", "near_wall", "random", "seat"])
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--activity", default=person_mod.STAND, choices=[person_mod.STAND, *person_mod.names()])
    ap.add_argument("--config", default=str(REPO / "configs" / "default.yaml"))
    args = ap.parse_args()
    world, d = ensure_world(args.scene, args.placement, args.seed, load_config(args.config), args.activity)
    p = world.persons["person_1"]
    free = [v for v in ALL_VIEWS if p.free[v]]
    print(json.dumps({"dir": str(d), "home": p.home.key() if p.home else None, "free": len(free),
                      "clear_pairs": len(p.clear), "high": world.lattice["level_height"]["high"],
                      "medium_eye_sides_free": {s: p.free[View("medium", s, "eye")] for s in ("front", "left", "back", "right")},
                      "placement": world.extra["placement"]}, indent=1))


if __name__ == "__main__":
    main()
