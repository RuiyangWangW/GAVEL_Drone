"""Contact sheet of evenly spaced stills from a video: python scripts/stills.py video.mp4 out.png [n] [cols]"""
import sys

import imageio.v2 as imageio
import numpy as np

path, out = sys.argv[1], sys.argv[2]
n = int(sys.argv[3]) if len(sys.argv) > 3 else 6
cols = int(sys.argv[4]) if len(sys.argv) > 4 else 3
reader = imageio.get_reader(path)
frames = [f for f in reader]
idx = np.linspace(0, len(frames) - 1, n).round().astype(int)
tiles = [frames[i][::2, ::2] for i in idx]
rows = [np.concatenate(tiles[r * cols:(r + 1) * cols], axis=1) for r in range(int(np.ceil(n / cols)))]
w = max(r.shape[1] for r in rows)
rows = [np.pad(r, ((0, 0), (0, w - r.shape[1]), (0, 0))) for r in rows]
imageio.imwrite(out, np.concatenate(rows, axis=0))
print(len(frames), "frames; stills at", idx.tolist())
