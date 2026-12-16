# GAVEL camera drone: report

## 1. Status

- The whole pipeline runs: one sentence in, a checked flight out. All flights use the simulated dynamics of the x500
  drone. Every result here used the real language model, Qwen3.8-27B, run locally.
- In the final test (12 homes and 60 instructions that were never used during development), the drone gave the right
  answer in **227 of 240 runs (94.6%)**. Most of these are correct refusals:
  59 runs filmed what was asked, 7 had nothing the drone can film, and in 161 a view was blocked by walls or furniture.
- The language model only reads the sentence. A graph search makes the plan.
- Ground truth is used to score runs and is never shown to the drone.
- The person is a downloaded model (Microsoft Rocketbox, MIT licence) with ten activities: standing, waving, dancing,
  cheering, clapping, stretching, phoning, talking, sitting, and sitting with a raised hand.

## 2. Demo videos

Ten videos in `outputs/demos/`, one per activity, listed in `outputs/demos/README.md`. They were not chosen by hand.
[scripts/pick_demos.py](scripts/pick_demos.py) takes the first run of the final test that filmed at least two shots as
asked, for each activity. Six come from held-out 2. For dancing and waving on a
seat the run comes from held-out 1, and for stretching and sitting from the development test, because the tests before them
had no such run. All ten were flown again for the video, and all ten succeeded.

The drone drawn in the videos is the SILIHEART-NEX.F CAD model. It is drawn at the size of the x500, about 6 times its
real size, because at 12 cm it is a speck in the room. The flight is the x500's in either case.

## 3. Results

### 3.1 The tests

| Test | Homes | Instructions | Where the person is |
|---|---|---|---|
| Development | 7, used while building | the guide's 12 | an open spot, or a seat |
| Held-out 1 | 12 new | 60 new | random spots and activities |
| Held-out 2 (final) | 12 more | 60 more | random spots and activities |

The homes of the held-out tests were drawn at random, and the instructions were written by a separate AI agent that did
not see the reading prompt. Held-out 1 showed two general weaknesses in the reading and one in the dolly zoom. After these
were fixed the code was frozen, and held-out 2 was run once.

Each run gets the first category that applies:

| Category | Meaning |
|---|---|
| Filmed | Every requested shot was filmed, in order, and passed its checks |
| Reported | Part of the request is beyond the drone. It said so and filmed the rest, if there was any |
| Refused | Read correctly, but a view is blocked here. It said which, and named the closest possible one |
| Misread | The shots it read differ from the ground truth |
| Poor shot | A shot failed its checks |

The first three are right answers.

### 3.2 Whole pipeline

| Test | Runs | Filmed | Reported | Refused | Misread | Poor shot | Stopped in flight | Right |
|---|---|---|---|---|---|---|---|---|
| Development | 744 | 678 | 0 | 64 | 0 | 2 | 0 | 99.7% |
| Held-out 1 | 310 | 84 | 13 | 168 | 44 | 1 | 0 | 85.5% |
| **Held-out 2** | 240 | 41 | 25 | 161 | 12 | 1 | 0 | **94.6%** |

- The development and held-out 1 rows ran on commit 7b54db8, held-out 2 on 29b1714. The full tables, by activity, home
  and spot, are in [docs/results](docs/results).
- The dolly zoom was corrected after the first two rows. On the final code, the development dolly zoom was flown again at
  all 62 spots and passed at all of them. The held-out 1 shot that failed still fails its check, but for another reason:
  the zoom now matches the distance within 2.5%, and the person crouches while cheering (open problem 4).
- Cases without a usable spot were not run: 96 in development (no seat fits), 50 in held-out 1 and 120 in held-out 2
  (no seat fits, or no place for the landing pad). One of the 12 homes of held-out 2 had no usable spot at all.

### 3.3 Reading alone

| Instructions | Read correctly |
|---|---|
| Held-out 1, with the prompt from before that set existed | 52 of 60 |
| **Held-out 2, with the final prompt** | **57 of 60 (95%)** |
| All development sentences, with the final prompt | 108 of 110 |

### 3.4 What is left in held-out 2

| Runs | What happened | Assessment |
|---|---|---|
| 5 | "Three, rise, eye level to high angle", after a push-in to a close-up, was read as a *close* rise | Detail carried over from the shot before. 3 of the 5 still filmed what was asked |
| 4 | "Keep up with me while I walk the plates over" was reported as impossible, but also listed as a second still clip | One shot too many |
| 3 | "Arc round till you're side-on, left or right, your call" was read as an arc to the right that may end on either side | The goal format cannot say "either direction". The format needs the fix, not the model |
| 1 | A rise ending above the person's head failed the shot-size check | The footage is right. The check expects the top of the head straight above the neck, and this person bows their head over a phone |

No run crashed, no flight was stopped, and every plan passed the independent verifier.

In development the 2 poor shots are "Capture me from behind" for a seated person. From medium distance the whole seated
body fits in the picture, so it fails the rule that a waist-up shot cuts the legs.

### 3.5 Why so many requests are refused

