// Villa Marmo — scroll-driven 3D tour.
// The model (mansion.glb) is built procedurally in Blender (see ../blender/build_mansion.py).
// Coordinates below are written in Blender space (Z up, street toward -Y) and converted with B().
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';

{
const B = (x, y, z) => new THREE.Vector3(x, z, -y);
const small = matchMedia('(max-width: 820px)').matches || (navigator.hardwareConcurrency || 8) <= 4;
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;

// ---------------------------------------------------------------- camera path
// c: true marks a chapter stop (one per <section>), others are waypoints between them.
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
const stops = KEYS.map((k, i) => k.c ? i : -1).filter(i => i >= 0);

// ---------------------------------------------------------------- renderer
const canvas = document.getElementById('stage');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(devicePixelRatio, small ? 1.5 : 1.75));
renderer.setSize(innerWidth, innerHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.0;
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFShadowMap;

const scene = new THREE.Scene();
const fovFor = asp => asp < 1 ? 70 : 52; // wider lens on portrait phones
const camera = new THREE.PerspectiveCamera(fovFor(innerWidth / innerHeight), innerWidth / innerHeight, 0.1, 900);
camera.position.copy(posCurve.getPoint(0));
camera.lookAt(tgtCurve.getPoint(0));

// sky + sun (late-morning light raking the front facade).
// A hand-made gradient sky keeps values in display range, so bloom only catches the lights.
const sunDir = B(-0.42, -0.72, 0.52).normalize();
function makeSky(radius) {
  const mat = new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, fog: false,
    uniforms: {
      zenith: { value: new THREE.Color(0x3f7fc4) }, horizon: { value: new THREE.Color(0xdbe7ee) },
      ground: { value: new THREE.Color(0x8b9a86) }, sun: { value: sunDir.clone() } },
    vertexShader: `varying vec3 vDir; void main(){ vDir = normalize(position); gl_Position = projectionMatrix * modelViewMatrix * vec4(position,1.0); gl_Position.z = gl_Position.w; }`,
    fragmentShader: `uniform vec3 zenith, horizon, ground, sun; varying vec3 vDir;
      void main(){ vec3 d = normalize(vDir); float h = d.y;
        vec3 c = h > 0.0 ? mix(horizon, zenith, pow(h, 0.55)) : mix(horizon, ground, pow(-h, 0.4));
        float s = max(dot(d, normalize(sun)), 0.0);
        c += vec3(1.0, 0.92, 0.78) * (pow(s, 8.0) * 0.18 + pow(s, 900.0) * 1.2);
        gl_FragColor = vec4(c, 1.0);
        #include <colorspace_fragment>
      }` });
  const m = new THREE.Mesh(new THREE.SphereGeometry(radius, 48, 24), mat);
  m.frustumCulled = false; m.renderOrder = -1;
  return m;
}
scene.add(makeSky(800));
scene.fog = new THREE.Fog(0xd6e3ea, 170, 560);

const pmrem = new THREE.PMREMGenerator(renderer);
const envScene = new THREE.Scene();
envScene.add(makeSky(100));
envScene.add(new THREE.HemisphereLight(0xffffff, 0x777777, 1));
scene.environment = pmrem.fromScene(envScene, 0.0).texture;
scene.environmentIntensity = 0.7;

const sun = new THREE.DirectionalLight(0xfff1dc, 3.2);
sun.position.copy(sunDir).multiplyScalar(160);
sun.target.position.set(0, 0, -10);
sun.castShadow = true;
sun.shadow.mapSize.set(small ? 2048 : 4096, small ? 2048 : 4096);
Object.assign(sun.shadow.camera, { left: -62, right: 62, top: 62, bottom: -62, near: 10, far: 360 });
sun.shadow.bias = -0.0004;
sun.shadow.normalBias = 0.035;
scene.add(sun, sun.target);
scene.add(new THREE.HemisphereLight(0xdfeaf5, 0x5a6b45, 0.35));

// ---------------------------------------------------------------- post
const composer = new EffectComposer(renderer);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), 0.38, 0.35, 4.0);
composer.addPass(bloom);
composer.addPass(new OutputPass());

