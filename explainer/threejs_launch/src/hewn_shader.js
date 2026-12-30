import * as THREE from 'three';
import { PBR_IBL_UNIFORMS_GLSL, PBR_IBL_FUNCTIONS_GLSL } from './pbr_lighting.js';

/**
 * Exact GLSL ES 3.00 WebGL2 port of Blender Hewn:
 *  - module_pom.py (curved silhouette POM, sharp convex edge CSG slabs,
 *    UV-space Object Map Contact s_obj < s, soft relief self-shadows, normal terminator guard)
 *  - module_contact.py (order-independent two-regime Blend into floor with
 *    sediment collar, coarse/fine Voronoi F1 grit, ring AO, spherical-cap grain normals)
 *  - Physically based GGX Cook-Torrance + PMREM IBL + L2 SH + Multi-Scattering + Lagarde Specular AO
 */

export const HEWN_VERTEX_SHADER = /* glsl */ `
  in vec3 a_dPdu;
  in vec3 a_dPdv;
  in vec3 a_II;
  in vec4 a_edge;
  in vec3 a_bary;

  out vec3 vWorldPos;
  out vec3 vWorldNormal;
  out vec2 vUv;
  out vec3 v_dPdu;
  out vec3 v_dPdv;
  out vec3 v_II;
  flat out vec4 v_edge;
  out vec3 v_bary;

  void main() {
    vec4 wp = modelMatrix * vec4(position, 1.0);
    vWorldPos = wp.xyz;
    vWorldNormal = normalize(mat3(modelMatrix) * normal);
    vUv = uv;
    v_dPdu = a_dPdu;
    v_dPdv = a_dPdv;
    v_II = a_II;
    v_edge = a_edge;
    v_bary = a_bary;
    gl_Position = projectionMatrix * viewMatrix * wp;
  }
`;

