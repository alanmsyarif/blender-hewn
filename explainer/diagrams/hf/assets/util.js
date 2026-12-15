// small helpers shared by the 3D explainer pieces (no randomness except the seeded one, no clocks)
export const clamp = (x, a = 0, b = 1) => (x < a ? a : x > b ? b : x);
export const lerp = (a, b, t) => a + (b - a) * t;
export const unlerp = (a, b, x) => (x - a) / (b - a);
export const smooth = (a, b, x) => {
  const t = clamp((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};
export const easeInCubic = (t) => t * t * t;
export const easeOutCubic = (t) => 1 - Math.pow(1 - clamp(t), 3);
export const easeInOutCubic = (t) => {
  t = clamp(t);
  return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
};
export const easeInOutQuint = (t) => {
  t = clamp(t);
  return t < 0.5 ? 16 * t * t * t * t * t : 1 - Math.pow(-2 * t + 2, 5) / 2;
};
export const easeOutQuint = (t) => 1 - Math.pow(1 - clamp(t), 5);
export const easeOutBack = (t, s = 1.70158) => {
  t = clamp(t);
  const c3 = s + 1;
  return 1 + c3 * Math.pow(t - 1, 3) + s * Math.pow(t - 1, 2);
};
// damped bounce: 0 -> overshoots -> settles at 1
export const bounce = (t) => {
  t = clamp(t);
  return 1 - Math.exp(-6 * t) * Math.cos(t * 11);
};

// seeded generator (mulberry32) : always make one per use, with a fixed seed
export function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
// stateless hash of an integer pair -> [0,1)
export function hash2(i, j = 0, seed = 0) {
  let h = Math.imul(i | 0, 0x27d4eb2d) ^ Math.imul((j | 0) + 0x165667b1, 0x85ebca6b) ^ Math.imul(seed | 0, 0xc2b2ae35);
  h ^= h >>> 15;
  h = Math.imul(h, 0x2c1b3c6d);
  h ^= h >>> 12;
  h = Math.imul(h, 0x297a2d39);
  h ^= h >>> 15;
  return (h >>> 0) / 4294967296;
}

export function b64Bytes(b64) {
  const s = atob(b64);
  const u = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) u[i] = s.charCodeAt(i);
  return u;
}
export const b64F32 = (b64) => new Float32Array(b64Bytes(b64).buffer);
export const b64U16 = (b64) => new Uint16Array(b64Bytes(b64).buffer);

// value 0..255 sRGB -> linear 0..1
export const srgb2lin = (v) => {
  v /= 255;
  return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
};

// ---- camera path : keyframes {t, pos:[x,y,z], tgt:[x,y,z], fov} ; each key's 'ease' shapes the move that ARRIVES at it ----------------
const EASES = {
  lin: (x) => x,
  io: easeInOutCubic,
  io5: easeInOutQuint,
  out: easeOutCubic,
  out5: easeOutQuint,
  in: easeInCubic,
};
export function camAt(keys, t) {
  if (t <= keys[0].t) return { pos: keys[0].pos.slice(), tgt: keys[0].tgt.slice(), fov: keys[0].fov, roll: keys[0].roll || 0 };
  for (let i = 1; i < keys.length; i++) {
    const a = keys[i - 1], b = keys[i];
    if (t <= b.t) {
      const u = (EASES[b.ease || 'io'] || EASES.io)(clamp((t - a.t) / (b.t - a.t)));
      return {
        pos: [lerp(a.pos[0], b.pos[0], u), lerp(a.pos[1], b.pos[1], u), lerp(a.pos[2], b.pos[2], u)],
        tgt: [lerp(a.tgt[0], b.tgt[0], u), lerp(a.tgt[1], b.tgt[1], u), lerp(a.tgt[2], b.tgt[2], u)],
        fov: lerp(a.fov, b.fov, u),
        roll: lerp(a.roll || 0, b.roll || 0, u),
      };
    }
  }
  const k = keys[keys.length - 1];
  return { pos: k.pos.slice(), tgt: k.tgt.slice(), fov: k.fov, roll: k.roll || 0 };
}
