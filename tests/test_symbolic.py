"""Unit tests for the symbolic half, against hand-made world.json files and the mock planner."""
import ast
import random
from pathlib import Path

import pytest
import yaml

from camdrone import feasibility, goal, primitives as P
from camdrone.planner import MockPlanner, plan_task
from camdrone.verifier import apply_model_fix, format_plan, parse_plan, verify
from camdrone.world import GoalFact, View, World

FIX = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def open_world():
    return World.load(FIX / "world_open.json")


@pytest.fixture(scope="module")
def wall_world():
    return World.load(FIX / "world_left_wall.json")


def S(*names):
    """Plan from names; person primitives get person_1."""
    return [{"primitive": n, "arg": "person_1"} if n in P.WITH_PERSON else {"primitive": n} for n in names]


def repair(plan, world, goals):
    """Model-derived repairs only (no LLM): the inner loop of plan_task with a planner that returns `plan`."""
    class Fixed:
        name = "fixed"
        def propose(self, *a):
            import json
            return json.dumps(plan)
    return plan_task("test", goals, world, Fixed(), max_calls=1)


EXAMPLE = S("TAKEOFF", "NAVIGATETO", "STARTRECORDING", "ORBIT", "STOPRECORDING", "PULLOUT", "TAKEPHOTO", "LAND")
EXAMPLE_GOALS = [GoalFact.make("person_1", "orbit"), GoalFact.make("person_1", "photo", {"dist": "far"})]


# 1
def test_example_plan_passes(open_world):
    assert verify(EXAMPLE, open_world, EXAMPLE_GOALS).ok


# 2
def test_missing_takeoff_is_repaired(open_world):
    out = repair(EXAMPLE[1:], open_world, EXAMPLE_GOALS)
    assert out.status == "verified" and out.llm_calls == 1
    assert out.plan_verified[0] == {"primitive": "TAKEOFF"}


# 3
def test_missing_navigateto_is_repaired(open_world):
    plan = [s for s in EXAMPLE if s["primitive"] != "NAVIGATETO"]
    out = repair(plan, open_world, EXAMPLE_GOALS)
    assert out.status == "verified"
    assert {"primitive": "NAVIGATETO", "arg": "person_1"} in out.plan_verified


# 4
def test_orbit_without_startrecording_is_repaired(open_world):
    plan = S("TAKEOFF", "NAVIGATETO", "ORBIT", "STOPRECORDING", "LAND")
    out = repair(plan, open_world, [GoalFact.make("person_1", "orbit")])
    assert out.status == "verified"
    names = [s["primitive"] for s in out.plan_verified]
    assert names.index("STARTRECORDING") == names.index("ORBIT") - 1


# 5
def test_takephoto_while_recording_gets_stoprecording(open_world):
    plan = S("TAKEOFF", "NAVIGATETO", "STARTRECORDING", "HOLD", "TAKEPHOTO", "LAND")
    goals = [GoalFact.make("person_1", "hold"), GoalFact.make("person_1", "photo")]
    result = verify(plan, open_world, goals)
    fixed, record = apply_model_fix(plan, result, open_world, goals)
    assert [s["primitive"] for s in fixed][4:6] == ["STOPRECORDING", "TAKEPHOTO"]
    assert repair(plan, open_world, goals).status == "verified"


# 6
def test_end_recording_and_airborne(open_world):
    plan = S("TAKEOFF", "NAVIGATETO", "STARTRECORDING", "HOLD")
    out = repair(plan, open_world, [GoalFact.make("person_1", "hold")])
    assert out.status == "verified"
    assert [s["primitive"] for s in out.plan_verified][-2:] == ["STOPRECORDING", "LAND"]


# 7
def test_unrecorded_move_gets_startrecording(open_world):
    plan = S("TAKEOFF", "NAVIGATETO", "PUSHIN", "LAND")
    goals = [GoalFact.make("person_1", "pushin", {"dist": "close"})]
    result = verify(plan, open_world, goals)
    assert not result.ok and result.unmet_goals
    fixed, record = apply_model_fix(plan, result, open_world, goals)
    assert [s["primitive"] for s in fixed] == ["TAKEOFF", "NAVIGATETO", "STARTRECORDING", "PUSHIN", "LAND"]
    out = repair(plan, open_world, goals)
    assert out.status == "verified"
    assert format_plan(out.plan_verified) == \
        "TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, PUSHIN(person_1), STOPRECORDING, LAND"


