"""Executor: flies a verified plan one primitive at a time.

Each primitive becomes a reference segment (trajectories.py). In kinematic mode the drone sits exactly on
the reference; in dynamic mode a controller (sim/mppi.py) tracks it with the x500 dynamics. A stabilised
gimbal camera 0.10 m below the drone looks at the aim point. The check renderer (160x90 instance
segmentation) renders every fifth video frame; with --save-video a 960x540 renderer draws the onboard
camera and the fixed third-person camera, with the drone overlay visible to the latter only.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..trajectories import Builder, Segment
from ..world import World
from .affordance import Grid, person_keep_out
from .mppi import ensure_field
from .scene import add_person, load_house

MISS = 0xFFFFFFFF


def hfov_from_vfov(vfov_deg: float, aspect: float) -> float:
    """hyperlux's fov argument is the horizontal field of view in degrees."""
    return math.degrees(2 * math.atan(math.tan(math.radians(vfov_deg) / 2) * aspect))


def yaw_quaternion(yaw: float):
    return np.array([math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2)], np.float32)


class Abort(Exception):
    pass


_CHECK_RENDERERS: dict = {}


# ----------------------------------------------------------------------------------------------------
class CheckRenderer:
    """160x90 instance segmentation from the onboard camera: the person mask statistics per frame, and the
    rows where the person's whole body (feet to the top of the head) falls, hidden or not."""

    def __init__(self, world: World, cfg: dict):
        import hyperlux
        from hyperlux.camera import CameraSpec, Segmentation
        self.Segmentation = Segmentation
        self.W, self.H = cfg["executor"]["check_size"]
        self.margin = cfg["checks"]["edge_margin_px"]
        scene = load_house(world.scene, "low")
        self.person_range = add_person(scene, world, "person_1", "low")
        self.r = hyperlux.HyperLux(width=self.W, height=self.H, batch_size=1, fidelity="low", anti_aliasing_grid=1,
                                   cameras=(CameraSpec("onboard", (Segmentation(),)),))
        self.r.init(scene)
        p = world.persons["person_1"]
        self.body = np.array([[p.position[0], p.position[1], p.floor_z + p.height],    # top of the head
                              [p.position[0], p.position[1], p.floor_z]])              # feet

    def _rows(self, cam_pos, aim, vfov: float, points) -> np.ndarray:
        """Image rows (0 at the top) of world points, with the renderer's pinhole camera (up +z)."""
        fwd = np.asarray(aim, float) - np.asarray(cam_pos, float)
        fwd /= np.linalg.norm(fwd)
        right = np.cross(fwd, (0.0, 0.0, 1.0))
        right /= np.linalg.norm(right)
        up = np.cross(right, fwd)
        d = np.asarray(points, float) - np.asarray(cam_pos, float)
        return self.H / 2 - (d @ up) / (d @ fwd) * (self.H / 2) / math.tan(math.radians(vfov) / 2)

    def render(self, cam_pos, aim, vfov: float) -> dict:
        cam = self.r.camera(position=tuple(map(float, cam_pos)), look_at=tuple(map(float, aim)),
                            fov=hfov_from_vfov(vfov, self.W / self.H))
        self.r.set_cameras(cam.reshape(1, 12))
        self.r.render()
        seg = self.r.outputs[self.Segmentation()].read()[0]
        n0, n1 = self.person_range
        mask = (seg >= n0) & (seg < n1)
        count = int(mask.sum())
        if count == 0:
            return {"pixels": 0}
        rows = np.nonzero(mask.any(axis=1))[0]
        cols = np.nonzero(mask)[1]
        top, bottom = int(rows[0]), int(rows[-1])
        head, feet = (int(math.floor(v)) for v in self._rows(cam_pos, aim, vfov, self.body))
        return {"pixels": count, "centroid_x": float(cols.mean() + 0.5) / self.W,
                "top": top, "bottom": bottom, "height": (bottom - top + 1) / self.H,
                "body_top": head, "body_bottom": feet, "body_height": (feet - head + 1) / self.H,
                "body_cut_bottom": feet >= self.H - 1 - self.margin, "body_head_in_frame": head > self.margin}


