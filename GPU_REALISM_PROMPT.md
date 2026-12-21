# Prompt: full-realism pass on a local GPU

Paste everything below the line into a new Claude Code session opened **in this repository's folder on
your PC** (the one with the graphics card).

---

You are working on Villa Marmo, a scroll-driven 3D tour of a modern marble mansion. Read `README.md`
first. The pipeline is: `blender/make_textures.py` → `blender/build_mansion.py` → `blender/bake_lighting.py`
(Cycles lightmap bake) → `blender/pack_model.py` (gltfpack + manifest) → `site/` (Three.js + Lenis).
The live site deploys from `main` via `.github/workflows/pages.yml` to
https://ethangramly1-svg.github.io/villa-marmo/

The goal is a pass for full realism: viewers should read it as an architectural photograph, not a game.
The previous session ran on a CPU-only cloud server, where one bake took about 45 minutes. This machine
has a GPU, so use it.

## 1. Set up and prove the GPU works (do this first, then report)
- Detect the GPU and pick the Cycles backend: NVIDIA → OPTIX (fall back to CUDA), AMD → HIP,
  Intel Arc → ONEAPI, Apple → METAL. Print the device Cycles actually uses.
- Make a Python 3.13 venv, then `pip install bpy numpy pillow oidn`. Run `npm install -g gltfpack`.
  If `import oidn` fails over `libtbb`, import `bpy` first, or point it at bpy's bundled TBB, and
  document the fix in the README.
- Change `bake_lighting.py` to read a `DEVICE` env var (default: best GPU found, otherwise CPU).
  Enable every GPU device in the Cycles preferences, and use OIDN GPU denoising when it's available.
- Benchmark: time a draft bake on CPU and on GPU, and tell me the speed-up before going further.

## 2. Speed and correctness of the bake (the previous session lost time here)
- Before unwrapping lightmap UVs, delete hidden faces: box bottoms resting on other geometry, and
  faces inside walls. They waste about half of every atlas.
- Key the bake cache on a hash of each object's geometry and LM UVs, not just its name, so stale maps
  are never reused.
- After every draft bake, run automatic checks and fail loudly on: objects with more than 2% black
  texels on visible faces, inward normals, coplanar surfaces closer than 1 cm, and the sun direction
  not matching `SUN_DIR`.
- Only run a final bake once the draft passes. Don't run browser tests while a bake is running.

## 3. Realism upgrades (in priority order)
1. **Lighting quality:** with the GPU, raise the final bake to 256+ samples and 8 bounces. Bake at a
   higher density, about 1 cm per texel indoors and 2–3 cm outdoors, split into more atlases if needed.
   Also bake a separate AO detail layer for contact shadows.
2. **Furniture and props:** replace the box sofas, chairs, beds and tables with properly modelled
   pieces: rounded cushions with seams, real legs and frames, throw pillows, bedding with folds. Add
   lived-in detail: books, vases, bowls, kitchen items, towels by the pool, cushions on the loungers.
3. **Materials:** marble with subtle subsurface and clearcoat variation, brushed brass with
   anisotropy, real fabric sheen (Three.js `sheen`), wood with roughness maps, and wet-look coping at
   the pool edge.
4. **Ground:** alpha-card grass tufts along path and lawn edges near camera stops, flowers in the
   parterre beds, and a gravel texture on the garden paths.
5. **Glass and water:** Three.js `transmission` on the pool water (real refraction of the tiles) and
   on the foyer glass where the camera is close, plus caustic-style light on the pool floor (an
   animated texture is fine).
6. **Camera feel:** a subtle depth of field at chapter stops, gentle film grain, and a light
   vignette. All of it must stay off under `prefers-reduced-motion` except the grain.

## 4. Performance budgets (must hold, measure them)
- Desktop: 60 fps on a mid-range GPU at 1440p, using the existing adaptive-resolution code.
- Download: 20 MB or less total. Use KTX2/Basis compressed textures (`gltfpack -tc`, three's
  KTX2Loader) so lightmaps and textures stay compressed in GPU memory too.
- Phones: serve 2048 px lightmaps or smaller (detect with a media query or device memory). The current
  4096 px maps can crash an iPhone tab.
- Add a real error screen if loading fails or WebGL 2 is missing, instead of an endless loader.

## 5. Verify, then ship
- Screenshot all 11 chapters plus mid-transition frames in a real browser using the GPU (not
  SwiftShader). Show me a contact sheet before and after, and report the fps each chapter runs at.
- Check there are no black patches, flickering surfaces, light leaks at wall joins, or visible
  lightmap seams.
- Keep the camera path, chapter text and page structure unless I agree to changes.
- Commit in logical steps and push to `main` (no pull request). Confirm the Pages deploy succeeded
  and the live URL loads.
- Don't spend money or sign up for any paid service without asking me first.
