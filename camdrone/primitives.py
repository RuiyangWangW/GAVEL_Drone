"""The 15 primitives: preconditions and effects on the graph state.

f(G, a) = eff_a(G) if pre_a(G) holds, failure otherwise.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

from .world import SIDES, Capture, State, View, World

FLIGHT = ("TAKEOFF", "LAND", "NAVIGATETO", "STARTRECORDING", "STOPRECORDING")
CAPTURE = ("TAKEPHOTO", "HOLD", "ORBIT", "DOLLYZOOM")
MOVES = ("PUSHIN", "PULLOUT", "ARCLEFT", "ARCRIGHT", "RISE", "LOWER")   # mode "any"
PRIMITIVES = FLIGHT + CAPTURE + MOVES
WITH_PERSON = ("NAVIGATETO",) + CAPTURE + MOVES
SHOT_OF = {"TAKEPHOTO": "photo", **{p: p.lower() for p in CAPTURE[1:] + MOVES}}
SHOTS = tuple(SHOT_OF.values())     # photo, hold, orbit, dollyzoom, pushin, pullout, arcleft, arcright, rise, lower
MOVE_SHOTS = tuple(p.lower() for p in MOVES)
PRIMITIVE_OF_SHOT = {v: k for k, v in SHOT_OF.items()}

@dataclass
class Violation:
    kind: str          # needs_airborne, needs_facing, needs_recording, needs_not_recording, redundant,
                       # no_home, lattice_end, blocked_cell, blocked_segment, malformed
    message: str
    data: dict = field(default_factory=dict)


def _move_target(name: str, view: View) -> View | None:
    if name in ("PUSHIN",):
        return view.dist_step(-1)
    if name in ("PULLOUT", "DOLLYZOOM"):
        return view.dist_step(+1)
    if name == "ARCLEFT":
        return view.side_step(-1)
    if name == "ARCRIGHT":
        return view.side_step(+1)
    if name == "RISE":
        return view.level_step(+1)
    if name == "LOWER":
        return view.level_step(-1)
    raise ValueError(name)


_LATTICE_END = {
    "PUSHIN": ("dist", "close", "dist is already close, the nearest allowed"),
    "PULLOUT": ("dist", "far", "dist is already far, the farthest"),
    "DOLLYZOOM": ("dist", "far", "dist is already far, the farthest"),
    "RISE": ("level", "high", "level is already high, the highest"),
    "LOWER": ("level", "low", "level is already low, the lowest"),
}


def _blocked(world: World, person: str, name: str, a: View, b: View) -> Violation | None:
    """clear(p, a, b) with a message naming the blocked cell or segment. clear needs both cells free."""
    if world.is_clear(person, a, b) and world.is_free(person, a) and world.is_free(person, b):
        return None
    if not world.is_free(person, b):
        return Violation("blocked_cell", f"{name} from {a} is blocked: the cell {b} is not free",
                         {"from": a.key(), "to": b.key(), "cell": b.key()})
    return Violation("blocked_segment", f"{name} from {a} is blocked: the path from {a} to {b} is blocked by an obstacle",
                     {"from": a.key(), "to": b.key()})


def check(state: State, step: dict, world: World) -> Violation | None:
    """First violated precondition of `step` in `state`, or None."""
    name = step["primitive"]
    person = step.get("arg")
    if name == "TAKEOFF":
        return Violation("redundant", "TAKEOFF while already airborne") if state.airborne else None
    if name == "LAND":
        return None if state.airborne else Violation("redundant", "LAND while not airborne")
    if name == "STARTRECORDING":
        return Violation("redundant", "STARTRECORDING while already recording") if state.recording else None
    if name == "STOPRECORDING":
        return None if state.recording else Violation("redundant", "STOPRECORDING while not recording")
    if not state.airborne:
        return Violation("needs_airborne", f"{name} needs the drone airborne, but it is landed")
    if name == "NAVIGATETO":
        if world.home(person) is None:
            return Violation("no_home", f"NAVIGATETO({person}) is impossible: no free view cell exists around {person}")
        return None
    # capture and move primitives
    if state.facing is None or state.facing[0] != person:
        return Violation("needs_facing", f"{name}({person}) needs the drone facing {person}, but it is not")
    view = state.facing[1]
    if name == "TAKEPHOTO":
        return Violation("needs_not_recording", "TAKEPHOTO needs recording off, but recording is on") if state.recording else None
    if name in ("HOLD", "ORBIT", "DOLLYZOOM") and not state.recording:
        return Violation("needs_recording", f"{name} needs recording on, but recording is off")
    if name == "HOLD":
        return None
    if name == "ORBIT":
        for k in range(len(SIDES)):
            a = view.side_step(k)
            b = view.side_step(k + 1)
            v = _blocked(world, person, "ORBIT", a, b)
            if v is not None:
                where = f"the cell {b} is not free" if v.kind == "blocked_cell" else f"the arc from {a} to {b} is blocked by an obstacle"
                return Violation(v.kind, f"ORBIT at dist {view.dist}, level {view.level} is blocked: {where}", v.data)
        return None
    if name in _LATTICE_END:
        attr, end, words = _LATTICE_END[name]
        if getattr(view, attr) == end:
            return Violation("lattice_end", f"{name} from {view} is impossible: {words}", {"view": view.key()})
    target = _move_target(name, view)
    return _blocked(world, person, name, view, target)


def apply(state: State, step: dict, world: World) -> State:
    """Effects of `step`; the caller has checked its preconditions."""
    name = step["primitive"]
    person = step.get("arg")
    moved = replace(state, motion=None)       # any step other than the same recorded movement ends it
    if name == "TAKEOFF":
        return replace(moved, airborne=True)
    if name == "LAND":
        return replace(moved, airborne=False, facing=None)
    if name == "STARTRECORDING":
        return replace(moved, recording=True)
    if name == "STOPRECORDING":
        return replace(moved, recording=False)
    if name == "NAVIGATETO":
        return replace(moved, facing=(person, world.home(person)))
    view = state.facing[1]
    if name in ("TAKEPHOTO", "HOLD", "ORBIT"):
        return replace(moved, captured=state.captured + (Capture(person, SHOT_OF[name], view, view),))
    new = _move_target(name, view)
    moved = replace(moved, facing=(person, new))
    if not state.recording:
        return moved
    shot = Capture(person, SHOT_OF[name], view, new, joined=state.motion == name)
    return replace(moved, captured=state.captured + (shot,), motion=name if name in MOVES else None)


def end_view(state: State, step: dict, world: World) -> View | None:
    """View after `step` (for trajectories); None when the drone faces no one afterwards."""
    after = apply(state, step, world)
    return after.view()