class VideoRenderer:
    """960x540 RGB, camera 0 onboard, camera 1 third-person; the x500 overlay is attached to camera 1 only."""

    def __init__(self, world: World, cfg: dict, sim):
        import conta
        import hyperlux
        from hyperdrone import Rotorcraft, articulate
        from hyperdrone.examples.data import RIGGED_MODELS
        from hyperlux.camera import RGB, CameraSpec
        self.hl, self.RGB = hyperlux, RGB
        self.W, self.H = cfg["executor"]["video_size"]
        scene = load_house(world.scene, "high")
        add_person(scene, world, "person_1", "high")
        drone = hyperlux.load_assembly(conta.resolve(RIGGED_MODELS["x500"]), fidelity="high")
        rotors = sim.parameters["dynamics"]["dynamics"]
        articulate(drone)
        self.rotorcraft = Rotorcraft(drone, rotor_positions=rotors["rotor_positions"],
                                     rotor_torque_directions=rotors["rotor_torque_directions"])
        assets = hyperlux.AssetPool()
        asset = assets.add_assembly(drone)
        self.r = hyperlux.HyperLux(width=self.W, height=self.H, batch_size=2, fidelity="high",
                                   cameras=(CameraSpec("camera", (RGB("rgba8"),)),),
                                   num_overlays=1, max_overlay_instances=drone.num_parts, max_overlays_per_camera=1,
                                   motion_blur_samples=cfg["executor"]["motion_blur_samples"], dynamic_motion_blur=True)
        self.r.init(scene, asset_pool=assets)
        self.r.attach(1, 0)          # only the third-person camera sees the drone
        self.placement = self.r.spawn(0, asset, hyperlux.Pose(hyperlux.make_transform(), scale=self.rotorcraft.scale))
        tp = world.extra["third_person"]
        self.third = self.r.camera(position=tuple(tp["position"]), look_at=tuple(tp["look_at"]),
                                   fov=hfov_from_vfov(cfg["executor"]["third_person_vfov_deg"], self.W / self.H)).reshape(12)
        self.phase = np.zeros(drone.num_coordinates, np.float32)

    def render(self, cam_pos, aim, vfov: float, drone_pos, drone_quat, rpm, prev=None, dt: float = 0.0):
        """Motion blur over one simulation step, as the notebook does: the shutter opens at `prev`
        (camera position, drone position, drone orientation one step earlier) and closes now."""
        hl = self.hl
        prev = prev or (cam_pos, drone_pos, drone_quat)
        pose = lambda pos, q: hl.Pose(hl.make_transform(position=tuple(map(float, pos)), orientation_wxyz=tuple(map(float, q))),
                                      scale=self.rotorcraft.scale)
        phase_close = self.phase + np.asarray(rpm, np.float32) * (2 * np.pi / 60) * dt
        self.r.set_pose(self.placement, pose(prev[1], prev[2]), pose(drone_pos, drone_quat),
                        coordinates=self.rotorcraft.coordinates(self.phase),
                        coordinates_close=self.rotorcraft.coordinates(phase_close))
        cam = lambda pos: self.r.camera(position=tuple(map(float, pos)), look_at=tuple(map(float, aim)),
                                        fov=hfov_from_vfov(vfov, self.W / self.H)).reshape(12)
        self.r.set_motion_blur_cameras(np.stack([cam(prev[0]), self.third]).astype(np.float32),
                                       np.stack([cam(cam_pos), self.third]).astype(np.float32))
        self.r.update()
        self.r.render()
        rgb = self.r.outputs[self.RGB("rgba8")].read()[..., :3]
        return rgb[0].copy(), rgb[1].copy()

    def advance(self, rpm, seconds: float):
        self.phase = np.remainder(self.phase + np.asarray(rpm, np.float32) * (2 * np.pi / 60) * seconds,
                                  2 * np.pi).astype(np.float32)


# ----------------------------------------------------------------------------------------------------
@dataclass
class SegmentRecord:
    si: int
    index: int
    primitive: str
    person: str | None
    shot: str | None
    view_start: object
    view_end: object
    frame_start: int
    frame_end: int = -1
    step_start: int = 0
    step_end: int = 0
    end_position: list | None = None
    settled: bool | None = None
    settle_seconds: float = 0.0
    end_check: dict | None = None      # the end view, normal lens (shot size)
    photo_check: dict | None = None    # the photo frame (TAKEPHOTO)
    positions: list = field(default_factory=list)   # drone positions at every frame of this segment
    radii: list = field(default_factory=list)


