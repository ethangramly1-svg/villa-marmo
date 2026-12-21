# Villa Marmo

A scroll-driven 3D tour of a concept modern marble mansion. The estate is modelled procedurally in
Blender (Python) and its lighting is path-traced with Cycles and baked into lightmaps, so the
browser can show soft, realistic sunlight, sky bounce and chandelier glow without realtime shadows.

Live site: https://ethangramly1-svg.github.io/villa-marmo/

## How it is made

1. `blender/make_textures.py` generates tileable textures, normal maps, bark and alpha leaf cards into `blender/textures/`.
2. `blender/build_mansion.py` builds the house, interiors, chandeliers, balcony, pool terrace, gardens and
   trees (branches plus thousands of leaf cards), bevels every edge, and unwraps a second "LM" UV map
   for lightmaps. It writes `blender/out/mansion.blend` and `.glb`, plus `site/scene_meta.json`
   (chandelier, fire and pool light positions).
3. `blender/bake_lighting.py` lights the scene with a real sky photo (Poly Haven HDRI, turned so its
   sun keeps the design's compass direction, the sun painted out and replaced by a sharp sun lamp at the
   photo's measured strength, capped at 4.5x the sky) or, without the download, Blender's
   multiple-scattering sky; plus the interior lights. It bakes diffuse lighting (direct + bounced) for every surface with Cycles, denoises each map
   with Intel Open Image Denoise's lightmap filter, and stores foliage lighting per vertex.
   Outputs: `site/lm/*.webp` + `site/lm/lm.json`, `blender/out/sky_raw.jpg`, `blender/out/mansion_baked.blend` and `.glb`.
4. `blender/pack_model.py` compresses the model with gltfpack (meshopt), embeds it as `site/mansion.json`,
   finishes the sky panorama (`site/sky.jpg`) and writes `site/manifest.json` for the loading bar.

`site/` is the website: `index.html` (layout and chapter text), `app.js` (scene, baked materials,
scroll-linked camera, adaptive resolution), `vendor/three` (Three.js r186, MIT) and `vendor/lenis`
(Lenis 1.3.30 smooth scrolling, MIT).

## Rebuild

```bash
pip install bpy numpy pillow oidn      # bpy needs Python 3.13
npm install -g gltfpack
(cd tools && npm install)                         # KTX2 encoder (WASM) and the screenshot tool
python blender/fetch_assets.py                   # ~57 MB of CC0 scans + sky photo from Poly Haven (optional)
python blender/make_textures.py                   # tints the scans to the design palette (procedural without them)
python blender/build_mansion.py                  # ~10 s: geometry, hidden-face culling, lightmap UVs
QUALITY=draft python blender/bake_lighting.py   # ~40 s on a GPU, then automatic checks
python blender/build_mansion.py                  # removes faces the draft found sealed (never lit)
QUALITY=final python blender/bake_lighting.py   # ~15 min on a GTX 1660 SUPER (48 samples, 8 bounces)
python blender/pack_model.py
```

- **GPU:** `DEVICE` picks the Cycles device: `GPU` (default: the best of OPTIX, CUDA, HIP, ONEAPI or METAL,
  with every GPU of that backend enabled), `CPU`, or a backend name. Lightmaps are denoised on the GPU
  with the OIDN 2 bundled in bpy (`blender/oidn_gpu.py`); the pip `oidn` package is the CPU fallback.
  On Windows `import oidn` works with or without importing bpy first. If it fails over `libtbb` on
  Linux, import `bpy` first so its bundled TBB is loaded.
- **Speed:** bake time is about texels × samples (≈0.21 µs per texel-sample on a GTX 1660 SUPER).
  `build_mansion.py` sizes atlases from texel densities within `LM_BUDGET_M` (default 80 M texels);
  `SAMPLES` overrides the sample count; `ONLY=a,b` re-bakes chosen atlases; `BAKE_CACHE=0` ignores the
  cache (keyed on geometry, lightmap UVs and the whole scene).
- **Checks:** after each bake: sun direction, black texels inside lightmap islands, inside-out shells and
  parallel surfaces under 1 cm. A failing draft stops before the final (`CHECKS=warn` only reports).
- **KTX2:** every lightmap ships as ETC1S KTX2 (stays compressed in GPU memory). `pack_model.py` uses
  a native gltfpack with BasisU when it finds one (`tools/bin/gltfpack.exe`, not in git, or `GLTFPACK`),
  else `tools/ktx2.mjs` (npm WASM encoder; can't do 4096 px maps, those stay WebP). The model's own
  textures stay JPEG/PNG: ETC1S visibly softened paving joints and marble veins, and UASTC pushed the
  download past 20 MB (`MODEL_KTX2=1` to try again). `KTX2=0` falls back to WebP everywhere.

## Run the site locally

```bash
cd site && python -m http.server 8000
```

Then open http://localhost:8000.
