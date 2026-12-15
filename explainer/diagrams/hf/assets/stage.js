// boots one piece : fonts, world, the seek listener HyperFrames drives, and the timeline stub it expects.
import { createWorld } from './world.js';

export async function bootPiece({ id, width, height, duration, worldOpts = {}, build }) {
  window.__hf = window.__hf || {};
  window.__hf.buildReady = window.__hf.buildReady || {};
  let resolve;
  window.__hf.buildReady[id] = new Promise((r) => (resolve = r));
  await document.fonts.load('800 40px "Bricolage Grotesque"');
  const W = await createWorld({ width, height, ...worldOpts });
  document.getElementById('stage').appendChild(W.pipe.canvas);
  const piece = await build(W);          // { frame(t), beats : [...] }
  const st = { t: 0 };
  const tl = window.gsap.timeline({ paused: true });
  tl.to(st, { t: duration, duration, ease: 'none', onUpdate: () => piece.frame(st.t) });
  window.addEventListener('hf-seek', (e) => { if (typeof e.detail?.time === 'number') piece.frame(e.detail.time); });
  window.__timelines = window.__timelines || {};
  window.__timelines[id] = tl;
  window.__piece = { id, duration, width, height, fps: 30, beats: piece.beats || [] };
  window.__W = W;
  piece.frame(0);
  resolve(true);
  return W;
}