// ---------------------------------------------------------------- water normals (procedural)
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
const wn = waterNormals();
const wn2 = wn.clone(); wn2.needsUpdate = true;

// ---------------------------------------------------------------- materials by name
const maxAniso = renderer.capabilities.getMaxAnisotropy();
const EMISSIVE = { crystal: 4.2, led: 4.4, fire: 6.0 };
function restyle(mesh) {
  const name = mesh.material.name;
  const old = mesh.material;
  if (old.map) old.map.anisotropy = maxAniso;
  mesh.castShadow = true;
  mesh.receiveShadow = true;
  if (name === 'glass') {
    mesh.material = new THREE.MeshPhysicalMaterial({
      color: 0xe4f1f4, metalness: 0, roughness: 0.02, transparent: true, opacity: 0.14,
      envMapIntensity: 1.8, side: THREE.DoubleSide, depthWrite: false, specularIntensity: 1 });
    mesh.castShadow = false; mesh.renderOrder = 2;
  } else if (name === 'water') {
    mesh.material = new THREE.MeshPhysicalMaterial({
      color: 0x3fb7cf, roughness: 0.04, metalness: 0, transparent: true, opacity: 0.62,
      normalMap: wn, normalScale: new THREE.Vector2(0.35, 0.35), envMapIntensity: 1.4, clearcoat: 1,
      clearcoatNormalMap: wn2, clearcoatNormalScale: new THREE.Vector2(0.25, 0.25), depthWrite: false });
    wn.repeat.set(0.18, 0.18); wn2.repeat.set(0.11, 0.11);
    mesh.castShadow = false; mesh.renderOrder = 1;
  } else if (name in EMISSIVE) {
    old.emissiveIntensity = EMISSIVE[name];
    old.toneMapped = true;
    mesh.castShadow = false;
  } else if (name === 'marble_floor' || name === 'marble_dark') {
    mesh.material = new THREE.MeshPhysicalMaterial({
      map: old.map, roughness: name === 'marble_floor' ? 0.12 : 0.15, clearcoat: 0.8, clearcoatRoughness: 0.08,
      envMapIntensity: 1.1, name });
  } else if (name === 'marble_white') {
    old.roughness = 0.28; old.envMapIntensity = 0.9;
  } else if (name === 'grass') {
    mesh.castShadow = false;
  } else if (name === 'gold') {
    old.envMapIntensity = 1.6;
  }
}

// ---------------------------------------------------------------- loading
const bar = document.getElementById('bar');
const status = document.getElementById('status');
async function fetchWithProgress(url, fallbackTotal) {
  const res = await fetch(url);
  if (!res.ok || !res.body) return res.arrayBuffer();
  const total = +res.headers.get('Content-Length') || fallbackTotal;
  const reader = res.body.getReader();
  const parts = []; let got = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value); got += value.length;
    bar.style.width = Math.min(100, got / total * 100) + '%';
    status.textContent = `Loading the estate: ${(got / 1e6).toFixed(1)} of ${(total / 1e6).toFixed(1)} MB`;
  }
  const buf = new Uint8Array(got); let o = 0;
  for (const p of parts) { buf.set(p, o); o += p.length; }
  return buf.buffer;
}

const lightsMeta = await fetch('./scene_meta.json').then(r => r.json()).catch(() => ({ lights: [] }));
const glbBuffer = await fetchWithProgress('./mansion.json', 6489133);
status.textContent = 'Placing the marble';
const gltf = await new GLTFLoader().parseAsync(glbBuffer, './');
gltf.scene.traverse(o => { if (o.isMesh) restyle(o); });
scene.add(gltf.scene);

// interior + garden lights from the Blender build (chandeliers, fire, pool)
const budget = small ? 6 : 17;
const ranked = [...lightsMeta.lights].sort((a, b) => b.intensity - a.intensity).slice(0, budget);
for (const L of ranked) {
  const pl = new THREE.PointLight(new THREE.Color(...L.color), L.intensity * 0.3, L.distance, 1.4);
  pl.position.copy(B(...L.pos));
  scene.add(pl);
}

