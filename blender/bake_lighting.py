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
SAMPLES = int(os.environ.get("SAMPLES", 16 if DRAFT else 48))   # OIDN cleans the rest; see NEXT_STEPS.md
RES_DIV = 4 if DRAFT else 1
SUN_DIR = Vector((-0.42, -0.72, 0.52)).normalized()     # must match site/app.js
SUN_TO_SKY = 4.0       # clear-day ratio of direct-sun to sky light on a horizontal surface

def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)

# ---------------------------------------------------------------- render device
# DEVICE=CPU | GPU (best available) | OPTIX | CUDA | HIP | ONEAPI | METAL. Default: best GPU, else CPU.
GPU_ORDER = ["OPTIX", "CUDA", "HIP", "ONEAPI", "METAL"]

def setup_device(want):
    """Point Cycles at the requested device, enabling every GPU of that backend. Returns (kind, names)."""
    want = (want or "GPU").upper()
    if want == "CPU":
        return "CPU", ["CPU"]
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in (GPU_ORDER if want == "GPU" else [want]):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue                      # backend not compiled into this build (e.g. METAL off macOS)
        prefs.refresh_devices()
        gpus = [d for d in prefs.devices if d.type == kind]
        if not gpus:
            continue
        for d in prefs.devices:
            d.use = d.type == kind        # every GPU of this backend, and no CPU threads mixed in
        return kind, [d.name for d in gpus]
    if want != "GPU":
        raise SystemExit(f"DEVICE={want} requested but no such Cycles device was found")
    return "CPU", ["CPU"]

bpy.ops.wm.open_mainfile(filepath=os.path.join(OUT, "mansion.blend"))
sc = bpy.context.scene
sc.render.engine = "CYCLES"
DEV_KIND, DEV_NAMES = setup_device(os.environ.get("DEVICE"))
sc.cycles.device = "CPU" if DEV_KIND == "CPU" else "GPU"
log("Cycles device:", DEV_KIND, ", ".join(DEV_NAMES))
sc.cycles.samples = SAMPLES
sc.cycles.use_denoising = False
BOUNCES = 4 if DRAFT else 8
sc.cycles.max_bounces = BOUNCES
sc.cycles.diffuse_bounces = BOUNCES
sc.cycles.glossy_bounces = 2
sc.cycles.transparent_max_bounces = 16
meta = json.load(open(os.path.join(SITE, "scene_meta.json")))
# atlases (object name -> resolution) come from build_mansion.py, which sizes them by texel density
_lmj = os.path.join(OUT, "lightmaps.json")
if os.path.exists(_lmj):
    LIGHTMAP = {k: v["res"] for k, v in json.load(open(_lmj)).items()}
else:   # model built before lightmaps.json existed
    LIGHTMAP = {"marble_white": 4096, "grass": 4096, "hedge": 2048, "plaster": 2048, "marble_floor": 2048,
                "marble_dark": 2048, "travertine": 2048, "paving": 2048, "teak": 2048, "fabric_cream": 1024,
                "walnut": 1024, "pool_tile": 1024, "fabric_grey": 512, "fabric_sand": 1024, "art": 256,
                "grass_far": 1024, "metal_black": 1024}
VERTEX = ["fabric_cream", "fabric_sand", "leaves_broad", "leaves_olive", "leaves_cypress", "leaves_box", "bark", "flowers", "foliage", "gold",
          "grass_tufts", "flower_cards"]

# ---------------------------------------------------------------- sky
world = bpy.data.worlds.new("Sky"); sc.world = world; world.use_nodes = True
wn = world.node_tree

# A real sky photo (HDRI from fetch_assets.py) when present, else Blender's physical sky. The photo's sun
# is painted out: the sharp sun lamp below gives the direct light (clean shadows at low sample counts),
# at the strength the photo itself measured, and the sun direction becomes the photo's own sun.
HDRI_PATH = None
_assets = os.path.join(HERE, "assets", "assets.json")
if os.environ.get("HDRI", "1") != "0" and os.path.exists(_assets):
    _p = os.path.join(HERE, "assets", json.load(open(_assets))["hdri"])
    HDRI_PATH = _p if os.path.exists(_p) else None
