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
subprocess.run(["gltfpack", "-i", src, "-o", packed, "-cc", "-kv", "-km", "-kn",
                "-vpf", "-vtf", "-vn", "10"], check=True)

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

files = ["mansion.json", "sky.jpg", "lm/lm.json"] + sorted("lm/" + f for f in os.listdir(os.path.join(SITE, "lm")) if f.endswith(".webp"))
manifest = {f: os.path.getsize(os.path.join(SITE, f)) for f in files}
json.dump(manifest, open(os.path.join(SITE, "manifest.json"), "w"), indent=1)
print("packed", os.path.getsize(src) // 1024, "KB ->", os.path.getsize(packed) // 1024, "KB;",
      "site total", sum(manifest.values()) // 1024, "KB")
