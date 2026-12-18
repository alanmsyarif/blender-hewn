// The new look ("precise and cinematic") : palette, the beam, small marks, type and callouts. Everything is a pure function of time, like the old look,
// and no overshoot, no shake, no outline : ease-out (power3 / expo), thin lines, soft light.  Geometry still comes from geo.js (the port's data).
import { el, f2, E, clamp, lerp, smooth, hex2rgb } from '../kit.js';

// ---- palette (DESIGN.md "Stone Archive" + the brief) -----------------------------------------------------------------------------------------
export const K = {
  basalt: '#151618', basalt2: '#1d1f23', surface: '#272a30', rule: '#343840',
  chalk: '#f2f3f5', muted: '#b8bcc4',
  ox: '#a83e1a', ox2: '#ea855d',                 // iron oxide : the painted band, the "fake / ordinary" accent
  sky: '#8fc6e8',                                // cool, desaturated sky : the "Hewn / real" accent, the slip, the pixel that turns sky
};
export const SKY_RGB = hex2rgb(K.sky);
export const FONT_DISPLAY = '"Bricolage Grotesque", "Helvetica Neue", Arial, sans-serif';
export const FONT_MONO = '"JetBrains Mono", ui-monospace, "SF Mono", Menlo, monospace';
export const LABEL_PX = 26;                                // mono labels : JetBrains Mono 400, 26 px at 1080p (top of the 22-26 px range ; the phone floor of the checker is 28 px)
export const ns = { 'vector-effect': 'non-scaling-stroke', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' };
export const nsb = { 'vector-effect': 'non-scaling-stroke', 'stroke-linecap': 'butt', 'stroke-linejoin': 'miter' };

// the real albedo (0..255 sRGB, as the port samples it) -> a muted warm grey : the luminance range of the real stone (about 85..175) is compressed to
// 64..123 and half of the chroma is kept.  The same grade is used for the stone's fill and for the pixel tiles, so a tile looks like the stone it stands for.
export function grade(c, keep = 0.5) {
  const L = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  const L2 = 64 + (L - 85) * 0.66, k = L2 / Math.max(1, L);
  return c.map((v) => Math.max(0, Math.min(255, L2 + (v * k - L2) * keep)));
}
export const hex = (c) => '#' + c.map((v) => Math.max(0, Math.min(255, Math.round(v))).toString(16).padStart(2, '0')).join('');

// a function of time smoothed by a short gaussian (a pure function : it only samples fn at a few earlier and later times)
export function smoothFn(fn, sigma = 0.1, taps = 9) {
  const ws = [], ts = [];
  let sum = 0;
  for (let i = 0; i < taps; i++) { const u = (i / (taps - 1) - 0.5) * 4; ts.push(u * sigma); const w = Math.exp(-0.5 * u * u); ws.push(w); sum += w; }
  return (t) => { let a = 0; for (let i = 0; i < taps; i++) a += ws[i] * fn(t + ts[i]); return a / sum; };
}

// ---- the beam : a thin light line with a soft bloom, its colour and opacity along its length given by gradient stops --------------------------------
// layers : [stroke width px (screen), opacity].  The core is 1.8 px ; the others are the bloom, stacked so that it falls off smoothly.
const BEAM_LAYERS = [[30, 0.035], [15, 0.06], [7, 0.12], [1.8, 1]];
let beamN = 0;
export class Beam {
  constructor(parent, defs, o = {}) {
    this.id = 'beam' + beamN++;
    this.g = el('g', { style: 'display:none' }, parent);
    this.grad = el('linearGradient', { id: this.id, gradientUnits: 'userSpaceOnUse', x1: 0, y1: 0, x2: 1, y2: 0 }, defs);
    this.paths = (o.layers || BEAM_LAYERS).map(([w, a]) => el('path', { d: '', fill: 'none', stroke: `url(#${this.id})`, 'stroke-width': w * (o.width || 1), 'stroke-opacity': a, ...ns }, this.g));
    this.stops = [];
    this.n = 0;
  }
  // from (x0, y0) to (x1, y1) in world units ; stops = [[offset 0..1, '#rrggbb', opacity], ...]
  set(x0, y0, x1, y1, stops, alpha = 1) {
    const len = Math.hypot(x1 - x0, y1 - y0);
    if (len < 0.5 || alpha <= 0.002) { this.g.style.display = 'none'; return; }
    this.g.style.display = '';
    this.g.setAttribute('opacity', f2(alpha));
    const d = `M${f2(x0)} ${f2(y0)} L${f2(x1)} ${f2(y1)}`;
    for (const p of this.paths) p.setAttribute('d', d);
    this.grad.setAttribute('x1', f2(x0)); this.grad.setAttribute('y1', f2(y0)); this.grad.setAttribute('x2', f2(x1)); this.grad.setAttribute('y2', f2(y1));
    while (this.stops.length < stops.length) this.stops.push(el('stop', {}, this.grad));
    while (this.stops.length > stops.length) this.grad.removeChild(this.stops.pop());
    let prev = 0;
    stops.forEach((s, i) => { prev = Math.max(prev, clamp(s[0])); this.stops[i].setAttribute('offset', f2(prev)); this.stops[i].setAttribute('stop-color', s[1]); this.stops[i].setAttribute('stop-opacity', f2(s[2])); });
  }
}

// ---- small marks, in screen space (their size does not follow the zoom), anchored to world points ----------------------------------------------------
// ring  : a thin circle growing and fading (a crossing)          flash : a crisp small flash (a hit)      tick : a short line across the beam, stays a moment
// Each is a pure function of (event, time) : any frame can be drawn on its own.
export class Marks {
  constructor(parent, toScreen) { this.g = el('g', {}, parent); this.ts = toScreen; this.ev = []; this.beats = []; }
  add(kind, t0, wx, wy, o = {}) {
    const e = { kind, t0, wx, wy, o, life: o.life ?? { ring: 0.55, flash: 0.22, tick: 0.9, glow: 0.7 }[kind], els: [], shown: false };
    const G = el('g', { style: 'display:none' }, this.g);
    e.g = G;
    const col = o.col || K.chalk;
    if (kind === 'ring') e.els.push(el('circle', { r: 1, fill: 'none', stroke: col, 'stroke-width': o.w ?? 1.5 }, G));
    if (kind === 'flash') { e.els.push(el('circle', { r: 1, fill: col }, G)); e.els.push(el('circle', { r: 1, fill: 'none', stroke: col, 'stroke-width': 1.2 }, G)); }
    if (kind === 'tick') e.els.push(el('path', { d: '', fill: 'none', stroke: col, 'stroke-width': o.w ?? 1.75, 'stroke-linecap': 'round' }, G));
    if (kind === 'glow') e.els.push(el('circle', { r: 1, fill: col }, G));
    this.ev.push(e);
    if (o.label) this.beats.push({ kind, t: t0, label: o.label });
    return e;
  }
  render(t) {
    for (const e of this.ev) {
      const tau = t - e.t0, hold = e.o.hold ?? 0, alive = tau >= 0 && tau <= e.life + hold;
      if (!alive) { if (e.shown) { e.g.style.display = 'none'; e.shown = false; } continue; }
      if (!e.shown) { e.g.style.display = ''; e.shown = true; }
      const [x, y] = this.ts(e.wx, e.wy), o = e.o;
      const u = clamp(tau / e.life), eo = E('power3.out')(u), fade = tau <= e.life ? 1 - E('power2.in')(u) : 0;
      if (e.kind === 'ring') {
        const r = lerp(o.r0 ?? 5, o.r1 ?? 26, eo);
        e.els[0].setAttribute('cx', f2(x)); e.els[0].setAttribute('cy', f2(y)); e.els[0].setAttribute('r', f2(r)); e.els[0].setAttribute('opacity', f2((o.a ?? 0.85) * fade));
      } else if (e.kind === 'flash') {
        const r = lerp(2.2, o.r1 ?? 9, E('expo.out')(u)), a = 1 - E('power2.in')(clamp(u * 1.15));
        e.els[0].setAttribute('cx', f2(x)); e.els[0].setAttribute('cy', f2(y)); e.els[0].setAttribute('r', f2(Math.max(0.5, r * 0.55))); e.els[0].setAttribute('opacity', f2(a));
        e.els[1].setAttribute('cx', f2(x)); e.els[1].setAttribute('cy', f2(y)); e.els[1].setAttribute('r', f2(r * 1.6)); e.els[1].setAttribute('opacity', f2(a * 0.5));
      } else if (e.kind === 'tick') {
        const ang = o.ang ?? Math.PI / 2, L = (o.len ?? 12) * E('expo.out')(clamp(tau / 0.14)) / 2, c = Math.cos(ang), s = Math.sin(ang);
        e.els[0].setAttribute('d', `M${f2(x - c * L)} ${f2(y - s * L)} L${f2(x + c * L)} ${f2(y + s * L)}`);
        const a = (o.a ?? 0.95) * (tau <= e.life ? 1 : 1 - E('power2.in')(clamp((tau - e.life) / Math.max(0.01, hold))));
        e.els[0].setAttribute('opacity', f2(a));
      } else if (e.kind === 'glow') {
        e.els[0].setAttribute('cx', f2(x)); e.els[0].setAttribute('cy', f2(y)); e.els[0].setAttribute('r', f2(lerp(o.r0 ?? 8, o.r1 ?? 40, eo))); e.els[0].setAttribute('opacity', f2((o.a ?? 0.35) * fade));
      }
    }
  }
}

// ---- type : HTML text over the picture, headline (Bricolage Grotesque Bold) and mono labels ; entrance = fade + a short slide, ease-out, no overshoot --------
export const SHADOW = '0 1px 2px rgba(8,9,10,.55), 0 3px 22px rgba(8,9,10,.45)';
export class HUD {
  constructor(stage, W, H) {
    this.W = W; this.H = H;
    this.root = document.createElement('div');
    this.root.style.cssText = `position:absolute;left:0;top:0;width:${W}px;height:${H}px;pointer-events:none;overflow:hidden;`;
    stage.appendChild(this.root);
    this.items = []; this.beats = [];
  }
  // parts : [{ s: 'The ', c: accent colour or undefined }, ...] ; words slide in one after the other (stagger s)
  headline({ parts, x, y, size = 84, t0, t1 = 1e9, stagger = 0.075, align = 'left', label, lh = 1.08 }) {
    const box = document.createElement('div');
    box.style.cssText = `position:absolute;top:${y}px;${align === 'center' ? `left:${x}px;transform:translateX(-50%);` : align === 'right' ? `right:${this.W - x}px;` : `left:${x}px;`}white-space:nowrap;font:700 ${size}px/${lh} ${FONT_DISPLAY};letter-spacing:-0.025em;color:${K.chalk};text-shadow:${SHADOW};`;
    const words = [];
    let wi = 0;
    for (const p of parts) {
      const toks = p.s.split(/(\s+)/);
      for (const tk of toks) {
        if (!tk) continue;
        if (tk.includes('\n')) { box.appendChild(document.createElement('br')); continue; }          // a line break (portrait headlines)
        if (/^\s+$/.test(tk)) { box.appendChild(document.createTextNode('\u00a0')); continue; }
        const sp = document.createElement('span');
        sp.textContent = tk; sp.style.cssText = `display:inline-block;opacity:0;${p.c ? `color:${p.c};` : ''}`;
        box.appendChild(sp); words.push({ el: sp, t0: t0 + wi * stagger }); wi++;
      }
    }
    this.root.appendChild(box);
    this.items.push({ kind: 'headline', box, words, t1 });
    this.beats.push({ kind: 'type', t: t0, label: label || parts.map((p) => p.s).join('').replace(/\s*\n\s*/g, ' ') });
    return box;
  }
  // a mono label whose position is set every frame (see Callout)
  mono(text, size = LABEL_PX) {
    const d = document.createElement('div');
    d.textContent = text;
    d.style.cssText = `position:absolute;left:0;top:0;white-space:nowrap;font:400 ${size}px/1 ${FONT_MONO};letter-spacing:0.02em;color:${K.muted};text-shadow:${SHADOW};opacity:0;`;
    this.root.appendChild(d);
    return d;
  }
  render(t) {
    for (const it of this.items) {
      for (const w of it.words) {
        const ain = E('power3.out')(clamp((t - w.t0) / 0.34)), aout = 1 - E('power2.inOut')(clamp((t - it.t1) / 0.26)), a = ain * aout;
        w.el.style.opacity = a < 0.002 ? '0' : a.toFixed(3);
        w.el.style.transform = `translateY(${((1 - ain) * 14 - (1 - aout) * 6).toFixed(2)}px)`;
      }
    }
  }
}

// ---- a callout : an anchor ring on the picture, a thin leader, a mono label sitting on a short rule --------------------------------------------------
export class Callout {
  constructor(hud, svgG, text, o = {}) {
    this.hud = hud; this.size = o.size ?? LABEL_PX; this.text = text; this.side = o.side ?? 'right'; this.fit = o.fit ?? null;        // fit : { x0, x1 } the span (px) the label must stay inside (portrait : the platforms' safe area)
    this.g = el('g', { style: 'display:none' }, svgG);
    this.line = el('path', { d: '', fill: 'none', stroke: K.muted, 'stroke-width': 1, 'stroke-opacity': 0.8 }, this.g);
    this.dot = el('circle', { r: 2.6, fill: K.chalk }, this.g);
    this.ring = el('circle', { r: 6, fill: 'none', stroke: K.muted, 'stroke-width': 1, 'stroke-opacity': 0.55 }, this.g);
    this.lab = hud.mono(text, this.size);
    this.w = text.length * (0.6 + 0.02) * this.size;          // JetBrains Mono : 0.6 em advance + 0.02 em tracking
  }
  // p : draw progress 0..1 ; f : overall opacity ; (ax, ay) : anchor on the picture ; (ox, oy) : where the elbow is, relative to the anchor
  set(p, f, ax, ay, ox, oy) {
    if (p <= 0.001 || f <= 0.002) { this.g.style.display = 'none'; this.lab.style.opacity = '0'; if (this.line.getAttribute('d')) this.line.setAttribute('d', ''); return; }
    this.g.style.display = '';
    const side = this.side, ey = ay + oy;
    let ex = ax + ox;
    // the label stays inside the span fit = { x0, x1 } : the elbow slides along (the leader's angle changes, continuously), the side never flips
    if (this.fit) ex = side === 'left' ? Math.min(Math.max(ex, this.fit.x0 + this.w + 7), this.fit.x1 + 7) : Math.min(Math.max(ex, this.fit.x0 - 7), this.fit.x1 - this.w - 7);
    ox = ex - ax;
    const dir = side === 'left' ? -1 : 1, x2 = ex + dir * (this.w + 14);
    const L1 = Math.hypot(ox, oy), L2 = Math.abs(x2 - ex), tot = L1 + L2, d = p * tot;
    let path;
    if (d <= L1) path = `M${f2(ax)} ${f2(ay)} L${f2(ax + ox * d / L1)} ${f2(ay + oy * d / L1)}`;
    else path = `M${f2(ax)} ${f2(ay)} L${f2(ex)} ${f2(ey)} L${f2(ex + dir * (d - L1))} ${f2(ey)}`;
    this.line.setAttribute('d', path);
    this.g.setAttribute('opacity', f2(f));
    this.dot.setAttribute('cx', f2(ax)); this.dot.setAttribute('cy', f2(ay)); this.ring.setAttribute('cx', f2(ax)); this.ring.setAttribute('cy', f2(ay));
    const ta = clamp((p - 0.4) / 0.6) * f, slide = (1 - E('power3.out')(clamp((p - 0.4) / 0.6))) * 10;
    this.lab.style.opacity = ta.toFixed(3);
    const lx = side === 'left' ? x2 + 7 : ex + 7;
    this.lab.style.transform = `translate(${f2(lx)}px, ${f2(ey - this.size - 9 + slide)}px)`;
  }
}

// ---- the camera marker : a thin ring and a dot, a faint wedge showing where it looks (no cartoon eye) ----------------------------------------------------
export function cameraMarker(parent) {
  const g = el('g', { style: 'display:none' }, parent);
  el('path', { d: 'M16 -5 L58 -17 M16 5 L58 17', fill: 'none', stroke: K.muted, 'stroke-width': 1, 'stroke-opacity': 0.45 }, g);
  el('circle', { r: 13, fill: K.basalt, 'fill-opacity': 0.55, stroke: K.chalk, 'stroke-width': 1.5, 'stroke-opacity': 0.9 }, g);
  el('circle', { r: 4, fill: K.chalk }, g);
  const pulse = el('circle', { r: 13, fill: 'none', stroke: K.chalk, 'stroke-width': 1.5, opacity: 0 }, g);
  return { g, pulse };
}
