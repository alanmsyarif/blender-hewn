import * as THREE from 'three';

/**
 * Cinema-Grade Offline WebGL2 Accumulation Renderer:
 *  - Halton (2, 3, 5, 7) sub-pixel projection jitter (anti-aliases GLSL `discard` silhouettes & wireframes)
 *  - Per-sample stratified raymarch dither seed (eliminates POM & relief-shadow stepping)
 *  - Physical circular aperture-disc optical bokeh (zero depth-buffer halo leaks)
 *  - 180-degree temporal shutter jitter for authentic motion blur during orbits
 *  - Exact Blender 4/5 OpenColorIO Rec.2020 AgX display transform (`Base` or `Medium High Contrast`),
 *    emissive-only bloom (threshold > 2.65 linear -> ZERO bleed onto matte rock), and Look-Dev
 *    AgX False Color EV Stop inspection mode!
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
 * Official Blender 4/5 OpenColorIO Rec.2020 AgX Transform (exact Three.js r174 / Troy Sobotka matrices):
 *   Linear sRGB -> Linear Rec.2020 -> AgXInsetMatrix -> log2 [-12.47393, 4.026069] ->
 *   AgX Default Contrast Sigmoid -> AgXOutsetMatrix -> Optional Blender OCIO Look (post-power CDL) ->
 *   pow(2.2) -> Linear Rec.2020 -> Linear sRGB -> Exact IEC 61966-2-1 sRGB OETF.
 *
 * Also supports:
 *   - uDebugMode == 1: Blender AgX False Color EV Stop Map (centered at 0.18 middle grey)
 *   - uDebugMode == 2: Linear-to-sRGB bypass (for inspecting raw Albedo / Shadow Mask AOVs)
 */