# 8
def test_blocked_cell_is_not_repaired_and_named(wall_world):
    plan = S("TAKEOFF", "NAVIGATETO", "ARCRIGHT", "TAKEPHOTO", "LAND")
    goals = [GoalFact.make("person_1", "photo", {"side": "left"})]
    result = verify(plan, wall_world, goals)
    assert not result.ok and result.index == 2 and result.violation.kind == "blocked_cell"
    assert "(medium, left, eye)" in result.violation.message
    assert result.violation.message == \
        "ARCRIGHT from (medium, front, eye) is blocked: the cell (medium, left, eye) is not free"
    assert apply_model_fix(plan, result, wall_world, goals) is None
    out = repair(plan, wall_world, goals)
    assert out.status == "infeasible" and "(medium, left, eye)" in out.failure["message"]


# 9
def test_pushin_at_close_is_not_repaired(open_world):
    plan = S("TAKEOFF", "NAVIGATETO", "PUSHIN", "PUSHIN", "TAKEPHOTO", "LAND")
    goals = [GoalFact.make("person_1", "photo")]
    result = verify(plan, open_world, goals)
    assert not result.ok and result.index == 3 and result.violation.kind == "lattice_end"
    assert apply_model_fix(plan, result, open_world, goals) is None


# 10
def test_photo_far_met_only_at_far(open_world):
    goals = [GoalFact.make("person_1", "photo", {"dist": "far"})]
    at_medium = S("TAKEOFF", "NAVIGATETO", "TAKEPHOTO", "LAND")
    at_far = S("TAKEOFF", "NAVIGATETO", "PULLOUT", "TAKEPHOTO", "LAND")
    close_then_far_hold = S("TAKEOFF", "NAVIGATETO", "PUSHIN", "TAKEPHOTO", "STARTRECORDING", "PULLOUT",
                            "PULLOUT", "HOLD", "STOPRECORDING", "LAND")
    assert not verify(at_medium, open_world, goals).ok
    assert verify(at_far, open_world, goals).ok
    assert not verify(close_then_far_hold, open_world, goals).ok


# 11
def test_side_cycle(open_world):
    v = View("medium", "front", "eye")
    assert v.side_step(+1).side == "left"            # ARCRIGHT from front
    assert v.side_step(-1).side == "right"           # ARCLEFT from front gives right
    plan = S("TAKEOFF", "NAVIGATETO", *["ARCRIGHT"] * 4, "TAKEPHOTO", "LAND")
    result = verify(plan, open_world, [GoalFact.make("person_1", "photo", {"side": "front"})])
    assert result.ok
    plan = S("TAKEOFF", "NAVIGATETO", "ARCLEFT", "TAKEPHOTO", "LAND")
    assert verify(plan, open_world, [GoalFact.make("person_1", "photo", {"side": "right"})]).ok


# 12
def test_repair_loop_terminates_on_cycle(open_world):
    goals = [GoalFact.make("person_1", "photo", {"dist": "far"})]
    a = S("TAKEOFF", "NAVIGATETO", "TAKEPHOTO", "LAND")
    b = S("TAKEOFF", "NAVIGATETO", "TAKEPHOTO", "TAKEPHOTO", "LAND")
    calls = {"n": 0}

    def cycling_fixer(steps, result, world, goals):    # a <-> b forever
        calls["n"] += 1
        return (b if steps == a else a), {"index": 0, "fix": "cycle", "reason": "test"}

    out = plan_task("test", goals, open_world, _Const(a), max_calls=5, fixer=cycling_fixer)
    assert out.status == "infeasible" and out.llm_calls == 5
    assert calls["n"] == 5 * 2           # per call: a -> b, then b -> a (visited) stops

    def growing_fixer(steps, result, world, goals):    # never repeats: capped at 20 fixes per call
        return steps + [{"primitive": "LAND"}], {"index": len(steps), "fix": "grow", "reason": "test"}

    out = plan_task("test", goals, open_world, _Const(a), max_calls=2, fixer=growing_fixer)
    assert out.status == "infeasible" and len(out.repairs) == 2 * 20


class _Const:
    name = "const"

    def __init__(self, plan):
        self.plan = plan

    def propose(self, *a):
        import json
        return json.dumps(self.plan)


