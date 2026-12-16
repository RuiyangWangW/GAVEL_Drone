"""The graph world model, the planner, the verifier and the goal format, without simulator or LLM."""
import ast
import copy
import itertools
import json
import random
from pathlib import Path

import jsonschema
import pytest

import reference
from camdrone import goal, primitives as P
from camdrone.config import load_config
from camdrone.planner import Planner
from camdrone.score import load_truth, read_correctly, score
from camdrone.verifier import verify
from camdrone.world import ALL_VIEWS, CHANGES, VALUES, GoalFact, View, World, neighbours, pair_key, pick_home

FIX = Path(__file__).parent / "fixtures"
REPO = Path(__file__).resolve().parents[1]
CFG = load_config()


@pytest.fixture(scope="module")
def open_world():
    return World.load(FIX / "world_open.json")


@pytest.fixture(scope="module")
def wall_world():
    return World.load(FIX / "world_left_wall.json")


def S(*names):
    return [{"primitive": n, "arg": "person_1"} if n in P.WITH_PERSON else {"primitive": n} for n in names]


def G(shot, start=None, **view):
    return GoalFact.make("person_1", shot, view, start)


def names(plan):
    return [s["primitive"] for s in plan]


def plan(world, *goals):
    return Planner(world, CFG).plan(list(goals))


# --- goals ------------------------------------------------------------------------------------------------
def test_unchanged_attributes_mean_the_same_at_start_and_end():
    assert G("pushin", start={"side": "front"}) == G("pushin", side="front")
    assert G("photo", start={"level": "low"}) == G("photo", level="low")
    assert G("arcleft", start={"side": "back", "dist": "far"}).start == (("side", ("back",)),)
    assert G("dollyzoom", dist="close") == G("dollyzoom", start={"dist": "close"})      # the size in the picture
    assert not any(G("rise", start={"side": "front"}, side="left").ends_at(v) for v in ALL_VIEWS)   # contradiction


def test_every_value_allowed_says_nothing():
    assert G("photo", level=["high", "low", "eye"]) == G("photo")
    assert G("photo", side=["right", "left"]) == G("photo", side=["left", "right"]) != G("photo", side="left")


# --- order, number, long movements ------------------------------------------------------------------------
def test_order_and_number_of_shots_count(open_world):
    orbit_first = [G("orbit"), G("photo")]
    photo_first = S("TAKEOFF", "NAVIGATETO", "TAKEPHOTO", "STARTRECORDING", "ORBIT", "STOPRECORDING", "LAND")
    assert not verify(photo_first, open_world, orbit_first).ok
    assert verify(photo_first, open_world, orbit_first[::-1]).ok
    assert not verify(photo_first, open_world, [G("photo"), G("orbit"), G("photo")]).ok      # one photo is not two
    for goals in (orbit_first, orbit_first[::-1], [G("photo"), G("orbit"), G("photo")], [G("photo")] * 3):
        p = plan(open_world, *goals)
        assert verify(p, open_world, goals).ok and names(p).count("TAKEPHOTO") == sum(g.shot == "photo" for g in goals)


def test_a_movement_can_span_several_steps(open_world):
    whole = G("pullout", start={"dist": "close"}, dist="far")
    p = plan(open_world, whole)
    assert names(p) == ["TAKEOFF", "NAVIGATETO", "PUSHIN", "STARTRECORDING", "PULLOUT", "PULLOUT", "STOPRECORDING", "LAND"]
    cut = S("TAKEOFF", "NAVIGATETO", "PUSHIN", "STARTRECORDING", "PULLOUT", "STOPRECORDING", "STARTRECORDING", "PULLOUT",
            "STOPRECORDING", "LAND")
    assert not verify(cut, open_world, [whole]).ok                        # two clips are not one movement
    assert not verify(p, open_world, [G("pullout"), whole]).ok
    assert verify(p, open_world, [G("pullout"), G("pullout")]).ok          # but they are two pull-outs


def test_only_what_was_asked_is_recorded(open_world):
    goals = [G("hold", side="front"), G("hold", side="back")]
    state, p = P.State(), plan(open_world, *goals)
    for s in p:
        if state.recording:
            assert s["primitive"] in ("HOLD", "STOPRECORDING")
        state = P.apply(state, s, open_world)
    assert names(plan(open_world, G("orbit"), G("pushin"))).count("STARTRECORDING") == 1      # one take when it fits


# --- blocked views ----------------------------------------------------------------------------------------
def test_blocked_shots_are_named_with_the_closest_view(wall_world, open_world):
    assert plan(open_world, G("photo", side="left")) is not None and Planner(open_world, CFG).blocked([G("orbit")]) == []
    planner = Planner(wall_world, CFG)
    goals = [G("photo"), G("photo", side="left", dist="far"), G("orbit")]
    assert planner.plan(goals) is None
    left, orbit = planner.blocked(goals)
    assert left.goal == goals[1] and left.changed == ["side"] and left.closest.dist == "far" and left.closest.side != "left"
    assert orbit.closest is None


