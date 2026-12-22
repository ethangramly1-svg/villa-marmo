"""Generate tileable material textures for the mansion (marble, travertine, wood, grass, hedge, tiles)."""
import numpy as np
from PIL import Image, ImageFilter
import os, shutil
OUT = os.path.join(os.path.dirname(__file__), "textures")
rng = np.random.default_rng(7)

def noise(size, cells):
    g = rng.random((cells, cells))
    t = np.arange(size) * cells / size
    i0 = np.floor(t).astype(int); f = t - i0
    f = f * f * (3 - 2 * f)
    i1 = (i0 + 1) % cells; i0 %= cells
    a = g[i0][:, i0]; b = g[i0][:, i1]; c = g[i1][:, i0]; d = g[i1][:, i1]
    fy = f[:, None]; fx = f[None, :]
    return (a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy

def fbm(size, base=4, octaves=6, gain=0.5):
    s = np.zeros((size, size)); amp = 1; tot = 0
    for o in range(octaves):
        s += amp * noise(size, base * 2 ** o); tot += amp; amp *= gain
    return s / tot

def save(arr, name, q=88):
    img = Image.fromarray(np.clip(arr * 255, 0, 255).astype(np.uint8))
    img.save(os.path.join(OUT, name), quality=q)

def marble(size, base, vein, warp=6.0, freq=3, sharp=14, name="m.jpg", seed_shift=0):
    y, x = np.mgrid[0:size, 0:size] / size
    w1 = fbm(size, 2, 7, 0.55); w2 = fbm(size, 3, 7, 0.6); w3 = fbm(size, 5, 6, 0.6)
    u = x + y  # diagonal flow; integer multiples keep it tileable
    main = 1 - np.abs(np.sin(np.pi * (u * 1 + w1 * 2.6)))
    sec = 1 - np.abs(np.sin(np.pi * (u * 2 + w2 * 3.4 + 0.3)))
    fine = 1 - np.abs(np.sin(np.pi * ((x - y) * 3 + w3 * 4.0)))
    width = 0.6 + 0.8 * fbm(size, 4, 4)
    m = main ** (sharp * width) + 0.55 * sec ** (sharp * 2.2) + 0.08 * fine ** (sharp * 3)
    m = np.clip(m, 0, 1)
    halo = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(size / 90))) / 255.0
    t = np.clip(m * 0.85 + halo * 0.55, 0, 1)[..., None]
    cloud = fbm(size, 6, 6)
    col = np.array(base)[None, None] * (0.95 + 0.07 * cloud[..., None])
    col = col * (1 - t) + np.array(vein)[None, None] * t
    save(col, name)

S = 1024
marble(S, (0.95, 0.94, 0.92), (0.58, 0.56, 0.54), freq=4, sharp=18, name="marble_white.jpg")
marble(S, (0.06, 0.06, 0.065), (0.85, 0.84, 0.82), freq=3, sharp=30, name="marble_dark.jpg")

# travertine: warm beige with horizontal pits/strata
y, x = np.mgrid[0:512, 0:512] / 512
n = fbm(512, 4, 6); strata = noise(512, 64)[:, :1].repeat(512, 1) * 0.5 + fbm(512, 2, 4) * 0.5
pits = (noise(512, 128) > 0.86).astype(float) * 0.18
col = np.array([0.86, 0.80, 0.70])[None, None] * (0.9 + 0.12 * strata[..., None] + 0.05 * n[..., None]) - pits[..., None]
save(col, "travertine.jpg")

# walnut wood: grain along x
w = fbm(512, 4, 5)
grain = np.sin((y * 40 + w * 3) * np.pi * 2) * 0.5 + 0.5
col = np.array([0.30, 0.18, 0.11])[None, None] * (0.75 + 0.35 * grain[..., None] + 0.1 * noise(512, 256)[..., None])
save(col, "walnut.jpg")

