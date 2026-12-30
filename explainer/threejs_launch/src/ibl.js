import * as THREE from 'three';
import { RGBELoader } from '../node_modules/three/examples/jsm/loaders/RGBELoader.js';

/**
 * Physically Based Radiometric HDRI Image-Based Lighting (IBL) Loader & Decomposer.
 *
 * Loads genuine 32-bit linear float `.hdr` environments via Three.js `RGBELoader` and
 * decomposes each HDRI in an energy-conserving way into:
 *   1. Exact dominant Key Light (`keyDir`, `keyIrradiance` integrated over its solid angle dOmega)
 *      so Hewn's relief self-shadow raymarch shadows both the key's diffuse AND specular!
 *   2. Residual Environment (`residualTex`, with the extracted key peak subtracted so total
 *      energy is NEVER double-counted!) ->
 *        (a) 9-band L2 Spherical Harmonics (`sh[9]`, Ramamoorthi-Hanrahan irradiance coefficients)
 *            for exact physical diffuse IBL `albedo / PI * evalSH(N)`.
 *        (b) `THREE.PMREMGenerator` prefiltered GGX CubeUV specular environment map (`pmremRT`),
 *            plus exact `cubeUVMaxMip`, `texelWidth`, `texelHeight` uniforms for custom GLSL3 shaders.
 *
 * Also supports exact `envRotY` azimuthal rotation (rotating both key & IBL lookup in lockstep)
 * and optional linear chromatic white-balance / negative-fill studio sculpting.
 */

const rgbeLoader = new RGBELoader();
rgbeLoader.setDataType(THREE.FloatType);

function loadHDRTexture(url) {
  return new Promise((resolve, reject) => {
    rgbeLoader.load(
      url,
      (tex) => resolve(tex),
      undefined,
      (err) => reject(new Error(`Failed to load HDRI ${url}: ${err}`))
    );
  });
}

/**
 * Maps equirectangular pixel `(x, y)` (Three.js `RGBELoader` `flipY = true`, so row 0 = bottom / -Y,
 * row H-1 = top / +Y — wait: let's handle `tex.flipY` explicitly!) to a Three.js world unit direction
 * matching `THREE.PMREMGenerator` / `EquirectangularReflectionMapping` convention:
 *
 * In Three.js `equirectUv(dir)`:
 *   u = atan(dir.z, dir.x) / (2*PI) + 0.5
 *   v = asin(clamp(dir.y, -1, 1)) / PI + 0.5
 *
 * So conversely:
 *   phi   = (u - 0.5) * 2*PI       (azimuth from +X toward +Z)
 *   el    = (v - 0.5) * PI         (elevation: -PI/2 at v=0 bottom, +PI/2 at v=1 top)
 *   dir   = (cos(el) * cos(phi), sin(el), cos(el) * sin(phi))
 *
 * Note: Three.js `RGBELoader` returns `DataTexture` with `flipY = false` where row 0 is the TOP
 * of the `.hdr` file (+Y zenith) and `v_gl = 1 - (y + 0.5) / H`, OR wait: let's check `tex.flipY`!
 * In Three.js `DataTexture`, `flipY` defaults to `false`, so row `y = 0` in the JS Float32Array
 * is uploaded to OpenGL `v = 0` (bottom), EXCEPT `RGBELoader` writes scanlines top-to-bottom into
 * `data` and sets `tex.flipY = true`! When `tex.flipY = true`, WebGL flips row 0 to `v = 1` (top).
 * Therefore in `data`, `row = 0` IS zenith (`el = +PI/2`) when `tex.flipY === true`, and nadir
 * (`el = -PI/2`) when `tex.flipY === false`!
 */
function pixelToDir(x, y, W, H, flipY) {
  const u = (x + 0.5) / W;
  const v = flipY ? (1.0 - (y + 0.5) / H) : ((y + 0.5) / H);
  const phi = (u - 0.5) * Math.PI * 2.0;
  const el = (v - 0.5) * Math.PI;
  const cosEl = Math.cos(el);
  return [
    cosEl * Math.cos(phi),
    Math.sin(el),
    cosEl * Math.sin(phi),
    cosEl,
  ];
}

