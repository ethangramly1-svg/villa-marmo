// Measure how the camera moves under real wheel input: steady scrolling and a hard flick.
//
//   node tools/scrolltest.mjs
//
// Prints the camera's speed (in "stops per second" and metres per second) sampled every 100 ms, so
// you can see whether the pace is steady and capped.
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import puppeteer from 'puppeteer-core';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SITE = path.resolve(HERE, '../site');
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json',
  '.jpg': 'image/jpeg', '.webp': 'image/webp', '.png': 'image/png', '.ktx2': 'image/ktx2', '.wasm': 'application/wasm' };
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  if (p.endsWith('/')) p += 'index.html';
  const f = path.join(SITE, p);
  if (!f.startsWith(SITE) || !fs.existsSync(f)) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(f)] || 'application/octet-stream' });
  fs.createReadStream(f).pipe(res);
}).listen(0);

const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(f => fs.existsSync(f));
const browser = await puppeteer.launch({ executablePath: CHROME, headless: 'new',
  args: ['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist', '--window-size=1600,900',
         '--disable-background-timer-throttling', '--disable-renderer-backgrounding'] });
const page = await browser.newPage();
await page.setViewport({ width: 1600, height: 900 });
await (typeof page !== 'undefined' ? page : p).emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'no-preference' }]);
await page.goto(`http://localhost:${server.address().port}/`);
await page.waitForFunction('window.__ready === true', { timeout: 180000 });
await page.mouse.move(800, 450);

async function run(label, wheel) {
  await page.evaluate(() => { window.__tour.jump(0); });
  await new Promise(r => setTimeout(r, 1500));
  const rows = [];
  const sampler = (async () => {
    let prev = null;
    for (let k = 0; k < 160; k++) {
      const s = await page.evaluate(() => { const c = window.__tour.camera.position; return { x: c.x, y: c.y, z: c.z, sy: scrollY, t: performance.now() }; });
      if (prev) { const d = Math.hypot(s.x - prev.x, s.y - prev.y, s.z - prev.z); rows.push({ t: s.t, v: d / ((s.t - prev.t) / 1000), sy: s.sy }); }
      prev = s;
      await new Promise(r => setTimeout(r, 100));
    }
  })();
  await wheel();
  await sampler;
  const moving = rows.filter(r => r.v > 0.05);
  const vs = moving.map(r => r.v);
  const mean = vs.reduce((a, b) => a + b, 0) / Math.max(1, vs.length);
  const sd = Math.sqrt(vs.reduce((a, b) => a + (b - mean) ** 2, 0) / Math.max(1, vs.length));
  // frame-to-frame jumps in speed: what you feel as a stutter or surge
  let jerk = 0;
  for (let i = 1; i < moving.length; i++) jerk = Math.max(jerk, Math.abs(moving[i].v - moving[i - 1].v));
  console.log(`${label}: moving ${(moving.length / 10).toFixed(1)} s, speed mean ${mean.toFixed(2)} m/s, ` +
              `max ${Math.max(0, ...vs).toFixed(2)}, sd ${sd.toFixed(2)}, biggest 0.1 s change ${jerk.toFixed(2)}, ` +
              `scrolled ${rows.at(-1)?.sy.toFixed(0)} px`);
  console.log('  speed every 0.5 s:', rows.filter((_, i) => i % 5 === 0).map(r => r.v.toFixed(1)).join(' '));
}

// steady: one wheel notch (100 px) every 120 ms for 6 s, like someone scrolling calmly
await run('steady wheel', async () => { for (let i = 0; i < 50; i++) { await page.mouse.wheel({ deltaY: 100 }); await new Promise(r => setTimeout(r, 120)); } });
// flick: 30 fast notches in 0.6 s
await run('hard flick  ', async () => { for (let i = 0; i < 30; i++) { await page.mouse.wheel({ deltaY: 120 }); await new Promise(r => setTimeout(r, 20)); } });

await browser.close();
server.close();
