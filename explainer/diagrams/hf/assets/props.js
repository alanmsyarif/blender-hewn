// the viewer's stand-in (a chunky camera on a tripod) and its floating pixel screen.
import { THREE } from './core.js';
import { clamp, easeOutCubic, easeOutBack, smooth } from './util.js';
import { GROUND_Y } from './env.js';

export const IRON = '#a83e1a', IRON_HI = '#ea855d', CHALK = '#f2f3f5', BASALT = '#1d1f23', BASALT_HI = '#2b2e34';

function roundedRect(w, h, r) {
  const s = new THREE.Shape();
  const x = -w / 2, y = -h / 2;
  s.moveTo(x + r, y);
  s.lineTo(x + w - r, y); s.absarc(x + w - r, y + r, r, -Math.PI / 2, 0, false);
  s.lineTo(x + w, y + h - r); s.absarc(x + w - r, y + h - r, r, 0, Math.PI / 2, false);
  s.lineTo(x + r, y + h); s.absarc(x + r, y + h - r, r, Math.PI / 2, Math.PI, false);
  s.lineTo(x, y + r); s.absarc(x + r, y + r, r, Math.PI, Math.PI * 1.5, false);
  return s;
}
// a toy-like rounded box : footprint w x h (xy), depth d (z), all edges bevelled by b ; centred on the origin
export function roundedBox(w, h, d, r, b = r * 0.5, seg = 3) {
  const g = new THREE.ExtrudeGeometry(roundedRect(w - 2 * b, h - 2 * b, Math.max(r - b, 0.01)), {
    depth: d - 2 * b, bevelEnabled: true, bevelThickness: b, bevelSize: b, bevelSegments: seg, curveSegments: 6,
  });
  g.translate(0, 0, -(d - 2 * b) / 2);
  return g;
}

const std = (color, rough = 0.55, extra = {}) => new THREE.MeshStandardMaterial({ color, roughness: rough, metalness: 0.0, ...extra });

