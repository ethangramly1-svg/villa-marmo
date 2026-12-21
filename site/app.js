// Villa Marmo — scroll-driven 3D tour.
// The model is built procedurally in Blender (../blender/build_mansion.py) and its lighting is
// baked with Cycles path tracing (../blender/bake_lighting.py): sun, sky bounce and chandeliers are
// stored in lightmaps, so the browser draws photographic light without realtime shadows.
// Coordinates below are written in Blender space (Z up, street toward -Y) and converted with B().
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import Lenis from './vendor/lenis/lenis.mjs';

{
const B = (x, y, z) => new THREE.Vector3(x, z, -y);
const phone = matchMedia('(max-width: 820px)').matches;
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

// ---------------------------------------------------------------- camera path
// c marks a chapter stop (one per <section>); the others are waypoints between chapters.
const KEYS = [
  { c: 1, p: [34, -62, 26],    t: [0, -2, 4] },       // Welcome: aerial over the estate
  {       p: [5, -75, 6],      t: [0, -20, 3] },
  { c: 1, p: [0, -56, 2.1],    t: [0, -14, 4] },      // Arrival: cypress drive
  {       p: [-1, -40, 2.2],   t: [-3, -10, 4] },
  { c: 1, p: [-11, -29, 2.6],  t: [0, -8, 5.5] },     // Facade
  {       p: [-2.8, -15.5, 1.9], t: [0, -6, 2.6] },
  {       p: [-0.6, -10.5, 2.0], t: [-0.3, 0, 2.6] },
  { c: 1, p: [-1.2, -7.0, 2.0],  t: [0.1, -1.8, 5.2] }, // Foyer: under the chandelier
  {       p: [-2.4, 3.0, 2.2],   t: [-5, 9, 2] },
  { c: 1, p: [-6.2, 6.4, 2.3],   t: [-19, -2, 1.6] },   // Living
  {       p: [1.0, 6.0, 2.3],    t: [10, 4, 2] },
  { c: 1, p: [7.8, 6.6, 2.4],    t: [17.5, -2.5, 1.4] }, // Kitchen + dining
  {       p: [2.4, -6.0, 2.3],   t: [-4, -6, 2.6] },
  {       p: [-4.1, -6.9, 2.4],  t: [-4.1, 0, 4.5] },
  {       p: [-4.1, -0.5, 5.0],  t: [-4, 6, 7] },
  { c: 1, p: [-3.2, 5.4, 6.9],   t: [1.0, -2, 7.4] },   // Stair / bridge, looking back at the chandelier
  {       p: [-0.2, 7.0, 6.9],   t: [0, 14, 6.5] },
  { c: 1, p: [3.5, 9.4, 7.0],    t: [-6, 26, 3.6] },    // Balcony
  {       p: [-4, 14.5, 6.0],    t: [-6, 22, 2] },
  { c: 1, p: [-17.5, 14.8, 1.8], t: [6, 21.5, 0.6] },   // Pool terrace
  {       p: [-12, 40, 9],       t: [0, 40, 2] },
  { c: 1, p: [16, 80, 17],       t: [0, 40, 1] },       // Gardens, looking back at the house
  { c: 1, p: [-62, 72, 44],      t: [0, 8, 2] },        // Estate: high aerial
];
const posCurve = new THREE.CatmullRomCurve3(KEYS.map(k => B(...k.p)), false, 'centripetal');
const tgtCurve = new THREE.CatmullRomCurve3(KEYS.map(k => B(...k.t)), false, 'centripetal');
const KN = KEYS.length - 1;
const stopKnots = KEYS.map((k, i) => k.c ? i : -1).filter(i => i >= 0);

// Even pacing: re-parameterise the path by "visual distance" (metres travelled plus how far the view
// turns), so the camera never lurches on long segments or crawls on short ones.
const SAMPLES = 3000;
const cost = new Float32Array(SAMPLES + 1);
{
  let prevP = posCurve.getPoint(0), prevD = tgtCurve.getPoint(0).sub(prevP).normalize();
  for (let i = 1; i <= SAMPLES; i++) {
    const t = i / SAMPLES, p = posCurve.getPoint(t), d = tgtCurve.getPoint(t).sub(p).normalize();
    cost[i] = cost[i - 1] + p.distanceTo(prevP) + 4.0 * Math.acos(Math.min(1, prevD.dot(d)));
    prevP = p; prevD = d;
  }
}
const costAtKnot = k => cost[Math.round(k / KN * SAMPLES)];
function tForCost(c) {
  let lo = 0, hi = SAMPLES;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (cost[m] < c) lo = m; else hi = m; }
  const f = (c - cost[lo]) / Math.max(1e-6, cost[hi] - cost[lo]);
  return (lo + f) / SAMPLES;
}