# --- against the independent reference --------------------------------------------------------------------
def _random_world(rng, base):
    w = copy.deepcopy(base)
    p = w.persons["person_1"]
    share = rng.choice((0.3, 0.6, 0.85))
    p.free = {v: rng.random() < share for v in ALL_VIEWS}
    p.clear = {pair_key(a, b) for a in ALL_VIEWS for b in neighbours(a) if p.free[a] and p.free[b] and rng.random() < 0.85}
    p.home = pick_home(p.free)
    return w


def _random_goal(rng):
    shot = rng.choice(P.SHOTS)
    some = lambda chance: {k: rng.sample(v, rng.choice((1, 1, 2))) for k, v in VALUES.items() if rng.random() < chance}
    return G(shot, start={k: v for k, v in some(0.4).items() if k == CHANGES.get(shot)}, **some(0.35))


def _reference_args(w, goals):
    p = w.persons["person_1"]
    key = lambda v: (v.dist, v.side, v.level)
    return ({key(v) for v, ok in p.free.items() if ok}, {frozenset(map(key, pair)) for pair in p.clear},
            key(p.home) if p.home else None, [(g.shot, dict(g.start), dict(g.view)) for g in goals])


def test_planner_agrees_with_the_reference(open_world):
    rng, possible = random.Random(0), 0
    for _ in range(400):
        w = _random_world(rng, open_world)
        goals = [_random_goal(rng) for _ in range(rng.randint(1, 3))]
        planner, args = Planner(w, CFG), _reference_args(w, goals)
        p = planner.plan(goals)
        assert (p is not None) == reference.reachable(*args), (goals, p)
        if p is None:
            alone = [g for g in goals if not reference.reachable(*_reference_args(w, [g]))]
            assert [b.goal for b in planner.blocked(goals)] == alone and alone      # a blocked goal has a blocked shot
        else:
            possible += 1
            assert verify(p, w, goals).ok and reference.satisfied(*args, names(p))
    assert 100 < possible < 300


def test_verifier_agrees_with_the_reference_on_random_plans(open_world):
    rng, accepted = random.Random(1), 0
    for _ in range(3000):
        w = _random_world(rng, open_world)
        goals = [_random_goal(rng) for _ in range(rng.randint(1, 2))]
        p = Planner(w, CFG).plan(goals) or S("TAKEOFF", "LAND")
        for _ in range(rng.randint(0, 2)):          # a valid plan, damaged
            i = rng.randrange(len(p))
            p = p[:i] + S(rng.choice(P.PRIMITIVES)) * rng.randint(0, 1) + p[i + rng.randint(0, 1):]
            p = p or S("TAKEOFF")
        ok = verify(p, w, goals).ok
        accepted += ok
        assert ok == reference.satisfied(*_reference_args(w, goals), names(p)), (goals, names(p))
    assert 300 < accepted < 2700


# --- reading: format and scoring --------------------------------------------------------------------------
def test_prompt_examples_follow_the_schema():
    for text, reply in goal.GOAL_EXAMPLES:
        jsonschema.validate(reply, goal.goal_schema(["person_1"]))
        parsed = goal.parse(json.dumps(reply), ["person_1"])
        assert parsed.shots and len(parsed.words) == len(parsed.shots)


def test_prompt_contains_no_test_instruction():
    """Nothing from the test files may sit in the prompt."""
    prompt = " ".join(m["content"] for m in goal.goal_messages("", ["person_1"])).lower()
    for text in load_truth():
        assert text.lower().rstrip(".!?") not in prompt, text


def test_scoring_uses_the_truth_not_the_goal(open_world, tmp_path):
    open_world.save(tmp_path / "world.json")
    truth = {"readings": [[G("photo", level="low")]], "unsupported": False}
    run = lambda outcome, shots, p=None: {"outcome": outcome, "goal": {"shots": [g.to_dict() for g in shots], "unsupported": []},
                                          "plan": p, "world": str(tmp_path), "instruction": "x"}
    right, wrong = [G("photo", level="low")], [G("lower", level="low")]
    assert score(run("success", right), truth, CFG)["category"] == "success"
    assert score(run("blocked", right), truth, CFG)["category"] == "refused"
    assert score(run("success", wrong, plan(open_world, *wrong)), truth, CFG) == {"category": "misread", "delivered": False, "possible": True}
    vague = [G("photo")]
    low = S("TAKEOFF", "NAVIGATETO", "LOWER", "TAKEPHOTO", "LAND")
    assert score(run("success", vague, low), truth, CFG)["delivered"]
    assert not read_correctly({"shots": [right[0].to_dict()], "unsupported": ["sing"]}, truth)


def test_runs_never_see_the_truth():
    for name in ("run", "goal", "planner", "verifier", "demos", "sim/executor", "sim/scene", "sim/checks"):
        text = (REPO / "camdrone" / f"{name}.py").read_text()
        assert "truth" not in text.replace("ground-truth", ""), name


def test_symbolic_half_does_not_import_the_simulator():
    for name in ("world", "primitives", "verifier", "goal", "planner", "llm"):
        for node in ast.walk(ast.parse((REPO / "camdrone" / f"{name}.py").read_text())):
            mods = [a.name for a in node.names] if isinstance(node, ast.Import) else \
                   [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not any(m.startswith(("hyperlux", "hyperdrone", "camdrone.sim", "sim")) for m in mods), name
