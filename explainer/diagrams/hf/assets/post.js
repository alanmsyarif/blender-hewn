// the stone post: displaced cylinder from the REAL processed height map of rustic_stone_wall_02, the exact carved ring at the slice,
// and the glass tube that stands for the smooth mesh. Units: 1 unit = 100 mm. Post axis = y, limb on +x.
import { THREE, GLSL_NOISE } from './core.js';
import { b64U16, b64F32, b64Bytes, srgb2lin } from './util.js';
import height from './data/height_data.js';
import ring from './data/ring_data.js';
import rowData from './data/row_data.js';

export const R = rowData.radius_mm / 100; // 2.4
export const DEPTH = rowData.depth_mm / 100; // 0.54
export const V_ROW = rowData.v_row;
export const DV_DY = (rowData.uv_scale[1] / (rowData.height_mm / 1000)) / 10; // texture v per unit of y  (uv scale 1.5915 over 1.2 m)
export const POST_H = 12;
export const Y_TOP = POST_H / 2;
export const Y_BASE = -POST_H / 2;

const HW = height.w, HH = height.h;
const HMAP = b64U16(height.u16); // row 0 = lowest v
export function hAt(u, v) {
  const x = (u - Math.floor(u)) * HW - 0.5, y = (v - Math.floor(v)) * HH - 0.5;
  const x0 = Math.floor(x), y0 = Math.floor(y), fx = x - x0, fy = y - y0;
  const at = (xi, yi) => HMAP[((yi % HH + HH) % HH) * HW + ((xi % HW + HW) % HW)] / 65535;
  return (at(x0, y0) * (1 - fx) + at(x0 + 1, y0) * fx) * (1 - fy) + (at(x0, y0 + 1) * (1 - fx) + at(x0 + 1, y0 + 1) * fx) * fy;
}
// radius of the carved surface at azimuth theta (blender world, CCW from +x) and height y
export const radiusAt = (theta, y) => R - (1 - hAt(theta / Math.PI, V_ROW + DV_DY * y)) * DEPTH;

// ---- the exact ring at the slice --------------------------------------------------------------------------------------------------
export const RING_N = ring.n;
export const RING_R = Float32Array.from(b64F32(ring.r_f32), (v) => v / 100); // units
export const RING_THETA = (i) => ring.theta0 + ring.dtheta * i;
const RING_COL = b64Bytes(ring.col_u8); // sRGB 0..255, N x 3
export const ringPoint = (i, y = 0, r = RING_R[i]) => {
  const th = RING_THETA(i);
  return [r * Math.cos(th), y, -r * Math.sin(th)];
};

function loadTexture(url, srgb, aniso = 8) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const t = new THREE.Texture(img);
      t.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
      t.wrapS = t.wrapT = THREE.RepeatWrapping;
      t.anisotropy = aniso;
      t.minFilter = THREE.LinearMipmapLinearFilter;
      t.magFilter = THREE.LinearFilter;
      t.generateMipmaps = true;
      t.needsUpdate = true;
      resolve(t);
    };
    img.onerror = () => reject(new Error('texture failed: ' + url));
    img.src = url;
  });
}

export async function loadStoneTextures() {
  const [map, nor] = await Promise.all([loadTexture('./assets/data/stone_diff_2k.jpg', true), loadTexture('./assets/data/stone_nor_1k.png', false)]);
  return { map, nor };
}

