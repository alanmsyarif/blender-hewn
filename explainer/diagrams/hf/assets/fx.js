// glowing lines of sight (camera-facing ribbons with a minimum pixel width) and sprite particles (sparks, rings, dust, glints).
// Both are rebuilt on the CPU every frame from the event schedule, so every frame is a pure function of time.
import { THREE } from './core.js';

const PREMUL = {
  transparent: true, depthWrite: false, depthTest: true, side: THREE.DoubleSide, blending: THREE.CustomBlending, blendEquation: THREE.AddEquation,
  blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor, blendSrcAlpha: THREE.OneFactor, blendDstAlpha: THREE.OneMinusSrcAlphaFactor,
};

function instanced(max, attrs) {
  const geo = new THREE.InstancedBufferGeometry();
  geo.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, 0, 0, 1, 0, 0, -1, 1, 0, 1, 1, 0]), 3));
  geo.setIndex([0, 1, 2, 1, 3, 2]);
  const arrays = {};
  for (const [name, size] of Object.entries(attrs)) {
    const a = new THREE.InstancedBufferAttribute(new Float32Array(max * size), size);
    a.setUsage(THREE.DynamicDrawUsage);
    geo.setAttribute(name, a);
    arrays[name] = a;
  }
  geo.instanceCount = 0;
  return { geo, arrays };
}