# oak decking boards: light teak
board = (np.floor(y * 8) % 2)
grain2 = np.sin((x * 30 + fbm(512, 4, 5) * 2) * np.pi * 2) * 0.5 + 0.5
col = np.array([0.62, 0.45, 0.30])[None, None] * (0.8 + 0.15 * grain2[..., None] + 0.08 * board[..., None])
gap = (np.abs((y * 8) % 1 - 0.5) > 0.48)[..., None]
col = np.where(gap, col * 0.35, col)
save(col, "teak.jpg")

# grass: striped mow lines + noise
g = fbm(512, 16, 5)
stripe = (np.floor(x * 4) % 2)
col = np.array([0.20, 0.42, 0.13])[None, None] * (0.78 + 0.3 * g[..., None] + 0.08 * stripe[..., None])
save(col, "grass.jpg")

# hedge: leafy clumps
h = fbm(512, 32, 4) * 0.6 + noise(512, 160) * 0.4
col = np.array([0.08, 0.24, 0.07])[None, None] * (0.55 + 0.9 * h[..., None] ** 1.5)
save(col, "hedge.jpg")

# pool tile: small aqua mosaic
c = 32
cell = (np.floor(x * c) + np.floor(y * c) * 7) % 5
tint = noise(512, 32)
col = np.array([0.30, 0.68, 0.78])[None, None] * (0.85 + 0.04 * cell[..., None] + 0.08 * tint[..., None])
grout = ((x * c) % 1 < 0.08) | ((y * c) % 1 < 0.08)
col = np.where(grout[..., None], np.array([0.85, 0.9, 0.9]), col)
save(col, "pool_tile.jpg")

# paving (motor court): large stone slabs
p = fbm(512, 8, 5)
col = np.array([0.78, 0.76, 0.72])[None, None] * (0.88 + 0.12 * p[..., None])
jg = ((x * 4) % 1 < 0.01) | ((y * 2) % 1 < 0.005)
col = np.where(jg[..., None], col * 0.6, col)
save(col, "paving.jpg")
print("ok", sorted(os.listdir(OUT)))

# ---------------------------------------------------------------------------
# Realism pass: normal maps, bark and alpha leaf textures
# ---------------------------------------------------------------------------
def normal_from_height(h, strength):
    dx = (np.roll(h, -1, 1) - np.roll(h, 1, 1)) * strength
    dy = (np.roll(h, -1, 0) - np.roll(h, 1, 0)) * strength
    n = np.stack([-dx, dy, np.ones_like(h)], -1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return n * 0.5 + 0.5

def save_normal(h, name, strength):
    save(normal_from_height(h, strength), name, 92)

N = 512
y, x = np.mgrid[0:N, 0:N] / N
# travertine pits + strata
h = fbm(N, 8, 6) * 0.4 + (noise(N, 128) > 0.86) * -0.6
save_normal(h, "travertine_n.jpg", 6)
# paving: slab joints
j = np.minimum(np.abs((x * 4) % 1 - 0.5), np.abs((y * 2) % 1 - 0.5) * 2)
h = np.clip((0.5 - j) * 40, 0, 1) * -1 + fbm(N, 16, 4) * 0.2
h = np.where(((x * 4) % 1 < 0.012) | ((y * 2) % 1 < 0.006), -1.0, 0.0) + fbm(N, 16, 4) * 0.25
save_normal(np.asarray(Image.fromarray(((h + 1) * 127).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.2))) / 127.0, "paving_n.jpg", 3)
# teak boards: gaps + grain
h = np.where(np.abs((y * 8) % 1 - 0.5) > 0.48, -1.0, 0.0) + 0.15 * np.sin((x * 30 + fbm(N, 4, 5) * 2) * np.pi * 2)
save_normal(h, "teak_n.jpg", 2.5)
# walnut grain
h = 0.3 * np.sin((y * 40 + fbm(N, 4, 5) * 3) * np.pi * 2)
save_normal(h, "walnut_n.jpg", 1.2)
# pool tile grout
c = 32
h = np.where(((x * c) % 1 < 0.08) | ((y * c) % 1 < 0.08), -1.0, 0.0)
save_normal(np.asarray(Image.fromarray(((h + 1) * 127).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.8))) / 127.0, "pool_tile_n.jpg", 2)
# plaster: very fine orange-peel
save_normal(fbm(N, 64, 3), "plaster_n.jpg", 1.5)