// ---- geometry --------------------------------------------------------------------------------------------------------------------------
// lateral surface between y0 and y1 : columns start at theta = pi (the seam sits on the far side)
function lateral(y0, y1, nT, nR) {
  const vtx = (nT + 1) * (nR + 1);
  const pos = new Float32Array(vtx * 3), uv = new Float32Array(vtx * 2);
  const radii = new Float32Array(vtx);
  let k = 0;
  for (let i = 0; i <= nR; i++) {
    const y = y0 + ((y1 - y0) * i) / nR;
    const v = V_ROW + DV_DY * y;
    for (let j = 0; j <= nT; j++) {
      const th = Math.PI + (2 * Math.PI * j) / nT;
      const u = th / Math.PI;
      const r = R - (1 - hAt(u, v)) * DEPTH;
      radii[k] = r;
      pos[3 * k] = r * Math.cos(th); pos[3 * k + 1] = y; pos[3 * k + 2] = -r * Math.sin(th);
      uv[2 * k] = u; uv[2 * k + 1] = v;
      k++;
    }
  }
  const idx = new Uint32Array(nT * nR * 6);
  let q = 0;
  for (let i = 0; i < nR; i++) for (let j = 0; j < nT; j++) {
    const a = i * (nT + 1) + j, b = a + 1, c = a + nT + 1, d = c + 1;
    idx[q++] = a; idx[q++] = b; idx[q++] = c; idx[q++] = b; idx[q++] = d; idx[q++] = c;
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  g.setIndex(new THREE.BufferAttribute(idx, 1));
  g.computeVertexNormals();
  // the seam columns are the same line : give them the same (averaged) normal
  const n = g.attributes.normal;
  for (let i = 0; i <= nR; i++) {
    const a = i * (nT + 1), b = a + nT;
    const x = n.getX(a) + n.getX(b), y = n.getY(a) + n.getY(b), z = n.getZ(a) + n.getZ(b);
    const l = Math.hypot(x, y, z) || 1;
    n.setXYZ(a, x / l, y / l, z / l); n.setXYZ(b, x / l, y / l, z / l);
  }
  return { geo: g, radii, nT, nR };
}

// the exact carved wall for a short stretch next to the cut (sdir = -1 : going down from the cut, +1 : going up), its far end
// meets the coarse lateral surface exactly, so there is no step
function skirt(yCut, sdir, h, lat, rowFromCut) {
  const n = RING_N;
  const vtx = (n + 1) * 2;
  const pos = new Float32Array(vtx * 3), nor = new Float32Array(vtx * 3), uv = new Float32Array(vtx * 2);
  const yFar = yCut + sdir * h;
  // the coarse surface's radius along the far edge, interpolated between its columns (the row nearest the cut)
  const rowBase = rowFromCut * (lat.nT + 1);
  for (let i = 0; i <= n; i++) {
    const ii = i % n;
    const th = RING_THETA(ii);
    const rr = RING_R[ii];
    // coarse radius at this azimuth : columns are at theta = pi + 2 pi j / nT
    let a = ((th - Math.PI) / (2 * Math.PI)) * lat.nT; a = ((a % lat.nT) + lat.nT) % lat.nT;
    const j0 = Math.floor(a), f = a - j0;
    const rc = lat.radii[rowBase + j0] * (1 - f) + lat.radii[rowBase + j0 + 1] * f;
    for (let s = 0; s < 2; s++) {
      const r = s === 0 ? rr : rc;
      const y = s === 0 ? yCut : yFar;
      const o = i * 2 + s;
      pos[3 * o] = r * Math.cos(th); pos[3 * o + 1] = y; pos[3 * o + 2] = -r * Math.sin(th);
      uv[2 * o] = th / Math.PI; uv[2 * o + 1] = V_ROW + DV_DY * y;
    }
  }
  // normals: radial, from the ring polygon's tangent
  for (let i = 0; i <= n; i++) {
    const a = ((i - 1) + n) % n, b = (i + 1) % n;
    const ta = ringPoint(a), tb = ringPoint(b);
    const tx = tb[0] - ta[0], tz = tb[2] - ta[2];
    const l = Math.hypot(tx, tz) || 1;
    const nx = -tz / l, nz = tx / l;
    for (let s = 0; s < 2; s++) {
      const o = i * 2 + s;
      nor[3 * o] = nx; nor[3 * o + 1] = 0; nor[3 * o + 2] = nz;
    }
  }
  const idx = new Uint32Array(n * 6);
  let q = 0;
  for (let i = 0; i < n; i++) {
    const a = i * 2, b = a + 1, c = a + 2, d = a + 3; // a,c on the cut ; b,d on the far edge
    if (sdir < 0) { idx[q++] = a; idx[q++] = b; idx[q++] = c; idx[q++] = c; idx[q++] = b; idx[q++] = d; }
    else { idx[q++] = a; idx[q++] = c; idx[q++] = b; idx[q++] = c; idx[q++] = d; idx[q++] = b; }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  g.setIndex(new THREE.BufferAttribute(idx, 1));
  return g;
}

// the flat cut face : fan from the centre to the exact ring, real albedo at the rim fading into the cut colour
function cap(yCut, up) {
  const n = RING_N;
  const pos = new Float32Array((n + 2) * 3), col = new Float32Array((n + 2) * 3), rad = new Float32Array(n + 2);
  pos[0] = 0; pos[1] = yCut; pos[2] = 0; rad[0] = 0;
  for (let i = 0; i <= n; i++) {
    const ii = i % n, p = ringPoint(ii, yCut);
    pos[3 * (i + 1)] = p[0]; pos[3 * (i + 1) + 1] = p[1]; pos[3 * (i + 1) + 2] = p[2];
    col[3 * (i + 1)] = srgb2lin(RING_COL[3 * ii]); col[3 * (i + 1) + 1] = srgb2lin(RING_COL[3 * ii + 1]); col[3 * (i + 1) + 2] = srgb2lin(RING_COL[3 * ii + 2]);
    rad[i + 1] = 1;
  }
  const idx = new Uint32Array(n * 3);
  for (let i = 0; i < n; i++) { idx[3 * i] = 0; idx[3 * i + 1] = up ? i + 1 : i + 2; idx[3 * i + 2] = up ? i + 2 : i + 1; }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('color', new THREE.BufferAttribute(col, 3));
  g.setAttribute('aRad', new THREE.BufferAttribute(rad, 1));
  const nor = new Float32Array((n + 2) * 3);
  for (let i = 0; i < n + 2; i++) nor[3 * i + 1] = up ? 1 : -1;
  g.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
  g.setIndex(new THREE.BufferAttribute(idx, 1));
  return g;
}

function capFromRadii(y, lat, rowBase, color, up) {
  const nT = lat.nT, n = nT + 1;
  const pos = new Float32Array((n + 1) * 3), col = new Float32Array((n + 1) * 3), rad = new Float32Array(n + 1), nor = new Float32Array((n + 1) * 3);
  pos[1] = y; nor[1] = up ? 1 : -1;
  for (let j = 0; j < n; j++) {
    const th = Math.PI + (2 * Math.PI * j) / nT, r = lat.radii[rowBase + j];
    pos[3 * (j + 1)] = r * Math.cos(th); pos[3 * (j + 1) + 1] = y; pos[3 * (j + 1) + 2] = -r * Math.sin(th);
    col[3 * (j + 1)] = color[0]; col[3 * (j + 1) + 1] = color[1]; col[3 * (j + 1) + 2] = color[2];
    rad[j + 1] = 1; nor[3 * (j + 1) + 1] = up ? 1 : -1;
  }
  const idx = new Uint32Array(nT * 3);
  for (let j = 0; j < nT; j++) { idx[3 * j] = 0; idx[3 * j + 1] = up ? j + 1 : j + 2; idx[3 * j + 2] = up ? j + 2 : j + 1; }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3)); g.setAttribute('color', new THREE.BufferAttribute(col, 3));
  g.setAttribute('aRad', new THREE.BufferAttribute(rad, 1)); g.setAttribute('normal', new THREE.BufferAttribute(nor, 3));
  g.setIndex(new THREE.BufferAttribute(idx, 1));
  return g;
}

