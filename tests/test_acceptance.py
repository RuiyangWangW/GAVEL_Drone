"""Acceptance tests for the symbolic half, written from docs/implementation_guide.txt alone.

Sections covered: "World model", "Instruction to goal", "Verifier and repair", "Unit tests",
"Ground truth for feasibility" and the instruction table of "Test suite and showcase".

The tests do not trust the implementation: worlds are built here from the fixture JSON with cells and
pairs blocked selectively, and a small reference model of the guide's primitive tables (below) is used as
an independent oracle for randomised cross-checks of verify() and feasibility.search().

Run:  cd /home/ruiyangw/GAVEL_drone && source env.sh && python -m pytest -p no:cacheprovider tests/test_acceptance.py
"""
import atexit
import itertools
import json
import os
import random
import re
import shutil
import tempfile
from collections import deque
from pathlib import Path

import pytest

from camdrone import feasibility, verifier
from camdrone import goal as goal_mod
from camdrone import planner as planner_mod
from camdrone.world import GoalFact, View, World

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures"
P = "person_1"

# ---------------------------------------------------------------------------------------------------------
# Guide constants (World model > View lattice; Capture and move primitives)
# ---------------------------------------------------------------------------------------------------------
DISTS = ("close", "medium", "far")  # order of dist
SIDES = ("front", "left", "back", "right")  # cyclic; ARCRIGHT is one step forward
LEVELS = ("low", "eye", "high")  # order of level
ORDER = {"dist": DISTS, "side": SIDES, "level": LEVELS}
ATTR_INDEX = {"dist": 0, "side": 1, "level": 2}
ALL_CELLS = [(d, s, l) for d in DISTS for s in SIDES for l in LEVELS]
HOME = ("medium", "front", "eye")

FLIGHT = ("TAKEOFF", "LAND", "NAVIGATETO", "STARTRECORDING", "STOPRECORDING")
CAPTURE = ("TAKEPHOTO", "HOLD", "ORBIT", "DOLLYZOOM")
MOVES = ("PUSHIN", "PULLOUT", "ARCLEFT", "ARCRIGHT", "RISE", "LOWER")
ALL_PRIMITIVES = FLIGHT + CAPTURE + MOVES
WITH_PERSON = ("NAVIGATETO",) + CAPTURE + MOVES
RECORDED_ONLY = ("HOLD", "ORBIT", "DOLLYZOOM")
SHOT = {"TAKEPHOTO": "photo", "HOLD": "hold", "ORBIT": "orbit", "DOLLYZOOM": "dollyzoom",
        **{m: m.lower() for m in MOVES}}
ALL_SHOTS = tuple(SHOT.values())
MOVE_DELTA = {"PUSHIN": ("dist", -1), "PULLOUT": ("dist", +1), "ARCLEFT": ("side", -1),
              "ARCRIGHT": ("side", +1), "RISE": ("level", +1), "LOWER": ("level", -1)}

assert len(ALL_PRIMITIVES) == 15


def step_cell(cell, attr, delta):
    """One step in one attribute; None past the end of the lattice (side is cyclic)."""
    i = ATTR_INDEX[attr]
    values = ORDER[attr]
    j = values.index(cell[i]) + delta
    if attr == "side":
        j %= 4
    elif not 0 <= j < len(values):
        return None
    out = list(cell)
    out[i] = values[j]
    return tuple(out)


def quarter_arcs(d, l):
    return [((d, SIDES[i], l), (d, SIDES[(i + 1) % 4], l)) for i in range(4)]


def key(cell):
    return ",".join(cell)


def V(cell):
    return View(*cell)


def one_step_pairs():
    pairs = set()
    for c in ALL_CELLS:
        for attr in ATTR_INDEX:
            for delta in (-1, 1):
                n = step_cell(c, attr, delta)
                if n is not None:
                    pairs.add(frozenset((c, n)))
    return pairs


def guide_home(free):
    """home(p): (medium, front, eye) if free, otherwise the first free cell trying dist in the order
    medium, far, close; side front, left, right, back; level eye, high, low."""
    if free[HOME]:
        return HOME
    for d in ("medium", "far", "close"):
        for s in ("front", "left", "right", "back"):
            for l in ("eye", "high", "low"):
                if free[(d, s, l)]:
                    return (d, s, l)
    return None


# ---------------------------------------------------------------------------------------------------------
# World building: selective blocking, written to world.json and read back with World.load
# ---------------------------------------------------------------------------------------------------------
_SCRATCH = []


def _scratch_dir():
    if not _SCRATCH:
        base = os.environ.get("TMPDIR")
        if not base:  # never fall back to /tmp: keep scratch inside tests/
            base = str(HERE / "_scratch")
            os.makedirs(base, exist_ok=True)
        d = tempfile.mkdtemp(prefix="acceptance_worlds_", dir=base)
        atexit.register(shutil.rmtree, d, True)
        _SCRATCH.append(d)
    return _SCRATCH[0]


_counter = itertools.count()


class Spec:
    """A world description shared by the implementation (through world.json) and the reference model."""

    def __init__(self, blocked_cells=(), blocked_pairs=(), home="rule", stale_pairs=False, persons=(P,)):
        blocked_cells = set(blocked_cells)
        self.free = {c: c not in blocked_cells for c in ALL_CELLS}
        bp = {frozenset(p) for p in blocked_pairs}
        self.clear = {pr for pr in one_step_pairs()
                      if pr not in bp and (stale_pairs or all(self.free[c] for c in pr))}
        self.home = guide_home(self.free) if home == "rule" else home
        self.persons = tuple(persons)

    def clear_ok(self, a, b):
        return self.free[a] and self.free[b] and frozenset((a, b)) in self.clear

    def to_json(self):
        data = json.loads((FIXTURES / "world_open.json").read_text())
        base = data["persons"][P]
        base["free"] = {key(c): self.free[c] for c in ALL_CELLS}
        base["clear"] = sorted(sorted(key(c) for c in pr) for pr in self.clear)
        base["home"] = key(self.home) if self.home else None
        data["persons"] = {}
        for i, pid in enumerate(self.persons):
            q = json.loads(json.dumps(base))
            q["position"] = [6.0 * i, 0.0]
            q["instance_range"] = [100 + i, 101 + i]
            data["persons"][pid] = q
        return data

    def world(self):
        path = Path(_scratch_dir()) / f"world_{next(_counter)}.json"
        path.write_text(json.dumps(self.to_json()))
        return World.load(path)


def build(**kw):
    return Spec(**kw).world()


OPEN = World.load(FIXTURES / "world_open.json")
LEFT_WALL = World.load(FIXTURES / "world_left_wall.json")
LEFT_CELLS = [c for c in ALL_CELLS if c[1] == "left"]


# ---------------------------------------------------------------------------------------------------------
# Plans and goals
# ---------------------------------------------------------------------------------------------------------
def T(name, person=P):
    return {"primitive": name, "arg": person} if name in WITH_PERSON else {"primitive": name}


def plan(text):
    """'TAKEOFF NAVIGATETO TAKEPHOTO LAND'; 'NAVIGATETO@person_2' targets another person."""
    out = []
    for tok in text.split():
        name, _, who = tok.partition("@")
        out.append(T(name, who or P))
    return out


def norm(steps):
    return [(s["primitive"], s.get("arg")) for s in steps]


def G(shot, person=P, **view):
    return GoalFact.make(person, shot, view)


def fact_key(g):
    d = g if isinstance(g, dict) else g.to_dict()
    return (d["person"], d["shot"], tuple(sorted((d.get("view") or {}).items())))


def verify(steps, world=None, goals=()):
    return verifier.verify(steps, world if world is not None else OPEN, list(goals))


def assert_ok(steps, world=None, goals=()):
    r = verify(steps, world, goals)
    assert r.ok, f"expected success, got: {r.failure_text() if hasattr(r, 'failure_text') else r}"
    return r


def assert_violation(steps, index, world=None, goals=()):
    r = verify(steps, world, goals)
    assert not r.ok
    assert r.index == index, f"expected first violation at {index}, got {r.index}: {r.violation}"
    if isinstance(steps, list) and index < len(steps):
        assert r.step is not None and r.step["primitive"] == steps[index]["primitive"]
    assert r.violation is not None and str(r.violation.message).strip()
    return r


def end_text(r):
    return " ".join(str(e) for e in r.end_violations).lower()


def one_fix(steps, world=None, goals=()):
    world = world if world is not None else OPEN
    r = verifier.verify(steps, world, list(goals))
    assert not r.ok
    return verifier.apply_model_fix(steps, r, world, list(goals))


class FixedPlanner:
    """Returns a stored reply per call (the last one repeats); records the feedback it was given."""
    name = "fixed"

    def __init__(self, *replies, on_propose=None):
        self.replies = list(replies)
        self.feedback = []
        self.on_propose = on_propose

    def propose(self, instruction, goals, world, feedback):
        self.feedback.append(feedback)
        if self.on_propose:
            self.on_propose()
        reply = self.replies[min(len(self.feedback), len(self.replies)) - 1]
        return reply if isinstance(reply, str) else json.dumps(reply)


def run_loop(world, goals, *replies, **kw):
    pl = FixedPlanner(*replies)
    out = planner_mod.plan_task("test instruction", list(goals), world, pl, **kw)
    return out, pl


def is_infeasible(outcome):
    return str(outcome.status).lower() == "infeasible"


def assert_loop_success(outcome, world, goals):
    assert not is_infeasible(outcome), f"loop gave up: {outcome.failure}"
    assert outcome.plan_verified is not None
    assert verify(outcome.plan_verified, world, goals).ok
    return outcome.plan_verified


