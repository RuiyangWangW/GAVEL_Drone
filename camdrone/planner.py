"""LLM planner, mock planner and the verification/repair/feedback loop."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from . import primitives as P
from .verifier import apply_model_fix, describe, format_plan, parse_plan, plan_key, verify
from .world import DISTS, LEVELS, SIDES, GoalFact, World

REPO = Path(__file__).resolve().parents[1]


def plan_schema(persons: list[str]) -> dict:
    no_arg = [p for p in P.PRIMITIVES if p not in P.WITH_PERSON]
    return {
        "type": "array",
        "minItems": 1,
        "items": {
            "anyOf": [
                {"type": "object", "properties": {"primitive": {"type": "string", "enum": no_arg}},
                 "required": ["primitive"], "additionalProperties": False},
                {"type": "object", "properties": {"primitive": {"type": "string", "enum": list(P.WITH_PERSON)},
                                                  "arg": {"type": "string", "enum": list(persons)}},
                 "required": ["primitive", "arg"], "additionalProperties": False},
            ]
        },
    }


PLAN_SYSTEM = """You plan camera-drone shots of people indoors. You write the plan as a sequence of primitives, which a verifier checks against a model of the scene before the drone flies.

Primitives (p is a person id):
{primitives}
{moves_note}
Shot names in captured facts are the lower-case primitive names: photo, hold, orbit, dollyzoom, pushin, pullout, arcleft, arcright, rise, lower.

