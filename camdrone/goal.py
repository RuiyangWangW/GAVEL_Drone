"""Instruction -> goal: the LLM splits the sentence into an ordered list of shots (docs/goal_format.md) and the
parts the drone cannot do. This is the only thing the LLM does."""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from .primitives import MOVES, SHOTS
from .world import DISTS, LEVELS, SIDES, GoalFact, goals_from_dicts


@dataclass
class Goal:
    shots: list[GoalFact]
    unsupported: list[str] = field(default_factory=list)     # parts of the request the drone cannot do
    words: list[str] = field(default_factory=list)           # the words of the instruction behind each shot
    llm_calls: int = 0

    def to_dict(self) -> dict:
        return {"shots": [{**g.to_dict(), "words": w} for g, w in zip(self.shots, self.words)],
                "unsupported": self.unsupported}


def goal_schema(persons: list[str]) -> dict:
    allowed = lambda values: {"type": "array", "items": {"type": "string", "enum": list(values)}, "minItems": 1}
    view = {"type": "object", "additionalProperties": False,
            "properties": {"dist": allowed(DISTS), "side": allowed(SIDES), "level": allowed(LEVELS)}}
    shot = {"type": "object", "additionalProperties": False, "required": ["words", "person", "shot", "start", "view"],
            "properties": {"words": {"type": "string"}, "person": {"type": "string", "enum": list(persons)},
                           "shot": {"type": "string", "enum": list(SHOTS)}, "start": view, "view": view}}
    return {"type": "object", "additionalProperties": False, "required": ["shots", "unsupported"],
            "properties": {"shots": {"type": "array", "items": shot},
                           "unsupported": {"type": "array", "items": {"type": "string"}}}}


GOAL_SYSTEM = """You turn what a person says to a camera drone into the list of shots the drone must film. The drone is indoors and films one person at a time, always facing them.

Shots:
- photo: one still picture (picture, photo, snapshot, portrait, shot; none of these words says anything about the distance). Also the default when nothing hints at video and no camera movement is asked for.
- hold: a short video from one place. Any request to film, record or make a video or clip that names no camera movement.
- orbit: a video of one full circle around the person.
- dollyzoom: a video backing away while zooming in, so the person keeps the same size.
- pushin, pullout: a video moving towards the person, or away from them.
- arcleft, arcright: a video moving part of the way around the person. arcright goes front -> left -> back -> right -> front (sides of the person), arcleft goes front -> right -> back -> left -> front.
- rise, lower: a video moving straight up, or straight down.

A view says where the drone is. Left and right are the person's own.
- dist: close (close-up, tight, face, head and shoulders), medium (waist up), far (full body, head to toe, wide, from far away).
- side: front, left, right, back.
- level: low (low angle, from below), eye (eye level), high (from above, high angle, overhead).

For each shot give, in this order:
- words: the words of the instruction that ask for this shot, copied.
- person: who is filmed. The persons here are: {persons}. "Me" is {first}.
- shot: one of the names above.
- start: for a moving shot, the view where the movement starts, if the instruction says so. Empty for photo, hold and orbit.
- view: the view of the shot; for a moving shot, the view where the movement ends. What the movement does not change (the side during a push-in, the distance during an arc) also goes here. For a dollyzoom, dist is the size of the person in the picture, which stays the same.

Rules:
- Give only view attributes that the instruction states or clearly implies. Leave out the others; never guess them.
- An attribute is a list of allowed values. Usually it holds one; "from the side" allows left and right.
- List the shots in the order they must be filmed. This can differ from the order of the words.
- Every requested shot gets its own entry, also when several are alike: "two photos" is two entries.
- Do not add shots that were not asked for. Starting and stopping the camera, taking off, landing, and getting into position are done by the drone anyway; they are neither shots nor unsupported: "go behind me and take a photo" is only a photo from the back.
- A request for a picture is always a photo. A movement that only leads up to a photo, with nothing about video, is getting into position.
- An arc between two sides takes the shorter way round.
- A view holds for the next shot only when the instruction says so ("same", "from there").

The drone cannot: take a photo while it records (such a photo is not listed as a shot), follow a person who walks, film other people, objects or rooms, choose how fast or how long a shot is (words such as "slowly" or "for ten seconds"), zoom without moving (except dollyzoom), use sound, light or filters, or talk. Copy the words that ask for such things into "unsupported" and still list the shots that can be done. If nothing is impossible, "unsupported" is empty. Greetings, reasons, and what the person is doing themselves are neither shots nor unsupported.

Reply with JSON only."""

_P = "person_1"
GOAL_EXAMPLES = [
    ("Grab a waist-up shot of me from my right.",
     {"shots": [{"words": "a waist-up shot of me from my right", "person": _P, "shot": "photo", "start": {},
                 "view": {"dist": ["medium"], "side": ["right"]}}], "unsupported": []}),
    ("I'm cooking! Climb from down low until you look down on me, and keep the camera rolling.",
     {"shots": [{"words": "Climb from down low until you look down on me, and keep the camera rolling", "person": _P,
                 "shot": "rise", "start": {"level": ["low"]}, "view": {"level": ["high"]}}], "unsupported": []}),
    ("Before you film me backing off, get two pictures from either side, then chase me down the hall.",
     {"shots": [{"words": "two pictures from either side", "person": _P, "shot": "photo", "start": {},
                 "view": {"side": ["left", "right"]}},
                {"words": "two pictures from either side", "person": _P, "shot": "photo", "start": {},
                 "view": {"side": ["left", "right"]}},
                {"words": "film me backing off", "person": _P, "shot": "pullout", "start": {}, "view": {}}],
      "unsupported": ["chase me down the hall"]}),
    ("Swing round from my back to my left side on video, ending with my whole body in the frame.",
     {"shots": [{"words": "Swing round from my back to my left side on video, ending with my whole body in the frame",
                 "person": _P, "shot": "arcleft", "start": {"side": ["back"]}, "view": {"dist": ["far"], "side": ["left"]}}],
      "unsupported": []}),
]


def goal_messages(instruction: str, persons: list[str]) -> list[dict]:
    messages = [{"role": "system", "content": GOAL_SYSTEM.format(persons=", ".join(persons), first=persons[0])}]
    for text, reply in GOAL_EXAMPLES:
        messages += [{"role": "user", "content": f"Instruction: {text}"}, {"role": "assistant", "content": json.dumps(reply)}]
    return messages + [{"role": "user", "content": f"Instruction: {instruction}"}]


def parse(reply: str, persons: list[str]) -> Goal:
    import jsonschema
    data = json.loads(reply)
    jsonschema.validate(data, goal_schema(persons))
    moving = {p.lower() for p in MOVES} | {"dollyzoom"}
    shots = [{**s, "start": s["start"] if s["shot"] in moving else {}} for s in data["shots"]]
    return Goal(goals_from_dicts(shots), data["unsupported"], [s["words"] for s in shots])


def extract(instruction: str, persons: list[str], llm) -> Goal:
    """One LLM call with structured output. A reply that does not parse ends the run with an error."""
    goal = parse(llm.chat_json("goal", goal_messages(instruction, persons), goal_schema(persons), "goal"), persons)
    goal.llm_calls = 1
    return goal
