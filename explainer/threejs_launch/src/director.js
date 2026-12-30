import * as THREE from 'three';
import {
  createHewnCylinderGeometry,
  createHewnBoxGeometry,
  createHewnFloorGeometry,
  createSlopedBoulderGeometry,
  bakeBoulderObjectMap,
  createDisplacedColumnGeometry,
  createSliceCapGeometry,
  sampleHeightBilinear,
} from './hewn_geometry.js';
import {
  createHewnMaterial,
  createBoulderContactMaterial,
  createWireframeShellMaterial,
  defaultBasaltLights,
} from './materials.js';
import {
  drawCaption3,
  drawSourceBadge,
  drawB04Telemetry,
  drawCutawayDiagram,
  drawB09CyclesLoupe,
  drawB10BlenderProofInset,
  drawB12HonestCatch,
  drawB13BlenderUI,
  drawB14EndCard,
} from './hud_overlay.js';

const clamp = (x, lo = 0, hi = 1) => Math.min(hi, Math.max(lo, x));
const smooth = (u) => {
  const x = clamp(u);
  return x * x * (3 - 2 * x);
};
const easeInOut = (u) => {
  const x = clamp(u);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
};
const lerp = (a, b, t) => a + (b - a) * t;
const p3 = (u) => 1 - Math.pow(1 - clamp(u), 3);

const C_ORANGE = '#EA855D';
const C_SKY = '#8FC6E8';

/**
 * Infinite Basalt Studio Backdrop + Vertical Architectural Silver-Slate Mist Shaft
 * peaking tightly behind the backlit rim for 10:1 figure-ground edge separation!
 */
function createStudioBackdrop() {
  const geo = new THREE.PlaneGeometry(2, 2);
  const mat = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    depthTest: false,
    depthWrite: false,
    uniforms: {
      uMistCenter: { value: new THREE.Vector2(0.60, 0.50) },
      uMistRadius: { value: new THREE.Vector2(0.22, 0.48) },
      uMistIntensity: { value: 0.58 },
      uAmberGlow: { value: 0.22 },
      uAspect: { value: 16 / 9 },
    },
    vertexShader: /* glsl */ `
      out vec2 vUv;
      void main() {
        vUv = uv;
        gl_Position = vec4(position.xy, 0.9999, 1.0);
      }
    `,
    fragmentShader: /* glsl */ `
      precision highp float;
      in vec2 vUv;
      uniform vec2 uMistCenter;
      uniform vec2 uMistRadius;
      uniform float uMistIntensity;
      uniform float uAmberGlow;
      uniform float uAspect;
      out vec4 fragColor;

      float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      float noise(vec2 p) {
        vec2 i = floor(p), f = fract(p);
        f = f * f * (3.0 - 2.0 * f);
        return mix(
          mix(hash(i), hash(i + vec2(1,0)), f.x),
          mix(hash(i + vec2(0,1)), hash(i + vec2(1,1)), f.x),
          f.y
        );
      }
      float fbm(vec2 p) {
        float v = 0.0, a = 0.5;
        for (int i = 0; i < 4; i++) {
          v += a * noise(p);
          p = p * 2.05 + vec2(13.1, 7.7);
          a *= 0.5;
        }
        return v;
      }

      void main() {
        // Obsidian architectural basalt void
        vec2 dc = (vUv - vec2(0.5, 0.46)) * vec2(1.0, 1.15);
        float radial = clamp(length(dc) * 1.15, 0.0, 1.0);
        vec3 base = mix(vec3(0.015, 0.019, 0.026), vec3(0.005, 0.007, 0.010), radial);

        // Tall vertical architectural silver-slate rim light mist shaft (#8CB4D4 linear)
        vec2 md = (vUv - uMistCenter) / max(uMistRadius, vec2(0.05));
        float mDist = length(md);
        float billow = 0.72 + 0.52 * fbm(vUv * vec2(6.5 * uAspect, 2.2) + vec2(1.4, 0.5));
        float mist = exp(-mDist * mDist * 1.55) * billow * uMistIntensity;
        vec3 coolMist = vec3(0.24, 0.40, 0.58) * mist;

        // Subtle warm 3200K grazing rim flare kissing the rock edge
        vec2 ad = (vUv - (uMistCenter + vec2(-0.06, 0.02))) / (uMistRadius * 0.78);
        float amber = exp(-dot(ad, ad) * 2.2) * (0.72 + 0.38 * billow) * uAmberGlow;
        vec3 warmLeak = vec3(0.58, 0.28, 0.11) * amber;

        fragColor = vec4(base + coolMist + warmLeak, 1.0);
      }
    `,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.frustumCulled = false;
  mesh.renderOrder = -1000;
  return { mesh, mat };
}

/**
 * Honed Damp Matte Basalt Gallery Plinth with smooth alpha fade into studio infinity
 * (ZERO hard 1998 CG horizon line!).
 */
function createBasaltPlinth() {
  const geo = new THREE.PlaneGeometry(14, 14);
  geo.rotateX(-Math.PI / 2);
  const mat = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    transparent: true,
    depthWrite: true,
    uniforms: {
      uShadowPos: { value: new THREE.Vector3(0, 0, 0) },
      uShadowRadius: { value: 0.45 },
      uKeyDir: { value: defaultBasaltLights().keyDir },
    },
    vertexShader: /* glsl */ `
      out vec3 vWorldPos;
      void main() {
        vec4 wp = modelMatrix * vec4(position, 1.0);
        vWorldPos = wp.xyz;
        gl_Position = projectionMatrix * viewMatrix * wp;
      }
    `,
    fragmentShader: /* glsl */ `
      precision highp float;
      in vec3 vWorldPos;
      uniform vec3 uShadowPos;
      uniform float uShadowRadius;
      uniform vec3 uKeyDir;
      out vec4 fragColor;

      float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
      float noise(vec2 p) {
        vec2 i = floor(p), f = fract(p);
        f = f * f * (3.0 - 2.0 * f);
        return mix(mix(hash(i), hash(i+vec2(1,0)), f.x), mix(hash(i+vec2(0,1)), hash(i+vec2(1,1)), f.x), f.y);
      }

      void main() {
        vec3 V = normalize(cameraPosition - vWorldPos);
        float n1 = noise(vWorldPos.xz * 3.8);
        float n2 = noise(vWorldPos.xz * 14.5);
        float damp = 0.65 + 0.35 * (n1 * 0.7 + n2 * 0.3);

        vec3 base = vec3(0.012, 0.015, 0.020) * damp;
        float fres = pow(1.0 - max(V.y, 0.0), 4.0);
        vec3 R = reflect(-V, vec3(0.0, 1.0, 0.0));
        float keySpec = pow(max(dot(R, normalize(uKeyDir)), 0.0), 16.0) * 0.22 * damp;
        vec3 col = base + vec3(0.16, 0.25, 0.36) * fres * 0.22 + vec3(0.85, 0.46, 0.22) * keySpec;

        float d = length(vWorldPos.xz - uShadowPos.xz);
        float occ = smoothstep(uShadowRadius * 0.35, uShadowRadius * 1.45, d);
        col *= (0.20 + 0.80 * occ);

        // Smooth alpha fade into basalt studio void -> ZERO horizon line!
        float dist = length(vWorldPos.xz);
        float alpha = smoothstep(4.6, 1.35, dist);
        if (alpha < 0.004) discard;
        fragColor = vec4(col, alpha);
      }
    `,
  });
  const mesh = new THREE.Mesh(geo, mat);
  return { mesh, mat };
}

function findBestNotchProfile(heightData, heightSize, uvScale = [2.0, 1.5915]) {
  let bestV = 0.52;
  let bestVar = -1;
  for (let vi = 30; vi <= 70; vi++) {
    const v = vi / 100.0;
    let minH = 1, maxH = 0, sum = 0;
    const vals = [];
    for (let i = 0; i < 128; i++) {
      const h = sampleHeightBilinear(heightData, heightSize, (i / 128) * uvScale[0], v * uvScale[1]);
      vals.push(h);
      if (h < minH) minH = h;
      if (h > maxH) maxH = h;
      sum += h;
    }
    const mean = sum / 128;
    const variance = vals.reduce((acc, x) => acc + (x - mean) ** 2, 0) / 128;
    const score = (maxH - minH) * 0.6 + Math.sqrt(variance);
    if (score > bestVar) { bestVar = score; bestV = v; }
  }

  const profile = new Float32Array(128);
  for (let i = 0; i < 128; i++) {
    const u = 0.14 + (i / 127) * 0.34;
    const raw = sampleHeightBilinear(heightData, heightSize, u * uvScale[0], bestV * uvScale[1]);
    profile[i] = clamp((raw - 0.18) / 0.78, 0.02, 0.99);
  }
  return { bestV, profile };
}

/**
 * Projects the EXACT perspective-tangent right silhouette edge of a vertical smooth cylinder
 * (center `(0, y, 0)`, radius `R`) to screen fraction `xFrac ∈ [0, 1]`!
 * Guarantees 0.1 px pixel-exact alignment for B03 orange rim trace & B12 smooth-tube boundary!
 */
export function projectCylinderRightLimbX(camera, radius = 0.24, yWorld = 0.0) {
  camera.updateMatrixWorld(true);
  camera.updateProjectionMatrix();
  const cx = camera.position.x, cz = camera.position.z;
  const d = Math.hypot(cx, cz);
  if (d <= radius * 1.01) return 0.65;
  // Angle from cylinder center to camera in XZ plane
  const phi = Math.atan2(cx, cz);
  // Perspective tangent angle: cos(alpha) = R / d -> right-hand silhouette tangent point on circle
  const alpha = Math.acos(radius / d);
  // Camera right vector in XZ points along (cos(phi), -sin(phi)) -> phi + alpha is right tangent!
  const thR = phi + alpha;
  const ptR = new THREE.Vector3(Math.sin(thR) * radius, yWorld, Math.cos(thR) * radius);
  const ndcR = ptR.project(camera);
  // Double-check both tangents & pick the rightmost screen X!
  const thL = phi - alpha;
  const ptL = new THREE.Vector3(Math.sin(thL) * radius, yWorld, Math.cos(thL) * radius);
  const ndcL = ptL.project(camera);
  return Math.max(ndcR.x, ndcL.x) * 0.5 + 0.5;
}

