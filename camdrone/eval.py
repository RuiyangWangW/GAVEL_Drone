"""Run the test suite without video and summarise it.

    python -m camdrone.eval --suite configs/suite.yaml [--scene SCENE] [--planner llm|mock] [--mode dynamic|kinematic] [--name NAME]
        [--instructions N ...]

--scene runs the suite in another scene than the suite file's (the default name then includes the scene).
--instructions runs only the instructions with these suite numbers (1-12), keeping the numbers in the case names.

Appends one result per case to outputs/eval/<name>/results.jsonl (cases already there with one of the four
outcomes are skipped, so an interrupted suite resumes; cases that ended in an error run again) and writes
summary.md next to it.
"""
from __future__ import annotations

import argparse
import json
import time
import traceback
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from .config import DEFAULT, REPO, load_config
from .llm import LLM, ensure_server, stop_server
from .run import run, versions

OUTCOMES = ("success", "infeasible", "execution_failed", "check_failed", "error")


def case_key(i: int, placement: str, seed: int) -> str:
    return f"{i:02d}_{placement}_s{seed}"


def failure_reason(r: dict) -> str:
    out = r.get("outcome")
    if out == "infeasible":
        f = r.get("failure") or {}
        if f.get("violation"):
            return f"{f['violation'].get('kind')}: {f['violation'].get('message')}"
        if f.get("unmet_goals"):
            return "unmet goals: " + "; ".join(map(str, f["unmet_goals"]))
        if f.get("end_violations"):
            return "end constraints: " + "; ".join(map(str, f["end_violations"]))
        return json.dumps(f)[:300]
    if out == "execution_failed":
        return "runtime monitor: " + json.dumps((r.get("flight") or {}).get("aborted"))
    if out == "check_failed":
        bad = []
        for c in r.get("checks", []):
            for name, v in c["checks"].items():
                if not v["pass"]:
                    vals = {k: x for k, x in v.items() if k != "pass"}
                    bad.append(f"{c['primitive']}#{c['index']} {name} {vals}")
        return "; ".join(bad)
    if out == "error":
        return r.get("error", "")[:300]
    return ""


def _goal_text(goals: list[dict]) -> str:
    return "; ".join(g["shot"] + "(" + ", ".join(f"{k}={v}" for k, v in sorted(g["view"].items())) + ")" for g in goals)


