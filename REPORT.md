# Camera drone: final report

## 1. Status

- **Last milestone passed: M7.** Every milestone check was run. One clause failed: M5's "at least one
  model-derived repair". The real LLM never produced a plan that needed one. Across 1023 planning runs with
  Qwen3.8-27B there are 0 repairs. The rest of M5 passed, including LLM feedback (15 of 72 suite runs).
- **Mode: dynamic.**
  - The x500 flies in hyperdrone's dynamics with RAPTOR position control, on the CPU.
  - MPPI tracks the offline reference of each primitive. You asked for this; the guide sends the reference
    to the controller directly.
  - Kinematic mode was never needed as a fallback.
- **LLM: Qwen3.8-27B on this machine.**
  - Served by vLLM: 4 GPUs, temperature 0, JSON-schema structured output.
  - Every suite, showcase and planning run here used the real LLM.
  - The mock planner was used for the tests, the milestones before M5, one debug run and six preview
    flights in the apartments (section 3.4). None of these is counted in any result.
- **Furnished apartments (added at your request, section 3.4):** the same suite in six HSSD apartments,
  432 runs with the real LLM. 0 verifier bugs and 0 errors. 60 runs fail a shot-size check: furniture hides
  the person's legs from cells the guide's visibility rule counts as free.
- **Person: a downloaded model, not the mannequin.**
  - Microsoft Rocketbox `Male_Adult_06` (MIT licence), converted to `assets/human.glb`, 1.70 m tall.
  - Source and licence are in `assets/SOURCES.md`.

| Milestone | Check | Result | Commit |
|---|---|---|---|
| M0 | Renderer benchmark and notebook | OptiX backend, 205,186 frames/s; notebook video and stills checked by eye | 5d502d4 |
| M1 | Symbolic unit tests | All pass. Today: 586 test cases in 169 test functions | 91256e8 |
| M2 | Scene setup, six worlds, views still | Six Train-72 worlds; person visible from every unblocked side | 073351e |
| M3 | Mock plan (orbit, push-in, photo), kinematic | Every check passes | 7904f76 |
| M4 | Same plan, dynamic | Max tracking error 0.142 m, RMS 0.052 m, no monitor stop, every check passes | 9854278 |
| M5 | Real LLM on every suite instruction | Extraction, planning and verification: pass. LLM feedback: pass. Model-derived repair: **not met** | 641a01f |
| M6 | Whole suite without video, summary.md | 72 of 72 cases ran; 0 verifier bugs | be384b8 |
| M7 | Showcase with both videos and stills | Pass (section 2) | 3174e19 |

Four more commits:
- **9ce1204** holds the fixes from two independent reviews of the simulator code. The final suite and
  the showcase ran on it.
- **7bf71ad** adds furnished HSSD apartments (section 3.4).
- **b9b5f35** fixes what the first apartment runs showed (section 3.4). The six apartment suites ran on it.
- **12827e9** applies an independent review of b9b5f35: the third-person camera rule and the emergency
  connector. It changes no suite outcome.

## 2. Showcase