export function projectWorldPointScreen(camera, pt) {
  camera.updateMatrixWorld(true);
  camera.updateProjectionMatrix();
  const p = pt.clone().project(camera);
  return { x: p.x * 0.5 + 0.5, y: 0.5 - p.y * 0.5 };
}

export class HewnFilmDirector {
  constructor(packs, dummies, proofImgs) {
    this.packs = packs;
    this.dummies = dummies;
    this.proofImgs = proofImgs;
    this.lights = defaultBasaltLights();

    this.scene = new THREE.Scene();
    this.backdrop = createStudioBackdrop();
    this.scene.add(this.backdrop.mesh);

    this.plinth = createBasaltPlinth();
    this.plinth.mesh.position.y = -0.75;
    this.scene.add(this.plinth.mesh);

    const { bestV, profile } = findBestNotchProfile(packs.stone.heightData, packs.stone.heightSize);
    this.sliceV = bestV;
    this.sliceProfile = profile;

    this._buildHeroColumn();
    this._buildContactStage();
    this._buildSharpCornerBlock();
    this._buildTrioGallery();
    this._buildThumbnailTwinStage();

    // Reusable Object Map + pose cache (2.5x faster during Halton multi-sampling!)
    this.objMapSize = 144;
    this.objMapBuf = new Float32Array(this.objMapSize * this.objMapSize * 4);
    this.objMapTex = new THREE.DataTexture(
      this.objMapBuf, this.objMapSize, this.objMapSize, THREE.RGBAFormat, THREE.FloatType
    );
    this.objMapTex.minFilter = THREE.LinearFilter;
    this.objMapTex.magFilter = THREE.LinearFilter;
    this.objMapTex.wrapS = THREE.ClampToEdgeWrapping;
    this.objMapTex.wrapT = THREE.ClampToEdgeWrapping;
    this.objMapTex.generateMipmaps = false;
    this.objMapTex.flipY = false;
    this._lastObjKey = '';
    this._lastObjBox = new THREE.Vector4(0, 0, 1, 1);

    this.pebbleFloorMat.uniforms.uObjMap.value = this.objMapTex;
    this.pebbleFloorMat.uniforms.uObjMapSize.value.set(this.objMapSize, this.objMapSize);
    this.trioPebbleMat.uniforms.uObjMap.value = this.objMapTex;
    this.trioPebbleMat.uniforms.uObjMapSize.value.set(this.objMapSize, this.objMapSize);
  }

  _updateCachedObjectMap(opts) {
    const key = [
      Math.round(opts.boulderPos.x * 2000),
      Math.round(opts.boulderPos.y * 2000),
      Math.round(opts.boulderPos.z * 2000),
      Math.round((opts.boulderRotY || 0) * 1000),
      Math.round((opts.boulderScale || 1) * 1000),
      Math.round((opts.floorW || 2.4) * 100),
    ].join('|');
    if (key === this._lastObjKey) return this._lastObjBox;
    const baked = bakeBoulderObjectMap({ ...opts, size: this.objMapSize, outBuffer: this.objMapBuf });
    this.objMapTex.needsUpdate = true;
    this._lastObjKey = key;
    this._lastObjBox.copy(baked.uvBox);
    return this._lastObjBox;
  }

  _buildHeroColumn() {
    this.heroGroup = new THREE.Group();
    this.scene.add(this.heroGroup);

    // 1. Primary 8K smooth cylinder (R=0.24m, H=1.50m, 128x32 = 8,192 tris)
    this.cylGeo = createHewnCylinderGeometry(0.24, 1.50, 128, 32);
    this.stoneMat = createHewnMaterial(this.packs.stone, this.dummies, {
      depth: 0.062,
      uvScale: [2.0, 1.5915],
      tile: 1.0,
      steps: 56,
      refineSteps: 4,
      shadowSteps: 12,
      shadowSoftness: 0.14,
      shadowStrength: 0.94,
      roughScale: 0.86,
      albedoTint: 0.84,
      albedoColor: [0.90, 0.91, 0.95],
      specBoost: 1.25,
      lights: this.lights,
    });
    this.stoneMesh = new THREE.Mesh(this.cylGeo, this.stoneMat);
    this.heroGroup.add(this.stoneMesh);

    // 2. Pass-2 Outer Smooth Wireframe Shell (R + 0.8mm, razor-slim 1.05px Apple/Linear finesse!)
    const wireGeo = createHewnCylinderGeometry(0.2408, 1.50, 64, 24);
    this.wireMat = createWireframeShellMaterial({
      gridFreq: [48, 22],
      color: 0x8fc6e8,
      opacity: 0.82,
      lineWidth: 1.05,
      fillAlpha: 0.025,
    });
    this.wireMesh = new THREE.Mesh(wireGeo, this.wireMat);
    this.wireMesh.visible = false;
    this.heroGroup.add(this.wireMesh);

    // 3. B04 High-Res Displaced Reference Mesh (360 x 220 + full tangent-space Normal Map + GGX!)
    const dispGeo = createDisplacedColumnGeometry(this.packs.stone.heightData, this.packs.stone.heightSize, {
      radius: 0.24,
      height: 1.50,
      radialSegs: 360,
      heightSegs: 220,
      depth: 0.062,
      uvScale: [2.0, 1.5915],
      outwardBias: 0.0,
    });
    this.dispMat = this._createDisplacedPbrMat(this.packs.stone, [2.0, 1.5915]);
    this.dispColumnMesh = new THREE.Mesh(dispGeo, this.dispMat);
    this.dispColumnMesh.visible = false;
    this.heroGroup.add(this.dispColumnMesh);

    this.denseWireMat = createWireframeShellMaterial({
      gridFreq: [280, 180],
      color: 0xea855d,
      opacity: 0.72,
      lineWidth: 0.95,
      fillAlpha: 0.025,
    });
    this.denseWireMesh = new THREE.Mesh(dispGeo, this.denseWireMat);
    this.denseWireMesh.scale.setScalar(1.0018);
    this.denseWireMesh.visible = false;
    this.heroGroup.add(this.denseWireMesh);

    // 4. B05 Live 3D Horizontal Cross-Section Cap (built from REAL 16-bit stone heightmap!)
    const { carvedGeo, hatchGeo } = createSliceCapGeometry(this.packs.stone.heightData, this.packs.stone.heightSize, {
      radius: 0.24,
      depth: 0.062,
      uvScale: [2.0, 1.5915],
      vSlice: this.sliceV,
      segments: 384,
      extrudeT: 1.0,
    });
    this.sliceCapGroup = new THREE.Group();
    this.sliceCapGroup.add(new THREE.Mesh(carvedGeo, new THREE.MeshBasicMaterial({ color: 0x4b443b, side: THREE.DoubleSide })));
    this.sliceCapGroup.add(new THREE.Mesh(hatchGeo, new THREE.MeshBasicMaterial({ color: 0xa83e1a, transparent: true, opacity: 0.45, side: THREE.DoubleSide })));
    const ringGeo = new THREE.RingGeometry(0.241, 0.248, 128);
    ringGeo.rotateX(-Math.PI / 2);
    this.sliceCapGroup.add(new THREE.Mesh(ringGeo, new THREE.MeshBasicMaterial({ color: 0xf2f3f5, side: THREE.DoubleSide })));
    this.sliceCapGroup.visible = false;
    this.heroGroup.add(this.sliceCapGroup);

    // 5. B11b Material Wave Twins (gnarled bark + weathered brick running exact Hewn math!)
    this.barkMat = createHewnMaterial(this.packs.bark, this.dummies, {
      depth: 0.056,
      uvScale: [2.2, 1.8],
      steps: 52,
      refineSteps: 3,
      shadowSteps: 12,
      albedoTint: 1.08,
      roughScale: 0.90,
      lights: this.lights,
    });
    this.barkMesh = new THREE.Mesh(this.cylGeo, this.barkMat);
    this.barkMesh.visible = false;
    this.heroGroup.add(this.barkMesh);

    this.brickMat = createHewnMaterial(this.packs.brick, this.dummies, {
      depth: 0.052,
      uvScale: [2.2, 1.7],
      steps: 52,
      refineSteps: 3,
      shadowSteps: 12,
      albedoTint: 1.02,
      roughScale: 0.86,
      lights: this.lights,
    });
    this.brickMesh = new THREE.Mesh(this.cylGeo, this.brickMat);
    this.brickMesh.visible = false;
    this.heroGroup.add(this.brickMesh);

    // 6. B12 Honest Catch Outward-Displaced Upper Half (crisp 360x220 + full normal map!)
    const outwardGeo = createDisplacedColumnGeometry(this.packs.stone.heightData, this.packs.stone.heightSize, {
      radius: 0.24,
      height: 1.50,
      radialSegs: 360,
      heightSegs: 220,
      depth: 0.062,
      uvScale: [2.0, 1.5915],
      outwardBias: 0.56,
    });
    this.outwardMat = this._createDisplacedPbrMat(this.packs.stone, [2.0, 1.5915], { clipBelowY: 0.02 });
    this.outwardMesh = new THREE.Mesh(outwardGeo, this.outwardMat);
    this.outwardMesh.visible = false;
    this.heroGroup.add(this.outwardMesh);
  }