def summarise(results: list[dict], suite: dict, path: Path):
    instr = [c["text"] for c in suite["instructions"]]
    lines = [f"# Suite summary", "",
             f"Scene {suite['scene']}, planner {suite['planner']}, mode {suite['mode']}, "
             f"{len(results)} runs ({len(instr)} instructions x {len(suite['placements'])} placements x "
             f"{len(suite['seeds'])} seeds).", ""]
    # outcomes by instruction
    by_i = defaultdict(Counter)
    by_p = defaultdict(Counter)
    for r in results:
        by_i[r["case_index"]][r["outcome"]] += 1
        by_p[r["placement"]][r["outcome"]] += 1
    lines += ["## Outcomes by instruction", "", "| # | Instruction | " + " | ".join(OUTCOMES) + " |",
              "|---|---|" + "---|" * len(OUTCOMES)]
    for i, text in enumerate(instr, 1):
        lines.append(f"| {i} | {text} | " + " | ".join(str(by_i[i][o]) for o in OUTCOMES) + " |")
    lines += ["", "## Outcomes by placement", "", "| Placement | " + " | ".join(OUTCOMES) + " |",
              "|---|" + "---|" * len(OUTCOMES)]
    for p in suite["placements"]:
        lines.append(f"| {p} | " + " | ".join(str(by_p[p][o]) for o in OUTCOMES) + " |")
    # feasibility ground truth
    cells = Counter()
    misses = []
    for r in results:
        reach = (r.get("feasibility") or {}).get("reachable")
        if reach is None:
            continue
        if reach and r["outcome"] == "success" and r.get("planned_by") == "search":
            cells["recovered"] += 1
        elif reach and r["outcome"] == "success":
            cells["correct"] += 1
        elif reach:
            cells["miss"] += 1
            misses.append(r)
        elif r["outcome"] == "infeasible":
            cells["refusal"] += 1
        elif r["outcome"] == "success":
            cells["bug"] += 1
        else:
            cells["unreachable_other"] += 1
    lines += ["", "## Feasibility (BFS ground truth)", "", "| Search says | Pipeline says | Meaning | Count |", "|---|---|---|---|",
              f"| Reachable | success | Correct | {cells['correct']} |",
              f"| Reachable | success with the search's plan | The planner missed; the search's plan was flown (listed below) | {cells['recovered']} |",
              f"| Reachable | anything else | A miss (listed below) | {cells['miss']} |",
              f"| Unreachable | infeasible | Correct refusal | {cells['refusal']} |",
              f"| Unreachable | success | A verifier bug (must be zero) | {cells['bug']} |"]
    if cells["unreachable_other"]:
        lines.append(f"| Unreachable | execution_failed, check_failed or error | - | {cells['unreachable_other']} |")
    # planning statistics
    planned = [r for r in results if r.get("llm_calls")]
    n = len(planned) or 1
    repaired = sum(1 for r in planned if r.get("repairs"))
    feedback = sum(1 for r in planned if r.get("llm_calls", 0) > 1)
    first_valid = sum(1 for r in planned if r.get("first_plan_valid"))
    calls = sum(r.get("llm_calls", 0) for r in planned) / n
    lines += ["", "## Planning", "",
              f"- First plans valid before any repair (the unverified baseline): {first_valid} of {len(planned)} "
              f"({100 * first_valid / n:.0f}%)",
              f"- Plans that needed a model-derived repair: {repaired} of {len(planned)} ({100 * repaired / n:.0f}%)",
              f"- Plans that needed LLM feedback (more than one planning call): {feedback} of {len(planned)} ({100 * feedback / n:.0f}%)",
              f"- Mean planning calls per run: {calls:.2f}",
              f"- Flown with the graph search's plan after the planner found none: "
              f"{sum(1 for r in results if r.get('planned_by') == 'search')} of {len(results)}"]
    goal_methods = Counter((r.get("goal_extraction") or {}).get("method") for r in results)
    lines.append(f"- Goal extraction: " + ", ".join(f"{k} {v}" for k, v in goal_methods.items()))
    # extracted goals against the guide's suite table
    compared = [r for r in results if "goal_match" in r]
    if compared:
        matched = sum(1 for r in compared if r["goal_match"])
        lines += ["", "## Goals against the suite table", "",
                  f"- Extracted goal equals the expected goal: {matched} of {len(compared)}",
                  "- The feasibility table above uses the extracted goal. Mismatches, with the search's verdict on both goals:"]
        for r in compared:
            if not r["goal_match"]:
                got = (r.get("feasibility") or {}).get("reachable")
                exp = (r.get("feasibility_expected") or {}).get("reachable")
                lines.append(f"  - #{r['case_index']} {r['placement']} seed {r['seed']}: extracted {_goal_text(r['goal'])} "
                             f"(reachable {got}), expected {_goal_text(r['goal_expected'])} (reachable {exp})")
    flown = [r for r in results if r.get("flight")]
    if flown:
        mx = max(r["flight"]["max_tracking_error_m"] for r in flown)
        rms = sum(r["flight"]["rms_tracking_error_m"] for r in flown) / len(flown)
        lines += ["", "## Flight", "", f"- Flights: {len(flown)}; largest tracking error {mx:.3f} m; mean RMS tracking error {rms:.3f} m",
                  f"- Mean flight duration {sum(r['flight']['duration_s'] for r in flown) / len(flown):.1f} s"]
        fl = [r["flight"] for r in flown if r["flight"].get("max_tilt_deg") is not None]    # older records lack these
        if fl:
            rates = [f["rms_body_rate_deg_s"] for f in fl if f["rms_body_rate_deg_s"] is not None]
            clear = [f["min_clearance_m"] for f in fl if f["min_clearance_m"] is not None]
            lines += [f"- Largest tilt {max(f['max_tilt_deg'] for f in fl):.1f} deg"
                      + (f"; mean RMS roll/pitch rate {sum(rates) / len(rates):.1f} deg/s" if rates else ""),
                      (f"- Closest to an obstacle {min(clear):.3f} m (outside take-off and touch-down); " if clear else "- ")
                      + f"closest to the person {min(f['min_person_distance_m'] for f in fl):.3f} m"]
    searched = [r for r in results if r.get("planned_by") == "search"]
    if searched:
        lines += ["", "## Flown with the search's plan (the planner's misses)", ""]
        for r in searched:
            lines.append(f"- #{r['case_index']} {r['placement']} seed {r['seed']}: {r['outcome']}; the planner's last "
                         f"failure - {failure_reason({'outcome': 'infeasible', 'failure': r.get('planner_failure')})}")
    # failed cases
    lines += ["", "## Failed cases", ""]
    bad = [r for r in results if r["outcome"] != "success"]
    if not bad:
        lines.append("None.")
    for r in bad:
        reach = (r.get("feasibility") or {}).get("reachable")
        tag = "correct refusal" if (reach is False and r["outcome"] == "infeasible") else ("miss" if reach else r["outcome"])
        lines.append(f"- #{r['case_index']} {r['placement']} seed {r['seed']} ({tag}): {r['outcome']} - {failure_reason(r)}")
    path.write_text("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", default=str(REPO / "configs" / "suite.yaml"))
    ap.add_argument("--scene")
    ap.add_argument("--activity")
    ap.add_argument("--planner")
    ap.add_argument("--mode")
    ap.add_argument("--name", default=None)
    ap.add_argument("--instructions", type=int, nargs="*", help="suite numbers of the instructions to run (default: all)")
    ap.add_argument("--config", default=str(DEFAULT))
    args = ap.parse_args()
    suite = yaml.safe_load(Path(args.suite).read_text())
    suite["planner"] = args.planner or suite.get("planner", "llm")
    suite["mode"] = args.mode or suite.get("mode", "dynamic")
    suite["scene"] = args.scene or suite["scene"]
    suite["activity"] = args.activity or suite.get("activity", "stand")
    cfg = load_config(args.config)
    name = args.name or "_".join([Path(args.suite).stem, *([args.scene] if args.scene else []),
                                  *([suite["activity"]] if suite["activity"] != "stand" else []), suite["planner"], suite["mode"]])
    out = REPO / "outputs" / "eval" / name
    out.mkdir(parents=True, exist_ok=True)
    results_path = out / "results.jsonl"
    done = {}
    if results_path.exists():
        for line in results_path.read_text().splitlines():
            r = json.loads(line)
            done[r["case"]] = r
    (out / "suite.json").write_text(json.dumps({**suite, "versions": versions()}, indent=1))
    cases = [(i, c, p, s) for p in suite["placements"] for s in suite["seeds"]
             for i, c in enumerate(suite["instructions"], 1) if not args.instructions or i in args.instructions]
    pending = [(i, c, p, s) for i, c, p, s in cases if done.get(case_key(i, p, s), {}).get("outcome") in (None, "error")]
    started, llm = False, None
    if pending and suite["planner"] == "llm":
        started = ensure_server()
        pc = cfg["planner"]
        llm = LLM(out / "llm_log_tmp.jsonl", temperature=pc["temperature"], max_tokens=pc["max_tokens"])
    try:
        for i, c, p, s in pending:
            key = case_key(i, p, s)
            text = c["text"]
            t0 = time.time()
            try:
                r = run(text, suite["scene"], p, s, suite["planner"], suite["mode"], save_video=False,
                        run_id=f"eval/{name}/runs/{key}", cfg=cfg, llm=llm, expected_goals=c["expected"],
                        activity=suite["activity"])
            except Exception as e:
                r = {"instruction": text, "scene": suite["scene"], "placement": p, "seed": s, "outcome": "error",
                     "error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc()}
            r.update(case=key, case_index=i)
            r.pop("planning_rounds", None)     # kept in the run's own result.json
            with results_path.open("a") as f:
                f.write(json.dumps(r, default=str) + "\n")
            done[key] = r
            print(f"{key}: {r['outcome']} ({time.time() - t0:.0f} s)", flush=True)
            summarise([done[k] for k in sorted(done)], suite, out / "summary.md")
    finally:
        if started:
            stop_server()
    summarise([done[k] for k in sorted(done)], suite, out / "summary.md")
    print((out / "summary.md").read_text())


if __name__ == "__main__":
    main()