The drone keeps 0.45 m from everything, which is the size of the x500. At a random spot in a furnished home that leaves
about 11 of the 36 views free. The planner was asked about the same requests at the same spots for a drone that only
needs 0.20 m, without flying:

| | Free views (of 36) | Requests that are possible |
|---|---|---|
| Held-out 1, 0.45 m / 0.20 m | 11.8 / 18.0 | 37% / 61% |
| Held-out 2, 0.45 m / 0.20 m | 11.0 / 15.9 | 28% / 47% |

So the drone's size explains part of the refusals. The rest are views inside walls or furniture, or behind them.
Development has few refusals because its spots are open on purpose.

### 3.6 Flight

| | Development | Held-out 1 | Held-out 2 |
|---|---|---|---|
| Flights | 680 | 111 | 66 |
| Largest distance from the planned path | 0.107 m | 0.115 m | 0.120 m |
| Largest tilt | 8.9° | 9.1° | 10.2° |
| Closest to furniture | 0.38 m | 0.41 m | 0.40 m |
| Closest to the moving body | 0.48 m | 0.50 m | 0.48 m |

Distances are from the drone's centre. No flight was stopped by the safety monitor.

## 4. Deviations from the guide

**Planning**

- The guide lets the language model write the plan, then verifies and repairs it. Here it only lists the shots, and a
  search over the graph world model plans. The search covers the whole graph, so it finds a plan whenever one exists.
  The repair and feedback loop is gone, and with it the part of milestone M5 that asks for a repair in the logs.
- A goal is an ordered list of shots, each with a view and, for movements, a start. In the guide it is an unordered set
  of facts. [docs/goal_format.md](docs/goal_format.md) defines the format.
- A movement can span several steps, such as a push-in from far to close, and is flown as one smooth movement.

**Flight**

- MPPI follows the offline reference of each action and sends setpoints to the RAPTOR position controller. The guide
  sends the reference directly, which lagged by up to 0.65 m on the M4 plan.
- Every movement is slowed until its reference acceleration stays within 1 m/s². Paths through the room stop at corners.
- Free views keep 0.45 m from everything the person's body reaches during the whole activity.
- The dolly zoom takes the camera's pitch into account, so the person keeps their size from high and low views too.

**Checks**

- Shot size is measured on the whole body, projected into the picture. Furniture may hide the legs. The guide measures
  the visible part.
- The dolly zoom check also compares the lens with the distance, so that a plain move back does not pass.
- The safety monitor also watches the distance to the moving body.

**Scenes**

- The main scene is ProcTHOR-Train-72. ProcTHOR-Train-1 has no room for a medium orbit. HSSD apartments were added.
- Besides the guide's open and near-wall spots there are random spots and seats.

**Numbers.** All are in [configs/default.yaml](configs/default.yaml). Those that are not the guide's say so.

The measurements behind the simulator details (field of view, clearance probes, CPU dynamics, package versions) are in
this file's older version, at commit cc4d036.

## 5. Open problems

1. **Many requests are impossible at random spots**, as section 3.5 shows. The views are fixed at 1, 2 and 3 m, four sides and
   three heights. Views in between, or a smaller drone, would open more rooms.
2. **No landing pad or seat fits in many places.** A third of the held-out 2 cases could not be set up: 60 had no free
   floor for the pad, and for 60 no seat fits the one seated pose (seat height about 43 cm, with a backrest).
3. **Arcs cannot be requested with a free direction** (section 3.4).
4. **The size checks mistake the person's own movement for a camera error.** In both held-out failures the footage is
   right: one person bows their head over a phone, the other crouches while cheering during a dolly zoom. The checks
   should measure the camera alone, with the person in a fixed pose. They were left as they are because the final test
   had already run. Medium shots of a seated person need their own size rule (section 3.4).
5. **The drone knows the room and the person from the simulator.** Nothing is sensed on board. There is one person, who
   does not walk around.
6. **A real 12 cm drone has not been simulated.** It would need its own mass, motors and controller. The clearance study
   in section 3.5 covers its size only.
7. **No person has checked the ground truth yet.** AI agents wrote the held-out instructions and their correct
   readings. They are in `configs/*instructions.yaml`, and a correction only needs a new score, not new flights.

## 6. How to rerun

```bash
source env.sh
bash scripts/llm_server.sh start

# one run; --save-video adds the videos
python -m camdrone.run --instruction "Record a video orbiting me." --scene ProcTHOR-Train-72 --placement open \
    --activity dance --save-video

# a test, and its score in outputs/eval/<name>/summary.md; one process per GPU with --shard 0/4 ... 3/4
python -m camdrone.eval --test configs/heldout2.yaml
python -m camdrone.score outputs/eval/heldout2
python -m camdrone.eval --test configs/reading_heldout2.yaml --reading-only

# how many requests a smaller drone could film (section 3.5)
python scripts/clearance_study.py configs/heldout2.yaml 0.20

# the demo videos and the project page
python scripts/pick_demos.py outputs/eval/heldout2 outputs/eval/heldout outputs/eval/suite
python -m camdrone.demos
python page/build.py

python -m pytest tests
bash scripts/llm_server.sh stop
```
