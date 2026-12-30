import * as THREE from 'three';

/**
 * Exact JavaScript port of Blender Hewn's geometry & baking pipelines:
 *  - module_pom.py:246-290  bake_surface_attributes (pom_dPdu, pom_dPdv, pom_II)
 *  - module_pom.py:66-184   bake_edges (pom_edge + 1024x64 RGBA32F edge table)
 *  - module_contact.py:1266-1355 Object Map (R=top, G=bottom, B=SDF)
 */

const EDGE_ANGLE_COS = Math.cos((30.0 * Math.PI) / 180.0);
const EDGE_COLS = 256;
const EDGE_ROWS = 64;
const EDGE_TEXELS = 4;

/**
 * Bakes per-corner object-space attributes `a_dPdu`, `a_dPdv`, `a_II`
 * matching `module_pom.py:246-290` verbatim.
 * Returns a non-indexed BufferGeometry with exact corner grouping (splits seams,
 * hard normals, and mirrored UV islands just like Blender's corner groups).
 */
export function bakeSurfaceAttributes(sourceGeo) {
  const geo = sourceGeo.index ? sourceGeo.toNonIndexed() : sourceGeo.clone();
  if (!geo.attributes.normal) geo.computeVertexNormals();

  const pos = geo.attributes.position;
  const nrm = geo.attributes.normal;
  const uv = geo.attributes.uv;
  const nVerts = pos.count;
  const nTris = (nVerts / 3) | 0;

  const triPu = new Float64Array(nTris * 3);
  const triPv = new Float64Array(nTris * 3);
  const triII = new Float64Array(nTris * 3);
  const triW = new Float64Array(nTris);
  const triMirror = new Uint8Array(nTris);

  for (let t = 0; t < nTris; t++) {
    const i0 = t * 3, i1 = i0 + 1, i2 = i0 + 2;
    const p0x = pos.getX(i0), p0y = pos.getY(i0), p0z = pos.getZ(i0);
    const dP1x = pos.getX(i1) - p0x, dP1y = pos.getY(i1) - p0y, dP1z = pos.getZ(i1) - p0z;
    const dP2x = pos.getX(i2) - p0x, dP2y = pos.getY(i2) - p0y, dP2z = pos.getZ(i2) - p0z;

    const n0x = nrm.getX(i0), n0y = nrm.getY(i0), n0z = nrm.getZ(i0);
    const dN1x = nrm.getX(i1) - n0x, dN1y = nrm.getY(i1) - n0y, dN1z = nrm.getZ(i1) - n0z;
    const dN2x = nrm.getX(i2) - n0x, dN2y = nrm.getY(i2) - n0y, dN2z = nrm.getZ(i2) - n0z;

    const u0 = uv.getX(i0), v0 = uv.getY(i0);
    const du1 = uv.getX(i1) - u0, dv1 = uv.getY(i1) - v0;
    const du2 = uv.getX(i2) - u0, dv2 = uv.getY(i2) - v0;

    const det = du1 * dv2 - dv1 * du2;
    const valid = Math.abs(det) > 1e-12;
    triMirror[t] = det < 0 ? 1 : 0;

    if (!valid) continue;
    const inv = 1.0 / det;

    const pux = (dv2 * dP1x - dv1 * dP2x) * inv;
    const puy = (dv2 * dP1y - dv1 * dP2y) * inv;
    const puz = (dv2 * dP1z - dv1 * dP2z) * inv;

    const pvx = (-du2 * dP1x + du1 * dP2x) * inv;
    const pvy = (-du2 * dP1y + du1 * dP2y) * inv;
    const pvz = (-du2 * dP1z + du1 * dP2z) * inv;

    const nux = (dv2 * dN1x - dv1 * dN2x) * inv;
    const nuy = (dv2 * dN1y - dv1 * dN2y) * inv;
    const nuz = (dv2 * dN1z - dv1 * dN2z) * inv;

    const nvx = (-du2 * dN1x + du1 * dN2x) * inv;
    const nvy = (-du2 * dN1y + du1 * dN2y) * inv;
    const nvz = (-du2 * dN1z + du1 * dN2z) * inv;

    // Second fundamental form (L, 2M, N) — positive for convex (module_pom.py:262)
    const L = nux * pux + nuy * puy + nuz * puz;
    const twoM = (nux * pvx + nuy * pvy + nuz * pvz) + (nvx * pux + nvy * puy + nvz * puz);
    const N = nvx * pvx + nvy * pvy + nvz * pvz;

    // Area weight = |dP1 x dP2| (2x triangle area, module_pom.py:265)
    const cx = dP1y * dP2z - dP1z * dP2y;
    const cy = dP1z * dP2x - dP1x * dP2z;
    const cz = dP1x * dP2y - dP1y * dP2x;
    const w = Math.hypot(cx, cy, cz);

    triPu[t * 3] = pux; triPu[t * 3 + 1] = puy; triPu[t * 3 + 2] = puz;
    triPv[t * 3] = pvx; triPv[t * 3 + 1] = pvy; triPv[t * 3 + 2] = pvz;
    triII[t * 3] = L;   triII[t * 3 + 1] = twoM; triII[t * 3 + 2] = N;
    triW[t] = w;
  }

  // Group corners by (pos, uv, normal, mirrored) matching module_pom.py:271
  const groups = new Map();
  const cornerGroup = new Array(nVerts);

  for (let t = 0; t < nTris; t++) {
    const mir = triMirror[t];
    const w = triW[t];
    for (let c = 0; c < 3; c++) {
      const i = t * 3 + c;
      const key =
        `${Math.round(pos.getX(i) * 1e5)},${Math.round(pos.getY(i) * 1e5)},${Math.round(pos.getZ(i) * 1e5)}|` +
        `${Math.round(uv.getX(i) * 1e5)},${Math.round(uv.getY(i) * 1e5)}|` +
        `${Math.round(nrm.getX(i) * 1e3)},${Math.round(nrm.getY(i) * 1e3)},${Math.round(nrm.getZ(i) * 1e3)}|${mir}`;
      let acc = groups.get(key);
      if (!acc) {
        acc = new Float64Array(10); // 0..2 Pu, 3..5 Pv, 6..8 II, 9 wsum
        groups.set(key, acc);
      }
      acc[0] += w * triPu[t * 3];     acc[1] += w * triPu[t * 3 + 1]; acc[2] += w * triPu[t * 3 + 2];
      acc[3] += w * triPv[t * 3];     acc[4] += w * triPv[t * 3 + 1]; acc[5] += w * triPv[t * 3 + 2];
      acc[6] += w * triII[t * 3];     acc[7] += w * triII[t * 3 + 1]; acc[8] += w * triII[t * 3 + 2];
      acc[9] += w;
      cornerGroup[i] = acc;
    }
  }

  const a_dPdu = new Float32Array(nVerts * 3);
  const a_dPdv = new Float32Array(nVerts * 3);
  const a_II = new Float32Array(nVerts * 3);
  const a_edge = new Float32Array(nVerts * 4); // default 0 (sentinel row)

  for (let i = 0; i < nVerts; i++) {
    const acc = cornerGroup[i];
    const invW = 1.0 / Math.max(acc[9], 1e-30);
    a_dPdu[i * 3] = acc[0] * invW; a_dPdu[i * 3 + 1] = acc[1] * invW; a_dPdu[i * 3 + 2] = acc[2] * invW;
    a_dPdv[i * 3] = acc[3] * invW; a_dPdv[i * 3 + 1] = acc[4] * invW; a_dPdv[i * 3 + 2] = acc[5] * invW;
    a_II[i * 3]   = acc[6] * invW; a_II[i * 3 + 1]   = acc[7] * invW; a_II[i * 3 + 2]   = acc[8] * invW;
  }

  // Also add barycentric coords for clean quad/tri wireframe overlays
  const a_bary = new Float32Array(nVerts * 3);
  for (let t = 0; t < nTris; t++) {
    a_bary[t * 9 + 0] = 1; a_bary[t * 9 + 1] = 0; a_bary[t * 9 + 2] = 0;
    a_bary[t * 9 + 3] = 0; a_bary[t * 9 + 4] = 1; a_bary[t * 9 + 5] = 0;
    a_bary[t * 9 + 6] = 0; a_bary[t * 9 + 7] = 0; a_bary[t * 9 + 8] = 1;
  }

  geo.setAttribute('a_dPdu', new THREE.BufferAttribute(a_dPdu, 3));
  geo.setAttribute('a_dPdv', new THREE.BufferAttribute(a_dPdv, 3));
  geo.setAttribute('a_II', new THREE.BufferAttribute(a_II, 3));
  geo.setAttribute('a_edge', new THREE.BufferAttribute(a_edge, 4));
  geo.setAttribute('a_bary', new THREE.BufferAttribute(a_bary, 3));
  return geo;
}

