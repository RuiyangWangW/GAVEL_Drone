"""Renders the drone's portrait for the page: python page/portrait.py (the CAD model named in configs/default.yaml)."""
from pathlib import Path

import hyperlux
import imageio.v2 as imageio
import numpy as np
from hyperlux.camera import RGB, CameraSpec, Segmentation
from PIL import Image

from camdrone.config import REPO, load_config
from camdrone.sim import drone

W, H, OVER = 1500, 940, 2
VIEWS = {"drone": ((0.20, -0.125, 0.105), (0.0, 0.0, -0.004), 34)}

scene = hyperlux.load_scene(str(drone.glb(REPO / load_config()["drone"]["body"])), fidelity="high", preserve_instances=True)
r = hyperlux.HyperLux(width=W * OVER, height=H * OVER, batch_size=1, fidelity="high",
                      cameras=(CameraSpec("camera", (RGB("rgba8"), Segmentation())),))
r.init(scene)
for name, (eye, at, fov) in VIEWS.items():
    r.set_cameras(np.asarray(r.camera(position=eye, look_at=at, fov=fov), np.float32).reshape(1, -1))
    r.render()
    rgb = np.asarray(r.outputs[RGB("rgba8")].read()).reshape(H * OVER, W * OVER, -1)[..., :3]
    hit = np.asarray(r.outputs[Segmentation()].read()).reshape(H * OVER, W * OVER) != 0xFFFFFFFF
    shown = 255 * np.clip(rgb / 255 * 1.55, 0, 1) ** 0.85        # the renderer's light is dim without a room around it
    image = Image.fromarray(np.dstack([shown, 255.0 * hit]).astype(np.uint8), "RGBA").resize((W, H), Image.LANCZOS)
    image.save(Path(__file__).parent / f"{name}.webp", quality=90)
