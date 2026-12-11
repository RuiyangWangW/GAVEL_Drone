"""M5: goal extraction, planning and verification with the real LLM on every suite instruction (no flight).

    python scripts/m5_llm_planning.py [--seed 0]

Writes outputs/m5/<case>/llm_log.jsonl and plan.json, and outputs/m5/summary.md.
"""
import argparse
import json
from pathlib import Path

import yaml

from camdrone import feasibility
from camdrone.config import REPO, load_config
from camdrone.goal import extract
from camdrone.llm import LLM, ensure_server
from camdrone.planner import LLMPlanner, plan_task
from camdrone.sim.scene import ensure_world
from camdrone.verifier import format_plan

EXPECTED = {   # the guide's expected goals
    1: [("photo", {})], 2: [("photo", {"dist": "close", "side": "left"})], 3: [("photo", {"dist": "far", "side": "back"})],
    4: [("photo", {"level": "high"})], 5: [("hold", {})], 6: [("orbit", {})], 7: [("dollyzoom", {})],
    8: [("pushin", {"dist": "close"})], 9: [("rise", {"level": "high"})], 10: [("orbit", {}), ("photo", {"dist": "far"})],
    11: [("photo", {"side": "front"}), ("arcright", {})], 12: [("photo", {"side": "back"})],
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()
    cfg = load_config()
    suite = yaml.safe_load((REPO / "configs" / "suite.yaml").read_text())
    ensure_server()
    out = REPO / "outputs" / "m5"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    pc = cfg["planner"]
    for placement in suite["placements"]:
        world, _ = ensure_world(suite["scene"], placement, args.seed, cfg)
        for i, text in enumerate(suite["instructions"], 1):
            case = out / f"{placement}_s{args.seed}_{i:02d}"
            case.mkdir(exist_ok=True)
            log = case / "llm_log.jsonl"
            log.write_text("")
            llm = LLM(log, temperature=pc["temperature"], max_tokens=pc["max_tokens"])
            goals, rec = extract(text, list(world.persons), llm, retries=pc["goal_schema_retries"])
            got = sorted((g.shot, tuple(sorted(dict(g.view).items()))) for g in goals)
            want = sorted((s, tuple(sorted(v.items()))) for s, v in EXPECTED[i])
            reachable, _ = feasibility.search(world, goals)
            o = plan_task(text, goals, world, LLMPlanner(llm), max_calls=pc["max_llm_calls"], max_fixes=pc["max_model_fixes"])
            (case / "plan.json").write_text(json.dumps({"instruction": text, "goals": [g.to_dict() for g in goals],
                                                        "goal_extraction": rec, "reachable": reachable, **o.to_dict()},
                                                       indent=1, default=str))
            rows.append({"placement": placement, "i": i, "goal_ok": got == want, "goals": "; ".join(map(str, goals)),
                         "reachable": reachable, "status": o.status, "llm_calls": o.llm_calls,
                         "first_valid": o.first_plan_valid, "repairs": len(o.repairs),
                         "plan": format_plan(o.plan_verified) if o.plan_verified else "-"})
            r = rows[-1]
            print(f"{placement:9s} #{i:2d} goal {'ok ' if r['goal_ok'] else 'BAD'} reach {reachable!s:5s} -> {o.status:10s} "
                  f"calls {o.llm_calls} first_valid {o.first_plan_valid!s:5s} repairs {len(o.repairs)}  {r['plan']}", flush=True)
    lines = ["# M5: LLM in the loop (no flight)", "",
             "| Placement | # | Goal as expected | Goals | BFS | Outcome | LLM calls | First plan valid | Repairs | Verified plan |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['placement']} | {r['i']} | {'yes' if r['goal_ok'] else 'no'} | {r['goals']} | "
                     f"{'reachable' if r['reachable'] else 'unreachable'} | {r['status']} | {r['llm_calls']} | "
                     f"{'yes' if r['first_valid'] else 'no'} | {r['repairs']} | {r['plan']} |")
    n = len(rows)
    lines += ["", f"- Goals as expected: {sum(r['goal_ok'] for r in rows)} of {n}",
              f"- First plans valid: {sum(r['first_valid'] for r in rows)} of {n}",
              f"- Runs with a model-derived repair: {sum(r['repairs'] > 0 for r in rows)}",
              f"- Runs with LLM feedback (more than one call): {sum(r['llm_calls'] > 1 for r in rows)}",
              f"- Verdict agrees with the BFS: {sum((r['status'] == 'verified') == r['reachable'] for r in rows)} of {n}"]
    (out / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[-5:]))


if __name__ == "__main__":
    main()
