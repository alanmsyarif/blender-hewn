// "For every pixel on the edge, Hewn asks one question. Does this line of sight really hit bark, or slip past it into the fog?"  (7.14 s)
// Zoom from the real edge into its pixels -> a column of pixels becomes the camera -> lines of sight meet a slice of real bark relief ->
// hit = the pixel takes the bark colour ; slip = it turns sky, then fog -> the outline those pixels make follows the bark (sky line).
import { K, grade, hex } from './look.js';
import { Stage, Label, loadImg, mkCanvas, ez, seg, rgba, FOG, camXform, toScreen, bloomStroke, pathPoly } from './tree3_common.js';
import { clamp, lerp, rng } from '../kit.js';

export const D = 7.14;
const CELL = 8, ZF = 8, FOCUS = [120, 52];        // photo cells of 8 px, final zoom 8 (64 px per cell), the cell at the edge we zoom into
const CAMX = 330, N = 9, Y0 = 370, DY = 34, TILE = 30;
const SKY = K.sky, CHALK = K.chalk;
// a slice of real bark relief : crest line, left to right (screen px) ; the bark is below it
const CREST = [[860, 800], [905, 756], [930, 720], [946, 742], [985, 676], [1010, 640], [1024, 652], [1050, 560], [1064, 540], [1082, 556], [1098, 500], [1126, 482], [1150, 510], [1168, 492], [1186, 466], [1204, 486], [1222, 478], [1246, 500], [1270, 470], [1300, 452], [1322, 446], [1348, 462], [1366, 470], [1390, 500], [1410, 530], [1450, 580], [1500, 640], [1560, 700], [1640, 760], [1740, 800], [1900, 840]];
const yt = (x) => {
  if (x <= CREST[0][0]) return 1e9;
  for (let i = 1; i < CREST.length; i++) if (x <= CREST[i][0]) { const a = CREST[i - 1], b = CREST[i], u = (x - a[0]) / (b[0] - a[0]); return a[1] + (b[1] - a[1]) * u; }
  return 1e9;
};
function trace(y) {                       // first contact of the horizontal line of sight at height y, or the closest it passes
  let best = { d: 1e9, x: 0 };
  for (let x = CAMX + 20; x <= 1900; x += 0.5) {
    const t = yt(x);
    if (y > t) return { hit: true, x, y };
    if (t - y < best.d) best = { d: t - y, x };
  }
  return { hit: false, x: 1900, y, gx: best.x, gy: y + best.d, clear: best.d };
}