export const HEWN_FRAGMENT_SHADER = /* glsl */ `
  precision highp float;
  precision highp int;

  in vec3 vWorldPos;
  in vec3 vWorldNormal;
  in vec2 vUv;
  in vec3 v_dPdu;
  in vec3 v_dPdv;
  in vec3 v_II;
  flat in vec4 v_edge;
  in vec3 v_bary;

  // PBR & Heightmap Textures (heightmap is uncompressed Float32 RedFormat!)
  uniform sampler2D uHeightMap;
  uniform sampler2D uBaseMap;
  uniform sampler2D uNormalMap;
  uniform sampler2D uRoughMap;
  uniform sampler2D uAoMap;

  // Sharp-edge RGBA32F table (1024x64)
  uniform sampler2D uEdgeTex;
  uniform float uHasEdges;
  uniform mat4 uModelMatrix;
  uniform mat4 uInvModelMatrix;
  uniform mat3 uWorldNormalMatrix;

  // Contact Object Map (RGBA32F: R=top, G=bottom, B=SDF)
  uniform sampler2D uObjMap;
  uniform float uHasContact;
  uniform vec4 uObjBox;        // (u0, v0, du, dv) in floor mesh UV
  uniform vec2 uObjMapSize;
  uniform vec3 uContactShadowPos;
  uniform float uContactShadowRad;

  // Hewn POM Parameters (verbatim module_pom.py defaults)
  uniform float uDepth;
  uniform vec2 uUvScale;
  uniform float uUvRot;
  uniform float uTile;
  uniform float uClipMargin;
  uniform float uFloorCut;
  uniform float uCurvatureWeight; // 1.0 = Hewn, 0.0 = Plain POM
  uniform int uSteps;             // e.g. 48 or 64
  uniform int uRefineSteps;       // 3 or 4
  uniform int uShadowSteps;       // 12
  uniform float uShadowSoftness;  // 0.14
  uniform float uShadowStrength;  // 0.94
  uniform float uNormalStrength;  // 1.0
  uniform float uCavityStrength;  // relief height-cavity AO factor (0.0 for pure texAO, ~0.45 for crevice occlusion)
  uniform float uDither;          // 1.0 (jittered per Halton sample), 0.0 for deterministic validation
  uniform float uSampleSeed;      // per-Halton-sample seed

  // Interactive / Director Reveal Uniforms
  uniform float uPeelY;           // > 10 disables; pixels with vWorldPos.y > uPeelY discard (wireframe reveal!)
  uniform float uPeelBand;        // glowing glacier-sky scanline width (m)
  uniform float uPeelX;           // > -9 enables vertical split peel (for Thumbnail T1!)
  uniform float uCutY;            // > 10 disables; horizontal laser slice plane for B05
  uniform float uCutGlow;         // 1.0 in B05 laser slice, 0.0 in B12 clean split
  uniform float uSplitWorldX;     // live vertical split screen X for B03 (curvature wipe)
  uniform float uSplitEnabled;    // 0 or 1: left of split = Hewn, right = Plain POM (or flipped via uSplitFlip)
  uniform float uSplitFlip;       // 0 = left Hewn / right Plain; 1 = left Plain / right Hewn
  uniform float uMorphY;          // optional glow band at Y (for B11b material wave)
  uniform float uMorphMode;       // 0 = off, 1 = keep below uMorphY, 2 = keep above uMorphY
  uniform float uDebugMask;       // 0 = cinema PBR, 1 = exact coverage/hit validation mode!

  // Physically Based HDRI IBL + Extracted Key Uniforms (zero fake fill/ambient hacks!)
  ${PBR_IBL_UNIFORMS_GLSL}
  uniform float uRoughScale;      // 1.0 = unmodified Poly Haven roughness; < 1.0 only for wet pebbles
  uniform float uAlbedoTint;      // 1.0 = unmodified Poly Haven linear albedo
  uniform vec3 uAlbedoColor;      // (1,1,1) = unmodified linear albedo
  uniform float uFogDensity;
  uniform vec3 uFogColor;
  uniform float uFloorGridAlpha;  // optional 2-triangle ice-blue wireframe flash on floor (B10)
  uniform float uEdgeFeather;     // > 0 smoothly feathers 2-tri floor outer border into studio void!

  out vec4 fragColor;

  const float PI = 3.14159265359;
  const float MIN_COS = 0.05;

  float safeDiv(float a, float b) { return (abs(b) > 1e-20) ? (a / b) : 0.0; }
  float safeSqrt(float x) { return sqrt(max(x, 0.0)); }

  vec2 rotZ(vec2 v, float a) {
    float c = cos(a), s = sin(a);
    return vec2(c * v.x - s * v.y, s * v.x + c * v.y);
  }
  vec2 mapVec(vec2 v) { return rotZ(v * uUvScale, uUvRot); }

  // Interleaved Gradient Noise (Jorge Jimenez) + Halton seed — crisp blue-noise-like dither!
  float ignNoise(vec2 p, float seed) {
    vec2 q = p + vec2(seed * 47.13, seed * 91.7);
    return fract(52.9829189 * fract(dot(q, vec2(0.06711056, 0.00583715))));
  }

  // ---- Sharp-Edge Slab Struct (module_pom.py:1057-1137) ----
  struct EdgeSlab {
    vec2 uv0;
    vec2 vel;
    float under;
    float rate;
    float away;
    float activeFlag;
    float valid;
    mat3 frame;
  };

  // ---- Contact Object Map Evaluation (module_pom.py:775-789) ----
  vec3 sampleObjClip(vec2 u) {
    if (u.x < 0.0 || u.x > 1.0 || u.y < 0.0 || u.y > 1.0) return vec3(0.0);
    return texture(uObjMap, u).rgb;
  }

  struct ObjEval {
    float pointVal;
    float topVal;
    float sweptVal;
    float present;
  };

  ObjEval evalObj(vec2 u, float b_cur, float b_prev) {
    vec3 rgb = sampleObjClip(u);
    float edge = rgb.b * 1000.0 - 500.0;
    float under_top = min(rgb.r + b_cur, edge);
    float over_bot = -(rgb.g + b_cur);
    float over_prev = -(rgb.g + b_prev);
    ObjEval o;
    o.pointVal = min(under_top, over_bot);
    o.topVal = under_top;
    o.sweptVal = min(under_top, over_prev);
    o.present = (rgb.b > 0.5) ? 1.0 : 0.0;
    return o;
  }

  ${PBR_IBL_FUNCTIONS_GLSL}

  void main() {
    // 0. Live Laser Cut / Peel / Morph Clipping
    if (uCutY < 9.0 && vWorldPos.y > uCutY) discard;
    if (uPeelY < 9.0 && vWorldPos.y > uPeelY) discard;
    if (uPeelX > -9.0 && vWorldPos.x < uPeelX) discard;
    if (uMorphMode > 0.5 && uMorphMode < 1.5 && vWorldPos.y > uMorphY) discard;
    if (uMorphMode > 1.5 && vWorldPos.y < uMorphY) discard;

    float back = gl_FrontFacing ? 0.0 : 1.0;
    if (back > 0.5) discard;

    vec3 view = normalize(cameraPosition - vWorldPos);
    vec3 normal = normalize(vWorldNormal);

    // Determine effective curvature weight (supports live B03 horizontal wipe!)
    float curvW = uCurvatureWeight;
    float wipeDist = 999.0;
    if (uSplitEnabled > 0.5) {
      wipeDist = vWorldPos.x - uSplitWorldX;
      float side = (uSplitFlip < 0.5) ? step(uSplitWorldX, vWorldPos.x) : step(vWorldPos.x, uSplitWorldX);
      // side == 0 -> Hewn (curvW=1), side == 1 -> Plain POM (curvW=0)
      curvW = mix(1.0, 0.0, side);
    }

    // 1. Exact Tangent Frame & Second Fundamental Form Projection (module_pom.py:1001-1039)
    vec3 tu = mat3(uModelMatrix) * v_dPdu;
    vec3 tv = mat3(uModelMatrix) * v_dPdv;

    vec3 tv_x_n = cross(tv, normal);
    vec3 n_x_tu = cross(normal, tu);
    vec3 tu_x_tv = cross(tu, tv);
    float inv_det = safeDiv(1.0, dot(tu, tv_x_n));

    vec3 v_in = (-view) * inv_det;
    float a = dot(v_in, tv_x_n);
    float b = dot(v_in, n_x_tu);
    float c = max(-dot(v_in, tu_x_tv), MIN_COS);
    vec2 vel = vec2(a, b);

    float obj_scale = safeSqrt(safeDiv(length(tu_x_tv), length(cross(v_dPdu, v_dPdv))));
    float q = dot(vec3(a * a, a * b, b * b), v_II) * obj_scale;
    q = max(q, 0.0) * curvW;

    float disc = c * c - 2.0 * q * uDepth;
    float reaches_bottom = (disc > 0.0) ? 1.0 : 0.0;
    float t_bottom = safeDiv(2.0 * uDepth, c + safeSqrt(disc));
    float t_exit = min(safeDiv(2.0 * c, q), 1e4);
    float t_base = t_bottom * reaches_bottom + t_exit * (1.0 - reaches_bottom);
    float t_max = t_base;

    vec2 Vector = mapVec(vUv);

    // 2. Sharp-Edge Slab Setup (module_pom.py:1045-1137)
    EdgeSlab slabs[4];
    float warp = 0.0;
    if (uHasEdges > 0.5) {
      vec3 p_obj = (uInvModelMatrix * vec4(vWorldPos, 1.0)).xyz;
      vec3 dir_obj = mat3(uInvModelMatrix) * (-view);
      float t_cap = uDepth / MIN_COS;
      float t_curve_cap = (q > 1e-6) ? t_exit : 1e4;
      float t_need = t_base;
      float t_out_min = t_curve_cap;

      float rArr[4];
      rArr[0] = v_edge.x; rArr[1] = v_edge.y; rArr[2] = v_edge.z; rArr[3] = v_edge.w;

      float s_under[4];
      float s_cedge[4];
      float s_uat[4];
      float s_vat[4];
      float s_du[4];
      float s_dv[4];
      float s_valid[4];
      float s_away[4];
      float s_active[4];

      for (int e = 0; e < 4; e++) {
        float rk = rArr[e];
        float whole = floor(rk + 0.5);
        float valid = (whole > 0.5 && abs(rk - whole) < 0.01) ? 1.0 : 0.0;
        int row_y = int(floor((whole + 0.5) / 256.0));
        int row_x = int(whole) - row_y * 256;
        vec4 plane = texelFetch(uEdgeTex, ivec2(row_x * 4 + 0, row_y), 0);
        vec4 to_u  = texelFetch(uEdgeTex, ivec2(row_x * 4 + 1, row_y), 0);
        vec4 to_v  = texelFetch(uEdgeTex, ivec2(row_x * 4 + 2, row_y), 0);
        vec4 bnd   = texelFetch(uEdgeTex, ivec2(row_x * 4 + 3, row_y), 0);

        float per_depth = safeDiv(length(mat3(uModelMatrix) * plane.rgb), uDepth);
        float under = (dot(p_obj, plane.rgb) + plane.a) * per_depth;
        float c_edge = dot(dir_obj, plane.rgb) * per_depth;
        float u_at = dot(p_obj, to_u.rgb) + to_u.a;
        float v_at = dot(p_obj, to_v.rgb) + to_v.a;
        float du = dot(dir_obj, to_u.rgb);
        float dv = dot(dir_obj, to_v.rgb);

        float u_dist = max((du > 0.0) ? (bnd.z - u_at) : (u_at - bnd.x), 0.0);
        float v_dist = max((dv > 0.0) ? (bnd.w - v_at) : (v_at - bnd.y), 0.0);
        float t_box = min(u_dist / max(abs(du), 1e-6), v_dist / max(abs(dv), 1e-6));

        vec3 n_there = -plane.rgb;
        vec3 along_u = cross(to_v.rgb, n_there);
        vec3 along_v = cross(n_there, to_u.rgb);
        vec3 eU = normalize(mat3(uModelMatrix) * (along_u * dot(along_u, to_u.rgb)) + vec3(1e-12));
        vec3 eV = normalize(mat3(uModelMatrix) * (along_v * dot(along_v, to_v.rgb)) + vec3(1e-12));
        vec3 eN = normalize(uWorldNormalMatrix * n_there + vec3(1e-12));
        slabs[e].frame = mat3(eU, eV, eN);

        float is_away = (c_edge < 0.0) ? 1.0 : 0.0;
        float in_front = (1.0 - is_away) * ((under < 1.0) ? 1.0 : 0.0);
        float in_away = is_away * ((c_edge * t_base + under < 1.0) ? 1.0 : 0.0);
        float t_front = min(max(1.002 - under, 0.0) / max(c_edge, 1e-6), t_cap);
        float t_away_exit = max(under, 0.0) / max(-c_edge, 1e-6);
        float t_away = min(t_away_exit, t_cap);
        float t_e = valid * min(t_box, t_front * in_front + t_away * in_away);
        t_need = max(t_need, t_e);
        t_out_min = min(t_out_min, mix(1e4, t_away_exit, valid * is_away));

        s_under[e] = under; s_cedge[e] = c_edge;
        s_uat[e] = u_at; s_vat[e] = v_at; s_du[e] = du; s_dv[e] = dv;
        s_valid[e] = valid; s_away[e] = valid * is_away;
        s_active[e] = valid * max(in_front, in_away);
      }

      t_max = mix(t_base, max(t_base, min(t_need, t_out_min)), reaches_bottom);
      warp = 1.0 - clamp(safeDiv(t_base, t_max), 0.0, 1.0);

      for (int e = 0; e < 4; e++) {
        slabs[e].uv0 = mapVec(vec2(s_uat[e], s_vat[e]) - vUv) + Vector;
        slabs[e].vel = mapVec(vec2(s_du[e], s_dv[e]) * t_max);
        slabs[e].under = mix(10.0, s_under[e], s_valid[e]) - 1.0;
        slabs[e].rate = s_cedge[e] * t_max * s_valid[e];
        slabs[e].away = s_away[e];
        slabs[e].activeFlag = s_active[e];
        slabs[e].valid = s_valid[e];
      }
    }

    // 3. Normalized Parabolic Depth Coefficients (module_pom.py:1115-1119)
    float A = safeDiv(c * t_max, uDepth);
    float NB = safeDiv(t_max * t_max * q, -2.0 * uDepth);
    vec2 vel_mesh = vel * t_max;
    vec2 vel_tex = mapVec(vel_mesh);

    // 4. Linear March + Regula Falsi Secant Refinement (module_pom.py:815-865)
    float n_steps = float(uSteps);
    float rand01 = ignNoise(gl_FragCoord.xy, uSampleSeed);
    float jitter = -uDither * rand01 / n_steps;

    float found = 0.0;
    float s_lo = 0.0, f_lo = -1.0;
    float s_hi = 0.0, f_hi = 0.0;

    for (int k = 0; k < 64; k++) {
      if (k >= uSteps) break;
      float sk = (float(k) + 1.0) / n_steps + jitter;
      if (uHasEdges > 0.5) sk = sk * (warp * sk + (1.0 - warp));
      float b_val = (NB * sk + A) * sk - 1.0;
      float fk = texture(uHeightMap, Vector + vel_tex * sk).r + b_val;
      if (uHasEdges > 0.5) {
        for (int e = 0; e < 4; e++) {
          if (slabs[e].valid > 0.5) {
            float fe = texture(uHeightMap, slabs[e].uv0 + slabs[e].vel * sk).r + (slabs[e].rate * sk + slabs[e].under);
            fk = min(fk, fe);
          }
        }
      }
      if (fk > 0.0) {
        s_hi = sk; f_hi = fk; found = 1.0;
        break;
      }
      s_lo = sk; f_lo = fk;
    }

    if (found > 0.5) {
      for (int r = 0; r < 6; r++) {
        if (r >= uRefineSteps) break;
        float w = clamp(safeDiv(f_lo, f_lo - f_hi), 0.0, 1.0);
        float sm = mix(s_lo, s_hi, w);
        float bm = (NB * sm + A) * sm - 1.0;
        float fm = texture(uHeightMap, Vector + vel_tex * sm).r + bm;
        if (uHasEdges > 0.5) {
          for (int e = 0; e < 4; e++) {
            if (slabs[e].valid > 0.5) {
              float fe = texture(uHeightMap, slabs[e].uv0 + slabs[e].vel * sm).r + (slabs[e].rate * sm + slabs[e].under);
              fm = min(fm, fe);
            }
          }
        }
        if (fm > 0.0) { s_hi = sm; f_hi = fm; }
        else          { s_lo = sm; f_lo = fm; }
      }
    }

    float s_sec = mix(s_lo, s_hi, clamp(safeDiv(f_lo, f_lo - f_hi), 0.0, 1.0));
    float s = mix(1.0, s_sec, found);

    vec2 uv = Vector + vel_tex * s;
    vec2 uv_mesh = vUv + vel_mesh * s;
    float hit_depth = s * (NB * s + A);
    vec3 hit_pos = vWorldPos - view * (s * t_max);

    // Sharp-edge winning face resolution & open-exit discard (module_pom.py:1191-1226)
    vec3 frameHereU = normalize(tu + vec3(1e-12));
    vec3 frameHereV = normalize(tv + vec3(1e-12));
    mat3 frameHere = mat3(frameHereU, frameHereV, normal);
    mat3 frameHit = frameHere;

    float alpha = max(found, reaches_bottom);
    vec2 centered = abs(uv_mesh - 0.5);
    float inside = (max(centered.x, centered.y) < 0.5 - uClipMargin) ? 1.0 : 0.0;
    alpha *= mix(inside, 1.0, uTile);

    if (uHasEdges > 0.5) {
      float least = texture(uHeightMap, uv).r + ((NB * s + A) * s - 1.0);
      float missed = 1.0 - found;
      for (int e = 0; e < 4; e++) {
        if (slabs[e].valid > 0.5) {
          vec2 uv_there = slabs[e].uv0 + slabs[e].vel * s;
          float d_m1 = slabs[e].rate * s + slabs[e].under;
          float f_there = texture(uHeightMap, uv_there).r + d_m1;
          if (f_there < least) {
            least = f_there;
            uv = uv_there;
            frameHit = slabs[e].frame;
            hit_depth = clamp(d_m1 + 1.0, 0.0, 1.0);
          }
          float open_there = (f_there < -1e-4) ? 1.0 : 0.0;
          float disc_e = open_there * max(missed * slabs[e].valid, slabs[e].away);
          alpha *= (1.0 - disc_e);
        }
      }
    }

    float hit_height = texture(uHeightMap, uv).r;
    if (hit_height < uFloorCut) alpha = 0.0;

    // 5. Exact Contact UV Object Map March & Cutout (module_pom.py:868-926, 1242-1249)
    if (uHasContact > 0.5 && alpha > 0.5) {
      vec2 obj_uv0 = (vUv - uObjBox.xy) / uObjBox.zw;
      vec2 obj_vel = vel_mesh / uObjBox.zw;
      vec2 bmin = min(obj_uv0, obj_uv0 + obj_vel);
      vec2 bmax = max(obj_uv0, obj_uv0 + obj_vel);
      if (bmax.x > 0.0 && bmin.x < 1.0 && bmax.y > 0.0 && bmin.y < 1.0) {
        float obj_n = clamp(length(obj_vel * uObjMapSize) * 0.5, float(uSteps), 64.0);
        int obj_cnt = int(ceil(obj_n));
        float step_inv = 1.0 / obj_n;
        float obj_jit = -uDither * rand01 * step_inv;

        float oFound = 0.0, oSLo = 0.0, oSHi = 0.0;
        float pFound = 0.0, pSLo = 0.0, pSHi = 0.0;
        for (int k = 0; k < 64; k++) {
          if (k >= obj_cnt) break;
          float st = min((float(k) + 1.0) * step_inv + obj_jit, 1.0);
          float sp = max(st - step_inv, 0.0);
          float b_cur = (NB * st + A) * st - 1.0;
          float b_prv = (NB * sp + A) * sp - 1.0;
          ObjEval oe = evalObj(obj_uv0 + obj_vel * st, b_cur, b_prv);
          if (oFound < 0.5) { oSLo = sp; oSHi = st; if (oe.sweptVal > 0.0) oFound = 1.0; }
          if (pFound < 0.5) { pSLo = sp; pSHi = st; if (oe.pointVal > 0.0) pFound = 1.0; }
        }
        // 6-step bisection refinement (OBJECT_REFINES = 6)
        for (int r = 0; r < 6; r++) {
          float smA = 0.5 * (oSLo + oSHi);
          float bA = (NB * smA + A) * smA - 1.0;
          if (evalObj(obj_uv0 + obj_vel * smA, bA, 0.0).topVal > 0.0) oSHi = smA; else oSLo = smA;

          float smB = 0.5 * (pSLo + pSHi);
          float bB = (NB * smB + A) * smB - 1.0;
          if (evalObj(obj_uv0 + obj_vel * smB, bB, 0.0).pointVal > 0.0) pSHi = smB; else pSLo = smB;
        }
        float bCheck = (NB * oSHi + A) * oSHi - 1.0;
        float hit_a = oFound * ((evalObj(obj_uv0 + obj_vel * oSHi, bCheck, 0.0).pointVal > 0.0) ? 1.0 : 0.0);
        float obj_hit = max(hit_a, pFound);
        float s_obj = mix(pSHi, oSHi, hit_a);
        if (obj_hit > 0.5 && s_obj < s) {
          alpha = 0.0;
        }
      }
    }

    if (alpha < 0.5) discard;

    // Validation mode: output exact coverage (alpha=1) & encoded hit_pos for check_port parity!
    if (uDebugMask > 0.5) {
      fragColor = vec4(hit_pos * 0.5 + 0.5, 1.0);
      return;
    }

    // 6. Normal Map + Sharp-Edge Rotation + Relief Terminator Guard (module_pom.py:1278-1374)
    vec3 n_dec = texture(uNormalMap, uv).rgb * 2.0 - 1.0;
    vec3 n_sign = vec3(uUvScale.x < 0.0 ? -1.0 : 1.0, uUvScale.y < 0.0 ? -1.0 : 1.0, 1.0);
    vec3 n_rot = vec3(rotZ(n_dec.xy, -uUvRot), n_dec.z) * n_sign;

    vec3 T = normalize(tu - normal * dot(tu, normal));
    float handed = (dot(cross(normal, tu), tv) < 0.0) ? -1.0 : 1.0;
    vec3 B = cross(normal, T) * handed;
    vec3 n_map = normalize(T * n_rot.x + B * n_rot.y + normal * n_rot.z);
    vec3 N = normalize(mix(normal, n_map, uNormalStrength));

    if (uHasEdges > 0.5) {
      N = normalize(
        frameHit[0] * dot(N, frameHere[0]) +
        frameHit[1] * dot(N, frameHere[1]) +
        frameHit[2] * dot(N, frameHere[2])
      );
    }

    vec3 geomN = (uHasEdges > 0.5) ? frameHit[2] : normal;
    vec3 Lkey = normalize(uKeyDir);
    float geomNoL = dot(geomN, Lkey);
    // Smooth terminator normal guard (avoids hard vertical seam on smooth cylinders!)
    float termFade = 1.0 - smoothstep(-0.08, 0.14, geomNoL);
    if (termFade > 0.001) {
      float clip = max(dot(N, Lkey), 0.0) * termFade;
      N = normalize(N - Lkey * clip);
    }

    // 7. Exact Soft Relief Self-Shadow Raymarch (module_pom.py:1331-1354)
    float shadowVis = 1.0;
    float shGate = smoothstep(-0.02, 0.18, geomNoL);
    if (uShadowSteps > 0 && shGate > 0.001) {
      vec3 lv = Lkey * inv_det;
      float la = dot(lv, tv_x_n), lb = dot(lv, n_x_tu), lc = dot(lv, tu_x_tv);
      float travel = safeDiv(hit_depth * uDepth, max(lc, MIN_COS));
      vec2 light_vel = mapVec(vec2(la, lb) * travel);
      float occ = 0.0;
      for (int k = 0; k < 16; k++) {
        if (k >= uShadowSteps) break;
        float f = (float(k) + 1.0 - 0.35 * uDither * rand01) / float(uShadowSteps + 1);
        float g = 1.0 - f;
        float h = texture(uHeightMap, uv + light_vel * f).r;
        float below_sh = hit_depth * g - 1.0;
        occ = max(occ, (h + below_sh) * g);
      }
      float darkening = clamp(safeDiv(occ, uShadowSoftness), 0.0, 1.0) * uShadowStrength * shGate;
      shadowVis = 1.0 - darkening;
    }

    // 8. Physically Based HDRI IBL + Extracted Key Shading (ZERO fake fill/Phong/Fresnel hacks!)
    vec3 albedo = texture(uBaseMap, uv).rgb * uAlbedoTint * uAlbedoColor;
    float texAO = texture(uAoMap, uv).r;
    float roughness = clamp(texture(uRoughMap, uv).r * uRoughScale, 0.05, 0.98);
    float cavity = clamp(1.0 - hit_height, 0.0, 1.0);
    float ao = clamp(texAO, 0.02, 1.0) * (1.0 - uCavityStrength * pow(cavity, 1.6));

    // Analytic boulder cast shadow + tight contact AO ring on 2-tri river-pebble floor
    if (uContactShadowRad > 0.001) {
      vec3 toB = hit_pos - uContactShadowPos;
      float rXZ = length(toB.xz * vec2(1.0, 1.18));
      float contactAO = smoothstep(uContactShadowRad * 0.78, uContactShadowRad * 1.48, rXZ);
      ao *= (0.30 + 0.70 * contactAO);
      float tProj = max(0.0, (0.09 - hit_pos.y) / max(Lkey.y, 0.12));
      vec2 shPt = hit_pos.xz + Lkey.xz * tProj - uContactShadowPos.xz;
      float shDist = length(shPt * vec2(1.0, 1.18));
      float castVis = smoothstep(uContactShadowRad * 0.72, uContactShadowRad * 1.25, shDist);
      shadowVis *= (0.16 + 0.84 * castVis);
    }

    vec3 col = evalPhysicallyBasedLighting(N, view, albedo, roughness, ao, shadowVis, uMetalness, uF0);

    // 9. Director Emissive Scanlines & Visual Aids (strictly > 2.65 linear so ONLY emissives bloom!)
    if (uAovMode < 0.5) {
      if (uPeelY < 9.0) {
        float dPeel = uPeelY - vWorldPos.y;
        if (dPeel >= 0.0 && dPeel < uPeelBand) {
          float g = exp(-pow(dPeel / (uPeelBand * 0.26), 2.0));
          col += vec3(0.24, 0.74, 1.0) * g * 3.8;
        }
      }
      if (uPeelX > -9.0) {
        float dPx = vWorldPos.x - uPeelX;
        if (dPx >= 0.0 && dPx < 0.016) {
          float g = exp(-pow(dPx / 0.0045, 2.0));
          col += vec3(0.26, 0.76, 1.0) * g * 3.9;
        }
      }
      if (uCutY < 9.0 && uCutGlow > 0.01) {
        float dCut = uCutY - vWorldPos.y;
        if (dCut >= 0.0 && dCut < 0.016) {
          float g = exp(-pow(dCut / 0.0045, 2.0)) * uCutGlow;
          col += vec3(0.85, 0.93, 1.0) * g * 3.2;
        }
      }
      if (uMorphMode > 0.5) {
        float dm = abs(vWorldPos.y - uMorphY);
        if (dm < 0.012) {
          float g = exp(-pow(dm / 0.0036, 2.0));
          col += vec3(0.24, 0.74, 1.0) * g * 3.8;
        }
      }
      if (uSplitEnabled > 0.5) {
        float dw = abs(wipeDist);
        if (dw < 0.0055) {
          float g = 1.0 - dw / 0.0055;
          col = mix(col, vec3(0.92, 0.52, 0.36) * 3.2, g * 0.9);
        }
      }
      if (uFloorGridAlpha > 0.001) {
        vec3 dBary = fwidth(v_bary);
        vec3 a3 = smoothstep(vec3(0.0), dBary * 2.6, v_bary);
        float edgeFactor = 1.0 - min(min(a3.x, a3.y), a3.z);
        col = mix(col, vec3(0.32, 0.78, 1.0) * 3.6, edgeFactor * uFloorGridAlpha);
      }

      if (uFogDensity > 1e-5) {
        float dist = length(cameraPosition - hit_pos);
        float fog = 1.0 - exp(-uFogDensity * dist * dist);
        col = mix(col, uFogColor, clamp(fog, 0.0, 0.85));
      }
    }

    // Smooth radial edge feathering for 2-tri pebble floor (zero floating carpet border!)
    float outAlpha = 1.0;
    if (uEdgeFeather > 0.01) {
      vec2 edgeD = abs(vUv - 0.5) * 2.0;
      float rFloor = max(length(edgeD) * 0.92, max(edgeD.x, edgeD.y));
      outAlpha = 1.0 - smoothstep(1.0 - uEdgeFeather, 1.0, rFloor);
      if (outAlpha < 0.005) discard;
    }

    fragColor = vec4(col, outAlpha);
  }
`;