  /**
   * Full GGX Cook-Torrance + derivative tangent-space Normal Map + Studio Softbox IBL
   * for displaced meshes (B04 & B12 top half) so detail matches Hewn 1:1!
   */
  _createDisplacedPbrMat(pack, uvScale, { clipBelowY = -100 } = {}) {
    return new THREE.ShaderMaterial({
      glslVersion: THREE.GLSL3,
      uniforms: {
        uBaseMap: { value: pack.diff },
        uNormalMap: { value: pack.nor },
        uRoughMap: { value: pack.rough },
        uAoMap: { value: pack.ao },
        uUvScale: { value: new THREE.Vector2(...uvScale) },
        uClipBelowY: { value: clipBelowY },
        uKeyDir: { value: this.lights.keyDir.clone() },
        uKeyColor: { value: this.lights.keyColor.clone() },
        uFillDir: { value: this.lights.fillDir.clone() },
        uFillColor: { value: this.lights.fillColor.clone() },
        uTopDir: { value: this.lights.topDir.clone() },
        uTopColor: { value: this.lights.topColor.clone() },
        uAmbientColor: { value: this.lights.ambientColor.clone() },
      },
      vertexShader: /* glsl */ `
        out vec3 vWorldPos;
        out vec3 vWorldNormal;
        out vec2 vUv;
        void main() {
          vec4 wp = modelMatrix * vec4(position, 1.0);
          vWorldPos = wp.xyz;
          vWorldNormal = normalize(mat3(modelMatrix) * normal);
          vUv = uv;
          gl_Position = projectionMatrix * viewMatrix * wp;
        }
      `,
      fragmentShader: /* glsl */ `
        precision highp float;
        in vec3 vWorldPos;
        in vec3 vWorldNormal;
        in vec2 vUv;
        uniform sampler2D uBaseMap;
        uniform sampler2D uNormalMap;
        uniform sampler2D uRoughMap;
        uniform sampler2D uAoMap;
        uniform vec2 uUvScale;
        uniform float uClipBelowY;
        uniform vec3 uKeyDir, uKeyColor, uFillDir, uFillColor, uTopDir, uTopColor, uAmbientColor;
        out vec4 fragColor;
        const float PI = 3.14159265359;

        float D_GGX(float NoH, float a2) { float d = (NoH*NoH)*(a2-1.0)+1.0; return a2 / max(PI*d*d, 1e-6); }
        float G_Smith(float NoV, float NoL, float r) { float k=(r+1.0)*(r+1.0)*0.125; return (NoV/(NoV*(1.0-k)+k))*(NoL/(NoL*(1.0-k)+k)); }
        vec3 F_Schlick(float VoH, vec3 F0) { return F0 + (1.0 - F0) * pow(clamp(1.0 - VoH, 0.0, 1.0), 5.0); }
        vec3 evalDirect(vec3 N, vec3 V, vec3 L, vec3 rad, vec3 alb, float rough, vec3 F0) {
          float NoL = max(dot(N, L), 0.0); if (NoL <= 0.0) return vec3(0.0);
          float NoV = max(dot(N, V), 0.001); vec3 H = normalize(V + L);
          float a = max(rough * rough, 0.02);
          vec3 F = F_Schlick(max(dot(V, H), 0.0), F0);
          return ((vec3(1.0) - F) * alb / PI + (D_GGX(max(dot(N,H),0.0), a*a) * G_Smith(NoV, NoL, rough) * F) / max(4.0*NoV*NoL, 1e-5)) * rad * NoL;
        }

        void main() {
          if (vWorldPos.y < uClipBelowY) discard;
          vec2 uv = vUv * uUvScale;
          vec3 geoN = normalize(vWorldNormal);
          vec3 V = normalize(cameraPosition - vWorldPos);

          // Exact derivative tangent-space normal map perturbation (fixes blurry B04/B12!)
          vec3 dp1 = dFdx(vWorldPos), dp2 = dFdy(vWorldPos);
          vec2 duv1 = dFdx(uv), duv2 = dFdy(uv);
          vec3 T = normalize(dp1 * duv2.y - dp2 * duv1.y + vec3(1e-7));
          T = normalize(T - geoN * dot(T, geoN));
          vec3 B = cross(geoN, T);
          vec3 nTex = texture(uNormalMap, uv).rgb * 2.0 - 1.0;
          vec3 N = normalize(T * nTex.x + B * nTex.y + geoN * nTex.z);

          vec3 alb = texture(uBaseMap, uv).rgb * 0.84 * vec3(0.90, 0.91, 0.95);
          float ao = mix(1.0, texture(uAoMap, uv).r, 0.88);
          float rough = clamp(texture(uRoughMap, uv).r * 0.86, 0.12, 0.95);
          vec3 F0 = vec3(0.05);
          vec3 Lk = normalize(uKeyDir);

          vec3 col = evalDirect(N, V, Lk, uKeyColor, alb, rough, F0);
          col += evalDirect(N, V, normalize(uFillDir), uFillColor, alb, rough, F0) * (0.42 + 0.58 * ao);
          col += evalDirect(N, V, normalize(uTopDir), uTopColor, alb, rough, F0) * ao;
          col += alb * mix(vec3(0.014,0.018,0.026), vec3(0.068,0.088,0.12), N.y*0.5+0.5) * uAmbientColor * ao;

          vec3 R = reflect(-V, N);
          float sl = mix(18.0, 3.2, rough);
          col += (vec3(0.24,0.36,0.52)*pow(max(dot(R,normalize(vec3(-0.55,0.58,0.58))),0.0),sl)
                + vec3(0.98,0.54,0.24)*pow(max(dot(R,Lk),0.0),sl*1.35)) * mix(0.32,0.03,rough) * ao;
          fragColor = vec4(col, 1.0);
        }
      `,
    });
  }

  _buildContactStage() {
    this.contactGroup = new THREE.Group();
    this.contactGroup.visible = false;
    this.scene.add(this.contactGroup);

    // Literal 2-triangle wet river-pebble floor (2.4m x 2.4m, radial feather -> ZERO hard carpet edge!)
    this.pebbleFloorW = 2.4;
    this.pebbleFloorGeo = createHewnFloorGeometry(this.pebbleFloorW, this.pebbleFloorW);
    this.pebbleFloorMat = createHewnMaterial(this.packs.pebbles, this.dummies, {
      depth: 0.058,
      uvScale: [3.6, 3.6],
      tile: 1.0,
      steps: 48,
      refineSteps: 3,
      shadowSteps: 10,
      shadowSoftness: 0.16,
      shadowStrength: 0.88,
      roughScale: 0.42, // glistening wet river pebbles!
      albedoTint: 0.82,
      albedoColor: [0.92, 0.94, 0.98],
      specBoost: 2.0,
      edgeFeather: 0.32,
      lights: this.lights,
    });
    this.pebbleFloorMesh = new THREE.Mesh(this.pebbleFloorGeo, this.pebbleFloorMat);
    this.contactGroup.add(this.pebbleFloorMesh);

    // Sub-relief soil plane strictly BELOW floorY - depth (-0.058m -> sits at y = -0.115m!)
    // So Object Map cutouts NEVER hit a black box above the sunk boulder!
    const soilGeo = new THREE.PlaneGeometry(2.2, 2.2);
    soilGeo.rotateX(-Math.PI / 2);
    const soilMesh = new THREE.Mesh(soilGeo, new THREE.MeshBasicMaterial({ color: 0x1a1714 }));
    soilMesh.position.y = -0.115;
    this.contactGroup.add(soilMesh);

    // Crisp fractured quarry boulder (`dot(N, up) > 0.35`, vertical solid root, zero black void!)
    this.boulderGeo = createSlopedBoulderGeometry(96, 40);
    this.boulderMat = createBoulderContactMaterial(this.packs.boulder, this.packs.pebbles, {
      floorY: 0.0,
      floorW: this.pebbleFloorW,
      floorD: this.pebbleFloorW,
      floorDepth: 0.058,
      floorUvScale: [3.6, 3.6],
      blendHeight: 0.088,
      coverage: 0.86,
      slopeMin: 0.35,
      grainSize: 0.013,
      lights: this.lights,
    });
    this.boulderMesh = new THREE.Mesh(this.boulderGeo, this.boulderMat);
    this.contactGroup.add(this.boulderMesh);
  }

  _buildSharpCornerBlock() {
    this.sharpGroup = new THREE.Group();
    this.sharpGroup.visible = false;
    this.scene.add(this.sharpGroup);

    // Literal 12-triangle sharp 90° masonry block with exact `bakeSharpEdges()` RGBA32F CSG table!
    const { geometry, edgeTex } = createHewnBoxGeometry(0.46, 0.56, 0.46);
    this.sharpBoxGeo = geometry;
    this.sharpEdgeTex = edgeTex;
    this.sharpMat = createHewnMaterial(this.packs.stone, this.dummies, {
      edgeTex,
      depth: 0.040, // crisp outer rims, deep 90° corner interlocking!
      uvScale: [1.35, 1.55],
      tile: 1.0,
      steps: 64,
      refineSteps: 4,
      shadowSteps: 12,
      shadowSoftness: 0.14,
      shadowStrength: 0.94,
      roughScale: 0.86,
      albedoTint: 0.86,
      albedoColor: [0.90, 0.91, 0.95],
      specBoost: 1.25,
      lights: this.lights,
    });
    this.sharpMesh = new THREE.Mesh(this.sharpBoxGeo, this.sharpMat);
    this.sharpGroup.add(this.sharpMesh);

    // Anti-aliased Pass-2 wireframe box shell (replaces aliased 1px LineBasicMaterial!)
    this.sharpWireMat = createWireframeShellMaterial({
      gridFreq: [1, 1],
      color: 0x8fc6e8,
      opacity: 0.0,
      lineWidth: 1.15,
      fillAlpha: 0.0,
    });
    this.sharpWireMesh = new THREE.Mesh(new THREE.BoxGeometry(0.463, 0.563, 0.463), this.sharpWireMat);
    this.sharpGroup.add(this.sharpWireMesh);
  }

  _buildTrioGallery() {
    this.trioGroup = new THREE.Group();
    this.trioGroup.visible = false;
    this.scene.add(this.trioGroup);

    // Composed cleanly into the RIGHT 62% of frame so left-third `Hewn` CTA sits over calm dark basalt!
    this.trioCol = new THREE.Mesh(this.cylGeo, this.stoneMat);
    this.trioCol.position.set(0.68, 0.56, -0.34);
    this.trioCol.rotation.y = 0.65;
    this.trioGroup.add(this.trioCol);

    this.trioColWire = new THREE.Mesh(createHewnCylinderGeometry(0.241, 1.50, 48, 20), this.wireMat);
    this.trioColWire.position.copy(this.trioCol.position);
    this.trioColWire.rotation.copy(this.trioCol.rotation);
    this.trioGroup.add(this.trioColWire);

    this.trioBox = new THREE.Mesh(this.sharpBoxGeo, this.sharpMat);
    this.trioBox.position.set(0.14, 0.22, -0.04);
    this.trioBox.scale.setScalar(0.80);
    this.trioBox.rotation.y = 0.56;
    this.trioGroup.add(this.trioBox);

    this.trioPebbleMat = this.pebbleFloorMat.clone();
    this.trioPebbleMat.transparent = true;
    this.trioPebbleMat.uniforms.uEdgeFeather.value = 0.36;
    this.trioPebbleMat.uniforms.uUvScale.value.set(2.4, 2.4);
    this.trioPebbleMat.onBeforeRender = (_r, _s, _c, _g, obj) => {
      obj.updateMatrixWorld();
      this.trioPebbleMat.uniforms.uModelMatrix.value.copy(obj.matrixWorld);
      this.trioPebbleMat.uniforms.uInvModelMatrix.value.copy(obj.matrixWorld).invert();
      this.trioPebbleMat.uniforms.uWorldNormalMatrix.value.getNormalMatrix(obj.matrixWorld);
    };
    this.trioTray = new THREE.Mesh(createHewnFloorGeometry(1.30, 1.30), this.trioPebbleMat);
    this.trioTray.position.set(0.56, 0.005, 0.34);
    this.trioGroup.add(this.trioTray);

    this.trioBoulder = new THREE.Mesh(this.boulderGeo, this.boulderMat);
    this.trioBoulder.position.set(0.56, -0.022, 0.34);
    this.trioBoulder.rotation.y = 0.35; // exact match to baked Object Map rotation!
    this.trioBoulder.scale.setScalar(0.82);
    this.trioGroup.add(this.trioBoulder);
  }