SUN_RATIO = None                                   # measured sun : sky horizontal irradiance

if HDRI_PATH:
    hdri_src = bpy.data.images.load(HDRI_PATH)
    hw, hh = hdri_src.size
    px = np.array(hdri_src.pixels[:], dtype=np.float32).reshape(hh, hw, 4)[::-1].copy()   # top row first
    lum = px[..., :3] @ np.array([0.2126, 0.7152, 0.0722], np.float32)
    py_, px_ = np.unravel_index(np.argmax(lum), lum.shape)
    yy, xx = np.mgrid[0:hh, 0:hw]
    ddx = np.abs(xx - px_); ddx = np.minimum(ddx, hw - ddx)
    rdeg = np.hypot(ddx, yy - py_) * 360.0 / hw                       # rough angular distance (fine near the sun)
    ring = (rdeg > 3.0) & (rdeg < 5.0)
    fill = np.median(px[ring][:, :3], axis=0)
    core = (rdeg < 3.0) & (lum > 8.0 * float(fill @ np.array([0.2126, 0.7152, 0.0722])))
    lat = (0.5 - (np.arange(hh) + 0.5) / hh) * np.pi
    dom = (np.cos(lat) * (2 * np.pi / hw) * (np.pi / hh))[:, None]          # solid angle per pixel
    up = np.clip(np.sin(lat), 0, None)[:, None]
    excess = np.clip(lum - float(fill @ np.array([0.2126, 0.7152, 0.0722])), 0, None)
    E_sun_h = float((excess * core * dom * up).sum())
    px[core, :3] = fill
    E_sky_h = float(((px[..., :3] @ np.array([0.2126, 0.7152, 0.0722], np.float32)) * dom * up)[:hh // 2].sum())
    SUN_RATIO = E_sun_h / max(E_sky_h, 1e-6)
    hdri_nosun = bpy.data.images.new("sky_nosun", hw, hh, alpha=True, float_buffer=True)
    hdri_nosun.pixels.foreach_set(px[::-1].ravel())
    hdri_nosun.pack()
    log(f"HDRI {os.path.basename(HDRI_PATH)}: sun painted out ({int(core.sum())} px), "
        f"measured sun/sky horizontal irradiance {SUN_RATIO:.2f}")
    env = wn.nodes.new("ShaderNodeTexEnvironment"); env.image = hdri_nosun
    tco = wn.nodes.new("ShaderNodeTexCoord"); mapn = wn.nodes.new("ShaderNodeMapping")
    wn.links.new(tco.outputs["Generated"], mapn.inputs["Vector"])
    wn.links.new(mapn.outputs["Vector"], env.inputs["Vector"])
    wn.links.new(env.outputs["Color"], wn.nodes["Background"].inputs[0])
else:
    sky = wn.nodes.new("ShaderNodeTexSky")
    sky.sky_type = "MULTIPLE_SCATTERING"
    elev = math.asin(SUN_DIR.z)
    sky.sun_elevation = elev
    sky.sun_disc = False
    wn.links.new(sky.outputs[0], wn.nodes["Background"].inputs[0])

def set_disc(on):
    if HDRI_PATH: env.image = hdri_src if on else hdri_nosun
    else: sky.sun_disc = on

def render_sky(w, h, disc, path=None):
    """Render the world alone through an equirectangular camera; returns float RGB (top row first)."""
    set_disc(disc)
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
    set_disc(False)
    return a

def equirect_dirs(w, h):
    # Blender equirect: u -> longitude (left = +180), v -> latitude (top = +90)
    lon = (0.5 - (np.arange(w) + 0.5) / w) * 2 * np.pi
    lat = (0.5 - (np.arange(h) + 0.5) / h) * np.pi
    lo, la = np.meshgrid(lon, lat)
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], -1)

