// the hero slice : a wide beach teaser, the post is sliced at eye height, the camera dives to the edge and plays the row of lines on the real carved ring.
// One choreography for the landscape and the portrait edit : the layout object supplies the camera orbits and where the text chips sit.
import { THREE } from './core.js';
import { buildScreen } from './props.js';
import { SPECS, SKY_LIN } from './beams.js';
import { evalShots, plan } from './shows.js';
import { clamp, lerp, smooth, easeOutCubic, easeOutBack, easeInOutCubic, easeInCubic, hash2 } from './util.js';
import { buildSlicer } from './slicer.js';
import { orbitAt, fxScale, hudPlace, applyTiles, hewnColor, camOf } from './rig.js';
import { chip, project, hide, win } from './ui.js';
import { KIND } from './fx.js';
import { R, RING_N, RING_R, RING_THETA } from './post.js';

// the timeline (seconds)
export const T = { s1End: 3.3, sheet0: 4.3, sheet1: 5.15, lift0: 5.2, lift1: 6.45, clip0: 6.2, clip1: 7.2, top: 7.6, s3: 9.85, s4: 14.0, end: 17.0 };
const BASALT = { cut: new THREE.Color('#1b1d21'), hi: new THREE.Color('#2d3138') };
const SKYCAP = { cut: new THREE.Color('#1f4768'), hi: new THREE.Color('#3a78a8') };
const PX = Array.from({ length: 21 }, (_, i) => 335 + i);          // 7 that stop on stone, 7 that slip past, 7 beyond the post
const tfWide = (i) => 0.8 + i * 0.2;                                // the wide shot only shows the seven that land (a line that grazes the edge cannot be told from one that crosses the post, seen from the side)
const tfSlice = (i) => T.s3 + (i < 7 ? i * 0.15 : i < 14 ? 1.35 + (i - 7) * 0.27 : 3.1 + (i - 14) * 0.09);

