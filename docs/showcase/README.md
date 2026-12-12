# Showcase (M7)

Instruction #10 of the suite, open placement, seed 0, dynamic mode with MPPI tracking, Qwen3.8-27B:

    python -m camdrone.run --instruction "Record a video orbiting me, then take a full-body photo." \
        --scene ProcTHOR-Train-72 --placement open --seed 0 --save-video --run-id m7_showcase

Verified plan (the LLM's first plan, one call, no repair):
TAKEOFF, NAVIGATETO(person_1), STARTRECORDING, ORBIT(person_1), STOPRECORDING, PULLOUT(person_1), TAKEPHOTO(person_1), LAND

Videos: `outputs/m7_showcase/onboard.mp4` (680 frames: the recorded part of the flight, then the photo held for 1.5 s) and
`outputs/m7_showcase/third_person.mp4` (1175 frames, the whole 47 s flight). They were deleted in the final clean-up:
they show the flight before the steady-flight changes (15e0bb9). Demo 01 (`outputs/demos/01_dance_orbit_photo`) flies
the same instruction in the same world. The stills below are kept.

Result (result.json): outcome success; ORBIT sweep 360.3 deg, person visible and centred in all 128 checked
frames, medium shot (box height 0.82); TAKEPHOTO far shot (box height 0.78, feet in frame); end pose errors
0.021 and 0.020 m; max tracking error 0.100 m, RMS 0.034 m.

Stills, looked at one by one:
- `onboard_stills.png`: five evenly spaced onboard frames. The person is in frame and centred in all five:
  front, side, back, front again, then the far photo.
- `third_person_stills.png`: five evenly spaced third-person frames: the drone on the pad, beside the
  person, behind the person, in front of the person, back on the pad.
- `third_person_orbit.png`: twelve third-person frames from 200 to 900. The drone starts in front of the
  person, passes to the person's side, behind the person, the other side and back to the front (a full
  circle), then pulls out towards the camera for the photo.
- `pad_after_landing.png`: the last frame around the pad: the drone stands on its landing gear on the floor.
