"""Reference trajectories: one segment per primitive, sampled at the simulator's dt, computed before flight.

Moves around a person interpolate in the person's cylindrical frame (r, az, h) with the minimum-jerk
profile s(u) = 10u^3 - 15u^4 + 6u^5. NAVIGATETO and LAND follow shortest paths on the clearance grid at eye height,
one straight move per piece, stopping and turning on the spot at each vertex. Every move is stretched in time where
needed to keep its peak acceleration within trajectories.max_acceleration.
Each sample carries the drone position, its yaw, the camera's aim point and the camera's vertical fov.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import primitives as P
from .world import DISTS, INITIAL_STATE, LEVELS, SIDES, View, World, neighbours


def min_jerk(u):
    u = np.clip(u, 0.0, 1.0)
    return 10 * u ** 3 - 15 * u ** 4 + 6 * u ** 5


def wrap(a):
    return (np.asarray(a) + math.pi) % (2 * math.pi) - math.pi


@dataclass
class Segment:
    index: int                      # plan step index (-1 for the lens reset after DOLLYZOOM)
    primitive: str
    person: str | None
    pos: np.ndarray                 # (N, 3)
    yaw: np.ndarray                 # (N,)
    aim: np.ndarray                 # (N, 3) camera aim point
    vfov: np.ndarray                # (N,) vertical field of view, degrees
    recording: bool                 # recording on while this segment flies
    view_start: View | None = None
    view_end: View | None = None
    shot: str | None = None         # the shot this primitive captures, if any
    settle: bool = True             # hold the final setpoint until the drone settles
    info: dict = field(default_factory=dict)

    @property
    def duration_steps(self) -> int:
        return len(self.pos)


def view_height(r, dz, vfov_deg):
    """Metres of an upright person the picture is high: distance x lens, for a camera at horizontal distance r and dz
    above its aim point. Looking down (or up) foreshortens the person, by the cosine of the pitch, and lengthens the
    line of sight by the same factor."""
    return 2 * np.tan(np.radians(vfov_deg) / 2) * (r ** 2 + dz ** 2) / r


class Builder:
    def __init__(self, world: World, grid, cfg: dict, dt: float, field):
        """grid: the 2-D clearance grid at eye height (with the person's keep-out); field: the 3-D clearance
        field of the world (sim/mppi.py ClearanceField), used to check moves off the eye-height grid."""
        self.world, self.grid, self.cfg, self.dt, self.field = world, grid, cfg, dt, field
        self.min_clearance = cfg["affordance"]["min_clearance"]
        self.tr = cfg["trajectories"]
        self.vfov0 = cfg["camera"]["vfov_deg"]
        self.pad = np.array(world.start_pad, float) + (0.0, 0.0, cfg["executor"]["rest_height"])
        self.eye = cfg["lattice"]["level_height"]["eye"]
        self.eye_z = world.persons[next(iter(world.persons))].floor_z + self.eye

    # --- helpers ------------------------------------------------------------------------------------
    def _n(self, duration: float) -> int:
        return max(1, int(math.ceil(duration / self.dt)))

    def _u(self, duration: float) -> np.ndarray:
        n = self._n(duration)
        return np.arange(1, n + 1) / n        # samples after the start, ending exactly on 1

    def _progress(self, duration: float, curve, limit: float) -> np.ndarray:
        """Minimum-jerk progress s (0 -> 1) of the move curve(s) -> (N, d), over `duration` or longer: the
        move is stretched in time until its peak acceleration is within `limit` (at a fixed path the
        acceleration scales as 1 / duration^2, so one stretch is exact)."""
        u = np.linspace(0.0, 1.0, 201)
        peak = float(np.linalg.norm(np.diff(curve(min_jerk(u)), 2, axis=0), axis=1).max()) / (duration / 200) ** 2
        return min_jerk(self._u(duration * math.sqrt(max(1.0, peak / limit))))

    def cylindrical(self, pid: str, view: View):
        lat = self.world.lattice
        return (lat["dist_radius"][view.dist], math.radians(lat["side_azimuth_deg"][view.side]),
                lat["level_height"][view.level])

    def point(self, pid: str, r: np.ndarray, az: np.ndarray, h: np.ndarray) -> np.ndarray:
        p = self.world.persons[pid]
        a = p.yaw + az
        return np.column_stack([p.position[0] + r * np.cos(a), p.position[1] + r * np.sin(a), p.floor_z + h])

    def face_yaw(self, pid: str, pos: np.ndarray) -> np.ndarray:
        p = self.world.persons[pid]
        return np.arctan2(p.position[1] - pos[:, 1], p.position[0] - pos[:, 0])

    def aim(self, pid: str, dist: str) -> np.ndarray:
        return np.array(self.world.aim_point(pid, dist), float)

    def turn(self, pos, yaw0: float, yaw1: float):
        """Turn on the spot from yaw0 to yaw1 at the turn rate (minimum-jerk), slower where a small turn would
        exceed the yaw acceleration limit."""
        delta = float(wrap(yaw1 - yaw0))
        if abs(delta) < 1e-3:
            return np.zeros((0, 3)), np.zeros(0)
        s = self._progress(abs(delta) / math.radians(self.tr["turn_rate_deg"]), lambda s: (delta * s)[:, None],
                           math.radians(self.tr["max_yaw_acceleration_deg"]))
        return np.repeat(np.asarray(pos, float)[None], len(s), axis=0), yaw0 + delta * s

    # --- moves around a person ----------------------------------------------------------------------
    def move(self, step_name: str, pid: str, a: View, b: View, times: int = 1):
        """The reference of a movement from view a to view b; `times` quarter turns for an arc."""
        r0, az0, h0 = self.cylindrical(pid, a)
        r1, az1, h1 = self.cylindrical(pid, b)
        if step_name == "ORBIT":
            az1 = az0 + 2 * math.pi                       # towards the camera's right: azimuth increases
            duration = r0 * 2 * math.pi / self.tr["arc_speed"]
        elif step_name in ("ARCLEFT", "ARCRIGHT"):
            az1 = az0 + times * (math.pi / 2 if step_name == "ARCRIGHT" else -math.pi / 2)
            duration = r0 * times * (math.pi / 2) / self.tr["arc_speed"]
        elif step_name in ("PUSHIN", "PULLOUT", "DOLLYZOOM"):
            duration = max(abs(r1 - r0) / self.tr["radial_speed"], self.tr["radial_min_duration"])
        elif step_name in ("RISE", "LOWER"):
            duration = abs(h1 - h0) / self.tr["vertical_speed"]
        else:
            raise ValueError(step_name)
        s = self._progress(duration, lambda s: self.point(pid, r0 + (r1 - r0) * s, az0 + (az1 - az0) * s, h0 + (h1 - h0) * s),
                           self.tr["max_acceleration"])
        r, az, h = r0 + (r1 - r0) * s, az0 + (az1 - az0) * s, h0 + (h1 - h0) * s
        pos = self.point(pid, r, az, h)
        aim = self.aim(pid, a.dist)[None] + s[:, None] * (self.aim(pid, b.dist) - self.aim(pid, a.dist))[None]
        if step_name == "DOLLYZOOM":
            # the person keeps size and place in frame: the lens follows the distance, the aim point stays put
            aim = np.repeat(self.aim(pid, a.dist)[None], len(s), 0)
            dz = pos[:, 2] - self.cfg["camera"]["mount_below_drone"] - aim[:, 2]
            seen = view_height(r, dz, self.vfov0)
            vfov = np.degrees(2 * np.arctan(math.tan(math.radians(self.vfov0) / 2) * seen[0] / seen))
        else:
            vfov = np.full(len(s), self.vfov0)
        return pos, self.face_yaw(pid, pos), aim, vfov, {"radius": r}

    def hover(self, pos, yaw: float, aim, duration: float, vfov=None):
        n = self._n(duration)
        vf = np.full(n, self.vfov0) if vfov is None else vfov
        return np.repeat(np.asarray(pos, float)[None], n, 0), np.full(n, yaw), np.repeat(np.asarray(aim, float)[None], n, 0), vf

    # --- paths on the grid ----------------------------------------------------------------------------
    def grid_path(self, start_xy, goal_xy) -> np.ndarray:
        path = self.grid.shortest_path(start_xy, goal_xy)
        if path is None:
            raise RuntimeError(f"no grid path from {np.round(start_xy, 2)} to {np.round(goal_xy, 2)}")
        pts = [np.asarray(start_xy, float)] + [np.asarray(p, float) for p in path[1:-1]] + [np.asarray(goal_xy, float)]
        return self._shortcut(np.array(pts))

    def _segment_free(self, a, b) -> bool:
        n = max(2, int(np.linalg.norm(b - a) / 0.05) + 1)
        pts = a + np.linspace(0, 1, n)[:, None] * (b - a)
        ij = self.grid.index(pts)
        return bool(self.grid.free[ij[:, 0], ij[:, 1]].all())

    def _shortcut(self, pts: np.ndarray) -> np.ndarray:
        out = [pts[0]]
        i = 0
        while i < len(pts) - 1:
            j = len(pts) - 1
            while j > i + 1 and not self._segment_free(pts[i], pts[j]):
                j -= 1
            out.append(pts[j])
            i = j
        return np.array(out)

    def along(self, xy: np.ndarray, z: float, speed: float, yaw: float):
        """Travel along a polyline at height z, one straight move per piece: the drone stops at each vertex
        and turns on the spot to the next piece's heading, so the reference never turns a corner at speed.
        Returns the parts and the final yaw."""
        parts = []
        for a, b in zip(xy[:-1], xy[1:]):
            if np.linalg.norm(b - a) < 1e-3:
                continue
            heading = yaw + float(wrap(math.atan2(b[1] - a[1], b[0] - a[0]) - yaw))
            a3, b3 = np.array([a[0], a[1], z]), np.array([b[0], b[1], z])
            parts += [self.turn(a3, yaw, heading), self.straight(a3, b3, heading, speed, self.tr["vertical_speed"])]
            yaw = heading
        return parts, yaw

    def straight(self, a, b, yaw: float, speed_h: float, speed_v: float):
        """Minimum-jerk straight move from a to b holding the yaw."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        if np.linalg.norm(b - a) < 1e-3:
            return np.zeros((0, 3)), np.zeros(0)
        s = self._progress(max(np.linalg.norm(b[:2] - a[:2]) / speed_h, abs(b[2] - a[2]) / speed_v),
                           lambda s: a[None] + s[:, None] * (b - a)[None], self.tr["max_acceleration"])
        return a[None] + s[:, None] * (b - a)[None], np.full(len(s), yaw)

    def segment_clear(self, a, b) -> bool:
        """The straight segment a-b keeps the drone clearance in the 3-D field, or at least the clearance of
        its ends where those are lower (a drone next to the floor or to whatever stopped it)."""
        a, b = np.asarray(a, float), np.asarray(b, float)
        n = max(2, int(np.linalg.norm(b - a) / 0.05) + 1)
        c = self.field.query(a + np.linspace(0, 1, n)[:, None] * (b - a))
        return bool(c.min() >= min(self.min_clearance, c[0], c[-1]) - self.tr["clearance_tolerance"])

    def connect(self, p):
        """For a drone off the lattice (emergency landing): the eye-height point over a free grid node within
        connect_radius of p, nearest to p and joined to it by a clear straight segment. Only nodes with a grid
        path to the pad count: the disc around the person can cut small pockets off."""
        p = np.asarray(p, float)
        ii, jj = np.nonzero(self.grid.free & self.grid.component(self.pad))
        xy = self.grid.position(np.column_stack([ii, jj]))
        near = np.linalg.norm(xy - p[:2], axis=1) <= self.tr["connect_radius"]
        cand = np.column_stack([xy[near], np.full(int(near.sum()), self.eye_z)])
        for q in cand[np.argsort(np.linalg.norm(cand - p, axis=1))]:
            if self.segment_clear(p, q):
                return q
        raise RuntimeError(f"no clear connection from {np.round(p, 2)} to the eye-height grid")

    def lattice_route(self, pid: str, view: View) -> list[View]:
        """The shortest chain of clear lattice moves (verified segments) from `view` to a free eye-level cell
        of person pid: [view, ..., eye cell]. A cell the plan reached by lattice moves always has one,
        because it got there from an eye-level cell through clear pairs, which are clear both ways."""
        import heapq
        pos = lambda v: np.array(self.world.cell_position(pid, v))
        best, prev, heap, n = {view: 0.0}, {}, [(0.0, 0, view)], 1
        while heap:
            d, _, v = heapq.heappop(heap)
            if d > best[v]:
                continue
            if v.level == "eye":
                route = [v]
                while route[-1] in prev:
                    route.append(prev[route[-1]])
                return route[::-1]
            for u in neighbours(v):
                if self.world.is_free(pid, u) and self.world.is_clear(pid, v, u):
                    nd = d + float(np.linalg.norm(pos(u) - pos(v)))
                    if nd < best.get(u, float("inf")):
                        best[u], prev[u] = nd, v
                        heapq.heappush(heap, (nd, n, u)); n += 1
        raise RuntimeError(f"no clear lattice route from {view} to eye level for {pid}")

    def route_moves(self, pid: str, route: list[View]):
        """The lattice moves along a route of adjacent views, as (positions, yaws) parts."""
        parts = []
        for a, b in zip(route, route[1:]):
            if a.side != b.side:
                name = "ARCRIGHT" if SIDES[(SIDES.index(a.side) + 1) % 4] == b.side else "ARCLEFT"
            elif a.dist != b.dist:
                name = "PUSHIN" if DISTS.index(b.dist) < DISTS.index(a.dist) else "PULLOUT"
            else:
                name = "RISE" if LEVELS.index(b.level) > LEVELS.index(a.level) else "LOWER"
            pos, yaw, _, _, _ = self.move(name, pid, a, b)
            parts.append((pos, yaw))
        return parts

    def travel(self, pos, yaw: float, goal, speed: float):
        """Shortest grid path at eye height (the height the grid was computed at) between two eye-height
        points (see along). Returns the parts and the final yaw."""
        return self.along(self.grid_path(np.asarray(pos)[:2], np.asarray(goal)[:2]), self.eye_z, speed, yaw)

    def to_eye(self, pid: str, view: View, pos, yaw: float):
        """From a cell off eye level to an eye-height point of the grid: the lattice route when there is one,
        otherwise a clear straight segment to a nearby free grid node. Returns (parts, eye point)."""
        try:
            route = self.lattice_route(pid, view)
        except RuntimeError:
            q = self.connect(pos)
            return [self.straight(pos, q, yaw, self.tr["navigate_speed"], self.tr["vertical_speed"])], q
        return self.route_moves(pid, route), np.array(self.world.cell_position(pid, route[-1]), float)

    def navigate(self, pid_from: str | None, view_from: View | None, pos, yaw: float, pid: str, home: View):
        """NAVIGATETO: to eye level where the drone is off it, the grid path at eye height, then to the home
        cell where it is off eye level (the same way in reverse), then the turn to face pid."""
        parts = []
        if view_from is not None and view_from.level != "eye":
            parts, pos = self.to_eye(pid_from, view_from, pos, yaw)
            yaw = float(parts[-1][1][-1])
        goal = np.array(self.world.cell_position(pid, home), float)
        back, entry = None, goal
        if home.level != "eye":
            try:
                back = self.lattice_route(pid, home)[::-1]          # eye-level cell -> ... -> home
                entry = np.array(self.world.cell_position(pid, back[0]), float)
            except RuntimeError:
                entry = self.connect(goal)
        legs, yaw = self.travel(pos, yaw, entry, self.tr["navigate_speed"])
        parts += legs
        if back is not None:
            moves = self.route_moves(pid, back)
            parts += [self.turn(entry, yaw, float(moves[0][1][0]))] + moves
            yaw = float(moves[-1][1][-1])
        elif home.level != "eye":
            parts.append(self.straight(entry, goal, yaw, self.tr["navigate_speed"], self.tr["vertical_speed"]))
        parts.append(self.turn(goal, yaw, float(self.face_yaw(pid, goal[None])[0])))
        return parts

    def land(self, index: int, pos, yaw: float, aim, vfov: float, recording: bool, view0=None, pid=None) -> Segment:
        """Shortest grid path back above the pad at eye height, then straight down. From a lattice cell off
        eye level the drone first takes lattice moves to eye level. Off the lattice (emergency landing, no
        view0) it moves straight over the pad at its height when near the pad and the move is clear, and
        otherwise joins the eye-height grid through a clear straight segment."""
        pos = np.asarray(pos, float)
        tr = self.tr
        over = np.array([self.pad[0], self.pad[1], self.eye_z])
        parts = []
        if view0 is None:
            low = np.array([self.pad[0], self.pad[1], min(pos[2], self.eye_z)])
            if np.linalg.norm(self.pad[:2] - pos[:2]) <= tr["connect_radius"] and self.segment_clear(pos, low):
                parts.append(self.straight(pos, low, yaw, tr["land_horizontal_speed"], tr["vertical_speed"]))
                over = low
            else:
                q = self.connect(pos)
                parts.append(self.straight(pos, q, yaw, tr["land_horizontal_speed"], tr["vertical_speed"]))
                legs, yaw = self.travel(q, yaw, over, tr["land_horizontal_speed"])
                parts += legs
        else:
            if view0.level != "eye":
                parts, pos = self.to_eye(pid, view0, pos, yaw)
                yaw = float(parts[-1][1][-1])
            legs, yaw = self.travel(pos, yaw, over, tr["land_horizontal_speed"])
            parts += legs
        parts.append(self.straight(over, self.pad, yaw, tr["land_horizontal_speed"], tr["land_vertical_speed"]))
        p, y = _join(parts, pos, yaw)
        return Segment(index, "LAND", None, p, y, np.repeat(np.asarray(aim, float)[None], len(p), 0),
                       np.full(len(p), vfov), recording, view0, None)

    # --- the whole plan ------------------------------------------------------------------------------
    def build(self, steps: list[dict]) -> list[Segment]:
        segments: list[Segment] = []
        state = INITIAL_STATE
        first = next(iter(self.world.persons))
        pos = self.pad.copy()
        yaw = float(self.face_yaw(first, pos[None])[0])
        aim = self.aim(first, "medium")
        vfov = self.vfov0
        i = -1
        while i + 1 < len(steps):
            i += 1
            step = steps[i]
            name, pid = step["primitive"], step.get("arg")
            before = state
            state = P.apply(state, step, self.world)
            times = 1
            while name in P.MOVES and i + 1 < len(steps) and steps[i + 1] == step:     # one longer movement
                i += 1
                times += 1
                state = P.apply(state, step, self.world)
            view0, view1 = before.view(), state.view()
            seg = None
            if name in ("STARTRECORDING", "STOPRECORDING"):
                seg = Segment(i, name, None, pos[None], np.array([yaw]), aim[None], np.array([vfov]), state.recording,
                              view0, view1, settle=False)
            elif name == "TAKEOFF":
                z1 = self.eye_z
                up = lambda s: np.column_stack([np.full(len(s), pos[0]), np.full(len(s), pos[1]), pos[2] + (z1 - pos[2]) * s])
                p = up(self._progress((z1 - pos[2]) / self.tr["takeoff_speed"], up, self.tr["max_acceleration"]))
                seg = Segment(i, name, None, p, np.full(len(p), yaw), np.repeat(aim[None], len(p), 0),
                              np.full(len(p), vfov), state.recording, view0, view1)
            elif name == "NAVIGATETO":
                goal = np.array(self.world.cell_position(pid, view1), float)
                pid0 = before.facing[0] if before.facing else None
                p, y = _join(self.navigate(pid0, view0, pos, yaw, pid, view1), goal, yaw)
                new_aim = self.aim(pid, view1.dist)
                seg = Segment(i, name, pid, p, y, np.repeat(new_aim[None], len(p), 0), np.full(len(p), vfov),
                              state.recording, view0, view1)
            elif name == "LAND":
                seg = self.land(i, pos, yaw, aim, vfov, state.recording, view0,
                                before.facing[0] if before.facing else None)
            elif name == "TAKEPHOTO":
                p, y, a, vf = self.hover(pos, yaw, aim, self.cfg["executor"]["photo_settle"])
                seg = Segment(i, name, pid, p, y, a, vf, state.recording, view0, view1, shot="photo")
            elif name == "HOLD":
                p, y, a, vf = self.hover(pos, yaw, aim, self.tr["hold_duration"])
                seg = Segment(i, name, pid, p, y, a, vf, state.recording, view0, view1, shot="hold")
            else:   # ORBIT, DOLLYZOOM and the six moves
                p, y, a, vf, info = self.move(name, pid, view0, view1, times)
                recorded = name in ("ORBIT", "DOLLYZOOM") or before.recording
                seg = Segment(i, name, pid, p, y, a, vf, state.recording, view0, view1,
                              shot=name.lower() if recorded else None, info=info)
            segments.append(seg)
            pos, yaw, aim, vfov = seg.pos[-1].copy(), float(seg.yaw[-1]), seg.aim[-1].copy(), float(seg.vfov[-1])
            if name == "DOLLYZOOM":
                # lens reset: at once when recording stops next, otherwise eased over dolly_lens_ease
                nxt = steps[i + 1]["primitive"] if i + 1 < len(steps) else None
                if nxt in (None, "STOPRECORDING"):
                    vfov = self.vfov0
                else:
                    s = min_jerk(self._u(self.cfg["executor"]["dolly_lens_ease"]))
                    vf = vfov + (self.vfov0 - vfov) * s
                    a = aim[None] + s[:, None] * (self.aim(pid, view1.dist) - aim)[None]
                    p, y, _, _ = self.hover(pos, yaw, aim, self.cfg["executor"]["dolly_lens_ease"])
                    segments.append(Segment(i, "LENSRESET", pid, p[:len(vf)], y[:len(vf)], a, vf,
                                            state.recording, view1, view1, settle=False))
                vfov, aim = self.vfov0, self.aim(pid, view1.dist)
        return segments


def _join(parts, pos, yaw):
    """Concatenate (positions, yaws) parts; a single sample at pos when every part is empty."""
    parts = [(p, y) for p, y in parts if len(y)]
    if not parts:
        return np.asarray(pos, float)[None], np.array([yaw])
    return np.concatenate([p for p, _ in parts]), np.concatenate([y for _, y in parts])


def cell_end_position(world: World, seg: Segment) -> np.ndarray | None:
    """The position the primitive must end at: the end cell for person primitives, the pad for LAND."""
    if seg.view_end is not None and seg.person is not None:
        return np.array(world.cell_position(seg.person, seg.view_end), float)
    return None
