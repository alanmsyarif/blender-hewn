// The limb of the post, new look : a cut-away of the real stone (soft gradient from the real albedo, thin chalk rim), the smooth skin as a hairline,
// the painted band between them (iron-oxide tint, 1 px hatch), thin beams.  Geometry is the port's (geo.js) ; this file only styles it.
import { el, f2, poly, clamp, lerp, E } from '../kit.js';
import { contour, stones, domeY, coreY, hero } from '../geo.js';
import { K, grade, hex, ns, nsb, HUD, Marks } from './look.js';

export const LINE_Y = hero.in[1];
export const X_IN = hero.in[0], X_OUT = hero.out[0];
export const EYE_X = -1350;                 // the camera marker : a cut-away, the real camera is far further
export const SHX = 54.4;                    // the last stone's shoulder, where the slipping lines pass closest (clearance 42 px = 4.2 mm)

export function buildWorld3(stage, W, H, o = {}) {
  const CY = o.cy ?? H / 2;                   // screen y of the camera's centre : the middle of the frame, or (portrait) lower, under the headline
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  svg.setAttribute('width', W); svg.setAttribute('height', H); svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
  svg.style.cssText = 'position:absolute;left:0;top:0;';
  stage.appendChild(svg);
  const defs = el('defs', {}, svg);
  const cam = el('g', { 'data-layout-allow-overflow': '' }, svg);                // the camera group extends beyond the frame on purpose (it is panned and zoomed)
  const screen = el('g', {}, svg);

  // ---- real geometry ------------------------------------------------------------------------------------------------------------------------
  const c = contour(2700);
  const top = c.map((s) => [s.x, s.y]);
  const xL = top[0][0], xR = top[top.length - 1][0], BOT = 3200;
  const dome = []; for (let x = xL; x <= xR; x += 25) dome.push([x, domeY(x)]);
  const st = stones(c);

  // ---- the stone : one soft horizontal gradient, sampled from the real albedo along the outline -----------------------------------------------------
  const stoneG = el('g', {}, cam);
  const smoothCol = (i) => {
    const w = 260; let a = [0, 0, 0], n = 0;
    for (let k = -w; k <= w; k += 4) { const j = Math.max(0, Math.min(c.length - 1, i + k)); a[0] += c[j].col[0]; a[1] += c[j].col[1]; a[2] += c[j].col[2]; n++; }
    return a.map((v) => v / n);
  };
  const meanCol = (() => { let a = [0, 0, 0]; for (let i = 0; i < c.length; i += 5) { a[0] += c[i].col[0]; a[1] += c[i].col[1]; a[2] += c[i].col[2]; } const n = Math.ceil(c.length / 5); return a.map((v) => v / n); })();
  const mkGrad = (id, k) => {
    const lg = el('linearGradient', { id, gradientUnits: 'userSpaceOnUse', x1: xL, y1: 0, x2: xR, y2: 0 }, defs);
    for (let i = 0; i < c.length; i += 60) {
      const sc = smoothCol(i), mixed = sc.map((v, j) => v * 0.6 + meanCol[j] * 0.4);
      const g = grade(mixed).map((v) => Math.min(255, v * k));
      el('stop', { offset: f2((c[i].x - xL) / (xR - xL)), 'stop-color': hex(g) }, lg);
    }
  };
  mkGrad('stoneBase', 0.95); mkGrad('stoneLit', 1.5);
  const mass = poly(top.concat([[xR, BOT], [xL, BOT]]), true);
  el('clipPath', { id: 'massClip' }, defs).innerHTML = `<path d="${mass}"/>`;
  el('path', { d: mass, fill: 'url(#stoneBase)' }, stoneG);
  // light from the surface : many thin layers (each a few percent) so the fall-off into the stone is smooth, not stepped ; widths are in world px (the lit zone scales with the zoom)
  const lit = el('g', { 'clip-path': 'url(#massClip)' }, stoneG);
  const topLite = poly(top.filter((_, i) => i % 2 === 0));
  for (let k = 0, wd = 7; k < 15; k++, wd *= 1.4) el('path', { d: topLite, fill: 'none', stroke: 'url(#stoneLit)', 'stroke-width': f2(wd), 'stroke-opacity': 0.034, 'stroke-linejoin': 'round' }, lit);
  // seams : a thin dark crack from each valley, fading as it goes down (the stones are separate)
  const seams = el('g', { 'clip-path': 'url(#massClip)' }, stoneG);
  st.forEach((s, k) => {
    if (k === 0) return;
    const p = top[s.i0], L = 150 + 140 * ((k * 37) % 11) / 11, dx = ((k * 53) % 9 - 4) * 5;
    const gid = 'seam' + k;
    const g = el('linearGradient', { id: gid, gradientUnits: 'userSpaceOnUse', x1: p[0], y1: p[1], x2: p[0] + dx, y2: p[1] + L }, defs);
    el('stop', { offset: 0, 'stop-color': '#08090a', 'stop-opacity': 0.7 }, g); el('stop', { offset: 1, 'stop-color': '#08090a', 'stop-opacity': 0 }, g);
    el('path', { d: `M${f2(p[0])} ${f2(p[1] - 6)} L${f2(p[0] + dx)} ${f2(p[1] + L)}`, stroke: `url(#${gid})`, 'stroke-width': 1.6, fill: 'none', ...ns }, seams);
  });
  // the stone fades into the ground far below the surface
  const fade = el('linearGradient', { id: 'stoneFade', gradientUnits: 'userSpaceOnUse', x1: 0, y1: 300, x2: 0, y2: 2600 }, defs);
  el('stop', { offset: 0, 'stop-color': K.basalt, 'stop-opacity': 0 }, fade); el('stop', { offset: 0.45, 'stop-color': K.basalt, 'stop-opacity': 0.32 }, fade); el('stop', { offset: 1, 'stop-color': K.basalt, 'stop-opacity': 0.92 }, fade);
  el('rect', { x: xL, y: -200, width: xR - xL, height: BOT + 200, fill: 'url(#stoneFade)', 'clip-path': 'url(#massClip)' }, stoneG);
  // the rim : a thin chalk line along the real outline
  const rim = el('path', { d: poly(top), fill: 'none', stroke: K.chalk, 'stroke-width': 2, 'stroke-opacity': 0.95, ...ns }, cam);

  // ---- the painted band : the zone between the smooth skin and the real outline, which ordinary parallax paints in -----------------------------------
  const bandPts = dome.concat(top.slice().reverse());
  const hatch = el('pattern', { id: 'hatch', width: 8, height: 8, patternUnits: 'userSpaceOnUse' }, defs);
  hatch.innerHTML = `<path d="M-1 9 L9 -1 M-1 1 L1 -1 M7 9 L9 7" stroke="${K.ox2}" stroke-width="1" stroke-opacity="0.62" fill="none"/>`;
  const wipe = el('radialGradient', { id: 'wipeGrad', gradientUnits: 'userSpaceOnUse', cx: 0, cy: 0, r: 0.01 }, defs);
  const wst = [el('stop', { offset: 0, 'stop-color': '#000' }, wipe), el('stop', { offset: 0.8, 'stop-color': '#000' }, wipe), el('stop', { offset: 1, 'stop-color': '#fff' }, wipe)];
  const mask = el('mask', { id: 'bandMask', maskUnits: 'userSpaceOnUse', x: xL, y: -2000, width: xR - xL, height: 6000 }, defs);
  el('rect', { x: xL, y: -2000, width: xR - xL, height: 6000, fill: 'url(#wipeGrad)' }, mask);
  const bandG = el('g', { style: 'display:none' }, cam);
  const bandM = el('g', {}, bandG);
  el('path', { d: poly(bandPts, true), fill: K.ox, 'fill-opacity': 0.35 }, bandM);
  el('path', { d: poly(bandPts, true), fill: 'url(#hatch)' }, bandM);

  // ---- the smooth skin (the mesh) : a hairline ; a dashed ghost once it is no longer what stops the line --------------------------------------------
  const skinClip = el('clipPath', { id: 'skinClip' }, defs), skinClipR = el('rect', { x: xL, y: -3000, width: 0, height: 9000 }, skinClip);
  const skinG = el('g', { 'clip-path': 'url(#skinClip)' }, cam), dPath = poly(dome);
  const skinSolid = el('path', { d: dPath, fill: 'none', stroke: K.chalk, 'stroke-width': 1.5, 'stroke-opacity': 0.9, ...ns }, skinG);
  const skinGhost = el('path', { d: dPath, fill: 'none', stroke: K.muted, 'stroke-width': 1.25, 'stroke-dasharray': '2 7', 'stroke-opacity': 0, ...ns }, skinG);

  // ---- the real-edge sweep : a sky-coloured line with a soft bloom running along the outline, brightest at its head ---------------------------------
  const sw = el('linearGradient', { id: 'sweepGrad', gradientUnits: 'userSpaceOnUse', x1: 0, y1: 0, x2: 1, y2: 0 }, defs);
  el('stop', { offset: 0, 'stop-color': K.sky, 'stop-opacity': 0 }, sw); el('stop', { offset: 0.7, 'stop-color': K.sky, 'stop-opacity': 0.55 }, sw); el('stop', { offset: 1, 'stop-color': '#e6f3fb', 'stop-opacity': 1 }, sw);
  const sweepG = el('g', { style: 'display:none' }, cam);
  const sweepIn = el('g', { 'clip-path': 'url(#massClip)' }, sweepG);
  const sweepPaths = [];
  for (const [w, a, inside] of [[220, 0.022, true], [150, 0.026, true], [100, 0.03, true], [66, 0.034, true], [42, 0.04, true], [26, 0.05, true], [22, 0.07, false], [9, 0.16, false], [2.6, 1, false]]) sweepPaths.push(el('path', { d: '', fill: 'none', stroke: 'url(#sweepGrad)', 'stroke-width': w, 'stroke-opacity': a, ...ns }, inside ? sweepIn : sweepG));
  const idxAt = (x) => { let lo = 0, hi = top.length - 1; while (lo < hi) { const m = (lo + hi) >> 1; if (top[m][0] < x) lo = m + 1; else hi = m; } return lo; };
  // the same pass along the smooth skin, in the iron-oxide tone (the "ordinary" accent) : what ordinary parallax shows as the edge, lit once
  const ssw = el('linearGradient', { id: 'skinSweepGrad', gradientUnits: 'userSpaceOnUse', x1: 0, y1: 0, x2: 1, y2: 0 }, defs);
  el('stop', { offset: 0, 'stop-color': K.ox2, 'stop-opacity': 0 }, ssw); el('stop', { offset: 0.55, 'stop-color': K.ox2, 'stop-opacity': 0.6 }, ssw); el('stop', { offset: 1, 'stop-color': '#fff1e9', 'stop-opacity': 1 }, ssw);
  const skinSweepG = el('g', { style: 'display:none' }, cam);
  const skinSweepPaths = [[46, 0.05], [20, 0.12], [7, 0.3], [2.6, 1]].map(([wd, a]) => el('path', { d: '', fill: 'none', stroke: 'url(#skinSweepGrad)', 'stroke-width': wd, 'stroke-opacity': a, ...ns }, skinSweepG));
  const dIdx = (x) => Math.max(0, Math.min(dome.length - 1, Math.round((x - xL) / 25)));

  // ---- screen-space layers --------------------------------------------------------------------------------------------------------------------------
  const view = { x: 0, y: 0, z: 1 };
  const toScreen = (wx, wy) => [W / 2 + (wx - view.x) * view.z, CY + (wy - view.y) * view.z];
  const hud = new HUD(stage, W, H);
  const marks = new Marks(screen, toScreen);

  const w = {
    W, H, svg, defs, cam, screen, hud, marks, view, toScreen, top, dome, c, st, xL, xR, idxAt, stoneG, rim,
    camera(x, y, z) {
      view.x = x; view.y = y; view.z = z;
      cam.setAttribute('transform', `translate(${f2(W / 2)} ${f2(CY)}) scale(${f2(z)}) translate(${f2(-x)} ${f2(-y)})`);
      hatch.setAttribute('patternTransform', `scale(${(1 / z).toFixed(4)})`);
    },
    // stone mass + rim opacity
    stone(a, rimA = a) { stoneG.style.display = a > 0.003 ? '' : 'none'; stoneG.setAttribute('opacity', f2(a)); rim.setAttribute('stroke-opacity', f2(0.95 * rimA)); rim.style.display = rimA > 0.003 ? '' : 'none'; },
    // the painted band : a = opacity ; wipe = { x, y, r } erases a soft-edged disc (the paint peels away from where the beam crossed)
    band(a, wp) {
      bandG.style.display = a > 0.003 ? '' : 'none';
      if (a <= 0.003) return;
      bandG.setAttribute('opacity', f2(a));
      if (wp && wp.r > 0.5) {
        bandM.setAttribute('mask', 'url(#bandMask)');
        wipe.setAttribute('cx', f2(wp.x)); wipe.setAttribute('cy', f2(wp.y)); wipe.setAttribute('r', f2(wp.r));
        const f = Math.max(0, 1 - (wp.feather ?? 220) / wp.r);
        wst[1].setAttribute('offset', f.toFixed(3));
      } else bandM.removeAttribute('mask');
    },
    // the skin : solid (a), ghost (g), drawn from the left up to world x = reveal
    skin({ solid = 1, ghost = 0, reveal = 1e9 }) {
      skinClipR.setAttribute('width', f2(Math.max(0, Math.min(reveal, xR) - xL)));
      skinSolid.setAttribute('stroke-opacity', f2(0.9 * solid)); skinSolid.style.display = solid > 0.003 ? '' : 'none';
      skinGhost.setAttribute('stroke-opacity', f2(0.7 * ghost)); skinGhost.style.display = ghost > 0.003 ? '' : 'none';
    },
    // the sweep along the real outline, from x0 (tail, transparent) to x1 (head)
    sweep(x0, x1, a = 1) {
      if (a <= 0.003 || x1 <= x0 + 2) { sweepG.style.display = 'none'; return; }
      sweepG.style.display = '';
      sweepG.setAttribute('opacity', f2(a));
      const i0 = idxAt(x0), i1 = Math.min(top.length - 1, idxAt(x1) + 1);
      const d = poly(top.slice(i0, i1 + 1).filter((_, i) => i % 2 === 0));
      for (const p of sweepPaths) p.setAttribute('d', d);
      sw.setAttribute('x1', f2(x0)); sw.setAttribute('x2', f2(x1));
    },
    // the sweep along the smooth skin, from x0 (tail, transparent) to x1 (head)
    skinSweep(x0, x1, a = 1) {
      if (a <= 0.003 || x1 <= x0 + 2) { skinSweepG.style.display = 'none'; return; }
      skinSweepG.style.display = '';
      skinSweepG.setAttribute('opacity', f2(a));
      const d = poly(dome.slice(dIdx(x0), dIdx(x1) + 1));
      for (const p of skinSweepPaths) p.setAttribute('d', d);
      ssw.setAttribute('x1', f2(x0)); ssw.setAttribute('x2', f2(x1));
    },
    // y of the real outline at world x
    topY(x) { const i = idxAt(x); if (i <= 0) return top[0][1]; const a = top[i - 1], b = top[i]; return lerp(a[1], b[1], (x - a[0]) / Math.max(1e-6, b[0] - a[0])); },
  };
  return w;
}
