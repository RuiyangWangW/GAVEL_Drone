"""MPPI tracking of the offline reference trajectories.

Every `control_every` simulation steps MPPI samples perturbed sequences of position setpoints over the
horizon, rolls each out with the identified closed-loop model of RAPTOR's position controller
(scripts/sysid_raptor.py), scores them against the reference with obstacle and person costs, and sends
the weighted-average first setpoint to the simulator's position controller. The yaw command is the
reference yaw.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

LAGS = 3


class ClearanceField:
    """Clearance (distance to the nearest surface) on a regular 3-D grid. The grid starts at the floor:
    below it the clearance is 0; beside or above the grid it is +inf."""

    def __init__(self, origin, resolution, values):
        self.origin = np.asarray(origin, np.float64)
        self.resolution = float(resolution)
        self.values = np.asarray(values, np.float32)
        self.shape = np.array(self.values.shape)

    def query(self, points: np.ndarray) -> np.ndarray:
        """Trilinear interpolation; points (..., 3)."""
        shp = points.shape[:-1]
        q = (points.reshape(-1, 3) - self.origin) / self.resolution
        i0 = np.floor(q).astype(int)
        f = q - i0
        inside = np.all((i0 >= 0) & (i0 < self.shape - 1), axis=1)
        out = np.full(len(q), np.inf, np.float32)
        if inside.any():
            i, fr = i0[inside], f[inside]
            v = self.values
            acc = np.zeros(len(i), np.float32)
            for dx in (0, 1):
                wx = fr[:, 0] if dx else 1 - fr[:, 0]
                for dy in (0, 1):
                    wy = fr[:, 1] if dy else 1 - fr[:, 1]
                    for dz in (0, 1):
                        wz = fr[:, 2] if dz else 1 - fr[:, 2]
                        acc += wx * wy * wz * v[i[:, 0] + dx, i[:, 1] + dy, i[:, 2] + dz]
            out[inside] = acc
        out[q[:, 2] < 0] = 0.0
        return out.reshape(shp)

    def save(self, path):
        np.savez_compressed(path, origin=self.origin, resolution=self.resolution, values=self.values)

    @staticmethod
    def load(path) -> "ClearanceField":
        z = np.load(path)
        return ClearanceField(z["origin"], float(z["resolution"]), z["values"])


def ensure_field(world, world_dir: Path, cfg: dict) -> ClearanceField:
    """The cached field.npz of a world, computing it when missing (box around the lattice and the pad)."""
    path = Path(world_dir) / "field.npz"
    if path.exists():
        return ClearanceField.load(path)
    from ..world import ALL_VIEWS
    from . import person as person_mod
    from .affordance import Geometry
    from .scene import add_person, load_house
    m, af = cfg["mppi"], cfg["affordance"]
    pts = [world.cell_position(pid, v) for pid in world.persons for v in ALL_VIEWS] + [tuple(world.start_pad)]
    pts = np.array(pts, float)
    floor = min(p.floor_z for p in world.persons.values())
    lo = np.array([pts[:, 0].min() - m["field_padding"], pts[:, 1].min() - m["field_padding"], floor])
    hi = np.array([pts[:, 0].max() + m["field_padding"], pts[:, 1].max() + m["field_padding"],
                   floor + max(world.lattice["level_height"].values()) + 0.5])
    res = m["field_resolution"]
    axes = [lo[k] + res * np.arange(int(math.ceil((hi[k] - lo[k]) / res)) + 1) for k in range(3)]
    gx, gy, gz = np.meshgrid(*axes, indexing="ij")
    house = load_house(world.scene, "low")
    rng = add_person(house, world, "person_1", "low")
    geo = Geometry(house, rng, batch=af["probe_batch"], num_probes=af["num_probes"], image=af["visibility_image"],
                   visibility_fov_deg=af["visibility_fov_deg"], ring_half_angle_deg=af["ring_half_angle_deg"])
    person = world.persons["person_1"]
    if person.activity != person_mod.STAND:
        geo.add_body(person_mod.motion_cloud(person, cfg["scene"]["body_cloud_step"]))
    values = geo.clearance(np.column_stack([gx.ravel(), gy.ravel(), gz.ravel()])).reshape(gx.shape)
    field = ClearanceField(lo, res, values)
    field.save(path)
    return field


class MPPIController:
    def __init__(self, executor):
        cfg = executor.cfg
        m = cfg["mppi"]
        self.m = m
        self.dt = executor.dt
        self.every = int(m["control_every"])
        self.H = max(2, int(round(m["horizon_s"] / (self.dt * self.every))))
        self.K = int(m["samples"])
        self.sigma = np.asarray(m["noise_std"], np.float64)
        self.clip = float(m["model_error_clip"])
        coef = m["model"]
        self.A = np.array([coef["horizontal"]["a"], coef["horizontal"]["a"], coef["vertical"]["a"]]).T   # (LAGS, 3)
        self.B = np.array([coef["horizontal"]["b"], coef["horizontal"]["b"], coef["vertical"]["b"]]).T
        self.C = np.array([coef["horizontal"]["c"], coef["horizontal"]["c"], coef["vertical"]["c"]])
        # the closed loop lags a constant-velocity setpoint by (1 - sum a) / sum b seconds: the nominal
        # setpoint sequence is the reference led by that time
        self.lead = (1.0 - self.A.sum(0)) / self.B.sum(0)
        self.field = executor.field
        self.persons = np.array([p.position for p in executor.world.persons.values()], np.float64)
        self.rng = np.random.default_rng(0)
        self.stats = {"updates": 0, "min_predicted_clearance": float("inf")}

    def reset(self, pos, yaw: float):
        self.v_hist = np.zeros((LAGS, 3))          # most recent first
        self.e_hist = np.zeros((LAGS, 3))
        self.delta = np.zeros((self.H, 3))          # MPPI's offsets from the led reference
        self.sp = np.asarray(pos, float).copy()
        self.sp_prev = self.sp.copy()               # the setpoint of the update before
        self.count = 0

    # --- model rollout ---------------------------------------------------------------------------------
    def _rollout(self, p0, U):
        """U (K, H, 3) setpoints, each held for `every` steps -> positions and velocities (K, H*every, 3)."""
        K = U.shape[0]
        v_hist = np.repeat(self.v_hist[None], K, 0)
        e_hist = np.repeat(self.e_hist[None], K, 0)
        p = np.repeat(p0[None], K, 0)
        P = np.empty((K, self.H * self.every, 3))
        V = np.empty_like(P)
        n = 0
        for h in range(self.H):
            sp = U[:, h]
            for _ in range(self.every):
                e = np.clip(sp - p, -self.clip, self.clip)
                e_hist = np.concatenate([e[:, None], e_hist[:, :-1]], axis=1)
                v_new = (v_hist * self.A[None]).sum(1) + (e_hist * self.B[None]).sum(1) + self.C
                p = p + 0.5 * (v_hist[:, 0] + v_new) * self.dt
                v_hist = np.concatenate([v_new[:, None], v_hist[:, :-1]], axis=1)
                P[:, n], V[:, n] = p, v_new
                n += 1
        return P, V

    def _reference(self, seg, j):
        n = self.H * self.every
        # R[k] is the reference for the position after step j + k, which is what P[:, k] of a rollout predicts
        idx = np.minimum(np.arange(j, j + n), len(seg.pos) - 1)
        R = seg.pos[idx].astype(np.float64)
        RV = np.gradient(R, self.dt, axis=0) if n > 1 else np.zeros_like(R)
        return R, RV

    # --- control ---------------------------------------------------------------------------------------
    def command(self, state, seg, j):
        p = np.asarray(state["position"], np.float64)
        v = np.asarray(state["velocity"], np.float64)
        # histories at the simulator's rate, for the model
        self.v_hist = np.concatenate([v[None], self.v_hist[:-1]])
        if self.count % self.every == 0:
            self._update(p, seg, j)
        self.count += 1
        e = np.clip(self.sp - p, -self.clip, self.clip)
        self.e_hist = np.concatenate([e[None], self.e_hist[:-1]])
        return np.array([*self.sp, float(seg.yaw[j])])

    def _update(self, p, seg, j):
        m = self.m
        R, RV = self._reference(seg, j)
        Rc = R[self.every - 1::self.every]                      # reference at the end of each control period
        RVc = RV[self.every - 1::self.every]
        nominal = Rc + self.lead[None] * RVc
        # warm start: the previous offsets shifted by one control period
        delta = np.concatenate([self.delta[1:], self.delta[-1:]])
        # perturbations sampled on the setpoint's acceleration and integrated twice: each starts from the
        # current setpoint without a jump and reaches noise_std (one standard deviation) at the horizon's end.
        # Sample 0 keeps the warm start, sample 1 is the bare led reference.
        noise = np.cumsum(np.cumsum(self.rng.standard_normal((self.K, self.H, 3)), axis=1), axis=1)
        noise *= self.sigma / math.sqrt(self.H * (self.H + 1) * (2 * self.H + 1) / 6)
        noise[0] = 0.0
        noise[1] = -delta
        offsets = delta[None] + noise
        cand = nominal[None] + offsets
        P, V = self._rollout(p, cand)
        cost = m["w_position"] * ((P - R[None]) ** 2).sum(-1).mean(1)
        cost += m["w_velocity"] * ((V - RV[None]) ** 2).sum(-1).mean(1)
        cost += m["w_terminal"] * ((P[:, -1] - R[-1]) ** 2).sum(-1)
        # smooth setpoints: the second difference of each candidate sequence continued from the last two
        # setpoints sent (a setpoint that jumps makes RAPTOR tilt hard)
        sent = np.repeat(np.stack([self.sp_prev, self.sp])[None], self.K, 0)
        cost += m["w_setpoint_accel"] * (np.diff(np.concatenate([sent, cand], axis=1), 2, axis=1) ** 2).sum(-1).sum(1)
        cost += m["w_offset"] * (offsets ** 2).sum(-1).mean(1)
        sub = P[:, ::self.every]
        clear = self.field.query(sub)
        # only clearance lost relative to the reference counts: the reference is verified clear, and take-off
        # and landing start and end on the floor. The dead band absorbs RAPTOR's steady-state offset (about 2 cm
        # below the setpoint), which would otherwise read as clearance lost to the floor on the pad.
        floor = np.minimum(m["obstacle_margin"], self.field.query(R[::self.every]) - m["obstacle_deadband"])
        cost += m["w_obstacle"] * (np.maximum(0.0, floor[None] - clear) ** 2).mean(1)
        for c in self.persons:
            d = np.hypot(sub[..., 0] - c[0], sub[..., 1] - c[1])
            cost += m["w_person"] * (np.maximum(0.0, m["person_margin"] - d) ** 2).mean(1)
        w = np.exp(-(cost - cost.min()) / m["temperature"])
        w /= w.sum()
        self.delta = delta + (w[:, None, None] * noise).sum(0)
        self.sp_prev, self.sp = self.sp, nominal[0] + self.delta[0]
        self.stats["updates"] += 1
        best = int(np.argmin(cost))
        self.stats["min_predicted_clearance"] = min(self.stats["min_predicted_clearance"], float(np.min(clear[best])))
