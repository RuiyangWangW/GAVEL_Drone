# Camera drone: final report

## 1. Status

- **Demo videos: `outputs/demos/`** (section 2). Ten flights across all seven scenes. The person dances,
  waves, cheers, claps, stretches, talks on the phone or with gestures, or sits on a sofa or an armchair, and
  the drone takes a different mix of videos and photos each time. `outputs/demos/README.md` lists them.
  - `outputs` links to `/mnt/check/ruiyangw/gavel_drone/outputs`.
- **Last milestone passed: M7.** Every milestone check was run. One clause failed: M5's "at least one
  model-derived repair". The real LLM never produced a plan that needed one: 0 repairs in about 2,100
  planning runs with Qwen3.8-27B. The rest of M5 passed, including LLM feedback.
- **Mode: dynamic.**
  - The x500 flies in hyperdrone's dynamics with RAPTOR position control, on the CPU.
  - MPPI tracks the offline reference of each primitive. You asked for this; the guide sends the reference
    to the controller directly.
  - The flight is steady since 15e0bb9 (you found it too aggressive). MPPI's setpoints now change smoothly,
    every reference move is slowed until its acceleration stays within 1 m/s², and grid paths stop at their
    corners. Across the 404 flights of the final suites the drone never tilted more than 9.1° (23.5°
    on the showcase plan before) and never strayed more than 0.118 m from its reference (0.342 m before).
    Section 3.2.
- **LLM: Qwen3.8-27B on this machine.**
  - Served by vLLM: 4 GPUs, temperature 0, JSON-schema structured output.
  - Every suite, demo and planning run here used the real LLM.
  - When the LLM finds no valid plan in its 5 calls but the graph search does, the drone flies the search's
    plan, recorded as `planned_by: search` (you chose this, 8293bdd). That happened in 12 of the 504
    final suite runs.
  - The mock planner was used for the tests, the milestones before M5, one debug run and six preview
    flights in the apartments (section 3.5). None of these is counted in any result.
- **Final suites: seven scenes, 504 runs** (Train-72 and six furnished HSSD apartments, 72 runs each, on
  cd04fe2): 402 successes, 100 correct refusals, 2 check failures, 0 verifier bugs, 0 errors
  (section 3.1).
- **Shot size is judged on the whole body** (you chose this, 8fa554d): the person's head top and soles,
  projected into the frame, whether or not furniture hides the legs. The dolly-zoom check measures the same
  projected body, clipped to the frame (since e4ba87a; section 3.1).
- **The person moves (added at your request, cd04fe2).**
  - Nine activities made from Rocketbox animations (MIT): wave, dance, cheer, clap, stretch, phone, talk,
    sit, and sit_wave (seated, right hand raised and waving).
  - A seated person sits on a chair or sofa of the scene whose seat suits the pose. Three of the seven
    scenes have one: the Train-72 sofa, four armchairs in HSSD-108736872, a wing chair and a bench seat in
    HSSD-102816786.
  - The planner, verifier, lattice, MPPI and checks are the same as for the standing person. The aim stays
    at the same body fractions, now of the seated height (section 3.3).
- **Person: a downloaded model, not the mannequin.**
  - Microsoft Rocketbox `Male_Adult_06` (MIT licence), converted to `assets/human.glb`, 1.70 m tall.
  - Sources and licence are in `assets/SOURCES.md`.

| Milestone | Check | Result | Commit |
|---|---|---|---|
| M0 | Renderer benchmark and notebook | OptiX backend, 205,186 frames/s; notebook video and stills checked by eye | 5d502d4 |
| M1 | Symbolic unit tests | All pass. Today: 609 test cases in 192 test functions | 91256e8 |
| M2 | Scene setup, six worlds, views still | Six Train-72 worlds; person visible from every unblocked side | 073351e |
| M3 | Mock plan (orbit, push-in, photo), kinematic | Every check passes | 7904f76 |
| M4 | Same plan, dynamic | Max tracking error 0.142 m, RMS 0.052 m, no monitor stop, every check passes | 9854278 |
| M5 | Real LLM on every suite instruction | Extraction, planning and verification: pass. LLM feedback: pass. Model-derived repair: **not met** | 641a01f |
| M6 | Whole suite without video, summary.md | 72 of 72 cases ran; 0 verifier bugs | be384b8 |
| M7 | Showcase with both videos and stills | Pass (section 2) | 3174e19 |

Commits after M7:
- **9ce1204**: fixes from two independent reviews of the simulator code. The M7 showcase ran on it.
- **7bf71ad**: furnished HSSD apartments. **b9b5f35**: fixes from the first apartment runs. **12827e9**: an
  independent review of b9b5f35 (third-person camera rule, emergency connector). Section 3.5.
- **0ff2925**: the first version of this report.
- **8fa554d**: shot size on the projected whole body (you chose this).
- **8293bdd**: the search fallback (you chose this).
- **15e0bb9**: steady flight (section 3.2).
- **cd04fe2**: activities, seats, demos, and the dolly check on the projected body. The final suites ran on it.
- **c36241a**: the activities' hair at 256 pixels (section 3.3), and other seeds for demos 04 and 08.
- **e4ba87a**: the dolly check on the person's size in the frame, and `eval --instructions` (section 3.1).
  The demos and the dolly-zoom reruns ran on it.

## 2. Demo videos

`outputs/demos/<NN>_<name>/`, one folder per demo, all on e4ba87a with the real LLM in dynamic mode:
- `demo.mp4`: the third-person camera (left) and the onboard camera (right) side by side for the whole
  flight, with the flight time, a red REC tag while recording and a PHOTO tag while a photo is shown.
- `onboard.mp4`: only what the drone recorded, each photo held 1.5 s.
- `third_person.mp4`, `photo_<n>.png`, `result.json` (plan, checks, flight numbers), `llm_log.jsonl`.

| # | Scene (placement) | Person | Instruction | Plan flown | Planning calls | Max error | Max tilt | Outcome |
|---|---|---|---|---|---|---|---|---|
| 01 | ProcTHOR-Train-72 (open) | dance | Record a video orbiting me while I dance, then take a full-body photo. | STARTRECORDING, ORBIT, STOPRECORDING, PULLOUT, TAKEPHOTO | 1 | 0.056 m | 8.7° | success |
| 02 | HSSD-102816786 (open) | wave | Take a close-up photo of me from my left, then record a video that rises above me. | PUSHIN, ARCRIGHT, TAKEPHOTO, STARTRECORDING, RISE, STOPRECORDING | 1 | 0.095 m | 7.7° | success |
| 03 | ProcTHOR-Train-72 (seat) | sit | Take a picture of me from the front, then record a video arcing right. | TAKEPHOTO, STARTRECORDING, ARCRIGHT, STOPRECORDING | 1 | 0.073 m | 6.8° | success |
| 04 | HSSD-106879080_174887211 (open) | cheer | Film a dolly zoom on me, then take a photo of me from the front. | STARTRECORDING, DOLLYZOOM, STOPRECORDING, TAKEPHOTO | 1 | 0.062 m | 8.0° | success |
| 05 | HSSD-104348082_171512994 (near_wall) | phone | Record a video that pushes in to a close-up. | STARTRECORDING, PUSHIN, STOPRECORDING | 1 | 0.106 m | 7.5° | success |
| 06 | HSSD-108736872_177263607 (open) | clap | Record a short video of me, then get a portrait of me from above. | RISE, STARTRECORDING, HOLD, STOPRECORDING, TAKEPHOTO | 4 | 0.082 m | 7.4° | success |
| 07 | HSSD-108736872_177263607 (seat) | sit_wave | Take a close-up photo of me, then record a short video. | PUSHIN, TAKEPHOTO, STARTRECORDING, HOLD, STOPRECORDING | 1 | 0.061 m | 7.6° | success |
| 08 | HSSD-106878945_174887058 (open) | stretch | Take a full-body picture of me from the front, then one from behind. | PULLOUT, TAKEPHOTO, PUSHIN, ARCLEFT, ARCLEFT, PULLOUT, TAKEPHOTO | 4 | 0.088 m | 8.4° | success |
| 09 | ProcTHOR-Train-72 (near_wall) | talk | Record a video arcing left around me, then take a close-up photo. | STARTRECORDING, ARCLEFT, STOPRECORDING, PUSHIN, TAKEPHOTO | 1 | 0.103 m | 9.2° | success |
| 10 | HSSD-105515430_173104494 (open) | dance | Record a video orbiting me, then push in to a close-up. | STARTRECORDING, ORBIT, PUSHIN, STOPRECORDING | 1 | 0.052 m | 7.4° | success |

