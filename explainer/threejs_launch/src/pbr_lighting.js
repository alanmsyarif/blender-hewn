import * as THREE from 'three';
import { makeEnvRotMatrices } from './ibl.js';

/**
 * Single-Source-of-Truth Physically Based Shading & HDRI IBL GLSL ES 3.00 Module.
 *
 * Shared identically by:
 *   - `HEWN_FRAGMENT_SHADER` (curved silhouette POM, sharp edges, 2-tri pebble floor)
 *   - `BOULDER_CONTACT_FRAGMENT_SHADER` (boulder + Blend into floor)
 *   - Displaced ground-truth meshes (`B04`, `B12`)
 *   - Look-Dev Calibration Turntable (Macbeth 24-patch + 18% grey/chrome/roughness spheres)
 *
 * Implements:
 *   - Exact Three.js r174 CubeUV PMREM GGX prefiltered specular lookup (`textureCubeUV`)
 *   - 9-band L2 Spherical Harmonics diffuse irradiance (`evalSHIrradiance`)
 *   - Lazarov/Karis Split-Sum DFG + Fdez-Agüera (2019) multi-scattering energy conservation
 *     (passes the white-furnace test identically for all roughnesses and dielectrics/metals!)
 *   - Lagarde & de Rousiers (Frostbite 2014) specular occlusion (`computeSpecularOcclusion`)
 *   - Exact Blender `module_pom.py:1353,1376` relief shadow occlusion into crevice diffuse IBL
 *     & `module_pom.py:1273` AO-modulated dielectric specular F0
 *   - Built-in Look-Dev AOV debug output (`uAovMode`: 0=Beauty, 1=Albedo, 2=DirectKey,
 *     3=DiffuseIBL, 4=SpecularIBL, 5=ShadowMask)
 */

export const PBR_IBL_UNIFORMS_GLSL = /* glsl */ `
  uniform sampler2D uEnvMap;        // Three.js PMREMGenerator CubeUV residual specular envMap
  uniform float uCubeUVMaxMip;      // e.g. 8.0 for 256px PMREM faces
  uniform vec2 uCubeUVTexelSize;    // (1/texW, 1/texH)
  uniform vec3 uSH[9];              // Pre-convolved Ramamoorthi-Hanrahan L2 irradiance SH
  uniform mat3 uWorldToEnv;         // Rigid 3D rotation from world into HDRI native frame
  uniform float uIblIntensity;      // Linear IBL gain (1.0 = unmodified HDRI, <1.0 = sculpted negative fill)

  uniform vec3 uKeyDir;             // Extracted dominant HDRI key direction (world, unit, toward light)
  uniform vec3 uKeyColor;           // Extracted key solid-angle-integrated linear irradiance
  uniform float uF0;                // Dielectric base reflectance (0.04 = Blender Principled default 0.5 IOR Level)
  uniform float uMetalness;         // 0.0 for dielectrics, 1.0 for calibration chrome sphere
  uniform float uAovMode;           // 0=Beauty, 1=Albedo, 2=DirectKey, 3=DiffuseIBL, 4=SpecularIBL, 5=ShadowMask
`;