export const ARM = { x: 0.1, z: -2.6, base: 1.2, top: 4.6 }; // the screen's bracket (rig-local)
// ---- the camera on its tripod. Model faces +z ; the lens front is the origin ; the legs reach the ground. ----------------------------------------------
export function buildTripodCamera() {
  const root = new THREE.Group();
  const rig = new THREE.Group(); // lensFront at the origin of this group
  root.add(rig);
  const body = std(IRON, 0.5), dark = std(BASALT_HI, 0.5), chalk = std(CHALK, 0.45);
  const add = (geo, mat, x, y, z, rx = 0, ry = 0, rz = 0) => {
    const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.rotation.set(rx, ry, rz); m.castShadow = true; m.receiveShadow = true; rig.add(m); return m;
  };
  // body
  add(roundedBox(2.9, 2.0, 2.3, 0.5, 0.26), body, 0, 0.12, -2.35);
  // lens barrel (z from -1.3 to 0) + front ring
  const barrel = new THREE.CylinderGeometry(0.78, 0.9, 1.35, 28); barrel.rotateX(Math.PI / 2);
  add(barrel, dark, 0, 0, -0.62);
  const ringG = new THREE.TorusGeometry(0.86, 0.13, 10, 32);
  add(ringG, chalk, 0, 0, -0.02);
  const glassG = new THREE.CircleGeometry(0.7, 28);
  const glass = new THREE.MeshStandardMaterial({ color: 0x0b1c36, roughness: 0.12, metalness: 0.0, emissive: new THREE.Color('#ff7a2e'), emissiveIntensity: 0.0 });
  const lens = add(glassG, glass, 0, 0, 0.04);
  // a little highlight on the glass (stays on, reads as a glossy lens)
  const hi = new THREE.Mesh(new THREE.CircleGeometry(0.15, 14), new THREE.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.8 }));
  hi.position.set(-0.28, 0.3, 0.06); rig.add(hi);
  // viewfinder bump, flash bar, button
  add(roundedBox(1.0, 0.62, 1.0, 0.22, 0.14), dark, -0.7, 1.35, -2.6);
  add(roundedBox(0.95, 0.4, 0.6, 0.14, 0.09), chalk, 0.75, 1.3, -1.65);
  const btn = new THREE.CylinderGeometry(0.2, 0.2, 0.2, 14);
  add(btn, chalk, 1.0, 1.2, -3.1);
  // strap lugs
  add(new THREE.SphereGeometry(0.17, 10, 8), dark, 1.5, 0.35, -1.6);
  add(new THREE.SphereGeometry(0.17, 10, 8), dark, -1.5, 0.35, -1.6);
  // tripod head + legs
  const headY = -1.3, headZ = -2.4;
  add(new THREE.CylinderGeometry(0.55, 0.7, 0.32, 20), dark, 0, headY, headZ);
  const legMat = std('#2b2e34', 0.6), footMat = std(IRON, 0.6);
  const baseY = GROUND_Y; // world ground ; the rig's world y is 0 at the lens, so the rig is built in world-y terms
  const spread = 3.3;
  for (let k = 0; k < 3; k++) {
    const a = (k / 3) * Math.PI * 2 + Math.PI / 2;
    const fx = Math.cos(a) * spread, fz = headZ + Math.sin(a) * spread;
    const top = new THREE.Vector3(Math.cos(a) * 0.35, headY - 0.1, headZ + Math.sin(a) * 0.35);
    const bot = new THREE.Vector3(fx, baseY + 0.12, fz);
    const dir = new THREE.Vector3().subVectors(bot, top);
    const len = dir.length();
    const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.11, len, 10), legMat);
    leg.position.copy(top).addScaledVector(dir, 0.5);
    leg.quaternion.setFromUnitVectors(new THREE.Vector3(0, -1, 0), dir.clone().normalize());
    leg.castShadow = true; leg.receiveShadow = true; rig.add(leg);
    const foot = new THREE.Mesh(new THREE.SphereGeometry(0.2, 10, 8), footMat); foot.position.copy(bot); foot.scale.set(1, 0.7, 1);
    foot.castShadow = true; rig.add(foot);
  }
  // the bracket that carries the camera's picture : a base plate on the body, a stem, a ball joint
  const arm = new THREE.Group(); rig.add(arm);
  const stemH = ARM.top - ARM.base;
  const mkm = (geo, mat, x, y, z) => { const m = new THREE.Mesh(geo, mat); m.position.set(x, y, z); m.castShadow = true; m.receiveShadow = true; arm.add(m); return m; };
  mkm(roundedBox(0.95, 0.2, 0.95, 0.12, 0.07), dark, ARM.x, ARM.base, ARM.z);
  mkm(roundedBox(0.34, stemH, 0.34, 0.1, 0.06), chalk, ARM.x, (ARM.base + ARM.top) / 2, ARM.z);
  mkm(new THREE.SphereGeometry(0.3, 14, 10), body, ARM.x, ARM.top, ARM.z);
  mkm(roundedBox(1.5, 0.22, 0.5, 0.1, 0.06), dark, ARM.x, ARM.top + 0.18, ARM.z + 0.05);
  return { root, rig, arm, lensMat: glass, setGlow: (v) => { glass.emissiveIntensity = v; } };
}

