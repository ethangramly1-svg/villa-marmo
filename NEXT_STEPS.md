# Realism pass: status and how to keep it fast

Notes for the next session working through `GPU_REALISM_PROMPT.md` on this PC
(GeForce GTX 1660 SUPER 6 GB, Ryzen 7 3700X, 16 GB RAM, Windows 11). `README.md` has the commands.

## Done

- **GPU bake:** `DEVICE` env var, OPTIX on this card. Benchmark: one 4096² atlas at 64 samples took
  229 s on the GPU. The CPU had not finished after 19 minutes, so the GPU is at least 5× faster.
- **GPU denoise:** `blender/oidn_gpu.py` (bpy's OIDN 2 on CUDA). Blender's build lacks the RTLightmap
  weights, so it uses RT in HDR mode, which came within about 15% of RTLightmap on a synthetic test.
- **Correctness:** the sun probe now finds the disc, not the horizon glow (it was 31° off; now 0.04°).
  The bake cache is keyed on geometry, LM UVs and the whole scene. Metallic materials are baked as
  dielectrics (they used to bake black).
- **Hidden faces:** removed before unwrapping (ray test on the raw boxes, before bevelling: under a
  second instead of 20+ minutes). Faces a draft bake finds completely unlit are added to
  `blender/out/dark_faces.json`, and the next build removes them as well (about 30k faces so far).
- **Atlases:** sized from texel density (1 cm indoors, 2.5 cm outdoors, coarser for lawn and hedge),
  split into indoor and outdoor atlases, and fitted to a texel budget (`LM_BUDGET_M`, default 80 M) by
  halving whichever atlas is most over-resolved. With 80 M the result is about 1.7 cm on the interior
  marble and floors, and 2–5 cm outdoors.
- **Checks after every bake:** sun direction, black texels, inside-out shells, and parallel surfaces
  under 1 cm.
- **Furniture and props:** upholstered sofas and armchairs (piped cushions, recessed plinths or turned
  legs), throw pillows, dining chairs with tapered legs, beds with draped duvets, pillows and
  headboards, loungers with slatted frames, puffy cushions and towels. Props: books, vases, bowls,
  fruit, plates, a cutting board and stacked towels. All the props share one swatch texture
  (`palette.png`) and one lightmap.
- **Garden:** gravel on the rear paths, about 1,000 grass tufts along path, drive and hedge edges near
  the camera stops, and about 3,000 flowering perennials in the parterre beds (alpha cards with baked
  vertex lighting).
- **Site:** fabric sheen with a woven normal, brushed brass (anisotropy), marble polish variation with a
  warm subsurface lift, wood roughness from the grain, a wet coping at the pool's edge, pool water with
  real refraction (transmission) and animated caustics, foyer glass with transmission, DOF at
  chapter stops, film grain and a vignette (DOF and vignette are off under reduced motion), phone-sized
  lightmaps, and an error screen.

## Not done

1. **KTX2 (partly done).** Lightmaps are KTX2 now (21 of 24 on desktop, all on phones) via the WASM
   encoder in `tools/`; GPU memory for them dropped about 8x and fps rose from ~126 to 155-165 at 1440p.
   Still WebP/JPEG: the three 4096 px desktop lightmaps (over the WASM encoder's 12 Mpix limit) and the
   model's own textures (the npm gltfpack has no BasisU). A native `gltfpack.exe` from
   https://github.com/zeux/meshoptimizer/releases with `GLTFPACK` set to its path covers both.
2. **The separate AO detail layer** isn't baked yet. The plan: bake `type="AO"` at the LM UVs with
   distance 0.3 m and pack it in the lightmap's alpha.
3. **The black-texel check** still reports hidden parts of partly covered faces (floor under walls, a
   path under the fountain). To make it exact, test each black texel's surface point for being inside
   solid geometry and count only visible ones. Until then, run drafts with `CHECKS=warn` and check the
   screenshots.
4. **Light quality** is 48 samples (fast) rather than 256. For a release bake, try `SAMPLES=128`
   (about 2.7× the time).

## Keeping runs short

- Bake time ≈ 0.21 µs × texels × samples. The build prints `lightmap texels total`.
- Loop: build (10 s) → `QUALITY=draft` bake (40 s) → build again → final (~15 min at 48 samples).
- Never run browser tests while a bake is running.
- `tools/shots.mjs <label>` takes screenshots and fps of all chapters on the real GPU (about 1.5 min).
  `python tools/contact.py tools/shots/before tools/shots/<label>` makes a side-by-side sheet.
- In Git Bash, node tools resolve to the wrong path; run them from PowerShell with
  `$env:Path = "C:\Program Files\nodejs;$env:APPDATA\npm;" + $env:Path`.