# ---------------------------------------------------------------------------------------------------------
# Reference model of the guide's primitive tables (independent oracle)
# ---------------------------------------------------------------------------------------------------------
def ref_step(spec, st, name):
    """(airborne, recording, view) after `name`, plus the captured fact it adds; None on a violation."""
    air, rec, view = st
    if name == "TAKEOFF":
        return None if air else ((True, rec, view), None)
    if name == "LAND":
        return None if not air else ((False, rec, None), None)
    if name == "NAVIGATETO":
        return None if (not air or spec.home is None) else ((air, rec, spec.home), None)
    if name == "STARTRECORDING":
        return None if rec else ((air, True, view), None)
    if name == "STOPRECORDING":
        return None if not rec else ((air, False, view), None)
    if not air or view is None:
        return None
    if name == "TAKEPHOTO":
        return None if rec else ((air, rec, view), ("photo", view))
    if name == "HOLD":
        return None if not rec else ((air, rec, view), ("hold", view))
    if name == "ORBIT":
        if not rec:
            return None
        if not all(spec.clear_ok(a, b) for a, b in quarter_arcs(view[0], view[2])):
            return None
        return (air, rec, view), ("orbit", view)
    if name == "DOLLYZOOM":
        if not rec:
            return None
        nv = step_cell(view, "dist", +1)
        if nv is None or not spec.clear_ok(view, nv):
            return None
        return (air, rec, nv), ("dollyzoom", nv)
    attr, delta = MOVE_DELTA[name]
    nv = step_cell(view, attr, delta)
    if nv is None or not spec.clear_ok(view, nv):
        return None
    return (air, rec, nv), ((name.lower(), nv) if rec else None)


def ref_goal_met(goal, captured):
    _, shot, pattern = goal
    return any(s == shot and all(v[ATTR_INDEX[a]] == val for a, val in pattern) for s, v in captured)


def ref_verify(spec, names, goals):
    st, captured = (False, False, None), set()
    for i, name in enumerate(names):
        nxt = ref_step(spec, st, name)
        if nxt is None:
            return ("violation", i)
        st, fact = nxt
        if fact:
            captured.add(fact)
    unmet = [g for g in goals if not ref_goal_met(g, captured)]
    ends = [x for x, bad in (("recording", st[1]), ("airborne", st[0])) if bad]
    if unmet or ends:
        return ("unmet", sorted(unmet), len(ends))
    return ("ok",)


def ref_shortest(spec, goals):
    """Breadth-first search over (airborne, recording, view, goals met); shortest plan length or None."""
    full = (1 << len(goals)) - 1
    start = ((False, False, None), 0)
    seen = {start}
    queue = deque([(start, 0)])
    while queue:
        (st, mask), n = queue.popleft()
        if mask == full and not st[0] and not st[1]:
            return n
        for name in ALL_PRIMITIVES:
            nxt = ref_step(spec, st, name)
            if nxt is None:
                continue
            nst, fact = nxt
            nmask = mask
            if fact:
                for j, g in enumerate(goals):
                    if ref_goal_met(g, [fact]):
                        nmask |= 1 << j
            node = (nst, nmask)
            if node not in seen:
                seen.add(node)
                queue.append((node, n + 1))
    return None


def ref_goals(goals):
    return [fact_key(g) for g in goals]


# =========================================================================================================
# World model: fixtures and lattice
# =========================================================================================================
class TestWorldAndLattice:
    def test_open_fixture_has_every_cell_free_and_every_one_step_pair_clear(self):
        for c in ALL_CELLS:
            assert OPEN.is_free(P, V(c))
        for a, b in (tuple(pr) for pr in one_step_pairs()):
            assert OPEN.is_clear(P, V(a), V(b)) and OPEN.is_clear(P, V(b), V(a))
        assert OPEN.home(P) == V(HOME)

    def test_left_wall_fixture_blocks_exactly_the_left_side(self):
        for c in ALL_CELLS:
            assert LEFT_WALL.is_free(P, V(c)) == (c[1] != "left")
        assert LEFT_WALL.home(P) == V(HOME)

    def test_built_world_round_trips_selective_blocking(self):
        cell = ("far", "back", "low")
        pair = (("medium", "front", "eye"), ("medium", "front", "high"))
        w = build(blocked_cells=[cell], blocked_pairs=[pair])
        assert not w.is_free(P, V(cell))
        assert w.is_free(P, V(pair[0])) and w.is_free(P, V(pair[1]))
        assert not w.is_clear(P, V(pair[0]), V(pair[1]))
        assert w.is_clear(P, V(HOME), V(("medium", "left", "eye")))

    def test_view_attribute_steps(self):
        v = View("medium", "front", "eye")
        assert v.side_step(+1) == View("medium", "left", "eye")  # ARCRIGHT: one step forward
        assert v.side_step(-1) == View("medium", "right", "eye")  # ARCLEFT from front gives right
        assert View("close", "front", "eye").dist_step(-1) is None
        assert View("far", "front", "eye").dist_step(+1) is None
        assert View("medium", "front", "high").level_step(+1) is None
        assert View("medium", "front", "low").level_step(-1) is None

    @pytest.mark.parametrize("free_dists,free_sides,free_levels,expected", [
        (DISTS, SIDES, LEVELS, ("medium", "front", "eye")),
        (DISTS, ("back",), LEVELS, ("medium", "back", "eye")),
        (("close", "far"), SIDES, LEVELS, ("far", "front", "eye")),
        (("close",), SIDES, LEVELS, ("close", "front", "eye")),
        (DISTS, ("left", "right", "back"), LEVELS, ("medium", "left", "eye")),
        (DISTS, ("right", "back"), LEVELS, ("medium", "right", "eye")),
        (DISTS, SIDES, ("low", "high"), ("medium", "front", "high")),
        (DISTS, SIDES, ("low",), ("medium", "front", "low")),
        (("close", "far"), ("left", "right", "back"), ("high", "low"), ("far", "left", "high")),
        (("far",), ("back",), ("low",), ("far", "back", "low")),
    ])
    def test_home_rule(self, free_dists, free_sides, free_levels, expected):
        from camdrone.world import pick_home
        free = {V(c): (c[0] in free_dists and c[1] in free_sides and c[2] in free_levels) for c in ALL_CELLS}
        assert pick_home(free) == V(expected)

    def test_home_rule_none_free(self):
        from camdrone.world import pick_home
        assert pick_home({V(c): False for c in ALL_CELLS}) is None


