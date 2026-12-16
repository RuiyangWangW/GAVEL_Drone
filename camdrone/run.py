"""One instruction, end to end: read it, plan it, fly it, check the shots.

    python -m camdrone.run --instruction "Record a video orbiting me, then take a full-body photo." \
        --scene ProcTHOR-Train-72 --placement open --seed 0 [--activity dance] [--save-video]

Writes outputs/<run_id>/result.json and llm_log.jsonl; with --save-video also demo.mp4, onboard.mp4,
third_person.mp4, the photos and instruction.txt.

Outcomes: success; partial (flown, but part of the request is beyond the drone, and the message says so); blocked
(nothing flown: a view is blocked here, the message names the closest possible one); unsupported (nothing in the
request is a shot the drone can film); execution_failed (stopped in flight); check_failed (a shot failed its checks).
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

from .config import DEFAULT, REPO, load_config
from .goal import extract
from .llm import LLM, ensure_server, stop_server
from .planner import Planner
from .verifier import verify


def versions() -> dict:
    out = {"python": sys.version.split()[0]}
    for pkg in ("hyperdrone", "hyperlux", "numpy", "openai", "imageio"):
        try:
            out[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            out[pkg] = None
    try:
        commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "-C", str(REPO), "status", "--porcelain", "--untracked-files=no"],
                                    capture_output=True, text=True).stdout.strip())
        out["git_commit"] = commit + ("-dirty" if dirty else "")
    except OSError:
        out["git_commit"] = None
    return out


def default_run_id(instruction: str, scene: str, placement: str, seed: int) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", instruction.lower()).strip("-")[:40]
    return f"{time.strftime('%Y%m%d-%H%M%S')}_{scene}_{placement}_s{seed}_{slug}"


def make_llm(cfg: dict, log_path) -> LLM:
    return LLM(log_path, temperature=cfg["llm"]["temperature"], max_tokens=cfg["llm"]["max_tokens"])


def message(goal, blocked: list, flown: bool) -> str:
    """What the drone tells the person."""
    parts = []
    if flown:
        parts.append("Filming: " + ", then ".join(map(str, goal.shots)) + ".")
    elif not goal.shots:
        parts.append("There is no shot in this request that I can film.")
    parts += [b.text()[0].upper() + b.text()[1:] + "." for b in blocked]
    parts += [f"I cannot do this part: \"{u}\"." for u in goal.unsupported]
    return " ".join(parts)


def run(instruction: str, scene: str, placement: str, seed: int, llm: LLM, cfg: dict, activity: str = "stand",
        mode: str = "dynamic", save_video: bool = False, run_id: str | None = None) -> dict:
    from .sim.scene import ensure_world
    out = REPO / "outputs" / (run_id or default_run_id(instruction, scene, placement, seed))
    out.mkdir(parents=True, exist_ok=True)
    llm.log_path = out / "llm_log.jsonl"
    llm.log_path.write_text("")
    t0 = time.time()
    world, wdir = ensure_world(scene, placement, seed, cfg, activity)
    result = {"instruction": instruction, "scene": scene, "placement": placement, "seed": seed, "activity": activity,
              "mode": mode, "world": str(wdir)}
    t1 = time.time()
    goal = extract(instruction, list(world.persons), llm)
    result["goal"] = goal.to_dict()
    result["reading_seconds"] = round(time.time() - t1, 3)
    t1 = time.time()
    planner = Planner(world, cfg)
    plan = planner.plan(goal.shots) if goal.shots else None
    blocked = planner.blocked(goal.shots) if goal.shots and plan is None else []
    result["plan"] = plan
    result["blocked"] = [b.to_dict() for b in blocked]
    result["planning_seconds"] = round(time.time() - t1, 3)
    result["message"] = message(goal, blocked, plan is not None)
    result["checks"], result["flight"] = [], None
    if plan is None:
        result["outcome"] = "blocked" if goal.shots else "unsupported"
    else:
        check = verify(plan, world, goal.shots)
        if not check.ok:
            raise RuntimeError(f"the planner's plan does not verify: {check.text()}")
        from .sim.checks import run_checks
        from .sim.executor import Executor
        if save_video:
            (out / "instruction.txt").write_text(f"{instruction}\n\n{result['message']}\n")
        flight = Executor(world, wdir, cfg, mode=mode, save_video=save_video, out_dir=out).fly(plan)
        result["checks"] = run_checks(world, flight, cfg)
        result["flight"] = flight.summary()
        if flight.aborted:
            result["outcome"] = "execution_failed"
        elif not all(c["pass"] for c in result["checks"]):
            result["outcome"] = "check_failed"
        else:
            result["outcome"] = "partial" if goal.unsupported else "success"
    result["versions"] = versions()
    result["seconds"] = round(time.time() - t0, 2)
    (out / "result.json").write_text(json.dumps(result, indent=1, default=str))
    return result


def main():
    cfg0 = load_config(DEFAULT)
    ap = argparse.ArgumentParser()
    ap.add_argument("--instruction", required=True)
    ap.add_argument("--scene", default=cfg0["scene"]["name"])
    ap.add_argument("--placement", default="open", choices=["open", "near_wall", "random", "seat"])
    ap.add_argument("--activity", default="stand", help="stand, or one of assets/person/<activity>.npz (seated ones take --placement seat)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--mode", default="dynamic", choices=["dynamic", "kinematic"])
    ap.add_argument("--save-video", action="store_true")
    ap.add_argument("--run-id")
    ap.add_argument("--config", default=str(DEFAULT))
    args = ap.parse_args()
    cfg = load_config(args.config)
    started = ensure_server()
    try:
        r = run(args.instruction, args.scene, args.placement, args.seed, make_llm(cfg, None), cfg, args.activity,
                args.mode, args.save_video, args.run_id)
    finally:
        if started:
            stop_server()
    print(json.dumps({k: r[k] for k in ("outcome", "message", "flight")}, indent=1, default=str))
    print("plan:", ", ".join(s["primitive"] for s in r["plan"] or []))
    for c in r["checks"]:
        print(c["index"], c["primitive"], "PASS" if c["pass"] else "FAIL", c["checks"])


if __name__ == "__main__":
    main()