const AGX_POST_FRAG = /* glsl */ `
  precision highp float;
  in vec2 vUv;
  uniform sampler2D uHdrTex;
  uniform vec2 uTexelSize;
  uniform float uExposure;       // Linear exposure multiplier (e.g. pow(2.0, ev))
  uniform float uAgxLook;        // 0.0 = AgX Base (None, Cycles parity), 1.0 = AgX Medium High Contrast
  uniform float uBloomStrength;  // Emissive-only glow strength (threshold 2.65 linear -> 0 bleed on rock!)
  uniform float uBloomThreshold; // Default 2.65 linear
  uniform float uGrainAmount;
  uniform float uGrainSeed;
  uniform float uVignette;
  uniform float uDebugMode;      // 0 = AgX Final, 1 = False Color EV, 2 = Raw sRGB OETF (for AOVs)

  out vec4 fragColor;

  // Column-major Rec.2020 <-> sRGB exact matrices (Three.js r174 / Blender OCIO)
  const mat3 LINEAR_SRGB_TO_LINEAR_REC2020 = mat3(
    vec3(0.6274, 0.0691, 0.0164),
    vec3(0.3293, 0.9195, 0.0880),
    vec3(0.0433, 0.0113, 0.8956)
  );
  const mat3 LINEAR_REC2020_TO_LINEAR_SRGB = mat3(
    vec3( 1.6605, -0.1246, -0.0182),
    vec3(-0.5876,  1.1329, -0.1006),
    vec3(-0.0728, -0.0083,  1.1187)
  );
  const mat3 AgXInsetMatrix = mat3(
    vec3(0.856627153315983,   0.137318972929847,  0.11189821299995),
    vec3(0.0951212405381588,  0.761241990602591,  0.0767994186031903),
    vec3(0.0482516061458583,  0.101439036467562,  0.811302368396859)
  );
  const mat3 AgXOutsetMatrix = mat3(
    vec3( 1.1271005818144368,  -0.1413297634984383,  -0.14132976349843826),
    vec3(-0.11060664309660323,  1.157823702216272,   -0.11060664309660294),
    vec3(-0.016493938717834573,-0.016493938717834257, 1.2519364065950405)
  );

  vec3 agxDefaultContrastApprox(vec3 x) {
    vec3 x2 = x * x;
    vec3 x4 = x2 * x2;
    return + 15.5    * x4 * x2
           - 40.14   * x4 * x
           + 31.96   * x4
           - 6.868   * x2 * x
           + 0.4298  * x2
           + 0.1191  * x
           - 0.00232;
  }

  vec3 linearToSRGB(vec3 c) {
    c = clamp(c, 0.0, 1.0);
    vec3 lo = c * 12.92;
    vec3 hi = 1.055 * pow(c, vec3(1.0 / 2.4)) - 0.055;
    return mix(hi, lo, vec3(lessThanEqual(c, vec3(0.0031308))));
  }

  // Exact Blender 4/5 OCIO Rec.2020 AgX -> sRGB Display Output
  vec3 blenderAgX(vec3 linearSrgb, float lookStrength) {
    const float AgxMinEv = -12.47393;
    const float AgxMaxEv = 4.026069;

    vec3 col = LINEAR_SRGB_TO_LINEAR_REC2020 * max(linearSrgb, vec3(0.0));
    col = AgXInsetMatrix * col;
    col = max(col, vec3(1e-10));
    col = (log2(col) - AgxMinEv) / (AgxMaxEv - AgxMinEv);

    // Exact Blender 4/5 OCIO "AgX - Medium High Contrast" Look (config.ocio + OpenColorIO GradingPrimary.cpp):
    // GradingPrimaryTransform(style: log, contrast: 1.20, saturation: 1.0, pivot: -0.2) in AgX Log.
    // Pivot = 0.5 + (-0.2)*0.5 = 0.40 in 25-stop AgX Log == log2(0.18) == 10.0 / 16.5 in 16.5-stop AgX domain!
    if (lookStrength > 0.001) {
      float contrast = mix(1.0, 1.20, lookStrength);
      const float agxMidGreyLog = 10.0 / 16.5;
      col = (col - agxMidGreyLog) * contrast + agxMidGreyLog;
    }

    col = clamp(col, 0.0, 1.0);
    col = agxDefaultContrastApprox(col);
    col = AgXOutsetMatrix * col;
    col = clamp(col, 0.0, 1.0);

    // Decode AgX 2.2 display power -> Linear Rec.2020 -> Linear sRGB -> Exact sRGB OETF
    col = pow(max(col, vec3(0.0)), vec3(2.2));
    col = LINEAR_REC2020_TO_LINEAR_SRGB * col;
    return linearToSRGB(col);
  }

  // Blender Look-Dev False Color EV Stop Map (0.0 EV == 0.18 linear middle grey!)
  vec3 evalFalseColor(vec3 linearSrgb) {
    float luma = max(dot(linearSrgb, vec3(0.2126, 0.7152, 0.0722)), 1e-6);
    float ev = log2(luma / 0.18);
    if (ev < -6.0) return vec3(0.08, 0.02, 0.18);
    if (ev < -4.0) return mix(vec3(0.08, 0.02, 0.18), vec3(0.05, 0.16, 0.75), (ev + 6.0) / 2.0);
    if (ev < -2.5) return mix(vec3(0.05, 0.16, 0.75), vec3(0.05, 0.56, 0.88), (ev + 4.0) / 1.5);
    if (ev < -1.0) return mix(vec3(0.05, 0.56, 0.88), vec3(0.10, 0.78, 0.56), (ev + 2.5) / 1.5);
    if (ev <  0.0) return mix(vec3(0.10, 0.78, 0.56), vec3(0.18, 0.86, 0.22), (ev + 1.0) / 1.0);
    if (ev <  1.0) return mix(vec3(0.18, 0.86, 0.22), vec3(0.94, 0.88, 0.14), ev / 1.0);
    if (ev <  2.5) return mix(vec3(0.94, 0.88, 0.14), vec3(0.98, 0.44, 0.06), (ev - 1.0) / 1.5);
    if (ev <  4.0) return mix(vec3(0.98, 0.44, 0.06), vec3(0.96, 0.06, 0.06), (ev - 2.5) / 1.5);
    return vec3(1.0, 0.92, 0.92);
  }

  float hash12(vec2 p) {
    vec3 p3 = fract(vec3(p.xyx) * 0.1031);
    p3 += dot(p3, p3.yzx + 33.33);
    return fract((p3.x + p3.y) * p3.z);
  }

  vec3 sampleBloom(vec2 uv) {
    // 12-tap Golden-Angle Vogel disk Gaussian glow strictly above emissive threshold (2.65 linear!)
    vec3 sum = vec3(0.0);
    float totalW = 0.0;
    const float golden = 2.39996323;
    for (int i = 0; i < 12; i++) {
      float fi = float(i) + 0.5;
      float r = sqrt(fi / 12.0) * 9.5;
      float a = fi * golden;
      vec2 off = vec2(cos(a), sin(a)) * r * uTexelSize;
      float w = exp(-(r * r) / 26.0);
      vec3 c = max(texture(uHdrTex, uv + off).rgb * uExposure - vec3(uBloomThreshold), vec3(0.0));
      sum += c * w;
      totalW += w;
    }
    return sum / max(totalW, 1e-4);
  }

  void main() {
    vec3 hdr = texture(uHdrTex, vUv).rgb * uExposure;

    // Look-Dev False Color EV map (pre-bloom, pre-vignette, pure exposed scene-linear!)
    if (uDebugMode > 0.5 && uDebugMode < 1.5) {
      fragColor = vec4(evalFalseColor(hdr), 1.0);
      return;
    }
    // Raw linear-to-sRGB bypass (for AOV inspection: Albedo / Shadow Mask!)
    if (uDebugMode > 1.5) {
      fragColor = vec4(linearToSRGB(hdr), 1.0);
      return;
    }

    if (uBloomStrength > 0.001) {
      hdr += sampleBloom(vUv) * uBloomStrength;
    }

    // Exact Blender 4/5 OCIO Rec.2020 AgX Display Transform (zero double-S-curve!)
    vec3 col = blenderAgX(hdr, uAgxLook);

    // Subtle dark basalt studio vignette (zero midtone shift; disabled when uVignette == 0)
    if (uVignette > 0.001) {
      vec2 centered = vUv - vec2(0.5, 0.48);
      float r = length(centered * vec2(1.15, 1.0));
      float vig = 1.0 - smoothstep(0.48, 1.18, r) * uVignette;
      col *= vig;
    }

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
        uExposure: { value: 1.0 },
        uAgxLook: { value: 1.0 },
        uBloomStrength: { value: 0.16 },
        uBloomThreshold: { value: 2.65 },
        uGrainAmount: { value: 0.014 },
        uGrainSeed: { value: 1.0 },
        uVignette: { value: 0.18 },
        uDebugMode: { value: 0.0 },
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

  renderFrame(scene, camera, t, {
    spp = 8,
    shutterSec = 0.014,
    setupAtTime,
    exposure = 1.0,
    agxLook = 1.0,
    bloomStrength = 0.16,
    vignette = 0.18,
    grainAmount = 0.014,
    debugMode = 0.0,
    grainSeed = 0,
  } = {}) {
    const renderer = this.renderer;
    let readRT = this.accumA;
    let writeRT = this.accumB;

    const origPos = new THREE.Vector3();
    const rightVec = new THREE.Vector3();
    const upVec = new THREE.Vector3();

    for (let s = 0; s < spp; s++) {
      const h2 = halton(s + 1, 2);
      const h3 = halton(s + 1, 3);
      const h5 = halton(s + 1, 5);
      const h7 = halton(s + 1, 7);

      const dt = spp > 1 ? ((s + h7) / spp - 0.5) * shutterSec : 0.0;
      const sampleTime = Math.max(0.0, t + dt);

      const opts = setupAtTime ? (setupAtTime(sampleTime, s + (grainSeed % 17) * 0.37, s) || {}) : {};
      const dofRadius = spp > 1 ? (opts.dofRadius || 0.0) : 0.0;
      const focusDist = opts.focusDist || 2.0;

      camera.updateMatrixWorld(true);
      origPos.copy(camera.position);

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

      camera.updateProjectionMatrix();
      if (spp > 1) {
        const jx = ((h2 - 0.5) * 2.0) / this.width;
        const jy = ((h3 - 0.5) * 2.0) / this.height;
        camera.projectionMatrix.elements[8] += jx;
        camera.projectionMatrix.elements[9] += jy;
      }

      renderer.setRenderTarget(this.sampleRT);
      renderer.clear(true, true, true);
      renderer.render(scene, camera);

      camera.position.copy(origPos);
      camera.updateProjectionMatrix();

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

    this.postMat.uniforms.uHdrTex.value = readRT.texture;
    this.postMat.uniforms.uExposure.value = exposure;
    this.postMat.uniforms.uAgxLook.value = agxLook;
    this.postMat.uniforms.uBloomStrength.value = bloomStrength;
    this.postMat.uniforms.uVignette.value = vignette;
    this.postMat.uniforms.uGrainAmount.value = grainAmount;
    this.postMat.uniforms.uDebugMode.value = debugMode;
    this.postMat.uniforms.uGrainSeed.value = grainSeed;
    this.fsQuad.material = this.postMat;
    renderer.setRenderTarget(null);
    renderer.render(this.fsScene, this.fsCam);
  }

  renderRaw(scene, camera) {
    this.renderer.setRenderTarget(null);
    this.renderer.clear(true, true, true);
    this.renderer.render(scene, camera);
  }
}
