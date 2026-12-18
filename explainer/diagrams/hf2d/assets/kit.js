// small toolkit of the 2D explainer pieces : colours, easing (GSAP's own eases), keyframe tracks, seeded randomness, SVG helpers.
// Everything here is a pure function of time : no clocks, no Math.random (a frame can be asked for in any order).

export const C = {
  basalt: '#151618', basalt2: '#1d1f23', chalk: '#f2f3f5', ox: '#a83e1a', ox2: '#ea855d',
  sky: '#4cc9f0', sky2: '#2aa6dc', sky3: '#9fe6fb', skyDeep: '#1c86bd',
  sand: '#efc17a', sand2: '#d79d57', sand3: '#b97f43', core: '#7a4b2a', gold: '#ffd166',
};

export const clamp = (x, a = 0, b = 1) => (x < a ? a : x > b ? b : x);
export const lerp = (a, b, t) => a + (b - a) * t;
export const unlerp = (a, b, x) => (x - a) / (b - a);
export const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a)); return t * t * (3 - 2 * t); };

// GSAP eases by name ("power3.out", "back.out(2.2)", "elastic.out(1,0.4)") : parsed once
const cache = {};
export function E(name) {
  if (typeof name === 'function') return name;
  if (!cache[name]) cache[name] = window.gsap.parseEase(name || 'none');
  return cache[name];
}

// keyframe track : keys = [[t, v], [t, v, ease], ...] ; the ease of a key shapes the move that ARRIVES at it. v is a number or an array.
export function track(keys) {
  return (t) => {
    if (t <= keys[0][0]) return keys[0][1];
    for (let i = 1; i < keys.length; i++) {
      const a = keys[i - 1], b = keys[i];
      if (t <= b[0]) {
        const u = E(b[2] || 'none')(clamp((t - a[0]) / Math.max(1e-9, b[0] - a[0])));
        if (Array.isArray(a[1])) return a[1].map((x, k) => x + (b[1][k] - x) * u);
        return a[1] + (b[1] - a[1]) * u;
      }
    }
    return keys[keys.length - 1][1];
  };
}
// 0 -> 1 pulse : eased in over [t0, t0+tin], held, eased out over [t1, t1+tout]
export function pulse(t, t0, tin, t1, tout, ein = 'back.out(2)', eout = 'power2.in') {
  if (t < t0) return 0;
  if (t < t0 + tin) return E(ein)((t - t0) / tin);
  if (t < t1) return 1;
  if (t < t1 + tout) return 1 - E(eout)((t - t1) / tout);
  return 0;
}

export function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
export function hash(i, j = 0, seed = 0) {
  let h = Math.imul(i | 0, 0x27d4eb2d) ^ Math.imul((j | 0) + 0x165667b1, 0x85ebca6b) ^ Math.imul(seed | 0, 0xc2b2ae35);
  h ^= h >>> 15; h = Math.imul(h, 0x2c1b3c6d); h ^= h >>> 12; h = Math.imul(h, 0x297a2d39); h ^= h >>> 15;
  return (h >>> 0) / 4294967296;
}

export function b64Bytes(b64) {
  const s = atob(b64);
  const u = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i);
  return u;
}
export const b64F32 = (b64) => new Float32Array(b64Bytes(b64).buffer);

// ---- SVG ---------------------------------------------------------------------------------------------------------------------------
export const NS = 'http://www.w3.org/2000/svg';
export function el(tag, attrs, parent, text) {
  const e = document.createElementNS(NS, tag);
  if (attrs) for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text != null) e.textContent = text;
  if (parent) parent.appendChild(e);
  return e;
}
export const f2 = (x) => (Math.round(x * 100) / 100).toString();
export function poly(pts, close = false) {
  let s = '';
  for (let i = 0; i < pts.length; i++) s += (i ? 'L' : 'M') + f2(pts[i][0]) + ' ' + f2(pts[i][1]);
  return close ? s + 'Z' : s;
}
// smooth curve through points (Catmull-Rom -> cubic Bezier)
export function curve(pts) {
  if (pts.length < 3) return poly(pts);
  let s = 'M' + f2(pts[0][0]) + ' ' + f2(pts[0][1]);
  for (let i = 0; i < pts.length - 1; i++) {
    const p0 = pts[Math.max(0, i - 1)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(pts.length - 1, i + 2)];
    const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
    const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
    s += `C${f2(c1[0])} ${f2(c1[1])} ${f2(c2[0])} ${f2(c2[1])} ${f2(p2[0])} ${f2(p2[1])}`;
  }
  return s;
}
export const hex2rgb = (h) => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
export const rgb = (c, a) => (a == null ? `rgb(${c[0] | 0},${c[1] | 0},${c[2] | 0})` : `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`);
export function mix(c1, c2, t) { return [lerp(c1[0], c2[0], t), lerp(c1[1], c2[1], t), lerp(c1[2], c2[2], t)]; }
// stylise a real albedo colour (0..255) : a touch brighter and warmer, same hue, so it reads on a phone
export function pop(c, lift = 1.18, sat = 1.25) {
  const l = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  return c.map((v) => Math.max(0, Math.min(255, (l + (v - l) * sat) * lift)));
}

// grain : a seeded noise tile as a data URL (paper texture), made once
export function grainURL(size = 256, seed = 7) {
  const cv = document.createElement('canvas');
  cv.width = cv.height = size;
  const g = cv.getContext('2d');
  const im = g.createImageData(size, size);
  const r = rng(seed);
  for (let i = 0; i < size * size; i++) {
    const v = 128 + (r() - 0.5) * 120 + (r() - 0.5) * 60;
    im.data[i * 4] = im.data[i * 4 + 1] = im.data[i * 4 + 2] = v;
    im.data[i * 4 + 3] = 255;
  }
  g.putImageData(im, 0, 0);
  return cv.toDataURL('image/png');
}

// register a page as a HyperFrames composition : a paused GSAP timeline + the seek event
export function register(id, duration, renderAt) {
  const tl = window.gsap.timeline({ paused: true });
  const st = { t: 0 };
  tl.to(st, { t: duration, duration, ease: 'none', onUpdate: () => renderAt(st.t) });
  window.addEventListener('hf-seek', (e) => { if (typeof e.detail?.time === 'number') renderAt(e.detail.time); });
  window.__timelines = window.__timelines || {};
  window.__timelines[id] = tl;
}
export function readyPromise(id) {
  let resolve;
  window.__hf = window.__hf || {};
  window.__hf.buildReady = window.__hf.buildReady || {};
  window.__hf.buildReady[id] = new Promise((r) => (resolve = r));
  return resolve;
}