// ---- the screen : a basalt panel in an iron-oxide frame with a grid of chunky tiles ---------------------------------------------------------------
export function buildScreen(cols, rows, pitch = 0.3) {
  const root = new THREE.Group();
  const pw = cols * pitch + 0.5, ph = rows * pitch + 0.5;
  const rim = new THREE.Mesh(roundedBox(pw + 0.36, ph + 0.36, 0.34, 0.26, 0.12), std(IRON, 0.5)); rim.position.z = -0.17; rim.castShadow = true; rim.receiveShadow = true;
  const panel = new THREE.Mesh(roundedBox(pw, ph, 0.26, 0.18, 0.08), std(BASALT, 0.7)); panel.position.z = -0.0; panel.castShadow = true; panel.receiveShadow = true;
  root.add(rim, panel);
  const ts = pitch * 0.84;
  const tileGeo = new THREE.ExtrudeGeometry(roundedRect(ts - 0.07, ts - 0.07, 0.06), { depth: 0.07, bevelEnabled: true, bevelThickness: 0.035, bevelSize: 0.035, bevelSegments: 2, curveSegments: 4 });
  tileGeo.translate(0, 0, 0.02);
  const mat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.38, metalness: 0.0 });
  const N = cols * rows;
  const tiles = new THREE.InstancedMesh(tileGeo, mat, N);
  tiles.castShadow = true; tiles.receiveShadow = true; tiles.frustumCulled = false;
  const c0 = new THREE.Color(BASALT_HI);
  for (let i = 0; i < N; i++) tiles.setColorAt(i, c0);
  root.add(tiles);
  const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), s = new THREE.Vector3(), p = new THREE.Vector3();
  const state = new Array(N).fill(null).map(() => ({ t0: Infinity, col: new THREE.Color(BASALT_HI), from: new THREE.Color(BASALT_HI) }));
  const extra = new Array(N).fill(null).map(() => ({ lift: 0, glow: 0 }));
  const tc = new THREE.Color();
  const tilePos = (k) => {
    const c = k % cols, r = Math.floor(k / cols);
    return new THREE.Vector3((c - (cols - 1) / 2) * pitch, ((rows - 1) / 2 - r) * pitch, 0.1);
  };
  // call per frame. flipDur : seconds of the pop. rowOn : optional [bool per row]
  const white = new THREE.Color(1, 1, 1), tmpc = new THREE.Color();
  function update(t, flipDur = 0.5, rowOn = null) {
    for (let k = 0; k < N; k++) {
      const st = state[k];
      const u = (t - st.t0) / flipDur;
      const base = tilePos(k);
      let sc = 1, tilt = 0, lift = 0, flash = 0;
      let col = st.from;
      if (u >= 0) {
        const f = clamp(u);
        const bump = Math.sin(Math.min(f / 0.7, 1) * Math.PI) * Math.exp(-2.2 * f);
        sc = 1 + 0.55 * bump + 0.07 * Math.sin(f * 16) * (1 - f) * (1 - f);
        lift = 0.55 * bump;
        tilt = 0.5 * Math.sin(f * 11) * (1 - f) * (1 - f);
        flash = Math.max(0, 1 - f / 0.42);
        col = f > 0.12 ? st.col : st.from;
      }
      const ex = extra[k];
      sc *= 1 + 0.07 * ex.glow;
      if (rowOn && !rowOn[Math.floor(k / cols)]) sc = 0.0001;
      e.set(tilt * 0.6, tilt, 0);
      q.setFromEuler(e);
      s.set(sc, sc, sc);
      p.set(base.x, base.y, base.z + lift + ex.lift);
      m4.compose(p, q, s);
      tiles.setMatrixAt(k, m4);
      if (flash > 0) tmpc.copy(col).lerp(white, 0.65 * flash); else tmpc.copy(col);
      if (ex.glow > 0) { tmpc.multiplyScalar(1 + 1.5 * ex.glow); tmpc.lerp(white, 0.1 * ex.glow); }
      tiles.setColorAt(k, tmpc);
    }
    tiles.instanceMatrix.needsUpdate = true;
    tiles.instanceColor.needsUpdate = true;
  }
  // a glowing underline beneath a run of tiles in one row (cols c0..c1 inclusive) : points out the pixels that differ
  const hlMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(0.12, 0.85, 1.25), transparent: true, opacity: 1, toneMapped: false });
  const hl = new THREE.Mesh(roundedBox(1, 1, 1, 0.3, 0.12), hlMat);
  hl.visible = false; hl.castShadow = false; root.add(hl);
  function setHighlight(c0, c1, row, amt = 1) {
    if (amt <= 0) { hl.visible = false; return; }
    const x0 = (c0 - (cols - 1) / 2 - 0.5) * pitch + 0.02, x1 = (c1 - (cols - 1) / 2 + 0.5) * pitch - 0.02;
    hl.visible = true; hl.scale.set((x1 - x0) * amt, 0.075, 0.075);
    hl.position.set((x0 + x1) / 2, ((rows - 1) / 2 - row) * pitch - pitch * 0.5 - 0.06, 0.12);
    hlMat.opacity = 0.35 + 0.65 * amt;
  }
  return {
    root, tiles, cols, rows, pitch, tilePos, state, update, setHighlight,
    // a tile that stays lifted toward the viewer and glows (the pixels that differ)
    setFx(k, lift = 0, glow = 0) { extra[k].lift = lift; extra[k].glow = glow; },
    // lets a piece set what a tile shows and when it flips (linear colour)
    setTile(k, t0, color, from) { state[k].t0 = t0; state[k].col.copy(color); if (from) state[k].from.copy(from); },
    worldTile(k) { return tilePos(k).applyMatrix4(root.matrixWorld); },
  };
}


