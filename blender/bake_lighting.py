"""
Bake realistic lighting for Villa Marmo with Cycles, for the website.

Run after build_mansion.py (it opens out/mansion.blend):
    QUALITY=final python bake_lighting.py      # full bake (~40 min on 4 CPU cores)
    QUALITY=draft python bake_lighting.py      # quick low-res check

Produces in ../site:
    lm/<material>.webp   baked irradiance lightmaps (sRGB-encoded, scaled by lm/lm.json)
    lm/lm.json           per-map scale factors
    sky.jpg              equirectangular sky (background + reflections)
    mansion.json         model as embedded glTF, with lightmap UVs (TEXCOORD_1) and baked
                         vertex lighting on foliage (COLOR_0)
Lighting is physically based: Blender's multiple-scattering sky, a matching sun lamp, and the
chandelier / fire / pool lights from scene_meta.json. Every map is denoised with Intel OIDN's
lightmap filter. Raw float bakes are cached in out/bake_cache so a run can resume.
"""
import bpy, os, sys, json, math, time
import numpy as np
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
SITE = os.path.join(os.path.dirname(HERE), "site")
CACHE = os.path.join(OUT, "bake_cache")
QUALITY = os.environ.get("QUALITY", "final")
os.makedirs(CACHE, exist_ok=True)
os.makedirs(os.path.join(SITE, "lm"), exist_ok=True)

DRAFT = QUALITY == "draft"
SAMPLES = 8 if DRAFT else 40
RES_DIV = 4 if DRAFT else 1
SUN_DIR = Vector((-0.42, -0.72, 0.52)).normalized()     # must match site/app.js
SUN_TO_SKY = 4.0       # clear-day ratio of direct-sun to sky light on a horizontal surface

def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)

bpy.ops.wm.open_mainfile(filepath=os.path.join(OUT, "mansion.blend"))
sc = bpy.context.scene
sc.render.engine = "CYCLES"
sc.cycles.device = "CPU"
sc.cycles.samples = SAMPLES
sc.cycles.use_denoising = False
sc.cycles.max_bounces = 6
sc.cycles.diffuse_bounces = 4
sc.cycles.glossy_bounces = 2
sc.cycles.transparent_max_bounces = 16
meta = json.load(open(os.path.join(SITE, "scene_meta.json")))
LIGHTMAP = {"marble_white": 4096, "grass": 4096, "hedge": 2048, "plaster": 2048, "marble_floor": 2048,
            "marble_dark": 2048, "travertine": 2048, "paving": 2048, "teak": 2048, "fabric_cream": 1024,
            "walnut": 1024, "pool_tile": 1024, "fabric_grey": 512, "fabric_sand": 1024, "art": 256,
            "grass_far": 1024, "metal_black": 1024}
VERTEX = ["leaves_broad", "leaves_olive", "leaves_cypress", "bark", "flowers", "foliage", "gold"]

# ---------------------------------------------------------------- sky
world = bpy.data.worlds.new("Sky"); sc.world = world; world.use_nodes = True
wn = world.node_tree
sky = wn.nodes.new("ShaderNodeTexSky")
sky.sky_type = "MULTIPLE_SCATTERING"
elev = math.asin(SUN_DIR.z)
sky.sun_elevation = elev
sky.sun_disc = False
wn.links.new(sky.outputs[0], wn.nodes["Background"].inputs[0])

def render_sky(w, h, disc, path=None):
    """Render the world alone through an equirectangular camera; returns float RGB (top row first)."""
    sky.sun_disc = disc
    hidden = []
    for o in sc.objects:
        if not o.hide_render:
            o.hide_render = True; hidden.append(o)
    cam_data = bpy.data.cameras.new("pano"); cam_data.type = "PANO"
    cam_data.panorama_type = "EQUIRECTANGULAR"
    cam = bpy.data.objects.new("pano", cam_data); sc.collection.objects.link(cam)
    cam.rotation_euler = (math.pi / 2, 0, -math.pi / 2)   # equirect centre = +X, +Y at the left quarter (matches three.js)
    sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y = w, h
    sc.render.resolution_percentage = 100
    keep = sc.cycles.samples; sc.cycles.samples = 4
    sc.render.image_settings.file_format = "OPEN_EXR"
    tmp = os.path.join(CACHE, "sky_tmp.exr")
    sc.render.filepath = tmp
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(tmp)
    a = np.array(img.pixels[:], dtype=np.float32).reshape(h, w, 4)[::-1, :, :3]
    bpy.data.images.remove(img)
    sc.cycles.samples = keep
    for o in hidden: o.hide_render = False
    bpy.data.objects.remove(cam)
    sky.sun_disc = False
    return a

