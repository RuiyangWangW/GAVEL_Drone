"""Reference trajectories against the guide's table, on the hand-made open world (no simulator, no renderer)."""
import math
from pathlib import Path

import numpy as np
import pytest

from camdrone.config import load_config
from camdrone.trajectories import Builder, min_jerk
from camdrone.world import View, World

FIX = Path(__file__).parent / "fixtures"
DT = 0.01


class OpenGrid:
    """Every node free: straight-line paths."""
    def shortest_path(self, a, b):
        return [tuple(a[:2]), tuple(b[:2])]

    def index(self, pts):
        return np.zeros((len(pts), 2), int)

    free = np.ones((1, 1), bool)
    resolution = 0.1


class OpenField:
    """No obstacles: 10 m of clearance everywhere."""
    def query(self, pts):
        return np.full(np.asarray(pts).shape[:-1], 10.0)


@pytest.fixture(scope="module")
def builder():
    world = World.load(FIX / "world_open.json")
    return Builder(world, OpenGrid(), load_config(), DT, OpenField())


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


def size_in_picture(seg):
    """The share of the picture's height that 10 cm of the person around the aim point takes, by a pinhole camera."""
    cam = seg.pos - (0.0, 0.0, 0.10)
    fwd = seg.aim - cam
    fwd /= np.linalg.norm(fwd, axis=1, keepdims=True)
    right = np.cross(fwd, (0.0, 0.0, 1.0))
    up = np.cross(right / np.linalg.norm(right, axis=1, keepdims=True), fwd)
    row = lambda p: ((p - cam) * up).sum(1) / ((p - cam) * fwd).sum(1)
    half = np.array([0.0, 0.0, 0.05])
    return (row(seg.aim + half) - row(seg.aim - half)) / (2 * np.tan(np.radians(seg.vfov) / 2))


def test_dolly_zoom_from_close_and_high_keeps_the_person_size(builder):
    """The camera looks down by 33 degrees at first and by 18 at the end."""
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "RISE", "PUSHIN", "STARTRECORDING", "DOLLYZOOM", "STOPRECORDING", "LAND"))
    size = size_in_picture(by_name(segs, "DOLLYZOOM"))
    assert np.ptp(size) < 2e-3 * size[0]


def test_dolly_zoom_lens_keeps_the_person_size(builder):
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "STARTRECORDING", "DOLLYZOOM", "HOLD", "STOPRECORDING", "LAND"))
    dz = by_name(segs, "DOLLYZOOM")
    vfov0 = 40.0
    assert dz.vfov[0] == pytest.approx(vfov0) and np.ptp(size_in_picture(dz)) < 1e-3 * size_in_picture(dz)[0]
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
    # 1.3 m at 0.5 m/s would take 2.6 s and peak at 1.11 m/s^2: stretched to the 1.0 m/s^2 limit
    rise = 1.5 - builder.pad[2]
    assert len(up.pos) * DT == pytest.approx(max(rise / 0.5, math.sqrt(10 / math.sqrt(3) * rise / 1.0)), abs=DT)
    land = by_name(segs, "LAND")
    assert np.allclose(land.pos[-1], builder.pad)
    assert by_name(segs, "TAKEPHOTO").shot == "photo"


def test_unrecorded_move_captures_nothing(builder):
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "PULLOUT", "STARTRECORDING", "RISE", "STOPRECORDING", "LAND"))
    assert by_name(segs, "PULLOUT").shot is None and by_name(segs, "RISE").shot == "rise"


def _max_jump(segs):
    pos = np.concatenate([s.pos for s in segs])
    return float(np.linalg.norm(np.diff(pos, axis=0), axis=1).max())


def test_grid_legs_fly_at_eye_height(builder):
    """NAVIGATETO and LAND leave a low cell vertically and cross the room at eye height."""
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "LOWER", "ARCLEFT", "LAND"))
    land = by_name(segs, "LAND")
    eye = builder.eye_z
    assert land.pos[0, 2] < eye - 0.5                       # starts at a low cell
    moving = np.linalg.norm(np.diff(land.pos[:, :2], axis=0), axis=1) > 1e-6
    assert moving.sum() > 100 and np.allclose(land.pos[1:][moving, 2], eye)
    assert _max_jump(segs) < 0.02


def test_navigate_straight_up_is_continuous(builder):
    """Home directly above: NAVIGATETO is a vertical move, not a jump."""
    segs = builder.build(S("TAKEOFF", "NAVIGATETO", "LOWER", "TAKEPHOTO", "NAVIGATETO", "TAKEPHOTO", "LAND"))
    nav = [s for s in segs if s.primitive == "NAVIGATETO"][1]
    assert len(nav.pos) > 100 and _max_jump(segs) < 0.02