- **Instruction (#10):** "Record a video orbiting me, then take a full-body photo." ProcTHOR-Train-72,
  open placement, seed 0, dynamic mode, real LLM.
- **Verified plan:** the LLM's first plan, one call, no repair.
  `TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, ORBIT(person_1), STOPRECORDING, PULLOUT(person_1), TAKEPHOTO(person_1), LAND`
- **Videos:** `outputs/m7_showcase/onboard.mp4` and `outputs/m7_showcase/third_person.mp4`.
  - `outputs` links to `/mnt/check/ruiyangw/gavel_drone/outputs`.
  - The instruction is in `outputs/m7_showcase/instruction.txt`.
- **Checks:** both pass.
  - ORBIT: 360.3° sweep; the person is visible and centred in all 128 checked frames.
  - The photo is a far shot with the whole body in frame.
  - Max tracking error 0.100 m, RMS 0.034 m, flight 47 s.
- **Stills, looked at one by one** (`docs/showcase/`):
  - Onboard: the person is in frame in all five stills.
  - Third-person: the stills and a twelve-frame sheet of the orbit show the drone circling the person and
    ending on its landing gear on the pad.

## 3. Suite results

### 3.1 Final suite run

ProcTHOR-Train-72, real LLM, dynamic mode, 72 runs (12 instructions × 2 placements × 3 seeds), commit
9ce1204. The full summary is in `docs/suite_summary.md`.

| # | Instruction | success | infeasible | execution_failed | check_failed | error |
|---|---|---|---|---|---|---|
| 1 | Take a picture of me. | 6 | 0 | 0 | 0 | 0 |
| 2 | Take a close-up photo of me from my left. | 6 | 0 | 0 | 0 | 0 |
| 3 | Take a full-body picture of me from behind. | 1 | 5 | 0 | 0 | 0 |
| 4 | Get a portrait of me from above. | 6 | 0 | 0 | 0 | 0 |
| 5 | Record a short video of me. | 6 | 0 | 0 | 0 | 0 |
| 6 | Record a video orbiting me. | 3 | 3 | 0 | 0 | 0 |
| 7 | Film a dolly zoom on me. | 6 | 0 | 0 | 0 | 0 |
| 8 | Record a video that pushes in to a close-up. | 6 | 0 | 0 | 0 | 0 |
| 9 | Record a video that rises above me. | 6 | 0 | 0 | 0 | 0 |
| 10 | Record a video orbiting me, then take a full-body photo. | 3 | 3 | 0 | 0 | 0 |
| 11 | Take a photo of me from the front, then record a video arcing right. | 6 | 0 | 0 | 0 | 0 |
| 12 | Capture me from behind. | 3 | 3 | 0 | 0 | 0 |

| Placement | success | infeasible | execution_failed | check_failed | error |
|---|---|---|---|---|---|
| open | 34 | 2 | 0 | 0 | 0 |
| near_wall | 24 | 12 | 0 | 0 | 0 |

| Search says | Pipeline says | Meaning | Count |
|---|---|---|---|
| Reachable | success | Correct | 58 |
| Reachable | anything else | A miss | 0 |
| Unreachable | infeasible | Correct refusal | 14 |
| Unreachable | success | A verifier bug (must be zero) | 0 |

**Planning:**
- First LLM plans valid before any repair (the unverified baseline): **57 of 72 (79%)**.
- Model-derived repairs: 0 of 72.
- Runs that needed LLM feedback: 15 of 72. Mean planning calls per run: 1.83.
- All 14 refusals used the 5 calls. One run, #3 open seed 0, found a valid plan on its fifth call.
- Every goal was extracted by the LLM in one call; the rule-based fallback was never used.

**Goals against the suite table:** 66 of 72 extracted goals equal the guide's.
- The 6 mismatches are all #9 ("rises above me"): extracted `rise()` instead of `rise(level=high)`.
- Both goals are reachable in all six worlds, so the outcome is the same.

**Flight:**
- 58 flights. Largest tracking error 0.151 m (the monitor limit is 0.5 m); mean RMS 0.039 m, worst run's
  RMS 0.047 m.
- Mean flight 27.4 s. No monitor stop.
- All 67 per-shot checks of the successful runs passed.

**Refusals:**
- All 14 are blocked cells or arcs at the back of the person or on the far ring:
  - 12 in near_wall: #3, #6, #10 and #12 in each of the three seeds.
  - 2 in open: #3 in seeds 1 and 2.
- The verifier's reason for each is listed in `docs/suite_summary.md`.

**Earlier suite runs:** the suite ran three times, each with all 72 cases.
- The first two ran on commit 641a01f; the second also had the first round of review fixes in the working
  tree. The third ran on 9ce1204.
- Outcomes and planning numbers were the same every time: 58 / 0 / 14 / 0, 57 first plans valid, 15
  feedback runs. The LLM runs at temperature 0.
- The largest tracking error fell with the fixes, from 0.410 m to 0.152 m to 0.151 m. Mean RMS went
  from 0.060 m to 0.040 m to 0.039 m.

### 3.2 Planning-only runs with the real LLM

These runs plan and verify only; nothing flies. Same scene, seed 0, both placements.

| Set | Runs | First plans valid | LLM feedback | Repairs | Verdict agrees with the search |
|---|---|---|---|---|---|
| M5: the 12 suite instructions (`docs/m5_summary.md`) | 24 | 19 | 5 | 0 | 24 of 24 |
| 38 more instructions, written before the run (`configs/extra_instructions.yaml`, `docs/m5_more_summary.md`) | 76 | 50 | 26 | 0 | 72 of 76 |

The 4 disagreements in the second set are misses: the search finds a plan and the LLM does not within 5
calls. Section 5 covers them.

Real-LLM planning runs in total:
- Train-72: 24 + 76 + 8 earlier phrasings + 3 × 72 suite runs + 2 showcase runs + 1 debug run
  (`outputs/debug/disk_test_llm`) = 327.
- HSSD apartments: 432 final suite runs + 264 superseded ones (section 3.4) = 696.
- 1023 in all. None needed a model-derived repair.

### 3.3 Showcase run

See section 2.

### 3.4 Furnished apartments (HSSD)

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

**Runs.**
- The 72-case suite in each scene, with the real LLM in dynamic mode: 432 runs on commit b9b5f35.
- Command: `python -m camdrone.eval --suite configs/suite.yaml --scene HSSD-<id>`.
- Summaries: `docs/hssd/`.
- Two placements fell back to the plain largest clearance because no candidate had 2.45 m:
  102816786 open seed 2 and 104348082 open seed 1.
- Ceilings are 2.78–3.63 m, so the high level stays 2.2 m everywhere.
- Before the suites, one flight of #10 with video and a mock plan ran in each apartment
  (`outputs/hssd_preview`), to look at stills. Those flights are not counted.
- 23 records in the middle of two suites are marked `-dirty`: 11 in 102816786 (03_near_wall_s1 to
  01_near_wall_s2) and all 12 of 106879080 near_wall seed 1.
  - I edited the working tree while they ran, then set the edits aside until the suites ended.
  - Both processes had loaded the code and the config of b9b5f35 at the start, so they ran b9b5f35.

| Scene | success | correct refusal | miss (planning) | check_failed | execution_failed, error |
|---|---|---|---|---|---|
| 102816786 | 58 | 11 | 3 | 0 | 0 |
| 104348082_171512994 | 48 | 14 | 2 | 8 | 0 |
| 105515430_173104494 | 40 | 18 | 3 | 11 | 0 |
| 106878945_174887058 | 57 | 14 | 0 | 1 | 0 |
| 106879080_174887211 | 37 | 12 | 3 | 20 | 0 |
| 108736872_177263607 | 34 | 17 | 1 | 20 | 0 |
| **All six** | **274** | **86** | **12** | **60** | **0** |
| Train-72, final suite | 58 | 14 | 0 | 0 | 0 |

| Search says | Pipeline says | Count |
|---|---|---|
| Reachable | success | 274 |
| Reachable | anything else | 72: 60 check_failed, 12 planning misses |
| Unreachable | infeasible (correct refusal) | 86 |
| Unreachable | success (verifier bug) | 0 |

| # | Instruction | success | check_failed | correct refusal | miss |
|---|---|---|---|---|---|
| 1 | Take a picture of me. | 28 | 8 | 0 | 0 |
| 2 | Take a close-up photo of me from my left. | 30 | 0 | 6 | 0 |
| 3 | Take a full-body picture of me from behind. | 8 | 0 | 26 | 2 |
| 4 | Get a portrait of me from above. | 29 | 7 | 0 | 0 |
| 5 | Record a short video of me. | 28 | 8 | 0 | 0 |
| 6 | Record a video orbiting me. | 13 | 4 | 18 | 1 |
| 7 | Film a dolly zoom on me. | 27 | 8 | 0 | 1 |
| 8 | Record a video that pushes in to a close-up. | 36 | 0 | 0 | 0 |
| 9 | Record a video that rises above me. | 29 | 7 | 0 | 0 |
| 10 | Record a video orbiting me, then take a full-body photo. | 12 | 5 | 19 | 0 |
| 11 | Take a photo of me from the front, then record a video arcing right. | 18 | 10 | 2 | 6 |
| 12 | Capture me from behind. | 16 | 3 | 15 | 2 |

**Planning:**
- First plans valid: 309 of 432 (72%; Train-72: 79%).
- LLM feedback: 123 runs. Mean planning calls per run: 2.06 (Train-72: 1.83).
- Repairs: 0.
- Goals equal the suite's in 396 of 432. The 36 others are all #9 extracted as `rise()`, as in Train-72.
- All 1324 LLM replies parsed.

**Flight:**
- 334 flights. No monitor stop and no emergency landing.
- Largest tracking error 0.342 m. In all other scenes the largest is 0.178 m; mean RMS per scene is
  0.038–0.042 m.
- The 0.342 m is in every flight from 108736872 near_wall seed 0. A replay shows where:
  - NAVIGATETO passes between furniture and the person: 0.43 m of clearance on the reference, the person
    0.93–1.12 m away.
  - The drone falls 0.34 m behind along the path there. The likely cause is MPPI's obstacle cost (from
    0.40 m) and person cost (from 0.95 m), which both apply in that gap.
  - The error is below 0.1 m 0.8 s after the peak and below 0.05 m 1.8 s after it.
  - It flew no closer than 0.386 m to an obstacle.