// ---------------------------------------------------------------- renderer
const canvas = document.getElementById('stage');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, powerPreference: 'high-performance' });
const maxDpr = Math.min(devicePixelRatio || 1, phone ? 1.5 : 1.6);
let dpr = Math.min(maxDpr, 1.25);
renderer.setPixelRatio(dpr);
renderer.setSize(innerWidth, innerHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.AgXToneMapping;
renderer.toneMappingExposure = 1.0;

const scene = new THREE.Scene();
const fovFor = asp => asp < 1 ? 70 : 52;   // wider lens on portrait phones
const camera = new THREE.PerspectiveCamera(fovFor(innerWidth / innerHeight), innerWidth / innerHeight, 0.1, 1200);

// post: MSAA render target (smooth edges), gentle bloom only on the chandeliers, then tone mapping
const rt = new THREE.WebGLRenderTarget(innerWidth * dpr, innerHeight * dpr, { type: THREE.HalfFloatType, samples: 4 });
const composer = new EffectComposer(renderer, rt);
composer.setPixelRatio(dpr);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), 0.2, 0.35, 2.6);
composer.addPass(bloom);
composer.addPass(new OutputPass());

// ---------------------------------------------------------------- loading
const bar = document.getElementById('bar');
const status = document.getElementById('status');
const manifest = await fetch('./manifest.json').then(r => r.json());
const total = Object.values(manifest).reduce((a, b) => a + b, 0);
let got = 0;
async function load(url) {
  const res = await fetch(url);
  const reader = res.body.getReader();
  const parts = []; let n = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value); n += value.length; got += value.length;
    bar.style.width = Math.min(100, got / total * 100) + '%';
    status.textContent = `Loading the estate: ${(got / 1e6).toFixed(1)} of ${(total / 1e6).toFixed(1)} MB`;
  }
  return new Blob(parts);
}
async function texture(url, flip = false) {
  const bmp = await createImageBitmap(await load(url), { imageOrientation: flip ? 'flipY' : 'none', premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
  const t = new THREE.Texture(bmp);
  t.flipY = false;
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = renderer.capabilities.getMaxAnisotropy();
  t.generateMipmaps = true; t.minFilter = THREE.LinearMipmapLinearFilter;
  t.needsUpdate = true;
  return t;
}

const lm = JSON.parse(await (await load('./lm/lm.json')).text());
const [modelBlob, skyTex, ...lmTex] = await Promise.all([
  load('./mansion.json'),
  texture('./sky.jpg', true),
  ...Object.keys(lm.scale).map(n => texture(`./lm/${n}.webp`)),
]);
const lightmaps = Object.fromEntries(Object.keys(lm.scale).map((n, i) => [n, lmTex[i]]));
status.textContent = 'Placing the marble';

// sky: the same physically based sky the lighting was baked with (background + reflections)
skyTex.mapping = THREE.EquirectangularReflectionMapping;
scene.background = skyTex;
scene.backgroundIntensity = lm.sky_scale;
const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromEquirectangular(skyTex).texture;
scene.environmentIntensity = lm.sky_scale;
scene.fog = new THREE.Fog(new THREE.Color(0.62, 0.72, 0.82).multiplyScalar(lm.sky_scale * 0.55), 220, 900);

// ---------------------------------------------------------------- materials
// Baked surfaces: diffuse light comes only from the lightmap; sky reflections are dimmed where the
// lightmap is dark (indoors, under overhangs) so interiors don't mirror the open sky.
const bakedChunk = THREE.ShaderChunk.lights_fragment_maps
  .replace('iblIrradiance += getIBLIrradiance( geometryNormal );', '')
  .replace('irradiance += lightMapIrradiance;',
    'irradiance += lightMapIrradiance;\n\t\tspecOcc = clamp( dot( lightMapIrradiance, vec3( 0.3333 ) ) * 0.45, 0.04, 1.0 );')
  .replace('radiance += iblRadiance;', 'radiance += iblRadiance * specOcc;')
  .replace('clearcoatRadiance += getIBLRadiance(', 'clearcoatRadiance += specOcc * getIBLRadiance(');
function bakeShader(m) {
  m.onBeforeCompile = sh => {
    sh.fragmentShader = sh.fragmentShader.replace('#include <lights_fragment_maps>', 'float specOcc = 1.0;\n' + bakedChunk);
  };
  m.customProgramCacheKey = () => 'baked';
}

const wn = waterNormals();
const wn2 = wn.clone(); wn2.needsUpdate = true;
const VS = lm.vertex_scale;
const UNLIT_BAKED = new Set(['leaves_broad', 'leaves_olive', 'leaves_cypress', 'bark', 'flowers', 'foliage']);
const GLOSS = { marble_floor: [0.1, 1.0], marble_dark: [0.14, 0.8], marble_white: [0.22, 0.35], walnut: [0.4, 0.25],
                pool_tile: [0.2, 0.5], metal_black: [0.3, 0] };

function restyle(mesh) {
  const old = mesh.material, name = old.name;
  mesh.castShadow = mesh.receiveShadow = false;
  // a material can span several atlases (e.g. marble_white + marble_white_in): maps are keyed by mesh
  const lmKey = mesh.name in lightmaps ? mesh.name : name;
  if (lmKey in lightmaps) {
    const m = new THREE.MeshPhysicalMaterial({
      name, map: old.map, normalMap: old.normalMap, normalScale: old.normalScale,
      color: old.color, roughness: old.roughness, metalness: old.metalness,
      lightMap: lightmaps[lmKey], lightMapIntensity: lm.scale[lmKey] * Math.PI, envMapIntensity: 1 });
    m.lightMap.channel = 1;
    if (GLOSS[name]) { m.roughness = GLOSS[name][0]; m.clearcoat = GLOSS[name][1]; m.clearcoatRoughness = 0.06; }
    if (name === 'metal_black') m.metalness = 0.6;
    bakeShader(m);
    mesh.material = m;
  } else if (UNLIT_BAKED.has(name)) {
    // foliage: lighting baked per vertex (sun, shade under the canopy, sky bounce)
    const leaf = name.startsWith('leaves');
    mesh.material = new THREE.MeshBasicMaterial({
      name, map: old.map, vertexColors: true, color: old.color.clone().multiplyScalar(VS),
      alphaTest: leaf ? 0.5 : 0, side: leaf ? THREE.DoubleSide : THREE.FrontSide });
  } else if (name === 'glass') {
    mesh.material = new THREE.MeshPhysicalMaterial({
      color: 0xeef6f7, metalness: 0, roughness: 0.02, transparent: true, opacity: 0.1,
      envMapIntensity: 1.0, side: THREE.DoubleSide, depthWrite: false });
    mesh.renderOrder = 2;
  } else if (name === 'water') {
    mesh.material = new THREE.MeshPhysicalMaterial({
      color: 0x0b7d99, roughness: 0.05, metalness: 0, transparent: true, opacity: 0.78, envMapIntensity: 0.32,
      normalMap: wn, normalScale: new THREE.Vector2(0.3, 0.3), clearcoat: 1,
      clearcoatNormalMap: wn2, clearcoatNormalScale: new THREE.Vector2(0.2, 0.2), depthWrite: false });
    wn.repeat.set(0.18, 0.18); wn2.repeat.set(0.11, 0.11);
    mesh.renderOrder = 1;
  } else if (name === 'crystal' || name === 'led' || name === 'fire') {
    old.emissiveIntensity = { crystal: 2.6, led: 3.0, fire: 4.5 }[name];
  } else if (name === 'gold') {
    old.envMapIntensity = 0.55; old.roughness = 0.25; old.vertexColors = false;
  }
}

const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
const gltf = await loader.parseAsync(await modelBlob.arrayBuffer(), './');
gltf.scene.traverse(o => { if (o.isMesh) restyle(o); });
scene.add(gltf.scene);
renderer.compile(scene, camera);

function waterNormals(size = 256) {
  const h = new Float32Array(size * size);
  const waves = Array.from({ length: 18 }, (_, i) => ({
    kx: Math.round(Math.cos(i * 2.39) * (2 + i % 6)), ky: Math.round(Math.sin(i * 2.39) * (2 + i % 6)),
    a: 1 / (1 + i * 0.35), ph: i * 1.7 }));
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    let v = 0;
    for (const w of waves) v += w.a * Math.sin(2 * Math.PI * (w.kx * x + w.ky * y) / size + w.ph);
    h[y * size + x] = v;
  }
  const data = new Uint8Array(size * size * 4);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const dx = h[y * size + (x + 1) % size] - h[y * size + (x - 1 + size) % size];
    const dy = h[((y + 1) % size) * size + x] - h[((y - 1 + size) % size) * size + x];
    const n = new THREE.Vector3(-dx * 0.35, -dy * 0.35, 1).normalize();
    const o = (y * size + x) * 4;
    data[o] = (n.x * 0.5 + 0.5) * 255; data[o + 1] = (n.y * 0.5 + 0.5) * 255; data[o + 2] = (n.z * 0.5 + 0.5) * 255; data[o + 3] = 255;
  }
  const t = new THREE.DataTexture(data, size, size);
  t.wrapS = t.wrapT = THREE.RepeatWrapping; t.needsUpdate = true;
  return t;
}

