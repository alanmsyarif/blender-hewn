// Ray : the character that stands for one line of sight. A glowing comet with two dot eyes, no limbs.
// A pure drawing : set(state) puts it anywhere, in any mood, squashed or stretched. The motion is decided by the scene.
import { C, el, poly, f2 } from './kit.js';

const RAD = 40;   // head radius in world px at scale 1
const SW = 7;     // outline weight on screen (px, not scaled by the camera)

const star = (r, k = 5, inner = 0.5) => {
  let s = '';
  for (let i = 0; i < k * 2; i++) {
    const a = -Math.PI / 2 + (i * Math.PI) / k, rr = i % 2 ? r * inner : r;
    s += (i ? 'L' : 'M') + f2(Math.cos(a) * rr) + ' ' + f2(Math.sin(a) * rr);
  }
  return s + 'Z';
};
const spiral = (sgn = 1) => {
  let s = '';
  for (let i = 0; i <= 30; i++) {
    const u = i / 30, a = sgn * u * Math.PI * 5, r = 0.03 + 0.2 * u;
    s += (i ? 'L' : 'M') + f2(Math.cos(a) * r * RAD) + ' ' + f2(Math.sin(a) * r * RAD);
  }
  return s;
};
const ns = { 'vector-effect': 'non-scaling-stroke', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };

