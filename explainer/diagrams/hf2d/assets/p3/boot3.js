// shared start-up of the new-look pages : fonts, the stage (basalt ground, scene, fine static grain, vignette), the HyperFrames registration
import { register, readyPromise, rng } from '../kit.js';

// a fine, static grain : a seeded noise tile (soft light), laid over everything. Static on purpose : it costs almost nothing in the encoder.
function grainTile(size = 256, seed = 11) {
  const cv = document.createElement('canvas');
  cv.width = cv.height = size;
  const g = cv.getContext('2d'), im = g.createImageData(size, size), r = rng(seed);
  for (let i = 0; i < size * size; i++) {
    const v = 128 + (r() - 0.5) * 72 + (r() - 0.5) * 28;
    im.data[i * 4] = im.data[i * 4 + 1] = im.data[i * 4 + 2] = v; im.data[i * 4 + 3] = 255;
  }
  g.putImageData(im, 0, 0);
  return cv.toDataURL('image/png');
}

export const GROUND = 'radial-gradient(ellipse 78% 86% at 50% 42%, #1d1f23 0%, #181a1d 55%, #151618 100%)';

export async function boot3({ id, W, H, duration, make, L = {}, grain = 0.3, vignette = 0.36 }) {
  const resolve = readyPromise(id);
  await Promise.all([document.fonts.load('700 40px "Bricolage Grotesque"'), document.fonts.load('400 24px "JetBrains Mono"')]);
  const host = document.getElementById('stages');
  const div = document.createElement('div');
  div.style.cssText = `position:absolute;left:0;top:0;width:${W}px;height:${H}px;overflow:hidden;background:${GROUND};`;
  host.appendChild(div);
  const S = await make(div, W, H, L);
  if (grain > 0) {
    const d = document.createElement('div');
    d.style.cssText = `position:absolute;left:0;top:0;width:${W}px;height:${H}px;pointer-events:none;mix-blend-mode:soft-light;opacity:${grain};background-image:url(${grainTile()});background-size:256px 256px;`;
    div.appendChild(d);
  }
  const v = document.createElement('div');
  v.style.cssText = `position:absolute;left:0;top:0;width:${W}px;height:${H}px;pointer-events:none;background:radial-gradient(ellipse at 50% 46%, rgba(8,9,10,0) 54%, rgba(8,9,10,${vignette}) 100%);`;
  div.appendChild(v);
  const renderAt = (t) => { S.frame(Math.max(0, Math.min(duration, t))); };
  register(id, duration, renderAt);
  renderAt(0);
  window.__S = S; window.__renderAt = renderAt;
  resolve(true);
  return S;
}
