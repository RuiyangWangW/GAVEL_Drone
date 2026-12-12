# M5: LLM in the loop (no flight)

| Placement | # | Goal as expected | Goals | BFS | Outcome | LLM calls | First plan valid | Repairs | Verified plan |
|---|---|---|---|---|---|---|---|---|---|
| open | 1 | yes | captured(person_1, photo, any view) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), TAKEPHOTO(person_1), LAND |
| open | 2 | yes | captured(person_1, photo, dist=close, side=left) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), PUSHIN(person_1), ARCRIGHT(person_1), TAKEPHOTO(person_1), LAND |
| open | 3 | yes | captured(person_1, photo, dist=far, side=back) | reachable | verified | 5 | no | 0 | TAKEOFF, NAVIGATETO(person_1), PULLOUT(person_1), RISE(person_1), ARCLEFT(person_1), LOWER(person_1), LOWER(person_1), PUSHIN(person_1), ARCLEFT(person_1), PULLOUT(person_1), TAKEPHOTO(person_1), LAND |
| open | 4 | yes | captured(person_1, photo, level=high) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), RISE(person_1), TAKEPHOTO(person_1), LAND |
| open | 5 | yes | captured(person_1, hold, any view) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, HOLD(person_1), STOPRECORDING, LAND |
| open | 6 | yes | captured(person_1, orbit, any view) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, ORBIT(person_1), STOPRECORDING, LAND |
| open | 7 | yes | captured(person_1, dollyzoom, any view) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, DOLLYZOOM(person_1), STOPRECORDING, LAND |
| open | 8 | yes | captured(person_1, pushin, dist=close) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, PUSHIN(person_1), STOPRECORDING, LAND |
| open | 9 | no | captured(person_1, rise, any view) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, RISE(person_1), STOPRECORDING, LAND |
| open | 10 | yes | captured(person_1, orbit, any view); captured(person_1, photo, dist=far) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, ORBIT(person_1), STOPRECORDING, PULLOUT(person_1), TAKEPHOTO(person_1), LAND |
| open | 11 | yes | captured(person_1, photo, side=front); captured(person_1, arcright, any view) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), TAKEPHOTO(person_1), STARTRECORDING, ARCRIGHT(person_1), STOPRECORDING, LAND |
| open | 12 | yes | captured(person_1, photo, side=back) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), ARCLEFT(person_1), ARCLEFT(person_1), TAKEPHOTO(person_1), LAND |
| near_wall | 1 | yes | captured(person_1, photo, any view) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), TAKEPHOTO(person_1), LAND |
| near_wall | 2 | yes | captured(person_1, photo, dist=close, side=left) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), PUSHIN(person_1), ARCRIGHT(person_1), TAKEPHOTO(person_1), LAND |
| near_wall | 3 | yes | captured(person_1, photo, dist=far, side=back) | unreachable | infeasible | 5 | no | 0 | - |
| near_wall | 4 | yes | captured(person_1, photo, level=high) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), RISE(person_1), TAKEPHOTO(person_1), LAND |
| near_wall | 5 | yes | captured(person_1, hold, any view) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, HOLD(person_1), STOPRECORDING, LAND |
| near_wall | 6 | yes | captured(person_1, orbit, any view) | unreachable | infeasible | 5 | no | 0 | - |
| near_wall | 7 | yes | captured(person_1, dollyzoom, any view) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, DOLLYZOOM(person_1), STOPRECORDING, LAND |
| near_wall | 8 | yes | captured(person_1, pushin, dist=close) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, PUSHIN(person_1), STOPRECORDING, LAND |
| near_wall | 9 | no | captured(person_1, rise, any view) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, RISE(person_1), STOPRECORDING, LAND |
| near_wall | 10 | yes | captured(person_1, orbit, any view); captured(person_1, photo, dist=far) | unreachable | infeasible | 5 | no | 0 | - |
| near_wall | 11 | yes | captured(person_1, photo, side=front); captured(person_1, arcright, any view) | reachable | verified | 1 | yes | 0 | TAKEOFF, NAVIGATETO(person_1), TAKEPHOTO(person_1), STARTRECORDING, ARCRIGHT(person_1), STOPRECORDING, LAND |
| near_wall | 12 | yes | captured(person_1, photo, side=back) | unreachable | infeasible | 5 | no | 0 | - |

- Goals as expected: 22 of 24
- First plans valid: 19 of 24
- Runs with a model-derived repair: 0
- Runs with LLM feedback (more than one call): 5
- Verdict agrees with the BFS: 24 of 24
