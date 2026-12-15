// The three beats of the explainer's hero, as pure functions of time :  busted (ordinary parallax), fix (Hewn), pixels (the row).
// Every position of a line of sight, the skin, the stones comes from geo.js / world.js (the port's data); the choreography below
// decides only WHEN things happen and how they move, never what the verdict is.
import { C, E, track, pulse, clamp, lerp, smooth, f2, el, rgb, pop, hash, rng } from './kit.js';
import { buildWorld, LINE_Y, X_IN, X_OUT, EYE_X } from './world.js';
import { hero, pix, SKY_TILE, HERO } from './geo.js';
import { makeRay } from './ray.js';
import { FX } from './fx.js';
import { Type } from './type.js';

const RAD = 40;
// the comet's tail : the path it flew a moment ago, at most ~460 px long
const tailOf = (xf, y, t, n = 18) => {
  const sp = Math.abs(xf(t + 0.01) - xf(t - 0.01)) / 0.02, dt = Math.min(0.0125, 460 / Math.max(1, sp * n));
  const pts = []; for (let k = 0; k < n; k++) pts.push([xf(t - k * dt), y]);
  return pts;
};
const shake = (t, t0, amp, k = 9, f = 95) => (t < t0 ? 0 : amp * Math.exp(-(t - t0) * k) * Math.sin((t - t0) * f));

