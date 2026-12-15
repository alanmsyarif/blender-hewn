// the beach: sky dome, sea, sand, pebbles, clouds, sun. World units: 1 unit = 100 mm. Sand level y = -6, post axis = y at the origin.
import { THREE, GLSL_NOISE } from './core.js';
import { rng, smooth } from './util.js';

export const GROUND_Y = -6;
export const SUN_DIR = new THREE.Vector3(0.34, 0.72, 0.62).normalize();
export const SHORE = (z) => -21 + 2.6 * Math.sin(z * 0.11 + 1.0) + 1.2 * Math.sin(z * 0.31);

const C = (hex) => new THREE.Color(hex);

function sandTexture() {
  const S = 512;
  const c = document.createElement('canvas');
  c.width = c.height = S;
  const g = c.getContext('2d');
  const R = rng(7);
  g.fillStyle = '#f6ecd6';
  g.fillRect(0, 0, S, S);
  // soft wind ripples (tileable: only whole periods across the tile)
  for (let y = 0; y < S; y++) {
    const w = 0.5 + 0.5 * Math.sin((y / S) * Math.PI * 2 * 14 + 1.7 * Math.sin((y / S) * Math.PI * 2 * 3));
    g.fillStyle = `rgba(150,110,60,${0.028 * w})`;
    g.fillRect(0, y, S, 1);
  }
  // grains
  for (let i = 0; i < 26000; i++) {
    const x = R() * S, y = R() * S, a = 0.05 + R() * 0.10;
    g.fillStyle = R() < 0.5 ? `rgba(120,85,45,${a})` : `rgba(255,250,235,${a})`;
    g.fillRect(x, y, 1.4, 1.4);
  }
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.anisotropy = 4;
  return t;
}

