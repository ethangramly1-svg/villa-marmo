// Small procedural textures generated at load time (no download): water ripples, pool caustics,
// fabric weave and brushed-metal normal maps.
import * as THREE from 'three';

function dataTex(data, size, linear = true) {
  const t = new THREE.DataTexture(data, size, size);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.magFilter = THREE.LinearFilter;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.colorSpace = linear ? THREE.NoColorSpace : THREE.SRGBColorSpace;
  t.needsUpdate = true;
  return t;
}

// Normal map from a tileable height field h (Float32Array size*size).
function normalsFromHeight(h, size, k) {
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const dx = h[y * size + (x + 1) % size] - h[y * size + (x - 1 + size) % size];
    const dy = h[((y + 1) % size) * size + x] - h[((y - 1 + size) % size) * size + x];
    let nx = -dx * k, ny = -dy * k, nz = 1;
    const l = Math.hypot(nx, ny, nz); nx /= l; ny /= l; nz /= l;
    const o = (y * size + x) * 4;
    data[o] = (nx * 0.5 + 0.5) * 255; data[o + 1] = (ny * 0.5 + 0.5) * 255; data[o + 2] = (nz * 0.5 + 0.5) * 255; data[o + 3] = 255;
  }
  return data;
}

export function waterNormals(size = 256) {
  const h = new Float32Array(size * size);
  const waves = Array.from({ length: 18 }, (_, i) => ({
    kx: Math.round(Math.cos(i * 2.39) * (2 + i % 6)), ky: Math.round(Math.sin(i * 2.39) * (2 + i % 6)),
    a: 1 / (1 + i * 0.35), ph: i * 1.7 }));
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    let v = 0;
    for (const w of waves) v += w.a * Math.sin(2 * Math.PI * (w.kx * x + w.ky * y) / size + w.ph);
    h[y * size + x] = v;
  }
  return dataTex(normalsFromHeight(h, size, 0.35), size);
}

// R: caustic network (bright cell edges of a tileable Worley pattern); G: smooth value noise used
// for patchiness (wet stone, polish variation).
export function causticMap(size = 256, cells = 7) {
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const pts = Array.from({ length: cells * cells }, () => [rnd(), rnd()]);
  const g = Array.from({ length: 8 * 8 }, rnd);
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const u = x / size * cells, v = y / size * cells;
    const cx = Math.floor(u), cy = Math.floor(v);
    let f1 = 9, f2 = 9;
    for (let j = -1; j <= 1; j++) for (let i = -1; i <= 1; i++) {
      const gx = cx + i, gy = cy + j;
      const p = pts[((gy + cells) % cells) * cells + (gx + cells) % cells];
      const d = Math.hypot(gx + p[0] - u, gy + p[1] - v);
      if (d < f1) { f2 = f1; f1 = d; } else if (d < f2) f2 = d;
    }
    const edge = Math.exp(-(f2 - f1) * 9.0);                 // thin bright filaments
    // smooth tileable value noise (8x8 lattice)
    const nu = x / size * 8, nv = y / size * 8, ix = Math.floor(nu), iy = Math.floor(nv);
    const fx = nu - ix, fy = nv - iy, sx = fx * fx * (3 - 2 * fx), sy = fy * fy * (3 - 2 * fy);
    const at = (a, b) => g[((b % 8) * 8) + (a % 8)];
    const n = (at(ix, iy) * (1 - sx) + at(ix + 1, iy) * sx) * (1 - sy) + (at(ix, iy + 1) * (1 - sx) + at(ix + 1, iy + 1) * sx) * sy;
    const o = (y * size + x) * 4;
    data[o] = Math.min(255, edge * 255); data[o + 1] = n * 255; data[o + 2] = 0; data[o + 3] = 255;
  }
  return dataTex(data, size);
}

// Plain weave: alternating over/under threads.
export function weaveNormals(size = 64) {
  const h = new Float32Array(size * size), th = 8;
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const cx = Math.floor(x / th), cy = Math.floor(y / th);
    const fx = (x % th + 0.5) / th, fy = (y % th + 0.5) / th;
    const warpOver = (cx + cy) % 2 === 0;
    const a = Math.sin(Math.PI * fx), b = Math.sin(Math.PI * fy);
    h[y * size + x] = warpOver ? a * (0.6 + 0.4 * b) : b * (0.6 + 0.4 * a);
  }
  return dataTex(normalsFromHeight(h, size, 1.2), size);
}

// Brushed metal: fine streaks along U.
export function brushedNormals(size = 256) {
  let seed = 3;
  const rnd = () => (seed = (seed * 48271) % 2147483647) / 2147483647;
  const rows = Array.from({ length: size }, rnd);
  const h = new Float32Array(size * size);
  for (let y = 0; y < size; y++) {
    const r = rows[y] * 0.7 + rows[(y + 1) % size] * 0.3;
    for (let x = 0; x < size; x++) h[y * size + x] = r + 0.08 * Math.sin(x * 0.37 + y);
  }
  return dataTex(normalsFromHeight(h, size, 0.6), size);
}
