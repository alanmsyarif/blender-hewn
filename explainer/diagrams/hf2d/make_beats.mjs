// Writes out/hero2d_<name>.beats.json for the six 2D hero animations : the frame of every word, tap, whoosh, sparkle and pixel.
// The list is the one the animation itself draws from (FX events + kinetic-type words + a few hand-placed moves, see scenes.js), so the
// sound and the picture cannot drift apart.  frame = round(t * fps), halves rounding up (JavaScript Math.round).
//
// usage : PUPPETEER_EXECUTABLE_PATH=/path/to/chrome [PUPPETEER_CORE=/path/to/puppeteer-core/lib/puppeteer/puppeteer-core.js] node make_beats.mjs [outDir]
import http from 'http'; import fs from 'fs'; import path from 'path'; import { fileURLToPath } from 'url';

const here = path.dirname(fileURLToPath(import.meta.url));
const outDir = path.resolve(process.argv[2] || path.join(here, '..', 'out'));
const puppeteer = (await import(process.env.PUPPETEER_CORE || 'puppeteer-core')).default;
const FPS = 30;
const mime = { '.html': 'text/html', '.js': 'text/javascript', '.ttf': 'font/ttf', '.json': 'application/json' };
const srv = http.createServer((req, res) => {
  const f = path.join(here, decodeURIComponent(req.url.split('?')[0]));
  fs.readFile(f, (e, b) => { if (e) { res.writeHead(404); res.end(); return; } res.writeHead(200, { 'content-type': mime[path.extname(f)] || 'application/octet-stream' }); res.end(b); });
}).listen(0);
const browser = await puppeteer.launch({ executablePath: process.env.PUPPETEER_EXECUTABLE_PATH, headless: true, args: ['--no-sandbox'] });
const TITLES = { busted: 'Busted : ordinary parallax stops every line on the smooth skin', fix: 'The fix : Hewn lets the line slip past the last stone', pixels: 'Pixel by pixel : the row of the picture at the limb' };

// raw event -> one beat, or null for unlabelled decoration (puffs, extra sparks, speed lines)
function classify(b) {
  const label = String(b.label || '');
  if (b.kind === 'word') return { kind: 'word', label };
  const m = label.match(/^(tap|whoosh|sparkle)\b:?\s*(.*)$/i);
  if (!m) return b.kind === 'tap' || b.kind === 'whoosh' ? { kind: b.kind, label } : null;
  const what = m[2] || m[1];
  const num = what.match(/\b(3\d\d)\b/);
  if (m[1] === 'tap' && (/\bpixel\b/i.test(what) || /^line \d+ stops/.test(what))) return { kind: 'pixel', label: what, ...(num ? { pixel: +num[1] } : {}) };
  return { kind: m[1].toLowerCase(), label: what };
}

const pages = ['busted', 'busted_vertical', 'fix', 'fix_vertical', 'pixels', 'pixels_vertical'];
for (const key of pages) {
  const pg = await browser.newPage();
  pg.on('pageerror', (e) => console.error('pageerror', key, e.message));
  await pg.goto(`http://localhost:${srv.address().port}/${key}.html`, { waitUntil: 'load' });
  await pg.waitForFunction('window.__built', { timeout: 60000 });
  const { raw, cfg } = await pg.evaluate(async (k) => {
    const { BEATS } = await import('./assets/beats.js');
    const c = BEATS[k];
    return { raw: window.__built[0].S.beats(), cfg: { id: c.id, W: c.W, H: c.H, duration: c.duration } };
  }, key);
  await pg.close();
  const frames = Math.round(cfg.duration * FPS), out = [];
  for (const b of raw.slice().sort((a, c) => a.t - c.t)) {
    const c = classify(b);
    if (!c) continue;
    const t = Math.round(b.t * 1000) / 1000, frame = Math.round(t * FPS);
    if (t < 0 || frame >= frames) continue;
    if (out.some((o) => o.kind === c.kind && o.label === c.label && Math.abs(o.t - t) < 0.1)) continue;      // the same cue drawn by two particle groups
    out.push({ t, frame, ...c });
  }
  out.sort((a, c) => a.t - c.t || a.kind.localeCompare(c.kind));
  const name = `hero2d_${key}`, base = key.replace('_vertical', '');
  const doc = {
    animation: name, title: TITLES[base] + (key.endsWith('vertical') ? ' (vertical 1080x1920)' : ' (1920x1080)'), video: `${name}.mp4`, size: [cfg.W, cfg.H],
    fps: FPS, duration_s: cfg.duration, frames,
    note: 'frame = round(t * fps) with halves rounding up, taken from the same event list that draws the particles and the words. kinds : word (a kinetic word lands), tap (a hit, a landing, a label pop), pixel (a pixel is painted or changes colour; "pixel" is the pixel number across the limb), whoosh (a fast move), sparkle (sky sparkles). Unlabelled decoration (dust, extra sparks, speed lines) is not listed.',
    beats: out,
  };
  fs.mkdirSync(outDir, { recursive: true });
  fs.writeFileSync(path.join(outDir, `${name}.beats.json`), JSON.stringify(doc, null, 1) + '\n');
  const cnt = {}; out.forEach((o) => (cnt[o.kind] = (cnt[o.kind] || 0) + 1));
  console.log(name, frames, 'frames', out.length, 'beats', JSON.stringify(cnt));
}
await browser.close(); srv.close();
