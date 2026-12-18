// The three beats of the explainer's hero in the new look ("precise and cinematic") : busted (ordinary parallax), fix (Hewn), pixels (the row).
// Same story, same beats, same data as the old look ; only the look and the camera work change.  Every position of a beam, the skin and the stones
// comes from geo.js (the port's data) ; the choreography below decides only WHEN things happen, never what the verdict is.
import { E, track, clamp, lerp, smooth, f2, el, hash, poly } from '../kit.js';
import { pix, HERO, PX, domeY } from '../geo.js';
import { K, SKY_RGB, LABEL_PX, grade, hex, ns, smoothFn, Beam, Marks, Callout } from './look.js';
import { buildWorld3, LINE_Y, X_IN, X_OUT, EYE_X, SHX } from './world3.js';
import EDGE from './edge_hewn.js';
import EDGE_PLAIN from './edge_plain.js';

const ease = (n) => E(n);
const eo3 = ease('power3.out'), eoX = ease('expo.out'), eio2 = ease('power2.inOut'), eio3 = ease('power3.inOut'), eioX = ease('expo.inOut');
// portrait (1080x1920) : the columns the platforms leave clear (TikTok's lower band is 120..780 wide, Shorts' and Reels' are wider ; 8 px of margin on the right) ; every label of the portrait cuts stays inside
const SAFE_X = { x0: 120, x1: 772 };
const rgbCss = (c, a = 1) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;

// y of pixel p's line of sight at world x (the lines are straight : the position is affine in the distance)
export const yAtX = (p, X) => { const q = pix(p), a = q.at(0), b = q.at(1), t = (X - a[0]) / (b[0] - a[0]); return q.at(t)[1]; };

// the camera, drawn as a column of small squares = the picture's pixels (the lines of sight leave from them). Squares grow with the zoom up to a limit.
export function makeSensor(w, ps, o = {}) {
  const g = el('g', { style: 'display:none' }, w.screen);
  const rule = el('path', { d: '', fill: 'none', stroke: K.muted, 'stroke-width': 1, 'stroke-opacity': 0.4 }, g);
  const items = ps.map((p) => ({ p, y: yAtX(p, EYE_X), r: el('rect', { fill: K.basalt, 'fill-opacity': 0.6, stroke: K.muted, 'stroke-width': 1.25, 'stroke-opacity': 0.65 }, g), hot: 0 }));
  const hotCol = o.hotCol || K.chalk;
  return {
    items,
    update(a, hot = {}) {
      g.style.display = a > 0.003 ? '' : 'none';
      if (a <= 0.003) return;
      g.setAttribute('opacity', f2(a));
      const z = w.view.z, s = clamp(7.9 * z, 3.6, 9.5);
      let ymin = 1e9, ymax = -1e9, x = 0;
      for (const it of items) {
        const [sx, sy] = w.toScreen(EYE_X, it.y), h = hot[it.p] || 0;
        x = sx; ymin = Math.min(ymin, sy); ymax = Math.max(ymax, sy);
        it.r.setAttribute('x', f2(sx - s / 2)); it.r.setAttribute('y', f2(sy - s / 2)); it.r.setAttribute('width', f2(s)); it.r.setAttribute('height', f2(s));
        it.r.setAttribute('fill', h > 0.01 ? hotCol : K.basalt); it.r.setAttribute('fill-opacity', f2(h > 0.01 ? 0.25 + 0.7 * h : 0.6));
        it.r.setAttribute('stroke', h > 0.01 ? hotCol : K.muted); it.r.setAttribute('stroke-opacity', f2(h > 0.01 ? 0.95 : 0.65));
      }
      rule.setAttribute('d', `M${f2(x)} ${f2(ymin - s)} L${f2(x)} ${f2(ymax + s)}`);
    },
  };
}

// the head of a beam : a small bright point with a soft glow
export function makeHead(w) {
  const mk = (id, c) => { if (w.defs.querySelector('#' + id)) return; const g = el('radialGradient', { id }, w.defs); el('stop', { offset: 0, 'stop-color': c, 'stop-opacity': 0.9 }, g); el('stop', { offset: 0.22, 'stop-color': c, 'stop-opacity': 0.4 }, g); el('stop', { offset: 1, 'stop-color': c, 'stop-opacity': 0 }, g); };
  mk('headW', '#ffffff'); mk('headS', K.sky);
  const g = el('g', { style: 'display:none' }, w.screen);
  const glow = el('circle', { r: 30, fill: 'url(#headW)' }, g);
  const core = el('circle', { r: 3.3, fill: K.chalk }, g);
  return {
    set(x, y, a, sky = 0, r = 30) {
      g.style.display = a > 0.01 ? '' : 'none';
      if (a <= 0.01) return;
      g.setAttribute('opacity', f2(a));
      glow.setAttribute('cx', f2(x)); glow.setAttribute('cy', f2(y)); glow.setAttribute('r', f2(r)); glow.setAttribute('fill', sky > 0.5 ? 'url(#headS)' : 'url(#headW)');
      core.setAttribute('cx', f2(x)); core.setAttribute('cy', f2(y)); core.setAttribute('fill', sky > 0.5 ? '#e6f3fb' : K.chalk);
    },
  };
}

// a pixel tile : a flat square, a hairline rim, a quick glow and a thin underline when it turns sky
export function makeTile(parent, defs, size = 76) {
  const g = el('g', { style: 'display:none' }, parent);
  const gr = el('radialGradient', { id: 'tileGlow' }, defs); el('stop', { offset: 0, 'stop-color': K.sky, 'stop-opacity': 0.55 }, gr); el('stop', { offset: 1, 'stop-color': K.sky, 'stop-opacity': 0 }, gr);
  const glow = el('circle', { r: size * 1.1, fill: 'url(#tileGlow)', opacity: 0 }, g);
  const rect = el('rect', { x: -size / 2, y: -size / 2, width: size, height: size, fill: '#777' }, g);
  const rim = el('rect', { x: -size / 2, y: -size / 2, width: size, height: size, fill: 'none', stroke: K.chalk, 'stroke-width': 1.5, 'stroke-opacity': 0.8 }, g);
  const ul = el('path', { d: '', stroke: K.sky, 'stroke-width': 2.5, fill: 'none' }, g);
  return {
    g,
    set({ x, y, a, col, glowA = 0, ulP = 0 }) {
      g.style.display = a > 0.003 ? '' : 'none';
      if (a <= 0.003) return;
      g.setAttribute('opacity', f2(a)); g.setAttribute('transform', `translate(${f2(x)} ${f2(y)})`);
      rect.setAttribute('fill', rgbCss(col));
      glow.setAttribute('opacity', f2(glowA));
      ul.setAttribute('d', ulP > 0.001 ? `M${f2(-size / 2)} ${f2(size / 2 + 8)} L${f2(-size / 2 + size * ulP)} ${f2(size / 2 + 8)}` : '');
    },
  };
}

// numerical crossing time of a monotone function of time
export function crossT(fn, x, lo, hi) { for (let i = 0; i < 40; i++) { const m = (lo + hi) / 2; if (fn(m) < x) lo = m; else hi = m; } return (lo + hi) / 2; }