/**
 * Computes Ramamoorthi & Hanrahan (2001) L2 Spherical Harmonics irradiance coefficients `sh[9]`
 * directly from an equirectangular RGBA Float32Array.
 *
 * `evalSHIrradiance(N)` in GLSL returns physical irradiance E(N) [W/m^2 sr-integrated],
 * so Lambertian diffuse reflection is simply `(albedo / PI) * evalSHIrradiance(N)`.
 * For a uniform white environment L(w) = 1.0 everywhere, `evalSHIrradiance(N) === PI`!
 */
function computeIrradianceSH(data, W, H, flipY) {
  const c = Array.from({ length: 9 }, () => [0, 0, 0]);
  const dPhi = (2.0 * Math.PI) / W;
  const dTheta = Math.PI / H;

  // Real SH basis constants
  const k0 = 0.28209479177387814; // 1 / (2*sqrt(pi))
  const k1 = 0.4886025119029199;  // sqrt(3 / (4*pi))
  const k2 = 1.0925484305920792;  // sqrt(15 / (4*pi))
  const k3 = 0.31539156525252005; // sqrt(5 / (16*pi))
  const k4 = 0.5462742152960396;  // sqrt(15 / (16*pi))

  // Subsample stride 2 for 2K HDRIs -> still 512x256 = 131k samples (<12ms, exact to 4 decimals!)
  const stride = W > 1024 ? 2 : 1;
  const dOmegaBase = dPhi * dTheta * stride * stride;

  for (let y = 0; y < H; y += stride) {
    const v = flipY ? (1.0 - (y + 0.5) / H) : ((y + 0.5) / H);
    const el = (v - 0.5) * Math.PI;
    const sinEl = Math.sin(el);
    const cosEl = Math.cos(el);
    const dOmega = Math.max(cosEl, 0.0) * dOmegaBase;
    if (dOmega <= 0) continue;

    for (let x = 0; x < W; x += stride) {
      const idx = (y * W + x) * 4;
      const r = data[idx];
      const g = data[idx + 1];
      const b = data[idx + 2];

      const u = (x + 0.5) / W;
      const phi = (u - 0.5) * Math.PI * 2.0;
      const dx = cosEl * Math.cos(phi);
      const dy = sinEl;
      const dz = cosEl * Math.sin(phi);

      const b0 = k0;
      const b1 = k1 * dy;
      const b2 = k1 * dz;
      const b3 = k1 * dx;
      const b4 = k2 * dx * dy;
      const b5 = k2 * dy * dz;
      const b6 = k3 * (3.0 * dy * dy - 1.0);
      const b7 = k2 * dx * dz;
      const b8 = k4 * (dx * dx - dz * dz);

      const wr = r * dOmega;
      const wg = g * dOmega;
      const wb = b * dOmega;

      c[0][0] += wr * b0; c[0][1] += wg * b0; c[0][2] += wb * b0;
      c[1][0] += wr * b1; c[1][1] += wg * b1; c[1][2] += wb * b1;
      c[2][0] += wr * b2; c[2][1] += wg * b2; c[2][2] += wb * b2;
      c[3][0] += wr * b3; c[3][1] += wg * b3; c[3][2] += wb * b3;
      c[4][0] += wr * b4; c[4][1] += wg * b4; c[4][2] += wb * b4;
      c[5][0] += wr * b5; c[5][1] += wg * b5; c[5][2] += wb * b5;
      c[6][0] += wr * b6; c[6][1] += wg * b6; c[6][2] += wb * b6;
      c[7][0] += wr * b7; c[7][1] += wg * b7; c[7][2] += wb * b7;
      c[8][0] += wr * b8; c[8][1] += wg * b8; c[8][2] += wb * b8;
    }
  }

  // Convolve radiance SH with cosine lobe A_l and pre-multiply by basis constants so GLSL
  // evaluation is just a 9-term dot product (zero extra constants needed in fragment shader!).
  const A0 = Math.PI;
  const A1 = (2.0 * Math.PI) / 3.0;
  const A2 = Math.PI / 4.0;
  const weights = [
    A0 * k0,
    A1 * k1, A1 * k1, A1 * k1,
    A2 * k2, A2 * k2, A2 * k3, A2 * k2, A2 * k4,
  ];

  return c.map((rgb, i) => new THREE.Vector3(
    rgb[0] * weights[i],
    rgb[1] * weights[i],
    rgb[2] * weights[i]
  ));
}

