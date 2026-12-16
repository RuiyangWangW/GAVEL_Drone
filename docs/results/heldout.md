# heldout

310 runs. Right answer (filmed as asked, or correctly said what is impossible): 265 (85.5%).

| Category | Runs | Meaning |
|---|---|---|
| success | 84 | every requested shot filmed, in order, and passed its checks |
| reported | 13 | part of the request is beyond the drone; it said so and filmed the rest |
| refused | 168 | read correctly, but a view is really blocked; refused with the closest alternative |
| misread | 44 | the goal differs from the truth |
| flight | 0 | stopped in flight |
| poor shot | 1 | a shot failed its checks |
| software error | 0 | the program failed |

Of the 44 misread runs, 5 still filmed exactly what was asked.

Not run: 50 cases without a usable spot: 20 x no start pad candidate; 10 x no seat fits the seated pose (26 seat objects, 25 with a seat and a backrest); 10 x no start pad with a clear take-off column; 10 x no seat fits the seated pose (9 seat objects, 4 with a seat and a backrest).

| Person | Runs | success | reported | refused | misread | poor shot |
|---|---|---|---|---|---|---|
| cheer | 30 | 4 | 0 | 21 | 4 | 1 |
| clap | 40 | 11 | 1 | 25 | 3 | 0 |
| dance | 50 | 19 | 2 | 24 | 5 | 0 |
| phone | 50 | 14 | 3 | 23 | 10 | 0 |
| sit_wave | 10 | 4 | 1 | 3 | 2 | 0 |
| stand | 20 | 3 | 2 | 11 | 4 | 0 |
| stretch | 30 | 5 | 1 | 18 | 6 | 0 |
| talk | 30 | 12 | 1 | 13 | 4 | 0 |
| wave | 50 | 12 | 2 | 30 | 6 | 0 |

| Scene | Runs | success | reported | refused | misread | poor shot |
|---|---|---|---|---|---|---|
| HSSD-102816051 | 30 | 10 | 2 | 14 | 4 | 0 |
| HSSD-104348010_171512832 | 20 | 7 | 0 | 9 | 4 | 0 |
| HSSD-106878915_174887025 | 30 | 11 | 2 | 13 | 4 | 0 |
| HSSD-107734080_175999881 | 30 | 7 | 1 | 17 | 5 | 0 |
| HSSD-107734158_175999998 | 30 | 3 | 0 | 24 | 3 | 0 |
| HSSD-107734479_176000442 | 30 | 8 | 1 | 17 | 3 | 1 |
| HSSD-108294624_176710203 | 20 | 5 | 1 | 11 | 3 | 0 |
| HSSD-108736851_177263586 | 30 | 4 | 2 | 19 | 5 | 0 |
| ProcTHOR-Train-16 | 20 | 5 | 1 | 10 | 4 | 0 |
| ProcTHOR-Train-160 | 30 | 11 | 2 | 13 | 4 | 0 |
| ProcTHOR-Train-41 | 20 | 3 | 1 | 13 | 3 | 0 |
| ProcTHOR-Train-65 | 20 | 10 | 0 | 8 | 2 | 0 |

| Spot | Runs | success | reported | refused | misread | poor shot |
|---|---|---|---|---|---|---|
| random | 300 | 80 | 12 | 165 | 42 | 1 |
| seat | 10 | 4 | 1 | 3 | 2 | 0 |

Flight (111 flights): largest tracking error 0.115 m, largest tilt 9.1 deg, closest to furniture 0.41 m, closest to the person's moving body 0.50 m, mean duration 34.2 s.

## Failures

- misread x6: "Wide pic of me from way up high, any side but the back." read as [photo at far high]; truth [photo at far high front/left/right]; filmed as asked anyway in 3
- misread x6: "Before you orbit me, take a picture of my face, and once the orbit is done, one from behind." read as [photo at close front; orbit; photo at back]; truth [photo at close; orbit; photo at back]
- misread x6: "Um, I guess, could you maybe come round from my right side to my back? As a video, I mean." read as [arcright from right to back]; truth [arcleft from right to back]
- misread x5: "I'd love a wide, eye-level video of my yoga from the side and, if it's no trouble, a photo from overhead." read as [hold at far eye; photo at high]; truth [hold at far eye left/right; photo at high]
- misread x4: "Film your descent from a high angle to eye level, take a medium photo of me there, and then film again as you swing to your left around me." read as [lower from high to eye; photo at medium eye; arcright]; truth [lower from high to eye; photo at medium eye; arcleft]
- misread x6: "One low angle video from the front and one high angle photo from my left." read as [hold at low; photo at high]; truth [hold at low front; photo at high left]
- misread x5: "Record while you go up on either side of me, from near the floor to above my head. Then a photo of my face." read as [rise from low to high; photo at close]; truth [rise from low to high left/right; photo at close]; filmed as asked anyway in 2
- misread x5: "Please make the video where you begin at my left hand side, pass in front of me and stop at my right hand side." read as [arcright from left to right]; truth [arcleft from left to right]
- misread x1: "Film your descent from a high angle to eye level, take a medium photo of me there, and then film again as you swing to your left around me." read as [lower from high to eye; photo at medium eye; arcright at eye]; truth [lower from high to eye; photo at medium eye; arcleft]
- poor shot: HSSD-107734479_176000442/random_cheer_s0/43: "Do the vertigo thing from my right side. Oh, and before that, a plain clip of me from the same side.": [('DOLLYZOOM', 'dolly', {'pass': False, 'size_change': 0.237, 'lens_change': 0.04, 'radius_change_m': 0.986, 'whole_body_size_change': 0.604, 'visible_size_change': 0.237})]

Blocked shots in the correct refusals: orbit (26), photo at left (18), hold at right (10), photo at close left (9), photo at right (9), photo at far back (9), photo at close front (7), photo at front (7), arcleft from front to back (6), hold at left (6), orbit at low (6), photo at far front (6), photo at medium (6), pushin from far to medium (6), pushin (6), photo at close right (5), photo at low (5), orbit at medium (5), dollyzoom from far (5), pushin at close (5), arcright from front to left (4), photo at high (4), photo at far left (4), rise from low to eye (4), dollyzoom at right (4), arcright at back (4), pullout (4), pullout at far (4), pullout from medium to far (4), pushin at close back (4), photo at medium left/right (3), photo at medium back (3), hold at medium back (3), hold at far left/right (3), photo at close back (3), lower at low (3), arcright from right to front (3), arcright from left to back (3), arcleft from back to left (3), hold (3), photo at far (3), hold at back (3), hold at close (2), hold at far front (2), hold at front (2), hold at far back (2), dollyzoom at front (2), photo at medium front (2), photo at close (2), dollyzoom (2), rise at medium (2), lower at medium (2), lower from high to low (2), pullout from close to far (2), photo at back (2), photo at far right (1), dollyzoom from close (1), rise at high (1), rise from eye to high (1), hold at high (1), photo at eye (1), photo at close eye (1).