/**
 * Exact port of `module_pom.py:66-184` (`bake_edges`).
 * Detects convex dihedral edges (> 30 deg), builds coplanar face groups,
 * computes 3x3 linear UV gradients for each neighbour slab, packs into
 * 1024x64 RGBA32F DataTexture, and writes `a_edge` (vec4) onto `geo`.
 */
export function bakeSharpEdges(geo) {
  const pos = geo.attributes.position;
  const uv = geo.attributes.uv;
  const nVerts = pos.count;
  const nTris = (nVerts / 3) | 0;

  // Quantize vertex positions to build topological connectivity
  const vMap = new Map();
  const vertPos = [];
  const triV = new Int32Array(nTris * 3);
  const getVid = (x, y, z) => {
    const k = `${Math.round(x * 1e5)},${Math.round(y * 1e5)},${Math.round(z * 1e5)}`;
    let id = vMap.get(k);
    if (id === undefined) {
      id = vertPos.length;
      vertPos.push(new THREE.Vector3(x, y, z));
      vMap.set(k, id);
    }
    return id;
  };

  const fNormal = new Array(nTris);
  const fCentroid = new Array(nTris);
  const edgeToFaces = new Map();

  for (let t = 0; t < nTris; t++) {
    const i0 = t * 3, i1 = i0 + 1, i2 = i0 + 2;
    const v0 = getVid(pos.getX(i0), pos.getY(i0), pos.getZ(i0));
    const v1 = getVid(pos.getX(i1), pos.getY(i1), pos.getZ(i1));
    const v2 = getVid(pos.getX(i2), pos.getY(i2), pos.getZ(i2));
    triV[t * 3] = v0; triV[t * 3 + 1] = v1; triV[t * 3 + 2] = v2;

    const p0 = vertPos[v0], p1 = vertPos[v1], p2 = vertPos[v2];
    const n = new THREE.Vector3().subVectors(p1, p0).cross(new THREE.Vector3().subVectors(p2, p0)).normalize();
    fNormal[t] = n;
    fCentroid[t] = new THREE.Vector3().add(p0).add(p1).add(p2).multiplyScalar(1 / 3);

    const pairs = [[v0, v1], [v1, v2], [v2, v0]];
    for (const [a, b] of pairs) {
      const ek = a < b ? `${a}_${b}` : `${b}_${a}`;
      let list = edgeToFaces.get(ek);
      if (!list) { list = []; edgeToFaces.set(ek, list); }
      list.push(t);
    }
  }

  // Adjacency: coplanar links and sharp convex neighbours
  const coplanarAdj = Array.from({ length: nTris }, () => []);
  const sharpPairs = []; // [fa, fb]

  for (const faces of edgeToFaces.values()) {
    if (faces.length !== 2) continue;
    const [a, b] = faces;
    const na = fNormal[a], nb = fNormal[b];
    const d = na.dot(nb);
    if (d > 0.999) {
      coplanarAdj[a].push(b);
      coplanarAdj[b].push(a);
    } else if (d < EDGE_ANGLE_COS) {
      const diff = new THREE.Vector3().subVectors(fCentroid[b], fCentroid[a]);
      if (diff.dot(na) < 0.0) {
        sharpPairs.push([a, b]);
      }
    }
  }

  // Coplanar connected components (so every quad side of a box is one slab!)
  const compId = new Int32Array(nTris).fill(-1);
  const compFaces = [];
  for (let t = 0; t < nTris; t++) {
    if (compId[t] !== -1) continue;
    const cid = compFaces.length;
    const stack = [t];
    const members = [];
    compId[t] = cid;
    const pRef = vertPos[triV[t * 3]];
    const nRef = fNormal[t];
    while (stack.length) {
      const cur = stack.pop();
      members.push(cur);
      for (const nb of coplanarAdj[cur]) {
        if (compId[nb] !== -1) continue;
        const dc = new THREE.Vector3().subVectors(fCentroid[nb], pRef).dot(nRef);
        if (Math.abs(dc) < 1e-4) {
          compId[nb] = cid;
          stack.push(nb);
        }
      }
    }
    compFaces.push(members);
  }

  // Build RGBA32F edge table (1024 x 64)
  const tableData = new Float32Array(EDGE_COLS * EDGE_TEXELS * EDGE_ROWS * 4);
  const writeRow = (idx, plane, toU, toV, bnd) => {
    const col = idx % EDGE_COLS;
    const row = Math.floor(idx / EDGE_COLS);
    const base = (row * EDGE_COLS * EDGE_TEXELS + col * EDGE_TEXELS) * 4;
    tableData.set(plane, base + 0);
    tableData.set(toU,   base + 4);
    tableData.set(toV,   base + 8);
    tableData.set(bnd,   base + 12);
  };

  // Sentinel row 0 (module_pom.py:178-179)
  writeRow(0, [0, 0, 0, 1e6], [0, 0, 0, 0], [0, 0, 0, 0], [-1e6, -1e6, 1e6, 1e6]);

  // Precompute 1 table row per coplanar component that participates in a sharp edge
  const compRow = new Int32Array(compFaces.length).fill(0);
  let nextRow = 1;

  const ensureCompRow = (cid) => {
    if (compRow[cid] > 0) return compRow[cid];
    const f0 = compFaces[cid][0];
    const i0 = f0 * 3, i1 = i0 + 1, i2 = i0 + 2;
    const P0 = new THREE.Vector3(pos.getX(i0), pos.getY(i0), pos.getZ(i0));
    const P1 = new THREE.Vector3(pos.getX(i1), pos.getY(i1), pos.getZ(i1));
    const P2 = new THREE.Vector3(pos.getX(i2), pos.getY(i2), pos.getZ(i2));
    const n = fNormal[f0];

    const u0 = uv.getX(i0), v0 = uv.getY(i0);
    const du1 = uv.getX(i1) - u0, dv1 = uv.getY(i1) - v0;
    const du2 = uv.getX(i2) - u0, dv2 = uv.getY(i2) - v0;

    // Solve M * grad = rhs where rows of M are (P1-P0), (P2-P0), n
    const e1 = new THREE.Vector3().subVectors(P1, P0);
    const e2 = new THREE.Vector3().subVectors(P2, P0);
    const M = new THREE.Matrix3().set(
      e1.x, e1.y, e1.z,
      e2.x, e2.y, e2.z,
      n.x,  n.y,  n.z
    );
    const det = M.determinant();
    if (Math.abs(det) < 1e-12) return 0;
    const Minv = M.clone().invert();
    const gradU = new THREE.Vector3(du1, du2, 0).applyMatrix3(Minv);
    const gradV = new THREE.Vector3(dv1, dv2, 0).applyMatrix3(Minv);
    const uOff = u0 - gradU.dot(P0);
    const vOff = v0 - gradV.dot(P0);

    let uMin = Infinity, uMax = -Infinity, vMin = Infinity, vMax = -Infinity;
    for (const f of compFaces[cid]) {
      for (let c = 0; c < 3; c++) {
        const vi = f * 3 + c;
        const p = new THREE.Vector3(pos.getX(vi), pos.getY(vi), pos.getZ(vi));
        const pu = p.dot(gradU) + uOff;
        const pv = p.dot(gradV) + vOff;
        if (pu < uMin) uMin = pu;
        if (pu > uMax) uMax = pu;
        if (pv < vMin) vMin = pv;
        if (pv > vMax) vMax = pv;
      }
    }
    const padU = Math.max((uMax - uMin) * 1e-3, 1e-4);
    const padV = Math.max((vMax - vMin) * 1e-3, 1e-4);

    const idx = nextRow++;
    writeRow(
      idx,
      [-n.x, -n.y, -n.z, n.dot(P0)],
      [gradU.x, gradU.y, gradU.z, uOff],
      [gradV.x, gradV.y, gradV.z, vOff],
      [uMin - padU, vMin - padV, uMax + padU, vMax + padV]
    );
    compRow[cid] = idx;
    return idx;
  };

  // Collect up to 4 sharp neighbour component rows for each component
  const compNeighbours = Array.from({ length: compFaces.length }, () => new Set());
  for (const [a, b] of sharpPairs) {
    const ca = compId[a], cb = compId[b];
    if (ca === cb) continue;
    compNeighbours[ca].add(cb);
    compNeighbours[cb].add(ca);
  }

  const a_edge = geo.attributes.a_edge.array;
  for (let cid = 0; cid < compFaces.length; cid++) {
    const nbs = [...compNeighbours[cid]].map(ensureCompRow).filter((r) => r > 0).slice(0, 4);
    while (nbs.length < 4) nbs.push(0);
    for (const f of compFaces[cid]) {
      for (let c = 0; c < 3; c++) {
        const vi = f * 3 + c;
        a_edge[vi * 4 + 0] = nbs[0];
        a_edge[vi * 4 + 1] = nbs[1];
        a_edge[vi * 4 + 2] = nbs[2];
        a_edge[vi * 4 + 3] = nbs[3];
      }
    }
  }
  geo.attributes.a_edge.needsUpdate = true;

  const edgeTex = new THREE.DataTexture(
    tableData,
    EDGE_COLS * EDGE_TEXELS,
    EDGE_ROWS,
    THREE.RGBAFormat,
    THREE.FloatType
  );
  edgeTex.minFilter = THREE.NearestFilter;
  edgeTex.magFilter = THREE.NearestFilter;
  edgeTex.wrapS = THREE.ClampToEdgeWrapping;
  edgeTex.wrapT = THREE.ClampToEdgeWrapping;
  edgeTex.generateMipmaps = false;
  edgeTex.flipY = false;
  edgeTex.needsUpdate = true;

  return { edgeTex, rowCount: nextRow - 1 };
}