export function createRibbons(max = 200) {
  const { geo, arrays } = instanced(max, { aA: 3, aB: 3, aW: 1, aCol: 4, aMisc: 4 });
  const uniforms = { uPx: { value: 1000 }, uMinPx: { value: 2.2 } };
  const mat = new THREE.ShaderMaterial({
    uniforms, ...PREMUL,
    vertexShader: `
      attribute vec3 aA; attribute vec3 aB; attribute float aW; attribute vec4 aCol; attribute vec4 aMisc;
      uniform float uPx; uniform float uMinPx;
      varying vec2 vUv; varying vec4 vCol; varying vec4 vMisc;
      void main(){
        vec3 pa = (viewMatrix * vec4(aA, 1.0)).xyz;
        vec3 pb = (viewMatrix * vec4(aB, 1.0)).xyz;
        vec3 p = mix(pa, pb, position.y);
        vec3 d = pb - pa;
        vec3 s = cross(d, p);
        float l = length(s);
        s = l > 1e-5 ? s / l : vec3(1.0, 0.0, 0.0);
        float depth = max(-p.z, 0.2);
        float w = max(aW, uMinPx * depth / uPx);
        p += s * position.x * w;
        gl_Position = projectionMatrix * vec4(p, 1.0);
        vUv = vec2(position.x, position.y); vCol = aCol; vMisc = aMisc;
      }`,
    fragmentShader: `
      varying vec2 vUv; varying vec4 vCol; varying vec4 vMisc;
      void main(){
        float ax = abs(vUv.x);
        float core = exp(-ax * ax * 12.0);
        float halo = exp(-ax * ax * 2.2);
        float along = pow(clamp(vUv.y, 0.0, 1.0), vMisc.y);
        float head = 1.0 + vMisc.x * smoothstep(0.88, 1.0, vUv.y);
        vec3 hot = vec3(1.0, 0.96, 0.84);
        vec3 rgb = (vCol.rgb * halo * 1.9 + hot * core * 2.6) * along * head * vMisc.z * vCol.a;
        float a = (halo * 0.55 + core * 0.3) * along * vCol.a;
        gl_FragColor = vec4(rgb, a);
      }`,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.frustumCulled = false;
  mesh.renderOrder = 10;
  let n = 0;
  return {
    mesh, uniforms,
    reset() { n = 0; },
    // a, b : [x,y,z] ; w : half-width in world units ; rgb : 0..1 linear halo tint ; alpha ; headBoost ; tailExp (0 = no fade) ; intensity
    add(a, b, w, rgb, alpha = 1, head = 0, tailExp = 1, inten = 1) {
      if (n >= max) return;
      const i = n++;
      arrays.aA.array.set(a, i * 3); arrays.aB.array.set(b, i * 3); arrays.aW.array[i] = w;
      arrays.aCol.array.set([rgb[0], rgb[1], rgb[2], alpha], i * 4);
      arrays.aMisc.array.set([head, tailExp, inten, 0], i * 4);
    },
    commit() {
      geo.instanceCount = n;
      for (const k of Object.keys(arrays)) arrays[k].needsUpdate = true;
    },
    get count() { return n; },
  };
}

export const KIND = { glow: 0, spark: 1, ring: 2, dust: 3, glint: 4 };

export function createParticles(max = 1500) {
  const { geo, arrays } = instanced(max, { aPos: 3, aSize: 1, aCol: 4, aKind: 1 });
  const uniforms = { uPx: { value: 1000 }, uMinPx: { value: 1.0 }, uBias: { value: 0.9 } };
  const mat = new THREE.ShaderMaterial({
    uniforms, ...PREMUL,
    vertexShader: `
      attribute vec3 aPos; attribute float aSize; attribute vec4 aCol; attribute float aKind;
      uniform float uPx; uniform float uMinPx; uniform float uBias;
      varying vec2 vUv; varying vec4 vCol; varying float vKind;
      void main(){
        vec4 mv = viewMatrix * vec4(aPos, 1.0);
        // pull the sprite toward the eye along the line of sight (same pixel, no clipping into nearby geometry)
        float L = length(mv.xyz);
        float bias = min(aSize * uBias, max(L - 0.35, 0.0));
        mv.xyz *= (L - bias) / max(L, 1e-4);
        float depth = max(-mv.z, 0.2);
        float s = max(aSize, uMinPx * depth / uPx);
        vec2 q = vec2(position.x, position.y * 2.0 - 1.0);
        mv.xy += q * s;
        gl_Position = projectionMatrix * mv;
        vUv = q; vCol = aCol; vKind = aKind;
      }`,
    fragmentShader: `
      varying vec2 vUv; varying vec4 vCol; varying float vKind;
      void main(){
        float r2 = dot(vUv, vUv); float r = sqrt(r2);
        vec3 rgb; float a;
        if (vKind < 0.5) {
          float g = exp(-r2 * 4.5) * (1.0 - smoothstep(0.8, 1.0, r));
          rgb = vCol.rgb * g * vCol.a; a = g * 0.06 * vCol.a;
        } else if (vKind < 1.5) {
          float g = (exp(-r2 * 14.0) + 0.3 * exp(-r2 * 3.5)) * (1.0 - smoothstep(0.85, 1.0, r));
          rgb = (vCol.rgb * g + vec3(1.0, 0.96, 0.85) * exp(-r2 * 38.0) * 1.6) * vCol.a; a = g * 0.08 * vCol.a;
        } else if (vKind < 2.5) {
          float g = exp(-pow((r - 0.82) / 0.055, 2.0)) * (1.0 - smoothstep(0.93, 1.0, r));
          rgb = vCol.rgb * g * vCol.a * 1.6; a = g * 0.08 * vCol.a;
        } else if (vKind < 3.5) {
          float g = smoothstep(1.0, 0.15, r);
          a = g * vCol.a * 0.7; rgb = vCol.rgb * a;
        } else {
          float cr = exp(-abs(vUv.x) * 24.0) * exp(-abs(vUv.y) * 2.4) + exp(-abs(vUv.y) * 24.0) * exp(-abs(vUv.x) * 2.4);
          float g = (cr + exp(-r2 * 30.0)) * (1.0 - smoothstep(0.9, 1.0, r));
          rgb = vCol.rgb * g * vCol.a * 1.5; a = g * 0.05 * vCol.a;
        }
        gl_FragColor = vec4(rgb, a);
      }`,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.frustumCulled = false;
  mesh.renderOrder = 11;
  let n = 0;
  return {
    mesh, uniforms,
    reset() { n = 0; },
    add(kind, p, size, rgb, alpha = 1) {
      if (n >= max) return;
      const i = n++;
      arrays.aPos.array[i * 3] = p[0]; arrays.aPos.array[i * 3 + 1] = p[1]; arrays.aPos.array[i * 3 + 2] = p[2];
      arrays.aSize.array[i] = size;
      arrays.aCol.array[i * 4] = rgb[0]; arrays.aCol.array[i * 4 + 1] = rgb[1]; arrays.aCol.array[i * 4 + 2] = rgb[2]; arrays.aCol.array[i * 4 + 3] = alpha;
      arrays.aKind.array[i] = kind;
    },
    commit() { geo.instanceCount = n; for (const k of Object.keys(arrays)) arrays[k].needsUpdate = true; },
    get count() { return n; },
  };
}