# =========================================================================================================
# World model: the 15 primitives (preconditions, effects, every violation case)
# =========================================================================================================
class TestFlightPrimitives:
    def test_example_plan_from_world_model_section_passes(self):  # unit test 1
        example = plan("TAKEOFF NAVIGATETO STARTRECORDING ORBIT STOPRECORDING PULLOUT TAKEPHOTO LAND")
        goals = [G("orbit"), G("photo", dist="far")]
        assert_ok(example, OPEN, goals)
        assert_ok(json.dumps(example), OPEN, goals)  # the plan format is JSON text

    def test_takeoff_effect_airborne(self):
        r = verify(plan("TAKEOFF"))
        assert not r.ok and r.violation is None
        assert "airborne" in end_text(r) and "recording" not in end_text(r)
        assert_ok(plan("TAKEOFF LAND"))

    def test_takeoff_while_airborne_is_a_violation(self):
        r = assert_violation(plan("TAKEOFF TAKEOFF LAND"), 1)
        assert r.state_before.airborne

    def test_land_while_landed_is_a_violation(self):
        r = assert_violation(plan("LAND"), 0)
        assert not r.state_before.airborne

    def test_land_removes_facing(self):
        r = assert_violation(plan("TAKEOFF NAVIGATETO LAND TAKEOFF TAKEPHOTO LAND"), 4)
        assert r.state_before.airborne and r.state_before.view() is None

    def test_land_does_not_stop_recording(self):
        # LAND's only effects are "not airborne; facing removed"
        r = verify(plan("TAKEOFF NAVIGATETO STARTRECORDING HOLD LAND"), OPEN, [G("hold")])
        assert not r.ok and r.violation is None
        assert "recording" in end_text(r) and "airborne" not in end_text(r)
        assert_ok(plan("TAKEOFF NAVIGATETO STARTRECORDING HOLD LAND STOPRECORDING"), OPEN, [G("hold")])

    def test_navigateto_needs_airborne(self):
        r = assert_violation(plan("NAVIGATETO TAKEPHOTO LAND"), 0)
        assert not r.state_before.airborne

    def test_navigateto_needs_home(self):
        w = build(blocked_cells=ALL_CELLS)
        assert w.home(P) is None
        assert_violation(plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND"), 1, w)

    def test_navigateto_faces_person_at_home_view(self):
        assert_ok(plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND"), OPEN, [G("photo", dist="medium", side="front", level="eye")])

    def test_navigateto_uses_home_from_world_json(self):
        # home(medium, front, eye) blocked -> by the rule the home is (medium, front, high)
        w = build(blocked_cells=[HOME])
        assert w.home(P) == View("medium", "front", "high")
        steps = plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND")
        assert_ok(steps, w, [G("photo", dist="medium", side="front", level="high")])
        assert not verify(steps, w, [G("photo", level="eye")]).ok

    def test_navigateto_resets_view_to_home(self):
        steps = plan("TAKEOFF NAVIGATETO PULLOUT ARCLEFT NAVIGATETO TAKEPHOTO LAND")
        assert_ok(steps, OPEN, [G("photo", dist="medium", side="front", level="eye")])

    def test_startrecording_while_recording_is_a_violation(self):
        r = assert_violation(plan("STARTRECORDING STARTRECORDING"), 1)
        assert r.state_before.recording

    def test_startrecording_needs_only_not_recording(self):
        # STARTRECORDING has the single precondition "not recording"
        assert_ok(plan("STARTRECORDING STOPRECORDING"))
        assert_ok(plan("STARTRECORDING TAKEOFF NAVIGATETO HOLD STOPRECORDING LAND"), OPEN, [G("hold")])

    def test_stoprecording_while_not_recording_is_a_violation(self):
        r = assert_violation(plan("STOPRECORDING"), 0)
        assert not r.state_before.recording

    def test_recording_effect(self):
        r = verify(plan("STARTRECORDING"))
        assert not r.ok and r.violation is None
        assert "recording" in end_text(r) and "airborne" not in end_text(r)


class TestCapturePrimitives:
    @pytest.mark.parametrize("name", CAPTURE)
    def test_needs_airborne(self, name):
        prefix = "STARTRECORDING " if name in RECORDED_ONLY else ""
        steps = plan(prefix + name)
        assert_violation(steps, len(steps) - 1)

    @pytest.mark.parametrize("name", CAPTURE)
    def test_needs_facing(self, name):
        prefix = "TAKEOFF STARTRECORDING " if name in RECORDED_ONLY else "TAKEOFF "
        steps = plan(prefix + name)
        r = assert_violation(steps, len(steps) - 1)
        assert r.state_before.airborne and r.state_before.view() is None

    @pytest.mark.parametrize("name", CAPTURE)
    def test_needs_facing_the_named_person(self, name):
        # facing(drone, person_2) does not satisfy facing(drone, person_1)
        w = build(persons=(P, "person_2"))
        prefix = "TAKEOFF NAVIGATETO@person_2 " + ("STARTRECORDING " if name in RECORDED_ONLY else "")
        steps = plan(prefix + name)
        assert_violation(steps, len(steps) - 1, w)

    def test_takephoto_while_recording_is_a_violation(self):
        assert_violation(plan("TAKEOFF NAVIGATETO STARTRECORDING TAKEPHOTO"), 3)

    @pytest.mark.parametrize("name", RECORDED_ONLY)
    def test_recorded_capture_while_not_recording_is_a_violation(self, name):
        assert_violation(plan(f"TAKEOFF NAVIGATETO {name} LAND"), 2)

    def test_takephoto_adds_photo_at_current_view(self):
        steps = plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND")
        assert_ok(steps, OPEN, [G("photo", dist="medium", side="front", level="eye")])
        assert not verify(steps, OPEN, [G("hold")]).ok

    def test_hold_adds_hold_at_current_view(self):
        steps = plan("TAKEOFF NAVIGATETO RISE STARTRECORDING HOLD STOPRECORDING LAND")
        assert_ok(steps, OPEN, [G("hold", dist="medium", side="front", level="high")])
        assert not verify(steps, OPEN, [G("hold", level="eye")]).ok
        assert not verify(steps, OPEN, [G("photo")]).ok

    def test_orbit_adds_orbit_and_keeps_view(self):
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING ORBIT STOPRECORDING TAKEPHOTO LAND")
        goals = [G("orbit", dist="medium", side="front", level="eye"),
                 G("photo", dist="medium", side="front", level="eye")]
        assert_ok(steps, OPEN, goals)

    @pytest.mark.parametrize("arc", range(4))
    def test_orbit_blocked_when_any_quarter_arc_is_not_clear(self, arc):
        a, b = quarter_arcs("medium", "eye")[arc]
        w = build(blocked_pairs=[(a, b)])
        assert w.is_free(P, V(a)) and w.is_free(P, V(b))
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING ORBIT STOPRECORDING LAND")
        assert_violation(steps, 3, w, [G("orbit")])

    @pytest.mark.parametrize("cell", [("medium", s, "eye") for s in ("left", "back", "right")])
    def test_orbit_blocked_when_a_cell_on_the_circle_is_not_free(self, cell):
        w = build(blocked_cells=[cell])
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING ORBIT STOPRECORDING LAND")
        assert_violation(steps, 3, w, [G("orbit")])

    def test_orbit_blocked_by_a_cell_that_is_not_free_even_if_its_arcs_are_listed(self):
        # clear(p, c, c2) requires both cells free
        w = build(blocked_cells=[("medium", "back", "eye")], stale_pairs=True)
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING ORBIT STOPRECORDING LAND")
        assert_violation(steps, 3, w, [G("orbit")])

    def test_orbit_in_left_wall_fixture_is_blocked(self):
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING ORBIT STOPRECORDING LAND")
        assert_violation(steps, 3, LEFT_WALL, [G("orbit")])

    def test_orbit_checks_arcs_only_at_current_dist_and_level(self):
        # every quarter arc is blocked at (medium, eye), none at (medium, high) or (far, eye)
        w = build(blocked_pairs=quarter_arcs("medium", "eye"))
        assert_ok(plan("TAKEOFF NAVIGATETO RISE STARTRECORDING ORBIT STOPRECORDING LAND"), w,
                  [G("orbit", dist="medium", level="high")])
        assert_ok(plan("TAKEOFF NAVIGATETO PULLOUT STARTRECORDING ORBIT STOPRECORDING LAND"), w,
                  [G("orbit", dist="far", level="eye")])
        # and arcs blocked at (far, eye) do not stop an orbit at (medium, eye)
        w2 = build(blocked_pairs=quarter_arcs("far", "eye"))
        assert_ok(plan("TAKEOFF NAVIGATETO STARTRECORDING ORBIT STOPRECORDING LAND"), w2, [G("orbit")])

    def test_dollyzoom_moves_out_one_step_and_captures_new_view(self):
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING DOLLYZOOM STOPRECORDING TAKEPHOTO LAND")
        assert_ok(steps, OPEN, [G("dollyzoom", dist="far", side="front", level="eye"), G("photo", dist="far")])
        assert not verify(steps, OPEN, [G("dollyzoom", dist="medium")]).ok

    def test_dollyzoom_from_close(self):
        steps = plan("TAKEOFF NAVIGATETO PUSHIN STARTRECORDING DOLLYZOOM STOPRECORDING LAND")
        assert_ok(steps, OPEN, [G("dollyzoom", dist="medium")])

    def test_dollyzoom_at_far_is_a_violation(self):
        assert_violation(plan("TAKEOFF NAVIGATETO PULLOUT STARTRECORDING DOLLYZOOM STOPRECORDING LAND"), 4)

    def test_dollyzoom_through_blocked_segment_is_a_violation(self):
        w = build(blocked_pairs=[(HOME, ("far", "front", "eye"))])
        assert_violation(plan("TAKEOFF NAVIGATETO STARTRECORDING DOLLYZOOM STOPRECORDING LAND"), 3, w)

    def test_dollyzoom_into_blocked_cell_is_a_violation(self):
        w = build(blocked_cells=[("far", "front", "eye")])
        assert_violation(plan("TAKEOFF NAVIGATETO STARTRECORDING DOLLYZOOM STOPRECORDING LAND"), 3, w)


def _move_target(name, cell=HOME):
    attr, delta = MOVE_DELTA[name]
    return step_cell(cell, attr, delta)


# a start cell from which each move runs past the end of the lattice, and the plan prefix that reaches it
PAST_END = {
    "PUSHIN": ("TAKEOFF NAVIGATETO PUSHIN", ("close", "front", "eye")),
    "PULLOUT": ("TAKEOFF NAVIGATETO PULLOUT", ("far", "front", "eye")),
    "RISE": ("TAKEOFF NAVIGATETO RISE", ("medium", "front", "high")),
    "LOWER": ("TAKEOFF NAVIGATETO LOWER", ("medium", "front", "low")),
}


class TestMovePrimitives:
    @pytest.mark.parametrize("name", MOVES)
    def test_needs_airborne(self, name):
        assert_violation(plan(name), 0)

    @pytest.mark.parametrize("name", MOVES)
    def test_needs_facing(self, name):
        assert_violation(plan(f"TAKEOFF {name} LAND"), 1)

    @pytest.mark.parametrize("name", MOVES)
    def test_needs_facing_the_named_person(self, name):
        w = build(persons=(P, "person_2"))
        assert_violation(plan(f"TAKEOFF NAVIGATETO@person_2 {name} LAND"), 2, w)

    @pytest.mark.parametrize("name", MOVES)
    @pytest.mark.parametrize("recording", [False, True])
    def test_moves_work_in_either_mode(self, name, recording):
        mid = f"STARTRECORDING {name} STOPRECORDING" if recording else name
        assert_ok(plan(f"TAKEOFF NAVIGATETO {mid} LAND"))

    @pytest.mark.parametrize("name", MOVES)
    def test_unrecorded_move_only_repositions(self, name):
        target = _move_target(name)
        steps = plan(f"TAKEOFF NAVIGATETO {name} TAKEPHOTO LAND")
        assert_ok(steps, OPEN, [G("photo", dist=target[0], side=target[1], level=target[2])])
        assert not verify(steps, OPEN, [G(name.lower())]).ok
        assert not verify(steps, OPEN, [G("photo", dist="medium", side="front", level="eye")]).ok

    @pytest.mark.parametrize("name", MOVES)
    def test_recorded_move_captures_new_view(self, name):
        target = _move_target(name)
        steps = plan(f"TAKEOFF NAVIGATETO STARTRECORDING {name} STOPRECORDING LAND")
        assert_ok(steps, OPEN, [G(name.lower(), dist=target[0], side=target[1], level=target[2])])
        start_only = [G(name.lower(), dist=HOME[0], side=HOME[1], level=HOME[2])]
        assert not verify(steps, OPEN, start_only).ok

    @pytest.mark.parametrize("name", list(PAST_END))
    def test_move_past_end_of_lattice_is_a_violation(self, name):
        prefix, cell = PAST_END[name]
        steps = plan(f"{prefix} {name} LAND")
        r = assert_violation(steps, 3)
        assert r.state_before.view() == V(cell)

    @pytest.mark.parametrize("name", MOVES)
    def test_move_into_blocked_cell_is_a_violation(self, name):
        w = build(blocked_cells=[_move_target(name)])
        assert_violation(plan(f"TAKEOFF NAVIGATETO {name} LAND"), 2, w)

    @pytest.mark.parametrize("name", MOVES)
    def test_move_through_blocked_segment_is_a_violation(self, name):
        target = _move_target(name)
        w = build(blocked_pairs=[(HOME, target)])
        assert w.is_free(P, V(target))
        assert_violation(plan(f"TAKEOFF NAVIGATETO {name} LAND"), 2, w)

    @pytest.mark.parametrize("name", MOVES)
    def test_move_into_cell_that_is_not_free_is_blocked_even_if_pair_listed(self, name):
        # clear(p, c, c2) requires both cells free
        w = build(blocked_cells=[_move_target(name)], stale_pairs=True)
        assert_violation(plan(f"TAKEOFF NAVIGATETO {name} LAND"), 2, w)

    def test_four_arcright_steps_return_to_start_side(self):  # unit test 11
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING ARCRIGHT ARCRIGHT ARCRIGHT ARCRIGHT STOPRECORDING "
                     "TAKEPHOTO LAND")
        goals = [G("arcright", side=s) for s in SIDES] + [G("photo", side="front")]
        assert_ok(steps, OPEN, goals)

    def test_arcright_order_front_left_back_right(self):
        steps = plan("TAKEOFF NAVIGATETO ARCRIGHT TAKEPHOTO ARCRIGHT ARCRIGHT STARTRECORDING ARCRIGHT "
                     "STOPRECORDING LAND")
        assert_ok(steps, OPEN, [G("photo", side="left"), G("arcright", side="front")])

    def test_arcleft_from_front_gives_right(self):  # unit test 11
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING ARCLEFT STOPRECORDING LAND")
        assert_ok(steps, OPEN, [G("arcleft", side="right")])
        assert not verify(steps, OPEN, [G("arcleft", side="left")]).ok

    def test_four_arcleft_steps_return_to_start_side(self):
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING ARCLEFT ARCLEFT ARCLEFT ARCLEFT STOPRECORDING LAND")
        assert_ok(steps, OPEN, [G("arcleft", side=s) for s in SIDES])

    def test_arcright_from_front_in_left_wall_names_blocked_cell(self):  # unit test 8
        r = assert_violation(plan("TAKEOFF NAVIGATETO ARCRIGHT TAKEPHOTO LAND"), 2, LEFT_WALL)
        assert re.search(r"medium\W+left\W+eye", r.violation.message), r.violation.message
        assert r.state_before.view() == V(HOME)

    def test_dist_and_level_moves_change_only_their_attribute(self):
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING PUSHIN LOWER PULLOUT PULLOUT RISE RISE STOPRECORDING LAND")
        goals = [G("pushin", dist="close", side="front", level="eye"),
                 G("lower", dist="close", side="front", level="low"),
                 G("pullout", dist="far", side="front", level="low"),
                 G("rise", dist="far", side="front", level="high")]
        assert_ok(steps, OPEN, goals)


# =========================================================================================================
# World model: goal and end constraints
# =========================================================================================================
PHOTO_FAR_BACK_HIGH = plan("TAKEOFF NAVIGATETO PULLOUT ARCRIGHT ARCRIGHT RISE TAKEPHOTO LAND")


class TestGoalsAndEndConstraints:
    @pytest.mark.parametrize("view", [
        {}, {"dist": "far"}, {"side": "back"}, {"level": "high"},
        {"dist": "far", "side": "back"}, {"dist": "far", "level": "high"}, {"side": "back", "level": "high"},
        {"dist": "far", "side": "back", "level": "high"},
    ])
    def test_partial_pattern_met_when_specified_attributes_agree(self, view):
        assert_ok(PHOTO_FAR_BACK_HIGH, OPEN, [G("photo", **view)])

    @pytest.mark.parametrize("view", [
        {"dist": "medium"}, {"side": "front"}, {"level": "eye"},
        {"dist": "far", "side": "left"}, {"side": "back", "level": "low"},
        {"dist": "close", "side": "back", "level": "high"},
    ])
    def test_partial_pattern_unmet_when_a_specified_attribute_differs(self, view):
        g = G("photo", **view)
        r = verify(PHOTO_FAR_BACK_HIGH, OPEN, [g])
        assert not r.ok and r.violation is None
        assert [fact_key(x) for x in r.unmet_goals] == [fact_key(g)]
        assert not r.end_violations

    def test_goal_needs_same_shot(self):
        r = verify(PHOTO_FAR_BACK_HIGH, OPEN, [G("hold")])
        assert not r.ok and [fact_key(x) for x in r.unmet_goals] == [fact_key(G("hold"))]

    def test_goal_needs_same_person(self):
        w = build(persons=(P, "person_2"))
        steps = plan("TAKEOFF NAVIGATETO@person_2 TAKEPHOTO@person_2 LAND")
        assert_ok(steps, w, [G("photo", person="person_2")])
        r = verify(steps, w, [G("photo")])
        assert not r.ok and [fact_key(x) for x in r.unmet_goals] == [fact_key(G("photo"))]

    def test_facing_switches_between_persons(self):
        w = build(persons=(P, "person_2"))
        steps = plan("TAKEOFF NAVIGATETO@person_2 TAKEPHOTO@person_2 NAVIGATETO TAKEPHOTO LAND")
        assert_ok(steps, w, [G("photo", person="person_2"), G("photo")])
        # at most one facing edge: after NAVIGATETO(person_1) the drone no longer faces person_2
        bad = plan("TAKEOFF NAVIGATETO@person_2 NAVIGATETO TAKEPHOTO@person_2 LAND")
        assert_violation(bad, 3, w)

    def test_photo_goal_far_met_only_by_photo_at_far(self):  # unit test 10
        g = [G("photo", dist="far")]
        assert not verify(plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND"), OPEN, g).ok
        assert not verify(plan("TAKEOFF NAVIGATETO PUSHIN TAKEPHOTO LAND"), OPEN, g).ok
        assert not verify(plan("TAKEOFF NAVIGATETO STARTRECORDING PULLOUT HOLD STOPRECORDING LAND"), OPEN, g).ok
        assert_ok(plan("TAKEOFF NAVIGATETO PULLOUT TAKEPHOTO LAND"), OPEN, g)
        assert_ok(plan("TAKEOFF NAVIGATETO TAKEPHOTO PULLOUT TAKEPHOTO LAND"), OPEN, g)

    def test_one_captured_fact_can_meet_several_goals(self):
        assert_ok(plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND"), OPEN,
                  [G("photo"), G("photo", dist="medium"), G("photo", side="front", level="eye")])

    def test_captured_facts_accumulate(self):
        steps = plan("TAKEOFF NAVIGATETO TAKEPHOTO ARCLEFT TAKEPHOTO ARCLEFT TAKEPHOTO LAND")
        assert_ok(steps, OPEN, [G("photo", side="front"), G("photo", side="right"), G("photo", side="back")])

    def test_only_unmet_goals_are_listed(self):
        goals = [G("photo"), G("hold"), G("orbit"), G("photo", dist="far")]
        r = verify(plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND"), OPEN, goals)
        assert not r.ok
        assert sorted(fact_key(x) for x in r.unmet_goals) == sorted(fact_key(g) for g in goals[1:])

    def test_empty_plan_with_a_goal_is_unmet(self):
        r = verify([], OPEN, [G("photo")])
        assert not r.ok

    def test_end_constraint_airborne(self):
        r = verify(plan("TAKEOFF NAVIGATETO TAKEPHOTO"), OPEN, [G("photo")])
        assert not r.ok and r.violation is None and not r.unmet_goals
        assert len(r.end_violations) == 1 and "airborne" in end_text(r)

    def test_end_constraint_recording(self):
        r = verify(plan("TAKEOFF NAVIGATETO STARTRECORDING HOLD LAND"), OPEN, [G("hold")])
        assert not r.ok and r.violation is None and not r.unmet_goals
        assert len(r.end_violations) == 1 and "recording" in end_text(r)

    def test_end_constraints_and_unmet_goals_reported_together(self):
        r = verify(plan("TAKEOFF NAVIGATETO STARTRECORDING HOLD"), OPEN, [G("hold"), G("photo")])
        assert not r.ok and r.violation is None
        assert [fact_key(x) for x in r.unmet_goals] == [fact_key(G("photo"))]
        assert len(r.end_violations) == 2
        assert "recording" in end_text(r) and "airborne" in end_text(r)


# =========================================================================================================
# Verifier: rollout, first violation, malformed plans
# =========================================================================================================
class TestVerification:
    def test_stops_at_first_violation_and_reports_state_before(self):
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING PUSHIN PUSHIN HOLD STOPRECORDING LAND")
        r = assert_violation(steps, 4, OPEN, [G("hold")])
        sb = r.state_before
        assert sb.airborne and sb.recording and sb.view() == View("close", "front", "eye")

    def test_later_violations_do_not_mask_the_first(self):
        steps = plan("TAKEOFF TAKEOFF LAND LAND")
        assert_violation(steps, 1)

    def test_verify_is_pure(self):
        steps = plan("TAKEOFF NAVIGATETO ARCRIGHT TAKEPHOTO LAND")
        before = json.dumps(steps)
        a = verify(steps, LEFT_WALL, [G("photo")])
        b = verify(steps, LEFT_WALL, [G("photo")])
        assert json.dumps(steps) == before
        assert (a.ok, a.index) == (b.ok, b.index) == (False, 2)
        assert verify(steps, OPEN, [G("photo")]).ok

    @pytest.mark.parametrize("raw", [
        "not json at all",
        '[{"primitive": "TAKEOFF"}, {"primitive": "NAVIGATETO", "arg": "person_1"',
        json.dumps([{"primitive": "TAKEOFF"}, {"primitive": "JUMP"}, {"primitive": "LAND"}]),
        json.dumps([{"primitive": "TAKEOFF"}, {"primitive": "NAVIGATETO", "arg": "person_9"},
                    {"primitive": "TAKEPHOTO", "arg": "person_9"}, {"primitive": "LAND"}]),
        json.dumps({"primitive": "TAKEOFF"}),
    ], ids=["not-json", "truncated-json", "unknown-primitive", "unknown-person", "not-a-list"])
    def test_malformed_plan_fails_at_index_0(self, raw):
        r = verify(raw, OPEN, [G("photo")])
        assert not r.ok and r.index == 0
        assert r.violation is not None and str(r.violation.message).strip()

    def test_unknown_primitive_as_list_fails_at_index_0(self):
        steps = plan("TAKEOFF NAVIGATETO") + [{"primitive": "FLIP", "arg": P}] + plan("LAND")
        r = verify(steps, OPEN, [])
        assert not r.ok and r.index == 0


# =========================================================================================================
# Model-derived repairs: every row of the table
# =========================================================================================================
class TestModelDerivedRepairs:
    # Row: a primitive needs airborne and the drone is not -> insert TAKEOFF before it
    def test_navigateto_without_takeoff_gets_takeoff(self):
        fixed = one_fix(plan("NAVIGATETO TAKEPHOTO LAND"), OPEN, [G("photo")])
        assert fixed is not None
        assert norm(fixed[0]) == norm(plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND"))

    def test_takeoff_inserted_mid_plan_before_the_failing_primitive(self):
        steps = plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND NAVIGATETO TAKEPHOTO LAND")
        fixed = one_fix(steps, OPEN, [G("photo")])
        assert fixed is not None
        assert norm(fixed[0]) == norm(plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND TAKEOFF NAVIGATETO TAKEPHOTO LAND"))

    @pytest.mark.parametrize("name", CAPTURE + MOVES)
    def test_plan_without_takeoff_is_repaired(self, name):  # unit test 2
        rec = name in RECORDED_ONLY
        body = f"NAVIGATETO {'STARTRECORDING ' if rec else ''}{name} {'STOPRECORDING ' if rec else ''}LAND"
        goals = [G(SHOT[name])] if name in CAPTURE else []
        out, pl = run_loop(OPEN, goals, plan(body))
        got = assert_loop_success(out, OPEN, goals)
        assert norm(got) == norm(plan("TAKEOFF " + body))
        assert out.llm_calls == 1 and len(pl.feedback) == 1

    # Row: a primitive needs facing(drone, p) and there is none -> insert NAVIGATETO(p) before it
    @pytest.mark.parametrize("name", CAPTURE + MOVES)
    def test_missing_navigateto_gets_navigateto_before_it(self, name):  # unit test 3
        rec = name in RECORDED_ONLY
        before = "TAKEOFF " + ("STARTRECORDING " if rec else "")
        after = (" STOPRECORDING" if rec else "") + " LAND"
        fixed = one_fix(plan(before + name + after), OPEN, [])
        assert fixed is not None
        assert norm(fixed[0]) == norm(plan(before + "NAVIGATETO " + name + after))

    def test_plan_without_takeoff_and_navigateto_is_repaired(self):
        out, _ = run_loop(OPEN, [G("photo")], plan("TAKEPHOTO LAND"))
        assert norm(assert_loop_success(out, OPEN, [G("photo")])) == norm(plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND"))
        assert out.llm_calls == 1

    def test_navigateto_inserted_after_land_and_takeoff(self):
        steps = plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND TAKEOFF PUSHIN TAKEPHOTO LAND")
        fixed = one_fix(steps, OPEN, [])
        assert fixed is not None
        assert norm(fixed[0]) == norm(plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND TAKEOFF NAVIGATETO PUSHIN "
                                           "TAKEPHOTO LAND"))

    # Row: HOLD, ORBIT or DOLLYZOOM while not recording -> insert STARTRECORDING before it
    @pytest.mark.parametrize("name", RECORDED_ONLY)
    def test_recorded_capture_without_startrecording_gets_it(self, name):  # unit test 4
        fixed = one_fix(plan(f"TAKEOFF NAVIGATETO {name} STOPRECORDING LAND"), OPEN, [G(SHOT[name])])
        assert fixed is not None
        assert norm(fixed[0]) == norm(plan(f"TAKEOFF NAVIGATETO STARTRECORDING {name} STOPRECORDING LAND"))

    def test_orbit_without_startrecording_is_repaired_by_the_loop(self):  # unit test 4
        goals = [G("orbit")]
        out, _ = run_loop(OPEN, goals, plan("TAKEOFF NAVIGATETO ORBIT LAND"))
        got = assert_loop_success(out, OPEN, goals)
        assert norm(got) == norm(plan("TAKEOFF NAVIGATETO STARTRECORDING ORBIT STOPRECORDING LAND"))
        assert out.llm_calls == 1

    # Row: TAKEPHOTO while recording -> insert STOPRECORDING before it
    def test_takephoto_while_recording_gets_stoprecording_before_it(self):  # unit test 5
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING HOLD TAKEPHOTO LAND")
        goals = [G("hold"), G("photo")]
        fixed = one_fix(steps, OPEN, goals)
        assert fixed is not None
        expected = plan("TAKEOFF NAVIGATETO STARTRECORDING HOLD STOPRECORDING TAKEPHOTO LAND")
        assert norm(fixed[0]) == norm(expected)
        out, _ = run_loop(OPEN, goals, steps)
        assert norm(assert_loop_success(out, OPEN, goals)) == norm(expected)

    # Row: redundant TAKEOFF / LAND / STARTRECORDING / STOPRECORDING -> delete it
    @pytest.mark.parametrize("before,after", [
        ("TAKEOFF TAKEOFF NAVIGATETO TAKEPHOTO LAND", "TAKEOFF NAVIGATETO TAKEPHOTO LAND"),
        ("TAKEOFF NAVIGATETO TAKEOFF TAKEPHOTO LAND", "TAKEOFF NAVIGATETO TAKEPHOTO LAND"),
        ("LAND TAKEOFF NAVIGATETO TAKEPHOTO LAND", "TAKEOFF NAVIGATETO TAKEPHOTO LAND"),
        ("TAKEOFF NAVIGATETO TAKEPHOTO LAND LAND", "TAKEOFF NAVIGATETO TAKEPHOTO LAND"),
        ("TAKEOFF NAVIGATETO STARTRECORDING STARTRECORDING HOLD STOPRECORDING LAND",
         "TAKEOFF NAVIGATETO STARTRECORDING HOLD STOPRECORDING LAND"),
        ("TAKEOFF NAVIGATETO STOPRECORDING TAKEPHOTO LAND", "TAKEOFF NAVIGATETO TAKEPHOTO LAND"),
        ("TAKEOFF NAVIGATETO STARTRECORDING HOLD STOPRECORDING STOPRECORDING LAND",
         "TAKEOFF NAVIGATETO STARTRECORDING HOLD STOPRECORDING LAND"),
    ], ids=["takeoff-airborne", "takeoff-airborne-mid", "land-landed", "land-landed-end", "start-recording",
            "stop-not-recording", "stop-not-recording-twice"])
    def test_redundant_primitive_is_deleted(self, before, after):
        fixed = one_fix(plan(before), OPEN, [])
        assert fixed is not None
        assert norm(fixed[0]) == norm(plan(after))

    # Row: a move goal is unmet and that move ran unrecorded -> insert STARTRECORDING before that move
    @pytest.mark.parametrize("name", MOVES)
    def test_unrecorded_move_goal_gets_startrecording(self, name):  # unit test 7
        goals = [G(name.lower())]
        steps = plan(f"TAKEOFF NAVIGATETO {name} LAND")
        fixed = one_fix(steps, OPEN, goals)
        assert fixed is not None
        assert norm(fixed[0]) == norm(plan(f"TAKEOFF NAVIGATETO STARTRECORDING {name} LAND"))
        out, _ = run_loop(OPEN, goals, steps)
        got = assert_loop_success(out, OPEN, goals)
        assert norm(got) == norm(plan(f"TAKEOFF NAVIGATETO STARTRECORDING {name} STOPRECORDING LAND"))
        assert out.llm_calls == 1

    def test_suite_pushin_close_unrecorded_is_repaired(self):
        goals = [G("pushin", dist="close")]
        out, _ = run_loop(OPEN, goals, plan("TAKEOFF NAVIGATETO PUSHIN LAND"))
        assert_loop_success(out, OPEN, goals)
        assert out.llm_calls == 1

    def test_unrecorded_move_then_photo_is_repaired(self):
        goals = [G("pushin"), G("photo", dist="close")]
        out, _ = run_loop(OPEN, goals, plan("TAKEOFF NAVIGATETO PUSHIN TAKEPHOTO LAND"))
        got = assert_loop_success(out, OPEN, goals)
        assert norm(got) == norm(plan("TAKEOFF NAVIGATETO STARTRECORDING PUSHIN STOPRECORDING TAKEPHOTO LAND"))

    # Row: end state still recording -> insert STOPRECORDING before the final LAND, or append it
    def test_still_recording_gets_stoprecording_before_final_land(self):
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING HOLD LAND")
        fixed = one_fix(steps, OPEN, [G("hold")])
        assert fixed is not None
        assert norm(fixed[0]) == norm(plan("TAKEOFF NAVIGATETO STARTRECORDING HOLD STOPRECORDING LAND"))

    def test_still_recording_with_earlier_lands_uses_the_final_land(self):
        steps = plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND TAKEOFF NAVIGATETO STARTRECORDING HOLD LAND")
        fixed = one_fix(steps, OPEN, [G("hold"), G("photo")])
        assert fixed is not None
        assert norm(fixed[0]) == norm(plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND TAKEOFF NAVIGATETO STARTRECORDING "
                                           "HOLD STOPRECORDING LAND"))

    def test_still_recording_without_land_gets_stoprecording_appended(self):
        steps = plan("STARTRECORDING")
        fixed = one_fix(steps, OPEN, [])
        assert fixed is not None
        assert norm(fixed[0]) == norm(plan("STARTRECORDING STOPRECORDING"))

    # Row: end state still airborne -> append LAND
    def test_still_airborne_gets_land_appended(self):
        steps = plan("TAKEOFF NAVIGATETO TAKEPHOTO")
        fixed = one_fix(steps, OPEN, [G("photo")])
        assert fixed is not None
        assert norm(fixed[0]) == norm(plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND"))

    def test_recording_and_airborne_gets_stoprecording_then_land(self):  # unit test 6
        goals = [G("hold")]
        out, _ = run_loop(OPEN, goals, plan("TAKEOFF NAVIGATETO STARTRECORDING HOLD"))
        got = assert_loop_success(out, OPEN, goals)
        assert norm(got) == norm(plan("TAKEOFF NAVIGATETO STARTRECORDING HOLD STOPRECORDING LAND"))
        assert out.llm_calls == 1

    def test_fix_records_index_and_reason(self):
        out, _ = run_loop(OPEN, [G("photo")], plan("NAVIGATETO TAKEPHOTO"))
        assert_loop_success(out, OPEN, [G("photo")])
        assert len(out.repairs) >= 2
        for rec in out.repairs:
            assert "index" in rec and "reason" in rec

    def test_first_plan_valid_counts_only_unrepaired_plans(self):
        out, _ = run_loop(OPEN, [G("photo")], plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND"))
        assert_loop_success(out, OPEN, [G("photo")])
        assert out.first_plan_valid and not out.repairs and out.llm_calls == 1
        out, _ = run_loop(OPEN, [G("photo")], plan("NAVIGATETO TAKEPHOTO LAND"))
        assert_loop_success(out, OPEN, [G("photo")])
        assert not out.first_plan_valid


# =========================================================================================================
# Failures that must NOT be repaired (they go back to the LLM)
# =========================================================================================================
UNREPAIRABLE = [
    # a blocked cell or segment
    ("blocked-cell-arcright", LEFT_WALL, "TAKEOFF NAVIGATETO ARCRIGHT TAKEPHOTO LAND", [G("photo", side="left")]),
    ("blocked-cell-orbit", LEFT_WALL, "TAKEOFF NAVIGATETO STARTRECORDING ORBIT STOPRECORDING LAND", [G("orbit")]),
    ("blocked-segment-arcleft", Spec(blocked_pairs=[(HOME, ("medium", "right", "eye"))]),
     "TAKEOFF NAVIGATETO ARCLEFT TAKEPHOTO LAND", [G("photo", side="right")]),
    ("blocked-segment-orbit", Spec(blocked_pairs=[(("medium", "back", "eye"), ("medium", "right", "eye"))]),
     "TAKEOFF NAVIGATETO STARTRECORDING ORBIT STOPRECORDING LAND", [G("orbit")]),
    ("blocked-segment-dollyzoom", Spec(blocked_pairs=[(HOME, ("far", "front", "eye"))]),
     "TAKEOFF NAVIGATETO STARTRECORDING DOLLYZOOM STOPRECORDING LAND", [G("dollyzoom")]),
    ("blocked-cell-rise", Spec(blocked_cells=[("medium", "front", "high")]),
     "TAKEOFF NAVIGATETO RISE TAKEPHOTO LAND", [G("photo", level="high")]),
    # a move past the end of the lattice
    ("pushin-at-close", OPEN, "TAKEOFF NAVIGATETO PUSHIN PUSHIN TAKEPHOTO LAND", [G("photo")]),
    ("pullout-at-far", OPEN, "TAKEOFF NAVIGATETO PULLOUT PULLOUT TAKEPHOTO LAND", [G("photo")]),
    ("rise-at-high", OPEN, "TAKEOFF NAVIGATETO RISE RISE TAKEPHOTO LAND", [G("photo")]),
    ("lower-at-low", OPEN, "TAKEOFF NAVIGATETO LOWER LOWER TAKEPHOTO LAND", [G("photo")]),
    ("dollyzoom-at-far", OPEN, "TAKEOFF NAVIGATETO PULLOUT STARTRECORDING DOLLYZOOM STOPRECORDING LAND",
     [G("dollyzoom")]),
    # an unmet goal whose shot is missing from the plan or was taken in the wrong medium
    ("goal-shot-missing", OPEN, "TAKEOFF NAVIGATETO TAKEPHOTO LAND", [G("photo"), G("orbit")]),
    ("goal-photo-taken-as-video", OPEN, "TAKEOFF NAVIGATETO STARTRECORDING HOLD STOPRECORDING LAND", [G("photo")]),
    ("goal-video-taken-as-photo", OPEN, "TAKEOFF NAVIGATETO TAKEPHOTO LAND", [G("hold")]),
    # an unmet goal with the right shot at the wrong view: no row of the table applies
    ("goal-wrong-view", OPEN, "TAKEOFF NAVIGATETO TAKEPHOTO LAND", [G("photo", dist="far")]),
    # NAVIGATETO with no home: no row of the table applies
    ("no-home", Spec(blocked_cells=ALL_CELLS), "TAKEOFF NAVIGATETO TAKEPHOTO LAND", [G("photo")]),
]


def _world_of(w):
    return w.world() if isinstance(w, Spec) else w


class TestNotRepaired:
    @pytest.mark.parametrize("case", UNREPAIRABLE, ids=[c[0] for c in UNREPAIRABLE])
    def test_apply_model_fix_returns_none(self, case):
        _, w, text, goals = case
        w = _world_of(w)
        assert one_fix(plan(text), w, goals) is None

    @pytest.mark.parametrize("case", UNREPAIRABLE, ids=[c[0] for c in UNREPAIRABLE])
    def test_loop_goes_back_to_the_llm_and_ends_infeasible(self, case):
        _, w, text, goals = case
        w = _world_of(w)
        out, pl = run_loop(w, goals, plan(text))
        assert is_infeasible(out)
        assert out.plan_verified is None
        assert out.failure
        assert out.llm_calls == 5 and len(pl.feedback) == 5
        assert not pl.feedback[0]
        assert all(isinstance(f, str) and f.strip() for f in pl.feedback[1:])

    def test_blocked_cell_failure_names_the_cell(self):  # unit test 8
        out, _ = run_loop(LEFT_WALL, [G("photo", side="left")], plan("TAKEOFF NAVIGATETO ARCRIGHT TAKEPHOTO LAND"))
        assert is_infeasible(out)
        assert re.search(r"medium\W+left\W+eye", json.dumps(out.failure, default=str)), out.failure

    def test_infeasible_result_states_the_blocking_primitive(self):
        steps = plan("TAKEOFF NAVIGATETO STARTRECORDING ORBIT STOPRECORDING LAND")
        out, _ = run_loop(LEFT_WALL, [G("orbit")], steps)
        assert is_infeasible(out)
        assert "ORBIT" in json.dumps(out.failure, default=str)

    def test_pushin_at_close_is_not_repaired(self):  # unit test 9
        steps = plan("TAKEOFF NAVIGATETO PUSHIN PUSHIN TAKEPHOTO LAND")
        assert_violation(steps, 3)
        assert one_fix(steps, OPEN, [G("photo")]) is None

    @pytest.mark.parametrize("raw", [
        "this is not a plan",
        json.dumps([{"primitive": "TAKEOFF"}, {"primitive": "TELEPORT"}, {"primitive": "LAND"}]),
        json.dumps([{"primitive": "TAKEOFF"}, {"primitive": "NAVIGATETO", "arg": "person_7"},
                    {"primitive": "LAND"}]),
    ], ids=["not-json", "unknown-primitive", "unknown-person"])
    def test_malformed_plan_is_not_repaired(self, raw):
        out, pl = run_loop(OPEN, [G("photo")], raw)
        assert is_infeasible(out) and out.llm_calls == 5 and len(pl.feedback) == 5

    def test_malformed_then_valid_plan_needs_two_calls(self):
        good = plan("TAKEOFF NAVIGATETO TAKEPHOTO LAND")
        out, pl = run_loop(OPEN, [G("photo")], "garbage", good)
        assert_loop_success(out, OPEN, [G("photo")])
        assert out.llm_calls == 2 and len(pl.feedback) == 2
        assert pl.feedback[1]

    def test_blocked_then_rerouted_plan_succeeds_on_second_call(self):
        goals = [G("photo", side="back")]
        out, pl = run_loop(LEFT_WALL, goals,
                           plan("TAKEOFF NAVIGATETO ARCRIGHT ARCRIGHT TAKEPHOTO LAND"),
                           plan("TAKEOFF NAVIGATETO ARCLEFT ARCLEFT TAKEPHOTO LAND"))
        assert_loop_success(out, LEFT_WALL, goals)
        assert out.llm_calls == 2


# =========================================================================================================
# Repair loop limits
# =========================================================================================================
class CountingFixer:
    def __init__(self, fn):
        self.fn = fn
        self.calls = 0

    def __call__(self, steps, result, *args, **kwargs):
        self.calls += 1
        return self.fn(list(steps), result)


def _always_new(steps, result):
    new = steps + [{"primitive": "LAND"}]
    return new, {"index": len(steps), "fix": "insert", "primitive": "LAND", "reason": "test: always new"}


class TestRepairLoop:
    def test_at_most_five_llm_calls_and_twenty_fixes_per_call(self):
        fixer = CountingFixer(_always_new)
        per_call = []
        pl = FixedPlanner(plan("LAND"), on_propose=lambda: per_call.append(fixer.calls))
        out = planner_mod.plan_task("x", [G("photo")], OPEN, pl, fixer=fixer)
        assert is_infeasible(out) and out.plan_verified is None
        assert len(pl.feedback) == 5 and out.llm_calls == 5
        per_call.append(fixer.calls)
        counts = [b - a for a, b in zip(per_call, per_call[1:])]
        assert len(counts) == 5
        assert all(1 <= c <= 20 for c in counts), counts

    def test_loop_terminates_on_a_plan_built_to_cycle(self):  # unit test 12
        a = plan("LAND")
        b = plan("LAND LAND")

        def flip(steps, result):
            nxt = b if norm(steps) == norm(a) else a
            return nxt, {"index": 0, "fix": "test", "reason": "test: cycle"}

        fixer = CountingFixer(flip)
        per_call = []
        pl = FixedPlanner(a, on_propose=lambda: per_call.append(fixer.calls))
        out = planner_mod.plan_task("x", [G("photo")], OPEN, pl, fixer=fixer)
        per_call.append(fixer.calls)
        assert is_infeasible(out)
        assert len(pl.feedback) == 5
        counts = [y - x for x, y in zip(per_call, per_call[1:])]
        assert counts == [2] * 5, counts  # A -> B (new), B -> A (visited): break

    def test_loop_terminates_with_real_fixer_on_a_plan_that_flips_redundant_steps(self):
        steps = plan("LAND STOPRECORDING LAND TAKEOFF TAKEOFF STARTRECORDING STARTRECORDING TAKEPHOTO")
        out, pl = run_loop(OPEN, [G("photo"), G("orbit")], steps)
        assert out.llm_calls <= 5 and len(pl.feedback) <= 5

    def test_custom_limits_are_respected(self):
        fixer = CountingFixer(_always_new)
        pl = FixedPlanner(plan("LAND"))
        out = planner_mod.plan_task("x", [G("photo")], OPEN, pl, max_calls=2, max_fixes=3, fixer=fixer)
        assert is_infeasible(out)
        assert len(pl.feedback) == 2 and fixer.calls <= 6

    BROKEN = [
        ("TAKEPHOTO", [G("photo")]),
        ("ORBIT", [G("orbit")]),
        ("HOLD TAKEPHOTO", [G("hold"), G("photo")]),
        ("TAKEOFF TAKEOFF NAVIGATETO STARTRECORDING ORBIT TAKEPHOTO", [G("orbit"), G("photo")]),
        ("STARTRECORDING ORBIT PULLOUT TAKEPHOTO", [G("orbit"), G("photo", dist="far")]),
        ("LAND LAND PUSHIN", [G("pushin", dist="close")]),
        ("NAVIGATETO RISE", [G("rise", level="high")]),
        ("DOLLYZOOM", [G("dollyzoom")]),
        ("TAKEPHOTO ARCRIGHT", [G("photo", side="front"), G("arcright")]),
        ("STOPRECORDING STOPRECORDING HOLD", [G("hold")]),
    ]

    @pytest.mark.parametrize("text,goals", BROKEN, ids=[b[0] for b in BROKEN])
    def test_every_plan_returned_by_the_loop_passes_verify(self, text, goals):  # unit test 13
        for w in (OPEN, LEFT_WALL):
            out, _ = run_loop(w, goals, plan(text))
            if not is_infeasible(out):
                assert out.plan_verified is not None
                assert verify(out.plan_verified, w, goals).ok
            else:
                assert out.plan_verified is None

    @pytest.mark.parametrize("text,goals", BROKEN, ids=[b[0] for b in BROKEN])
    def test_broken_plans_are_repaired_in_the_open_world_without_replanning(self, text, goals):
        out, _ = run_loop(OPEN, goals, plan(text))
        assert_loop_success(out, OPEN, goals)
        assert out.llm_calls == 1


# =========================================================================================================
# Instruction to goal: both cue tables, every row
# =========================================================================================================
MEDIUM_ROWS = [
    # "picture", "photo", "snapshot", "portrait" -> photo
    ("Take a picture of me.", "photo"),
    ("Take a photo of me.", "photo"),
    ("Take a snapshot of me.", "photo"),
    ("Get a portrait of me.", "photo"),
    # "video", "clip", "film", "record", with no motion named -> hold
    ("Make a video of me.", "hold"),
    ("Make a clip of me.", "hold"),
    ("Film me.", "hold"),
    ("Record me.", "hold"),
    # a named motion, without the word "video"
    ("Orbit me.", "orbit"),
    ("Circle around me.", "orbit"),
    ("Push in on me.", "pushin"),
    ("Move closer to me.", "pushin"),
    ("Pull back from me.", "pullout"),
    ("Move away from me.", "pullout"),
    ("Do a dolly zoom on me.", "dollyzoom"),
    ("Rise up beside me.", "rise"),
    ("Lower yourself beside me.", "lower"),
    ("Descend beside me.", "lower"),
    ("Arc left around me.", "arcleft"),
    ("Arc right around me.", "arcright"),
    # a named motion, with the word "video"
    ("Make a video that orbits me.", "orbit"),
    ("Make a video as you circle around me.", "orbit"),
    ("Make a video as you push in on me.", "pushin"),
    ("Make a video as you move closer to me.", "pushin"),
    ("Make a video as you pull back from me.", "pullout"),
    ("Make a video as you move away from me.", "pullout"),
    ("Make a dolly zoom video of me.", "dollyzoom"),
    ("Make a video as you rise beside me.", "rise"),
    ("Make a video as you lower beside me.", "lower"),
    ("Make a video as you descend beside me.", "lower"),
    ("Make a video as you arc left around me.", "arcleft"),
    ("Make a video as you arc right around me.", "arcright"),
    # motion with another video word
    ("Film me as you orbit.", "orbit"),
    ("Record a clip that pushes in on me.", "pushin"),
    # neither a medium nor a motion -> photo
    ("Capture me.", "photo"),
    ("Get a shot of me.", "photo"),
]

VIEW_ROWS = [
    ("Take a close-up photo of me.", "photo", {"dist": "close"}),
    ("Take a waist-up photo of me.", "photo", {"dist": "medium"}),
    ("Take a medium shot of me.", "photo", {"dist": "medium"}),
    ("Take a full-body photo of me.", "photo", {"dist": "far"}),
    ("Take a photo of me from the front.", "photo", {"side": "front"}),
    ("Take a photo of me from my left.", "photo", {"side": "left"}),
    ("Take a photo of me from my right.", "photo", {"side": "right"}),
    ("Take a photo of me from behind.", "photo", {"side": "back"}),
    ("Take a low angle photo of me.", "photo", {"level": "low"}),
    ("Take an eye level photo of me.", "photo", {"level": "eye"}),
    ("Take a photo of me from above.", "photo", {"level": "high"}),
    ("Take a high angle photo of me.", "photo", {"level": "high"}),
    ("Take a full-body photo of me from my right at eye level.", "photo",
     {"dist": "far", "side": "right", "level": "eye"}),
    ("Take a close-up low angle picture of me from behind.", "photo",
     {"dist": "close", "side": "back", "level": "low"}),
    ("Record a waist-up video of me from my left.", "hold", {"dist": "medium", "side": "left"}),
    ("Make a high angle video that orbits me.", "orbit", {"level": "high"}),
]

SUITE = [
    ("Take a picture of me.", [("photo", {})]),
    ("Take a close-up photo of me from my left.", [("photo", {"dist": "close", "side": "left"})]),
    ("Take a full-body picture of me from behind.", [("photo", {"dist": "far", "side": "back"})]),
    ("Get a portrait of me from above.", [("photo", {"level": "high"})]),
    ("Record a short video of me.", [("hold", {})]),
    ("Record a video orbiting me.", [("orbit", {})]),
    ("Film a dolly zoom on me.", [("dollyzoom", {})]),
    ("Record a video that pushes in to a close-up.", [("pushin", {"dist": "close"})]),
    ("Record a video that rises above me.", [("rise", {"level": "high"})]),
    ("Record a video orbiting me, then take a full-body photo.", [("orbit", {}), ("photo", {"dist": "far"})]),
    ("Take a photo of me from the front, then record a video arcing right.",
     [("photo", {"side": "front"}), ("arcright", {})]),
    ("Capture me from behind.", [("photo", {"side": "back"})]),
]


def suite_goals(i):
    return [G(shot, **view) for shot, view in SUITE[i][1]]


def extracted(instruction):
    return sorted(fact_key(g) for g in goal_mod.rule_based(instruction, [P]))


class TestGoalExtraction:
    @pytest.mark.parametrize("instruction,shot", MEDIUM_ROWS, ids=[r[0] for r in MEDIUM_ROWS])
    def test_medium_and_shot_table(self, instruction, shot):
        assert extracted(instruction) == [(P, shot, ())]

    @pytest.mark.parametrize("instruction,shot,view", VIEW_ROWS, ids=[r[0] for r in VIEW_ROWS])
    def test_view_words_table(self, instruction, shot, view):
        assert extracted(instruction) == [(P, shot, tuple(sorted(view.items())))]

    @pytest.mark.parametrize("i", range(12), ids=[f"suite-{i + 1}" for i in range(12)])
    def test_suite_instruction_goal(self, i):
        instruction = SUITE[i][0]
        assert extracted(instruction) == sorted(fact_key(g) for g in suite_goals(i))

    def test_the_person_resolves_to_person_1(self):
        assert extracted("Take a picture of the person.") == [(P, "photo", ())]

    def test_left_and_right_are_not_swapped(self):
        assert extracted("Take a photo of me from my left.")[0][2] == (("side", "left"),)
        assert extracted("Take a photo of me from my right.")[0][2] == (("side", "right"),)


# =========================================================================================================
# Suite instructions through the mock planner and the loop
# =========================================================================================================
class TestSuiteWithMockPlanner:
    @pytest.mark.parametrize("i", range(12), ids=[f"suite-{i + 1}" for i in range(12)])
    def test_open_world_every_suite_instruction_verifies(self, i):
        instruction = SUITE[i][0]
        goals = suite_goals(i)
        out = planner_mod.plan_task(instruction, goals, OPEN, planner_mod.MockPlanner())
        assert_loop_success(out, OPEN, goals)

    @pytest.mark.parametrize("i", [5, 9], ids=["suite-6", "suite-10"])
    def test_orbit_instructions_are_infeasible_near_a_wall(self, i):
        instruction = SUITE[i][0]
        goals = suite_goals(i)
        out = planner_mod.plan_task(instruction, goals, LEFT_WALL, planner_mod.MockPlanner())
        assert is_infeasible(out) and out.plan_verified is None
        reachable, _ = feasibility.search(LEFT_WALL, goals)
        assert not reachable


# =========================================================================================================
# Ground truth for feasibility: breadth-first search
# =========================================================================================================
def _search_ok(world, goals):
    reachable, found = feasibility.search(world, goals)
    assert reachable
    assert found is not None
    assert verify(found, world, goals).ok
    return found


class TestFeasibility:
    @pytest.mark.parametrize("i", range(12), ids=[f"suite-{i + 1}" for i in range(12)])
    def test_open_world_every_suite_goal_is_reachable(self, i):
        _search_ok(OPEN, suite_goals(i))

    @pytest.mark.parametrize("arc", range(4))
    def test_orbit_infeasible_when_any_quarter_arc_is_blocked(self, arc):
        pairs = [quarter_arcs(d, l)[arc] for d in DISTS for l in LEVELS]
        w = build(blocked_pairs=pairs)
        reachable, found = feasibility.search(w, [G("orbit")])
        assert not reachable and found is None
        # everything else stays reachable
        _search_ok(w, [G("photo", side="back")])
        _search_ok(w, [G("hold")])

    @pytest.mark.parametrize("arc", range(4))
    def test_orbit_at_a_given_dist_and_level_infeasible_when_its_arc_is_blocked(self, arc):
        w = build(blocked_pairs=[quarter_arcs("medium", "eye")[arc]])
        assert not feasibility.search(w, [G("orbit", dist="medium", level="eye")])[0]
        found = _search_ok(w, [G("orbit")])  # another (dist, level) still fits a full orbit
        assert any(s["primitive"] == "ORBIT" for s in found)

    def test_orbit_infeasible_in_left_wall_fixture(self):
        assert not feasibility.search(LEFT_WALL, [G("orbit")])[0]
        assert not feasibility.search(LEFT_WALL, suite_goals(9))[0]

    def test_photo_from_behind_feasible_going_around_the_other_way(self):
        found = _search_ok(LEFT_WALL, [G("photo", side="back")])
        assert "ARCLEFT" in [s["primitive"] for s in found]  # the way round through the right side
        _search_ok(LEFT_WALL, suite_goals(2))  # full-body from behind
        _search_ok(LEFT_WALL, suite_goals(11))  # capture me from behind

    def test_photo_from_behind_feasible_when_only_the_left_arc_segments_are_blocked(self):
        pairs = [((d, "front", l), (d, "left", l)) for d in DISTS for l in LEVELS]
        w = build(blocked_pairs=pairs)
        _search_ok(w, [G("photo", side="back")])
        _search_ok(w, [G("photo", side="left")])  # front -> right -> back -> left

    def test_photo_from_behind_infeasible_when_both_ways_are_blocked(self):
        w = build(blocked_cells=[c for c in ALL_CELLS if c[1] in ("left", "right")])
        assert not feasibility.search(w, [G("photo", side="back")])[0]
        _search_ok(w, [G("photo")])
        pairs = [((d, "front", l), (d, s, l)) for d in DISTS for l in LEVELS for s in ("left", "right")]
        w2 = build(blocked_pairs=pairs)
        assert not feasibility.search(w2, [G("photo", side="back")])[0]
        assert not feasibility.search(w2, [G("photo", side="right")])[0]

    def test_photo_from_behind_reachable_via_a_level_detour(self):
        # every arc at eye level is blocked; going up first opens the way round
        pairs = [pr for s in SIDES for pr in [((d, s, "eye"), (d, SIDES[(SIDES.index(s) + 1) % 4], "eye"))
                                              for d in DISTS]]
        w = build(blocked_pairs=pairs)
        found = _search_ok(w, [G("photo", side="back", level="eye")])
        names = [s["primitive"] for s in found]
        assert ("RISE" in names or "LOWER" in names)

    def test_pushin_close_infeasible_when_every_medium_close_segment_is_blocked(self):
        pairs = [(("medium", s, l), ("close", s, l)) for s in SIDES for l in LEVELS]
        w = build(blocked_pairs=pairs)
        assert not feasibility.search(w, [G("pushin", dist="close")])[0]
        _search_ok(w, [G("pushin")])  # far -> medium still works
        assert not feasibility.search(w, [G("photo", dist="close")])[0]

    def test_rise_high_infeasible_when_every_eye_high_segment_is_blocked(self):
        pairs = [((d, s, "eye"), (d, s, "high")) for d in DISTS for s in SIDES]
        w = build(blocked_pairs=pairs)
        assert not feasibility.search(w, suite_goals(8))[0]
        _search_ok(w, [G("rise")])  # low -> eye still works

    def test_dollyzoom_infeasible_when_every_outward_segment_is_blocked(self):
        pairs = [((DISTS[i], s, l), (DISTS[i + 1], s, l)) for i in range(2) for s in SIDES for l in LEVELS]
        w = build(blocked_pairs=pairs)
        assert not feasibility.search(w, [G("dollyzoom")])[0]
        assert not feasibility.search(w, [G("pullout")])[0]
        _search_ok(w, [G("hold")])

    @pytest.mark.parametrize("cell", [("medium", "left", "eye"), ("far", "front", "eye"), ("medium", "front", "high"),
                                      ("close", "front", "eye"), ("medium", "front", "low")])
    def test_search_treats_a_cell_that_is_not_free_as_blocked_even_if_pairs_list_it(self, cell):
        # clear(p, c, c2) requires both cells free
        w = build(blocked_cells=[cell], stale_pairs=True)
        assert not feasibility.search(w, [G("photo", dist=cell[0], side=cell[1], level=cell[2])])[0]

    def test_search_orbit_blocked_by_a_cell_that_is_not_free_even_if_its_arcs_are_listed(self):
        w = build(blocked_cells=[("medium", "back", "eye")], stale_pairs=True)
        assert not feasibility.search(w, [G("orbit", dist="medium", level="eye")])[0]
        _search_ok(w, [G("orbit")])

    def test_nothing_is_reachable_without_home(self):
        w = build(blocked_cells=ALL_CELLS)
        assert not feasibility.search(w, [G("photo")])[0]

    def test_goal_for_two_shots_needs_both(self):
        w = build(blocked_cells=[c for c in ALL_CELLS if c[0] == "far"])
        assert not feasibility.search(w, suite_goals(9))[0]  # orbit fits, full-body photo does not
        _search_ok(w, [G("orbit")])

    @pytest.mark.parametrize("goals,length", [
        ([G("photo")], 4),
        ([G("hold")], 6),
        ([G("photo", side="back")], 6),
        ([G("orbit"), G("photo", dist="far")], 8),
    ], ids=["photo", "hold", "photo-back", "orbit-then-full-body"])
    def test_bfs_returns_a_shortest_plan(self, goals, length):
        found = _search_ok(OPEN, goals)
        assert len(found) == length



# =========================================================================================================
# Randomised cross-checks against the reference model of the guide
# =========================================================================================================
GOAL_POOL_SHOTS = ALL_SHOTS


def _random_spec(rng, p_cell=0.12, p_pair=0.15):
    cells = [c for c in ALL_CELLS if rng.random() < p_cell]
    pairs = [tuple(pr) for pr in sorted(one_step_pairs(), key=lambda x: sorted(x)) if rng.random() < p_pair]
    return Spec(blocked_cells=cells, blocked_pairs=pairs)


def _random_pattern(rng, base=None, p=0.35):
    view = {}
    for attr, values in ORDER.items():
        if rng.random() < p:
            view[attr] = base[ATTR_INDEX[attr]] if base is not None and rng.random() < 0.8 else rng.choice(values)
    return view


def _random_plan(rng, spec):
    st = (False, False, None)
    names, captured = [], []
    for _ in range(rng.randint(1, 12)):
        valid = [n for n in ALL_PRIMITIVES if ref_step(spec, st, n) is not None]
        name = rng.choice(valid) if valid and rng.random() < 0.85 else rng.choice(ALL_PRIMITIVES)
        names.append(name)
        nxt = ref_step(spec, st, name)
        if nxt is not None:
            st, fact = nxt
            if fact:
                captured.append(fact)
    if rng.random() < 0.6:
        if st[1]:
            names.append("STOPRECORDING")
        if st[0]:
            names.append("LAND")
    goals = []
    for _ in range(rng.randint(0, 2)):
        if captured and rng.random() < 0.6:
            shot, view = rng.choice(captured)
            goals.append(G(shot, **_random_pattern(rng, view)))
        else:
            goals.append(G(rng.choice(GOAL_POOL_SHOTS), **_random_pattern(rng)))
    return names, goals


@pytest.mark.parametrize("seed", range(40))
def test_verify_agrees_with_reference_model(seed):
    rng = random.Random(1000 + seed)
    spec = _random_spec(rng)
    w = spec.world()
    for _ in range(60):
        names, goals = _random_plan(rng, spec)
        steps = [T(n) for n in names]
        expected = ref_verify(spec, names, ref_goals(goals))
        r = verify(steps, w, goals)
        ctx = f"plan={names} goals={[str(g) for g in goals]} home={spec.home}"
        if expected[0] == "ok":
            assert r.ok, ctx + f" -> {r.violation or (r.unmet_goals, r.end_violations)}"
        elif expected[0] == "violation":
            assert not r.ok and r.index == expected[1] and r.violation is not None, \
                ctx + f" expected violation at {expected[1]}, got index={r.index} {r.violation}"
        else:
            _, unmet, n_end = expected
            assert not r.ok and r.violation is None, ctx + f" unexpected violation {r.violation}"
            assert sorted(fact_key(x) for x in r.unmet_goals) == sorted(unmet), ctx
            assert len(r.end_violations) == n_end, ctx


SEARCH_GOALS = [suite_goals(i) for i in range(12)] + [
    [G("photo", dist="close", side="back", level="high")],
    [G("lower", side="right")],
    [G("arcleft", side="back"), G("photo", side="left")],
    [G("dollyzoom", dist="medium")],
    [G("pullout", level="low"), G("hold", dist="close")],
]


@pytest.mark.parametrize("seed", range(40))
def test_search_agrees_with_reference_bfs(seed):
    rng = random.Random(5000 + seed)
    spec = _random_spec(rng, p_cell=rng.choice([0.05, 0.15, 0.3]), p_pair=rng.choice([0.05, 0.2, 0.35]))
    w = spec.world()
    goal_sets = rng.sample(SEARCH_GOALS, 6)
    for _ in range(3):
        goal_sets.append([G(rng.choice(ALL_SHOTS), **_random_pattern(rng)) for _ in range(rng.randint(1, 2))])
    for goals in goal_sets:
        shortest = ref_shortest(spec, ref_goals(goals))
        reachable, found = feasibility.search(w, goals)
        ctx = f"goals={[str(g) for g in goals]} home={spec.home}"
        assert reachable == (shortest is not None), ctx
        if reachable:
            assert found is not None and verify(found, w, goals).ok, ctx
            assert ref_verify(spec, [s["primitive"] for s in found], ref_goals(goals)) == ("ok",), ctx
            assert len(found) == shortest, ctx


@pytest.mark.parametrize("seed", range(12))
def test_unreachable_never_succeeds_in_the_pipeline(seed):
    """Search says unreachable, pipeline says success: a verifier bug. This count must be zero."""
    rng = random.Random(9000 + seed)
    worlds = [OPEN, LEFT_WALL] if seed == 0 else [_random_spec(rng, p_cell=0.2, p_pair=0.25).world()]
    mock = planner_mod.MockPlanner()
    for w in worlds:
        for i in range(12):
            goals = suite_goals(i)
            reachable, _ = feasibility.search(w, goals)
            out = planner_mod.plan_task(SUITE[i][0], goals, w, mock)
            if not is_infeasible(out):
                assert reachable, f"suite {i + 1}: pipeline succeeded but search says unreachable"
                assert verify(out.plan_verified, w, goals).ok
