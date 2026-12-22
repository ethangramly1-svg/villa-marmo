// Villa Marmo — scroll-driven 3D tour.
// The model is built procedurally in Blender (../blender/build_mansion.py) and its lighting is
// baked with Cycles path tracing (../blender/bake_lighting.py): sun, sky bounce and chandeliers are
// stored in lightmaps, so the browser draws photographic light without realtime shadows.
// Coordinates below are written in Blender space (Z up, street toward -Y) and converted with B().
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { KTX2Loader } from 'three/addons/loaders/KTX2Loader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js';
import Lenis from './vendor/lenis/lenis.mjs';
import { waterNormals, causticMap, weaveNormals, brushedNormals } from './procedural.js';

// A real error screen instead of an endless loader (no WebGL 2, a failed download, a shader error).
function fail(err) {
  console.error(err);
  document.body.classList.add('failed');
  const st = document.getElementById('status'), bar = document.getElementById('bar');
  if (bar) bar.parentElement.hidden = true;
  if (st) st.innerHTML = (err && err.webgl
    ? 'This tour needs WebGL 2, which this browser or device does not provide. Try a recent Chrome, Edge, Firefox or Safari.'
    : 'The tour could not load. Check your connection and try again.')
    + '<br><button type="button" class="top" onclick="location.reload()">Try again</button>';
  document.getElementById('loader')?.classList.remove('done');
}
addEventListener('unhandledrejection', e => { if (!window.__ready) fail(e.reason); });

