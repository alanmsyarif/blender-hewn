// Writes out/<name>.beats.json for the new-look pages (premium look) : the time and frame of every cue the animation itself draws from
// (headline words landing, the line leaving, a hit, the edge lighting up, the pixel turning sky ...), so that sound and picture cannot drift apart.
// Same file format and rule as make_beats.mjs : frame = round(t * fps), halves rounding up (JavaScript Math.round).
//
// usage : PUPPETEER_EXECUTABLE_PATH=/path/to/chrome [PUPPETEER_CORE=/path/to/puppeteer-core/lib/puppeteer/puppeteer-core.js] node make_beats3.mjs [outDir] [page,page,...]
//         pages : fix3 (the 8 s motion test), hero3_busted, hero3_fix, hero3_pixels (the three final landscape clips), hero3_busted_vertical, hero3_fix_vertical
//         default : the three final landscape clips
import http from 'http'; import fs from 'fs'; import path from 'path'; import { fileURLToPath } from 'url';

const here = path.dirname(fileURLToPath(import.meta.url));
const outDir = path.resolve(process.argv[2] || path.join(here, '..', 'out'));
const pages = (process.argv[3] || 'hero3_busted,hero3_fix,hero3_pixels').split(',');
const puppeteer = (await import(process.env.PUPPETEER_CORE || 'puppeteer-core')).default;
const FPS = 30;
const mime = { '.html': 'text/html', '.js': 'text/javascript', '.ttf': 'font/ttf', '.json': 'application/json', '.jpg': 'image/jpeg', '.png': 'image/png' };
const srv = http.createServer((req, res) => {
  const f = path.join(here, decodeURIComponent(req.url.split('?')[0]));
  fs.readFile(f, (e, b) => { if (e) { res.writeHead(404); res.end(); return; } res.writeHead(200, { 'content-type': mime[path.extname(f)] || 'application/octet-stream' }); res.end(b); });
}).listen(0);
const browser = await puppeteer.launch({ executablePath: process.env.PUPPETEER_EXECUTABLE_PATH, headless: true, args: ['--no-sandbox'] });
const FILES = {
  fix3: ['motion3_fix', 'The fix (premium look, 8 s motion test) : Hewn lets the line slip past the last stone', 'motion3_fix.mp4'],
  hero3_busted: ['hero3_busted', 'Busted (final clip, premium look) : ordinary parallax stops every line on the smooth skin', 'hero3_busted.mp4'],
  hero3_fix: ['hero3_fix', 'The fix (final clip, premium look) : Hewn lets the line slip past the last stone', 'hero3_fix.mp4'],
  hero3_pixels: ['hero3_pixels', 'Pixel by pixel (final clip, premium look) : the row of the picture at the limb', 'hero3_pixels.mp4'],
  hero3_busted_vertical: ['hero3_busted_vertical', 'Busted (final clip, vertical, premium look) : ordinary parallax stops every line on the smooth skin', 'hero3_busted_vertical.mp4'],
  hero3_fix_vertical: ['hero3_fix_vertical', 'The fix (final clip, vertical, premium look) : Hewn lets the line slip past the last stone', 'hero3_fix_vertical.mp4'],
};
// scene cue kinds -> the kinds of the old beats files (word, tap, pixel, whoosh, sparkle) : the sound design reads one vocabulary
const KIND = { type: 'word', cut: 'whoosh', launch: 'whoosh', sweep: 'whoosh', return: 'whoosh', cross: 'tap', near: 'tap', hit: 'tap', tile: 'tap', flip: 'tap' };

for (const key of pages) {
  const pg = await browser.newPage();
  await pg.setViewport({ width: 1920, height: 1080 });
  pg.on('pageerror', (e) => console.error('pageerror', key, e.message));
  await pg.goto(`http://localhost:${srv.address().port}/${key}.html`, { waitUntil: 'load' });
  await pg.waitForFunction('window.__S && window.__S.beats', { timeout: 60000 });
  const { raw, W, H, D } = await pg.evaluate(() => {
    const el = document.querySelector('[data-composition-id]');
    return { raw: window.__S.beats(), W: +el.dataset.width, H: +el.dataset.height, D: +el.dataset.duration };
  });
  await pg.close();
  const frames = Math.round(D * FPS), out = [];
  for (const b of raw.slice().sort((a, c) => a.t - c.t)) {
    const t = Math.round(b.t * 1000) / 1000, frame = Math.round(t * FPS);
    if (t < 0 || frame >= frames) continue;
    const num = String(b.label).match(/\bpixel (3\d\d)\b|\bline (3\d\d)\b/);
    // a pixel beat = the moment a pixel of the picture is decided or changes colour (the port's pixel number is in the label)
    const isPixel = (b.kind === 'flip' || b.kind === 'hit') && num;
    const beat = { t, frame, kind: isPixel ? 'pixel' : (KIND[b.kind] || b.kind), label: String(b.label) };
    if (isPixel) beat.pixel = +(num[1] || num[2]);
    out.push(beat);
  }
  out.sort((a, c) => a.t - c.t || a.kind.localeCompare(c.kind));
  const [name, title, video] = FILES[key];
  const doc = {
    animation: name, title: FILES[key][1] + ` (${W}x${H})`, video, size: [W, H], fps: FPS, duration_s: D, frames,
    note: 'frame = round(t * fps) with halves rounding up, taken from the same cue list that draws the lines and the words. kinds : word (a headline word lands), tap (a hit, a crossing, a label), pixel (a pixel of the picture is decided or changes colour; "pixel" is its number across the limb), whoosh (a fast move or sweep). Decoration (glows, hatch, grain) is not listed.',
    beats: out,
  };
  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(path.join(outDir, `${name}.beats.json`), JSON.stringify(doc, null, 1) + '\n');
  const cnt = {}; out.forEach((o) => (cnt[o.kind] = (cnt[o.kind] || 0) + 1));
  console.log(name, frames, 'frames', out.length, 'beats', JSON.stringify(cnt));
}
await browser.close(); srv.close();
