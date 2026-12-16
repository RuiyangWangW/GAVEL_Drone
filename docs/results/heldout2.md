# heldout2

240 runs. Right answer (filmed as asked, or correctly said what is impossible): 227 (94.6%).

| Category | Runs | Meaning |
|---|---|---|
| success | 41 | every requested shot filmed, in order, and passed its checks |
| reported | 25 | part of the request is beyond the drone; it said so and filmed the rest |
| refused | 161 | read correctly, but a view is really blocked; refused with the closest alternative |
| misread | 12 | the goal differs from the truth |
| flight | 0 | stopped in flight |
| poor shot | 1 | a shot failed its checks |
| software error | 0 | the program failed |

Of the 12 misread runs, 3 still filmed exactly what was asked.

Not run: 120 cases without a usable spot: 20 x no seat fits the seated pose (15 seat objects, 0 with a seat and a backrest); 30 x no start pad candidate; 30 x no start pad with a clear take-off column; 20 x no seat fits the seated pose (4 seat objects, 4 with a seat and a backrest); 10 x no seat fits the seated pose (2 seat objects, 2 with a seat and a backrest); 10 x no seat fits the seated pose (3 seat objects, 3 with a seat and a backrest).

| Person | Runs | success | reported | refused | misread | poor shot |
|---|---|---|---|---|---|---|
| cheer | 40 | 7 | 6 | 25 | 2 | 0 |
| clap | 20 | 5 | 1 | 13 | 1 | 0 |
| dance | 10 | 0 | 0 | 10 | 0 | 0 |
| phone | 30 | 8 | 2 | 17 | 2 | 1 |
| sit_wave | 10 | 0 | 0 | 9 | 1 | 0 |
| stand | 40 | 10 | 8 | 21 | 1 | 0 |
| talk | 30 | 6 | 3 | 19 | 2 | 0 |
| wave | 60 | 5 | 5 | 47 | 3 | 0 |

| Scene | Runs | success | reported | refused | misread | poor shot |
|---|---|---|---|---|---|---|
| HSSD-102344469 | 10 | 3 | 1 | 6 | 0 | 0 |
| HSSD-102816216 | 20 | 5 | 1 | 12 | 2 | 0 |
| HSSD-103997799_171031002 | 20 | 0 | 1 | 19 | 0 | 0 |
| HSSD-104862660_172226844 | 10 | 3 | 2 | 4 | 1 | 0 |
| HSSD-105515286_173104287 | 30 | 3 | 4 | 21 | 2 | 0 |
| HSSD-106366104_174226332 | 30 | 8 | 4 | 15 | 3 | 0 |
| HSSD-106366263_174226557 | 20 | 0 | 0 | 20 | 0 | 0 |
| HSSD-108736611_177263226 | 30 | 0 | 5 | 24 | 1 | 0 |
| ProcTHOR-Train-11 | 30 | 10 | 4 | 15 | 1 | 0 |
| ProcTHOR-Train-198 | 20 | 4 | 1 | 15 | 0 | 0 |
| ProcTHOR-Train-9 | 20 | 5 | 2 | 10 | 2 | 1 |

| Spot | Runs | success | reported | refused | misread | poor shot |
|---|---|---|---|---|---|---|
| random | 230 | 41 | 25 | 152 | 11 | 1 |
| seat | 10 | 0 | 0 | 9 | 1 | 0 |

Flight (66 flights): largest tracking error 0.120 m, largest tilt 10.2 deg, closest to furniture 0.40 m, closest to the person's moving body 0.48 m, mean duration 39.8 s.

## Failures

- misread x3: "Begin in front of me and arc round till you're side-on, left or right, your call. Wide framing." read as [arcright from front to far left/right]; truth [arcright from front to far left ] or [ arcleft from front to far right]
- misread x5: "Running order, all video apart from the last. One, static, from the front, waist-up. Two, from there push in to a close-up. Three, rise, eye level to high angle. Four, a still from behind." read as [hold at medium front; pushin from medium to close front; rise from eye to close high front; photo at back]; truth [hold at medium front; pushin from medium to close front; rise from eye to high; photo at back]; filmed as asked anyway in 3
- misread x4: "Clip of me chopping onions from either side, then keep up with me while I walk the plates over to the table." read as [hold at left/right; hold at left/right] + cannot: ['keep up with me while I walk the plates over to the table']; truth [hold at left/right] + a part it cannot do
- poor shot: ProcTHOR-Train-9/random_phone_s2/04: "Boom up from knee height until you're looking down at the top of my head. Stay in front of me.": [('RISE', 'shot_size', {'pass': False, 'dist': 'close', 'box_height': 1.167, 'cut_bottom': True, 'head_in_frame': True, 'head_visible': False, 'visible_box_height': 0.489})]

Blocked shots in the correct refusals: dollyzoom from far (8), orbit at eye (8), pullout from medium to far right (7), photo at front (7), orbit at far (7), hold at back (6), orbit (6), dollyzoom from close to front (5), rise from low to eye front (5), arcright from left to right (4), arcright from right to far front (4), arcright from back to low front (4), lower at low back (4), rise at high (4), pullout from medium to far back (4), photo at close (4), pushin at left (4), arcright from right to medium left (4), photo at close front (4), dollyzoom from medium to back (4), lower from high to far low (4), arcleft from right (4), dollyzoom at eye left (4), hold at low (4), arcright from front to back (4), pushin from far to medium right (4), photo at far front (3), pushin at close right (3), lower from high to far low front (3), hold at far low front (3), pushin from far to close eye (3), arcright from left to back (3), lower from high to eye right (3), arcleft from left to right (3), arcleft from back to medium left (3), dollyzoom from close to back (3), pullout from close to back (3), pushin at close front (3), hold at far eye (3), arcright from front to eye left (3), orbit at low (3), photo at eye/high front (3), arcleft from left to front (3), arcleft from right to back (3), arcleft from front to right (2), lower from high to eye (2), photo at medium left (2), hold at front (2), orbit at close (2), photo at high (2), dollyzoom from medium to right (2), pullout from close to left (2), rise at far left/right (2), lower from eye to close low front (2), orbit at high (2), pullout (2), photo at low/high (2), pushin at close left (2), hold at close/medium front/left/right (2), rise from low to high front (2), photo (2), hold at right (1), pullout from close to far (1), photo at low left (1), rise from low to high left (1), arcright from back to eye right (1), pushin from far to medium (1), pullout from close (1), dollyzoom at eye (1), arcright at close (1), rise at back (1), pullout at far (1), hold at close eye (1), rise (1), lower (1), photo at close left (1), photo at far (1).