def equirect_dirs(w, h):
    # Blender equirect: u -> longitude (left = +180), v -> latitude (top = +90)
    lon = (0.5 - (np.arange(w) + 0.5) / w) * 2 * np.pi
    lat = (0.5 - (np.arange(h) + 0.5) / h) * np.pi
    lo, la = np.meshgrid(lon, lat)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)

# find the sun_rotation that puts the sun at SUN_DIR's azimuth (convention-proof)
want_az = math.atan2(SUN_DIR.y, SUN_DIR.x)
sky.sun_rotation = 0.0
probe = render_sky(256, 128, True)
d = equirect_dirs(256, 128)
idx = np.unravel_index(np.argmax(probe.sum(-1)), probe.shape[:2])
got_az = math.atan2(d[idx][1], d[idx][0])
sky.sun_rotation = (got_az - want_az)   # azimuth decreases as sun_rotation increases
probe = render_sky(256, 128, True)
idx = np.unravel_index(np.argmax(probe.sum(-1)), probe.shape[:2])
chk = d[idx]
log("sun check: wanted", tuple(round(v, 2) for v in SUN_DIR), "got", tuple(round(float(v), 2) for v in chk))

# full sky panorama for the website + horizontal sky irradiance
SW, SH = (1024, 512) if DRAFT else (4096, 2048)
pano = render_sky(SW, SH, True)
pano_nodisc = render_sky(512, 256, False)
dd = equirect_dirs(512, 256)
# E = sum L * cos(theta) * dOmega over the upper hemisphere; equirect dOmega = cos(lat) * (pi/H) * (2pi/W)
lat = np.arcsin(np.clip(dd[..., 2], -1, 1))
w8 = np.clip(dd[..., 2], 0, None) * np.cos(lat) * (2 * np.pi ** 2 / (512 * 256))
E_sky = float((pano_nodisc.mean(-1) * w8).sum())
log("horizontal sky irradiance", round(E_sky, 4))

# ---------------------------------------------------------------- lights
sun_data = bpy.data.lights.new("SUN", "SUN")
sun_data.energy = SUN_TO_SKY * E_sky / max(SUN_DIR.z, 0.05)
sun_data.angle = math.radians(0.6)
sun = bpy.data.objects.new("SUN", sun_data); sc.collection.objects.link(sun)
sun.rotation_euler = SUN_DIR.to_track_quat("Z", "Y").to_euler()
log("sun strength", round(sun_data.energy, 3))

for i, L in enumerate(meta["lights"]):
    ld = bpy.data.lights.new(f"L{i}", "POINT")
    ld.color = L["color"]
    ld.energy = L["intensity"] * E_sky * 9.0
    ld.shadow_soft_size = 0.35
    ob = bpy.data.objects.new(f"L{i}", ld); ob.location = L["pos"]; sc.collection.objects.link(ob)

# glass and water let light through for the bake; emissive parts glow gently
for name in ("glass", "water"):
    o = bpy.data.objects.get(name)
    if o:
        o.visible_shadow = o.visible_diffuse = o.visible_glossy = o.visible_transmission = False
        o.visible_volume_scatter = False
emit_keep = {}
for name, k in (("crystal", 3.0), ("led", 3.0), ("fire", 6.0)):
    m = bpy.data.materials.get(name)
    if m:
        b = m.node_tree.nodes["Principled BSDF"]
        emit_keep[name] = b.inputs["Emission Strength"].default_value
        b.inputs["Emission Strength"].default_value = k * E_sky

