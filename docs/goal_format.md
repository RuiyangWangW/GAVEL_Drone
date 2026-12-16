# Goal format: what an instruction means

The drone films one person indoors. An instruction becomes an ordered list of shots, plus the parts of the
request the drone cannot do. The ground truth of every test instruction is written in this format.

## Shots

| Shot | What the drone does | Typical words |
|---|---|---|
| `photo` | One still picture | picture, photo, snapshot, portrait, shot (with no sign of video) |
| `hold` | A short video from one place | video, clip, film, record, with no camera movement named |
| `orbit` | A video of one full circle around the person, back to where it started | orbit, circle, go all the way around |
| `dollyzoom` | A video backing away while zooming in, so the person keeps the same size | dolly zoom, vertigo effect |
| `pushin` / `pullout` | A video moving towards / away from the person | push in, move closer / pull back, back away |
| `arcleft` / `arcright` | A video moving part of the way around the person, always facing them | arc, swing, curve around |
| `rise` / `lower` | A video moving straight up / down | rise, climb / lower, descend, sink |

`arcright` goes from the person's front to their left, then their back, then their right, then their front again
(the camera moves to its own right). `arcleft` goes the other way: front, right, back, left, front.

## Views

A view has three attributes. Left and right are the person's own.

| Attribute | Values | Words |
|---|---|---|
| `dist` | `close` | close-up, tight, head and shoulders, face |
| | `medium` | waist-up, medium shot |
| | `far` | full body, head to toe, wide, from far away |
| `side` | `front`, `left`, `right`, `back` | from the front, from my left, from my right, from behind |
| `level` | `low` (0.6 m), `eye` (1.5 m), `high` (2.2 m) | low angle, from below / eye level / from above, high angle, overhead |

## A shot entry

- `shot`: one of the names above.
- `view`: where the shot is taken. For a moving shot, where the movement **ends**.
- `start`: only for moving shots, where the movement **starts**. It only matters for what the movement changes
  (`dist` for a push-in, pull-out or dolly zoom, `side` for an arc, `level` for a rise or lower). Everything else stays
  the same during the shot and belongs in `view`: "push in from the front" is `view: {side: front}`.
- For a dolly zoom, `dist` in `view` is the size of the person in the picture, which stays the same throughout.
- Only attributes the instruction states or clearly implies are given. The rest stay open, and the drone chooses.
- An attribute can have several allowed values: "from the side" is `side: [left, right]`.
- A moving shot can be longer than one step: "pull back from a close-up to a wide shot" is one `pullout` with
  `start: {dist: close}`, `view: {dist: far}`.

## Rules

- Shots are listed in the order they must be filmed, which is not always the order of the words ("before you take a
  photo, orbit me" is orbit, then photo).
- Every requested shot has its own entry: three photos are three entries, even if they are alike.
- Getting into position is not a shot: "go behind me and take a photo" is one photo from the back. Neither are
  starting and stopping the camera, taking off and landing; the drone does them anyway.
- A movement that is itself to be filmed is a moving shot: "film me while you go up" is `rise`. A movement that
  only leads up to a photo, with no sign of video, is getting into position.
- An arc between two sides takes the shorter way round. Between opposite sides with no direction given, both ways are
  accepted readings.
- A view carries over to the next shot only when the instruction says so ("same", "from there").
- A photo asked for during a recording is one of the things the drone cannot do; it is not listed as a shot.
- With no sign of video and no camera movement, the shot is a photo.

## What the drone cannot do

It cannot take a photo while recording, follow a person who walks, film other people, objects or rooms, change the
speed or length of a shot, zoom without moving (except the dolly zoom), use sound, light or filters, or talk. Such
parts are listed as `unsupported`, in the instruction's own words. The shots that can still be done are listed as
usual. Politeness, reasons and small talk are neither shots nor unsupported.

## Ground truth files

```yaml
instructions:
  - text: Back away from a close-up to a wide shot while filming, then snap me from the side.
    truth:                      # accepted readings; one, unless the sentence is really ambiguous
      - - {shot: pullout, start: {dist: close}, view: {dist: far}}
        - {shot: photo, view: {side: [left, right]}}
  - text: Take a full-body photo and then follow me to the kitchen.
    truth:
      - - {shot: photo, view: {dist: far}}
    unsupported: true           # some part cannot be done; truth holds the rest (- [] when nothing is left)
```