View lattice: the drone's view of the person it faces is a triple (dist, side, level).
- dist: close, medium, far (in this order; {dists} away; close frames head and shoulders, medium the waist up, far the full body).
- side: front, left, back, right (cyclic in this order; left and right are the person's own; ARCRIGHT steps forward in the cycle, ARCLEFT backward).
- level: low, eye, high (in this order; camera {levels} above the floor).
The camera always aims at the person. Some cells and paths may be blocked by walls or furniture; the verifier reports them.

End constraints: at the end of the plan, recording is off and the drone has landed.

Output format: a JSON list of primitive calls and nothing else, for example
[{{"primitive": "TAKEOFF"}}, {{"primitive": "NAVIGATETO", "arg": "person_1"}}, {{"primitive": "TAKEPHOTO", "arg": "person_1"}}, {{"primitive": "LAND"}}]
Primitives without p take no "arg".

Example 1 (photo task). Instruction: "Take a waist-up photo of me from my right." Goal: captured(person_1, photo, dist=medium, side=right). home(person_1) = (medium, front, eye).
[{{"primitive": "TAKEOFF"}}, {{"primitive": "NAVIGATETO", "arg": "person_1"}}, {{"primitive": "ARCLEFT", "arg": "person_1"}}, {{"primitive": "TAKEPHOTO", "arg": "person_1"}}, {{"primitive": "LAND"}}]

Example 2 (video task). Instruction: "Record a video pulling back from me." Goal: captured(person_1, pullout, any view). home(person_1) = (medium, front, eye).
[{{"primitive": "TAKEOFF"}}, {{"primitive": "NAVIGATETO", "arg": "person_1"}}, {{"primitive": "STARTRECORDING"}}, {{"primitive": "PULLOUT", "arg": "person_1"}}, {{"primitive": "STOPRECORDING"}}, {{"primitive": "LAND"}}]"""


def _metres(values: dict, order) -> str:
    return ", ".join(f"{values[k]:g} m" for k in order)


def plan_system_prompt(world: World) -> str:
    return PLAN_SYSTEM.format(primitives="\n".join(f"- {line}" for line in P.DESCRIPTIONS.values()),
                              moves_note=P.MOVES_NOTE,
                              dists=_metres(world.lattice["dist_radius"], DISTS),
                              levels=_metres(world.lattice["level_height"], LEVELS))


def world_summary(world: World) -> str:
    lines = []
    for pid in world.persons:
        home = world.home(pid)
        home_text = f"{home}: NAVIGATETO({pid}) brings the drone there" if home else "none (no free view cell)"
        lines.append(f"Person {pid}. home({pid}) = {home_text}.")
    lines.append("Initial state: the drone is on its pad, landed, not recording, not facing anyone; nothing captured.")
    return "\n".join(lines)


def plan_user_prompt(instruction: str, goals: list[GoalFact], world: World) -> str:
    return (f"World:\n{world_summary(world)}\n\n"
            f"Instruction: \"{instruction}\"\n"
            f"Goal facts: " + "; ".join(str(g) for g in goals) + "\n\n"
            "Write the plan.")


class LLMPlanner:
    name = "llm"

    def __init__(self, llm):
        self.llm = llm
        self.messages = None

    def propose(self, instruction: str, goals: list[GoalFact], world: World, feedback: str | None) -> str:
        if feedback is None:     # a new task: a fresh conversation
            self.messages = [{"role": "system", "content": plan_system_prompt(world)},
                             {"role": "user", "content": plan_user_prompt(instruction, goals, world)}]
        else:
            self.messages.append({"role": "user", "content": feedback})
        reply = self.llm.chat_json("plan", self.messages, plan_schema(list(world.persons)), "plan")
        self.messages.append({"role": "assistant", "content": reply})
        return reply


class MockPlanner:
    """Returns the stored plan for a suite instruction. It cannot use feedback."""
    name = "mock"

    def __init__(self, path=REPO / "configs" / "mock_plans.yaml"):
        self.plans = {self._norm(k): v for k, v in yaml.safe_load(Path(path).read_text()).items()}

    @staticmethod
    def _norm(text: str) -> str:
        return " ".join(text.lower().strip().rstrip(".").split())

    def propose(self, instruction: str, goals, world, feedback) -> str:
        key = self._norm(instruction)
        if key not in self.plans:
            raise KeyError(f"no stored mock plan for instruction {instruction!r}")
        return json.dumps(self.plans[key])


@dataclass
class PlanOutcome:
    status: str                         # "verified" or "infeasible"
    plan_raw: object = None             # the first planner reply (parsed when possible)
    plan_verified: list | None = None
    repairs: list = field(default_factory=list)
    llm_calls: int = 0
    first_plan_valid: bool = False      # the unverified baseline: the first plan passed verify before any repair
    rounds: list = field(default_factory=list)
    failure: dict | None = None         # the planner's last failure (kept when the search's plan is flown)
    planned_by: str = "planner"         # "planner", or "search" when the planner found no plan and the search did

    def to_dict(self) -> dict:
        return {"status": self.status, "plan_raw": self.plan_raw, "plan_verified": self.plan_verified,
                "repairs": self.repairs, "llm_calls": self.llm_calls, "first_plan_valid": self.first_plan_valid,
                "rounds": self.rounds, "failure": self.failure, "planned_by": self.planned_by}


def _as_json(reply):
    try:
        return json.loads(reply)
    except (TypeError, json.JSONDecodeError):
        return reply


def plan_task(instruction: str, goals: list[GoalFact], world: World, planner, max_calls: int = 5,
              max_fixes: int = 20, fixer=apply_model_fix, fallback_plan: list | None = None) -> PlanOutcome:
    """for llm_call in 1..max_calls: propose, then verify and apply model-derived fixes until the plan
    verifies, no fix applies, or a fix repeats a visited plan; then feed the failure back. When no call gives
    a valid plan and `fallback_plan` (the graph search's plan) verifies, that plan is used, marked as the
    search's (not in the guide: the user's choice)."""
    out = PlanOutcome(status="infeasible")
    feedback = None
    for call in range(1, max_calls + 1):
        reply = planner.propose(instruction, goals, world, feedback)   # a server failure ends the run, it is not a refusal
        out.llm_calls = call
        if call == 1:
            out.plan_raw = _as_json(reply)
        steps, error = parse_plan(reply, world)
        result = verify(reply, world, goals)
        if call == 1:
            out.first_plan_valid = result.ok
        round_record = {"call": call, "plan": _as_json(reply), "fixes": []}
        if steps is not None:
            visited = {plan_key(steps)}
            for i in range(max_fixes + 1):
                result = verify(steps, world, goals)
                if result.ok or i == max_fixes:
                    break
                fixed = fixer(steps, result, world, goals)
                if fixed is None or plan_key(fixed[0]) in visited:
                    break
                steps, record = fixed
                visited.add(plan_key(steps))
                record = {"call": call, **record}
                out.repairs.append(record)
                round_record["fixes"].append(record)
        round_record["result"] = result.to_dict()
        out.rounds.append(round_record)
        if result.ok:
            out.status = "verified"
            out.plan_verified = steps
            out.failure = None
            return out
        out.failure = {"call": call, "plan": steps, **result.to_dict()}
        feedback = describe(steps, result, world)
        round_record["feedback"] = feedback
    if fallback_plan is not None and verify(fallback_plan, world, goals).ok:
        out.status, out.plan_verified, out.planned_by = "verified", fallback_plan, "search"
    return out


__all__ = ["LLMPlanner", "MockPlanner", "PlanOutcome", "plan_task", "plan_schema", "format_plan"]
