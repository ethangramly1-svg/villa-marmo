"""
Download the scanned source assets (all CC0, from Poly Haven) into blender/assets/ (not in git).

    python fetch_assets.py

Textures: 2K colour + OpenGL normal JPEGs. Sky: one 4K HDR. About 60 MB in all; files already present
with the right MD5 are skipped. make_textures.py turns these into the site's tiled textures.
"""
import hashlib, json, os, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
DST = os.path.join(HERE, "assets")
UA = {"User-Agent": "villa-tour-builder/1.0"}

# our material -> Poly Haven texture (picked by eye; see make_textures.py for how each is recoloured)
TEXTURES = {
    "travertine": "marble_01",            # beige stone tiles with joints
    "paving":     "granite_tile",         # large stone slabs, lightened to the design's pale grey
    "walnut":     "wood_table_001",
    "teak":       "black_walnut_veneer_01",   # fine plain grain, warmed to teak
    "grass":      "leafy_grass",
    "gravel":     "gravel_floor_02",
    "plaster":    "painted_plaster_wall",     # relief only: walls stay flat white
}
HDRI = "kloofendal_48d_partly_cloudy_puresky"   # white cumulus on deep blue, sun 48 deg
HDRI_RES = "8k"            # the sky backdrop is seen at ~50 px per degree: 8K keeps clouds crisp
# (tried before: kloofendal_38d (hazy, overcast look), rustig_koppie (clear, too few clouds))
# (kloofendal_38d_partly_cloudy_puresky was tried first: real, but its haze made every view look overcast)

def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()

def fetch(entry, path):
    if os.path.exists(path) and hashlib.md5(open(path, "rb").read()).hexdigest() == entry["md5"]:
        return False
    data = get(entry["url"])
    assert hashlib.md5(data).hexdigest() == entry["md5"], "checksum mismatch: " + entry["url"]
    open(path, "wb").write(data)
    return True

os.makedirs(DST, exist_ok=True)
total = 0
for ours, ph in TEXTURES.items():
    files = json.loads(get(f"https://api.polyhaven.com/files/{ph}"))
    for kind, suffix in (("Diffuse", "diff"), ("nor_gl", "nor")):
        e = files[kind]["2k"]["jpg"]
        p = os.path.join(DST, f"{ph}_{suffix}.jpg")
        new = fetch(e, p); total += e["size"]
        print(("downloaded " if new else "have       ") + os.path.basename(p), f"{e['size'] / 1e6:.1f} MB")
e = json.loads(get(f"https://api.polyhaven.com/files/{HDRI}"))["hdri"][HDRI_RES]["hdr"]
p = os.path.join(DST, f"{HDRI}_{HDRI_RES}.hdr")
new = fetch(e, p); total += e["size"]
print(("downloaded " if new else "have       ") + os.path.basename(p), f"{e['size'] / 1e6:.1f} MB")
json.dump({"textures": TEXTURES, "hdri": os.path.basename(p)}, open(os.path.join(DST, "assets.json"), "w"), indent=1)
print(f"total {total / 1e6:.0f} MB in {DST}")
