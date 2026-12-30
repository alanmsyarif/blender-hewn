import * as THREE from 'three';
import {
  HEWN_VERTEX_SHADER,
  HEWN_FRAGMENT_SHADER,
  BOULDER_CONTACT_VERTEX_SHADER,
  BOULDER_CONTACT_FRAGMENT_SHADER,
  WIREFRAME_SHELL_VERTEX_SHADER,
  WIREFRAME_SHELL_FRAGMENT_SHADER,
} from './hewn_shader.js';

/**
 * Chiaroscuro Sculptor's Basalt Stage Lighting Rig (Round-2 Cinema Look-Dev):
 *  - Grazing 3200K warm amber back-rim key (#FFA962) carving deep relief shadows
 *  - Velvety cool silver-slate crevice fill (#6CA8F0) for 6:1 warm-vs-cool modeling
 *  - Low ambient/top fill so stone valleys drop to rich charcoal obsidian
 */
export function defaultBasaltLights() {
  return {
    keyDir: new THREE.Vector3(0.84, 0.25, -0.48).normalize(),
    keyColor: new THREE.Color(1.0, 0.66, 0.39).multiplyScalar(4.65),
    fillDir: new THREE.Vector3(-0.84, 0.22, 0.49).normalize(),
    fillColor: new THREE.Color(0.44, 0.68, 0.94).multiplyScalar(0.92),
    topDir: new THREE.Vector3(0.08, 0.95, 0.30).normalize(),
    topColor: new THREE.Color(0.80, 0.86, 0.95).multiplyScalar(0.26),
    ambientColor: new THREE.Color(0.76, 0.84, 0.96).multiplyScalar(0.28),
    fogColor: new THREE.Color(0.010, 0.013, 0.018),
    fogDensity: 0.018,
  };
}

export function createHewnMaterial(pbrPack, dummies, opts = {}) {
  const lights = opts.lights || defaultBasaltLights();
  const mat = new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    vertexShader: HEWN_VERTEX_SHADER,
    fragmentShader: HEWN_FRAGMENT_SHADER,
    side: THREE.FrontSide,
    transparent: Boolean(opts.edgeFeather),
    uniforms: {
      uHeightMap: { value: pbrPack.heightTex },
      uBaseMap: { value: pbrPack.diff },
      uNormalMap: { value: pbrPack.nor },
      uRoughMap: { value: pbrPack.rough },
      uAoMap: { value: pbrPack.ao },

      uEdgeTex: { value: opts.edgeTex || dummies.dummyEdgeTex },
      uHasEdges: { value: opts.edgeTex ? 1.0 : 0.0 },
      uModelMatrix: { value: new THREE.Matrix4() },
      uInvModelMatrix: { value: new THREE.Matrix4() },
      uWorldNormalMatrix: { value: new THREE.Matrix3() },

      uObjMap: { value: opts.objMap || dummies.dummyObjTex },
      uHasContact: { value: opts.objMap ? 1.0 : 0.0 },
      uObjBox: { value: opts.objBox || new THREE.Vector4(0, 0, 1, 1) },
      uObjMapSize: { value: new THREE.Vector2(opts.objMapSize || 160, opts.objMapSize || 160) },

      // Zero-cost analytic boulder cast shadow + contact AO ring on pebble floor!
      uContactShadowPos: { value: new THREE.Vector3(0, -100, 0) },
      uContactShadowRad: { value: 0.0 },

      uDepth: { value: opts.depth ?? 0.054 },
      uUvScale: { value: new THREE.Vector2(...(opts.uvScale || [2.0, 1.5915])) },
      uUvRot: { value: opts.uvRot ?? 0.0 },
      uTile: { value: opts.tile ?? 1.0 },
      uClipMargin: { value: opts.clipMargin ?? 0.0 },
      uFloorCut: { value: opts.floorCut ?? 0.0 },
      uCurvatureWeight: { value: opts.curvatureWeight ?? 1.0 },
      uSteps: { value: opts.steps ?? 48 },
      uRefineSteps: { value: opts.refineSteps ?? 3 },
      uShadowSteps: { value: opts.shadowSteps ?? 12 },
      uShadowSoftness: { value: opts.shadowSoftness ?? 0.14 },
      uShadowStrength: { value: opts.shadowStrength ?? 0.94 },
      uNormalStrength: { value: opts.normalStrength ?? 1.0 },
      uDither: { value: opts.dither ?? 1.0 },
      uSampleSeed: { value: 0.0 },

      uPeelY: { value: 100.0 },
      uPeelBand: { value: 0.024 },
      uPeelX: { value: -100.0 },     // optional vertical split peel (for Thumbnail T1!)
      uCutY: { value: 100.0 },
      uCutGlow: { value: 1.0 },
      uSplitWorldX: { value: 0.0 },
      uSplitEnabled: { value: 0.0 },
      uSplitFlip: { value: 0.0 },
      uMorphY: { value: 0.0 },
      uMorphMode: { value: 0.0 },
      uDebugMask: { value: 0.0 },

      uKeyDir: { value: lights.keyDir.clone() },
      uKeyColor: { value: lights.keyColor.clone() },
      uFillDir: { value: lights.fillDir.clone() },
      uFillColor: { value: lights.fillColor.clone() },
      uTopDir: { value: lights.topDir.clone() },
      uTopColor: { value: lights.topColor.clone() },
      uAmbientColor: { value: lights.ambientColor.clone() },
      uRoughScale: { value: opts.roughScale ?? 0.86 },
      uAlbedoTint: { value: opts.albedoTint ?? 0.84 },
      uAlbedoColor: { value: new THREE.Color(...(opts.albedoColor || [0.90, 0.91, 0.95])) },
      uSpecBoost: { value: opts.specBoost ?? 1.25 },
      uFogDensity: { value: lights.fogDensity },
      uFogColor: { value: lights.fogColor.clone() },
      uFloorGridAlpha: { value: 0.0 },
      uEdgeFeather: { value: opts.edgeFeather ?? 0.0 },
    },
  });

  mat.onBeforeRender = (_renderer, _scene, _camera, _geo, object) => {
    object.updateMatrixWorld();
    mat.uniforms.uModelMatrix.value.copy(object.matrixWorld);
    mat.uniforms.uInvModelMatrix.value.copy(object.matrixWorld).invert();
    mat.uniforms.uWorldNormalMatrix.value.getNormalMatrix(object.matrixWorld);
  };
  return mat;
}

