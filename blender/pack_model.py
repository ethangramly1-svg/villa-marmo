"""
Compress the baked model for the web and write the site's download manifest.

    python pack_model.py

Needs gltfpack (npm install -g gltfpack). Reads out/mansion_baked.glb and writes:
    ../site/mansion.json   meshopt-compressed glTF with its buffer embedded (served as JSON)
    ../site/manifest.json  byte sizes of everything the page downloads, for an honest progress bar
"""
import json, os, struct, base64, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
SITE = os.path.join(os.path.dirname(HERE), "site")

src = os.path.join(OUT, "mansion_baked.glb")
packed = os.path.join(OUT, "mansion_packed.glb")
# -cc: meshopt compression, -kv: keep the lightmap UVs (TEXCOORD_1) though no material samples them,
# -km/-kn: keep material and mesh names (the site restyles by name),
# -vpf: float positions (a shared 16-bit grid over the 440 m scene snaps to ~7 mm, which merged the
#       marble floor with the slab 5 mm below it and made them flicker through each other),
# -vtf: float UVs (quantised lightmap UVs would lose their dequantisation transform)
import shutil
# GLTFPACK can point at a native gltfpack build with BasisU (the npm build has none); then the model's
# textures and the lightmaps are written as KTX2, which stays compressed in GPU memory too.
# A native build dropped in tools/bin/ is found automatically.
_local = os.path.join(os.path.dirname(HERE), "tools", "bin", "gltfpack.exe" if os.name == "nt" else "gltfpack")
GLTFPACK = (os.environ.get("GLTFPACK") or (_local if os.path.exists(_local) else None)
            or shutil.which("gltfpack") or "gltfpack")

