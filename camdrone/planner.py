"""Planner: search on the graph world model for the plan that films the goal's shots in order with the least flying
in between.

The search is Dijkstra's algorithm over the state (airborne, recording, view) together with how far the goal has
been met. It covers the whole graph, so a goal it cannot reach is impossible in this world, and the planner then
names the shots in the way and the closest views that are possible. While recording, the drone only makes
movements the goal asks for, so nothing unrequested ends up in a video.
"""
from __future__ import annotations

import heapq
import itertools
import math
from dataclasses import dataclass, replace

from . import primitives as P
from .world import INITIAL_STATE, GoalFact, State, View, World


@dataclass
class Blocked:
    goal: GoalFact
    closest: View | None        # the view of the nearest possible version of the shot; None: no version is possible
    changed: list               # the attributes of the request that the nearest version gives up

    def to_dict(self) -> dict:
        return {"goal": self.goal.to_dict(), "closest": self.closest.key() if self.closest else None, "changed": self.changed}

    def text(self) -> str:
        if self.closest is None:
            return f"{self.goal}: not possible here from any view"
        return f"{self.goal}: blocked; the closest possible is {self.goal.shot} at {self.closest}"


class Planner:
    def __init__(self, world: World, cfg: dict):
        self.world, self.cfg, self.tr = world, cfg, cfg["trajectories"]
        self._next: dict = {}

    # --- the graph ---------------------------------------------------------------------------------------
    def _position(self, state: State) -> tuple:
        if state.facing:
            return self.world.cell_position(*state.facing)
        x, y, z = self.world.start_pad
        return (x, y, z + self.world.lattice["level_height"]["eye"]) if state.airborne else (x, y, z)

    def seconds(self, before: State, step: dict, after: State) -> float:
        """Estimated time of a step that only gets the drone into position, from the same speeds as the trajectories
        (straight lines for the grid paths). Filming costs nothing: a shot is not worse for being longer. It only
        decides between plans that are all valid."""
        name, tr = step["primitive"], self.tr
        if name in ("STARTRECORDING", "STOPRECORDING") or len(after.captured) > len(before.captured):
            return 0.0
        a, b = self._position(before), self._position(after)
        flat, up = math.dist(a[:2], b[:2]), abs(a[2] - b[2])
        if name == "TAKEOFF":
            t = up / tr["takeoff_speed"]
        elif name == "LAND":
            t = flat / tr["land_horizontal_speed"] + up / tr["land_vertical_speed"]
        elif name == "NAVIGATETO":
            t = flat / tr["navigate_speed"] + up / tr["vertical_speed"]
        elif name in ("ARCLEFT", "ARCRIGHT"):
            t = self.world.lattice["dist_radius"][before.view().dist] * math.pi / 2 / tr["arc_speed"]
        elif name in ("RISE", "LOWER"):
            t = up / tr["vertical_speed"]
        else:
            t = max(flat / tr["radial_speed"], tr["radial_min_duration"])
        return t + self.cfg["executor"]["settle_time"]

    def _steps(self):
        for name in P.PRIMITIVES:
            if name in P.WITH_PERSON:
                for pid in self.world.persons:
                    yield {"primitive": name, "arg": pid}
            else:
                yield {"primitive": name}

    def successors(self, state: State) -> list:
        """(step, state after it, its seconds, the shot it captures) for every step the world model allows."""
        key = (state.airborne, state.recording, state.facing)
        if key not in self._next:
            out = []
            for step in self._steps():
                if P.check(state, step, self.world) is None:
                    after = P.apply(state, step, self.world)
                    shot = after.captured[-1] if after.captured else None
                    out.append((step, replace(after, captured=(), motion=None), self.seconds(state, step, after), shot))
            self._next[key] = out
        return self._next[key]

    # --- the search --------------------------------------------------------------------------------------
    def plan(self, goals: list[GoalFact]) -> list[dict] | None:
        """The plan with the least flying between shots (then the fewest steps), or None when the goal cannot be
        reached."""
        # `met` goals are filmed; `running`: a movement for the next goal is being recorded and has not ended yet
        start = (INITIAL_STATE, 0, False)
        best, parent, done = {start: (0.0, 0)}, {start: None}, set()
        tie = itertools.count()
        queue = [((0.0, 0), next(tie), start)]
        while queue:
            cost, _, node = heapq.heappop(queue)
            if node in done:
                continue
            done.add(node)
            state, met, running = node
            if met == len(goals) and not state.airborne and not state.recording:
                steps = []
                while parent[node] is not None:
                    node, step = parent[node]
                    steps.append(step)
                return steps[::-1]
            for step, after, seconds, shot in self.successors(state):
                new = self._progress(goals, met, running, state, step, shot)
                if new is None:
                    continue
                child = (after, *new)
                c = (cost[0] + seconds, cost[1] + 1)
                if child not in best or c < best[child]:
                    best[child], parent[child] = c, (node, step)
                    heapq.heappush(queue, (c, next(tie), child))
        return None

    @staticmethod
    def _progress(goals, met: int, running: bool, state: State, step: dict, shot):
        """(goals met, movement running) after the step, or None for a step that films something not asked for or
        breaks off a movement half way."""
        if shot is None:
            idle = step["primitive"] in ("STARTRECORDING", "STOPRECORDING") or not state.recording
            return (met, False) if idle and not running else None
        goal = goals[met] if met < len(goals) else None
        if goal is None or (shot.person, shot.shot) != (goal.person, goal.shot):
            return None
        if not running and not goal.starts_at(shot.start):
            return None
        if goal.ends_at(shot.end):
            return (met + 1, False)
        return (met, True) if step["primitive"] in P.MOVES else None

    # --- what is in the way ------------------------------------------------------------------------------
    def blocked(self, goals: list[GoalFact]) -> list[Blocked]:
        """The shots that make the goal impossible. Every view the drone can reach it can also leave, so the shots
        of a goal are possible together exactly when each is possible alone."""
        return [self._closest(g) for g in goals if self.plan([g]) is None]

    def _closest(self, goal: GoalFact) -> Blocked:
        """The version of the shot that gives up the fewest of the requested attributes."""
        asked = [("view", k) for k, _ in goal.view] + [("start", k) for k, _ in goal.start]
        for n in range(1, len(asked) + 1):
            for drop in itertools.combinations(asked, n):
                keep = lambda part, pattern: tuple((k, v) for k, v in pattern if (part, k) not in drop)
                steps = self.plan([GoalFact(goal.person, goal.shot, keep("view", goal.view), keep("start", goal.start))])
                if steps is not None:
                    state = INITIAL_STATE
                    for s in steps:
                        state = P.apply(state, s, self.world)
                    return Blocked(goal, state.captured[-1].end, [f"{part} {k}" if part == "start" else k for part, k in drop])
        return Blocked(goal, None, [])
