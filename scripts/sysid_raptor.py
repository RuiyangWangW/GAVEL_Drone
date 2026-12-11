"""Identify the closed-loop response of hyperdrone's RAPTOR position controller (x500) for the MPPI rollouts.

Drives the simulator with steps, ramps and circles, then fits per axis group (horizontal, vertical) an ARX
model of the velocity:  v[t+1] = sum_i a_i v[t-i] + sum_i b_i clip(e[t-i]) + c,  e = setpoint - position.
Prints the fitted coefficients and the free-run prediction error over the MPPI horizon.

    python scripts/sysid_raptor.py [--seconds 600] [--write]
"""
import argparse
import math

import numpy as np
import yaml

from camdrone.config import DEFAULT, load_config

LAGS = 3


def setpoints(rng, n, dt):
    """A random mix of steps, ramps and circles around (0, 0, 1.5)."""
    sp = np.zeros((n, 3))
    yaw = np.zeros(n)
    t = 0
    cur = np.array([0.0, 0.0, 1.5])
    y = 0.0
    while t < n:
        kind = rng.choice(["step", "ramp", "circle", "hold"])
        dur = int(rng.uniform(2.0, 5.0) / dt)
        idx = np.arange(min(dur, n - t))
        if kind == "step":
            tgt = cur + rng.uniform(-1.2, 1.2, 3) * (1, 1, 0.6)
            tgt[2] = np.clip(tgt[2], 0.6, 2.4)
            seg = np.repeat(tgt[None], len(idx), 0)
        elif kind == "ramp":
            d = rng.normal(size=3) * (1, 1, 0.4)
            d /= np.linalg.norm(d)
            speed = rng.uniform(0.2, 1.0)
            seg = cur + idx[:, None] * dt * speed * d
            seg[:, 2] = np.clip(seg[:, 2], 0.6, 2.4)
        elif kind == "circle":
            r, speed = rng.uniform(1.0, 3.0), rng.uniform(0.3, 0.8)
            c = cur - (r, 0, 0)
            a = idx * dt * speed / r
            seg = np.column_stack([c[0] + r * np.cos(a), c[1] + r * np.sin(a), np.full(len(a), cur[2])])
        else:
            seg = np.repeat(cur[None], len(idx), 0)
        sp[t:t + len(idx)] = seg
        yaw[t:t + len(idx)] = y + np.linspace(0, rng.uniform(-1.5, 1.5), len(idx))
        y = yaw[t + len(idx) - 1]
        cur = seg[-1]
        t += len(idx)
    return sp, yaw


def collect(seconds, seed):
    from hyperdrone import dynamics
    sim = dynamics.Sim(1, parameters={"dynamics": {"dynamics": {"model": "x500"}}}, control="position", device="cpu")
    dt = float(sim.dt)
    n = int(seconds / dt)
    sp, yaw = setpoints(np.random.default_rng(seed), n, dt)
    sim.reset()
    sim.state["position"] = np.array([[0.0, 0.0, 1.5]], np.float32)
    pos, vel = np.zeros((n + 1, 3)), np.zeros((n + 1, 3))
    pos[0] = (0, 0, 1.5)
    for t in range(n):
        sim.step(np.array([[*sp[t], yaw[t]]], np.float32))
        pos[t + 1] = sim.state["position"][0]
        vel[t + 1] = sim.state["linear_velocity"][0]
    return dt, sp, pos, vel


def regressors(v, e, clip):
    """Rows for t = LAGS-1 .. n-2: [v[t], v[t-1], ..., clip(e[t]), clip(e[t-1]), ..., 1]."""
    ec = np.clip(e, -clip, clip)
    n = len(v)
    rows = []
    for i in range(LAGS):
        rows.append(v[LAGS - 1 - i: n - 1 - i])
    for i in range(LAGS):
        rows.append(ec[LAGS - 1 - i: n - 1 - i])
    X = np.column_stack(rows + [np.ones(n - LAGS)])
    y = v[LAGS:]
    return X, y


def fit(dt, sp, pos, vel, clip):
    e = sp - pos[:-1]
    v = vel[:-1]
    models = {}
    for name, axes in (("horizontal", [0, 1]), ("vertical", [2])):
        Xs, ys = zip(*[regressors(v[:, a], e[:, a], clip) for a in axes])
        X, y = np.concatenate(Xs), np.concatenate(ys)
        theta, *_ = np.linalg.lstsq(X, y, rcond=None)
        models[name] = {"a": theta[:LAGS].tolist(), "b": theta[LAGS:2 * LAGS].tolist(), "c": float(theta[-1])}
    return models


def free_run(model, p0, vhist, ehist, setpoints, clip, dt):
    """Simulate one axis from p0 with the measured velocity and error histories (most recent first, as the
    MPPI controller keeps them) and a setpoint sequence."""
    a, b, c = np.array(model["a"]), np.array(model["b"]), model["c"]
    p = p0
    vh = list(vhist)
    eh = list(ehist)            # the LAGS - 1 errors before the start
    out = []
    for s in setpoints:
        e = np.clip(s - p, -clip, clip)
        eh = [e] + eh[:LAGS - 1]
        v_next = float(a @ np.array(vh[:LAGS]) + b @ np.array(eh) + c)
        p = p + 0.5 * (vh[0] + v_next) * dt
        vh = [v_next] + vh[:LAGS - 1]
        out.append(p)
    return np.array(out)


def validate(models, dt, sp, pos, vel, clip, horizon_s):
    H = int(horizon_s / dt)
    errs = []
    rng = np.random.default_rng(1)
    for _ in range(300):
        t0 = int(rng.integers(LAGS, len(sp) - H - 1))
        for name, axes in (("horizontal", [0, 1]), ("vertical", [2])):
            for ax in axes:
                vh = [vel[t0 - i, ax] for i in range(LAGS)]
                eh = [np.clip(sp[t0 - i, ax] - pos[t0 - i, ax], -clip, clip) for i in range(1, LAGS)]
                pred = free_run(models[name], pos[t0, ax], vh, eh, sp[t0:t0 + H, ax], clip, dt)
                errs.append(np.abs(pred - pos[t0 + 1:t0 + H + 1, ax]).max())
    errs = np.array(errs)
    return {"max_abs_error_over_horizon_m": {"median": float(np.median(errs)), "p95": float(np.percentile(errs, 95)),
                                             "max": float(errs.max())}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=600)
    ap.add_argument("--write", action="store_true")
    args = ap.parse_args()
    cfg = load_config()
    clip = cfg["mppi"]["model_error_clip"]
    dt, sp, pos, vel = collect(args.seconds, 0)
    models = fit(dt, sp, pos, vel, clip)
    print(yaml.safe_dump(models))
    dt2, sp2, pos2, vel2 = collect(120, 7)            # held-out data
    print("held-out free-run", validate(models, dt2, sp2, pos2, vel2, clip, cfg["mppi"]["horizon_s"]))
    if args.write:
        text = DEFAULT.read_text()
        start = text.index("  model:\n")
        end = text.index("  # end of model\n")
        block = "  model:\n" + "\n".join("    " + line for line in yaml.safe_dump(models, default_flow_style=None).splitlines()) + "\n"
        DEFAULT.write_text(text[:start] + block + text[end:])
        print("written to", DEFAULT)


if __name__ == "__main__":
    main()
