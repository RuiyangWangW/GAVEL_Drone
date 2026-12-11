"""Verifier: rollout on the graph, goal check, end constraints, model-derived repairs, feedback.

verify() is a pure function of the plan, the world and the goal.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from . import primitives as P
from .world import GoalFact, INITIAL_STATE, State, View, World, neighbours


@dataclass
class VerifyResult:
    ok: bool
    index: int | None = None            # failing primitive (precondition or malformed); None for goal/end failures
    step: dict | None = None
    state_before: State | None = None
    violation: P.Violation | None = None
    unmet_goals: list = field(default_factory=list)
    end_violations: list = field(default_factory=list)   # "recording", "airborne"
    final_state: State | None = None
    steps: list | None = None           # the parsed plan

    def failure_text(self) -> str:
        if self.ok:
            return "ok"
        if self.violation is not None:
            prefix = "" if self.violation.kind == "malformed" else f"step {self.index} {format_step(self.step)}: "
            return prefix + self.violation.message
        parts = []
        if self.unmet_goals:
            parts.append("unmet goals: " + "; ".join(str(g) for g in self.unmet_goals))
        if self.end_violations:
            parts.append("end constraints violated: " + ", ".join(
                {"recording": "still recording at the end", "airborne": "still airborne at the end"}[e]
                for e in self.end_violations))
        return "; ".join(parts)

    def to_dict(self) -> dict:
        return {
            "ok": self.ok,
            "index": self.index,
            "step": self.step,
            "state_before": self.state_before.to_dict() if self.state_before else None,
            "violation": None if self.violation is None else
            {"kind": self.violation.kind, "message": self.violation.message, **self.violation.data},
            "unmet_goals": [g.to_dict() for g in self.unmet_goals],
            "end_violations": list(self.end_violations),
            "message": self.failure_text(),
        }


def format_step(step: dict | None) -> str:
    if step is None:
        return ""
    return f"{step['primitive']}({step['arg']})" if step.get("arg") else step["primitive"]


def format_plan(plan: list) -> str:
    return ", ".join(format_step(s) for s in plan)


def plan_key(plan: list) -> tuple:
    return tuple((s["primitive"], s.get("arg")) for s in plan)


def parse_plan(raw, world: World) -> tuple[list | None, str | None]:
    """Normalise a plan (JSON text or list) into [{"primitive": P, "arg"?: person}], or return a parse error."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError as e:
            return None, f"the plan is not valid JSON: {e}"
    if isinstance(raw, dict) and "plan" in raw:
        raw = raw["plan"]
    if not isinstance(raw, list):
        return None, "the plan must be a JSON list of primitive calls"
    steps = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict) or "primitive" not in item:
            return None, f"step {i} is not an object with a \"primitive\" field"
        name = str(item["primitive"]).strip().upper()
        if name not in P.PRIMITIVES:
            return None, f"step {i}: unknown primitive {item['primitive']!r}"
        arg = item.get("arg")
        if name in P.WITH_PERSON:
            if arg is None:
                return None, f"step {i}: {name} needs a person argument"
            if not isinstance(arg, str) or arg not in world.persons:
                return None, f"step {i}: unknown person {arg!r}"
            steps.append({"primitive": name, "arg": arg})
        else:
            if arg is not None:
                return None, f"step {i}: {name} takes no argument"
            steps.append({"primitive": name})
    return steps, None


def verify(plan, world: World, goals: list[GoalFact]) -> VerifyResult:
    steps, error = parse_plan(plan, world)
    if error is not None:
        return VerifyResult(False, index=0, violation=P.Violation("malformed", error), state_before=INITIAL_STATE)
    state = INITIAL_STATE
    for i, step in enumerate(steps):
        violation = P.check(state, step, world)
        if violation is not None:
            return VerifyResult(False, index=i, step=step, state_before=state, violation=violation,
                                final_state=state, steps=steps)
        state = P.apply(state, step, world)
    unmet = [g for g in goals if not g.met_by(state.captured)]
    end = [name for name, bad in (("recording", state.recording), ("airborne", state.airborne)) if bad]
    return VerifyResult(not unmet and not end, unmet_goals=unmet, end_violations=end, final_state=state, steps=steps)


def rollout(steps: list, world: World) -> list[tuple[State, State]]:
    """(state before, state after) for every step of a verified plan."""
    out, state = [], INITIAL_STATE
    for step in steps:
        after = P.apply(state, step, world)
        out.append((state, after))
        state = after
    return out


