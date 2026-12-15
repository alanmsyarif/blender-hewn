// the cutting plane : a glowing sheet at eye height that spreads outward from the post, and the real carved ring lit up where it meets the stone.
import { THREE } from './core.js';
import { RING_N, RING_R, RING_THETA, R } from './post.js';

export function buildSlicer(opts = {}) {
  const maxR = opts.maxR ?? 7.0;
  const group = new THREE.Group();
  const sheetMat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
    uniforms: { uU: { value: 0 }, uFade: { value: 1 }, uTime: { value: 0 }, uMaxR: { value: maxR } },
    vertexShader: 'varying vec2 vP; void main(){ vP = position.xz; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
    fragmentShader: `varying vec2 vP; uniform float uU, uFade, uTime, uMaxR;
      void main(){
        float r = length(vP);
        float front = uMaxR * uU;
        float inside = 1.0 - smoothstep(front - 0.6, front, r);
        float line = exp(-pow((r - front) / 0.07, 2.0)) * smoothstep(0.0, 0.05, uU) * (1.0 - smoothstep(0.96, 1.0, uU));
        float outer = 1.0 - smoothstep(uMaxR * 0.5, uMaxR, r);
        float rip = 0.5 + 0.5 * sin(r * 6.0 - uTime * 2.4);
        float a = (0.075 + 0.045 * rip) * inside * outer + line * 0.85;
        a *= uFade;
        gl_FragColor = vec4(vec3(0.30, 0.88, 1.25), a);
      }`,
  });
  const sg = new THREE.PlaneGeometry(maxR * 2, maxR * 2, 1, 1); sg.rotateX(-Math.PI / 2);
  const sheet = new THREE.Mesh(sg, sheetMat); sheet.renderOrder = 6; sheet.frustumCulled = false;
  group.add(sheet);
  // the carved ring at the slice, as a glowing tube just above the cut
  const pts = [];
  const step = Math.max(1, Math.floor(RING_N / 384));
  for (let i = 0; i < RING_N; i += step) { const th = RING_THETA(i), r = RING_R[i]; pts.push(new THREE.Vector3(r * Math.cos(th), 0.03, -r * Math.sin(th))); }
  const curve = new THREE.CatmullRomCurve3(pts, true, 'catmullrom', 0.0);
  const tubeGeo = new THREE.TubeGeometry(curve, pts.length * 2, opts.tube ?? 0.034, 5, true);
  const ringMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(0.45, 1.0, 1.5), transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false, toneMapped: false });
  const ring = new THREE.Mesh(tubeGeo, ringMat); ring.renderOrder = 7; ring.frustumCulled = false;
  group.add(ring);
  group.visible = false;
  return {
    group, sheet, ring, maxR,
    // u : how far the sheet has spread (0..1) ; fade : its overall visibility ; glow : the ring's brightness ; t : seconds (ripples)
    set({ u = 0, fade = 1, glow = 0, t = 0 }) {
      sheetMat.uniforms.uU.value = u; sheetMat.uniforms.uFade.value = fade; sheetMat.uniforms.uTime.value = t;
      ringMat.opacity = Math.max(0, Math.min(1, glow));
      sheet.visible = fade > 0.001 && u > 0.001; ring.visible = glow > 0.002;
      group.visible = sheet.visible || ring.visible;
    },
    uAtRadius: (r) => r / maxR,
  };
}
export { R };