// ---------------------------------------------------------------- smooth scrolling
// Lenis turns stepped mouse-wheel input into one continuous glide; the camera reads the smoothed value.
const lenis = new Lenis({ lerp: 0.075, wheelMultiplier: 0.85, smoothWheel: true, syncTouch: false, autoRaf: false });

const sections = [...document.querySelectorAll('#tour > section')];
const cards = sections.map(s => s.querySelector('.card'));
const names = sections.map(s => s.dataset.name);
const nav = document.getElementById('nav');
const rail = document.getElementById('rail');
nav.innerHTML = names.slice(1).map((n, i) => `<a href="#" data-i="${i + 1}">${n}</a>`).join('');
rail.innerHTML = names.map((n, i) => `<button type="button" data-i="${i}" aria-label="${n}"><i></i></button>`).join('');
const goTo = i => lenis.scrollTo(sections[i].offsetTop + (i ? innerHeight * 0.02 : 0), { duration: reduce ? 0.01 : 2.4 });
nav.addEventListener('click', e => { const a = e.target.closest('a'); if (a) { e.preventDefault(); goTo(+a.dataset.i); } });
rail.addEventListener('click', e => { const b = e.target.closest('button'); if (b) goTo(+b.dataset.i); });
document.getElementById('again').addEventListener('click', () => goTo(0));

