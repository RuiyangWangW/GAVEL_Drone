"""The demo videos: the person doing an activity in several scenes while the drone films an instruction each.

    python -m camdrone.demos [--demos configs/demos.yaml] [--only NAME ...]

Each demo runs the whole pipeline (real LLM, dynamic mode) with video into outputs/demos/<NN>_<name>/:
demo.mp4 (third-person and onboard side by side, the whole flight), onboard.mp4 (what the drone recorded, photos
held), third_person.mp4, photo_<n>.png and result.json. outputs/demos/README.md lists them.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from .config import DEFAULT, REPO, load_config
from .llm import LLM, ensure_server, stop_server
from .run import run

OUT = REPO / "outputs" / "demos"


def index(demos: list, out: Path):
    rows = ["# Demo videos", "",
            "Each folder: `demo.mp4` (third-person left, onboard camera right, the whole flight), `onboard.mp4` (what the",
            "drone recorded; photos are held 1.5 s), `third_person.mp4`, `photo_<n>.png`, `result.json`.", "",
            "| Folder | Scene | Person | Instruction | Plan flown | Outcome | Checks |", "|---|---|---|---|---|---|---|"]
    for n, d in enumerate(demos, 1):
        folder = f"{n:02d}_{d['name']}"
        path = out / folder / "result.json"
        if not path.exists():
            rows.append(f"| {folder} | {d['scene']} | {d['activity']} | {d['instruction']} | | not run | |")
            continue
        r = json.loads(path.read_text())
        plan = ", ".join(s["primitive"] + (f"({s['arg']})" if s.get("arg") else "") for s in r.get("plan_verified") or [])
        checks = ", ".join(f"{c['primitive']} {'pass' if c['pass'] else 'FAIL'}" for c in r.get("checks", []))
        rows.append(f"| {folder} | {d['scene']} ({d['placement']}) | {d['activity']} | {d['instruction']} | {plan} | "
                    f"{r['outcome']} | {checks} |")
    (out / "README.md").write_text("\n".join(rows) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demos", default=str(REPO / "configs" / "demos.yaml"))
    ap.add_argument("--only", nargs="*", help="demo names to run (default: all)")
    ap.add_argument("--config", default=str(DEFAULT))
    args = ap.parse_args()
    spec = yaml.safe_load(Path(args.demos).read_text())
    cfg = load_config(args.config)
    demos = spec["demos"]
    OUT.mkdir(parents=True, exist_ok=True)
    started = ensure_server()
    pc = cfg["planner"]
    llm = LLM(OUT / "llm_log_tmp.jsonl", temperature=pc["temperature"], max_tokens=pc["max_tokens"])
    try:
        for n, d in enumerate(demos, 1):
            if args.only and d["name"] not in args.only:
                continue
            r = run(d["instruction"], d["scene"], d["placement"], d.get("seed", 0), "llm", "dynamic", save_video=True,
                    run_id=f"demos/{n:02d}_{d['name']}", cfg=cfg, llm=llm, activity=d["activity"])
            print(f"{n:02d}_{d['name']}: {r['outcome']}", flush=True)
            index(demos, OUT)
    finally:
        if started:
            stop_server()
    index(demos, OUT)


if __name__ == "__main__":
    main()
