// The three beats of the explainer's hero, as pure functions of time :  busted (ordinary parallax), fix (Hewn), pixels (the row).
// Every position of a line of sight, the skin, the stones comes from geo.js / world.js (the port's data); the choreography below
// decides only WHEN things happen and how they move, never what the verdict is.
import { C, E, track, pulse, clamp, lerp, smooth, f2, el, rgb, pop, hash, rng, poly } from './kit.js';
import { buildWorld, buildSky, buildStones, LINE_Y, X_IN, X_OUT, EYE_X } from './world.js';
import { hero, pix, SKY_TILE, HERO, PX, domeY, contour } from './geo.js';
import { makeRay } from './ray.js';
import { FX } from './fx.js';
import { Type } from './type.js';

const ns = { 'vector-effect': 'non-scaling-stroke', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };
// the comet's tail : the path it flew a moment ago, at most ~460 px long (y may be a number or a function of time)
const tailOf = (xf, yf, t, n = 18) => {
  const Y = typeof yf === 'function' ? yf : () => yf;
  const sp = Math.hypot(xf(t + 0.01) - xf(t - 0.01), Y(t + 0.01) - Y(t - 0.01)) / 0.02, dt = Math.min(0.0125, 460 / Math.max(1, sp * n));
  const pts = []; for (let k = 0; k < n; k++) pts.push([xf(t - k * dt), Y(t - k * dt)]);
  return pts;
};
const shake = (t, t0, amp, k = 9, f = 95) => (t < t0 ? 0 : amp * Math.exp(-(t - t0) * k) * Math.sin((t - t0) * f));
// a quick zoom punch : up in 0.04 s, back out
const punch = (t, t0, amp = 0.07, k = 12) => (t < t0 ? 0 : amp * Math.exp(-(t - t0) * k) * clamp((t - t0) / 0.04));

