"""Runs a test file: many instructions in many worlds, without video.

    python -m camdrone.eval --test configs/suite.yaml [--name NAME] [--shard 0/4] [--reading-only]

A test file lists the instruction files and the worlds, either as a grid (scenes x activities x placements x
seeds, every instruction in each) or as random draws (random: spots per scene, instructions per spot). The cases
do not contain the ground truth; camdrone.score adds it afterwards. Results go to outputs/eval/<name>/; a run that
is started again continues where it stopped. --shard k/n takes every n-th world, for one process per GPU.
--reading-only runs the LLM on the instructions and scores the goals, without worlds or flights.
"""
from __future__ import annotations

import argparse
import json
import random
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from .config import DEFAULT, REPO, load_config
from .llm import ensure_server, stop_server
from .run import make_llm, run, versions


def seated(activity: str) -> bool:
    from .sim import person
    return activity != person.STAND and person.load(activity).seated


def cases(test: dict) -> list[dict]:
    """{"world": (scene, placement, seed, activity), "number", "instruction"} in a fixed order, world by world."""
    items = [i["text"] for path in test["instructions"] for i in yaml.safe_load((REPO / path).read_text())["instructions"]]
    out = []
    if "random" in test:
        draw, rng = test["random"], random.Random(test["random"]["seed"])
        deck = []
        for scene in test["scenes"]:
            for spot in range(draw["spots_per_scene"]):
                activity = rng.choice(test["activities"])
                world = (scene, "seat" if seated(activity) else "random", spot, activity)
                for _ in range(draw["instructions_per_spot"]):
                    if not deck:               # every instruction comes up once before any comes up again
                        deck = rng.sample(range(len(items)), len(items))
                    n = deck.pop()
                    out.append({"world": world, "number": n + 1, "instruction": items[n]})
        return out
    for scene in test["scenes"]:
        for activity in test["activities"]:
            for placement in (["seat"] if seated(activity) else test["placements"]):
                for seed in test["seeds"]:
                    out += [{"world": (scene, placement, seed, activity), "number": n, "instruction": text}
                            for n, text in enumerate(items, 1)]
    return out


def case_key(c: dict) -> str:
    scene, placement, seed, activity = c["world"]
    return f"{scene}/{placement}_{activity}_s{seed}/{c['number']:02d}"


def read_only(test: dict, name: str, cfg: dict):
    """The LLM's reading of every instruction, scored."""
    from .goal import extract
    from .score import goal_text, load_truth, read_correctly
    from .world import goals_from_dicts
    out = REPO / "outputs" / "eval" / name
    out.mkdir(parents=True, exist_ok=True)
    llm = make_llm(cfg, out / "llm_log.jsonl")
    llm.log_path.write_text("")
    truth, right, lines = load_truth([REPO / p for p in test["instructions"]]), 0, []
    with ThreadPoolExecutor(8) as pool:
        goals = pool.map(lambda text: extract(text, ["person_1"], llm).to_dict(), truth)
    for (text, t), goal in zip(truth.items(), goals):
        ok = read_correctly(goal, t)
        right += ok
        if not ok:
            lines.append(f"- \"{text}\"\n  - read as: {goal_text(goals_from_dicts(goal['shots']))}; cannot: {goal['unsupported']}\n"
                         f"  - truth: {' OR '.join(goal_text(g) for g in t['readings'])}; a part it cannot do: {t['unsupported']}")
    text = f"# {name}\n\nRead correctly: {right} of {len(truth)} ({100 * right / len(truth):.1f}%).\n\n" + "\n".join(lines) + "\n"
    (out / "reading.md").write_text(text)
    print(text)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--test", default=str(REPO / "configs" / "suite.yaml"))
    ap.add_argument("--name")
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--reading-only", action="store_true")
    ap.add_argument("--config", default=str(DEFAULT))
    args = ap.parse_args()
    cfg = load_config(args.config)
    test = yaml.safe_load(Path(args.test).read_text())
    name = args.name or Path(args.test).stem
    started = ensure_server()
    try:
        if args.reading_only:
            return read_only(test, name, cfg)
        fly(test, name, cfg, args.shard)
    finally:
        if started:
            stop_server()


def fly(test: dict, name: str, cfg: dict, shard: str):
    from .sim.scene import ensure_world
    out = REPO / "outputs" / "eval" / name
    out.mkdir(parents=True, exist_ok=True)
    k, n = map(int, shard.split("/"))
    results = out / f"results_{k}of{n}.jsonl"
    done = {}
    for path in out.glob("results*.jsonl"):
        done.update({r["case"]: r["outcome"] for r in map(json.loads, path.read_text().splitlines())})
    (out / "test.json").write_text(json.dumps({**test, "versions": versions()}, indent=1))
    todo = cases(test)
    worlds = list(dict.fromkeys(c["world"] for c in todo))
    mine = set(worlds[k::n])
    llm = make_llm(cfg)
    no_world: dict = {}
    for c in todo:
        key = case_key(c)
        if c["world"] not in mine or done.get(key) not in (None, "error"):
            continue
        scene, placement, seed, activity = c["world"]
        t0 = time.time()
        base = {"instruction": c["instruction"], "scene": scene, "placement": placement, "seed": seed, "activity": activity}
        try:
            if c["world"] not in no_world:
                try:
                    ensure_world(scene, placement, seed, cfg, activity)
                    no_world[c["world"]] = None
                except RuntimeError as e:      # the house has no spot for this person, or none for the pad
                    no_world[c["world"]] = str(e)
            if no_world[c["world"]]:
                r = {**base, "outcome": "no_world", "error": no_world[c["world"]]}
            else:
                r = run(c["instruction"], scene, placement, seed, llm, cfg, activity, run_id=f"eval/{name}/runs/{key}")
        except Exception as e:
            r = {**base, "outcome": "error", "error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc()}
        r["case"] = key
        with results.open("a") as f:
            f.write(json.dumps(r, default=str) + "\n")
        print(f"{key}: {r['outcome']} ({time.time() - t0:.0f} s)", flush=True)


if __name__ == "__main__":
    main()
