# assets/human.glb: source and conversion

## Source

- **Model:** Microsoft Rocketbox Avatar Library, avatar `Male_Adult_06`. A generic, artist-made
  adult man in a red long-sleeved henley shirt, dark jeans and sneakers. It is not a scan of a
  real person.
- **Model page:** https://github.com/microsoft/Microsoft-Rocketbox
  (folder: https://github.com/microsoft/Microsoft-Rocketbox/tree/master/Assets/Avatars/Adults/Male_Adult_06)
- **Repository revision:** `master` at commit `0943055db6ec570bcef9f2c8b41c9e5467c808f9` (2022-10-02).
- **Author / copyright:** Microsoft (Copyright (c) 2020 Microsoft). The avatars were created by
  Rocketbox Studios (Markus Wojcik) and released by Microsoft Research (Mar Gonzalez-Franco et al.).
- **Licence:** MIT License, https://github.com/microsoft/Microsoft-Rocketbox/blob/master/LICENSE.md
  Key terms: "Permission is hereby granted, free of charge, to any person obtaining a copy of this
  software ... to deal in the Software without restriction, including without limitation the rights
  to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software
  ... subject to the following conditions: The above copyright notice and this permission notice
  shall be included in all copies or substantial portions of the Software." The full licence text
  is copied at the end of this file, as that condition requires.
- **Suggested citation (from the repo README):** M. Gonzalez-Franco et al., "The Rocketbox library
  and the utility of freely available rigged avatars", Frontiers in Virtual Reality, 2020,
  DOI 10.3389/frvir.2020.561558.
- **Download date:** 2026-12-11 (the activities' animations: see below)

### Files downloaded

All files come from `https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/master/`. They
were real binaries, not Git LFS pointers. Each git blob SHA-1 was checked against the repo tree.

| File (path in repo) | git blob SHA-1 | Used |
|---|---|---|
| [Assets/Avatars/Adults/Male_Adult_06/Export/Male_Adult_06.fbx](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/master/Assets/Avatars/Adults/Male_Adult_06/Export/Male_Adult_06.fbx) | ef6f0bcc0bb271effe791b3922fe5044ca881e19 | mesh + skeleton |
| [Assets/Avatars/Adults/Male_Adult_06/Textures/m011_body_color.tga](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/master/Assets/Avatars/Adults/Male_Adult_06/Textures/m011_body_color.tga) | 900ab34cf22b1569fe41d5e5e1c656510484fa34 | base colour |
| [Assets/Avatars/Adults/Male_Adult_06/Textures/m011_head_color.tga](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/master/Assets/Avatars/Adults/Male_Adult_06/Textures/m011_head_color.tga) | a24a6e2f77473f30d94ae7b4a0a34515cb215ba7 | base colour |
| [Assets/Avatars/Adults/Male_Adult_06/Textures/m011_opacity_color.tga](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/master/Assets/Avatars/Adults/Male_Adult_06/Textures/m011_opacity_color.tga) | 5b304a95d22629e6d9abf3e6515a7e6b236708f6 | hair/eyelash colour + alpha |
| [Assets/Avatars/Adults/Male_Adult_06/Textures/m011_body_normal.tga](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/master/Assets/Avatars/Adults/Male_Adult_06/Textures/m011_body_normal.tga) | c66042c256b1e6f22a95e961ddc2a0c2191338f8 | not used |
| [Assets/Avatars/Adults/Male_Adult_06/Textures/m011_head_normal.tga](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/master/Assets/Avatars/Adults/Male_Adult_06/Textures/m011_head_normal.tga) | f64d4853967ac001ad57ba2954fedd020d3b23ea | not used |
| [Assets/Animations/all_animations_max_motextr_static/m_idle_neutral_01.max.fbx](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/master/Assets/Animations/all_animations_max_motextr_static/m_idle_neutral_01.max.fbx) | a2d92c3326a9c503af677c9fa6082387f060d6c4 | pose (frame 1) |
| [Assets/Avatars/Adults/Male_Adult_06/Male_Adult_06.png](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/master/Assets/Avatars/Adults/Male_Adult_06/Male_Adult_06.png) | 3b908bb71b8d825cd009a22e8506e03d22b31bff | preview only, for choosing the avatar |

## Conversion

Tools: Blender 4.5.4 LTS as a Python module (`pip install bpy==4.5.4`, build b3efe983cc58) on
Python 3.11.18, run headless on the CPU. Add-ons: FBX importer io_scene_fbx 5.13.0 and glTF
exporter "Khronos glTF Blender I/O" 4.5.49. The scripts are outside the repo in
`/mnt/check/ruiyangw/gavel_drone/human_tools/`: `build_human.py` bakes and exports the model,
`check_glb.py` checks it and `render_previews.py` renders the stills.

1. Import `Male_Adult_06.fbx` with default FBX import settings. This gives the armature `Bip01`
   (80 bones, object scale 0.01, rotated -90 deg about Z) and the skinned mesh
   `m011_hipoly_81_bones_opacity` (4,134 vertices, 7,456 triangles, materials `m011_body`,
   `m011_head` and `m011_opacity`). The file contains only this single hi-poly mesh, so there were
   no lower-detail versions to delete.
2. Import `m_idle_neutral_01.max.fbx` (121-bone Bip01 skeleton, frames 1-351) into the same
   scene and set the scene to **frame 1**.
3. **Pose method:** retarget the animation. Every avatar bone (all 80 have a same-named bone in the
   animation skeleton) gets a Copy Rotation constraint, World Space to World Space, mix Replace,
   that targets that animation bone. Only rotations are copied, so the avatar keeps its own bone
   lengths. The result is a relaxed idle standing pose: arms hanging at the sides, forearms
   slightly bent, feet a little apart and turned out.
4. Apply the Armature modifier, so the pose becomes plain geometry. Clear the parent and bake the
   world transform (armature scale 0.01 and rotation) into the vertices. Remove the vertex groups,
   the colour attribute, both armatures, the helper empties and every action.
5. **Transforms, in order, in Blender's Z-up frame:**
   - Before this step the figure faced -Y. The head, hips and shoulders gave a yaw of -89.8 deg,
     which was snapped to -90 deg. The figure was rotated **+90 deg about +Z** so that it faces +X.
   - The baked figure was 1.827 m tall, hair included. It was **scaled uniformly by 0.9304** to
     exactly **1.700 m**, the project's target height.
   - It was then translated so that the lowest point is at z = 0 and the centre of the soles'
     bounding box (vertices below z = 0.03 m) is at x = y = 0.
6. **Materials:** the texture paths in the FBX point to a nonexistent `temp/Humans/...` folder, so
   they were relinked to the downloaded TGAs. The base-colour textures were kept. The normal and
   specular maps were dropped because the normal-map green-channel convention of these 3ds Max
   textures is uncertain, and that detail cannot be seen at drone distance. Each material is a
   Principled BSDF with metallic 0 and roughness 0.8. The hair/eyelash material `m011_opacity`
   takes its alpha from the opacity texture through a Math Round node, so it exports as glTF
   `alphaMode: MASK` (cutoff 0.5).
7. **Export:** `bpy.ops.export_scene.gltf` with `export_format='GLB'`, `use_selection=True`,
   `export_yup=True` (Blender default: +Y up), `export_apply=True`, `export_texcoords=True`,
   `export_normals=True`, `export_tangents=False`, `export_materials='EXPORT'`,
   `export_image_format='JPEG'`, `export_jpeg_quality=90`, `export_skins=False`,
   `export_animations=False`, `export_morph=False`, `export_cameras=False`, `export_lights=False`
   and `export_extras=False`. The two colour maps were embedded as 2048x2048 JPEG. The
   hair/eyelash map needs alpha, so it was embedded as a 2048x2048 PNG.

## Result (`assets/human.glb`, 7,179,436 bytes)

- One node `human` with one mesh of 3 primitives (one per material). No skins, animations, morph
  targets, cameras or lights. No glTF extensions are used or required. All 3 textures are
  embedded in the GLB.
- **Triangles:** 7,456. There are 4,743 glTF vertices after splitting at UV seams.
- **Height:** 1.700 m. The bounds in the Z-up frame are x -0.199..0.162, y -0.248..0.309 and
  z 0.000..1.700 m.
- **Feet:** the lowest point is at z = 0.0000, and the soles are centred on x = y = 0.
- **Facing:** **+X in Blender's / the project's Z-up frame** (x forward, y left, z up), which is
  **+X in the exported glTF Y-up frame**. Its left side points to +Y (Z-up), which is -Z in glTF.
  hyperlux's GLB loader maps glTF (x, y, z) to (x, -z, y), so the figure faces +X in the world
  frame too: at yaw 0 the person looks along +x.
- Checked by `check_glb.py`, which reads the file with trimesh. It confirmed the triangle count,
  the bounds, feet at z = 0 and the soles centred. It also found that both feet point toward +X:
  the left foot is splayed +13 deg and the right foot -25 deg, a natural relaxed stance.
- `assets/preview/human_{front,left,back,right}.png` are Cycles CPU renders of the re-imported
  GLB. Each uses an orthographic camera and shows a 0.5 m checker floor at z = 0, a red bar
  along +X and a green bar along +Y. "front" is seen from +X, "left" from +Y, "back" from -X
  and "right" from -Y.

## Activities (`assets/person/`): animations played on the spot

- **Source:** the same repository, revision and MIT licence as above: Rocketbox animations from
  `Assets/Animations/all_animations_max_motextr_static/` (root motion removed, so the body stays on its spot),
  downloaded 2026-12-11. Each git blob SHA-1 was checked against the repo tree.

| Activity | Clip | git blob SHA-1 |
|---|---|---|
| `wave` | [m_wave_01.max.fbx](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/0943055db6ec570bcef9f2c8b41c9e5467c808f9/Assets/Animations/all_animations_max_motextr_static/m_wave_01.max.fbx) | 596c54bca6824ce663ac4239096b4c430b4e3d0b |
| `dance` | [m_dancing_cool.max.fbx](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/0943055db6ec570bcef9f2c8b41c9e5467c808f9/Assets/Animations/all_animations_max_motextr_static/m_dancing_cool.max.fbx) | 31c669cbef9979bbda9e27ed0fe1d80e3c638a0c |
| `cheer` | [m_cheer_01.max.fbx](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/0943055db6ec570bcef9f2c8b41c9e5467c808f9/Assets/Animations/all_animations_max_motextr_static/m_cheer_01.max.fbx) | 09d873e9b106d88889f2800a4b535865fc762393 |
| `clap` | [m_claphands_01.max.fbx](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/0943055db6ec570bcef9f2c8b41c9e5467c808f9/Assets/Animations/all_animations_max_motextr_static/m_claphands_01.max.fbx) | 8dfc26752487942f3e1c2198aec0b7f2cf2488b5 |
| `stretch` | [m_idle_stretch_arms_01.max.fbx](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/0943055db6ec570bcef9f2c8b41c9e5467c808f9/Assets/Animations/all_animations_max_motextr_static/m_idle_stretch_arms_01.max.fbx) | 713ec26fcaf817305704647b0f051452f0fc72ee |
| `phone` | [m_cell_phone_talk_01.max.fbx](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/0943055db6ec570bcef9f2c8b41c9e5467c808f9/Assets/Animations/all_animations_max_motextr_static/m_cell_phone_talk_01.max.fbx) | 038146e7c798e69bd3b467d973c3798223d13c38 |
| `talk` | [m_gestic_talk_excited_01.max.fbx](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/0943055db6ec570bcef9f2c8b41c9e5467c808f9/Assets/Animations/all_animations_max_motextr_static/m_gestic_talk_excited_01.max.fbx) | 5a4cc0fccfa721a96d35bda2baa8f195e5d1054e |
| `sit` | [m_sit_chair_idle_look_around.max.fbx](https://raw.githubusercontent.com/microsoft/Microsoft-Rocketbox/0943055db6ec570bcef9f2c8b41c9e5467c808f9/Assets/Animations/all_animations_max_motextr_static/m_sit_chair_idle_look_around.max.fbx) | 6150958de781ee7dc33597fdb0727eefaa730bc7 |
| `sit_wave` | `sit`'s first frame, with the right arm from `wave` | (the two clips above) |

- **Build:** `assets/person/build_activities.py` (Blender 4.5.4 as a Python module, as above), run once:
  - each clip is retargeted to `Male_Adult_06` as in step 3 above (world rotations of every bone), and the
    pelvis also follows the clip's pelvis position, scaled by the leg-length ratio 1.0093 of the standing idle
    clip (without it a seated pose keeps standing hip height);
  - `sit_wave` holds `sit`'s first frame and takes the right arm (the clavicle and the bones below it) from
    `m_wave_01`, turned to the seated clip's facing: a seated person raising one hand and waving;
  - every second frame (15 fps) is kept; the clips loop (the last frame repeats the first);
  - for each kept frame it stores one 3x4 skin matrix per bone, with the normalisation folded in: facing +x,
    the frame-0 pelvis above the origin, the frame-0 soles at z = 0, scale 0.9304 (the standing avatar's);
  - `skin.npz` holds the avatar's rest vertices, its four strongest bone weights per vertex, its triangles,
    and the skin matrices of the pose `human.glb` was built from (idle frame 1, normalised as above).
- **Use:** `camdrone/sim/person.py` skins the frames (linear blend skinning; it reproduces Blender's armature
  deformation to below 0.01 mm), maps them onto `human.glb`'s vertices and writes one GLB per activity with
  one mesh per frame that reuses `human.glb`'s materials, with its textures scaled to 256x256 (each colour channel and the alpha on their own): hyperlux keeps a
  copy of the textures for every frame (cached in `outputs/cache/person/`).

## Licence text (MIT)

```
MIT License

Copyright (c) 2020 Microsoft

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