# 13
def test_every_returned_plan_verifies(open_world, wall_world):
    rng = random.Random(0)
    goal_pool = [GoalFact.make("person_1", "photo", {"dist": "far"}), GoalFact.make("person_1", "orbit"),
                 GoalFact.make("person_1", "pushin"), GoalFact.make("person_1", "hold", {"side": "back"}),
                 GoalFact.make("person_1", "rise", {"level": "high"})]
    verified = 0
    for trial in range(600):
        world = open_world if trial % 2 else wall_world
        goals = rng.sample(goal_pool, rng.randint(1, 2))
        plan = S(*[rng.choice(P.PRIMITIVES) for _ in range(rng.randint(0, 12))])
        out = plan_task("random", goals, world, _Const(plan), max_calls=1)
        if out.status == "verified":
            verified += 1
            assert verify(out.plan_verified, world, goals).ok
    assert verified > 0


# 14
CUE_ROWS = [
    ("Take a picture of me.", "photo", {}), ("Take a photo of me.", "photo", {}),
    ("Take a snapshot of me.", "photo", {}), ("Get a portrait of me.", "photo", {}),
    ("Record a video of me.", "hold", {}), ("Record a clip of me.", "hold", {}),
    ("Film me.", "hold", {}), ("Record me.", "hold", {}),
    ("Record a video orbiting me.", "orbit", {}), ("Orbit me.", "orbit", {}), ("Circle around me.", "orbit", {}),
    ("Push in on me.", "pushin", {}), ("Move closer to me.", "pushin", {}),
    ("Pull back from me.", "pullout", {}), ("Move away from me.", "pullout", {}),
    ("Do a dolly zoom on me.", "dollyzoom", {}), ("Rise.", "rise", {}),
    ("Lower while filming me.", "lower", {}), ("Descend.", "lower", {}),
    ("Arc left around me.", "arcleft", {}), ("Arc right around me.", "arcright", {}),
    ("Capture me.", "photo", {}),
    ("A close-up of me.", "photo", {"dist": "close"}), ("A waist-up shot of me.", "photo", {"dist": "medium"}),
    ("A medium shot of me.", "photo", {"dist": "medium"}), ("A full-body shot of me.", "photo", {"dist": "far"}),
    ("Capture me from the front.", "photo", {"side": "front"}), ("Capture me from my left.", "photo", {"side": "left"}),
    ("Capture me from my right.", "photo", {"side": "right"}), ("Capture me from behind.", "photo", {"side": "back"}),
    ("Capture me from a low angle.", "photo", {"level": "low"}), ("Capture me at eye level.", "photo", {"level": "eye"}),
    ("Capture me from above.", "photo", {"level": "high"}), ("Capture me from a high angle.", "photo", {"level": "high"}),
]


@pytest.mark.parametrize("text,shot,view", CUE_ROWS)
def test_rule_based_cue_tables(text, shot, view):
    assert goal.rule_based(text, ["person_1"]) == [GoalFact.make("person_1", shot, view)]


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
    ("Take a photo of me from the front, then record a video arcing right.", [("photo", {"side": "front"}), ("arcright", {})]),
    ("Capture me from behind.", [("photo", {"side": "back"})]),
]


def test_suite_file_matches_the_guide_table():
    suite = yaml.safe_load((REPO / "configs" / "suite.yaml").read_text())
    assert [(c["text"], [(g["shot"], g.get("view", {})) for g in c["expected"]]) for c in suite["instructions"]] == SUITE


@pytest.mark.parametrize("text,expected", SUITE)
def test_rule_based_suite(text, expected):
    assert goal.rule_based(text, ["person_1"]) == [GoalFact.make("person_1", s, v) for s, v in expected]


@pytest.mark.parametrize("text,expected", SUITE)
def test_mock_plans_verify_in_open_world(open_world, text, expected):
    goals = [GoalFact.make("person_1", s, v) for s, v in expected]
    out = plan_task(text, goals, open_world, MockPlanner(), max_calls=1)
    assert out.status == "verified" and out.first_plan_valid


def test_orbit_infeasible_near_wall(wall_world, open_world):
    goals = [GoalFact.make("person_1", "orbit")]
    assert feasibility.search(open_world, goals)[0]
    assert not feasibility.search(wall_world, goals)[0]
    out = plan_task("Record a video orbiting me.", goals, wall_world, MockPlanner(), max_calls=5)
    assert out.status == "infeasible" and out.llm_calls == 5
    assert out.failure["violation"]["kind"] in ("blocked_cell", "blocked_segment")


def test_search_plan_verifies(open_world, wall_world):
    for world in (open_world, wall_world):
        for text, expected in SUITE:
            goals = [GoalFact.make("person_1", s, v) for s, v in expected]
            ok, plan = feasibility.search(world, goals)
            if ok:
                assert verify(plan, world, goals).ok
    # behind is reachable around the wall the other way: ARCLEFT twice
    ok, plan = feasibility.search(wall_world, [GoalFact.make("person_1", "photo", {"side": "back"})])
    assert ok and "ARCLEFT" in format_plan(plan)


