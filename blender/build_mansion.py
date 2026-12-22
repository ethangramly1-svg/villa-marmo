"""
Procedural build of "Villa Marmo" — a two-storey modern marble mansion with
interiors, chandeliers, rear balcony, pool terrace, cabana and formal gardens.

Run with Blender's Python module (bpy):
    python build_mansion.py            -> writes out/mansion.glb, out/mansion.blend, site/scene_meta.json

Coordinates: Blender Z-up, metres. The street is toward -Y, the backyard toward +Y.
Geometry is accumulated per material and emitted as one mesh per material, which keeps
the exported GLB light (few draw calls) and lets the website restyle by material name.
"""
import bpy, bmesh, math, json, os, time, random
T0 = time.time()
def tlog(*a): print(f"[{time.time() - T0:6.1f}s]", *a, flush=True)
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
TEX = os.path.join(HERE, "textures")
OUT = os.path.join(HERE, "out")
SITE = os.path.join(os.path.dirname(HERE), "site")
os.makedirs(OUT, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ----------------------------------------------------------------------------
# Materials: name -> (texture or colour, roughness, metallic, uv tile in metres, extras). With the scans from
# fetch_assets.py, tiles match their real size (travertine/walnut 1.5 m, gravel 2 m; paving keeps its 1 x 2 m slab grid).
# ----------------------------------------------------------------------------
MATS = {
    "marble_white": dict(tex="marble_white.jpg", rough=0.18, tile=3.0),
    "marble_floor": dict(tex="marble_white.jpg", rough=0.08, tile=2.4),
    "marble_dark":  dict(tex="marble_dark.jpg", rough=0.12, tile=3.0),
    "travertine":   dict(tex="travertine.jpg", normal="travertine_n.jpg", rough=0.6, tile=1.5),
    "paving":       dict(tex="paving.jpg", normal="paving_n.jpg", rough=0.7, tile=4.0),
    "walnut":       dict(tex="walnut.jpg", normal="walnut_n.jpg", rough=0.45, tile=1.5),
    "teak":         dict(tex="teak.jpg", normal="teak_n.jpg", rough=0.6, tile=1.6),
    "grass":        dict(tex="grass.jpg", normal="grass_n.jpg", rough=0.95, tile=3.0),
    "grass_far":    dict(tex="grass_far.jpg", normal="grass_far_n.jpg", rough=0.95, tile=11.0),
    "hedge":        dict(tex="hedge.jpg", normal="hedge_n.jpg", rough=0.9, tile=1.2),
    "pool_tile":    dict(tex="pool_tile.jpg", normal="pool_tile_n.jpg", rough=0.3, tile=1.2),
    "plaster":      dict(col=(0.93, 0.92, 0.90), normal="plaster_n.jpg", rough=0.85, tile=1.5),
    "glass":        dict(col=(0.75, 0.85, 0.88), rough=0.03, alpha=0.2),
    "metal_black":  dict(col=(0.03, 0.03, 0.035), rough=0.35, metal=1.0),
    "gold":         dict(col=(0.95, 0.72, 0.40), rough=0.22, metal=1.0),
    "crystal":      dict(col=(1.0, 0.93, 0.80), rough=0.05, emit=(1.0, 0.86, 0.62), strength=6.0),
    "led":          dict(col=(1.0, 0.95, 0.85), rough=0.2, emit=(1.0, 0.9, 0.75), strength=8.0),
    "fire":         dict(col=(1.0, 0.45, 0.1), rough=0.5, emit=(1.0, 0.42, 0.08), strength=12.0),
    "fabric_cream": dict(col=(0.86, 0.82, 0.75), rough=0.95),
    "fabric_grey":  dict(col=(0.42, 0.42, 0.42), rough=0.95),
    "fabric_sand":  dict(col=(0.72, 0.64, 0.52), rough=0.95),
    "foliage":      dict(col=(0.10, 0.26, 0.09), rough=0.9),
    "flowers":      dict(col=(0.97, 0.96, 0.94), rough=0.8),
    "bark":         dict(tex="bark.jpg", normal="bark_n.jpg", rough=0.9, tile=1.0),
    "leaves_broad": dict(tex="leaves_broad.png", rough=0.6, cards=True),
    "leaves_olive": dict(tex="leaves_olive.png", rough=0.6, cards=True),
    "leaves_cypress": dict(tex="leaves_cypress.png", rough=0.7, cards=True),
    "leaves_box":   dict(tex="leaves_box.png", rough=0.7, cards=True),       # boxwood fringe on the hedges
    "terrain":      dict(tex="terrain.jpg", rough=0.95),                     # countryside (landscape.py)
    "far_trees":    dict(tex="tree_tints.png", rough=0.9),
    "water":        dict(col=(0.05, 0.45, 0.6), rough=0.02, alpha=0.75),
    "art":          dict(col=(0.75, 0.55, 0.35), rough=0.6),
    # props share one colour-swatch texture: each face's UVs point at one swatch (books, towels, ceramics)
    "props":        dict(tex="palette.png", rough=0.75, lm=True),
    "props_gloss":  dict(tex="palette.png", rough=0.2, lm=True),
    "gravel":       dict(tex="gravel.jpg", normal="gravel_n.jpg", rough=0.9, tile=2.0, lm=True),
    "grass_tufts":  dict(tex="grass_tuft.png", rough=0.8, cards=True),
    "flower_cards": dict(tex="flower_card.png", rough=0.7, cards=True),
}
GEO = {k: dict(v=[], f=[], s=[], fuv=[], n=[]) for k in MATS}
LIGHTS = []   # point lights for the website: {pos, color, intensity, distance}

def add_mesh(mat, verts, faces, smooth=False, M=None, uvs=None, normals=None):
    """uvs: optional list of per-face UV lists (one (u, v) per corner); faces without one get
    world-projected UVs. normals: optional per-vertex shading normals (used when every part of the
    material supplies them: foliage cards shade as one soft volume this way)."""
    g = GEO[mat]
    g["n"].extend(normals if normals is not None else [None] * len(verts))
    g["fuv"].extend(uvs if uvs is not None else [None] * len(faces))
    base = len(g["v"])
    if M is not None:
        verts = [tuple(M @ Vector(v)) for v in verts]
    g["v"].extend(verts)
    for f in faces:
        g["f"].append(tuple(i + base for i in f))
        g["s"].append(smooth)

def xform(loc=(0, 0, 0), rz=0.0, rx=0.0, ry=0.0):
    return (Matrix.Translation(loc) @ Matrix.Rotation(rz, 4, 'Z') @ Matrix.Rotation(ry, 4, 'Y')
            @ Matrix.Rotation(rx, 4, 'X'))

CUBE_F = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]