export function createBoulderContactMaterial(boulderPack, floorPack, opts = {}) {
  const lights = opts.lights || defaultBasaltLights();
  return new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    vertexShader: BOULDER_CONTACT_VERTEX_SHADER,
    fragmentShader: BOULDER_CONTACT_FRAGMENT_SHADER,
    side: THREE.FrontSide,
    uniforms: {
      uBoulderDiff: { value: boulderPack.diff },
      uBoulderNor: { value: boulderPack.nor },
      uBoulderRough: { value: boulderPack.rough },
      uBoulderAO: { value: boulderPack.ao },

      uFloorHeight: { value: floorPack.heightTex },
      uFloorColor: { value: floorPack.diff },
      uFloorRough: { value: floorPack.rough },
      uFloorAO: { value: floorPack.ao },

      uFloorY: { value: opts.floorY ?? 0.0 },
      uFloorW: { value: opts.floorW ?? 2.4 },
      uFloorD: { value: opts.floorD ?? 2.4 },
      uFloorDepth: { value: opts.floorDepth ?? 0.058 },
      uFloorUvScale: { value: new THREE.Vector2(...(opts.floorUvScale || [3.6, 3.6])) },

      uBlendAmount: { value: 0.0 },
      uBlendHeight: { value: opts.blendHeight ?? 0.088 },
      uCoverage: { value: opts.coverage ?? 0.86 },
      uSlopeMin: { value: opts.slopeMin ?? 0.35 },
      uGrainSize: { value: opts.grainSize ?? 0.013 },
      uMatrixCol: { value: new THREE.Color(0.055, 0.046, 0.036) },

      uKeyDir: { value: lights.keyDir.clone() },
      uKeyColor: { value: lights.keyColor.clone() },
      uFillDir: { value: lights.fillDir.clone() },
      uFillColor: { value: lights.fillColor.clone() },
      uTopDir: { value: lights.topDir.clone() },
      uTopColor: { value: lights.topColor.clone() },
      uAmbientColor: { value: lights.ambientColor.clone() },
      uFloatTraceAlpha: { value: 0.0 },
    },
  });
}

export function createWireframeShellMaterial(opts = {}) {
  return new THREE.ShaderMaterial({
    glslVersion: THREE.GLSL3,
    vertexShader: WIREFRAME_SHELL_VERTEX_SHADER,
    fragmentShader: WIREFRAME_SHELL_FRAGMENT_SHADER,
    transparent: true,
    depthWrite: false,
    depthTest: true,
    side: THREE.FrontSide,
    uniforms: {
      uGridFreq: { value: new THREE.Vector2(...(opts.gridFreq || [48, 22])) },
      uColor: { value: new THREE.Color(opts.color ?? 0x8fc6e8) },
      uOpacity: { value: opts.opacity ?? 0.80 },
      uLineWidth: { value: opts.lineWidth ?? 1.05 },
      uMinY: { value: -100.0 },
      uMaxY: { value: 100.0 },
      uMaxX: { value: 100.0 }, // optional vertical split bound for Thumbnail T1!
      uFillAlpha: { value: opts.fillAlpha ?? 0.024 },
    },
  });
}