# find the sun_rotation that puts the sun at SUN_DIR's azimuth (convention-proof). The probe uses a
# large, bright sun disc so the brightest pixel is the sun itself, not the glow along the horizon.
def find_sun():
    pw, ph = 1024, 512
    if HDRI_PATH:
        img = render_sky(pw, ph, True).sum(-1)               # the photo's own (unclipped) sun
    else:
        keep = sky.sun_size, sky.sun_intensity
        sky.sun_size = math.radians(4.0); sky.sun_intensity = 50.0
        img = render_sky(pw, ph, True).sum(-1)
        sky.sun_size, sky.sun_intensity = keep
    dirs = equirect_dirs(pw, ph)
    m = img >= img.max() * 0.9                   # centroid of the disc core
    v = (dirs[m] * img[m][:, None]).sum(0)
    return Vector(v).normalized()

want_az = math.atan2(SUN_DIR.y, SUN_DIR.x)
if HDRI_PATH:
    # turn the photo about the vertical so its sun sits at SUN_DIR's azimuth (keeps the compositions);
    # the elevation is the photo's own, so SUN_DIR takes it (shadows match the sky you see)
    got = find_sun()
    for sign in (1, -1):
        mapn.inputs["Rotation"].default_value[2] = sign * (want_az - math.atan2(got.y, got.x))
        SKY_SUN = find_sun()
        if abs(math.remainder(math.atan2(SKY_SUN.y, SKY_SUN.x) - want_az, 2 * math.pi)) < math.radians(1.0):
            break
    SUN_DIR = SKY_SUN.copy()
    log(f"HDRI sun elevation {math.degrees(math.asin(SUN_DIR.z)):.1f} deg")
else:
    sky.sun_rotation = 0.0
    got = find_sun()
    sky.sun_rotation = math.atan2(got.y, got.x) - want_az    # azimuth decreases as sun_rotation increases
    SKY_SUN = find_sun()
log("sun check: wanted", tuple(round(v, 3) for v in SUN_DIR), "sky sun at", tuple(round(v, 3) for v in SKY_SUN))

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
if SUN_RATIO is not None:
    SUN_TO_SKY = min(4.5, max(2.0, SUN_RATIO))          # the photo's own sun, capped at 4.5 so shade keeps listing-photo fill
    log("sun/sky ratio from the photo", round(SUN_RATIO, 2), "-> using", round(SUN_TO_SKY, 2))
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
    """GPU denoise with bpy's bundled OIDN 2 (oidn_gpu.py); the pip oidn package (CPU) is the fallback."""
    try:
        sys.path.insert(0, HERE)
        import oidn_gpu
        out = oidn_gpu.denoise_lightmap(arr)
        if not getattr(oidn_denoise, "said", False):
            log("OIDN device:", oidn_gpu.device()[1], "filter:", oidn_gpu.filter_name()); oidn_denoise.said = True
        return out
    except Exception as e:
        log("GPU OIDN unavailable, using CPU oidn:", e)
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

import hashlib

def mesh_hash(ob):
    """Hash of an object's world-space geometry and lightmap UVs, so a changed mesh never reuses a stale map."""
    me = ob.data
    h = hashlib.sha1()
    co = np.zeros(len(me.vertices) * 3, np.float32); me.vertices.foreach_get("co", co)
    h.update(co.tobytes()); h.update(np.array(ob.matrix_world, np.float32).tobytes())
    lv = np.zeros(len(me.loops), np.int32); me.loops.foreach_get("vertex_index", lv); h.update(lv.tobytes())
    if "LM" in me.uv_layers:
        uv = np.zeros(len(me.loops) * 2, np.float32); me.uv_layers["LM"].data.foreach_get("uv", uv); h.update(uv.tobytes())
    return h.hexdigest()[:16]

# Every object's lighting depends on the whole scene (shadows, bounce), so the key also carries a hash
# of all geometry, the lights and the bake settings. A cache hit therefore only happens when resuming
# an interrupted run of exactly the same scene. BAKE_CACHE=0 ignores the cache.
USE_CACHE = os.environ.get("BAKE_CACHE", "1") != "0"
_sh = hashlib.sha1()
for o in sorted(sc.objects, key=lambda o: o.name):
    if o.type == "MESH":
        _sh.update(o.name.encode()); _sh.update(mesh_hash(o).encode())
    elif o.type == "LIGHT":
        _sh.update(repr((o.name, tuple(o.location), tuple(o.rotation_euler), o.data.energy, tuple(o.data.color))).encode())