// ---------------------------------------------------------------------------------------------------------------------------------------------------
//  The opening of a clip : the real render, then the match cut into the diagram.  The render's right edge (EDGE : x for rows y0, y0+step, ...) is traced from the
//  top ; the traced line lies down (a similarity morph in the frame of its chord) and becomes the curve the diagram studies, as seen by the static camera cam0 :
//  the real outline for the Fix, the smooth skin for the Busted.  A device, not a registration : nothing in the render is measured against the diagram.
//    makeRender : the picture and its top grade (before the world is built, so they sit behind it) ; openingTrace(w, o) : the trace, on the world's screen layer.
//    o : { EDGE, PV (pivot of the push-in), cam0, curveY(x), W, H, tm }  with  tm = { s0, sd : the trace starts / lasts, m0, m1 : the morph, push : [t, scale],
//    dim0, dimD, fade0, fadeD : the render dims, then fades out, g0, g1 : the top grade fades in }
// ---------------------------------------------------------------------------------------------------------------------------------------------------
export async function makeRender(stage, W, H, src, PV, gradeCss) {
  const img = new Image(); img.src = src; await img.decode();
  img.style.cssText = `position:absolute;left:0;top:0;width:${W}px;height:${H}px;transform-origin:${PV[0]}px ${PV[1]}px;`;
  stage.appendChild(img);
  // a soft graduated grade on the top of the render (like an ND grad) : keeps the headline, set in chalk and accent tone, readable over the bright sky
  const grade0 = document.createElement('div');
  grade0.style.cssText = `position:absolute;left:0;top:0;width:${W}px;height:${H}px;pointer-events:none;opacity:0;background:${gradeCss ?? 'linear-gradient(to bottom, rgba(11,12,14,.62) 0%, rgba(11,12,14,.44) 15%, rgba(11,12,14,.16) 30%, rgba(11,12,14,0) 42%)'};`;
  stage.appendChild(grade0);
  return { img, grade0 };
}
// the trace itself (drawn on w.screen, so it must be created at the point of the stacking order where the scene wants it)
export function openingTrace(w, o) {
  const { EDGE: ED, PV, cam0, curveY, W, H, tm } = o;
  const CY = o.CY ?? H / 2;
  const N = ED.x.length;
  const A0 = ED.x.map((x, k) => [x, ED.y0 + k * ED.step]);
  const rS = track([[0, 1], [tm.push[0], tm.push[1], 'power2.out']]);
  const scrOf = (wx, wy, c) => [W / 2 + (wx - c.x) * c.z, CY + (wy - c.y) * c.z];
  // the curve as it is on screen at the end of the match cut (static camera) ; in a portrait frame it runs from the frame's left edge (o.clipLeft)
  const xa = (() => { let x = -2000; while (x < 0 && scrOf(x, curveY(x), cam0)[1] > H + 40) x += 5; return o.clipLeft ? Math.max(x, cam0.x - (W / 2 + 60) / cam0.z) : x; })();
  const xb = cam0.x + (W / 2 + 60) / cam0.z;
  const B0 = []; for (let i = 0; i < N; i++) { const x = lerp(xa, xb, i / (N - 1)); B0.push(scrOf(x, curveY(x), cam0)); }
  const frameOf = (P) => {
    const f = P[0], l = P[P.length - 1], e = [l[0] - f[0], l[1] - f[1]], n = Math.hypot(e[0], e[1]);
    e[0] /= n; e[1] /= n;
    const m = [(f[0] + l[0]) / 2, (f[1] + l[1]) / 2], nn = [e[1], -e[0]];
    return { m, th: Math.atan2(e[1], e[0]), q: P.map((p) => (p[0] - m[0]) * e[0] + (p[1] - m[1]) * e[1]), d: P.map((p) => (p[0] - m[0]) * nn[0] + (p[1] - m[1]) * nn[1]) };
  };
  const fB = frameOf(B0);
  const traceG = el('g', { style: 'display:none' }, w.screen);
  const traceP = [[26, 0.07, K.chalk], [9, 0.17, K.chalk], [2.2, 0.98, K.chalk]].map(([wd, a, c]) => el('path', { d: '', fill: 'none', stroke: c, 'stroke-width': wd, 'stroke-opacity': a, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, traceG));
  const head = makeHead(w);
  const tracePts = (t) => {
    const s = rS(t), A = A0.map((p) => [PV[0] + (p[0] - PV[0]) * s, PV[1] + (p[1] - PV[1]) * s]);
    const u = clamp((t - tm.m0) / (tm.m1 - tm.m0)), tau = u <= 0 ? 0 : eioX(u);
    if (tau <= 0) return A;
    const fA = frameOf(A), dth = ((fB.th - fA.th + Math.PI * 3) % (2 * Math.PI)) - Math.PI, th = fA.th + dth * tau;
    const e = [Math.cos(th), Math.sin(th)], nn = [e[1], -e[0]], m = [lerp(fA.m[0], fB.m[0], tau), lerp(fA.m[1], fB.m[1], tau)];
    return A.map((_, i) => { const q = lerp(fA.q[i], fB.q[i], tau), d = lerp(fA.d[i], fB.d[i], tau); return [m[0] + e[0] * q + nn[0] * d, m[1] + nn[1] * d + e[1] * q]; });
  };
  return {
    rS,
    // draws the trace at time t ; returns the hand-over (0 : the trace is all there is, 1 : the diagram's own curve has taken over)
    traceAt(t) {
      const f = eoX(clamp((t - tm.s0) / tm.sd)), tau = clamp((t - tm.m0) / (tm.m1 - tm.m0));
      const on = t > tm.s0 && t < tm.m1 + 0.12;
      traceG.style.display = on ? '' : 'none';
      if (!on && traceP[0].getAttribute('d')) for (const p of traceP) p.setAttribute('d', '');          // (nothing left in the hidden group for an audit to mistake for a line)
      const hand = smooth(tm.m1 - 0.08, tm.m1 + 0.08, t);
      head.set(0, 0, 0);
      if (on) {
        const P = tracePts(t), n = tau > 0 ? N : Math.max(2, Math.ceil(f * N));
        const d = poly(P.slice(0, n));
        for (const p of traceP) p.setAttribute('d', d);
        traceG.setAttribute('opacity', f2(1 - hand));
        if (tau <= 0 && f < 0.995) { const last = P[n - 1]; head.set(last[0], last[1], 1, 0, 26); }
      }
      return hand;
    },
    // the render under the trace : pushes in, dims and desaturates, then gives way to the diagram
    renderAt(t, img, grade0) {
      const k1 = eio2(clamp((t - tm.dim0) / tm.dimD)), k2 = eio2(clamp((t - tm.fade0) / tm.fadeD));
      img.style.transform = `scale(${rS(t).toFixed(4)})`;
      img.style.filter = `brightness(${(1 - 0.72 * k1).toFixed(3)}) saturate(${(1 - 0.85 * k1).toFixed(3)})`;
      img.style.opacity = (1 - k2).toFixed(3);
      img.style.display = k2 >= 1 ? 'none' : '';
      grade0.style.opacity = (smooth(tm.g0, tm.g1, t) * (1 - k2)).toFixed(3);
      return k2;
    },
  };
}

// ---------------------------------------------------------------------------------------------------------------------------------------------------
//  The fix (Hewn) : opens on the real render ; its right edge is traced, lies down and becomes the outline we study (a match cut, a device : not a registration).
//  Then the same line of sight enters the skin, the ground falls away under it, it clears the last stone's shoulder by a hair and leaves through the top :
//  nothing was hit, so the pixel is sky.  (The port's verdict for this pixel : slips.)
// ---------------------------------------------------------------------------------------------------------------------------------------------------
export async function makeFix3(stage, W, H, L = {}) {
  const D = L.duration ?? 8.0;
  // the timeline : the defaults are the motion test's (motion3_fix.mp4) ; the final clip (hero3_fix.html) overrides what its voice-over needs through L.T
  const T = { launch: 1.8, xin: 2.52, shoulder: 3.22, xout: 3.92, hend: 4.45, wide: 4.5, dim0: 4.3, dim1: 4.7, sw0: 4.7, sw1: 5.65, ret0: 5.7, arr: 6.2, tile: 5.5, flip: 6.24, wipe: 3.0, ...(L.T || {}) };
  const ko = T.launch / 1.8, O = (x) => x * ko;                    // the opening (render, trace, match cut) is stretched with the launch time
  // the real render, behind everything at first (L.open : the still, its traced edge and the pivot of the push-in, for the portrait cut)
  const OP = L.open || {};
  const PV = OP.PV ?? [1180, 300];
  const { img, grade0 } = await makeRender(stage, W, H, OP.src ?? 'assets/img/hero_post_hewn.jpg', PV, OP.grade);
  const w = buildWorld3(stage, W, H, { cy: L.cy });
  const { hud, marks } = w;
  const LP = L.labelPx ?? LABEL_PX, co = { cam: [30, 62], paint: [70, -150], skin: [-20, -120], gap: [-60, 50], ...(L.co || {}) };
  const fit = L.vertical ? (L.safe ?? SAFE_X) : null;                         // portrait : every label stays inside the platforms' clear columns

  // ---- times ----------------------------------------------------------------------------------------------------------------------------------------
  const T_LAUNCH = T.launch;
  const T_HEAD_END = T.hend;
  const headRaw = track([[T_LAUNCH - 0.15, EYE_X + 30], [T_LAUNCH, EYE_X + 30], [T.xin, X_IN, 'none'], [T.shoulder, SHX, 'none'], [T.xout, X_OUT, 'none'], [T_HEAD_END, 2100, 'none']]);
  const headX = smoothFn(headRaw, 0.09);
  const T_SKIN = crossT(headX, X_IN, T_LAUNCH, T_HEAD_END), T_NEAR = crossT(headX, SHX, T_LAUNCH, T_HEAD_END), T_EXIT = crossT(headX, X_OUT, T_LAUNCH, T_HEAD_END);
  // the end : the real edge lights up, the answer travels back, the pixel (shown as ordinary paints it : stone) turns sky when the answer arrives
  const T_SW0 = T.sw0, T_SW1 = T.sw1, T_RET0 = T.ret0, T_ARR = T.arr, T_TILE = T.tile, T_FLIP = T.flip;
  const T_MORPH0 = O(1.0), T_MORPH1 = O(1.7);
  const CL = L.close || null;                                      // the closing : a slow second pass of the real edge, the camera pulls back, the pixel tile steps aside

  // ---- camera : slow, continuous, expo / power eases, no roll, no shake ----------------------------------------------------------------------------------
  const cam0 = L.cam0 ?? { x: -330, y: 170, z: 0.62 };
  const CT = L.cam ? L.cam({ T, T_LAUNCH, T_SKIN, T_NEAR, T_EXIT, T_MORPH1, T_ARR, T_SW1, T_SW0, T_RET0, T_FLIP, CL, D, cam0 }) : null;       // the portrait cut brings its own camera
  const camX = CT ? CT.camX : track([[0, cam0.x], [T_MORPH1, cam0.x], [T_SKIN, -392, 'power2.inOut'], [T_NEAR, 14, 'power3.inOut'], [T_EXIT, 330, 'power2.inOut'], [T.wide, 0, 'power3.inOut'], [T_SW1, 0], [T_ARR + 0.05, -905, 'power3.inOut'], ...(CL ? [[CL.t0, -880, 'sine.out'], [CL.t1, CL.cam[0], 'power2.inOut'], [D, CL.cam2[0], 'sine.out']] : [[D, -880, 'sine.out']])]);
  const camY = CT ? CT.camY : track([[0, cam0.y], [T_MORPH1, cam0.y], [T_SKIN, 120, 'power2.inOut'], [T_NEAR, 80, 'power3.inOut'], [T_EXIT, 76, 'power2.inOut'], [T.wide, 190, 'power3.inOut'], [T_SW1, 190], [T_ARR + 0.05, 90, 'power3.inOut'], ...(CL ? [[CL.t0, 85, 'sine.out'], [CL.t1, CL.cam[1], 'power2.inOut'], [D, CL.cam2[1], 'sine.out']] : [[D, 85, 'sine.out']])]);
  const camZ = CT ? CT.camZ : track([[0, cam0.z], [T_MORPH1, cam0.z], [T_SKIN, 1.0, 'power2.inOut'], [T_NEAR, 1.75, 'power3.inOut'], [T_EXIT, 1.2, 'power2.inOut'], [T.wide, 0.66, 'power3.inOut'], [T_SW1, 0.66], [T_ARR + 0.05, 0.95, 'power3.inOut'], ...(CL ? [[CL.t0, 1.0, 'sine.out'], [CL.t1, CL.cam[2], 'power2.inOut'], [D, CL.cam2[2], 'sine.out']] : [[D, 1.0, 'sine.out']])]);

  // ---- the opening : the render's right edge, traced, then laid down to become the outline ------------------------------------------------------------------
  const tm = { s0: O(0.32), sd: O(0.62), m0: T_MORPH0, m1: T_MORPH1, push: [T_MORPH1 + 0.2, 1.06], dim0: O(0.95), dimD: O(0.65), fade0: O(1.45), fadeD: O(0.55), g0: 0.08, g1: 0.45 };
  const op = openingTrace(w, { EDGE: OP.EDGE ?? EDGE, PV, cam0, curveY: (x) => w.topY(x), W, H, CY: L.cy, clipLeft: !!L.vertical, tm });
  const hBeam = makeHead(w), hRet = makeHead(w);

  // ---- the beam and its pieces ----------------------------------------------------------------------------------------------------------------------------
  const main = new Beam(w.cam, w.defs), ret = new Beam(w.cam, w.defs);
  const sensor = makeSensor(w, [338, 339, 340, 341, 342, 343, 344, 345, 346, 347, 348, 349, 350, 351], {});
  const stopsFix = (x0, xh) => {
    const Ln = Math.max(1, xh - x0), u = (x) => (x - x0) / Ln;
    if (xh <= X_OUT) return [[0, K.chalk, 0.22], [0.5, K.chalk, 0.7], [1, K.chalk, 1]];
    const uo = u(X_OUT);
    return [[0, K.chalk, 0.22], [uo * 0.5, K.chalk, 0.7], [uo, K.chalk, 0.95], [uo + 1e-4, K.sky, 0.95], [u(X_OUT + 420), K.sky, 0.5], [u(X_OUT + 1300), K.sky, 0]];
  };
  // marks : a quiet ring where the line crosses the skin, a sky ring where it leaves through the top
  marks.add('ring', T_SKIN, X_IN, LINE_Y, { r0: 5, r1: 26, life: 0.55, label: 'ring: the line enters the skin' });
  marks.add('ring', T_EXIT, X_OUT, LINE_Y, { r0: 5, r1: 30, life: 0.6, col: K.sky, label: 'ring: out through the top' });
  marks.add('ring', T_ARR, EYE_X, LINE_Y, { r0: 8, r1: 34, life: 0.6, col: K.sky, label: 'ring: back at the camera' });
  // the near miss : a hairline gap marker (drawn below), which grows from the beam down to the shoulder
  const shY = w.topY(SHX);
  const gapG = el('g', { style: 'display:none' }, w.screen);
  const gapL = el('path', { d: '', fill: 'none', stroke: K.chalk, 'stroke-width': 1.25, 'stroke-opacity': 0.95 }, gapG);
  const gapC = el('path', { d: '', fill: 'none', stroke: K.chalk, 'stroke-width': 1.25, 'stroke-opacity': 0.95 }, gapG);
  // callouts
  const cCam = new Callout(hud, w.screen, 'camera', { size: LP, fit });
  const cPaint = new Callout(hud, w.screen, 'painted, not there', { size: LP, fit });
  const cSkin = new Callout(hud, w.screen, 'old smooth edge', { size: LP, fit });
  const cGap = new Callout(hud, w.screen, 'just clears the stone', { size: LP, side: co.gapSide ?? 'left', fit });
  const cTile1 = hud.mono('ordinary \u00b7 stone', LP), cTile2 = hud.mono('hewn \u00b7 sky', LP), cTileW = 'ordinary \u00b7 stone'.length * 0.62 * LP;
  const tile = makeTile(w.screen, w.defs, L.tile?.size ?? 76);
  const tileLine = el('path', { d: '', fill: 'none', stroke: K.muted, 'stroke-width': 1, 'stroke-opacity': 0.6 }, w.screen);
  const stoneCol = grade(pix(HERO).colPlain);
  // headlines (top left, sentence case, one accent word in the sky tone : Hewn / real)
  const HX = L.hud?.x ?? 120, HY = L.hud?.y ?? 84, HS = L.hud?.size ?? 84;
  const heads = typeof L.heads === 'function' ? L.heads({ T_NEAR, T_SKIN, T_EXIT, T_SW0, T_ARR, T_FLIP }) : [
    { parts: [{ s: 'The ' }, { s: 'fix', c: K.sky }], t0: 0.25, t1: 2.15, label: 'The fix' },
    { parts: [{ s: 'Slips ' }, { s: 'past', c: K.sky }], t0: T_NEAR - 0.1, t1: 4.3, label: 'Slips past' },
    { parts: [{ s: 'The ' }, { s: 'real', c: K.sky }, { s: ' edge' }], t0: T_SW0 - 0.05, t1: T_ARR - 0.1, label: 'The real edge' },
  ];
  for (const h of heads) hud.headline({ parts: h.parts, x: HX, y: HY, size: HS, t0: h.t0, t1: h.t1 ?? 1e9, label: h.label, lh: L.hud?.lh });

  const callP = (t, t0, t1, tin = 0.42) => ({ p: eoX(clamp((t - t0) / tin)), f: 1 - eio2(clamp((t - t1) / 0.3)) });

  function frame(t) {
    // camera
    const dr = smooth(T_MORPH1, T_MORPH1 + 0.8, t);
    const cx = camX(t) + dr * 7 * Math.sin(t * 0.55), cy = camY(t) + dr * 5 * Math.sin(t * 0.7 + 1), cz = camZ(t);
    w.camera(cx, cy, cz);

    // ---- the real render : push-in, dims and desaturates under the trace, then gives way to the diagram
    const k2 = op.renderAt(t, img, grade0);

    // ---- trace / match cut
    const rimA = op.traceAt(t);

    // ---- the diagram appears under the traced line
    const stoneA = eio2(clamp((t - O(1.3)) / O(0.6)));
    w.stone(stoneA, rimA);
    const skinReveal = lerp(w.xL, w.xR, eo3(clamp((t - O(1.5)) / O(0.9))));
    const toGhost = smooth(T_SKIN, T_SKIN + 0.5, t);
    w.skin({ solid: stoneA > 0 ? (1 - toGhost) : 0, ghost: toGhost, reveal: skinReveal });
    const bandA = eio2(clamp((t - O(1.5)) / O(0.55)));
    const wr = 3800 * ease('power1.inOut')(clamp((t - T_SKIN) / T.wipe));
    w.band(wr > 3300 ? 0 : bandA, { x: X_IN, y: LINE_Y, r: wr, feather: 420 });

    // ---- sensor, beam, head
    const hot = { 345: t > T_LAUNCH - 0.05 ? clamp(1 - (t - T_LAUNCH) / 0.5) * 0.4 + 0.6 : 0 };
    sensor.update(smooth(T_LAUNCH - 0.35, T_LAUNCH + 0.15, t), hot);
    const hx = headX(t), onBeam = t > T_LAUNCH - 0.05;
    const x0 = EYE_X + 30;
    const beamBase = t < T.dim0 ? 1 : lerp(1, 0.5, smooth(T.dim0, T.dim1, t));
    const beamA = (t < T_RET0 ? beamBase : lerp(0.5, 1, smooth(T_RET0 - 0.1, T_RET0 + 0.2, t)) * (1 - 0.65 * smooth(T_ARR, T_ARR + 0.8, t)));
    main.set(x0, LINE_Y, Math.max(x0 + 1, hx), LINE_Y, stopsFix(x0, hx), onBeam ? beamA : 0);
    const [hsx, hsy] = w.toScreen(hx, LINE_Y);
    if (onBeam && hx < 2050 && t < T_HEAD_END) hBeam.set(hsx, hsy, clamp(1 - (hx - X_OUT - 400) / 1200), hx > X_OUT + 2 ? 1 : 0, 30); else hBeam.set(0, 0, 0);

    // the return : a pulse in the sky tone, from the exit back to the camera
    const ru = clamp((t - T_RET0) / (T_ARR - T_RET0)), rx = lerp(X_OUT + 150, EYE_X + 30, eio3(ru));
    if (t > T_RET0 && t < T_ARR + 0.25) {
      const tailX = Math.min(X_OUT + 330, rx + 330);
      ret.set(tailX, LINE_Y, rx, LINE_Y, [[0, K.sky, 0], [0.6, K.sky, 0.55], [1, '#eef7fc', 1]], 1 - smooth(T_ARR, T_ARR + 0.25, t));
      const [rsx, rsy] = w.toScreen(rx, LINE_Y); hRet.set(rsx, rsy, 1 - smooth(T_ARR - 0.02, T_ARR + 0.2, t), 1, 28);
    } else { ret.set(0, 0, 0, 0, [], 0); hRet.set(0, 0, 0); }

    // ---- the real edge lights up (and, in the final clip, a slow second pass while the voice says "like real stone")
    const su = clamp((t - T_SW0) / (T_SW1 - T_SW0)), sx1 = lerp(-1650, 1700, eio2(su));
    if (CL && t > CL.scan[0]) {
      const cu = clamp((t - CL.scan[0]) / (CL.scan[1] - CL.scan[0])), cx1 = lerp(-1650, 1700, eio2(cu));
      w.sweep(cx1 - 1150, cx1, 1 - smooth(CL.scan[1] - 0.1, CL.scan[1] + 0.25, t));
    } else w.sweep(sx1 - 1150, sx1, t > T_SW0 ? 1 - smooth(T_SW1 - 0.1, T_SW1 + 0.3, t) : 0);

    // ---- near miss
    {
      const a = clamp((t - T_NEAR) / 0.26), fa = 1 - eio2(clamp((t - (T_NEAR + 1.2)) / 0.35));
      gapG.style.display = a > 0 && fa > 0.003 ? '' : 'none';
      if (a > 0) {
        const [bx, by] = w.toScreen(SHX, LINE_Y), [, sy2] = w.toScreen(SHX, shY), yy = lerp(by, sy2, eoX(a));
        gapG.setAttribute('opacity', f2(fa));
        gapL.setAttribute('d', `M${f2(bx)} ${f2(by + 4)} L${f2(bx)} ${f2(yy)}`);
        gapC.setAttribute('d', `M${f2(bx - 7)} ${f2(by)} L${f2(bx + 7)} ${f2(by)} M${f2(bx - 7)} ${f2(yy)} L${f2(bx + 7)} ${f2(yy)}`);
      }
    }

    // ---- callouts
    {
      const [sx, sy] = w.toScreen(EYE_X, yAtX(338, EYE_X));
      const a = callP(t, T_LAUNCH - 0.25, T_LAUNCH + 0.5 + (T.camHold ?? 0));
      cCam.set(a.p, a.f, sx, sy + 12, co.cam[0], co.cam[1]);
      const b = callP(t, T_LAUNCH + (T.paint0 ?? 0.15), T_SKIN + 0.45 + (T.paintHold ?? 0));
      const [px, py] = w.toScreen(...(co.paintAt ?? [-300, 78]));
      cPaint.set(b.p, b.f, px, py, co.paint[0], co.paint[1]);
      const c = callP(t, T_SKIN + 0.55 + (T.skinLate ?? 0), T_NEAR + 1.0 + (T.skinHold ?? 0));
      const [kx, ky] = w.toScreen(...(co.skinAt ?? [-250, 13]));
      cSkin.set(c.p, c.f, kx, ky, co.skin[0], co.skin[1]);
      const d = callP(t, T_NEAR + (T.gap0 ?? 0.12), T_NEAR + (T.gap1 ?? 1.35));
      const [gx, gy] = w.toScreen(SHX, (shY + LINE_Y) / 2);
      cGap.set(d.p, d.f, gx, gy, co.gap[0], co.gap[1]);
    }

    // ---- the pixel at the camera : stone (what ordinary paints), then sky
    {
      const [sx, sy] = w.toScreen(EYE_X, LINE_Y);
      const out = CL ? 1 - eio2(clamp((t - CL.tileOut) / 0.3)) : 1;
      const a = eo3(clamp((t - T_TILE) / 0.36)) * out, fl = clamp((t - T_FLIP) / 0.14), ulP = eoX(clamp((t - T_FLIP - 0.04) / 0.34));
      const col = [lerp(stoneCol[0], SKY_RGB[0], eo3(fl)), lerp(stoneCol[1], SKY_RGB[1], eo3(fl)), lerp(stoneCol[2], SKY_RGB[2], eo3(fl))];
      let tx = sx + (L.tile?.dx ?? 168); const ty = sy + (L.tile?.dy ?? -150) + (1 - eo3(clamp((t - T_TILE) / 0.36))) * 12;
      if (fit) tx = Math.min(tx, fit.x1 - cTileW - 56);                            // portrait : the tile and its label stay inside the safe columns
      tile.set({ x: tx, y: ty, a, col, glowA: t > T_FLIP ? 1 - eo3(clamp((t - T_FLIP) / 0.55)) : 0, ulP: ulP * out });
      tileLine.setAttribute('d', a > 0.01 ? `M${f2(sx + 20)} ${f2(sy - 12)} L${f2(lerp(sx + 20, tx - 38, eoX(clamp((t - T_TILE) / 0.4))))} ${f2(lerp(sy - 12, ty + 24, eoX(clamp((t - T_TILE) / 0.4))))}` : '');
      tileLine.setAttribute('stroke-opacity', f2(0.6 * out));
      const lx = fit ? Math.max(tx + 56, fit.x0) : tx + 56, ly = ty - 12;
      const la = clamp((t - T_TILE - 0.04) / 0.2) * (1 - smooth(T_FLIP - 0.05, T_FLIP + 0.1, t)), lb = clamp((t - T_FLIP - 0.06) / 0.28) * out;
      cTile1.style.opacity = la.toFixed(3); cTile1.style.transform = `translate(${f2(lx)}px, ${f2(ly + (1 - clamp((t - T_TILE - 0.04) / 0.2)) * 8)}px)`;
      cTile2.style.opacity = lb.toFixed(3); cTile2.style.transform = `translate(${f2(lx)}px, ${f2(ly + (1 - lb) * 8)}px)`;
    }
    marks.render(t);
    hud.render(t);
  }
  const beats = () => [{ kind: 'cut', t: tm.s0, label: 'trace of the real render\u2019s edge starts' }, { kind: 'cut', t: T_MORPH0, label: 'the edge lies down into the outline' }, { kind: 'launch', t: T_LAUNCH, label: 'line of sight leaves the camera' }, { kind: 'cross', t: T_SKIN, label: 'enters the skin (paint peels away)' }, { kind: 'near', t: T_NEAR, label: 'just clears the last stone' }, { kind: 'cross', t: T_EXIT, label: 'leaves through the top (slips past)' }, { kind: 'sweep', t: T_SW0, label: 'the real edge lights up' }, { kind: 'return', t: T_RET0, label: 'the answer travels back' }, { kind: 'tile', t: T_TILE, label: `pixel ${HERO} shown as ordinary paints it (stone)` }, { kind: 'flip', t: T_FLIP, label: `pixel ${HERO} turns sky` }].concat(CL ? [{ kind: 'sweep', t: CL.scan[0], label: 'the real edge lights up again, slowly' }] : []).concat(hud.beats);
  return { w, frame, beats, times: { T_LAUNCH, T_SKIN, T_NEAR, T_EXIT, T_SW0, T_SW1, T_RET0, T_ARR, T_TILE, T_FLIP, D } };
}

// ---------------------------------------------------------------------------------------------------------------------------------------------------
//  Busted (ordinary parallax) : the line of sight meets the smooth skin and is stopped there ; the pixel is painted with the stone's colour, the fake
//  outline stays.  Then every line of the limb pixels (338..348) goes out from the camera's pixels, and every one stops on the skin.
// ---------------------------------------------------------------------------------------------------------------------------------------------------
export async function makeBusted3(stage, W, H, L = {}) {
  const D = L.duration ?? 7.1;
  const w = buildWorld3(stage, W, H);
  const { hud, marks } = w;
  const T_LAUNCH = 0.55, T_BONK = 1.25, T_V = 2.78, DT = 0.1, TF = 0.32, T_TILE = 4.75;
  const cam0 = { x: -560, y: 150, z: 0.66 };
  const camX = track([[0, cam0.x], [0.5, cam0.x], [T_BONK, -520, 'power2.inOut'], [2.3, -505, 'sine.inOut'], [T_V, -650, 'power3.inOut'], [4.4, -640, 'sine.inOut'], [5.3, -1000, 'power3.inOut'], [D, -980, 'none']]);
  const camY = track([[0, cam0.y], [0.5, cam0.y], [T_BONK, 100, 'power2.inOut'], [2.3, 95, 'sine.inOut'], [T_V, 100, 'power3.inOut'], [4.4, 95, 'sine.inOut'], [5.3, 70, 'power3.inOut'], [D, 68, 'none']]);
  const camZ = track([[0, cam0.z], [0.5, cam0.z], [T_BONK, 1.25, 'power3.inOut'], [2.3, 1.3, 'sine.inOut'], [T_V, 1.02, 'power3.inOut'], [4.4, 1.06, 'sine.inOut'], [5.3, 1.0, 'power3.inOut'], [D, 1.04, 'none']]);

  const sensor = makeSensor(w, [336, 337, 338, 339, 340, 341, 342, 343, 344, 345, 346, 347, 348, 349, 350, 351], {});
  const hero = new Beam(w.cam, w.defs), hHero = makeHead(w), hV = makeHead(w);
  const heroX = track([[T_LAUNCH, EYE_X + 30], [T_BONK, X_IN, 'power2.in']]);
  const volley = [];
  for (let p = 338, i = 0; p <= 348; p++, i++) {
    const q = pix(p), t0 = T_V + i * DT, t1 = t0 + TF, y0 = yAtX(p, EYE_X + 30);
    const sl = q.in[0] > -1e8 ? (q.in[0] / Math.sqrt(2400 * 10 * 2400 * 10 - q.in[0] * q.in[0])) : 0;           // slope of the skin at the entry point
    volley.push({ p, t0, t1, a: [EYE_X + 30, y0], b: q.in, beam: new Beam(w.cam, w.defs) });
    marks.add('flash', t1, q.in[0], q.in[1], { r1: 11, label: `flash: line ${p} stops on the skin` });
    marks.add('tick', t1, q.in[0], q.in[1], { ang: Math.atan2(1, -sl), len: 15, col: K.ox2, w: 2, life: 1000, hold: 0 });
  }
  marks.add('flash', T_BONK, X_IN, LINE_Y, { r1: 13, label: 'flash: the line stops on the skin (bonk)' });
  marks.add('tick', T_BONK, X_IN, LINE_Y, { ang: Math.atan2(1, -(X_IN / Math.sqrt(2400 * 10 * 2400 * 10 - X_IN * X_IN))), len: 18, col: K.ox2, w: 2, life: 1000, hold: 0 });

  const cCam = new Callout(hud, w.screen, 'camera', { size: LABEL_PX });
  const cPaint = new Callout(hud, w.screen, 'painted, not there', { size: LABEL_PX, side: 'left' });
  const cTile = hud.mono('ordinary \u00b7 stone', LABEL_PX);
  const tile = makeTile(w.screen, w.defs, 76);
  const tileLine = el('path', { d: '', fill: 'none', stroke: K.muted, 'stroke-width': 1, 'stroke-opacity': 0.6 }, w.screen);
  const stoneCol = grade(pix(HERO).colPlain);
  const HX = 120, HY = 84, HS = 84;
  hud.headline({ parts: [{ s: 'The usual ' }, { s: 'trick', c: K.ox2 }], x: HX, y: HY, size: HS, t0: 0.1, t1: 1.35, label: 'The usual trick' });
  hud.headline({ parts: [{ s: 'Fake', c: K.ox2 }, { s: ' edge' }], x: HX, y: HY, size: HS, t0: 1.35, t1: 2.65, label: 'Fake edge' });
  hud.headline({ parts: [{ s: 'Every line ' }, { s: 'stops', c: K.ox2 }, { s: ' on stone' }], x: HX, y: HY, size: HS, t0: 2.75, t1: 4.45, label: 'Every line stops on stone' });
  hud.headline({ parts: [{ s: 'On ' }, { s: 'stone', c: K.ox2 }], x: HX, y: HY, size: HS, t0: 4.7, t1: 1e9, label: 'On stone' });
  const callP = (t, t0, t1, tin = 0.42) => ({ p: eoX(clamp((t - t0) / tin)), f: 1 - eio2(clamp((t - t1) / 0.3)) });

  function frame(t) {
    const dr = smooth(0.5, 1.3, t);
    w.camera(camX(t) + dr * 6 * Math.sin(t * 0.55), camY(t) + dr * 4 * Math.sin(t * 0.7 + 1), camZ(t));
    w.stone(eio2(clamp((t - 0.05) / 0.6)), eio2(clamp((t - 0.05) / 0.6)));
    w.skin({ solid: 1, ghost: 0, reveal: lerp(w.xL, w.xR, eo3(clamp((t - 0.1) / 0.8))) });
    w.band(eio2(clamp((t - 0.25) / 0.6)), null);
    const hot = {}; for (const v of volley) { const h = t >= v.t0 ? 0.55 + 0.45 * clamp(1 - (t - v.t0) / 0.5) : 0; hot[v.p] = h; }
    if (t >= T_LAUNCH - 0.05) hot[345] = Math.max(hot[345] || 0, 0.55 + 0.45 * clamp(1 - (t - T_LAUNCH) / 0.5));
    sensor.update(smooth(0.2, 0.7, t), hot);

    // the first line : stops on the skin ; then it gives way to the volley
    const hx = heroX(t), heroA = (t > 2.2 ? 1 - eio2(clamp((t - 2.2) / 0.4)) : 1) * (t > T_LAUNCH - 0.03 ? 1 : 0);
    hero.set(EYE_X + 30, LINE_Y, Math.max(EYE_X + 31, hx), LINE_Y, [[0, K.chalk, 0.22], [0.5, K.chalk, 0.7], [1, K.chalk, 1]], heroA);
    const [hsx, hsy] = w.toScreen(hx, LINE_Y);
    hHero.set(hsx, hsy, t > T_LAUNCH && t < T_BONK + 0.06 ? 1 : 0, 0, 30);

    // the volley : eleven lines, one every 0.1 s, each accelerates into the skin and stops
    let headSet = false;
    for (const v of volley) {
      const u = (t - v.t0) / TF;
      if (u <= 0) { v.beam.set(0, 0, 0, 0, [], 0); continue; }
      const k = ease('power2.in')(clamp(u)), hx2 = lerp(v.a[0], v.b[0], k), hy2 = lerp(v.a[1], v.b[1], k);
      const done = clamp((t - v.t1) / 0.4), alpha = lerp(1, 0.78, done);
      v.beam.set(v.a[0], v.a[1], hx2, hy2, [[0, K.chalk, 0.18], [0.5, K.chalk, 0.6], [1, K.chalk, 1]], alpha);
      if (u < 1.05 && !headSet) { const [vx, vy] = w.toScreen(hx2, hy2); hV.set(vx, vy, 1 - smooth(0.9, 1.05, u), 0, 26); headSet = true; }
    }
    if (!headSet) hV.set(0, 0, 0);

    // callouts
    {
      const [sx, sy] = w.toScreen(EYE_X, yAtX(338, EYE_X));
      const a = callP(t, 0.45, 1.5); cCam.set(a.p, a.f, sx, sy + 12, 30, 62);
      const b = callP(t, T_BONK + 0.45, 4.45);
      const [px, py] = w.toScreen(-60, 100); cPaint.set(b.p, b.f, px, py, 60, -190);
    }
    // the pixel at the camera : ordinary paints it with the stone's colour
    {
      const [sx, sy] = w.toScreen(EYE_X, LINE_Y);
      const a = eo3(clamp((t - T_TILE) / 0.36)), tx = sx + 168, ty = sy - 150 + (1 - a) * 12;
      tile.set({ x: tx, y: ty, a, col: stoneCol, glowA: 0, ulP: 0 });
      const k = eoX(clamp((t - T_TILE) / 0.4));
      tileLine.setAttribute('d', a > 0.01 ? `M${f2(sx + 20)} ${f2(sy - 12)} L${f2(lerp(sx + 20, tx - 38, k))} ${f2(lerp(sy - 12, ty + 24, k))}` : '');
      const la = clamp((t - T_TILE - 0.1) / 0.3);
      cTile.style.opacity = la.toFixed(3); cTile.style.transform = `translate(${f2(fit ? Math.max(tx + 56, fit.x0) : tx + 56)}px, ${f2(ty - 12 + (1 - la) * 8)}px)`;
    }
    marks.render(t); hud.render(t);
  }
  const beats = () => [{ kind: 'launch', t: T_LAUNCH, label: 'first line leaves the camera' }, { kind: 'hit', t: T_BONK, label: 'it stops on the skin' }].concat(volley.map((v) => ({ kind: 'hit', t: v.t1, label: `line ${v.p} stops on the skin` }))).concat([{ kind: 'tile', t: T_TILE, label: `pixel ${HERO} painted with stone` }]).concat(hud.beats);
  return { w, frame, beats, times: { T_LAUNCH, T_BONK, T_V, DT, TF, T_TILE, D } };
}

// ---------------------------------------------------------------------------------------------------------------------------------------------------
//  Busted, the final clip (9.9 s slot).  Opens ON the plain render (ordinary parallax : the post keeps the mesh's smooth outline) : its smooth right edge is traced,
//  lies down and becomes the smooth skin of the diagram.  Then, for each pixel, the line of sight goes into the stone until it hits something : the first line stops on
//  the skin, then the volley (pixels 338..348, every one of them a pixel the port decides with a hit) ; the last three, at the edge, stop on it too.
//  Every landing time below is a cue of the voice-over (times from the clip's start) :
//     "Here's why." 0.15-0.99 . "For each pixel, the trick follows your line of sight into the stone until it hits something." 1.07-5.63
//     . "At the edge, it always hits something." 5.67-7.79 . "So the edge never changes." 7.83-9.55
//  The first line lands at 2.9 s ("line of sight"), the last tick at 7.2 s, "Every line stops on stone" lands on "always hits" (6.6 s).
// ---------------------------------------------------------------------------------------------------------------------------------------------------
export async function makeBusted3F(stage, W, H, L = {}) {
  const D = L.duration ?? 9.9;
  const T = {
    trace0: 0.32, traceD: 0.62, morph0: 0.95, morph1: 1.75,
    ripple: 1.45, launch: 1.95, bonk: 2.9,
    land: { 338: 3.70, 339: 3.98, 340: 4.26, 341: 4.54, 342: 4.82, 343: 5.10, 344: 5.38, 346: 6.05, 347: 6.60, 348: 7.20 },       // the volley : when each line stops on the skin
    flight: 0.42, tile: 7.95, sweep: [8.1, 9.2],
    ...(L.T || {}),
  };
  // (L.open : the still, its traced edge, the pivot of the push-in ; L.cy : the screen y of the camera's centre ; L.cam0 / L.camK : the portrait cut's own camera)
  const OP = L.open || {};
  const PV = OP.PV ?? [1190, 300];
  const { img, grade0 } = await makeRender(stage, W, H, OP.src ?? 'assets/img/hero_post_plain.jpg', PV, OP.grade);
  const w = buildWorld3(stage, W, H, { cy: L.cy });
  const { hud, marks } = w;
  const LP = L.labelPx ?? LABEL_PX, co = { cam: [30, 62], paint: [60, -190], ...(L.co || {}) };
  const fit = L.vertical ? (L.safe ?? SAFE_X) : null;                         // portrait : every label stays inside the platforms' clear columns
  const cam0 = L.cam0 ?? { x: -560, y: 150, z: 0.66 };
  const tm = { s0: T.trace0, sd: T.traceD, m0: T.morph0, m1: T.morph1, push: [T.morph1 + 0.2, 1.06], dim0: 0.9, dimD: 0.65, fade0: 1.4, fadeD: 0.55, g0: 0.08, g1: 0.45 };
  const op = openingTrace(w, { EDGE: OP.EDGE ?? EDGE_PLAIN, PV, cam0, curveY: domeY, W, H, CY: L.cy, clipLeft: !!L.vertical, tm });

  // ---- camera : wide while the render gives way, pushes in on the first stop, falls back for the volley, closes in on the edge, then the whole picture ----
  const K1 = [0, T.morph1, T.bonk, 3.4, 3.78, 5.3, 6.05, 7.4, 8.15, D];
  const KV = L.camK ?? {};
  const cx = KV.cx ?? [-560, -560, -520, -505, -650, -640, -360, -330, -625, -600];
  const cy = KV.cy ?? [150, 150, 100, 95, 100, 95, 48, 45, 80, 78];
  const cz = KV.cz ?? [0.66, 0.66, 1.25, 1.3, 1.02, 1.06, 1.55, 1.6, 0.95, 0.97];
  const EA = ['none', 'none', 'power2.inOut', 'sine.inOut', 'power3.inOut', 'sine.inOut', 'power3.inOut', 'sine.inOut', 'power3.inOut', 'none'];
  const mkTrack = (v) => track(K1.map((t, i) => [t, v[i], EA[i]]));
  const camX = mkTrack(cx), camY = mkTrack(cy), camZ = mkTrack(cz);

  // ---- the lines of sight : the first (the hero pixel, 345), then the volley ----------------------------------------------------------------------------
  const sensor = makeSensor(w, [336, 337, 338, 339, 340, 341, 342, 343, 344, 345, 346, 347, 348, 349, 350, 351], {});
  const lines = [];
  const slopeAt = (x) => x / Math.sqrt(2400 * 10 * 2400 * 10 - x * x);                   // slope of the skin (the circle of the port) at x
  const add = (p, t0, t1, ease0, big) => {
    const q = pix(p), y0 = yAtX(p, EYE_X + 30), sl = q.in[0] > -1e8 ? slopeAt(q.in[0]) : 0;
    lines.push({ p, t0, t1, a: [EYE_X + 30, y0], b: q.in, beam: new Beam(w.cam, w.defs), head: makeHead(w), ease: ease(ease0), q });
    marks.add('flash', t1, q.in[0], q.in[1], { r1: big ? 14 : 11, label: `flash: line ${p} stops on the skin` });
    marks.add('tick', t1, q.in[0], q.in[1], { ang: Math.atan2(1, -sl), len: big ? 18 : 15, col: K.ox2, w: 2, life: 1000, hold: 0 });
    if (big) marks.add('ring', t1, q.in[0], q.in[1], { r0: 6, r1: 34, life: 0.6, col: K.ox2, a: 0.9 });
  };
  add(HERO, T.launch, T.bonk, 'power1.in', true);
  for (const p of Object.keys(T.land).map(Number)) add(p, T.land[p] - T.flight, T.land[p], 'power2.in', p >= 346);
  const callout = [new Callout(hud, w.screen, 'camera', { size: LP, fit }), new Callout(hud, w.screen, 'painted, not there', { size: LP, side: 'left', fit })];
  const [cCam, cPaint] = callout;
  const cTile = hud.mono('ordinary \u00b7 stone', LP), cTileW = 'ordinary \u00b7 stone'.length * 0.62 * LP;
  const tile = makeTile(w.screen, w.defs, L.tile?.size ?? 76);
  const tileLine = el('path', { d: '', fill: 'none', stroke: K.muted, 'stroke-width': 1, 'stroke-opacity': 0.6 }, w.screen);
  const stoneCol = grade(pix(HERO).colPlain);

  // ---- headlines ------------------------------------------------------------------------------------------------------------------------------------
  const HX = L.hud?.x ?? 120, HY = L.hud?.y ?? 84, HS = L.hud?.size ?? 84;
  const heads = typeof L.heads === 'function' ? L.heads() : [
    { parts: [{ s: 'Fake', c: K.ox2 }, { s: ' edge' }], t0: 0.4, t1: 2.0, label: 'Fake edge' },
    { parts: [{ s: 'The usual ' }, { s: 'trick', c: K.ox2 }], t0: 2.1, t1: 6.15, label: 'The usual trick' },
    { parts: [{ s: 'Every line ' }, { s: 'stops', c: K.ox2 }, { s: ' on stone' }], t0: 6.45, t1: 7.9, label: 'Every line stops on stone' },
    { parts: [{ s: 'The edge ' }, { s: 'never changes', c: K.ox2 }], t0: 8.12, t1: 1e9, label: 'The edge never changes' },
  ];
  for (const h of heads) hud.headline({ parts: h.parts, x: HX, y: HY, size: HS, t0: h.t0, t1: h.t1 ?? 1e9, label: h.label, lh: L.hud?.lh });
  const callP = (t, t0, t1, tin = 0.42) => ({ p: eoX(clamp((t - t0) / tin)), f: 1 - eio2(clamp((t - t1) / 0.3)) });

  function frame(t) {
    const dr = smooth(T.morph1, T.morph1 + 0.8, t);
    w.camera(camX(t) + dr * 6 * Math.sin(t * 0.55), camY(t) + dr * 4 * Math.sin(t * 0.7 + 1), camZ(t));

    // ---- the plain render, its smooth edge traced, laid down into the skin ; the stone and the painted band come in under it
    op.renderAt(t, img, grade0);
    const hand = op.traceAt(t);
    const stoneA = eio2(clamp((t - 1.2) / 0.6));
    w.stone(stoneA, stoneA);
    w.skin({ solid: hand, ghost: 0, reveal: 1e9 });
    w.band(eio2(clamp((t - 1.45) / 0.55)), null);

    // ---- the picture's pixels, one after the other ("for each pixel") ; then each one lights as its line leaves
    const hot = {};
    sensor.items.forEach((it, i) => { const u = (t - (T.ripple + i * 0.03)) / 0.3; hot[it.p] = u > 0 && u < 1 ? Math.sin(Math.PI * u) * 0.9 : 0; });
    for (const v of lines) if (t >= v.t0) hot[v.p] = Math.max(hot[v.p] || 0, 0.55 + 0.45 * clamp(1 - (t - v.t0) / 0.5));
    sensor.update(smooth(T.ripple - 0.15, T.ripple + 0.25, t), hot);

    // ---- the lines : each one runs into the skin and stops there
    for (const v of lines) {
      const u = (t - v.t0) / (v.t1 - v.t0);
      if (u <= 0) { v.beam.set(0, 0, 0, 0, [], 0); v.head.set(0, 0, 0); continue; }
      const k = v.ease(clamp(u)), hx = lerp(v.a[0], v.b[0], k), hy = lerp(v.a[1], v.b[1], k);
      const done = clamp((t - v.t1) / 0.4);
      v.beam.set(v.a[0], v.a[1], hx, hy, [[0, K.chalk, 0.18], [0.5, K.chalk, 0.6], [1, K.chalk, 1]], lerp(1, 0.78, done));
      const [sx, sy] = w.toScreen(hx, hy);
      v.head.set(sx, sy, u < 1 ? 1 : 1 - clamp((u - 1) * (v.t1 - v.t0) / 0.14), 0, v.p === HERO ? 30 : 26);
    }

    // ---- callouts
    {
      const [sx, sy] = w.toScreen(EYE_X, yAtX(338, EYE_X));
      const a = callP(t, T.ripple + 0.1, T.launch + (co.camEnd ?? 0.4)); cCam.set(a.p, a.f, sx, sy + 12, co.cam[0], co.cam[1]);
      const b = callP(t, 4.05, 5.8);
      const [px, py] = w.toScreen(...(co.paintAt ?? [-60, 100])); cPaint.set(b.p, b.f, px, py, co.paint[0], co.paint[1]);
    }

    // ---- the closing : the smooth skin is lit once (it is the edge, and it does not change) ; the pixel at the camera, painted with stone
    {
      const su = clamp((t - T.sweep[0]) / (T.sweep[1] - T.sweep[0])), s1 = lerp(-1780, 520, eio2(su));
      w.skinSweep(s1 - 900, s1, t > T.sweep[0] ? 1 - smooth(T.sweep[1] - 0.15, T.sweep[1] + 0.25, t) : 0);
      const [sx, sy] = w.toScreen(EYE_X, LINE_Y);
      const a = eo3(clamp((t - T.tile) / 0.36)), ty = sy + (L.tile?.dy ?? -150) + (1 - a) * 12;
      let tx = sx + (L.tile?.dx ?? 168);
      if (fit) tx = Math.min(tx, fit.x1 - cTileW - 56);                            // portrait : the tile and its label stay inside the safe columns
      tile.set({ x: tx, y: ty, a, col: stoneCol, glowA: 0, ulP: 0 });
      const k = eoX(clamp((t - T.tile) / 0.4));
      tileLine.setAttribute('d', a > 0.01 ? `M${f2(sx + 20)} ${f2(sy - 12)} L${f2(lerp(sx + 20, tx - 38, k))} ${f2(lerp(sy - 12, ty + 24, k))}` : '');
      const la = clamp((t - T.tile - 0.1) / 0.3);
      cTile.style.opacity = la.toFixed(3); cTile.style.transform = `translate(${f2(tx + 56)}px, ${f2(ty - 12 + (1 - la) * 8)}px)`;
    }
    marks.render(t); hud.render(t);
  }
  const beats = () => [{ kind: 'cut', t: tm.s0, label: 'trace of the plain render\u2019s smooth edge starts' }, { kind: 'cut', t: T.morph0, label: 'the edge lies down into the smooth skin' }, { kind: 'launch', t: T.launch, label: `first line of sight (pixel ${HERO}) leaves the camera` }]
    .concat(lines.map((v) => ({ kind: 'hit', t: v.t1, label: `line ${v.p} stops on the skin` })))
    .concat([{ kind: 'sweep', t: T.sweep[0], label: 'the smooth skin is lit : the edge does not change' }, { kind: 'tile', t: T.tile, label: `pixel ${HERO} painted with stone` }]).concat(hud.beats);
  return { w, frame, beats, times: { T_LAUNCH: T.launch, T_BONK: T.bonk, T_LAND: T.land, T_TILE: T.tile, D } };
}

// ---------------------------------------------------------------------------------------------------------------------------------------------------
//  Pixel by pixel : the row of the picture at the limb.  Left : stone.  Seven pixels (342..348) differ : ordinary paints them stone, Hewn lets the sky
//  through.  Tile colours are the real colours the port lands on (col_plain / col_hewn), graded like the stone ; the changed ones turn sky.
// ---------------------------------------------------------------------------------------------------------------------------------------------------
export async function makePixels3(stage, W, H, L = {}) {
  const D = L.duration ?? 6.0;
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('width', W); svg.setAttribute('height', H); svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.style.cssText = 'position:absolute;left:0;top:0;';
  stage.appendChild(svg);
  const defs = el('defs', {}, svg);
  const gr = el('radialGradient', { id: 'pxGlow' }, defs); el('stop', { offset: 0, 'stop-color': K.sky, 'stop-opacity': 0.5 }, gr); el('stop', { offset: 1, 'stop-color': K.sky, 'stop-opacity': 0 }, gr);
  const cam = el('g', { 'data-layout-allow-overflow': '' }, svg);                // the row is longer than the frame once the camera pushes in
  const hudHost = { appendChild: (e) => stage.appendChild(e) };
  const { HUD } = await import('./look.js');
  const hud = new HUD(stage, W, H);

  const P0 = L.p0 ?? 330, N = L.n ?? 28, pitch = L.pitch ?? 60, tile = pitch - 1;         // 28 tiles x 60 = 1680 px : the row sits on the same 120 px margins as the headline
  const x0 = (W - pitch * N) / 2 + pitch / 2 + pitch * 0;
  const yA = L.yA ?? 500, yB = L.yB ?? 668;
  // the timeline : the defaults are the test page's (pixels3.html) ; the final clip (hero3_pixels.html) overrides what its voice-over needs through L.T
  const T = { fill0: 0.2, fillK: 0.02, fillR: 0.14, p0: 1.5, dp: 0.13, wave: 4.2, edgeA: 0.9, labA: 0.3, labB: 0.42, labC0: 0.7, labC1: 3.0, labE0: 0.95, labE1: 2.0, h1: [0.1, 2.75], h2: [3.05, 1e9], ...(L.T || {}) };
  const T_P0 = T.p0, DP = T.dp, T_WAVE = T.wave;
  const k342 = 342 - P0, k349 = 349 - P0;
  const SKY = SKY_RGB, skyTile = SKY;
  const cells = [];
  const gTiles = el('g', {}, cam), gUl = el('g', {}, cam), gGlow = el('g', {}, cam);
  for (let k = 0; k < N; k++) {
    const p = P0 + k, q = pix(p), x = x0 + k * pitch, changed = p >= 342 && p <= 348;
    for (let r = 0; r < 2; r++) {
      const hewn = r === 1;
      const colRaw = hewn ? (q.hewnHit ? q.colHewn : null) : (q.plainHit ? q.colPlain : null);
      const base = colRaw ? grade(colRaw) : skyTile;
      const before = changed && hewn ? grade(q.colPlain) : base;          // the Hewn row's changed pixels start as ordinary paints them
      const rect = el('rect', { x: x - tile / 2, y: (r ? yB : yA) - tile / 2, width: tile, height: tile, fill: rgbCss(before) }, gTiles);
      const c = { rect, k, p, x, y: r ? yB : yA, hewn, changed, base, before, intro: T.fill0 + k * T.fillK + r * T.fillR, tp: T_P0 + (p - 342) * DP, tw: T_WAVE + (p - 342) * 0.075 };
      if (hewn && changed) {
        c.glow = el('circle', { cx: x, cy: yB, r: tile * 1.15, fill: 'url(#pxGlow)', opacity: 0 }, gGlow);
        c.ul = el('path', { d: '', stroke: K.sky, 'stroke-width': 2, fill: 'none' }, gUl);
      }
      cells.push(c);
    }
  }
  // the edge of the picture in each row : a hairline between the last stone pixel and the first sky pixel
  const edge = [el('path', { d: '', fill: 'none', stroke: K.chalk, 'stroke-width': 1.5, 'stroke-opacity': 0.95 }, cam), el('path', { d: '', fill: 'none', stroke: K.chalk, 'stroke-width': 1.5, 'stroke-opacity': 0.95 }, cam)];
  const edgeX = (k) => x0 + (k - 0.5) * pitch;
  const bracket = el('path', { d: '', fill: 'none', stroke: K.chalk, 'stroke-width': 1.25, 'stroke-opacity': 0.85 }, cam);
  const lab = (text, col) => { const d = hud.mono(text, LABEL_PX); d.style.color = col; return d; };
  const lA = lab('ordinary', K.ox2), lB = lab('hewn', K.sky), lE = lab('edge', K.muted), lC = lab('one row of the picture, at the limb', K.muted);
  const HX = 120, HY = 84, HS = 84;
  hud.headline({ parts: [{ s: 'Pixel by ' }, { s: 'pixel', c: K.sky }], x: HX, y: HY, size: HS, t0: T.h1[0], t1: T.h1[1], label: 'Pixel by pixel' });
  hud.headline({ parts: [{ s: 'Edge moves ' }, { s: 'in', c: K.sky }], x: HX, y: HY, size: HS, t0: T.h2[0], t1: T.h2[1], label: 'Edge moves in' });
  const mid = x0 + (k342 + 3) * pitch;
  const { camX, camY, camZ } = L.cam ? L.cam({ W, H, mid, yA, yB, D }) : {
    camX: track([[0, W / 2], [2.6, W / 2, 'none'], [3.7, lerp(W / 2, mid, 0.6), 'power3.inOut'], [D + 2, lerp(W / 2, mid, 0.7), 'none']]),
    camY: track([[0, H * 0.5], [3.7, lerp(H * 0.5, (yA + yB) / 2, 0.5), 'power3.inOut'], [D + 2, lerp(H * 0.5, (yA + yB) / 2, 0.55), 'none']]),
    camZ: track([[0, 1.0], [2.6, 1.02, 'none'], [3.9, L.zEnd ?? 1.2, 'power3.inOut'], [D + 2, (L.zEnd ?? 1.2) + 0.04, 'none']]),
  };
  const events = [];
  for (let i = 0; i < 7; i++) events.push({ kind: 'flip', t: T_P0 + i * DP, label: `pixel ${342 + i} turns sky` });

  function frame(t) {
    const z = camZ(t), cx = camX(t), cy = camY(t);
    cam.setAttribute('transform', `translate(${f2(W / 2)} ${f2(H * 0.5)}) scale(${f2(z)}) translate(${f2(-cx)} ${f2(-cy)})`);
    const toS = (x, y) => [W / 2 + (x - cx) * z, H * 0.5 + (y - cy) * z];
    for (const c of cells) {
      const a = eo3(clamp((t - c.intro) / 0.34));
      c.rect.setAttribute('opacity', f2(a));
      c.rect.setAttribute('transform', `translate(0 ${f2((1 - a) * 9)})`);
      let col = c.before;
      if (c.hewn && c.changed) {
        const f = clamp((t - c.tp) / 0.12), e = eo3(f);
        col = [lerp(c.before[0], skyTile[0], e), lerp(c.before[1], skyTile[1], e), lerp(c.before[2], skyTile[2], e)];
        const ulP = eoX(clamp((t - c.tp - 0.03) / 0.3)), wv = t > c.tw ? Math.sin(Math.PI * clamp((t - c.tw) / 0.5)) : 0;
        c.ul.setAttribute('d', ulP > 0.001 ? `M${f2(c.x - tile / 2)} ${f2(c.y + tile / 2 + 6)} L${f2(c.x - tile / 2 + tile * ulP)} ${f2(c.y + tile / 2 + 6)}` : '');
        c.ul.setAttribute('stroke-opacity', f2(0.9 + 0.1 * wv));
        c.glow.setAttribute('opacity', f2(t > c.tp ? (1 - eo3(clamp((t - c.tp) / 0.5))) * 0.95 + 0.35 * wv : 0));
      } else col = c.base;
      c.rect.setAttribute('fill', rgbCss(col));
    }
    const mk = (k, y, e = 1) => `M${f2(edgeX(k))} ${f2(y - tile / 2 - 12)} L${f2(edgeX(k))} ${f2(y - tile / 2 - 12 + (tile + 24) * e)}`;
    const kA = k349, kB = k342;
    edge[0].setAttribute('d', t > T.edgeA ? mk(kA, yA, eoX(clamp((t - T.edgeA) / 0.35))) : '');
    edge[1].setAttribute('d', t > T_P0 - 0.05 ? mk(kB, yB, eoX(clamp((t - (T_P0 - 0.05)) / 0.35))) : '');
    {
      const T_BR = T_P0 + 7 * DP + 0.15, e = eoX(clamp((t - T_BR) / 0.5)), yb = (yA + yB) / 2, xa = edgeX(kA), xb = lerp(xa, edgeX(kB), e);
      bracket.setAttribute('d', e > 0.001 ? `M${f2(xa)} ${f2(yb - 7)} L${f2(xa)} ${f2(yb + 7)} M${f2(xa)} ${f2(yb)} L${f2(xb)} ${f2(yb)} M${f2(xb)} ${f2(yb - 7)} L${f2(xb)} ${f2(yb + 7)}` : '');
    }
    // labels : screen-space, pinned above their row
    const setLab = (d, x, y, a) => { d.style.opacity = a.toFixed(3); d.style.transform = `translate(${f2(x)}px, ${f2(y + (1 - a) * 8)}px)`; };
    { const [lx, ly] = toS(x0 - pitch / 2, yA - tile / 2 - 44); setLab(lA, Math.max(72, lx), ly, eo3(clamp((t - T.labA) / 0.35))); }
    { const [lx, ly] = toS(x0 - pitch / 2, yB - tile / 2 - 44); setLab(lB, Math.max(72, lx), ly, eo3(clamp((t - T.labB) / 0.35))); }
    { const [ex, ey] = toS(edgeX(kA), yA - tile / 2 - 44); const a = eo3(clamp((t - T.labE0) / 0.3)) * (1 - eio2(clamp((t - T.labE1) / 0.3))); setLab(lE, ex - 28, ey, a); }
    { const [lx, ly] = toS(x0 - pitch / 2, yB + tile / 2 + 52); setLab(lC, Math.max(72, lx), ly, eo3(clamp((t - T.labC0) / 0.4)) * (1 - eio2(clamp((t - T.labC1) / 0.4)))); }
    hud.render(t);
  }
  return { frame, beats: () => events.concat(hud.beats), times: { T_P0, DP, T_WAVE, D } };
}