/**
 * Exact GLSL port of `module_contact.py:1976-2282` (`Blend into floor`) for our sloped
 * pale-taupe quarry boulder settling into the 2-triangle wet river-pebble plinth!
 */
export const BOULDER_CONTACT_VERTEX_SHADER = /* glsl */ `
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
`;

export const BOULDER_CONTACT_FRAGMENT_SHADER = /* glsl */ `
  precision highp float;

  in vec3 vWorldPos;
  in vec3 vWorldNormal;
  in vec2 vUv;

  uniform sampler2D uBoulderDiff;
  uniform sampler2D uBoulderNor;
  uniform sampler2D uBoulderRough;
  uniform sampler2D uBoulderAO;

  uniform sampler2D uFloorHeight;
  uniform sampler2D uFloorColor;
  uniform sampler2D uFloorRough;
  uniform sampler2D uFloorAO;

  // Floor projection (module_contact.py:2013-2045)
  uniform float uFloorY;
  uniform float uFloorW;
  uniform float uFloorD;
  uniform float uFloorDepth;
  uniform vec2 uFloorUvScale;

  // Blend into floor parameters (module_contact.py:1387-1427)
  uniform float uBlendAmount;    // 0 -> 1 animation gate
  uniform float uBlendHeight;    // e.g. 0.048 m
  uniform float uCoverage;       // e.g. 0.62
  uniform float uSlopeMin;       // 0.35 (strictly rejects overhangs!)
  uniform float uGrainSize;      // 0.011 m
  uniform vec3 uMatrixCol;       // interstitial river grit linear RGB

  // Physically Based HDRI IBL + Extracted Key Uniforms
  ${PBR_IBL_UNIFORMS_GLSL}
  uniform float uFloatTraceAlpha; // B10a oxide-orange dashed seam highlight when Contact is off!

  out vec4 fragColor;

  const float PI = 3.14159265359;

  // Fast crisp 3D Hash + Value Noise + fBm + Voronoi F1 (exact match to Blender procedural nodes)
  vec3 hash33(vec3 p) {
    p = fract(p * vec3(0.1031, 0.1030, 0.0973));
    p += dot(p, p.yxz + 33.33);
    return fract((p.xxy + p.yxx) * p.zyx);
  }

  float vnoise3(vec3 p) {
    vec3 i = floor(p);
    vec3 f = fract(p);
    f = f * f * (3.0 - 2.0 * f);
    float n000 = hash33(i + vec3(0,0,0)).x;
    float n100 = hash33(i + vec3(1,0,0)).x;
    float n010 = hash33(i + vec3(0,1,0)).x;
    float n110 = hash33(i + vec3(1,1,0)).x;
    float n001 = hash33(i + vec3(0,0,1)).x;
    float n101 = hash33(i + vec3(1,0,1)).x;
    float n011 = hash33(i + vec3(0,1,1)).x;
    float n111 = hash33(i + vec3(1,1,1)).x;
    float nx00 = mix(n000, n100, f.x);
    float nx10 = mix(n010, n110, f.x);
    float nx01 = mix(n001, n101, f.x);
    float nx11 = mix(n011, n111, f.x);
    return mix(mix(nx00, nx10, f.y), mix(nx01, nx11, f.y), f.z);
  }

  float fbm3(vec3 p) {
    float v = 0.0, amp = 0.5, freq = 1.0;
    for (int i = 0; i < 4; i++) {
      v += amp * vnoise3(p * freq);
      freq *= 2.03;
      amp *= 0.52;
    }
    return v;
  }

  struct VorF1 { float dist; vec3 col; vec3 posWorld; };
  VorF1 voronoi3D(vec3 p, float scale) {
    vec3 sp = p * scale;
    vec3 ip = floor(sp);
    vec3 fp = fract(sp);
    float bestD = 8.0;
    vec3 bestCol = vec3(0.0);
    vec3 bestCell = ip;
    for (int z = -1; z <= 1; z++) {
      for (int y = -1; y <= 1; y++) {
        for (int x = -1; x <= 1; x++) {
          vec3 g = vec3(float(x), float(y), float(z));
          vec3 h = hash33(ip + g);
          vec3 r = g + h - fp;
          float d = length(r);
          if (d < bestD) {
            bestD = d;
            bestCol = hash33(ip + g + 17.3);
            bestCell = ip + g + h;
          }
        }
      }
    }
    VorF1 outV;
    outV.dist = bestD;
    outV.col = bestCol;
    outV.posWorld = bestCell / scale;
    return outV;
  }

  ${PBR_IBL_FUNCTIONS_GLSL}

  void main() {
    vec3 P = vWorldPos;
    vec3 geoN = normalize(vWorldNormal);
    vec3 V = normalize(cameraPosition - P);

    // Base boulder PBR with derivative tangent frame
    vec3 dp1 = dFdx(P), dp2 = dFdy(P);
    vec2 duv1 = dFdx(vUv), duv2 = dFdy(vUv);
    vec3 T = normalize(dp1 * duv2.y - dp2 * duv1.y + vec3(1e-7));
    T = normalize(T - geoN * dot(T, geoN));
    vec3 B = cross(geoN, T);
    vec3 nTex = texture(uBoulderNor, vUv).rgb * 2.0 - 1.0;
    nTex.xy *= 1.35;
    vec3 nBase = normalize(T * nTex.x + B * nTex.y + geoN * nTex.z);

    // Unmodified raw linear quarry granite albedo & roughness (physical dry rock F0)
    vec3 objAlb = texture(uBoulderDiff, vUv).rgb;
    float objRough = clamp(texture(uBoulderRough, vUv).r, 0.20, 0.96);
    float objAO = texture(uBoulderAO, vUv).r;
    float objF0 = uF0;

    // --- Exact 'Blend into floor' math (module_contact.py:2013-2282) ---
    vec3 nFloor = vec3(0.0, 1.0, 0.0);
    vec2 uvFloorMesh = vec2(P.x / uFloorW + 0.5, 0.5 - P.z / uFloorD);
    vec2 uvFloor = uvFloorMesh * uFloorUvScale;
    float inBounds = (uvFloorMesh.x >= 0.0 && uvFloorMesh.x <= 1.0 && uvFloorMesh.y >= 0.0 && uvFloorMesh.y <= 1.0) ? 1.0 : 0.0;

    float dMesh = P.y - uFloorY;
    float hFloor = texture(uFloorHeight, uvFloor).r;
    float hAbove = dMesh + (1.0 - hFloor) * uFloorDepth;

    // Two-regime slope gate (strictly sheds overhangs dot(nBase, up) < 0!)
    float nDot = dot(nBase, nFloor);
    float cavity = 1.0 - objAO;
    float nDotEff = nDot + 0.30 * cavity;
    float slopeCoarse = smoothstep(uSlopeMin - 0.15, uSlopeMin + 0.25, nDotEff);
    float noOverhang = smoothstep(min(-0.15, uSlopeMin - 0.35), min(0.0, uSlopeMin - 0.10), nDot);
    float slopeCollar = smoothstep(uSlopeMin - 0.28, uSlopeMin + 0.06, nDotEff) * noOverhang;

    float grainSafe = max(uGrainSize, 1e-4);
    float scaleCoarse = 1.0 / grainSafe;
    float nMacro = fbm3(P * (scaleCoarse * 0.22));
    vec3 nMicroVec = vec3(
      fbm3(P * (scaleCoarse * 1.25)),
      fbm3(P * (scaleCoarse * 1.25) + vec3(13.7, 5.1, 2.3)),
      fbm3(P * (scaleCoarse * 1.25) + vec3(3.1, 19.4, 9.8))
    );
    float nMicro = nMicroVec.x;
    vec3 Pwarp = P + (nMicroVec - 0.5) * (grainSafe * 0.45);

    float blendH = uBlendHeight * uBlendAmount;
    float hEff = max(blendH, 1e-5) * (1.0 + 0.70 * cavity);
    float negLim = -max(0.02, uFloorDepth * 0.45);
    float inH = (hAbove > negLim && blendH > 1e-5) ? 1.0 : 0.0;
    float hNorm = max(hAbove, 0.0) / hEff;

    // Regime A: organic banked fine-sediment collar
    float covOn = clamp(uCoverage / 0.08, 0.0, 1.0);
    float macroBay = mix(0.28, 1.45, smoothstep(0.22, 0.76, nMacro));
    float collarTop = (uCoverage * 0.48 + 0.28) * slopeCollar * macroBay * (nMicro * 0.55 + 0.65);
    float collarOn = clamp(collarTop / 0.045, 0.0, 1.0);
    float collarMask = clamp((collarTop + 0.045 - hNorm) / 0.09, 0.0, 1.0) * covOn * collarOn;

    // Regime B1: clustered coarse Voronoi F1 grains + contact AO ring
    VorF1 vc = voronoi3D(Pwarp, scaleCoarse);
    float rMax = mix(0.46, 0.66, uCoverage);
    float grainDisc = clamp((rMax + 0.028 - vc.dist) / 0.056, 0.0, 1.0);
    float cluster = smoothstep(0.20, 0.76, nMacro);
    float hDecay = 1.0 - smoothstep(0.0, 1.0, hNorm);
    float prob = uCoverage * slopeCoarse * hDecay * (cluster * 2.5 + 0.65);
    float grainAlive = (vc.col.r < prob) ? 1.0 : 0.0;
    float grains = grainDisc * grainAlive;
    float ringOuter = 1.0 - smoothstep(rMax, rMax + 0.14, vc.dist);
    float grainRing = clamp(ringOuter * (1.0 - grainDisc) * grainAlive * inH * inBounds, 0.0, 1.0);
    float ringAO = 1.0 - 0.45 * grainRing;

    // Regime B2: fine grit (1.8x coarse scale)
    float scaleFine = scaleCoarse * 1.8;
    VorF1 vf = voronoi3D(Pwarp, scaleFine);
    float fineDisc = clamp((0.54 - vf.dist) / 0.10, 0.0, 1.0);
    float hFine = 1.0 - smoothstep(0.0, 0.72, hNorm);
    float slopeFine = max(slopeCoarse, slopeCollar * 0.60);
    float probF = uCoverage * slopeFine * hFine * (cluster * 1.9 + 0.55);
    float fines = fineDisc * ((vf.col.r < probF) ? 1.0 : 0.0);

    float mask = clamp(max(collarMask, max(grains, fines)) * inH * inBounds * uBlendAmount, 0.0, 1.0);

    // Damp river-grit PBR contrast for Blend into floor
    vec3 flCol = texture(uFloorColor, uvFloor).rgb * 0.56;
    float highStone = mix(0.0, 0.72, smoothstep(0.50, 0.82, hFloor));
    flCol = mix(flCol, uMatrixCol * 0.78, highStone);
    float flAO = mix(1.0, texture(uFloorAO, uvFloor).r, 0.85);
    flCol *= flAO * (vc.col.g * 0.22 + 0.84);
    float flRough = clamp(texture(uFloorRough, uvFloor).r * 0.56 + 0.04, 0.14, 0.86);
    float flF0 = 0.036 * flAO;

    // Front-hemisphere spherical-cap grain normal (module_contact.py:2238-2248, natural damp grit)
    vec3 dC = (Pwarp - vc.posWorld) * scaleCoarse;
    vec3 dF = (Pwarp - vf.posWorld) * scaleFine;
    vec3 dLocal = mix(dF * 0.32, dC * 0.44, grains);
    float geoUp = max(dot(geoN, nFloor), 0.0);
    vec3 nRef = normalize(mix(geoN, nFloor, slopeCoarse * geoUp * 0.30));
    vec3 dTan = dLocal - nRef * dot(dLocal, nRef);
    vec3 nGrain = normalize(nRef + dTan);

    vec3 alb = mix(objAlb * ringAO, flCol, mask);
    float rough = mix(objRough, flRough, mask);
    float dielecF0 = mix(objF0 * ringAO, flF0, mask);
    vec3 N = normalize(mix(nBase, nGrain, mask));

    float sinkAO = smoothstep(-0.04, 0.06, hAbove) * 0.55 + 0.45;
    float ao = mix(objAO, flAO, mask) * sinkAO;

    vec3 col = evalPhysicallyBasedLighting(N, V, alb, rough, ao, 1.0, uMetalness, dielecF0);

    // B10a oxide-orange dashed seam trace right at y = uFloorY when Contact is OFF
    if (uAovMode < 0.5 && uFloatTraceAlpha > 0.01) {
      float dy = abs(P.y - uFloorY);
      if (dy < 0.0055) {
        float dash = step(0.32, fract(atan(P.z, P.x) * 9.0));
        col = mix(col, vec3(0.92, 0.48, 0.28) * 3.2, (1.0 - dy / 0.0055) * dash * uFloatTraceAlpha);
      }
    }

    fragColor = vec4(col, 1.0);
  }
`;

