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
3. `blender/bake_lighting.py` sets up Blender's multiple-scattering sky, a matching sun and the interior
   lights, bakes diffuse lighting (direct + bounced) for every surface with Cycles, denoises each map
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
python blender/make_textures.py
python blender/build_mansion.py
QUALITY=final python blender/bake_lighting.py   # about an hour on 4 CPU cores; QUALITY=draft for a quick look
python blender/pack_model.py
```

## Run the site locally

```bash
cd site && python -m http.server 8000
```

Then open http://localhost:8000.
