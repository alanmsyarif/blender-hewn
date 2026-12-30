import * as THREE from 'three';

/**
 * Cinema-Grade Offline WebGL2 Accumulation Renderer:
 *  - Halton (2, 3) sub-pixel projection jitter (anti-aliases GLSL `discard` silhouettes & wireframes!)
 *  - Per-sample stratified raymarch dither seed (eliminates POM & relief-shadow stepping!)
 *  - Physical circular aperture-disc optical bokeh (zero depth-buffer halo leaks!)
 *  - 180-degree temporal shutter jitter for authentic motion blur during orbits
 *  - Blender AgX Filmic Inset + Medium-High-Contrast tone curve + subtle bloom + monochrome film grain
 */

function halton(index, base) {
  let result = 0.0;
  let f = 1.0 / base;
  let i = index;
  while (i > 0) {
    result += f * (i % base);
    i = Math.floor(i / base);
    f /= base;
  }
  return result;
}

const ACCUM_VERT = /* glsl */ `
  out vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = vec4(position.xy, 0.0, 1.0);
  }
`;

const ACCUM_FRAG = /* glsl */ `
  precision highp float;
  in vec2 vUv;
  uniform sampler2D uCurrent;
  uniform sampler2D uHistory;
  uniform float uWeight; // 1.0 / (sampleIndex + 1)
  out vec4 fragColor;
  void main() {
    vec4 cur = texture(uCurrent, vUv);
    vec4 prev = texture(uHistory, vUv);
    fragColor = mix(prev, cur, uWeight);
  }
`;

/**
 * Authentic Blender AgX Tone Mapping (Troy Sobotka / AgX-Resolve inset + 6th-order sigmoid)
 * + subtle physical luminance glow (9-tap wide kernel) + subtle basalt vignette + film grain!
 */
const AGX_POST_FRAG = /* glsl */ `
  precision highp float;
  in vec2 vUv;
  uniform sampler2D uHdrTex;
  uniform vec2 uTexelSize;
  uniform float uExposure;
  uniform float uBloomStrength;
  uniform float uGrainAmount;
  uniform float uGrainSeed;
  uniform float uVignette;

  out vec4 fragColor;

  // Blender 4/5 AgX Default Contrast Approximation
  vec3 agxDefaultContrastApprox(vec3 x) {
    vec3 x2 = x * x;
    vec3 x4 = x2 * x2;
    return + 15.5     * x4 * x2
           - 40.14    * x4 * x
           + 31.96    * x4
           - 6.868    * x2 * x
           + 0.4298   * x2
           + 0.1191   * x
           - 0.00232;
  }

  vec3 agx(vec3 val) {
    const mat3 agx_mat = mat3(
      0.842479062253094, 0.0423282422610123, 0.0423756549057051,
      0.0784335999999992, 0.878468636469772, 0.0784336,
      0.0792237451477643, 0.0791661274605434, 0.879142973793104
    );
    const float min_ev = -12.47393;
    const float max_ev = 4.026069;
    val = agx_mat * max(val, vec3(1e-6));
    val = clamp(log2(val), min_ev, max_ev);
    val = (val - min_ev) / (max_ev - min_ev);
    val = agxDefaultContrastApprox(val);
    return val;
  }

  vec3 agxEotf(vec3 val) {
    const mat3 agx_mat_inv = mat3(
      1.19687900512017, -0.0528968517574562, -0.0529716355144438,
      -0.0980208811401368, 1.15190312990417, -0.0980434501171241,
      -0.0990297440797205, -0.0989611768448433, 1.15107367264116
    );
    val = agx_mat_inv * val;
    return clamp(val, 0.0, 1.0);
  }

  // AgX Punchy (Blender "AgX - Medium High Contrast" feel)
  vec3 agxLook(vec3 val) {
    const vec3 lw = vec3(0.2126, 0.7152, 0.0722);
    float luma = dot(val, lw);
    vec3 offset = vec3(0.0);
    vec3 slope = vec3(1.04);
    vec3 power = vec3(1.16);
    float sat = 1.12;
    val = pow(max(val * slope + offset, vec3(0.0)), power);
    return luma + sat * (val - luma);
  }

  float hash12(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
  }

  vec3 sampleBloom(vec2 uv) {
    // 12-tap Golden-Angle Vogel disk Gaussian glow (zero hollow rings!)
    vec3 sum = vec3(0.0);
    float totalW = 0.0;
    const float golden = 2.39996323;
    for (int i = 0; i < 12; i++) {
      float fi = float(i) + 0.5;
      float r = sqrt(fi / 12.0) * 9.5;
      float a = fi * golden;
      vec2 off = vec2(cos(a), sin(a)) * r * uTexelSize;
      float w = exp(-(r * r) / 26.0);
      vec3 c = max(texture(uHdrTex, uv + off).rgb - vec3(1.42), vec3(0.0));
      sum += c * w;
      totalW += w;
    }
    return sum / max(totalW, 1e-4);
  }

  void main() {
    vec3 hdr = texture(uHdrTex, vUv).rgb * uExposure;
    if (uBloomStrength > 0.001) {
      hdr += sampleBloom(vUv) * uBloomStrength;
    }

    // Blender AgX Filmic display transform (outputs sRGB-ready encoded values!)
    vec3 col = agx(hdr);
    col = agxLook(col);
    col = agxEotf(col);

    // Subtle obsidian cinema shadow toe crush (replaces milky dark greys with crisp charcoal blacks)
    col = max(col - 0.007, 0.0) / 0.993;
    col = mix(col, col * col * (3.0 - 2.0 * col), 0.14);

    // Subtle dark basalt studio vignette (harmonized with STYLE3)
    vec2 centered = vUv - vec2(0.5, 0.48);
    float r = length(centered * vec2(1.15, 1.0));
    float vig = 1.0 - smoothstep(0.45, 1.15, r) * uVignette;
    col *= vig;

    // Subtle monochrome film grain (eliminates #121417 basalt H.264 banding)
    if (uGrainAmount > 0.0001) {
      float n = hash12(gl_FragCoord.xy + vec2(uGrainSeed * 13.7, uGrainSeed * 29.3)) - 0.5;
      col += vec3(n * uGrainAmount);
    }

    fragColor = vec4(clamp(col, 0.0, 1.0), 1.0);
  }
`;