// ---------------------------------------------------------------- scroll → camera
const sections = [...document.querySelectorAll('#tour > section')];
const cards = sections.map(s => s.querySelector('.card'));
const names = sections.map(s => s.dataset.name);
const nav = document.getElementById('nav');
const rail = document.getElementById('rail');
nav.innerHTML = names.slice(1).map((n, i) => `<a href="#" data-i="${i + 1}">${n}</a>`).join('');
rail.innerHTML = names.map((n, i) => `<button type="button" data-i="${i}" aria-label="${n}"><i></i></button>`).join('');
const goTo = i => scrollTo({ top: sections[i].offsetTop + (i ? innerHeight * 0.02 : 0), behavior: reduce ? 'auto' : 'smooth' });
nav.addEventListener('click', e => { const a = e.target.closest('a'); if (a) { e.preventDefault(); goTo(+a.dataset.i); } });
rail.addEventListener('click', e => { const b = e.target.closest('button'); if (b) goTo(+b.dataset.i); });
document.getElementById('again').addEventListener('click', () => goTo(0));

const ease = s => s < 0.5 ? 4 * s * s * s : 1 - Math.pow(-2 * s + 2, 3) / 2;
function scrollState() {
  const y = scrollY;
  let i = 0;
  while (i < sections.length - 1 && y >= sections[i + 1].offsetTop) i++;
  const top = sections[i].offsetTop;
  const span = i < sections.length - 1 ? sections[i + 1].offsetTop - top : 1;
  const f = Math.min(1, Math.max(0, (y - top) / span));
  let u;
  if (i >= stops.length - 1) u = stops[stops.length - 1];
  else {
    const s = Math.min(1, Math.max(0, (f - 0.3) / 0.7));
    u = stops[i] + ease(s) * (stops[i + 1] - stops[i]);
  }
  return { i, f, u };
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

const mouse = new THREE.Vector2(), mouseS = new THREE.Vector2();
addEventListener('pointermove', e => { mouse.set(e.clientX / innerWidth - 0.5, e.clientY / innerHeight - 0.5); });

let uShown = scrollState().u;
let inShade = 0;
const KN = KEYS.length - 1;
const tmpT = new THREE.Vector3(), side = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0);
const clock = new THREE.Timer();

function frame() {
  clock.update();
  const dt = Math.min(clock.getDelta(), 0.05);
  const time = clock.getElapsed();
  const st = scrollState();
  updateUI(st);
  uShown = reduce ? st.u : uShown + (st.u - uShown) * (1 - Math.exp(-dt * 4.5));
  const t = Math.min(1, Math.max(0, uShown / KN));
  camera.position.copy(posCurve.getPoint(t));
  tmpT.copy(tgtCurve.getPoint(t));
  // gentle look-around with the pointer
  mouseS.lerp(mouse, 1 - Math.exp(-dt * 3));
  if (!reduce) {
    const dir = tmpT.clone().sub(camera.position);
    const d = dir.length();
    side.crossVectors(dir, up).normalize();
    tmpT.addScaledVector(side, mouseS.x * d * 0.12).addScaledVector(up, -mouseS.y * d * 0.08);
  }
  camera.lookAt(tmpT);
  const cp = camera.position; // three coords: blender x = x, y = -z, z = y
  const inside = Math.abs(cp.x) < 22 && Math.abs(cp.z) < 8 && cp.y < 10 ? 1 : 0;
  inShade += (inside - inShade) * (1 - Math.exp(-dt * 3));
  scene.environmentIntensity = 0.7 - 0.38 * inShade;
  renderer.toneMappingExposure = 1.0 - 0.12 * inShade;
  // animated water
  wn.offset.set(time * 0.012, time * 0.008);
  wn2.offset.set(-time * 0.009, time * 0.011);
  composer.render(dt);
  requestAnimationFrame(frame);
}

addEventListener('resize', () => {
  camera.aspect = innerWidth / innerHeight;
  camera.fov = fovFor(camera.aspect);
  camera.updateProjectionMatrix();
  renderer.setSize(innerWidth, innerHeight);
  composer.setSize(innerWidth, innerHeight);
});

// expose for automated checks
window.__tour = { KEYS, stops, sections, camera, renderer, scene };

requestAnimationFrame(frame);
setTimeout(() => document.getElementById('loader').classList.add('done'), 150);
window.__ready = true;
}
