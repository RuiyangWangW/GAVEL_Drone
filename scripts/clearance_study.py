"""How many requests of a test are possible at all with another drone clearance (a smaller drone), without flying.

    python scripts/clearance_study.py configs/heldout.yaml 0.20 [--shard 0/4]

Builds every world of the test again with affordance.min_clearance set to the given value, with the person and the pad
at the same spots, and asks the planner whether the true request (any accepted reading) has a plan. Worlds go to
outputs/clearance/<value>/.
"""
import argparse
import copy
import json
from pathlib import Path

import yaml

from camdrone.config import REPO, load_config
from camdrone.eval import cases
from camdrone.planner import Planner
from camdrone.score import load_truth
from camdrone.sim.scene import ensure_world, setup_world, world_dir
from camdrone.world import World

ap = argparse.ArgumentParser()
ap.add_argument("test")
ap.add_argument("clearance", type=float)
ap.add_argument("--shard", default="0/1")
args = ap.parse_args()
cfg, truth = load_config(), load_truth()
small = copy.deepcopy(cfg)
small["affordance"]["min_clearance"] = args.clearance
k, n = map(int, args.shard.split("/"))
todo = cases(yaml.safe_load(Path(args.test).read_text()))
worlds = list(dict.fromkeys(c["world"] for c in todo))[k::n]
out = REPO / "outputs" / "clearance" / f"{args.clearance:.2f}"
out.mkdir(parents=True, exist_ok=True)
for w in worlds:
    scene, placement, seed, activity = w
    if not (world_dir(*w[:3], activity) / "world.json").exists():
        continue                                # no usable spot: not part of the test's runs either
    now, _ = ensure_world(scene, placement, seed, cfg, activity)
    d = out / scene / f"{placement}_{activity}_s{seed}"
    if not (d / "world.json").exists():
        setup_world(scene, placement, seed, small, d, now.lattice["level_height"]["high"], activity, now.start_pad)
    then = World.load(d / "world.json")
    assert then.persons["person_1"].position == now.persons["person_1"].position
    possible = lambda world, c, t: any(g and Planner(world, c).plan(g) is not None for g in t["readings"])
    with (out / f"{Path(args.test).stem}_{k}of{n}.jsonl").open("a") as f:
        for c in todo:
            t = truth[c["instruction"]]
            if c["world"] == w and any(t["readings"]):
                f.write(json.dumps({"world": w, "number": c["number"], "now": possible(now, cfg, t), "then": possible(then, small, t),
                                    "free_now": sum(now.persons["person_1"].free.values()),
                                    "free_then": sum(then.persons["person_1"].free.values())}) + "\n")
    print(w, "done", flush=True)