// ---------------------------------------------------------------------------------------------------------------------------------
//  Beat 1 : "Busted" - ordinary parallax. The line of sight meets the smooth skin and is stopped : the pixel is painted, the fake outline stays.
//  Then every line of the limb pixels goes out from the eye, tap tap tap, and every one stops on the skin and paints a stone-coloured pixel.
// ---------------------------------------------------------------------------------------------------------------------------------
export function makeBusted(root, W, H, L = {}) {
  const P = !!L.portrait;
  const w = buildWorld(root, W, H, { sunY: P ? 0.3 : 0.2 });
  const XC = X_IN - 38, T_BONK = 1.1, T_TAG = 1.7, T_V = 2.78, DT = 0.1, TF = 0.3, T_TILE = 4.95, D = 7.1;
  const UP = [EYE_X + 170, LINE_Y - 175], SIDE = [EYE_X + 190, LINE_Y - 10];       // Ray waits above the eye while the volley goes out, then drops beside it
  const rx = track([[0, EYE_X + 40], [0.3, EYE_X + 40], [0.55, EYE_X - 30, 'power2.out'], [T_BONK, XC, 'power3.in'], [1.45, XC - 130, 'power2.out'], [2.0, XC - 78, 'sine.inOut'], [2.35, XC - 92, 'sine.inOut'],
    [3.0, UP[0], 'power3.inOut'], [4.4, UP[0] + 10, 'sine.inOut'], [5.1, SIDE[0], 'power2.inOut'], [D + 2, SIDE[0], 'none']]);
  const ry = track([[0, LINE_Y], [2.35, LINE_Y], [3.0, UP[1], 'power3.inOut'], [4.4, UP[1] + 8, 'sine.inOut'], [5.1, SIDE[1], 'power2.inOut'], [D + 2, SIDE[1], 'none']]);
  const sq = track([[0, [1, 1]], [0.3, [1, 1]], [0.52, [0.86, 1.14], 'power2.out'], [0.58, [1.0, 1.0]], [T_BONK - 0.1, [1.35, 0.86], 'power2.in'], [T_BONK, [1.35, 0.86]], [T_BONK + 0.07, [0.5, 1.5], 'power3.out'], [T_BONK + 0.25, [1.22, 0.86], 'power2.out'], [T_BONK + 0.5, [0.94, 1.07], 'sine.inOut'], [T_BONK + 0.8, [1, 1], 'sine.inOut']]);
  const V = L.v ?? { x: -770, y: 70, z: 1.05 }, EY = L.e ?? { x: -1000, y: 20, z: 1.15 };
  const camX = track([[0, L.cx0 ?? -1100], [0.55, L.cx0 ?? -1100], [1.2, L.cx1 ?? -300, 'power3.inOut'], [2.45, L.cx2 ?? -230, 'sine.out'], [3.05, V.x, 'power3.inOut'], [4.3, V.x + 20, 'sine.inOut'], [5.05, EY.x, 'power3.inOut'], [D + 2, EY.x - 30, 'none']]);
  const camY = track([[0, L.cy0 ?? 70], [1.2, L.cy1 ?? 52, 'power3.inOut'], [2.45, L.cy2 ?? 60, 'sine.out'], [3.05, V.y, 'power3.inOut'], [4.3, V.y, 'none'], [5.05, EY.y, 'power3.inOut'], [D + 2, EY.y - 10, 'none']]);
  const camZ = track([[0, L.z0 ?? 0.9], [0.55, L.z0 ?? 0.9], [1.2, L.z1 ?? 1.45, 'power3.inOut'], [2.45, L.z2 ?? 1.58, 'sine.out'], [3.05, V.z, 'power3.inOut'], [4.3, V.z * 1.02, 'sine.inOut'], [5.05, EY.z, 'power3.inOut'], [D + 2, EY.z * 1.1, 'none']]);
  const camR = track([[0, -2.5], [1.2, 0, 'power3.inOut'], [3.05, -1.5, 'sine.inOut'], [5.05, 1.5, 'power3.inOut'], [6.2, 0, 'sine.out']]);

  // the bonk (tap) : a ring, dust and a flash star ; and the launch whoosh
  const bx = X_IN - 6, by = LINE_Y;
  w.fx.add('ring', T_BONK, bx, by, { life: 0.45, r1: 170, w: 12, label: 'tap: bonk' });
  w.fx.add('puff', T_BONK, bx - 20, by + 6, { life: 0.5, dir: -Math.PI * 0.62, fan: Math.PI * 1.1, scale: 0.95, n: 7, cols: [C.sand2, C.sand3, C.sand2, C.core] });
  w.fx.add('pop', T_BONK + 0.02, bx - 30, by - 20, { life: 0.5, size: 74, col: C.gold, back: true });
  w.fx.add('streaks', 0.62, 0, 0, { life: 0.5, pos: (t) => [rx(t), LINE_Y], ang: 0, spread: 60, len: 260, label: 'whoosh: launch' });
  w.fx.add('ring', 0.55, EYE_X + 40, LINE_Y, { life: 0.45, r1: 150, w: 10, col: C.chalk, label: 'whoosh: launch' });
  w.fx.add('streaks', 2.45, 0, 0, { life: 0.6, pos: (t) => [rx(t), ry(t)], ang: Math.PI, spread: 60, len: 260, n: 5, label: 'whoosh: Ray goes back to the eye' });

  // the volley : the line of sight of each limb pixel (338..348) goes out from the eye, stops on the smooth skin where the port puts its entry point,
  // and stamps a pixel of the colour ordinary parallax paints there (col_plain)
  const PSZ = L.ps ?? 1, pg = el('g', {}, w.cam);
  const volley = [];
  for (let p = 338, i = 0; p <= 348; p++, i++) {
    const q = pix(p), t0 = T_V + i * DT, t1 = t0 + TF;
    const s0 = q.back((q.in[0] - (EYE_X + 60)) / PX), s1 = q.in;
    const dx = s1[0] - s0[0], dy = s1[1] - s0[1], len = Math.hypot(dx, dy);
    const g = el('g', { style: 'display:none' }, pg);
    const tailU = el('path', { fill: C.ox }, g), tailM = el('path', { fill: C.ox2 }, g);
    const head = el('circle', { r: 15 * PSZ, fill: C.chalk, stroke: C.basalt, 'stroke-width': 5, ...ns }, g);
    const dab = el('g', { style: 'display:none' }, pg);
    const col = pop(q.colPlain || [200, 170, 120], 1.25, 1.35), s = 20 * PSZ;
    el('rect', { x: -s, y: -s, width: 2 * s, height: 2 * s, rx: s * 0.45, fill: rgb(col), stroke: C.basalt, 'stroke-width': 6, ...ns }, dab);
    el('rect', { x: -s * 0.62, y: -s * 0.62, width: s * 0.8, height: s * 0.3, rx: s * 0.15, fill: '#fff', opacity: 0.4 }, dab);
    w.fx.add('ring', t1, s1[0], s1[1], { life: 0.3, r0: 12, r1: 64 * PSZ, w: 6, col: C.chalk, label: `tap: line ${p} stops on the skin` });
    w.fx.beats.push({ kind: 'whoosh', t: t0, label: `whoosh: line ${p} leaves the eye` });
    volley.push({ p, t0, t1, s0, s1, ux: dx / len, uy: dy / len, len, g, tailU, tailM, head, dab, rot: (hash(p, 3, 9) - 0.5) * 16 });
  }

  // words
  const tx = L.tx ?? W / 2, ty = L.ty ?? 960, ts = L.ts ?? 210;
  const T0 = L.t0y ?? (P ? 560 : 330), S0 = L.t0s ?? (P ? 190 : 150);
  if (P) {
    w.type.phrase({ words: [{ s: 'THE', fill: C.chalk, t: 0.1 }, { s: 'USUAL', fill: C.chalk, t: 0.24 }], cx: W / 2, y: T0, size: S0, t1: 1.2, rot: -3, label: 'THE USUAL' });
    w.type.phrase({ words: [{ s: 'TRICK', fill: C.ox2, t: 0.38 }], cx: W / 2, y: T0 + S0 * 1.2, size: S0 * 1.35, t1: 1.2, rot: 2, label: 'TRICK' });
  } else w.type.phrase({ words: [{ s: 'THE', fill: C.chalk, t: 0.1 }, { s: 'USUAL', fill: C.chalk, t: 0.24 }, { s: 'TRICK', fill: C.ox2, t: 0.38 }], cx: W / 2, y: T0, size: S0, t1: 1.3, rot: -3, label: 'THE USUAL TRICK' });
  if (P) {
    w.type.phrase({ words: [{ s: 'FAKE', fill: C.ox2, t: 1.2 }], cx: tx, y: ty, size: ts, t1: 2.45, rot: -3, label: 'FAKE' });
    w.type.phrase({ words: [{ s: 'EDGE', fill: C.chalk, t: 1.42 }], cx: tx, y: ty + ts * 0.98, size: ts, t1: 2.45, rot: 2, label: 'EDGE' });
    w.type.phrase({ words: [{ s: 'EVERY', fill: C.chalk, t: 2.75 }, { s: 'LINE', fill: C.chalk, t: 2.9 }], cx: tx, y: ty, size: ts * 0.5, t1: 4.55, rot: -2, label: 'EVERY LINE' });
    w.type.phrase({ words: [{ s: 'STOPS', fill: C.ox2, t: 3.08 }], cx: tx, y: ty + ts * 0.92, size: ts * 0.92, t1: 4.55, rot: 2, label: 'STOPS' });
    w.type.phrase({ words: [{ s: 'ON', fill: C.chalk, t: 4.9 }], cx: tx, y: ty - ts * 0.1, size: ts * 0.74, t1: 99, rot: -2, label: 'ON' });
    w.type.phrase({ words: [{ s: 'STONE', fill: C.ox2, t: 5.07 }], cx: tx, y: ty + ts * 0.92, size: ts * 0.9, t1: 99, rot: 2, label: 'STONE' });
  } else {
    w.type.phrase({ words: [{ s: 'FAKE', fill: C.ox2, t: 1.2 }, { s: 'EDGE', fill: C.chalk, t: 1.42 }], cx: tx, y: ty, size: ts, t1: 2.45, rot: -2, label: 'FAKE EDGE' });
    w.type.phrase({ words: [{ s: 'EVERY', fill: C.chalk, t: 2.75 }, { s: 'LINE', fill: C.chalk, t: 2.9 }, { s: 'STOPS', fill: C.ox2, t: 3.08 }], cx: tx, y: ty, size: ts * 0.86, t1: 4.55, rot: -2, label: 'EVERY LINE STOPS' });
    w.type.phrase({ words: [{ s: 'ON', fill: C.chalk, t: 4.9 }, { s: 'STONE', fill: C.ox2, t: 5.07 }], cx: tx, y: ty, size: ts, t1: 99, rot: -2, label: 'ON STONE' });
  }
  w.type.measure();
  const stoneCol = pop(pix(HERO).colPlain, 1.25, 1.35);
  w.fx.add('ring', T_TILE, EYE_X + 380, LINE_Y - 175, { life: 0.35, r0: 30, r1: 100, w: 8, col: C.chalk, label: 'tap: pixel 345 painted stone' });

  function frame(t) {
    const x = rx(t), y = ry(t);
    let [sx, sy] = sq(t);
    const spd = Math.hypot(rx(t + 0.01) - rx(t - 0.01), ry(t + 0.01) - ry(t - 0.01)) / 0.02, moving = clamp(spd / 2400);
    if (t > 2.3) { sx *= 1 + 0.32 * moving; sy *= 1 - 0.12 * moving; }
    const z = camZ(t);
    const eyeS = E('back.out(2.2)')(clamp(t / 0.35));
    const back = t > 2.35 && t < 3.05;
    const mood = t < 0.5 ? 'wow' : t < T_BONK - 0.05 ? 'zip' : t < T_BONK + 0.28 ? 'bonk' : t < 2.35 ? 'dizzy' : t < 3.05 ? 'zip' : t < T_TILE - 0.25 ? 'wow' : 'dizzy';
    const stars = pulse(t, T_BONK + 0.28, 0.15, 2.3, 0.12, 'power2.out') + pulse(t, T_TILE - 0.1, 0.2, 99, 0.1, 'power2.out');
    const emerge = E('back.out(2)')(clamp((t - 0.05) / 0.3));
    const sh = shake(t, T_BONK, 6.5, 8) + shake(t, T_TILE, 3, 9), sway = t > 1.4 ? 1 : 0;
    const cx = camX(t) + sway * 9 * Math.sin(t * 1.3), cy = camY(t) + sway * 6 * Math.sin(t * 1.7 + 1);
    const whip = clamp(Math.sin(Math.PI * clamp((t - 4.3) / 0.8))) * (t > 4.3 && t < 5.1 ? 1 : 0);
    // the volley's pulses and the pixels they stamp
    for (const v of volley) {
      const u = (t - v.t0) / TF;
      if (u >= 0 && u < 1) {
        v.g.style.display = '';
        const d = v.len * E('power2.in')(u), hx = v.s0[0] + v.ux * d, hy = v.s0[1] + v.uy * d;
        const tl = Math.min(300 * PSZ, d + 40), nx = -v.uy, ny = v.ux, bx_ = hx - v.ux * tl, by_ = hy - v.uy * tl;
        v.head.setAttribute('cx', f2(hx)); v.head.setAttribute('cy', f2(hy));
        for (const [e, k] of [[v.tailU, 15], [v.tailM, 10.5]]) e.setAttribute('d', `M${f2(hx + nx * k * PSZ)} ${f2(hy + ny * k * PSZ)} L${f2(bx_)} ${f2(by_)} L${f2(hx - nx * k * PSZ)} ${f2(hy - ny * k * PSZ)}Z`);
      } else v.g.style.display = 'none';
      const du = t - v.t1;
      v.dab.style.display = du >= 0 ? '' : 'none';
      if (du >= 0) v.dab.setAttribute('transform', `translate(${f2(v.s1[0])} ${f2(v.s1[1])}) rotate(${f2(v.rot * E('power2.out')(clamp(du / 0.3)))}) scale(${f2(Math.max(0.01, E('back.out(3.2)')(clamp(du / 0.22))))})`);
    }
    // the pixel tile : appears by the eye in the stone colour ordinary paints, and stays that way
    let tile = null;
    if (t > T_TILE) {
      const u = t - T_TILE, k = Math.max(0, t - T_TILE - 0.45);
      tile = { x: EYE_X + 380, y: LINE_Y - 175, sc: E('back.out(2.6)')(clamp(u / 0.3)) * 1.5, rot: 5 * Math.sin(k * 10) * Math.exp(-k * 2.6), col: stoneCol, flash: 0, chalk: false };
    }
    w.set({
      t, x: cx, y: cy, z, rot: camR(t), shx: sh, shy: shake(t, T_BONK, 4.5, 8, 71),
      fake: 1, hole: 0, ghost: 0,
      sightA: EYE_X + 60, sightB: t < T_BONK ? Math.max(EYE_X + 60, x - 5) : lerp(XC, EYE_X + 60, E('power2.inOut')(clamp((t - 4.3) / 0.6))), sightC: null,
      eye: eyeS, lid: 0, whip, whipDir: -1, tile,
      tags: [{ text: 'Paint, not stone', ax: -250, ay: 62, dx: P ? 30 : 50, dy: P ? -190 : -150, a: pulse(t, T_TAG, 0.25, 2.75, 0.25), size: P ? 62 : 52 }],
      rayState: { x, y, ang: back ? Math.PI : 0, sx, sy, rs: (L.rs ?? 1.25) * clamp(1.5 / z, 1, 1.8) * (0.15 + 0.85 * emerge), tail: moving > 0.05 ? tailOf(rx, ry, t) : null, tailW: 0.62 * moving, mood, t, glow: 1, stars: Math.min(1, stars), alpha: t > 0.04 ? 1 : 0 },
    });
  }
  return { w, frame, beats: () => w.fx.beats.concat(w.type.beats).concat([{ kind: 'whoosh', t: 4.35, label: 'whoosh: camera swings back to the eye' }, { kind: 'tap', t: T_TAG, label: 'tap: "Paint, not stone" label pops' }]) };
}

