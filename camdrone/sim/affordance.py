"""Clearance and line of sight, the only geometry the project needs, both computed with the renderer.

One renderer serves every query: a batch of 32x32 instance-segmentation cameras with probes.
- clearance(points): K probe rays over the full sphere from each point; the minimum hit distance. A person with an
  activity also takes up every place the body reaches during the motion.
- visible(points, targets): the centre pixel of a camera at the point looking at the target is the person.
"""
from __future__ import annotations

import math
from collections import deque

import numpy as np

MISS = 0xFFFFFFFF


def probe_directions(num_probes: int) -> np.ndarray:
    """Probe ray directions in the camera's (forward, left, up) frame: probe 0 is the principal axis,
    the rest a Fibonacci sphere (hyperlux's fixed set)."""
    i = np.arange(num_probes, dtype=np.float64)
    cos_i = 1.0 - 2.0 * (i + 0.5) / num_probes
    sin_i = np.sqrt(np.maximum(0.0, 1.0 - cos_i ** 2))
    golden = (1.0 + math.sqrt(5.0)) / 2.0
    theta = 2.0 * math.pi * np.mod(i / golden, 1.0)
    d = np.stack([sin_i * np.cos(theta), sin_i * np.sin(theta), cos_i], axis=1)
    d[0] = (1.0, 0.0, 0.0)
    return d