export const PBR_IBL_FUNCTIONS_GLSL = /* glsl */ `
  const float CUBEUV_MIN_MIP = 4.0;
  const float CUBEUV_MIN_TILE = 16.0;

  float pbrGetFace(vec3 d) {
    vec3 a = abs(d);
    if (a.x > a.z) {
      return (a.x > a.y) ? (d.x > 0.0 ? 0.0 : 3.0) : (d.y > 0.0 ? 1.0 : 4.0);
    } else {
      return (a.z > a.y) ? (d.z > 0.0 ? 2.0 : 5.0) : (d.y > 0.0 ? 1.0 : 4.0);
    }
  }

  vec2 pbrGetUV(vec3 d, float face) {
    vec2 uv;
    if (face == 0.0)      uv = vec2( d.z,  d.y) / abs(d.x);
    else if (face == 1.0) uv = vec2(-d.x, -d.z) / abs(d.y);
    else if (face == 2.0) uv = vec2(-d.x,  d.y) / abs(d.z);
    else if (face == 3.0) uv = vec2(-d.z,  d.y) / abs(d.x);
    else if (face == 4.0) uv = vec2(-d.x,  d.z) / abs(d.y);
    else                  uv = vec2( d.x,  d.y) / abs(d.z);
    return 0.5 * (uv + 1.0);
  }

  vec3 pbrBilinearCubeUV(sampler2D envMap, vec3 direction, float mipInt) {
    float face = pbrGetFace(direction);
    float filterInt = max(CUBEUV_MIN_MIP - mipInt, 0.0);
    mipInt = max(mipInt, CUBEUV_MIN_MIP);
    float faceSize = exp2(mipInt);
    highp vec2 uv = pbrGetUV(direction, face) * (faceSize - 2.0) + 1.0;
    if (face > 2.0) {
      uv.y += faceSize;
      face -= 3.0;
    }
    uv.x += face * faceSize;
    uv.x += filterInt * 3.0 * CUBEUV_MIN_TILE;
    uv.y += 4.0 * (exp2(uCubeUVMaxMip) - faceSize);
    uv *= uCubeUVTexelSize;
    return textureGrad(envMap, uv, vec2(0.0), vec2(0.0)).rgb;
  }

  float pbrRoughnessToMip(float roughness) {
    if (roughness >= 0.8)   return (1.0 - roughness) * (-1.0 - (-2.0)) / (1.0 - 0.8) + (-2.0);
    if (roughness >= 0.4)   return (0.8 - roughness) * (2.0 - (-1.0)) / (0.8 - 0.4) + (-1.0);
    if (roughness >= 0.305) return (0.4 - roughness) * (3.0 - 2.0) / (0.4 - 0.305) + 2.0;
    if (roughness >= 0.21)  return (0.305 - roughness) * (4.0 - 3.0) / (0.305 - 0.21) + 3.0;
    return -2.0 * log2(max(1.16 * roughness, 1e-4));
  }

  vec3 samplePMREM(sampler2D envMap, vec3 dirEnv, float roughness) {
    float mip = clamp(pbrRoughnessToMip(roughness), -2.0, uCubeUVMaxMip);
    float mipF = fract(mip);
    float mipInt = floor(mip);
    vec3 c0 = pbrBilinearCubeUV(envMap, dirEnv, mipInt);
    if (mipF == 0.0) return c0;
    vec3 c1 = pbrBilinearCubeUV(envMap, dirEnv, mipInt + 1.0);
    return mix(c0, c1, mipF);
  }

  vec3 evalSHIrradiance(vec3 nEnv) {
    vec3 irr = uSH[0]
      + uSH[1] * nEnv.y + uSH[2] * nEnv.z + uSH[3] * nEnv.x
      + uSH[4] * (nEnv.x * nEnv.y) + uSH[5] * (nEnv.y * nEnv.z)
      + uSH[6] * (3.0 * nEnv.y * nEnv.y - 1.0)
      + uSH[7] * (nEnv.x * nEnv.z)
      + uSH[8] * (nEnv.x * nEnv.x - nEnv.z * nEnv.z);
    return max(irr, vec3(0.0));
  }

  vec2 envBRDFApprox(float roughness, float NoV) {
    const vec4 c0 = vec4(-1.0, -0.0275, -0.572, 0.022);
    const vec4 c1 = vec4( 1.0,  0.0425,  1.04, -0.04);
    vec4 r = roughness * c0 + c1;
    float a004 = min(r.x * r.x, exp2(-9.28 * NoV)) * r.x + r.y;
    return clamp(vec2(-1.04, 1.04) * a004 + r.zw, vec2(0.0), vec2(1.0));
  }

  float computeSpecularOcclusion(float NoV, float ao, float roughness) {
    return clamp(pow(max(NoV + ao, 1e-4), exp2(-16.0 * roughness - 1.0)) - 1.0 + ao, 0.0, 1.0);
  }

  float pbrD_GGX(float NoH, float a2) {
    float d = (NoH * NoH) * (a2 - 1.0) + 1.0;
    return a2 / max(3.14159265359 * d * d, 1e-6);
  }

  float pbrV_SmithGGX(float NoV, float NoL, float a2) {
    float ggxV = NoL * sqrt(NoV * NoV * (1.0 - a2) + a2);
    float ggxL = NoV * sqrt(NoL * NoL * (1.0 - a2) + a2);
    return 0.5 / max(ggxV + ggxL, 1e-5);
  }

  vec3 pbrF_Schlick(float VoH, vec3 F0) {
    return F0 + (1.0 - F0) * pow(clamp(1.0 - VoH, 0.0, 1.0), 5.0);
  }

  /**
   * Evaluates full physically based lighting (Direct HDRI-extracted key + L2 SH diffuse IBL
   * + PMREM GGX specular IBL + Fdez-Agüera multi-scattering + Lagarde specular occlusion)
   * matching Blender module_pom.py:1273,1353,1376 (shadowed crevice occlusion into Base Color
   * & AO-modulated dielectric specular IOR Level).
   *
   * Also respects 'uAovMode' for Look-Dev AOV diagnostic splits.
   */
  vec3 evalPhysicallyBasedLighting(
    vec3 N,
    vec3 V,
    vec3 albedo,
    float roughness,
    float ao,
    float shadowVis,
    float metalness,
    float dielectricF0
  ) {
    const float INV_PI = 0.31830988618;
    float NoV = max(dot(N, V), 1e-4);
    float rough = clamp(roughness, 0.04, 0.99);

    // Exact module_pom.py:1273: dielectric Specular IOR Level = 0.5 * AO -> F0 = dielectricF0 * AO
    float effF0 = dielectricF0 * mix(ao, 1.0, metalness);
    vec3 F0 = mix(vec3(effF0), albedo, metalness);
    vec3 diffAlbedo = albedo * (1.0 - metalness);

    // 1. Split-Sum DFG & Multi-Scattering terms (Fdez-Agüera 2019, exact white-furnace = 1.0)
    vec2 dfg = envBRDFApprox(rough, NoV);
    vec3 FssEss = F0 * dfg.x + dfg.y;
    float Ess = clamp(dfg.x + dfg.y, 0.01, 1.0);
    float Ems = max(1.0 - Ess, 0.0);
    vec3 Favg = F0 + (1.0 - F0) / 21.0;
    vec3 Fms = FssEss * Favg / max(vec3(1.0) - Ems * Favg, vec3(1e-4));
    vec3 FmsEms = Fms * Ems;
    vec3 kD_ibl = diffAlbedo * max(vec3(1.0) - FssEss - FmsEms, vec3(0.0));

    // 2. Diffuse IBL from 9-band L2 Spherical Harmonics
    // Exact module_pom.py:1353,1376 parity: relief self-shadowing attenuates recessed mortar crevice
    // illumination (both direct & ambient sky/bounce), preventing flat blue/grey crevice wash!
    float creviceVis = mix(0.12, 1.0, shadowVis);
    vec3 nEnv = normalize(uWorldToEnv * N);
    vec3 irradiance = evalSHIrradiance(nEnv) * uIblIntensity;
    vec3 diffuseIBL = kD_ibl * (irradiance * INV_PI) * (ao * creviceVis);

    // 3. Specular IBL from Three.js PMREM CubeUV + Lagarde Specular Occlusion
    vec3 R = reflect(-V, N);
    vec3 Rdom = normalize(mix(R, N, rough * rough));
    vec3 radSpec = samplePMREM(uEnvMap, normalize(uWorldToEnv * Rdom), rough) * uIblIntensity;
    float specAO = computeSpecularOcclusion(NoV, ao * creviceVis, rough);
    vec3 specularIBL = (FssEss * radSpec + FmsEms * (irradiance * INV_PI)) * specAO;

    // 4. Direct Key Light (extracted from HDRI peak, modulated by Hewn relief shadowVis!)
    vec3 directKey = vec3(0.0);
    vec3 L = normalize(uKeyDir);
    float NoL = max(dot(N, L), 0.0);
    if (NoL > 0.0 && shadowVis > 0.0 && dot(uKeyColor, uKeyColor) > 1e-10) {
      vec3 H = normalize(V + L);
      float NoH = max(dot(N, H), 0.0);
      float VoH = max(dot(V, H), 0.0);
      float a = max(rough * rough, 0.0025);
      float a2 = a * a;
      float D = pbrD_GGX(NoH, a2);
      float Vis = pbrV_SmithGGX(NoV, NoL, a2);
      vec3 F = pbrF_Schlick(VoH, F0);
      vec3 msComp = vec3(1.0) + F0 * (1.0 / Ess - 1.0);
      vec3 specDirect = (D * Vis) * F * msComp;
      vec3 diffDirect = (vec3(1.0) - F) * diffAlbedo * ao * INV_PI;
      directKey = (diffDirect + specDirect) * uKeyColor * (NoL * shadowVis);
    }

    // 5. Look-Dev AOV Diagnostic Routing (0 = Beauty)
    if (uAovMode > 0.5) {
      if (uAovMode < 1.5) return albedo;                         // AOV 1: Raw linear Albedo
      if (uAovMode < 2.5) return directKey;                      // AOV 2: Direct Key only
      if (uAovMode < 3.5) return diffuseIBL;                     // AOV 3: Diffuse IBL (L2 SH) only
      if (uAovMode < 4.5) return specularIBL;                    // AOV 4: Specular IBL (PMREM) only
      return vec3(shadowVis * ao);                               // AOV 5: Relief Shadow * AO mask
    }

    return directKey + diffuseIBL + specularIBL;
  }
`;