export async function makeHow(div, W, H, L) {
  const st = new Stage(div, W, H);
  const [photo, barkImg] = await Promise.all([loadImg('assets/p3/edge_hewn_ref.jpg'), loadImg('assets/p3/bark_v0.jpg')]);
  // the picture's pixels : the photo reduced to 8 px cells
  const small = mkCanvas(240, 135), sg = small.getContext('2d', { willReadFrequently: true });
  sg.drawImage(photo, 0, 0, 240, 135); const px = sg.getImageData(0, 0, 240, 135).data;
  const cellCol = (c, r) => { const i = (r * 240 + c) * 4; const gm = (v) => Math.min(255, 255 * Math.pow(v / 255, 0.82) * 0.9); return `rgb(${gm(px[i]) | 0},${gm(px[i + 1]) | 0},${gm(px[i + 2]) | 0})`; };
  const lum = (c, r) => { const i = (r * 240 + c) * 4; return 0.2126 * px[i] + 0.7152 * px[i + 1] + 0.0722 * px[i + 2]; };
  const edgeCol = (r) => { for (let c = 60; c < 230; c++) if (lum(c, r) > 140 && lum(c + 1, r) > 130 && lum(c + 2, r) > 130) return c; return FOCUS[0]; };
  // the colour a pixel takes when the line really hits bark : the mean of the bark (graded the way STYLE3 grades stone)
  const bc = mkCanvas(8, 8), bg = bc.getContext('2d'); bg.drawImage(barkImg, 0, 0, 8, 8); const bd = bg.getImageData(0, 0, 8, 8).data; let m = [0, 0, 0];
  for (let i = 0; i < 64; i++) { m[0] += bd[i * 4] / 64; m[1] += bd[i * 4 + 1] / 64; m[2] += bd[i * 4 + 2] / 64; }
  const BARK = hex(m.map((v) => Math.min(255, v * 1.7 + 14))), BARKA = hex(m.map((v) => Math.min(255, v * 2.0 + 30)));
  const tex = mkCanvas(1100, 760), tg = tex.getContext('2d');          // the bark texture : a crop of the real render, lifted
  tg.filter = 'brightness(2.6) contrast(1.12) saturate(0.9)'; tg.drawImage(photo, 0, 200, 800, 553, 0, 0, 1100, 760); tg.filter = 'none';

  // ---- the lines of sight (one per pixel of the column) and what they meet
  const pix = Array.from({ length: N }, (_, i) => ({ i, y: Y0 + DY * i, ...trace(Y0 + DY * i) }));
  const EX_HIT = 4, EX_SLIP = 2;
  const volley0 = 2.42, vstep = 0.085, TRAVEL = 0.46;
  const exHit = { t0: 3.3, t1: 4.3 }, exSlip = { t0: 5.32, t1: 6.24 };
  const ripple0 = 6.08, rstep = 0.065;
  const sweep = { t0: 6.3, t1: 7.0 };
  const others = pix.filter((p) => p.i !== EX_HIT && p.i !== EX_SLIP);
  others.forEach((p, k) => { p.tres = ripple0 + k * rstep; });
  pix[EX_HIT].tres = 4.34; pix[EX_SLIP].tres = 6.1;
  const lbHit = new Label(st, 'hit'), lbSlip = new Label(st, 'slips past', 26, SKY), lbOut = new Label(st, 'outline follows the bark', 26, SKY);
  const beats = [
    { kind: 'whoosh', t: 0.0, label: 'zoom into the edge of the picture' },
    { kind: 'tap', t: 0.95, label: 'the pixels along the edge light up, top to bottom' },
    { kind: 'whoosh', t: 1.55, label: 'edge pixels become the camera column' },
    { kind: 'whoosh', t: volley0, label: 'a line of sight for every pixel (volley)' },
    { kind: 'whoosh', t: exHit.t0, label: 'one line of sight travels to the bark' },
    { kind: 'hit', t: exHit.t1, label: 'hit : the pixel takes the bark colour' },
    { kind: 'type', t: 4.4, label: 'hit' },
    { kind: 'whoosh', t: exSlip.t0, label: 'next line of sight' },
    { kind: 'cross', t: 5.86, label: 'it grazes the last ridge and slips past' },
    { kind: 'type', t: 5.78, label: 'slips past' },
    { kind: 'flip', t: pix[EX_SLIP].tres, label: 'slip : the pixel turns sky' },
    { kind: 'tap', t: ripple0, label: 'the other pixels resolve (7)' },
    { kind: 'sweep', t: sweep.t0, label: 'sky outline follows the bark' },
    { kind: 'type', t: 6.52, label: 'outline follows the bark' },
  ];

  const camB = (t) => {
    const r = ez('power2.inOut', seg(t, 2.3, 3.4));
    const push = ez('power2.inOut', seg(t, 5.15, 5.95)) - ez('power2.inOut', seg(t, 6.15, 6.8));
    return { x: 960 + 6 * r * Math.sin(t * 0.8) + 300 * push, y: 540 + 4 * r * Math.sin(t * 0.6 + 1) - 70 * push, z: 1 + 0.3 * push };
  };
  const ray = (g, p, headX, o) => {            // a line of sight : chalk core + stacked soft strokes ; after it passes the last ridge it takes the sky tone
    const x0 = CAMX + TILE / 2 + 4, x1 = headX; if (x1 - x0 < 1) return;
    const len = x1 - x0, gr = g.createLinearGradient(x0, 0, x1, 0);
    gr.addColorStop(0, rgba(CHALK, 0.18 * o.a)); gr.addColorStop(1, rgba(CHALK, 1 * o.a));
    if (!p.hit && o.sky) {                       // the tone change at the ridge it clears
      const s = clamp((p.gx + 24 - x0) / len), s2 = clamp((p.gx + 80 - x0) / len);
      if (s < 1) { gr.addColorStop(s, rgba(CHALK, (0.18 + 0.82 * s) * o.a)); gr.addColorStop(s2, rgba(SKY, o.a)); }
    }
    for (const [w, al] of [[30, 0.035], [15, 0.06], [7, 0.12], [1.8, 1]]) { g.save(); g.globalAlpha = al * (o.bloom ?? 1); g.strokeStyle = gr; g.lineWidth = w; g.lineCap = 'round'; g.beginPath(); g.moveTo(x0, p.y); g.lineTo(x1, p.y); g.stroke(); g.restore(); }
    if (o.head) {
      const hr = g.createRadialGradient(x1, p.y, 0, x1, p.y, 30); const hc = o.sky && !p.hit && p.gx + 40 < x1 ? SKY : '#ffffff';
      hr.addColorStop(0, rgba(hc.length === 7 ? hc : '#ffffff', 0.55 * o.a)); hr.addColorStop(1, rgba(hc.length === 7 ? hc : '#ffffff', 0));
      g.fillStyle = hr; g.fillRect(x1 - 30, p.y - 30, 60, 60); g.fillStyle = rgba('#ffffff', o.a); g.beginPath(); g.arc(x1, p.y, 3.3, 0, 6.2832); g.fill();
    }
  };
  const ring = (g, x, y, tau, life, r0, r1, col, a = 0.85) => {
    if (tau < 0 || tau > life) return; const u = tau / life; g.save(); g.strokeStyle = col; g.globalAlpha = a * (1 - ez('power2.in', u)); g.lineWidth = 1.5;
    g.beginPath(); g.arc(x, y, lerp(r0, r1, ez('power3.out', u)), 0, 6.2832); g.stroke(); g.restore();
  };
  const flash = (g, x, y, tau, col = '#ffffff') => {
    if (tau < 0 || tau > 0.25) return; const u = tau / 0.25, a = 1 - ez('power2.in', u);
    g.save(); g.globalAlpha = a; g.fillStyle = col; g.beginPath(); g.arc(x, y, lerp(2.2, 6, ez('expo.out', u)), 0, 6.2832); g.fill();
    g.globalAlpha = a * 0.5; g.strokeStyle = col; g.lineWidth = 1.2; g.beginPath(); g.arc(x, y, lerp(3.5, 11, ez('expo.out', u)), 0, 6.2832); g.stroke(); g.restore();
  };

  function tileState(p, t) {      // 'color' of a camera pixel at t : returns { fill, a, lit, underline }
    // undecided (hollow) -> lit while its volley line is out -> final colour
    let fill = null, mix = 0, under = 0, lit = 0;
    const tf = volley0 + p.i * vstep;
    if (t >= tf && t < tf + 0.28) lit = Math.max(lit, 1 - ez('power2.in', (t - tf) / 0.28));
    if (p.i === EX_HIT && t >= exHit.t0 - 0.05 && t < exHit.t1) lit = 1;
    if (p.i === EX_SLIP && t >= exSlip.t0 - 0.05 && t < p.tres) lit = 1;
    const k = clamp((t - p.tres) / 0.14);
    if (t >= p.tres) {
      if (p.hit) { fill = BARK; mix = ez('power3.out', k); under = ez('expo.out', (t - p.tres) / 0.34); }
      else {
        const toFog = ez('power2.inOut', seg(t, p.tres + 0.42, p.tres + 0.85));
        fill = SKY; mix = ez('power3.out', k); under = ez('expo.out', (t - p.tres) / 0.34) * (1 - toFog);
        return { fill, mix, lit, under, fog: toFog };
      }
    }
    return { fill, mix, lit, under, fog: 0 };
  }

  const lay = mkCanvas(W, H), lyg = lay.getContext('2d');
  const colX = CAMX - TILE / 2;
  function drawTile(g, p, t, alpha, tx, ty, size, s) {
    const col = tileState(p, t);
    g.save(); g.globalAlpha = alpha;
    g.fillStyle = 'rgba(21,22,24,0.9)'; g.fillRect(tx, ty, size, size);
    g.fillStyle = rgba(CHALK, 0.04 + 0.34 * col.lit); g.fillRect(tx, ty, size, size);
    if (col.fill) {
      g.globalAlpha = alpha * col.mix; g.fillStyle = col.fill; g.fillRect(tx, ty, size, size);
      if (col.fog) { g.globalAlpha = alpha * col.fog; g.fillStyle = FOG; g.fillRect(tx, ty, size, size); }
    }
    g.globalAlpha = alpha * (0.75 + 0.25 * col.lit); g.strokeStyle = CHALK; g.lineWidth = 1.5; g.strokeRect(tx + 0.75, ty + 0.75, size - 1.5, size - 1.5);
    if (col.under > 0.01) { g.globalAlpha = alpha; g.strokeStyle = col.fill === SKY ? SKY : rgba(CHALK, 0.8); g.lineWidth = 2.5; g.beginPath(); g.moveTo(tx, ty + size + 6); g.lineTo(tx + size * col.under, ty + size + 6); g.stroke(); }
    if (col.lit > 0.05 && col.mix < 0.5) { const gl = g.createRadialGradient(tx + size / 2, ty + size / 2, 0, tx + size / 2, ty + size / 2, size * 1.1); gl.addColorStop(0, rgba(CHALK, 0.22 * col.lit)); gl.addColorStop(1, rgba(CHALK, 0)); g.globalAlpha = alpha; g.fillStyle = gl; g.fillRect(tx - size, ty - size, size * 3, size * 3); }
    g.restore();
  }

  function frame(t) {
    const g = st.g, vg = st.vg;
    g.setTransform(1, 0, 0, 1, 0, 0);
    const bgr = g.createRadialGradient(W * 0.5, H * 0.42, 0, W * 0.5, H * 0.42, W * 0.62);
    bgr.addColorStop(0, '#1d1f23'); bgr.addColorStop(0.55, '#181a1d'); bgr.addColorStop(1, '#151618');
    g.fillStyle = bgr; g.fillRect(0, 0, W, H);

    // ================= A : the real edge, zooming into its pixels
    const pa = 1 - ez('power2.inOut', seg(t, 1.55, 2.2));
    const rowsEdge = []; for (let r = 44; r <= 60; r++) rowsEdge.push([edgeCol(r), r]);
    const u = ez('power3.inOut', seg(t, 0, 1.5)), z = Math.exp(lerp(0, Math.log(ZF), u)), cx = lerp(960, FOCUS[0] * CELL + 4, u), cy = lerp(540, FOCUS[1] * CELL + 4, u);
    const zEnd = ZF, cxE = FOCUS[0] * CELL + 4, cyE = FOCUS[1] * CELL + 4;
    if (pa > 0.002) {
      g.save(); g.globalAlpha = pa; g.setTransform(z, 0, 0, z, 960 - cx * z, 540 - cy * z);
      g.imageSmoothingQuality = 'high'; g.drawImage(photo, 0, 0, 1920, 1080);
      g.fillStyle = 'rgba(21,22,24,0.48)'; g.fillRect(0, 0, 1920, 1080);            // grade the fog down to sit on the basalt
      const ca = ez('power2.inOut', seg(t, 0.62, 1.12));
      if (ca > 0.002) {
        const c0 = Math.max(0, Math.floor((cx - 960 / z) / CELL)), c1 = Math.min(239, Math.ceil((cx + 960 / z) / CELL)), r0 = Math.max(0, Math.floor((cy - 540 / z) / CELL)), r1 = Math.min(134, Math.ceil((cy + 540 / z) / CELL));
        const gap = 1.5 / z;
        g.globalAlpha = pa * ca;
        for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) { g.fillStyle = cellCol(c, r); g.fillRect(c * CELL + gap / 2, r * CELL + gap / 2, CELL - gap, CELL - gap); }
        // the pixels along the edge light up one after another, top to bottom
        g.globalAlpha = pa;
        rowsEdge.forEach(([c, r], k) => {
          const th = 0.98 + 0.034 * k, a = ez('power3.out', seg(t, th, th + 0.22)); if (a < 0.002) return;
          const x = c * CELL, y = r * CELL;
          for (const [e, al] of [[CELL * 0.9, 0.05], [CELL * 0.45, 0.09]]) { g.fillStyle = rgba(CHALK, al * a); g.fillRect(x - e, y - e, CELL + 2 * e, CELL + 2 * e); }
          g.fillStyle = rgba(CHALK, 0.22 * a); g.fillRect(x, y, CELL, CELL);
          g.strokeStyle = rgba(CHALK, 0.95 * a); g.lineWidth = 1.6 / z; g.strokeRect(x + 0.8 / z, y + 0.8 / z, CELL - 1.6 / z, CELL - 1.6 / z);
        });
      }
      g.restore();
    }
    // the nine centre edge pixels fly into the camera column
    const mv0 = 1.5;
    if (t >= mv0 - 0.02) {
      g.setTransform(1, 0, 0, 1, 0, 0);
      for (const p of pix) {
        const [c, r] = rowsEdge[4 + p.i], sx = 960 + (c * CELL - cxE) * zEnd, sy = 540 + (r * CELL - cyE) * zEnd, sz = CELL * zEnd;
        const k = ez('expo.inOut', seg(t, mv0 + 0.035 * p.i, mv0 + 0.035 * p.i + 0.75));
        const tx = lerp(sx, colX, k), ty = lerp(sy, p.y - TILE / 2, k), size = lerp(sz, TILE, k);
        if (k < 0.999) {          // still travelling : its photo colour fades to the hollow tile
          g.save(); g.fillStyle = cellCol(c, r); g.globalAlpha = 1 - k; g.fillRect(tx, ty, size, size); g.restore();
          g.save(); g.fillStyle = 'rgba(21,22,24,0.9)'; g.globalAlpha = k; g.fillRect(tx, ty, size, size);
          g.strokeStyle = CHALK; g.lineWidth = 1.5; g.globalAlpha = 0.95; g.strokeRect(tx + 0.75, ty + 0.75, size - 1.5, size - 1.5); g.restore();
        }
      }
    }

    // ================= B : the slice of bark and the lines of sight
    const da = ez('power2.out', seg(t, 1.75, 2.35)), cam = camB(t);
    if (da > 0.002) {
      camXform(g, cam, W, H);
      g.save(); g.globalAlpha = da;
      // fog beyond the bark (a soft glow of the footage's fog, graded down)
      const fg = g.createRadialGradient(1800, 470, 0, 1800, 470, 560); fg.addColorStop(0, 'rgba(174,167,155,0.34)'); fg.addColorStop(0.6, 'rgba(174,167,155,0.12)'); fg.addColorStop(1, 'rgba(174,167,155,0)');
      g.fillStyle = fg; g.fillRect(1200, 0, 900, 1000);
      // the bark slice, wiped in from the left
      const rv = lerp(850, 1930, ez('power3.out', seg(t, 1.85, 2.75)));
      g.save(); g.beginPath(); g.rect(0, 0, rv, 1080); g.clip();
      lyg.setTransform(1, 0, 0, 1, 0, 0); lyg.globalCompositeOperation = 'source-over'; lyg.clearRect(0, 0, W, H);
      lyg.beginPath(); CREST.forEach((p, i) => (i ? lyg.lineTo(p[0], p[1]) : lyg.moveTo(p[0], p[1]))); lyg.lineTo(1900, 1000); lyg.lineTo(860, 1000); lyg.closePath();
      lyg.save(); lyg.clip(); lyg.drawImage(tex, 840, 300); lyg.fillStyle = 'rgba(14,15,17,0.12)'; lyg.fillRect(840, 300, 1100, 760); lyg.restore();
      lyg.globalCompositeOperation = 'destination-out';
      const mv = lyg.createLinearGradient(0, 640, 0, 850); mv.addColorStop(0, 'rgba(0,0,0,0)'); mv.addColorStop(1, 'rgba(0,0,0,1)'); lyg.fillStyle = mv; lyg.fillRect(0, 600, W, 480);
      const mh = lyg.createLinearGradient(850, 0, 1010, 0); mh.addColorStop(0, 'rgba(0,0,0,1)'); mh.addColorStop(1, 'rgba(0,0,0,0)'); lyg.fillStyle = mh; lyg.fillRect(840, 300, 180, 760);
      g.drawImage(lay, 0, 0); g.restore();
      g.save(); g.beginPath(); g.rect(0, 0, rv, 1080); g.clip();
      g.strokeStyle = rgba(CHALK, 0.92); g.lineWidth = 2; g.lineJoin = 'round'; g.beginPath(); CREST.forEach((p, i) => (i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]))); g.stroke();
      g.restore();

      // lines of sight
      // 1) the volley : one line for every pixel, fired from top to bottom ; afterwards they stay as faint ghost lines
      const exActive = (p) => (p.i === EX_HIT && t >= exHit.t0 && t < exHit.t1 + 0.4) || (p.i === EX_SLIP && t >= exSlip.t0 && t < exSlip.t1 + 0.35);
      for (const p of pix) {
        const tf = volley0 + p.i * vstep, endX = p.hit ? p.x : 1900;
        if (t < tf) continue;
        const f = ez('power1.in', seg(t, tf, tf + TRAVEL)), head = CAMX + 19 + (endX - (CAMX + 19)) * f;
        const settle = seg(t, tf + TRAVEL + 0.1, tf + TRAVEL + 0.7);
        let a = lerp(0.62, 0.15, ez('power2.inOut', settle));
        if (p.i === EX_HIT || p.i === EX_SLIP) a = Math.max(0.12, a * 0.6);
        // after the answers are in, the lines brighten again for a moment and fade with the sweep
        const late = ez('power2.inOut', seg(t, p.tres - 0.05, p.tres + 0.25)) * (1 - ez('power2.inOut', seg(t, 6.6, 7.1)));
        a = Math.max(a, 0.34 * late);
        ray(g, p, head, { a, head: f < 1 && settle === 0, sky: true, bloom: 0.8 });
        if (p.hit) { flash(g, p.x, p.y, t - (tf + TRAVEL), '#ffffff'); ring(g, p.x, p.y, t - (tf + TRAVEL), 0.5, 4, 16, CHALK, 0.5); }
      }
      // 2) the two lines we follow, bright : "does this line of sight really hit bark" ...
      {
        const p = pix[EX_HIT], f = ez('power1.inOut', seg(t, exHit.t0, exHit.t1)), head = CAMX + 19 + (p.x - (CAMX + 19)) * f, a = (1 - ez('power2.inOut', seg(t, 5.0, 5.35)));
        if (t >= exHit.t0 && a > 0.01) ray(g, p, head, { a, head: f < 1, sky: false });
        flash(g, p.x, p.y, t - exHit.t1, '#ffffff'); ring(g, p.x, p.y, t - exHit.t1, 0.6, 5, 30, CHALK, 0.9);
        if (t >= exHit.t1) { const k = ez('expo.out', seg(t, exHit.t1, exHit.t1 + 0.4)), aa = a; g.save(); g.globalAlpha = 0.9 * aa; g.fillStyle = BARKA; g.beginPath(); g.arc(p.x, p.y, 3 + 2 * (1 - k), 0, 6.2832); g.fill(); g.restore(); }
      }
      // ... "or slip past it into the fog"
      {
        const p = pix[EX_SLIP], f = ez('power1.inOut', seg(t, exSlip.t0, exSlip.t1)), head = CAMX + 19 + (1900 - (CAMX + 19)) * f, a = 1 - ez('power2.inOut', seg(t, 6.5, 7.0)) * 0.55;
        if (t >= exSlip.t0) ray(g, p, head, { a, head: f < 1, sky: true });
        const tg = exSlip.t0 + (exSlip.t1 - exSlip.t0) * ((p.gx - CAMX - 19) / (1900 - CAMX - 19)) ;
        ring(g, p.gx, p.gy, t - 5.86, 0.7, 5, 28, SKY, 0.9);
      }
      // 3) the sky line along the outline those pixels make : it follows the bark
      const sw = ez('power2.inOut', seg(t, sweep.t0, sweep.t1));
      if (sw > 0.001) {
        const xe = lerp(860, 1900, sw), a = 1 - ez('power2.inOut', seg(t, 7.0, 7.14)) * 0;
        g.save(); g.beginPath(); g.rect(0, 0, xe, 1080); g.clip();
        bloomStroke(g, () => { g.beginPath(); CREST.forEach((p, i) => (i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]))); }, SKY, a, 2.6);
        g.restore();
        if (sw < 0.999) { const y = yt(xe); const hr = g.createRadialGradient(xe, y, 0, xe, y, 26); hr.addColorStop(0, 'rgba(230,243,251,0.85)'); hr.addColorStop(1, 'rgba(230,243,251,0)'); g.fillStyle = hr; g.fillRect(xe - 26, y - 26, 52, 52); }
      }
      g.restore();

      // the camera column (the picture's pixels)
      g.setTransform(1, 0, 0, 1, 0, 0);
      const [cxs] = toScreen(cam, W, H, colX, 0);
      for (const p of pix) {
        const [tx, ty] = toScreen(cam, W, H, colX, p.y - TILE / 2);
        const k = ez('expo.inOut', seg(t, mv0 + 0.035 * p.i, mv0 + 0.035 * p.i + 0.75));
        if (k < 0.999) continue;
        drawTile(g, p, t, 1, tx, ty, TILE * cam.z, cam.z);
      }
    }
    // ================= annotation (crisp, over the post)
    vg.setTransform(1, 0, 0, 1, 0, 0); vg.clearRect(0, 0, W, H);
    {
      const cm = camB(t), p = pix[EX_HIT], lp = ez('expo.out', seg(t, 4.4, 4.8)), lf = 1 - ez('power2.inOut', seg(t, 5.2, 5.5));
      const a = toScreen(cm, W, H, p.x, p.y - 8), e = toScreen(cm, W, H, p.x, 300);
      lbHit.draw(lp, lf, a[0], a[1], e[0], e[1], 'right', K.muted, true);
      const q = pix[EX_SLIP], lp2 = ez('expo.out', seg(t, 5.78, 6.18)), lf2 = 1 - ez('power2.inOut', seg(t, 6.2, 6.45));
      const a2 = toScreen(cm, W, H, q.gx, q.gy - 8), e2 = toScreen(cm, W, H, q.gx, 300);
      lbSlip.draw(lp2, lf2, a2[0], a2[1], e2[0], e2[1], 'right', SKY, true);
      const lp3 = ez('expo.out', seg(t, 6.55, 6.95)), a3 = toScreen(cm, W, H, 1204, 480), e3 = toScreen(cm, W, H, 1204, 300);
      lbOut.draw(lp3, 1, a3[0], a3[1], e3[0], e3[1], 'right', SKY, true);
    }
    const fi = 1 - ez('power2.out', seg(t, 0, 0.35));
    if (fi > 0.002) { g.setTransform(1, 0, 0, 1, 0, 0); g.fillStyle = `rgba(13,14,16,${fi})`; g.fillRect(0, 0, W, H); }
    st.present();
  }
  return { frame, beats: () => beats };
}
