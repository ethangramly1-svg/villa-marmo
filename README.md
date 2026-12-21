# Villa Marmo

A scroll-driven 3D tour of a concept modern marble mansion. The whole estate is modelled procedurally
in Blender (Python), and the website flies a camera through it with Three.js as you scroll.

## Layout

- `blender/make_textures.py` generates the tileable textures (marble, travertine, wood, grass, hedge, tile) into `blender/textures/`.
- `blender/build_mansion.py` builds the house, interiors, chandeliers, balcony, pool terrace and gardens. It writes:
  - `blender/out/mansion.blend`: editable Blender file
  - `blender/out/mansion.glb`: portable model (also imports into Roblox Studio and other tools)
  - `site/mansion.json`: the same model as embedded glTF, which the website loads
  - `site/scene_meta.json`: chandelier/pool/fire light positions for the website
- `site/` is the website: `index.html` (layout and chapter text), `app.js` (scene, materials, scroll camera path), and `vendor/three` (Three.js r186, MIT).

## Rebuild

```bash
pip install bpy numpy pillow          # bpy needs Python 3.13
python blender/make_textures.py
python blender/build_mansion.py
```

## Run the site locally

```bash
cd site && python -m http.server 8000
```

Then open http://localhost:8000.

## Live site (GitHub Pages)

`.github/workflows/pages.yml` deploys `site/` to GitHub Pages on every push to `main`.
One-time setup: in the repository's **Settings → Pages**, set **Source** to **GitHub Actions**.
The site is then served at https://ethangramly1-svg.github.io/villa-marmo/
