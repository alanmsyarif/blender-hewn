// shared start-up of the 2D pages : fonts, the stage(s), the HyperFrames registration. A stage = one scene drawn into its own <svg>.
import { register, readyPromise } from './kit.js';
import { addGrain } from './world.js';

export async function boot({ id, W, H, duration, stages }) {
  const resolve = readyPromise(id);
  await document.fonts.load('800 40px "Bricolage Grotesque"');
  const host = document.getElementById('stages');
  const built = stages.map((st) => {
    const div = document.createElement('div');
    div.style.cssText = `position:absolute;left:0;top:0;width:${W}px;height:${H}px;overflow:hidden;`;
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('width', W); svg.setAttribute('height', H); svg.setAttribute('viewBox', `0 0 ${W} ${H}`);
    svg.style.cssText = 'position:absolute;left:0;top:0;';
    div.appendChild(svg); host.appendChild(div);
    const S = st.make(svg, W, H, st.L || {});
    const grain = addGrain(div, W, H, st.grain || {});
    return { div, S, grain, st };
  });
  const renderAt = (t) => {
    for (const b of built) {
      const lt = b.st.local(t);
      b.div.style.display = lt == null ? 'none' : '';
      if (lt != null) { b.S.frame(lt); b.grain(lt); }
    }
  };
  register(id, duration, renderAt);
  renderAt(0);
  window.__built = built; window.__renderAt = renderAt;
  resolve(true);
  return built;
}
