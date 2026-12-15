// The six animations of the 2D hero (three beats, each landscape 1920x1080 and vertical 1080x1920) : one config per page, so a page, the stills,
// the beat dump and the checks all use the same numbers.
import { makeBusted, makeFix, makePixels } from './scenes.js';

// vertical layouts : same shots, recomposed for a narrow frame (type stacked in rows, camera zoomed out so the same world fits, top 346 px kept for captions)
const VB = { portrait: true, cx0: -700, cx1: -420, cx2: -390, cy0: 100, cy1: 120, cy2: 125, z0: 0.75, z1: 1.3, z2: 1.4, ty: 1400, ts: 300, rs: 1.6, ps: 1.8, t0y: 500, t0s: 150,
  v: { x: -800, y: 60, z: 0.72 }, e: { x: -1130, y: 20, z: 1.0 } };
const VF = { portrait: true, zk: 0.62, ty: 1400, ts: 300, rs: 1.6, ty0: 600, ts0: 215 };
const VP = { portrait: true, p0: 339, n: 11, pitch: 90, yA: 690, yB: 950, ty: 1420, ts: 250, stripK: 1.15, stripY: 1330, stripX: 150, zEnd: 1.04, pan: 0, sunX: 0.8, sunY: 0.14 };

export const BEATS = {
  busted:          { id: 'hero2d-busted',          W: 1920, H: 1080, duration: 7.1, make: makeBusted, L: {} },
  busted_vertical: { id: 'hero2d-busted-vertical', W: 1080, H: 1920, duration: 7.1, make: makeBusted, L: VB },
  fix:             { id: 'hero2d-fix',             W: 1920, H: 1080, duration: 7.4, make: makeFix, L: {} },
  fix_vertical:    { id: 'hero2d-fix-vertical',    W: 1080, H: 1920, duration: 7.4, make: makeFix, L: VF },
  pixels:          { id: 'hero2d-pixels',          W: 1920, H: 1080, duration: 6.0, make: makePixels, L: {} },
  pixels_vertical: { id: 'hero2d-pixels-vertical', W: 1080, H: 1920, duration: 6.0, make: makePixels, L: VP },
};