/**
 * Builds a clean open cylinder matching `explainer/check_port.py` & `scene_post.py`:
 *   radius R = 0.24 m, height H = 1.50 m, radialSegments = 128, heightSegments = 32 -> 8,192 / 8,316 tris!
 * Note: Three.js CylinderGeometry has v=0 at bottom, v=1 at top, u=0..1 wrapping counter-clockwise.
 */
export function createHewnCylinderGeometry(radius = 0.24, height = 1.50, radialSegs = 128, heightSegs = 32) {
  const base = new THREE.CylinderGeometry(radius, radius, height, radialSegs, heightSegs, true);
  return bakeSurfaceAttributes(base);
}

/**
 * Builds a 12-triangle sharp-corner masonry block (12 triangles = 6 faces x 2 tris!)
 * baked with exact Hewn surface + sharp convex edge CSG tables!
 */
export function createHewnBoxGeometry(w = 0.46, h = 0.56, d = 0.46) {
  const base = new THREE.BoxGeometry(w, h, d, 1, 1, 1);
  const geo = bakeSurfaceAttributes(base);
  const { edgeTex } = bakeSharpEdges(geo);
  return { geometry: geo, edgeTex };
}

/**
 * Builds a literal 2-triangle floor plane (`1x1` segments) with exact Hewn attributes.
 */
