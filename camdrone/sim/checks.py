"""Per-shot checks on the check renderer's person masks and the flown positions.

For each captured shot: end pose (and the swept azimuth for ORBIT), visible, centred, shot size at the
end view, and for DOLLYZOOM the constant person size while the radius changes.
Shot size is judged on the person's whole body projected into the frame, so furniture may hide the legs
(the guide measures the visible box; changed at the user's request).
"""
from __future__ import annotations

import math

import numpy as np

from ..world import World
from .executor import Flight, SegmentRecord


def _frames_of(flight: Flight, rec: SegmentRecord) -> list[dict]:
    return [f["check"] for f in flight.frames[rec.frame_start - 1: rec.frame_end] if f["check"] is not None]


def _sweep_deg(world: World, rec: SegmentRecord) -> float:
    p = world.persons[rec.person].position
    pos = np.asarray(rec.positions)
    if len(pos) < 2:
        return 0.0
    az = np.unwrap(np.arctan2(pos[:, 1] - p[1], pos[:, 0] - p[0]))
    return float(np.degrees(abs(az[-1] - az[0])))


def shot_size(check: dict | None, dist: str, cfg: dict) -> tuple[bool, dict]:
    """The guide's rule applied to the person's whole body, feet to the top of the head, projected into the
    end frame: furniture may hide the legs. The top of the visible person must be the head."""
    c = cfg["checks"]
    if not check or not check.get("pixels"):
        return False, {"reason": "person not in the end frame"}
    head_visible = check["top"] - check["body_top"] <= c["head_visible_tolerance_px"]
    values = {"box_height": round(check["body_height"], 3), "cut_bottom": check["body_cut_bottom"],
              "head_in_frame": check["body_head_in_frame"], "head_visible": head_visible,
              "visible_box_height": round(check["height"], 3)}
    if dist == "far":
        ok = c["far_box_min"] <= check["body_height"] <= c["far_box_max"] and not check["body_cut_bottom"]
    else:
        ok = check["body_cut_bottom"] and check["body_head_in_frame"]
    return bool(ok and head_visible), values


def check_shot(world: World, flight: Flight, rec: SegmentRecord, cfg: dict) -> dict:
    c = cfg["checks"]
    out = {"index": rec.index, "primitive": rec.primitive, "shot": rec.shot,
           "view_end": rec.view_end.key() if rec.view_end else None, "checks": {}}
    checks = out["checks"]
    # 1. end pose
    target = np.array(world.cell_position(rec.person, rec.view_end))
    end_err = float(np.linalg.norm(np.asarray(rec.end_position) - target))
    checks["end_pose"] = {"pass": end_err <= c["end_pose_tolerance"], "error_m": round(end_err, 4)}
    if rec.primitive == "ORBIT":
        sweep = _sweep_deg(world, rec)
        checks["orbit_sweep"] = {"pass": sweep >= c["orbit_min_sweep_deg"], "sweep_deg": round(sweep, 1)}
    # frames of the shot: the photo frame for a photo, else the checked frames of the primitive
    frames = [rec.photo_check] if rec.primitive == "TAKEPHOTO" else _frames_of(flight, rec)
    frames = [f for f in frames if f is not None]
    n = len(frames)
    present = [f for f in frames if f.get("pixels")]
    # 2. visible
    vis = len(present) / n if n else 0.0
    checks["visible"] = {"pass": n > 0 and vis >= c["visible_fraction"], "fraction": round(vis, 3), "frames": n}
    # 3. centred
    lo, hi = 0.5 - c["centred_band"] / 2, 0.5 + c["centred_band"] / 2
    centred = sum(1 for f in present if lo <= f["centroid_x"] <= hi) / n if n else 0.0
    checks["centred"] = {"pass": n > 0 and centred >= c["centred_fraction"], "fraction": round(centred, 3)}
    # 4. shot size at the end view
    end = rec.photo_check if rec.primitive == "TAKEPHOTO" else rec.end_check
    ok, values = shot_size(end, rec.view_end.dist, cfg)
    checks["shot_size"] = {"pass": ok, "dist": rec.view_end.dist, **values}
    # 5. dolly zoom: the person keeps its size while the radius changes
    if rec.primitive == "DOLLYZOOM":
        checks["dolly"] = dolly(present, rec.radii, rec.vfovs, cfg)
    out["pass"] = all(v["pass"] for v in checks.values())
    return out


def dolly(frames: list, radii: list, vfovs: list, cfg: dict) -> dict:
    """The person keeps its size while the radius changes. Two tests of the size. The lens: distance x tan(fov / 2),
    the height of the view at the person, must stay constant along the flown path. The picture: the size is the projected whole body clipped to the
    frame: the guide's visible box, with what furniture hides counted as seen (the user's choice for shot
    size). Not the whole body: from a close cell the feet project far below the frame, where a few cm of
    flight height change their row by several percent of the body. The other two sizes are recorded too."""
    c = cfg["checks"]
    change = lambda h: (max(h) - min(h)) / h[0] if h else float("inf")
    size = change([f["body_height_in_frame"] for f in frames])
    radius_change = abs(radii[-1] - radii[0]) if len(radii) >= 2 else 0.0
    lens = change([r * math.tan(math.radians(v) / 2) for r, v in zip(radii, vfovs)])
    return {"pass": (size < c["dolly_size_change_max"] and lens < c["dolly_lens_change_max"]
                     and radius_change >= c["dolly_radius_change_min"]),
            "size_change": round(size, 3), "lens_change": round(lens, 3), "radius_change_m": round(radius_change, 3),
            "whole_body_size_change": round(change([f["body_height"] for f in frames]), 3),
            "visible_size_change": round(change([f["height"] for f in frames]), 3)}


def run_checks(world: World, flight: Flight, cfg: dict) -> list[dict]:
    return [check_shot(world, flight, rec, cfg) for rec in flight.segments if rec.shot is not None]
