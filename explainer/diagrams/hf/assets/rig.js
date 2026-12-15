// small rigging helpers shared by the pieces : orbit cameras, effect sizes that follow the camera distance, a heads-up row that rides in front of the camera
import { THREE } from './core.js';
import { clamp, lerp, smooth, easeInOutCubic, easeInOutQuint, easeOutCubic } from './util.js';
import { SPECS, SKY_LIN } from './beams.js';
import { plan } from './shows.js';

const EASES = { lin: (x) => x, io: easeInOutCubic, io5: easeInOutQuint, out: easeOutCubic, in: (x) => x * x * x };

// an orbit key : { t, az (deg, 0 = camera on +x, 90 = on +z), el (deg above the horizon), d, tgt:[x,y,z], fov, ease, up? }
export function orbitAt(keys, t) {
  let a = keys[0], b = keys[0], u = 0;
  if (t >= keys[keys.length - 1].t) { a = b = keys[keys.length - 1]; }
  else if (t > keys[0].t) {
    for (let i = 1; i < keys.length; i++) if (t <= keys[i].t) { a = keys[i - 1]; b = keys[i]; u = (EASES[b.ease || 'io'] || EASES.io)(clamp((t - a.t) / (b.t - a.t))); break; }
  }
  const L = (x, y) => lerp(x, y, u);
  const az = (L(a.az, b.az) * Math.PI) / 180, el = (L(a.el, b.el) * Math.PI) / 180;
  const d = Math.exp(L(Math.log(a.d), Math.log(b.d)));
  const tgt = [L(a.tgt[0], b.tgt[0]), L(a.tgt[1], b.tgt[1]), L(a.tgt[2], b.tgt[2])];
  const out = {
    pos: [tgt[0] + d * Math.cos(el) * Math.cos(az), tgt[1] + d * Math.sin(el), tgt[2] + d * Math.cos(el) * Math.sin(az)],
    tgt, fov: L(a.fov, b.fov), d, el: (el * 180) / Math.PI, az: (az * 180) / Math.PI,
  };
  const up = b.up || a.up;
  if (up) out.up = up;
  return out;
}

// sizes of lines, sparks and rings for a camera `d` units from what it looks at (measured on the stills : 0.34 / 0.42 at d = 3.1, 9 / 2.2 at d = 34)
export function fxScale(d) {
  const far = smooth(6, 30, d);
  return { widthScale: 0.11 * d * (1 + 1.6 * far), fx: 0.135 * d * (1 - 0.5 * far) };
}

// puts a screen (grid of tiles) in front of a camera : `frac` of the picture width wide, centred at (ndcX, ndcY)
export function hudPlace(h, cam, dist, ndcX, ndcY, frac) {
  h.root.visible = true;
  const aspect = cam.aspect;
  const halfH = Math.tan((cam.fov * Math.PI) / 360) * dist, halfW = halfH * aspect;
  const full = h.cols * h.pitch + 0.5 + 0.36;
  h.root.scale.setScalar((frac * 2 * halfW) / full);
  const fwd = new THREE.Vector3(0, 0, -1).applyQuaternion(cam.quaternion);
  const up = new THREE.Vector3(0, 1, 0).applyQuaternion(cam.quaternion);
  const rt = new THREE.Vector3(1, 0, 0).applyQuaternion(cam.quaternion);
  h.root.position.copy(cam.position).addScaledVector(fwd, dist).addScaledVector(up, ndcY * halfH).addScaledVector(rt, ndcX * halfW);
  h.root.quaternion.copy(cam.quaternion);
  h.root.updateMatrixWorld(true);
}

// every shot's tile : what it shows once its line has landed (stone colour, or sky) and when it flips
export function applyTiles(scr, shots, colorOf) {
  for (const s of shots) {
    if (s.tile === null || s.tile === undefined) continue;
    const pl = s.plan || (s.plan = plan(s));
    scr.setTile(s.tile, pl.tFlip, colorOf(s, pl));
  }
}
export const hewnColor = (s, pl) => (pl.o.kind === 'hit' ? SPECS[s.p].colHewn : SKY_LIN);
export const plainColor = (s, pl) => (pl.o.kind === 'hit' ? SPECS[s.p].colPlain : SKY_LIN);

// the camera of a view as a plain object (position + target + fov) for W.setCamera
export const camOf = (o) => ({ pos: o.pos, tgt: o.tgt, fov: o.fov, up: o.up });