The plan column leaves out TAKEOFF, NAVIGATETO and LAND. Planning calls do not count the goal-extraction
call. Every demo was planned by the LLM and passed all its checks; no plan needed a repair.

What each demo shows. I looked at ten stills spread over each `demo.mp4` and at every photo:
- **01:** the person dances in the open Train-72 living room. The drone records a full circle around him, then
  pulls out for a full-body photo.
- **02:** he waves in HSSD-102816786. The drone pushes in and arcs to his left for a close profile photo, then
  records a rise above him.
- **03:** he sits on the Train-72 sofa and looks around. A photo from the front, then a recorded arc right,
  which ends at his left side.
- **04:** he cheers in HSSD-106879080 (seed 1). A recorded dolly zoom from medium to far: the drone backs off
  while the zoom keeps his size. Then a far photo from the front; the back of a sofa hides his shins.
- **05:** he talks on the phone next to a wall in HSSD-104348082. A recorded push-in to a face close-up. There
  is no phone in his hand: Rocketbox has no props.
- **06:** he claps in HSSD-108736872. The drone rises, records a hold from above and takes a photo from above.
  The LLM needed 4 calls.
- **07:** he sits in a round armchair in HSSD-108736872 and waves with his right hand. A push-in to a close
  photo mid-wave, then a recorded hold.
- **08:** he stretches in HSSD-106878945 (seed 2). A far photo from the front. The far ring's sides are
  blocked, so the drone pushes in to medium, arcs left twice to behind him and pulls out for a far photo from
  behind. The LLM found this route in its fourth call. An armchair and a sofa hide his legs in the photos.
- **09:** he talks with gestures next to a wall in Train-72. A recorded arc to the left, from his front to his
  right side, then a push-in for a close profile photo.
- **10:** he dances among the sofas of HSSD-105515430. A recorded full circle, then a push-in to a close-up.

How the demos got here:
- First run on cd04fe2: all ten flew as planned except 08, then "a full-body picture of me from behind, then
  one from the front". At seed 0 no far cell behind the person was free, so the verifier refused it,
  correctly. Demo 04 passed, but a dining table filled the lower half of its front photo. Both moved to other
  seeds (c36241a).
- All ten were then run again on e4ba87a, with the hair fix (section 3.3). At seed 2 the LLM found no plan
  for 08 in 5 calls (section 5, item 3), and the search's plan was flown. It succeeded, but took the front
  photo first, because that one is on the way (section 5, item 11). The demo now asks for the front first,
  and the LLM plans it. The other eight that kept their seed flew the same plans, with the same flight
  numbers, as on cd04fe2.

