// Load a site folder and report whether the error screen appears (used to test failure handling).
import http from 'node:http'; import fs from 'node:fs'; import path from 'node:path';
import puppeteer from 'puppeteer-core';
const SITE = path.resolve(process.argv[2]);
const out = process.argv[3];
const mobile = process.argv.includes('--mobile');
const T = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.json': 'application/json', '.wasm': 'application/wasm' };
const reqs = [];
const srv = http.createServer((q, r) => { let p = decodeURIComponent(new URL(q.url, 'http://x').pathname); if (p.endsWith('/')) p += 'index.html';
  reqs.push(p); const f = path.join(SITE, p); if (!fs.existsSync(f)) { r.writeHead(404); r.end(); return; }
  r.writeHead(200, { 'Content-Type': T[path.extname(f)] || 'application/octet-stream' }); fs.createReadStream(f).pipe(r); }).listen(0);
const b = await puppeteer.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: 'new', args: ['--use-angle=d3d11', '--enable-gpu', '--ignore-gpu-blocklist'] });
const pg = await b.newPage();
if (mobile) await pg.emulate({ viewport: { width: 390, height: 844, deviceScaleFactor: 3, isMobile: true, hasTouch: true },
  userAgent: 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1' });
else await pg.setViewport({ width: 1280, height: 800 });
await pg.goto(`http://localhost:${srv.address().port}/`);
await pg.waitForFunction('window.__ready === true || document.body.classList.contains("failed")', { timeout: 120000 });
await new Promise(r => setTimeout(r, 1500));
console.log('failed:', await pg.evaluate(() => document.body.classList.contains('failed')), '| status:', await pg.evaluate(() => document.getElementById('status').innerText));
console.log('lightmap requests:', reqs.filter(r => r.includes('/lm/')).slice(0, 4).join(' '));
if (out) await pg.screenshot({ path: out });
await b.close(); srv.close();