_sh.update(repr((SAMPLES, sc.cycles.max_bounces, sc.cycles.diffuse_bounces, SUN_DIR[:], SUN_TO_SKY, LIGHTMAP,
                 os.path.basename(HDRI_PATH) if HDRI_PATH else "physical-sky")).encode())
SCENE_HASH = _sh.hexdigest()[:12]
log("scene hash", SCENE_HASH)

# REUSE=1: accept a cached map whose own geometry and UVs match even if the rest of the scene changed
# (e.g. after moving a few grass tufts). Fast, but other objects' shadows on it are not updated.
REUSE = os.environ.get("REUSE") == "1"

def cache_file(name, tag):
    f = os.path.join(CACHE, f"{name}_{tag}_{mesh_hash(bpy.data.objects[name])}_{SCENE_HASH}.npy")
    if REUSE and not os.path.exists(f):
        import glob
        old = sorted(glob.glob(f[:-len(SCENE_HASH) - 4] + "*.npy"), key=os.path.getmtime)
        if old:
            return old[-1]
    return f

lm_raw = {}
T_BAKE = time.time()
ONLY = set(filter(None, os.environ.get("ONLY", "").split(",")))   # bake just these (benchmarks)
for name, res in LIGHTMAP.items():
    if ONLY and name not in ONLY:
        continue
    ob = bpy.data.objects.get(name)
    if ob is None or "LM" not in ob.data.uv_layers:
        continue
    res = max(128, res // RES_DIV)
    cf = cache_file(name, res)
    if USE_CACHE and os.path.exists(cf):
        lm_raw[name] = np.load(cf); log("cached", name); continue
    t0 = time.time()
    img = bpy.data.images.new(f"lm_{name}", res, res, float_buffer=True)
    mat = ob.data.materials[0]; nt = mat.node_tree
    # the lightmap stores light arriving at the surface; a metallic BSDF has no diffuse lobe and would
    # bake black, so bake it as a dielectric
    _bsdf = nt.nodes.get("Principled BSDF"); _metal = _bsdf.inputs["Metallic"].default_value if _bsdf else 0
    if _bsdf: _bsdf.inputs["Metallic"].default_value = 0.0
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
    if _bsdf: _bsdf.inputs["Metallic"].default_value = _metal
    log(f"baked {name} {res}px in {time.time() - t0:.0f}s")

vtx_raw = {}
for name in VERTEX:
    if ONLY and name not in ONLY:
        continue
    ob = bpy.data.objects.get(name)
    if ob is None:
        continue
    cf = cache_file(name, "vtx")
    me = ob.data
    for a in list(me.color_attributes): me.color_attributes.remove(a)
    attr = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
    me.color_attributes.active_color = attr
    if USE_CACHE and os.path.exists(cf):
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

log(f"BAKE TIME {time.time() - T_BAKE:.1f}s on {DEV_KIND}")

# ---------------------------------------------------------------- automatic checks
# Run after every bake; a draft that fails stops here (CHECKS=warn only reports), so a final bake is
# never started on a broken scene.
DARK_JSON = os.path.join(OUT, "dark_faces.json")
MATERIAL_OBJECTS = set()

def run_checks():
    from PIL import Image, ImageDraw
    from mathutils.bvhtree import BVHTree
    import bmesh
    problems, notes = [], []
    dark = []
    # 1. sun: the sky's sun disc and the sun lamp must both point along SUN_DIR
    lamp_dir = (sun.matrix_world.to_3x3() @ Vector((0, 0, 1))).normalized()
    a_sky, a_lamp = math.degrees(SKY_SUN.angle(SUN_DIR)), math.degrees(lamp_dir.angle(SUN_DIR))
    notes.append(f"sun: sky disc {a_sky:.2f} deg, lamp {a_lamp:.2f} deg from SUN_DIR")
    if a_sky > 1.5 or a_lamp > 0.5:
        problems.append(f"sun direction mismatch (sky {a_sky:.2f} deg, lamp {a_lamp:.2f} deg)")
    # 2. black texels on visible faces (texels inside UV islands with ~no light)
    for name, a in lm_raw.items():
        ob = bpy.data.objects[name]; me = ob.data; res = a.shape[0]
        mask = Image.new("L", (res, res), 0); dr = ImageDraw.Draw(mask)
        uv = me.uv_layers["LM"].data
        for p in me.polygons:
            pts = [(uv[l].uv.x * res, (1 - uv[l].uv.y) * res) for l in p.loop_indices]
            dr.polygon(pts, fill=255)
        from PIL import ImageFilter
        # ignore island borders and slivers thinner than a texel: rasterisation, not lighting, decides those
        m = np.asarray(mask.filter(ImageFilter.MinFilter(3))) > 0
        if m.sum() == 0:
            continue
        lum = a.mean(-1)[m]
        thr = max(1e-6, float(np.median(lum)) * 0.01)
        full = a.mean(-1)
        for p in me.polygons:                                  # faces with no light anywhere on them
            ls = list(p.loop_indices); cu = sum((uv[l].uv for l in ls), Vector((0, 0))) / len(ls)
            pts = [cu] + [uv[l].uv.lerp(cu, 0.25) for l in ls[:4]]
            vals = [full[min(res - 1, max(0, int((1 - q.y) * res))), min(res - 1, max(0, int(q.x * res)))] for q in pts]
            if max(vals) < thr:
                dark.append({"material": ob.data.materials[0].name if name not in MATERIAL_OBJECTS else name,
                             "c": [round(v, 3) for v in ob.matrix_world @ p.center], "n": [round(v, 3) for v in p.normal]})
        frac = float((lum < thr).mean())
        if frac > 0.02:
            problems.append(f"{name}: {frac * 100:.1f}% black texels on visible faces")
        elif frac > 0.005:
            notes.append(f"{name}: {frac * 100:.2f}% black texels")
    # 3. inward normals: every closed shell must enclose positive volume (outward-facing normals)
    for name in lm_raw:
        me = bpy.data.objects[name].data
        bm = bmesh.new(); bm.from_mesh(me); bm.faces.ensure_lookup_table()
        seen, bad = set(), 0
        for f0 in bm.faces:
            if f0.index in seen: continue
            comp, stack = [], [f0]; seen.add(f0.index)
            while stack:
                f = stack.pop(); comp.append(f)
                for e in f.edges:
                    for g in e.link_faces:
                        if g.index not in seen: seen.add(g.index); stack.append(g)
            if any(len(e.link_faces) != 2 for f in comp for e in f.edges):
                continue                                    # open shell (cut by culling): no inside
            o = comp[0].verts[0].co
            vol = sum((t[0].vert.co - o).dot((t[1].vert.co - o).cross(t[2].vert.co - o)) for f in comp
                      for t in [(f.loops[0], f.loops[i], f.loops[i + 1]) for i in range(1, len(f.loops) - 1)])
            if vol < -1e-9: bad += len(comp)
        bm.free()
        if bad:
            problems.append(f"{name}: {bad} faces in inside-out shells")
    # 4. coplanar surfaces closer than 1 cm facing the same way (z-fighting / bake leak risk)
    verts, polys, owner = [], [], []
    for o in sc.objects:
        if o.type != "MESH" or o.name in VERTEX or o.name in ("glass", "water"):
            continue
        mw = o.matrix_world; base = len(verts)
        verts.extend(mw @ v.co for v in o.data.vertices)
        for p in o.data.polygons:
            polys.append([base + i for i in p.vertices]); owner.append((o.name, p.index))
    bvh = BVHTree.FromPolygons(verts, polys, epsilon=0.0)
    cop = {}
    for i, (oname, pi) in enumerate(owner):
        if oname not in lm_raw:
            continue
        p = bpy.data.objects[oname].data.polygons[pi]
        if p.area < 0.01:          # large flat faces are where z-fighting would show
            continue
        c, n = p.center, p.normal
        loc, nrm, idx, dist = bvh.ray_cast(c + n * 0.0101, -n, 0.0101)
        if idx is not None and idx != i and nrm.dot(n) > 0.98 and dist < 0.0095:
            cop[oname] = cop.get(oname, 0) + 1
    for k, v in cop.items():
        problems.append(f"{k}: {v} faces have a parallel surface less than 1 cm above them")
    if DRAFT:
        old = json.load(open(DARK_JSON)) if os.path.exists(DARK_JSON) else []
        uniq = {json.dumps(d, sort_keys=True): d for d in old + dark}
        json.dump(list(uniq.values()), open(DARK_JSON, "w"), separators=(",", ":"))
        notes.append(f"{len(dark)} sealed (never lit) faces listed for the next build to remove")
    for t in notes: log("check:", t)
    for t in problems: log("CHECK FAILED:", t)
    return problems

problems = run_checks()
if problems and DRAFT and os.environ.get("CHECKS", "fail") != "warn":
    raise SystemExit(f"{len(problems)} automatic check(s) failed; fix the scene before the final bake")
log("checks passed" if not problems else f"{len(problems)} check(s) failed (CHECKS=warn)")
if os.environ.get("BENCH"):
    sys.exit(0)

# ---------------------------------------------------------------- normalise + encode
# Exposure: sunlit pale travertine reads as bright stone (linear ~1.5 before tone mapping).
ref = lm_raw.get("travertine")
S = 1.5 / float(np.percentile(ref.mean(-1)[ref.mean(-1) > 0], 97)) if ref is not None else 1.0
log("exposure scale", round(S, 4))

def srgb(x):
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.clip(x, 0, None), 1 / 2.4) - 0.055)

