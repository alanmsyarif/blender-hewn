// shared bits of the two "This Tree Is Lying to You" clips (tree3_puppet, tree3_how) : a canvas stage with a light camera simulation (bloom, halation,
// a hair of chromatic fringing), the mono callout in the STYLE3 manner, and small helpers.  Everything is a pure function of time.
import { E, clamp, lerp } from '../kit.js';
import { K, FONT_MONO, SHADOW, LABEL_PX } from './look.js';

export const mkCanvas = (w, h) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return c; };
export const loadImg = (src) => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = () => rej(new Error('image ' + src)); i.src = src; });
export const ez = (n, x) => E(n)(clamp(x));
export const seg = (t, a, b) => clamp((t - a) / (b - a));
export const FOG = '#aea79b';            // the fog of the footage (warm grey ~#cfc7bc), graded a touch down to sit on the basalt ground
export function rgba(hex, a) { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a})`; }

// the stage : scene canvas (what the camera sees) -> post (bloom, halation, fringe) -> visible canvas ; an overlay canvas for crisp annotation lines
export class Stage {
  constructor(div, W, H, { fringe = 1.0, bloom = 0.16, halo = 0.10 } = {}) {
    this.W = W; this.H = H; this.fringe = fringe; this.bloom = bloom; this.halo = halo;
    this.scene = mkCanvas(W, H); this.g = this.scene.getContext('2d');
    this.out = mkCanvas(W, H); this.out.style.cssText = 'position:absolute;left:0;top:0;'; div.appendChild(this.out); this.og = this.out.getContext('2d');
    this.tmp = mkCanvas(W, H); this.tg = this.tmp.getContext('2d');
    this.b1 = mkCanvas(480, 270); this.b1g = this.b1.getContext('2d'); this.b2 = mkCanvas(120, 68); this.b2g = this.b2.getContext('2d');
    this.ov = mkCanvas(W, H); this.ov.style.cssText = 'position:absolute;left:0;top:0;'; div.appendChild(this.ov); this.vg = this.ov.getContext('2d');
    this.labels = div;
  }
  present() {
    const { og, tg, W, H } = this;
    og.globalCompositeOperation = 'source-over'; og.fillStyle = '#000'; og.fillRect(0, 0, W, H);
    for (const [col, dx] of [['#ff0000', this.fringe], ['#00ffff', -this.fringe]]) {        // fringing : red and cyan halves of the picture, a hair apart
      tg.globalCompositeOperation = 'source-over'; tg.drawImage(this.scene, 0, 0);
      tg.globalCompositeOperation = 'multiply'; tg.fillStyle = col; tg.fillRect(0, 0, W, H);
      og.globalCompositeOperation = 'lighter'; og.drawImage(this.tmp, dx, 0);
    }
    this.b1g.filter = 'contrast(1.7) brightness(0.8) blur(2px)'; this.b1g.drawImage(this.scene, 0, 0, 480, 270); this.b1g.filter = 'none';
    this.b2g.filter = 'contrast(1.5) brightness(0.8) blur(2px)'; this.b2g.drawImage(this.scene, 0, 0, 120, 68); this.b2g.filter = 'none';
    og.globalCompositeOperation = 'lighter';
    og.globalAlpha = this.bloom; og.drawImage(this.b1, 0, 0, W, H);
    og.globalAlpha = this.halo; og.drawImage(this.b2, 0, 0, W, H);
    og.globalAlpha = 1; og.globalCompositeOperation = 'source-over';
  }
}

// camera : a pure function of time -> { z, x, y } ; applied about (cx, cy)
export function camXform(g, cam, W, H) {
  g.setTransform(cam.z, 0, 0, cam.z, W / 2 - cam.x * cam.z, H / 2 - cam.y * cam.z);
}
export const toScreen = (cam, W, H, x, y) => [W / 2 + (x - cam.x) * cam.z, H / 2 + (y - cam.y) * cam.z];

// mono label with a short rule, STYLE3 callout (no boxes) : the leader is drawn on the overlay canvas, the text is HTML
export class Label {
  constructor(stage, text, size = LABEL_PX, col = K.muted) {
    this.st = stage; this.text = text; this.size = size; this.w = text.length * 0.62 * size;
    this.el = document.createElement('div'); this.el.textContent = text;
    this.el.style.cssText = `position:absolute;left:0;top:0;white-space:nowrap;font:400 ${size}px/1 ${FONT_MONO};letter-spacing:0.02em;color:${col};text-shadow:${SHADOW};opacity:0;`;
    stage.labels.appendChild(this.el);
  }
  // p : draw progress (0..1), f : opacity ; anchor (ax, ay) in screen px ; elbow (ex, ey) ; the label sits on a rule that runs right (or left) from the elbow
  draw(p, f, ax, ay, ex, ey, side = 'right', col = K.muted, withDot = true) {
    const g = this.st.vg, e = this.el;
    if (p <= 0.001 || f <= 0.002) { e.style.opacity = '0'; return; }
    const dir = side === 'left' ? -1 : 1, x2 = ex + dir * (this.w + 14);
    const L1 = Math.hypot(ex - ax, ey - ay), L2 = Math.abs(x2 - ex), d = p * (L1 + L2);
    g.save(); g.globalAlpha = f; g.lineCap = 'round'; g.lineJoin = 'round';
    g.strokeStyle = rgba(col.startsWith('#') ? col : K.muted, 0.85); g.lineWidth = 1;
    g.beginPath(); g.moveTo(ax, ay);
    if (d <= L1) g.lineTo(ax + (ex - ax) * d / L1, ay + (ey - ay) * d / L1); else { g.lineTo(ex, ey); g.lineTo(ex + dir * (d - L1), ey); }
    g.stroke();
    if (withDot) {
      g.fillStyle = K.chalk; g.beginPath(); g.arc(ax, ay, 2.6, 0, 6.2832); g.fill();
      g.strokeStyle = rgba(K.muted, 0.55); g.beginPath(); g.arc(ax, ay, 6, 0, 6.2832); g.stroke();
    }
    g.restore();
    const ta = clamp((p - 0.4) / 0.6) * f, slide = (1 - E('power3.out')(clamp((p - 0.4) / 0.6))) * 10;
    e.style.opacity = ta.toFixed(3);
    const lx = side === 'left' ? x2 + 7 : ex + 7;
    e.style.transform = `translate(${lx.toFixed(1)}px, ${(ey - this.size - 9 + slide).toFixed(1)}px)`;
  }
}

// thin line with a soft bloom made of stacked low-alpha strokes (STYLE3 : no blur filters)
export function bloomStroke(g, drawPath, col, a = 1, w = 1.8) {
  for (const [lw, al] of [[w * 16, 0.035], [w * 8, 0.06], [w * 3.6, 0.12], [w, 1]]) {
    g.save(); g.globalAlpha = al * a; g.strokeStyle = col; g.lineWidth = lw; g.lineCap = 'round'; g.lineJoin = 'round'; drawPath(); g.stroke(); g.restore();
  }
}
export function pathPoly(g, pts, close = true) { g.beginPath(); pts.forEach((p, i) => (i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]))); if (close) g.closePath(); }
export function polyLen(pts, close = true) { let s = 0; for (let i = 1; i < pts.length; i++) s += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); if (close) s += Math.hypot(pts[0][0] - pts[pts.length - 1][0], pts[0][1] - pts[pts.length - 1][1]); return s; }