class Geometry:
    def __init__(self, scene, person_range=None, *, batch: int = 256, num_probes: int = 1024,
                 image: int = 32, visibility_fov_deg: float = 10.0, ring_half_angle_deg: float = 8.0):
        import hyperlux
        from hyperlux.camera import CameraSpec, Probes, Segmentation
        self.hl = hyperlux
        self.Probes, self.Segmentation = Probes, Segmentation
        self.batch = batch
        self.image = image
        self.fov = visibility_fov_deg
        self.person_range = person_range
        self.body = None
        self.renderer = hyperlux.HyperLux(width=image, height=image, batch_size=batch, num_probes=num_probes,
                                          fidelity="low", anti_aliasing_grid=1,
                                          cameras=(CameraSpec("geometry", (Segmentation(), Probes())),))
        self.renderer.init(scene)
        self.renderer.generate_probe_directions()
        self.directions = probe_directions(num_probes)           # for a camera looking along +x with up +z
        self.ring = np.abs(self.directions[:, 2]) < math.sin(math.radians(ring_half_angle_deg))
        self.ring[0] = True
        self.bounds = self.renderer.scene_bounds

    # ------------------------------------------------------------------------------------------------
    def _cameras(self, points, targets, up=(0.0, 0.0, 1.0)):
        cams = np.zeros((self.batch, 12), np.float32)
        cams[:, 3:6] = (1.0, 0.0, 0.0)   # unused rows: harmless default ray basis
        cams[:, 6:9] = (0.0, -1.0, 0.0)
        cams[:, 9:12] = (0.0, 0.0, -1.0)
        for i, (p, t) in enumerate(zip(points, targets)):
            cams[i] = self.renderer.camera(position=tuple(map(float, p)), look_at=tuple(map(float, t)),
                                           up=up, fov=self.fov).reshape(12)
        return cams

    def _probe(self, points, targets, up=(0.0, 0.0, 1.0)):
        """(distances (N, K), centre-pixel instance ids (N,)) for cameras at points looking at targets."""
        points = np.asarray(points, np.float64).reshape(-1, 3)
        targets = np.asarray(targets, np.float64).reshape(-1, 3)
        dists, centres = [], []
        c = self.image // 2
        for s in range(0, len(points), self.batch):
            p, t = points[s:s + self.batch], targets[s:s + self.batch]
            self.renderer.set_cameras(self._cameras(p, t, up))
            self.renderer.render()
            self.renderer.probe()
            dists.append(self.renderer.outputs[self.Probes()].distance.read()[:len(p)])
            centres.append(self.renderer.outputs[self.Segmentation()].read()[:len(p), c, c])
        if not dists:
            return np.zeros((0, len(self.directions))), np.zeros((0,), np.uint32)
        return np.concatenate(dists), np.concatenate(centres)

    # ------------------------------------------------------------------------------------------------
    def clearance(self, points) -> np.ndarray:
        """Distance from each point to the nearest surface (minimum over the probe rays), and to every place the
        moving body reaches (see add_body)."""
        points = np.asarray(points, np.float64).reshape(-1, 3)
        d, _ = self._probe(points, points + (1.0, 0.0, 0.0))
        d = d.min(axis=1)
        return d if self.body is None else np.minimum(d, self._body_distance(points))

    def add_body(self, cloud: np.ndarray):
        """Count the places the moving body reaches (cloud, world points) as occupied in clearance(): the scene
        itself only holds the activity's first frame."""
        self.body_centre = cloud.mean(0)
        self.body = (cloud - self.body_centre).astype(np.float32)
        self.body_reach = float(np.linalg.norm(self.body[:, :2], axis=1).max())

    def _body_distance(self, points: np.ndarray) -> np.ndarray:
        """Distance to the moving body for points within 1 m of its reach; inf for the others."""
        out = np.full(len(points), np.inf)
        local = (points - self.body_centre).astype(np.float32)
        near = np.nonzero(np.linalg.norm(local[:, :2], axis=1) < self.body_reach + 1.0)[0]
        sq = (self.body ** 2).sum(1)
        for k in range(0, len(near), 256):
            i = near[k:k + 256]
            q = local[i]
            out[i] = np.sqrt(np.maximum(0.0, ((q ** 2).sum(1)[:, None] + sq[None] - 2 * q @ self.body.T).min(1)))
        return out

    def horizontal(self, points) -> tuple[np.ndarray, np.ndarray]:
        """Distances along the near-horizontal probe rays: (distances (N, R), world yaw of each ray (R,))."""
        points = np.asarray(points, np.float64).reshape(-1, 3)
        d, _ = self._probe(points, points + (1.0, 0.0, 0.0))
        dirs = self.directions[self.ring]
        return d[:, self.ring], np.arctan2(dirs[:, 1], dirs[:, 0])

    def vertical(self, points, direction: int) -> tuple[np.ndarray, np.ndarray]:
        """Distance straight down (direction=-1) or up (+1) along the principal axis, and the instance hit."""
        points = np.asarray(points, np.float64).reshape(-1, 3)
        d, centre = self._probe(points, points + (0.0, 0.0, float(direction)), up=(1.0, 0.0, 0.0))
        return d[:, 0], centre

    def visible(self, points, targets) -> np.ndarray:
        """True where the person is the centre pixel of a camera at the point looking at the target."""
        if self.person_range is None:
            raise RuntimeError("visibility needs the person's instance range")
        _, centre = self._probe(points, targets)
        n0, n1 = self.person_range
        return (centre >= n0) & (centre < n1)

    def line_of_sight(self, points, targets, margin: float = 0.2) -> np.ndarray:
        """True where nothing blocks the straight line from the point to within `margin` of the target."""
        points = np.asarray(points, np.float64).reshape(-1, 3)
        targets = np.asarray(targets, np.float64).reshape(-1, 3)
        d, _ = self._probe(points, targets)
        return d[:, 0] >= np.linalg.norm(targets - points, axis=1) - margin


def person_keep_out(cfg: dict) -> float:
    """Radius of the disc around a person that the nodes of grid paths avoid: the monitor's distance plus a
    margin. The path flown runs straight between nodes and ends at the cells, so it can pass a few cm closer."""
    return cfg["monitor"]["min_person_distance"] + cfg["executor"]["path_person_margin"]