  /**
   * Dedicated twin-column stage for Thumbnail T2 (`SPOT THE FAKE.`):
   * Left column = Plain POM (`uCurvatureWeight = 0.0`, dead-smooth right rim at x = 38%)
   * Right column = Exact Hewn (`uCurvatureWeight = 1.0`, deep jagged left rim at x = 62%)
   * Both flanking a luminous central cool silver-slate mist channel!
   */
  _buildThumbnailTwinStage() {
    this.twinGroup = new THREE.Group();
    this.twinGroup.visible = false;
    this.scene.add(this.twinGroup);

    this.twinPlainMat = createHewnMaterial(this.packs.stone, this.dummies, {
      depth: 0.068,
      uvScale: [2.0, 1.5915],
      curvatureWeight: 0.0,
      steps: 56,
      refineSteps: 4,
      shadowSteps: 12,
      lights: this.lights,
    });
    this.twinHewnMat = createHewnMaterial(this.packs.stone, this.dummies, {
      depth: 0.068,
      uvScale: [2.0, 1.5915],
      curvatureWeight: 1.0,
      steps: 56,
      refineSteps: 4,
      shadowSteps: 12,
      lights: this.lights,
    });

    this.twinLeft = new THREE.Mesh(this.cylGeo, this.twinPlainMat);
    this.twinLeft.position.set(-0.34, 0, 0);
    this.twinLeft.rotation.y = 0.42;
    this.twinGroup.add(this.twinLeft);

    this.twinRight = new THREE.Mesh(this.cylGeo, this.twinHewnMat);
    this.twinRight.position.set(0.34, 0, 0);
    this.twinRight.rotation.y = 0.42 + Math.PI; // bold notch faces LEFT into center mist!
    this.twinGroup.add(this.twinRight);
  }

  _hideAllGroups() {
    this.heroGroup.visible = false;
    this.contactGroup.visible = false;
    this.sharpGroup.visible = false;
    this.trioGroup.visible = false;
    this.twinGroup.visible = false;

    this.stoneMesh.visible = true;
    this.wireMesh.visible = false;
    this.dispColumnMesh.visible = false;
    this.denseWireMesh.visible = false;
    this.sliceCapGroup.visible = false;
    this.barkMesh.visible = false;
    this.brickMesh.visible = false;
    this.outwardMesh.visible = false;

    const su = this.stoneMat.uniforms;
    su.uCurvatureWeight.value = 1.0;
    su.uDepth.value = 0.062;
    su.uPeelY.value = 100.0;
    su.uPeelX.value = -100.0;
    su.uCutY.value = 100.0;
    su.uCutGlow.value = 1.0;
    su.uSplitEnabled.value = 0.0;
    su.uMorphMode.value = 0.0;
    su.uFloorGridAlpha.value = 0.0;
    this.wireMat.uniforms.uMaxX.value = 100.0;
    this.barkMat.uniforms.uMorphMode.value = 0.0;
    this.brickMat.uniforms.uMorphMode.value = 0.0;
    this.sharpMat.uniforms.uPeelY.value = 100.0;
    this.pebbleFloorMat.uniforms.uFloorGridAlpha.value = 0.0;
    this.pebbleFloorMat.uniforms.uContactShadowRad.value = 0.0;
    this.boulderMat.uniforms.uFloatTraceAlpha.value = 0.0;
  }

  _syncLightDirs() {
    for (const m of [
      this.stoneMat, this.pebbleFloorMat, this.sharpMat,
      this.barkMat, this.brickMat, this.trioPebbleMat,
      this.twinPlainMat, this.twinHewnMat,
    ]) {
      m.uniforms.uKeyDir.value.copy(this.lights.keyDir);
    }
    this.boulderMat.uniforms.uKeyDir.value.copy(this.lights.keyDir);
    this.dispMat.uniforms.uKeyDir.value.copy(this.lights.keyDir);
    this.outwardMat.uniforms.uKeyDir.value.copy(this.lights.keyDir);
    this.plinth.mat.uniforms.uKeyDir.value.copy(this.lights.keyDir);
  }

  _setColumnOrbit(camera, angleRad, dist, camY, lookRight, lookY, fov) {
    camera.fov = fov;
    const rx = Math.cos(angleRad);
    const rz = -Math.sin(angleRad);
    const tx = rx * lookRight;
    const tz = rz * lookRight;
    camera.position.set(
      tx + Math.sin(angleRad) * dist,
      camY,
      tz + Math.cos(angleRad) * dist
    );
    camera.lookAt(tx, lookY, tz);
  }

  applyState(camera, t, sampleSeed, { mode = '16x9' } = {}) {
    const isPortrait = mode === '9x16';
    this._hideAllGroups();

    for (const m of [this.stoneMat, this.pebbleFloorMat, this.sharpMat, this.barkMat, this.brickMat, this.trioPebbleMat]) {
      m.uniforms.uSampleSeed.value = sampleSeed;
    }

    this.backdrop.mat.uniforms.uAspect.value = isPortrait ? 9 / 16 : 16 / 9;
    this.backdrop.mat.uniforms.uMistCenter.value.set(isPortrait ? 0.68 : 0.60, 0.50);
    this.backdrop.mat.uniforms.uMistRadius.value.set(isPortrait ? 0.36 : 0.22, 0.48);
    this.backdrop.mat.uniforms.uMistIntensity.value = 0.58;
    this.backdrop.mat.uniforms.uAmberGlow.value = 0.22;

    // Default chiaroscuro grazing 3200K warm back-rim key!
    this.lights.keyDir.set(0.84, 0.25, -0.48).normalize();
    this._syncLightDirs();

    return isPortrait ? this._applyShort9x16(camera, t) : this._applyFlagship16x9(camera, t);
  }

  /**
   * Configures exact Thumbnail T1 (vertical half-wireframe / half-stone split) or T2 (twin rim comparison).
   */
  applyThumbnailState(camera, variant, sampleSeed) {
    this._hideAllGroups();
    this.plinth.mesh.visible = false;
    this.backdrop.mat.uniforms.uAspect.value = 16 / 9;
    this.lights.keyDir.set(0.86, 0.22, -0.46).normalize();
    this._syncLightDirs();

    if (variant === 'T1') {
      this.heroGroup.visible = true;
      this.stoneMat.uniforms.uSampleSeed.value = sampleSeed;
      this.stoneMat.uniforms.uDepth.value = 0.068;
      // Tight heroic macro zoom on right backlit carved rim!
      this._setColumnOrbit(camera, 0.48, 0.88, 0.02, 0.14, 0.02, 24);
      this.backdrop.mat.uniforms.uMistCenter.value.set(0.60, 0.50);
      this.backdrop.mat.uniforms.uMistRadius.value.set(0.24, 0.48);
      this.backdrop.mat.uniforms.uMistIntensity.value = 0.68;

      // Vertical split right down the hero column (xWorld = 0.095 -> screen ~34%!)
      const splitX = 0.095;
      this.stoneMat.uniforms.uPeelX.value = splitX;
      this.wireMesh.visible = true;
      this.wireMat.uniforms.uMinY.value = -10;
      this.wireMat.uniforms.uMaxY.value = 10;
      this.wireMat.uniforms.uMaxX.value = splitX + 0.002;
      this.wireMat.uniforms.uOpacity.value = 0.92;
      this.wireMat.uniforms.uLineWidth.value = 1.25;
      return { splitScreenX: projectWorldPointScreen(camera, new THREE.Vector3(splitX, 0, 0.23)).x };
    } else {
      // T2: TWO zoomed backlit stone columns facing a glowing central silver-slate mist channel!
      this.twinGroup.visible = true;
      this.twinPlainMat.uniforms.uSampleSeed.value = sampleSeed;
      this.twinHewnMat.uniforms.uSampleSeed.value = sampleSeed;
      // Raking warm key + lifted front-side fill so twin stone texture pops brightly even at 160px!
      this.lights.keyDir.set(0.32, 0.34, 0.56).normalize();
      this._syncLightDirs();
      this.twinPlainMat.uniforms.uAlbedoTint.value = 1.15;
      this.twinHewnMat.uniforms.uAlbedoTint.value = 1.15;

      camera.fov = 23;
      camera.position.set(0.0, 0.02, 1.24);
      camera.lookAt(0.0, 0.02, 0.0);
      this.backdrop.mat.uniforms.uMistCenter.value.set(0.50, 0.52);
      this.backdrop.mat.uniforms.uMistRadius.value.set(0.18, 0.50);
      this.backdrop.mat.uniforms.uMistIntensity.value = 0.78;
      this.backdrop.mat.uniforms.uAmberGlow.value = 0.28;

      camera.updateMatrixWorld(true);
      camera.updateProjectionMatrix();
      const d = Math.hypot(0.34, 1.24);
      const phi = Math.atan2(0.34, 1.24);
      const alpha = Math.acos(0.24 / d);
      const th = phi + alpha;
      const edgePt = new THREE.Vector3(-0.34 + Math.sin(th) * 0.24, 0.02, Math.cos(th) * 0.24);
      const leftEdgeScreenX = edgePt.project(camera).x * 0.5 + 0.5;
      return { leftEdgeScreenX };
    }
  }

