"""Reference trajectories: one segment per primitive, sampled at the simulator's dt, computed before flight.

Moves around a person interpolate in the person's cylindrical frame (r, az, h) with the minimum-jerk
profile s(u) = 10u^3 - 15u^4 + 6u^5. NAVIGATETO and LAND follow shortest paths on the clearance grid.
Each sample carries the drone position, its yaw, the camera's aim point and the camera's vertical fov.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import primitives as P
from .world import INITIAL_STATE, View, World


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


class Builder:
    def __init__(self, world: World, grid, cfg: dict, dt: float):
        self.world, self.grid, self.cfg, self.dt = world, grid, cfg, dt
        self.tr = cfg["trajectories"]
        self.vfov0 = cfg["camera"]["vfov_deg"]
        self.pad = np.array(world.start_pad, float) + (0.0, 0.0, cfg["executor"]["rest_height"])
        self.eye = cfg["lattice"]["level_height"]["eye"]

    # --- helpers ------------------------------------------------------------------------------------
    def _n(self, duration: float) -> int:
        return max(1, int(math.ceil(duration / self.dt)))

    def _u(self, duration: float) -> np.ndarray:
        n = self._n(duration)
        return np.arange(1, n + 1) / n        # samples after the start, ending exactly on 1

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
        """Turn on the spot from yaw0 to yaw1 at the turn rate (minimum-jerk)."""
        delta = float(wrap(yaw1 - yaw0))
        if abs(delta) < 1e-3:
            return np.zeros((0, 3)), np.zeros(0)
        s = min_jerk(self._u(abs(delta) / math.radians(self.tr["turn_rate_deg"])))
        return np.repeat(np.asarray(pos, float)[None], len(s), axis=0), yaw0 + delta * s

    # --- moves around a person ----------------------------------------------------------------------
    def move(self, step_name: str, pid: str, a: View, b: View):
        r0, az0, h0 = self.cylindrical(pid, a)
        r1, az1, h1 = self.cylindrical(pid, b)
        if step_name == "ORBIT":
            az1 = az0 + 2 * math.pi                       # towards the camera's right: azimuth increases
            duration = r0 * 2 * math.pi / self.tr["arc_speed"]
        elif step_name in ("ARCLEFT", "ARCRIGHT"):
            az1 = az0 + (math.pi / 2 if step_name == "ARCRIGHT" else -math.pi / 2)
            duration = r0 * (math.pi / 2) / self.tr["arc_speed"]
        elif step_name in ("PUSHIN", "PULLOUT", "DOLLYZOOM"):
            duration = max(abs(r1 - r0) / self.tr["radial_speed"], self.tr["radial_min_duration"])
        elif step_name in ("RISE", "LOWER"):
            duration = abs(h1 - h0) / self.tr["vertical_speed"]
        else:
            raise ValueError(step_name)
        s = min_jerk(self._u(duration))
        r, az, h = r0 + (r1 - r0) * s, az0 + (az1 - az0) * s, h0 + (h1 - h0) * s
        pos = self.point(pid, r, az, h)
        aim = self.aim(pid, a.dist)[None] + s[:, None] * (self.aim(pid, b.dist) - self.aim(pid, a.dist))[None]
        if step_name == "DOLLYZOOM":
            # the person keeps size and place in frame: the lens follows the radius, the aim point stays put
            vfov = np.degrees(2 * np.arctan(math.tan(math.radians(self.vfov0) / 2) * r0 / r))
            aim = np.repeat(self.aim(pid, a.dist)[None], len(s), 0)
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

    def along(self, xy: np.ndarray, z0: float, z1: float, speed: float):
        """Minimum-jerk travel along a polyline, z changing linearly with distance; yaw along the path."""
        seg = np.linalg.norm(np.diff(xy, axis=0), axis=1)
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        length = float(cum[-1])
        if length < 1e-3:
            return np.zeros((0, 3)), np.zeros(0)
        s = min_jerk(self._u(length / speed)) * length
        x, y = np.interp(s, cum, xy[:, 0]), np.interp(s, cum, xy[:, 1])
        z = z0 + (z1 - z0) * s / length
        k = np.clip(np.searchsorted(cum, s, side="right") - 1, 0, len(seg) - 1)
        d = np.diff(xy, axis=0)[k]
        return np.column_stack([x, y, z]), np.arctan2(d[:, 1], d[:, 0])

    def land(self, index: int, pos, yaw: float, aim, vfov: float, recording: bool, view0=None) -> Segment:
        """Shortest grid path back above the pad at eye height, then straight down."""
        first = next(iter(self.world.persons))
        pos = np.asarray(pos, float)
        above = np.array([self.pad[0], self.pad[1], self.world.persons[first].floor_z + self.eye])
        xy = self.grid_path(pos[:2], above[:2])
        p_path, y_path = self.along(xy, pos[2], above[2], self.tr["land_horizontal_speed"])
        parts_p, parts_y = [], []
        if len(y_path):
            tp, ty = self.turn(pos, yaw, float(y_path[0]))
            parts_p += [tp, p_path]; parts_y += [ty, y_path]
            y_last = float(y_path[-1])
        else:
            y_last = yaw
            if abs(pos[2] - above[2]) > 1e-3:   # already above the pad: only the height changes
                s = min_jerk(self._u(abs(above[2] - pos[2]) / self.tr["vertical_speed"]))
                parts_p.append(pos[None] + s[:, None] * (above - pos)[None]); parts_y.append(np.full(len(s), yaw))
        s = min_jerk(self._u((above[2] - self.pad[2]) / self.tr["land_vertical_speed"]))
        parts_p.append(above[None] + s[:, None] * (self.pad - above)[None]); parts_y.append(np.full(len(s), y_last))
        p, y = np.concatenate(parts_p), np.concatenate(parts_y)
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
        for i, step in enumerate(steps):
            name, pid = step["primitive"], step.get("arg")
            before = state
            state = P.apply(state, step, self.world)
            view0, view1 = before.view(), state.view()
            seg = None
            if name in ("STARTRECORDING", "STOPRECORDING"):
                seg = Segment(i, name, None, pos[None], np.array([yaw]), aim[None], np.array([vfov]), state.recording,
                              view0, view1, settle=False)
            elif name == "TAKEOFF":
                z1 = self.world.persons[first].floor_z + self.eye
                s = min_jerk(self._u((z1 - pos[2]) / self.tr["takeoff_speed"]))
                p = np.column_stack([np.full(len(s), pos[0]), np.full(len(s), pos[1]), pos[2] + (z1 - pos[2]) * s])
                seg = Segment(i, name, None, p, np.full(len(s), yaw), np.repeat(aim[None], len(s), 0),
                              np.full(len(s), vfov), state.recording, view0, view1)
            elif name == "NAVIGATETO":
                goal = np.array(self.world.cell_position(pid, view1), float)
                xy = self.grid_path(pos[:2], goal[:2])
                p_path, y_path = self.along(xy, pos[2], goal[2], self.tr["navigate_speed"])
                parts_p, parts_y = [], []
                if len(y_path):
                    tp, ty = self.turn(pos, yaw, float(y_path[0]))
                    parts_p += [tp, p_path]; parts_y += [ty, y_path]
                    yaw_end = float(y_path[-1])
                else:
                    yaw_end = yaw
                tp, ty = self.turn(goal, yaw_end, float(self.face_yaw(pid, goal[None])[0]))
                parts_p.append(tp); parts_y.append(ty)
                p, y = np.concatenate(parts_p) if sum(len(a) for a in parts_p) else goal[None], \
                    np.concatenate(parts_y) if sum(len(a) for a in parts_y) else np.array([yaw])
                p[-1] = goal
                new_aim = self.aim(pid, view1.dist)
                seg = Segment(i, name, pid, p, y, np.repeat(new_aim[None], len(p), 0), np.full(len(p), vfov),
                              state.recording, view0, view1)
            elif name == "LAND":
                seg = self.land(i, pos, yaw, aim, vfov, state.recording, view0)
            elif name == "TAKEPHOTO":
                p, y, a, vf = self.hover(pos, yaw, aim, self.cfg["executor"]["photo_settle"])
                seg = Segment(i, name, pid, p, y, a, vf, state.recording, view0, view1, shot="photo")
            elif name == "HOLD":
                p, y, a, vf = self.hover(pos, yaw, aim, self.tr["hold_duration"])
                seg = Segment(i, name, pid, p, y, a, vf, state.recording, view0, view1, shot="hold")
            else:   # ORBIT, DOLLYZOOM and the six moves
                p, y, a, vf, info = self.move(name, pid, view0, view1)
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


def cell_end_position(world: World, seg: Segment) -> np.ndarray | None:
    """The position the primitive must end at: the end cell for person primitives, the pad for LAND."""
    if seg.view_end is not None and seg.person is not None:
        return np.array(world.cell_position(seg.person, seg.view_end), float)
    return None
