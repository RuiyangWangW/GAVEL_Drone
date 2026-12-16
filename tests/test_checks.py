"""Shot size on the projected whole body: furniture may hide the legs, not the head."""
import math

from camdrone.config import load_config
from camdrone.sim.checks import dolly, shot_size

CFG = load_config()


def lens(radii, start=40.0):
    """The lens of a dolly zoom: distance x tan(fov / 2) stays constant."""
    return [2 * math.degrees(math.atan(math.tan(math.radians(start) / 2) * radii[0] / r)) for r in radii]


def frame(top, bottom, body_top, body_bottom, H=90, margin=1):
    return {"pixels": 500, "top": top, "bottom": bottom, "height": (bottom - top + 1) / H,
            "body_top": body_top, "body_bottom": body_bottom, "body_height": (body_bottom - body_top + 1) / H,
            "body_height_in_frame": (min(body_bottom, H - 1) - max(body_top, 0) + 1) / H,
            "body_cut_bottom": body_bottom >= H - 1 - margin, "body_head_in_frame": body_top > margin}


def test_far_shot_with_hidden_legs_passes():
    # whole body rows 10-79 (0.78 of the frame); a sofa hides everything below row 45
    ok, values = shot_size(frame(10, 45, 10, 79), "far", CFG)
    assert ok and values["box_height"] == 0.778 and values["visible_box_height"] == 0.4


def test_far_shot_too_small_fails():
    ok, _ = shot_size(frame(30, 64, 30, 64), "far", CFG)      # 0.39 of the frame: the drone is too far
    assert not ok


def test_medium_shot_with_hidden_legs_passes():
    # the body runs out of the frame (feet at row 120) but the visible person ends at row 70
    ok, values = shot_size(frame(8, 70, 8, 120), "medium", CFG)
    assert ok and values["cut_bottom"] and values["visible_box_height"] == 0.7


def test_medium_shot_whose_feet_are_in_frame_fails():
    ok, _ = shot_size(frame(8, 80, 8, 80), "medium", CFG)     # a far framing, not a medium one
    assert not ok


def test_hidden_head_fails():
    # the projected head is at row 8 but the visible person starts at row 25: only the body is seen
    ok, values = shot_size(frame(25, 89, 8, 120), "medium", CFG)
    assert not ok and not values["head_visible"]


def test_visible_top_above_the_projected_head_passes():
    ok, _ = shot_size(frame(4, 89, 8, 120), "medium", CFG)    # seen from below, the face rises above the axis point
    assert ok


def test_person_not_in_frame_fails():
    ok, values = shot_size({"pixels": 0}, "medium", CFG)
    assert not ok and "reason" in values


def test_dolly_size_is_the_projected_body():
    """A table hides more of the legs as the drone backs off: the visible box shrinks by 20%, the body keeps
    its projected size; the radius changes by 1 m."""
    frames = [frame(10, 70 - k, 10, 79) for k in range(0, 13, 3)]
    d = dolly(frames, [2.0, 2.5, 3.0], lens([2.0, 2.5, 3.0]), CFG)
    assert d["pass"] and d["size_change"] == 0.0 and d["visible_size_change"] > 0.15


def test_dolly_from_close_measures_the_frame():
    """From a close cell the feet project far below the frame (rows 259 to 243 along a dolly from 1 m to 2 m,
    and more with the drone a few cm low): the whole body changes by 19%, the person in the frame does not."""
    frames = [frame(28, 89, 28, 259 - k) for k in (0, 16, -30, 10)]
    d = dolly(frames, [1.0, 1.5, 2.0], lens([1.0, 1.5, 2.0]), CFG)
    assert d["pass"] and d["size_change"] == 0.0 and d["whole_body_size_change"] > 0.15


def test_dolly_whose_body_grows_fails():
    frames = [frame(10, 79, 10, 79), frame(5, 85, 5, 85)]          # the drone lagged behind the lens
    assert not dolly(frames, [2.0, 3.0], lens([2.0, 3.0]), CFG)["pass"]
    assert not dolly([frame(10, 79, 10, 79)] * 2, [2.0, 2.5], lens([2.0, 2.5]), CFG)["pass"]   # 0.5 m: not a dolly


def test_backing_away_without_the_zoom_is_not_a_dolly():
    """Starting close, the feet are below the frame: the person's size in the picture barely changes (13%), but the
    lens did not follow the distance."""
    frames = [frame(28, 89, 28, 259), frame(36, 89, 36, 180)]
    d = dolly(frames, [1.0, 2.0], [40.0, 40.0], CFG)
    assert d["size_change"] < 0.15 and d["lens_change"] == 1.0 and not d["pass"]