# ----------------------------------------------------------------------------------------------------
class Grid:
    """2-D grid over the scene at one height: clearance, inside-the-house flag, connectivity."""

    def __init__(self, origin, resolution, shape, clearance, inside, min_clearance):
        self.origin = np.asarray(origin, np.float64)       # (x0, y0) of cell (0, 0)
        self.resolution = float(resolution)
        self.shape = tuple(shape)                          # (nx, ny)
        self.clearance = clearance                         # (nx, ny)
        self.inside = inside                               # (nx, ny) bool: floor below
        self.free = inside & (clearance >= min_clearance)

    def index(self, xy):
        ij = np.floor((np.asarray(xy, np.float64)[..., :2] - self.origin) / self.resolution + 0.5).astype(int)
        return np.clip(ij, 0, np.array(self.shape) - 1)

    def position(self, ij):
        return self.origin + np.asarray(ij, np.float64) * self.resolution

    def neighbours(self, i, j):
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                if di == 0 and dj == 0:
                    continue
                a, b = i + di, j + dj
                if not (0 <= a < self.shape[0] and 0 <= b < self.shape[1]) or not self.free[a, b]:
                    continue
                if di and dj and not (self.free[i + di, j] and self.free[i, j + dj]):
                    continue   # no corner cutting
                yield a, b, math.hypot(di, dj)

    def component(self, start) -> np.ndarray:
        comp = np.zeros(self.shape, bool)
        i, j = (int(v) for v in self.index(start))
        if not self.free[i, j]:
            return comp
        comp[i, j] = True
        queue = deque([(i, j)])
        while queue:
            i, j = queue.popleft()
            for a, b, _ in self.neighbours(i, j):
                if not comp[a, b]:
                    comp[a, b] = True
                    queue.append((a, b))
        return comp

    def nearest_free(self, xy):
        """The free node nearest a point; None if no node is free."""
        ii, jj = np.nonzero(self.free)
        if not len(ii):
            return None
        d = np.linalg.norm(self.position(np.column_stack([ii, jj])) - np.asarray(xy, np.float64)[:2], axis=1)
        k = int(np.argmin(d))
        return int(ii[k]), int(jj[k])

    def keep_out(self, centre_xy, radius: float):
        """Mark the nodes within `radius` of a point as not free (the person's keep-out disc)."""
        ii, jj = np.meshgrid(np.arange(self.shape[0]), np.arange(self.shape[1]), indexing="ij")
        xy = self.position(np.stack([ii, jj], axis=-1))
        self.free = self.free & (np.linalg.norm(xy - np.asarray(centre_xy, float)[:2], axis=-1) >= radius)

    def shortest_path(self, start_xy, goal_xy) -> list | None:
        """Shortest 8-connected path between the free nodes nearest two points (Dijkstra); list of (x, y)."""
        import heapq
        s, g = self.nearest_free(start_xy), self.nearest_free(goal_xy)
        if s is None or g is None:
            return None
        dist = {s: 0.0}
        prev = {}
        heap = [(0.0, s)]
        while heap:
            d, u = heapq.heappop(heap)
            if u == g:
                break
            if d > dist[u]:
                continue
            for a, b, w in self.neighbours(*u):
                nd = d + w
                if nd < dist.get((a, b), float("inf")):
                    dist[(a, b)] = nd
                    prev[(a, b)] = u
                    heapq.heappush(heap, (nd, (a, b)))
        if g not in dist:
            return None
        path = [g]
        while path[-1] != s:
            path.append(prev[path[-1]])
        return [tuple(self.position(ij)) for ij in path[::-1]]

    def save(self, path):
        np.savez_compressed(path, origin=self.origin, resolution=self.resolution, shape=np.array(self.shape),
                            clearance=self.clearance, inside=self.inside, free=self.free)

    @staticmethod
    def load(path, min_clearance):
        z = np.load(path)
        grid = Grid(z["origin"], float(z["resolution"]), tuple(z["shape"]), z["clearance"], z["inside"], min_clearance)
        return grid
