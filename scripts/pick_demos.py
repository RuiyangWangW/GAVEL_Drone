"""Picks the demo videos from finished test runs by a fixed rule and writes configs/demos.yaml.

    python scripts/pick_demos.py outputs/eval/heldout2 outputs/eval/heldout outputs/eval/suite

One demo per activity: the first run, in the order of the test, that was filmed as asked with at least two shots, from a
spot where an outside camera can see the flight, with an instruction no earlier demo has. An activity without such a run
in the first folder takes it from the next one.
"""
import sys
from pathlib import Path

import yaml

from camdrone.config import REPO, load_config
from camdrone.eval import case_key, cases
from camdrone.score import load_results, load_truth, score
from camdrone.world import World

RULE = " ".join(__doc__.split("\n\n")[2].split())


def main():
    cfg, truth = load_config(), load_truth()
    picked, used = {}, set()
    activities = None
    for folder in map(Path, sys.argv[1:]):
        test = yaml.safe_load((folder / "test.json").read_text())
        activities = activities or test["activities"]
        results = {r["case"]: r for r in load_results(folder)}
        for c in cases(test):
            r, activity = results[case_key(c)], c["world"][3]
            if activity in picked or r["instruction"] in used or r["outcome"] != "success" or len(r["goal"]["shots"]) < 2:
                continue
            if score(r, truth[r["instruction"]], cfg)["category"] != "success":
                continue
            if World.load(Path(r["world"]) / "world.json").extra.get("third_person") is None:
                continue
            shots = "_".join(s["shot"] for s in r["goal"]["shots"])
            picked[activity] = {"name": f"{activity}_{shots}", "from": f"{folder.name}/{r['case']}",
                                **{k: r[k] for k in ("scene", "placement", "seed", "activity", "instruction")}}
            used.add(r["instruction"])
    demos = [picked[a] for a in activities if a in picked]
    head = "# The demo videos (python -m camdrone.demos), picked by scripts/pick_demos.py:\n# " + RULE + "\n"
    (REPO / "configs" / "demos.yaml").write_text(head + yaml.safe_dump({"demos": demos}, sort_keys=False, width=1000, allow_unicode=True))
    for d in demos:
        print(d["name"], "|", d["from"], "|", d["instruction"])
    print("without a demo:", [a for a in activities if a not in picked])


if __name__ == "__main__":
    main()
