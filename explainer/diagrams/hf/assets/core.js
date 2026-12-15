// renderer + post pipeline: scene -> half-float target -> tone map / grade -> 8-bit target -> FXAA -> canvas.
// (no MSAA: the software rasteriser pays for it dearly; FXAA on the graded picture is nearly free)
import * as THREE from './three.module.min.js';

const QUAD_VS = /* glsl */ `
varying vec2 vUv;
void main() { vUv = position.xy * 0.5 + 0.5; gl_Position = vec4(position.xy, 0.0, 1.0); }`;

const TONE_FS = /* glsl */ `
precision highp float;
varying vec2 vUv;
uniform sampler2D tHDR;
uniform float uExposure;
uniform float uSat;
uniform float uVig;
uniform vec3 uLift;
uniform vec2 uRes;
vec3 aces(vec3 x) { return clamp((x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14), 0.0, 1.0); }
vec3 enc(vec3 c) { return mix(c * 12.92, 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055, step(0.0031308, c)); }
float hash12(vec2 p) { vec3 p3 = fract(vec3(p.xyx) * 0.1031); p3 += dot(p3, p3.yzx + 33.33); return fract((p3.x + p3.y) * p3.z); }
void main() {
  vec3 c = texture2D(tHDR, vUv).rgb;
  c = max(c, vec3(0.0));
  c *= uExposure;
  c = aces(c);
  float l = dot(c, vec3(0.2126, 0.7152, 0.0722));
  c = mix(vec3(l), c, uSat);
  c += uLift * (1.0 - c);
  vec2 q = vUv - 0.5; q.x *= uRes.x / uRes.y;
  float v = smoothstep(0.35, 1.05, length(q) * 1.15);
  c *= 1.0 - uVig * v;
  c = enc(clamp(c, 0.0, 1.0));
  c += (hash12(gl_FragCoord.xy) - 0.5) / 255.0;   // fixed (not animated) dither: stops banding in the sky gradient
  gl_FragColor = vec4(c, 1.0);
}`;

const FXAA_FS = /* glsl */ `
precision highp float;
varying vec2 vUv;
uniform sampler2D tLDR;
uniform vec2 uRes;
float luma(vec3 c) { return dot(c, vec3(0.299, 0.587, 0.114)); }
void main() {
  vec2 px = 1.0 / uRes;
  vec3 rgbNW = texture2D(tLDR, vUv + vec2(-1.0, -1.0) * px).rgb;
  vec3 rgbNE = texture2D(tLDR, vUv + vec2( 1.0, -1.0) * px).rgb;
  vec3 rgbSW = texture2D(tLDR, vUv + vec2(-1.0,  1.0) * px).rgb;
  vec3 rgbSE = texture2D(tLDR, vUv + vec2( 1.0,  1.0) * px).rgb;
  vec3 rgbM  = texture2D(tLDR, vUv).rgb;
  float lNW = luma(rgbNW), lNE = luma(rgbNE), lSW = luma(rgbSW), lSE = luma(rgbSE), lM = luma(rgbM);
  float lMin = min(lM, min(min(lNW, lNE), min(lSW, lSE)));
  float lMax = max(lM, max(max(lNW, lNE), max(lSW, lSE)));
  vec2 dir;
  dir.x = -((lNW + lNE) - (lSW + lSE));
  dir.y =  ((lNW + lSW) - (lNE + lSE));
  float dirReduce = max((lNW + lNE + lSW + lSE) * 0.25 * 0.25, 1.0 / 128.0);
  float rcpDirMin = 1.0 / (min(abs(dir.x), abs(dir.y)) + dirReduce);
  dir = clamp(dir * rcpDirMin, vec2(-8.0), vec2(8.0)) * px;
  vec3 rgbA = 0.5 * (texture2D(tLDR, vUv + dir * (1.0 / 3.0 - 0.5)).rgb + texture2D(tLDR, vUv + dir * (2.0 / 3.0 - 0.5)).rgb);
  vec3 rgbB = rgbA * 0.5 + 0.25 * (texture2D(tLDR, vUv + dir * -0.5).rgb + texture2D(tLDR, vUv + dir * 0.5).rgb);
  float lB = luma(rgbB);
  vec3 outc = (lB < lMin || lB > lMax) ? rgbA : rgbB;
  gl_FragColor = vec4(outc, 1.0);
}`;

