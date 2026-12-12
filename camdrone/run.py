"""One instruction, end to end: goal extraction, planning with verification, flight, checks.

    python -m camdrone.run --instruction "Record a video orbiting me, then take a full-body photo." \
        --scene ProcTHOR-Train-72 --placement open --seed 0 [--planner llm|mock] [--mode dynamic|kinematic] [--save-video]

Writes outputs/<run_id>/result.json (the extracted goal included) and llm_log.jsonl; with --save-video also
onboard.mp4, third_person.mp4 and instruction.txt.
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

from . import feasibility
from .config import DEFAULT, REPO, load_config
from .goal import extract, goals_to_dict
from .llm import LLM, ensure_server, stop_server
from .planner import LLMPlanner, MockPlanner, plan_task
from .world import GoalFact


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


def make_controller(executor):
    from .sim.mppi import MPPIController
    return MPPIController(executor)


def run(instruction: str, scene: str, placement: str, seed: int, planner: str = "llm", mode: str = "dynamic",
        save_video: bool = False, run_id: str | None = None, cfg: dict | None = None, llm: LLM | None = None,
        out_root: Path | None = None, expected_goals: list | None = None, activity: str = "stand") -> dict:
    from .sim.scene import ensure_world
    cfg = cfg or load_config(DEFAULT)
    out = (out_root or REPO / "outputs") / (run_id or default_run_id(instruction, scene, placement, seed))
    out.mkdir(parents=True, exist_ok=True)
    log_path = out / "llm_log.jsonl"
    log_path.write_text("")
    t0 = time.time()
    world, wdir = ensure_world(scene, placement, seed, cfg, activity)
    persons = list(world.persons)
    result = {"instruction": instruction, "scene": scene, "placement": placement, "seed": seed, "activity": activity,
              "planner": planner, "mode": mode, "world": str(wdir)}

    # goal and plan
    pc = cfg["planner"]
    if planner == "llm":
        if llm is None:
            llm = LLM(log_path, temperature=pc["temperature"], max_tokens=pc["max_tokens"])
        else:
            llm.log_path = log_path
        goals, goal_record = extract(instruction, persons, llm, retries=pc["goal_schema_retries"])
        proposer = LLMPlanner(llm)
    else:
        goals, goal_record = extract(instruction, persons, None)
        proposer = MockPlanner()
    result["goal"] = goals_to_dict(goals)["goals"]
    result["goal_extraction"] = goal_record
    reachable, bfs_plan = feasibility.search(world, goals)
    result["feasibility"] = {"reachable": reachable, "shortest_plan": bfs_plan}
    if expected_goals is not None:     # the suite's goal for this instruction: was it extracted, is it reachable
        expected = [GoalFact.make(persons[0], g["shot"], g.get("view")) for g in expected_goals]
        result["goal_expected"] = goals_to_dict(expected)["goals"]
        result["goal_match"] = set(goals) == set(expected)      # a goal is a set of captured facts
        result["feasibility_expected"] = {"reachable": feasibility.search(world, expected)[0]}
    outcome = plan_task(instruction, goals, world, proposer, max_calls=pc["max_llm_calls"], max_fixes=pc["max_model_fixes"],
                        fallback_plan=bfs_plan if reachable and pc["search_fallback"] else None)
    result.update({"plan_raw": outcome.plan_raw, "plan_verified": outcome.plan_verified, "repairs": outcome.repairs,
                   "llm_calls": outcome.llm_calls, "first_plan_valid": outcome.first_plan_valid,
                   "planning_rounds": outcome.rounds,
                   "planned_by": planner if outcome.planned_by == "planner" else outcome.planned_by})
    if outcome.planned_by == "search":
        result["planner_failure"] = outcome.failure       # why the planner's last plan failed
    result["planning_seconds"] = round(time.time() - t0, 2)

    if outcome.status != "verified":
        result.update(outcome="infeasible", failure=outcome.failure, checks=[], flight=None)
    else:
        from .sim.checks import run_checks
        from .sim.executor import Executor
        if save_video:
            (out / "instruction.txt").write_text(instruction + "\n")
        ex = Executor(world, wdir, cfg, mode=mode, save_video=save_video, out_dir=out,
                      controller_factory=make_controller if mode == "dynamic" else None)
        flight = ex.fly(outcome.plan_verified)
        checks = run_checks(world, flight, cfg)
        result["checks"] = checks
        result["flight"] = flight.summary()
        if flight.aborted:
            result["outcome"] = "execution_failed"
        elif all(c["pass"] for c in checks):
            result["outcome"] = "success"
        else:
            result["outcome"] = "check_failed"
    result["versions"] = versions()
    result["seconds"] = round(time.time() - t0, 2)
    (out / "result.json").write_text(json.dumps(result, indent=1, default=str))
    return result


def main():
    cfg0 = load_config(DEFAULT)
    ap = argparse.ArgumentParser()
    ap.add_argument("--instruction", required=True)
    ap.add_argument("--scene", default=cfg0["scene"]["name"])
    ap.add_argument("--placement", default="open", choices=["open", "near_wall", "seat"])
    ap.add_argument("--activity", default="stand", help="stand, or one of assets/person/<activity>.npz (seated ones take --placement seat)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--planner", default="llm", choices=["llm", "mock"])
    ap.add_argument("--mode", default="dynamic", choices=["dynamic", "kinematic"])
    ap.add_argument("--save-video", action="store_true")
    ap.add_argument("--run-id")
    ap.add_argument("--config", default=str(DEFAULT))
    args = ap.parse_args()
    cfg = load_config(args.config)
    started = ensure_server() if args.planner == "llm" else False
    try:
        result = run(args.instruction, args.scene, args.placement, args.seed, args.planner, args.mode,
                     args.save_video, args.run_id, cfg, activity=args.activity)
    finally:
        if started:
            stop_server()
    print(json.dumps({k: result.get(k) for k in ("outcome", "plan_verified", "llm_calls", "flight")}, indent=1, default=str))
    for c in result.get("checks", []):
        print(c["index"], c["primitive"], "PASS" if c["pass"] else "FAIL",
              {k: {kk: vv for kk, vv in v.items()} for k, v in c["checks"].items()})


if __name__ == "__main__":
    main()