# ---------------------------------------------------------------- denoise
def oidn_denoise(arr):
    try:
        import oidn
    except Exception as e:
        log("OIDN unavailable, skipping denoise:", e); return arr
    h, w, _ = arr.shape
    src = np.ascontiguousarray(arr.astype(np.float32))
    out = np.zeros_like(src)
    dev = oidn.NewDevice(oidn.DEVICE_TYPE_CPU); oidn.CommitDevice(dev)
    flt = oidn.NewFilter(dev, "RTLightmap")
    oidn.SetSharedFilterImage(flt, "color", src, oidn.FORMAT_FLOAT3, w, h)
    oidn.SetSharedFilterImage(flt, "output", out, oidn.FORMAT_FLOAT3, w, h)
    oidn.CommitFilter(flt); oidn.ExecuteFilter(flt)
    err = oidn.GetDeviceError(dev)
    oidn.ReleaseFilter(flt); oidn.ReleaseDevice(dev)
    if err and err[0] != 0:
        log("OIDN error", err); return arr
    return out

# ---------------------------------------------------------------- bake
sc.render.bake.margin = 12
sc.render.bake.margin_type = "EXTEND"
sc.render.bake.use_pass_direct = True
sc.render.bake.use_pass_indirect = True
sc.render.bake.use_pass_color = False

def select_only(ob):
    for o in sc.objects: o.select_set(False)
    ob.select_set(True); bpy.context.view_layer.objects.active = ob

lm_raw = {}
for name, res in LIGHTMAP.items():
    ob = bpy.data.objects.get(name)
    if ob is None or "LM" not in ob.data.uv_layers:
        continue
    res = max(128, res // RES_DIV)
    cf = os.path.join(CACHE, f"{QUALITY}_{name}_{res}.npy")
    if os.path.exists(cf):
        lm_raw[name] = np.load(cf); log("cached", name); continue
    t0 = time.time()
    img = bpy.data.images.new(f"lm_{name}", res, res, float_buffer=True)
    mat = ob.data.materials[0]; nt = mat.node_tree
    uvn = nt.nodes.new("ShaderNodeUVMap"); uvn.uv_map = "LM"
    tn = nt.nodes.new("ShaderNodeTexImage"); tn.image = img
    nt.links.new(uvn.outputs["UV"], tn.inputs["Vector"])
    for n in nt.nodes: n.select = False
    tn.select = True; nt.nodes.active = tn
    ob.data.uv_layers.active = ob.data.uv_layers["LM"]
    select_only(ob)
    bpy.ops.object.bake(type="DIFFUSE")
    a = np.array(img.pixels[:], dtype=np.float32).reshape(res, res, 4)[::-1, :, :3]
    a = oidn_denoise(a)
    np.save(cf, a); lm_raw[name] = a
    ob.data.uv_layers.active = ob.data.uv_layers["UVMap"]
    nt.nodes.remove(tn); nt.nodes.remove(uvn); bpy.data.images.remove(img)
    log(f"baked {name} {res}px in {time.time() - t0:.0f}s")

vtx_raw = {}
for name in VERTEX:
    ob = bpy.data.objects.get(name)
    if ob is None:
        continue
    cf = os.path.join(CACHE, f"{QUALITY}_{name}_vtx.npy")
    me = ob.data
    for a in list(me.color_attributes): me.color_attributes.remove(a)
    attr = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
    me.color_attributes.active_color = attr
    if os.path.exists(cf):
        vtx_raw[name] = np.load(cf); log("cached", name); continue
    t0 = time.time()
    select_only(ob)
    # card corners are transparent in the leaf texture; bake them as opaque so each vertex
    # records the light reaching the leaf (other objects still see the alpha cut-outs)
    nt = ob.data.materials[0].node_tree
    bsdf = nt.nodes["Principled BSDF"]
    # (Cycles' light pass divides by surface colour, and the texture is black at the corners, so
    # bake against a plain grey surface instead)
    alpha_links = [l for l in nt.links if l.to_socket in (bsdf.inputs["Alpha"], bsdf.inputs["Base Color"])]
    src = [(l.from_socket, l.to_socket) for l in alpha_links]
    for l in alpha_links: nt.links.remove(l)
    keep_col = tuple(bsdf.inputs["Base Color"].default_value)
    bsdf.inputs["Base Color"].default_value = (0.5, 0.5, 0.5, 1)
    sc.render.bake.target = "VERTEX_COLORS"
    bpy.ops.object.bake(type="DIFFUSE")
    sc.render.bake.target = "IMAGE_TEXTURES"
    for fs, ts in src: nt.links.new(fs, ts)
    bsdf.inputs["Base Color"].default_value = keep_col
    v = np.zeros(len(attr.data) * 4, dtype=np.float32); attr.data.foreach_get("color", v)
    v = v.reshape(-1, 4)[:, :3]
    np.save(cf, v); vtx_raw[name] = v
    log(f"baked {name} vertex lighting ({len(v)} verts) in {time.time() - t0:.0f}s")

# ---------------------------------------------------------------- normalise + encode
# Exposure: sunlit pale travertine reads as bright stone (linear ~1.5 before tone mapping).
ref = lm_raw.get("travertine")
S = 1.5 / float(np.percentile(ref.mean(-1)[ref.mean(-1) > 0], 97)) if ref is not None else 1.0
log("exposure scale", round(S, 4))

def srgb(x):
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.clip(x, 0, None), 1 / 2.4) - 0.055)

