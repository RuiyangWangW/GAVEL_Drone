"""Verifier: rolls a plan out on the graph world model and checks it against the goal.

verify() is a pure function of the plan, the world and the goal. It shares the primitives' preconditions and
effects with the planner, but judges the goal on its own, from the list of captured shots.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import primitives as P
from .world import INITIAL_STATE, Capture, GoalFact, State, World


@dataclass
class VerifyResult:
    ok: bool
    index: int | None = None            # the step whose precondition fails; None for goal and end failures
    violation: P.Violation | None = None
    unmet_goals: list = field(default_factory=list)
    end_violations: list = field(default_factory=list)   # "recording", "airborne"
    final_state: State | None = None

    def text(self) -> str:
        if self.ok:
            return "ok"
        if self.violation is not None:
            return f"step {self.index}: {self.violation.message}"
        unmet = [f"not filmed in order: {g}" for g in self.unmet_goals]
        return "; ".join(unmet + [f"still {e} at the end" for e in self.end_violations])


def format_plan(steps: list) -> str:
    return ", ".join(s["primitive"] for s in steps)


def unmet(captured: tuple[Capture, ...], goals: list[GoalFact]) -> list[GoalFact]:
    """The goals left over when the shots are matched to them in order, each with a shot of its own. A goal is met
    by consecutive captures that form one movement (or by a single capture)."""
    k = 0                                    # the first capture not yet used
    for i, g in enumerate(goals):
        for end in range(k, len(captured)):
            first = end                      # extend the movement backwards as far as needed
            while captured[first].joined and first > k and not g.starts_at(captured[first].start):
                first -= 1
            c = captured[end]
            if c.person == g.person and c.shot == g.shot and g.starts_at(captured[first].start) and g.ends_at(c.end):
                k = end + 1
                break
        else:
            return list(goals[i:])
    return []


def verify(steps: list[dict], world: World, goals: list[GoalFact]) -> VerifyResult:
    state = INITIAL_STATE
    for i, step in enumerate(steps):
        violation = P.check(state, step, world)
        if violation is not None:
            return VerifyResult(False, index=i, violation=violation, final_state=state)
        state = P.apply(state, step, world)
    left = unmet(state.captured, goals)
    end = [name for name, bad in (("recording", state.recording), ("airborne", state.airborne)) if bad]
    return VerifyResult(not left and not end, unmet_goals=left, end_violations=end, final_state=state)