// ---- a director's monitor : the camera's picture on a stand, tied to the camera by a cable ---------------------------------------------------------
export function buildMonitorStand() {
  const g = new THREE.Group();
  const dark = std(BASALT_HI, 0.55), chalk = std(CHALK, 0.45), body = std(IRON, 0.5), cableMat = std('#23262b', 0.55);
  const add = (geo, mat) => { const m = new THREE.Mesh(geo, mat); m.castShadow = true; m.receiveShadow = true; g.add(m); return m; };
  const base = add(new THREE.CylinderGeometry(1.2, 1.4, 0.24, 28), dark);
  const pole = add(new THREE.CylinderGeometry(0.15, 0.19, 1, 12), chalk);
  const joint = add(new THREE.SphereGeometry(0.3, 14, 10), body);
  const cableHolder = new THREE.Group(); g.add(cableHolder);
  let cableKey = '';
  const v = new THREE.Vector3();
  // screenRoot : the screen's group (world transform up to date) ; half : half the panel height in world units ; from : the camera's connector (world)
  function place(screenRoot, half, from, groundY) {
    screenRoot.getWorldPosition(v);
    const P = v.clone();
    const yb = P.y - half;
    base.position.set(P.x, groundY + 0.12, P.z);
    pole.position.set(P.x, (groundY + yb) / 2, P.z); pole.scale.set(1, Math.max(yb - groundY, 0.1), 1);
    joint.position.set(P.x, yb, P.z);
    const A = from.clone(), B = new THREE.Vector3(P.x + 0.4, groundY + 0.16, P.z + 0.5);
    const key = [A.x, A.y, A.z, B.x, B.z].map((n) => n.toFixed(2)).join(',');
    if (key !== cableKey) {
      cableKey = key;
      while (cableHolder.children.length) { const c = cableHolder.children.pop(); c.geometry.dispose(); }
      const mid = A.clone().lerp(B, 0.45); mid.y = groundY + 0.14;
      const pts = [A, A.clone().add(new THREE.Vector3(0.05, -1.3, -0.7)), A.clone().lerp(B, 0.3).setY(groundY + 0.3), mid, A.clone().lerp(B, 0.7).setY(groundY + 0.14), B];
      const curve = new THREE.CatmullRomCurve3(pts, false, 'catmullrom', 0.5);
      const tube = new THREE.Mesh(new THREE.TubeGeometry(curve, 48, 0.1, 8, false), cableMat);
      tube.castShadow = true; tube.receiveShadow = true;
      cableHolder.add(tube);
    }
  }
  function setVisible(on) { g.visible = on; }
  return { root: g, place, setVisible };
}
