"""Builds the project page from finished demo runs.

    python page/build.py [--demos outputs/demos] [--out outputs/page]

Everything on the page comes from the runs: videos and photos, the goal the LLM read, the plan, the flown path, the
furniture (the simulator's clearance field seen from above), the camera views and the checks. The test results are
text in index.html. The page is plain files: open index.html, or serve the folder anywhere.
"""
import argparse
import json
import shutil
import subprocess
from pathlib import Path

import imageio.v2 as imageio
import numpy as np

from camdrone.world import World

PAGE = Path(__file__).resolve().parent
REPO = PAGE.parent


def video(src: Path, dst: Path, left: int):
    """One half of demo.mp4 (third person left, onboard camera right), small enough for the web."""
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vf", f"crop=960:540:{left}:0", "-an", "-c:v", "libx264",
                    "-preset", "slow", "-crf", "28", "-g", "25", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)], check=True)


def furniture(world_dir: Path, person) -> dict:
    """What stands between 0.4 and 2 m above the floor, as SVG paths in metres: the furniture and walls, and what is
    within 0.9 m of the person's axis, which is the space their movements take (and a seat they sit on)."""
    f = np.load(world_dir / "field.npz")
    res, (x0, y0, z0) = float(f["resolution"]), f["origin"]
    a, b = (int(round((z - z0) / res)) for z in (0.4, 2.0))
    solid = f["values"][:, :, a:b].min(2) < 0.08
    nx, ny = solid.shape
    x, y = np.meshgrid(x0 + res * np.arange(nx), y0 + res * np.arange(ny), indexing="ij")
    body = np.hypot(x - person[0], y - person[1]) < 0.9

    def path(mask):
        d = []
        for i, row in enumerate(mask):
            for s, e in np.flatnonzero(np.diff(np.r_[0, row.astype(int), 0])).reshape(-1, 2):
                d.append(f"M{x0 + (i - .5) * res:.2f} {y0 + (s - .5) * res:.2f}h{res + .01:.2f}v{(e - s) * res:.2f}h-{res + .01:.2f}z")
        return "".join(d)

    return {"path": path(solid & ~body), "body": path(solid & body), "box": [round(float(v), 2) for v in (x0, y0, nx * res, ny * res)]}


def demo(folder: Path, out: Path) -> dict:
    r = json.loads((folder / "result.json").read_text())
    track = json.loads((folder / "track.json").read_text())
    world = World.load(Path(r["world"]) / "world.json")
    p = world.persons["person_1"]
    name = folder.name
    media = out / "media"
    for half, left in (("outside", 0), ("drone", 960)):
        if not (media / f"{name}_{half}.mp4").exists():
            video(folder / "demo.mp4", media / f"{name}_{half}.mp4", left)
    for photo in folder.glob("photo_*.png"):
        imageio.imwrite(media / f"{name}_{photo.stem}.jpg", imageio.imread(photo), quality=85)
    shot = next(c for c in r["checks"])
    step = next(s for s in track["steps"] if s["index"] == shot["index"])
    at = (step["start"] + step["end"]) / 2 if shot["primitive"] != "TAKEPHOTO" else step["end"] - 0.2
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{at:.2f}", "-i", str(media / f"{name}_drone.mp4"), "-frames:v", "1",
                    "-q:v", "4", str(media / f"{name}.jpg")], check=True)
    cells = {}
    for v, free in p.free.items():
        x, y, _ = world.cell_position("person_1", v)
        cells.setdefault(f"{v.dist},{v.side}", {"xy": [round(x, 2), round(y, 2)]})[v.level] = bool(free)
    return {"name": name, "instruction": r["instruction"], "activity": r["activity"], "scene": r["scene"],
            "outcome": r["outcome"], "message": r["message"], "reading": r["reading_seconds"], "planning": r["planning_seconds"],
            "goals": r["goal"]["shots"],
            "unsupported": r["goal"]["unsupported"], "steps": track["steps"],
            "path": [[t, round(x, 2), round(y, 2), round(z, 2)] for t, x, y, z in track["path"][::5]],
            "person": {"xy": [round(float(c), 2) for c in p.position], "yaw": round(float(p.yaw), 3)},
            "map": furniture(Path(r["world"]), p.position), "cells": list(cells.values()),
            "checks": [{"shot": c["shot"], "view": c["view_end"], "pass": c["pass"],
                        "list": [{"name": k, "pass": v["pass"]} for k, v in c["checks"].items()]} for c in r["checks"]],
            "flight": r["flight"], "photos": len(list(folder.glob("photo_*.png")))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demos", default=str(REPO / "outputs" / "demos"))
    ap.add_argument("--out", default=str(REPO / "outputs" / "page"))
    args = ap.parse_args()
    out = Path(args.out)
    (out / "media").mkdir(parents=True, exist_ok=True)
    folders = sorted(f for f in Path(args.demos).iterdir() if (f / "track.json").exists())
    demos = [demo(f, out) for f in folders]
    (out / "data.js").write_text(f"window.DEMOS={json.dumps(demos, separators=(',', ':'))};\n")
    for f in ("index.html", "drone.webp"):
        shutil.copy(PAGE / f, out / f)
    print(len(demos), "demos,", round(sum(f.stat().st_size for f in out.rglob("*") if f.is_file()) / 1e6, 1), "MB in", out)


if __name__ == "__main__":
    main()