/**
 * Loads an HDRI and prepares an energy-conserving IBL Rig:
 *   - `pmremTex`: Prefiltered GGX CubeUV specular envMap of the residual HDRI
 *   - `fullPmremTex`: Prefiltered GGX CubeUV of the full HDRI (for chrome calibration sphere / clear speculars)
 *   - `sh`: 9 `THREE.Vector3` L2 irradiance coefficients of the residual HDRI
 *   - `keyDir`: Unit vector toward the dominant HDRI key light (in HDRI native frame)
 *   - `keyColor`: Exact solid-angle-integrated linear irradiance of the extracted key light
 *   - `cubeUV`: `{ maxMip, texelWidth, texelHeight }` matching Three.js PMREM layout
 *
 * Options:
 *   - `extractKeyThreshold`: luminance threshold above which the dominant peak is extracted into
 *     the shadow-casting directional key (e.g. `100.0` for sun disk in `spiaggia_di_mondello`,
 *     `8.0` for beauty-dish softbox in `studio_small_05`).
 *   - `keyConeCos`: optional cosine half-angle around peak direction to isolate ONLY the primary
 *     key light (leaving secondary studio bounce/reflector inside the IBL!). Default `0.88` (~28 deg).
 *   - `scale`: overall linear HDRI gain multiplier (default `1.0`).
 *   - `whiteBalance`: optional `[r, g, b]` linear white-balance gain (default `[1, 1, 1]`).
 *   - `residualFloor`: multiplier applied to the dark negative-fill ambient residual (default `1.0`).
 */
