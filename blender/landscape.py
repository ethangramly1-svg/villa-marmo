"""
The countryside around Villa Marmo, shared by make_textures.py (field colour map), build_mansion.py
(terrain and tree geometry the site renders) and bake_lighting.py (the far landscape painted into the
sky panorama). Blender coordinates: x east, y north, z up, metres; the estate is centred near (0, 16).

Pure numpy, no bpy, so every script can import it.
"""
import math
import numpy as np

FLAT = (-220.0, 220.0, -200.0, 260.0)     # the flat, lightmapped estate grounds (grass_far rectangle)
EXTENT = 2600.0                           # real terrain geometry spans +-EXTENT around the origin
FIELD = 260.0                             # field cell size (m)
HAZE_L = 22000.0                          # aerial perspective: haze = 1 - exp(-distance / HAZE_L) (a clear day)
ESTATE = (-46.0, 46.0, -44.0, 76.0)       # inside the hedges: level ground
DRIVE = (-3.6, 3.6, -140.0, -44.0)        # the paved drive: level ground

def _hash(ix, iy, seed):
    v = np.sin(ix * 127.1 + iy * 311.7 + seed * 74.7) * 43758.5453
    return v - np.floor(v)

def vnoise(x, y, wl, seed):
    """Smooth value noise in [-1, 1] with feature size wl (vectorised)."""
    x = np.asarray(x, np.float64) / wl; y = np.asarray(y, np.float64) / wl
    ix, iy = np.floor(x), np.floor(y)
    fx, fy = x - ix, y - iy
    fx = fx * fx * (3 - 2 * fx); fy = fy * fy * (3 - 2 * fy)
    a = _hash(ix, iy, seed); b = _hash(ix + 1, iy, seed)
    c = _hash(ix, iy + 1, seed); d = _hash(ix + 1, iy + 1, seed)
    return ((a * (1 - fx) + b * fx) * (1 - fy) + (c * (1 - fx) + d * fx) * fy) * 2 - 1

def fbm(x, y, wl, octaves, seed, gain=0.5):
    s = 0.0; amp = 1.0; tot = 0.0
    for o in range(octaves):
        s = s + amp * vnoise(x, y, wl / 2 ** o, seed + o * 13)
        tot += amp; amp *= gain
    return s / tot

