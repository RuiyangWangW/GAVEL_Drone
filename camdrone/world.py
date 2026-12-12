"""Graph world model: view lattice, graph state, goal facts and world.json.

Pure Python: nothing here imports the simulator.
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field, replace
from pathlib import Path

DISTS = ("close", "medium", "far")
SIDES = ("front", "left", "back", "right")      # cyclic; ARCRIGHT is one step forward
LEVELS = ("low", "eye", "high")
ATTRIBUTES = ("dist", "side", "level")
VALUES = {"dist": DISTS, "side": SIDES, "level": LEVELS}


@dataclass(frozen=True, order=True)
class View:
    dist: str
    side: str
    level: str

    def __post_init__(self):
        if self.dist not in DISTS or self.side not in SIDES or self.level not in LEVELS:
            raise ValueError(f"invalid view ({self.dist}, {self.side}, {self.level})")

    def key(self) -> str:
        return f"{self.dist},{self.side},{self.level}"

    @staticmethod
    def parse(key: str) -> "View":
        dist, side, level = (part.strip() for part in key.split(","))
        return View(dist, side, level)

    def __str__(self) -> str:
        return f"({self.dist}, {self.side}, {self.level})"

    def as_dict(self) -> dict:
        return {"dist": self.dist, "side": self.side, "level": self.level}

    # One-step moves. Each returns None past the end of the lattice (side is cyclic).
    def dist_step(self, delta: int) -> "View | None":
        i = DISTS.index(self.dist) + delta
        return replace(self, dist=DISTS[i]) if 0 <= i < len(DISTS) else None

    def level_step(self, delta: int) -> "View | None":
        i = LEVELS.index(self.level) + delta
        return replace(self, level=LEVELS[i]) if 0 <= i < len(LEVELS) else None

    def side_step(self, delta: int) -> "View":
        return replace(self, side=SIDES[(SIDES.index(self.side) + delta) % len(SIDES)])


ALL_VIEWS = tuple(View(d, s, l) for d in DISTS for s in SIDES for l in LEVELS)


def neighbours(view: View) -> list[View]:
    """Views one step away in one attribute."""
    out = [view.dist_step(-1), view.dist_step(+1), view.side_step(-1), view.side_step(+1),
           view.level_step(-1), view.level_step(+1)]
    return [v for v in out if v is not None]


def pair_key(a: View, b: View) -> frozenset:
    return frozenset((a, b))


@dataclass(frozen=True)
class GoalFact:
    """captured(person, shot, view pattern); unspecified attributes are absent from `view`."""
    person: str
    shot: str
    view: tuple = ()          # sorted ((attribute, value), ...)

    @staticmethod
    def make(person: str, shot: str, view: dict | None = None) -> "GoalFact":
        view = {k: v for k, v in (view or {}).items() if v is not None}
        for k, v in view.items():
            if k not in VALUES or v not in VALUES[k]:
                raise ValueError(f"invalid view attribute {k}={v}")
        return GoalFact(person, shot, tuple(sorted(view.items())))

    def pattern(self) -> dict:
        return dict(self.view)

    def matches(self, person: str, shot: str, view: View) -> bool:
        if person != self.person or shot != self.shot:
            return False
        return all(getattr(view, k) == v for k, v in self.view)

    def met_by(self, captured) -> bool:
        return any(self.matches(p, s, v) for p, s, v in captured)

    def to_dict(self) -> dict:
        return {"person": self.person, "shot": self.shot, "view": self.pattern()}

    def __str__(self) -> str:
        pattern = ", ".join(f"{k}={v}" for k, v in self.view) or "any view"
        return f"captured({self.person}, {self.shot}, {pattern})"


def goals_from_dict(data: dict) -> list[GoalFact]:
    return [GoalFact.make(g["person"], g["shot"], g.get("view") or {}) for g in data["goals"]]


def goals_to_dict(goals: list[GoalFact]) -> dict:
    return {"goals": [g.to_dict() for g in goals]}


@dataclass(frozen=True)
class State:
    airborne: bool = False
    recording: bool = False
    facing: tuple | None = None          # (person, View)
    captured: frozenset = frozenset()    # {(person, shot, View)}

    def view(self) -> View | None:
        return self.facing[1] if self.facing else None

    def describe(self) -> str:
        facing = f"facing {self.facing[0]} at {self.facing[1]}" if self.facing else "not facing anyone"
        return (f"{'airborne' if self.airborne else 'landed'}, "
                f"{'recording' if self.recording else 'not recording'}, {facing}")

    def to_dict(self) -> dict:
        return {
            "airborne": self.airborne,
            "recording": self.recording,
            "facing": None if self.facing is None else {"person": self.facing[0], "view": self.facing[1].as_dict()},
            "captured": [{"person": p, "shot": s, "view": v.as_dict()} for p, s, v in sorted(self.captured)],
        }


INITIAL_STATE = State()


@dataclass
class Person:
    id: str
    room: str
    position: tuple                 # (x, y) of the person's vertical axis, world frame
    floor_z: float
    yaw: float                      # rad, direction the person faces
    height: float                   # m, top of the head above the floor (frame 0 of the activity)
    instance_range: tuple = (0, 0)  # [n0, n1) instance ids of the person in the scene
    activity: str = "stand"         # assets/person/<activity>.npz, played on the spot; "stand" is assets/human.glb
    z_offset: float = 0.0           # m, the body raised above the floor (seated on a seat lower than the pose's: < 0)
    free: dict = field(default_factory=dict)     # View -> bool, all 36 cells
    clear: set = field(default_factory=set)      # {frozenset({View, View})}
    home: View | None = None


@dataclass
class World:
    scene: str
    placement: str
    seed: int
    lattice: dict                   # dist_radius, side_azimuth_deg, level_height, aim_fraction, body_point_fraction
    start_pad: tuple                # (x, y, z) of the pad on the floor
    persons: dict                   # id -> Person
    rooms: list = field(default_factory=lambda: ["house"])
    room_connect: list = field(default_factory=list)
    extra: dict = field(default_factory=dict)   # scene-setup details not used by the symbolic half

    # --- affordances -------------------------------------------------------------------------
    def is_free(self, person: str, view: View) -> bool:
        return bool(self.persons[person].free.get(view, False))

    def is_clear(self, person: str, a: View, b: View) -> bool:
        return pair_key(a, b) in self.persons[person].clear

    def home(self, person: str) -> View | None:
        return self.persons[person].home

    # --- geometry (world frame, z up, metres) ------------------------------------------------
    def cell_position(self, person: str, view: View) -> tuple:
        p = self.persons[person]
        r = self.lattice["dist_radius"][view.dist]
        az = math.radians(self.lattice["side_azimuth_deg"][view.side])
        h = self.lattice["level_height"][view.level]
        return (p.position[0] + r * math.cos(p.yaw + az), p.position[1] + r * math.sin(p.yaw + az), p.floor_z + h)

    def aim_point(self, person: str, dist: str) -> tuple:
        p = self.persons[person]
        return (p.position[0], p.position[1], p.floor_z + self.lattice["aim_fraction"][dist] * p.height)

    def body_points(self, person: str) -> dict:
        p = self.persons[person]
        return {name: (p.position[0], p.position[1], p.floor_z + f * p.height)
                for name, f in self.lattice["body_point_fraction"].items()}

    # --- world.json --------------------------------------------------------------------------
    def to_dict(self) -> dict:
        persons = {}
        for pid, p in self.persons.items():
            persons[pid] = {
                "room": p.room,
                "position": list(p.position),
                "floor_z": p.floor_z,
                "yaw": p.yaw,
                "height": p.height,
                "instance_range": list(p.instance_range),
                "activity": p.activity,
                "z_offset": p.z_offset,
                "free": {v.key(): bool(p.free.get(v, False)) for v in ALL_VIEWS},
                "clear": sorted(sorted(v.key() for v in pair) for pair in p.clear),
                "home": p.home.key() if p.home else None,
            }
        return {
            "scene": self.scene,
            "placement": self.placement,
            "seed": self.seed,
            "rooms": list(self.rooms),
            "room_connect": list(self.room_connect),
            "start_pad": list(self.start_pad),
            "lattice": self.lattice,
            "persons": persons,
            "extra": self.extra,
        }

    @staticmethod
    def from_dict(data: dict) -> "World":
        persons = {}
        for pid, p in data["persons"].items():
            persons[pid] = Person(
                id=pid,
                room=p.get("room", "house"),
                position=tuple(p["position"]),
                floor_z=float(p["floor_z"]),
                yaw=float(p["yaw"]),
                height=float(p["height"]),
                instance_range=tuple(p.get("instance_range", (0, 0))),
                activity=p.get("activity", "stand"),
                z_offset=float(p.get("z_offset", 0.0)),
                free={View.parse(k): bool(v) for k, v in p["free"].items()},
                clear={pair_key(View.parse(a), View.parse(b)) for a, b in p["clear"]},
                home=View.parse(p["home"]) if p.get("home") else None,
            )
        return World(
            scene=data["scene"], placement=data["placement"], seed=int(data["seed"]),
            lattice=data["lattice"], start_pad=tuple(data["start_pad"]), persons=persons,
            rooms=list(data.get("rooms", ["house"])), room_connect=list(data.get("room_connect", [])),
            extra=data.get("extra", {}),
        )

    @staticmethod
    def load(path) -> "World":
        return World.from_dict(json.loads(Path(path).read_text()))

    def save(self, path) -> None:
        Path(path).write_text(json.dumps(self.to_dict(), indent=1))


def pick_home(free: dict) -> View | None:
    """home(p): (medium, front, eye) if free, otherwise the first free cell trying dist in the order
    medium, far, close; side in the order front, left, right, back; level in the order eye, high, low."""
    for d in ("medium", "far", "close"):
        for s in ("front", "left", "right", "back"):
            for l in ("eye", "high", "low"):
                if free.get(View(d, s, l), False):
                    return View(d, s, l)
    return None


def lattice_from_config(cfg: dict) -> dict:
    lat = cfg["lattice"]
    return {
        "dist_radius": dict(lat["dist_radius"]),
        "side_azimuth_deg": dict(lat["side_azimuth_deg"]),
        "level_height": dict(lat["level_height"]),
        "aim_fraction": dict(lat["aim_fraction"]),
        "body_point_fraction": dict(lat["body_point_fraction"]),
    }