// ---------------------------------------------------------------------------------------------------------------------------------
//  Beat 1 : "Busted" - ordinary parallax. The line of sight meets the smooth skin and is stopped : the pixel is painted, the fake outline stays.
// ---------------------------------------------------------------------------------------------------------------------------------
export function makeBusted(root, W, H, L = {}) {
  const w = buildWorld(root, W, H, { sunY: L.portrait ? 0.3 : 0.2 });
  const XC = X_IN - 38, T_BONK = 1.1;       // Ray's head touches the skin here, at this time
  const rx = track([[0, EYE_X + 40], [0.3, EYE_X + 40], [0.55, EYE_X - 30, 'power2.out'], [T_BONK, XC, 'power3.in'], [1.45, XC - 130, 'power2.out'], [2.0, XC - 78, 'sine.inOut'], [2.7, XC - 92, 'sine.inOut'], [3.4, XC - 80, 'sine.inOut'], [8, XC - 86, 'sine.inOut']]);
  const sq = track([[0, [1, 1]], [0.3, [1, 1]], [0.52, [0.86, 1.14], 'power2.out'], [0.58, [1.0, 1.0]], [T_BONK - 0.1, [1.35, 0.86], 'power2.in'], [T_BONK, [1.35, 0.86]], [T_BONK + 0.07, [0.5, 1.5], 'power3.out'], [T_BONK + 0.25, [1.22, 0.86], 'power2.out'], [T_BONK + 0.5, [0.94, 1.07], 'sine.inOut'], [T_BONK + 0.8, [1, 1], 'sine.inOut']]);
  const px = (t) => rx(t);
  const camX = track([[0, L.cx0 ?? -1100], [0.55, L.cx0 ?? -1100], [T_BONK + 0.1, L.cx1 ?? -300, 'power3.inOut'], [2.2, L.cx2 ?? -230, 'sine.out'], [8, L.cx3 ?? -150, 'none']]);
  const camY = track([[0, L.cy0 ?? 90], [T_BONK + 0.1, L.cy1 ?? 140, 'power3.inOut'], [8, L.cy2 ?? 150, 'none']]);
  const camZ = track([[0, L.z0 ?? 0.9], [0.55, L.z0 ?? 0.9], [T_BONK + 0.1, L.z1 ?? 1.45, 'power3.inOut'], [8, L.z2 ?? 1.62, 'none']]);
  const camR = track([[0, -2.5], [T_BONK + 0.1, 0, 'power3.inOut']]);

  // juice at the bonk (tap) : dust, sparks, a shock ring, a flash star ; and the launch whoosh
  const bx = X_IN - 6, by = LINE_Y;
  w.fx.add('ring', T_BONK, bx, by, { life: 0.5, r1: 230, w: 14, label: 'tap: bonk' });
  w.fx.add('puff', T_BONK, bx - 20, by, { life: 0.6, dir: -Math.PI * 0.62, fan: Math.PI * 1.2, scale: 1.25 });
  w.fx.add('sparks', T_BONK, bx, by, { life: 0.5, dir: Math.PI, fan: Math.PI * 1.5, scale: 1.2 });
  w.fx.add('pop', T_BONK + 0.02, bx - 30, by - 20, { life: 0.5, size: 78, col: C.gold, back: true });
  w.fx.add('streaks', 0.62, 0, 0, { life: 0.5, pos: (t) => [rx(t), LINE_Y], ang: 0, spread: 60, len: 260, label: 'whoosh: launch' });
  w.fx.add('ring', 0.55, EYE_X + 40, LINE_Y, { life: 0.45, r1: 150, w: 10, col: C.chalk, label: 'whoosh: launch' });

  // words
  const tx = L.tx ?? W / 2, ty = L.ty ?? 960, ts = L.ts ?? 210;
  if (L.portrait) {
    w.type.phrase({ words: [{ s: 'FAKE', fill: C.ox2, t: 1.2 }], cx: tx, y: ty, size: ts, t1: 7, rot: -3, label: 'FAKE' });
    w.type.phrase({ words: [{ s: 'EDGE', fill: C.chalk, t: 1.42 }], cx: tx, y: ty + ts * 0.98, size: ts, t1: 7, rot: 2, label: 'EDGE' });
  } else w.type.phrase({ words: [{ s: 'FAKE', fill: C.ox2, t: 1.2 }, { s: 'EDGE', fill: C.chalk, t: 1.42 }], cx: tx, y: ty, size: ts, t1: 7, rot: -2, label: 'FAKE EDGE' });
  w.type.measure();

  function frame(t) {
    const x = px(t), [sx, sy] = sq(t);
    const eyeS = E('back.out(2.2)')(clamp(t / 0.35));
    const speed = Math.abs(rx(t + 0.01) - rx(t - 0.01)) / 0.02;
    const moving = clamp(speed / 2400);
    const tail = tailOf(px, LINE_Y, t);
    let mood = t < T_BONK - 0.05 ? (t < 0.5 ? 'wow' : 'zip') : t < T_BONK + 0.28 ? 'bonk' : 'dizzy';
    const emerge = E('back.out(2)')(clamp((t - 0.05) / 0.3));
    const sh = shake(t, T_BONK, 6.5, 8);
    const cx = camX(t), cy = camY(t), z = camZ(t);
    const ang = t < T_BONK ? 0 : 0;
    const dizzy = t > T_BONK + 0.28 ? 1 : 0;
    w.set({
      t, x: cx, y: cy, z, rot: camR(t), shx: sh, shy: shake(t, T_BONK, 4.5, 8, 71),
      fake: 1, hole: 0, ghost: 0,
      sightA: EYE_X + 60, sightB: Math.max(EYE_X + 60, x - 5), sightC: null,
      eye: eyeS, lid: 0,
      rayState: { x, y: LINE_Y, ang, sx, sy, rs: (L.rs ?? 1.25) * clamp(1.5 / z, 1, 1.8) * (0.15 + 0.85 * emerge), tail: moving > 0.05 ? tail : null, tailW: 0.62 * moving, mood, t, glow: 1, stars: dizzy ? 1 : 0, alpha: t > 0.04 ? 1 : 0 },
    });
  }
  return { w, frame, beats: () => w.fx.beats.concat(w.type.beats) };
}

