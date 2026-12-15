// the choreography of the lines of sight: a pure function of time. A "shot" is one line of sight fired at time tf :
//   { p : pixel, mode : 'hewn' | 'plain', tf, tile : index on the screen (or null), tileWorld : [x,y,z] (centre of that tile) , cfg : overrides }
// Where every line ends (hit point on the stone, on the glass, or free to the sky) comes from beams.js (the port's numbers).
import { clamp, lerp, smooth, easeOutCubic, hash2 } from './util.js';
import { SPECS, outcome, at, LENS, FAR, SKY_LIN } from './beams.js';
import { KIND } from './fx.js';

export const HALO = [1.0, 0.36, 0.05];
export const HALO_SKY = [0.2, 0.66, 1.0];
export const CFG = { dHit: 0.5, dSlip1: 0.5, dSlip2: 0.55, dOrb: 0.42, hold: 0.9, widen: 1, orbArc: 2.2 };

const easeOutQuart = (x) => 1 - Math.pow(1 - clamp(x), 4);
const bez = (a, c, b, u) => [0, 1, 2].map((i) => (1 - u) * (1 - u) * a[i] + 2 * (1 - u) * u * c[i] + u * u * b[i]);
const mix3 = (a, b, k) => [lerp(a[0], b[0], k), lerp(a[1], b[1], k), lerp(a[2], b[2], k)];

export function plan(shot) {
  const c = { ...CFG, ...(shot.cfg || {}) };
  const sp = SPECS[shot.p];
  const o = outcome(shot.p, shot.mode);
  const pl = { c, sp, o, tf: shot.tf };
  if (o.kind === 'hit') {
    pl.tLand = shot.tf + c.dHit; // the tap
    pl.tFlip = pl.tLand + c.dOrb;
    pl.start = at(sp, o.E, 0.02);
  } else {
    pl.E1 = o.kind === 'slip' ? Math.max(sp.tIn - 1.5, 2) : 15.0;
    const s0 = o.kind === 'slip' ? sp.tIn : 19.0; // where the "whoosh" is : the limb for a slip, the post's plane for a free line
    const u = Math.cbrt(Math.max(s0 - pl.E1, 0.01) / (FAR - pl.E1));
    pl.tLand = shot.tf + c.dSlip1 + c.dSlip2 * u; // the whoosh
    pl.tFlip = pl.tLand + c.dOrb;
    pl.start = at(sp, o.kind === 'slip' ? sp.tOut : 19.0, 0.02);
  }
  pl.tEnd = pl.tFlip + 0.8;
  return pl;
}

function headDist(pl, t) {
  const tau = t - pl.tf;
  if (tau <= 0) return 0;
  const { c, o } = pl;
  if (o.kind === 'hit') return o.E * easeOutQuart(tau / c.dHit);
  if (tau <= c.dSlip1) return pl.E1 * easeOutCubic(tau / c.dSlip1);
  const u = clamp((tau - c.dSlip1) / c.dSlip2);
  return pl.E1 + (FAR - pl.E1) * u * u * u;
}

const warm = (col, k = 1) => (col ? [Math.min(1, col.r * 1.9 * k + 0.1), Math.min(1, col.g * 1.9 * k + 0.05), Math.min(1, col.b * 1.9 * k)] : [1, 0.7, 0.3]);

