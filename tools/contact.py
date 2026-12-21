"""Build a labelled contact sheet from a shots folder (or two folders side by side for before/after).

    python tools/contact.py tools/shots/before                     -> tools/shots/before/contact.jpg
    python tools/contact.py tools/shots/before tools/shots/after   -> tools/shots/compare.jpg
"""
import sys, os, json
from PIL import Image, ImageDraw, ImageFont

TW = 640   # thumbnail width


def thumbs(folder):
    names = sorted(f for f in os.listdir(folder) if f.endswith(".jpg") and f[:2].isdigit())
    fps = {}
    p = os.path.join(folder, "fps.json")
    if os.path.exists(p):
        fps = {c["name"]: c for c in json.load(open(p))["chapters"]}
    out = []
    for n in names:
        im = Image.open(os.path.join(folder, n)).convert("RGB")
        im = im.resize((TW, round(im.height * TW / im.width)), Image.LANCZOS)
        key = n[:-4]
        lab = key + (f"  {fps[key]['fps']:.0f} fps" if key in fps else "")
        out.append((lab, im))
    return out


def font(sz):
    for f in ("C:/Windows/Fonts/segoeui.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if os.path.exists(f):
            return ImageFont.truetype(f, sz)
    return ImageFont.load_default()


def sheet(columns, titles, dst):
    rows = max(len(c) for c in columns)
    th = columns[0][0][1].height
    lab = 26
    head = 40 if titles else 0
    W, H = TW * len(columns) + 8 * (len(columns) + 1), head + rows * (th + lab + 8) + 8
    img = Image.new("RGB", (W, H), (18, 18, 18))
    d = ImageDraw.Draw(img)
    f, fh = font(17), font(24)
    for ci, col in enumerate(columns):
        x = 8 + ci * (TW + 8)
        if titles:
            d.text((x, 8), titles[ci], fill=(240, 240, 240), font=fh)
        for ri, (name, im) in enumerate(col):
            y = head + 8 + ri * (th + lab + 8)
            d.text((x, y), name, fill=(220, 220, 220), font=f)
            img.paste(im, (x, y + lab))
    img.save(dst, quality=86)
    print("wrote", dst)


if __name__ == "__main__":
    dirs = sys.argv[1:]
    if len(dirs) == 1:
        t = thumbs(dirs[0])
        # two columns: stops on the left, mid-transition frames on the right
        sheet([[x for x in t if not x[0].split()[0].endswith("_mid")], [x for x in t if x[0].split()[0].endswith("_mid")]],
              ["Chapter stops", "Mid-transition"], os.path.join(dirs[0], "contact.jpg"))
    else:
        sheet([thumbs(d) for d in dirs], [os.path.basename(d.rstrip("/\\")) for d in dirs],
              os.path.join(os.path.dirname(dirs[0].rstrip("/\\")), "compare.jpg"))
