// juice : small bursts that happen on a beat. Every particle is a pure function of (event, time), so any frame can be drawn on its own.
import { C, el, E, rng, f2, clamp } from './kit.js';
import { star } from './ray.js';

const ns = { 'vector-effect': 'non-scaling-stroke', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };
const sparkle = (r) => `M0 ${f2(-r)} Q${f2(r * 0.14)} ${f2(-r * 0.14)} ${f2(r)} 0 Q${f2(r * 0.14)} ${f2(r * 0.14)} 0 ${f2(r)} Q${f2(-r * 0.14)} ${f2(r * 0.14)} ${f2(-r)} 0 Q${f2(-r * 0.14)} ${f2(-r * 0.14)} 0 ${f2(-r)}Z`;

export class FX {
  constructor(parent, back) { this.g = el('g', {}, parent); this.back = back || this.g; this.ev = []; this.beats = []; }

  // kind : puff | sparks | ring | sky | confetti | streaks | pop
  add(kind, t0, x, y, o = {}) {
    const e = { kind, t0, x, y, o, els: [], life: o.life ?? 0.7, shown: false };
    const R = rng(Math.round(t0 * 1000) + Math.round(x) * 7 + Math.round(y) * 13 + kind.length * 101);
    const G = el('g', { style: 'display:none' }, o.back ? this.back : this.g);
    e.g = G;
    const n = o.n ?? { puff: 9, sparks: 12, ring: 1, sky: 14, confetti: 26, streaks: 7, pop: 1 }[kind];
    e.p = [];
    for (let i = 0; i < n; i++) {
      const p = { a: R() * Math.PI * 2, v: 0.4 + R() * 0.8, r: R(), s: R(), ph: R() };
      if (kind === 'puff') {
        const fan = o.fan ?? Math.PI * 1.3, dir = o.dir ?? -Math.PI / 2;
        p.a = dir + (i / Math.max(1, n - 1) - 0.5) * fan + (R() - 0.5) * 0.25;
        p.e = el('circle', { fill: o.cols ? o.cols[i % o.cols.length] : [C.sand, C.sand2, C.chalk][i % 3], stroke: C.basalt, 'stroke-width': 5, ...ns }, G);
      } else if (kind === 'sparks') {
        p.a = (o.dir ?? 0) + (o.fan ?? Math.PI * 2) * (i / n - 0.5) + (R() - 0.5) * 0.3;
        p.e = el('path', { stroke: o.cols ? o.cols[i % o.cols.length] : [C.ox2, C.gold][i % 2], 'stroke-width': 7, fill: 'none', ...ns }, G);
      } else if (kind === 'ring') {
        p.e = el('circle', { fill: 'none', stroke: o.col ?? C.chalk, ...ns }, G);
      } else if (kind === 'sky') {
        p.e = el('path', { d: sparkle(1), fill: [C.chalk, C.sky3, '#fff', C.gold][i % 4], stroke: C.basalt, 'stroke-width': 3, ...ns }, G);
      } else if (kind === 'confetti') {
        p.e = el('rect', { x: -7, y: -4, width: 14, height: 8, fill: [C.ox2, C.sky, C.chalk, C.gold, C.sky3][i % 5], stroke: C.basalt, 'stroke-width': 3, ...ns }, G);
      } else if (kind === 'streaks') {
        p.e = el('path', { stroke: C.chalk, 'stroke-width': 5, fill: 'none', ...ns }, G);
      } else if (kind === 'pop') {
        p.e = el('path', { d: star(1, 8, 0.55), fill: o.col ?? C.gold, stroke: C.basalt, 'stroke-width': 5, ...ns }, G);
      }
      e.p.push(p);
    }
    this.ev.push(e);
    this.beats.push({ kind, t: t0, x: Math.round(x), y: Math.round(y), label: o.label || kind });
    return e;
  }