export function makeCapMaterial(opts = {}) {
  const m = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.78, metalness: 0.0, side: THREE.DoubleSide });
  const cut = new THREE.Color(opts.cut ?? '#1b1d21'), cutHi = new THREE.Color(opts.cutHi ?? '#2d3138'), gridC = new THREE.Color(opts.grid ?? '#8fd3ff');
  const U = { uCut: { value: cut }, uCutHi: { value: cutHi }, uGridC: { value: gridC }, uGrid: { value: opts.gridAmt ?? 0.0 }, uGlow: { value: opts.glow ?? 0.0 }, uRimA: { value: opts.rimA ?? 0.962 }, uRimB: { value: opts.rimB ?? 0.992 } };
  m.userData.U = U;
  m.onBeforeCompile = (sh) => {
    Object.assign(sh.uniforms, U);
    sh.vertexShader = sh.vertexShader.replace('#include <common>', '#include <common>\nattribute float aRad; varying float vRad; varying vec3 vWp;').replace('#include <begin_vertex>', '#include <begin_vertex>\nvRad = aRad; vWp = position;');
    sh.fragmentShader = sh.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying float vRad; varying vec3 vWp; uniform vec3 uCut; uniform vec3 uCutHi; uniform vec3 uGridC; uniform float uGrid; uniform float uGlow; uniform float uRimA; uniform float uRimB;\n' + GLSL_NOISE)
      .replace('#include <color_fragment>', `
        float rim = smoothstep(uRimA, uRimB, vRad);
        float sp = fbm(vWp * 4.0);
        float rr = length(vWp.xz) / ${(rowData.radius_mm / 100).toFixed(3)};
        vec3 core = mix(uCut, uCutHi, clamp(smoothstep(0.0, 1.0, rr) * 0.55 + sp * 0.45, 0.0, 1.0));
        vec2 gq = vWp.xz / 0.3;
        vec2 gw = abs(fract(gq - 0.5) - 0.5) / max(fwidth(gq), vec2(1e-4));
        float gl = 1.0 - clamp(min(gw.x, gw.y), 0.0, 1.0);
        core += uGridC * gl * 0.16 * uGrid;
        core += uGridC * uGlow * 0.5;
        diffuseColor.rgb = mix(core, vColor.rgb, rim);`);
  };
  return m;
}