/**
 * Helper to create standard IBL uniform bindings for any PBR ShaderMaterial.
 * When `useFullPmrem = true` (e.g. chrome calibration sphere), `uKeyColor` is strictly zeroed
 * so direct key specular is NEVER double-counted with the full un-subtracted HDRI!
 */
export function createIBLUniforms(iblRig, {
  envRotY = 0.0,
  envPitch = 0.0,
  iblIntensity = 1.0,
  f0 = 0.04,
  metalness = 0.0,
  useFullPmrem = false,
} = {}) {
  const { worldToEnv, envToWorld } = makeEnvRotMatrices(envRotY, envPitch, iblRig.keyDir);
  const keyDirWorld = iblRig.keyDir.clone().applyMatrix3(envToWorld).normalize();
  const keyCol = useFullPmrem ? new THREE.Vector3(0, 0, 0) : iblRig.keyColor.clone();

  return {
    uEnvMap: { value: useFullPmrem ? iblRig.fullPmremTex : iblRig.pmremTex },
    uCubeUVMaxMip: { value: iblRig.cubeUV.maxMip },
    uCubeUVTexelSize: { value: new THREE.Vector2(iblRig.cubeUV.texelWidth, iblRig.cubeUV.texelHeight) },
    uSH: { value: (useFullPmrem ? iblRig.fullSH : iblRig.sh).map((v) => v.clone()) },
    uWorldToEnv: { value: worldToEnv },
    uIblIntensity: { value: iblIntensity },
    uKeyDir: { value: keyDirWorld },
    uKeyColor: { value: keyCol },
    uF0: { value: f0 },
    uMetalness: { value: metalness },
    uAovMode: { value: 0.0 },
  };
}