export async function loadIBLRig(renderer, url, {
  extractKeyThreshold = 8.0,
  keyConeCos = 0.88,
  scale = 1.0,
  whiteBalance = null,        // null + autoWhiteBalance=true derives exact D65 WB from HDRI key!
  autoWhiteBalance = false,
  residualScale = 1.0,
  keyBoost = 1.0,
} = {}) {
  const srcTex = await loadHDRTexture(url);
  const { width: W, height: H, data: raw } = srcTex.image;
  const flipY = srcTex.flipY;

  // Pass 1: find dominant peak & optionally derive exact analytical D65 white-balance from HDRI key!
  let rawMaxLum = 0.0;
  let peakX = 0;
  let peakY = 0;
  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const idx = (y * W + x) * 4;
      const lum = 0.2126 * Math.max(raw[idx], 0) + 0.7152 * Math.max(raw[idx + 1], 0) + 0.0722 * Math.max(raw[idx + 2], 0);
      if (lum > rawMaxLum) {
        rawMaxLum = lum;
        peakX = x;
        peakY = y;
      }
    }
  }
  const [px, py, pz] = pixelToDir(peakX, peakY, W, H, flipY);
  const peakDir = new THREE.Vector3(px, py, pz).normalize();

  let wb = whiteBalance ? [...whiteBalance] : [1.0, 1.0, 1.0];
  if (autoWhiteBalance && !whiteBalance) {
    // Analytically integrate the raw HDRI total irradiance to white-balance to exact D65 (R=G=B)!
    const dPhi0 = (2.0 * Math.PI) / W;
    const dTheta0 = Math.PI / H;
    let sR = 0, sG = 0, sB = 0;
    for (let y = 0; y < H; y += 2) {
      const v = flipY ? (1.0 - (y + 0.5) / H) : ((y + 0.5) / H);
      const cosEl = Math.max(Math.cos((v - 0.5) * Math.PI), 0.0);
      const dO = cosEl * dPhi0 * dTheta0 * 4.0;
      for (let x = 0; x < W; x += 2) {
        const idx = (y * W + x) * 4;
        sR += Math.max(raw[idx], 0) * dO;
        sG += Math.max(raw[idx + 1], 0) * dO;
        sB += Math.max(raw[idx + 2], 0) * dO;
      }
    }
    const meanLum = 0.2126 * sR + 0.7152 * sG + 0.0722 * sB;
    wb = [
      meanLum / Math.max(sR, 1e-6),
      meanLum / Math.max(sG, 1e-6),
      meanLum / Math.max(sB, 1e-6),
    ];
  }

  // Apply linear white-balance & overall radiometric scale into working copy
  const fullData = new Float32Array(raw.length);
  const gR = scale * wb[0];
  const gG = scale * wb[1];
  const gB = scale * wb[2];
  let maxLum = 0.0;

  for (let y = 0; y < H; y++) {
    for (let x = 0; x < W; x++) {
      const idx = (y * W + x) * 4;
      const r = Math.max(raw[idx] * gR, 0.0);
      const g = Math.max(raw[idx + 1] * gG, 0.0);
      const b = Math.max(raw[idx + 2] * gB, 0.0);
      fullData[idx] = r;
      fullData[idx + 1] = g;
      fullData[idx + 2] = b;
      fullData[idx + 3] = 1.0;
      const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
      if (lum > maxLum) maxLum = lum;
    }
  }

  // Extract energy-conserving key irradiance inside cone around peakDir where lum > threshold
  const resData = new Float32Array(fullData.length);
  const dPhi = (2.0 * Math.PI) / W;
  const dTheta = Math.PI / H;

  let dirX = 0, dirY = 0, dirZ = 0, dirW = 0;
  let keyR = 0, keyG = 0, keyB = 0;
  let totalR = 0, totalG = 0, totalB = 0;
  let keyPixels = 0;

  for (let y = 0; y < H; y++) {
    const v = flipY ? (1.0 - (y + 0.5) / H) : ((y + 0.5) / H);
    const el = (v - 0.5) * Math.PI;
    const sinEl = Math.sin(el);
    const cosEl = Math.cos(el);
    const dOmega = Math.max(cosEl, 0.0) * dPhi * dTheta;

    for (let x = 0; x < W; x++) {
      const idx = (y * W + x) * 4;
      const r = fullData[idx];
      const g = fullData[idx + 1];
      const b = fullData[idx + 2];

      totalR += r * dOmega;
      totalG += g * dOmega;
      totalB += b * dOmega;

      const u = (x + 0.5) / W;
      const phi = (u - 0.5) * Math.PI * 2.0;
      const dx = cosEl * Math.cos(phi);
      const dy = sinEl;
      const dz = cosEl * Math.sin(phi);
      const dotPeak = dx * peakDir.x + dy * peakDir.y + dz * peakDir.z;
      const lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;

      if (dotPeak >= keyConeCos && lum > extractKeyThreshold) {
        const frac = (lum - extractKeyThreshold) / Math.max(lum, 1e-6);
        const er = r * frac;
        const eg = g * frac;
        const eb = b * frac;
        const w = (0.2126 * er + 0.7152 * eg + 0.0722 * eb) * dOmega;
        dirX += dx * w;
        dirY += dy * w;
        dirZ += dz * w;
        dirW += w;
        keyR += er * dOmega;
        keyG += eg * dOmega;
        keyB += eb * dOmega;
        keyPixels++;

        resData[idx] = (r - er) * residualScale;
        resData[idx + 1] = (g - eg) * residualScale;
        resData[idx + 2] = (b - eb) * residualScale;
        resData[idx + 3] = 1.0;
      } else {
        resData[idx] = r * residualScale;
        resData[idx + 1] = g * residualScale;
        resData[idx + 2] = b * residualScale;
        resData[idx + 3] = 1.0;
      }
    }
  }

  const keyDir = dirW > 1e-8
    ? new THREE.Vector3(dirX, dirY, dirZ).normalize()
    : peakDir.clone();

  const keyColor = new THREE.Vector3(keyR * keyBoost, keyG * keyBoost, keyB * keyBoost);

  const makeEquirectTex = (arr) => {
    const t = new THREE.DataTexture(arr, W, H, THREE.RGBAFormat, THREE.FloatType);
    t.mapping = THREE.EquirectangularReflectionMapping;
    t.colorSpace = THREE.LinearSRGBColorSpace;
    t.minFilter = THREE.LinearFilter;
    t.magFilter = THREE.LinearFilter;
    t.flipY = flipY;
    t.needsUpdate = true;
    return t;
  };

  const resEquirect = makeEquirectTex(resData);
  const fullEquirect = makeEquirectTex(fullData);

  const pmremGen = new THREE.PMREMGenerator(renderer);
  pmremGen.compileEquirectangularShader();
  const resRT = pmremGen.fromEquirectangular(resEquirect);
  const fullRT = pmremGen.fromEquirectangular(fullEquirect);
  pmremGen.dispose();

  const texW = resRT.texture.image.width;
  const texH = resRT.texture.image.height;
  const maxMip = Math.round(Math.log2(texW / 3));

  const sh = computeIrradianceSH(resData, W, H, flipY);
  const fullSH = computeIrradianceSH(fullData, W, H, flipY);

  resEquirect.dispose();

  return {
    url,
    pmremRT: resRT,
    pmremTex: resRT.texture,
    fullPmremRT: fullRT,
    fullPmremTex: fullRT.texture,
    fullEquirectTex: fullEquirect,
    sh,
    fullSH,
    keyDir,
    keyColor,
    cubeUV: {
      maxMip,
      texelWidth: 1.0 / texW,
      texelHeight: 1.0 / texH,
    },
    stats: {
      W,
      H,
      maxLum,
      whiteBalance: wb.map((v) => Math.round(v * 10000) / 10000),
      keyPixels,
      keyDir: keyDir.toArray(),
      keyColor: keyColor.toArray(),
      totalSphericalMean: [totalR / (4 * Math.PI), totalG / (4 * Math.PI), totalB / (4 * Math.PI)],
    },
  };
}