  /**
   * 72.0 s Flagship 16:9 Master Timeline (Round-2 Cinema Framing & Exact Pixel-Locked Overlays)
   */
  _applyFlagship16x9(camera, t) {
    const hud = {
      beat: 'B01',
      sourceBadge: null, // Clean cinema frame — NO confusing WEBGL SHADER badge!
      badgeTone: 'blender',
      caption: null,
      capRel: 0,
      capDur: 2.0,
      overlay: null,
      dofRadius: 0.0035,
      focusDist: 0.92,
      exposure: 1.04,
    };

    const baseAz = 0.44;

    // ---- B01 (0.0 – 2.0 s): Tight 2x Closer Scroll-Stop Hook ----
    if (t < 2.0) {
      const lt = t;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      const az = baseAz + lt * 0.08;
      // 2x tighter macro lens framing right rim across x=56% -> 25-50px carved stone notches!
      this._setColumnOrbit(camera, az, 0.90, 0.02, 0.14, 0.02, 24);
      if (lt > 1.72) {
        this.stoneMat.uniforms.uPeelY.value = lerp(0.30, 0.22, smooth((lt - 1.72) / 0.28));
      }
      hud.beat = 'B01';
      hud.caption = [['20 million ', null], ['triangles', C_ORANGE], ['?', null]];
      hud.capRel = lt - 0.12; hud.capDur = 1.72;
      return hud;
    }

    // ---- B02 (2.0 – 5.5 s): Instant Mid-Frame Wireframe Shock ----
    if (t < 5.5) {
      const lt = t - 2.0;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      const az = baseAz + 0.16 + lt * 0.085;
      this._setColumnOrbit(camera, az, 0.90 - 0.03 * smooth(lt / 3.5), 0.02, 0.14, 0.02, 24);

      // Sweeps down to MID-FRAME (-0.01) so top half = crisp smooth cyan wireframe & bottom half = photoreal stone!
      let peelY = 0.28;
      if (lt < 1.25) peelY = lerp(0.22, -0.02, easeInOut(lt / 1.25));
      else if (lt < 2.35) peelY = -0.02;
      else peelY = lerp(-0.02, 0.28, easeInOut((lt - 2.35) / 1.1));

      this.stoneMat.uniforms.uPeelY.value = peelY;
      this.wireMesh.visible = true;
      this.wireMat.uniforms.uMinY.value = peelY;
      this.wireMat.uniforms.uMaxY.value = 1.0;
      this.wireMat.uniforms.uOpacity.value = 0.86;

      hud.beat = 'B02';
      hud.caption = [['Nope. One ', null], ['smooth tube', C_SKY], ['.', null]];
      hud.capRel = lt - 0.18; hud.capDur = 3.05;
      return hud;
    }

    // ---- B03 (5.5 – 10.5 s): Caught at the Edge (Pixel-Exact Projected Orange Rim Trace!) ----
    if (t < 10.5) {
      const lt = t - 5.5;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      const az = baseAz + 0.46 + lt * 0.065;
      const fov = lerp(24, 20.5, easeInOut(lt / 5.0));
      this._setColumnOrbit(camera, az, 0.88, 0.02, 0.15, 0.02, fov);

      if (lt < 1.2) {
        this.stoneMat.uniforms.uCurvatureWeight.value = 1.0;
      } else if (lt < 2.65) {
        const u = easeInOut((lt - 1.2) / 1.45);
        this.stoneMat.uniforms.uSplitEnabled.value = 1.0;
        this.stoneMat.uniforms.uSplitFlip.value = 0.0;
        this.stoneMat.uniforms.uSplitWorldX.value = lerp(0.30, -0.30, u);
      } else {
        this.stoneMat.uniforms.uCurvatureWeight.value = 0.0;
      }

      // Exact perspective-projected screen X of the smooth right silhouette rim!
      const limbScreenX = projectCylinderRightLimbX(camera, 0.24, 0.02);

      hud.beat = 'B03';
      hud.caption = [['Fake 3D fails ', null], ['at the edge', C_ORANGE], ['.', null]];
      hud.capRel = lt - 0.22; hud.capDur = 4.5;
      hud.overlay = { type: 'b03_trace', traceProg: clamp((lt - 2.65) / 1.2), limbScreenX };
      return hud;
    }

    // ---- B04 (10.5 – 15.0 s): Real Geometry Cost (Sharp Normal-Mapped High-Poly Mesh!) ----
    if (t < 15.0) {
      const lt = t - 10.5;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      this.stoneMesh.visible = false;
      this.dispColumnMesh.visible = true;
      this.denseWireMesh.visible = true;

      const az = baseAz + 0.78 + lt * 0.09;
      this._setColumnOrbit(camera, az, lerp(0.90, 1.02, easeInOut(lt / 4.5)), 0.02, 0.16, 0.02, 23);
      this.denseWireMat.uniforms.uOpacity.value = lerp(0.08, 0.74, easeInOut(clamp(lt / 1.3)));
      this.denseWireMat.uniforms.uMinY.value = -10;
      this.denseWireMat.uniforms.uMaxY.value = 10;

      hud.beat = 'B04';
      hud.caption = [['Real detail ', null], ['crushes your PC', C_ORANGE], ['.', null]];
      hud.capRel = lt - 0.2; hud.capDur = 4.05;
      hud.overlay = { type: 'b04_telemetry', progress: clamp(lt / 4.2) };
      return hud;
    }

    // ---- B05 (15.0 – 19.5 s): Live 3D Laser Slice + Full-Contrast Height Map ----
    if (t < 19.5) {
      const lt = t - 15.0;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;

      const craneU = easeInOut(clamp(lt / 1.5));
      const cutY = 0.02;
      this.stoneMat.uniforms.uCutY.value = cutY;
      this.stoneMat.uniforms.uCutGlow.value = 1.0;
      this.sliceCapGroup.visible = true;
      this.sliceCapGroup.position.y = cutY;

      const az = baseAz + 1.2 + lt * 0.04;
      const elev = lerp(0.05, 1.32, craneU);
      const dist = lerp(0.98, 0.60, craneU);
      camera.fov = lerp(24, 14, craneU);
      camera.position.set(
        Math.sin(az) * Math.cos(elev) * dist,
        cutY + Math.sin(elev) * dist,
        Math.cos(az) * Math.cos(elev) * dist
      );
      camera.lookAt(0.04 * (1 - craneU), cutY, 0.0);

      const cutAlpha = easeInOut(clamp((lt - 1.0) / 0.55));
      hud.beat = 'B05';
      hud.sourceBadge = '3D SHADER CUTAWAY';
      hud.badgeTone = 'cutaway';
      hud.caption = [['Your height map carves ', null], ['inward', C_SKY], ['.', null]];
      hud.capRel = lt - 0.3; hud.capDur = 3.95;
      hud.overlay = { type: 'cutaway', phase: 'b05', localT: Math.max(0, lt - 0.95), dur: 3.55, alpha: cutAlpha };
      return hud;
    }

    // ---- B06 (19.5 – 24.0 s): Why Usual Shaders Fail ----
    if (t < 24.0) {
      const lt = t - 19.5;
      hud.beat = 'B06';
      hud.sourceBadge = '3D SHADER CUTAWAY';
      hud.badgeTone = 'cutaway';
      hud.caption = [['Usual shaders paint ', null], ['empty air', C_ORANGE], ['.', null]];
      hud.capRel = lt - 0.2; hud.capDur = 4.05;
      hud.overlay = { type: 'cutaway', phase: 'b06', localT: lt, dur: 4.5, alpha: 1.0 };
      return hud;
    }

    // ---- B07 (24.0 – 29.5 s): The Aha Flip — Slips Past ----
    if (t < 29.5) {
      const lt = t - 24.0;
      hud.beat = 'B07';
      hud.sourceBadge = '3D SHADER CUTAWAY';
      hud.badgeTone = 'cutaway';
      hud.caption = [['Line of sight ', null], ['slips right past', C_SKY], ['.', null]];
      hud.capRel = lt - 0.22; hud.capDur = 4.98;
      hud.overlay = { type: 'cutaway', phase: 'b07', localT: lt, dur: 5.5, alpha: 1.0 };
      return hud;
    }

    // ---- B08 (29.5 – 33.5 s): See-Through -> Live 3D Return ----
    if (t < 33.5) {
      const lt = t - 29.5;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;

      const cutAlpha = 1.0 - easeInOut(clamp((lt - 1.95) / 0.55));
      const az = baseAz + 0.22 + lt * 0.10;
      this._setColumnOrbit(camera, az, 0.90, 0.02, 0.14, 0.02, 24);

      if (lt > 2.05) {
        const wFade = Math.sin(clamp((lt - 2.05) / 1.75) * Math.PI);
        this.wireMesh.visible = true;
        this.wireMat.uniforms.uMinY.value = -10;
        this.wireMat.uniforms.uMaxY.value = 10;
        this.wireMat.uniforms.uOpacity.value = 0.68 * wFade;
      }

      hud.beat = 'B08';
      hud.sourceBadge = cutAlpha > 0.5 ? '3D SHADER CUTAWAY' : null;
      hud.badgeTone = 'cutaway';
      hud.caption = [['Empty pixels turn ', null], ['see-through', C_SKY], ['.', null]];
      hud.capRel = lt - 0.18; hud.capDur = 3.55;
      hud.overlay = { type: 'cutaway', phase: 'b08', localT: lt, dur: 4.0, alpha: cutAlpha };
      return hud;
    }

    // ---- B09 (33.5 – 39.5 s): Real Blender 5.3 Cycles Proof (`fig_limb@2x.jpg`: 8,316 vs 20,979,708 tris!) ----
    if (t < 39.5) {
      const lt = t - 33.5;
      hud.beat = 'B09';
      hud.sourceBadge = 'BLENDER 5.3 · CYCLES';
      hud.badgeTone = 'blender';
      hud.caption = [['8K tube vs ', null], ['20M real mesh', C_SKY], ['.', null]];
      hud.capRel = lt - 0.2; hud.capDur = 5.5;
      hud.overlay = { type: 'b09_cycles', localT: lt, dur: 6.0 };
      return hud;
    }

    // ---- B10 (39.5 – 49.0 s): 2-Triangle Wet Pebble Floor — Contact & Blend into floor ----
    if (t < 49.0) {
      const lt = t - 39.5;
      this.contactGroup.visible = true;
      this.plinth.mesh.visible = true;
      this.plinth.mesh.position.y = -0.12;
      this.plinth.mat.uniforms.uShadowPos.value.set(0, 0, 0);
      this.plinth.mat.uniforms.uShadowRadius.value = 1.25;

      this.backdrop.mat.uniforms.uMistCenter.value.set(0.50, 0.44);
      this.backdrop.mat.uniforms.uMistRadius.value.set(0.42, 0.34);
      this.backdrop.mat.uniforms.uMistIntensity.value = 0.30;
      this.lights.keyDir.set(0.66, 0.44, -0.60).normalize();
      this._syncLightDirs();

      const az = -0.20 + lt * 0.044;
      const dist = lerp(0.84, 0.76, easeInOut(lt / 9.5));
      camera.fov = 31;
      camera.position.set(Math.sin(az) * dist, 0.26, Math.cos(az) * dist);
      camera.lookAt(0.0, 0.055, 0.0);

      let bx = -0.07, by = 0.004, bz = -0.03;
      let contactOn = false, blendAmt = 0.0, floatTrace = 0.0, gridAlpha = 0.0, proofInsetA = 0.0;
      let subLabel = 'Contact off';
      let cap = [['Usually, objects ', null], ['float', C_ORANGE], ['.', null]];
      let capRel = lt - 0.15, capDur = 2.15;

      if (lt < 2.5) {
        contactOn = false;
        by = 0.004; bx = -0.06;
        floatTrace = smooth(clamp((lt - 0.35) / 0.45));
      } else if (lt < 6.5) {
        const u = easeInOut(clamp((lt - 2.5) / 2.5));
        contactOn = true;
        bx = lerp(-0.06, 0.02, u);
        bz = lerp(-0.03, 0.02, u);
        by = lerp(0.004, -0.026, smooth(clamp((lt - 2.5) / 0.85)));
        subLabel = 'Contact on · Auto update';
        cap = [['Hewn ', null], ['sinks them in', C_SKY], ['.', null]];
        capRel = lt - 2.65; capDur = 3.55;
      } else {
        const u = easeInOut(clamp((lt - 6.5) / 1.35));
        contactOn = true;
        bx = 0.02; bz = 0.02; by = -0.026;
        blendAmt = u;
        proofInsetA = smooth(clamp((lt - 6.7) / 0.45));
        if (lt > 8.15) {
          gridAlpha = Math.sin(clamp((lt - 8.15) / 1.35) * Math.PI) * 0.95;
        }
        subLabel = 'Contact + Blend · 2 tris';
        cap = [['On a ', null], ['2-triangle', C_SKY], [' floor.', null]];
        capRel = lt - 6.65; capDur = 2.6;
      }

      this.boulderMesh.position.set(bx, by, bz);
      this.boulderMesh.rotation.y = 0.35 + bx * 0.5;
      this.boulderMat.uniforms.uBlendAmount.value = blendAmt;
      this.boulderMat.uniforms.uFloatTraceAlpha.value = floatTrace;
      this.pebbleFloorMat.uniforms.uFloorGridAlpha.value = gridAlpha;

      // Grounded analytic boulder cast shadow + contact AO ring onto wet pebbles!
      this.pebbleFloorMat.uniforms.uContactShadowPos.value.set(bx, 0.0, bz);
      this.pebbleFloorMat.uniforms.uContactShadowRad.value = contactOn ? 0.22 : 0.14;

      if (contactOn) {
        const uvBox = this._updateCachedObjectMap({
          boulderPos: this.boulderMesh.position,
          boulderRotY: this.boulderMesh.rotation.y,
          boulderScale: 1.0,
          floorY: 0.0,
          floorW: this.pebbleFloorW,
          floorD: this.pebbleFloorW,
          floorDepth: 0.058,
        });
        this.pebbleFloorMat.uniforms.uObjBox.value.copy(uvBox);
        this.pebbleFloorMat.uniforms.uHasContact.value = 1.0;
      } else {
        this.pebbleFloorMat.uniforms.uHasContact.value = 0.0;
      }

      const seamScreen = projectWorldPointScreen(camera, new THREE.Vector3(bx + 0.06, 0.002, bz + 0.18));
      hud.beat = 'B10';
      hud.sourceBadge = null;
      hud.caption = cap; hud.capRel = capRel; hud.capDur = capDur;
      hud.overlay = { type: 'b10_status', subLabel, contactOn, floatTrace, proofInsetA, seamScreen };
      hud.dofRadius = 0.0035;
      hud.focusDist = dist;
      return hud;
    }

    // ---- B11 (49.0 – 55.5 s): 12-Tri Sharp 90° Corner + Any PBR Material Wave ----
    if (t < 55.5) {
      const lt = t - 49.0;
      if (lt < 3.5) {
        this.sharpGroup.visible = true;
        this.plinth.mesh.visible = true;
        this.plinth.mesh.position.y = -0.285;
        this.plinth.mat.uniforms.uShadowPos.value.set(0, 0, 0);
        this.plinth.mat.uniforms.uShadowRadius.value = 0.50;

        // Asymmetric 32° camera + strong raking key splits warm-lit vs cool-shadowed 90° faces!
        this.lights.keyDir.set(0.92, 0.24, 0.28).normalize();
        this._syncLightDirs();

        const az = 0.56 + (lt - 1.75) * 0.12;
        camera.fov = 26;
        camera.position.set(Math.sin(az) * 0.96, 0.08, Math.cos(az) * 0.96);
        camera.lookAt(0.0, 0.0, 0.0);

        this.sharpWireMat.uniforms.uOpacity.value = lt > 2.1 ? Math.sin(clamp((lt - 2.1) / 1.1) * Math.PI) * 0.85 : 0.0;

        hud.beat = 'B11';
        hud.caption = [['Curved. Sharp. ', null], ['Any PBR texture', C_SKY], ['.', null]];
        hud.capRel = lt - 0.15; hud.capDur = 6.0;
        hud.overlay = { type: 'b11_pill', text: '12 tris · 90° corner' };
        return hud;
      } else {
        const mt = lt - 3.5;
        this.heroGroup.visible = true;
        this.plinth.mesh.visible = false;
        const az = baseAz + 0.52 + mt * 0.10;
        this._setColumnOrbit(camera, az, 0.92, 0.02, 0.14, 0.02, 24);

        if (mt < 1.5) {
          const my = lerp(0.28, -0.28, easeInOut(mt / 1.45));
          this.barkMesh.visible = true;
          this.barkMat.uniforms.uMorphMode.value = 1.0;
          this.barkMat.uniforms.uMorphY.value = my;
          this.stoneMesh.visible = true;
          this.stoneMat.uniforms.uMorphMode.value = 2.0;
          this.stoneMat.uniforms.uMorphY.value = my;
        } else {
          const my = lerp(0.28, -0.28, easeInOut((mt - 1.5) / 1.45));
          this.stoneMesh.visible = true;
          this.stoneMat.uniforms.uMorphMode.value = 1.0;
          this.stoneMat.uniforms.uMorphY.value = my;
          this.brickMesh.visible = true;
          this.brickMat.uniforms.uMorphMode.value = 2.0;
          this.brickMat.uniforms.uMorphY.value = my;
        }

        hud.beat = 'B11';
        hud.caption = [['Curved. Sharp. ', null], ['Any PBR texture', C_SKY], ['.', null]];
        hud.capRel = lt - 0.15; hud.capDur = 6.0;
        hud.overlay = { type: 'b11_pill', text: 'bark → stone → brick' };
        return hud;
      }
    }

    // ---- B12 (55.5 – 59.5 s): Honest Catch (Exact Projected Smooth-Tube Boundary, Zero White Glow!) ----
    if (t < 59.5) {
      const lt = t - 55.5;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      const az = baseAz + 0.12 + lt * 0.025;
      this._setColumnOrbit(camera, az, 0.94, 0.02, 0.16, 0.02, 23);

      // Clean split at y = 0.02 with uCutGlow = 0.0 (ZERO blinding white bar!)
      this.stoneMat.uniforms.uCutY.value = 0.02;
      this.stoneMat.uniforms.uCutGlow.value = 0.0;
      this.outwardMesh.visible = true;
      this.outwardMat.uniforms.uClipBelowY.value = 0.02;

      const smoothLimbX = projectCylinderRightLimbX(camera, 0.24, 0.02);
      const splitScreenY = projectWorldPointScreen(camera, new THREE.Vector3(0, 0.02, 0.24)).y;

      hud.beat = 'B12';
      hud.caption = [['Honest catch: ', null], ['inward only', C_ORANGE], ['.', null]];
      hud.capRel = lt - 0.2; hud.capDur = 3.55;
      hud.overlay = { type: 'b12_catch', localT: lt, smoothLimbX, splitScreenY };
      return hud;
    }

    // ---- B13 (59.5 – 66.5 s): Verbatim Blender 5.0+ v0.4.9 Workflow ----
    if (t < 66.5) {
      const lt = t - 59.5;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      const az = baseAz + 0.28 + lt * 0.055;
      this._setColumnOrbit(camera, az, 1.02, 0.02, 0.26, 0.01, 25);

      // Smooth tube before click -> pops boldly to 0.054 m Hewn silhouette -> subtle Depth wiggle back to 0.054 m!
      let liveDepth = 0.054;
      if (lt < 3.25) {
        this.stoneMat.uniforms.uCurvatureWeight.value = 0.0;
        this.stoneMat.uniforms.uDepth.value = 0.010;
      } else {
        const dt = lt - 3.25;
        const pop = easeInOut(clamp(dt / 0.35));
        if (dt < 0.7) liveDepth = 0.054;
        else if (dt < 1.65) liveDepth = lerp(0.054, 0.074, easeInOut((dt - 0.7) / 0.95));
        else if (dt < 2.65) liveDepth = lerp(0.074, 0.036, easeInOut((dt - 1.65) / 1.0));
        else liveDepth = lerp(0.036, 0.054, easeInOut((dt - 2.65) / 0.9));
        this.stoneMat.uniforms.uCurvatureWeight.value = pop;
        this.stoneMat.uniforms.uDepth.value = lerp(0.010, liveDepth, pop);
      }

      hud.beat = 'B13';
      hud.sourceBadge = 'BLENDER 5.0+ WORKFLOW';
      hud.badgeTone = 'blender';
      hud.caption = [['Click texture → ', null], ['Hewn', C_SKY], [' → Generate.', null]];
      hud.capRel = lt - 0.22; hud.capDur = 6.35;
      hud.overlay = { type: 'b13_ui', localT: lt, dur: 7.0, liveDepth };
      return hud;
    }

    // ---- B14 (66.5 – 72.0 s): Heroic Right-62% Trio Gallery + Free GPL-3.0 CTA ----
    {
      const lt = clamp(t - 66.5, 0, 5.5);
      this.trioGroup.visible = true;
      this.plinth.mesh.visible = true;
      this.plinth.mesh.position.y = 0.0;
      this.plinth.mat.uniforms.uShadowPos.value.set(0.45, 0, 0.0);
      this.plinth.mat.uniforms.uShadowRadius.value = 1.25;

      this.backdrop.mat.uniforms.uMistCenter.value.set(0.74, 0.48);
      this.backdrop.mat.uniforms.uMistRadius.value.set(0.28, 0.48);
      this.backdrop.mat.uniforms.uMistIntensity.value = 0.54;

      this.boulderMat.uniforms.uBlendAmount.value = 1.0;
      const uvBox = this._updateCachedObjectMap({
        boulderPos: { x: 0.0, y: -0.024, z: 0.0 },
        boulderRotY: 0.35,
        boulderScale: 0.82,
        floorY: 0.0,
        floorW: 1.30,
        floorD: 1.30,
        floorDepth: 0.058,
      });
      this.trioPebbleMat.uniforms.uObjBox.value.copy(uvBox);
      this.trioPebbleMat.uniforms.uHasContact.value = 1.0;
      this.trioPebbleMat.uniforms.uContactShadowPos.value.set(0.56, 0.0, 0.34);
      this.trioPebbleMat.uniforms.uContactShadowRad.value = 0.19;

      // Low monumental camera framing all 3 monoliths cleanly in the RIGHT 62% clear of CTA!
      const az = -0.22 + lt * 0.04;
      const dist = lerp(2.05, 2.24, easeInOut(lt / 5.5));
      camera.fov = 30;
      camera.position.set(Math.sin(az) * dist - 0.24, 0.42, Math.cos(az) * dist);
      camera.lookAt(0.05, 0.28, 0.0);

      if (lt > 0.35 && lt < 2.25) {
        const u = (lt - 0.35) / 1.9;
        const wy = u < 0.5 ? lerp(1.15, -0.08, easeInOut(u * 2)) : lerp(-0.08, 1.20, easeInOut((u - 0.5) * 2));
        this.stoneMat.uniforms.uPeelY.value = wy;
        this.sharpMat.uniforms.uPeelY.value = wy;
        this.trioColWire.visible = true;
        this.wireMat.uniforms.uMinY.value = wy;
        this.wireMat.uniforms.uMaxY.value = 2.0;
        this.wireMat.uniforms.uOpacity.value = 0.80;
      } else {
        this.trioColWire.visible = false;
      }

      const dofRack = easeInOut(clamp((lt - 1.55) / 1.4));
      hud.beat = 'B14';
      hud.sourceBadge = 'FREE · OPEN SOURCE';
      hud.badgeTone = 'webgl';
      hud.caption = [['Free.', C_SKY], [' Link below.', null]];
      hud.capRel = lt - 0.22; hud.capDur = 4.95;
      hud.overlay = { type: 'b14_cta', localT: lt };
      hud.dofRadius = lerp(0.004, 0.022, dofRack);
      hud.focusDist = dist - 0.28;
      return hud;
    }
  }

