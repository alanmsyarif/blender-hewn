// text chips on top of the picture : positioned from a 3D point or fixed, popped in with a little overshoot
import { clamp, easeOutBack } from './util.js';

export function project(W, camera, wp) {
  camera.updateMatrixWorld(true);
  camera.matrixWorldInverse.copy(camera.matrixWorld).invert();
  const v = wp.clone().project(camera);
  return [(v.x * 0.5 + 0.5) * W.W, (1 - (v.y * 0.5 + 0.5)) * W.H];
}
// a : 0..1 visibility (eased with overshoot), x/y in picture pixels, anchor : the CSS translate of the chip
export function chip(id, { x, y, a = 1, anchor = '-50%,-50%' }) {
  const el = document.getElementById(id);
  if (!el) return;
  const k = clamp(a);
  el.style.opacity = k > 0 ? String(Math.min(1, k * 1.6)) : '0';
  el.style.left = x + 'px'; el.style.top = y + 'px';
  const s = 0.82 + 0.18 * easeOutBack(k, 2.2);
  el.style.transform = `translate(${anchor}) scale(${s.toFixed(4)})`;
}
export const hide = (...ids) => ids.forEach((id) => { const el = document.getElementById(id); if (el) el.style.opacity = '0'; });
// fade in at t0 (over dIn), out at t1 (over dOut)
export const win = (t, t0, t1, dIn = 0.25, dOut = 0.25) => clamp((t - t0) / dIn) * (1 - clamp((t - (t1 - dOut)) / dOut));