from PIL import Image

def save_retry(img, path, **kw):
    """Write via a temp file and swap it in, retrying: on Windows a scanner or indexer can hold the
    old file open for a moment, which makes a direct overwrite fail with EINVAL/EACCES."""
    ext = os.path.splitext(path)[1]
    tmp = path + ".tmp" + ext
    for k in range(20):
        try:
            img.save(tmp, **kw); os.replace(tmp, path); return
        except OSError:
            time.sleep(0.25 * (k + 1))
    raise OSError(f"could not write {path}")

rng = np.random.default_rng(0)
scales = {}
for name, a in lm_raw.items():
    e = np.clip(a * S, 0, None)
    lmax = max(1.0, float(np.percentile(e, 99.9)))
    v = srgb(np.clip(e / lmax, 0, 1)) * 255 + rng.uniform(-0.5, 0.5, e.shape)   # dither kills banding
    im8 = Image.fromarray(np.clip(v + 0.5, 0, 255).astype(np.uint8))
    save_retry(im8, os.path.join(SITE, "lm", f"{name}.webp"), quality=90, method=6)
    os.makedirs(os.path.join(OUT, "lm_png"), exist_ok=True)       # lossless copy for KTX2 packing
    im8.save(os.path.join(OUT, "lm_png", f"{name}.png"))
    scales[name] = round(lmax, 4)