// ---------------------------------------------------------------------------------------------------------------------------------
//  Beat 2 : "The fix" - Hewn. The same line of sight enters the skin, the ground falls away under it, it skims over the last stone and
//  leaves through the top : nothing was hit, so the pixel is sky. (The port's verdict for this pixel : slips.)
// ---------------------------------------------------------------------------------------------------------------------------------
export function makeFix(root, W, H, L = {}) {
  const w = buildWorld(root, W, H, { sunY: L.portrait ? 0.3 : 0.2 });
  const zk = L.zk ?? 1;                                              // portrait : the camera zoom is scaled so the same shots fit a narrow frame
  const SHX = 54;                                                 // the last stone's shoulder, where every slipping line passes just above it
  const T_SKIN = 1.55, T_NEAR = 2.38, T_EXIT = 3.15, T_BACK = 5.55, T_TILE = 6.15, T_FLIP = 6.5;
  const rxOut = track([[0, EYE_X + 40], [0.35, EYE_X + 40], [0.62, EYE_X - 30, 'power2.out'], [1.55, X_IN - 60, 'power3.in'], [2.05, -120, 'sine.out'], [2.55, 90, 'sine.inOut'], [3.15, X_OUT, 'power2.in'], [3.85, 1500, 'power1.out'], [5.2, 2500, 'none'], [9, 3500, 'none']]);
  const rxBack = track([[5.5, EYE_X + 1700], [5.95, EYE_X + 190, 'power3.out'], [6.4, EYE_X + 205, 'sine.inOut'], [9, EYE_X + 200, 'none']]);
  const rx = (t) => (t < T_BACK ? rxOut(t) : rxBack(t));
  const sqOut = track([[0, [1, 1]], [0.35, [1, 1]], [0.58, [0.86, 1.14], 'power2.out'], [0.66, [1.3, 0.9], 'power2.in'], [1.5, [1.3, 0.9], 'none'], [1.62, [1.4, 0.84], 'power2.out'], [2.1, [1.1, 0.95], 'sine.out'], [2.45, [1.0, 1.0], 'sine.inOut'], [2.9, [1.15, 0.92], 'power2.in'], [3.15, [1.4, 0.84], 'power2.in'], [3.9, [1.15, 0.94], 'power2.out'], [4.6, [1, 1], 'sine.inOut']]);
  const sqBack = track([[5.5, [1.35, 0.86]], [5.95, [1.35, 0.86], 'none'], [6.05, [0.8, 1.22], 'power3.out'], [6.3, [1.12, 0.92], 'sine.out'], [6.7, [1, 1], 'sine.inOut']]);
  const sq = (t) => (t < T_BACK ? sqOut(t) : sqBack(t));
  const rsT = track([[0, 1.0], [1.6, 1.0], [2.0, 0.78, 'sine.inOut'], [2.9, 0.78], [3.3, 1.15, 'power2.out'], [9, 1.15]]);
  const camX = track([[0, -1050], [0.62, -1050], [1.5, -430, 'power3.inOut'], [2.05, -120, 'sine.inOut'], [2.4, 60, 'sine.inOut'], [3.15, 300, 'power2.inOut'], [3.9, 800, 'power2.out'], [4.4, 120, 'power3.inOut'], [5.4, 640, 'sine.inOut'], [6.05, EYE_X + 170, 'power3.inOut'], [9, EYE_X + 230, 'none']]);
  const camY = track([[0, 60], [1.5, 70, 'power3.inOut'], [2.4, 80, 'sine.inOut'], [3.15, 60, 'power2.inOut'], [3.9, 30, 'power2.out'], [4.4, 250, 'power3.inOut'], [5.4, 240, 'sine.inOut'], [6.05, 20, 'power3.inOut'], [9, 10, 'none']]);
  const camZ = track([[0, 0.9], [0.62, 0.9], [1.5, 1.35, 'power3.inOut'], [2.05, 1.8, 'sine.inOut'], [2.4, 2.15, 'sine.inOut'], [3.15, 1.5, 'power2.inOut'], [3.9, 1.05, 'power2.out'], [4.4, 0.74, 'power3.inOut'], [5.4, 0.86, 'sine.inOut'], [6.05, 1.12, 'power3.inOut'], [9, 1.3, 'none']]);
  const camR = track([[0, -2], [1.5, 1.5, 'power3.inOut'], [2.4, 0, 'sine.inOut'], [3.15, -2.5, 'power2.inOut'], [4.4, 0.6, 'power3.inOut'], [5.4, -0.8, 'sine.inOut'], [6.05, 1.8, 'power3.inOut'], [6.6, 0, 'sine.out']]);
  const sweepX = track([[4.3, -1300], [5.45, 1700, 'power2.inOut']]);
  const topY = (x) => { const tp = w.top; let i = 0; while (i < tp.length - 1 && tp[i][0] < x) i++; return tp[i][1]; };

  w.fx.add('ring', 0.62, EYE_X + 40, LINE_Y, { life: 0.45, r1: 160, w: 10, label: 'whoosh: launch' });
  w.fx.add('streaks', 0.66, 0, 0, { life: 0.8, pos: (t) => [rx(t), LINE_Y], ang: 0, spread: 60, len: 280, label: 'whoosh: launch' });
  // through the skin : one small ring.  near miss : a few ticks (and a quick zoom punch).  out of the top : a small ring and sparkles.
  w.fx.add('ring', T_SKIN, X_IN, LINE_Y, { life: 0.4, r1: 105, w: 8, col: C.chalk, label: 'tap: through the skin' });
  w.fx.add('streaks', 2.0, 0, 0, { life: 1.0, pos: (t) => [rx(t), LINE_Y], ang: 0, spread: 70, len: 220, n: 6 });
  w.fx.add('sparks', T_NEAR, SHX, 86, { life: 0.4, dir: -Math.PI / 2, fan: Math.PI * 0.8, scale: 0.65, n: 6, cols: [C.chalk], label: 'tap: near miss' });
  w.fx.add('ring', T_EXIT, X_OUT, LINE_Y, { life: 0.45, r1: 125, w: 8, col: C.chalk, label: 'tap: out of the top' });
  w.fx.add('sky', T_EXIT, X_OUT + 30, LINE_Y - 30, { life: 0.9, spread: 150, n: 9, scale: 1.0, label: 'sparkle: sky shows through the top' });
  w.fx.add('streaks', 3.2, 0, 0, { life: 1.1, pos: (t) => [rx(t), LINE_Y], ang: 0, spread: 90, len: 340, n: 8, label: 'whoosh: Ray flies out of the top' });
  // the real edge lights up : a sparkle at the head of the sweep, every 0.17 s
  for (let k = 0; k < 6; k++) { const ts = 4.45 + k * 0.17, xs = sweepX(ts); w.fx.add('sky', ts, xs, topY(xs) - 20, { life: 0.7, spread: 90, n: 5, scale: 1.0, rise: 0.6, label: k === 0 ? 'sparkle: the real edge lights up' : 'sparkle: real edge' }); }
  // the return : Ray reaches the eye, the pixel appears and turns sky
  w.fx.add('streaks', 5.58, 0, 0, { life: 0.5, pos: (t) => [rx(t), LINE_Y], ang: Math.PI, spread: 70, len: 300, n: 6, label: 'whoosh: back to the eye' });
  w.fx.add('ring', 5.98, EYE_X + 190, LINE_Y, { life: 0.45, r1: 130, w: 9, col: C.chalk, label: 'tap: Ray lands by the eye' });
  w.fx.add('ring', T_TILE, EYE_X + 380, LINE_Y - 175, { life: 0.35, r0: 30, r1: 100, w: 8, col: C.chalk, label: 'tap: pixel 345 appears (stone)' });
  w.fx.add('sky', T_FLIP, EYE_X + 380, LINE_Y - 175, { life: 1.0, spread: 140, n: 11, scale: 1.1, label: 'tap: pixel 345 turns sky' });
  w.fx.add('ring', T_FLIP, EYE_X + 380, LINE_Y - 175, { life: 0.45, r0: 40, r1: 135, w: 9, col: C.sky3 });

  const P = !!L.portrait, TY = L.ty ?? (P ? 1450 : 965), TS = L.ts ?? (P ? 260 : 205);
  w.type.phrase({ words: [{ s: 'THE', fill: C.chalk, t: 0.2 }, { s: 'FIX', fill: C.gold, t: 0.4 }], cx: W / 2, y: L.ty0 ?? 360, size: L.ts0 ?? 170, t1: 1.3, rot: -3, label: 'THE FIX' });
  if (P) {
    w.type.phrase({ words: [{ s: 'SLIPS', fill: C.chalk, t: 2.34 }], cx: W / 2, y: TY, size: TS, t1: 4.1, rot: -3, label: 'SLIPS' });
    w.type.phrase({ words: [{ s: 'PAST', fill: C.sky, t: 2.62 }], cx: W / 2, y: TY + TS * 0.98, size: TS, t1: 4.1, rot: 2, label: 'PAST' });
    w.type.phrase({ words: [{ s: 'REAL', fill: C.chalk, t: 4.3 }], cx: W / 2, y: TY, size: TS, t1: 6.3, rot: -2, label: 'REAL' });
    w.type.phrase({ words: [{ s: 'EDGE', fill: C.sky, t: 4.45 }], cx: W / 2, y: TY + TS * 0.98, size: TS, t1: 6.3, rot: 2, label: 'EDGE' });
  } else {
    w.type.phrase({ words: [{ s: 'SLIPS', fill: C.chalk, t: 2.34 }, { s: 'PAST', fill: C.sky, t: 2.62 }], cx: W / 2, y: TY, size: TS, t1: 4.1, rot: -2, label: 'SLIPS PAST' });
    w.type.phrase({ words: [{ s: 'REAL', fill: C.chalk, t: 4.3 }, { s: 'EDGE', fill: C.sky, t: 4.45 }], cx: W / 2, y: TY, size: TS, t1: 6.3, rot: -2, label: 'REAL EDGE' });
  }
  w.type.measure();
  const stoneCol = pop(pix(HERO).colPlain, 1.25, 1.35);

  function frame(t) {
    const x = rx(t), [sx, sy] = sq(t);
    const z = camZ(t) * zk * (1 + punch(t, T_NEAR, 0.07, 12) + punch(t, T_EXIT, 0.03, 12));
    const back = t >= T_BACK;
    const eyeS = back ? E('back.out(2.4)')(clamp((t - 5.62) / 0.35)) : E('back.out(2.2)')(clamp(t / 0.35)) * (1 - smooth(4.2, 4.5, t));
    const speed = Math.abs(rx(t + 0.01) - rx(t - 0.01)) / 0.02, moving = clamp(speed / 2200);
    const tail = tailOf((tt) => (t >= T_BACK ? rxBack(Math.max(tt, 5.5)) : rxOut(tt)), LINE_Y, t);
    const mood = t < 0.6 ? 'wow' : t < 2.0 ? 'zip' : t < T_NEAR - 0.1 ? 'wow' : t < 4.1 ? 'zip' : t < T_BACK ? 'happy' : t < 6.0 ? 'zip' : 'happy';
    const emerge = E('back.out(2)')(clamp((t - 0.05) / 0.3));
    const sh = shake(t, T_NEAR, 2.5, 10) + shake(t, T_EXIT, 3.5, 9) + shake(t, T_FLIP, 3, 9);
    const hole = t > 0.35 ? 3300 * E('power1.inOut')(clamp((t - 0.35) / 1.2)) : 0;
    const ghost = smooth(0.6, 1.4, t) * (1 - smooth(3.5, 4.1, t));
    const tagA = pulse(t, 1.25, 0.25, 2.15, 0.2);        // the dashed curve is the old smooth edge : named once, for a beat
    const sw = t > 4.3 ? sweepX(t) : null;
    const sway = t > 1.0 ? 1 : 0;
    const cx = camX(t) + sway * 10 * Math.sin(t * 1.3), cy = camY(t) + sway * 7 * Math.sin(t * 1.7 + 1);
    const hov = t > 6.1 ? Math.sin((t - 6.1) * 5) * 10 : 0;
    const whip = clamp(Math.sin(Math.PI * clamp((t - 5.45) / 0.75))) * (t > 5.45 && t < 6.2 ? 1 : 0);
    // the pixel tile : appears by the eye, shows the stone colour ordinary paints, then turns sky
    let tile = null;
    if (t > T_TILE) {
      const u = t - T_TILE, flipped = t >= T_FLIP;
      tile = { x: EYE_X + 380, y: LINE_Y - 175 + (flipped ? -10 * E('back.out(3)')(clamp((t - T_FLIP) / 0.3)) : 0), sc: E('back.out(2.6)')(clamp(u / 0.3)) * (flipped ? 1 + 0.2 * Math.sin(Math.PI * clamp((t - T_FLIP) / 0.35)) : 1) * 1.5, rot: flipped ? 6 * Math.sin((t - T_FLIP) * 16) * Math.exp(-(t - T_FLIP) * 5) : 0, col: flipped ? SKY_TILE : stoneCol, flash: flipped && t < T_FLIP + 0.12 ? 1 : 0, chalk: flipped };
    }
    const ang = back && t < 5.97 ? Math.PI : 0;
    w.set({
      t, x: cx, y: cy, z, rot: camR(t), shx: sh, shy: shake(t, T_NEAR, 1.8, 10, 61) + shake(t, T_EXIT, 2.5, 9, 77),
      fake: 1, hole, holeX: 60, holeY: 0, ghost, ghostW: 1 + 0.9 * tagA, skinSolid: 1 - smooth(0.6, 1.4, t),
      tags: [{ text: 'Old smooth edge', ax: 0, ay: domeY(0), dx: L.portrait ? 40 : -40, dy: L.portrait ? -170 : -150, a: tagA, size: L.portrait ? 62 : 52 }],
      sightA: EYE_X + 60, sightB: back ? EYE_X + 60 : Math.max(EYE_X + 60, x - 5), sightC: null,
      eye: eyeS, lid: back && t > 6.3 ? 0.9 * clamp(Math.sin((t - 6.3) * 9) * 3, 0, 1) * (t < 6.6 ? 1 : 0) : 0,
      sweep: sw, sweep0: sw != null ? -1700 : null, sweepA: 1 - smooth(5.5, 5.9, t),
      whip, whipDir: -1, tile,
      rayState: { x, y: LINE_Y + hov, ang, sx, sy, rs: (L.rs ?? 1.2) * rsT(t) * clamp(1.5 / z, 1, 1.7) * (0.15 + 0.85 * emerge), tail: moving > 0.04 ? tail : null, tailW: 0.62 * moving, mood, t, glow: 1, stars: 0, alpha: t > 0.04 && !(t > 4.05 && t < T_BACK - 0.04) ? 1 : 0 },
    });
  }
  return { w, frame, beats: () => w.fx.beats.concat(w.type.beats).concat([{ kind: 'tap', t: 0.35, label: 'tap: the fake paint peels away' }, { kind: 'tap', t: 1.25, label: 'tap: "Old smooth edge" label pops' }]) };
}