export const WIREFRAME_SHELL_VERTEX_SHADER = /* glsl */ `
  in vec3 a_bary;
  out vec3 vWorldPos;
  out vec2 vUv;
  out vec3 vNormal;

  void main() {
    vec4 wp = modelMatrix * vec4(position, 1.0);
    vWorldPos = wp.xyz;
    vUv = uv;
    vNormal = normalize(mat3(modelMatrix) * normal);
    gl_Position = projectionMatrix * viewMatrix * wp;
  }
`;

export const WIREFRAME_SHELL_FRAGMENT_SHADER = /* glsl */ `
  precision highp float;

  in vec3 vWorldPos;
  in vec2 vUv;
  in vec3 vNormal;

  uniform vec2 uGridFreq;
  uniform vec3 uColor;
  uniform float uOpacity;
  uniform float uLineWidth;
  uniform float uMinY;
  uniform float uMaxY;
  uniform float uMaxX;
  uniform float uFillAlpha;

  out vec4 fragColor;

  void main() {
    if (vWorldPos.y < uMinY || vWorldPos.y > uMaxY || vWorldPos.x > uMaxX) discard;

    vec2 coord = vUv * uGridFreq;
    vec2 grid = abs(fract(coord - 0.5) - 0.5) / max(fwidth(coord), vec2(1e-5));
    float line = 1.0 - min(min(grid.x, grid.y), 1.0);
    float edgeMask = smoothstep(0.0, uLineWidth, line * uLineWidth);

    vec3 V = normalize(cameraPosition - vWorldPos);
    float fres = 0.55 + 0.45 * pow(1.0 - abs(dot(normalize(vNormal), V)), 2.0);

    float alpha = max(edgeMask * uOpacity * fres, uFillAlpha * fres * uOpacity);
    if (alpha < 0.005) discard;
    fragColor = vec4(uColor * (1.2 + 0.7 * edgeMask), alpha);
  }
`;
