"""Instruction -> goal facts: LLM extraction with a rule-based fallback.

The rule-based extractor is keyword matching over the guide's two cue tables (medium and shot; view
words). It also serves the mock-planner path and the unit tests.
"""
from __future__ import annotations

import json
import re

from .primitives import SHOTS
from .world import DISTS, LEVELS, SIDES, GoalFact, goals_from_dict, goals_to_dict

# --- cue tables ---------------------------------------------------------------------------------
PHOTO_CUES = r"\b(?:pictures?|photos?|photographs?|snapshots?|portraits?)\b"
VIDEO_CUES = r"\b(?:videos?|clips?|film\w*|record\w*)\b"
MOTION_CUES = [   # (pattern, shot); a named motion decides the shot, with or without "video"
    (r"\bdolly[\s-]?zoom\w*", "dollyzoom"),
    (r"\borbit\w*|\bcircl\w*\s+around\b", "orbit"),
    (r"\bpush\w*\s+in\b|\bmov\w*\s+closer\b", "pushin"),
    (r"\bpull\w*\s+back\b|\bmov\w*\s+away\b", "pullout"),
    (r"\barc\w*\s+(?:to\s+)?(?:(?:the|my)\s+)?left\b", "arcleft"),
    (r"\barc\w*\s+(?:to\s+)?(?:(?:the|my)\s+)?right\b", "arcright"),
    (r"\bris(?:e|es|ing)\b", "rise"),
    (r"\blower(?:s|ing)?\b|\bdescend\w*", "lower"),
]
VIEW_CUES = [     # (pattern, attribute, value); "left"/"right" are the person's own
    (r"\bclose[\s-]?ups?\b", "dist", "close"),
    (r"\bwaist[\s-]?up\b|\bmedium[\s-]?shot\b", "dist", "medium"),
    (r"\bfull[\s-]?body\b", "dist", "far"),
    (r"\bfrom\s+(?:the\s+)?front\b", "side", "front"),
    (r"\bfrom\s+my\s+left\b", "side", "left"),
    (r"\bfrom\s+my\s+right\b", "side", "right"),
    (r"\bfrom\s+behind\b", "side", "back"),
    (r"\blow[\s-]?angle\b", "level", "low"),
    (r"\beye[\s-]?level\b", "level", "eye"),
    (r"\babove\b|\bhigh[\s-]?angle\b", "level", "high"),
]
# Clause boundaries. A piece with no medium or motion cue is not a shot of its own: its view words join
# the neighbouring shot, so splitting generously is safe.
CLAUSE_SPLIT = (r"\s*(?:,?\s*\band\s+then\b|,?\s*\bthen\b|;|\.\s+|,|\bfollowed\s+by\b|\bafter\s+that\b|\bnext\b"
                r"|\band\b(?=\s+(?:take|get|record|film|capture|shoot|snap|grab|make|photograph|orbit|circle|push|"
                r"pull|move|arc|rise|lower|descend|dolly|hold|a|an)\b))\s*")


def _shot(text: str) -> str | None:
    """The shot a clause asks for, or None when it has no medium or motion cue."""
    photo = re.search(PHOTO_CUES, text)
    video = re.search(VIDEO_CUES, text)
    motion, first = None, None
    for pattern, shot in MOTION_CUES:
        m = re.search(pattern, text)
        if m and (first is None or m.start() < first):
            motion, first = shot, m.start()
    if photo and not video:
        return "photo"          # the word choice decides: "photo" is never turned into a recorded move
    if motion:
        return motion
    if video:
        return "hold"
    return None


def _view(text: str) -> dict:
    for pattern, _ in MOTION_CUES[4:6]:      # "arc to my right" names a motion, not a side
        text = re.sub(pattern, " ", text)
    view = {}
    for pattern, attr, value in VIEW_CUES:
        if attr not in view and re.search(pattern, text):
            view[attr] = value
    return view


def rule_based(instruction: str, persons: list[str]) -> list[GoalFact]:
    person = persons[0]         # one person: "me" and "the person" resolve to person_1
    pieces = [c.lower() for c in re.split(CLAUSE_SPLIT, instruction.strip(), flags=re.IGNORECASE) if c and c.strip(" .")]
    shots: list[list] = []      # [shot, view]
    pending: dict = {}          # view words seen before the first shot
    for piece in pieces:
        shot, view = _shot(piece), _view(piece)
        if shot is None:
            target = shots[-1][1] if shots else pending
            for k, v in view.items():
                target.setdefault(k, v)
            continue
        for k, v in pending.items():
            view.setdefault(k, v)
        pending = {}
        shots.append([shot, view])
    if not shots:
        shots = [["photo", pending]]    # neither a medium nor a motion: photo
    return [GoalFact.make(person, shot, view) for shot, view in shots]


