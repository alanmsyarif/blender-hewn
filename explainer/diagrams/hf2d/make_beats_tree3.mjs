// out/tree3_puppet.beats.json, out/tree3_how.beats.json (24 fps) : same format as make_beats3.mjs. usage: PUPPETEER_EXECUTABLE_PATH=... PUPPETEER_CORE=.../puppeteer-core/lib/puppeteer/puppeteer-core.js node make_beats_tree3.mjs
import http from 'http'; import fs from 'fs'; import path from 'path'; import { fileURLToPath } from 'url';
const here = path.dirname(fileURLToPath(import.meta.url)), out = path.join(here, '..', 'out'), FPS = 24;
const puppeteer = (await import(process.env.PUPPETEER_CORE || 'puppeteer-core')).default;
const mime = { '.html': 'text/html', '.js': 'text/javascript', '.ttf': 'font/ttf', '.jpg': 'image/jpeg', '.png': 'image/png' };
const srv = http.createServer((q, r) => { const f = path.join(here, decodeURIComponent(q.url.split('?')[0])); fs.readFile(f, (e, b) => { if (e) { r.writeHead(404); r.end(); return; } r.writeHead(200, { 'content-type': mime[path.extname(f)] || 'application/octet-stream' }); r.end(b); }); }).listen(0);
const browser = await puppeteer.launch({ executablePath: process.env.PUPPETEER_EXECUTABLE_PATH, headless: true, args: ['--no-sandbox'] });
const KIND = { type: 'word', cut: 'whoosh', sweep: 'whoosh', cross: 'tap', hit: 'tap', flip: 'tap' };
for (const [name, D, title] of [['tree3_puppet', 6.32, 'This Tree Is Lying to You : shadow puppet (premium look)'], ['tree3_how', 7.14, 'This Tree Is Lying to You : every pixel on the edge asks one question (premium look)']]) {
  const pg = await browser.newPage(); await pg.setViewport({ width: 1920, height: 1080 });
  pg.on('pageerror', (e) => console.error(name, e.message));
  await pg.goto(`http://localhost:${srv.address().port}/${name}.html`, { waitUntil: 'load' });
  await pg.waitForFunction('window.__S && window.__S.beats', { timeout: 60000 });
  const raw = await pg.evaluate(() => window.__S.beats()); await pg.close();
  const frames = Math.round(D * FPS);
  const beats = raw.slice().sort((a, b) => a.t - b.t).map((b) => ({ t: Math.round(b.t * 1000) / 1000, frame: Math.round(b.t * FPS), kind: KIND[b.kind] || b.kind, label: b.label })).filter((b) => b.frame < frames);
  fs.writeFileSync(path.join(out, `${name}.beats.json`), JSON.stringify({ animation: name, title, video: `${name}.mp4`, size: [1920, 1080], fps: FPS, duration_s: D, frames,
    note: 'frame = round(t * fps) with halves rounding up, from the same cue list that draws the clip. kinds : word (a label lands), tap (a hit / a pixel decided / a paint stroke), whoosh (a fast move or sweep), flip (a pixel turns sky). The clip is 24 fps ; 6.32 s and 7.14 s are not whole frame counts, the mp4 holds ' + frames + ' frames (the voice-over ends inside the last frame).', beats }, null, 1) + '\n');
  console.log(name, beats.length, 'beats');
}
await browser.close(); srv.close();
