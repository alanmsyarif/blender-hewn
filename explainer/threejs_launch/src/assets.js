import * as THREE from 'three';

const texLoader = new THREE.TextureLoader();

function loadTex(url, { srgb = false, wrap = THREE.RepeatWrapping, anisotropy = 8 } = {}) {
  return new Promise((resolve, reject) => {
    texLoader.load(
      url,
      (tex) => {
        tex.wrapS = wrap;
        tex.wrapT = wrap;
        tex.colorSpace = srgb ? THREE.SRGBColorSpace : THREE.NoColorSpace;
        tex.anisotropy = anisotropy;
        tex.needsUpdate = true;
        resolve(tex);
      },
      undefined,
      (err) => reject(new Error(`Failed to load texture ${url}: ${err}`))
    );
  });
}

async function loadFloatHeightMap(url, size = 1024) {
  const resp = await fetch(url);
  if (!resp.ok) throw new Error(`HTTP ${resp.status} loading ${url}`);
  const buf = await resp.arrayBuffer();
  const data = new Float32Array(buf);
  const tex = new THREE.DataTexture(data, size, size, THREE.RedFormat, THREE.FloatType);
  tex.minFilter = THREE.LinearFilter;
  tex.magFilter = THREE.LinearFilter;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.generateMipmaps = false;
  tex.flipY = false; // disp_1024.f32 was pre-flipped so row 0 == v=0 (bottom)!
  tex.needsUpdate = true;
  return { tex, data, size };
}

/**
 * Loads a complete CC0 2K Poly Haven PBR pack + uncompressed 16-bit-sourced Float32 heightmap.
 */
export async function loadPBRPack(baseUrl, name) {
  const dir = `${baseUrl}/${name}`;
  const [heightObj, diff, nor, rough, ao] = await Promise.all([
    loadFloatHeightMap(`${dir}/disp_1024.f32`, 1024),
    loadTex(`${dir}/diff.jpg`, { srgb: true }),
    loadTex(`${dir}/nor_gl.jpg`, { srgb: false }),
    loadTex(`${dir}/rough.jpg`, { srgb: false }),
    loadTex(`${dir}/ao.jpg`, { srgb: false }),
  ]);
  return {
    name,
    heightTex: heightObj.tex,
    heightData: heightObj.data,
    heightSize: heightObj.size,
    diff,
    nor,
    rough,
    ao,
  };
}

export function loadImageEl(url) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    img.onload = () => resolve(img);
    img.onerror = (e) => reject(new Error(`Failed to load image ${url}: ${e}`));
    img.src = url;
  });
}

/**
 * Dummy 1x1 neutral textures for unused optional slots (edge table / object map)
 * so WebGL2 never warns about unbound samplers.
 */
export function createDummyTextures() {
  const edgeData = new Float32Array(4 * 4);
  edgeData.set([0, 0, 0, 1e6, 0, 0, 0, 0, 0, 0, 0, 0, -1e6, -1e6, 1e6, 1e6]);
  const dummyEdgeTex = new THREE.DataTexture(edgeData, 4, 1, THREE.RGBAFormat, THREE.FloatType);
  dummyEdgeTex.minFilter = THREE.NearestFilter;
  dummyEdgeTex.magFilter = THREE.NearestFilter;
  dummyEdgeTex.generateMipmaps = false;
  dummyEdgeTex.needsUpdate = true;

  const objData = new Float32Array([0, 0, 0, 1]);
  const dummyObjTex = new THREE.DataTexture(objData, 1, 1, THREE.RGBAFormat, THREE.FloatType);
  dummyObjTex.minFilter = THREE.LinearFilter;
  dummyObjTex.magFilter = THREE.LinearFilter;
  dummyObjTex.generateMipmaps = false;
  dummyObjTex.needsUpdate = true;

  return { dummyEdgeTex, dummyObjTex };
}