/**
 * Updates an array of ShaderMaterials synchronously with a rigid 3D-rotated IBL rig (yaw + pitch)
 * so Key, SH, and PMREM stay 100% locked with zero detached phantom lights!
 */
export function applyIBLRigToMaterials(materials, iblRig, {
  envRotY = 0.0,
  envPitch = 0.0,
  iblIntensity = 1.0,
  keyScale = 1.0,
  aovMode = 0.0,
  useFullPmrem = false,
} = {}) {
  const { worldToEnv, envToWorld } = makeEnvRotMatrices(envRotY, envPitch, iblRig.keyDir);
  const keyDirWorld = iblRig.keyDir.clone().applyMatrix3(envToWorld).normalize();
  const keyCol = useFullPmrem
    ? new THREE.Vector3(0, 0, 0)
    : iblRig.keyColor.clone().multiplyScalar(keyScale);
  const shSrc = useFullPmrem ? iblRig.fullSH : iblRig.sh;
  const envTex = useFullPmrem ? iblRig.fullPmremTex : iblRig.pmremTex;

  for (const mat of materials) {
    const u = mat.uniforms;
    if (!u) continue;
    if (u.uEnvMap) u.uEnvMap.value = envTex;
    if (u.uCubeUVMaxMip) u.uCubeUVMaxMip.value = iblRig.cubeUV.maxMip;
    if (u.uCubeUVTexelSize) u.uCubeUVTexelSize.value.set(iblRig.cubeUV.texelWidth, iblRig.cubeUV.texelHeight);
    if (u.uSH) {
      for (let i = 0; i < 9; i++) u.uSH.value[i].copy(shSrc[i]);
    }
    if (u.uWorldToEnv) u.uWorldToEnv.value.copy(worldToEnv);
    if (u.uIblIntensity) u.uIblIntensity.value = iblIntensity;
    if (u.uKeyDir) u.uKeyDir.value.copy(keyDirWorld);
    if (u.uKeyColor) u.uKeyColor.value.copy(keyCol);
    if (u.uAovMode) u.uAovMode.value = aovMode;
  }
  return { keyDirWorld, keyCol, worldToEnv };
}