@dataclass
class Flight:
    frames: list = field(default_factory=list)         # one dict per video frame
    segments: list = field(default_factory=list)       # SegmentRecord
    aborted: dict | None = None
    duration: float = 0.0
    path_length: float = 0.0
    max_tracking_error: float = 0.0
    rms_tracking_error: float = 0.0
    max_tilt: float = 0.0               # deg, the drone's tilt from upright
    rms_body_rate: float | None = None  # deg/s, roll and pitch rate (dynamic mode)
    min_clearance: float | None = None  # m, where the reference keeps the drone clearance (not take-off, touch-down)
    min_person_distance: float = 0.0    # m, from the person's vertical axis
    fps: float = 0.0
    dt: float = 0.0

    def summary(self) -> dict:
        r = lambda x, n: None if x is None else round(x, n)
        return {"duration_s": round(self.duration, 2), "path_length_m": round(self.path_length, 2),
                "max_tracking_error_m": round(self.max_tracking_error, 4),
                "rms_tracking_error_m": round(self.rms_tracking_error, 4), "max_tilt_deg": round(self.max_tilt, 2),
                "rms_body_rate_deg_s": r(self.rms_body_rate, 2), "min_clearance_m": r(self.min_clearance, 3),
                "min_person_distance_m": round(self.min_person_distance, 3), "video_fps": self.fps, "dt": self.dt,
                "frames": len(self.frames), "aborted": self.aborted}