export class HaltonCinemaRenderer {
  constructor(renderer, width, height) {
    this.renderer = renderer;
    this.width = width;
    this.height = height;

    const rtOpts = {
      type: THREE.FloatType,
      format: THREE.RGBAFormat,
      minFilter: THREE.LinearFilter,
      magFilter: THREE.LinearFilter,
      depthBuffer: true,
      stencilBuffer: false,
    };
    const noDepthOpts = { ...rtOpts, depthBuffer: false };

    this.sampleRT = new THREE.WebGLRenderTarget(width, height, rtOpts);
    this.accumA = new THREE.WebGLRenderTarget(width, height, noDepthOpts);
    this.accumB = new THREE.WebGLRenderTarget(width, height, noDepthOpts);

    this.fsScene = new THREE.Scene();
    this.fsCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    const quadGeo = new THREE.PlaneGeometry(2, 2);

    this.accumMat = new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3,
      vertexShader: ACCUM_VERT,
      fragmentShader: ACCUM_FRAG,
      uniforms: {
        uCurrent: { value: null },
        uHistory: { value: null },
        uWeight: { value: 1.0 },
      },
      depthTest: false,
      depthWrite: false,
    });

    this.postMat = new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3,
      vertexShader: ACCUM_VERT,
      fragmentShader: AGX_POST_FRAG,
      uniforms: {
        uHdrTex: { value: null },
        uTexelSize: { value: new THREE.Vector2(1 / width, 1 / height) },
        uExposure: { value: 1.04 },
        uBloomStrength: { value: 0.18 },
        uGrainAmount: { value: 0.017 },
        uGrainSeed: { value: 1.0 },
        uVignette: { value: 0.22 },
      },
      depthTest: false,
      depthWrite: false,
    });

    this.fsQuad = new THREE.Mesh(quadGeo, this.accumMat);
    this.fsScene.add(this.fsQuad);
  }

  resize(width, height) {
    if (this.width === width && this.height === height) return;
    this.width = width;
    this.height = height;
    this.sampleRT.setSize(width, height);
    this.accumA.setSize(width, height);
    this.accumB.setSize(width, height);
    this.postMat.uniforms.uTexelSize.value.set(1 / width, 1 / height);
  }

  /**
   * Renders a single cinema frame at time `t` using `spp` Halton (2, 3) accumulated passes.
   * `setupAtTime(sampleTime, sampleSeed, sampleIdx)` updates scene/camera/shader uniforms
   * for each sub-sample (supporting 180-deg shutter motion blur + stratified POM dither).
   * Returns `{ dofRadius, focusDist }` optionally from `setupAtTime`.
   */
  renderFrame(scene, camera, t, { spp = 8, shutterSec = 0.014, setupAtTime, exposure = 1.15, grainSeed = 0 } = {}) {
    const renderer = this.renderer;
    let readRT = this.accumA;
    let writeRT = this.accumB;

    const origPos = new THREE.Vector3();
    const rightVec = new THREE.Vector3();
    const upVec = new THREE.Vector3();

    for (let s = 0; s < spp; s++) {
      // Stratified Halton sequence (bases 2, 3, 5, 7)
      const h2 = halton(s + 1, 2);
      const h3 = halton(s + 1, 3);
      const h5 = halton(s + 1, 5);
      const h7 = halton(s + 1, 7);

      // Temporal shutter offset (centered at t; 0 when spp==1)
      const dt = spp > 1 ? ((s + h7) / spp - 0.5) * shutterSec : 0.0;
      const sampleTime = Math.max(0.0, t + dt);

      const opts = setupAtTime ? (setupAtTime(sampleTime, s + (grainSeed % 17) * 0.37, s) || {}) : {};
      const dofRadius = spp > 1 ? (opts.dofRadius || 0.0) : 0.0;
      const focusDist = opts.focusDist || 2.0;

      camera.updateMatrixWorld(true);
      origPos.copy(camera.position);

      // Optional physical circular aperture lens offset (zero halo leaks!)
      if (dofRadius > 1e-5) {
        const r = Math.sqrt(h5) * dofRadius;
        const theta = h7 * Math.PI * 2.0;
        const ox = Math.cos(theta) * r;
        const oy = Math.sin(theta) * r;
        rightVec.setFromMatrixColumn(camera.matrixWorld, 0);
        upVec.setFromMatrixColumn(camera.matrixWorld, 1);
        const target = new THREE.Vector3();
        camera.getWorldDirection(target).multiplyScalar(focusDist).add(origPos);
        camera.position.addScaledVector(rightVec, ox).addScaledVector(upVec, oy);
        camera.lookAt(target);
        camera.updateMatrixWorld(true);
      }

      // Sub-pixel Halton projection jitter (eliminates discard silhouette aliasing!)
      camera.updateProjectionMatrix();
      if (spp > 1) {
        const jx = ((h2 - 0.5) * 2.0) / this.width;
        const jy = ((h3 - 0.5) * 2.0) / this.height;
        camera.projectionMatrix.elements[8] += jx;
        camera.projectionMatrix.elements[9] += jy;
      }

      // Render sample into HDR FloatType buffer
      renderer.setRenderTarget(this.sampleRT);
      renderer.clear(true, true, true);
      renderer.render(scene, camera);

      // Restore unjittered camera state
      camera.position.copy(origPos);
      camera.updateProjectionMatrix();

      // Accumulate into ping-pong HDR buffer
      this.accumMat.uniforms.uCurrent.value = this.sampleRT.texture;
      this.accumMat.uniforms.uHistory.value = readRT.texture;
      this.accumMat.uniforms.uWeight.value = 1.0 / (s + 1);
      this.fsQuad.material = this.accumMat;
      renderer.setRenderTarget(writeRT);
      renderer.render(this.fsScene, this.fsCam);

      const tmp = readRT;
      readRT = writeRT;
      writeRT = tmp;
    }

    // Final AgX Filmic Grade + Bloom + Subtle Film Grain to screen canvas
    this.postMat.uniforms.uHdrTex.value = readRT.texture;
    this.postMat.uniforms.uExposure.value = exposure;
    this.postMat.uniforms.uGrainSeed.value = grainSeed;
    this.fsQuad.material = this.postMat;
    renderer.setRenderTarget(null);
    renderer.render(this.fsScene, this.fsCam);
  }

  /**
   * Direct unjittered raw pass (for deterministic < 0.5 px shader math validation!).
   */
  renderRaw(scene, camera) {
    this.renderer.setRenderTarget(null);
    this.renderer.clear(true, true, true);
    this.renderer.render(scene, camera);
  }
}