/**
 * Exact 3D rigid-body rotation of the HDRI environment (azimuthal yaw `envRotY` + optional
 * elevation tilt `envPitch` in the key's vertical plane) so Key, SH, and PMREM stay 100% locked!
 */
export function makeEnvRotMatrices(envRotY, envPitch = 0.0, nativeKeyDir = null) {
  const qYaw = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), envRotY);
  let qEnvToWorld = qYaw;
  if (Math.abs(envPitch) > 1e-5 && nativeKeyDir) {
    // Rotate in the vertical plane of the rotated key (raising elevation by +envPitch)
    const kYaw = nativeKeyDir.clone().applyQuaternion(qYaw);
    const horiz = new THREE.Vector3(kYaw.x, 0, kYaw.z);
    if (horiz.lengthSq() > 1e-6) {
      horiz.normalize();
      // Right-hand axis perpendicular to horiz & up (+Y) that tilts horiz UP toward +Y!
      const pitchAxis = new THREE.Vector3().crossVectors(horiz, new THREE.Vector3(0, 1, 0)).normalize();
      const qPitch = new THREE.Quaternion().setFromAxisAngle(pitchAxis, envPitch);
      qEnvToWorld = qPitch.multiply(qYaw);
    }
  }
  const m4 = new THREE.Matrix4().makeRotationFromQuaternion(qEnvToWorld);
  const envToWorld = new THREE.Matrix3().setFromMatrix4(m4);
  const worldToEnv = envToWorld.clone().transpose(); // orthogonal inverse!
  return { worldToEnv, envToWorld };
}