// fills the ribbon / particle systems with everything visible at time t. Returns the lens glow.
export function evalShots(shots, t, fx, opts = {}) {
  const { ribbons, particles } = fx;
  let lensGlow = 0;
  const wScale = opts.widthScale ?? 1; // world width of the lines : bigger when the camera is far away
  const la = opts.lineAlpha ?? 1, ca = opts.cometAlpha ?? 1, fs = opts.fx ?? 1; // fs : size of sparks, rings and glows
  const nSpark = opts.sparkN ?? 7, nDust = opts.dustN ?? 4, nGlint = opts.glintN ?? 5;
  const rg = opts.rings ?? 1; // size of the pop rings (0 = none)
  const gl = opts.glows ?? 1; // size of the soft glows at the head, the tap and the whoosh
  for (const shot of shots) {
    const pl = shot.plan || (shot.plan = plan(shot));
    const { c, sp, o } = pl;
    const tau = t - shot.tf;
    if (tau < -0.001 || t > pl.tEnd + 0.2) continue;
    const h = headDist(pl, t);
    const sky = o.kind !== 'hit';
    lensGlow = Math.max(lensGlow, Math.exp(-Math.max(tau, 0) / 0.09));
    // ---- the line itself ----
    const landed = o.kind === 'hit' && tau > c.dHit;
    const passed = sky && t > pl.tLand;
    let aLine = 0.55, aComet = 1.0;
    if (landed) {
      const k = (tau - c.dHit - c.hold) / 0.5;
      aLine = 0.55 * (1 - smooth(0, 1, k));
      aComet = Math.exp(-(tau - c.dHit) / 0.07);
    }
    if (passed) {
      const k = (t - pl.tLand - (c.holdSlip || 0)) / 0.55;
      aLine = 0.55 * (1 - smooth(0, 1, k));
      aComet = 1 - smooth(0.2, 1.0, (t - pl.tLand - (c.holdSlip || 0)) / 1.1);
    }
    const w = 0.022 * wScale;
    const halo = sky && (passed || h > pl.E1 ? true : false) ? mix3(HALO, HALO_SKY, smooth(pl.E1 ?? 0, (pl.E1 ?? 0) + 10, h)) : HALO;
    const hStart = Math.max(0, passed && !c.holdSlip ? h - 14 : 0);
    if (aLine > 0.01 && h > 0.02) ribbons.add(at(sp, hStart), at(sp, h), w * 0.6, halo, aLine * la, 0, passed ? 1.0 : 0.0, 0.8);
    // comet : the bright head with a long tail
    if (aComet > 0.01 && h > 0.02) {
      const L = Math.min(h, o.kind === 'hit' ? 2.6 : 5.5);
      ribbons.add(at(sp, h - L), at(sp, h), w * 1.4, halo, aComet * ca, 1.4, 2.0, 1.15);
    }
    // head glow
    if (h > 0.02 && ((o.kind === 'hit' && tau < c.dHit + 0.12) || (sky && !passed) || (sky && passed && t < pl.tLand + 0.6))) {
      const fade = o.kind === 'hit' ? 1 - smooth(c.dHit, c.dHit + 0.12, tau) : passed ? 1 - smooth(0, 0.6, t - pl.tLand) : 1;
      particles.add(KIND.glow, at(sp, h, 0.0), 0.28 * fs * gl, sky ? mix3([1, 0.8, 0.4], HALO_SKY, smooth(pl.E1, pl.E1 + 6, h)) : [1, 0.62, 0.22], 0.9 * fade);
      particles.add(KIND.spark, at(sp, h, 0.0), 0.12 * fs, [1, 0.95, 0.8], fade);
    }
    // ---- the tap (stone or glass) ----
    if (o.kind === 'hit' && tau >= c.dHit) {
      const k = tau - c.dHit;
      const H = pl.start;
      const nrm = (() => { const l = Math.hypot(H[0], H[2]) || 1; return [H[0] / l, 0, H[2] / l]; })();
      const glass = o.glass;
      const tint = glass ? [0.55, 0.92, 1.0] : [1.0, 0.62, 0.2];
      if (k < 0.2) particles.add(KIND.glow, H, (0.30 * (1 - k / 0.2) + 0.06) * fs * gl, tint, 1 - k / 0.2);
      if (rg > 0 && k < 0.40) particles.add(KIND.ring, H, (0.08 + 0.42 * easeOutCubic(k / 0.40)) * fs * rg, glass ? [0.7, 1, 1] : [1, 0.8, 0.5], Math.pow(1 - k / 0.40, 1.4));
      if (k < 0.28) particles.add(KIND.glint, H, (0.42 * (1 - k / 0.28) + 0.06) * fs, [1, 0.97, 0.85], 1 - k / 0.28);
      for (let i = 0; i < nSpark; i++) {
        const life = 0.42 + hash2(shot.p, i, 3) * 0.3;
        if (k > life) continue;
        const a = hash2(shot.p, i, 1) * 2 - 1, b = hash2(shot.p, i, 2) * 2 - 1, d = hash2(shot.p, i, 4);
        const sp3 = 1.0 + 1.7 * d;
        const tx = -nrm[2], tz = nrm[0];
        const v = [(nrm[0] * (0.6 + 0.4 * d) + tx * a * 1.1), 0.35 + 0.9 * (b * 0.5 + 0.5), (nrm[2] * (0.6 + 0.4 * d) + tz * a * 1.1)];
        const g = 3.2;
        const P = [H[0] + v[0] * sp3 * k, H[1] + v[1] * sp3 * k - 0.5 * g * k * k, H[2] + v[2] * sp3 * k];
        particles.add(KIND.spark, P, ((0.04 + 0.03 * d) * (1 - k / life) + 0.008) * fs, tint, 1 - k / life);
        { const vv = [v[0] * sp3, v[1] * sp3 - g * k, v[2] * sp3]; const tl = 0.03; ribbons.add([P[0] - vv[0] * tl, P[1] - vv[1] * tl, P[2] - vv[2] * tl], P, 0.011 * fs, tint, (1 - k / life) * 0.9, 0.5, 1.0, 1.4); }
      }
      if (opts.bead) { // a small bright bead stays where the line stopped, while the line is held
        const fb = 1 - smooth(0, 1, (k - c.hold) / 0.5);
        particles.add(KIND.glow, H, opts.bead * fs, tint, 0.85 * fb);
        particles.add(KIND.spark, H, opts.bead * 0.42 * fs, [1, 0.97, 0.88], fb);
      }
      const dcol = glass ? [0.8, 0.95, 1.0] : warm(o.col, 0.65);
      for (let i = 0; i < nDust; i++) {
        const life = 0.7;
        if (k > life) continue;
        const a = hash2(shot.p, i, 11) * 2 - 1, d = hash2(shot.p, i, 12);
        const u = k / life;
        const P = [H[0] + nrm[0] * (0.25 + 0.5 * d) * u + -nrm[2] * a * 0.3 * u, H[1] + 0.15 * u + 0.1 * d, H[2] + nrm[2] * (0.25 + 0.5 * d) * u + nrm[0] * a * 0.3 * u];
        particles.add(KIND.dust, P, (0.07 + 0.22 * easeOutCubic(u)) * fs, dcol, 0.55 * (1 - u));
      }
    }
    // ---- the whoosh (a line of sight slipping away) ----
    if (sky && t >= pl.tLand) {
      const k = t - pl.tLand;
      const L = at(sp, o.kind === 'slip' ? sp.tIn + 0.15 : 19.0, 0.02);
      if (k < 0.3) particles.add(KIND.glow, L, (0.34 * (1 - k / 0.3) + 0.05) * fs * gl, [0.5, 0.85, 1.0], 1 - k / 0.3);
      if (rg > 0 && k < 0.5) particles.add(KIND.ring, L, (0.07 + 0.55 * easeOutCubic(k / 0.5)) * fs * rg, [0.7, 0.92, 1.0], Math.pow(1 - k / 0.5, 1.4));
      for (let i = 0; i < nGlint; i++) {
        const life = 0.45;
        const kk = k - hash2(shot.p, i, 21) * 0.18;
        if (kk < 0 || kk > life) continue;
        const sOff = (o.kind === 'slip' ? sp.tIn : 19.0) + hash2(shot.p, i, 22) * (o.kind === 'slip' ? Math.max(sp.tOut - sp.tIn, 0.5) : 2.5) + kk * 6;
        const P = at(sp, sOff, 0.05 + hash2(shot.p, i, 23) * 0.2);
        particles.add(KIND.glint, P, (0.16 * (1 - kk / life) + 0.04) * fs, [0.75, 0.95, 1.0], 1 - kk / life);
      }
    }
    // ---- the orb carrying the colour to its tile, and the flip ----
    if (shot.tileWorld && t >= pl.tLand && t <= pl.tFlip + 0.05) {
      const u = clamp((t - pl.tLand) / c.dOrb);
      const e = u * u * (3 - 2 * u);
      const A = pl.start, B = shot.tileWorld;
      const C = [(A[0] + B[0]) / 2 + (c.orbSide ?? 1.2), Math.max(A[1], B[1]) + c.orbArc + Math.hypot(A[0] - B[0], A[2] - B[2]) * (c.orbLift ?? 0.08), (A[2] + B[2]) / 2];
      const col = sky ? [0.55, 0.85, 1.0] : warm(o.col, 1.0);
      for (let i = 0; i < 6; i++) {
        const uu = clamp(e - i * 0.035);
        const P = bez(A, C, B, uu);
        particles.add(i === 0 ? KIND.spark : KIND.glow, P, (i === 0 ? 0.16 : 0.13 * (1 - i / 7)) * (opts.orbScale ?? 1), col, i === 0 ? 1 : 0.8 * (1 - i / 6));
      }
    }
    if (shot.tileWorld) {
      const k = t - pl.tFlip;
      if (k >= 0 && k < 0.5) {
        const tfx = opts.tileFx ?? 1; // size of the pop at the tile (a small tile row needs a small pop)
        const big = (sky ? 1.5 : 1.0) * tfx;
        const T = shot.tileWorld;
        const P = [T[0], T[1], T[2] + 0.22 * tfx];
        const col = sky ? [0.45, 0.8, 1.0] : warm(o.col, 1.0);
        particles.add(KIND.glow, P, (0.55 + 0.5 * k) * big, col, 1 - k / 0.5);
        if (rg > 0 && k < 0.4) particles.add(KIND.ring, P, (0.14 + 0.75 * easeOutCubic(k / 0.4)) * big * rg, col, Math.pow(1 - k / 0.4, 1.3));
        if (k < 0.3) particles.add(KIND.glint, P, (0.5 * (1 - k / 0.3) + 0.08) * big, [1, 1, 1], 1 - k / 0.3);
      }
    }
  }
  return lensGlow;
}

// the sound-effect beats of a schedule (frame numbers at the given fps)
export function beatsOf(shots, fps = 30) {
  const out = [];
  for (const s of shots) {
    const pl = s.plan || (s.plan = plan(s));
    const hit = pl.o.kind === 'hit';
    out.push({ type: hit ? 'tap' : 'whoosh', frame: Math.round(pl.tLand * fps), t: +pl.tLand.toFixed(3), pixel: s.p, mode: s.mode, outcome: hit ? (pl.o.glass ? 'glass' : 'stone') : pl.o.kind === 'slip' ? 'slip' : 'free' });
    if (s.tileWorld) out.push({ type: 'pixel', frame: Math.round(pl.tFlip * fps), t: +pl.tFlip.toFixed(3), pixel: s.p, mode: s.mode, colour: hit ? 'stone' : 'sky' });
  }
  return out.sort((a, b) => a.frame - b.frame);
}
