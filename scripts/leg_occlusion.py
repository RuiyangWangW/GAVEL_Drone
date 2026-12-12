"""From each free medium/far cell: is the person's axis in sight at hips, knees and shins?

Usage: PYTHONPATH=$PWD python scripts/leg_occlusion.py outputs/eval <scene> [<scene> ...]
Prints one JSON line per stored world of the scene: the free medium/far cells whose knees or shins are
hidden. Then, for each failing shot_size check in outputs/eval/suite_<scene>_llm_dynamic/results.jsonl,
which of hips, knees and shins are in sight from its end cell. (REPORT.md section 3.4, open problem 4.)
"""
import json
import sys
from pathlib import Path

import numpy as np

from camdrone.config import load_config
from camdrone.sim.affordance import Geometry
from camdrone.sim.scene import add_person, load_house, world_dir
from camdrone.world import ALL_VIEWS, View, World

cfg = load_config()
af = cfg["affordance"]
FRACTIONS = {"hips": 0.53, "knees": 0.28, "shins": 0.10}
evals = Path(sys.argv[1])
for scene in sys.argv[2:]:
    failing = {}
    res = evals / f"suite_{scene}_llm_dynamic" / "results.jsonl"
    if res.exists():
        for line in open(res):
            r = json.loads(line)
            for c in r.get("checks") or []:
                if not c["checks"].get("shot_size", {}).get("pass", True):
                    failing.setdefault(f"{r['placement']}_s{r['seed']}", []).append((r["case"], c["view_end"]))
    for pl in ("open", "near_wall"):
        for seed in (0, 1, 2):
            wd = world_dir(scene, pl, seed)
            if not (wd / "world.json").exists():
                continue
            world = World.load(wd / "world.json")
            house = load_house(scene, "low")
            rng = add_person(house, world, "person_1", "low")
            geo = Geometry(house, rng, batch=af["probe_batch"], num_probes=af["num_probes"], image=af["visibility_image"],
                           visibility_fov_deg=af["visibility_fov_deg"], ring_half_angle_deg=af["ring_half_angle_deg"])
            p = world.persons["person_1"]
            views = [v for v in ALL_VIEWS if p.free[v] and v.dist in ("medium", "far")]
            pts = {k: (p.position[0], p.position[1], p.floor_z + f * p.height) for k, f in FRACTIONS.items()}
            seen = {}
            for k, t in pts.items():
                cells = np.array([world.cell_position("person_1", v) for v in views]).reshape(-1, 3)
                if not len(cells):
                    seen[k] = np.zeros(0, bool)
                    continue
                # seen: the ray from the cell to the person's axis hits the person first, or passes through a gap
                # (between the legs) to within 0.2 m of the axis; anything else in front hides that point
                targets = np.tile(t, (len(cells), 1))
                d, centre = geo._probe(cells, targets)
                n0, n1 = geo.person_range
                seen[k] = ((centre >= n0) & (centre < n1)) | (d[:, 0] >= np.linalg.norm(targets - cells, axis=1) - 0.2)
            hidden = [str(v) for i, v in enumerate(views) if not (seen["knees"][i] and seen["shins"][i])]
            print(json.dumps({"scene": scene, "world": f"{pl}_s{seed}", "free_medium_far": len(views),
                              "legs_hidden": len(hidden), "hips_hidden": int((~seen["hips"]).sum()), "cells": hidden}))
            for case, view in failing.get(f"{pl}_s{seed}", []):
                i = [str(v) for v in views].index(str(View.parse(view))) if str(View.parse(view)) in map(str, views) else None
                state = {k: (bool(seen[k][i]) if i is not None else None) for k in FRACTIONS}
                print(json.dumps({"failing": case, "view": view, "clear": state}))
            del geo, house
