# Realism pass: where it stands and how to finish it fast

Notes for the next session working through `GPU_REALISM_PROMPT.md` on this PC
(GeForce GTX 1660 SUPER 6 GB, Ryzen 7 3700X, 16 GB RAM, Windows 11).

## Done so far (sections 1 and part of 2 of the prompt)

- **Tools installed:** Python 3.13 (`py -3.13`), Node.js LTS, GitHub CLI. The project venv is `.venv`
  (`bpy 5.3.1`, numpy, pillow, oidn). gltfpack is installed globally with npm and has built-in BasisU,
  so `-tc` (KTX2) works without extra tools.
- **GPU bake:** `blender/bake_lighting.py` reads `DEVICE` (`GPU` by default = best of OPTIX, CUDA, HIP,
  ONEAPI, METAL; or `CPU`, or a backend name) and turns on every GPU of that backend. On this PC Cycles uses
  **OPTIX** on the GTX 1660 SUPER.
- **Benchmark:** baking one 4096² atlas (marble_white) at 64 samples took **229 s on the GPU**. The CPU
  had not finished after 19 minutes (I stopped it), so the GPU is **at least 5× faster**. The old
  draft settings are too small to measure (23 s GPU vs 32.5 s CPU, mostly setup time).
- **GPU denoising:** `blender/oidn_gpu.py` drives the OIDN 2 that ships inside bpy (it has a CUDA
  device) through ctypes. Blender's OIDN build does not include the RTLightmap weights, so it falls
  back to the RT filter in HDR mode. On a synthetic test that came within about 15% of RTLightmap's error,
  and both cut the noise about 25×. The pip `oidn` package (CPU, OIDN 1.x) remains the fallback. `import oidn`
  works fine here with or without importing bpy first, so no libtbb fix was needed on Windows.
- **Sun check fixed:** the old sky probe locked onto the bright horizon glow (it reported the sun at
  1° elevation instead of 32°). The new probe renders a big, bright temporary disc, and the sky's sun
  now matches `SUN_DIR` to within 0.001.
- **Bake cache:** keyed on a hash of each object's geometry and LM UVs plus a whole-scene hash
  (geometry, lights, settings), so stale maps are never reused. `BAKE_CACHE=0` ignores it.
- **Final quality:** `QUALITY=final` now means 256 samples and 8 bounces. `SAMPLES=<n>` overrides it.
- **Build changes (on branch `wip/lightmap-density`, not on `main`, not yet verified):**
  `build_mansion.py` there
  - deletes hidden faces before unwrapping (faces whose front lies inside solid geometry, and anything
    facing down at or below the lawn),
  - cuts the lawn out under the plinth, terrace and paths,
  - sizes each lightmap atlas from a texel density (1 cm indoors, 2.5 cm outdoors) and splits a
    material into `<name>` (outdoor) and `<name>_in` (indoor) atlases when it is too big for one,
  - writes `blender/out/lightmaps.json`, which the bake on `main` already reads (and falls back to the
    old fixed table without it).

  **The culling is too slow:** a test build ran for more than 20 minutes and was stopped. It casts up to
  8 rays × 5 sample points per face, one Python call at a time. Fix it before using it:
  record every `box()`/`obox()` as an oriented box while building, and do the "is this point inside solid
  geometry" test with numpy against that box list (nearly all the geometry is boxes). Fall back to rays only
  for the few non-box shapes (cylinders, spheres), testing just the face centre, and skip faces larger
  than a few m² (they are never fully buried).
- **Site:** `app.js` looks a lightmap up by mesh name first, then by material name. This works with the
  current assets and is needed for the split atlases.
- **Verification tools:** `tools/shots.mjs` (Chrome on the real GPU: screenshots of all 11 chapters
  plus mid-transition frames, and fps) and `tools/contact.py` (contact sheets). The "before" sheet is
  in `tools/shots/before/contact.jpg` (git-ignored). Before the changes, every chapter ran at 165 fps
  (the display's limit) at 2560×1440.

## Not done yet (in this order)

1. Automatic checks after a draft bake: more than 2% black texels, inward normals, coplanar surfaces
   under 1 cm, and sun direction (the sun probe value is already in the log as `sun check`).
2. Speed up the culling (above), merge `wip/lightmap-density`, then run the build, a draft bake, then the checks, then the final bake (see the time plan
   below).
3. Realism items 1–6 from the prompt: the AO layer, furniture and props, materials (sheen, anisotropy,
   wet coping), grass tufts, flowers and gravel, water and glass transmission with caustics, and DOF,
   grain and vignette.
4. KTX2 for model textures and lightmaps (`gltfpack -tc`), phone-sized 2048 px lightmaps, and an
   error screen.
5. Take the "after" screenshots and compare them with `python tools/contact.py tools/shots/before tools/shots/after`.

## How to keep runs short (target: well under an hour)

- **Never bake while testing the site,** and never run two bakes at once. The GPU is the bottleneck.
- **Bake time ≈ texels × samples.** Measured: 16.8 M texels × 64 samples ≈ 230 s, so about
  **0.21 µs per texel-sample** on this GPU. Estimate a run before starting it:
  `seconds ≈ 0.21e-6 × total_texels × samples` (the build prints `lightmap texels total`).
- **Iterate with drafts:** `QUALITY=draft` (16 samples, quarter resolution) takes a minute or two. Only run
  the final bake once the draft passes the checks.
- **Pick final samples by budget, not habit.** The OIDN denoise removes most noise, so 128 samples
  looks almost the same as 256 for lightmaps. Use `SAMPLES=128` for a fast final (about half the time) and
  256 only for the release bake.
- **Use `ONLY=name1,name2`** to re-bake just the atlases you changed (the cache keeps the others only if
  the scene hash is the same).
- The 6 GB of VRAM is enough for 4096² atlases. Don't go above 4096 per atlas: it adds VRAM and download
  size and crashes phones.
- In Git Bash, `node`/`gltfpack` resolve to the wrong paths. Run node tools from PowerShell with
  `$env:Path = "C:\Program Files\nodejs;$env:APPDATA\npm;" + $env:Path`.

## Commands

```powershell
.\.venv\Scripts\python blender\make_textures.py
.\.venv\Scripts\python blender\build_mansion.py
$env:QUALITY="draft"; .\.venv\Scripts\python blender\bake_lighting.py
$env:QUALITY="final"; $env:SAMPLES="128"; .\.venv\Scripts\python blender\bake_lighting.py
.\.venv\Scripts\python blender\pack_model.py
cd tools; node shots.mjs after
```