def apply_model_fix(steps: list, result: VerifyResult, world: World, goals: list[GoalFact]):
    """A fix that follows from the model alone: (new plan, record) or None when the LLM must replan."""
    if result.ok:
        return None
    v = result.violation
    if v is not None:
        i, step = result.index, result.step
        if v.kind == "needs_airborne":
            return _insert(steps, i, {"primitive": "TAKEOFF"}, f"{format_step(step)} needs airborne: insert TAKEOFF before it")
        if v.kind == "needs_facing":
            return _insert(steps, i, {"primitive": "NAVIGATETO", "arg": step["arg"]},
                           f"{format_step(step)} needs facing {step['arg']}: insert NAVIGATETO({step['arg']}) before it")
        if v.kind == "needs_recording":
            return _insert(steps, i, {"primitive": "STARTRECORDING"}, f"{step['primitive']} while not recording: insert STARTRECORDING before it")
        if v.kind == "needs_not_recording":
            return _insert(steps, i, {"primitive": "STOPRECORDING"}, "TAKEPHOTO while recording: insert STOPRECORDING before it")
        if v.kind == "redundant":
            return steps[:i] + steps[i + 1:], {"index": i, "fix": "delete", "primitive": step["primitive"],
                                               "reason": f"{v.message}: delete it"}
        return None     # blocked cell or segment, lattice end, no home, malformed
    # goal and end failures
    trace = rollout(steps, world)
    for goal in result.unmet_goals:
        if goal.shot not in P.MOVE_SHOTS:
            continue
        name = P.PRIMITIVE_OF_SHOT[goal.shot]
        for i, (before, after) in enumerate(trace):
            s = steps[i]
            if s["primitive"] == name and s["arg"] == goal.person and not before.recording \
                    and goal.matches(s["arg"], goal.shot, after.view()):
                return _insert(steps, i, {"primitive": "STARTRECORDING"},
                               f"goal {goal} unmet and {format_step(s)} ran unrecorded: insert STARTRECORDING before it")
    if "recording" in result.end_violations:
        if steps and steps[-1]["primitive"] == "LAND":
            return _insert(steps, len(steps) - 1, {"primitive": "STOPRECORDING"},
                           "still recording at the end: insert STOPRECORDING before the final LAND")
        return _insert(steps, len(steps), {"primitive": "STOPRECORDING"}, "still recording at the end: append STOPRECORDING")
    if "airborne" in result.end_violations:
        return _insert(steps, len(steps), {"primitive": "LAND"}, "still airborne at the end: append LAND")
    return None


def _insert(steps: list, i: int, new: dict, reason: str):
    return steps[:i] + [new] + steps[i:], {"index": i, "fix": "insert", "primitive": format_step(new), "reason": reason}


ADJACENT_MOVES = (("PUSHIN", lambda v: v.dist_step(-1)), ("PULLOUT", lambda v: v.dist_step(+1)),
                  ("ARCLEFT", lambda v: v.side_step(-1)), ("ARCRIGHT", lambda v: v.side_step(+1)),
                  ("RISE", lambda v: v.level_step(+1)), ("LOWER", lambda v: v.level_step(-1)))


def adjacent_free(world: World, person: str, view: View) -> list[str]:
    out = []
    for name, step in ADJACENT_MOVES:
        target = step(view)
        if target is None or not world.is_free(person, target):
            continue
        path = "path clear" if world.is_clear(person, view, target) else "path blocked"
        out.append(f"{name} -> {target}: free, {path}")
    return out


def describe(steps: list | None, result: VerifyResult, world: World) -> str:
    """Structured feedback for the LLM when no model-derived fix applies."""
    lines = []
    if steps is not None:
        lines.append("Your previous plan, after automatic fixes, was:")
        lines.append(json.dumps(steps))
    if result.violation is not None and result.violation.kind == "malformed":
        lines.append(f"It could not be read: {result.violation.message}.")
    elif result.violation is not None:
        s = result.state_before
        lines.append(f"It fails at step {result.index} ({format_step(result.step)}), counting from 0.")
        lines.append(f"State just before that step: {s.describe()}.")
        lines.append(f"Violated precondition: {result.violation.message}.")
    else:
        s = result.final_state
        lines.append("Every step is executable, but the plan does not achieve the task.")
        if result.unmet_goals:
            lines.append("Goal facts still unmet: " + "; ".join(str(g) for g in result.unmet_goals) + ".")
            captured = sorted(s.captured)
            got = "; ".join(f"captured({p}, {sh}, {v})" for p, sh, v in captured) or "nothing"
            lines.append(f"What the plan captured: {got}.")
        for e in result.end_violations:
            lines.append({"recording": "At the end the drone is still recording.",
                          "airborne": "At the end the drone is still airborne."}[e])
        lines.append(f"Final state: {s.describe()}.")
    view_state = result.state_before if result.violation is not None else result.final_state
    if view_state is not None and view_state.facing is not None:
        person, view = view_state.facing
        adj = adjacent_free(world, person, view)
        lines.append(f"Free cells adjacent to the current view {view}: " + ("; ".join(adj) if adj else "none") + ".")
    lines.append("Write a corrected plan as a JSON list in the same format.")
    return "\n".join(lines)