json.dump({"scale": scales, "exposure": S, "sun_dir": list(SUN_DIR), "quality": QUALITY},
          open(os.path.join(SITE, "lm", "lm.json"), "w"), indent=1)

VSCALE = 3.0   # vertex colours store E*S/VSCALE so they fit 0..1

# Upholstery vertex lighting has sampling noise (images get OIDN; vertex colours don't). Light on soft
# fabric varies slowly, so diffuse it a little across each connected cushion: noise goes, the shading
# between separate cushions (not connected) stays.
SMOOTH_VTX = {"fabric_cream": 8, "fabric_sand": 8}
def smooth_vertex_light(me, v, iters):
    e = np.empty(len(me.edges) * 2, np.int32); me.edges.foreach_get("vertices", e); e = e.reshape(-1, 2)
    cnt = np.zeros(len(v)); np.add.at(cnt, e[:, 0], 1); np.add.at(cnt, e[:, 1], 1); cnt = np.maximum(cnt, 1)[:, None]
    for _ in range(iters):
        acc = np.zeros_like(v); np.add.at(acc, e[:, 0], v[e[:, 1]]); np.add.at(acc, e[:, 1], v[e[:, 0]])
        v = 0.5 * v + 0.5 * acc / cnt
    return v
for name in list(vtx_raw):
    if name in SMOOTH_VTX:
        vtx_raw[name] = smooth_vertex_light(bpy.data.objects[name].data, vtx_raw[name], SMOOTH_VTX[name])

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
