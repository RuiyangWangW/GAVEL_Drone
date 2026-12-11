"""Reference trajectories against the guide's table, on the hand-made open world (no simulator, no renderer)."""
import math
from pathlib import Path

import numpy as np
import pytest

from camdrone.config import load_config
from camdrone.trajectories import Builder, min_jerk
from camdrone.world import World

FIX = Path(__file__).parent / "fixtures"
DT = 0.01


class OpenGrid:
    """Every node free: straight-line paths."""
    def shortest_path(self, a, b):
        return [tuple(a[:2]), tuple(b[:2])]

    def index(self, pts):
        return np.zeros((len(pts), 2), int)

    free = np.ones((1, 1), bool)


@pytest.fixture(scope="module")
def builder():
    world = World.load(FIX / "world_open.json")
    return Builder(world, OpenGrid(), load_config(), DT)


def S(*names):
    with_p = {"NAVIGATETO", "TAKEPHOTO", "HOLD", "ORBIT", "DOLLYZOOM", "PUSHIN", "PULLOUT", "ARCLEFT", "ARCRIGHT", "RISE", "LOWER"}
    return [{"primitive": n, "arg": "person_1"} if n in with_p else {"primitive": n} for n in names]


def by_name(segs, name):
    return next(s for s in segs if s.primitive == name)


def test_min_jerk_profile():
    u = np.linspace(0, 1, 11)
    assert np.allclose(min_jerk(u), 10 * u ** 3 - 15 * u ** 4 + 6 * u ** 5)
    assert min_jerk(0.0) == 0 and min_jerk(1.0) == 1


def test_orbit_goes_towards_the_cameras_right_and_closes(builder):
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "STARTRECORDING", "ORBIT", "STOPRECORDING", "LAND"))
    orbit = by_name(segs, "ORBIT")
    az = np.unwrap(np.arctan2(orbit.pos[:, 1], orbit.pos[:, 0]))      # the person is at the origin facing +x
    assert az[-1] - az[0] == pytest.approx(2 * math.pi, abs=1e-6)       # counter-clockwise: front -> left -> back
    assert np.allclose(orbit.pos[0], orbit.pos[-1], atol=1e-6)
    assert len(orbit.pos) * DT == pytest.approx(2 * 2 * math.pi / 0.5, abs=DT)   # medium radius 2 m at 0.5 m/s
    r = np.hypot(orbit.pos[:, 0], orbit.pos[:, 1])
    assert np.allclose(r, 2.0) and np.allclose(orbit.pos[:, 2], 1.5)


def test_arcright_from_front_reaches_the_left_cell(builder):
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "ARCRIGHT", "LAND"))
    arc = by_name(segs, "ARCRIGHT")
    assert np.allclose(arc.pos[-1], (0.0, 2.0, 1.5), atol=1e-9)
    assert len(arc.pos) * DT == pytest.approx(2 * (math.pi / 2) / 0.5, abs=DT)


def test_pushin_duration_and_aim(builder):
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "PUSHIN", "LAND"))
    push = by_name(segs, "PUSHIN")
    assert len(push.pos) * DT == pytest.approx(max(1.0 / 0.4, 2.0), abs=DT)
    assert np.allclose(push.pos[-1], (1.0, 0.0, 1.5))
    assert push.aim[0][2] == pytest.approx(0.72 * 1.7) and push.aim[-1][2] == pytest.approx(0.92 * 1.7)


def test_dolly_zoom_lens_keeps_the_person_size(builder):
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "STARTRECORDING", "DOLLYZOOM", "HOLD", "STOPRECORDING", "LAND"))
    dz = by_name(segs, "DOLLYZOOM")
    r = np.hypot(dz.pos[:, 0], dz.pos[:, 1])
    vfov0 = 40.0
    expect = np.degrees(2 * np.arctan(np.tan(np.radians(vfov0) / 2) * 2.0 / r))
    assert np.allclose(dz.vfov, expect)
    assert np.allclose(np.tan(np.radians(dz.vfov) / 2) * r, np.tan(np.radians(vfov0) / 2) * 2.0)   # constant size
    assert np.allclose(dz.aim, dz.aim[0])                        # the aim point stays put during the zoom
    reset = by_name(segs, "LENSRESET")                            # recording continues: eased lens reset
    assert len(reset.vfov) * DT == pytest.approx(1.5, abs=DT) and reset.vfov[-1] == pytest.approx(vfov0)
    assert by_name(segs, "HOLD").vfov[0] == pytest.approx(vfov0)


def test_dolly_zoom_then_stop_resets_at_once(builder):
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "STARTRECORDING", "DOLLYZOOM", "STOPRECORDING", "LAND"))
    assert not any(s.primitive == "LENSRESET" for s in segs)
    assert by_name(segs, "STOPRECORDING").vfov[0] == pytest.approx(40.0)


def test_takeoff_and_land(builder):
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "TAKEPHOTO", "LAND"))
    up = by_name(segs, "TAKEOFF")
    assert np.allclose(up.pos[:, :2], up.pos[0, :2]) and up.pos[-1][2] == pytest.approx(1.5)
    assert len(up.pos) * DT == pytest.approx(1.5 / 0.5, abs=DT)
    land = by_name(segs, "LAND")
    assert np.allclose(land.pos[-1], builder.pad)
    assert by_name(segs, "TAKEPHOTO").shot == "photo"


def test_unrecorded_move_captures_nothing(builder):
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "PULLOUT", "STARTRECORDING", "RISE", "STOPRECORDING", "LAND"))
    assert by_name(segs, "PULLOUT").shot is None and by_name(segs, "RISE").shot == "rise"