// ---- the post ------------------------------------------------------------------------------------------------------------------------------
// opts.half : 'lower' | 'upper' | 'both'.   The slice is at y = 0 ; the cut faces sit 0.02 below / above it so the beams (y = 0) draw on top.
export function buildPost(tex, opts = {}) {
  const nT = opts.nT ?? 288, rowsPerHalf = opts.rows ?? 64, SK = opts.skirt ?? 0.12;
  const group = new THREE.Group();
  const stone = new THREE.MeshStandardMaterial({ map: tex.map, normalMap: tex.nor, normalScale: new THREE.Vector2(0.7, 0.7), roughness: 0.92, metalness: 0.0 });
  const capMat = makeCapMaterial(opts.cap || {});
  const topMat = makeCapMaterial({ cut: '#4d3e2e', cutHi: '#7a6a52', gridAmt: 0 });
  const parts = {};
  const half = (name, sgn) => {
    const g = new THREE.Group();
    // lateral
    const CUT = sgn < 0 ? -0.03 : 0.03;
    const y0 = sgn < 0 ? Y_BASE : CUT + SK, y1 = sgn < 0 ? CUT - SK : Y_TOP;
    const lat = lateral(y0, y1, nT, rowsPerHalf);
    const m = new THREE.Mesh(lat.geo, stone); m.castShadow = true; m.receiveShadow = true;
    g.add(m);
    const nearRow = sgn < 0 ? rowsPerHalf : 0;
    const sk = new THREE.Mesh(skirt(CUT, sgn, SK, lat, nearRow), stone); sk.castShadow = true; sk.receiveShadow = true;
    g.add(sk);
    const cp = new THREE.Mesh(cap(CUT, sgn < 0), capMat); cp.receiveShadow = true; cp.castShadow = true;
    g.add(cp);
    if (sgn > 0) { const tc = new THREE.Mesh(capFromRadii(Y_TOP, lat, rowsPerHalf * (nT + 1), [0.30, 0.23, 0.15], true), topMat); tc.receiveShadow = true; tc.castShadow = true; g.add(tc); }
    g.userData = { lat, skirt: sk, cap: cp };
    group.add(g);
    parts[name] = g;
    return g;
  };
  if (opts.half !== 'upper') half('lower', -1);
  if (opts.half !== 'lower') half('upper', +1);
  // the uncut post : one continuous coarse surface (no skirt, no seam), used whenever the two halves are together
  const wholeLat = lateral(Y_BASE, Y_TOP, nT, rowsPerHalf * 2);
  const wholeG = new THREE.Group();
  const wm = new THREE.Mesh(wholeLat.geo, stone); wm.castShadow = true; wm.receiveShadow = true; wholeG.add(wm);
  const wt = new THREE.Mesh(capFromRadii(Y_TOP, wholeLat, rowsPerHalf * 2 * (nT + 1), [0.30, 0.23, 0.15], true), topMat); wt.receiveShadow = true; wt.castShadow = true; wholeG.add(wt);
  group.add(wholeG);
  const plane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  let clipOn = null;
  const setClip = (yMin) => {
    // keep only what lies above y = yMin (a thin slab around the slice) ; null = no clipping
    const on = yMin !== null && yMin !== undefined;
    plane.constant = on ? -yMin : 0;
    if (on === clipOn) return;            // the materials only change when clipping switches on or off
    clipOn = on;
    for (const m of [stone, capMat, topMat]) { m.clippingPlanes = on ? [plane] : null; m.clipShadows = true; m.needsUpdate = true; }
  };
  // join(true) : the two halves sit together (no gap at the cut) ; join(false, lift) : the upper half is raised by `lift`
  // mode : 'whole' (uncut post) | 'halves' (both halves, the upper one raised by `lift`) | 'lower' (only the lower half)
  const mode = (m, lift = 0) => {
    wholeG.visible = m === 'whole';
    if (parts.lower) parts.lower.visible = m !== 'whole';
    if (parts.upper) { parts.upper.visible = m === 'halves'; parts.upper.position.y = -0.06 + lift; }
  };
  const join = (on = true, lift = 0) => mode(on ? 'whole' : 'halves', lift);
  mode('whole');
  return { group, parts, whole: wholeG, stone, capMat, setClip, join, mode };
}