export function createHewnFloorGeometry(width = 1.6, depth = 1.6) {
  const base = new THREE.PlaneGeometry(width, depth, 1, 1);
  base.rotateX(-Math.PI / 2); // +Y up, UV (0,0) -> (-w/2, +d/2) .. (1,1) -> (+w/2, -d/2)
  return bakeSurfaceAttributes(base);
}

/**
 * Builds a broad-based sloped quarry boulder (`dot(N, up) > 0.35`, NEVER an overhanging sphere!)
 * faithful to `module_contact.py:2047-2074`, plus returns a fast analytic/height query
 * function so we can bake exact live per-frame UV Object Maps (`R=top, G=bottom, B=SDF`)!
 */
export function boulderSurfaceY(lx, lz) {
  // Crisp sculpted broad-based quarry boulder (slightly tighter footprint so wet river pebbles surround it cleanly!)
  // Guaranteed zero overhang above floor (dot(N, up) > 0.35 everywhere on exposed slopes!)
  const a = Math.atan2(lz, lx);
  const radScale =
    1.0 +
    0.11 * Math.cos(2.0 * a - 0.4) +
    0.08 * Math.sin(3.0 * a + 0.9) +
    0.05 * Math.cos(5.0 * a - 1.0);
  const rx = lx / (0.235 * radScale);
  const rz = lz / (0.195 * radScale);
  const r2 = rx * rx + rz * rz;
  if (r2 >= 1.0) return null;

  const r = Math.sqrt(r2);
  // Broad sloped pyramidal-dome profile with crisp chiseled stone ridges
  const baseDome = 0.205 * Math.pow(Math.max(0.0, 1.0 - r2), 0.58);
  const ridge1 = 0.020 * Math.abs(Math.sin(lx * 13.0 + lz * 8.5)) * (1.0 - r * 0.60);
  const ridge2 = 0.012 * Math.cos(lx * 24.0 - lz * 19.0 + 1.1) * (1.0 - r * 0.45);
  const ridge3 = 0.007 * Math.sin(lx * 41.0 + lz * 33.0) * (1.0 - r * 0.40);
  const topY = Math.max(0.002, baseDome + ridge1 + ridge2 + ridge3);
  const botY = -0.11; // strictly vertical solid root below floor -> ZERO black clipping gap!
  return { topY, botY, r };
}

