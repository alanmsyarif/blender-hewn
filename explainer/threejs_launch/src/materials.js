import * as THREE from 'three';
import {
  HEWN_VERTEX_SHADER,
  HEWN_FRAGMENT_SHADER,
  BOULDER_CONTACT_VERTEX_SHADER,
  BOULDER_CONTACT_FRAGMENT_SHADER,
  WIREFRAME_SHELL_VERTEX_SHADER,
  WIREFRAME_SHELL_FRAGMENT_SHADER,
} from './hewn_shader.js';
import { createIBLUniforms } from './pbr_lighting.js';

/**
 * Neutral fallback dummy IBL rig (used only by headless math validation pages like `validate.html`
 * that render coverage masks `uDebugMask = 1.0` without loading a full `.hdr` environment).
 */
export function createDummyIBLRig() {
  const data = new Float32Array([0.1, 0.1, 0.1, 1.0]);
  const tex = new THREE.DataTexture(data, 1, 1, THREE.RGBAFormat, THREE.FloatType);
  tex.minFilter = THREE.LinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  const sh = Array.from({ length: 9 }, (_, i) =>
    i === 0 ? new THREE.Vector3(0.35, 0.35, 0.35) : new THREE.Vector3(0, 0, 0)
  );
  return {
    pmremTex: tex,
    fullPmremTex: tex,
    sh,
    fullSH: sh,
    keyDir: new THREE.Vector3(0.75, 0.35, 0.55).normalize(),
    keyColor: new THREE.Vector3(2.0, 2.0, 2.0),
    cubeUV: { maxMip: 4, texelWidth: 1, texelHeight: 1 },
  };
}

/**
 * Creates an exact Hewn WebGL2 material wired to a calibrated HDRI IBL rig.
 * Defaults respect unmodified raw linear PBR maps and Blender `scene_post.py` optics
 * (`f0 = 0.022`, `roughScale = 1.0`, `albedoTint = 1.0`, `albedoColor = [1, 1, 1]`).
 */
export function createHewnMaterial(pbrPack, dummies, opts = {}) {
  const iblRig = opts.iblRig || createDummyIBLRig();
  const iblUniforms = createIBLUniforms(iblRig, {
    envRotY: opts.envRotY ?? 0.0,
    envPitch: opts.envPitch ?? 0.0,
    iblIntensity: opts.iblIntensity ?? 1.0,
    f0: opts.f0 ?? 0.04,
    metalness: opts.metalness ?? 0.0,
  });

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

      // Analytic boulder cast shadow + contact AO ring on pebble floor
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
      uShadowSteps: { value: opts.shadowSteps ?? 14 },
      uShadowSoftness: { value: opts.shadowSoftness ?? 0.09 },
      uShadowStrength: { value: opts.shadowStrength ?? 0.94 },
      uNormalStrength: { value: opts.normalStrength ?? 1.0 },
      uCavityStrength: { value: opts.cavityStrength ?? 0.52 },
      uDither: { value: opts.dither ?? 1.0 },
      uSampleSeed: { value: 0.0 },

      uPeelY: { value: 100.0 },
      uPeelBand: { value: 0.024 },
      uPeelX: { value: -100.0 },
      uCutY: { value: 100.0 },
      uCutGlow: { value: 1.0 },
      uSplitWorldX: { value: 0.0 },
      uSplitEnabled: { value: 0.0 },
      uSplitFlip: { value: 0.0 },
      uMorphY: { value: 0.0 },
      uMorphMode: { value: 0.0 },
      uDebugMask: { value: 0.0 },

      ...iblUniforms,

      uRoughScale: { value: opts.roughScale ?? 1.0 },
      uAlbedoTint: { value: opts.albedoTint ?? 1.0 },
      uAlbedoColor: { value: new THREE.Color(...(opts.albedoColor || [1.0, 1.0, 1.0])) },
      uFogDensity: { value: opts.fogDensity ?? 0.0 },
      uFogColor: { value: new THREE.Color(...(opts.fogColor || [0.008, 0.010, 0.014])) },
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
  const iblRig = opts.iblRig || createDummyIBLRig();
  const iblUniforms = createIBLUniforms(iblRig, {
    envRotY: opts.envRotY ?? 0.0,
    iblIntensity: opts.iblIntensity ?? 1.0,
    f0: opts.f0 ?? 0.024,
    metalness: 0.0,
  });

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
      uMatrixCol: { value: new THREE.Color(0.055, 0.050, 0.044) },

      ...iblUniforms,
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
      uMaxX: { value: 100.0 },
      uFillAlpha: { value: opts.fillAlpha ?? 0.024 },
    },
  });
}