def test_malformed_plans(open_world):
    goals = [GoalFact.make("person_1", "photo")]
    for raw in ("not json", '[{"primitive": "FLY"}]', '[{"primitive": "TAKEPHOTO", "arg": "person_9"}]', '{"a": 1}'):
        r = verify(raw, open_world, goals)
        assert not r.ok and r.index == 0 and r.violation.kind == "malformed"


def test_symbolic_half_does_not_import_simulator():
    for name in ("world", "primitives", "verifier", "goal", "planner", "feasibility", "llm"):
        tree = ast.parse((REPO / "camdrone" / f"{name}.py").read_text())
        for node in ast.walk(tree):
            mods = []
            if isinstance(node, ast.Import):
                mods = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom):
                mods = [node.module or ""] + ([] if node.level == 0 else [])
                if node.level and node.module and node.module.startswith("sim"):
                    mods.append("sim")
            for m in mods:
                assert not m.startswith(("hyperlux", "hyperdrone", "camdrone.sim", "sim")), f"{name}.py imports {m}"


def _random_world(rng, base):
    """base with a random subset of cells free and of adjacent free pairs clear."""
    import copy
    from camdrone.world import ALL_VIEWS, neighbours, pair_key, pick_home
    w = copy.deepcopy(base)
    p = w.persons["person_1"]
    p.free = {v: rng.random() < 0.7 for v in ALL_VIEWS}
    p.clear = {pair_key(a, b) for a in ALL_VIEWS for b in neighbours(a)
               if p.free[a] and p.free[b] and rng.random() < 0.8}
    p.home = pick_home(p.free)
    return w


def test_search_agrees_with_verifier_on_random_worlds(open_world):
    """The BFS has its own transition rules. On random worlds and goals: its plan verifies when it says
    reachable, and no random plan verifies when it says unreachable."""
    rng = random.Random(0)
    names = list(P.PRIMITIVES)
    for _ in range(150):
        w = _random_world(rng, open_world)
        goals = [GoalFact.make("person_1", rng.choice(P.SHOTS),
                               {k: rng.choice(vals) for k, vals in (("dist", ("close", "medium", "far")),
                                                                    ("side", ("front", "left", "back", "right")),
                                                                    ("level", ("low", "eye", "high"))) if rng.random() < 0.4})
                 for _ in range(rng.randint(1, 2))]
        reachable, plan = feasibility.search(w, goals)
        if reachable:
            assert verify(plan, w, goals).ok
        else:
            for _ in range(200):
                assert not verify(S(*[rng.choice(names) for _ in range(rng.randint(3, 10))]), w, goals).ok


def test_search_plan_flown_when_the_planner_finds_none(wall_world):
    """The search fallback: the planner's 5 calls all fail, the search's plan verifies and is marked as its own."""
    goals = [GoalFact.make("person_1", "photo")]
    ok, search_plan = feasibility.search(wall_world, goals)
    assert ok
    blocked = S("TAKEOFF", "NAVIGATETO", "STARTRECORDING", "ORBIT", "STOPRECORDING", "TAKEPHOTO", "LAND")
    out = plan_task("Take a picture of me.", goals, wall_world, _Const(blocked), max_calls=5, fallback_plan=search_plan)
    assert out.status == "verified" and out.planned_by == "search" and out.plan_verified == search_plan
    assert out.llm_calls == 5 and not out.first_plan_valid
    assert out.failure["violation"]["kind"] in ("blocked_cell", "blocked_segment")     # the planner's failure is kept
    # without a fallback, or with one that does not verify, the run stays a refusal
    out = plan_task("Take a picture of me.", goals, wall_world, _Const(blocked), max_calls=5)
    assert out.status == "infeasible" and out.planned_by == "planner"
    out = plan_task("Take a picture of me.", goals, wall_world, _Const(blocked), max_calls=5, fallback_plan=blocked)
    assert out.status == "infeasible" and out.planned_by == "planner"


def test_planner_plan_keeps_planned_by_planner(open_world):
    goals = [GoalFact.make("person_1", "photo")]
    plan = S("TAKEOFF", "NAVIGATETO", "TAKEPHOTO", "LAND")
    out = plan_task("Take a picture of me.", goals, open_world, _Const(plan), max_calls=5,
                    fallback_plan=feasibility.search(open_world, goals)[1])
    assert out.status == "verified" and out.planned_by == "planner" and out.llm_calls == 1