export function buildEnv() {
  const group = new THREE.Group();
  const out = { group };

  // ---- sky dome ---------------------------------------------------------------------------------------------------------------------
  const skyMat = new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, depthTest: false, fog: false,
    uniforms: {
      uSun: { value: SUN_DIR.clone() },
      uZenith: { value: C('#0f58c4') }, uMid: { value: C('#3d9bea') }, uHorizon: { value: C('#a6d8f6') }, uBelow: { value: C('#a6d8f6') },
    },
    vertexShader: `varying vec3 vDir; void main(){ vDir = position; vec4 p = projectionMatrix * modelViewMatrix * vec4(position,1.0); gl_Position = p.xyww; }`,
    fragmentShader: `
      varying vec3 vDir; uniform vec3 uSun, uZenith, uMid, uHorizon, uBelow;
      void main(){
        vec3 d = normalize(vDir);
        float e = d.y;
        vec3 c = mix(uHorizon, uMid, smoothstep(0.0, 0.10, e));
        c = mix(c, uZenith, smoothstep(0.06, 0.55, e));
        c = mix(c, uBelow, smoothstep(0.0, -0.12, e));
        float s = max(dot(d, normalize(uSun)), 0.0);
        c += vec3(1.0, 0.82, 0.55) * (pow(s, 600.0) * 4.0 + pow(s, 24.0) * 0.18 + pow(s, 5.0) * 0.06);
        gl_FragColor = vec4(c, 1.0);
      }`,
  });
  const sky = new THREE.Mesh(new THREE.SphereGeometry(400, 32, 16), skyMat);
  sky.renderOrder = -100;
  sky.frustumCulled = false;
  group.add(sky);
  out.sky = sky;

  // ---- sea ---------------------------------------------------------------------------------------------------------------------------
  const seaMat = new THREE.ShaderMaterial({
    uniforms: { uTime: { value: 0 }, uSun: { value: SUN_DIR.clone() }, uHorizon: { value: C('#a6d8f6') }, uCam: { value: new THREE.Vector3() } },
    vertexShader: `varying vec3 vW; void main(){ vec4 w = modelMatrix * vec4(position,1.0); vW = w.xyz; gl_Position = projectionMatrix * viewMatrix * w; }`,
    fragmentShader: `
      varying vec3 vW; uniform float uTime; uniform vec3 uSun, uHorizon, uCam;
      ${GLSL_NOISE}
      float shoreX(float z){ return -21.0 + 2.6 * sin(z * 0.11 + 1.0) + 1.2 * sin(z * 0.31); }
      void main(){
        float depth = shoreX(vW.z) - vW.x;               // metres-ish out from the waterline
        vec3 shallow = vec3(0.10, 0.62, 0.62), mid = vec3(0.045, 0.40, 0.62), deep = vec3(0.02, 0.20, 0.50);
        vec3 c = mix(shallow, mid, smoothstep(0.0, 10.0, depth));
        c = mix(c, deep, smoothstep(8.0, 70.0, depth));
        // gentle waves as shading only
        float w = fbm(vec3(vW.xz * 0.18 + vec2(uTime * 0.06, uTime * 0.03), uTime * 0.08)) - 0.5;
        float w2 = fbm(vec3(vW.xz * 0.9 + vec2(-uTime * 0.12, uTime * 0.05), 3.0 + uTime * 0.1)) - 0.5;
        c *= 1.0 + 0.35 * w;
        // sparkle towards the sun
        vec3 V = normalize(uCam - vW);
        vec3 N = normalize(vec3(w2 * 0.35, 1.0, w * 0.35 + w2 * 0.2));
        vec3 H = normalize(normalize(uSun) + V);
        float spec = pow(max(dot(N, H), 0.0), 220.0) * 3.0;
        // sky reflection at grazing angles
        float fr = pow(1.0 - clamp(V.y, 0.0, 1.0), 4.0);
        c = mix(c, uHorizon * 0.95, clamp(fr * 0.9, 0.0, 0.9));
        c += vec3(1.0, 0.92, 0.75) * spec;
        // foam at the waterline and a lighter swash band
        float n = fbm(vec3(vW.xz * 0.7, uTime * 0.2));
        float foam = smoothstep(-0.2, 0.25, depth) * (1.0 - smoothstep(0.5 + n * 1.4, 1.2 + n * 1.8, depth + sin(uTime * 0.7 + vW.z * 0.2) * 0.4));
        c = mix(c, vec3(1.0, 1.0, 0.98), clamp(foam, 0.0, 1.0) * 0.9);
        // haze into the horizon
        float dist = length(vW.xz - uCam.xz);
        c = mix(c, uHorizon, smoothstep(120.0, 520.0, dist));
        gl_FragColor = vec4(c, 1.0);
      }`,
  });
  const sea = new THREE.Mesh(new THREE.PlaneGeometry(1400, 1400, 1, 1), seaMat);
  sea.rotation.x = -Math.PI / 2;
  sea.position.set(-500, GROUND_Y - 0.35, 0);
  group.add(sea);
  out.sea = sea;

  // ---- sand : a mesh whose far edge follows the shoreline ----------------------------------------------------------------------------
  {
    const NX = 36, NZ = 90;
    const pos = [], col = [], uv = [], idx = [];
    const dry = C('#ecd9b0'), wet = C('#b69468'), warm = C('#e6c994');
    const tmp = new THREE.Color();
    for (let j = 0; j <= NZ; j++) {
      const z = -110 + (220 * j) / NZ;
      const xs = SHORE(z);
      for (let i = 0; i <= NX; i++) {
        const u = i / NX;
        const x = xs + Math.pow(u, 1.7) * (120 - xs);
        const d = x - xs;
        const slope = 0.42 * Math.exp(-d / 3.2);
        const y = GROUND_Y - slope + 0.0;
        pos.push(x, y, z);
        const t = Math.exp(-d / 5.0);
        tmp.copy(dry).lerp(warm, 0.5 + 0.5 * Math.sin(x * 0.07 + z * 0.05)).lerp(wet, Math.min(1, t * 1.15));
        col.push(tmp.r, tmp.g, tmp.b);
        uv.push(x * 0.09, z * 0.09);
      }
    }
    for (let j = 0; j < NZ; j++) for (let i = 0; i < NX; i++) {
      const a = j * (NX + 1) + i, b = a + 1, c = a + NX + 1, d = c + 1;
      idx.push(a, c, b, b, c, d);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
    g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
    g.setAttribute('uv', new THREE.Float32BufferAttribute(uv, 2));
    g.setIndex(idx);
    g.computeVertexNormals();
    const m = new THREE.MeshStandardMaterial({ map: sandTexture(), vertexColors: true, roughness: 1.0, metalness: 0.0 });
    const sand = new THREE.Mesh(g, m);
    sand.receiveShadow = true;
    group.add(sand);
    out.sand = sand;
  }

  // ---- pebbles and shells (seeded) ---------------------------------------------------------------------------------------------------
  {
    const R = rng(21);
    const geo = new THREE.IcosahedronGeometry(1, 1);
    const p = geo.attributes.position;
    for (let i = 0; i < p.count; i++) { // lumpy
      const k = 1 + 0.18 * (Math.sin(p.getX(i) * 5.1 + p.getY(i) * 3.3) * Math.cos(p.getZ(i) * 4.7));
      p.setXYZ(i, p.getX(i) * k, p.getY(i) * k, p.getZ(i) * k);
    }
    geo.computeVertexNormals();
    const N = 90;
    const mesh = new THREE.InstancedMesh(geo, new THREE.MeshStandardMaterial({ roughness: 0.92, flatShading: true }), N);
    const m4 = new THREE.Matrix4(), q = new THREE.Quaternion(), e = new THREE.Euler(), sc = new THREE.Vector3(), ps = new THREE.Vector3();
    const palette = ['#c9b79a', '#b59f82', '#d8c7a8', '#9d8c76', '#e0d2b4', '#a89270', '#8f8374'];
    const tc = new THREE.Color();
    for (let i = 0; i < N; i++) {
      let x, z;
      do {
        const a = R() * Math.PI * 2, r = 4.5 + Math.pow(R(), 0.8) * 46;
        x = Math.cos(a) * r; z = Math.sin(a) * r * 1.15 + 6;
      } while (x < SHORE(z) + 6 || (Math.abs(x) < 4.2 && Math.abs(z) < 4.2));
      const s = 0.12 + Math.pow(R(), 3) * 0.7;
      e.set(R() * 0.5, R() * 6.28, R() * 0.5);
      q.setFromEuler(e);
      sc.set(s * (1 + R() * 0.6), s * 0.55, s * (1 + R() * 0.5));
      ps.set(x, GROUND_Y + s * 0.18, z);
      m4.compose(ps, q, sc);
      mesh.setMatrixAt(i, m4);
      tc.set(palette[Math.floor(R() * palette.length)]);
      mesh.setColorAt(i, tc);
    }
    mesh.castShadow = true; mesh.receiveShadow = true;
    group.add(mesh);
  }

  // ---- clouds : soft white puffs, kept far away and mostly to the sides ---------------------------------------------------------------
  {
    const R = rng(5);
    const geo = new THREE.IcosahedronGeometry(1, 3);
    const mat = new THREE.MeshLambertMaterial({ color: 0xffffff, emissive: 0xdfeeff, emissiveIntensity: 0.85 });
    const cl = new THREE.Group();
    const spots = [[-230, 70, 40], [-250, 95, -110], [-210, 60, -230], [-190, 80, 190], [-120, 105, 20], [-60, 125, -300], [40, 90, 260], [-300, 120, 120]];
    spots.forEach(([cx, cy, cz]) => {
      const n = 7 + Math.floor(R() * 4);
      const s0 = 9 + R() * 8;
      for (let i = 0; i < n; i++) {
        const m = new THREE.Mesh(geo, mat);
        const f = i / (n - 1) - 0.5;
        const s = s0 * (0.5 + 0.7 * Math.cos(f * 2.4) * (0.65 + 0.5 * R()));
        m.scale.set(s * 1.3, s * 0.62, s);
        m.position.set(cx + (R() - 0.5) * s0 * 0.6, cy + (1 - Math.abs(f) * 2) * s0 * 0.22 + (R() - 0.3) * s0 * 0.15, cz + f * s0 * 2.6);
        cl.add(m);
      }
    });
    group.add(cl);
    out.clouds = cl;
  }

  // ---- lights ------------------------------------------------------------------------------------------------------------------------
  const sun = new THREE.DirectionalLight(0xfff0d8, 3.3);
  sun.position.copy(SUN_DIR).multiplyScalar(60).add(new THREE.Vector3(0, -3, 8));
  sun.target.position.set(0, -3, 8);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  const sc = sun.shadow.camera;
  sc.left = -24; sc.right = 24; sc.top = 24; sc.bottom = -24; sc.near = 5; sc.far = 140;
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.04;
  sun.shadow.radius = 2.5;
  group.add(sun, sun.target);
  const hemi = new THREE.HemisphereLight(0x8fc4ff, 0xe6cfa2, 0.95);
  group.add(hemi);
  out.sun = sun; out.hemi = hemi;

  // soft contact shadows (multiply-ish dark discs)
  out.contact = (x, z, r, a = 0.5) => {
    const c = document.createElement('canvas'); c.width = c.height = 128;
    const g = c.getContext('2d');
    const gr = g.createRadialGradient(64, 64, 4, 64, 64, 62);
    gr.addColorStop(0, `rgba(30,18,8,${a})`); gr.addColorStop(0.55, `rgba(30,18,8,${a * 0.45})`); gr.addColorStop(1, 'rgba(30,18,8,0)');
    g.fillStyle = gr; g.fillRect(0, 0, 128, 128);
    const t = new THREE.CanvasTexture(c);
    const m = new THREE.Mesh(new THREE.PlaneGeometry(r * 2, r * 2), new THREE.MeshBasicMaterial({ map: t, transparent: true, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2 }));
    m.rotation.x = -Math.PI / 2;
    m.position.set(x, GROUND_Y + 0.012, z);
    m.renderOrder = -5;
    group.add(m);
    return m;
  };

  out.update = (camera, t) => {
    sky.position.copy(camera.position);
    seaMat.uniforms.uTime.value = t;
    seaMat.uniforms.uCam.value.copy(camera.position);
  };
  return out;
}