// ---------------------------------------------------------------------------------------------------------------------------------
//  Beat 2 : "The fix" - Hewn. The same line of sight enters the skin, the ground falls away under it, it skims over the last stone and
//  leaves through the top : nothing was hit, so the pixel is sky. (The port's verdict for this pixel : slips.)
// ---------------------------------------------------------------------------------------------------------------------------------
export function makeFix(root, W, H, L = {}) {
  const w = buildWorld(root, W, H, { sunY: 0.2 });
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
  w.fx.add('ring', T_SKIN, X_IN, LINE_Y, { life: 0.45, r1: 150, w: 10, col: C.chalk, label: 'tap: through the skin' });
  w.fx.add('sky', T_SKIN, X_IN + 60, LINE_Y - 40, { life: 0.9, spread: 200, n: 10, scale: 1.1 });
  w.fx.add('streaks', 2.0, 0, 0, { life: 1.0, pos: (t) => [rx(t), LINE_Y], ang: 0, spread: 70, len: 220, n: 6 });
  w.fx.add('sparks', T_NEAR, SHX, 86, { life: 0.5, dir: -Math.PI / 2, fan: Math.PI * 0.9, scale: 0.8, cols: [C.chalk, C.sky3], label: 'tap: near miss' });
  w.fx.add('pop', T_NEAR, SHX + 4, 70, { life: 0.5, size: 42, col: C.sky3, back: true });
  w.fx.add('ring', T_EXIT, X_OUT, LINE_Y, { life: 0.6, r1: 300, w: 14, col: C.chalk, label: 'tap: out of the top' });
  w.fx.add('sky', T_EXIT, X_OUT + 40, LINE_Y - 30, { life: 1.1, spread: 260, n: 16, scale: 1.3, label: 'sparkle: sky' });
  w.fx.add('sparks', T_EXIT, X_OUT, LINE_Y, { life: 0.5, dir: -Math.PI / 2, fan: Math.PI * 1.1, scale: 1.0, cols: [C.sky3, C.chalk, C.gold] });
  w.fx.add('streaks', 3.2, 0, 0, { life: 1.1, pos: (t) => [rx(t), LINE_Y], ang: 0, spread: 90, len: 340, n: 8, label: 'whoosh: out' });
  // the real edge lights up : a sparkle at the head of the sweep, every 0.18 s
  for (let k = 0; k < 6; k++) { const ts = 4.45 + k * 0.17, xs = sweepX(ts); w.fx.add('sky', ts, xs, topY(xs) - 20, { life: 0.7, spread: 90, n: 5, scale: 1.0, rise: 0.6, label: k === 0 ? 'sparkle: real edge lights up' : 'sparkle' }); }
  // the return : Ray reaches the eye, the pixel pops and turns sky
  w.fx.add('streaks', 5.58, 0, 0, { life: 0.5, pos: (t) => [rx(t), LINE_Y], ang: Math.PI, spread: 70, len: 300, n: 6, label: 'whoosh: back to the eye' });
  w.fx.add('ring', 5.98, EYE_X + 190, LINE_Y, { life: 0.5, r1: 200, w: 12, col: C.chalk, label: 'tap: lands' });
  w.fx.add('ring', T_TILE, EYE_X + 380, LINE_Y - 175, { life: 0.35, r0: 30, r1: 110, w: 8, col: C.chalk, label: 'tap: pixel appears' });
  w.fx.add('sky', T_FLIP, EYE_X + 380, LINE_Y - 175, { life: 1.0, spread: 150, n: 14, scale: 1.2, label: 'tap: the pixel turns sky' });
  w.fx.add('ring', T_FLIP, EYE_X + 380, LINE_Y - 175, { life: 0.5, r0: 40, r1: 170, w: 12, col: C.sky3 });
  w.fx.add('sparks', T_FLIP, EYE_X + 380, LINE_Y - 175, { life: 0.5, fan: Math.PI * 2, scale: 0.9, cols: [C.sky3, C.chalk, C.gold] });

  const P = !!L.portrait, TY = L.ty ?? (P ? 1450 : 965), TS = L.ts ?? (P ? 260 : 205);
  w.type.phrase({ words: [{ s: 'THE', fill: C.chalk, t: 0.2 }, { s: 'FIX', fill: C.gold, t: 0.4 }], cx: W / 2, y: L.ty0 ?? 360, size: L.ts0 ?? 170, t1: 1.3, rot: -3, label: 'THE FIX' });
  if (P) {
    w.type.phrase({ words: [{ s: 'SLIPS', fill: C.chalk, t: 2.34 }], cx: W / 2, y: TY, size: TS, t1: 4.1, rot: -3, label: 'SLIPS' });
    w.type.phrase({ words: [{ s: 'PAST', fill: C.sky, t: 2.62 }], cx: W / 2, y: TY + TS * 0.98, size: TS, t1: 4.1, rot: 2, label: 'PAST' });
    w.type.phrase({ words: [{ s: 'REAL', fill: C.chalk, t: 4.3 }], cx: W / 2, y: TY, size: TS, t1: 5.5, rot: -2, label: 'REAL' });
    w.type.phrase({ words: [{ s: 'EDGE', fill: C.sky, t: 4.55 }], cx: W / 2, y: TY + TS * 0.98, size: TS, t1: 5.5, rot: 2, label: 'EDGE' });
  } else {
    w.type.phrase({ words: [{ s: 'SLIPS', fill: C.chalk, t: 2.34 }, { s: 'PAST', fill: C.sky, t: 2.62 }], cx: W / 2, y: TY, size: TS, t1: 4.1, rot: -2, label: 'SLIPS PAST' });
    w.type.phrase({ words: [{ s: 'REAL', fill: C.chalk, t: 4.3 }, { s: 'EDGE', fill: C.sky, t: 4.55 }], cx: W / 2, y: TY, size: TS, t1: 5.5, rot: -2, label: 'REAL EDGE' });
  }
  w.type.measure();
  const stoneCol = pop(pix(HERO).colPlain, 1.25, 1.35);

  function frame(t) {
    const x = rx(t), [sx, sy] = sq(t);
    const z = camZ(t);
    const back = t >= T_BACK;
    const eyeS = back ? E('back.out(2.4)')(clamp((t - 5.62) / 0.35)) : E('back.out(2.2)')(clamp(t / 0.35)) * (1 - smooth(4.2, 4.5, t));
    const speed = Math.abs(rx(t + 0.01) - rx(t - 0.01)) / 0.02, moving = clamp(speed / 2200);
    const tail = tailOf((tt) => (t >= T_BACK ? rxBack(Math.max(tt, 5.5)) : rxOut(tt)), LINE_Y, t);
    const mood = t < 0.6 ? 'wow' : t < 2.0 ? 'zip' : t < T_NEAR - 0.1 ? 'wow' : t < 4.1 ? 'zip' : t < T_BACK ? 'happy' : t < 6.0 ? 'zip' : 'happy';
    const emerge = E('back.out(2)')(clamp((t - 0.05) / 0.3));
    const sh = shake(t, T_NEAR, 2.5, 10) + shake(t, T_EXIT, 3.5, 9) + shake(t, T_FLIP, 3, 9);
    const hole = t > 0.35 ? 3300 * E('power1.inOut')(clamp((t - 0.35) / 1.2)) : 0;
    const ghost = smooth(0.6, 1.4, t);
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
      fake: 1, hole, holeX: 60, holeY: 0, ghost,
      sightA: EYE_X + 60, sightB: back ? EYE_X + 60 : Math.max(EYE_X + 60, x - 5), sightC: null,
      eye: eyeS, lid: back && t > 6.3 ? 0.9 * clamp(Math.sin((t - 6.3) * 9) * 3, 0, 1) * (t < 6.6 ? 1 : 0) : 0,
      sweep: sw, sweep0: sw != null ? -1700 : null, sweepA: 1 - smooth(5.5, 5.9, t),
      whip, whipDir: -1, tile,
      rayState: { x, y: LINE_Y + hov, ang, sx, sy, rs: (L.rs ?? 1.2) * rsT(t) * clamp(1.5 / z, 1, 1.7) * (0.15 + 0.85 * emerge), tail: moving > 0.04 ? tail : null, tailW: 0.62 * moving, mood, t, glow: 1, stars: 0, alpha: t > 0.04 && !(t > 4.05 && t < T_BACK - 0.04) ? 1 : 0 },
    });
  }
  return { w, frame, beats: () => w.fx.beats.concat(w.type.beats).concat([{ kind: 'tap', t: 0.35, label: 'the fake paint peels away' }]) };
}