# grass: finer, more natural lawn (several greens, blade speckle, soft mow stripes)
G = 1024
yy, xx = np.mgrid[0:G, 0:G] / G
big = fbm(G, 4, 5); mid = fbm(G, 24, 4); blade = noise(G, 512) * 0.6 + noise(G, 256) * 0.4
stripe = 0.5 + 0.5 * np.sin(xx * np.pi * 2 * 4)
# real lawns are olive-green, not emerald, and vary in patches (dry, lush, clover)
base = np.array([0.25, 0.36, 0.15])
patch = fbm(G, 2, 4)
col = base[None, None] * (0.68 + 0.34 * big[..., None] + 0.16 * mid[..., None] + 0.26 * blade[..., None] + 0.04 * stripe[..., None])
dry = np.clip((patch - 0.55) * 3, 0, 1)[..., None] * 0.35
col = col * (1 - dry) + np.array([0.36, 0.38, 0.2])[None, None] * dry * (0.8 + 0.4 * blade[..., None])
col[..., 2] *= 0.9 + 0.1 * big
save(col, "grass.jpg")
save_normal(blade * 0.8 + mid * 0.4, "grass_n.jpg", 5)

# hedge: clipped boxwood, ~1.5 cm leaves in three depth layers over a dark interior (gaps read as
# depth), with broad patches of lighter and darker growth so the 1.2 m tile doesn't repeat visibly
from PIL import ImageDraw
H = 1024
img = Image.new("RGB", (H, H), (7, 18, 7)); hgt = Image.new("L", (H, H), 0)
d = ImageDraw.Draw(img); dh = ImageDraw.Draw(hgt)
hr = np.random.default_rng(21)
for layer, (count, shade, z) in enumerate(((7000, 0.42, 70), (6500, 0.72, 150), (3800, 1.02, 230))):
    for k in range(count):
        cx, cy = hr.random(2) * H
        r = hr.uniform(5, 9); a = hr.uniform(0, np.pi)
        g = shade * hr.uniform(0.82, 1.18)
        base = np.array((30, 74, 24)) * g * (1 + hr.uniform(-0.06, 0.06, 3))
        ca, sa = np.cos(a), np.sin(a)
        def leaf(scale, off):
            pts = []
            for t in np.linspace(0, 2 * np.pi, 10, endpoint=False):
                px, py = np.cos(t) * r * scale, np.sin(t) * r * 0.58 * scale
                pts.append((px * ca - py * sa + off[0], px * sa + py * ca + off[1]))
            return pts
        for ox in (-H, 0, H):
            for oy in (-H, 0, H):
                if not (-12 < cx + ox < H + 12 and -12 < cy + oy < H + 12):
                    continue
                o = (cx + ox, cy + oy)
                d.polygon(leaf(1.0, o), fill=tuple(int(v) for v in base))
                d.polygon(leaf(0.55, (o[0] - r * 0.15, o[1] - r * 0.12)), fill=tuple(int(min(255, v * 1.18)) for v in base))
                dh.polygon(leaf(1.0, o), fill=int(z + hr.uniform(-15, 15)))
col = np.asarray(img).astype(np.float32) / 255
col *= (0.86 + 0.28 * fbm(H, 3, 4))[..., None]
save(np.clip(col, 0, 1), "hedge.jpg")
hh = np.asarray(hgt.filter(ImageFilter.GaussianBlur(1.2))) / 255.0
save_normal(hh, "hedge_n.jpg", 5)