def smoothstep(a, b, x):
    t = np.clip((np.asarray(x, np.float64) - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)

def flat_dist(x, y):
    """Distance from the flat estate rectangle (0 inside it)."""
    x = np.asarray(x, np.float64); y = np.asarray(y, np.float64)
    dx = np.maximum(np.maximum(FLAT[0] - x, 0), x - FLAT[1])
    dy = np.maximum(np.maximum(FLAT[2] - y, 0), y - FLAT[3])
    return np.hypot(dx, dy)

def rect_dist(x, y, r):
    dx = np.maximum(np.maximum(r[0] - x, 0), x - r[1]); dy = np.maximum(np.maximum(r[2] - y, 0), y - r[3])
    return np.hypot(dx, dy)

def height(x, y):
    """Ground height: level inside the hedges and along the drive; outside them the grounds rise and
    fall gently by a few metres, growing into rolling Tuscan-style hills, and higher ground to the north
    behind the house. The far ranges are in the sky panorama."""
    x = np.asarray(x, np.float64); y = np.asarray(y, np.float64)
    level = np.minimum(rect_dist(x, y, ESTATE), rect_dist(x, y, DRIVE) - 4.0)
    near = smoothstep(0, 60, level) * (3.5 + 4.5 * fbm(x, y, 210, 3, 61))     # rises and dips of several metres
    d = flat_dist(x, y)
    ramp = smoothstep(0, 300, d)
    hills = 0.5 + 0.5 * fbm(x, y, 1000, 5, 1)                         # 0..1 rolling hills
    amp = 26 + 74 * smoothstep(250, 2000, d)
    ridge = 120 * smoothstep(500, 2600, y - 260) * (0.6 + 0.4 * fbm(x, y, 700, 3, 7))
    valley = -10 * np.exp(-((x + 0.35 * (y - 16)) / 380) ** 2) * smoothstep(250, 900, d)   # a stream valley
    return -0.15 + near + ramp * (amp * hills + ridge + valley)

# field types: (name, weight, base sRGB colour)
FIELD_TYPES = [                          # muted, as farmland looks from a distance
    ("pasture", 0.36, (96, 116, 64)),
    ("meadow", 0.14, (112, 122, 72)),
    ("wheat", 0.08, (168, 154, 108)),
    ("stubble", 0.07, (150, 138, 104)),
    ("ploughed", 0.07, (110, 94, 72)),
    ("olives", 0.12, (118, 116, 86)),
    ("vines", 0.08, (110, 108, 74)),
    ("forest", 0.08, (54, 70, 42)),
]

def _cells(seed=5):
    """Jittered grid of field centres covering the terrain, with a type per cell."""
    n = int(2 * EXTENT / FIELD) + 3
    r = np.random.default_rng(seed)
    gx, gy = np.meshgrid(np.arange(n), np.arange(n), indexing="ij")
    cx = -EXTENT - FIELD + (gx + 0.35 + 0.3 * r.random((n, n))) * FIELD      # fields stay roughly square
    cy = -EXTENT - FIELD + (gy + 0.35 + 0.3 * r.random((n, n))) * FIELD
    w = np.array([t[1] for t in FIELD_TYPES]); w = w / w.sum()
    kind = r.choice(len(FIELD_TYPES), size=(n, n), p=w)
    # woods and olive groves come in connected stretches (hillsides, south slopes), not single cells
    kind = np.where(vnoise(cx, cy, 1400, 41) > 0.85, 7, kind)
    kind = np.where((kind != 7) & (vnoise(cx, cy, 1100, 43) > 0.8), 5, kind)
    tint = r.uniform(0.86, 1.12, (n, n))
    ang = r.uniform(0, math.pi, (n, n))                                 # crop-row direction
    return cx, cy, kind, tint, ang

CELLS = _cells()

def field_at(x, y):
    """For points (x, y): (cell kind, tint, row angle, distance to nearest, to second nearest)."""
    cx, cy, kind, tint, ang = CELLS
    x = np.asarray(x, np.float64); y = np.asarray(y, np.float64)
    i0 = np.floor((x + EXTENT + FIELD) / FIELD).astype(int)
    j0 = np.floor((y + EXTENT + FIELD) / FIELD).astype(int)
    n = cx.shape[0]
    best = np.full(x.shape, 1e18); second = np.full(x.shape, 1e18)
    bi = np.zeros(x.shape, int); bj = np.zeros(x.shape, int)
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            i = np.clip(i0 + di, 0, n - 1); j = np.clip(j0 + dj, 0, n - 1)
            dd = (cx[i, j] - x) ** 2 + (cy[i, j] - y) ** 2
            closer = dd < best
            second = np.where(closer, best, np.minimum(second, dd))
            bi = np.where(closer, i, bi); bj = np.where(closer, j, bj); best = np.where(closer, dd, best)
    return kind[bi, bj], tint[bi, bj], ang[bi, bj], np.sqrt(best), np.sqrt(second)

def field_colour_map(N, lawn_rgb):
    """sRGB uint8 image (N x N, row 0 = north edge) of the patchwork over +-EXTENT: fields with crop
    rows, olive and vine dots, darker hedgerows on the boundaries, forest blocks; blends to the estate
    lawn colour around the flat grounds so the seam to the lightmapped grass disappears."""
    s = (np.arange(N) + 0.5) / N * 2 * EXTENT - EXTENT
    X, Y = np.meshgrid(s, s[::-1])
    kind, tint, ang, d1, d2 = field_at(X, Y)
    base = np.array([t[2] for t in FIELD_TYPES], np.float64)[kind] * tint[..., None]
    # rows across ploughed fields, vineyards and olive groves
    u = X * np.cos(ang) + Y * np.sin(ang); v = -X * np.sin(ang) + Y * np.cos(ang)
    rows = 0.5 + 0.5 * np.sin(u * 2 * math.pi / {True: 6.0}[True])
    k = kind
    base = np.where((k == 4)[..., None], base * (0.85 + 0.15 * rows[..., None]), base)
    base = np.where((k == 6)[..., None], base * (0.8 + 0.25 * (rows[..., None] > 0.6)), base)
    dots = ((np.sin(u * 2 * math.pi / 7.0) > 0.55) & (np.sin(v * 2 * math.pi / 7.0) > 0.55))
    base = np.where(((k == 5) & dots)[..., None], np.array([70, 86, 52]) * tint[..., None], base)
    # mottling and hedgerows
    base *= (0.9 + 0.2 * (0.5 + 0.5 * fbm(X, Y, 60, 3, 21)))[..., None]
    hedge = smoothstep(9.0, 3.0, d2 - d1)
    base = base * (1 - 0.55 * hedge[..., None]) + np.array([46, 62, 34]) * 0.55 * hedge[..., None]
    # forest texture
    base = np.where((k == 7)[..., None], base * (0.75 + 0.35 * (0.5 + 0.5 * fbm(X, Y, 14, 2, 3)))[..., None], base)
    # near the estate: fade to its lawn
    fade = smoothstep(120, 10, flat_dist(X, Y))[..., None]
    base = base * (1 - fade) + np.array(lawn_rgb, np.float64) * fade
    return np.clip(base, 0, 255).astype(np.uint8)

def tree_sites(max_dist=1700, seed=9):
    """Positions for real tree geometry outside the estate: forest blocks (clumps), olive groves
    (rows of small trees) and lone trees in pasture. Returns list of (x, y, kind, size)."""
    r = np.random.default_rng(seed)
    out = []
    # forest clumps on a jittered 20 m grid inside forest cells
    g = np.arange(-max_dist - FLAT[3], max_dist + FLAT[3], 20.0)
    X, Y = np.meshgrid(g, g); X = X.ravel() + r.uniform(-7, 7, X.size); Y = Y.ravel() + r.uniform(-7, 7, Y.size)
    d = flat_dist(X, Y)
    kind, tint, ang, d1, d2 = field_at(X, Y)
    m = (kind == 7) & (d > 30) & (d < max_dist) & (d2 - d1 > 6)
    out += [(x, y, "forest", s) for x, y, s in zip(X[m], Y[m], r.uniform(7, 11, m.sum()))]
    # olive groves: 8 m grid aligned to the field's rows, nearer than 900 m
    g = np.arange(-900 - FLAT[3], 900 + FLAT[3], 8.0)
    X, Y = np.meshgrid(g, g); X = X.ravel(); Y = Y.ravel()
    d = flat_dist(X, Y)
    kind, tint, ang, d1, d2 = field_at(X, Y)
    m = (kind == 5) & (d > 25) & (d < 900) & (d2 - d1 > 8)
    out += [(x + r.uniform(-0.8, 0.8), y + r.uniform(-0.8, 0.8), "olive", s)
            for x, y, s in zip(X[m], Y[m], r.uniform(2.2, 3.0, m.sum()))]
    # lone trees in pastures and along hedgerows
    n = 2600
    X = r.uniform(-max_dist, max_dist, n); Y = r.uniform(-max_dist, max_dist, n) + 30
    d = flat_dist(X, Y)
    kind, tint, ang, d1, d2 = field_at(X, Y)
    m = (d > 40) & (d < max_dist) & (((kind == 0) | (kind == 1)) & (r.random(n) < 0.35) | ((d2 - d1) < 5))
    out += [(x, y, "lone", s) for x, y, s in zip(X[m], Y[m], r.uniform(4, 7, m.sum()))]
    return out