const ease = s => 0.5 - 0.5 * Math.cos(Math.PI * s);   // gentle sine in/out, no sudden starts
function scrollState(y) {
  let i = 0;
  while (i < sections.length - 1 && y >= sections[i + 1].offsetTop) i++;
  const top = sections[i].offsetTop;
  const span = i < sections.length - 1 ? sections[i + 1].offsetTop - top : 1;
  const f = Math.min(1, Math.max(0, (y - top) / span));
  let c;
  if (i >= stopKnots.length - 1) c = costAtKnot(stopKnots[stopKnots.length - 1]);
  else {
    const s = Math.min(1, Math.max(0, (f - 0.28) / 0.72));
    const a = costAtKnot(stopKnots[i]), b = costAtKnot(stopKnots[i + 1]);
    c = a + ease(s) * (b - a);
  }
  return { i, f, c };
}

let cur = -1;
function updateUI(st) {
  cards.forEach((c, k) => {
    if (!c) return;
    const on = (k === st.i && (st.f < 0.62 || k === sections.length - 1)) || (k === st.i + 1 && st.f > 0.86);
    c.classList.toggle('in', on);
  });
  if (st.i !== cur) {
    cur = st.i;
    nav.querySelectorAll('a').forEach(a => a.classList.toggle('on', +a.dataset.i === cur));
    rail.querySelectorAll('button').forEach(b => b.classList.toggle('on', +b.dataset.i === cur));
  }
}

