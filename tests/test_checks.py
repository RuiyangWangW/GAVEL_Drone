"""Shot size on the projected whole body: furniture may hide the legs, not the head."""
from camdrone.config import load_config
from camdrone.sim.checks import shot_size

CFG = load_config()


def frame(top, bottom, body_top, body_bottom, H=90, margin=1):
    return {"pixels": 500, "top": top, "bottom": bottom, "height": (bottom - top + 1) / H,
            "body_top": body_top, "body_bottom": body_bottom, "body_height": (body_bottom - body_top + 1) / H,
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