**The M7 showcase.** The milestone run (#10 in Train-72, open, seed 0, on 9ce1204) passed both checks: a
360.3° orbit with the person visible and centred in all 128 checked frames, then a far full-body photo. Max
tracking error 0.100 m. Its stills are in `docs/showcase/`. Its videos were deleted in the clean-up: they
show the flight before 15e0bb9, and demo 01 flies the same instruction in the same world.

## 3. Suite results

### 3.1 Final suites

The guide's 72-case suite (12 instructions × 2 placements × 3 seeds) in seven scenes, real LLM, dynamic mode,
standing person, commit cd04fe2: ProcTHOR-Train-72 (the guide's suite) and six furnished HSSD apartments
(section 3.5). Summaries: `docs/suite_summary.md` (Train-72) and `docs/hssd/`.

| Scene | Runs | Success | Correct refusal | Check failed | Planning miss | Error | Max tracking error | Max tilt | Mean planning calls |
|---|---|---|---|---|---|---|---|---|---|
| ProcTHOR-Train-72 | 72 | 58 | 14 | 0 | 0 | 0 | 0.103 m | 8.7° | 1.83 |
| HSSD-102816786 | 72 | 61 | 11 | 0 | 0 | 0 | 0.110 m | 9.1° | 2.01 |
| HSSD-104348082_171512994 | 72 | 58 | 14 | 0 | 0 | 0 | 0.106 m | 8.6° | 2.25 |
| HSSD-105515430_173104494 | 72 | 52 | 18 | 2 | 0 | 0 | 0.109 m | 8.4° | 2.31 |
| HSSD-106878945_174887058 | 72 | 58 | 14 | 0 | 0 | 0 | 0.109 m | 8.5° | 1.82 |
| HSSD-106879080_174887211 | 72 | 60 | 12 | 0 | 0 | 0 | 0.118 m | 8.3° | 1.94 |
| HSSD-108736872_177263607 | 72 | 55 | 17 | 0 | 0 | 0 | 0.096 m | 8.6° | 2.06 |
| **All** | **504** | **402** | **100** | **2** | **0** | **0** | **0.118 m** | **9.1°** | **2.03** |

- In the open placement, 238 of 252 runs succeeded. Next to a wall, 164 of 252 did. The wall blocks the cells
  behind the person and part of the orbit ring.
- 12 runs flew the search's plan because the LLM found none in its 5 calls (`planned_by: search`). 11 of
  them succeeded. The 12th is one of the two check failures.

The guide's four cells, from the graph search's ground truth (reachable or not) and the outcome:

| | Succeeded | Did not succeed |
|---|---|---|
| **A plan exists** | 402 | 2 (the two check failures) |
| **No plan exists** | 0 (no verifier bug) | 100 (correct refusals) |

| # | Instruction | Success | Correct refusal | Check failed |
|---|---|---|---|---|
| 1 | Take a picture of me. | 42 | 0 | 0 |
| 2 | Take a close-up photo of me from my left. | 36 | 6 | 0 |
| 3 | Take a full-body picture of me from behind. | 11 | 31 | 0 |
| 4 | Get a portrait of me from above. | 42 | 0 | 0 |
| 5 | Record a short video of me. | 42 | 0 | 0 |
| 6 | Record a video orbiting me. | 21 | 21 | 0 |
| 7 | Film a dolly zoom on me. | 40 | 0 | 2 |
| 8 | Record a video that pushes in to a close-up. | 42 | 0 | 0 |
| 9 | Record a video that rises above me. | 42 | 0 | 0 |
| 10 | Record a video orbiting me, then take a full-body photo. | 20 | 22 | 0 |
| 11 | Take a photo of me from the front, then record a video arcing right. | 40 | 2 | 0 |
| 12 | Capture me from behind. | 24 | 18 | 0 |

**Planning** (all 504 runs with the real LLM):
- The LLM's first plan was valid in 366 runs (73%). In the other 138, the verifier's violation went back as
  feedback, and the LLM fixed its plan or the search's plan was flown.
- Mean planning calls per run: 2.03 (at most 5), after one goal-extraction call. Model-derived repairs: 0.
- The extracted goal matched the suite's expected goal in 462 runs. All 42 mismatches are #9: the LLM
  extracts `rise()`, not `rise(level=high)` (section 5). The outcome is the same.

**Flight** (the 404 runs that flew, dynamic mode, MPPI tracking the reference):
- Max tracking error 0.118 m. Mean RMS error 0.035 m, worst RMS 0.041 m.
- Max tilt 9.1°. The 95th percentile of the per-flight max tilt was 8.4°. Mean RMS body rate 6.8°/s.
- Min clearance to furniture 0.385 m, min distance to the person 0.912 m (the monitor's limit is 0.8 m).
  No monitor stop, no emergency landing.
- Mean flight 29.8 s.

**Check failures:** the 2 are dolly zooms (#7) in HSSD-105515430, open s0 (flown by the search) and
near_wall s0.
- On cd04fe2 the check measured the projected whole body: its size changed 0.187 and 0.197, over the 0.15
  limit, while the visible box changed 0.017.
- Both start about 0.97 m from the person. From there the soles project about 170 rows below the 90-row
  frame, and a few cm of flight height move them by several percent of the body, though nothing in the
  frame changes.
- Since e4ba87a the check measures the projected body clipped to the frame (section 4). I reran all 42 dolly
  zooms of the suites on e4ba87a (`outputs/eval/dolly_<scene>/`). Every plan was the same as in the final
  suites, and all 42 succeeded:
  - size change in the frame at most 0.013;
  - whole-body change up to 0.197, as before (recorded as `whole_body_size_change`);
  - the guide's visible box up to 0.162 (`visible_size_change`). It would have failed 3 of them (104348082
    open s0 and s2, 106879080 near_wall s1), where furniture hides more of the legs as the drone backs off;
  - max tracking error 0.089 m, max tilt 8.6°.
- The tables above keep the cd04fe2 outcomes. A plain move back without the zoom would also pass the new
  measure; section 5, item 12.

**Refusals:** all 100 are blocked cells or arcs, mostly behind the person or on the far ring: from behind
(#3, #12), orbits (#6, #10) and, in near_wall worlds, the left side (#2). The verifier's reason for each is in
the summaries.

**Against the steady-flight suites (15e0bb9):** the same 504 worlds and instructions. Six runs changed:
- Five dolly zooms, all from the change of measure: 104348082 open s0 and s2 and 106879080 near_wall s1
  failed there on the visible box and passed on cd04fe2; the two 105515430 runs above passed there on the
  visible box and failed on cd04fe2.
- HSSD-102816786 #11 near_wall s2: the LLM found a valid plan in its third planning call on 15e0bb9. On
  cd04fe2 it found none in 5 calls and the search's plan was flown, successfully. The goal-extraction call
  and the first two planning calls had the same prompts and the same replies in both logs. The third call
  had the same prompt but a different reply: vLLM at temperature 0 is not exactly repeatable.
- The other 498 runs had the same outcome and the same plan.

### 3.2 Steady flight (15e0bb9)

You found the drone flying too aggressively in the demo videos. Three causes, measured on the showcase plan
(#10 in Train-72, open, seed 0) without rendering:
- MPPI picked a new random perturbation of the whole setpoint sequence 25 times a second, so the setpoint
  jumped by up to 0.24 m between control periods. RAPTOR followed each jump with a tilt.
- Moves used the guide's average speeds with a minimum-jerk profile, so a short NAVIGATETO leg demanded up
  to 2.9 m/s² (about 17° of tilt).
- Grid paths turned their corners at speed: the setpoint jumped 0.84 m at a corner.

Changes:
- MPPI samples its noise on the setpoints' acceleration (integrated twice), so a perturbation starts at zero
  and grows smoothly along the horizon, and a cost on the second difference of the setpoints keeps
  successive choices consistent.
- Every minimum-jerk move is stretched in time until its peak acceleration is at most 1.0 m/s² (turns:
  360°/s²). Moves at the guide's speeds keep their durations unless they are short.
- Grid paths stop at each vertex and turn on the spot.

| Showcase plan, no video | before | after |
|---|---|---|
| Tilt, max / 95th percentile | 23.5° / 9.5° | 8.7° / 5.0° |
| Roll and pitch rate, 95th percentile | 87°/s | 10.9°/s |
| Jerk, 95th percentile | 61 m/s³ | 2.5 m/s³ |
| Setpoint change between control periods, second difference, 95th percentile | 235 mm | 2.5 mm |
| Max tracking error | 0.100 m | 0.056 m |
| Flight time | 47.0 s | 51.7 s |

- The worst flight before, HSSD-108736872 near_wall seed 0 (0.342 m behind its reference in a gap between
  furniture and the person), now stays within 0.069 m.
- The MPPI offset from the reference is still used (95th percentile 0.117 m): it still steers around
  furniture and the person.
- `scripts/track_test.py` (the M4 plan): MPPI max error 0.056 m and RMS 0.031 m, against 0.654 m and 0.290 m
  when the reference goes to RAPTOR as plain setpoints.
- The remaining peaks of acceleration and jerk are at lift-off.
- The suites are about 10% slower: mean flight 29.8 s, against 27.4 s (Train-72) before.

### 3.3 Activities and seats (cd04fe2)

**The activities.** Rocketbox animations from the same MIT repository as the person, with root motion removed
so the body stays on its spot (`assets/SOURCES.md`). `assets/person/build_activities.py` (Blender) retargets
each clip to `Male_Adult_06` and stores one skin matrix per bone per frame at 15 fps; the clips loop.

| Activity | Clip | Frames | Loop | Head top |
|---|---|---|---|---|
| `wave` | m_wave_01 | 43 | 2.9 s | 1.70–1.71 m |
| `dance` | m_dancing_cool | 442 | 29.5 s | 1.59–1.70 m |
| `cheer` | m_cheer_01 | 370 | 24.7 s | 1.57–1.70 m |
| `clap` | m_claphands_01 | 105 | 7.0 s | 1.70 m |
| `stretch` | m_idle_stretch_arms_01 | 100 | 6.7 s | 1.66–1.70 m |
| `phone` | m_cell_phone_talk_01 | 479 | 31.9 s | 1.60–1.70 m |
| `talk` | m_gestic_talk_excited_01 | 398 | 26.5 s | 1.67–1.70 m |
| `sit` | m_sit_chair_idle_look_around | 130 | 8.7 s | 1.41–1.42 m |
| `sit_wave` | `sit`'s first frame, right arm from m_wave_01 | 43 | 2.9 s | 1.41 m |

- Rocketbox has no seated wave. `sit_wave` holds the seated pose and takes the right arm (the clavicle and
  the bones below it) from the wave clip, turned to the seated facing.
- A seated shrug (m_sit_chair_gestic_shrug_01) was built first and dropped: in an 8-frame sheet it barely
  moved.
- I looked at a sheet of 8 frames from the front and from 3/4 for each activity: the motions read as named,
  the arms stay clear of the body, the feet stay on the spot, and each loop's last frame meets its first.

**In the simulator** (`camdrone/sim/person.py`):
- Each frame is skinned (linear blend skinning reproduces Blender's deformation to below 0.01 mm), mapped
  onto `human.glb`'s vertices and written as one GLB with one mesh per frame that reuses its materials.
- Both renderers load that GLB as an overlay whose parts slide on vertical prismatic joints: the current
  frame at the floor, the others 50–100 m below it. The frame shown is the one at the flight time, in the
  check frames and in the video.
- hyperlux allows 256 joint coordinates per assembly, so two frames share each coordinate (frame k and
  k+256 slide in opposite directions).
- hyperlux keeps a copy of a part's textures for every part, 48 MB per frame for `human.glb`'s three
  2048×2048 textures, 21 GB for the dance. The activity GLBs therefore use the textures at 256×256 (0.5 GB
  for the longest clip). The standing person keeps the full textures.
- The hair at 256×256 first showed black streaks in close-ups. Every texel of the hair texture is under
  the 0.5 alpha cutoff, so hyperlux sees through the first hair layer and draws the one behind it opaque,
  whatever its alpha. Pillow scales RGBA premultiplied, which turned the colour of every transparent texel
  black. Since c36241a each channel is scaled on its own, and the hair looks like the full-size one (I
  compared close-ups from the front, the side and above).
- The checks use each frame's own head top and soles for the projected body.

**Seats** (`scene.py`, `choose_seat`). A seated activity needs `--placement seat`:
- From a top-down map of the house (rays every 5 cm), each object of a seat class (HSSD: seat, couch;
  ProcTHOR: Chair, ArmChair, Sofa) with a seat surface and a backrest is a candidate.
- The pose's pelvis goes where its back meets the backrest. The seat must be 3 cm lower to 6 cm higher than
  the pose's (0.433 m): on a lower seat the body is lowered; on a higher one it sinks into the cushion and
  the feet stay on the floor. The seat needs 0.25 m of depth and 0.40 m of width.
- The floor under the front half of the feet must be open: at most 10% of those points may be over
  something higher than a rug. A seat may overhang the heels.
- Among the seats left, the one most open in front at seated eye height (the seed picks the next ones).

Why the toe rule. I rendered the first choices from the front and the sides at 0.6 m:
- With only the seat height, an armchair in HSSD-106878945 put the shins through an ottoman. In HSSD the
  ottoman and the chair are one object, so a test that allows the legs over the seat's own object misses it.
- In HSSD, cells at a chair's front rim sometimes carry the rug's object id, so excluding the seat by id is
  not reliable either.
- Over the front half of the feet the shares separate cleanly: 0–5% blocked at the seats that looked right
  (the Train-72 sofa, the HSSD round armchairs and the wing chair), 33–36% at the ottoman chairs, 34% at a
  stool, 77% at an armchair with a pillow and a remote on its front, 100% at desk chairs and a chaise.

| Scene | Seats that fit | Seed 0 seat | Free cells (seed 0) |
|---|---|---|---|
| ProcTHOR-Train-72 | 1 | Sofa, 0.428 m | 21 of 36 |
| HSSD-108736872_177263607 | 4 | round armchair, 0.480 m | 9 (seed 1: 27, seed 2: 26) |
| HSSD-102816786 | 2 | wing chair, 0.449 m | 9 |
| HSSD-104348082, 105515430, 106878945, 106879080 | 0 | | |

- The four scenes without a fitting seat: their couches and armchairs are 0.49–0.52 m high, above the 6 cm
  limit; or the chair stands at a desk or a table; or a stool or ottoman stands where the feet go.
- I looked at the person on the Train-72 sofa and on three HSSD armchairs from the four medium cells and from
  0.6 m high at the front and sides: seated on the seat, back against the backrest, feet on the floor.
- The back view of a seated person is mostly backrest, so back cells are free only where the head and chest
  are in sight over it (the guide's 2-of-3 rule, unchanged).

### 3.4 Planning-only runs with the real LLM

These runs plan and verify only; nothing flies. Train-72, seed 0, both placements, on 641a01f.

| Set | Runs | First plans valid | LLM feedback | Repairs | Verdict agrees with the search |
|---|---|---|---|---|---|
| M5: the 12 suite instructions (`docs/m5_summary.md`) | 24 | 19 | 5 | 0 | 24 of 24 |
| 38 more instructions, written before the run (`configs/extra_instructions.yaml`, `docs/m5_more_summary.md`) | 76 | 50 | 26 | 0 | 72 of 76 |

The 4 disagreements in the second set are misses: the search finds a plan and the LLM does not within 5
calls. Section 5 covers them. These runs predate the search fallback.

Real-LLM planning runs in total: about 2,100 (every suite, demo and planning-only run since M5). None needed a model-derived repair.

### 3.5 Furnished apartments (HSSD)

Added after M7 at your request; not part of the guide.

**Scenes.**
- hyperlux loads 166 of its 168 HSSD scenes. The survey kept apartments with:
  - 60–250 m² indoors;
  - at most 12 m² of outdoor floor;
  - at least 25% of the indoor floor under furniture;
  - both placements possible.
- Six were run. Train-72 is listed for comparison.

| Scene | Indoor m² | Floor under furniture | Free cells, open worlds | Free cells, near_wall worlds |
|---|---|---|---|---|
| HSSD-102816786 | 223 | 27% | 18–21 | 18–19 |
| HSSD-104348082_171512994 | 91 | 27% | 20–24 | 10–16 |
| HSSD-105515430_173104494 | 151 | 33% | 15–16 | 6–9 |
| HSSD-106878945_174887058 | 142 | 27% | 20–23 | 16–18 |
| HSSD-106879080_174887211 | 241 | 32% | 20–24 | 15–20 |
| HSSD-108736872_177263607 | 192 | 27% | 24–28 | 6–19 |
| ProcTHOR-Train-72 | 330 | 11% | 27–31 | 22–24 |

- Two placements fell back to the plain largest clearance because no candidate had 2.45 m:
  102816786 open seed 2 and 104348082 open seed 1.
- Ceilings are 2.78–3.63 m, so the high level stays 2.2 m everywhere.

**What the apartment runs showed, and what changed.** The suites ran in the apartments three times before
the final run (`docs/hssd/` has the final summaries):

| Commit | Runs | success | correct refusal | planning miss | check_failed | error | Max tracking error |
|---|---|---|---|---|---|---|---|
| 7bf71ad (three suites cut short) | 264 | 169 | 44 | 6 | 37 | 8 | 0.342 m |
| b9b5f35 | 432 | 274 | 86 | 12 | 60 | 0 | 0.342 m |
| 15e0bb9 | 432 | 343 | 86 | 0 (11 flown by the search) | 3 | 0 | 0.118 m |
| cd04fe2 (final) | 432 | 344 | 86 | 0 (12 flown by the search) | 2 | 0 | 0.118 m |

- **7bf71ad** (264 runs, superseded): 8 "no grid path" errors in 108736872 near_wall seed 1, because world
  connectivity ignored the 0.9 m disc around the person that grid paths avoid; three suites died of GPU
  memory exhaustion running two per GPU next to vLLM; a third-person camera sat behind a wall; the floor ray
  started at an absolute height. b9b5f35 fixed all four (section 4).
- **b9b5f35**: 60 runs failed a shot-size check. In all 63 failed checks the person's lower legs were hidden
  by furniture (an armchair in front, a sofa back up to the hips), from cells the guide's free-cell rule
  calls free: it tests head, chest and hips. You decided hidden legs are fine, and since 8fa554d shot size is
  judged on the projected whole body. 12 runs were planning misses: the search found a plan and the LLM did
  not within 5 calls. Since 8293bdd the drone flies the search's plan then.
- **15e0bb9**: the 3 check failures were dolly zooms in HSSD-104348082 and 106879080 whose visible box
  changed by 0.157–0.162 (limit 0.15) where a sofa hid the legs at the far end. All three pass in the
  final suites: the dolly check no longer counts what furniture hides (section 4).
- **Tracking:** the 0.342 m before 15e0bb9 was in every flight from 108736872 near_wall seed 0, where
  NAVIGATETO passes between furniture and the person (0.43 m of clearance on the reference, the person
  0.93–1.12 m away) and the drone fell behind along the path. With the steady flight it is 0.069 m there.
- 23 records of the b9b5f35 suites are marked `-dirty` (I edited the working tree while they ran; both
  processes had loaded b9b5f35's code at the start). The final records are all clean: 0 of the 504 final runs.
- Before the first suites, one flight of #10 with video and a mock plan ran in each apartment, to look at
  stills. Those flights are not counted.
- **Third-person cameras:** the stored apartment worlds were built on b9b5f35; with 12827e9's rule 18 of
  their 36 cameras would move by 0.35–3.8 m. Suite runs do not render this camera. The demo worlds use the
  current rule. Delete a world folder to rebuild it with the current rule.

## 4. Deviations

### Scene and placement

- **Suite scene: ProcTHOR-Train-72, not Train-1.**
  - A medium orbit needs 2.45 m of horizontal clearance at 1.5 m (2 m radius plus 0.45 m).
  - Across seeds 0–2, the best FreeSpace candidates had 2.29–2.39 m in Train-1 and 2.12–2.33 m in
    Train-99, against 2.76–2.99 m in Train-72. That survey used a 400-position table.
  - The guide's risk table names Train-99 and Train-72 as the fallbacks.
- **Open placement.**
  - "Largest horizontal clearance at 1.5 m" picks spots where, for example, a sofa back sits 0.4 m below
    a medium eye-level cell.
  - To meet the guide's intent ("a full orbit at medium distance should fit"), the code first keeps the
    candidates with at least 2.45 m of horizontal clearance. Among them it picks the one whose medium
    eye-level circle has the most drone clearance.
  - The chosen spots have 2.467 / 2.621 / 2.722 m, against a candidate maximum of 3.131 / 3.097 / 3.075 m.
  - Fallback if no candidate has 2.45 m: the plain largest clearance. Never needed in Train-72; used in
    2 of the 18 apartment open worlds (section 3.5).
- **near_wall placement.**
  - The rule: among candidates whose nearest obstacle at 1.5 m is 0.8–1.2 m away and whose medium
    eye-level circle is blocked, the one most open elsewhere (largest median ray distance).
  - The stored worlds were built before the "circle blocked" filter was added. Regenerating them with the
    filter gives identical worlds.
  - Seeds 1 and 2 pick the same spot.
- **FreeSpace settings beyond the guide.**
  - The guide names only `min_clearance`.
  - The code also passes `min_required_positions=4000` (library default 50) and
    `max_candidates_tested=200000` (default 4096). It uses `min_clearance=0.6` (default 1.0) and a cache
    directory on /mnt/check.
  - Without the larger table, `sample(200, seed)` gave the same placements for different seeds.
  - The 200 samples are drawn with replacement. After removing duplicates and points not over the floor,
    179–183 candidates are scored.
- **Floor test.**
  - Suite code: a candidate stood on the floor when the object straight below was named "Floor…". This uses
    `scene.instance_object` and `scene.object_name`, which are not in the API map.
  - Since 7bf71ad: the hit straight below must lie within 0.05 m of the scene's most common hit height.
    HSSD floors have no names.
  - The ray starts at the FreeSpace sample's own height (since b9b5f35). At first it started 1.0 m above
    the floor. In a two-storey HSSD house (107734158_175999998) that put an upstairs sample on the ground
    floor below it, which can be outdoors.
  - The six Train-72 worlds regenerate identically with the new test.
  - The pad takes the floor height below it.
- **Connectivity test.** A cell counts as connected when a grid node within one 0.25 m step of it is in the
  pad's free component; its own node can sit in tighter space than the cell.
  - 5 cells in the six worlds are free only through a neighbour node.
  - 1 suite flight visits one (#11 open seed 0).
  - The component is computed on the grid the drone flies, with the 0.9 m disc around the person removed
    (see "Grid paths keep 0.9 m from the person"). At first it was computed without the disc. In one HSSD
    world the disc cut 6 cells, home among them, from the pad. The verifier called them reachable and 8
    flights ended in "no grid path". The six Train-72 worlds are the same either way.

- **Seated placement (added at your request, cd04fe2):** `--placement seat` puts a seated activity on a chair
  or sofa of the scene (section 3.3). The guide has only open and near_wall.
- **Third-person camera.** The guide asks for a fixed free point about 2.3 m high that sees the person
  and the pad.
  - The code keeps the free points 2.3 m high and 2–6 m from the person that see all three body points and
    the pad, with the person and the pad within 55° of each other in the view.
  - Among them it keeps the points that have at least 75% of the free eye- and high-level cells inside
    their frame and in line of sight, and takes the one with the most frontal view of the person. If no
    point reaches 75%, it keeps those with the highest share.
  - The rule about the cells was added after the first HSSD runs. There, a wall hid 11 of the 15 free
    eye- and high-level cells from one camera (105515430, open seed 0).
  - The first version (b9b5f35) counted cells in line of sight even outside the frame, and ranked by that
    share first. A review found it. It had put one camera behind the person (105515430 open seed 0,
    frontness −0.37) and turned one to the side (102816786 near_wall seed 0, 0.46).
  - 12827e9 has the rule above. It brings the side camera back to the front. It keeps the camera behind the
    person in 105515430 open seed 0, because no more frontal point there frames 75% of the cells.
  - The six Train-72 worlds get the same camera as before.

### Simulator calls that differ from the API map

- **`fov`** is the horizontal field of view in hyperlux. The guide's 40° vertical is converted (65.8°
  horizontal at 16:9). A render of the 1.7 m person at a known distance gave the row span that a
  horizontal fov predicts.
- **`dynamics.Sim(..., device="cpu")`** instead of "auto". With "auto" the build is CUDA, and the CUDA build
  of position control does not compile: nvcc reports 3 errors, no overload of `rl_tools::math::exp` and
  `tanh`. One drone runs at about 50 µs per step on the CPU.
- **`sim.step`** receives MPPI's setpoint, recomputed every 4 steps (25 Hz), not the reference. Yaw is the
  reference yaw at every step.
- **Package versions:** hyperdrone and hyperlux 0.1.12; the guide was written against 0.1.9. The Python API
  files the code uses are identical between the two except `hyperlux/_config.py`, where 0.1.12 adds two
  optional viewer fields the code never sets. So nothing was pinned.
  - One package beyond the guide's install line: foundation-policy 1.0.1. Only the M0 notebook script used it.
- **`load_scene` fidelity:**
  - "low" for placement, affordances, the check renderer and the MPPI clearance field.
  - "high" only for the video renderer and the views still.
  - The person and the drone are loaded with `load_assembly(path, fidelity=...)`.
- **Renderer calls:**
  - `renderer.update()` is called only on renderers with overlays: the video renderer, and the check
    renderer when the person has an activity. On renderers without overlays it raises.
  - Probe distances are read with `renderer.outputs[Probes()].distance.read()`.
- **Geometry from probes.** The guide allows two geometry functions, clearance and visible.
  - Straight-up and straight-down distances use probe 0, the camera's principal axis. Their cameras use
    up=(1, 0, 0), since +z would give a degenerate camera.
  - The grid's "inside the house" flag is the centre pixel of a straight-down segmentation render: a miss
    means outside.
  - A third function, `line_of_sight` (probe 0 against the target distance minus 0.2 m), checks that the
    third-person camera sees the pad.
  - Horizontal clearance uses a copy of hyperlux's probe-direction set, made in the code because the library
    has no accessor for it.
- **Calls not in the API map:**
  - Renderer setup: the `HyperLux(...)` constructor with `CameraSpec`, and `renderer.scene_bounds` (the
    grid's extent).
  - The drone model: `conta.resolve(RIGGED_MODELS["x500"])`.
  - The overlay: its settings, `init(scene, asset_pool=...)`, `hyperlux.Pose`, and `set_pose` with shutter
    open and close poses and propeller joint coordinates.
  - Motion blur: `set_motion_blur_cameras`, 8 samples, as the notebook does.
  - Drone state: `sim.state["linear_velocity"]`, used by the settle test and MPPI. `sim.reset()`, and
    writing `sim.state["orientation"]` for the start yaw.
- **Overlay attach:** the drone overlay is attached to the third-person camera only, as the guide says;
  the notebook attaches it to both.
- **The person with an activity** is an overlay assembly in both renderers, not part of the scene, so that
  its frame can change during the flight (section 3.3). The standing person is added to the scene as the
  guide says.
- **Onboard camera:** placed 0.10 m below the drone, looking at the aim point (the guide's gimbal), not
  the notebook's body-fixed `camera_bases`.
- **Renderer notebook:** there is no `examples/Renderer.ipynb` in the package. The notebook titled "HyperDrone
  Renderer" is `rl_tools/docs/hyperdrone/src/HyperLuxDrone.ipynb`. M0 ran its script copy, deleted in the
  clean-up (in git history at 5d502d4: `scripts/m0_renderer_notebook.py`).
- **GPU for the renderer:** the code sets no `CUDA_VISIBLE_DEVICES`, and the Train-72 runs ran unpinned.
  vLLM takes all four GPUs at 0.80 memory utilisation, which leaves about 4.8 GB on each; one process's
  renderers fit there. The final suites and the demos ran one process per GPU, pinned by their launch
  scripts, since two per GPU did not fit (section 3.5). A demo with video takes 2.0–3.0 GB.
- **Frames:** the code takes the simulator and scene frames as the same (gravity −z, read from the source)
  and does not run a separate hover test. The suite flights track scene-frame references to within
  0.118 m, which would fail if the frames differed.
- **Kinematic mode** still constructs the position-control `dynamics.Sim`, for `dt` and the rotor
  parameters, but never steps it.

### Flight and trajectories

- **MPPI tracking in dynamic mode (requested during the session).**
  - The model: an ARX model of the RAPTOR closed loop, identified in the simulator
    (`scripts/sysid_raptor.py`). On held-out data its free-run error over the 1.2 s horizon has a median of
    1.0 cm and a 95th percentile of 2.9 cm.
  - The search starts from the reference, led by the model's ramp lag: 0.57 s horizontal, 0.35 s vertical.
  - Costs:
    - tracking error;
    - clearance lost relative to the reference in a 3-D clearance field, with a 5 cm dead band for RAPTOR's
      2 cm steady-state offset on the pad;
    - a 0.95 m keep-out around the person;
    - the setpoints' second difference between control periods (since 15e0bb9; before, their first
      difference).
  - Since 15e0bb9 the random perturbations are sampled on the setpoints' acceleration and integrated twice,
    so they start at zero and grow smoothly along the horizon (section 3.2).
  - On the M4 plan without rendering (`scripts/track_test.py`): max error 0.056 m and RMS 0.031 m, against
    0.654 m and 0.290 m when the reference is sent as plain setpoints.
- **Obstacle cost threshold.** The obstacle cost starts at 0.40 m of clearance, or 5 cm below the
  reference's own clearance, so MPPI may move the drone from a 0.45 m reference to 0.40 m at no cost.
  Since 15e0bb9 result.json's `flight` has the minimum clearance flown (where the reference keeps at least
  0.43 m) and the minimum distance to the person: across the final suites 0.385 m and 0.912 m.
- **Speeds are averages.** Each segment's duration is distance divided by the table speed, with a min-jerk
  profile, so the peak speed is 1.875 times the table value: about 0.94 m/s on ORBIT and 1.5 m/s on
  NAVIGATETO.
- **Accelerations are limited (15e0bb9).** Each min-jerk move is then stretched in time until its peak
  reference acceleration is at most 1.0 m/s² (turns on the spot: 360°/s²). Short moves get slower than the
  table speed; TAKEOFF takes 2.74 s, not 2.6 s.
- **Grid paths keep 0.9 m from the person.** That is the monitor's 0.8 m plus 0.1 m, below the guide's
  1.0 m close radius, so NAVIGATETO and LAND do not trip the monitor.
  - The 0.9 m holds for the grid nodes. The path flown runs straight between nodes and ends at the cells.
    A review replayed the grid paths of the apartment worlds without dynamics: the closest pass was
    0.842 m, still above the monitor's 0.8 m.
  - Path shortcuts are tested at the nearest grid node of samples every 0.05 m, so a sample can lie up to
    0.18 m from a tested node.
  - A sweep of NAVIGATETO and LAND from every free cell in the six worlds measured at least 0.454 m of
    clearance in the 3-D field.
- **Height changes on grid paths.** The clearance grid is at eye height, so NAVIGATETO and LAND cross the
  room at eye height.
  - A drone at a cell off eye level first takes the shortest chain of verified lattice moves to a free
    eye-level cell. In the six Train-72 worlds every free off-eye cell has such a chain; the Train-72 suite
    on 9ce1204 used one 13 times (not recounted since).
  - A home off eye level is reached the same way.
  - The fallback, a straight segment to a clear grid node within 1.5 m, never ran. On a path the drone
    faces its direction of travel. Since 15e0bb9 it stops at each vertex of the path and turns on the spot
    (90°/s at most); before, it turned at speed.
- **Grid path ends.** When an endpoint's own grid node is blocked, the shortest-path search starts or ends
  at the nearest free grid node instead. The path flown leaves that node out and runs from the real
  endpoint straight to the next node. In the Train-72 suite on 9ce1204 this happened once: #11 open seed 0,
  LAND from (medium, left, eye), with the node 0.19 m away (not recounted since).
- **The drone rests 0.20 m above the pad floor.**
  - The x500 body reaches 0.176 m below its origin, RAPTOR holds the drone up to 2 cm below its setpoint, and
    the camera, 0.10 m below the drone, must stay above the floor.
  - TAKEOFF therefore climbs 1.3 m, not 1.5 m.
- **TAKEPHOTO** hovers 0.5 s (photo_settle), then settles, then takes the frame: at least 1.0 s.
  - The photo's checks use that frame, rendered on its own.
  - Every captured shot also gets one end-of-shot check frame at the normal lens, on top of every fifth
    video frame.
- **Mode switches and the lens reset:**
  - STARTRECORDING and STOPRECORDING take one 10 ms step.
  - The settle hold is skipped after them and after the dolly zoom's lens reset.
  - Durations get one extra step from `ceil` with dt = 0.00999999978 s.
- **The monitor** runs at every video frame (25 Hz), not only at the 5 Hz check frames.
- **Dolly zoom keeps its aim point** during the zoom and moves it during the lens reset. Moving it during
  the zoom moves the person in the frame and breaks the dolly check. The shot-size check of a dolly zoom
  uses the end view with the normal lens.
- **Shot size and dolly size on the projected whole body (your choice).** The guide measures the visible
  person's box. Since 8fa554d the shot-size check projects the top of the head and the soles into the end
  frame: a medium shot's body must reach the bottom edge with the head in frame, a far shot's must fill
  50–98% of the frame height without being cut. The visible person's top row must lie within 3 px of the
  projected head top, so the head itself is seen. With an activity, the head top and soles are those of the
  frame shown. The visible box is still recorded.
- **Dolly size on the projected body clipped to the frame.** The guide measures the visible box's size
  change (limit 0.15, kept). Furniture hiding more of the legs as the drone backs off changed that box (3
  failures in the steady-flight suites). cd04fe2 measured the projected whole body instead; that failed 2
  final-suite dolly zooms that start from a close cell, where the soles project about 170 rows below the
  90-row frame and a few cm of flight height move them by several percent of the body. Since e4ba87a the
  size is the projected body clipped to the frame: the guide's visible box, with what furniture hides
  counted as seen. Section 3.1 has the rerun of every dolly zoom. Like the guide's box, it would pass a
  plain move back without the zoom from such a cell (section 5, item 12).
- **Emergency landing.**
  - After a monitor stop the drone hovers 1 s, then lands from where it is.
  - If the pad is within 1.5 m and the move is clear in the 3-D field: straight over the pad, at
    min(its height, eye height).
  - Otherwise: a clear straight segment to a free grid node within 1.5 m, then the grid path. Since
    12827e9 only nodes with a grid path to the pad count. Before, the node could lie in a pocket that the
    disc around the person cuts off; a review found such pockets in six apartment worlds.
  - With neither, the drone keeps hovering and result.json says so.
  - No run in the final suites or the demos needed it.

### Planning and the LLM

- **Search fallback (your choice, 8293bdd).** When the LLM finds no valid plan within its 5 calls and 20
  fixes but the graph search finds one, the drone flies the search's shortest plan and result.json says
  `planned_by: search`. The guide reports such a run as infeasible. In the final suites: 12 runs. 11 succeeded; the
  12th is the HSSD-105515430 dolly zoom that failed its check on cd04fe2 and passed in the rerun (section
  3.1). The four-cell table counts them as successes; section 5, item 3, breaks them down by instruction.
- **The extracted goal is kept in result.json** (`goal`, `goal_extraction`) instead of goal.json. A
  default run writes only result.json and llm_log.jsonl.
- **The suite file carries the guide's expected goal for each instruction.** summary.md compares the
  extracted goal with it and runs the search on both. The four-cell table uses the extracted goal.
- **Exceptions:**
  - The suite runner records any exception in a run as outcome "error" and reruns those cases when the
    suite is resumed. Never in the final runs; 8 times in the superseded apartment runs (section 3.5), which
    were run again from scratch, not resumed.
  - A failed goal-extraction call ends in the rule-based extractor.
- **A malformed plan reply** is a verifier failure at index 0, sent back as feedback; it uses one of the 5
  calls. There is no separate single retry. It never happened: every logged LLM reply parsed and ended with finish
  reason "stop". That is 4,570 before the final suites (949 before the apartment suites, 2,096 in the first
  apartment suites, 1,525 in the steady-flight suites), 1,528 in the final suites, and 118 in the dolly-zoom
  reruns and the demos.
- **The repair loop** verifies the plan after the 20th fix too (21 verify calls). The guide's pseudocode
  stops at 20. Moot here: no fix was ever applied.
- **LLM server settings:**
  - Max model length 16384 and GPU memory utilisation 0.80, below the 32768 and 0.92 that this machine's
    recipe uses, so the renderers fit next to the server. Text only.
  - Tensor parallel 4; at most 4 sequences; MTP speculative decoding with 3 tokens; xgrammar structured
    output.
  - The openai client: 600 s timeout and one transport retry, never needed.
  - `camdrone.run` and `camdrone.eval` start the server when none answers and stop it if they started it.
    In these runs it was already up.

### Numbers not in the guide

- In `configs/default.yaml`:
  - 33 keys carry the comment "not in the guide", and so does the MPPI block with 25 more values.
  - Seven of the 33 were unmarked until b9b5f35: the aim fractions for close and medium, the body-point
    fractions, the FreeSpace table size and scan limit, the third-person maximum distance, the LLM's
    max_tokens and the check edge margin.
  - Two came with the apartments: `floor_tolerance` and `third_person_min_cells_seen`.
  - Later, at your requests: the seat block (13 keys), the steady-flight limits `max_acceleration` and
    `max_yaw_acceleration_deg`, `w_setpoint_accel`, `head_visible_tolerance_px` and `search_fallback`.
- **Hard-coded in the code, against the guide's rule that every number lives in the config:**
  - The 1.0 m start height of the pad's floor ray, the 1.5 m height of the ceiling ray.
  - The pad: a 400-candidate shortlist and a +0.3 m sight target.
  - Placement: the 5° facing step and the 10 m openness cap.
  - The third-person camera: 3-of-3 body points and its look-at weights.
  - Sampling and margins: 0.05 m path sampling, the 0.2 m line-of-sight margin, the clearance field's
    +0.5 m top.
  - MPPI's random seed 0.
  - The 0.02 m rotor threshold for the kinematic overlay and video quality 8.
  - LLM client timeouts and retries.
  - The activities: in `sim/person.py` the 256 shared joint coordinates, the 100 m drop and the 256-pixel
    textures; in `build_activities.py` the 15 fps, the 0.9304 scale, the 1.0093 leg ratio and 4 bone
    weights per vertex. The seat finder takes the front half of the feet (split at the median). The demo video's
    label font size and positions are fixed in `executor.py`.
  - In `scripts/llm_server.sh`: the server flags. In `env.sh`: the thread caps.

### Fallbacks

| Fallback | Used? |
|---|---|
| Suite scene Train-72 instead of Train-1 (risk table) | Yes, every run |
| Dynamics on the CPU | Yes, every flight |
| LLM feedback replanning | 138 of the 504 final suite runs |
| The search's plan flown when the LLM finds none | 12 of the 504 final suite runs |
| Lattice route to eye level before a grid path | 13 times in the Train-72 suite on 9ce1204 (not recounted) |
| Cell connected through a neighbour grid node | 5 cells in Train-72; 1 suite flight on 9ce1204 visits one (not recounted) |
| Nearest free grid node at a path end | Once in the Train-72 suite on 9ce1204 (#11 open seed 0, LAND; not recounted) |
| Straight connector to the grid, home off eye level | Never |
| Rule-based goal extraction; schema retry | Never |
| Malformed-plan feedback | Never |
| Box mannequin | Never |
| Lowering the high level for a low ceiling | Never (ceilings 3.72 m in Train-72, 2.78–3.63 m in the apartments) |
| Open placement without a 2.45 m candidate | Never in Train-72; 2 of the 18 apartment open worlds (102816786 seed 2, 104348082 seed 1) |
| Emergency landing and its connectors | Never in the final suites or the demos (once in the first M4 attempt, on older code) |
| Kinematic mode, lower speeds, longer settle, external RAPTOR policy | Never |
| Renderer backend VULKAN or GENERIC | Never (OptiX throughout) |
| Starting the LLM server from a run | Never (the server was already up) |
| Error outcome | Never in the final runs; 8 in the first apartment runs on 7bf71ad (section 3.5) |
| Resume of a suite | Never (every suite ran from scratch) |
| Seated placement without a fitting seat | Not a fallback: setting up the world fails with "no seat fits the seated pose" (4 of the 7 scenes) |

## 5. Open problems

1. **The M5 repair clause is not met.**
   - Evidence: 0 model-derived repairs in about 2,100 real-LLM planning runs (section 3.4).
   - The model always writes TAKEOFF and NAVIGATETO, wraps moves in STARTRECORDING/STOPRECORDING, never takes
     a photo while recording, and ends landed. Those are exactly the mistakes the repairs fix.
   - Its failures are blocked cells and arcs, unmet goals and moves off the lattice. All go back to the LLM
     as feedback (138 of the 504 final suite runs).
   - The repairs are covered only by unit tests with hand-written plans (`tests/test_symbolic.py`, and the
     repair tests in `tests/test_acceptance.py`).
   - Most likely fix: none is needed in the pipeline. To see a repair in a real log, the planner prompt would
     have to omit the preconditions, against the guide's prompt contents, or use a weaker model.
2. **Goal extraction drops a stated level on moves.**
   - "Record a video that rises above me" gives `rise()`, not `rise(level=high)`, in all 42 final suite
     runs. The outcome is the same in these worlds.
   - The extra instructions show related slips:
     - "Video me arcing right from my front to my left" gives `arcright(side=front)`, the start side, where
       a move's view is where it ends.
     - "Take a photo of me while you film me orbiting" drops the photo.
     - "Film a dolly zoom from the front, then land" adds a photo.
     - "Take a wide photo of me from behind" drops "wide".
   - Most likely fix: say in the goal prompt that a move's view is the view where the move ends, and add a
     worked example with a move and a level.
3. **The LLM still misses plans the search finds:** 12 of the 504 final suite runs, now flown with the
   search's plan, and 4 of the 76 extra-instruction runs (`docs/m5_more_summary.md`). Between calls the LLM
   changes the level or distance, reverses an arc or adds arcs, and for the dolly zoom moves to another side.
   It never changes the order of the shots, and almost never moves the start of the recorded arc. Half of
   the suite misses (6 of 12) are #11 (photo from the front, then arc right) in near_wall worlds: it takes
   the photo first, then arcs right from the front into a blocked cell, where the search arcs left first and
   right back to the front. The others: #3 and #12 twice each, #6 and #7 once. The extra instructions:
   - **"Video me arcing right from my front to my left", both placements:** the goal says the arc must end
     at the front. In each placement the LLM gave the same plan in 4 of the 5 calls. The fifth also started
     the recorded arc at the front.
   - **"Take a photo from my right and a photo from my left", near_wall:** in calls 2–5 the LLM made three
     ARCRIGHTs from the right where two reach the left. The third enters the blocked back cell. It kept that
     plan although the feedback named the step. Call 1 arced left through the same blocked cell.
   - **"Take a wide photo of me from behind", open:** all five plans pulled out to far and went around the
     far ring. Calls 1–2 hit blocked far cells and calls 3–5 blocked far arcs. The goal does not ask for far,
     and a medium route exists.
   - **Demo 08's first instruction, "a full-body picture from behind, then one from the front"** (HSSD-106878945,
     seed 2): all five plans went around the far ring, whose left and right cells are blocked. The route
     behind goes around the medium ring and pulls out.
   - Most likely fix: after the second failed call, add the free cells of the current ring to the feedback.
     The guide gives only the cells adjacent to the failing view.
4. **Seats fit in three of the seven scenes** (section 3.3).
   - The baked seated pose has its buttocks at 0.433 m. Most HSSD couches and armchairs are 0.49–0.52 m high,
     beyond the 6 cm the body may sink into a cushion; other seats stand at desks or tables, or have a stool or
     an ottoman where the feet go.
   - HSSD's object semantics make the test harder: one armchair and its ottoman are a single object, and
     cells at a chair's front rim can carry the rug's object id. The toe test does not rely on either.
   - Most likely fix: bake a second seated pose for seats around 0.50 m high and pick the pose by the seat's
     height.
5. **The suites test only the standing person.** The activities and the seats are exercised by the ten demos
   and the unit tests (`tests/test_person.py`). Most likely fix: a suite file that adds an activity column,
   for example the same 12 instructions with a dancing person in the open worlds and a seated one where a
   seat fits.
6. **The activity textures are 256×256** (section 3.3), so close-up photos of a person with an activity show
   a softer face and shirt than the standing person's 2048×2048 textures. Most likely fix: in hyperlux, share
   one texture set among an assembly's parts; or keep one mesh and rewrite its vertices each frame, if
   hyperlux gains a call for that.
7. **The verifier and the executor can still disagree about reachability.**
   - The verifier calls a cell connected when a grid node within one step of it is in the pad's component.
     The executor snaps the cell to its nearest free node and needs that node.
   - A review built a grid where the two differ. No stored world has such a cell.
   - Most likely fix: let the executor snap to the nearest node in the pad's component within one step,
     the node the verifier used.
8. **near_wall seeds 1 and 2 pick the same spot** in Train-72. Two of the three near_wall worlds are
   duplicates. Fix: drop candidates within 1 m of an earlier seed's choice.
9. **Machine:**
   - The root disk (/, /tmp, /home) filled up to 0 bytes during the session, until someone freed about 68 GB.
     `env.sh` keeps caches, the venv and the outputs on /mnt/check.
   - All four GPUs report "HW Power Brake Slowdown: Active" (SM clock 423 of 2100 MHz). It only slows
     rendering.
   - Next to vLLM about 4.8 GB is free per GPU: one suite or one demo per GPU. A contact-sheet render next to a
     running suite ran out of memory once (the suite was not affected).
10. **HSSD scenes the code does not handle:**
    - Two do not load in hyperlux (`load_scene` raises): 103997940_171031257 and 104862384_172226319.
    - The floor test takes the most common hit height as the floor. In 103997478_171030525 a review found a
      pool surface that passes it. None of the six apartments has a pool.
    - Two-storey houses (for example 107734158_175999998): since b9b5f35 an upstairs sample finds its own
      floor, and the floor test keeps the storey of the most common floor height. No two-storey house was
      run.
11. **The order of the shots is not part of the goal.** The goal is a set of captured facts, as in the
    guide, so "X, then Y" is met in either order. The LLM keeps the instruction's order; the search's
    shortest plan does not. Demo 08's first instruction above was flown by the search, which took the front
    photo first: it is on the way. The demo now asks for the front first. Most likely fix: an order between
    goal facts that the verifier checks on the order of the captures and the search keeps.
12. **The dolly check cannot tell a dolly zoom from a plain move back that starts close.** From about 1 m,
    where the soles are far below the frame, moving back without the zoom changes the person's size in the
    frame by 13.3–13.5% on the suite's dolly-zoom path, under the 0.15 limit. The guide's visible box has
    the same weakness. The lens itself is tested (`tests/test_trajectories.py`), and result.json keeps the
    whole-body change: 31–53% for such a move, at most 20% for the flown dolly zooms. Most likely fix:
    check the lens against the distance directly, or measure from the head top to a body point that stays
    in the frame, such as the shoulders.

Resolved since the first version of this report: the shot-size failures where furniture hides the legs
(your choice of the whole-body rule, 8fa554d), the flight summaries without minimum clearance and person
distance (15e0bb9), the 12 planning misses in the apartments (flown by the search fallback, 8293bdd), the
black streaks in the activities' hair (c36241a), and the dolly checks that measured the feet far below the
frame (e4ba87a).

## 6. How to rerun

```bash
cd /home/ruiyangw/GAVEL_drone
source env.sh                       # paths on /mnt/check, CUDA toolkit, LLM endpoint, thread caps

# The demo videos (outputs/demos/<NN>_<name>/ and outputs/demos/README.md); --only NAME ... for some of them
python -m camdrone.demos

# One run (writes outputs/<run_id>/result.json and llm_log.jsonl; starts the LLM server if none answers).
# --activity: stand (default), wave, dance, cheer, clap, stretch, phone, talk, sit, sit_wave;
# the seated ones need --placement seat. --save-video adds demo.mp4, onboard.mp4, third_person.mp4, photos.
python -m camdrone.run --instruction "Take a picture of me." --scene ProcTHOR-Train-72 --placement open --seed 0
python -m camdrone.run --instruction "Record a video orbiting me." --scene HSSD-102816786 --placement open \
    --activity dance --save-video --run-id my_dance

# A world on its own (outputs/worlds/<scene>/<placement>[_<activity>]_s<seed>/, with views.png and world.png)
python -m camdrone.sim.scene --scene ProcTHOR-Train-72 --placement seat --activity sit --seed 0

# The suite: 72 runs, no video; resumes where it stopped (outputs/eval/suite_llm_dynamic/summary.md)
python -m camdrone.eval --suite configs/suite.yaml

# The suite in the six HSSD apartments (outputs/eval/suite_HSSD-<id>_llm_dynamic/), one suite per GPU next to vLLM
for s in 102816786 104348082_171512994 105515430_173104494 106878945_174887058 106879080_174887211 108736872_177263607; do
    CUDA_VISIBLE_DEVICES=0 python -m camdrone.eval --suite configs/suite.yaml --scene HSSD-$s
done

# Only some instructions, keeping their numbers: the dolly-zoom reruns of section 3.1 (outputs/eval/dolly_<scene>/)
python -m camdrone.eval --suite configs/suite.yaml --instructions 7 --name dolly_ProcTHOR-Train-72
python -m camdrone.eval --suite configs/suite.yaml --scene HSSD-102816786 --instructions 7 --name dolly_HSSD-102816786

# Stills from a video
python scripts/stills.py outputs/demos/01_dance_orbit_photo/demo.mp4 stills.png 6 2

# Planning only, with the real LLM: the suite instructions and the 38 extra ones
PYTHONPATH=$PWD python scripts/m5_llm_planning.py
PYTHONPATH=$PWD python scripts/m5_llm_planning.py --instructions configs/extra_instructions.yaml --name m5_more

# Tracking without rendering on the M4 plan: MPPI, then plain setpoints; and the identification of MPPI's model
PYTHONPATH=$PWD python scripts/track_test.py --controller mppi
PYTHONPATH=$PWD python scripts/track_test.py --controller setpoint
PYTHONPATH=$PWD python scripts/sysid_raptor.py --seconds 600

# The activities, baked again with Blender as a Python module (writes assets/person/*.npz)
/mnt/check/ruiyangw/conda/envs/camdrone-blender/bin/python -I assets/person/build_activities.py \
    /mnt/check/ruiyangw/gavel_drone/human_src/rocketbox [ACTIVITY ...]

# Unit tests
python -m pytest -q -p no:cacheprovider tests

# The LLM server by hand, and stopping it when done
bash scripts/llm_server.sh start
bash scripts/llm_server.sh stop
```