try {
if (!document.createElement('canvas').getContext('webgl2')) throw Object.assign(new Error('WebGL 2 unavailable'), { webgl: true });
const B = (x, y, z) => new THREE.Vector3(x, z, -y);
const phone = matchMedia('(max-width: 820px)').matches;
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
// Phones and low-memory devices get 2048 px lightmaps: 4096 px maps can crash an iPhone tab.
const smallMaps = phone || (navigator.deviceMemory || 8) <= 4 || /iPhone|iPad|iPod|Android/.test(navigator.userAgent);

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
// Desktops render at a fixed 1.25x (light supersampling: crisper edges and foliage). Resolution never
// rises mid-tour: each change reallocates every render target, and raising it chasing headroom caused
// hitches. adaptQuality() only lowers it, on machines that cannot hold ~45 fps.
const maxDpr = phone ? Math.min(devicePixelRatio || 1, 1.5) : Math.max(1.25, Math.min(devicePixelRatio || 1, 2));
let dpr = maxDpr;
renderer.setPixelRatio(dpr);
renderer.setSize(innerWidth, innerHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.AgXToneMapping;
renderer.toneMappingExposure = 1.0;

const scene = new THREE.Scene();
const fovFor = asp => asp < 1 ? 70 : 52;   // wider lens on portrait phones
const camera = new THREE.PerspectiveCamera(fovFor(innerWidth / innerHeight), innerWidth / innerHeight, 0.1, 3600);   // real terrain reaches 2.6 km

// post: MSAA render target (smooth edges), depth of field at chapter stops, gentle bloom only on the
// chandeliers, tone mapping, then film grain and a light vignette
const rt = new THREE.WebGLRenderTarget(innerWidth * dpr, innerHeight * dpr, { type: THREE.HalfFloatType, samples: 4 });
rt.depthTexture = new THREE.DepthTexture(innerWidth * dpr, innerHeight * dpr);
const composer = new EffectComposer(renderer, rt);
composer.setPixelRatio(dpr);
composer.addPass(new RenderPass(scene, camera));
const dof = new ShaderPass({
  uniforms: { tDiffuse: { value: null }, tDepth: { value: null }, res: { value: new THREE.Vector2(1, 1) },
              focus: { value: 10 }, amount: { value: 0 }, maxR: { value: 5 }, near: { value: camera.near }, far: { value: camera.far } },
  vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
  fragmentShader: `#include <packing>
    uniform sampler2D tDiffuse, tDepth; uniform vec2 res; uniform float focus, amount, maxR, near, far; varying vec2 vUv;
    float vz(vec2 uv) { return -perspectiveDepthToViewZ(texture2D(tDepth, uv).x, near, far); }
    float coc(float z) { return clamp(abs(z - focus) / max(z, 0.1) * amount, 0.0, 1.0); }
    void main() {
      vec4 base = texture2D(tDiffuse, vUv);
      float z0 = vz(vUv), c0 = coc(z0);
      if (c0 * maxR < 0.6) { gl_FragColor = base; return; }
      vec4 sum = base; float wsum = 1.0;
      for (int i = 0; i < 16; i++) {
        float a = float(i) * 2.39996, r = sqrt((float(i) + 0.5) / 16.0);
        vec2 uv = vUv + vec2(cos(a), sin(a)) * r * c0 * maxR / res;
        float zs = vz(uv);
        float w = zs < z0 - 0.05 ? coc(zs) : 1.0;   // a sharp foreground must not smear into the blur
        sum += texture2D(tDiffuse, uv) * w; wsum += w;
      }
      gl_FragColor = sum / wsum;
    }` });
{ const r = dof.render.bind(dof); dof.render = (ren, w, read, dt, mask) => { dof.uniforms.tDepth.value = read.depthTexture; r(ren, w, read, dt, mask); }; }
composer.addPass(dof);
const bloom = new UnrealBloomPass(new THREE.Vector2(innerWidth, innerHeight), 0.2, 0.35, 2.6);
composer.addPass(bloom);
composer.addPass(new OutputPass());
const film = new ShaderPass({
  uniforms: { tDiffuse: { value: null }, res: { value: new THREE.Vector2(1, 1) }, time: { value: 0 },
              grain: { value: 0.026 }, vig: { value: reduce ? 0 : 0.3 } },
  vertexShader: 'varying vec2 vUv; void main(){ vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
  fragmentShader: `uniform sampler2D tDiffuse; uniform vec2 res; uniform float time, grain, vig; varying vec2 vUv;
    float h(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
    void main() {
      vec4 c = texture2D(tDiffuse, vUv);
      float n = h(floor(vUv * res) + floor(fract(time * 7.3) * 64.0) * vec2(3.7, 1.9)) - 0.5;
      float l = dot(c.rgb, vec3(0.299, 0.587, 0.114));
      c.rgb += n * grain * (0.55 + 0.45 * (1.0 - l));          // film grain shows most in the shadows
      vec2 d = vUv - 0.5; d.x *= res.x / res.y;
      c.rgb *= mix(1.0, smoothstep(1.15, 0.3, length(d)), vig);
      gl_FragColor = c;
    }` });
composer.addPass(film);
const drawSize = new THREE.Vector2();
let dofS = 0, focusD = 10;

// ---------------------------------------------------------------- loading
const bar = document.getElementById('bar');
const status = document.getElementById('status');
const manifest = await fetch('./manifest.json').then(r => { if (!r.ok) throw new Error('manifest ' + r.status); return r.json(); });
const lmInfo = await fetch('./lm/lm.json').then(r => { if (!r.ok) throw new Error('lm.json ' + r.status); return r.json(); });
const lmFmt = lmInfo.format || 'webp';
const lmDir = smallMaps && lmInfo.small ? './lm/' + lmInfo.small : './lm/';
const lmNames = Object.keys(lmInfo.scale);
// lm.json may name each map's file (a set can mix KTX2 and WebP); otherwise <name>.<format>
const lmFiles = (smallMaps && lmInfo.small ? lmInfo.small_files : lmInfo.files) || {};
const lmUrl = n => lmDir + (lmFiles[n] || `${n}.${lmFmt}`);
const wanted = ['./mansion.json', './sky.jpg', ...lmNames.map(lmUrl)];
const total = wanted.reduce((a, u) => a + (manifest[u.slice(2)] || 0), 0);
let got = 0;
async function load(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
  const reader = res.body.getReader();
  const parts = [];
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    parts.push(value); got += value.length;
    if (document.body.classList.contains('failed')) continue;   // keep the error message on screen
    bar.style.width = Math.min(100, got / total * 100) + '%';
    status.textContent = `Loading the estate: ${(got / 1e6).toFixed(1)} of ${(total / 1e6).toFixed(1)} MB`;
  }
  return new Blob(parts);
}
const ktx2 = new KTX2Loader().setTranscoderPath('./vendor/three/examples/jsm/libs/basis/').detectSupport(renderer);
async function texture(url, flip = false) {
  let t;
  if (url.endsWith('.ktx2')) {
    const buf = await (await load(url)).arrayBuffer();
    t = await new Promise((res, rej) => ktx2.parse(buf, res, rej));
  } else {
    const bmp = await createImageBitmap(await load(url), { imageOrientation: flip ? 'flipY' : 'none', premultiplyAlpha: 'none', colorSpaceConversion: 'none' });
    t = new THREE.Texture(bmp);
    t.flipY = false;
    t.generateMipmaps = true;
  }
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = renderer.capabilities.getMaxAnisotropy();
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.needsUpdate = true;
  return t;
}

const lm = lmInfo;
const [modelBlob, skyTex, ...lmTex] = await Promise.all([
  load('./mansion.json'),
  texture('./sky.jpg', true),
  ...lmNames.map(n => texture(lmUrl(n))),
]);
const lightmaps = Object.fromEntries(lmNames.map((n, i) => [n, lmTex[i]]));
status.textContent = 'Placing the marble';

// sky: the same physically based sky the lighting was baked with (background + reflections)
skyTex.mapping = THREE.EquirectangularReflectionMapping;
scene.background = skyTex;
scene.backgroundIntensity = lm.sky_scale;
const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromEquirectangular(skyTex).texture;
scene.environmentIntensity = lm.sky_scale;
// Aerial perspective: distant trees and fields fade toward the sky's own horizon colour (read from the
// sky photo, 2 degrees above the horizon, so the haze always matches whatever sky is baked in).
function horizonColour(img) {
  const w = 256, h = 128, c = document.createElement('canvas'); c.width = w; c.height = h;
  const x = c.getContext('2d', { willReadFrequently: true }); x.drawImage(img, 0, 0, w, h);
  const row = Math.round(h / 2 + (2 / 180) * h);        // the bitmap is flipped: below the middle is sky
  const d = x.getImageData(0, row, w, 1).data; let r = 0, g = 0, b = 0;
  for (let i = 0; i < d.length; i += 4) { r += d[i]; g += d[i + 1]; b += d[i + 2]; }
  return new THREE.Color().setRGB(r / w / 255, g / w / 255, b / w / 255, THREE.SRGBColorSpace);
}
// Haze follows the same law as the countryside painted into the sky panorama (bake_lighting.py):
// 1 - exp(-distance / L) toward the sky's horizon radiance, so the real 2.6 km of terrain melts into
// the painted farmland, mountains and town without a seam.
THREE.ShaderChunk.fog_fragment = THREE.ShaderChunk.fog_fragment.replace(
  'smoothstep( fogNear, fogFar, vFogDepth )', '1.0 - exp( - max( vFogDepth - fogNear, 0.0 ) / fogFar )');
const hazeColour = lm.haze ? new THREE.Color(...lm.haze) : horizonColour(skyTex.image);
scene.fog = new THREE.Fog(hazeColour.multiplyScalar(lm.sky_scale), 0, lm.haze_l || 12000);

// ---------------------------------------------------------------- materials
// Baked surfaces: diffuse light comes only from the lightmap; sky reflections are dimmed where the
// lightmap is dark (indoors, under overhangs) so interiors don't mirror the open sky.
const bakedChunk = THREE.ShaderChunk.lights_fragment_maps
  .replace('iblIrradiance += getIBLIrradiance( geometryNormal );', '')
  .replace('irradiance += lightMapIrradiance;',
    'irradiance += lightMapIrradiance;\n\t\tspecOcc = clamp( dot( lightMapIrradiance, vec3( 0.3333 ) ) * 0.45, 0.04, 1.0 );')
  .replace('radiance += iblRadiance;', 'radiance += iblRadiance * specOcc;')
  .replace('clearcoatRadiance += getIBLRadiance(', 'clearcoatRadiance += specOcc * getIBLRadiance(');
const uTime = { value: 0 };
const caustics = causticMap();
// o.frag: GLSL run after the material's roughness is known (may change diffuseColor / roughnessFactor)
// o.irr:  GLSL run on the lightmap irradiance before it is applied (may change lightMapIrradiance)
function bakeShader(m, key = 'baked', o = {}) {
  m.onBeforeCompile = sh => {
    sh.uniforms.uTime = uTime; sh.uniforms.causticMap = { value: caustics };
    const head = 'varying vec3 vWPos;\nuniform float uTime;\nuniform sampler2D causticMap;\n';
    sh.vertexShader = 'varying vec3 vWPos;\n' + sh.vertexShader.replace('#include <project_vertex>',
      '#include <project_vertex>\n\tvWPos = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;');
    let chunk = bakedChunk;
    if (o.irr) chunk = chunk.replace('irradiance += lightMapIrradiance;', o.irr + '\n\t\tirradiance += lightMapIrradiance;');
    sh.fragmentShader = head + sh.fragmentShader
      .replace('#include <roughnessmap_fragment>', '#include <roughnessmap_fragment>\n' + (o.frag || ''))
      .replace('#include <lights_fragment_maps>', 'float specOcc = 1.0;\n' + chunk);
  };
  m.customProgramCacheKey = () => key;
}

// Marble: polish varies across a slab (large-scale noise) and veins take a slightly duller polish;
// a little warm light scatters inside the stone (cheap subsurface look).
const MARBLE_FRAG = `
  float slab = texture2D( causticMap, vWPos.xz * 0.045 + vWPos.y * 0.03 ).g;
  float vein = 1.0 - clamp( dot( diffuseColor.rgb, vec3( 0.3, 0.59, 0.11 ) ) * 1.6, 0.0, 1.0 );
  roughnessFactor = clamp( roughnessFactor * ( 0.7 + 0.6 * slab ) + 0.12 * vein, 0.03, 1.0 );`;
// Lawn: real grass varies in broad patches (lusher, drier, freshly mown), never one flat green.
const LAWN_FRAG = `
  float lush = texture2D( causticMap, vWPos.xz * 0.011 ).g;
  float dry = smoothstep( 0.55, 0.85, texture2D( causticMap, vWPos.xz * 0.0047 + 0.37 ).g );
  diffuseColor.rgb *= mix( 0.86, 1.1, lush );
  diffuseColor.rgb = mix( diffuseColor.rgb, diffuseColor.rgb * vec3( 1.12, 1.04, 0.72 ), dry * 0.45 );`;
const MARBLE_SSS = 'irradiance += lightMapIrradiance * vec3( 1.0, 0.9, 0.78 ) * 0.06;';
// Wet coping: the marble right at the pool's edge is darker and glossy, in patches.
// Pool in three.js coordinates: x -14..10, z -24..-16; coping top at y = 0.64.
const WET_FRAG = MARBLE_FRAG + `
  vec2 dd = max( vec2( -14.0, -24.0 ) - vWPos.xz, vWPos.xz - vec2( 10.0, -16.0 ) );
  float dOut = length( max( dd, 0.0 ) );
  float wet = step( 0.0, max( dd.x, dd.y ) ) * ( 1.0 - smoothstep( 0.03, 0.42, dOut ) )
            * step( 0.6, vWPos.y ) * step( vWPos.y, 0.68 )
            * smoothstep( 0.3, 0.6, texture2D( causticMap, vWPos.xz * 0.37 ).g + 0.15 );
  diffuseColor.rgb *= mix( 1.0, 0.6, wet );
  roughnessFactor = mix( roughnessFactor, 0.03, wet );`;
// Wood: grain lines (darker) are open pores and read rougher than the waxed surface between them.
const woodFrag = avg => `
  float lum = dot( diffuseColor.rgb, vec3( 0.3, 0.59, 0.11 ) ) / ${avg.toFixed(3)};
  roughnessFactor = clamp( roughnessFactor * ( 1.5 - 0.5 * lum ), 0.12, 1.0 );`;
// Pool floor and walls: moving caustics below the waterline, scaled by the baked light.
const CAUSTIC_IRR = `
  float under = 1.0 - smoothstep( 0.38, 0.5, vWPos.y );
  vec2 cp = vWPos.xz * 0.42;
  float c1 = texture2D( causticMap, cp + vec2( uTime * 0.031, uTime * 0.017 ) ).r;
  float c2 = texture2D( causticMap, cp * 1.37 + vec2( -uTime * 0.022, uTime * 0.029 ) ).r;
  lightMapIrradiance *= 1.0 + under * ( min( c1, c2 ) * 2.6 - 0.18 );`;

const wn = waterNormals();
const wn2 = wn.clone(); wn2.needsUpdate = true;
const weave = weaveNormals(); weave.repeat.set(260, 260);
const brushed = brushedNormals(); brushed.repeat.set(30, 2);
const VS = lm.vertex_scale;
const UNLIT_BAKED = new Set(['leaves_broad', 'leaves_olive', 'leaves_cypress', 'leaves_box', 'bark', 'flowers',
                             'foliage', 'grass_tufts', 'flower_cards', 'terrain', 'far_trees']);
// a slow breeze: each card's twig end stays put and its leafy tip drifts a few centimetres (metres)
const SWAY = { leaves_broad: 0.035, leaves_olive: 0.025, leaves_cypress: 0.012, leaves_box: 0.008,
               grass_tufts: 0.02, flower_cards: 0.02 };
function addSway(m, amp) {
  if (reduce || !amp) return;
  m.onBeforeCompile = sh => {
    sh.uniforms.uTime = uTime;
    sh.vertexShader = 'uniform float uTime;\n' + sh.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>
      float tip = 1.0 - uv.y;                       // glTF flips v: 1 at the card's twig end
      vec3 wp = (modelMatrix * vec4(position, 1.0)).xyz;
      float ph = wp.x * 0.35 + wp.y * 0.27 + wp.z * 0.31;
      float gust = 0.75 + 0.25 * sin(uTime * 0.23 + wp.x * 0.02);
      transformed.x += tip * ${amp.toFixed(3)} * gust * (sin(uTime * 1.3 + ph) + 0.5 * sin(uTime * 2.9 + ph * 1.7));
      transformed.z += tip * ${(amp * 0.6).toFixed(3)} * gust * sin(uTime * 1.7 + ph * 1.3);`);
  };
  m.customProgramCacheKey = () => 'sway' + amp;
}
const GLOSS = { marble_floor: [0.1, 1.0], marble_dark: [0.14, 0.8], marble_white: [0.22, 0.35], walnut: [0.4, 0.25],
                pool_tile: [0.2, 0.5], metal_black: [0.3, 0], props_gloss: [0.12, 0.6] };

// A lit material whose indirect + direct light comes from baked vertex colours (COLOR_0 stores E*S/VS,
// see bake_lighting.py), in place of a lightmap. Outgoing = albedo * E * S, as for the foliage.
function vertexBaked(m, key) {
  m.onBeforeCompile = sh => {
    sh.vertexShader = 'attribute vec4 color;\nvarying vec3 vBake;\n' + sh.vertexShader.replace('#include <begin_vertex>',
      '#include <begin_vertex>\n\tvBake = color.rgb;');
    sh.fragmentShader = 'varying vec3 vBake;\n' + sh.fragmentShader.replace('#include <lights_fragment_maps>',
      'float specOcc = 1.0;\nirradiance += vBake * ' + (VS * Math.PI).toFixed(5) + ';\n' + bakedChunk);
  };
  m.customProgramCacheKey = () => key;
}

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
    let key = name, o = {};
    if (name.startsWith('fabric')) {
      // soft woven upholstery: sheen at grazing angles, fine weave relief
      m.sheen = 1; m.sheenRoughness = 0.55; m.sheenColor = m.color.clone().lerp(new THREE.Color(1, 1, 1), 0.35);
      m.roughness = 0.92; m.envMapIntensity = 0.5;
      if (!m.normalMap) { m.normalMap = weave; m.normalScale = new THREE.Vector2(0.45, 0.45); }
      key = 'fabric';
    } else if (name === 'marble_white') {
      o = { frag: WET_FRAG, irr: MARBLE_SSS }; key = 'marble_wet';
    } else if (name.startsWith('marble')) {
      o = { frag: MARBLE_FRAG, irr: MARBLE_SSS }; key = 'marble';
    } else if (name === 'walnut' || name === 'teak') {
      o = { frag: woodFrag(name === 'walnut' ? 0.06 : 0.22) }; key = name;
    } else if (name === 'pool_tile') {
      o = { irr: CAUSTIC_IRR }; key = 'pool';
    } else if (name === 'grass' || name === 'grass_far') {
      o = { frag: LAWN_FRAG }; key = 'lawn';
    }
    bakeShader(m, key, o);
    mesh.material = m;
  } else if (name === 'fabric_cream' || name === 'fabric_sand') {
    // upholstery: light baked per vertex (smooth over the rounded cushions), shaded as soft fabric
    const m = new THREE.MeshPhysicalMaterial({
      name, map: old.map, color: old.color, roughness: 0.92, metalness: 0, envMapIntensity: 0.35,
      sheen: 1, sheenRoughness: 0.55, sheenColor: old.color.clone().lerp(new THREE.Color(1, 1, 1), 0.35),
      normalMap: weave, normalScale: new THREE.Vector2(0.45, 0.45) });
    vertexBaked(m, 'fabric_v');
    mesh.material = m;
  } else if (UNLIT_BAKED.has(name)) {
    // foliage: lighting baked per vertex (sun, shade under the canopy, sky bounce)
    const card = name.startsWith('leaves') || name === 'grass_tufts' || name === 'flower_cards';
    // cards: alpha-to-coverage (the scene renders with 4x MSAA) gives leaf edges soft, anti-aliased
    // outlines instead of hard alpha-test stair steps
    mesh.material = new THREE.MeshBasicMaterial({
      name, map: old.map, vertexColors: true, color: old.color.clone().multiplyScalar(VS),
      alphaTest: card ? 0.35 : 0, alphaToCoverage: card, side: card ? THREE.DoubleSide : THREE.FrontSide });
    if (card) addSway(mesh.material, SWAY[name]);
  } else if (name === 'glass') {
    mesh.material = new THREE.MeshPhysicalMaterial({
      color: 0xeef6f7, metalness: 0, roughness: 0.02, transparent: true, opacity: 0.1,
      envMapIntensity: 1.0, side: THREE.DoubleSide, depthWrite: false });
    mesh.renderOrder = 2;
    splitFoyerGlass(mesh);
  } else if (name === 'water') {
    // real refraction: the tiles below are seen bent through the moving surface, tinted with depth
    mesh.material = new THREE.MeshPhysicalMaterial({
      color: 0xffffff, roughness: 0.03, metalness: 0, transmission: 1, thickness: 0.7, ior: 1.333,
      attenuationColor: new THREE.Color(0.2, 0.72, 0.74), attenuationDistance: 1.0, envMapIntensity: 1.0,
      normalMap: wn, normalScale: new THREE.Vector2(0.09, 0.09) });
    // (one water surface, one Fresnel reflection: a second clearcoat layer doubled the sky's glare and
    //  made the pool look milky; the reflection probe below gives it the house and trees to mirror)
    wn.repeat.set(0.18, 0.18); wn2.repeat.set(0.11, 0.11);
  } else if (name === 'crystal' || name === 'led' || name === 'fire') {
    old.emissiveIntensity = { crystal: 2.6, led: 3.0, fire: 4.5 }[name];
  } else if (name === 'gold') {
    // brushed brass: anisotropic highlight stretched across the brushing
    mesh.material = new THREE.MeshPhysicalMaterial({
      name, color: old.color, metalness: 1, roughness: 0.3, anisotropy: 0.8, anisotropyRotation: Math.PI / 2,
      normalMap: brushed, normalScale: new THREE.Vector2(0.12, 0.12), envMapIntensity: 0.6 });
  }
}

// The foyer's glass (front wall, stair and bridge balustrades) is close to the camera, so it gets real
// transmission; the rest of the glazing stays cheap alpha glass. Triangles are split by position.
function splitFoyerGlass(mesh) {
  const g = mesh.geometry, pos = g.attributes.position, idx = g.index;
  if (!idx) return;
  mesh.updateMatrixWorld(true);
  const v = new THREE.Vector3(), c = new THREE.Vector3();
  const near = [], far = [];
  for (let i = 0; i < idx.count; i += 3) {
    c.set(0, 0, 0);
    for (let k = 0; k < 3; k++) c.add(v.fromBufferAttribute(pos, idx.getX(i + k)).applyMatrix4(mesh.matrixWorld));
    c.multiplyScalar(1 / 3);
    const front = Math.abs(c.x) < 5.25 && c.z > 7.7 && c.z < 8.7;              // foyer curtain wall
    const stair = c.x > -3.3 && c.x < -3.05 && c.z > -4.2 && c.z < 5.8;          // stair balustrade
    const bridge = c.z > -4.1 && c.z < -3.9 && c.x > -3.3 && c.x < 5.1 && c.y > 5.3; // bridge balustrade
    (front || stair || bridge ? near : far).push(idx.getX(i), idx.getX(i + 1), idx.getX(i + 2));
  }
  if (!near.length) return;
  const g2 = g.clone(); g2.setIndex(near);
  g.setIndex(far);
  const m2 = new THREE.Mesh(g2, new THREE.MeshPhysicalMaterial({
    name: 'glass_foyer', color: 0xf6fbfb, metalness: 0, roughness: 0.015, transmission: 1, thickness: 0.02, ior: 1.5,
    envMapIntensity: 1.0, specularIntensity: 1 }));
  m2.name = 'glass_foyer';
  mesh.parent.add(m2); m2.position.copy(mesh.position); m2.quaternion.copy(mesh.quaternion); m2.scale.copy(mesh.scale);
}

const loader = new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).setKTX2Loader(ktx2);
const gltf = await loader.parseAsync(await modelBlob.arrayBuffer(), './');
const meshes = [];
gltf.scene.traverse(o => { if (o.isMesh) meshes.push(o); });
meshes.forEach(restyle);
scene.add(gltf.scene);

// ---------------------------------------------------------------- reflection probes
// Polished marble, walnut, brass and water should mirror their surroundings, not just the sky. At load
// the scene is photographed into a cube map from inside each space (it is static, so once is enough),
// and each surface looks its reflection up with box projection: the reflected ray is traced to the
// walls of the room's box, so the window, sofa or house appears where it really is.
const BP_GLSL = `
uniform vec3 bpPos, bpMin, bpMax;
varying vec3 vBPW;
vec3 bpDir( vec3 v ) {
  if ( any( lessThan( vBPW, bpMin ) ) || any( greaterThan( vBPW, bpMax ) ) ) return v;
  vec3 t = max( ( bpMax - vBPW ) / v, ( bpMin - vBPW ) / v );
  float d = min( min( t.x, t.y ), t.z );
  return normalize( vBPW + v * d - bpPos );
}`;
const BP_CHUNK = THREE.ShaderChunk.envmap_physical_pars_fragment.replace(
  'reflectVec = transformDirectionByInverseViewMatrix( reflectVec, viewMatrix );',
  'reflectVec = bpDir( transformDirectionByInverseViewMatrix( reflectVec, viewMatrix ) );');
const boxB = (x0, x1, y0, y1, z0, z1) => [new THREE.Vector3(x0, z0, -y1), new THREE.Vector3(x1, z1, -y0)];
function makeProbe(id, at, box, size) {
  const rt = new THREE.WebGLCubeRenderTarget(size, { type: THREE.HalfFloatType });
  const cam = new THREE.CubeCamera(0.05, 1100, rt);
  cam.position.copy(at);
  cam.update(renderer, scene);
  const env = pmrem.fromCubemap(rt.texture).texture;
  rt.dispose();
  return { id, env, pos: at.clone(), min: box[0], max: box[1] };
}
function useProbe(m, p) {
  const prev = m.onBeforeCompile, prevKey = m.customProgramCacheKey;
  m.envMap = p.env;
  m.onBeforeCompile = (sh, r) => {
    if (prev) prev.call(m, sh, r);
    Object.assign(sh.uniforms, { bpPos: { value: p.pos }, bpMin: { value: p.min }, bpMax: { value: p.max } });
    sh.vertexShader = 'varying vec3 vBPW;\n' + sh.vertexShader.replace('#include <project_vertex>',
      '#include <project_vertex>\n\tvBPW = ( modelMatrix * vec4( transformed, 1.0 ) ).xyz;');
    sh.fragmentShader = sh.fragmentShader.replace('#include <common>', '#include <common>\n' + BP_GLSL)
      .replace('#include <envmap_physical_pars_fragment>', BP_CHUNK);
  };
  m.customProgramCacheKey = () => (prevKey ? prevKey.call(m) : '') + '|probe-' + p.id;
  m.needsUpdate = true;
}
{
  const size = smallMaps ? 256 : 1024;
  // ground floor: the open plan from wall to wall, floor to ceiling (Blender coordinates)
  const inside = makeProbe('in', B(0, 0, 2.0), boxB(-22, 22, -8, 8, 0.6, 5.0), size);
  // pool terrace: bounded by the rear facade, the garden hedges and the treetops
  const pool = makeProbe('pool', B(-2, 20, 1.6), boxB(-32, 32, 8, 76, 0, 30), size);
  const IN = /_in$|^marble_floor$|^walnut$|^props|^metal_black$|^gold$|^fabric/;
  const POOL = /^water$|^pool_tile$|^marble_white$|^marble_dark$|^travertine$|^teak$/;
  for (const mesh of meshes) {
    const m = mesh.material, n = mesh.name || m.name;
    if (!m || !m.isMeshStandardMaterial) continue;
    if (IN.test(n) || IN.test(m.name)) useProbe(m, inside);
    else if (POOL.test(n) || POOL.test(m.name)) useProbe(m, pool);
  }
}
renderer.compile(scene, camera);
// Upload every texture to the GPU now, behind the loading screen: with full-resolution lightmaps and
// textures, uploading them the first time they came into view stalled single frames for up to a second.
{
  const seen = new Set();
  scene.traverse(o => {
    if (!o.isMesh) return;
    for (const m of [].concat(o.material)) for (const k in m) {
      const t = m[k];
      if (t && t.isTexture && !seen.has(t)) { seen.add(t); renderer.initTexture(t); }
    }
  });
}

// ---------------------------------------------------------------- smooth scrolling
// Lenis turns stepped mouse-wheel input into one continuous glide; the camera reads the smoothed value.
// Slow, soft scrolling: each wheel notch moves the page less (0.45) and glides out longer (lerp 0.06).
const lenis = new Lenis({ lerp: 0.06, wheelMultiplier: 0.45, smoothWheel: true, syncTouch: false, autoRaf: false });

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
const CAM_EASE = 3;   // camera follows the scroll with a ~0.3 s glide (was 7): smooths wheel steps and scrollbar drags
let inShade = 0;
const tgt = new THREE.Vector3(), side = new THREE.Vector3(), up = new THREE.Vector3(0, 1, 0), dir = new THREE.Vector3();
const timer = new THREE.Timer();
let frames = 0, acc = 0;

// Two-point perspective, as architectural photographers shoot: the camera stays level so walls and
// columns stay vertical, and the lens shifts (like a tilt-shift lens) to frame what it looks at.
// Fully corrected up to 20 deg of tilt, fading out by 35 deg so steep aerials keep natural perspective.
const look = new THREE.Vector3();
const SHIFT_FULL = THREE.MathUtils.degToRad(20), SHIFT_NONE = THREE.MathUtils.degToRad(35);
function aim(target) {
  dir.copy(target).sub(camera.position);
  const h = Math.hypot(dir.x, dir.z);
  const pitch = Math.atan2(dir.y, h);
  const s = Math.min(1, Math.max(0, (Math.abs(pitch) - SHIFT_FULL) / (SHIFT_NONE - SHIFT_FULL)));
  const tilt = pitch * s * s * (3 - 2 * s);                  // 0 = level camera, pitch = ordinary tilt
  look.set(camera.position.x + dir.x, camera.position.y + h * Math.tan(tilt), camera.position.z + dir.z);
  camera.lookAt(look);
  const e = camera.projectionMatrix.elements;
  e[9] = e[5] * Math.tan(pitch - tilt);                       // lens shift puts the target back in frame
  camera.projectionMatrixInverse.copy(camera.projectionMatrix).invert();
}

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
  cShown += (st.c - cShown) * (1 - Math.exp(-dt * CAM_EASE));
  place(cShown);
  focusD += (camera.position.distanceTo(tgt) - focusD) * (1 - Math.exp(-dt * 4));
  // a little look-around with the pointer (off when the system asks for reduced motion)
  mouseS.lerp(mouse, 1 - Math.exp(-dt * 2.5));
  if (!reduce) {
    dir.copy(tgt).sub(camera.position);
    const d = dir.length();
    side.crossVectors(dir, up).normalize();
    tgt.addScaledVector(side, mouseS.x * d * 0.1).addScaledVector(up, -mouseS.y * d * 0.06);
  }
  aim(tgt);
  // eyes adjust indoors, like a camera's auto exposure
  const cp = camera.position;
  const inside = Math.abs(cp.x) < 22 && Math.abs(cp.z) < 8 && cp.y < 10 ? 1 : 0;
  inShade += (inside - inShade) * (1 - Math.exp(-dt * 2.2));
  renderer.toneMappingExposure = 1.0 + 0.3 * inShade;
  wn.offset.set(time * 0.012, time * 0.008);
  uTime.value = time;
  // depth of field only while resting at a chapter stop (never under reduced motion)
  const atStop = !reduce && (st.f < 0.26 || st.i === sections.length - 1) && Math.abs(cShown - st.c) < 1.5 ? 1 : 0;
  dofS += (atStop - dofS) * (1 - Math.exp(-dt * 2.5));
  renderer.getDrawingBufferSize(drawSize);
  dof.enabled = dofS > 0.02;
  dof.uniforms.amount.value = 0.55 * dofS; dof.uniforms.focus.value = focusD;
  dof.uniforms.res.value.copy(drawSize); dof.uniforms.maxR.value = 5.0 * drawSize.y / 1440;
  film.uniforms.res.value.copy(drawSize); film.uniforms.time.value = time;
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
  // (no raising: see maxDpr)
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
} catch (err) { fail(err); }