// ---------------------------------------------------------------------------------------------------------------------------------
//  Beat 3 : "Pixel by pixel" - the row of the picture at the limb. Left : stone. Seven pixels differ : ordinary paints them stone, Hewn lets the
//  sky through. Tile colours are the real colours the port lands on (col_plain / col_hewn), the changed ones turn sky cyan.
// ---------------------------------------------------------------------------------------------------------------------------------
export function makePixels(root, W, H, L = {}) {
  const P0 = L.p0 ?? 338, N = L.n ?? 16, pitch = L.pitch ?? 112, tile = pitch - 12;
  const x0 = (W - pitch * N) / 2 + pitch / 2;
  const bgG = el('g', {}, root);
  el('rect', { width: W, height: H, fill: C.basalt2 }, bgG);
  const blobs = el('g', {}, bgG);
  [[0.1, 0.9, 520, C.ox, 0.22], [0.92, 0.15, 460, C.sky2, 0.18], [0.55, 1.05, 380, C.sand3, 0.14]].forEach(([fx_, fy_, r, col, o]) => el('circle', { cx: W * fx_, cy: H * fy_, r, fill: col, opacity: o }, blobs));
  const sqG = el('g', {}, bgG), sqs = [];
  { const R = rng(21); for (let i = 0; i < 16; i++) { const sz = 60 + R() * 120; sqs.push({ e: el('rect', { x: -sz / 2, y: -sz / 2, width: sz, height: sz, rx: sz * 0.2, fill: [C.sky2, C.ox, C.sand3, C.chalk][i % 4], opacity: 0.09 + R() * 0.07 }, sqG), bx: R() * W, by: R() * H, vx: 14 + R() * 26, vy: -8 - R() * 14, rot: R() * 40, rv: (R() - 0.5) * 12 }); } }
  const cam = el('g', {}, root);
  const lanes = el('g', {}, cam), tiles = el('g', {}, cam);
  const yA = L.yA ?? 372, yB = L.yB ?? 692;
  const rowsY = [yA, yB];
  rowsY.forEach((y) => el('rect', { x: x0 - pitch / 2 - 24, y: y - tile / 2 - 26, width: pitch * N + 48, height: tile + 52, rx: 34, fill: '#272a30', stroke: C.basalt, 'stroke-width': 8, 'vector-effect': 'non-scaling-stroke' }, lanes));
  const fxBack = el('g', {}, cam);
  const fxl = new FX(cam, fxBack);
  const rayHost = el('g', {}, cam);
  const ray = makeRay(rayHost);
  const screen = el('g', {}, root);
  const type = new Type(screen, W, H);

  const cells = [];
  const sky = SKY_TILE;
  for (let k = 0; k < N; k++) {
    const p = P0 + k, q = pix(p), x = x0 + k * pitch;
    const changed = p >= 342 && p <= 348;
    for (let r = 0; r < 2; r++) {
      const hewn = r === 1;
      const col = hewn ? (q.hewnHit ? q.colHewn : null) : (q.plainHit ? q.colPlain : null);
      const base = col ? pop(col, 1.25, 1.35) : sky;
      const g = el('g', {}, tiles);
      const rect = el('rect', { x: -tile / 2, y: -tile / 2, width: tile, height: tile, rx: 18, fill: rgb(base), stroke: C.basalt, 'stroke-width': 7, 'vector-effect': 'non-scaling-stroke' }, g);
      const shade = el('rect', { x: -tile / 2 + 6, y: tile / 2 - 26, width: tile - 12, height: 14, rx: 7, fill: '#000', opacity: 0.16 }, g);
      const hi = el('rect', { x: -tile / 2 + 10, y: -tile / 2 + 9, width: tile * 0.46, height: 10, rx: 5, fill: '#fff', opacity: 0.38 }, g);
      cells.push({ g, rect, shade, hi, k, p, x, y: rowsY[r], hewn, changed, base, stone: col ? pop(col, 1.25, 1.35) : null, tp: 0.55 + (p - 342) * 0.105 });
    }
  }
  // the edge markers : where the picture's outline sits in each row (the fake one, the real one)
  const edgeA = el('path', { d: '', fill: 'none', stroke: C.chalk, 'stroke-width': 7, 'stroke-linecap': 'round', 'vector-effect': 'non-scaling-stroke' }, cam);
  const edgeB = el('path', { d: '', fill: 'none', stroke: C.chalk, 'stroke-width': 7, 'stroke-linecap': 'round', 'vector-effect': 'non-scaling-stroke' }, cam);
  const lab = (txt, x, y, size, anchor = 'start') => { const g = el('g', {}, screen); el('text', { x, y, 'font-family': 'Bricolage Grotesque', 'font-weight': 800, 'font-size': size, fill: C.chalk, 'text-anchor': anchor }, g, txt); return g; };
  const labA = lab('Ordinary', x0 - pitch / 2 - 10, yA - tile / 2 - 52, 56), labB = lab('Hewn', x0 - pitch / 2 - 10, yB - tile / 2 - 52, 56);

  const camZ = track([[0, 1.0], [3, 1.045, 'none'], [9, 1.09, 'none']]);
  const edgeX = (k) => x0 + (k - 0.5) * pitch;
  const k342 = 342 - P0, k349 = 349 - P0;
  // juice : a pop per changed tile + Ray hopping along the Hewn row
  const rayKeys = [[0.0, [x0 + (k342 - 3) * pitch, (yA + yB) / 2]]];
  for (let i = 0; i < 7; i++) rayKeys.push([0.55 + i * 0.105 - 0.04, [x0 + (k342 + i) * pitch, (yA + yB) / 2 + 18 - 14 * Math.sin(i * 1.3)], 'power2.out']);
  rayKeys.push([1.75, [x0 + (k349 + 1.2) * pitch, (yA + yB) / 2], 'power2.out']);
  rayKeys.push([6, [x0 + (k349 + 1.6) * pitch, (yA + yB) / 2], 'sine.inOut']);
  const rpos = track(rayKeys);
  for (let i = 0; i < 7; i++) {
    const tp = 0.55 + i * 0.105, x = x0 + (k342 + i) * pitch;
    fxl.add('sky', tp, x, yB - tile * 0.35, { life: 0.8, spread: 60, n: 6, scale: 1.0, rise: 0.45, label: i === 0 ? 'tap: pixel pops to sky' : 'tap: pixel' });
    fxl.add('ring', tp, x, yB, { life: 0.35, r0: 30, r1: 74, w: 7, col: C.chalk });
  }
  type.phrase({ words: [{ s: 'PIXEL', fill: C.chalk, t: 0.1 }, { s: 'BY', fill: C.gold, t: 0.28 }, { s: 'PIXEL', fill: C.sky, t: 0.46 }], cx: W / 2, y: L.ty ?? 972, size: L.ts ?? 190, t1: 99, rot: -2, label: 'PIXEL BY PIXEL' });
  type.measure();

  function frame(t) {
    const z = camZ(t);
    for (const q of sqs) q.e.setAttribute('transform', `translate(${f2((((q.bx + q.vx * t) % (W + 200)) + W + 200) % (W + 200) - 100)} ${f2((((q.by + q.vy * t) % (H + 200)) + H + 200) % (H + 200) - 100)}) rotate(${f2(q.rot + q.rv * t)})`);
    cam.setAttribute('transform', `translate(${f2(W / 2)} ${f2(H * 0.45)}) scale(${f2(z)}) translate(${f2(-W / 2)} ${f2(-H * 0.45)})`);
    let eA = 0;
    for (const c of cells) {
      let lift = 0, sc = 1, rot = 0, colr = c.base, flash = 0;
      if (c.hewn && c.changed) {
        const tau = t - c.tp;
        if (tau < 0) colr = pop(pix(c.p).colPlain, 1.25, 1.35);
        else {
          colr = sky;
          const u = clamp(tau / 0.5);
          lift = -46 * E('back.out(3.2)')(clamp(tau / 0.32)) * (1 - 0.12 * smooth(0.4, 1, u));
          sc = 1 + 0.22 * Math.sin(Math.PI * clamp(tau / 0.35)) + 0.08;
          rot = 7 * Math.sin(tau * 18) * Math.exp(-tau * 6);
          flash = clamp(1 - tau / 0.14);
        }
      }
      c.rect.setAttribute('fill', rgb(flash > 0 ? [255, 255, 255] : colr));
      c.rect.setAttribute('stroke', c.hewn && c.changed && t >= c.tp ? C.chalk : C.basalt);
      c.g.setAttribute('transform', `translate(${f2(c.x)} ${f2(c.y + lift)}) rotate(${f2(rot)}) scale(${f2(sc)})`);
      c.shade.setAttribute('opacity', 0.16 * (1 - Math.min(1, -lift / 24)));
      c.g.style.filter = '';
    }
    // the outline in each row : after the last stone pixel
    const kA = 349 - P0, kB = 342 - P0;
    const mk = (k, y) => `M${f2(edgeX(k))} ${f2(y - tile / 2 - 14)} L${f2(edgeX(k))} ${f2(y + tile / 2 + 14)}`;
    edgeA.setAttribute('d', mk(kA, yA));
    const moved = clamp((t - 0.45) / 0.15);
    edgeB.setAttribute('d', mk(lerp(kA, kB, E('power3.out')(moved)), yB));
    const p = rpos(t);
    const mood = t < 0.5 ? 'wow' : t < 1.7 ? 'zip' : 'happy';
    const sp = Math.abs(rpos(t + 0.01)[0] - rpos(t - 0.01)[0]) / 0.02;
    ray.set({ x: p[0], y: p[1] + (t > 1.7 ? Math.sin((t - 1.7) * 5) * 9 : 0), ang: 0, sx: 1 + 0.25 * clamp(sp / 1500), sy: 1 - 0.1 * clamp(sp / 1500), rs: 1.45, tail: sp > 200 ? [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11].map((k) => { const q = rpos(t - k * 0.012); return [q[0], q[1]]; }) : null, tailW: 0.5 * clamp(sp / 1500), mood, t, glow: 1, stars: 0, alpha: 1 });
    fxl.render(t);
    type.render(t);
  }
  return { frame, beats: () => fxl.beats.concat(type.beats) };
}