**Check failures: furniture hides the legs.**
- All 63 failed per-shot checks (in 60 runs) are shot size:
  - 52 medium shots whose person box does not reach the bottom of the frame;
  - 11 far shots whose box is below 50% of the frame height.
- From each free medium and far cell I tested whether the person's axis is in sight at the hips (0.53 of
  the height), knees (0.28) and shins (0.10), counting a ray that hits the person as seen
  (`scripts/leg_occlusion.py`).

| Shot's end cell | shot size passed | shot size failed |
|---|---|---|
| medium or far, lower legs in sight | 194 | 0 |
| medium or far, lower legs hidden | 48 | 63 |
| close (not tested) | 75 | 0 |

- Every failure has hidden lower legs. Still, 48 of the 111 shots from such cells pass, where one leg or
  the thighs reach the frame edge.
- The hips were in sight in 62 of the 63; the knees were hidden in 61.
- Hidden lower legs affect 104 of the 376 free medium and far cells in the six apartments, against 9 of 98
  in Train-72. No Train-72 suite shot ends in one.
- The views stills of the worlds show it. I looked at three:
  - an armchair in front of the legs (108736872 open seed 1, front);
  - a sofa back up to the hips (105515430 near_wall seed 0, front);
  - a sofa that covers one leg from the front, where the check passed, and both legs from the left, where
    it failed (104348082 open seed 0).
