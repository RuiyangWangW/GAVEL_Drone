"""Writes the hand-made world.json fixtures used by the unit tests (no simulator involved).

world_open.json      every cell free and every one-step pair clear; home = (medium, front, eye)
world_left_wall.json a wall on the person's left: every cell on side "left" is blocked, so ARCRIGHT from
                     front, ARCLEFT from back and any ORBIT are blocked; home = (medium, front, eye)
"""
import json
from pathlib import Path

DISTS = ("close", "medium", "far")
SIDES = ("front", "left", "back", "right")
LEVELS = ("low", "eye", "high")
LATTICE = {
    "dist_radius": {"close": 1.0, "medium": 2.0, "far": 3.0},
    "side_azimuth_deg": {"front": 0, "left": 90, "back": 180, "right": 270},
    "level_height": {"low": 0.6, "eye": 1.5, "high": 2.2},
    "aim_fraction": {"close": 0.92, "medium": 0.72, "far": 0.5},
    "body_point_fraction": {"head": 0.92, "chest": 0.72, "hips": 0.53},
}


def key(d, s, l):
    return f"{d},{s},{l}"


def one_step_pairs():
    pairs = []
    for d in DISTS:
        for s in SIDES:
            for l in LEVELS:
                i, j, k = DISTS.index(d), SIDES.index(s), LEVELS.index(l)
                if i + 1 < len(DISTS):
                    pairs.append((key(d, s, l), key(DISTS[i + 1], s, l)))
                pairs.append((key(d, s, l), key(d, SIDES[(j + 1) % 4], l)))
                if k + 1 < len(LEVELS):
                    pairs.append((key(d, s, l), key(d, s, LEVELS[k + 1])))
    return pairs


def world(blocked_side=None):
    free = {key(d, s, l): s != blocked_side for d in DISTS for s in SIDES for l in LEVELS}
    clear = sorted(sorted(p) for p in one_step_pairs() if free[p[0]] and free[p[1]])
    return {
        "scene": "hand-made", "placement": "left_wall" if blocked_side else "open", "seed": 0,
        "rooms": ["house"], "room_connect": [],
        "start_pad": [4.0, 0.0, 0.0],
        "lattice": LATTICE,
        "persons": {"person_1": {
            "room": "house", "position": [0.0, 0.0], "floor_z": 0.0, "yaw": 0.0, "height": 1.7,
            "instance_range": [100, 101], "free": free, "clear": clear, "home": key("medium", "front", "eye"),
        }},
        "extra": {},
    }


if __name__ == "__main__":
    here = Path(__file__).parent
    (here / "world_open.json").write_text(json.dumps(world(), indent=1))
    (here / "world_left_wall.json").write_text(json.dumps(world("left"), indent=1))
