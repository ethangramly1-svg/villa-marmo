// Frame-by-frame smoothness of the camera under real input: mouse-wheel notches and a scrollbar drag.
//
//   node tools/smoothtest.mjs
//
// Records the camera position on every animation frame. "jitter" is the average frame-to-frame change
// in speed relative to the average speed (0 = perfectly even motion); "stalls" counts frames where the
// camera nearly stops in the middle of a move (what reads as stutter).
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
await page.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'no-preference' }]);
await page.goto(`http://localhost:${server.address().port}/${process.argv[2] || ''}`);
await page.waitForFunction('window.__ready === true', { timeout: 180000 });
await page.mouse.move(800, 450);
const sleep = ms => new Promise(r => setTimeout(r, ms));

async function run(label, input) {
  await page.evaluate(() => window.__tour.jump(window.__tour.sections[1].offsetTop + 10));
  await sleep(2500);
  await page.evaluate(() => {
    window.__trace = [];
    const rec = t => { const c = window.__tour.camera.position; window.__trace.push([t, c.x, c.y, c.z]); if (window.__trace.length < 2400) requestAnimationFrame(rec); };
    requestAnimationFrame(rec);
  });
  await input();
  await sleep(4000);
  const tr = await page.evaluate(() => { const t = window.__trace; window.__trace = []; return t; });
  const v = [];
  for (let i = 1; i < tr.length; i++) {
    const dt = (tr[i][0] - tr[i - 1][0]) / 1000;
    if (dt <= 0) continue;
    v.push(Math.hypot(tr[i][1] - tr[i - 1][1], tr[i][2] - tr[i - 1][2], tr[i][3] - tr[i - 1][3]) / dt);
  }
  const peak = Math.max(...v);
  const moving = v.map((x, i) => [x, i]).filter(([x]) => x > peak * 0.15);
  const first = moving[0]?.[1] ?? 0, last = moving.at(-1)?.[1] ?? 0;
  const span = v.slice(first, last + 1);
  const mean = span.reduce((a, b) => a + b, 0) / Math.max(1, span.length);
  let d = 0; for (let i = 1; i < span.length; i++) d += Math.abs(span[i] - span[i - 1]);
  const jitter = d / Math.max(1, span.length - 1) / Math.max(1e-6, mean);
  const stalls = span.filter(x => x < mean * 0.25).length;
  console.log(`${label}: ${span.length} frames moving, mean ${mean.toFixed(1)} m/s, peak ${peak.toFixed(1)}, ` +
              `jitter ${(jitter * 100).toFixed(1)}%, stalls ${stalls}`);
}

// a person turning the wheel: bursts of 3-5 notches, ~70 ms apart, with short pauses
await run('wheel  ', async () => {
  for (let b = 0; b < 6; b++) {
    for (let n = 0; n < 4; n++) { await page.mouse.wheel({ deltaY: 100 }); await sleep(70); }
    await sleep(250);
  }
});
// dragging the scrollbar thumb: the page jumps a little on every mouse move (~60 Hz)
await run('drag   ', async () => {
  await page.evaluate(async () => {
    const y0 = scrollY;
    for (let i = 0; i < 90; i++) { window.scrollTo(0, y0 + i * 25); await new Promise(r => setTimeout(r, 16)); }
  });
});

await browser.close();
server.close();