// ---------------------------------------------------------------- frame loop
const mouse = new THREE.Vector2(), mouseS = new THREE.Vector2();
addEventListener('pointermove', e => { mouse.set(e.clientX / innerWidth - 0.5, e.clientY / innerHeight - 0.5); });

let cShown = scrollState(scrollY).c;
let inShade = 0;
const tgt = new THREE.Vector3(), side = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0), dir = new THREE.Vector3();
const timer = new THREE.Timer();
let frames = 0, acc = 0;

function place(c) {
  const t = tForCost(c);
  camera.position.copy(posCurve.getPoint(t));
  tgt.copy(tgtCurve.getPoint(t));
}

function frame(now) {
  timer.update(now);
  const dt = Math.min(timer.getDelta(), 0.05);
  const time = timer.getElapsed();
  lenis.raf(now);
  const st = scrollState(lenis.scroll);
  updateUI(st);
  cShown += (st.c - cShown) * (1 - Math.exp(-dt * 7));
  place(cShown);
  // a little look-around with the pointer (off when the system asks for reduced motion)
  mouseS.lerp(mouse, 1 - Math.exp(-dt * 2.5));
  if (!reduce) {
    dir.copy(tgt).sub(camera.position);
    const d = dir.length();
    side.crossVectors(dir, up).normalize();
    tgt.addScaledVector(side, mouseS.x * d * 0.1).addScaledVector(up, -mouseS.y * d * 0.06);
  }
  camera.lookAt(tgt);
  // eyes adjust indoors, like a camera's auto exposure
  const cp = camera.position;
  const inside = Math.abs(cp.x) < 22 && Math.abs(cp.z) < 8 && cp.y < 10 ? 1 : 0;
  inShade += (inside - inShade) * (1 - Math.exp(-dt * 2.2));
  renderer.toneMappingExposure = 1.0 + 0.3 * inShade;
  wn.offset.set(time * 0.012, time * 0.008);
  wn2.offset.set(-time * 0.009, time * 0.011);
  adaptQuality(dt);          // resize (if any) happens before drawing, so the canvas never shows blank
  composer.render(dt);
  requestAnimationFrame(frame);
}

// Dynamic resolution: if frames run slow (big monitor, weaker GPU), render fewer pixels so motion
// stays fluid; raise sharpness again when there is headroom.
function adaptQuality(dt) {
  frames++; acc += dt;
  if (acc < 1.5) return;
  const ms = acc / frames * 1000;
  frames = 0; acc = 0;
  let next = dpr;
  if (ms > 22 && dpr > 0.6) next = Math.max(0.6, dpr - 0.15);
  else if (ms < 12 && dpr < maxDpr) next = Math.min(maxDpr, dpr + 0.1);
  if (next !== dpr) { dpr = next; renderer.setPixelRatio(dpr); composer.setPixelRatio(dpr); composer.setSize(innerWidth, innerHeight); }
}

addEventListener('resize', () => {
  camera.aspect = innerWidth / innerHeight;
  camera.fov = fovFor(camera.aspect);
  camera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight);
  composer.setSize(innerWidth, innerHeight);
});

// for automated checks: jump straight to a scroll position without smoothing
window.__tour = { THREE, sections, lenis, scene, camera, renderer, jump(y) { lenis.scrollTo(y, { immediate: true }); cShown = scrollState(y).c; } };

requestAnimationFrame(frame);
setTimeout(() => document.getElementById('loader').classList.add('done'), 150);
window.__ready = true;
}
