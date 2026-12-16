# GAVEL camera drone

A simulated indoor drone that films a person from one sentence, such as *"Record a video orbiting me, then push in to a
close-up."*

1. **Read.** A language model splits the sentence into an ordered list of shots, and lists what the drone cannot do.
   It does nothing else. [docs/goal_format.md](docs/goal_format.md) defines the shots.
2. **Plan.** A graph holds 36 camera views around the person and which of them are free in this room. A search over 15
   actions finds the plan with the least flying between shots. If a shot is blocked, the search names it and the
   closest view that would work.
3. **Fly.** Every action has a smooth reference trajectory. An MPPI controller follows it and keeps clear of furniture
   and of the person's whole motion.
4. **Check.** Every shot is measured: person visible, centred, the right size, camera in the right place.

[REPORT.md](REPORT.md) has the results, the remaining failures and the limits.

## Run it

```bash
source env.sh                      # paths and caches of the development machine: adapt them to yours
bash scripts/llm_server.sh start   # Qwen3.8-27B with vLLM, 4 GPUs
python -m camdrone.run --instruction "Record a video orbiting me, then take a full-body photo." \
    --scene ProcTHOR-Train-72 --placement open --activity dance --save-video
python -m camdrone.demos           # the demo videos of configs/demos.yaml, into outputs/demos/
python -m camdrone.eval --test configs/heldout2.yaml && python -m camdrone.score outputs/eval/heldout2
python page/build.py               # the project page, from the demo runs
python -m pytest tests
```

The drone drawn in the videos is a CAD model that is not in this repository. Without it, set `drone.body: x500` in
[configs/default.yaml](configs/default.yaml). The flight is the same.

## Where things are

| | |
|---|---|
| `camdrone/goal.py` | sentence to shots (the only use of the language model) |
| `camdrone/world.py`, `primitives.py` | the graph world model and the 15 actions |
| `camdrone/planner.py`, `verifier.py` | the search, and an independent check of its plans |
| `camdrone/trajectories.py`, `sim/mppi.py` | reference trajectories and the controller that follows them |
| `camdrone/sim/` | scenes, the moving person, flight, video and shot checks |
| `camdrone/eval.py`, `score.py` | test runs, and their scores against the ground truth |
| `configs/*instructions.yaml` | instructions with ground truth, used for scoring only |

## Credits

Homes: [ProcTHOR](https://procthor.allenai.org) and the [Habitat Synthetic Scenes Dataset](https://3dlg-hcvc.github.io/hssd/).
Person and motions: [Microsoft Rocketbox](https://github.com/microsoft/Microsoft-Rocketbox) (see
[assets/SOURCES.md](assets/SOURCES.md)). Simulation: HyperDrone and hyperlux. Language model: Qwen3.8-27B.