def box(mat, x0, x1, y0, y1, z0, z1):
    """Axis-aligned box from min/max extents."""
    x0, x1 = sorted((x0, x1)); y0, y1 = sorted((y0, y1)); z0, z1 = sorted((z0, z1))
    v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
         (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
    add_mesh(mat, v, CUBE_F)

CARD_UV = [(0, 0), (1, 0), (1, 1), (0, 1)]

def card(mat, c, size, yaw, pitch, roll=0.0, centre=None, crown=None, mix=0.6):
    """One leaf card: a quad whose bottom edge is the twig base. With centre (and crown), each corner's
    shading normal points out from that leaf clump (blended with the whole crown's centre), so the
    baked light shades the foliage as a soft volume instead of as randomly facing flat cards."""
    M = xform(c, rz=yaw, rx=pitch, ry=roll)
    h = size / 2
    v = [(-h, 0, -h * 0.2), (h, 0, -h * 0.2), (h, 0, size * 0.8), (-h, 0, size * 0.8)]
    if centre is None:
        add_mesh(mat, v, [(0, 1, 2, 3)], False, M, [CARD_UV])
        return
    vw = [M @ Vector(p) for p in v]
    cc = Vector(centre); cr = Vector(crown if crown is not None else centre)
    ns = []
    for p in vw:
        a = (p - cc); b = (p - cr)
        a = a.normalized() if a.length > 1e-6 else Vector((0, 0, 1))
        b = b.normalized() if b.length > 1e-6 else Vector((0, 0, 1))
        n = (a * mix + b * (1 - mix) + Vector((0, 0, 0.15))).normalized()
        ns.append(tuple(n))
    add_mesh(mat, [tuple(p) for p in vw], [(0, 1, 2, 3)], False, None, [CARD_UV], ns)

# Clipped hedges: a rounded profile (radiused top edges) swept along the hedge, with gentle bulges of a
# few centimetres so no edge is ruler-straight, and a sparse fringe of boxwood sprigs breaking the top
# edges (real clipped hedges always have a few shoots poking out).
import random as _random
HRNG = _random.Random(17)

def hedge(x0, x1, y0, y1, z0, z1, fringe=True):
    x0, x1 = sorted((x0, x1)); y0, y1 = sorted((y0, y1)); z0, z1 = sorted((z0, z1))
    along_x = (x1 - x0) >= (y1 - y0)
    L, w = ((x1 - x0), (y1 - y0)) if along_x else ((y1 - y0), (x1 - x0))
    a0 = x0 if along_x else y0
    lat = (y0 + y1) / 2 if along_x else (x0 + x1) / 2
    H = z1 - z0
    r = min(0.22, w * 0.32, H * 0.3)
    prof = []                                              # (lateral, height, normal lateral, normal up)
    nv = max(1, math.ceil((H - r) / 0.9))
    prof += [(-w / 2, (H - r) * i / nv, -1.0, 0.0) for i in range(nv + 1)]
    for i in range(1, 4):
        t = i / 4 * math.pi / 2
        prof.append((-w / 2 + r - r * math.cos(t), H - r + r * math.sin(t), -math.cos(t), math.sin(t)))
    nt = max(1, math.ceil((w - 2 * r) / 0.5))
    prof += [(-w / 2 + r + (w - 2 * r) * i / nt, H, 0.0, 1.0) for i in range(nt + 1)]
    for i in range(1, 4):
        t = i / 4 * math.pi / 2
        prof.append((w / 2 - r + r * math.sin(t), H - r + r * math.cos(t), math.sin(t), math.cos(t)))
    prof += [(w / 2, (H - r) * i / nv, 1.0, 0.0) for i in range(nv, -1, -1)]
    P = len(prof)
    ph = [HRNG.uniform(0, 6.3) for _ in range(3)]
    amp = 0.02 + 0.01 * H
    def disp(a, j):
        return amp * (math.sin(a * 1.1 + ph[0] + j * 0.37) + 0.6 * math.sin(a * 2.9 + ph[1] - j * 0.53)
                      + 0.35 * math.sin(a * 6.7 + ph[2] + j * 1.1)) / 1.95
    def world(a, s_, z):
        return (a, lat + s_, z0 + z) if along_x else (lat + s_, a, z0 + z)
    n = max(2, math.ceil(L / (0.45 if H < 1.6 else 0.8)))   # tall boundary hedges are seen from afar
    verts = []
    for i in range(n + 1):
        a = a0 + L * i / n
        taper = min(1.0, min(a - a0, a0 + L - a) / 0.3)
        for j, (sl, z, ns, nz) in enumerate(prof):
            d = disp(a, j) * taper
            verts.append(world(a, sl + ns * d, z + nz * d))
    faces = [(i * P + j, (i + 1) * P + j, (i + 1) * P + j + 1, i * P + j + 1) for i in range(n) for j in range(P - 1)]
    faces.append(tuple(range(P)))                                        # end caps
    faces.append(tuple(range(n * P + P - 1, n * P - 1, -1)))
    if not along_x:
        faces = [tuple(reversed(f)) for f in faces]
    add_mesh("hedge", verts, faces, True)
    if not fringe:
        return
    yaw0 = 0.0 if along_x else math.pi / 2
    step = 0.22 if H < 1.6 else 0.3
    for side, jm in ((-1, nv + 2), (1, P - nv - 3)):                       # mid-points of the two top arcs
        sl, z, ns, nz = prof[jm]
        k = 0
        while k * step < L - 0.15:
            a = a0 + 0.1 + k * step + HRNG.uniform(-0.06, 0.06); k += 1
            if HRNG.random() < 0.25:
                continue
            out = HRNG.uniform(-0.02, 0.03)
            p = world(a, sl + ns * out, z + nz * out)
            card("leaves_box", p, HRNG.uniform(0.18, 0.3), yaw0 + HRNG.uniform(-0.5, 0.5),
                 side * HRNG.uniform(0.25, 0.85) * (1 if along_x else -1), HRNG.uniform(-0.3, 0.3),
                 centre=world(a, 0, H * 0.45), mix=1.0)
    for k in range(int(L * w / 0.4)):                                     # a few shoots on the flat top
        a = a0 + HRNG.uniform(0.15, L - 0.15); sl = HRNG.uniform(-w / 2 + r, w / 2 - r)
        card("leaves_box", world(a, sl, H - 0.02), HRNG.uniform(0.15, 0.24), HRNG.uniform(0, 6.3),
             HRNG.uniform(-0.5, 0.5), 0.0, centre=world(a, sl, H * 0.45), mix=1.0)

def topiary_fringe(c, radius, count, cone_h=None):
    """Sprigs over a clipped sphere (or a cone of height cone_h standing on c)."""
    for k in range(count):
        th = HRNG.uniform(0, 2 * math.pi)
        if cone_h is None:
            ph = math.acos(HRNG.uniform(-0.3, 1.0))
            nrm = Vector((math.sin(ph) * math.cos(th), math.sin(ph) * math.sin(th), math.cos(ph)))
            p = Vector(c) + nrm * radius * HRNG.uniform(0.97, 1.03); ctr = c
        else:
            t = HRNG.uniform(0.0, 0.92); rr = radius * (1 - t)
            p = Vector((c[0] + rr * math.cos(th), c[1] + rr * math.sin(th), c[2] + t * cone_h))
            ctr = (c[0], c[1], p.z - 0.2)
        card("leaves_box", tuple(p), HRNG.uniform(0.16, 0.26), th + math.pi / 2 + HRNG.uniform(-0.4, 0.4),
             HRNG.uniform(-0.7, 0.2), HRNG.uniform(-0.3, 0.3), centre=ctr, mix=1.0)

def obox(mat, size, M):
    """Box of given size centred at origin, transformed by M."""
    sx, sy, sz = (s / 2 for s in size)
    v = [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz),
         (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]
    add_mesh(mat, v, CUBE_F, M=M)

def cyl(mat, x, y, z0, z1, r0, r1=None, n=24, smooth=True, caps=True, M=None):
    r1 = r0 if r1 is None else r1
    v, f = [], []
    for i in range(n):
        a = 2 * math.pi * i / n
        v.append((x + r0 * math.cos(a), y + r0 * math.sin(a), z0))
        v.append((x + r1 * math.cos(a), y + r1 * math.sin(a), z1))
    for i in range(n):
        j = (i + 1) % n
        f.append((2 * i, 2 * j, 2 * j + 1, 2 * i + 1))
    if caps:
        v.append((x, y, z0)); v.append((x, y, z1))
        c0, c1 = len(v) - 2, len(v) - 1
        for i in range(n):
            j = (i + 1) % n
            f.append((2 * j, 2 * i, c0))
            if r1 > 0:
                f.append((2 * i + 1, 2 * j + 1, c1))
    add_mesh(mat, v, f, smooth, M)

def sphere(mat, c, r, seg=16, rings=10, sz=1.0, smooth=True):
    v, f = [], []
    for j in range(rings + 1):
        t = math.pi * j / rings
        for i in range(seg):
            a = 2 * math.pi * i / seg
            v.append((c[0] + r * math.sin(t) * math.cos(a), c[1] + r * math.sin(t) * math.sin(a),
                      c[2] + r * sz * math.cos(t)))
    for j in range(rings):
        for i in range(seg):
            a, b = j * seg + i, j * seg + (i + 1) % seg
            f.append((a, a + seg, b + seg, b))      # counter-clockwise from outside: normals point out
    add_mesh(mat, v, f, smooth)

def torus(mat, c, R, r, seg=48, sides=8):
    v, f = [], []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        for j in range(sides):
            b = 2 * math.pi * j / sides
            rr = R + r * math.cos(b)
            v.append((c[0] + rr * math.cos(a), c[1] + rr * math.sin(a), c[2] + r * math.sin(b)))
    for i in range(seg):
        for j in range(sides):
            i2, j2 = (i + 1) % seg, (j + 1) % sides
            f.append((i * sides + j, i2 * sides + j, i2 * sides + j2, i * sides + j2))
    add_mesh(mat, v, f, True)

def crystal(c, r=0.05, h=0.16):
    """Elongated octahedron crystal drop."""
    x, y, z = c
    v = [(x, y, z + h * 0.35), (x + r, y, z), (x, y + r, z), (x - r, y, z), (x, y - r, z), (x, y, z - h)]
    f = [(0, 1, 2), (0, 2, 3), (0, 3, 4), (0, 4, 1), (5, 2, 1), (5, 3, 2), (5, 4, 3), (5, 1, 4)]
    add_mesh("crystal", v, f)

def quad(mat, pts):
    add_mesh(mat, pts, [(0, 1, 2, 3)])

# ----------------------------------------------------------------------------
# Soft furniture shapes
# ----------------------------------------------------------------------------
PAL_N = 8                      # palette.png is an 8x8 grid of colour swatches (see make_textures.py)
def pal(c):
    """UV at the centre of palette swatch c (row-major from the top-left)."""
    return ((c % PAL_N + 0.5) / PAL_N, 1.0 - (c // PAL_N + 0.5) / PAL_N)

# swatch numbers in palette.png
LINEN, NAVY, RED, GREEN, OCHRE, CHARCOAL, CREAM, TERRACOTTA, SLATE, OLIVE, BURGUNDY, SAND, SAGE, BLACK, CELADON, \
    WHITE, LEMON, APPLE, ORANGE, OAK, STONE, RUST, PINK, LEAF, PAGES, STRIPE = range(26)

def add_painted(mat, verts, faces, colour, smooth=True, M=None):
    uv = pal(colour)
    add_mesh(mat, verts, faces, smooth, M, [[uv] * len(f) for f in faces])

def _axis_pts(h, r, inner):
    band = [-h + r * (1 - math.cos(t)) for t in (0, math.pi / 4, math.pi / 2)]
    mid = [-h + r + (2 * h - 2 * r) * k / (inner + 1) for k in range(1, inner + 1)]
    return band + mid + [-v for v in reversed(band)]

def rbox_geo(size, r, puff=0.0, inner=2, sag=0.0):
    """Rounded box (every edge and corner rounded with radius r), optionally puffed up in the middle
    like a cushion and sagging where someone would sit. Returns (verts, faces) centred at the origin."""
    hx, hy, hz = (v / 2 for v in size)
    r = min(r, 0.95 * min(hx, hy, hz))
    ax = [_axis_pts(h, r, inner) for h in (hx, hy, hz)]
    idx, verts = {}, []
    def vid(i, j, k):
        key = (i, j, k)
        if key not in idx:
            p = Vector((ax[0][i], ax[1][j], ax[2][k]))
            c = Vector((max(-hx + r, min(hx - r, p.x)), max(-hy + r, min(hy - r, p.y)), max(-hz + r, min(hz - r, p.z))))
            d = p - c
            q = c + d.normalized() * r if d.length > 1e-9 else p
            w = (1 - (q.x / hx) ** 2) * (1 - (q.y / hy) ** 2)
            if puff: q.z *= 1 + puff * w
            if sag and q.z > 0: q.z -= sag * w * w
            idx[key] = len(verts); verts.append(tuple(q))
        return idx[key]
    I, J, K = len(ax[0]) - 1, len(ax[1]) - 1, len(ax[2]) - 1
    f = []
    for a in range(I):
        for b in range(J):
            f.append((vid(a, b, 0), vid(a, b + 1, 0), vid(a + 1, b + 1, 0), vid(a + 1, b, 0)))
            f.append((vid(a, b, K), vid(a + 1, b, K), vid(a + 1, b + 1, K), vid(a, b + 1, K)))
    for a in range(I):
        for c in range(K):
            f.append((vid(a, 0, c), vid(a + 1, 0, c), vid(a + 1, 0, c + 1), vid(a, 0, c + 1)))
            f.append((vid(a, J, c), vid(a, J, c + 1), vid(a + 1, J, c + 1), vid(a + 1, J, c)))
    for b in range(J):
        for c in range(K):
            f.append((vid(0, b, c), vid(0, b, c + 1), vid(0, b + 1, c + 1), vid(0, b + 1, c)))
            f.append((vid(I, b, c), vid(I, b + 1, c), vid(I, b + 1, c + 1), vid(I, b, c + 1)))
    return verts, f

def rbox(mat, size, r, M, puff=0.0, sag=0.0, colour=None, inner=1):
    v, f = rbox_geo(size, r, puff, inner, sag)
    if colour is None: add_mesh(mat, v, f, True, M)
    else: add_painted(mat, v, f, colour, True, M)

def piping(mat, w, d, r, tube, M, seg=3):
    """A welt seam: a thin tube following a rounded rectangle (w x d, corner radius r) in the XY plane."""
    hx, hy = w / 2 - r, d / 2 - r
    path = []
    for (cx, cy, a0) in ((hx, hy, 0), (-hx, hy, 90), (-hx, -hy, 180), (hx, -hy, 270)):
        for k in range(seg):
            a = math.radians(a0 + 90 * k / seg)
            path.append(Vector((cx + r * math.cos(a), cy + r * math.sin(a), 0)))
    n, sides = len(path), 5
    v, f = [], []
    up = Vector((0, 0, 1))
    for i, p in enumerate(path):
        t = (path[(i + 1) % n] - path[i - 1]).normalized()
        side = t.cross(up).normalized()
        for k in range(sides):
            a = 2 * math.pi * k / sides
            v.append(tuple(p + tube * (math.cos(a) * side + math.sin(a) * up)))
    for i in range(n):
        for k in range(sides):
            i2, k2 = (i + 1) % n, (k + 1) % sides
            f.append((i * sides + k, i2 * sides + k, i2 * sides + k2, i * sides + k2))
    add_mesh(mat, v, f, True, M)

def cushion(mat, size, M, puff=0.18, sag=0.0, welt=True):
    """Upholstered cushion: puffy rounded block with a piped seam around its top and bottom edges."""
    w, d, h = size
    r = min(0.05, h * 0.45)
    rbox(mat, size, r, M, puff=puff, sag=sag)
    if welt:
        for z in (h / 2 - r * 0.45, -h / 2 + r * 0.45):
            piping(mat, w - r * 0.35, d - r * 0.35, r * 0.9, 0.006, M @ xform((0, 0, z)))

def pillow(mat, w, h, t, M, colour=None, n=10):
    """Throw pillow: two puffed panels sewn together at a seam, corners pinched."""
    v, f = [], []
    for side in (1, -1):
        base = len(v)
        for j in range(n + 1):
            for i in range(n + 1):
                u, s_ = -1 + 2 * i / n, -1 + 2 * j / n
                z = side * t / 2 * max(0.0, 1 - abs(u) ** 2.6) ** 0.55 * max(0.0, 1 - abs(s_) ** 2.6) ** 0.55
                pinch = 1 - 0.07 * (abs(u) * abs(s_)) ** 3
                v.append((u * w / 2 * pinch, s_ * h / 2 * pinch, z))
        for j in range(n):
            for i in range(n):
                a = base + j * (n + 1) + i
                q = (a, a + 1, a + n + 2, a + n + 1)
                f.append(q if side > 0 else q[::-1])
    if colour is None: add_mesh(mat, v, f, True, M)
    else: add_painted(mat, v, f, colour, True, M)

def lathe(mat, prof, M, seg=28, colour=None, smooth=True):
    """Surface of revolution about Z from a profile [(radius, z), ...] (bottom to top)."""
    v, f = [], []
    for (r, z) in prof:
        for k in range(seg):
            a = 2 * math.pi * k / seg
            v.append((r * math.cos(a), r * math.sin(a), z))
    for j in range(len(prof) - 1):
        for k in range(seg):
            k2 = (k + 1) % seg
            f.append((j * seg + k, j * seg + k2, (j + 1) * seg + k2, (j + 1) * seg + k))
    if colour is None: add_mesh(mat, v, f, smooth, M)
    else: add_painted(mat, v, f, colour, smooth, M)

def leg(mat, x, y, z0, z1, r0, r1=None):
    cyl(mat, x, y, z0, z1, r0, r1 if r1 is not None else r0, 12)

def duvet(mat, x0, x1, y0, y1, ztop, drop, seed=1):
    """Bed cover draped over the mattress: soft folds on top, hanging down three sides (not the head end
    at y1), flaring slightly at the hem."""
    rng = random.Random(seed)
    ph = [rng.uniform(0, 6.28) for _ in range(6)]
    nx, ny = 26, 22
    X0, X1, Y0 = x0 - drop, x1 + drop, y0 - drop
    v, f = [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            x = X0 + (X1 - X0) * i / nx; y = Y0 + (y1 - Y0) * j / ny
            ex = max(x0 - x, x - x1, 0.0); ey = max(y0 - y, 0.0)
            e = max(ex, ey)
            cx = min(max(x, x0), x1); cy = min(max(y, y0), y1)
            fold = 0.012 * math.sin(x * 7 + ph[0]) * math.sin(y * 5 + ph[1]) + 0.008 * math.sin(x * 13 + y * 4 + ph[2])
            if e <= 0:
                v.append((x, y, ztop + 0.03 + fold))
            else:
                k = min(e, drop) / drop
                flare = 0.04 * k ** 2
                wob = 0.018 * math.sin((cx + cy) * 11 + ph[3]) * k
                ox = (1 if x > x1 else -1 if x < x0 else 0); oy = -1 if y < y0 else 0
                rnd = 0.035 * (1 - math.cos(min(e / 0.06, 1.0) * math.pi / 2))   # rounded over the edge
                v.append((cx + ox * (rnd + flare + wob), cy + oy * (rnd + flare + wob), ztop + 0.03 - min(e, drop) + fold * (1 - k)))
    for j in range(ny):
        for i in range(nx):
            a = j * (nx + 1) + i
            f.append((a, a + 1, a + nx + 2, a + nx + 1))
    add_mesh(mat, v, f, True)

def rects_minus(x0, x1, y0, y1, holes):
    """Split rectangle into cells that avoid the hole rectangles."""
    xs = sorted({x0, x1, *[h[0] for h in holes], *[h[1] for h in holes]})
    ys = sorted({y0, y1, *[h[2] for h in holes], *[h[3] for h in holes]})
    xs = [x for x in xs if x0 <= x <= x1]; ys = [y for y in ys if y0 <= y <= y1]
    out = []
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            if not any(h[0] < cx < h[1] and h[2] < cy < h[3] for h in holes):
                out.append((xs[i], xs[i + 1], ys[j], ys[j + 1]))
    return out

def light(pos, color=(1.0, 0.85, 0.65), intensity=8.0, distance=14.0, name=""):
    LIGHTS.append(dict(name=name, pos=list(pos), color=list(color), intensity=intensity, distance=distance))

# ----------------------------------------------------------------------------
# Key levels
# ----------------------------------------------------------------------------
G0 = 0.0      # garden ground
F1 = 0.6      # ground-floor finished level (house sits on a marble plinth)
C1 = 5.0      # ground-floor ceiling / underside of slab
F2 = 5.4      # upper floor level
C2 = 9.6      # upper ceiling
RF = 10.1     # top of roof slab
HX = 22.0     # half width of house
HY = 8.0      # half depth of house

# ----------------------------------------------------------------------------
# Curtain wall helper: glass panes with slim black mullions and frames
# ----------------------------------------------------------------------------
def curtain_x(x0, x1, y, z0, z1, spacing=2.2, openings=(), t=0.06, transom=None):
    """Glazing in the XZ plane at depth y. openings: list of (xa, xb, ztop)."""
    n = max(1, round((x1 - x0) / spacing))
    step = (x1 - x0) / n
    for i in range(n):
        a, b = x0 + i * step, x0 + (i + 1) * step
        segs = [(a, b)]
        for (oa, ob, ot) in openings:
            new = []
            for (sa, sb) in segs:
                if ob <= sa or oa >= sb:
                    new.append((sa, sb)); continue
                if sa < oa: new.append((sa, oa))
                if ob < sb: new.append((ob, sb))
                # glass above an opening
                ia, ib = max(sa, oa), min(sb, ob)
                if ot < z1 - 0.05:
                    box("glass", ia, ib, y - 0.012, y + 0.012, ot, z1)
                    box("metal_black", ia, ib, y - t / 2, y + t / 2, ot - 0.05, ot)
            segs = new
        for (sa, sb) in segs:
            if transom:
                box("glass", sa, sb, y - 0.012, y + 0.012, z0, transom - 0.03)
                box("glass", sa, sb, y - 0.012, y + 0.012, transom + 0.03, z1)
                box("metal_black", sa, sb, y - t / 2, y + t / 2, transom - 0.03, transom + 0.03)
            else:
                box("glass", sa, sb, y - 0.012, y + 0.012, z0, z1)
    for i in range(n + 1):
        x = x0 + i * step
        if any(oa + 0.01 < x < ob - 0.01 for (oa, ob, ot) in openings):
            continue
        box("metal_black", x - 0.035, x + 0.035, y - t, y + t, z0, z1)
    box("metal_black", x0, x1, y - t, y + t, z0, z0 + 0.06)
    box("metal_black", x0, x1, y - t, y + t, z1 - 0.06, z1)

# ----------------------------------------------------------------------------
# SITE: ground, terraces, paths
# ----------------------------------------------------------------------------
POOL = (-14.0, 10.0, 16.0, 24.0)       # x0,x1,y0,y1
SPA = (12.5, 16.5, 17.5, 21.5)
FOUNT_BACK = (0.0, 54.0)
FOUNT_FRONT = (0.0, -24.0)

# lawn everywhere except under hard surfaces (plinth, terrace, paving): grass hidden under them
# would only waste lightmap atlas space
ESTATE = (-46.0, 46.0, -44.0, 76.0)
UNDER = [POOL, (-24.5, 24.5, -10.5, 8.4), (-6.5, 6.5, -12.3, -10.5), (-26.0, 26.0, 8.4, 34.0),
         (-7.0, 7.0, 34.0, 35.8), (-15.0, 15.0, -36.0, -11.2), (-3.6, 3.6, -44.0, -36.0),
         (-1.6, 1.6, 35.8, 72.0), (-24.0, 24.0, 52.4, 55.6)]
for r in rects_minus(ESTATE[0], ESTATE[1], ESTATE[2], ESTATE[3], UNDER):
    box("grass", r[0], r[1], r[2], r[3], -0.3, G0)
# the grounds outside the hedges: lawn following landscape.height (level at the hedges and the drive,
# rising and falling a few metres further out), as one grid so its lightmap shows the slopes
import landscape as LS
import numpy as _np
def build_outer_lawn(step=4.0):
    xs = _np.arange(LS.FLAT[0], LS.FLAT[1] + 0.01, step); ys = _np.arange(LS.FLAT[2], LS.FLAT[3] + 0.01, step)
    X, Y = _np.meshgrid(xs, ys, indexing="ij"); H = LS.height(X, Y) + 0.15     # +0.15: lawn top at 0 when level
    H = _np.maximum(H, 0.0)
    nx, ny = X.shape
    verts = [(float(X[i, j]), float(Y[i, j]), float(H[i, j])) for i in range(nx) for j in range(ny)]
    faces = []
    for i in range(nx - 1):
        for j in range(ny - 1):
            cx_, cy_ = (X[i, j] + X[i + 1, j]) / 2, (Y[i, j] + Y[i, j + 1]) / 2
            if (ESTATE[0] < cx_ < ESTATE[1] and ESTATE[2] < cy_ < ESTATE[3]) or (-3.6 < cx_ < 3.6 and -140 < cy_ < -44):
                continue
            faces.append((i * ny + j, (i + 1) * ny + j, (i + 1) * ny + j + 1, i * ny + j + 1))
    add_mesh("grass_far", verts, faces, True)
build_outer_lawn()
def ground_z(x, y):
    """Lawn height at (x, y) outside the hedges (0 inside)."""
    return max(0.0, float(LS.height(_np.array([x]), _np.array([y]))[0]) + 0.15)

# ---------------------------------------------------------------------------- countryside
# Real life doesn't end at the hedge: rolling farmland, woods and olive groves out to 2.6 km (real
# geometry, lit per vertex), continuing into hills, mountains and a town painted into the sky panorama
# by bake_lighting.py. Heights and field layout come from landscape.py, shared with the textures.
def build_countryside():
    E = LS.EXTENT; N = 240
    t = _np.linspace(-1, 1, N + 1)
    s_ = _np.sign(t) * _np.abs(t) ** 1.8 * E                      # vertices crowd toward the estate
    X, Y = _np.meshgrid(s_, s_, indexing="ij")
    H = LS.height(X, Y)
    inside = LS.flat_dist(X, Y) <= 0
    idx = -_np.ones(X.shape, int); verts = []
    for i in range(N + 1):
        for j in range(N + 1):
            idx[i, j] = len(verts); verts.append((float(X[i, j]), float(Y[i, j]), float(H[i, j])))
    faces, uvs = [], []
    uv = lambda x, y: ((x + E) / (2 * E), (y + E) / (2 * E))
    for i in range(N):
        for j in range(N):
            if inside[i, j] and inside[i + 1, j] and inside[i, j + 1] and inside[i + 1, j + 1]:
                continue                                              # the lawn covers it
            q = (idx[i, j], idx[i + 1, j], idx[i + 1, j + 1], idx[i, j + 1])
            faces.append(q); uvs.append([uv(*verts[k][:2]) for k in q])
    add_mesh("terrain", verts, faces, True, None, uvs)
    # trees: one irregular crown each, tinted from tree_tints.png (8 swatches: woods 0-4, olives 5-7)
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=1, radius=1.0)
    ico1 = ([tuple(v.co) for v in bm.verts], [tuple(v.index for v in f.verts) for f in bm.faces]); bm.free()
    bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=0, radius=1.0)
    ico0 = ([tuple(v.co) for v in bm.verts], [tuple(v.index for v in f.verts) for f in bm.faces]); bm.free()
    TR = random.Random(71)
    sites = LS.tree_sites()
    zs = LS.height(_np.array([p[0] for p in sites]), _np.array([p[1] for p in sites]))
    for (x, y, kind, size), z in zip(sites, zs):
        vs, fs = ico0 if kind == "olive" else ico1
        sx, sz = (size, size * 0.75) if kind == "olive" else (size, size * 1.15)
        lift = sz * (0.55 if kind == "forest" else 0.9 if kind == "olive" else 1.35)
        ph = TR.uniform(0, 6.3)
        vv = []
        for (a, b, c) in vs:
            k = 1 + 0.16 * math.sin(3 * a + ph) * math.cos(2 * b - ph) + TR.uniform(-0.06, 0.06)
            vv.append((x + a * sx * k, y + b * sx * k, z + lift + c * sz * k))
        tint = TR.randrange(5, 8) if kind == "olive" else TR.randrange(0, 5)
        u = ((tint + 0.5) / 8, 0.5)
        if kind == "lone":                       # an oak-like crown: three overlapping lobes on a short trunk
            vv = []
            fs_all = []
            for lobe in range(3):
                ox, oy = TR.uniform(-0.45, 0.45) * size, TR.uniform(-0.45, 0.45) * size
                oz = size * (0.95 + 0.35 * lobe / 2); ls_ = size * TR.uniform(0.6, 0.8)
                base = len(vv)
                for (a, b, c) in vs:
                    k = 1 + 0.18 * math.sin(3 * a + ph + lobe) * math.cos(2 * b - ph) + TR.uniform(-0.07, 0.07)
                    vv.append((x + ox + a * ls_ * k, y + oy + b * ls_ * k, z + oz + c * ls_ * 0.85 * k))
                fs_all += [tuple(base + i for i in f) for f in fs]
            fs = fs_all
            cyl("bark", x, y, z - 0.3, z + size * 0.95, 0.2 * size / 6, 0.14 * size / 6, 6)
        add_mesh("far_trees", vv, fs, True, None, [[u] * len(f) for f in fs])
    print("countryside:", len(faces), "terrain faces,", len(sites), "trees", flush=True)
build_countryside()

# marble plinth the house stands on
box("marble_white", -24.5, 24.5, -10.5, HY + 0.4, G0, F1)
# front entry steps (motor court -> plinth)
for i in range(4):
    zt = F1 - 0.15 * (i + 1) + 0.15
    box("marble_white", -6.5, 6.5, -10.5 - 0.45 * (i + 1), -10.5 - 0.45 * i, G0, zt - 0.15)
# interior floor finish
box("marble_floor", -HX, HX, -HY, HY, F1 - 0.02, F1 + 0.005)

# rear terrace in travertine, level with the house, around the pool and spa
TER = (-26.0, 26.0, HY + 0.4, 34.0)
for r in rects_minus(TER[0], TER[1], TER[2], TER[3], [POOL, SPA]):
    box("travertine", r[0], r[1], r[2], r[3], G0, F1)
# white marble coping around pool
c = 0.45
x0, x1, y0, y1 = POOL
box("marble_white", x0 - c, x1 + c, y0 - c, y0, F1, F1 + 0.04)
box("marble_white", x0 - c, x1 + c, y1, y1 + c, F1, F1 + 0.04)
box("marble_white", x0 - c, x0, y0, y1, F1, F1 + 0.04)
box("marble_white", x1, x1 + c, y0, y1, F1, F1 + 0.04)
# pool basin (tiled) and water
PZ = -1.5
box("pool_tile", x0, x1, y0, y1, PZ - 0.2, PZ)
box("pool_tile", x0 - 0.3, x0, y0, y1, PZ, F1)
box("pool_tile", x1, x1 + 0.3, y0, y1, PZ, F1)
box("pool_tile", x0, x1, y0 - 0.3, y0, PZ, F1)
box("pool_tile", x0, x1, y1, y1 + 0.3, PZ, F1)
# entry steps inside the pool at the west end
for i in range(4):
    box("pool_tile", x0, x0 + 1.6 - i * 0.4, y0, y1, PZ, F1 - 0.45 - i * 0.45)
box("water", x0, x1, y0, y1, F1 - 0.12, F1 - 0.1)
for k in range(4):   # underwater lights
    lx = x0 + (x1 - x0) * (k + 0.5) / 4
    box("led", lx - 0.25, lx + 0.25, y0 + 0.01, y0 + 0.03, -0.55, -0.35)
    box("led", lx - 0.25, lx + 0.25, y1 - 0.03, y1 - 0.01, -0.55, -0.35)
    light((lx, (y0 + y1) / 2, -0.2), (0.55, 0.85, 1.0), 6, 10, "pool")
# raised spa with spillway into the pool side
sx0, sx1, sy0, sy1 = SPA
box("pool_tile", sx0, sx1, sy0, sy1, G0, G0 + 0.2)
box("marble_white", sx0 - 0.35, sx1 + 0.35, sy0 - 0.35, sy0, G0, F1 + 0.5)
box("marble_white", sx0 - 0.35, sx1 + 0.35, sy1, sy1 + 0.35, G0, F1 + 0.5)
box("marble_white", sx0 - 0.35, sx0, sy0, sy1, G0, F1 + 0.5)
box("marble_white", sx1, sx1 + 0.35, sy0, sy1, G0, F1 + 0.5)
box("water", sx0, sx1, sy0, sy1, F1 + 0.38, F1 + 0.4)

# teak deck for the outdoor lounge (west)
box("teak", -26, -14.5, 25.5, 33.5, F1, F1 + 0.05)
# steps from terrace down to lawn (north)
for i in range(4):
    box("travertine", -7, 7, 34 + 0.45 * i, 34 + 0.45 * (i + 1), G0, F1 - 0.15 * (i + 1))

# front motor court + driveway
box("paving", -15, 15, -36, -11.2, G0, G0 + 0.03)
box("paving", -3.6, 3.6, -140, -36, G0, G0 + 0.03)
# rear garden gravel paths (cross axis to the fountain)
box("gravel", -1.6, 1.6, 35.8, 72, G0, G0 + 0.02)
box("gravel", -24, 24, FOUNT_BACK[1] - 1.6, FOUNT_BACK[1] + 1.6, G0, G0 + 0.02)

# ----------------------------------------------------------------------------
# HOUSE SHELL
# ----------------------------------------------------------------------------
W = 0.4   # wall thickness
# side walls (full height, marble)
box("marble_white", -HX - W, -HX, -HY - W, HY, F1, C2)
box("marble_white", HX, HX + W, -HY - W, HY, F1, C2)
# floor slab between storeys (wings + bridge), slab edges clad in marble
box("plaster", -HX, -5, -HY, HY, C1, F2)
box("plaster", 5, HX, -HY, HY, C1, F2)
box("plaster", -5, 5, 4, HY, C1, F2)
box("marble_floor", -HX, -5, -HY, HY, F2 - 0.005, F2 + 0.005)
box("marble_floor", 5, HX, -HY, HY, F2 - 0.005, F2 + 0.005)
box("marble_floor", -5, 5, 4, HY, F2 - 0.005, F2 + 0.005)
# balcony slab (cantilever, rear)
BAL = (-17.0, 17.0, HY, 12.0)
box("marble_white", BAL[0], BAL[1], BAL[2], BAL[3], C1, F2)
box("teak", BAL[0] + 0.3, BAL[1] - 0.3, HY + 0.05, BAL[3] - 0.3, F2, F2 + 0.03)
# roof: thin cantilevered slab with deep overhangs
box("plaster", -24.0, 24.0, -10.0, 10.8, C2, RF)
box("marble_white", -24.05, 24.05, -10.05, -10.0, C2 - 0.02, RF + 0.02)
box("marble_white", -24.05, 24.05, 10.8, 10.85, C2 - 0.02, RF + 0.02)
box("marble_white", -24.05, -24.0, -10.0, 10.8, C2 - 0.02, RF + 0.02)
box("marble_white", 24.0, 24.05, -10.0, 10.8, C2 - 0.02, RF + 0.02)
# (no planting on the roof: a strip of hedge up there read as fake)
# slab fascia (marble band) on front between floors
box("marble_white", -HX - W, HX + W, -HY - 0.45, -HY - W, C1 - 0.1, F2)

# --- FRONT FACADE (y = -HY) -------------------------------------------------
FY = -HY - 0.2
# left wing ground: solid marble x -22..-12, glass -12..-5.2
box("marble_white", -HX, -12, FY - 0.2, FY + 0.2, F1, C1)
box("marble_dark", -21.0, -13.0, FY - 0.24, FY - 0.2, 2.2, 3.4)   # inset dark marble band
curtain_x(-12, -5.2, FY, F1, C1, 2.3)
# right wing ground: glazing with deep marble fins
curtain_x(5.2, HX, FY, F1, C1, 2.4)
for i in range(8):
    x = 5.2 + (HX - 5.2) * (i + 0.5) / 8
    box("marble_white", x - 0.13, x + 0.13, FY - 0.9, FY - 0.05, F1, C1)
# foyer: double-height glass with pivot door opening
curtain_x(-5.2, 5.2, FY, F1, C2, 2.6, openings=[(-1.4, 1.4, F1 + 4.0)], transom=C1 + 0.2)
# dark marble portal framing the entry, and canopy
box("marble_dark", -6.2, -5.2, FY - 1.2, FY + 0.2, F1, C2)
box("marble_dark", 5.2, 6.2, FY - 1.2, FY + 0.2, F1, C2)
box("marble_dark", -6.2, 6.2, FY - 1.2, FY + 0.2, C2 - 0.6, C2)
box("marble_white", -7.5, 7.5, -12.2, FY - 1.2, C1 - 0.3, C1)  # entry canopy
for x in (-6.0, -3.0, 0.0, 3.0, 6.0):
    box("led", x - 0.5, x + 0.5, -11.6, -11.3, C1 - 0.31, C1 - 0.3)
light((0, -11.0, C1 - 0.6), (1.0, 0.85, 0.65), 6, 10, "canopy")
# pivot door (walnut), standing open
obox("walnut", (2.6, 0.12, 4.0), xform((0.95, FY + 0.1, F1 + 2.0), rz=math.radians(80)))
box("gold", 0.6, 0.66, FY - 1.15, FY - 0.35, F1 + 0.9, F1 + 2.6)  # long brass pull
# upper storey front: marble band, ribbon window, marble top band
for (a, b) in ((-HX, -5.2), (5.2, HX)):
    box("marble_white", a, b, FY - 0.2, FY + 0.2, F2, F2 + 0.8)
    box("marble_white", a, b, FY - 0.2, FY + 0.2, C2 - 0.8, C2)
    curtain_x(a, b, FY, F2 + 0.8, C2 - 0.8, 2.2)
# vertical marble fins across the upper ribbon (left wing)
for i in range(7):
    x = -HX + 1.5 + i * 2.4
    box("marble_white", x - 0.12, x + 0.12, FY - 0.7, FY - 0.05, F2, C2)

# --- REAR FACADE (y = +HY): almost entirely glass ---------------------------
RY = HY - 0.05
curtain_x(-HX, -5.2, RY, F1, C1, 2.2, openings=[(-15.6, -8.6, C1 - 0.15)])
curtain_x(5.2, HX, RY, F1, C1, 2.2, openings=[(8.0, 14.6, C1 - 0.15)])
curtain_x(-5.2, 5.2, RY, F1, C1, 2.6)
curtain_x(-HX, -5.2, RY, F2, C2, 2.2, openings=[(-12.0, -8.0, C2 - 0.4)])
curtain_x(5.2, HX, RY, F2, C2, 2.2, openings=[(8.0, 12.0, C2 - 0.4)])
curtain_x(-5.2, 5.2, RY, F2, C2, 2.6, openings=[(-1.6, 1.6, C2 - 0.6)])
# slid-open door stacks (glass panels parked behind fixed panes)
for (a, b) in ((-15.6, -8.6), (8.0, 14.6)):
    box("glass", a - 2.2, a, RY - 0.18, RY - 0.15, F1, C1 - 0.15)
    box("glass", b, b + 2.2, RY - 0.18, RY - 0.15, F1, C1 - 0.15)
# balcony glass balustrade with brass cap rail
for (x0b, x1b, y0b, y1b) in ((BAL[0], BAL[1], BAL[3] - 0.1, BAL[3] - 0.08),
                              (BAL[0] + 0.08, BAL[0] + 0.1, BAL[2], BAL[3]),
                              (BAL[1] - 0.1, BAL[1] - 0.08, BAL[2], BAL[3])):
    box("glass", x0b, x1b, y0b, y1b, F2, F2 + 1.1)
box("gold", BAL[0], BAL[1], BAL[3] - 0.13, BAL[3] - 0.05, F2 + 1.1, F2 + 1.14)
box("gold", BAL[0] + 0.05, BAL[0] + 0.13, BAL[2], BAL[3], F2 + 1.1, F2 + 1.14)
box("gold", BAL[1] - 0.13, BAL[1] - 0.05, BAL[2], BAL[3], F2 + 1.1, F2 + 1.14)
for x in range(-16, 17, 4):       # soffit downlights under the balcony
    box("led", x - 0.12, x + 0.12, 10.8, 11.04, C1 - 0.01, C1)

# ----------------------------------------------------------------------------
# INTERIOR
# ----------------------------------------------------------------------------
# foyer side walls (double height), dark book-matched marble on foyer faces
box("marble_white", -5.4, -5.0, -HY, 4.0, F1, C2)
box("marble_white", 5.0, 5.4, -HY, -1.5, F1, C1)
box("marble_white", 5.0, 5.4, -HY, 4.0, F2, C2)
box("marble_dark", -5.0, -4.97, -HY, 4.0, F1, C2)
box("marble_dark", 4.97, 5.0, -HY, -1.5, F1, C1)
box("marble_dark", 4.97, 5.0, -HY, 4.0, F2, C2)
# upper rooms: dividing walls at mid-wing
box("plaster", -13.2, -13.0, -HY, 2.0, F2, C2)
box("plaster", 13.0, 13.2, -HY, 2.0, F2, C2)

# floating staircase cantilevered off the dark marble wall
N = 24
for i in range(N):
    y0s = -5.6 + i * (9.6 / N)
    z = F1 + (i + 1) * ((F2 - F1) / N)
    box("marble_white", -4.97, -3.2, y0s, y0s + 9.6 / N + 0.02, z - 0.09, z)
# glass balustrade following the stair (sloped panels)
for i in range(4):
    ya = -5.6 + i * 2.4; yb = ya + 2.4
    za = F1 + (ya + 5.6) / 9.6 * (F2 - F1); zb = F1 + (yb + 5.6) / 9.6 * (F2 - F1)
    quad("glass", [(-3.18, ya, za), (-3.18, yb, zb), (-3.18, yb, zb + 1.0), (-3.18, ya, za + 1.0)])
    quad("glass", [(-3.17, ya, za + 1.0), (-3.17, yb, zb + 1.0), (-3.17, yb, zb), (-3.17, ya, za)])
# gold handrail along stair
L = math.hypot(9.6, F2 - F1); ang = math.atan2(F2 - F1, 9.6)
obox("gold", (0.05, L, 0.05), xform((-3.18, -0.8, (F1 + F2) / 2 + 1.02), rx=ang))
# bridge balustrade over the foyer
box("glass", -3.2, 5.0, 3.98, 4.0, F2, F2 + 1.1)
box("gold", -3.2, 5.0, 3.96, 4.04, F2 + 1.1, F2 + 1.14)
box("plaster", -5.0, 5.0, 3.6, 4.0, C1, F2)   # bridge fascia

# foyer: round centre table with white flowers under the grand chandelier
cyl("marble_dark", 0.0, -2.0, F1, F1 + 0.75, 0.35, 0.55, 32)
cyl("marble_white", 0.0, -2.0, F1 + 0.75, F1 + 0.82, 1.15, 1.15, 48)
cyl("gold", 0.0, -2.0, F1 + 0.82, F1 + 1.2, 0.18, 0.3, 24)
for k in range(14):
    a = k * 2.399
    rr = 0.12 + 0.05 * (k % 4)
    sphere("flowers", (0.42 * math.cos(a) * (k / 14) ** 0.5, -2.0 + 0.42 * math.sin(a) * (k / 14) ** 0.5,
                       F1 + 1.35 + 0.25 * (1 - k / 14)), rr, 10, 6)
for k in range(8):
    a = k * 0.785
    sphere("foliage", (0.5 * math.cos(a), -2.0 + 0.5 * math.sin(a), F1 + 1.25), 0.14, 8, 5)

# --- CHANDELIERS ------------------------------------------------------------
def chandelier_grand(cx, cy, top):
    cyl("gold", cx, cy, top - 2.0, top, 0.03, 0.03, 8)
    cyl("gold", cx, cy, top - 0.08, top, 0.35, 0.35, 24)
    tiers = [(1.9, top - 2.0, 44), (1.5, top - 2.6, 36), (1.1, top - 3.2, 28), (0.65, top - 3.8, 18)]
    for (R, z, n) in tiers:
        torus("gold", (cx, cy, z), R, 0.03, 64, 6)
        for k in range(n):
            a = 2 * math.pi * (k + 0.5 * (n % 2)) / n
            px, py = cx + R * math.cos(a), cy + R * math.sin(a)
            for d in range(3):
                crystal((px, py, z - 0.12 - d * 0.2), 0.045, 0.14)
        cyl("gold", cx, cy, z - 0.01, z + 0.01, 0.02, 0.02, 6)
        # spokes
        for k in range(6):
            a = k * math.pi / 3
            obox("gold", (R, 0.02, 0.02), xform((cx + R / 2 * math.cos(a), cy + R / 2 * math.sin(a), z), rz=a))
    for d in range(10):   # central crystal cascade
        crystal((cx, cy, top - 2.1 - d * 0.22), 0.09, 0.22)
    sphere("crystal", (cx, cy, top - 4.4), 0.22, 16, 10)
    light((cx, cy, top - 2.8), (1.0, 0.85, 0.62), 40, 22, "grand")

def chandelier_ring(cx, cy, top, R=1.1, drop=1.2, n=40):
    for k in range(3):
        a = k * 2 * math.pi / 3
        top_pt = (cx, cy, top)
        bot = (cx + R * math.cos(a), cy + R * math.sin(a), top - drop)
        mid = Vector(((top_pt[0] + bot[0]) / 2, (top_pt[1] + bot[1]) / 2, (top_pt[2] + bot[2]) / 2))
        d = Vector(bot) - Vector(top_pt)
        Mx = Matrix.Translation(mid) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
        obox("gold", (0.012, 0.012, d.length), Mx)
    torus("gold", (cx, cy, top - drop), R, 0.035, 64, 8)
    torus("led", (cx, cy, top - drop - 0.04), R, 0.02, 64, 6)
    torus("gold", (cx, cy, top - drop - 0.35), R * 0.6, 0.025, 48, 6)
    for k in range(n):
        a = 2 * math.pi * k / n
        L = 0.5 + 0.35 * (0.5 + 0.5 * math.sin(k * 1.7))
        for d in range(int(L / 0.16)):
            crystal((cx + R * math.cos(a), cy + R * math.sin(a), top - drop - 0.12 - d * 0.16), 0.035, 0.12)
    for k in range(n // 2):
        a = 2 * math.pi * k / (n // 2)
        for d in range(3):
            crystal((cx + 0.6 * R * math.cos(a), cy + 0.6 * R * math.sin(a), top - drop - 0.45 - d * 0.16), 0.03, 0.11)
    light((cx, cy, top - drop - 0.3), (1.0, 0.86, 0.66), 14, 13, "ring")

def chandelier_linear(cx, cy, top, length=4.2, n=36):
    for s in (-1, 1):
        cyl("gold", cx + s * length * 0.35, cy, top - 1.1, top, 0.01, 0.01, 6)
    box("gold", cx - length / 2, cx + length / 2, cy - 0.12, cy + 0.12, top - 1.16, top - 1.1)
    box("led", cx - length / 2 + 0.05, cx + length / 2 - 0.05, cy - 0.08, cy + 0.08, top - 1.17, top - 1.16)
    for k in range(n):
        x = cx - length / 2 + 0.1 + (length - 0.2) * k / (n - 1)
        for row in (-0.07, 0.07):
            L = 0.3 + 0.35 * (0.5 + 0.5 * math.sin(k * 0.9 + row * 40))
            cyl("crystal", x, cy + row, top - 1.16 - L, top - 1.16, 0.018, 0.018, 6, smooth=False)
    light((cx - 1.2, cy, top - 1.6), (1.0, 0.86, 0.66), 10, 10, "linear")
    light((cx + 1.2, cy, top - 1.6), (1.0, 0.86, 0.66), 10, 10, "linear")

def pendant_globe(cx, cy, top, drop=1.6, r=0.28):
    cyl("gold", cx, cy, top - drop, top, 0.006, 0.006, 6)
    sphere("crystal", (cx, cy, top - drop - r * 0.8), r, 20, 12)
    cyl("gold", cx, cy, top - drop - 0.05, top - drop + 0.05, 0.08, 0.05, 12)

chandelier_grand(0.0, -2.0, C2)
chandelier_ring(-16.5, -0.5, C1, 1.3, 1.1, 44)
chandelier_ring(-10.0, 0.5, C1, 1.0, 1.0, 36)
chandelier_linear(13.5, 3.0, C1)
for x in (15.6, 17.6, 19.6):
    pendant_globe(x, -3.2, C1, 1.75, 0.24)
light((17.6, -3.2, C1 - 2.2), (1.0, 0.86, 0.66), 10, 10, "island")
chandelier_ring(-17.5, 1.0, C2, 0.9, 0.9, 32)
chandelier_ring(17.5, 1.0, C2, 0.9, 0.9, 32)
chandelier_ring(0.0, 6.0, C2, 0.7, 0.8, 26)

# --- LIVING ROOM (west wing) -------------------------------------------------
# fireplace wall in dark marble with a linear fire
box("marble_dark", -HX, -21.5, -4.5, 4.5, F1, C1)
box("metal_black", -21.52, -21.48, -2.4, 2.4, F1 + 0.5, F1 + 1.2)
box("fire", -21.47, -21.45, -2.2, 2.2, F1 + 0.6, F1 + 0.8)
light((-20.8, 0, F1 + 0.9), (1.0, 0.5, 0.2), 6, 8, "fire")
box("marble_white", -21.55, -20.9, -2.6, 2.6, F1, F1 + 0.35)    # hearth bench
# artwork niches flanking fireplace
box("art", -21.48, -21.45, -4.2, -3.0, F1 + 1.6, F1 + 3.6)
box("art", -21.48, -21.45, 3.0, 4.2, F1 + 1.6, F1 + 3.6)
# rug
box("fabric_grey", -20.2, -10.6, -4.6, 4.6, F1 + 0.005, F1 + 0.025)

ROT = {"+y": 0.0, "-y": math.pi, "+x": -math.pi / 2, "-x": math.pi / 2}

def sofa(x0, x1, y0, y1, facing, mat="fabric_cream", pillows=(SLATE, OCHRE), legs=False, arms=True):
    """Upholstered sofa (or armchair): recessed plinth or turned legs, a base deck, piped seat and back
    cushions, rounded arms and throw pillows. facing gives the direction a sitter looks."""
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    Lw, D = (x1 - x0, y1 - y0) if facing in ("+y", "-y") else (y1 - y0, x1 - x0)
    M = xform((cx, cy, F1), ROT[facing])
    base = 0.12 if legs else 0.1
    if legs:
        for sx in (-1, 1):
            for sy in (-1, 1):
                p = M @ Vector((sx * (Lw / 2 - 0.08), sy * (D / 2 - 0.08), 0))
                leg("walnut", p.x, p.y, F1, F1 + base + 0.01, 0.022, 0.015)
    else:
        obox("walnut", (Lw - 0.14, D - 0.14, base), M @ xform((0, 0, base / 2)))
    rbox(mat, (Lw, D, 0.2), 0.03, M @ xform((0, 0, base + 0.1)))
    deck = base + 0.2
    arm = 0.17 if arms else 0.0
    if arms:
        for sx in (-1, 1):
            cushion(mat, (arm, D, 0.36), M @ xform((sx * (Lw / 2 - arm / 2), 0, deck + 0.12)), puff=0.03, welt=False)
    rbox(mat, (Lw - 2 * arm, 0.11, 0.42), 0.04, M @ xform((0, -D / 2 + 0.055, deck + 0.21)))   # back frame
    bd = 0.2
    sd = D - 0.11 - bd + 0.04
    n = max(1, round((Lw - 2 * arm) / 0.95)); cw = (Lw - 2 * arm) / n
    for k in range(n):
        x = -Lw / 2 + arm + cw * (k + 0.5)
        cushion(mat, (cw - 0.012, sd, 0.16), M @ xform((x, D / 2 - sd / 2, deck + 0.08)), puff=0.12, sag=0.012)
        cushion(mat, (cw - 0.012, bd, 0.44), M @ xform((x, -D / 2 + 0.11 + bd / 2 - 0.02, deck + 0.16 + 0.22), rx=0.12), puff=0.2)
    for i, col in enumerate(pillows or ()):
        sx = -1 if i % 2 == 0 else 1
        x = sx * (Lw / 2 - arm - 0.3)
        pillow("props", 0.46, 0.46, 0.15, M @ xform((x, -D / 2 + 0.11 + bd + 0.07, deck + 0.16 + 0.22), rz=-sx * 0.18, rx=math.pi / 2 + 0.32), col)

def chair(x, y, rz, mat="fabric_cream", z0=None):
    """Dining chair: tapered walnut legs, an upholstered seat and a softly curved back."""
    z0 = F1 if z0 is None else z0
    M = xform((x, y, z0), rz)
    for sx in (-1, 1):
        for sy in (-1, 1):
            p = M @ Vector((sx * 0.2, sy * 0.19, 0))
            leg("walnut", p.x, p.y, z0, z0 + 0.42, 0.017, 0.012)
    cushion(mat, (0.48, 0.46, 0.07), M @ xform((0, 0.01, 0.455)), puff=0.25, welt=True)
    rbox(mat, (0.46, 0.06, 0.46), 0.025, M @ xform((0, -0.22, 0.76), rx=0.1), puff=0.0)
    for sx in (-1, 1):
        p = M @ Vector((sx * 0.2, -0.21, 0))
        cyl("walnut", p.x, p.y, z0 + 0.42, z0 + 0.6, 0.012, 0.012, 8)

def book(x, y, z, w, d, h, rz, colour):
    rbox("props", (w, d, h), 0.004, xform((x, y, z + h / 2), rz), colour=colour, inner=1)

def books(x, y, z, rz, cols, seed=0):
    rng = random.Random(seed)
    for c in cols:
        w, d, h = rng.uniform(0.2, 0.3), rng.uniform(0.15, 0.22), rng.uniform(0.025, 0.05)
        book(x, y, z, w, d, h, rz + rng.uniform(-0.12, 0.12), c)
        z += h

def bowl(x, y, z, r, colour, mat="props_gloss"):
    lathe(mat, [(0.0, 0.0), (r * 0.45, 0.0), (r * 0.5, 0.005), (r * 0.85, r * 0.3), (r, r * 0.55), (r * 0.96, r * 0.56),
                (r * 0.8, r * 0.33), (r * 0.4, r * 0.06), (0.0, r * 0.05)], xform((x, y, z)), colour=colour)

def vase(x, y, z, h, r, colour, mat="props_gloss"):
    lathe(mat, [(0.0, 0.0), (r * 0.7, 0.0), (r, h * 0.25), (r * 0.95, h * 0.55), (r * 0.45, h * 0.85), (r * 0.5, h),
                (r * 0.42, h * 0.98), (r * 0.36, h * 0.85), (0.0, h * 0.8)], xform((x, y, z)), colour=colour)

def fruit(x, y, z, r, colour):
    prof = [(r * math.sin(math.pi * k / 8), z - r * math.cos(math.pi * k / 8)) for k in range(9)]
    lathe("props", [(pr, pz - z) for pr, pz in prof], xform((x, y, z + r)), seg=12, colour=colour)

def plate(x, y, z, r=0.14):
    lathe("props_gloss", [(0.0, 0.0), (r * 0.6, 0.0), (r * 0.65, 0.006), (r, 0.016), (r * 0.97, 0.019),
                          (r * 0.6, 0.009), (0.0, 0.009)], xform((x, y, z)), seg=32, colour=WHITE)

def sofa_at(level, *a, **k):
    global F1
    keep = F1; F1 = level; sofa(*a, **k); F1 = keep

sofa(-19.2, -12.4, -4.2, -3.2, "+y")
sofa(-19.2, -12.4, 3.2, 4.2, "-y")
sofa(-12.0, -11.0, -2.8, 2.8, "-x")
for (cx, cy) in ((-15.8, 0.0),):
    box("marble_dark", cx - 1.4, cx + 1.4, cy - 0.7, cy + 0.7, F1 + 0.32, F1 + 0.42)
    box("walnut", cx - 1.1, cx + 1.1, cy - 0.45, cy + 0.45, F1, F1 + 0.32)
    sphere("gold", (cx - 0.6, cy, F1 + 0.55), 0.13, 16, 10)
    cyl("marble_white", cx + 0.5, cy + 0.1, F1 + 0.42, F1 + 0.6, 0.18, 0.18, 24)
# coffee-table styling: a stack of books, a low bowl, a small vase
books(-16.6, 0.15, F1 + 0.42, 0.3, [NAVY, CREAM, TERRACOTTA], 1)
bowl(-15.1, -0.2, F1 + 0.42, 0.2, CELADON)
vase(-14.6, 0.35, F1 + 0.42, 0.28, 0.07, BLACK)
books(-11.5, -2.2, F1 + 0.46, 1.4, [SLATE, PAGES], 2)       # on the sofa's end
# lounge chairs facing the garden
for x in (-8.2, -6.8):
    sofa(x - 0.45, x + 0.45, 5.1, 6.05, "+y", mat="fabric_sand", pillows=(OCHRE,) if x < -7 else (), legs=True)
# indoor olive trees in marble planters
import random
TRNG = random.Random(5)
def branch(p0, p1, r0, r1, n=7):
    d = Vector(p1) - Vector(p0)
    mid = (Vector(p0) + Vector(p1)) / 2
    Mx = Matrix.Translation(mid) @ d.to_track_quat('Z', 'Y').to_matrix().to_4x4()
    L = d.length
    cyl("bark", 0, 0, -L / 2, L / 2, r0, r1, n, True, False, Mx)

def leafy_tree(x, y, z0, h, R, mat="leaves_broad", cards=260, csize=0.7, trunk_r=0.12, squash=0.8):
    """Trunk and limbs carrying a crown of separate leaf clumps (sky shows between them, as in a real
    tree), each clump a shell of small leaf cards whose normals point out from the clump."""
    top = z0 + h * 0.42
    branch((x, y, z0 - 0.05), (x, y, top), trunk_r, trunk_r * 0.7)
    cz = z0 + h * 0.64
    crown = (x, y, cz)
    K = max(5, min(12, cards // 30))
    clumps = []
    for k in range(K):
        if k == K - 1:                                   # one clump crowning the top
            a, rr, dz = TRNG.uniform(0, 2 * math.pi), R * 0.12, R * squash * 0.55
        else:
            a = k * 2 * math.pi / (K - 1) + TRNG.uniform(-0.35, 0.35)
            rr = R * TRNG.uniform(0.42, 0.62); dz = TRNG.uniform(-0.35, 0.35) * R * squash
        c = (x + rr * math.cos(a), y + rr * math.sin(a), cz + dz)
        rc = R * TRNG.uniform(0.4, 0.56)
        clumps.append((c, rc))
        branch((x, y, top - 0.1), (c[0], c[1], c[2] - rc * 0.3), trunk_r * 0.55, trunk_r * 0.18, 6)
    per = cards // K
    for c, rc in clumps:
        for i in range(per):
            th = TRNG.uniform(0, 2 * math.pi); ph = math.acos(TRNG.uniform(-0.6, 1.0))
            rr = rc * TRNG.uniform(0.55, 1.0) ** 0.5
            p = (c[0] + rr * math.sin(ph) * math.cos(th), c[1] + rr * math.sin(ph) * math.sin(th),
                 c[2] + rr * squash * math.cos(ph))
            card(mat, p, csize * TRNG.uniform(0.8, 1.2), th + math.pi / 2 + TRNG.uniform(-0.6, 0.6),
                 TRNG.uniform(-0.9, 0.9), TRNG.uniform(-0.4, 0.4), centre=c, crown=crown)

def olive(x, y, z0, h=2.6, s=1.0, mat="leaves_olive", planter=True):
    if planter:
        cyl("marble_white", x, y, z0, z0 + 0.7 * s, 0.45 * s, 0.4 * s, 24)
        box("bark", x - 0.38 * s, x + 0.38 * s, y - 0.38 * s, y + 0.38 * s, z0 + 0.66 * s, z0 + 0.69 * s)
        z0 += 0.7 * s
    leafy_tree(x, y, z0, h * 1.25, 0.75 * s, mat, int(300 + 180 * s), 0.42 * max(1.0, s * 0.7), 0.05 * s)
olive(-21.0, -6.8, F1); olive(-6.2, -6.8, F1); olive(21.0, 6.8, F1)

# --- KITCHEN + DINING (east wing) --------------------------------------------
# full-height walnut cabinetry wall with marble backsplash
box("walnut", HX - 0.7, HX, -7.6, 6.0, F1, C1 - 0.4)
box("marble_white", HX - 0.75, HX - 0.7, -6.4, 0.0, F1 + 0.95, F1 + 1.9)
box("marble_white", HX - 1.35, HX - 0.7, -6.4, 0.0, F1 + 0.88, F1 + 0.95)
box("walnut", HX - 1.3, HX - 0.7, -6.4, 0.0, F1, F1 + 0.88)
# waterfall marble island
box("marble_white", 15.0, 20.2, -3.9, -2.5, F1 + 0.88, F1 + 0.96)
box("marble_white", 15.0, 15.08, -3.9, -2.5, F1, F1 + 0.88)
box("marble_white", 20.12, 20.2, -3.9, -2.5, F1, F1 + 0.88)
box("walnut", 15.1, 20.1, -3.8, -2.9, F1, F1 + 0.88)
for x in (15.9, 17.1, 18.3, 19.5):   # bar stools
    cyl("gold", x, -4.3, F1, F1 + 0.65, 0.03, 0.03, 8)
    cyl("gold", x, -4.3, F1, F1 + 0.02, 0.22, 0.22, 16)
    lathe("fabric_cream", [(0.0, 0.0), (0.2, 0.0), (0.22, 0.02), (0.225, 0.06), (0.21, 0.09), (0.15, 0.105), (0.0, 0.11)],
          xform((x, -4.3, F1 + 0.65)), seg=24)
# dining table for ten
box("marble_white", 11.3, 15.7, 2.3, 3.7, F1 + 0.72, F1 + 0.78)
box("marble_dark", 11.8, 12.4, 2.6, 3.4, F1, F1 + 0.72)
box("marble_dark", 14.6, 15.2, 2.6, 3.4, F1, F1 + 0.72)
for i in range(4):
    x = 11.9 + i * 1.2
    chair(x, 1.75, 0.0); chair(x, 4.25, math.pi)
    plate(x, 2.62, F1 + 0.78); plate(x, 3.38, F1 + 0.78)
chair(10.75, 3.0, -math.pi / 2); chair(16.25, 3.0, math.pi / 2)
plate(11.55, 3.0, F1 + 0.78); plate(15.45, 3.0, F1 + 0.78)
vase(13.5, 3.0, F1 + 0.78, 0.42, 0.1, WHITE)
bowl(12.7, 3.05, F1 + 0.78, 0.16, SAND, mat="props")
# kitchen island: fruit bowl, cutting board, a vase and stacked cookbooks
bowl(16.4, -3.2, F1 + 0.96, 0.22, WHITE)
for k, c in enumerate((LEMON, APPLE, ORANGE, LEMON, APPLE)):
    a_ = k * 1.3
    fruit(16.4 + 0.1 * math.cos(a_), -3.2 + 0.1 * math.sin(a_), F1 + 0.96 + 0.04 + 0.03 * (k > 2), 0.04, c)
obox("walnut", (0.45, 0.3, 0.025), xform((18.2, -3.15, F1 + 0.9725), 0.2))
vase(19.6, -3.3, F1 + 0.96, 0.3, 0.06, SAGE)
books(21.0, -5.8, F1 + 0.95, 1.57, [RED, CREAM, OLIVE], 3)
# foyer console against the east wall
box("walnut", 4.4, 4.97, -6.5, -3.5, F1 + 0.7, F1 + 0.85)
box("gold", 4.5, 4.55, -6.4, -6.35, F1, F1 + 0.7); box("gold", 4.5, 4.55, -3.65, -3.6, F1, F1 + 0.7)
box("art", 4.95, 4.96, -6.2, -3.8, F1 + 1.4, F1 + 3.2)
cyl("marble_dark", 4.7, -5.6, F1 + 0.85, F1 + 1.3, 0.12, 0.16, 20)

# --- UPPER FLOOR: bedrooms --------------------------------------------------
def bed(cx, cy, seed=0):
    box("walnut", cx - 1.2, cx + 1.2, cy - 1.15, cy + 1.15, F2, F2 + 0.28)
    rbox("fabric_cream", (2.2, 2.15, 0.26), 0.05, xform((cx, cy - 0.03, F2 + 0.41)))                   # mattress
    duvet("fabric_cream", cx - 1.1, cx + 1.1, cy - 0.55, cy + 1.12, F2 + 0.54, 0.3, seed)
    rbox("fabric_sand", (2.3, 0.6, 0.05), 0.02, xform((cx, cy + 0.78, F2 + 0.6)), puff=0.4)          # throw
    cushion("fabric_sand", (3.0, 0.14, 1.0), xform((cx, cy - 1.26, F2 + 0.75)), puff=0.08)         # headboard
    for s_ in (-1, 1):
        pillow("fabric_cream", 0.75, 0.5, 0.16, xform((cx + s_ * 0.5, cy - 0.85, F2 + 0.72), rx=1.15))
        pillow("props", 0.5, 0.5, 0.14, xform((cx + s_ * 0.32, cy - 0.62, F2 + 0.75), rz=s_ * 0.1, rx=1.2), SAGE if s_ < 0 else OCHRE)
        box("walnut", cx + s_ * 1.9 - 0.3, cx + s_ * 1.9 + 0.3, cy - 1.15, cy - 0.65, F2, F2 + 0.5)
        sphere("crystal", (cx + s_ * 1.9, cy - 0.9, F2 + 0.65), 0.12, 12, 8)
    books(cx + 1.85, cy - 0.85, F2 + 0.5, 0.2, [LINEN, SLATE], seed + 4)
    box("fabric_grey", cx - 2.2, cx + 2.2, cy - 0.6, cy + 2.6, F2 + 0.005, F2 + 0.02)
bed(-17.5, -4.6, 1); bed(17.5, -4.6, 2); bed(-9.0, -4.6, 3); bed(9.0, -4.6, 4)
for x in (-17.5, 17.5):
    for sx in (-1, 1):
        sofa_at(F2, x + sx * 1.2 - 0.5, x + sx * 1.2 + 0.5, 3.75, 4.65, "+y", mat="fabric_sand", pillows=(), legs=True)
    cyl("marble_dark", x, 4.2, F2, F2 + 0.45, 0.35, 0.35, 24)

# --- BALCONY furniture --------------------------------------------------------
def lounger(x, y, z, rz=0.0, recline=True, towel=None):
    M = xform((x, y, z), rz)
    obox("teak", (0.8, 2.0, 0.06), M @ xform((0, 0, 0.31)))
    for k in range(9):                                   # slatted frame sides and cross rails
        obox("teak", (0.8, 0.05, 0.03), M @ xform((0, -0.9 + k * 0.225, 0.265)))
    for (dx, dy) in ((-0.33, -0.85), (0.33, -0.85), (-0.33, 0.85), (0.33, 0.85)):
        obox("teak", (0.06, 0.06, 0.28), M @ xform((dx, dy, 0.14)))
    cushion("fabric_cream", (0.74, 1.3, 0.09), M @ xform((0, 0.3, 0.385)), puff=0.3)
    if recline:
        cushion("fabric_cream", (0.74, 0.75, 0.09), M @ xform((0, -0.62, 0.58), rx=math.radians(-40)), puff=0.3)
    if towel == "folded":
        rbox("props", (0.42, 0.32, 0.05), 0.015, M @ xform((0.05, 0.62, 0.455), rz=0.12), puff=0.2, colour=LINEN)
        rbox("props", (0.42, 0.32, 0.02), 0.008, M @ xform((0.05, 0.62, 0.49), rz=0.12), colour=STRIPE)
    elif towel == "rolled":
        lathe("props", [(0.0, -0.26), (0.06, -0.26), (0.075, -0.25), (0.075, 0.25), (0.06, 0.26), (0.0, 0.26)],
              M @ xform((0, -0.35, 0.72), ry=math.pi / 2, rx=math.radians(-40)), seg=16, colour=LINEN)

for x in (-14.0, -12.6):
    lounger(x, 10.0, F2, math.pi)
cyl("teak", -13.3, 10.0, F2, F2 + 0.5, 0.25, 0.25, 16)
# balcony dining for four
cyl("marble_white", 12.0, 10.0, F2 + 0.7, F2 + 0.75, 0.6, 0.6, 32)
cyl("gold", 12.0, 10.0, F2, F2 + 0.7, 0.05, 0.05, 8)
for k in range(4):
    a = k * math.pi / 2 + 0.4
    chair(12 + 0.95 * math.cos(a), 10 + 0.95 * math.sin(a), a - math.pi / 2, z0=F2)
olive(-16.2, 11.2, F2, 2.0, 0.8); olive(16.2, 11.2, F2, 2.0, 0.8)
# (no centre olives: they would block the view from the balcony door)

# ----------------------------------------------------------------------------
# POOL TERRACE
# ----------------------------------------------------------------------------
for i, x in enumerate((-12.0, -9.6, -7.2, -3.0, -0.6, 1.8)):
    lounger(x, 13.0, F1, 0.0, towel=("folded", "rolled", None)[i % 3])
for x in (-4.8, 4.0):                      # market umbrellas
    cyl("metal_black", x, 13.4, F1, F1 + 2.6, 0.03, 0.03, 8)
    cyl("fabric_cream", x, 13.4, F1 + 2.2, F1 + 2.75, 1.6, 0.05, 16, smooth=False, caps=False)
    cyl("fabric_cream", x, 13.4, F1 + 2.75, F1 + 2.2, 0.05, 1.6, 16, smooth=False, caps=False)
    cyl("marble_dark", x, 13.4, F1, F1 + 0.12, 0.35, 0.35, 16)
# side tables
for x in (-10.8, -1.8):
    cyl("marble_white", x, 13.2, F1, F1 + 0.45, 0.22, 0.22, 16)
    for k, c in enumerate((LINEN, STRIPE, LINEN)):
        rbox("props", (0.3, 0.22, 0.045), 0.015, xform((x, 13.2, F1 + 0.475 + k * 0.045), rz=0.1 * k), puff=0.15, colour=c)

# outdoor lounge with fire table on teak deck
cyl("marble_dark", -20.3, 29.5, F1 + 0.05, F1 + 0.45, 1.1, 1.1, 40)
box("fire", -20.9, -19.7, 29.35, 29.65, F1 + 0.45, F1 + 0.55)
light((-20.3, 29.5, F1 + 1.0), (1.0, 0.5, 0.2), 6, 8, "firepit")
F1_save = F1
sofa_at(F1 + 0.05, -23.5, -17.1, 26.2, 27.2, "+y", mat="fabric_sand", pillows=(STRIPE, LINEN, NAVY))
sofa_at(F1 + 0.05, -23.5, -17.1, 31.8, 32.8, "-y", mat="fabric_sand", pillows=(LINEN, STRIPE))
sofa_at(F1 + 0.05, -25.4, -24.4, 27.4, 31.6, "+x", mat="fabric_sand", pillows=(NAVY,))

# cabana / pool house (east)
CX0, CX1, CY0, CY1 = 15.0, 25.0, 26.0, 33.0
box("marble_white", CX0, CX1, CY1 - 0.4, CY1, F1, F1 + 3.6)
box("marble_white", CX0, CX0 + 0.4, CY0 + 1.5, CY1, F1, F1 + 3.6)
box("marble_white", CX1 - 0.4, CX1, CY0 + 1.5, CY1, F1, F1 + 3.6)
box("marble_white", CX0 - 0.8, CX1 + 0.8, CY0 - 0.6, CY1 + 0.4, F1 + 3.6, F1 + 4.0)
box("marble_dark", CX0 + 0.4, CX1 - 0.4, CY1 - 0.42, CY1 - 0.4, F1, F1 + 3.6)
# bar counter + stools inside cabana
box("marble_white", CX0 + 1.0, CX0 + 6.0, CY1 - 1.6, CY1 - 0.9, F1 + 1.0, F1 + 1.08)
box("walnut", CX0 + 1.05, CX0 + 5.95, CY1 - 1.55, CY1 - 0.95, F1, F1 + 1.0)
for x in (CX0 + 1.8, CX0 + 3.4, CX0 + 5.0):
    pendant_globe(x, CY1 - 1.25, F1 + 3.6, 1.0, 0.18)
light((CX0 + 3.4, CY1 - 1.5, F1 + 2.2), (1.0, 0.85, 0.62), 8, 9, "cabana")
# daybed
box("teak", CX0 + 6.6, CX1 - 0.8, CY0 + 2.0, CY1 - 0.9, F1, F1 + 0.35)
cushion("fabric_cream", (CX1 - CX0 - 7.6, CY1 - CY0 - 3.1, 0.22), xform(((CX0 + 6.7 + CX1 - 0.9) / 2, (CY0 + 2.1 + CY1 - 1.0) / 2, F1 + 0.46)), puff=0.1)
for k, c in enumerate((SLATE, SAND, OCHRE)):
    pillow("props", 0.55, 0.55, 0.16, xform((CX0 + 7.6 + k * 0.7, CY1 - 1.25, F1 + 0.78), rz=0.1 * (k - 1), rx=math.pi / 2 + 0.3), c)

# low hedges framing the terrace edge (gap at the steps)
for (a, b) in ((-26, -7.4), (7.4, 26)):
    hedge(a, b, 33.2, 34.0, F1, F1 + 0.9)
for x in (-26.0, 25.2):
    hedge(x, x + 0.8, 10.0, 33.2, F1, F1 + 0.9)
# topiary spheres in planters along the pool
for x in (-16.5, 12.5):
    for y in (12.5, 27.5):
        cyl("marble_white", x, y, F1, F1 + 0.6, 0.5, 0.42, 24)
        sphere("hedge", (x, y, F1 + 1.2), 0.65, 32, 20)
        topiary_fringe((x, y, F1 + 1.2), 0.65, 70)

# ----------------------------------------------------------------------------
# GARDENS
# ----------------------------------------------------------------------------
def fountain(cx, cy, R=4.0):
    cyl("marble_white", cx, cy, G0, G0 + 0.6, R + 0.35, R + 0.35, 64)
    cyl("water", cx, cy, G0, G0 + 0.52, R, R, 64, caps=True)
    cyl("marble_white", cx, cy, G0, G0 + 1.6, 0.45, 0.3, 24)
    cyl("marble_white", cx, cy, G0 + 1.6, G0 + 1.8, 1.6, 1.4, 40)
    cyl("water", cx, cy, G0 + 1.8, G0 + 1.78, 1.35, 1.35, 40)
    cyl("marble_white", cx, cy, G0 + 1.8, G0 + 2.8, 0.22, 0.16, 20)
    cyl("marble_white", cx, cy, G0 + 2.8, G0 + 2.95, 0.8, 0.7, 32)
    sphere("marble_white", (cx, cy, G0 + 3.2), 0.25, 16, 10)

fountain(*FOUNT_BACK, 4.2)
fountain(*FOUNT_FRONT, 4.5)
# formal boxwood parterre around the back fountain
for sx in (-1, 1):
    for sy in (-1, 1):
        xa, xb = sorted((sx * 2.2, sx * 22.0))
        ya, yb = sorted((FOUNT_BACK[1] + sy * 2.2, FOUNT_BACK[1] + sy * 15.0))
        hedge(xa, xb, ya, ya + 0.5, G0, G0 + 0.75)
        hedge(xa, xb, yb - 0.5, yb, G0, G0 + 0.75)
        hedge(xa, xa + 0.5, ya, yb, G0, G0 + 0.75)
        hedge(xb - 0.5, xb, ya, yb, G0, G0 + 0.75)
        # inner knot: concentric smaller frame + topiary cone
        mx, my = (xa + xb) / 2, (ya + yb) / 2
        hedge(mx - 5, mx + 5, my - 0.25, my + 0.25, G0, G0 + 0.6)
        hedge(mx - 0.25, mx + 0.25, my - 4, my + 4, G0, G0 + 0.6)
        cyl("hedge", mx, my, G0, G0 + 2.4, 0.7, 0.0, 32)
        topiary_fringe((mx, my, G0), 0.7, 90, cone_h=2.4)
# tall perimeter hedge walls enclosing the estate
HW = 44.0
hedge(-HW - 1.2, -HW, -42.0, 74.0, G0, G0 + 3.0)
hedge(HW, HW + 1.2, -42.0, 74.0, G0, G0 + 3.0)
hedge(-HW, HW, 72.8, 74.0, G0, G0 + 3.0)
hedge(-HW, -5.0, -42.0, -40.8, G0, G0 + 3.0)
hedge(5.0, HW, -42.0, -40.8, G0, G0 + 3.0)
# gate piers in marble at the driveway
for x in (-5.4, 4.6):
    box("marble_white", x, x + 0.8, -42.2, -40.6, G0, G0 + 3.6)
    sphere("gold", (x + 0.4, -41.4, G0 + 3.9), 0.25, 16, 10)
# lawn edging: alpha-card grass tufts where the lawn meets paths, drive and hedges near the camera stops
GRNG = random.Random(21)
def tuft(x, y, s=1.0):
    size = GRNG.uniform(0.22, 0.42) * s
    yaw = GRNG.uniform(0, math.pi)
    for k in range(2):                                 # two crossed cards
        card("grass_tufts", (x, y, G0 + size * 0.12), size, yaw + k * math.pi / 2, GRNG.uniform(-0.15, 0.15))

def edge(x0, y0, x1, y1, step=0.2, off=0.12):
    L = math.hypot(x1 - x0, y1 - y0); n = int(L / step)
    nx, ny = -(y1 - y0) / L, (x1 - x0) / L
    for i in range(n):
        t = (i + GRNG.random()) / n
        o = off + GRNG.uniform(0, 0.25)
        tuft(x0 + (x1 - x0) * t + nx * o, y0 + (y1 - y0) * t + ny * o)

# edge() puts tufts on the left of the direction of travel, so each edge runs with the lawn on its left
for sgn in (-1, 1):
    edge(sgn * 1.6, FOUNT_BACK[1] - 1.6, sgn * 1.6, 36.0) if sgn > 0 else edge(sgn * 1.6, 36.0, sgn * 1.6, FOUNT_BACK[1] - 1.6)
    edge(sgn * 1.6, 72.0, sgn * 1.6, FOUNT_BACK[1] + 1.6) if sgn > 0 else edge(sgn * 1.6, FOUNT_BACK[1] + 1.6, sgn * 1.6, 72.0)
for (xa, xb) in ((-24.0, -1.6), (1.6, 24.0)):
    edge(xb, FOUNT_BACK[1] - 1.6, xa, FOUNT_BACK[1] - 1.6)
    edge(xa, FOUNT_BACK[1] + 1.6, xb, FOUNT_BACK[1] + 1.6)
edge(3.6, -36.0, 3.6, -90.0); edge(-3.6, -90.0, -3.6, -36.0)      # the drive (Arrival)
edge(-4.4, -36.6, -15.0, -36.6); edge(15.0, -36.6, 4.4, -36.6)    # outer foot of the motor-court hedges
edge(-7.0, 35.8, 7.0, 35.8, off=0.05)                              # foot of the terrace steps
for k in range(260):                                               # scattered clumps round the fountain
    a = GRNG.uniform(0, 2 * math.pi); r = GRNG.uniform(4.75, 5.4)
    tuft(FOUNT_BACK[0] + r * math.cos(a), FOUNT_BACK[1] + r * math.sin(a), 0.8)

# parterre planting: low flowering perennials filling the beds between the box hedges
FRNG = random.Random(33)
for sx in (-1, 1):
    for sy in (-1, 1):
        xa, xb = sorted((sx * 2.2, sx * 22.0)); ya, yb = sorted((FOUNT_BACK[1] + sy * 2.2, FOUNT_BACK[1] + sy * 15.0))
        mx, my = (xa + xb) / 2, (ya + yb) / 2
        for k in range(1500):
            x = FRNG.uniform(xa + 0.8, xb - 0.8); y = FRNG.uniform(ya + 0.8, yb - 0.8)
            if abs(y - my) < 0.6 and abs(x - mx) < 5.3: continue      # inner hedge cross
            if abs(x - mx) < 0.6 and abs(y - my) < 4.3: continue
            if math.hypot(x - mx, y - my) < 1.1: continue             # topiary cone
            size = FRNG.uniform(0.28, 0.45); yaw = FRNG.uniform(0, math.pi)
            for j in range(2):
                card("flower_cards", (x, y, G0 + size * 0.12), size, yaw + j * math.pi / 2, FRNG.uniform(-0.1, 0.1))

# avenue of Italian cypress along both sides of the rear lawn + front court
def cypress(x, y, h=7.0, r=0.8):
    """Italian cypress: short trunk and a dense flame of upward fronds, slightly irregular in outline,
    with normals pointing out from the axis so it shades as one rounded column."""
    cyl("bark", x, y, G0 - 0.05, G0 + 0.7, 0.12, 0.09, 8)
    n = int(480 * h / 7.0)
    ph1, ph2 = TRNG.uniform(0, 6.3), TRNG.uniform(0, 6.3)
    for i in range(n):
        t = TRNG.uniform(0.03, 1.0)
        a = TRNG.uniform(0, 2 * math.pi)
        bulge = 1 + 0.12 * math.sin(t * 9 + ph1 + a) + 0.07 * math.sin(t * 23 + ph2 - 2 * a)
        prof = r * (math.sin(math.pi * min(1.0, t * 1.05)) ** 0.55) * (1.0 - 0.35 * t) * bulge
        rr = prof * TRNG.uniform(0.55, 1.0) ** 0.6
        z = G0 + 0.3 + t * (h - 0.9)
        p = (x + rr * math.cos(a), y + rr * math.sin(a), z)
        card("leaves_cypress", p, TRNG.uniform(0.55, 0.8), a + math.pi / 2 + TRNG.uniform(-0.5, 0.5),
             TRNG.uniform(-0.2, 0.2), centre=(x, y, z - 0.15), crown=(x, y, G0 + h * 0.45), mix=0.8)
for y in range(38, 71, 6):
    cypress(-30.0, y); cypress(30.0, y)
for y in (-38, -32, -26, -20, -14):
    cypress(-18.5, y, 6.5); cypress(18.5, y, 6.5)
cypress(-7.6, -11.6, 6.0, 0.6); cypress(7.6, -11.6, 6.0, 0.6)
# low hedges lining the motor court
hedge(-15.0, -4.4, -36.6, -36.0, G0, G0 + 0.8)
hedge(4.4, 15.0, -36.6, -36.0, G0, G0 + 0.8)
hedge(-15.6, -15.0, -36.6, -11.0, G0, G0 + 0.8)
hedge(15.0, 15.6, -36.6, -11.0, G0, G0 + 0.8)
# front lawn planting beds with olive trees
for x in (-20.0, 20.0):
    olive(x, -16.0, G0, 4.0, 1.4, planter=False)
olive(-24.5, 20.0, G0, 4.5, 1.6, planter=False)
olive(26.5, 37.5, G0, 5.0, 1.8, planter=False)
olive(-27.5, 38.5, G0, 5.0, 1.8, planter=False)
# driveway bollard lights
for y in range(-130, -40, 10):
    for x in (-4.4, 4.4):
        cyl("metal_black", x, y, G0, G0 + 0.8, 0.09, 0.09, 12)
        cyl("led", x, y, G0 + 0.6, G0 + 0.75, 0.095, 0.095, 12)
# garden lamp posts around the parterre
for (x, y) in ((-3.5, 37.5), (3.5, 37.5), (-3.5, 70.0), (3.5, 70.0)):
    cyl("metal_black", x, y, G0, G0 + 2.8, 0.05, 0.05, 8)
    sphere("crystal", (x, y, G0 + 2.95), 0.18, 12, 8)

# woodland belt outside the hedges for a sense of place
random.seed(11)
for k in range(150):
    a = random.uniform(0, 2 * math.pi)
    rr = random.uniform(62, 110)
    x, y = rr * math.cos(a), 16 + rr * 1.05 * math.sin(a)
    if abs(x) < 26 and y < -40:
        continue
    h = random.uniform(9, 16); s = random.uniform(3.0, 5.0)
    leafy_tree(x, y, ground_z(x, y), h, s, "leaves_broad" if k % 4 else "leaves_olive", 400, 1.9, 0.28, 0.85)

# ----------------------------------------------------------------------------
# Emit meshes (one object per material) with world-projected UVs
# ----------------------------------------------------------------------------
def make_material(name, spec):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = spec.get("rough", 0.5)
    b.inputs["Metallic"].default_value = spec.get("metal", 0.0)
    uvn = nt.nodes.new("ShaderNodeUVMap"); uvn.uv_map = "UVMap"
    if "tex" in spec:
        img = bpy.data.images.load(os.path.join(TEX, spec["tex"]))
        t = nt.nodes.new("ShaderNodeTexImage"); t.image = img
        nt.links.new(uvn.outputs["UV"], t.inputs["Vector"])
        nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
        if spec.get("cards"):
            nt.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
    else:
        b.inputs["Base Color"].default_value = (*spec["col"], 1)
    if "normal" in spec:
        img = bpy.data.images.load(os.path.join(TEX, spec["normal"]))
        img.colorspace_settings.name = "Non-Color"
        t = nt.nodes.new("ShaderNodeTexImage"); t.image = img
        nm = nt.nodes.new("ShaderNodeNormalMap"); nm.uv_map = "UVMap"; nm.inputs["Strength"].default_value = 0.8
        nt.links.new(uvn.outputs["UV"], t.inputs["Vector"])
        nt.links.new(t.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], b.inputs["Normal"])
    if "emit" in spec:
        b.inputs["Emission Color"].default_value = (*spec["emit"], 1)
        b.inputs["Emission Strength"].default_value = spec.get("strength", 5.0)
    if "alpha" in spec:
        b.inputs["Alpha"].default_value = spec["alpha"]
        try:
            m.surface_render_method = "BLENDED"
        except Exception:
            pass
    return m

# rounded edges (width m, segments) and which meshes get baked lightmaps
BEVEL = {"marble_white": (0.012, 2), "marble_dark": (0.01, 2), "plaster": (0.006, 1), "travertine": (0.01, 2),
         "walnut": (0.008, 2), "teak": (0.006, 1),               # (hedges are built rounded)
         "fabric_grey": (0.006, 1),  "pool_tile": (0.01, 1), "art": (0.005, 1),
         "metal_black": (0.004, 1)}
LIGHTMAPPED = {"marble_white", "grass", "hedge", "plaster", "marble_floor", "marble_dark", "travertine", "paving",
               "teak", "walnut", "pool_tile", "fabric_grey", "art", "grass_far",
               "metal_black"}
LIGHTMAPPED |= {k for k, v in MATS.items() if v.get("lm")}
NO_OCCLUDE = {k for k, v in MATS.items() if v.get("cards") or "alpha" in v or v.get("transmission")}
NO_OCCLUDE |= {"terrain", "far_trees"}       # far away and open to the sky: nothing to cull, keep the BVH small

# Lightmap texel density (metres per texel). Interiors are seen from a few metres away, the grounds from
# further; grass_far is only ever seen from the aerial shots. MAX_RES caps one atlas; larger regions are
# split into more atlases.
DENSITY_IN, DENSITY_OUT, DENSITY_FAR = 0.007, 0.016, 0.25     # desktop-only showcase: sharp light
COARSE = {"grass": 2.0, "hedge": 1.6}      # soft, textured surfaces: their lighting needs fewer texels
MAX_RES = 4096
PACK_EFF = 0.55          # share of an atlas that smart project + pack actually fills
# Total texel budget across all atlases. It bounds both bake time (~0.21 us per texel-sample on a
# GTX 1660 SUPER, so 80 M texels x 48 samples is about 13 minutes) and download size. When the wanted
# densities exceed it, every density is scaled back by the same factor.
TEXEL_BUDGET = float(os.environ.get("LM_BUDGET_M", "130")) * 1e6   # ~25 min final bake

def is_indoor(c):
    if abs(c.x) < HX + W and -HY - W < c.y < HY + 0.05 and F1 - 0.05 < c.z < C2 + 0.01:
        return True
    return CX0 < c.x < CX1 and CY0 < c.y < CY1 and F1 - 0.05 < c.z < F1 + 3.6

def make_object(name, mat_name, g):
    spec = MATS[mat_name]
    me = bpy.data.meshes.new(name)
    me.from_pydata(g["v"], [], g["f"])
    me.update()
    custom = g["n"] and all(n is not None for n in g["n"])
    me.polygons.foreach_set("use_smooth", [True] * len(g["f"]) if custom else g["s"])
    if custom:
        me.normals_split_custom_set_from_vertices(g["n"])
    tile = spec.get("tile", 2.0)
    uv = me.uv_layers.new(name="UVMap")
    explicit = g["fuv"] if any(u is not None for u in g["fuv"]) else None
    if explicit:
        li = 0
        for p, fuv in zip(me.polygons, explicit):
            if fuv is not None:
                for k, l in enumerate(p.loop_indices):
                    uv.data[l].uv = fuv[k]
    for k, p in enumerate(me.polygons):
        if explicit and explicit[k] is not None:
            continue
        n = p.normal
        ax = max(range(3), key=lambda i: abs(n[i]))
        for li in p.loop_indices:
            co = me.vertices[me.loops[li].vertex_index].co
            if ax == 2:   u, v = co.x, co.y
            elif ax == 1: u, v = co.x, co.z
            else:         u, v = co.y, co.z
            uv.data[li].uv = (u / tile, v / tile)
    ob = bpy.data.objects.new(name, me)
    scene.collection.objects.link(ob)
    ob.data.materials.append(MATERIALS[mat_name])
    return ob

def apply_bevel(ob, w, seg):
    bpy.context.view_layer.objects.active = ob
    for o in scene.objects: o.select_set(o is ob)
    ob.data.polygons.foreach_set("use_smooth", [True] * len(ob.data.polygons))
    bv = ob.modifiers.new("bevel", "BEVEL")
    bv.width = w; bv.segments = seg; bv.limit_method = "ANGLE"; bv.angle_limit = math.radians(40)
    bv.harden_normals = True; bv.use_clamp_overlap = True
    bpy.ops.object.modifier_apply(modifier="bevel")

tlog("geometry generated")
MATERIALS = {k: make_material(k, v) for k, v in MATS.items() if GEO[k]["f"]}
objs = {}
for name, g in GEO.items():
    if g["f"]:
        objs[name] = make_object(name, name, g)
# (bevels are applied after hidden-face culling: culling the raw boxes is ~10x fewer faces, and a box
#  whose resting face was removed keeps a crisp, unbevelled foot with no groove under it)

# ---------------------------------------------------------------------------- hidden-face culling
# Faces nobody can see (box bottoms resting on other geometry, faces buried inside walls, anything facing
# down at or below the lawn) waste lightmap atlas space and download size. A face goes if every sample
# point just in front of it lies inside solid geometry: rays cast from it in all directions hit back faces.
from mathutils.bvhtree import BVHTree
import numpy as np

def scene_bvh():
    verts, polys = [], []
    for name, ob in objs.items():
        if name in NO_OCCLUDE:
            continue
        me = ob.data; base = len(verts)
        co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
        verts.extend(map(tuple, co.reshape(-1, 3)))
        polys.extend([base + i for i in p.vertices] for p in me.polygons)
    return BVHTree.FromPolygons(verts, polys, epsilon=0.0)

RAY_DIRS = [Vector(d).normalized() for d in ((1, .013, .007), (-1, -.011, .009), (.008, 1, .012), (-.012, -1, -.006),
                                              (.009, -.007, 1), (-.006, .011, -1), (1, 1, 1), (-1, 1, -1))]

def inside(bvh, p, n):
    # the ray along the face normal is the one most likely to escape: try it first
    loc, nrm, idx, dist = bvh.ray_cast(p, (n + Vector((0.011, 0.007, 0.013))).normalized(), 600.0)
    if loc is None or nrm.dot(n) <= 0.0:
        return False
    for d in RAY_DIRS:
        loc, nrm, idx, dist = bvh.ray_cast(p, d, 600.0)
        if loc is None or nrm.dot(d) <= 0.0:
            return False
    return True

def cull_hidden(bvh, ob):
    me = ob.data
    bm = bmesh.new(); bm.from_mesh(me)
    dead = []
    for f in bm.faces:
        n = f.normal
        if n.z < -0.7 and max(v.co.z for v in f.verts) <= G0 + 0.002:
            dead.append(f); continue
        c = f.calc_center_median()
        vs = f.verts if len(f.verts) <= 4 else [f.verts[i * len(f.verts) // 4] for i in range(4)]
        pts = [c] + [v.co.lerp(c, 0.2) for v in vs]
        if DARK and dark_key(ob.name, c, n) in DARK:
            dead.append(f); continue
        if all(inside(bvh, q + n * 0.003, n) for q in pts):
            dead.append(f)
    bmesh.ops.delete(bm, geom=dead, context="FACES")
    bm.to_mesh(me); bm.free(); me.update()
    return len(dead)

tlog("objects created")
bvh = scene_bvh()
tlog("bvh built")
# Faces a previous draft bake found completely unlit are sealed inside geometry (no light reaches them,
# so no camera can either); bake_lighting.py lists them in out/dark_faces.json.
DARK = set()        # (material, cell x, cell y, cell z, normal axis code) on a 3 cm grid
def dark_key(mat, c, n):
    return (mat, round(c[0] / 0.03), round(c[1] / 0.03), round(c[2] / 0.03),
            round(n[0] * 4), round(n[1] * 4), round(n[2] * 4))
_dj = os.path.join(OUT, "dark_faces.json")
if os.path.exists(_dj):
    for d in json.load(open(_dj)):
        DARK.add(dark_key(d["material"], d["c"], d["n"]))
    tlog("known sealed faces:", len(DARK))
culled = {}
for name, ob in objs.items():
    if name in NO_OCCLUDE or name in ("crystal",):
        continue
    culled[name] = cull_hidden(bvh, ob)
print("hidden faces removed:", {k: v for k, v in culled.items() if v}, "total", sum(culled.values()), flush=True)
for name, ob in objs.items():
    if name in BEVEL:
        apply_bevel(ob, *BEVEL[name])

# Upholstery is lit per vertex (bake_lighting.py VERTEX), not by lightmap: thousands of small rounded
# faces left each only a few lightmap texels, and their colours bled into blotches. Vertex lighting is
# smooth by construction; long edges are split first so soft shadows across a cushion still resolve.
VERTEX_LIT = ("fabric_cream", "fabric_sand")
for name in VERTEX_LIT:
    ob = objs.get(name)
    if ob is None:
        continue
    bm = bmesh.new(); bm.from_mesh(ob.data)
    for _ in range(4):
        long_e = [e for e in bm.edges if e.calc_length() > 0.24]
        if not long_e:
            break
        bmesh.ops.subdivide_edges(bm, edges=long_e, cuts=1, use_grid_fill=True)
    bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 4])
    bm.to_mesh(ob.data); bm.free()
    ob.data.polygons.foreach_set("use_smooth", [True] * len(ob.data.polygons))
    print(name, "vertices for vertex lighting:", len(ob.data.vertices), flush=True)

# ---------------------------------------------------------------------------- lightmap atlases
def split_object(ob, keep_region):
    """Copy ob, keeping only faces of keep_region ('in'/'out'); returns the new object (or None if empty)."""
    me = ob.data.copy(); me.name = ob.name + "_" + keep_region
    bm = bmesh.new(); bm.from_mesh(me)
    dead = [f for f in bm.faces if ("in" if is_indoor(f.calc_center_median()) else "out") != keep_region]
    bmesh.ops.delete(bm, geom=dead, context="FACES")
    bm.to_mesh(me); bm.free()
    if not me.polygons:
        bpy.data.meshes.remove(me); return None
    o2 = bpy.data.objects.new(me.name, me); scene.collection.objects.link(o2)
    return o2

def unwrap_lm(ob, res):
    me = ob.data
    lm = me.uv_layers.new(name="LM")
    me.uv_layers.active = lm
    bpy.context.view_layer.objects.active = ob
    for o in scene.objects: o.select_set(o is ob)
    bpy.ops.object.mode_set(mode="EDIT"); bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(60), island_margin=4.0 / res, area_weight=0.0, scale_to_bounds=False)
    bpy.ops.uv.pack_islands(margin_method="FRACTION", margin=6.0 / res, rotate=True, shape_method="AABB")
    bpy.ops.object.mode_set(mode="OBJECT")
    me.uv_layers.active = me.uv_layers["UVMap"]
    me.uv_layers["UVMap"].active_render = True

def area_split(ob):
    a = {"in": 0.0, "out": 0.0}
    for p in ob.data.polygons:
        a["in" if is_indoor(p.center) else "out"] += p.area
    return a

def pick_res(texels):
    need = math.sqrt(texels / PACK_EFF)
    r = 128
    while r < MAX_RES and r < need * 0.75:
        r *= 2
    return r

def plan_atlases(scale):
    """[(material, region or None, texels)] at the given density scale (1 = target densities)."""
    plan = []
    for name in sorted(LIGHTMAPPED):
        ob = objs.get(name)
        if ob is None or not ob.data.polygons:
            continue
        a = area_split(ob)
        far = name == "grass_far"
        k = scale * COARSE.get(name, 1.0)
        d_in, d_out = (DENSITY_FAR, DENSITY_FAR) if far else (DENSITY_IN * k, DENSITY_OUT * k)
        demand = a["in"] / d_in ** 2 + a["out"] / d_out ** 2
        if not far and a["in"] > 1 and a["out"] > 1 and demand / PACK_EFF > MAX_RES ** 2 * 0.25:
            plan += [(name, "out", a["out"] / d_out ** 2), (name, "in", a["in"] / d_in ** 2)]
        else:
            plan.append((name, None, demand))
    return plan

plan = plan_atlases(1.0)
res_of = {(n, r): pick_res(t) for n, r, t in plan}
# Over budget: halve the atlas that has the most texels for what its target density asks for, so the
# loss of detail is spread evenly instead of collapsing one big surface (the lawn) to mush.
while sum(v * v for v in res_of.values()) > TEXEL_BUDGET:
    key = max((k for k in res_of if res_of[k] > 256), key=lambda k: res_of[k] ** 2 / next(t for n, r, t in plan if (n, r) == k))
    res_of[key] //= 2
LIGHTMAP = {}          # object name -> atlas resolution
LM_INFO = {}
for name, region, tex in plan:
    if region == "in":
        continue                                   # handled together with its "out" half
    ob = objs[name]
    if region == "out":
        tex_in = next(t for n, r, t in plan if n == name and r == "in")
        o_in = split_object(ob, "in"); o_out = split_object(ob, "out")
        bpy.data.objects.remove(ob)
        o_out.name = name; o_out.data.name = name
        o_in.name = name + "_in"; o_in.data.name = name + "_in"
        objs[name] = o_out; objs[name + "_in"] = o_in
        parts = [(o_out, tex), (o_in, tex_in)]
    else:
        parts = [(ob, tex)]
    for o, t in parts:
        res = res_of[(name, "in" if o.name.endswith("_in") else ("out" if region == "out" else None))]
        unwrap_lm(o, res)
        LIGHTMAP[o.name] = res
        area = sum(p.area for p in o.data.polygons)
        LM_INFO[o.name] = dict(res=res, area_m2=round(area, 1),
                               cm_per_texel=round(math.sqrt(area / (res * res * PACK_EFF)) * 100, 2), material=name)
for k, v in sorted(LM_INFO.items(), key=lambda kv: -kv[1]["res"]):
    print(f"  lightmap {k:18s} {v['res']:5d}px  {v['area_m2']:8.1f} m2  ~{v['cm_per_texel']:.2f} cm/texel")
print("lightmap texels total: %.1f M" % (sum(r * r for r in LIGHTMAP.values()) / 1e6))
stats = {k: len(o.data.polygons) for k, o in objs.items()}
tlog("lightmap UVs done")

print("faces per material:", stats, "total:", sum(stats.values()))

bpy.ops.wm.save_as_mainfile(filepath=os.path.join(OUT, "mansion.blend"))
bpy.ops.export_scene.gltf(
    filepath=os.path.join(OUT, "mansion.glb"),
    export_format="GLB",
    export_image_format="AUTO",
    export_jpeg_quality=85,
    export_yup=True,
    export_apply=True,
    export_draco_mesh_compression_enable=False,
)

def glb_to_embedded_gltf(src, dst):
    """Rewrite a GLB as a single JSON glTF whose one buffer is a base64 data URI.
    Some static hosts do not serve .glb; a .json file loads the same way in three.js."""
    import struct, base64
    data = open(src, "rb").read()
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    assert magic == b"glTF"
    off, doc, binc = 12, None, b""
    while off < length:
        clen, ctype = struct.unpack_from("<I4s", data, off)
        chunk = data[off + 8: off + 8 + clen]
        if ctype == b"JSON": doc = json.loads(chunk)
        elif ctype == b"BIN\x00": binc = chunk
        off += 8 + clen
    doc["buffers"][0]["uri"] = "data:application/octet-stream;base64," + base64.b64encode(binc).decode()
    with open(dst, "w") as fh:
        json.dump(doc, fh, separators=(",", ":"))

glb_to_embedded_gltf(os.path.join(OUT, "mansion.glb"), os.path.join(SITE, "mansion.json"))
with open(os.path.join(SITE, "scene_meta.json"), "w") as fh:
    json.dump({"lights": LIGHTS, "units": "metres, Blender Z-up (convert to three: x, z, -y)"}, fh, indent=1)
with open(os.path.join(OUT, "lightmaps.json"), "w") as fh:
    json.dump(LM_INFO, fh, indent=1)
print("lights:", len(LIGHTS))