  /**
   * 36.0 s Native 9:16 Vertical Short Rig (1080x1920, Round-2 Polished + Seamless S08->S01 Loop!)
   */
  _applyShort9x16(camera, t) {
    const hud = {
      beat: 'S01',
      sourceBadge: null,
      badgeTone: 'blender',
      caption: null,
      capRel: 0,
      capDur: 1.8,
      overlay: null,
      dofRadius: 0.0035,
      focusDist: 1.04,
      exposure: 1.04,
    };
    const baseAz = 0.44;

    // S01 (0..1.8s): Tight rim cleanly at x=68% with bright cool mist on right third!
    if (t < 1.8) {
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      this._setColumnOrbit(camera, baseAz + t * 0.09, 1.16, 0.03, 0.18, 0.02, 30);
      hud.beat = 'S01';
      hud.caption = [['20 MILLION\n', null], ['TRIANGLES', C_ORANGE], ['?', null]];
      hud.capRel = t - 0.08; hud.capDur = 1.62;
      return hud;
    }

    // S02 (1.8..4.8s): Mid-frame 50/50 wireframe peel!
    if (t < 4.8) {
      const lt = t - 1.8;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      this._setColumnOrbit(camera, baseAz + 0.16 + lt * 0.09, 1.16, 0.03, 0.18, 0.02, 30);
      const peelY = lt < 1.15 ? lerp(0.32, -0.02, easeInOut(lt / 1.15))
        : lt < 2.05 ? -0.02
        : lerp(-0.02, 0.34, easeInOut((lt - 2.05) / 0.9));
      this.stoneMat.uniforms.uPeelY.value = peelY;
      this.wireMesh.visible = true;
      this.wireMat.uniforms.uMinY.value = peelY;
      this.wireMat.uniforms.uMaxY.value = 1.5;
      this.wireMat.uniforms.uOpacity.value = 0.86;
      hud.beat = 'S02';
      hud.caption = [['NOPE.\n', null], ['1 SMOOTH TUBE.', C_SKY]];
      hud.capRel = lt - 0.1; hud.capDur = 2.75;
      return hud;
    }

    // S03 (4.8..9.3s): Plain POM flip + pixel-exact projected orange rim trace at x=66%!
    if (t < 9.3) {
      const lt = t - 4.8;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      this._setColumnOrbit(camera, baseAz + 0.43 + lt * 0.075, 1.16, 0.03, 0.19, 0.02, 29.5);
      if (lt < 1.0) this.stoneMat.uniforms.uCurvatureWeight.value = 1.0;
      else if (lt < 2.2) {
        this.stoneMat.uniforms.uSplitEnabled.value = 1.0;
        this.stoneMat.uniforms.uSplitWorldX.value = lerp(0.30, -0.30, easeInOut((lt - 1.0) / 1.2));
      } else this.stoneMat.uniforms.uCurvatureWeight.value = 0.0;
      const limbScreenX = projectCylinderRightLimbX(camera, 0.24, 0.02);
      hud.beat = 'S03';
      hud.caption = [['FAKE 3D FAILS\n', null], ['HERE.', C_ORANGE]];
      hud.capRel = lt - 0.12; hud.capDur = 4.15;
      hud.overlay = { type: 'b03_trace', traceProg: clamp((lt - 2.2) / 1.1), limbScreenX };
      return hud;
    }

    // S04 (9.3..17.3s): Fixed 90°-Rotated Upward Cutaway -> Live 3D Return!
    if (t < 17.3) {
      const lt = t - 9.3;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      this._setColumnOrbit(camera, baseAz + 0.22 + lt * 0.08, 1.16, 0.03, 0.18, 0.02, 30);
      const cutAlpha = lt < 5.6 ? p3(clamp(lt / 0.35)) : 1.0 - easeInOut(clamp((lt - 5.6) / 0.55));
      if (lt > 5.7) {
        this.wireMesh.visible = true;
        this.wireMat.uniforms.uMinY.value = -10;
        this.wireMat.uniforms.uMaxY.value = 10;
        this.wireMat.uniforms.uOpacity.value = 0.65 * Math.sin(clamp((lt - 5.7) / 2.0) * Math.PI);
      }
      hud.beat = 'S04';
      hud.sourceBadge = cutAlpha > 0.5 ? '3D SHADER CUTAWAY' : null;
      hud.badgeTone = 'cutaway';
      hud.caption = [['RAYS ', null], ['SLIP PAST', C_SKY], ['\nTHE EDGE.', null]];
      hud.capRel = lt - 0.15; hud.capDur = 7.6;
      hud.overlay = { type: 'cutaway', phase: 'short_cutaway', localT: lt, dur: 6.0, alpha: cutAlpha };
      return hud;
    }

    // S05 (17.3..22.3s): Full-Bleed Vertical Real Blender 5.3 Cycles Horizontal Wipe!
    if (t < 22.3) {
      const lt = t - 17.3;
      hud.beat = 'S05';
      hud.sourceBadge = 'BLENDER 5.3 · CYCLES';
      hud.badgeTone = 'blender';
      hud.caption = [['8K TUBE VS\n', null], ['20M REAL', C_SKY]];
      hud.capRel = lt - 0.12; hud.capDur = 4.65;
      hud.overlay = { type: 'b09_cycles', localT: lt, dur: 5.0 };
      return hud;
    }

    // S06 (22.3..30.3s): 2-Tri Wet Pebble Contact + Blend + Bright 2-Triangle Cyan Wireframe!
    if (t < 30.3) {
      const lt = t - 22.3;
      this.contactGroup.visible = true;
      this.plinth.mesh.visible = true;
      this.plinth.mesh.position.y = -0.12;
      this.lights.keyDir.set(0.66, 0.44, -0.60).normalize();
      this._syncLightDirs();

      camera.fov = 38;
      const az = -0.26 + lt * 0.04;
      camera.position.set(Math.sin(az) * 0.96, 0.36, Math.cos(az) * 0.96);
      camera.lookAt(0.0, 0.02, 0.0);

      let bx = -0.06, by = 0.004, bz = -0.04, contactOn = false, blendAmt = 0, gridAlpha = 0, floatTrace = 0;
      let cap = [['FLOATING?', C_ORANGE]];
      let capRel = lt - 0.1, capDur = 1.85;
      if (lt < 2.0) {
        floatTrace = smooth(clamp((lt - 0.25) / 0.4));
      } else if (lt < 5.0) {
        const u = easeInOut(clamp((lt - 2.0) / 2.2));
        contactOn = true;
        bx = lerp(-0.06, 0.0, u); bz = lerp(-0.04, 0.02, u);
        by = lerp(0.004, -0.026, smooth(clamp((lt - 2.0) / 0.7)));
        cap = [['SUNK IN.', C_SKY]];
        capRel = lt - 2.1; capDur = 2.75;
      } else {
        contactOn = true; bx = 0.0; bz = 0.02; by = -0.026;
        blendAmt = easeInOut(clamp((lt - 5.0) / 1.25));
        if (lt > 6.2) gridAlpha = Math.sin(clamp((lt - 6.2) / 1.8) * Math.PI) * 0.98;
        cap = [['2 TRIANGLES.', C_SKY]];
        capRel = lt - 5.1; capDur = 2.7;
      }

      this.boulderMesh.position.set(bx, by, bz);
      this.boulderMesh.rotation.y = 0.35;
      this.boulderMat.uniforms.uBlendAmount.value = blendAmt;
      this.boulderMat.uniforms.uFloatTraceAlpha.value = floatTrace;
      this.pebbleFloorMat.uniforms.uFloorGridAlpha.value = gridAlpha;
      this.pebbleFloorMat.uniforms.uContactShadowPos.value.set(bx, 0.0, bz);
      this.pebbleFloorMat.uniforms.uContactShadowRad.value = contactOn ? 0.22 : 0.14;

      if (contactOn) {
        const uvBox = this._updateCachedObjectMap({
          boulderPos: this.boulderMesh.position,
          boulderRotY: this.boulderMesh.rotation.y,
          boulderScale: 1.0,
          floorY: 0.0,
          floorW: this.pebbleFloorW,
          floorD: this.pebbleFloorW,
          floorDepth: 0.058,
        });
        this.pebbleFloorMat.uniforms.uObjBox.value.copy(uvBox);
        this.pebbleFloorMat.uniforms.uHasContact.value = 1.0;
      } else {
        this.pebbleFloorMat.uniforms.uHasContact.value = 0.0;
      }

      hud.beat = 'S06';
      hud.caption = cap; hud.capRel = capRel; hud.capDur = capDur;
      hud.overlay = { type: 'b10_status', subLabel: contactOn ? 'Contact + Blend · 2 tris' : 'Contact off', contactOn, floatTrace, proofInsetA: 0 };
      return hud;
    }

    // S07 (30.3..33.8s): Clean Lifted 3-Step Card + `3 CLICKS IN BLENDER 5.`
    if (t < 33.8) {
      const lt = t - 30.3;
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      this._setColumnOrbit(camera, baseAz + 0.28 + lt * 0.07, 1.16, 0.12, 0.18, -0.04, 30);
      const popped = lt > 1.85;
      this.stoneMat.uniforms.uCurvatureWeight.value = popped ? 1.0 : 0.0;
      this.stoneMat.uniforms.uDepth.value = popped ? 0.062 : 0.010;
      hud.beat = 'S07';
      hud.sourceBadge = 'BLENDER 5.0+ WORKFLOW';
      hud.badgeTone = 'blender';
      hud.caption = [['3 CLICKS', C_SKY], ['\nIN BLENDER 5.', null]];
      hud.capRel = lt - 0.1; hud.capDur = 3.25;
      hud.overlay = { type: 'b13_ui', localT: lt * 1.4, dur: 3.5, liveDepth: 0.054 };
      return hud;
    }

    // S08 (33.8..36.0s): Exact Seamless Loop Lock right back into S01 (`baseAz, dist=1.16, lookRight=0.18, fov=30`)!
    {
      const lt = clamp(t - 33.8, 0, 2.2);
      const loopU = easeInOut(clamp(lt / 2.1));
      this.heroGroup.visible = true;
      this.plinth.mesh.visible = false;
      this._setColumnOrbit(
        camera,
        lerp(baseAz - 0.20, baseAz, loopU),
        lerp(1.34, 1.16, loopU),
        lerp(0.08, 0.03, loopU),
        lerp(0.10, 0.18, loopU),
        0.02,
        lerp(33, 30, loopU)
      );
      hud.beat = 'S08';
      hud.sourceBadge = 'FREE · OPEN SOURCE';
      hud.badgeTone = 'webgl';
      hud.caption = [['FREE · ', C_SKY], ['LINK IN BIO', null]];
      hud.capRel = lt - 0.08; hud.capDur = 2.0;
      return hud;
    }
  }

