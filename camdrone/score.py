"""Scores finished runs against the ground truth. Runs never see the truth: it is joined here, by the text of the
instruction, so a correction of the truth only needs a new score.

    python -m camdrone.score outputs/eval/<name> [more folders ...]

Every run gets one category, the first stage that went wrong.
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from .config import REPO, load_config
from .planner import Planner
from .verifier import verify
from .world import World, goals_from_dicts

CATEGORIES = {
    "success": "every requested shot filmed, in order, and passed its checks",
    "reported": "part of the request is beyond the drone; it said so and filmed the rest",
    "refused": "read correctly, but a view is really blocked; refused with the closest alternative",
    "misread": "the goal differs from the truth",
    "flight": "stopped in flight",
    "poor shot": "a shot failed its checks",
    "software error": "the program failed",
}
GOOD = ("success", "reported", "refused")


def load_truth(paths=None) -> dict:
    """instruction text -> {"readings": accepted lists of shots, "unsupported": bool, "file": name}"""
    out = {}
    for path in paths or sorted((REPO / "configs").glob("*instructions.yaml")):
        for item in yaml.safe_load(Path(path).read_text())["instructions"]:
            out[item["text"]] = {"readings": [goals_from_dicts(r) for r in item["truth"]],
                                 "unsupported": bool(item.get("unsupported", False)), "file": Path(path).stem}
    return out


def read_correctly(goal: dict, truth: dict) -> bool:
    return (goals_from_dicts(goal["shots"]) in truth["readings"]
            and bool(goal["unsupported"]) == truth["unsupported"])


def score(r: dict, truth: dict, cfg: dict) -> dict:
    """category, and for a misread goal: was the request met anyway (delivered), was it possible at all here"""
    if r["outcome"] == "error":
        return {"category": "software error"}
    if read_correctly(r["goal"], truth):
        return {"category": {"blocked": "refused", "partial": "reported", "unsupported": "reported", "success": "success",
                             "execution_failed": "flight", "check_failed": "poor shot"}[r["outcome"]]}
    world = World.load(Path(r["world"]) / "world.json")
    planner = Planner(world, cfg)
    delivered = (r["outcome"] == "success" and not truth["unsupported"]
                 and any(len(g) == len(r["goal"]["shots"]) and verify(r["plan"], world, g).ok for g in truth["readings"]))
    possible = any(g and planner.plan(g) is not None for g in truth["readings"])
    return {"category": "misread", "delivered": delivered, "possible": possible}


def goal_text(shots: list) -> str:
    return "; ".join(map(str, shots)) or "no shot"


def table(title: str, rows: dict, columns: list[str]) -> list[str]:
    out = [f"| {title} | Runs | " + " | ".join(columns) + " |", "|---|---|" + "---|" * len(columns)]
    for name, c in rows.items():
        out.append(f"| {name} | {sum(c.values())} | " + " | ".join(str(c[k]) for k in columns) + " |")
    return out


def report(results: list[dict], truth: dict, cfg: dict) -> str:
    skipped = [r for r in results if r["outcome"] == "no_world"]
    runs = [r for r in results if r["outcome"] != "no_world"]
    for r in runs:
        r["score"] = score(r, truth[r["instruction"]], cfg)
    n = max(1, len(runs))
    count = Counter(r["score"]["category"] for r in runs)
    harmless = sum(1 for r in runs if r["score"].get("delivered"))
    good = sum(count[c] for c in GOOD)
    lines = [f"{len(runs)} runs. Right answer (filmed as asked, or correctly said what is impossible): {good} "
             f"({100 * good / n:.1f}%).", "", "| Category | Runs | Meaning |", "|---|---|---|"]
    lines += [f"| {c} | {count[c]} | {text} |" for c, text in CATEGORIES.items()]
    if count["misread"]:
        lines += ["", f"Of the {count['misread']} misread runs, {harmless} still filmed exactly what was asked."]
    if skipped:
        lines += ["", f"Not run: {len(skipped)} cases without a usable spot: "
                  + "; ".join(f"{v} x {k}" for k, v in Counter(r["error"] for r in skipped).items()) + "."]
    columns = [c for c in CATEGORIES if count[c]]
    for title, key in (("Person", lambda r: r["activity"]), ("Scene", lambda r: r["scene"]), ("Spot", lambda r: r["placement"])):
        rows = defaultdict(Counter)
        for r in sorted(runs, key=key):
            rows[key(r)][r["score"]["category"]] += 1
        if len(rows) > 1:
            lines += ["", *table(title, rows, columns)]
    flights = [r["flight"] for r in runs if r.get("flight")]
    if flights:
        worst = lambda k, f: f(x[k] for x in flights if x[k] is not None)
        lines += ["", f"Flight ({len(flights)} flights): largest tracking error {worst('max_tracking_error_m', max):.3f} m, largest "
                  f"tilt {worst('max_tilt_deg', max):.1f} deg, closest to furniture {worst('min_clearance_m', min):.2f} m, closest "
                  f"to the person's moving body {worst('min_body_distance_m', min):.2f} m, mean duration "
                  f"{sum(x['duration_s'] for x in flights) / len(flights):.1f} s."]
    lines += ["", "## Failures", ""]
    misread = defaultdict(list)
    for r in runs:
        if r["score"]["category"] == "misread":
            misread[(r["instruction"], goal_text(goals_from_dicts(r["goal"]["shots"])), tuple(r["goal"]["unsupported"]))].append(r)
    for (text, got, unsupported), rs in misread.items():
        t = truth[text]
        lines.append(f"- misread x{len(rs)}: \"{text}\" read as [{got}]" + (f" + cannot: {list(unsupported)}" if unsupported else "")
                     + f"; truth [{' ] or [ '.join(goal_text(g) for g in t['readings'])}]" + (" + a part it cannot do" if t["unsupported"] else "")
                     + (f"; filmed as asked anyway in {sum(r['score']['delivered'] for r in rs)}" if any(r["score"]["delivered"] for r in rs) else ""))
    for r in runs:
        c = r["score"]["category"]
        if c in ("flight", "poor shot", "software error"):
            why = {"flight": lambda: r["flight"]["aborted"], "software error": lambda: r["error"],
                   "poor shot": lambda: [(x["primitive"], k, v) for x in r["checks"] for k, v in x["checks"].items() if not v["pass"]]}[c]()
            lines.append(f"- {c}: {r['case']}: \"{r['instruction']}\": {why}")
    refused = Counter(b for r in runs if r["score"]["category"] == "refused" for b in [str(goals_from_dicts([x["goal"]])[0]) for x in r["blocked"]])
    if refused:
        lines += ["", "Blocked shots in the correct refusals: " + ", ".join(f"{k} ({v})" for k, v in refused.most_common()) + "."]
    return "\n".join(lines) + "\n"


def load_results(folder: Path) -> list[dict]:
    latest = {}
    for path in sorted(folder.glob("results*.jsonl")):
        for line in path.read_text().splitlines():
            r = json.loads(line)
            latest[r["case"]] = r
    return [latest[k] for k in sorted(latest)]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folders", nargs="+")
    args = ap.parse_args()
    cfg, truth = load_config(), load_truth()
    for folder in map(Path, args.folders):
        text = f"# {folder.name}\n\n" + report(load_results(folder), truth, cfg)
        (folder / "summary.md").write_text(text)
        print(text)


if __name__ == "__main__":
    main()
