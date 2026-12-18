// lines of sight of the slice row, exactly as the port produced them (export_hf_data.py), in the three.js frame.
// blender world (x right, y forward, z up)  ->  three (x, z, -y) ; 1 unit = 100 mm ; the lens sits at (0, 0, 19).
import row from './data/row_data.js';
import { srgb2lin } from './util.js';
import { THREE } from './core.js';

export const LENS = [row.origin_mm[0] / 100, row.origin_mm[2] / 100, -row.origin_mm[1] / 100];
export const FAR = 70; // where a free line of sight is let go (units)
export const FIRST_SLIP = row.first_slip; // 342
export const P0 = 328, P1 = 355; // the 28 pixels on the screen : 14 stone, 7 slips, 7 outside the post
export const SKY_RGB = [108, 196, 247]; // the stylised sky colour used for "sky shows through" tiles
export const SKY_LIN = new THREE.Color().setRGB(srgb2lin(SKY_RGB[0]), srgb2lin(SKY_RGB[1]), srgb2lin(SKY_RGB[2]));

const num = (v) => (v >= 0 ? v / 100 : null);
const lin = (c, boost = 1.12) => {
  if (!c || c[0] < 0) return null;
  const l = 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  const s = (v) => Math.min(255, Math.max(0, l + (v - l) * boost));
  return new THREE.Color().setRGB(srgb2lin(s(c[0])), srgb2lin(s(c[1])), srgb2lin(s(c[2])));
};

export function spec(p) {
  const d = row.dirs[p];
  const l2 = Math.hypot(d[0], d[1]);
  const dir = [d[0] / l2, 0, -d[1] / l2];
  const tIn = num(row.t_in[p]);
  return {
    p, dir, tIn, tOut: num(row.t_out[p]), tPort: num(row.t_port[p]), tPlain: num(row.t_plain[p]), tExact: num(row.t_stone_exact[p]),
    mesh: tIn !== null, hewnHit: row.alpha_hewn[p] === 1, plainHit: row.alpha_plain[p] === 1,
    colHewn: lin(row.col_hewn[p]), colPlain: lin(row.col_plain[p]),
  };
}
export const SPECS = {};
for (let p = 0; p < row.n_pix; p++) SPECS[p] = spec(p);   // every pixel of the row (the pieces use the 28 at the edge, plus a few across the face)
export const at = (sp, s, y = 0) => [LENS[0] + sp.dir[0] * s, LENS[1] + y, LENS[2] + sp.dir[2] * s];

// outcome of a pixel under each way of drawing
export function outcome(p, mode) {
  const sp = SPECS[p];
  if (mode === 'plain') return sp.mesh && sp.plainHit ? { kind: 'hit', E: sp.tIn, glass: true, col: sp.colPlain } : { kind: 'out', E: FAR, col: null };
  if (sp.hewnHit) return { kind: 'hit', E: sp.tPort, glass: false, col: sp.colHewn };
  if (sp.mesh) return { kind: 'slip', E: FAR, col: null };
  return { kind: 'out', E: FAR, col: null };
}