class Executor:
    def __init__(self, world: World, world_dir: Path, cfg: dict, mode: str = "dynamic", save_video: bool = False,
                 out_dir: Path | None = None, controller_factory=None):
        from hyperdrone import dynamics
        self.world, self.world_dir, self.cfg, self.mode = world, Path(world_dir), cfg, mode
        ex = cfg["executor"]
        self.sim = dynamics.Sim(1, parameters={"dynamics": {"dynamics": {"model": "x500"}}}, control="position", device="cpu")
        self.dt = float(self.sim.dt)
        self.k = max(1, round(1.0 / (ex["video_fps"] * self.dt)))
        self.fps = 1.0 / (self.k * self.dt)
        grid = Grid.load(world_dir / "grid.npz", cfg["affordance"]["min_clearance"])
        for p in world.persons.values():
            grid.keep_out(p.position, person_keep_out(cfg))
        self.grid = grid
        self.field = ensure_field(world, self.world_dir, cfg)
        self.builder = Builder(world, grid, cfg, self.dt, self.field)
        key = (world.scene, world.placement, world.seed)
        if key not in _CHECK_RENDERERS:     # a suite runs each world's cases back to back: keep the current one only
            _CHECK_RENDERERS.clear()
            _CHECK_RENDERERS[key] = CheckRenderer(world, cfg)
        self.check = _CHECK_RENDERERS[key]
        self.video = VideoRenderer(world, cfg, self.sim) if save_video else None
        self.out_dir = out_dir
        self.controller = controller_factory(self) if (mode == "dynamic" and controller_factory) else None
        if mode == "dynamic" and self.controller is None:
            raise ValueError("dynamic mode needs a controller")
        self.writers = {}

    # --- drone state --------------------------------------------------------------------------------
    def _reset(self, pos, yaw: float):
        self.p = np.asarray(pos, np.float64).copy()
        self.v = np.zeros(3)
        self.q = yaw_quaternion(yaw)
        if self.mode == "dynamic":
            self.sim.reset()
            self.sim.state["position"] = self.p[None].astype(np.float32)
            self.sim.state["orientation"] = self.q[None]
            self.controller.reset(self.p, yaw)

    def _advance(self, seg: Segment, j: int):
        """One simulation step towards sample j of the segment."""
        if self.mode == "kinematic":
            new = seg.pos[j].astype(np.float64)
            self.v = (new - self.p) / self.dt
            self.p = new
            self.q = yaw_quaternion(float(seg.yaw[j]))
        else:
            action = self.controller.command(self.state(), seg, j)
            self.sim.step(np.asarray(action, np.float32)[None])
            self.p = np.asarray(self.sim.state["position"][0], np.float64)
            self.v = np.asarray(self.sim.state["linear_velocity"][0], np.float64)
            self.q = np.asarray(self.sim.state["orientation"][0], np.float32)

    def state(self) -> dict:
        return {"position": self.p, "velocity": self.v, "orientation": self.q}

    def rpm(self):
        if self.mode == "dynamic":
            return np.asarray(self.sim.rotor_rpm()[0])
        return np.full(4, self.cfg["executor"]["rotor_rpm_kinematic"] if self.p[2] > self.builder.pad[2] + 0.02 else 0.0)

    # --- video ------------------------------------------------------------------------------------------
    def _writer(self, name: str):
        if name not in self.writers:
            import imageio.v2 as imageio
            self.writers[name] = imageio.get_writer(str(self.out_dir / name), fps=self.fps, codec="libx264",
                                                    quality=8, macro_block_size=1)
        return self.writers[name]

    def close(self):
        for w in self.writers.values():
            w.close()
        self.writers = {}

    # --- frames ------------------------------------------------------------------------------------------
    def _camera(self, aim):
        return self.p - (0.0, 0.0, self.cfg["camera"]["mount_below_drone"])

    def _frame(self, rec: SegmentRecord, seg: Segment, j: int, ref):
        self.frame_index += 1
        err = float(np.linalg.norm(self.p - ref))
        person_dist = min(float(np.hypot(*(self.p[:2] - np.asarray(p.position)))) for p in self.world.persons.values())
        cam = self._camera(seg.aim[j])
        check = None
        if self.frame_index % self.cfg["executor"]["check_every"] == 0:
            check = self.check.render(cam, seg.aim[j], seg.vfov[j])
        self.flight.frames.append({"frame": self.frame_index, "t": round(self.steps * self.dt, 3), "si": rec.si,
                                   "pos": self.p.round(4).tolist(), "ref": np.asarray(ref).round(4).tolist(),
                                   "err": round(err, 4), "person_dist": round(person_dist, 3),
                                   "recording": seg.recording, "check": check})
        rec.positions.append(self.p.copy())
        if seg.person is not None:
            pp = self.world.persons[seg.person].position
            rec.radii.append(float(np.hypot(self.p[0] - pp[0], self.p[1] - pp[1])))
        if self.video is not None:
            prev = (self.p_prev - (0.0, 0.0, self.cfg["camera"]["mount_below_drone"]), self.p_prev, self.q_prev)
            onboard, third = self.video.render(cam, seg.aim[j], seg.vfov[j], self.p, self.q, self.rpm(), prev, self.dt)
            self.video.advance(self.rpm(), self.k * self.dt)
            self._writer("third_person.mp4").append_data(third)
            if seg.recording:
                self._writer("onboard.mp4").append_data(onboard)
        if not self.landing:
            mon = self.cfg["monitor"]
            if err > mon["max_tracking_error"]:
                raise Abort({"reason": "tracking_error", "error_m": round(err, 3), "frame": self.frame_index,
                             "primitive": seg.primitive, "index": seg.index})
            if person_dist < mon["min_person_distance"]:
                raise Abort({"reason": "too_close_to_person", "distance_m": round(person_dist, 3),
                             "frame": self.frame_index, "primitive": seg.primitive, "index": seg.index})

    def _step(self, rec: SegmentRecord, seg: Segment, j: int):
        before = self.p.copy()
        self.p_prev, self.q_prev = before, self.q.copy()
        self._advance(seg, j)
        self.steps += 1
        ref = seg.pos[j]
        err = float(np.linalg.norm(self.p - ref))
        self.errors.append(err)
        _, x, y, _ = (float(c) for c in self.q)
        self.tilts.append(math.degrees(math.acos(min(1.0, max(-1.0, 1 - 2 * (x * x + y * y))))))
        if self.mode == "dynamic":
            self.rates.append(float(np.linalg.norm(self.sim.state["angular_velocity"][0][:2])))
        c, c_ref = self.field.query(np.stack([self.p, ref]))
        if c_ref >= self.cfg["affordance"]["min_clearance"] - self.cfg["trajectories"]["clearance_tolerance"]:
            self.clearances.append(float(c))
        self.person_dists.append(min(float(np.hypot(*(self.p[:2] - np.asarray(p.position)))) for p in self.world.persons.values()))
        self.flight.path_length += float(np.linalg.norm(self.p - before))
        if self.steps % self.k == 0:
            self._frame(rec, seg, j, ref)

    def _fly(self, rec: SegmentRecord, seg: Segment):
        for j in range(len(seg.pos)):
            self._step(rec, seg, j)
        rec.end_position = self.p.round(4).tolist()     # where the primitive ended, before the settle
        if seg.settle:
            ex = self.cfg["executor"]
            need = int(round(ex["settle_time"] / self.dt))
            limit = int(round(ex["settle_timeout"] / self.dt))
            good, n = 0, 0
            j = len(seg.pos) - 1
            while good < need and n < limit:
                self._step(rec, seg, j)
                n += 1
                ok = (np.linalg.norm(self.p - seg.pos[-1]) < ex["settle_position"]
                      and np.linalg.norm(self.v) < ex["settle_speed"])
                good = good + 1 if ok else 0
            rec.settled = good >= need
            rec.settle_seconds = round(n * self.dt, 3)

    # --- the plan ---------------------------------------------------------------------------------------
    def fly(self, steps: list[dict]) -> Flight:
        self.flight = Flight(fps=self.fps, dt=self.dt)
        self.frame_index, self.steps, self.errors, self.landing = 0, 0, [], False
        self.tilts, self.rates, self.clearances, self.person_dists = [], [], [], []
        segments = self.builder.build(steps)
        self._reset(self.builder.pad, float(segments[0].yaw[0]))
        try:
            for si, seg in enumerate(segments):
                rec = SegmentRecord(si, seg.index, seg.primitive, seg.person, seg.shot, seg.view_start, seg.view_end,
                                    frame_start=self.frame_index + 1, step_start=self.steps)
                self.flight.segments.append(rec)
                self._fly(rec, seg)
                self._finish(rec, seg)
        except Abort as abort:
            self.flight.aborted = abort.args[0]
            rec.frame_end, rec.step_end, rec.end_position = self.frame_index, self.steps, self.p.round(4).tolist()
            self._emergency_land(seg)
        finally:
            self.close()
        self.flight.duration = self.steps * self.dt
        e = np.asarray(self.errors) if self.errors else np.zeros(1)
        self.flight.max_tracking_error = float(e.max())
        self.flight.rms_tracking_error = float(np.sqrt((e ** 2).mean()))
        self.flight.max_tilt = max(self.tilts, default=0.0)
        if self.rates:
            self.flight.rms_body_rate = math.degrees(float(np.sqrt((np.asarray(self.rates) ** 2).mean())))
        self.flight.min_clearance = min(self.clearances, default=None)
        self.flight.min_person_distance = min(self.person_dists, default=0.0)
        return self.flight

    def _finish(self, rec: SegmentRecord, seg: Segment):
        rec.frame_end = self.frame_index
        rec.step_end = self.steps
        cam = self._camera(seg.aim[-1])
        if seg.primitive == "TAKEPHOTO":
            rec.photo_check = self.check.render(cam, seg.aim[-1], seg.vfov[-1])
            if self.video is not None:
                onboard, _ = self.video.render(cam, seg.aim[-1], seg.vfov[-1], self.p, self.q, self.rpm(), None, self.dt)
                w = self._writer("onboard.mp4")
                for _ in range(int(round(self.cfg["executor"]["photo_hold"] * self.fps))):
                    w.append_data(onboard)
        if seg.shot is not None and seg.view_end is not None:
            aim = self.world.aim_point(seg.person, seg.view_end.dist)
            rec.end_check = self.check.render(cam, aim, self.cfg["camera"]["vfov_deg"])

    def _emergency_land(self, seg: Segment):
        """Stop the plan, hover, land."""
        self.landing = True
        p0, yaw = self.p.copy(), float(math.atan2(2 * (self.q[0] * self.q[3]), 1 - 2 * self.q[3] ** 2))
        hold = self.builder.hover(p0, yaw, seg.aim[-1], self.cfg["executor"]["emergency_hover"])
        hover = Segment(-1, "HOVER", None, hold[0], hold[1], hold[2], np.full(len(hold[0]), self.cfg["camera"]["vfov_deg"]),
                        False, settle=False)
        legs = [hover]
        try:
            legs.append(self.builder.land(-1, p0, yaw, seg.aim[-1], self.cfg["camera"]["vfov_deg"], False))
        except RuntimeError as e:      # no clear way down from here: hover only, and say so
            self.flight.aborted["landing"] = str(e)
        for s in legs:
            rec = SegmentRecord(len(self.flight.segments), -1, s.primitive, None, None, None, None,
                                frame_start=self.frame_index + 1, step_start=self.steps)
            self.flight.segments.append(rec)
            try:
                self._fly(rec, s)
            except Abort:
                pass
            rec.frame_end, rec.step_end, rec.end_position = self.frame_index, self.steps, self.p.round(4).tolist()
