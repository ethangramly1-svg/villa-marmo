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
GLTFPACK = os.environ.get("GLTFPACK") or shutil.which("gltfpack") or "gltfpack"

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

KTX2 = has_basisu() and os.environ.get("KTX2", "1") != "0"
print("texture format:", "KTX2 (BasisU)" if KTX2 else "WebP/JPEG (this gltfpack has no BasisU)")
gltfpack("-i", src, "-o", packed, "-cc", "-kv", "-km", "-kn", "-vpf", "-vtf", "-vn", "10",
         *(["-tc", "-tq", "8"] if KTX2 else []))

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
with open(os.path.join(SITE, "mansion.json"), "w") as fh:
    json.dump(doc, fh, separators=(",", ":"))

# Sky for the website: lift it to a bright daytime look and fill the black below-horizon half with
# ground colour, so glass and water reflect landscape instead of a void.
def finish_sky():
    from PIL import Image
    import numpy as np
    raw = os.path.join(OUT, "sky_raw.jpg")
    a = np.asarray(Image.open(raw).convert("RGB")).astype(np.float32) / 255
    lin = np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)
    h, w, _ = lin.shape
    lat = (0.5 - (np.arange(h) + 0.5) / h) * 180.0
    sky = lin * 1.45
    horizon = sky[np.argmin(np.abs(lat - 1.0))].mean(0)
    ground = np.array([0.075, 0.095, 0.06]) * 1.45
    t = np.clip((-lat) / 6.0, 0, 1)[:, None, None]                     # 0 at horizon -> 1 at 6 deg below
    below = (horizon * (1 - t) + ground * t)
    out = np.where((lat < 0)[:, None, None], below, sky)
    blend = np.clip((lat + 0.6) / 1.2, 0, 1)[:, None, None]            # soften the seam
    out = out * blend + below * (1 - blend)
    enc = np.where(out <= 0.0031308, out * 12.92, 1.055 * np.clip(out, 0, 1) ** (1 / 2.4) - 0.055)
    Image.fromarray((np.clip(enc, 0, 1) * 255 + 0.5).astype(np.uint8)).save(os.path.join(SITE, "sky.jpg"), quality=88)

if os.path.exists(os.path.join(OUT, "sky_raw.jpg")):
    finish_sky()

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
    if KTX2:
        # gltfpack encodes images only inside a glTF: wrap every lightmap in a throwaway glTF
        import struct as st
        tmp = os.path.join(OUT, "lm_ktx"); os.makedirs(tmp, exist_ok=True)
        for n in names:
            Image.open(source(n)).convert("RGB").save(os.path.join(tmp, n + ".png"))
        buf = st.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0) + st.pack("<6f", 0, 0, 1, 0, 0, 1)
        k = len(names)
        doc = {"asset": {"version": "2.0"},
               "buffers": [{"byteLength": len(buf), "uri": "data:application/octet-stream;base64," + base64.b64encode(buf).decode()}],
               "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 36}, {"buffer": 0, "byteOffset": 36, "byteLength": 24}],
               "accessors": [{"bufferView": 0, "componentType": 5126, "count": 3, "type": "VEC3", "min": [0, 0, 0], "max": [1, 1, 0]},
                             {"bufferView": 1, "componentType": 5126, "count": 3, "type": "VEC2"}],
               "images": [{"uri": n + ".png"} for n in names], "textures": [{"source": i} for i in range(k)],
               "materials": [{"name": n, "pbrMetallicRoughness": {"baseColorTexture": {"index": i}}} for i, n in enumerate(names)],
               "meshes": [{"name": n, "primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}, "material": i}]} for i, n in enumerate(names)],
               "nodes": [{"mesh": i, "name": n, "translation": [i * 2, 0, 0]} for i, n in enumerate(names)],
               "scenes": [{"nodes": list(range(k))}], "scene": 0}
        json.dump(doc, open(os.path.join(tmp, "in.gltf"), "w"))
        for out_dir, extra in ((lmdir, []), (small, ["-tl", "2048"])):
            gltfpack("-i", os.path.join(tmp, "in.gltf"), "-o", os.path.join(tmp, "out.glb"), "-tc", "-tq", "9", "-km", "-kn", "-ke", *extra)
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
lmfiles = [f for f in os.listdir(os.path.join(SITE, "lm")) if f.endswith("." + fmt)]
files = (["mansion.json", "sky.jpg", "lm/lm.json"] + sorted("lm/" + f for f in lmfiles)
         + sorted("lm/m/" + f for f in os.listdir(os.path.join(SITE, "lm", "m"))))
manifest = {f: os.path.getsize(os.path.join(SITE, f)) for f in files}
json.dump(manifest, open(os.path.join(SITE, "manifest.json"), "w"), indent=1)
print("packed", os.path.getsize(src) // 1024, "KB ->", os.path.getsize(packed) // 1024, "KB;",
      "site total", sum(manifest.values()) // 1024, "KB")
