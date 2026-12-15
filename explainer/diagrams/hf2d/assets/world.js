// The limb of the post as a bold flat-vector world : sky, the real carved stones, the smooth skin (the mesh), the fake paint between them,
// the line of sight, an eye (the camera), Ray, the juice and the kinetic type. All geometry is the port's (see geo.js); this file only styles it.
import { C, el, poly, f2, E, rng, hash, hex2rgb, rgb, mix, clamp, grainURL } from './kit.js';
import { contour, stones, hero, domeY, coreY, RW } from './geo.js';
import { makeRay } from './ray.js';
import { FX } from './fx.js';
import { Type } from './type.js';

const ns = { 'vector-effect': 'non-scaling-stroke', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };
export const LINE_Y = hero.in[1];        // the hero line of sight, world y (px)
export const X_IN = hero.in[0], X_OUT = hero.out[0];
export const EYE_X = -1350;              // the eye (the camera) is drawn here : a cut-away, the real camera is far further

export function buildWorld(root, W, H, o = {}) {
  const defs = el('defs', {}, root);
  const bg = el('g', {}, root);
  el('rect', { width: W, height: H, fill: o.bgFill ?? C.sky }, bg);
  const sunG = el('g', {}, bg);
  el('circle', { r: 230, fill: '#fff', opacity: 0.10 }, sunG); el('circle', { r: 150, fill: '#fff', opacity: 0.16 }, sunG);
  el('circle', { r: 86, fill: '#fff3c4', stroke: C.basalt, 'stroke-width': 6, ...ns }, sunG);
  const cloudsG = el('g', {}, bg);
  const clouds = [];
  const R = rng(5);
  for (let i = 0; i < 7; i++) {
    const g = el('g', { opacity: 0.5 + R() * 0.2 }, cloudsG), s = 0.8 + R() * 1.1;
    el('rect', { x: -110 * s, y: -10 * s, width: 220 * s, height: 46 * s, rx: 23 * s, fill: '#fff' }, g);
    el('circle', { cx: -34 * s, cy: -16 * s, r: 38 * s, fill: '#fff' }, g); el('circle', { cx: 28 * s, cy: -30 * s, r: 52 * s, fill: '#fff' }, g);
    clouds.push({ g, bx: R() * (W + 700), by: 140 + R() * (H * 0.5), par: 0.1 + R() * 0.22 });
  }

  const cam = el('g', {}, root);
  // ---- real geometry ------------------------------------------------------------------------------------------------------------------
  const c = contour(2700);
  const top = c.map((s) => [s.x, s.y]);
  const st = stones(c);
  const xL = top[0][0], xR = top[top.length - 1][0], BOT = 3200;
  const mass = poly(top.concat([[xR, BOT], [xL, BOT]]), true);
  const dome = []; for (let x = xL; x <= xR; x += 25) dome.push([x, domeY(x)]);
  const core = []; for (let x = xL; x <= xR; x += 40) core.push([x, coreY(x)]);

  // fake paint : the zone between the smooth skin and the real outline, which ordinary parallax fills in (the fake outline)
  el('pattern', { id: 'hz', width: 120, height: 120, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(38)' }, defs).innerHTML =
    `<rect width="120" height="120" fill="${C.ox2}"/><rect width="46" height="120" fill="${C.ox}"/>`;
  const maskId = 'fakeMask';
  const mask = el('mask', { id: maskId, maskUnits: 'userSpaceOnUse', x: xL, y: -1500, width: xR - xL, height: 5000 }, defs);
  el('rect', { x: xL, y: -1500, width: xR - xL, height: 5000, fill: '#fff' }, mask);
  const hole = el('circle', { cx: X_IN, cy: LINE_Y, r: 0, fill: '#000' }, mask);
  const holeRing = el('circle', { cx: 0, cy: 0, r: 0, fill: 'none', stroke: '#fff', 'stroke-width': 14, 'stroke-opacity': 0, ...ns }, cam);
  const fakeG = el('g', { mask: `url(#${maskId})` }, cam);
  const fakePts = dome.concat(top.slice().reverse());
  const fakePath = el('path', { d: poly(fakePts, true), fill: 'url(#hz)' }, fakeG);

  // the core (below the carved layer) and the stone mass
  el('path', { d: poly(core.concat([[xR, BOT], [xL, BOT]]), true), fill: C.core }, cam);
  const clipId = 'stoneClip';
  el('clipPath', { id: clipId }, defs).innerHTML = `<path d="${mass}"/>`;
  el('path', { d: mass, fill: C.sand }, cam);
  const lums = st.map((s) => s.lum), lo = Math.min(...lums), hi = Math.max(...lums);
  const sc = [hex2rgb(C.sand2), hex2rgb(C.sand)];
  const slices = el('g', { 'clip-path': `url(#${clipId})` }, cam);
  st.forEach((s, k) => {
    const pts = top.slice(Math.max(0, s.i0 - 1), s.i1 + 2);
    const col = rgb(mix(sc[0], sc[1], hi > lo ? (s.lum - lo) / (hi - lo) : 0.5));
    el('path', { d: poly(pts.concat([[pts[pts.length - 1][0] + 1, BOT], [pts[0][0] - 1, BOT]]), true), fill: col }, slices);
  });
  // rim light on the top edge, a darker band under it (one shade tone, cel style)
  el('path', { d: poly(top.map((p) => [p[0], p[1] + 12])), fill: 'none', stroke: '#fff', 'stroke-opacity': 0.38, 'stroke-width': 20, ...ns }, slices);
  el('path', { d: poly(top.map((p) => [p[0], p[1] + 46])), fill: 'none', stroke: C.sand3, 'stroke-opacity': 0.5, 'stroke-width': 26, ...ns }, slices);
  // seams at the valleys, pebbles
  const seams = el('g', {}, cam);
  st.forEach((s, k) => {
    if (k === 0) return;
    const p = top[s.i0], L = 90 + 150 * hash(k, 1, 3), dx = 26 * (hash(k, 2, 3) - 0.5), hw = 9 + 6 * hash(k, 4, 3);
    el('path', { d: `M${f2(p[0] - hw)} ${f2(p[1] - 6)} L${f2(p[0] + hw)} ${f2(p[1] - 6)} L${f2(p[0] + dx * 0.6 + hw * 0.5)} ${f2(p[1] + L * 0.55)} L${f2(p[0] + dx)} ${f2(p[1] + L)} L${f2(p[0] + dx * 0.6 - hw * 0.5)} ${f2(p[1] + L * 0.55)} Z`, fill: C.basalt, 'fill-opacity': 0.82 }, seams);
  });
  const peb = el('g', {}, slices), Rp = rng(11);
  for (let i = 0; i < 90; i++) {
    const x = xL + Rp() * (xR - xL);
    let j = 0; while (j < top.length - 1 && top[j][0] < x) j++;
    const y = top[j][1] + 80 + Rp() * 520;
    el('ellipse', { cx: f2(x), cy: f2(y), rx: 8 + Rp() * 16, ry: 5 + Rp() * 9, fill: C.sand3, opacity: 0.45 }, peb);
  }
  // the real outline : a chalk sweep underneath (REAL EDGE) and the bold basalt line on top
  const sweep = el('path', { d: '', fill: 'none', stroke: C.chalk, 'stroke-width': 38, ...ns, opacity: 0 }, cam);
  const outline = el('path', { d: poly(top), fill: 'none', stroke: C.basalt, 'stroke-width': 9, ...ns }, cam);

  // the smooth skin (the mesh) : solid and glassy, or a ghost
  const skinG = el('g', {}, cam), dPath = poly(dome);
  const skinGlow = el('path', { d: dPath, fill: 'none', stroke: C.chalk, 'stroke-width': 26, 'stroke-opacity': 0.22, ...ns }, skinG);
  const skinSolid = el('path', { d: dPath, fill: 'none', stroke: C.chalk, 'stroke-width': 9, ...ns }, skinG);
  const skinGhost = el('path', { d: dPath, fill: 'none', stroke: C.chalk, 'stroke-width': 5, 'stroke-dasharray': '14 16', 'stroke-opacity': 0.9, ...ns }, skinG);

  // the line of sight of the hero pixel : travelled part (solid) and what is ahead (dots)
  const sightG = el('g', {}, cam);
  const sightAhead = el('path', { d: '', fill: 'none', stroke: C.chalk, 'stroke-width': 4, 'stroke-dasharray': '1 20', 'stroke-opacity': 0.8, ...ns }, sightG);
  const sightBack = el('path', { d: '', fill: 'none', stroke: C.chalk, 'stroke-width': 6, 'stroke-opacity': 0.95, ...ns }, sightG);

  // the eye (the camera)
  const eyeG = el('g', { transform: `translate(${EYE_X} ${LINE_Y})` }, cam);
  const eyeBody = el('g', {}, eyeG);
  el('ellipse', { rx: 118, ry: 82, fill: C.chalk, stroke: C.basalt, 'stroke-width': 8, ...ns }, eyeBody);
  el('circle', { cx: 18, r: 50, fill: C.sky2, stroke: C.basalt, 'stroke-width': 6, ...ns }, eyeBody);
  el('circle', { cx: 26, r: 24, fill: C.basalt }, eyeBody);
  el('circle', { cx: 10, cy: -18, r: 11, fill: '#fff' }, eyeBody);
  const lid = el('ellipse', { rx: 122, ry: 86, fill: C.sand, stroke: C.basalt, 'stroke-width': 8, ...ns }, eyeG);

  // one pixel of the picture (a tile), used at the end of the fix
  const tileG = el('g', { style: 'display:none' }, cam);
  el('rect', { x: -84, y: -84, width: 168, height: 168, rx: 30, fill: C.basalt2, stroke: C.chalk, 'stroke-width': 7, ...ns }, tileG);
  const tileRect = el('rect', { x: -58, y: -58, width: 116, height: 116, rx: 22, fill: '#888', stroke: C.basalt, 'stroke-width': 8, ...ns }, tileG);
  el('rect', { x: -48, y: -48, width: 50, height: 11, rx: 5, fill: '#fff', opacity: 0.38 }, tileG);
  el('rect', { x: -48, y: 32, width: 96, height: 14, rx: 7, fill: '#000', opacity: 0.16 }, tileG);

  // Ray, juice
  const fxBack = el('g', {}, cam);
  const ray = makeRay(cam);
  const fx = new FX(cam, fxBack);

  // screen layers : kinetic type, paper grain, vignette
  const screen = el('g', {}, root);
  const whipG = el('g', {}, screen), whips = [];
  { const Rw = rng(31); for (let i = 0; i < 12; i++) whips.push({ e: el('path', { fill: 'none', stroke: '#fff', 'stroke-width': 4 + Rw() * 6, ...ns }, whipG), y: Rw() * H, x: Rw() * W, l: 380 + Rw() * 700, v: 0.7 + Rw() }); }
  const type = new Type(screen, W, H);
  const shade = el('rect', { width: W, height: H, fill: 'none' }, screen);
  void shade;

  const world = {
    W, H, cam, ray, fx, type, top, dome, xL, xR, st, clouds, sunG,
    set(s) {
      // camera : x, y (world point at the screen centre), z (zoom), rot (deg), shx, shy (screen shake px)
      const z = s.z;
      cam.setAttribute('transform', `translate(${f2(W / 2 + (s.shx || 0))} ${f2(H / 2 + (s.shy || 0))}) rotate(${f2(s.rot || 0)}) scale(${f2(z)}) translate(${f2(-s.x)} ${f2(-s.y)})`);
      const L = W + 700;
      for (const k of clouds) {
        const x = ((((k.bx - s.x * z * k.par + s.t * 14 * k.par) % L) + L) % L) - 350, y = k.by - s.y * z * k.par * 0.35;
        k.g.setAttribute('transform', `translate(${f2(x)} ${f2(y)})`);
      }
      sunG.setAttribute('transform', `translate(${f2(W * 0.82 - s.x * z * 0.05)} ${f2(H * (o.sunY ?? 0.2) - s.y * z * 0.03)})`);
      fakeG.setAttribute('opacity', f2(s.fake ?? 1));
      hole.setAttribute('r', f2(s.hole ?? 0)); hole.setAttribute('cx', f2(s.holeX ?? X_IN)); hole.setAttribute('cy', f2(s.holeY ?? LINE_Y));
      holeRing.setAttribute('r', f2(s.hole ?? 0)); holeRing.setAttribute('cx', f2(s.holeX ?? X_IN)); holeRing.setAttribute('cy', f2(s.holeY ?? LINE_Y)); holeRing.setAttribute('stroke-opacity', f2((s.hole ?? 0) > 1 && (s.hole ?? 0) < 3000 ? 0.85 : 0));
      skinSolid.setAttribute('opacity', f2(1 - (s.ghost ?? 0))); skinGlow.setAttribute('opacity', f2(1 - (s.ghost ?? 0)));
      skinGhost.setAttribute('opacity', f2(s.ghost ?? 0));
      // sight line : solid from xa to xb, dots from xb to xc
      const y = LINE_Y;
      sightBack.setAttribute('d', s.sightB != null ? `M${f2(s.sightA)} ${f2(y)} L${f2(s.sightB)} ${f2(y)}` : '');
      sightAhead.setAttribute('d', s.sightC != null ? `M${f2(s.sightB)} ${f2(y)} L${f2(s.sightC)} ${f2(y)}` : '');
      // eye
      eyeG.style.display = (s.eye ?? 0) > 0.001 ? '' : 'none';
      eyeG.setAttribute('transform', `translate(${EYE_X} ${LINE_Y}) scale(${f2(s.eye ?? 0)})`);
      lid.setAttribute('transform', `scale(1 ${f2(s.lid ?? 0)})`);
      lid.style.display = (s.lid ?? 0) > 0.02 ? '' : 'none';
      // the real outline highlight, swept from the left up to x = s.sweep
      if (s.sweep != null && s.sweep > xL) {
        const n = top.findIndex((p) => p[0] > s.sweep);
        const pts = top.slice(Math.max(0, top.findIndex((p) => p[0] > (s.sweep0 ?? xL))), n < 0 ? top.length : n);
        sweep.setAttribute('d', poly(pts)); sweep.setAttribute('opacity', f2(s.sweepA ?? 1));
      } else sweep.setAttribute('opacity', 0);
      const wp = s.whip ?? 0;
      whipG.style.display = wp > 0.02 ? '' : 'none';
      if (wp > 0.02) for (const k of whips) {
        const x = (((k.x - (s.whipDir ?? -1) * s.t * 2600 * k.v) % (W + k.l)) + W + k.l) % (W + k.l) - k.l * 0.5;
        k.e.setAttribute('d', `M${f2(x)} ${f2(k.y)} L${f2(x + k.l)} ${f2(k.y)}`); k.e.setAttribute('opacity', f2(0.6 * wp));
      }
      const tl = s.tile;
      tileG.style.display = tl && tl.sc > 0.01 ? '' : 'none';
      if (tl && tl.sc > 0.01) {
        tileG.setAttribute('transform', `translate(${f2(tl.x)} ${f2(tl.y)}) rotate(${f2(tl.rot || 0)}) scale(${f2(tl.sc)})`);
        tileRect.setAttribute('fill', rgb(tl.flash > 0 ? [255, 255, 255] : tl.col)); tileRect.setAttribute('stroke', tl.chalk ? C.chalk : C.basalt);
      }
      if (s.rayState) ray.set(s.rayState);
      fx.render(s.t);
      type.render(s.t);
    },
  };
  return world;
}

// paper grain : a seeded tile, laid over the whole picture (soft light), shifted every few frames so it boils a little
export function addGrain(rootEl, W, H, o = {}) {
  const op = o.opacity ?? 0.4, shift = o.shift ?? false;        // a still, light grain : a grain redrawn every few frames costs ~3x (and 10x with none) the file size at CRF 16, 7.4 s of 1080p : 59 / 19 / 6 MB
  const d = document.createElement('div');
  d.style.cssText = `position:absolute;left:0;top:0;width:${W}px;height:${H}px;pointer-events:none;mix-blend-mode:soft-light;opacity:${op};background-image:url(${grainURL(256, 7)});background-size:256px 256px;${op > 0 ? '' : 'display:none;'}`;
  rootEl.appendChild(d);
  const v = document.createElement('div');
  v.style.cssText = `position:absolute;left:0;top:0;width:${W}px;height:${H}px;pointer-events:none;background:radial-gradient(ellipse at 50% 46%, rgba(21,22,24,0) 55%, rgba(21,22,24,.34) 100%);`;
  rootEl.appendChild(v);
  return (t) => { const k = shift ? Math.floor(t * 12) % 9 : 0; d.style.backgroundPosition = `${(k * 53) % 256}px ${(k * 97) % 256}px`; };
}
