"""Generate tileable material textures for the mansion (marble, travertine, wood, grass, hedge, tiles)."""
import numpy as np
from PIL import Image, ImageFilter
import os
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