- Why the verifier allows these shots: the guide's free-cell rule needs 2 of head, chest and hips visible.
  Nothing below the hips is tested. See open problem 4.

**Planning misses (12):** the search finds a plan; the LLM does not within 5 calls.

| Instruction | Misses | What the LLM does | What the search does |
|---|---|---|---|
| #11 photo from the front, then arc right | 6 | Takes the photo first, then arcs right from the front into a blocked left cell. Changes level or distance (in 3 of 30 calls it arcs left instead, which misses the goal), never the order or the start side | Arcs left first and right back to the front before the photo, or arcs at the close ring |
| #3, #12 from behind | 4 | Goes around at medium, at far or high | Pushes in and goes around at the close ring, or arcs at medium before pulling out |
| #6 orbit | 1 | Tries medium-high, far-eye, far-high, close-eye, one per call | Close and high |
| #7 dolly zoom | 1 | Starts from each side at medium | Pushes in first |

These are the patterns of the 38 extra instructions (open problem 3).

**First apartment runs, superseded.** They ran on 7bf71ad (264 runs) and showed four problems, fixed in
b9b5f35:
- 8 errors, "no grid path", in 108736872 near_wall seed 1. World connectivity ignored the 0.9 m disc around
  the person that grid paths avoid, which cut 6 cells, home among them, from the pad (section 4, connectivity).
- Four suites ran two per GPU next to vLLM. Three of them died of GPU memory exhaustion after 12–24 cases.
  The check-renderer cache now keeps one world, and each GPU runs one suite.
- The third-person camera could sit behind a wall (section 4).
- The floor ray started at an absolute height (section 4, floor test).

Their records are in `outputs/superseded_7bf71ad/`. 256 of the 264 runs have the same outcome in the final
runs, and the 0.342 m tracking error recurs. The 8 errors became 6 successes and 2 correct refusals.

**Third-person cameras of the stored apartment worlds.** These worlds were built on b9b5f35. With 12827e9's
rule, 18 of the 36 cameras would move by 0.35–3.8 m. No suite run renders this camera. Delete a world folder
to rebuild it with the current rule.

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
    2 of the 18 apartment open worlds (section 3.4).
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
  - The six Train-72 worlds get the same camera as before, so the showcase world is what the current code
    builds.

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
  - One package beyond the guide's install line: foundation-policy 1.0.1. Only the M0 notebook script uses it.
- **`load_scene` fidelity:**
  - "low" for placement, affordances, the check renderer and the MPPI clearance field.
  - "high" only for the video renderer and the views still.
  - The person and the drone are loaded with `load_assembly(path, fidelity=...)`.
