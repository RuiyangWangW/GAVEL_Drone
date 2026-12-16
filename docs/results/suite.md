# suite (development)

744 runs. Right answer (filmed as asked, or correctly said what is impossible): 742 (99.7%).

| Category | Runs | Meaning |
|---|---|---|
| success | 678 | every requested shot filmed, in order, and passed its checks |
| reported | 0 | part of the request is beyond the drone; it said so and filmed the rest |
| refused | 64 | read correctly, but a view is really blocked; refused with the closest alternative |
| misread | 0 | the goal differs from the truth |
| flight | 0 | stopped in flight |
| poor shot | 2 | a shot failed its checks |
| software error | 0 | the program failed |

Not run: 96 cases without a usable spot: 24 x no seat fits the seated pose (8 seat objects, 2 with a seat and a backrest); 24 x no seat fits the seated pose (15 seat objects, 7 with a seat and a backrest); 24 x no seat fits the seated pose (10 seat objects, 10 with a seat and a backrest); 24 x no seat fits the seated pose (24 seat objects, 19 with a seat and a backrest).

| Person | Runs | success | refused | poor shot |
|---|---|---|---|---|
| cheer | 84 | 79 | 5 | 0 |
| clap | 84 | 79 | 5 | 0 |
| dance | 84 | 79 | 5 | 0 |
| phone | 84 | 79 | 5 | 0 |
| sit | 36 | 24 | 11 | 1 |
| sit_wave | 36 | 24 | 11 | 1 |
| stand | 84 | 79 | 5 | 0 |
| stretch | 84 | 77 | 7 | 0 |
| talk | 84 | 79 | 5 | 0 |
| wave | 84 | 79 | 5 | 0 |

| Scene | Runs | success | refused | poor shot |
|---|---|---|---|---|
| HSSD-102816786 | 120 | 108 | 12 | 0 |
| HSSD-104348082_171512994 | 96 | 88 | 8 | 0 |
| HSSD-105515430_173104494 | 96 | 79 | 17 | 0 |
| HSSD-106878945_174887058 | 96 | 88 | 8 | 0 |
| HSSD-106879080_174887211 | 96 | 96 | 0 | 0 |
| HSSD-108736872_177263607 | 120 | 103 | 17 | 0 |
| ProcTHOR-Train-72 | 120 | 116 | 2 | 2 |

| Spot | Runs | success | refused | poor shot |
|---|---|---|---|---|
| open | 672 | 630 | 42 | 0 |
| seat | 72 | 48 | 22 | 2 |

Flight (680 flights): largest tracking error 0.107 m, largest tilt 8.9 deg, closest to furniture 0.38 m, closest to the person's moving body 0.48 m, mean duration 31.6 s.

## Failures

- poor shot: ProcTHOR-Train-72/seat_sit_s0/12: "Capture me from behind.": [('TAKEPHOTO', 'shot_size', {'pass': False, 'dist': 'medium', 'box_height': 0.756, 'cut_bottom': False, 'head_in_frame': True, 'head_visible': True, 'visible_box_height': 0.256})]
- poor shot: ProcTHOR-Train-72/seat_sit_wave_s0/12: "Capture me from behind.": [('TAKEPHOTO', 'shot_size', {'pass': False, 'dist': 'medium', 'box_height': 0.756, 'cut_bottom': False, 'head_in_frame': True, 'head_visible': True, 'visible_box_height': 0.256})]

Blocked shots in the correct refusals: photo at far back (38), orbit (8), photo at far (8), photo at close left (4), photo at back (4), arcright (2).