// ---- the glass tube : the smooth mesh, as a faint pane --------------------------------------------------------------------------------
export function buildGlass(opts = {}) {
  const h = opts.height ?? POST_H, r = R + (opts.pad ?? 0.012);
  const geo = new THREE.CylinderGeometry(r, r, h, 160, 1, true);
  const uniforms = {
    uAlpha: { value: 1 }, uDissolve: { value: 0 }, uY0: { value: 0 }, uBand: { value: 1.1 }, uFaint: { value: 0.35 }, uBody: { value: 0.13 },
    uLimb: { value: 0.0 }, uWid: { value: 0.55 }, uSun: { value: new THREE.Vector3(0.46, 0.74, 0.5).normalize() }, uTint: { value: new THREE.Color('#4fd8ff') },
    uTime: { value: 0 },
  };
  const mat = new THREE.ShaderMaterial({
    uniforms, transparent: true, depthWrite: false, side: THREE.DoubleSide,
    vertexShader: `varying vec3 vN; varying vec3 vW; varying vec3 vL;
      void main(){ vL = position; vec4 w = modelMatrix * vec4(position, 1.0); vW = w.xyz; vN = normalize(mat3(modelMatrix) * normal); gl_Position = projectionMatrix * viewMatrix * w; }`,
    fragmentShader: `varying vec3 vN; varying vec3 vW; varying vec3 vL;
      uniform float uAlpha, uDissolve, uY0, uBand, uFaint, uBody, uLimb, uWid, uTime; uniform vec3 uSun, uTint;
      ${GLSL_NOISE}
      void main(){
        vec3 N = normalize(vN); vec3 V = normalize(cameraPosition - vW);
        float fr = pow(1.0 - abs(dot(N, V)), 2.5);
        float th = atan(-vL.z, vL.x);                       // blender azimuth : x = cos, z = -sin
        float dth = abs(atan(sin(th - uLimb), cos(th - uLimb)));
        float near = 1.0 - smoothstep(uWid * 0.55, uWid, dth);
        float dy = vL.y - uY0;
        float band = exp(-pow(dy / uBand, 2.0));
        if (abs(dy) > uBand + 0.05) discard;                 // the glass is a collar around the slice, not a whole tube
        float inside = 1.0 - smoothstep(uBand, uBand + 0.04, abs(dy));
        float n = fbm(vL * vec3(3.2, 5.5, 3.2));
        float thr = uDissolve * (near * 1.55) * 1.35;
        float k = thr - n * 0.85;
        float gone = smoothstep(-0.02, 0.16, k);
        float edge = smoothstep(-0.02, 0.05, k) * (1.0 - smoothstep(0.05, 0.24, k));
        float rim = exp(-pow((abs(dy) - uBand) / 0.022, 2.0));
        float a = (uFaint + (1.0 - uFaint) * band) * (0.02 + 0.5 * fr) + inside * uBody + rim * 0.9;
        float sh = smoothstep(0.7, 1.0, 0.5 + 0.5 * sin((vL.x * 1.0 - vL.z * 1.0) * 2.4 + 0.7)) * inside;
        a += sh * 0.10;
        a *= (1.0 - gone) * uAlpha;
        vec3 c = mix(uTint, vec3(0.9, 1.0, 1.0), clamp(fr * 0.45 + rim * 0.55 + sh * 0.35, 0.0, 1.0));
        c = mix(c, vec3(0.8, 1.0, 1.0), edge);
        a += edge * 0.9 * uAlpha * (inside + 0.15);
        gl_FragColor = vec4(c * (1.0 + edge * 2.0 + rim * 0.6), clamp(a, 0.0, 0.95));
      }`,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.renderOrder = 5;
  return { mesh, uniforms };
}
