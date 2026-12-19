// "Your eye reads the outline first. Like a shadow puppet. Paint the puppet all you want, the shadow stays the same."  (6.32 s)
// One soft light on the left, a trunk-shaped puppet painted with real bark, its shadow on a fog-coloured screen.  The painting is repainted again and
// again ; the shadow (same polygon, never touched by any animation) does not move.  Orange = the ordinary, painted-on look.
import { K } from './look.js';
import { Stage, Label, loadImg, mkCanvas, ez, seg, rgba, FOG, camXform, toScreen, bloomStroke, pathPoly, polyLen } from './tree3_common.js';
import { clamp, lerp, rng } from '../kit.js';

export const D = 6.32;
const LAMP = [260, 500], M = 1.75, BW = 180, BH = 360;
const PUP = { cx: 900, cy: 500, hh: 175, hw: 82 };
const PANEL = { x0: 1100, x1: 1660, y0: 150, y1: 836 };

function outline() {
  const { cx, cy, hh, hw } = PUP, N = 150, cap = 40, L = [], R = [];
  const wAt = (y) => {
    const u = (y - (cy - hh)) / (2 * hh); let w = hw * (0.9 + 0.2 * u);
    const d = Math.min(y - (cy - hh), cy + hh - y);
    if (d < cap) { const k = d / cap; w *= Math.sqrt(Math.max(0, 1 - (1 - k) * (1 - k))); }
    return w;
  };
  const xo = (y) => cx + 5 * Math.sin(((y - (cy - hh)) / (2 * hh)) * 6.2832);
  for (let i = 0; i <= N; i++) {
    const y = cy - hh * Math.cos((Math.PI * i) / N);
    L.push([xo(y) - wAt(y), y]); R.push([xo(y) + wAt(y), y]);
  }
  return L.concat(R.reverse().slice(1, -1)).concat([]);   // top tip -> down the left -> bottom tip -> up the right (closed)
}
const homo = (p) => [LAMP[0] + (p[0] - LAMP[0]) * M, LAMP[1] + (p[1] - LAMP[1]) * M];

function partial(pts, len) {            // first `len` px of a polyline
  const out = [pts[0]]; let acc = 0;
  for (let i = 1; i < pts.length; i++) {
    const s = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    if (acc + s >= len) { const u = (len - acc) / s; out.push([lerp(pts[i - 1][0], pts[i][0], u), lerp(pts[i - 1][1], pts[i][1], u)]); return out; }
    out.push(pts[i]); acc += s;
  }
  return out;
}