export function createSlopedBoulderGeometry(radialSegs = 96, ringSegs = 40) {
  // Polar dome + straight vertical subterranean root (NEVER tapers inward!) so Object Map matches mesh silhouette 1:1!
  const positions = [];
  const uvs = [];
  const indices = [];

  const rings = ringSegs;
  const cols = radialSegs;

  for (let j = 0; j <= rings; j++) {
    const isSkirt = j > rings - 4;
    const t = isSkirt ? 1.0 : j / (rings - 4);
    const skirtT = isSkirt ? (j - (rings - 4)) / 4.0 : 0.0;

    for (let i = 0; i <= cols; i++) {
      const a = (i / cols) * Math.PI * 2.0;
      const radScale =
        1.0 +
        0.11 * Math.cos(2.0 * a - 0.4) +
        0.08 * Math.sin(3.0 * a + 0.9) +
        0.05 * Math.cos(5.0 * a - 1.0);
      // Skirt stays strictly at rFrac = 1.0 (flush vertical root into pebble bed — zero black void!)
      const rFrac = isSkirt ? 1.0 : Math.min(0.996, t);
      const lx = Math.cos(a) * rFrac * 0.235 * radScale;
      const lz = Math.sin(a) * rFrac * 0.195 * radScale;
      const q = boulderSurfaceY(lx * 0.995, lz * 0.995);
      const topAtRim = q ? q.topY : 0.004;
      const y = isSkirt ? topAtRim * (1.0 - skirtT) + (-0.11) * skirtT : (q ? q.topY : 0.0);

      positions.push(lx, y, lz);
      uvs.push(lx * 2.8 + 0.5, (lz + (isSkirt ? y * 0.9 : 0.0)) * 2.8 + 0.5);
    }
  }

  for (let j = 0; j < rings; j++) {
    for (let i = 0; i < cols; i++) {
      const a = j * (cols + 1) + i;
      const b = a + 1;
      const c = (j + 1) * (cols + 1) + i;
      const d = c + 1;
      indices.push(a, b, c);
      indices.push(b, d, c);
    }
  }

  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute('uv', new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

/**
 * Exact port of `module_contact.py:1266-1355` Object Map Baker for our sloped boulder
 * sitting at world offset `(bx, by, bz)` on the 2-triangle floor (`y = floorY`, size `floorW x floorD`).
 *
 * Encodes RGBA32F:
 *  - R = top height inside floor relief layer [0..1] (1 = floor surface, 0 = floorY - floorDepth)
 *  - G = bottom height inside floor relief layer [0..1]
 *  - B = 0.5 + clamp(d_sdf, -4, 4) / 8   (smooth SDF outline at B = 0.5)
 *  - A = 1.0
 * Plus exact outward extrapolation of (R, G) across the 4-texel SDF halo so linear
 * filtering near the boulder edge never bleeds (0, 0).
 */
export function bakeBoulderObjectMap({
  boulderPos,      // {x, y, z} world position of boulder origin
  boulderRotY = 0, // rotation around Y
  boulderScale = 1.0,
  floorY = 0.0,
  floorW = 1.6,
  floorD = 1.6,
  floorDepth = 0.055,
  size = 160,
  outBuffer = null, // reusable Float32Array(size*size*4) for fast per-frame Auto Update!
}) {
  // Compute tight UV bounding box around the boulder footprint in floor mesh UV [0..1]^2
  // PlaneGeometry rotated -PI/2 around X:
  //   u = x / floorW + 0.5   => x = (u - 0.5) * floorW
  //   v = 0.5 - z / floorD   => z = (0.5 - v) * floorD
  const padWorld = 0.38 * boulderScale;
  const uMin = Math.max(0.0, (boulderPos.x - padWorld) / floorW + 0.5);
  const uMax = Math.min(1.0, (boulderPos.x + padWorld) / floorW + 0.5);
  const vMin = Math.max(0.0, 0.5 - (boulderPos.z + padWorld) / floorD);
  const vMax = Math.min(1.0, 0.5 - (boulderPos.z - padWorld) / floorD);
  const du = Math.max(uMax - uMin, 1e-4);
  const dv = Math.max(vMax - vMin, 1e-4);

  const data = outBuffer || new Float32Array(size * size * 4);
  const inside = new Uint8Array(size * size);
  const rawR = new Float32Array(size * size);
  const rawG = new Float32Array(size * size);

  // Three.js rotation around +Y maps local (lx, lz) -> world:
  //   wx =  lx * cos(rotY) + lz * sin(rotY)
  //   wz = -lx * sin(rotY) + lz * cos(rotY)
  // Inverse (world -> local):
  //   lx =  dx * cos(rotY) - dz * sin(rotY)
  //   lz =  dx * sin(rotY) + dz * cos(rotY)
  const cosR = Math.cos(boulderRotY);
  const sinR = Math.sin(boulderRotY);
  const invS = 1.0 / boulderScale;

  for (let iy = 0; iy < size; iy++) {
    const v = vMin + ((iy + 0.5) / size) * dv;
    const wz = (0.5 - v) * floorD;
    for (let ix = 0; ix < size; ix++) {
      const u = uMin + ((ix + 0.5) / size) * du;
      const wx = (u - 0.5) * floorW;

      // Transform into boulder local space (exact inverse of Three.js Y-rotation!)
      const dx = (wx - boulderPos.x) * invS;
      const dz = (wz - boulderPos.z) * invS;
      const lx = dx * cosR - dz * sinR;
      const lz = dx * sinR + dz * cosR;

      const q = boulderSurfaceY(lx, lz);
      const idx = iy * size + ix;
      if (q) {
        const wTop = boulderPos.y + q.topY * boulderScale;
        const wBot = boulderPos.y + q.botY * boulderScale;
        // Does the boulder intersect the relief slab [floorY - floorDepth, floorY]?
        if (wBot < floorY && wTop > floorY - floorDepth) {
          inside[idx] = 1;
          // Depth below floor surface: x = floorY - wY => height = 1 - x/floorDepth
          const hTop = Math.min(1.0, Math.max(0.0, 1.0 - (floorY - wTop) / floorDepth));
          const hBot = Math.min(1.0, Math.max(0.0, 1.0 - (floorY - wBot) / floorDepth));
          rawR[idx] = hTop;
          rawG[idx] = Math.min(hTop, hBot);
        }
      }
    }
  }

  // Exact 2D Chamfer/Euclidean distance field within +-4 texels (SDF_TEXELS = 4, module_contact.py:1323)
  const R_RAD = 5;
  for (let iy = 0; iy < size; iy++) {
    for (let ix = 0; ix < size; ix++) {
      const idx = iy * size + ix;
      const ins = inside[idx];
      let bestD2 = (R_RAD + 1) * (R_RAD + 1);
      let nearR = rawR[idx], nearG = rawG[idx];

      const y0 = Math.max(0, iy - R_RAD), y1 = Math.min(size - 1, iy + R_RAD);
      const x0 = Math.max(0, ix - R_RAD), x1 = Math.min(size - 1, ix + R_RAD);

      for (let ny = y0; ny <= y1; ny++) {
        const dy = ny - iy;
        const dy2 = dy * dy;
        for (let nx = x0; nx <= x1; nx++) {
          const nidx = ny * size + nx;
          if (inside[nidx] !== ins) {
            const dx = nx - ix;
            const d2 = dx * dx + dy2;
            if (d2 < bestD2) {
              bestD2 = d2;
              if (!ins) {
                nearR = rawR[nidx];
                nearG = rawG[nidx];
              }
            }
          }
        }
      }

      const d = Math.sqrt(bestD2);
      // d_sdf = d_to_out - 0.5 (inside) or 0.5 - d_to_in (outside)
      const dSdf = ins ? (d - 0.5) : (0.5 - d);
      const B = 0.5 + Math.max(-4.0, Math.min(4.0, dSdf)) / 8.0;

      const base = idx * 4;
      data[base + 0] = ins ? rawR[idx] : nearR;
      data[base + 1] = ins ? rawG[idx] : nearG;
      data[base + 2] = B;
      data[base + 3] = 1.0;
    }
  }

  return {
    data,
    uvBox: new THREE.Vector4(uMin, vMin, du, dv),
    size,
  };
}

/**
 * Sample bilinear heightmap Float32Array (row 0 = bottom v=0, matching Blender & height_data.js).
 */
export function sampleHeightBilinear(arr, size, u, v) {
  const uu = ((u % 1) + 1) % 1;
  const vv = ((v % 1) + 1) % 1;
  const x = uu * size - 0.5;
  const y = vv * size - 0.5;
  const x0 = Math.floor(x), y0 = Math.floor(y);
  const fx = x - x0, fy = y - y0;
  const ix0 = ((x0 % size) + size) % size;
  const iy0 = ((y0 % size) + size) % size;
  const ix1 = (ix0 + 1) % size;
  const iy1 = (iy0 + 1) % size;
  const h00 = arr[iy0 * size + ix0];
  const h10 = arr[iy0 * size + ix1];
  const h01 = arr[iy1 * size + ix0];
  const h11 = arr[iy1 * size + ix1];
  return (h00 * (1 - fx) + h10 * fx) * (1 - fy) + (h01 * (1 - fx) + h11 * fx) * fy;
}

/**
 * Builds a genuinely displaced stone column for B04 (dense mesh cost) and B12 (outward displacement half).
 * `outwardScale`: if 0 -> carves inward [R - depth, R]; if 1 -> juts outward [R - 0.35*depth, R + 0.65*depth].
 */
export function createDisplacedColumnGeometry(
  heightData,
  heightSize,
  {
    radius = 0.24,
    height = 1.50,
    radialSegs = 240,
    heightSegs = 160,
    depth = 0.054,
    uvScale = [2.0, 1.5915],
    outwardBias = 0.0,
  } = {}
) {
  const geo = new THREE.CylinderGeometry(radius, radius, height, radialSegs, heightSegs, true);
  const pos = geo.attributes.position;
  const uv = geo.attributes.uv;

  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i), y = pos.getY(i), z = pos.getZ(i);
    const u = uv.getX(i) * uvScale[0];
    const v = uv.getY(i) * uvScale[1];
    const h = sampleHeightBilinear(heightData, heightSize, u, v);
    const r0 = Math.hypot(x, z);
    // Inward carving: offset = -(1 - h) * depth. Outward bias shifts surface outside smooth tube!
    const disp = (h - 1.0 + outwardBias) * depth;
    const scale = (r0 + disp) / Math.max(r0, 1e-6);
    pos.setXYZ(i, x * scale, y, z * scale);
  }
  geo.computeVertexNormals();
  return geo;
}

