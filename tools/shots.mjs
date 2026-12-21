// Screenshot every chapter stop (and the mid-transition frame after it) in a real Chrome that renders
// with the machine's GPU, and measure the frame rate at each stop.
//
//   node tools/shots.mjs <label> [--site ../site] [--size 2560x1440] [--mobile]
//
// Writes tools/shots/<label>/NN_<chapter>[_mid].jpg, fps.json and contact.jpg (a contact sheet).
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import puppeteer from 'puppeteer-core';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const label = args[0] || 'shots';
const opt = (k, d) => { const i = args.indexOf(k); return i >= 0 ? args[i + 1] : d; };
const SITE = path.resolve(HERE, opt('--site', '../site'));
const [W, H] = opt('--size', '2560x1440').split('x').map(Number);
const mobile = args.includes('--mobile');
const OUT = path.join(HERE, 'shots', label);
fs.mkdirSync(OUT, { recursive: true });

const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json',
  '.jpg': 'image/jpeg', '.webp': 'image/webp', '.png': 'image/png', '.ktx2': 'image/ktx2', '.wasm': 'application/wasm',
  '.css': 'text/css', '.svg': 'image/svg+xml' };
const server = http.createServer((req, res) => {
  let p = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  if (p.endsWith('/')) p += 'index.html';
  const f = path.join(SITE, p);
  if (!f.startsWith(SITE) || !fs.existsSync(f)) { res.writeHead(404); res.end(); return; }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(f)] || 'application/octet-stream' });
  fs.createReadStream(f).pipe(res);
}).listen(0);
const port = server.address().port;

const CHROME = ['C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'].find(f => fs.existsSync(f));
const browser = await puppeteer.launch({
  executablePath: CHROME, headless: 'new',
  args: ['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist', '--enable-unsafe-swiftshader=false',
         `--window-size=${W},${H}`, '--disable-background-timer-throttling', '--disable-renderer-backgrounding'],
});
const page = await browser.newPage();
await page.setViewport({ width: W, height: H, deviceScaleFactor: 1, isMobile: mobile, hasTouch: mobile });
const logs = [];
page.on('console', m => logs.push(`${m.type()}: ${m.text()}`));
page.on('pageerror', e => logs.push(`pageerror: ${e.message}`));
await page.goto(`http://localhost:${port}/`, { waitUntil: 'load' });
await page.waitForFunction('window.__ready === true || document.body.classList.contains("failed")', { timeout: 180000 });
const gpu = await page.evaluate(() => {
  const gl = document.createElement('canvas').getContext('webgl2');
  const ext = gl && gl.getExtension('WEBGL_debug_renderer_info');
  return ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : 'unknown';
});
console.log('GPU:', gpu);
if (/swiftshader|llvmpipe/i.test(gpu)) console.warn('WARNING: software renderer, results do not reflect a real GPU');

const chapters = await page.evaluate(() => window.__tour.sections.map(s => s.dataset.name));
const res = { gpu, size: `${W}x${H}`, chapters: [] };
const settle = ms => new Promise(r => setTimeout(r, ms));
async function measure(ms) {
  return page.evaluate(ms => new Promise(done => {
    let n = 0; const t0 = performance.now(); let worst = 0, last = t0;
    const tick = t => { n++; worst = Math.max(worst, t - last); last = t;
      if (t - t0 < ms) requestAnimationFrame(tick); else done({ fps: n / ((t - t0) / 1000), worst_ms: worst,
        dpr: window.__tour.renderer.getPixelRatio() }); };
    requestAnimationFrame(tick);
  }), ms);
}
for (let i = 0; i < chapters.length; i++) {
  for (const mid of [false, true]) {
    if (mid && i === chapters.length - 1) continue;
    await page.evaluate((i, mid) => {
      const s = window.__tour.sections, top = s[i].offsetTop;
      const span = i < s.length - 1 ? s[i + 1].offsetTop - top : innerHeight;
      window.__tour.jump(top + span * (mid ? 0.64 : 0.12));
    }, i, mid);
    await settle(mid ? 900 : 1600);      // let adaptive resolution and fades settle
    const m = await measure(mid ? 1000 : 2500);
    const name = `${String(i + 1).padStart(2, '0')}_${chapters[i]}${mid ? '_mid' : ''}`;
    await page.screenshot({ path: path.join(OUT, name + '.jpg'), type: 'jpeg', quality: 88 });
    res.chapters.push({ name, ...m });
    console.log(name.padEnd(22), `${m.fps.toFixed(1)} fps`, `worst ${m.worst_ms.toFixed(0)} ms`, `dpr ${m.dpr.toFixed(2)}`);
  }
}
res.console = logs.filter(l => !l.startsWith('debug'));
fs.writeFileSync(path.join(OUT, 'fps.json'), JSON.stringify(res, null, 1));
if (res.console.some(l => /error/i.test(l))) console.log('console errors:\n' + res.console.join('\n'));
await browser.close();
server.close();