export async function makePuppet(div, W, H, L) {
  const st = new Stage(div, W, H);
  const bark = await Promise.all([0, 1, 2, 3, 4].map((i) => loadImg(`assets/p3/bark_v${i}.jpg`)));
  const P = outline(), S = P.map(homo);
  const half = Math.floor(P.length / 2);
  const Pfw = P.slice(0, half + 1), Pbw = [P[0]].concat(P.slice(half).reverse()).slice(0).concat([]);
  // the shadow edge, from its top tip down both sides to the bottom tip
  const Sfw = S.slice(0, half + 1), Sbw = [S[0]].concat(S.slice(half + 1).reverse()).concat([S[half]]);
  const Pfw2 = P.slice(0, half + 1), Pbw2 = [P[0]].concat(P.slice(half + 1).reverse()).concat([P[half]]);
  const lenS = polyLen(Sfw, false);
  // paint schedule : [t, variant, duration, direction] ; the painting gets busier and busier
  const paints = [[2.82, 1, 0.36, 0], [3.24, 2, 0.36, 1], [3.66, 3, 0.36, 2], [4.06, 4, 0.34, 3], [4.52, 1, 0.22, 0], [4.78, 3, 0.22, 1], [5.04, 2, 0.22, 2], [5.3, 4, 0.22, 3]];
  const DIRS = [[1, 0.55], [-1, 0.35], [0.25, 1], [-0.4, -1]];
  const pc = mkCanvas(BW, BH), pg = pc.getContext('2d'), lay = mkCanvas(BW, BH), lg = lay.getContext('2d'), mk = mkCanvas(BW, BH), mg = mk.getContext('2d');
  const bx = PUP.cx - BW / 2, by = PUP.cy - BH / 2;
  const rnd = rng(7);
  const bristles = Array.from({ length: 22 }, () => ({ o: rnd(), len: 24 + rnd() * 90, w: 1 + rnd() * 2.2, a: 0.14 + rnd() * 0.3, lag: rnd() * 0.12 }));
  const camAt = (t) => ({ x: 960 + 5 * Math.sin(t * 0.7), y: 500 + 3 * Math.sin(t * 0.55 + 1), z: 1 + 0.05 * ez('power2.inOut', seg(t, 0, 2.9)) + 0.004 * Math.sin(t * 0.9) });
  const lblEdge = new Label(st, 'the outline never changes');
  const beats = [
    { kind: 'whoosh', t: 0.7, label: 'colour drains from the puppet, its outline is traced' },
    { kind: 'whoosh', t: 1.82, label: 'light travels lamp to puppet to shadow' },
    ...paints.map((p, i) => ({ kind: 'tap', t: p[0], label: `paint ${i + 1} sweeps the puppet` + (i >= 4 ? ' (faster)' : '') })),
    { kind: 'whoosh', t: 4.3, label: 'orange line draws the shadow edge' },
    { kind: 'type', t: 4.62, label: 'the outline never changes' },
  ];

  function variantAt(t) {   // [base variant index, next variant or -1, wipe progress, direction, t0]
    let base = 0;
    for (const [t0, v, d, dir] of paints) {
      if (t < t0) break;
      if (t < t0 + d) return [base, v, ez('power2.inOut', (t - t0) / d), dir, t0, d];
      base = v;
    }
    return [base, -1, 0, 0, 0, 1];
  }

  function frame(t) {
    const g = st.g, cam = camAt(t), vg = st.vg;
    g.setTransform(1, 0, 0, 1, 0, 0);
    const bg = g.createRadialGradient(W * 0.5, H * 0.42, 0, W * 0.5, H * 0.42, W * 0.62);
    bg.addColorStop(0, '#1d1f23'); bg.addColorStop(0.55, '#181a1d'); bg.addColorStop(1, '#151618');
    g.fillStyle = bg; g.fillRect(0, 0, W, H);
    camXform(g, cam, W, H);

    // ---- the light cone + the umbra between the puppet and the screen
    const cone = g.createLinearGradient(LAMP[0], 0, PANEL.x0, 0);
    cone.addColorStop(0, 'rgba(255,244,228,0.16)'); cone.addColorStop(1, 'rgba(255,244,228,0.05)');
    g.fillStyle = cone; g.beginPath(); g.moveTo(...LAMP); g.lineTo(PANEL.x0, PANEL.y0); g.lineTo(PANEL.x0, PANEL.y1); g.closePath(); g.fill();
    // ---- the screen (fog-coloured, lit from the left, a little darker at its far end and at top and bottom)
    const lit = ez('power2.out', seg(t, 0.05, 0.9));
    const pg2 = g.createLinearGradient(PANEL.x0, 0, PANEL.x1, 0);
    pg2.addColorStop(0, FOG); pg2.addColorStop(1, '#a19a8f');
    g.save(); g.globalAlpha = lit; g.fillStyle = pg2; g.beginPath(); g.roundRect(PANEL.x0, PANEL.y0, PANEL.x1 - PANEL.x0, PANEL.y1 - PANEL.y0, 4); g.fill();
    const pv = g.createLinearGradient(0, PANEL.y0, 0, PANEL.y1);
    pv.addColorStop(0, 'rgba(21,22,24,0.30)'); pv.addColorStop(0.28, 'rgba(21,22,24,0)'); pv.addColorStop(0.72, 'rgba(21,22,24,0)'); pv.addColorStop(1, 'rgba(21,22,24,0.34)');
    g.fillStyle = pv; g.fill(); g.restore();
    // umbra : the dark volume between puppet and screen
    g.save(); g.globalAlpha = 0.55 * lit; g.fillStyle = '#0b0c0e';
    g.beginPath(); g.moveTo(PUP.cx, PUP.cy - PUP.hh); g.lineTo(PANEL.x0, LAMP[1] + (PUP.cy - PUP.hh - LAMP[1]) * (PANEL.x0 - LAMP[0]) / (PUP.cx - LAMP[0]));
    g.lineTo(PANEL.x0, LAMP[1] + (PUP.cy + PUP.hh - LAMP[1]) * (PANEL.x0 - LAMP[0]) / (PUP.cx - LAMP[0])); g.lineTo(PUP.cx, PUP.cy + PUP.hh); g.closePath(); g.fill(); g.restore();

    // ---- the shadow : the polygon S, filled once, same every frame (it depends on nothing but the lamp and the puppet's shape)
    g.save(); g.globalAlpha = lit; pathPoly(g, S); g.fillStyle = '#1f1c19'; g.fill(); g.restore();

    // ---- rays : lamp -> the four extremes of the puppet -> the same four on the shadow
    const rayPts = [[PUP.cx, PUP.cy - PUP.hh], [PUP.cx, PUP.cy + PUP.hh], P[Math.floor(P.length * 0.25)], P[Math.floor(P.length * 0.75)]];
    const sweep = ez('power2.inOut', seg(t, 1.82, 2.7)), sweepA = Math.sin(Math.PI * clamp((t - 1.82) / 0.88));
    for (const p of rayPts) {
      const s = homo(p), vx = s[0] - LAMP[0], vy = s[1] - LAMP[1];
      g.save(); g.lineWidth = 1; g.strokeStyle = rgba('#f2f3f5', 0.10 * lit); g.beginPath(); g.moveTo(...LAMP); g.lineTo(p[0], p[1]); g.stroke();
      g.strokeStyle = rgba('#f2f3f5', 0.07 * lit); g.beginPath(); g.moveTo(p[0], p[1]); g.lineTo(...s); g.stroke();
      if (sweepA > 0.01) {      // a pulse of light running along the ray
        const a = sweep, b0 = Math.max(0, a - 0.16);
        const gr = g.createLinearGradient(LAMP[0] + vx * b0, LAMP[1] + vy * b0, LAMP[0] + vx * a, LAMP[1] + vy * a);
        gr.addColorStop(0, 'rgba(242,243,245,0)'); gr.addColorStop(1, 'rgba(242,243,245,0.85)');
        g.strokeStyle = gr; g.lineWidth = 1.8; g.globalAlpha = sweepA; g.beginPath(); g.moveTo(LAMP[0] + vx * b0, LAMP[1] + vy * b0); g.lineTo(LAMP[0] + vx * a, LAMP[1] + vy * a); g.stroke();
      }
      g.restore();
    }

    // ---- the puppet : bark painted on a rounded tube, lit from the left
    const [b0, b1, wp, dir, tw0, dw] = variantAt(t);
    pg.clearRect(0, 0, BW, BH); pg.drawImage(bark[b0], 0, 0, BW, BH);
    if (b1 >= 0) {
      const dv = DIRS[dir], dl = Math.hypot(dv[0], dv[1]), ux = dv[0] / dl, uy = dv[1] / dl, ext = Math.abs(ux) * BW / 2 + Math.abs(uy) * BH / 2 + 24;
      const front = lerp(-ext, ext, wp), soft = 46;
      mg.clearRect(0, 0, BW, BH);
      const gm = mg.createLinearGradient(BW / 2 + ux * (front - soft), BH / 2 + uy * (front - soft), BW / 2 + ux * front, BH / 2 + uy * front);
      gm.addColorStop(0, 'rgba(0,0,0,1)'); gm.addColorStop(1, 'rgba(0,0,0,0)');
      mg.fillStyle = gm; mg.fillRect(0, 0, BW, BH);
      lg.globalCompositeOperation = 'source-over'; lg.clearRect(0, 0, BW, BH); lg.drawImage(bark[b1], 0, 0, BW, BH);
      lg.globalCompositeOperation = 'destination-in'; lg.drawImage(mk, 0, 0);
      pg.drawImage(lay, 0, 0);
      // bristle marks along the brush front
      for (const b of bristles) {
        const o = (b.o - 0.5) * (Math.abs(uy) * BW + Math.abs(ux) * BH) * 0.9, fx = BW / 2 + ux * front - uy * o, fy = BH / 2 + uy * front + ux * o;
        const lag = b.len * (0.4 + 0.6 * Math.sin(Math.PI * clamp(wp)));
        pg.strokeStyle = `rgba(245,236,222,${b.a * Math.sin(Math.PI * clamp(wp))})`; pg.lineWidth = b.w; pg.beginPath(); pg.moveTo(fx, fy); pg.lineTo(fx - ux * lag, fy - uy * lag); pg.stroke();
      }
    }
    g.save(); pathPoly(g, P); g.clip();
    g.drawImage(pc, bx, by);
    // light from the left, falling off to the right (a tube, not a cut-out) ; the ends close down
    const sh = g.createLinearGradient(PUP.cx - 88, 0, PUP.cx + 88, 0);
    sh.addColorStop(0, 'rgba(255,240,222,0.16)'); sh.addColorStop(0.28, 'rgba(255,240,222,0)'); sh.addColorStop(0.62, 'rgba(8,9,10,0.28)'); sh.addColorStop(1, 'rgba(8,9,10,0.68)');
    g.fillStyle = sh; g.fillRect(bx, by, BW, BH);
    const cv = g.createLinearGradient(0, PUP.cy - PUP.hh, 0, PUP.cy + PUP.hh);
    cv.addColorStop(0, 'rgba(8,9,10,0.5)'); cv.addColorStop(0.2, 'rgba(8,9,10,0)'); cv.addColorStop(0.8, 'rgba(8,9,10,0)'); cv.addColorStop(1, 'rgba(8,9,10,0.5)');
    g.fillStyle = cv; g.fillRect(bx, by, BW, BH);
    // the eye reads the outline first : the colour drains out of the puppet
    const dim = 0.72 * (ez('power2.inOut', seg(t, 0.7, 1.35)) - ez('power2.inOut', seg(t, 2.05, 2.6)));
    if (dim > 0.002) { g.fillStyle = `rgba(14,15,17,${dim})`; g.fillRect(bx, by, BW, BH); }
    g.restore();
    // rim light (chalk, thin) on the lit side, and the outline traced in chalk while the colour drains
    g.save(); g.globalAlpha = lit * 0.9; g.strokeStyle = rgba('#f2f3f5', 0.55); g.lineWidth = 1.4; pathPoly(g, Pfw, false); g.stroke(); g.restore();
    const tr = ez('power2.inOut', seg(t, 0.7, 1.5)), trA = 1 - ez('power2.inOut', seg(t, 1.9, 2.4));
    if (tr > 0.001 && trA > 0.002) {
      for (const half2 of [Pfw2, Pbw2]) bloomStroke(g, () => pathPoly(g, partial(half2, polyLen(half2, false) * tr), false), '#f2f3f5', trA * 0.95, 1.8);
    }
    // ---- the lamp
    const lg2 = g.createRadialGradient(LAMP[0], LAMP[1], 0, LAMP[0], LAMP[1], 520);
    lg2.addColorStop(0, 'rgba(255,246,232,0.55)'); lg2.addColorStop(0.08, 'rgba(255,246,232,0.22)'); lg2.addColorStop(0.35, 'rgba(255,240,222,0.06)'); lg2.addColorStop(1, 'rgba(255,240,222,0)');
    g.save(); g.globalAlpha = lit; g.fillStyle = lg2; g.fillRect(LAMP[0] - 520, LAMP[1] - 520, 1040, 1040);
    g.fillStyle = '#fff8ee'; g.beginPath(); g.arc(LAMP[0], LAMP[1], 5, 0, 6.2832); g.fill();
    const sg = g.createLinearGradient(LAMP[0] - 260, 0, LAMP[0] + 260, 0); sg.addColorStop(0, 'rgba(255,246,232,0)'); sg.addColorStop(0.5, 'rgba(255,246,232,0.35)'); sg.addColorStop(1, 'rgba(255,246,232,0)');
    g.fillStyle = sg; g.fillRect(LAMP[0] - 260, LAMP[1] - 0.8, 520, 1.6); g.restore();

    // ---- the brush : a few thin strokes sweeping past the puppet while it is repainted (chalk, stacked low-alpha)
    if (b1 >= 0) {
      const dv = DIRS[dir], dl = Math.hypot(dv[0], dv[1]), ux = dv[0] / dl, uy = dv[1] / dl, ext = Math.abs(ux) * BW / 2 + Math.abs(uy) * BH / 2 + 24, front = lerp(-ext, ext, wp);
      const cx = PUP.cx + ux * front, cy = PUP.cy + uy * front, px = -uy, py = ux, a = Math.sin(Math.PI * clamp(wp));
      for (const [off, len, al] of [[-1, 330, 0.5], [0, 400, 0.9], [1, 300, 0.45]]) {
        const o = off * 15 * 0 + 0;      // the three strokes are offset along the front, not across it
        const sx = cx + px * (off * 62 - 20 + off * 8), sy = cy + py * (off * 62 - 20 + off * 8);
        const gr = g.createLinearGradient(sx, sy, sx - ux * len * 0.5, sy - uy * len * 0.5);
        gr.addColorStop(0, `rgba(242,243,245,${0.8 * al * a})`); gr.addColorStop(1, 'rgba(242,243,245,0)');
        g.save(); g.strokeStyle = gr; g.lineWidth = 1.6; g.lineCap = 'round'; g.beginPath(); g.moveTo(sx, sy); g.lineTo(sx - ux * len * 0.5, sy - uy * len * 0.5); g.stroke();
        g.globalAlpha = 0.25; g.lineWidth = 6; g.stroke(); g.restore();
      }
    }

    // ---- the orange line along the shadow's edge : draws on from the top tip down both sides ; it flickers in brightness on each repaint (the picture changes, the line does not)
    const dr = ez('expo.out', seg(t, 4.3, 5.0));
    if (dr > 0.001) {
      let pulse = 0;
      for (const p of paints) { const u = t - p[0]; if (u >= 0 && u < 0.5) pulse = Math.max(pulse, 1 - ez('power3.out', u / 0.5)); }
      for (const half2 of [Sfw, Sbw]) bloomStroke(g, () => pathPoly(g, partial(half2, lenS * dr), false), K.ox2, 0.95 + 0.25 * pulse, 2.5);
    }

    // ---- crisp annotation (overlay, not post-processed)
    vg.setTransform(1, 0, 0, 1, 0, 0); vg.clearRect(0, 0, W, H);
    const lp = ez('expo.out', seg(t, 4.62, 5.04)), lf = 1;
    const a0 = toScreen(cam, W, H, S[0][0] - 26, S[0][1] + 8), e0 = toScreen(cam, W, H, S[0][0] - 76, 112);
    lblEdge.draw(lp, lf, a0[0], a0[1], e0[0], e0[1], 'left', K.muted, true);
    // fade in from black
    const fi = 1 - ez('power2.out', seg(t, 0, 0.5));
    if (fi > 0.002) { g.setTransform(1, 0, 0, 1, 0, 0); g.fillStyle = `rgba(13,14,16,${fi})`; g.fillRect(0, 0, W, H); }
    st.present();
  }
  return { frame, beats: () => beats };
}
