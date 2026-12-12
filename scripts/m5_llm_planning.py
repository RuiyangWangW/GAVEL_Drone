"""M5: goal extraction, planning and verification with the real LLM on a list of instructions (no flight).

    python scripts/m5_llm_planning.py [--seed 0] [--instructions configs/suite.yaml] [--name m5]

The instruction file has a list `instructions` of strings or of {text, expected} mappings (the suite file).
Writes outputs/<name>/<case>/llm_log.jsonl and plan.json, and outputs/<name>/summary.md.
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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--instructions", default=str(REPO / "configs" / "suite.yaml"))
    ap.add_argument("--name", default="m5")
    args = ap.parse_args()
    cfg = load_config()
    suite = yaml.safe_load((REPO / "configs" / "suite.yaml").read_text())
    items = [c if isinstance(c, dict) else {"text": c, "expected": None}
             for c in yaml.safe_load(Path(args.instructions).read_text())["instructions"]]
    ensure_server()
    out = REPO / "outputs" / args.name
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    pc = cfg["planner"]
    for placement in suite["placements"]:
        world, _ = ensure_world(suite["scene"], placement, args.seed, cfg)
        for i, c in enumerate(items, 1):
            text = c["text"]
            case = out / f"{placement}_s{args.seed}_{i:02d}"
            case.mkdir(exist_ok=True)
            log = case / "llm_log.jsonl"
            log.write_text("")
            llm = LLM(log, temperature=pc["temperature"], max_tokens=pc["max_tokens"])
            goals, rec = extract(text, list(world.persons), llm, retries=pc["goal_schema_retries"])
            got = sorted((g.shot, tuple(sorted(dict(g.view).items()))) for g in goals)
            want = None if c["expected"] is None else \
                sorted((g["shot"], tuple(sorted(g.get("view", {}).items()))) for g in c["expected"])
            reachable, _ = feasibility.search(world, goals)
            o = plan_task(text, goals, world, LLMPlanner(llm), max_calls=pc["max_llm_calls"], max_fixes=pc["max_model_fixes"])
            (case / "plan.json").write_text(json.dumps({"instruction": text, "goals": [g.to_dict() for g in goals],
                                                        "goal_extraction": rec, "reachable": reachable, **o.to_dict()},
                                                       indent=1, default=str))
            rows.append({"placement": placement, "i": i, "text": text, "goal_ok": None if want is None else got == want, "goals": "; ".join(map(str, goals)),
                         "reachable": reachable, "status": o.status, "llm_calls": o.llm_calls,
                         "first_valid": o.first_plan_valid, "repairs": len(o.repairs),
                         "plan": format_plan(o.plan_verified) if o.plan_verified else "-"})
            r = rows[-1]
            mark = {True: "ok ", False: "BAD", None: "-  "}[r["goal_ok"]]
            print(f"{placement:9s} #{i:2d} goal {mark} reach {reachable!s:5s} -> {o.status:10s} "
                  f"calls {o.llm_calls} first_valid {o.first_plan_valid!s:5s} repairs {len(o.repairs)}  {r['plan']}", flush=True)
    lines = ["# M5: LLM in the loop (no flight)", "",
             "| Placement | # | Instruction | Goal as expected | Goals | BFS | Outcome | LLM calls | First plan valid | Repairs | Verified plan |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['placement']} | {r['i']} | {r['text']} | { {True: 'yes', False: 'no', None: '-'}[r['goal_ok']] } | {r['goals']} | "
                     f"{'reachable' if r['reachable'] else 'unreachable'} | {r['status']} | {r['llm_calls']} | "
                     f"{'yes' if r['first_valid'] else 'no'} | {r['repairs']} | {r['plan']} |")
    n = len(rows)
    known = [r for r in rows if r["goal_ok"] is not None]
    lines.append("")
    if known:
        lines.append(f"- Goals as expected: {sum(r['goal_ok'] for r in known)} of {len(known)}")
    lines += [f"- First plans valid: {sum(r['first_valid'] for r in rows)} of {n}",
              f"- Runs with a model-derived repair: {sum(r['repairs'] > 0 for r in rows)}",
              f"- Runs with LLM feedback (more than one call): {sum(r['llm_calls'] > 1 for r in rows)}",
              f"- Verdict agrees with the BFS: {sum((r['status'] == 'verified') == r['reachable'] for r in rows)} of {n}"]
    (out / "summary.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines[-5:]))


if __name__ == "__main__":
    main()