# --- LLM extraction ------------------------------------------------------------------------------
def goal_schema(persons: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "goals": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "properties": {
                        "person": {"type": "string", "enum": list(persons)},
                        "shot": {"type": "string", "enum": list(SHOTS)},
                        "view": {
                            "type": "object",
                            "properties": {
                                "dist": {"type": "string", "enum": list(DISTS)},
                                "side": {"type": "string", "enum": list(SIDES)},
                                "level": {"type": "string", "enum": list(LEVELS)},
                            },
                            "additionalProperties": False,
                        },
                    },
                    "required": ["person", "shot", "view"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["goals"],
        "additionalProperties": False,
    }


GOAL_SYSTEM = """You turn an instruction for a camera drone into goal facts. Each goal fact asks for one shot of one person.

Medium and shot:
| Cue in the instruction | Goal shot |
| "picture", "photo", "snapshot", "portrait" | photo |
| "video", "clip", "film", "record", with no motion named | hold |
| A named motion, with or without the word "video" | that motion: "orbit" or "circle around" gives orbit; "push in" or "move closer" gives pushin; "pull back" or "move away" gives pullout; "dolly zoom" gives dollyzoom; "rise" gives rise; "lower" or "descend" gives lower; "arc left" and "arc right" give arcleft and arcright |
| Neither a medium nor a motion | photo |

View words:
| Words | Attribute |
| close-up, waist-up or medium shot, full-body | dist = close, medium, far |
| from the front, from my left, from my right, from behind | side = front, left, right, back |
| low angle, eye level, from above or high angle | level = low, eye, high |

Rules:
- Attributes the instruction does not mention stay unspecified: leave them out of "view".
- "Left" and "right" in view words are the person's own left and right. The direction in "arc left"/"arc right" is a motion, not a side.
- One goal fact per requested shot, in the order the instruction asks for them. View words belong to the shot they describe.
- The persons in the scene are: {persons}. With one person, "me" and "the person" both mean {first}.

Reply with JSON only, matching this JSON schema:
{schema}"""

GOAL_EXAMPLES = [
    ("Grab a waist-up shot of me from my right.",
     {"goals": [{"person": "person_1", "shot": "photo", "view": {"dist": "medium", "side": "right"}}]}),
    ("Film me while you pull back, from a low angle.",
     {"goals": [{"person": "person_1", "shot": "pullout", "view": {"level": "low"}}]}),
    ("Take a snapshot of me from above, then record a clip of me.",
     {"goals": [{"person": "person_1", "shot": "photo", "view": {"level": "high"}},
                {"person": "person_1", "shot": "hold", "view": {}}]}),
]


def goal_messages(instruction: str, persons: list[str]) -> list[dict]:
    messages = [{"role": "system", "content": GOAL_SYSTEM.format(persons=", ".join(persons), first=persons[0],
                                                                    schema=json.dumps(goal_schema(persons)))}]
    for text, reply in GOAL_EXAMPLES:
        messages.append({"role": "user", "content": f"Instruction: {text}"})
        messages.append({"role": "assistant", "content": json.dumps(reply)})
    messages.append({"role": "user", "content": f"Instruction: {instruction}"})
    return messages


def _validate(reply: str, schema: dict) -> tuple[list[GoalFact] | None, str | None]:
    import jsonschema
    try:
        data = json.loads(reply)
        jsonschema.validate(data, schema)
        return goals_from_dict(data), None
    except (json.JSONDecodeError, jsonschema.ValidationError, ValueError, KeyError) as e:
        return None, f"{type(e).__name__}: {str(e).splitlines()[0]}"


def extract(instruction: str, persons: list[str], llm=None, retries: int = 1) -> tuple[list[GoalFact], dict]:
    """Goal facts and a record of how they were obtained."""
    if llm is None:
        return rule_based(instruction, persons), {"method": "rule_based", "llm_calls": 0}
    schema = goal_schema(persons)
    messages = goal_messages(instruction, persons)
    errors = []
    for attempt in range(1 + retries):
        try:
            reply = llm.chat_json("goal", messages, schema, "goal")
        except Exception as e:
            errors.append(f"call failed: {type(e).__name__}: {e}")
            continue
        goals, error = _validate(reply, schema)
        if goals is not None:
            return goals, {"method": "llm", "llm_calls": attempt + 1, "errors": errors}
        errors.append(error)
        messages = messages + [{"role": "assistant", "content": reply},
                               {"role": "user", "content": f"That reply does not match the schema: {error}. Reply again with valid JSON."}]
    return rule_based(instruction, persons), {"method": "rule_based_fallback", "llm_calls": 1 + retries, "errors": errors}


__all__ = ["extract", "rule_based", "goal_schema", "goals_to_dict"]