export async function buildHero(W, L) {
  const scrA = buildScreen(21, 1, 0.3), hud = buildScreen(21, 1, 0.3);
  W.scene.add(scrA.root, hud.root);
  scrA.root.visible = false; hud.root.visible = false;
  scrA.root.traverse((o) => { if (o.isMesh) o.castShadow = true; });
  hud.root.traverse((o) => { o.castShadow = false; o.receiveShadow = false; });
  W.screen.root.visible = false; W.monitor.setVisible(false); W.glass.mesh.visible = false;
  const slicer = buildSlicer(); W.scene.add(slicer.group);
  // a veil between the world and the tile row (the row sits nearer the camera than anything in the world), used to calm the picture for the payoff
  const dim = new THREE.Mesh(new THREE.PlaneGeometry(80, 80), new THREE.MeshBasicMaterial({ color: 0x0c0d0f, transparent: true, opacity: 0, depthWrite: false }));
  dim.renderOrder = 4; dim.visible = false; dim.frustumCulled = false; W.scene.add(dim);

  const shotsW = PX.slice(0, 7).map((p, i) => ({ p, mode: 'hewn', tf: tfWide(i), tile: i, cfg: { hold: 0.7 } }));
  const shotsS = PX.map((p, i) => ({ p, mode: 'hewn', tf: tfSlice(i), tile: i, cfg: { hold: 1.6, holdSlip: 2.0, orbArc: 0.05, orbSide: 0.1, orbLift: 0.0 } }));
  applyTiles(scrA, shotsW, hewnColor);
  applyTiles(hud, shotsS, hewnColor);

  // the bracket screen sits on the camera (turned toward where the first shot is filmed from)
  const V0 = orbitAt(L.keys, 0).pos;
  W.mountScreen(L.screenScale, 0, 0, scrA, [V0[0], 0, V0[2]]);
  shotsW.forEach((s, i) => { s.tileWorld = scrA.worldTile(i).toArray(); });
  const halfA = ((scrA.rows * scrA.pitch + 0.5 + 0.36) / 2);
  const youWorld = W.cam.rig.localToWorld(new THREE.Vector3(0.0, -0.4, -4.4));
  const viewWorld = scrA.root.localToWorld(new THREE.Vector3(0, halfA + 0.15, 0));
  const sliceWorld = new THREE.Vector3(R + 0.9, 0.1, 0.4);

  // ---------------------------------------------------------------- beats (frames of every tap, whoosh and pixel for the sound edit)
  const fps = 30;
  const beats = [];
  for (const [scene, shots] of [['wide', shotsW], ['slice', shotsS]]) {
    for (const s of shots) {
      const pl = s.plan || (s.plan = plan(s));
      const hit = pl.o.kind === 'hit';
      beats.push({ type: hit ? 'tap' : 'whoosh', scene, frame: Math.round(pl.tLand * fps), t: +pl.tLand.toFixed(3), pixel: s.p, outcome: hit ? 'stone' : pl.o.kind === 'slip' ? 'slipped past the stone' : 'beyond the post' });
      beats.push({ type: 'pixel', scene, frame: Math.round(pl.tFlip * fps), t: +pl.tFlip.toFixed(3), pixel: s.p, colour: hit ? 'stone' : 'sky' });
    }
  }
  const mark = (type, t, note) => beats.push({ type, frame: Math.round(t * fps), t, note });
  mark('cut', T.sheet0, 'the cutting plane spreads out from the post');
  mark('lift', T.lift0, 'the top half lifts away');
  mark('dive', T.top, 'camera drops to the edge');
  mark('payoff', T.s4, 'the row of pixels grows, the seven that turned sky are marked');
  beats.sort((a, b) => a.frame - b.frame);

  const liftOf = (t) => {
    const a = clamp((t - T.lift0) / 0.3), b = clamp((t - T.lift0 - 0.12) / (T.lift1 - T.lift0 - 0.12));
    const y = 0.55 * easeOutCubic(a) + 25.5 * easeInCubic(b);
    return { y, x: -9 * easeInCubic(b), rz: -0.45 * easeInCubic(b) };
  };

  function frame(t) {
    W.ribbons.reset(); W.particles.reset();
    const co = orbitAt(L.keys, t);
    W.setCamera(camOf(co));
    W.camera.updateMatrixWorld(true);
    const fxs = fxScale(co.d);

    // ---- the world's state at this moment
    const wide = t < T.s1End + 0.3;
    W.cam.root.visible = t < T.top + 0.3;
    scrA.root.visible = t < T.s1End + 0.4;
    W.cam.setGlow(0.3);
    // the post : whole, then two halves (the top lifts and flies away), then a thin slab for the close view
    let lift = null;
    if (t < T.lift0) { W.post.mode('whole'); W.post.setClip(null); }
    else {
      lift = liftOf(t);
      if (t > T.lift1 + 0.25) { W.post.mode('lower'); }
      else { W.post.mode('halves', lift.y); W.post.parts.upper.position.x = lift.x; W.post.parts.upper.rotation.z = lift.rz; }
      W.post.setClip(t < T.clip0 ? null : lerp(-6.0, -0.42, easeInOutCubic((t - T.clip0) / (T.clip1 - T.clip0))));
    }
    const tint = smooth(T.clip1, T.top + 0.8, t);
    W.post.capMat.userData.U.uCut.value.lerpColors(BASALT.cut, SKYCAP.cut, tint);
    W.post.capMat.userData.U.uCutHi.value.lerpColors(BASALT.hi, SKYCAP.hi, tint);

    // ---- the slicing sheet and the lit ring
    const su = easeOutCubic(clamp((t - T.sheet0) / (T.sheet1 - T.sheet0)));
    const sFade = t < T.sheet1 + 0.05 ? 1 : 1 - smooth(T.sheet1 + 0.05, T.lift1, t);
    const ringGlow = smooth(T.sheet0 + 0.1, T.sheet0 + 0.25, t) * (1 - smooth(T.lift0 + 0.2, T.lift1 + 0.3, t)) * (0.85 + 0.15 * Math.sin(t * 14));
    slicer.set({ u: su, fade: sFade, glow: ringGlow, t });
    if (t > T.lift0 && t < T.lift1 + 0.4) {            // a little shower of light along the cut as the top lets go
      const k = t - T.lift0;
      for (let i = 0; i < 46; i++) {
        const idx = Math.floor(hash2(i, 3, 7) * RING_N), th = RING_THETA(idx), r = RING_R[idx];
        const life = 0.5 + 0.5 * hash2(i, 4, 7), kk = k - hash2(i, 5, 7) * 0.25;
        if (kk < 0 || kk > life) continue;
        const u = kk / life;
        W.particles.add(KIND.glint, [(r + 0.15 * u) * Math.cos(th), 0.05 + 0.6 * u * (0.4 + hash2(i, 6, 7)), -(r + 0.15 * u) * Math.sin(th)], (0.07 + 0.07 * hash2(i, 8, 7)) * (co.d / 12), [0.55, 0.95, 1.0], 1 - u);
      }
    }

    // ---- the lines of sight
    if (t < T.s1End + 0.4) {
      evalShots(shotsW, t, W, { widthScale: fxs.widthScale, lineAlpha: 1.0, cometAlpha: 1.0, fx: fxs.fx, orbScale: Math.max(1, co.d / 11), sparkN: 5, dustN: 2 });
      scrA.update(t, 0.5);
    }
    let hudOn = false;
    if (t > T.s3 - 0.4 && t < T.end + 1) {
      hudOn = true;
      const popIn = easeOutBack(clamp((t - (T.s3 - 0.35)) / 0.45), 1.9);
      const u4 = easeInOutCubic(clamp((t - T.s4) / 1.15));
      hudPlace(hud, W.camera, 1.0, 0, lerp(L.hud.y0, L.hud.y1, u4), lerp(L.hud.f0, L.hud.f1, u4) * Math.max(popIn, 0.001));
      const hs = hud.root.scale.x;
      shotsS.forEach((s, i) => { s.tileWorld = hud.worldTile(i).toArray(); });
      evalShots(shotsS, t, W, { widthScale: fxs.widthScale, lineAlpha: 1.4, cometAlpha: 1.2, fx: fxs.fx, orbScale: 0.22, sparkN: 3, dustN: 1, glintN: 1, rings: 0.6, glows: 0.4, bead: 0.34 * fxs.fx, tileFx: Math.max(hs, 0.02) * 0.35 });
      const dimK = 0.55 * smooth(T.s4 - 0.1, T.s4 + 0.9, t);
      dim.visible = dimK > 0.002; dim.material.opacity = dimK;
      const fwd = new THREE.Vector3(0, 0, -1).applyQuaternion(W.camera.quaternion);
      dim.position.copy(W.camera.position).addScaledVector(fwd, 1.5); dim.quaternion.copy(W.camera.quaternion);
      // the seven that slipped : lifted and glowing once the payoff starts
      const k = smooth(T.s4 - 0.1, T.s4 + 0.7, t);
      for (let i = 0; i < 21; i++) { const diff = i >= 7 && i < 14; hud.setFx(i, diff ? 0.32 * k : 0, diff ? k : 0); }
      hud.setHighlight(7, 13, 0, smooth(T.s4 + 0.1, T.s4 + 0.8, t));
      hud.update(t, 0.5);
    }
    hud.root.visible = hudOn; if (!hudOn) dim.visible = false;
    W.commitFx();

    // ---- text
    const sc = (wp) => project(W, W.camera, wp);
    { const [x, y] = sc(youWorld); chip('chipYou', { x: x - 6, y, a: win(t, 0.3, 2.1), anchor: '-100%,-50%' }); }
    { const [x, y] = sc(viewWorld); chip('chipView', { x, y: y - 12, a: win(t, 1.0, 3.4), anchor: '-50%,-100%' }); }
    { const [x, y] = sc(sliceWorld); chip('chipSlice', { x: x + 24, y, a: win(t, T.sheet0 + 0.1, T.lift0 + 1.0), anchor: '0%,-50%' }); }
    chip('chipSky', { x: W.W * L.sky.x, y: W.H * L.sky.y, a: win(t, T.s4 + 0.85, T.end + 2, 0.35, 0.1), anchor: '-50%,-50%' });
    W.render(t);
  }
  return { frame, beats };
}