def test_path_stops_and_turns_at_each_vertex(builder):
    """A grid path with a corner: the drone stops at the vertex and turns there on the spot; it moves only
    along the pieces, facing along them."""
    xy = np.array([[0.0, 0.0], [2.0, 0.0], [2.0, 2.0]])
    parts, yaw = builder.along(xy, 1.5, 0.8, math.pi)
    p = np.concatenate([q for q, _ in parts])
    y = np.concatenate([w for _, w in parts])
    assert yaw == pytest.approx(math.pi / 2) and y[-1] == pytest.approx(math.pi / 2)
    v = np.linalg.norm(np.diff(p, axis=0), axis=1) / DT
    corner = np.linalg.norm(p - (2.0, 0.0, 1.5), axis=1) < 1e-9
    assert corner.any() and v[corner[1:]].max() < 1e-3                 # at rest on the vertex (mm/s)
    moving = v > 1e-6
    turning = np.abs(np.diff(y)) > 1e-9
    assert not (moving & turning).any()                                 # never turns while moving
    assert np.allclose(np.abs(np.cos(y[1:][moving]) * np.diff(p[:, 1])[moving]
                              - np.sin(y[1:][moving]) * np.diff(p[:, 0])[moving]), 0, atol=1e-9)   # faces along the piece


def test_references_keep_the_acceleration_limits(builder):
    """Every built plan stays within max_acceleration, short moves included, and turns on the spot within
    the yaw acceleration limit."""
    plans = [S("TAKEOFF", "NAVIGATETO", "STARTRECORDING", "ORBIT", "PUSHIN", "ARCLEFT", "RISE", "STOPRECORDING", "TAKEPHOTO", "LAND"),
             S("TAKEOFF", "NAVIGATETO", "LOWER", "ARCRIGHT", "PULLOUT", "TAKEPHOTO", "NAVIGATETO", "TAKEPHOTO", "LAND")]
    for plan in plans:
        for seg in builder.build(plan):
            if len(seg.pos) < 3:
                continue
            p = np.concatenate([seg.pos[:1], seg.pos])
            a = np.linalg.norm(np.diff(p, 2, axis=0), axis=1) / DT ** 2
            assert a.max() <= builder.tr["max_acceleration"] * 1.02, seg.primitive
    short = builder.straight((0, 0, 1.5), (0.3, 0, 1.5), 0.0, 0.8, 0.3)[0]     # 0.3 m: 0.375 s at 0.8 m/s
    assert len(short) * DT == pytest.approx(math.sqrt(10 / math.sqrt(3) * 0.3 / 1.0), abs=DT)
    _, y = builder.turn((0, 0, 1.5), 0.0, math.radians(10))
    yaw_acc = np.abs(np.diff(np.concatenate([[0.0, 0.0], y]), 2)) / DT ** 2
    assert np.degrees(yaw_acc.max()) <= builder.tr["max_yaw_acceleration_deg"] * 1.02


def test_routes_off_eye_level_use_clear_lattice_moves():
    """(far, left, eye) not free under a free (far, left, high): LAND from the high cell does not drop
    straight down there; it takes verified lattice moves to another eye-level cell first."""
    world = World.load(FIX / "world_open.json")
    p = world.persons["person_1"]
    blocked = View("far", "left", "eye")
    p.free[blocked] = False
    p.clear = {c for c in p.clear if blocked not in c}
    b = Builder(world, OpenGrid(), load_config(), DT, OpenField())
    route = b.lattice_route("person_1", View("far", "left", "high"))
    assert route[0] == View("far", "left", "high") and route[-1].level == "eye" and blocked not in route
    assert all(world.is_clear("person_1", u, v) for u, v in zip(route, route[1:]))
    segs = b.build(S("TAKEOFF", "NAVIGATETO", "RISE", "PULLOUT", "ARCRIGHT", "TAKEPHOTO", "LAND"))
    land = by_name(segs, "LAND")
    cell = np.array(world.cell_position("person_1", blocked))
    assert land.pos[0] == pytest.approx(np.array(world.cell_position("person_1", View("far", "left", "high"))))
    assert np.linalg.norm(land.pos - cell, axis=1).min() > 0.5
    assert _max_jump(segs) < 0.02 and np.allclose(land.pos[-1], b.pad)


def test_home_off_eye_level_without_a_lattice_route_joins_the_grid():
    """Home (medium, front, high) with no clear lattice pair: NAVIGATETO and LAND reach it and leave it
    through a clear straight segment to the eye-height grid."""
    from camdrone.sim.affordance import Grid
    world = World.load(FIX / "world_open.json")
    p = world.persons["person_1"]
    for v in (View("medium", "front", "eye"),):
        p.free[v] = False
    home = View("medium", "front", "high")
    p.clear = {c for c in p.clear if home not in c and View("medium", "front", "eye") not in c}
    p.home = home
    n = 49
    grid = Grid((-6.0, -6.0), 0.25, (n, n), np.full((n, n), 10.0), np.ones((n, n), bool), 0.45)
    grid.keep_out(p.position, 0.9)
    b = Builder(world, grid, load_config(), DT, OpenField())
    segs = b.build(S("TAKEOFF", "NAVIGATETO", "TAKEPHOTO", "LAND"))
    nav = by_name(segs, "NAVIGATETO")
    assert np.allclose(nav.pos[-1], world.cell_position("person_1", home))
    assert _max_jump(segs) < 0.02 and np.allclose(by_name(segs, "LAND").pos[-1], b.pad)


def test_land_near_the_pad_goes_straight_down(builder):
    start = builder.pad + np.array([0.05, 0.0, 0.3])
    land = builder.land(-1, start, 0.0, start, 60.0, False)
    assert land.pos[:, 2].max() <= start[2] + 1e-9
    assert np.allclose(land.pos[-1], builder.pad)
