# M0 setup record

- Machine: 4x RTX A5000 24 GB, driver 550.144.03 (CUDA 12.4). All four GPUs report `HW Power Brake Slowdown: Active`.
- Root disk `/` is full, so `env.sh` places the venv, caches and outputs on `/mnt/check/ruiyangw/gavel_drone` (`.venv` and `outputs` are links).
- Python 3.12.16 from conda env `/mnt/check/ruiyangw/conda/envs/camdrone-cuda`, which also holds the CUDA 12.4 toolkit (nvcc 12.4.131) for the renderer's first-use compile. The venv is created from that Python.
- `pip install "hyperdrone[examples]" openai pillow pytest pyyaml` installed hyperdrone 0.1.12 and hyperlux 0.1.12 (newer than the guide's 0.1.9); `foundation-policy==1.0.1` for the notebook's RAPTOR policy. Full list in `requirements.lock`.
- `python3 -m hyperlux.examples.benchmark`: **backend=optix**, 205,186 frames/s (64x64, 4096 cameras). Without the CUDA toolkit on PATH, CMake did not find CUDA and AUTO picked WebGPU (60,234 frames/s); env.sh now puts the toolkit on PATH and sets `HYPERLUX_BACKEND=OPTIX`.
- `scripts/m0_renderer_notebook.py` (the "HyperDrone Renderer" notebook `docs/hyperdrone/src/HyperLuxDrone.ipynb` as a script) wrote `hyperdrone_sim.mp4` (180 frames, onboard | external view of the flying x500) and `sensors.png`; stills checked by eye. The script and its outputs were deleted in the final clean-up; the script is in git history at 5d502d4.