from PIL import Image
rng = np.random.default_rng(0)
scales = {}
for name, a in lm_raw.items():
    e = np.clip(a * S, 0, None)
    lmax = max(1.0, float(np.percentile(e, 99.9)))
    v = srgb(np.clip(e / lmax, 0, 1)) * 255 + rng.uniform(-0.5, 0.5, e.shape)   # dither kills banding
    Image.fromarray(np.clip(v + 0.5, 0, 255).astype(np.uint8)).save(
        os.path.join(SITE, "lm", f"{name}.webp"), quality=90, method=6)
    scales[name] = round(lmax, 4)
json.dump({"scale": scales, "exposure": S, "sun_dir": list(SUN_DIR), "quality": QUALITY},
          open(os.path.join(SITE, "lm", "lm.json"), "w"), indent=1)

VSCALE = 3.0   # vertex colours store E*S/VSCALE so they fit 0..1
for name, v in vtx_raw.items():
    ob = bpy.data.objects[name]; attr = ob.data.color_attributes["Col"]
    c = np.clip(v * S / VSCALE, 0, 1)
    rgba = np.concatenate([c, np.ones((len(c), 1), np.float32)], 1).ravel()
    attr.data.foreach_set("color", rgba)

sky_lin = np.clip(pano * S / 2.0, 0, 1)
Image.fromarray((srgb(sky_lin) * 255 + 0.5).astype(np.uint8)).save(os.path.join(OUT, "sky_raw.jpg"), quality=95)
json.dump({"scale": scales, "exposure": S, "vertex_scale": VSCALE, "sky_scale": 2.0, "quality": QUALITY,
           "sun_dir": list(SUN_DIR)}, open(os.path.join(SITE, "lm", "lm.json"), "w"), indent=1)

# ---------------------------------------------------------------- export
for name, k in emit_keep.items():
    bpy.data.materials[name].node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = k
for o in [o for o in sc.objects if o.type in ("LIGHT", "CAMERA")]:
    bpy.data.objects.remove(o)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "mansion_baked.blend"))
bpy.ops.export_scene.gltf(
    filepath=os.path.join(OUT, "mansion_baked.glb"), export_format="GLB",
    export_image_format="AUTO", export_jpeg_quality=85, export_yup=True, export_apply=True,
    export_texcoords=True, export_normals=True,
    export_vertex_color="ACTIVE", export_all_vertex_colors=False,
    export_draco_mesh_compression_enable=False)
log("done")