export function makeRay(parent) {
  const g = el('g', {}, parent);
  const halo = el('g', {}, g);
  const h1 = el('circle', { r: RAD * 2.3, fill: '#fff', opacity: 0.1 }, halo);
  const h2 = el('circle', { r: RAD * 1.6, fill: '#fff', opacity: 0.16 }, halo);
  const tailU = el('path', { fill: C.ox }, g);
  const tailM = el('path', { fill: C.ox2 }, g);
  const tailC = el('path', { fill: '#ffe3c4' }, g);
  const body = el('g', {}, g);
  el('circle', { r: RAD, fill: C.chalk, stroke: C.basalt, 'stroke-width': SW, ...ns }, body);
  el('path', { d: `M${f2(RAD * 0.62)} ${f2(RAD * 0.5)} A${RAD * 0.8} ${RAD * 0.8} 0 0 1 ${f2(-RAD * 0.45)} ${f2(RAD * 0.64)}`, fill: 'none', stroke: '#c5cbd6', 'stroke-width': 9, ...ns }, body);
  const face = el('g', {}, g);
  const eyesGo = el('g', {}, face), eyesBonk = el('g', {}, face), eyesDizzy = el('g', {}, face), eyesZip = el('g', {}, face), eyesHappy = el('g', {}, face), eyesWow = el('g', {}, face);
  const dot = (p, cx, r = 0.17) => { el('circle', { cx: cx * RAD, cy: -0.08 * RAD, r: r * RAD, fill: C.basalt }, p); el('circle', { cx: cx * RAD + r * RAD * 0.35, cy: -0.08 * RAD - r * RAD * 0.35, r: r * RAD * 0.34, fill: '#fff' }, p); };
  dot(eyesGo, -0.28); dot(eyesGo, 0.28);
  dot(eyesWow, -0.3, 0.24); dot(eyesWow, 0.3, 0.24);
  const chev = (p, sgn, cx) => el('path', { d: `M${f2((cx - sgn * 0.12) * RAD)} ${f2(-0.3 * RAD)} L${f2((cx + sgn * 0.12) * RAD)} ${f2(-0.1 * RAD)} L${f2((cx - sgn * 0.12) * RAD)} ${f2(0.1 * RAD)}`, fill: 'none', stroke: C.basalt, 'stroke-width': 6, ...ns }, p);
  chev(eyesBonk, 1, -0.3); chev(eyesBonk, -1, 0.3);
  const sp1 = el('g', { transform: `translate(${f2(-0.3 * RAD)} ${f2(-0.08 * RAD)})` }, eyesDizzy), sp2 = el('g', { transform: `translate(${f2(0.3 * RAD)} ${f2(-0.08 * RAD)})` }, eyesDizzy);
  const spA = el('path', { d: spiral(1), fill: 'none', stroke: C.basalt, 'stroke-width': 4, ...ns }, sp1), spB = el('path', { d: spiral(-1), fill: 'none', stroke: C.basalt, 'stroke-width': 4, ...ns }, sp2);
  for (const cx of [-0.3, 0.3]) { el('ellipse', { cx: cx * RAD, cy: -0.08 * RAD, rx: 0.2 * RAD, ry: 0.15 * RAD, fill: C.basalt }, eyesZip); el('circle', { cx: cx * RAD + 0.07 * RAD, cy: -0.14 * RAD, r: 0.055 * RAD, fill: '#fff' }, eyesZip); }
  for (const cx of [-0.3, 0.3]) el('path', { d: `M${f2((cx - 0.17) * RAD)} ${f2(0.0 * RAD)} Q${f2(cx * RAD)} ${f2(-0.34 * RAD)} ${f2((cx + 0.17) * RAD)} ${f2(0.0 * RAD)}`, fill: 'none', stroke: C.basalt, 'stroke-width': 6, ...ns }, eyesHappy);
  const mouths = {
    go: el('path', { d: `M${f2(-0.12 * RAD)} ${f2(0.38 * RAD)} Q0 ${f2(0.5 * RAD)} ${f2(0.12 * RAD)} ${f2(0.38 * RAD)}`, fill: 'none', stroke: C.basalt, 'stroke-width': 5, ...ns }, face),
    bonk: el('path', { d: `M${f2(-0.2 * RAD)} ${f2(0.42 * RAD)} q${f2(0.1 * RAD)} ${f2(-0.12 * RAD)} ${f2(0.2 * RAD)} 0 t${f2(0.2 * RAD)} 0`, fill: 'none', stroke: C.basalt, 'stroke-width': 5, ...ns }, face),
    zip: el('ellipse', { cx: 0, cy: 0.4 * RAD, rx: 0.1 * RAD, ry: 0.13 * RAD, fill: C.basalt }, face),
    happy: el('path', { d: `M${f2(-0.22 * RAD)} ${f2(0.3 * RAD)} Q0 ${f2(0.66 * RAD)} ${f2(0.22 * RAD)} ${f2(0.3 * RAD)} Z`, fill: C.basalt, stroke: C.basalt, 'stroke-width': 4, ...ns }, face),
    wow: el('ellipse', { cx: 0, cy: 0.42 * RAD, rx: 0.14 * RAD, ry: 0.18 * RAD, fill: C.basalt }, face),
  };
  mouths.dizzy = mouths.bonk;
  const eyeSets = { go: eyesGo, bonk: eyesBonk, dizzy: eyesDizzy, zip: eyesZip, happy: eyesHappy, wow: eyesWow };
  const starsG = el('g', {}, g);
  const stars = [0, 1, 2].map(() => el('path', { d: star(15), fill: C.gold, stroke: C.basalt, 'stroke-width': 4, ...ns }, starsG));

  function ribbon(pts, w0, k) {
    // pts : newest first (world px) ; a tapering band around the polyline
    const L = [], Rr = [];
    for (let i = 0; i < pts.length; i++) {
      const a = pts[Math.max(0, i - 1)], b = pts[Math.min(pts.length - 1, i + 1)];
      let dx = a[0] - b[0], dy = a[1] - b[1];
      const l = Math.hypot(dx, dy) || 1; dx /= l; dy /= l;
      const u = i / (pts.length - 1), w = w0 * k * Math.pow(1 - u, 1.15);
      L.push([pts[i][0] - dy * w, pts[i][1] + dx * w]);
      Rr.push([pts[i][0] + dy * w, pts[i][1] - dx * w]);
    }
    return poly(L.concat(Rr.reverse()), true);
  }

  // s : {x, y, ang (rad, heading), sx, sy (stretch along / across the heading), rs (size), tail [[x,y]...] newest first, tailW, mood, t, glow, stars (0..1), alpha}
  function set(s) {
    const rs = s.rs ?? 1, sx = s.sx ?? 1, sy = s.sy ?? 1, ang = s.ang ?? 0, a = s.alpha ?? 1;
    g.setAttribute('opacity', a);
    g.style.display = a <= 0.001 ? 'none' : '';
    const gl = s.glow ?? 1;
    halo.setAttribute('transform', `translate(${f2(s.x)} ${f2(s.y)}) scale(${f2(rs * (0.9 + 0.1 * gl))})`);
    h1.setAttribute('opacity', 0.1 * gl); h2.setAttribute('opacity', 0.16 * gl);
    const tl = s.tail && s.tail.length > 2 ? s.tail : null;
    const tw = (s.tailW ?? 0.85) * RAD * rs;
    if (tl) {
      tailU.setAttribute('d', ribbon(tl, tw, 1.18)); tailM.setAttribute('d', ribbon(tl, tw, 0.95)); tailC.setAttribute('d', ribbon(tl, tw, 0.42));
    } else { tailU.setAttribute('d', ''); tailM.setAttribute('d', ''); tailC.setAttribute('d', ''); }
    body.setAttribute('transform', `translate(${f2(s.x)} ${f2(s.y)}) rotate(${f2((ang * 180) / Math.PI)}) scale(${f2(rs * sx)} ${f2(rs * sy)})`);
    const mood = s.mood || 'go';
    for (const k in eyeSets) eyeSets[k].style.display = k === mood ? '' : 'none';
    for (const k in mouths) mouths[k].style.display = 'none';
    mouths[mood].style.display = '';
    const fx = Math.cos(ang) * 0.2 * RAD * rs * sx, fy = Math.sin(ang) * 0.14 * RAD * rs * sy;
    const fs = rs * (0.8 + 0.2 * Math.sqrt(sx * sy));
    face.setAttribute('transform', `translate(${f2(s.x + fx)} ${f2(s.y + fy)}) scale(${f2(fs)})`);
    const t = s.t || 0;
    spA.setAttribute('transform', `rotate(${f2(t * 540)})`); spB.setAttribute('transform', `rotate(${f2(-t * 540)})`);
    const sa = s.stars ?? 0;
    starsG.style.display = sa > 0.01 ? '' : 'none';
    if (sa > 0.01) stars.forEach((e, k) => {
      const an = t * 5.2 + (k * 2 * Math.PI) / 3;
      e.setAttribute('transform', `translate(${f2(s.x + Math.cos(an) * RAD * 1.55 * rs)} ${f2(s.y - RAD * 1.5 * rs + Math.sin(an) * RAD * 0.42 * rs)}) rotate(${f2(t * 200 + k * 40)}) scale(${f2(rs * sa * (0.85 + 0.2 * Math.sin(t * 9 + k)))})`);
    });
  }
  return { g, set, RAD };
}
export { star };