- **Renderer calls:**
  - `renderer.update()` is called only on the video renderer. On renderers without overlays it raises.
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
- **Onboard camera:** placed 0.10 m below the drone, looking at the aim point (the guide's gimbal), not
  the notebook's body-fixed `camera_bases`.
- **Renderer notebook:** there is no `examples/Renderer.ipynb` in the package. The notebook titled "HyperDrone
  Renderer" is `rl_tools/docs/hyperdrone/src/HyperLuxDrone.ipynb`; `scripts/m0_renderer_notebook.py` is its
  script copy.
- **GPU for the renderer:** the code sets no `CUDA_VISIBLE_DEVICES`, and the Train-72 runs ran unpinned.
  vLLM takes all four GPUs at 0.80 memory utilisation, which leaves about 4.8 GB on each; one process's
  renderers fit there. Each apartment suite was pinned to one GPU by its launch script, since two suites per
  GPU did not fit (section 3.4).
- **Frames:** the code takes the simulator and scene frames as the same (gravity −z, read from the source)
  and does not run a separate hover test. The suite flights track scene-frame references to within
  0.151 m, which would fail if the frames differed.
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
    - setpoint smoothness.
  - On the M4 plan without rendering: max error 0.092 m and RMS 0.035 m, against 0.78 m and 0.30 m when the
    reference is sent as plain setpoints.
- **Obstacle cost threshold.** The obstacle cost starts at 0.40 m of clearance, or 5 cm below the
  reference's own clearance, so MPPI may move the drone from a 0.45 m reference to 0.40 m at no cost.
  Neither the minimum clearance actually flown nor the minimum person distance is written to result.json.
- **Speeds are averages.** Each segment's duration is distance divided by the table speed, with a min-jerk
  profile, so the peak speed is 1.875 times the table value: about 0.94 m/s on ORBIT and 1.5 m/s on
  NAVIGATETO.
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
    eye-level cell. In the six worlds every free off-eye cell has such a chain, and the final suite used one
    13 times.
  - A home off eye level is reached the same way.
  - The fallback, a straight segment to a clear grid node within 1.5 m, never ran. On a path the drone
    faces its direction of travel and turns at 90°/s at corners.
- **Grid path ends.** When an endpoint's own grid node is blocked, the shortest-path search starts or ends
  at the nearest free grid node instead. The path flown leaves that node out and runs from the real
  endpoint straight to the next node. This happened once in the final suite: #11 open seed 0, LAND from (medium, left, eye), with
  the node 0.19 m away.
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
- **Emergency landing.**
  - After a monitor stop the drone hovers 1 s, then lands from where it is.
  - If the pad is within 1.5 m and the move is clear in the 3-D field: straight over the pad, at
    min(its height, eye height).
  - Otherwise: a clear straight segment to a free grid node within 1.5 m, then the grid path. Since
    12827e9 only nodes with a grid path to the pad count. Before, the node could lie in a pocket that the
    disc around the person cuts off; a review found such pockets in six apartment worlds.
  - With neither, the drone keeps hovering and result.json says so.
  - No run in the final suite or the showcase needed it.

### Planning and the LLM

- **The extracted goal is kept in result.json** (`goal`, `goal_extraction`) instead of goal.json. A
  default run writes only result.json and llm_log.jsonl.
- **The suite file carries the guide's expected goal for each instruction.** summary.md compares the
  extracted goal with it and runs the search on both. The four-cell table uses the extracted goal.
- **Exceptions:**
  - The suite runner records any exception in a run as outcome "error" and reruns those cases when the
    suite is resumed. Never in the final runs; 8 times in the superseded apartment runs (section 3.4), which
    were run again from scratch, not resumed.
  - A failed goal-extraction call ends in the rule-based extractor.
- **A malformed plan reply** is a verifier failure at index 0, sent back as feedback; it uses one of the 5
  calls. There is no separate single retry. It never happened: all 3045 logged LLM replies parsed. That is
  949 before the apartment suites and 2096 in them.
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
  - In `scripts/llm_server.sh`: the server flags. In `env.sh`: the thread caps.

### Fallbacks

| Fallback | Used? |
|---|---|
| Suite scene Train-72 instead of Train-1 (risk table) | Yes, every run |
| Dynamics on the CPU | Yes, every flight |
| LLM feedback replanning | 15 of 72 suite runs |
| Lattice route to eye level before a grid path | 13 times in the final Train-72 suite (not counted in the apartments) |
| Cell connected through a neighbour grid node | 5 cells in Train-72; 1 suite flight visits one (not counted in the apartments) |
| Nearest free grid node at a path end | Once in the final Train-72 suite (#11 open seed 0, LAND; not counted in the apartments) |
| Straight connector to the grid, home off eye level | Never |
| Rule-based goal extraction; schema retry | Never |
| Malformed-plan feedback | Never |
| Box mannequin | Never |
| Lowering the high level for a low ceiling | Never (ceilings 3.72 m in Train-72, 2.78–3.63 m in the apartments) |
| Open placement without a 2.45 m candidate | Never in Train-72; 2 of the 18 apartment open worlds (102816786 seed 2, 104348082 seed 1) |
| Emergency landing and its connectors | Never in the final suites or the showcase (once in the first M4 attempt, `outputs/m4_dynamic_try1`, on older code) |
| Kinematic mode, lower speeds, longer settle, external RAPTOR policy | Never |
| Renderer backend VULKAN or GENERIC | Never (OptiX throughout) |
| Starting the LLM server from a run | Never (the server was already up) |
| Error outcome | Never in the final runs; 8 in the superseded apartment runs (section 3.4) |
| Resume of a suite | Never (the superseded apartment suites were run again from scratch) |

## 5. Open problems

1. **The M5 repair clause is not met.**
   - Evidence: 0 model-derived repairs in 1023 real-LLM planning runs (section 3.2).
   - The model always writes TAKEOFF and NAVIGATETO, wraps moves in STARTRECORDING/STOPRECORDING, never takes
     a photo while recording, and ends landed. Those are exactly the mistakes the repairs fix.
   - Most of its failures are blocked cells and arcs: 328 of 363 failing calls in the 327 Train-72 runs. The
     rest are unmet goals (32) and moves off the lattice (3). All go back to the LLM as feedback (77 runs).
   - The repairs are covered only by unit tests with hand-written plans (`tests/test_symbolic.py`, and the
     repair tests in `tests/test_acceptance.py`).
   - Most likely fix: none is needed in the pipeline. To see a repair in a real log, the planner prompt would
     have to omit the preconditions, against the guide's prompt contents, or use a weaker model.
2. **Goal extraction drops a stated level on moves.**
   - "Record a video that rises above me" gives `rise()`, not `rise(level=high)`, in all 6 suite runs. The
     outcome is the same in these worlds.
   - The extra instructions show related slips:
     - "Video me arcing right from my front to my left" gives `arcright(side=front)`, the start side, where
       a move's view is where it ends.
     - "Take a photo of me while you film me orbiting" drops the photo.
     - "Film a dolly zoom from the front, then land" adds a photo.
     - "Take a wide photo of me from behind" drops "wide".
   - Most likely fix: say in the goal prompt that a move's view is the view where the move ends, and add a
     worked example with a move and a level.
3. **Planning misses: 4 in the extra instructions, 12 in the apartments** (`docs/m5_more_summary.md`,
   section 3.4). The search finds a plan and the LLM does not within 5 calls. Between calls the LLM changes
   the level or distance, reverses an arc or adds arcs, and for the dolly zoom moves to another side. It
   never changes the order of the shots, and almost never moves the start of the recorded arc. The extra
   instructions:
   - **"Video me arcing right from my front to my left", both placements:** the goal says the arc must end
     at the front. In each placement the LLM gave the same plan in 4 of the 5 calls. The fifth also started
     the recorded arc at the front.
   - **"Take a photo from my right and a photo from my left", near_wall:** in calls 2–5 the LLM made three
     ARCRIGHTs from the right where two reach the left. The third enters the blocked back cell. It kept that
     plan although the feedback named the step. Call 1 arced left through the same blocked cell.
   - **"Take a wide photo of me from behind", open:** all five plans pulled out to far and went around the
     far ring. Calls 1–2 hit blocked far cells and calls 3–5 blocked far arcs. The goal does not ask for far,
     and a medium route exists.
   - Most likely fix: after the second failed call, add the free cells of the current ring to the feedback.
     The guide gives only the cells adjacent to the failing view.
4. **Furniture hides the legs from cells the verifier calls free** (section 3.4).
   - Evidence: in the six apartments, 60 of 432 runs fail a shot-size check. All 63 failed checks end at a
     cell from which the person's lower legs are hidden; no check with the legs in sight failed.
   - Cause: the guide's free-cell rule tests head, chest and hips and needs 2 of 3. A sofa back or an
     armchair in front of the legs passes it.
   - Most likely fix: at world setup, render each medium and far cell's view once and mark the cell not free
     when its shot-size check fails there. It uses the guide's own check, so a cell is free exactly when its
     shots can pass. Testing knees and shins instead would refuse 48 shots that passed.
5. **The verifier and the executor can still disagree about reachability.**
   - The verifier calls a cell connected when a grid node within one step of it is in the pad's component.
     The executor snaps the cell to its nearest free node and needs that node.
   - A review built a grid where the two differ. No stored world has such a cell.
   - Most likely fix: let the executor snap to the nearest node in the pad's component within one step,
     the node the verifier used.
6. **near_wall seeds 1 and 2 pick the same spot** in Train-72. Two of the three near_wall worlds are
   duplicates. Fix: drop candidates within 1 m of an earlier seed's choice.
7. **Flight summaries lack minimum clearance and minimum person distance.** MPPI's statistics are computed
   but not saved. Most likely fix: add both minima and a settle-timeout count to `flight` in result.json.
8. **Machine:**
   - The root disk (/, /tmp, /home) filled up to 0 bytes during the session, until someone freed about 68 GB.
     `env.sh` now keeps caches, the venv and the outputs on /mnt/check.
   - All four GPUs report "HW Power Brake Slowdown: Active" (SM clock 423 of 2100 MHz). It only slows
     rendering.
   - Two suites on one GPU next to vLLM (about 4.8 GB free per GPU) run out of GPU memory. Run one suite
     per GPU.
9. **HSSD scenes the code does not handle:**
   - Two do not load in hyperlux (`load_scene` raises): 103997940_171031257 and 104862384_172226319.
   - The floor test takes the most common hit height as the floor. In 103997478_171030525 a review found a
     pool surface that passes it. None of the six apartments has a pool.
   - Two-storey houses (for example 107734158_175999998): since b9b5f35 an upstairs sample finds its own
     floor, and the floor test keeps the storey of the most common floor height. No two-storey house was
     run.

## 6. How to rerun

```bash
cd /home/ruiyangw/GAVEL_drone
source env.sh                       # paths on /mnt/check, CUDA toolkit, LLM endpoint, thread caps

# One run (writes outputs/<run_id>/result.json and llm_log.jsonl; starts the LLM server if none answers)
python -m camdrone.run --instruction "Take a picture of me." --scene ProcTHOR-Train-72 --placement open --seed 0

# The suite: 72 runs, no video; resumes where it stopped (outputs/eval/suite_llm_dynamic/summary.md)
python -m camdrone.eval --suite configs/suite.yaml

# The showcase, then five stills from each video
python -m camdrone.run --instruction "Record a video orbiting me, then take a full-body photo." \
    --scene ProcTHOR-Train-72 --placement open --seed 0 --save-video --run-id m7_showcase
python scripts/stills.py outputs/m7_showcase/onboard.mp4 onboard_stills.png 5 3
python scripts/stills.py outputs/m7_showcase/third_person.mp4 third_person_stills.png 5 3

# The suite in the six furnished HSSD apartments (outputs/eval/suite_HSSD-<id>_llm_dynamic/), one suite
# per GPU when vLLM shares the GPUs
for s in 102816786 104348082_171512994 105515430_173104494 106878945_174887058 106879080_174887211 108736872_177263607; do
    python -m camdrone.eval --suite configs/suite.yaml --scene HSSD-$s
done

# Leg occlusion from the free medium and far cells, and at each failed shot-size check (section 3.4)
PYTHONPATH=$PWD python scripts/leg_occlusion.py outputs/eval HSSD-108736872_177263607

# Planning only, with the real LLM: the suite instructions and the 38 extra ones
PYTHONPATH=$PWD python scripts/m5_llm_planning.py
PYTHONPATH=$PWD python scripts/m5_llm_planning.py --instructions configs/extra_instructions.yaml --name m5_more

# Unit tests
python -m pytest -q -p no:cacheprovider tests

# The LLM server by hand, and stopping it when done
bash scripts/llm_server.sh start
bash scripts/llm_server.sh stop
```