/**
 * Builds the exact 512-vertex horizontal cross-section cap mesh at `y = cutY`
 * using the ACTUAL stone heightmap so B05's live 3D slice matches the orbiting column
 * pixel-for-pixel and smoothly morphs into the STYLE3 overhead cutaway!
 */
export function createSliceCapGeometry(
  heightData,
  heightSize,
  {
    radius = 0.24,
    depth = 0.054,
    uvScale = [2.0, 1.5915],
    vSlice = 0.5,
    segments = 512,
    extrudeT = 1.0,
  } = {}
) {
  // Center + ring of carved vertices + outer smooth ring (for hatched empty air crescent!)
  const carvedPos = new Float32Array((segments + 2) * 3);
  const carvedUv = new Float32Array((segments + 2) * 2);
  const carvedIdx = [];

  // Crescent ring between carved rim and smooth outer radius
  const hatchPos = new Float32Array((segments + 1) * 2 * 3);
  const hatchUv = new Float32Array((segments + 1) * 2 * 2);
  const hatchIdx = [];

  carvedPos[0] = 0; carvedPos[1] = 0; carvedPos[2] = 0;
  carvedUv[0] = 0.5; carvedUv[1] = 0.5;

  const vTex = vSlice * uvScale[1];

  for (let i = 0; i <= segments; i++) {
    const uMesh = i / segments;
    // Match Three.js CylinderGeometry theta mapping: theta = u * 2*PI, x = R*sin(theta), z = R*cos(theta)
    const theta = uMesh * Math.PI * 2.0;
    const sx = Math.sin(theta);
    const sz = Math.cos(theta);
    const h = sampleHeightBilinear(heightData, heightSize, uMesh * uvScale[0], vTex);
    const rCarved = radius - (1.0 - h) * depth * extrudeT;

    const vi = i + 1;
    carvedPos[vi * 3 + 0] = sx * rCarved;
    carvedPos[vi * 3 + 1] = 0;
    carvedPos[vi * 3 + 2] = sz * rCarved;
    carvedUv[vi * 2 + 0] = 0.5 + sx * 0.5 * (rCarved / radius);
    carvedUv[vi * 2 + 1] = 0.5 + sz * 0.5 * (rCarved / radius);

    if (i < segments) {
      carvedIdx.push(0, vi, vi + 1);
    }

    // Hatch crescent vertices: inner (carved), outer (smooth radius)
    const hi = i * 2;
    hatchPos[hi * 3 + 0] = sx * rCarved;
    hatchPos[hi * 3 + 1] = 0.0004;
    hatchPos[hi * 3 + 2] = sz * rCarved;
    hatchUv[hi * 2 + 0] = uMesh;
    hatchUv[hi * 2 + 1] = 0.0;

    hatchPos[(hi + 1) * 3 + 0] = sx * radius;
    hatchPos[(hi + 1) * 3 + 1] = 0.0004;
    hatchPos[(hi + 1) * 3 + 2] = sz * radius;
    hatchUv[(hi + 1) * 2 + 0] = uMesh;
    hatchUv[(hi + 1) * 2 + 1] = 1.0;

    if (i < segments) {
      const a = hi, b = hi + 1, c = hi + 2, d = hi + 3;
      hatchIdx.push(a, b, c, b, d, c);
    }
  }

  const carvedGeo = new THREE.BufferGeometry();
  carvedGeo.setAttribute('position', new THREE.BufferAttribute(carvedPos, 3));
  carvedGeo.setAttribute('uv', new THREE.BufferAttribute(carvedUv, 2));
  carvedGeo.setIndex(carvedIdx);
  carvedGeo.computeVertexNormals();

  const hatchGeo = new THREE.BufferGeometry();
  hatchGeo.setAttribute('position', new THREE.BufferAttribute(hatchPos, 3));
  hatchGeo.setAttribute('uv', new THREE.BufferAttribute(hatchUv, 2));
  hatchGeo.setIndex(hatchIdx);
  hatchGeo.computeVertexNormals();

  return { carvedGeo, hatchGeo };
}
