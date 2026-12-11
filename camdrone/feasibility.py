"""Ground truth for feasibility: breadth-first search over the graph state, from world.json alone.

The transition rules are written here a second time, straight from the guide's primitive tables, and share
no code with primitives.py or verifier.py. A plan that verifies on a task this search calls unreachable
is then a real verifier bug, which the suite table counts.

The state is (airborne, recording, facing, which goal facts are met). The captured set only matters
through the goal facts it meets, so it is reduced to that bit mask.
"""
from __future__ import annotations

from collections import deque

from .world import GoalFact, View, World

DIST_ORDER = ("close", "medium", "far")
SIDE_CYCLE = ("front", "left", "back", "right")      # ARCRIGHT is one step forward in this cycle
LEVEL_ORDER = ("low", "eye", "high")


def _free(world: World, p: str, v: View) -> bool:
    return bool(world.persons[p].free.get(v, False))


def _clear(world: World, p: str, a: View, b: View) -> bool:
    return _free(world, p, a) and _free(world, p, b) and frozenset((a, b)) in world.persons[p].clear


def _step(order, value, delta):
    i = order.index(value) + delta
    return order[i] if 0 <= i < len(order) else None


def _moved(v: View, move: str) -> View | None:
    if move == "PUSHIN":
        d = _step(DIST_ORDER, v.dist, -1)
        return d and View(d, v.side, v.level)
    if move in ("PULLOUT", "DOLLYZOOM"):
        d = _step(DIST_ORDER, v.dist, +1)
        return d and View(d, v.side, v.level)
    if move in ("ARCLEFT", "ARCRIGHT"):
        k = SIDE_CYCLE.index(v.side) + (1 if move == "ARCRIGHT" else -1)
        return View(v.dist, SIDE_CYCLE[k % 4], v.level)
    if move == "RISE":
        l = _step(LEVEL_ORDER, v.level, +1)
        return l and View(v.dist, v.side, l)
    if move == "LOWER":
        l = _step(LEVEL_ORDER, v.level, -1)
        return l and View(v.dist, v.side, l)
    raise ValueError(move)


def _successors(world: World, airborne: bool, recording: bool, facing):
    """(step, airborne, recording, facing, captured tuple or None) for every applicable primitive."""
    if not airborne:
        yield {"primitive": "TAKEOFF"}, True, recording, facing, None
    else:
        yield {"primitive": "LAND"}, False, recording, None, None
    if recording:
        yield {"primitive": "STOPRECORDING"}, airborne, False, facing, None
    else:
        yield {"primitive": "STARTRECORDING"}, airborne, True, facing, None
    if not airborne:
        return
    for p, person in world.persons.items():
        if person.home is not None:
            yield {"primitive": "NAVIGATETO", "arg": p}, airborne, recording, (p, person.home), None
    if facing is None:
        return
    p, c = facing
    if not recording:
        yield {"primitive": "TAKEPHOTO", "arg": p}, airborne, recording, facing, (p, "photo", c)
    else:
        yield {"primitive": "HOLD", "arg": p}, airborne, recording, facing, (p, "hold", c)
        quarters = [(View(c.dist, s, c.level), View(c.dist, SIDE_CYCLE[(i + 1) % 4], c.level)) for i, s in enumerate(SIDE_CYCLE)]
        if all(_clear(world, p, a, b) for a, b in quarters):
            yield {"primitive": "ORBIT", "arg": p}, airborne, recording, facing, (p, "orbit", c)
        n = _moved(c, "DOLLYZOOM")
        if n is not None and _clear(world, p, c, n):
            yield {"primitive": "DOLLYZOOM", "arg": p}, airborne, recording, (p, n), (p, "dollyzoom", n)
    for move in ("PUSHIN", "PULLOUT", "ARCLEFT", "ARCRIGHT", "RISE", "LOWER"):
        n = _moved(c, move)
        if n is not None and _clear(world, p, c, n):
            yield {"primitive": move, "arg": p}, airborne, recording, (p, n), ((p, move.lower(), n) if recording else None)


def _meets(goal: GoalFact, shot) -> bool:
    p, name, v = shot
    return p == goal.person and name == goal.shot and all(getattr(v, k) == val for k, val in goal.view)


def search(world: World, goals: list[GoalFact]) -> tuple[bool, list | None]:
    """(reachable, shortest plan or None): a plan meets every goal fact and ends landed, not recording."""
    full = (1 << len(goals)) - 1
    start = (False, False, None, 0)
    parent = {start: None}
    queue = deque([start])
    while queue:
        key = queue.popleft()
        airborne, recording, facing, mask = key
        if mask == full and not airborne and not recording:
            plan = []
            while parent[key] is not None:
                key, step = parent[key]
                plan.append(step)
            return True, plan[::-1]
        for step, a, r, f, shot in _successors(world, airborne, recording, facing):
            m = mask
            if shot is not None:
                m |= sum(1 << i for i, g in enumerate(goals) if _meets(g, shot))
            new = (a, r, f, m)
            if new not in parent:
                parent[new] = (key, step)
                queue.append(new)
    return False, None
