"""An independent reference for the planner and the verifier: breadth-first search with the transition rules written a
second time, straight from the guide's primitive tables, on plain tuples. It shares no code with camdrone.primitives,
planner or verifier, and it lets the drone record anything, also movements nobody asked for."""
from collections import deque

DISTS, SIDES, LEVELS = ("close", "medium", "far"), ("front", "left", "back", "right"), ("low", "eye", "high")


def _moved(view, move):
    d, s, l = view
    if move in ("PUSHIN", "PULLOUT", "DOLLYZOOM"):
        i = DISTS.index(d) + (-1 if move == "PUSHIN" else 1)
        return (DISTS[i], s, l) if 0 <= i < 3 else None
    if move in ("ARCLEFT", "ARCRIGHT"):
        return (d, SIDES[(SIDES.index(s) + (1 if move == "ARCRIGHT" else -1)) % 4], l)
    i = LEVELS.index(l) + (1 if move == "RISE" else -1)
    return (d, s, LEVELS[i]) if 0 <= i < 3 else None


def successors(free, clear, home, airborne, recording, view):
    """(name, airborne, recording, view, shot or None); free: set of views, clear: set of frozensets of two views."""
    ok = lambda a, b: b is not None and a in free and b in free and frozenset((a, b)) in clear
    yield ("LAND", False, recording, None, None) if airborne else ("TAKEOFF", True, recording, view, None)
    yield ("STOPRECORDING" if recording else "STARTRECORDING", airborne, not recording, view, None)
    if airborne and home is not None:
        yield "NAVIGATETO", airborne, recording, home, None
    if not airborne or view is None:
        return
    if not recording:
        yield "TAKEPHOTO", airborne, recording, view, "photo"
    else:
        yield "HOLD", airborne, recording, view, "hold"
        if all(ok((view[0], s, view[2]), (view[0], SIDES[(i + 1) % 4], view[2])) for i, s in enumerate(SIDES)):
            yield "ORBIT", airborne, recording, view, "orbit"
        if ok(view, _moved(view, "DOLLYZOOM")):
            yield "DOLLYZOOM", airborne, recording, _moved(view, "DOLLYZOOM"), "dollyzoom"
    for m in ("PUSHIN", "PULLOUT", "ARCLEFT", "ARCRIGHT", "RISE", "LOWER"):
        n = _moved(view, m)
        if ok(view, n):
            yield m, airborne, recording, n, m.lower() if recording else None


def _fits(pattern, view):
    return all(dict(zip(("dist", "side", "level"), view))[k] in values for k, values in pattern.items())


def advance(goals, met, run, name, before, after, shot):
    """goals: [(shot, start pattern, end pattern)]; run: (shot, views passed) of the movement being recorded.
    Returns (met, run) after a step."""
    if shot is None:
        return met, None
    single = shot in ("photo", "hold", "orbit", "dollyzoom")
    views = (before,) if single or run is None or run[0] != shot else run[1] + (before,)
    if met < len(goals):
        want, start, end = goals[met]
        if want == shot and _fits(end, after) and any(_fits(start, v) for v in views):
            return met + 1, None if single else (shot, ())
    return met, None if single else (shot, views)


def reachable(free, clear, home, goals) -> bool:
    start = (False, False, None, 0, None)
    seen, queue = {start}, deque([start])
    while queue:
        airborne, recording, view, met, run = queue.popleft()
        if met == len(goals) and not airborne and not recording:
            return True
        for name, a, r, v, shot in successors(free, clear, home, airborne, recording, view):
            m, u = advance(goals, met, run, name, view, v, shot)
            if u is not None:
                u = (u[0], tuple(sorted(set(u[1]))))
            new = (a, r, v, m, u)
            if new not in seen:
                seen.add(new)
                queue.append(new)
    return False


def satisfied(free, clear, home, goals, names) -> bool:
    """Does this plan (primitive names) run, film the goals in order, and end landed with recording off?"""
    airborne, recording, view, met, run = False, False, None, 0, None
    for name in names:
        for n, a, r, v, shot in successors(free, clear, home, airborne, recording, view):
            if n == name:
                met, run = advance(goals, met, run, name, view, v, shot)
                airborne, recording, view = a, r, v
                break
        else:
            return False
    return met == len(goals) and not airborne and not recording