// ---------------------------------------------------------------------------------------------------------------------------------
//  Beat 3 : "Pixel by pixel" - the row of the picture at the limb, in the same sunny world. Left : stone. Seven pixels differ : ordinary paints them
//  stone, Hewn lets the sky through. Tile colours are the real colours the port lands on (col_plain / col_hewn), the changed ones turn sky cyan.
// ---------------------------------------------------------------------------------------------------------------------------------
export function makePixels(root, W, H, L = {}) {
  const P = !!L.portrait;
  const P0 = L.p0 ?? 338, N = L.n ?? 16, pitch = L.pitch ?? 112, tile = pitch - 12;
  const x0 = (W - pitch * N) / 2 + pitch / 2;
  const yA = L.yA ?? 372, yB = L.yB ?? 692, yG = (yA + yB) / 2;
  const T_P0 = 1.5, DP = 0.13, T_WAVE = 4.2, D = 6.0;
  const defs = el('defs', {}, root);
  // sky : a deeper blue than the other beats so the cyan "sky" pixels stand out, the same sun and clouds
  const sky = buildSky(root, W, H, { gradient: L.skyGrad ?? [[0, '#1976b0'], [0.5, '#2796d0'], [1, '#46bfea']], gradientId: 'pxSky', sunX: L.sunX ?? 0.85, sunY: L.sunY ?? 0.15, clouds: P ? 5 : 7 });
  // the stone strip low in frame : the real outline again, so the video stays one continuous world
  const stripG = el('g', {}, root);
  const S = buildStones(defs, stripG, { c: contour(2700), id: 'strip', BOT: 3600, pebbles: 40 });
  el('path', { d: poly(S.top), fill: 'none', stroke: C.basalt, 'stroke-width': 9, ...ns }, stripG);
  const SK = L.stripK ?? 1, SX = L.stripX ?? 150, SY = L.stripY ?? 800;
  const cam = el('g', {}, root);
  const lanesG = el('g', {}, cam), tiles = el('g', {}, cam);
  const rowsY = [yA, yB];
  const laneL = x0 - pitch / 2 - 24, laneW = pitch * N + 48;
  const lanes = rowsY.map((y) => { const g = el('g', {}, lanesG); el('rect', { x: laneL, y: y - tile / 2 - 26, width: laneW, height: tile + 52, rx: 34, fill: '#272a30', stroke: C.basalt, 'stroke-width': 8, ...ns }, g); return g; });
  const fxBack = el('g', {}, cam);
  const fxl = new FX(cam, fxBack);
  const rayHost = el('g', {}, cam);
  const ray = makeRay(rayHost);
  const screen = el('g', {}, root);
  const type = new Type(screen, W, H);

  const cells = [];
  for (let k = 0; k < N; k++) {
    const p = P0 + k, q = pix(p), x = x0 + k * pitch;
    const changed = p >= 342 && p <= 348;
    for (let r = 0; r < 2; r++) {
      const hewn = r === 1;
      const col = hewn ? (q.hewnHit ? q.colHewn : null) : (q.plainHit ? q.colPlain : null);
      const base = col ? pop(col, 1.25, 1.35) : SKY_TILE;
      const g = el('g', {}, tiles);
      const rect = el('rect', { x: -tile / 2, y: -tile / 2, width: tile, height: tile, rx: 18, fill: rgb(base), stroke: C.basalt, 'stroke-width': 7, ...ns }, g);
      const shade = el('rect', { x: -tile / 2 + 6, y: tile / 2 - 26, width: tile - 12, height: 14, rx: 7, fill: '#000', opacity: 0.16 }, g);
      el('rect', { x: -tile / 2 + 10, y: -tile / 2 + 9, width: tile * 0.46, height: 10, rx: 5, fill: '#fff', opacity: 0.38 }, g);
      cells.push({ g, rect, shade, k, p, x, y: rowsY[r], hewn, changed, base, intro: 0.2 + k * 0.026 + r * 0.14, tp: T_P0 + (p - 342) * DP, tw: T_WAVE + (p - 342) * 0.075 });
    }
  }
  // the edge markers : where the picture's outline sits in each row (the smooth one, the real one)
  const edgeA = el('path', { d: '', fill: 'none', stroke: C.chalk, 'stroke-width': 7, ...ns }, cam);
  const edgeB = el('path', { d: '', fill: 'none', stroke: C.chalk, 'stroke-width': 7, ...ns }, cam);
  const labelsG = el('g', {}, root);                                     // row labels : screen space, pinned to their lane but never leaving the frame
  root.insertBefore(labelsG, screen);                                    // (under the big words)
  const lab = (txt, x, y, size, anchor = 'start') => {
    const g = el('g', {}, labelsG), common = { 'font-family': 'Bricolage Grotesque', 'font-weight': 800, 'font-size': size, 'text-anchor': anchor, 'stroke-linejoin': 'round' };
    el('text', { ...common, x: size * 0.05, y: size * 0.07, fill: C.basalt, stroke: C.basalt, 'stroke-width': size * 0.2, 'data-layout-ignore': '' }, g, txt);
    el('text', { ...common, x: 0, y: 0, fill: C.chalk, stroke: C.basalt, 'stroke-width': size * 0.17, 'paint-order': 'stroke fill', style: '-webkit-text-stroke:0.01px #151618' }, g, txt);
    return { g, x, y };
  };
  const LS = P ? 64 : 58;
  const labA = lab('Ordinary', laneL + 14, yA - tile / 2 - 50, LS), labB = lab('Hewn', laneL + 14, yB - tile / 2 - 50, LS);
  // the white bar in each row is the picture's edge : named once, early, by a small sticker on the Ordinary row's bar
  const labE = lab('Edge', 0, 0, LS * 0.88, 'middle');
  for (const [col, w_] of [[C.basalt, 12], [C.chalk, 5]]) el('path', { d: 'M0 12 L0 46', stroke: col, 'stroke-width': w_, fill: 'none', ...ns }, labE.g);

  const edgeX = (k) => x0 + (k - 0.5) * pitch;
  const k342 = 342 - P0, k349 = 349 - P0;
  // Ray hops along the gap between the rows, in step with the pops
  const gapX = (k) => Math.min(x0 + k * pitch, W - (P ? 130 : 80));
  const rayKeys = [[0.8, [-140, yG]], [1.25, [gapX(k342 - 3), yG], 'power3.out']];
  for (let i = 0; i < 7; i++) rayKeys.push([T_P0 + i * DP - 0.05, [gapX(k342 + i), yG + 18 - 14 * Math.sin(i * 1.3)], 'power2.out']);
  rayKeys.push([2.75, [gapX(k349 + 1.2), yG], 'power2.out'], [D + 2, [gapX(k349 + 1.6), yG], 'sine.inOut']);
  const rpos = track(rayKeys);
  // the camera drifts in on the seven changed pixels
  const mid = x0 + (k342 + 3) * pitch;
  const pan = L.pan ?? 0.6;
  const camX = track([[0, W / 2], [2.6, W / 2, 'none'], [3.6, lerp(W / 2, mid, pan), 'power2.inOut'], [D + 2, lerp(W / 2, mid, pan * 7 / 6), 'none']]);
  const camY = track([[0, H * 0.45], [3.6, lerp(H * 0.45, yG, 0.5), 'power2.inOut'], [D + 2, lerp(H * 0.45, yG, 0.55), 'none']]);
  const camZ = track([[0, 1.0], [2.6, 1.03, 'none'], [3.8, L.zEnd ?? 1.22, 'power2.inOut'], [D + 2, (L.zEnd ?? 1.22) + 0.05, 'none']]);

  for (let i = 0; i < 7; i++) {
    const tp = T_P0 + i * DP, x = x0 + (k342 + i) * pitch;
    fxl.add('sky', tp, x, yB - tile * 0.35, { life: 0.8, spread: 56, n: 5, scale: 1.0, rise: 0.45, label: `tap: pixel ${342 + i} pops to sky` });
    fxl.add('ring', tp, x, yB, { life: 0.35, r0: 30, r1: 70, w: 7, col: C.chalk });
  }
  for (let i = 0; i < 7; i++) fxl.add('sky', T_WAVE + i * 0.075, x0 + (k342 + i) * pitch, yB - tile * 0.4, { life: 0.7, spread: 40, n: 3, scale: 0.9, rise: 0.4, label: i === 0 ? 'sparkle: the changed pixels dance' : 'sparkle: changed pixel' });
  fxl.add('streaks', 0.9, 0, 0, { life: 0.5, pos: (t) => [rpos(t)[0], rpos(t)[1]], ang: 0, spread: 50, len: 240, n: 5, label: 'whoosh: Ray zips in' });
  fxl.add('streaks', 0.2, 0, 0, { life: 0.6, pos: () => [W * 0.1, H * 0.45], ang: 0, spread: 400, len: 300, n: 6, label: 'whoosh: pixels drop in' });

  // words
  const TY = L.ty ?? 972, TS = L.ts ?? 190;
  if (P) {
    type.phrase({ words: [{ s: 'PIXEL', fill: C.chalk, t: 0.1 }], cx: W / 2, y: TY, size: TS, t1: 2.75, rot: -2, label: 'PIXEL' });
    type.phrase({ words: [{ s: 'BY', fill: C.gold, t: 0.28 }], cx: W / 2, y: TY + TS * 0.62, size: TS * 0.7, t1: 2.75, rot: 2, label: 'BY' });
    type.phrase({ words: [{ s: 'PIXEL', fill: C.sky, t: 0.46 }], cx: W / 2, y: TY + TS * 1.5, size: TS, t1: 2.75, rot: -2, label: 'PIXEL' });
    type.phrase({ words: [{ s: 'EDGE', fill: C.chalk, t: 3.05 }], cx: W / 2, y: TY, size: TS * 1.1, t1: 99, rot: -2, label: 'EDGE' });
    type.phrase({ words: [{ s: 'MOVES', fill: C.gold, t: 3.2 }, { s: 'IN', fill: C.sky, t: 3.35 }], cx: W / 2, y: TY + TS * 0.95, size: TS * 0.74, t1: 99, rot: 2, label: 'MOVES IN' });
  } else {
    type.phrase({ words: [{ s: 'PIXEL', fill: C.chalk, t: 0.1 }, { s: 'BY', fill: C.gold, t: 0.28 }, { s: 'PIXEL', fill: C.sky, t: 0.46 }], cx: W / 2, y: TY, size: TS, t1: 2.75, rot: -2, label: 'PIXEL BY PIXEL' });
    type.phrase({ words: [{ s: 'EDGE', fill: C.chalk, t: 3.05 }, { s: 'MOVES', fill: C.gold, t: 3.2 }, { s: 'IN', fill: C.sky, t: 3.35 }], cx: W / 2, y: TY, size: TS, t1: 99, rot: -2, label: 'EDGE MOVES IN' });
  }
  type.measure();

  function frame(t) {
    sky.update(0, 0, 1, t);
    stripG.setAttribute('transform', `translate(${f2(W / 2 - SX * SK - t * 7)} ${f2(SY - 90 * SK)}) scale(${SK})`);
    const z = camZ(t), cx = camX(t), cy = camY(t);
    cam.setAttribute('transform', `translate(${f2(W / 2)} ${f2(H * 0.45)}) scale(${f2(z)}) translate(${f2(-cx)} ${f2(-cy)})`);
    lanes.forEach((g) => { const u = E('power3.out')(clamp(t / 0.35)); g.setAttribute('transform', `translate(${f2(laneL)} 0) scale(${f2(Math.max(0.001, u))} 1) translate(${f2(-laneL)} 0)`); });
    {
      const aE = pulse(t, 0.95, 0.25, 2.0, 0.2), ex = edgeX(349 - P0), ey = yA - tile / 2 - 26;
      labE.g.style.display = aE > 0.01 ? '' : 'none';
      labE.g.setAttribute('transform', `translate(${f2(W / 2 + (ex - cx) * z)} ${f2(H * 0.45 + (ey - cy) * z - 58)}) rotate(-2) scale(${f2(Math.max(0.001, aE) * Math.min(1.12, z))})`);
    }
    for (const [lb, a0] of [[labA, 0.28], [labB, 0.4]]) {
      const px = W / 2 + (lb.x - cx) * z, py = H * 0.45 + (lb.y - cy) * z;
      lb.g.setAttribute('transform', `translate(${f2(Math.max(34, px))} ${f2(py)}) scale(${f2(Math.max(0.001, E('back.out(2.4)')(clamp((t - a0) / 0.3))) * Math.min(1.12, z))})`);
    }
    for (const c of cells) {
      let lift = 0, sc = 1, rot = 0, colr = c.base, flash = 0, chalk = false;
      const si = E('back.out(2.2)')(clamp((t - c.intro) / 0.28));
      if (c.hewn && c.changed) {
        const tau = t - c.tp;
        if (tau < 0) colr = pop(pix(c.p).colPlain, 1.25, 1.35);
        else {
          colr = SKY_TILE; chalk = true;
          const u = clamp(tau / 0.5);
          lift = -46 * E('back.out(3.2)')(clamp(tau / 0.32)) * (1 - 0.12 * smooth(0.4, 1, u));
          sc = 1 + 0.22 * Math.sin(Math.PI * clamp(tau / 0.35)) + 0.08;
          rot = 7 * Math.sin(tau * 18) * Math.exp(-tau * 6);
          flash = clamp(1 - tau / 0.14);
          const dw = t - c.tw;                                  // a second, gentler wave along the changed pixels
          if (dw > 0 && dw < 0.5) lift -= 18 * Math.sin(Math.PI * dw / 0.5);
        }
      }
      c.g.style.display = si > 0.01 ? '' : 'none';
      c.rect.setAttribute('fill', rgb(flash > 0 ? [255, 255, 255] : colr));
      c.rect.setAttribute('stroke', chalk ? C.chalk : C.basalt);
      c.g.setAttribute('transform', `translate(${f2(c.x)} ${f2(c.y + lift)}) rotate(${f2(rot)}) scale(${f2(sc * Math.max(0.001, si))})`);
      c.shade.setAttribute('opacity', 0.16 * (1 - Math.min(1, -lift / 24)));
    }
    // the outline in each row : after the last stone pixel
    const kA = 349 - P0, kB = 342 - P0;
    const mk = (k, y) => `M${f2(edgeX(k))} ${f2(y - tile / 2 - 14)} L${f2(edgeX(k))} ${f2(y + tile / 2 + 14)}`;
    edgeA.setAttribute('d', t > 0.9 ? mk(kA, yA) : '');
    const kEdge = t < T_P0 - 0.05 ? kA : kA - (kA - kB) * clamp((t - (T_P0 - 0.05)) / (7 * DP + 0.1));
    edgeB.setAttribute('d', t > 0.9 ? mk(kEdge, yB) : '');
    const p = rpos(t);
    const mood = t < 0.8 ? 'wow' : t < 1.8 ? 'zip' : t < 3.0 ? 'happy' : 'happy';
    const sp = Math.abs(rpos(t + 0.01)[0] - rpos(t - 0.01)[0]) / 0.02;
    ray.set({ x: p[0], y: p[1] + (t > 2.8 ? Math.sin((t - 2.8) * 5) * 9 : 0), ang: 0, sx: 1 + 0.25 * clamp(sp / 1500), sy: 1 - 0.1 * clamp(sp / 1500), rs: (P ? 1.15 : 1.45) * clamp(1.15 / z, 0.8, 1.2), tail: sp > 200 ? [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11].map((k) => { const q = rpos(t - k * 0.012); return [q[0], q[1]]; }) : null, tailW: 0.5 * clamp(sp / 1500), mood, t, glow: 1, stars: 0, alpha: t > 0.82 ? 1 : 0 });
    fxl.render(t);
    type.render(t);
  }
  return { frame, beats: () => fxl.beats.concat(type.beats).concat([{ kind: 'tap', t: 0.3, label: 'tap: the rows pop in' }, { kind: 'tap', t: 0.95, label: 'tap: "Edge" label pops' }]) };
}