def has_basisu():
    """True if this gltfpack can write KTX2: try it on a one-triangle glTF with a 4x4 texture."""
    import struct as st, tempfile
    from PIL import Image
    d = tempfile.mkdtemp()
    Image.new("RGB", (4, 4), (128, 128, 128)).save(os.path.join(d, "t.png"))
    buf = st.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0) + st.pack("<6f", 0, 0, 1, 0, 0, 1)
    doc = {"asset": {"version": "2.0"},
           "buffers": [{"byteLength": len(buf), "uri": "data:application/octet-stream;base64," + base64.b64encode(buf).decode()}],
           "bufferViews": [{"buffer": 0, "byteLength": 36}, {"buffer": 0, "byteOffset": 36, "byteLength": 24}],
           "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]},
                         {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC2"}],
           "images": [{"uri": "t.png"}], "textures": [{"source": 0}],
           "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
           "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "material": 0}]}],
           "nodes": [{"mesh": 0}], "scenes": [{"nodes": [0]}], "scene": 0}
    json.dump(doc, open(os.path.join(d, "t.gltf"), "w"))
    r = subprocess.run([GLTFPACK, "-i", os.path.join(d, "t.gltf"), "-o", os.path.join(d, "o.glb"), "-tc"],
                       capture_output=True, text=True)
    return r.returncode == 0

def gltfpack(*args):
    subprocess.run([GLTFPACK, *args], check=True)

def KTX2_NODE_AVAILABLE():
    return (os.environ.get("KTX2", "1") != "0"
            and os.path.isdir(os.path.join(os.path.dirname(HERE), "tools", "node_modules", "ktx2-encoder")))

KTX2 = has_basisu() and os.environ.get("KTX2", "1") != "0"
# The model's own textures stay JPEG/PNG unless MODEL_KTX2=1: in side-by-side shots ETC1S softened the
# paving joints and marble veins (UASTC fixed less than it cost: the download went past 20 MB), and
# these textures are a small share of GPU memory next to the lightmaps, which always go KTX2.
MODEL_KTX2 = KTX2 and os.environ.get("MODEL_KTX2", "0") == "1"
print("texture format: model", "KTX2" if MODEL_KTX2 else "JPEG/PNG", "| lightmaps",
      "KTX2 (gltfpack)" if KTX2 else "KTX2 (tools/ktx2.mjs) where it can" if KTX2_NODE_AVAILABLE() else "WebP")
gltfpack("-i", src, "-o", packed, "-cc", "-kv", "-km", "-kn", "-vpf", "-vtf", "-vn", "10",
         *(["-tc", "-tq", "10", "-tu", "normal"] if MODEL_KTX2 else []))

data = open(packed, "rb").read()
magic, version, length = struct.unpack_from("<4sII", data, 0)
assert magic == b"glTF"
off, doc, binc = 12, None, b""
while off < length:
    clen, ctype = struct.unpack_from("<I4s", data, off)
    chunk = data[off + 8: off + 8 + clen]
    if ctype == b"JSON":
        doc = json.loads(chunk)
    elif ctype == b"BIN\x00":
        binc = chunk
    off += 8 + clen
for b in doc["buffers"]:
    if "uri" not in b and not b.get("extensions", {}).get("EXT_meshopt_compression", {}).get("fallback"):
        b["uri"] = "data:application/octet-stream;base64," + base64.b64encode(binc).decode()
        break
def write_retry(path, text):
    """Write via a temp file and swap it in, retrying: Windows briefly locks files a server just read."""
    import time
    tmp = path + ".tmp"
    for i in range(10):
        try:
            with open(tmp, "w") as fh:
                fh.write(text)
            os.replace(tmp, path)
            return
        except OSError:
            if i == 9: raise
            time.sleep(1 + i)
write_retry(os.path.join(SITE, "mansion.json"), json.dumps(doc, separators=(",", ":")))

# Sky for the website: lift it to a bright daytime look and fill the black below-horizon half with
# ground colour, so glass and water reflect landscape instead of a void.
def finish_sky():
    """Sky photo + the countryside layer (land_raw.png, premultiplied, from bake_lighting.py) into the
    site's backdrop. No brightness lift: the far landscape and the site's haze use the sky's true
    horizon radiance, so the sky must stay at its true level for the real terrain to meet it seamlessly."""
    from PIL import Image
    import numpy as np
    dec = lambda a: np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    a = np.asarray(Image.open(os.path.join(OUT, "sky_raw.jpg")).convert("RGB")).astype(np.float32) / 255
    sky = dec(a)
    h, w, _ = sky.shape
    lat = (0.5 - (np.arange(h) + 0.5) / h) * 180.0
    horizon = sky[np.argmin(np.abs(lat - 1.0))].mean(0)
    ground = np.array([0.075, 0.095, 0.06])
    t = np.clip((-lat) / 6.0, 0, 1)[:, None, None]                     # fallback below the horizon
    below = (horizon * (1 - t) + ground * t)
    out = np.where((lat < 0)[:, None, None], below, sky)
    blend = np.clip((lat + 0.6) / 1.2, 0, 1)[:, None, None]
    out = out * blend + below * (1 - blend)
    lp = os.path.join(OUT, "land_raw.png")
    if os.path.exists(lp):
        land = np.asarray(Image.open(lp).convert("RGBA").resize((w, h), Image.LANCZOS)).astype(np.float32) / 255
        out = dec(land[..., :3]) + (1 - land[..., 3:4]) * out           # premultiplied "over"
    enc = np.where(out <= 0.0031308, out * 12.92, 1.055 * np.clip(out, 0, 1) ** (1 / 2.4) - 0.055)
    import time
    dst = os.path.join(SITE, "sky.jpg"); tmp = dst + ".tmp.jpg"
    Image.fromarray((np.clip(enc, 0, 1) * 255 + 0.5).astype(np.uint8)).save(tmp, quality=92)
    for i in range(10):                                   # Windows: a server may hold the old file briefly
        try:
            os.replace(tmp, dst); break
        except OSError:
            if i == 9: raise
            time.sleep(1 + i)

if os.path.exists(os.path.join(OUT, "sky_raw.jpg")):
    finish_sky()

# KTX2 lightmaps without a native gltfpack: tools/ktx2.mjs runs the Basis Universal encoder as WASM
# (npm ktx2-encoder, installed by `npm install` in tools/). That build cannot encode images over
# 12 Mpix, so 4096 px maps stay WebP on desktop; every map up to 2048 px, and the whole phone set, is
# ETC1S KTX2, which stays compressed in GPU memory (about 1/8 of RGBA8).
TOOLS = os.path.join(os.path.dirname(HERE), "tools")
NODE = shutil.which("node") or r"C:\Program Files\nodejs\node.exe"
KTX2_NODE = (os.environ.get("KTX2", "1") != "0" and os.path.exists(NODE)
             and os.path.isdir(os.path.join(TOOLS, "node_modules", "ktx2-encoder")))
KTX2_MAX = 12 * 1024 * 1024
# LM_UASTC=paving,... encodes those lightmaps as UASTC (larger). Tried for the paving joints: no visible
# gain, since their slight softening in the distance comes from the mip filter, not the compression.
LM_UASTC = set(filter(None, os.environ.get("LM_UASTC", "*").split(",")))   # "*" = every lightmap (no size limit here)

def encode_lightmaps_node(meta, names, source, lmdir, small):
    from PIL import Image
    import time
    from concurrent.futures import ThreadPoolExecutor
    tmp = os.path.join(OUT, "lm_ktx"); os.makedirs(tmp, exist_ok=True)
    t0 = time.time()
    jobs, files, small_files, copies = [], {}, {}, []
    def job(name, im, out):
        raw = os.path.join(tmp, name + f"_{im.width}.raw")
        open(raw, "wb").write(im.convert("RGBA").tobytes())
        jobs.append({"in": raw, "out": out, "w": im.width, "h": im.height, "quality": 255})
    for n in names:
        im = Image.open(source(n)).convert("RGB")
        full_ktx = im.width * im.height <= KTX2_MAX
        if full_ktx:
            job(n, im, os.path.join(lmdir, n + ".ktx2")); files[n] = n + ".ktx2"
        else:
            im.save(os.path.join(lmdir, n + ".webp"), quality=90, method=6); files[n] = n + ".webp"
        if im.width > 2048:
            job(n, im.resize((2048, 2048 * im.height // im.width), Image.LANCZOS), os.path.join(small, n + ".ktx2"))
        else:
            copies.append(n)                           # same pixels: reuse the desktop file
        small_files[n] = n + ".ktx2"
    jobs.sort(key=lambda j: -j["w"] * j["h"])           # biggest first so the workers finish together
    jf = os.path.join(tmp, "jobs.json"); json.dump(jobs, open(jf, "w"))
    workers = max(1, min(len(jobs), (os.cpu_count() or 4) - 1))
    def run(i):
        r = subprocess.run([NODE, os.path.join(TOOLS, "ktx2.mjs"), jf, str(i), str(workers)],
                           cwd=TOOLS, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError(r.stderr[-800:])
        return [l for l in r.stdout.splitlines() if l.endswith(" s") and "KB" in l]
    with ThreadPoolExecutor(workers) as ex:
        for lines in ex.map(run, range(workers)):
            for l in lines: print("  ktx2", l)
    for n in copies:
        shutil.copyfile(os.path.join(lmdir, n + ".ktx2"), os.path.join(small, n + ".ktx2"))
    for n in names:                                      # drop the other format's leftovers
        if files[n].endswith(".ktx2") and os.path.exists(os.path.join(lmdir, n + ".webp")):
            os.remove(os.path.join(lmdir, n + ".webp"))
        if files[n].endswith(".webp") and os.path.exists(os.path.join(lmdir, n + ".ktx2")):
            os.remove(os.path.join(lmdir, n + ".ktx2"))
    for j in jobs:
        os.remove(j["in"])
    meta["format"] = "ktx2"
    meta["files"], meta["small_files"] = files, small_files
    print(f"lightmaps: {sum(f.endswith('.ktx2') for f in files.values())} KTX2 + "
          f"{sum(f.endswith('.webp') for f in files.values())} WebP (over the encoder's 12 Mpix limit), "
          f"phone set all KTX2, {time.time() - t0:.0f} s with {workers} workers")

# Lightmaps: phones get a set capped at 2048 px (4096 px maps can crash an iPhone tab).
def pack_lightmaps():
    from PIL import Image
    lmdir = os.path.join(SITE, "lm"); small = os.path.join(lmdir, "m")
    os.makedirs(small, exist_ok=True)
    meta = json.load(open(os.path.join(lmdir, "lm.json")))
    names = list(meta["scale"])
    src_dir = os.path.join(OUT, "lm_png")              # lossless copies written by bake_lighting.py
    def source(n):
        p = os.path.join(src_dir, n + ".png")
        return p if os.path.exists(p) else os.path.join(lmdir, n + ".webp")
    for f in os.listdir(small):
        os.remove(os.path.join(small, f))
    for k in ("files", "small_files"):
        meta.pop(k, None)
    if not KTX2 and KTX2_NODE:
        encode_lightmaps_node(meta, names, source, lmdir, small)
    elif KTX2:
        # gltfpack encodes images only inside a glTF: wrap every lightmap in a throwaway glTF
        import struct as st
        tmp = os.path.join(OUT, "lm_ktx"); os.makedirs(tmp, exist_ok=True)
        for n in names:
            Image.open(source(n)).convert("RGB").save(os.path.join(tmp, n + ".png"))
        is_u = lambda n: "*" in LM_UASTC or n in LM_UASTC
        uastc = [n for n in names if is_u(n)]
        for group, enc in (([n for n in names if not is_u(n)], ["-tq", "9"]), (uastc, ["-tu", "-tq", "9"])):
            if not group: continue
            buf = st.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0) + st.pack("<6f", 0, 0, 1, 0, 0, 1)
            k = len(group)
            doc = {"asset": {"version": "2.0"},
                   "buffers": [{"byteLength": len(buf), "uri": "data:application/octet-stream;base64," + base64.b64encode(buf).decode()}],
                   "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36}, {"buffer": 0, "byteOffset": 36, "byteLength": 24}],
                   "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]},
                                 {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC2"}],
                   "images": [{"uri": n + ".png"} for n in group], "textures": [{"source": i} for i in range(k)],
                   "materials": [{"name": n, "pbrMetallicRoughness": {"baseColorTexture": {"index": i}}} for i, n in enumerate(group)],
                   "meshes": [{"name": n, "primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "material": i}]} for i, n in enumerate(group)],
                   "nodes": [{"mesh": i, "name": n, "translation": [i * 2, 0, 0]} for i, n in enumerate(group)],
                   "scenes": [{"nodes": list(range(k))}], "scene": 0}
            json.dump(doc, open(os.path.join(tmp, "in.gltf"), "w"))
            for out_dir, extra in ((lmdir, []), (small, ["-tl", "2048"])):
                gltfpack("-i", os.path.join(tmp, "in.gltf"), "-o", os.path.join(tmp, "out.glb"), "-tc", *enc, "-km", "-kn", "-ke", *extra)
                data = open(os.path.join(tmp, "out.glb"), "rb").read()
                jl = st.unpack_from("<I", data, 12)[0]
                d = json.loads(data[20:20 + jl]); bin_ = data[20 + jl + 8:]
                for m in d["materials"]:
                    tex = d["textures"][m["pbrMetallicRoughness"]["baseColorTexture"]["index"]]
                    img = d["images"][tex.get("extensions", {}).get("KHR_texture_basisu", {}).get("source", tex.get("source"))]
                    bv = d["bufferViews"][img["bufferView"]]
                    open(os.path.join(out_dir, m["name"] + ".ktx2"), "wb").write(bin_[bv.get("byteOffset", 0): bv.get("byteOffset", 0) + bv["byteLength"]])
        for n in names:
            w = os.path.join(lmdir, n + ".webp")
            if os.path.exists(w): os.remove(w)
        meta["format"] = "ktx2"
    else:
        for n in names:
            im = Image.open(source(n)).convert("RGB")
            if im.width > 2048:
                im = im.resize((2048, 2048 * im.height // im.width), Image.LANCZOS)
            im.save(os.path.join(small, n + ".webp"), quality=90, method=6)
            for f in (os.path.join(lmdir, n + ".ktx2"),):
                if os.path.exists(f): os.remove(f)
        meta["format"] = "webp"
    meta["small"] = "m/"
    json.dump(meta, open(os.path.join(lmdir, "lm.json"), "w"), indent=1)
    return meta["format"]

fmt = pack_lightmaps()
lmmeta = json.load(open(os.path.join(SITE, "lm", "lm.json")))
lmfiles = (list(lmmeta["files"].values()) if "files" in lmmeta else
           [f for f in os.listdir(os.path.join(SITE, "lm")) if f.endswith("." + fmt)])
files = (["mansion.json", "sky.jpg", "lm/lm.json"] + sorted("lm/" + f for f in lmfiles)
         + sorted("lm/m/" + f for f in os.listdir(os.path.join(SITE, "lm", "m"))))
manifest = {f: os.path.getsize(os.path.join(SITE, f)) for f in files}
json.dump(manifest, open(os.path.join(SITE, "manifest.json"), "w"), indent=1)
print("packed", os.path.getsize(src) // 1024, "KB ->", os.path.getsize(packed) // 1024, "KB;",
      "site total", sum(manifest.values()) // 1024, "KB")
