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

## Scanned materials, sky photo and scroll pacing (2026-12-21)

- `blender/fetch_assets.py` downloads CC0 scans from Poly Haven into `blender/assets/` (git-ignored):
  travertine <- marble_01, paving <- granite_tile, walnut <- wood_table_001, teak <- black_walnut_veneer_01
  (plank joints drawn on), lawn <- leafy_grass (luminance only, so no autumn leaves), gravel <-
  gravel_floor_02, plaster relief <- painted_plaster_wall. Poly Haven has no white veined or black
  marble, so the marbles stay procedural. The far lawn keeps the procedural texture.
- Sky: rustig_koppie_puresky (clear, sun 28 deg). kloofendal_38d_partly_cloudy was tried first and made
  every view look overcast (its sun is only 1.1x the sky light through haze).
- Scroll: the original scroll-linked camera, just slower: wheel multiplier 0.45, Lenis lerp 0.06,
  chapters 210 vh, camera glide `CAM_EASE = 3`. (A constant-speed follower was tried and reverted:
  the camera kept moving after the wheel stopped, which felt disconnected.) `tools/smoothtest.mjs`
  measures frame-by-frame jitter under wheel notches and a scrollbar drag.
- Camera: two-point perspective (app.js `aim()`): level camera plus lens shift, so verticals stay
  vertical; full up to 20 deg of tilt, fading out by 35 deg so aerials keep natural perspective.

## Trees and hedges (2026-12-21)

- Leaf textures (make_textures.py `spray()`): real-scale leaves (broadleaf ~9 cm, olive 6 cm) on
  branching twigs, two-tone per leaf, drawn at 2x for smooth alpha; cypress fronds; boxwood sprigs
  (`leaves_box`) and a three-layer boxwood hedge texture.
- Crowns (build_mansion.py `leafy_tree()`): 5-9 leaf clumps per tree on limbs, cards on each clump's
  shell. Cards carry custom normals pointing out of their clump (`card(centre=...)`), so the per-vertex
  bake shades each crown as a volume instead of random flat cards. Cypresses: denser upward fronds with
  an irregular outline and normals out from the trunk axis.
- Hedges (`hedge()`): rounded profile swept along the hedge with a few cm of bulge, plus a fringe of
  boxwood sprigs along the top edges and on topiary (`topiary_fringe()`).
- Site: alpha-to-coverage for soft leaf edges and a gentle breeze in the vertex shader (`SWAY`), off
  under reduced motion.

## Reflections, water, haze, upholstery (2026-12-21)

- Reflection probes (app.js "reflection probes"): at load the scene is rendered into a cube map inside
  the ground floor and above the pool, and marble, walnut, brass, fabric sheen, pool tile, terrace stone
  and water look their reflections up with box projection (`bpDir`), so rooms and the house appear where
  they are. Surfaces outside a probe's box fall back to a plain direction lookup.
- Water: one Fresnel surface (the extra clearcoat doubled the sky glare), deeper tint, calmer ripples.
- Haze: fog colour read from the sky photo's horizon at load; starts at 70 m, full at 1050 m.
- Upholstery (fabric_cream, fabric_sand) is lit per vertex, not by lightmap: edges split to <= 24 cm,
  vertex light smoothed over each connected cushion (`SMOOTH_VTX`) to remove sampling noise. The rug
  (fabric_grey) keeps its lightmap.
- Not done on purpose: screen-space AO. The lightmaps already hold contact shadowing at 1 cm/texel, and
  GTAO would draw the alpha-tested leaf cards as solid squares in its normal pass.
- Roof: the hedge strip on the roof is gone.

## Desktop-only, no size budget (2026-12-21)

The owner's call: this is a private realism experiment viewed on a fast wired desktop, so the 20 MB
download budget no longer applies (phones keep their own smaller lightmap set). Quality settings now:
lightmaps 0.7 cm/texel indoors and 1.6 cm outdoors (budget 130 M texels, ~25 min final bake), every
lightmap UASTC KTX2, scanned textures at full 2K with full-size normal maps, denser foliage, 1024 px
reflection probes, and up to 2x supersampling on desktop (adaptQuality backs off if frames slow down).
The header no longer has a dark gradient band; its text carries a soft shadow instead.

## Countryside, clouds and haze (2026-12-21)

- `blender/landscape.py` is the single source for the land outside the hedges: `height()` (level at the
  hedges and drive, rises of several metres in the grounds, rolling hills from ~300 m, higher ground to
  the north), the field patchwork (`field_colour_map`, painted into textures/terrain.jpg) and tree sites.
- build_mansion.py: the outer lawn is now a 4 m grid following `height()` (lightmapped, the woodland
  stands on it); `terrain` (to +-2.6 km) and `far_trees` (forest clumps, olive groves, oak-like lone
  trees) are vertex-lit geometry.
- bake_lighting.py renders a second panorama layer after baking: farmland to 40 km, a mountain range
  (tallest to the north, behind the house) and a hill town ~6 km south, path-traced with the same sun and
  sky, aerial perspective in every material (1 - exp(-d / 22 km) toward the sky's colour 4-12 deg up).
  pack_model.py composites it over the 8K sky. The site's fog uses the same law and colour (lm.json
  `haze`, `haze_l`), so real terrain meets the painted horizon without a seam.
- Sky: kloofendal_48d_partly_cloudy_puresky at 8K (white cumulus). No brightness lift on the sky any more.

## Not done

1. **KTX2 (done for lightmaps).** All 24 lightmaps are KTX2 on desktop and phone via the native
   gltfpack in `tools/bin/` (place `gltfpack.exe` from the meshoptimizer releases there on a new PC).
   The model's own textures stay JPEG/PNG by choice (see README). Far paving joints are a touch softer
   than with WebP because the encoder's mip filter averages in linear light; UASTC didn't change it.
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