  render(t) {
    for (const e of this.ev) {
      const tau = t - e.t0, alive = tau >= 0 && tau <= e.life;
      if (!alive) { if (e.shown) { e.g.style.display = 'none'; e.shown = false; } continue; }
      if (!e.shown) { e.g.style.display = ''; e.shown = true; }
      const u = clamp(tau / e.life), o = e.o, sc = o.scale ?? 1;
      const eo = E('power2.out')(u), fade = 1 - E('power2.in')(u);
      for (let i = 0; i < e.p.length; i++) {
        const p = e.p[i];
        if (e.kind === 'puff') {
          const dist = (40 + 120 * p.v) * sc * E('power3.out')(u);
          const x = e.x + Math.cos(p.a) * dist, y = e.y + Math.sin(p.a) * dist - 50 * sc * u;
          const r = (11 + 15 * p.s) * sc * (0.5 + 0.8 * eo) * (1 - 0.75 * u * u);
          p.e.setAttribute('cx', f2(x)); p.e.setAttribute('cy', f2(y)); p.e.setAttribute('r', f2(Math.max(0.1, r)));
          p.e.setAttribute('opacity', f2(u < 0.7 ? 1 : 1 - (u - 0.7) / 0.3));
        } else if (e.kind === 'sparks') {
          const d0 = (30 + 260 * p.v * eo) * sc, len = (70 * (1 - u) + 6) * sc * (0.5 + p.s);
          p.e.setAttribute('d', `M${f2(e.x + Math.cos(p.a) * d0)} ${f2(e.y + Math.sin(p.a) * d0)} L${f2(e.x + Math.cos(p.a) * (d0 + len))} ${f2(e.y + Math.sin(p.a) * (d0 + len))}`);
          p.e.setAttribute('opacity', f2(1 - u * u));
        } else if (e.kind === 'ring') {
          p.e.setAttribute('cx', f2(e.x)); p.e.setAttribute('cy', f2(e.y));
          p.e.setAttribute('r', f2(((o.r0 ?? 12) + ((o.r1 ?? 190) - (o.r0 ?? 12)) * E('power3.out')(u)) * sc));
          p.e.setAttribute('stroke-width', f2((o.w ?? 12) * (1 - u) + 1.5)); p.e.setAttribute('opacity', f2(1 - u * u));
        } else if (e.kind === 'sky') {
          const sp = (o.spread ?? 150) * sc;
          const x = e.x + (p.r - 0.5) * 2 * sp, y = e.y - 30 * (o.rise ?? 1) - (50 + 170 * p.v) * eo * sc * (o.rise ?? 1) + (p.s - 0.5) * sp * 0.4;
          const tw = Math.sin(Math.PI * clamp(u * 1.15)) * (0.7 + 0.3 * Math.sin(tau * 22 + p.ph * 9));
          const s = (10 + 20 * p.s) * sc * tw;
          p.e.setAttribute('transform', `translate(${f2(x)} ${f2(y)}) rotate(${f2(p.ph * 90 + tau * 60)}) scale(${f2(Math.max(0.01, s))})`);
          p.e.setAttribute('opacity', f2(tw > 0.02 ? 1 : 0));
        } else if (e.kind === 'confetti') {
          const sp = (o.spread ?? 420) * sc;
          const vx = (p.r - 0.5) * 2 * sp, vy = -(260 + 520 * p.v) * sc;
          const x = e.x + vx * tau * 0.8 * (1 - 0.4 * u), y = e.y + vy * tau + 900 * sc * tau * tau * 0.5;
          p.e.setAttribute('transform', `translate(${f2(x)} ${f2(y)}) rotate(${f2(p.ph * 360 + tau * (200 + 500 * p.s))}) scale(${f2(sc * (1 - 0.3 * u))} ${f2(sc * (0.4 + 0.6 * Math.abs(Math.cos(tau * 9 + p.ph * 6))))})`);
          p.e.setAttribute('opacity', f2(1 - u * u * u));
        } else if (e.kind === 'streaks') {
          // speed lines : o.pos(t) = [x, y], o.ang
          const born = e.t0 + (i / e.p.length) * (e.life * 0.55), tt = t - born;
          if (tt < 0 || tt > 0.28) { p.e.setAttribute('opacity', 0); continue; }
          const q = tt / 0.28, P = o.pos(born), a = o.ang ?? 0;
          const off = (p.r - 0.5) * 2 * (o.spread ?? 110), nx = -Math.sin(a), ny = Math.cos(a);
          const len = (o.len ?? 190) * (0.5 + p.s) * Math.sin(Math.PI * q);
          const x0 = P[0] + nx * off - Math.cos(a) * 60 * q, y0 = P[1] + ny * off - Math.sin(a) * 60 * q;
          p.e.setAttribute('d', `M${f2(x0)} ${f2(y0)} L${f2(x0 - Math.cos(a) * len)} ${f2(y0 - Math.sin(a) * len)}`);
          p.e.setAttribute('opacity', f2(0.9 * (1 - q)));
        } else if (e.kind === 'pop') {
          const s = (o.size ?? 60) * sc * E('back.out(3)')(clamp(u * 3)) * (1 - E('power2.in')(clamp((u - 0.55) / 0.45)));
          p.e.setAttribute('transform', `translate(${f2(e.x)} ${f2(e.y)}) rotate(${f2(tau * 80)}) scale(${f2(Math.max(0.01, s))})`);
        }
      }
    }
  }
}
