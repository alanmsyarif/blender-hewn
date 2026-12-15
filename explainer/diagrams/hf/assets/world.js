// the world of the explainer pieces : beach, stone post (real height + colour), glass tube, tripod camera, pixel screen, lines of sight.
import { THREE, createPipeline } from './core.js';
import { buildEnv, GROUND_Y } from './env.js';
import { buildPost, buildGlass, loadStoneTextures, R } from './post.js';
import { buildTripodCamera, buildScreen, buildMonitorStand, ARM } from './props.js';
import { createRibbons, createParticles } from './fx.js';
import { LENS, SPECS, P0 } from './beams.js';
import { evalShots } from './shows.js';
import { camAt, srgb2lin } from './util.js';

export async function createWorld(opts = {}) {
  const W = opts.width ?? 1920, H = opts.height ?? 1080;
  const pipe = createPipeline(W, H, { exposure: opts.exposure ?? 1.0, sat: opts.sat ?? 1.02, vig: opts.vig ?? 0.2 });
  const scene = new THREE.Scene();
  const env = buildEnv();
  scene.add(env.group);
  env.contact(0, 0, 4.4, 0.62);
  const tex = await loadStoneTextures();
  const post = buildPost(tex, { half: opts.half ?? 'both', nT: opts.nT ?? 288, rows: opts.rows ?? 64 });
  scene.add(post.group);
  const glass = buildGlass({ height: 12 });
  scene.add(glass.mesh);

  // viewer's stand-in
  const cam = buildTripodCamera();
  cam.root.position.set(LENS[0], LENS[1], LENS[2]);
  cam.root.lookAt(2.05, 0, 0);
  scene.add(cam.root);
  env.contact(0.2, 21.6, 3.9, 0.42);

  // pixel screen
  const cols = opts.cols ?? 28, rows = opts.rows2 ?? 2;
  const screen = buildScreen(cols, rows, opts.pitch ?? 0.3);
  scene.add(screen.root);
  screen.root.position.set(4.6, 4.4, 16.5);
  screen.root.lookAt(30, 4.0, 9);

  const monitor = buildMonitorStand(); monitor.setVisible(false); scene.add(monitor.root);

  // lines of sight and particles
  const ribbons = createRibbons(1000);
  const particles = createParticles(3200);
  scene.add(ribbons.mesh, particles.mesh);

  const camera = new THREE.PerspectiveCamera(40, W / H, 0.1, 1200);
  const px = (c, fovDeg, h) => (0.5 * h) / Math.tan((fovDeg * Math.PI) / 360);
  function setCamera(c, target = camera, h = H) {
    target.position.set(...c.pos);
    if (c.up) target.up.set(c.up[0], c.up[1], c.up[2]); else target.up.set(Math.sin(c.roll || 0), Math.cos(c.roll || 0), 0);
    target.lookAt(c.tgt[0], c.tgt[1], c.tgt[2]);
    target.fov = c.fov;
    target.updateProjectionMatrix();
    const k = px(c, c.fov, h);
    ribbons.uniforms.uPx.value = k; particles.uniforms.uPx.value = k;
  }
  // the screen rides on the camera's bracket : placed from the camera's own transform (so it follows the camera wherever it goes)
  const _m = new THREE.Matrix4(), _q = new THREE.Quaternion(), _e = new THREE.Euler(), _v = new THREE.Vector3(), _s = new THREE.Vector3();
  function mountScreen(scale = 0.9, yaw = 0.3, lift = 0.0, scr = screen, facing = null) {
    cam.root.updateMatrixWorld(true);
    const half = ((scr.rows * scr.pitch + 0.5 + 0.36) / 2) * scale;
    _v.set(ARM.x, ARM.top + 0.35 + half + lift, ARM.z);
    _q.setFromEuler(_e.set(0, Math.PI + yaw, 0));
    _s.setScalar(scale);
    _m.compose(_v, _q, _s).premultiply(cam.rig.matrixWorld);
    _m.decompose(scr.root.position, scr.root.quaternion, scr.root.scale);
    if (facing) { scr.root.lookAt(facing[0], scr.root.position.y + (facing[1] ?? 0) * 0, facing[2]); }   // turn it to face a point (level, no pitch)
    scr.root.updateMatrixWorld(true);
  }
  // fixed tile colours
  const stoneBlank = new THREE.Color('#2b2e34');

  const api = {
    W, H, pipe, scene, env, post, glass, cam, screen, ribbons, particles, camera, tex, stoneBlank, setCamera, mountScreen, monitor,
    // one picture : views = [{x,y,w,h,camera,prep}] or a single camera
    render(t, views) {
      env.update(camera, t);
      scene.updateMatrixWorld(true);
      if (!views) { ribbons.commit(); particles.commit(); }
      pipe.render(scene, views || camera);
    },
    commitFx() { ribbons.commit(); particles.commit(); },
    srgb2lin,
    SPECS, P0,
  };
  return api;
}