  renderHUD(ctx, W, H, t, hud, { mode = '16x9' } = {}) {
    const isPortrait = mode === '9x16';
    const k = Math.min(W, H) / 1080.0;
    ctx.clearRect(0, 0, W, H);

    const ov = hud.overlay;
    if (ov) {
      if (ov.type === 'b03_trace' && ov.traceProg > 0.02) {
        // Pixel-exact projected orange hairline riding strictly on the dead-smooth outer rim!
        ctx.save();
        const tx = ov.limbScreenX * W;
        const yBot = isPortrait ? H * 0.62 : H * 0.84;
        const yTop = isPortrait ? H * 0.22 : H * 0.14;
        const curTop = lerp(yBot, yTop, easeInOut(ov.traceProg));
        ctx.strokeStyle = C_ORANGE;
        ctx.lineWidth = 4.8 * k;
        ctx.shadowColor = 'rgba(234,133,93,0.92)';
        ctx.shadowBlur = 14 * k;
        ctx.beginPath(); ctx.moveTo(tx, yBot); ctx.lineTo(tx, curTop); ctx.stroke();

        if (ov.traceProg > 0.35) {
          ctx.shadowBlur = 0;
          ctx.font = `700 ${Math.round(28 * k)}px "JetBrains Mono", monospace`;
          ctx.fillStyle = C_ORANGE;
          if (isPortrait) {
            const lx = tx + 18 * k;
            ctx.fillText('dead', lx, yTop + 42 * k);
            ctx.fillText('smooth', lx, yTop + 76 * k);
          } else {
            ctx.fillText('dead smooth', tx + 24 * k, yTop + 46 * k);
          }
        }
        ctx.restore();
      } else if (ov.type === 'b04_telemetry') {
        drawB04Telemetry(ctx, W, H, ov.progress, isPortrait);
      } else if (ov.type === 'cutaway') {
        drawCutawayDiagram(ctx, W, H, {
          phase: ov.phase,
          localT: ov.localT,
          dur: ov.dur,
          alpha: ov.alpha,
          profile: this.sliceProfile,
          isPortrait,
        });
      } else if (ov.type === 'b09_cycles') {
        drawB09CyclesLoupe(ctx, W, H, ov.localT, ov.dur, this.proofImgs, isPortrait);
      } else if (ov.type === 'b10_status') {
        const py = isPortrait ? H * 0.175 : 56 * k;
        const px = isPortrait ? 44 * k : 42 * k;
        const col = ov.contactOn ? C_SKY : C_ORANGE;
        ctx.save();
        ctx.font = `600 ${Math.round(24 * k)}px "JetBrains Mono", monospace`;
        const tw = ctx.measureText(ov.subLabel).width + 36 * k;
        ctx.fillStyle = 'rgba(14,17,22,0.90)';
        ctx.strokeStyle = ov.contactOn ? 'rgba(143,198,232,0.72)' : 'rgba(234,133,93,0.72)';
        ctx.lineWidth = 1.8 * k;
        ctx.beginPath(); ctx.roundRect(px, py - 23 * k, tw, 46 * k, 9 * k); ctx.fill(); ctx.stroke();
        ctx.fillStyle = col; ctx.textBaseline = 'middle';
        ctx.fillText(ov.subLabel, px + 18 * k, py + 1 * k);

        // Clean leader callout pointing directly down onto the floating seam in B10a!
        if (ov.floatTrace > 0.25 && !ov.contactOn && ov.seamScreen && !isPortrait) {
          const sx = ov.seamScreen.x * W;
          const sy = ov.seamScreen.y * H;
          const lx = Math.max(80 * k, sx - 250 * k);
          const ly = Math.max(150 * k, sy - 140 * k);
          ctx.strokeStyle = C_ORANGE; ctx.lineWidth = 2.2 * k;
          ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(lx + 190 * k, ly); ctx.lineTo(lx, ly); ctx.stroke();
          ctx.fillStyle = C_ORANGE;
          ctx.beginPath(); ctx.arc(sx, sy, 5 * k, 0, Math.PI * 2); ctx.fill();
          ctx.font = `600 ${Math.round(23 * k)}px "JetBrains Mono", monospace`;
          ctx.textBaseline = 'bottom';
          ctx.fillText('floating straight seam', lx, ly - 8 * k);
        }
        ctx.restore();
        if (ov.proofInsetA > 0.02) {
          drawB10BlenderProofInset(ctx, W, H, ov.proofInsetA, this.proofImgs, isPortrait);
        }
      } else if (ov.type === 'b11_pill') {
        const px = 42 * k, py = 56 * k;
        ctx.save();
        ctx.font = `600 ${Math.round(24 * k)}px "JetBrains Mono", monospace`;
        const tw = ctx.measureText(ov.text).width + 36 * k;
        ctx.fillStyle = 'rgba(14,17,22,0.90)';
        ctx.strokeStyle = 'rgba(143,198,232,0.72)';
        ctx.lineWidth = 1.8 * k;
        ctx.beginPath(); ctx.roundRect(px, py - 23 * k, tw, 46 * k, 9 * k); ctx.fill(); ctx.stroke();
        ctx.fillStyle = C_SKY; ctx.textBaseline = 'middle';
        ctx.fillText(ov.text, px + 18 * k, py + 1 * k);
        ctx.restore();
      } else if (ov.type === 'b12_catch') {
        drawB12HonestCatch(ctx, W, H, ov.localT, ov.smoothLimbX, ov.splitScreenY, isPortrait);
      } else if (ov.type === 'b13_ui') {
        drawB13BlenderUI(ctx, W, H, ov.localT, ov.dur, ov.liveDepth, isPortrait);
      } else if (ov.type === 'b14_cta') {
        drawB14EndCard(ctx, W, H, ov.localT, isPortrait);
      }
    }

    if (hud.sourceBadge) {
      drawSourceBadge(ctx, W, H, hud.sourceBadge, {
        tone: hud.badgeTone,
        alpha: 1.0,
        isPortrait,
      });
    }

    if (hud.caption) {
      drawCaption3(ctx, W, H, hud.caption, hud.capRel, hud.capDur, {
        isPortrait,
        scrim: !(ov && ov.type === 'cutaway' && ov.alpha > 0.7),
      });
    }
  }
}
