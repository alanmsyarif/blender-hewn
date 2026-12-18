// kinetic type : a few huge words that slam in on the beat, sit for a moment, and are swiped away.
// Words are SVG text in screen space (never scaled by the camera). Each is a pure function of time.
import { C, el, E, clamp, f2 } from './kit.js';

// the words are filled text inside a thick basalt outline (an SVG stroke) : this CSS stroke of ~0 width tells the contrast audit about the outline, it paints nothing
const OUTLINE = '-webkit-text-stroke:0.01px #151618';

export class Type {
  constructor(parent, W, H) {
    this.g = el('g', {}, parent);
    this.W = W; this.H = H; this.words = [];
    this.beats = [];
  }
  // phrase : words [{s, fill, t}] laid out on one line, centred at (cx, y) (baseline y), font size 'size' ; shown from the first word's time to t1
  // style 'slam' (default) : each word drops in from big with an overshoot ; the group leaves by swiping up
  phrase({ words, cx, y, size, t1, rot = 0, exit = 'up', gap = 0.26, label, stroke, tracking = 0 }) {
    const items = [];
    for (const w of words) {
      const grp = el('g', { style: 'display:none' }, this.g);
      const common = { 'font-family': 'Bricolage Grotesque, sans-serif', 'font-weight': 800, 'font-size': size, 'text-anchor': 'middle', 'letter-spacing': tracking, 'stroke-linejoin': 'round' };
      const sh = el('text', { ...common, x: 0, y: 0, fill: C.basalt, stroke: C.basalt, 'stroke-width': size * 0.17, transform: `translate(${size * 0.05} ${size * 0.075})`, 'data-layout-ignore': '' }, grp, w.s);
      const tx = el('text', { ...common, x: 0, y: 0, fill: w.fill || C.chalk, stroke: C.basalt, 'stroke-width': size * (stroke ?? 0.15), 'paint-order': 'stroke fill', style: OUTLINE }, grp, w.s);
      items.push({ grp, w, tx, sh, width: 0 });
      this.beats.push({ kind: 'word', t: w.t, label: w.s });
    }
    this.words.push({ items, cx, y, size, t1, rot, exit, gap, measured: false });
    return this;
  }
  measure() {
    for (const ph of this.words) {
      for (const it of ph.items) it.width = it.tx.getComputedTextLength() + ph.size * 0.06;
      const gap = ph.size * ph.gap, total = ph.items.reduce((a, b) => a + b.width, 0) + gap * (ph.items.length - 1);
      let x = -total / 2;
      for (const it of ph.items) { it.x = x + it.width / 2; x += it.width + gap; }
      ph.measured = true;
    }
  }
  render(t) {
    for (const ph of this.words) {
      if (!ph.measured) continue;
      const tEnd = ph.t1, leave = clamp((t - tEnd) / 0.28);
      for (const it of ph.items) {
        const tau = t - it.w.t;
        const show = tau >= 0 && leave < 1;
        it.grp.style.display = show ? '' : 'none';
        if (!show) continue;
        const u = clamp(tau / 0.3);
        const s = 1.9 - 0.9 * E('back.out(2.6)')(u);                       // drops in from big, overshoots, settles
        const a = E('power2.out')(clamp(tau / 0.07));
        const rot = ph.rot + (1 - E('power3.out')(u)) * (it.x < 0 ? -10 : 10);
        const lv = E('power3.in')(leave);
        const yy = ph.y - (ph.exit === 'up' ? lv * ph.size * 0.9 : 0) + (ph.exit === 'down' ? lv * ph.size * 0.9 : 0);
        const sx = ph.exit === 'pop' ? 1 + lv * 0.6 : 1 - lv * 0.25;
        it.grp.setAttribute('transform', `translate(${f2(ph.cx + it.x)} ${f2(yy)}) rotate(${f2(rot)}) scale(${f2(s * sx)} ${f2(s * (ph.exit === 'pop' ? sx : 1 - lv * 0.25))})`);
        it.grp.setAttribute('opacity', f2(a * (1 - lv)));
      }
    }
  }
}