# bark
B = 512
h = fbm(B, 6, 6)
streak = noise(B, 64)[:1].repeat(B, 0) * 0.6 + fbm(B, 3, 4) * 0.4
v = np.clip(h * 0.4 + streak * 0.6, 0, 1)
save(np.array([0.30, 0.25, 0.20])[None, None] * (0.5 + 0.8 * v[..., None]), "bark.jpg")
save_normal(streak * 2 + h, "bark_n.jpg", 4)

def leaf_shape(L, W, n=10, base_w=0.75):
    """Pointed leaf outline along +x from the stalk at the origin."""
    up, dn = [], []
    for u in np.linspace(0, 1, n):
        w = W * np.sin(np.pi * u) ** base_w * (1 - 0.25 * u)
        up.append((u * L, w)); dn.append((u * L, -w))
    return up + dn[::-1]

def spray(name, S, twigs, per_twig, leaf_len, aspect, palette, seed, stem=(74, 60, 42), under=None,
          opposite=False, spread=(28, 62), twig_len=(0.32, 0.55), fill=0.0):
    """RGBA texture of a real-scale leaf spray: a curving stem with side twigs, small leaves along all of
    them, each leaf two-tone (lit and shaded half) with a lighter midrib and its own tint. Drawn at 2x and
    reduced, so the alpha edge is smooth for alpha-to-coverage."""
    r = np.random.default_rng(seed)
    SS = S * 2
    im = Image.new("RGBA", (SS, SS), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    def bez(p0, p1, p2, t):
        return ((1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * p1[0] + t * t * p2[0],
                (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * p1[1] + t * t * p2[1])
    curves = []
    p0 = (SS * 0.5, SS * 0.99); p2 = (SS * r.uniform(0.42, 0.58), SS * 0.06); p1 = (SS * r.uniform(0.35, 0.65), SS * 0.5)
    curves.append((p0, p1, p2, 1.0))
    for k in range(twigs):
        t = r.uniform(0.12, 0.85)
        b = bez(p0, p1, p2, t)
        side = 1 if k % 2 else -1
        ang = np.radians(-90 + side * r.uniform(*spread))
        Lt = SS * r.uniform(*twig_len) * (1.15 - 0.5 * t)
        e = (b[0] + Lt * np.cos(ang), b[1] + Lt * np.sin(ang))
        m = ((b[0] + e[0]) / 2 + side * Lt * 0.12, (b[1] + e[1]) / 2 - Lt * 0.1)
        curves.append((b, m, e, 0.6))
    for c in curves:
        pts = [bez(c[0], c[1], c[2], t) for t in np.linspace(0, 1, 16)]
        dr.line(pts, fill=stem + (255,), width=max(2, int(SS * 0.006 * c[3] * 2)))
    leaves = []
    for c in curves:
        n = per_twig if c[3] < 1 else int(per_twig * 1.2)
        for k in range(n):
            t = 0.12 + 0.88 * (k + r.uniform(0, 0.6)) / n
            b = bez(c[0], c[1], c[2], t); b2 = bez(c[0], c[1], c[2], min(1, t + 0.02))
            da = np.arctan2(b2[1] - b[1], b2[0] - b[0])
            sides = (1, -1) if opposite else ((1,) if k % 2 else (-1,))
            for side in sides:
                a = da + side * np.radians(r.uniform(*spread))
                L = SS * leaf_len * r.uniform(0.7, 1.2) * (0.75 + 0.35 * (1 - t))
                leaves.append((b, a, L, r.uniform(0, 1)))
    r.shuffle(leaves)
    for (b, a, L, z) in leaves:
        W = L / aspect
        ca, sa = np.cos(a), np.sin(a)
        shape = leaf_shape(L, W)
        poly = [(b[0] + x * ca - y * sa, b[1] + x * sa + y * ca) for x, y in shape]
        c = np.array(palette[r.integers(len(palette))], np.float32)
        if under is not None and r.random() < 0.3:
            c = np.array(under, np.float32)          # some leaves show their paler underside
        c *= r.uniform(0.78, 1.18)
        c = np.clip(c * (1 + r.uniform(-0.04, 0.04, 3)), 0, 255)
        dr.polygon(poly, fill=tuple(int(v) for v in c) + (255,))
        half = [(b[0] + x * ca - y * sa, b[1] + x * sa + y * ca) for x, y in shape[:len(shape) // 2]] + \
               [(b[0] + L * ca, b[1] + L * sa), (b[0], b[1])]
        dr.polygon(half, fill=tuple(int(min(255, v * 1.14)) for v in c) + (255,))      # lit half
        dr.line([(b[0], b[1]), (b[0] + L * 0.92 * ca, b[1] + L * 0.92 * sa)],
                fill=tuple(int(min(255, v * 1.3)) for v in c) + (255,), width=max(1, int(SS * 0.002)))
    im = im.resize((S, S), Image.LANCZOS)
    im.save(os.path.join(OUT, name))

# broadleaf crowns (woodland, garden trees): ~9 cm leaves on 1.5 m cards
spray("leaves_broad.png", 512, 12, 20, 0.055, 2.1,
      [(54, 92, 34), (64, 104, 40), (44, 80, 30), (78, 114, 46), (58, 86, 30)], 1)
# olive: narrow 6 cm silver-green leaves with pale undersides, on ~0.5 m cards
spray("leaves_olive.png", 512, 6, 9, 0.12, 5.2, [(98, 116, 84), (86, 104, 74), (112, 126, 96)], 2,
      stem=(90, 82, 66), under=(138, 150, 130), spread=(22, 48))
# boxwood sprigs for the hedge fringe: tiny rounded opposite leaves, matching hedge.jpg's greens
spray("leaves_box.png", 256, 6, 8, 0.07, 1.7, [(30, 74, 24), (36, 84, 28), (24, 62, 20)], 4,
      stem=(52, 60, 34), opposite=True, spread=(40, 70), twig_len=(0.3, 0.5))
# cypress: flattened scale-leaf fronds, fanning upward, densely layered with small gaps
S = 512; SS = S * 2
im = Image.new("RGBA", (SS, SS), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
r = np.random.default_rng(3)
for k in range(110):
    bx, by = r.normal(SS / 2, SS / 6.5), r.uniform(SS * 0.12, SS * 1.02)
    a = np.radians(-90 + r.normal(0, 18)); L = SS * r.uniform(0.12, 0.26)
    g = r.uniform(0.55, 1.15)
    for j in range(int(L / 7)):
        t = j / max(1, L / 7)
        px, py = bx + np.cos(a) * L * t, by + np.sin(a) * L * t
        for side in (-1, 1):
            aa = a + side * np.radians(35 + 25 * r.random())
            ll = L * 0.22 * (1 - 0.7 * t) * r.uniform(0.7, 1.1)
            ex, ey = px + np.cos(aa) * ll, py + np.sin(aa) * ll
            rad = SS * 0.006 * (1.4 - t)
            c = (np.array((30, 62, 28)) * g * (0.85 + 0.35 * t) * r.uniform(0.85, 1.1)).astype(int)
            dr.line([(px, py), (ex, ey)], fill=tuple(c) + (255,), width=max(2, int(rad * 2.4)))
            dr.ellipse([ex - rad, ey - rad * 1.5, ex + rad, ey + rad * 1.5], fill=tuple(int(min(255, v * 1.12)) for v in c) + (255,))
im.resize((S, S), Image.LANCZOS).save(os.path.join(OUT, "leaves_cypress.png"))
print("realism textures ok")

# ---------------------------------------------------------------------------
# Furniture props and garden detail
# ---------------------------------------------------------------------------
# palette.png: 8x8 swatches; build_mansion.py points prop faces at a swatch (order must match there)
SW = [(0.92, 0.91, 0.88), (0.10, 0.14, 0.26), (0.45, 0.10, 0.09), (0.12, 0.25, 0.16), (0.70, 0.52, 0.20),
      (0.15, 0.15, 0.16), (0.88, 0.83, 0.72), (0.66, 0.33, 0.22), (0.33, 0.41, 0.52), (0.42, 0.42, 0.22),
      (0.36, 0.08, 0.14), (0.76, 0.68, 0.55), (0.55, 0.62, 0.52), (0.05, 0.05, 0.05), (0.62, 0.72, 0.64),
      (0.95, 0.95, 0.93), (0.92, 0.78, 0.15), (0.45, 0.65, 0.18), (0.92, 0.48, 0.10), (0.62, 0.46, 0.30),
      (0.62, 0.60, 0.57), (0.55, 0.25, 0.12), (0.78, 0.58, 0.55), (0.20, 0.38, 0.14), (0.93, 0.90, 0.82),
      (0.20, 0.36, 0.58)]
pal = np.zeros((256, 256, 3)) + 0.5
for i, c in enumerate(SW):
    r, q = divmod(i, 8)
    cell = np.array(c)[None, None] * (0.96 + 0.06 * noise(32, 8)[..., None])
    pal[r * 32:(r + 1) * 32, q * 32:(q + 1) * 32] = cell
Image.fromarray(np.clip(pal * 255, 0, 255).astype(np.uint8)).save(os.path.join(OUT, "palette.png"))

# gravel: packed rounded pebbles in warm greys
G = 1024
img = Image.new("RGB", (G, G), (150, 142, 128)); hgt = Image.new("L", (G, G), 40)
d = ImageDraw.Draw(img); dh = ImageDraw.Draw(hgt)
for k in range(26000):
    cx, cy = rng.random(2) * G
    r = rng.uniform(3, 9); e = rng.uniform(0.6, 1.0)
    t = rng.uniform(0.55, 1.15); warm = rng.uniform(-8, 10)
    col = (int(min(255, 178 * t + warm)), int(min(255, 170 * t + warm * 0.6)), int(min(255, 156 * t)))
    for ox in (-G, 0, G):
        for oy in (-G, 0, G):
            bb = [cx + ox - r, cy + oy - r * e, cx + ox + r, cy + oy + r * e]
            d.ellipse(bb, fill=col); dh.ellipse(bb, fill=int(120 + 120 * rng.random()))
img = img.filter(ImageFilter.GaussianBlur(0.6))
img.save(os.path.join(OUT, "gravel.jpg"), quality=88)
save_normal(np.asarray(hgt.filter(ImageFilter.GaussianBlur(1.6))) / 255.0, "gravel_n.jpg", 5)

# grass tuft card: a clump of tapered blades rising from the bottom edge
S = 512
im = Image.new("RGBA", (S, S), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
r = np.random.default_rng(5)
for k in range(70):
    bx = S * 0.5 + r.normal(0, S * 0.12); h = r.uniform(0.35, 0.95) * S
    lean = r.normal(0, 0.35); w = r.uniform(5, 11)
    g = r.uniform(0.7, 1.15); dry = r.random() < 0.15
    col = (int((96 if dry else 58) * g), int((104 if dry else 96) * g), int((52 if dry else 36) * g), 255)
    pts = []
    for t in np.linspace(0, 1, 9):
        x = bx + lean * h * t * t; y = S - h * t; ww = w * (1 - t) ** 0.8
        pts.append((x - ww / 2, y))
    for t in np.linspace(1, 0, 9):
        x = bx + lean * h * t * t; y = S - h * t; ww = w * (1 - t) ** 0.8
        pts.append((x + ww / 2, y))
    dr.polygon(pts, fill=col)
im.save(os.path.join(OUT, "grass_tuft.png"))

# flower card: leafy stems with white and lavender blossoms
im = Image.new("RGBA", (S, S), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
r = np.random.default_rng(9)
for k in range(28):
    bx = S * 0.5 + r.normal(0, S * 0.14); h = r.uniform(0.45, 0.9) * S; lean = r.normal(0, 0.2)
    top = (bx + lean * h, S - h)
    dr.line([(bx, S), top], fill=(54, 84, 40, 255), width=4)
    for j in range(3):
        t = r.uniform(0.15, 0.6); y = S - h * t; x = bx + lean * h * t
        dr.ellipse([x - 12, y - 4, x + 12, y + 4], fill=(62, 98, 46, 255))
    lav = r.random() < 0.5
    for j in range(14):
        ox, oy = r.normal(0, 13), r.normal(0, 18) - 10
        c = (176, 150, 210, 255) if lav else (240, 238, 232, 255)
        g = r.uniform(0.85, 1.05)
        rr = r.uniform(5, 9)
        dr.ellipse([top[0] + ox - rr, top[1] + oy - rr, top[0] + ox + rr, top[1] + oy + rr],
                   fill=(int(c[0] * g), int(c[1] * g), int(c[2] * g), 255))
im.save(os.path.join(OUT, "flower_card.png"))
print("prop and garden textures ok")

# ---------------------------------------------------------------------------
# Scanned materials (Poly Haven, CC0; fetch_assets.py downloads them to blender/assets/).
# When present they replace the procedural textures above. Each scan is tinted, in linear light, to
# the mean colour of the procedural texture it replaces, so the house keeps its designed palette while
# gaining real stone and wood detail. Without the downloads the procedural textures stay.
# ---------------------------------------------------------------------------
ASSETS = os.path.join(os.path.dirname(__file__), "assets")

def to_lin(a):
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4)

def to_srgb(a):
    a = np.clip(a, 0, 1)
    return np.where(a <= 0.0031308, a * 12.92, 1.055 * a ** (1 / 2.4) - 0.055)

def load_rgb(path, size):
    return np.asarray(Image.open(path).convert("RGB").resize((size, size), Image.LANCZOS)) / 255.0

def scanned(ours, ph, size=2048, contrast=1.0, mode="channel", colour=True, edit=None, normal_edit=None,
            nsize=None, q=94):
    diff, nor = (os.path.join(ASSETS, f"{ph}_{k}.jpg") for k in ("diff", "nor"))
    if not (os.path.exists(diff) and os.path.exists(nor)):
        return False
    if colour:
        target = to_lin(load_rgb(os.path.join(OUT, ours + ".jpg"), 64)).reshape(-1, 3).mean(0)
        a = to_lin(load_rgb(diff, size)); m = a.reshape(-1, 3).mean(0)
        if mode == "luma":
            # keep the scan's light/dark structure but take the colour from the design (a kept lawn,
            # not the scan's autumn leaves); a quarter of the scan's own colour variation survives
            L = a @ np.array([0.2126, 0.7152, 0.0722]); rel = (L / L.mean()) ** contrast
            chroma = (a / m) / (L / L.mean() + 1e-4)[..., None]
            out = target * rel[..., None] * np.clip(chroma, 0.3, 3) ** 0.25
        else:
            out = target * (a / m) ** contrast
        out *= target / out.reshape(-1, 3).mean(0)            # land exactly on the design's mean colour
        if edit is not None:
            out = edit(out)
        save(to_srgb(out), ours + ".jpg", q)
    n = load_rgb(nor, nsize or size)          # noisy scanned normals are costly: 512 where 4-6 mm/px is plenty
    if normal_edit is not None:
        n = normal_edit(n)
    save(n, ours + "_n.jpg", 92)
    print("scanned", ours, "<-", ph)
    return True

# teak decking: the scan is plain veneer, so cut the same 8 boards per tile as the procedural deck
def teak_boards(col):
    yy = np.mgrid[0:col.shape[0], 0:col.shape[1]][0] / col.shape[0]
    gap = (np.abs((yy * 8) % 1 - 0.5) > 0.472)[..., None]       # ~9 mm joints, visible from the balcony
    shade = 1 + 0.11 * np.sin(np.floor(yy * 8) * 2.4)[..., None]   # boards differ in tone, as real decks do
    return np.where(gap, col * 0.2, col * shade)

def teak_board_normals(n):
    yy = np.mgrid[0:n.shape[0], 0:n.shape[1]][0] / n.shape[0]
    f = (yy * 8) % 1
    groove = normal_from_height(np.where(np.abs(f - 0.5) > 0.472, -1.0, 0.0), 2.5)
    return np.where((np.abs(f - 0.5) > 0.455)[..., None], groove, n)

# paving: the granite scan's own joints vanish once lightened, so cut the design's 1 x 2 m slabs
# (4 x 2 per 4 m tile) into it, as crisp shallow joints
def paving_joints(col):
    yy, xx = np.mgrid[0:col.shape[0], 0:col.shape[1]] / col.shape[0]
    j = ((xx * 4) % 1 < 0.010) | ((yy * 2) % 1 < 0.005)
    return np.where(j[..., None], col * 0.55, col)

def paving_joint_normals(n):
    yy, xx = np.mgrid[0:n.shape[0], 0:n.shape[1]] / n.shape[0]
    h = np.where(((xx * 4) % 1 < 0.012) | ((yy * 2) % 1 < 0.006), -1.0, 0.0)
    h = np.asarray(Image.fromarray(((h + 1) * 127).astype(np.uint8)).filter(ImageFilter.GaussianBlur(1.0))) / 127.0 - 1
    g = normal_from_height(h, 3)
    near = (((xx * 4) % 1 < 0.03) | ((xx * 4) % 1 > 0.985) | ((yy * 2) % 1 < 0.015) | ((yy * 2) % 1 > 0.993))
    return np.where(near[..., None], g, n)

if os.path.isdir(ASSETS):
    # the far lawn keeps the procedural texture: a 2 m scan tiled at 11 m would look coarse
    shutil.copyfile(os.path.join(OUT, "grass.jpg"), os.path.join(OUT, "grass_far.jpg"))
    shutil.copyfile(os.path.join(OUT, "grass_n.jpg"), os.path.join(OUT, "grass_far_n.jpg"))
    scanned("travertine", "marble_01", contrast=0.9)
    scanned("paving", "granite_tile", contrast=0.75, edit=paving_joints, normal_edit=paving_joint_normals)
    scanned("walnut", "wood_table_001", contrast=0.8)
    scanned("teak", "black_walnut_veneer_01", contrast=1.6, edit=teak_boards, normal_edit=teak_board_normals)
    scanned("grass", "leafy_grass", contrast=0.85, mode="luma")
    scanned("gravel", "gravel_floor_02", contrast=1.0)
    scanned("plaster", "painted_plaster_wall", colour=False)     # walls stay flat white; relief only

# ---------------------------------------------------------------------------
# Countryside around the estate (landscape.py): the field patchwork the terrain is painted with, faded
# to the estate's own lawn colour at the edge of the grounds, and a palette of tree greens.
# ---------------------------------------------------------------------------
import landscape
_lawn = np.asarray(Image.open(os.path.join(OUT, "grass_far.jpg")).convert("RGB").resize((64, 64))).reshape(-1, 3).mean(0)
Image.fromarray(landscape.field_colour_map(4096, tuple(_lawn))).save(os.path.join(OUT, "terrain.jpg"), quality=92)
tints = np.array([(48, 70, 36), (58, 80, 40), (40, 58, 32), (66, 84, 44), (52, 66, 38), (84, 92, 60),
                  (96, 104, 72), (44, 62, 40)], np.uint8)                   # woods, then silvery olives
Image.fromarray(np.repeat(np.repeat(tints[None], 8, 0), 8, 1).reshape(8, 64, 3)).save(os.path.join(OUT, "tree_tints.png"))
print("landscape textures ok")
