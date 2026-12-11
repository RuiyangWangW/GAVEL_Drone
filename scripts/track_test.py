"""Tracking test without rendering: fly a plan's reference segments with the x500 dynamics and report the
tracking error per segment, for plain setpoints (the reference itself) and for MPPI.

    python scripts/track_test.py [--controller mppi|setpoint] [--world outputs/worlds/ProcTHOR-Train-72/open_s0]
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np

from camdrone.config import load_config
from camdrone.sim.affordance import Grid
from camdrone.trajectories import Builder
from camdrone.world import World

PLAN = ["TAKEOFF", "NAVIGATETO", "STARTRECORDING", "ORBIT", "PUSHIN", "STOPRECORDING", "TAKEPHOTO", "LAND"]


class Setpoint:
    def __init__(self, ex):
        pass

    def reset(self, pos, yaw):
        pass

    def command(self, state, seg, j):
        return np.array([*seg.pos[j], seg.yaw[j]])


class Harness:
    """The executor's flight loop without renderers."""

    def __init__(self, world, wdir, cfg):
        from hyperdrone import dynamics
        self.world, self.world_dir, self.cfg = world, Path(wdir), cfg
        self.sim = dynamics.Sim(1, parameters={"dynamics": {"dynamics": {"model": "x500"}}}, control="position", device="cpu")
        self.dt = float(self.sim.dt)
        grid = Grid.load(self.world_dir / "grid.npz", cfg["affordance"]["min_clearance"])
        for p in world.persons.values():
            grid.keep_out(p.position, cfg["monitor"]["min_person_distance"] + cfg["executor"]["path_person_margin"])
        from camdrone.sim.mppi import ensure_field
        self.field = ensure_field(world, self.world_dir, cfg)
        self.builder = Builder(world, grid, cfg, self.dt, self.field)

    def fly(self, steps, controller):
        segs = self.builder.build(steps)
        self.sim.reset()
        p0 = self.builder.pad
        self.sim.state["position"] = np.asarray(p0, np.float32)[None]
        yaw0 = float(segs[0].yaw[0])
        self.sim.state["orientation"] = np.array([[np.cos(yaw0 / 2), 0, 0, np.sin(yaw0 / 2)]], np.float32)
        controller.reset(np.asarray(p0, float), yaw0)
        ex = self.cfg["executor"]
        out = []
        for seg in segs:
            errs = []
            n = len(seg.pos)
            extra = int(ex["settle_timeout"] / self.dt) if seg.settle else 0
            good = 0
            need = int(round(ex["settle_time"] / self.dt))
            for k in range(n + extra):
                j = min(k, n - 1)
                st = {"position": np.asarray(self.sim.state["position"][0], float),
                      "velocity": np.asarray(self.sim.state["linear_velocity"][0], float),
                      "orientation": self.sim.state["orientation"][0]}
                a = controller.command(st, seg, j)
                self.sim.step(np.asarray(a, np.float32)[None])
                p = np.asarray(self.sim.state["position"][0], float)
                v = np.asarray(self.sim.state["linear_velocity"][0], float)
                errs.append(float(np.linalg.norm(p - seg.pos[j])))
                if k >= n:
                    good = good + 1 if (errs[-1] < ex["settle_position"] and np.linalg.norm(v) < ex["settle_speed"]) else 0
                    if good >= need:
                        break
            out.append({"primitive": seg.primitive, "steps": len(errs), "max": max(errs), "rms": float(np.sqrt(np.mean(np.square(errs)))),
                        "settle_s": round((len(errs) - n) * self.dt, 2)})
        return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--controller", default="mppi", choices=["mppi", "setpoint"])
    ap.add_argument("--world", default="outputs/worlds/ProcTHOR-Train-72/open_s0")
    ap.add_argument("--plan", default=",".join(PLAN))
    ap.add_argument("--set", action="append", default=[], help="override mppi.<key>=<value>")
    args = ap.parse_args()
    cfg = load_config()
    for kv in args.set:
        k, v = kv.split("=")
        cfg["mppi"][k] = json.loads(v)
    world = World.load(Path(args.world) / "world.json")
    h = Harness(world, args.world, cfg)
    steps = [{"primitive": n, "arg": "person_1"} if n in ("NAVIGATETO", "ORBIT", "PUSHIN", "PULLOUT", "TAKEPHOTO", "HOLD",
                                                          "ARCLEFT", "ARCRIGHT", "RISE", "LOWER", "DOLLYZOOM") else {"primitive": n}
             for n in args.plan.split(",")]
    if args.controller == "mppi":
        from camdrone.sim.mppi import MPPIController
        ctrl = MPPIController(h)
    else:
        ctrl = Setpoint(h)
    t0 = time.time()
    res = h.fly(steps, ctrl)
    total = []
    for r in res:
        print(f"{r['primitive']:15s} steps {r['steps']:5d} max {r['max']:.3f} rms {r['rms']:.3f} settle {r['settle_s']}")
        total.append(r)
    allmax = max(r["max"] for r in res)
    allrms = float(np.sqrt(sum(r["rms"] ** 2 * r["steps"] for r in res) / sum(r["steps"] for r in res)))
    print(f"ALL max {allmax:.3f} rms {allrms:.3f}  ({time.time() - t0:.1f} s wall)")


if __name__ == "__main__":
    main()
