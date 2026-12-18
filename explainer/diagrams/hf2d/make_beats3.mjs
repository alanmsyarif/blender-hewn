// Writes out/<name>.beats.json for the new-look pages (premium look) : the time and frame of every cue the animation itself draws from
// (headline words landing, the line leaving, a hit, the edge lighting up, the pixel turning sky ...), so that sound and picture cannot drift apart.
// Same file format and rule as make_beats.mjs : frame = round(t * fps), halves rounding up (JavaScript Math.round).
//
// usage : PUPPETEER_EXECUTABLE_PATH=/path/to/chrome [PUPPETEER_CORE=/path/to/puppeteer-core/lib/puppeteer/puppeteer-core.js] node make_beats3.mjs [outDir] [page,page,...]
//         pages : fix3 (the 8 s motion test), hero3_busted, hero3_fix, hero3_pixels (the three final landscape clips), hero3_busted_vertical, hero3_fix_vertical
//         default : the three final landscape clips
//         The vertical pages (hero3_*_vertical) also get out/<name>.layout.json : the box of every headline and label while it is visible (the page is run frame by frame,
//         the elements that are on screen at that frame are measured), so that the safe zones of a phone (the top 18 % and the bottom 25 % of the frame stay free of text,
//         the headlines sit in the band y 380-900, every text stays in the columns TikTok, Reels and Shorts leave clear : x 120..888, and x 120..780 for the labels, which sit
//         low in the frame) are checked on what the page really draws, not on what its source says.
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
  const vertical = key.endsWith('_vertical');
  await pg.setViewport(vertical ? { width: 1080, height: 1920 } : { width: 1920, height: 1080 });
  pg.on('pageerror', (e) => console.error('pageerror', key, e.message));
  await pg.goto(`http://localhost:${srv.address().port}/${key}.html`, { waitUntil: 'load' });
  await pg.waitForFunction('window.__S && window.__S.beats', { timeout: 60000 });
  const { raw, W, H, D } = await pg.evaluate(() => {
    const el = document.querySelector('[data-composition-id]');
    return { raw: window.__S.beats(), W: +el.dataset.width, H: +el.dataset.height, D: +el.dataset.duration };
  });
  // vertical pages : measure every text element on every frame (headline words, mono labels) ; the union of the boxes while it is visible is what is kept
  let layout = null;
  if (vertical) {
    layout = await pg.evaluate((frames) => {
      const S = window.__S, hud = S.w.hud, root = hud.root;
      const heads = hud.items.filter((it) => it.kind === 'headline'), boxes = new Set(heads.map((it) => it.box));
      const acc = new Map();
      const add = (key, kind, text, t, r) => {
        let a = acc.get(key);
        if (!a) { a = { kind, text, t0: t, t1: t, box: [r.left, r.top, r.right, r.bottom] }; acc.set(key, a); }
        a.t0 = Math.min(a.t0, t); a.t1 = Math.max(a.t1, t);
        a.box = [Math.min(a.box[0], r.left), Math.min(a.box[1], r.top), Math.max(a.box[2], r.right), Math.max(a.box[3], r.bottom)];
      };
      for (let i = 0; i <= frames; i++) {
        const t = i / 30;
        window.__renderAt(t);
        heads.forEach((it, k) => {
          for (const w of it.words) {
            if (parseFloat(w.el.style.opacity || '0') < 0.04) continue;
            add('h' + k, 'headline', hud.beats[k].label, t, w.el.getBoundingClientRect());
          }
        });
        Array.from(root.children).forEach((c, k) => {
          if (boxes.has(c) || !c.textContent.trim()) return;
          if (parseFloat(c.style.opacity || '0') < 0.04) return;
          add('l' + k, 'label', c.textContent.trim(), t, c.getBoundingClientRect());
        });
      }
      return Array.from(acc.values());
    }, Math.round(D * 30));
  }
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
  if (layout) {
    const r1 = (v) => Math.round(v * 10) / 10;
    const ldoc = {
      animation: name, size: [W, H], fps: FPS, frames,
      safe: { top: Math.round(H * 0.18), bottom: Math.round(H * 0.75), headline_band: [380, 900], headline_x: [120, 888], label_x: [120, 780] },
      note: 'box = [x0, y0, x1, y1] in px, the union of the boxes of the element over the frames where it is visible (opacity >= 0.04) ; t0 / t1 = the first and last such time (s). headline : the words of one headline. label : a mono label (callouts, the pixel tile).',
      text: layout.map((a) => ({ kind: a.kind, text: a.text, t0: r1(a.t0 * 100) / 100, t1: r1(a.t1 * 100) / 100, box: a.box.map(r1) })).sort((a, c) => a.t0 - c.t0),
    };
    fs.writeFileSync(path.join(outDir, `${name}.layout.json`), JSON.stringify(ldoc, null, 1) + '\n');
    console.log(name, 'layout :', ldoc.text.length, 'text elements ; y range', Math.min(...ldoc.text.map((a) => a.box[1])), '..', Math.max(...ldoc.text.map((a) => a.box[3])));
  }
}
await browser.close(); srv.close();
