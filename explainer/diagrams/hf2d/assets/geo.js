// The slice of the post at the limb, seen from above, as the port computed it. Nothing here is drawn by hand :
//   * the lines of sight, where each meets the smooth mesh (t_in, t_out) and the port's hit (t_port) come from row_data.js
//     (export_hf_data.py, which calls explainer/hewn_ray.py on the real height map of rustic_stone_wall_02),
//   * the carved outline is the real ring (radius = R - (1 - height) * Depth, 8192 samples) from ring_data.js.
// Frame : the picture is the plan view seen from below (a reflection), turned so that the line of sight of the hero pixel runs level to
// the right : x along the line, y DOWN (SVG), the smooth outline's top at (0, 0), sky above, stone below.  1 mm = PX world px.
import row from './data/row_data.js';
import ring from './data/ring_data.js';
import { b64F32, b64Bytes } from './kit.js';

export const PX = 10;                      // world px per mm
export const R = row.radius_mm;            // 240 mm
export const DEPTH = row.depth_mm;         // 54 mm
export const RW = R * PX, DW = DEPTH * PX;
export const HERO = 345;                   // the pixel whose line of sight Ray travels (slips in Hewn, stopped by the smooth skin in ordinary)
export const FIRST_SLIP = row.first_slip;  // 342
export { row };

const dpl = (p) => { const d = row.dirs[p]; const l = Math.hypot(d[0], d[1]); return [d[0] / l, d[1] / l]; };
const ex = dpl(HERO), ey = [ex[1], -ex[0]];
const lens = [row.origin_mm[0], row.origin_mm[1]];
export const toW = (P) => [(P[0] * ex[0] + P[1] * ex[1]) * PX, -((P[0] * ey[0] + P[1] * ey[1]) - R) * PX];

// the smooth outline (the mesh) and the bottom of the carved layer, y down, at world x
export const domeY = (x) => RW - Math.sqrt(Math.max(0, RW * RW - x * x));
export const coreY = (x) => RW - Math.sqrt(Math.max(0, (RW - DW) * (RW - DW) - x * x));

// ---- the real outline -----------------------------------------------------------------------------------------------------------------
const n = ring.n;
const rr = b64F32(ring.r_f32);             // mm
const cu = b64Bytes(ring.col_u8);          // sRGB albedo along the ring
const thetaTop = (((Math.atan2(ey[1], ey[0]) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI));
const iTop = Math.round((thetaTop - ring.theta0) / ring.dtheta);

// samples within |x| <= xr (world px) of the top, in order of the angle : [{x, y, col:[r,g,b], depth_mm}]
export function contour(xr = 2200) {
  const half = Math.ceil((xr / PX / R) / ring.dtheta) + 4;
  const out = [];
  for (let k = -half; k <= half; k++) {
    const i = (((iTop + k) % n) + n) % n;
    const th = ring.theta0 + i * ring.dtheta;
    const r = rr[i];
    const P = [r * Math.cos(th), r * Math.sin(th)];
    const w = toW(P);
    const Pm = [R * Math.cos(th), R * Math.sin(th)];
    const wm = toW(Pm);
    out.push({ x: w[0], y: w[1], col: [cu[i * 3], cu[i * 3 + 1], cu[i * 3 + 2]], depth: (R - r), ym: wm[1] });
  }
  // the outline is smoothed over about one millimetre (a [1 4 6 4 1] kernel, twice) so that a bold line is not hairy ; peaks move by < 1 px
  for (let pass = 0; pass < 2; pass++) {
    const xs = out.map((s) => s.x), ys = out.map((s) => s.y), K = [1, 4, 6, 4, 1];
    for (let i = 2; i < out.length - 2; i++) {
      let ax = 0, ay = 0;
      for (let k = -2; k <= 2; k++) { ax += xs[i + k] * K[k + 2]; ay += ys[i + k] * K[k + 2]; }
      out[i].x = ax / 16; out[i].y = ay / 16;
    }
  }
  return out;
}

// stones : the outline cut at its valleys (a valley = a local deepest point, at least 'prom' mm deeper than both neighbours within 'span' samples)
export function stones(c, prom = 4, span = 36) {
  const d = c.map((s) => s.depth);
  const sm = d.map((_, i) => { let a = 0, m = 0; for (let k = -2; k <= 2; k++) { const j = i + k; if (j >= 0 && j < d.length) { a += d[j]; m++; } } return a / m; });
  const valleys = [0];
  for (let i = span; i < d.length - span; i++) {
    let isMax = true, lo1 = Infinity, lo2 = Infinity;
    for (let k = -span; k <= span; k++) if (sm[i + k] > sm[i]) { isMax = false; break; }
    if (!isMax) continue;
    for (let k = -span; k < 0; k++) lo1 = Math.min(lo1, sm[i + k]);
    for (let k = 1; k <= span; k++) lo2 = Math.min(lo2, sm[i + k]);
    if (sm[i] - Math.max(lo1, lo2) >= prom && i - valleys[valleys.length - 1] > 10) valleys.push(i);
  }
  valleys.push(d.length - 1);
  const out = [];
  for (let k = 0; k < valleys.length - 1; k++) {
    const i0 = valleys[k], i1 = valleys[k + 1];
    let lum = 0, cnt = 0, top = Infinity, topI = i0;
    for (let i = i0; i <= i1; i++) {
      const c3 = c[i].col; lum += 0.2126 * c3[0] + 0.7152 * c3[1] + 0.0722 * c3[2]; cnt++;
      if (c[i].y < top) { top = c[i].y; topI = i; }
    }
    out.push({ i0, i1, lum: lum / cnt, topI, topY: top });
  }
  return out;
}

// ---- one pixel's line of sight --------------------------------------------------------------------------------------------------------
export function pix(p) {
  const d = dpl(p);
  const at = (t) => toW([lens[0] + d[0] * t, lens[1] + d[1] * t]);
  const mesh = row.t_in[p] >= 0;
  const hit = row.t_port[p] >= 0;
  return {
    p, mesh, hewnHit: row.alpha_hewn[p] === 1, plainHit: row.alpha_plain[p] === 1,
    tIn: row.t_in[p], tOut: row.t_out[p], tPort: row.t_port[p], tPlain: row.t_plain[p],
    in: mesh ? at(row.t_in[p]) : null, out: mesh ? at(row.t_out[p]) : null, hit: hit ? at(row.t_port[p]) : null,
    at, back: (len) => at((mesh ? row.t_in[p] : 1800) - len),
    colHewn: row.col_hewn[p][0] >= 0 ? row.col_hewn[p] : null, colPlain: row.col_plain[p][0] >= 0 ? row.col_plain[p] : null,
  };
}
export const hero = pix(HERO);
export const SKY_TILE = [76, 201, 240];   // the cyan the changed pixels turn
