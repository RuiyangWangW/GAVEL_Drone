# Suite summary

Scene ProcTHOR-Train-72, planner llm, mode dynamic, 72 runs (12 instructions x 2 placements x 3 seeds).

## Outcomes by instruction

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

## Outcomes by placement

| Placement | success | infeasible | execution_failed | check_failed | error |
|---|---|---|---|---|---|
| open | 34 | 2 | 0 | 0 | 0 |
| near_wall | 24 | 12 | 0 | 0 | 0 |

## Feasibility (BFS ground truth)

| Search says | Pipeline says | Meaning | Count |
|---|---|---|---|
| Reachable | success | Correct | 58 |
| Reachable | success with the search's plan | The planner missed; the search's plan was flown (listed below) | 0 |
| Reachable | anything else | A miss (listed below) | 0 |
| Unreachable | infeasible | Correct refusal | 14 |
| Unreachable | success | A verifier bug (must be zero) | 0 |

## Planning

- First plans valid before any repair (the unverified baseline): 57 of 72 (79%)
- Plans that needed a model-derived repair: 0 of 72 (0%)
- Plans that needed LLM feedback (more than one planning call): 15 of 72 (21%)
- Mean planning calls per run: 1.83
- Flown with the graph search's plan after the planner found none: 0 of 72
- Goal extraction: llm 72

## Goals against the suite table

- Extracted goal equals the expected goal: 66 of 72
- The feasibility table above uses the extracted goal. Mismatches, with the search's verdict on both goals:
  - #9 near_wall seed 0: extracted rise() (reachable True), expected rise(level=high) (reachable True)
  - #9 near_wall seed 1: extracted rise() (reachable True), expected rise(level=high) (reachable True)
  - #9 near_wall seed 2: extracted rise() (reachable True), expected rise(level=high) (reachable True)
  - #9 open seed 0: extracted rise() (reachable True), expected rise(level=high) (reachable True)
  - #9 open seed 1: extracted rise() (reachable True), expected rise(level=high) (reachable True)
  - #9 open seed 2: extracted rise() (reachable True), expected rise(level=high) (reachable True)

## Flight

- Flights: 58; largest tracking error 0.103 m; mean RMS tracking error 0.035 m
- Mean flight duration 29.3 s
- Largest tilt 8.7 deg; mean RMS roll/pitch rate 6.4 deg/s
- Closest to an obstacle 0.449 m (outside take-off and touch-down); closest to the person 0.925 m

## Failed cases

- #3 near_wall seed 0 (correct refusal): infeasible - blocked_cell: ARCLEFT from (far, right, high) is blocked: the cell (far, back, high) is not free
- #3 near_wall seed 1 (correct refusal): infeasible - blocked_cell: LOWER from (far, left, high) is blocked: the cell (far, left, eye) is not free
- #3 near_wall seed 2 (correct refusal): infeasible - unmet goals: {'person': 'person_1', 'shot': 'photo', 'view': {'dist': 'far', 'side': 'back'}}
- #3 open seed 1 (correct refusal): infeasible - blocked_cell: PULLOUT from (medium, back, high) is blocked: the cell (far, back, high) is not free
- #3 open seed 2 (correct refusal): infeasible - blocked_cell: PULLOUT from (medium, back, low) is blocked: the cell (far, back, low) is not free
- #6 near_wall seed 0 (correct refusal): infeasible - blocked_segment: ORBIT at dist far, level low is blocked: the arc from (far, front, low) to (far, left, low) is blocked by an obstacle
- #6 near_wall seed 1 (correct refusal): infeasible - blocked_cell: ORBIT at dist far, level low is blocked: the cell (far, left, low) is not free
- #6 near_wall seed 2 (correct refusal): infeasible - blocked_cell: ORBIT at dist far, level low is blocked: the cell (far, left, low) is not free
- #10 near_wall seed 0 (correct refusal): infeasible - blocked_segment: ORBIT at dist far, level eye is blocked: the arc from (far, front, eye) to (far, left, eye) is blocked by an obstacle
- #10 near_wall seed 1 (correct refusal): infeasible - blocked_cell: ORBIT at dist medium, level low is blocked: the cell (medium, back, low) is not free
- #10 near_wall seed 2 (correct refusal): infeasible - blocked_cell: ORBIT at dist medium, level low is blocked: the cell (medium, back, low) is not free
- #12 near_wall seed 0 (correct refusal): infeasible - blocked_cell: ARCRIGHT from (far, left, high) is blocked: the cell (far, back, high) is not free
- #12 near_wall seed 1 (correct refusal): infeasible - blocked_cell: ARCRIGHT from (close, left, eye) is blocked: the cell (close, back, eye) is not free
- #12 near_wall seed 2 (correct refusal): infeasible - blocked_cell: ARCRIGHT from (close, left, eye) is blocked: the cell (close, back, eye) is not free
