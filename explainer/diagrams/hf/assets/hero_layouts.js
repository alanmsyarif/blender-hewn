// where the cameras and the text go, for each shape of picture
export const LAND = {
  screenScale: 1.3,                   // "Your view" is 1.4x the first still's
  keys: [
    { t: 0.0, az: 22.3, el: -9.8, d: 29.4, tgt: [0.2, 3.4, 10], fov: 46 },
    { t: 3.2, az: 20.5, el: -9.5, d: 29.0, tgt: [0.2, 3.4, 10], fov: 45, ease: 'io' },
    { t: 4.3, az: 47.0, el: 4.0, d: 12.8, tgt: [0, 0.5, 0], fov: 40, ease: 'io5' },
    { t: 5.2, az: 49.0, el: 6.0, d: 12.4, tgt: [0, 0.4, 0], fov: 40, ease: 'io' },
    { t: 6.45, az: 56.0, el: 36.0, d: 12.0, tgt: [0, -0.2, 0], fov: 40, ease: 'io' },
    { t: 7.6, az: 0.0, el: 88.0, d: 45.0, tgt: [2.0, -0.2, 8.5], fov: 30, ease: 'io5' },
    { t: 9.8, az: 0.0, el: 72.0, d: 2.5, tgt: [2.15, -0.2, 0.3], fov: 30, ease: 'io' },
    { t: 14.0, az: 0.0, el: 70.0, d: 2.1, tgt: [2.15, -0.2, 0.15], fov: 30, ease: 'io' },
    { t: 17.0, az: 0.0, el: 70.0, d: 2.0, tgt: [2.15, -0.2, 0.1], fov: 30, ease: 'io' },
  ],
  hud: { y0: -0.74, y1: -0.2, f0: 0.62, f1: 0.9 },   // the tile row : picture-space height and width fraction (start, payoff)
  sky: { x: 0.5, y: 0.37 },                          // "Sky shows through" (fraction of the picture)
};