export function createPipeline(W, H, opts = {}) {
  const renderer = new THREE.WebGLRenderer({ antialias: false, alpha: false, powerPreference: 'high-performance' });
  renderer.setPixelRatio(1);
  renderer.setSize(W, H, false);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.NoToneMapping;
  renderer.localClippingEnabled = true;
  renderer.autoClear = true;
  renderer.setClearColor(0x000000, 1);
  const hasHalf = renderer.capabilities.isWebGL2 && (renderer.extensions.has('EXT_color_buffer_float') || renderer.extensions.has('EXT_color_buffer_half_float'));
  const hdr = new THREE.WebGLRenderTarget(W, H, {
    type: hasHalf ? THREE.HalfFloatType : THREE.UnsignedByteType, depthBuffer: true, stencilBuffer: false, generateMipmaps: false,
    minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter,
  });
  const ldr = new THREE.WebGLRenderTarget(W, H, {
    type: THREE.UnsignedByteType, depthBuffer: false, generateMipmaps: false, minFilter: THREE.LinearFilter, magFilter: THREE.LinearFilter,
  });
  const tri = new THREE.BufferGeometry();
  tri.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, -1, 0, 3, -1, 0, -1, 3, 0]), 3));
  const cam = new THREE.Camera();
  const toneMat = new THREE.ShaderMaterial({
    vertexShader: QUAD_VS, fragmentShader: TONE_FS, depthTest: false, depthWrite: false,
    uniforms: {
      tHDR: { value: hdr.texture }, uExposure: { value: opts.exposure ?? 1.0 }, uSat: { value: opts.sat ?? 1.12 }, uVig: { value: opts.vig ?? 0.22 },
      uLift: { value: new THREE.Vector3(0.0, 0.0, 0.0) }, uRes: { value: new THREE.Vector2(W, H) },
    },
  });
  const fxaaMat = new THREE.ShaderMaterial({
    vertexShader: QUAD_VS, fragmentShader: FXAA_FS, depthTest: false, depthWrite: false,
    uniforms: { tLDR: { value: ldr.texture }, uRes: { value: new THREE.Vector2(W, H) } },
  });
  const toneScene = new THREE.Scene();
  const m1 = new THREE.Mesh(tri, toneMat); m1.frustumCulled = false; toneScene.add(m1);
  const fxaaScene = new THREE.Scene();
  const m2 = new THREE.Mesh(tri, fxaaMat); m2.frustumCulled = false; fxaaScene.add(m2);

  // views : [{x, y, w, h (pixels, from the bottom left), camera, prep() }]  all drawn into the same picture, then graded + antialiased once
  function render(scene, views) {
    if (!Array.isArray(views)) views = [{ x: 0, y: 0, w: W, h: H, camera: views }];
    renderer.setRenderTarget(hdr);
    let first = true;
    for (const v of views) {
      if (v.prep) v.prep();
      hdr.viewport.set(v.x, v.y, v.w, v.h);
      hdr.scissor.set(v.x, v.y, v.w, v.h);
      hdr.scissorTest = true;
      renderer.setRenderTarget(hdr);
      renderer.clear();
      renderer.shadowMap.autoUpdate = first || !!v.shadow;   // the shadow map is the same for every view of one frame, unless a view changes the scene (v.shadow)
      renderer.render(scene, v.camera);
      first = false;
    }
    renderer.shadowMap.autoUpdate = true;
    hdr.scissorTest = false;
    hdr.viewport.set(0, 0, W, H);
    renderer.setRenderTarget(ldr);
    renderer.clear();
    renderer.render(toneScene, cam);
    renderer.setRenderTarget(null);
    renderer.render(fxaaScene, cam);
  }
  return { renderer, render, toneMat, hdr, ldr, hasHalf, canvas: renderer.domElement };
}

// ---- tiny GLSL noise chunk used by several materials -------------------------------------------------------------------------
export const GLSL_NOISE = /* glsl */ `
float h31(vec3 p) { p = fract(p * 0.3183099 + 0.1); p *= 17.0; return fract(p.x * p.y * p.z * (p.x + p.y + p.z)); }
float vnoise(vec3 x) {
  vec3 i = floor(x), f = fract(x); f = f * f * (3.0 - 2.0 * f);
  return mix(mix(mix(h31(i + vec3(0,0,0)), h31(i + vec3(1,0,0)), f.x), mix(h31(i + vec3(0,1,0)), h31(i + vec3(1,1,0)), f.x), f.y),
             mix(mix(h31(i + vec3(0,0,1)), h31(i + vec3(1,0,1)), f.x), mix(h31(i + vec3(0,1,1)), h31(i + vec3(1,1,1)), f.x), f.y), f.z);
}
float fbm(vec3 p) { float a = 0.5, s = 0.0; for (int i = 0; i < 4; i++) { s += a * vnoise(p); p = p * 2.03 + 11.7; a *= 0.5; } return s; }
`;
export { THREE };
