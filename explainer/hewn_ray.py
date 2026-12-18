"""NumPy port of Hewn's camera-ray march (module_pom.build_group), for the explainer video.

The diagrams in the video are drawn by this code, not by hand, so it has to be the shader. It ports the parts that
make the outline and the hit point of a camera ray on a smooth (non sharp-edge) mesh without an object map :

  1. Surface frame & curvature : the view ray in the (dP/du, dP/dv, N) basis -> UV velocity (a, b), depth rate c,
     normal curvature q along the ray.
  2. Ray length : d(t) = c t - q t^2 / 2 reaches Depth (t_bottom) or comes back out through the top (t_exit).
  3. Ray fraction s = t / t_max : depth fraction r(s) = s (A + NB s), texture UV = Vector + Vel s.
  4. Linear march with the bracket of the first hit, then secant (regula falsi) refinement.
  5. Alpha : hit or reached bottom, UV square unless Tile, Floor Cut, front faces.

Not ported (not in the explainer's shots) : sharp-edge neighbour slabs, the Contact object map, Wall Fix, shading,
self-shadows, EEVEE's per-pixel step count (Cycles' fixed count is what the check renders). Every node operation is
reproduced with Blender's semantics : safe divide (x / 0 = 0), safe sqrt (sqrt(x < 0) = 0), Linear image sampling
with texel centres at (i + 0.5) / W and Repeat extension.

All functions are vectorised over N rays (arrays of shape (N,) or (N, 3)). explainer/check_port.py compares this
against the real node group rendered by Cycles.
"""
import numpy as np

MIN_COS = 0.05  # module_pom.MIN_COS
CYCLES_MAX_STEPS = 64  # module_pom.CYCLES_MAX_STEPS on Blender 5.3


# ------------------------------------------------------------------------
#    Blender node semantics
# ------------------------------------------------------------------------


def safe_div(a, b):
    a, b = np.broadcast_arrays(np.asarray(a, np.float64), np.asarray(b, np.float64))
    out = np.zeros(a.shape)
    np.divide(a, b, out=out, where=b != 0)
    return out


def safe_sqrt(x):
    return np.sqrt(np.maximum(x, 0.0))


def dot(a, b):
    return np.sum(a * b, axis=-1)


def sample_linear(image, uv):
    """Image Texture node, Linear, Repeat. 'image' is (H, W) in Blender pixel order (row 0 = v 0, bottom)."""
    h, w = image.shape
    x, y = uv[..., 0] * w - 0.5, uv[..., 1] * h - 0.5
    x0, y0 = np.floor(x), np.floor(y)
    fx, fy = x - x0, y - y0
    x0, y0 = x0.astype(np.int64) % w, y0.astype(np.int64) % h
    x1, y1 = (x0 + 1) % w, (y0 + 1) % h
    return ((image[y0, x0] * (1 - fx) + image[y0, x1] * fx) * (1 - fy) +
            (image[y1, x0] * (1 - fx) + image[y1, x1] * fx) * fy)


def rotate_z(v, angle):
    c, s = np.cos(angle), np.sin(angle)
    return np.stack([c * v[..., 0] - s * v[..., 1], s * v[..., 0] + c * v[..., 1]], -1)


def map_vec(v, uv_scale=(1.0, 1.0), uv_rotation=0.0):
    """Mesh UV delta -> texture UV delta through a POINT / VECTOR Mapping node (module_pom.map_vec)."""
    return rotate_z(v[..., :2] * np.asarray(uv_scale[:2], np.float64), uv_rotation)


# ------------------------------------------------------------------------
#    1-3. Frame, curvature, ray length
# ------------------------------------------------------------------------


def ray_setup(incoming, normal, dpdu_obj, dpdv_obj, ii, obj_matrix, depth, uv_scale=(1.0, 1.0), uv_rotation=0.0,
              curvature=True):
    """Per ray : incoming (toward the camera, unit, world), shading normal (unit, world), the baked corner attributes
    pom_dPdu / pom_dPdv / pom_II (object space) and the object's 3x3 world matrix. curvature=False removes the
    curvature term (q = 0) : plain parallax occlusion mapping, as the 'flat' copies of the harness.
    Returns a dict with a, b, c, q, t_base, t_max, reaches_bottom, A, NB, vel_mesh, vel_tex."""
    m = np.asarray(obj_matrix, np.float64)
    tu, tv = dpdu_obj @ m.T, dpdv_obj @ m.T  # Vector Transform, VECTOR, object -> world
    n = normal
    tv_x_n, n_x_tu, tu_x_tv = np.cross(tv, n), np.cross(n, tu), np.cross(tu, tv)
    inv_det = safe_div(1.0, dot(tu, tv_x_n))[..., None]
    v = -incoming * inv_det
    a, b, c = dot(v, tv_x_n), dot(v, n_x_tu), dot(v, tu_x_tv)
    c = np.maximum(-c, MIN_COS)
    obj_scale = safe_sqrt(safe_div(np.linalg.norm(tu_x_tv, axis=-1), np.linalg.norm(np.cross(dpdu_obj, dpdv_obj), axis=-1)))
    q = (a * a * ii[..., 0] + a * b * ii[..., 1] + b * b * ii[..., 2]) * obj_scale
    q = np.maximum(q, 0.0) if curvature else np.zeros_like(q)

    disc = c * c - 2.0 * q * depth
    reaches_bottom = (disc > 0).astype(np.float64)
    t_bottom = safe_div(2.0 * depth, c + safe_sqrt(disc))
    t_exit = np.minimum(safe_div(2.0 * c, q), 1e4)
    t_base = t_bottom * reaches_bottom + t_exit * (1.0 - reaches_bottom)
    t_max = t_base  # no sharp-edge extension on smooth meshes

    A = safe_div(c * t_max, depth)
    NB = safe_div(t_max * t_max * q, -2.0 * depth)
    vel_mesh = np.stack([a, b], -1) * t_max[..., None]
    return dict(a=a, b=b, c=c, q=q, t_bottom=t_bottom, t_exit=t_exit, t_base=t_base, t_max=t_max,
                reaches_bottom=reaches_bottom, A=A, NB=NB, vel_mesh=vel_mesh,
                vel_tex=map_vec(vel_mesh, uv_scale, uv_rotation))


def below(ray, s):
    """Ray depth minus 1 (= -ray height, 1 = surface) at ray fraction s (module_pom._below)."""
    return (ray['NB'] * s + ray['A']) * s - 1.0


def ray_f(height, ray, uv, s):
    """Signed distance of the ray below the height field at s : > 0 inside the solid (module_pom._ray_f)."""
    return sample_linear(height, uv + ray['vel_tex'] * s[..., None]) + below(ray, s)


# ------------------------------------------------------------------------
#    4. March
# ------------------------------------------------------------------------


def march(height, ray, uv, steps, refines, jitter=0.0, record=False):
    """Linear march of 'steps' steps (Cycles : min(Steps, 64)), then 'refines' secant steps (module_pom._march).
    'jitter' is the per-ray start offset dither / -steps (0 with Dither 0). With record=True also returns every sample
    (s, f) in order, for the diagrams. Returns (found, s_final, samples)."""
    n = ray['A'].shape
    found, s_lo, f_lo, s_hi, f_hi = np.zeros(n), np.zeros(n), -np.ones(n), np.zeros(n), np.zeros(n)
    samples = []
    jitter = np.broadcast_to(np.asarray(jitter, np.float64), n)
    for i in range(int(steps)):
        s = (i + 1.0) / steps + np.minimum(jitter, found)
        f = ray_f(height, ray, uv, s)
        if record:
            samples.append(('linear', s.copy(), f.copy()))
        found_new = np.maximum(found, (f > 0).astype(np.float64))
        s_lo, f_lo = np.where(found_new > 0, s_lo, s), np.where(found_new > 0, f_lo, f)
        s_hi, f_hi = np.where(found > 0, s_hi, s), np.where(found > 0, f_hi, f)
        found = found_new

    def secant():
        w = np.clip(safe_div(f_lo, f_lo - f_hi), 0.0, 1.0)
        return s_lo + (s_hi - s_lo) * w

    for _ in range(int(refines)):
        s = secant()
        f = ray_f(height, ray, uv, s)
        if record:
            samples.append(('refine', s.copy(), f.copy()))
        hit = f > 0
        s_lo, f_lo, s_hi, f_hi = (np.where(hit, s_lo, s), np.where(hit, f_lo, f),
                                  np.where(hit, s, s_hi), np.where(hit, f, f_hi))
    s_final = np.where(found > 0, secant(), 1.0)
    return found, s_final, samples


# ------------------------------------------------------------------------
#    Whole camera ray
# ------------------------------------------------------------------------


def trace(height, position, incoming, normal, mesh_uv, dpdu_obj, dpdv_obj, ii, obj_matrix, depth, steps=32, refines=3,
          uv_scale=(1.0, 1.0), uv_rotation=0.0, tile=0.0, clip_margin=0.0, floor_cut=0.0, backfacing=None,
          jitter=0.0, curvature=True, record=False):
    """One Hewn camera ray per entry. 'mesh_uv' is the mesh UV; the group's Vector input is taken as the Mapping of it
    (scale, then rotation). 'steps' is the group's Steps input (Cycles marches min(Steps, 64)).
    Returns a dict : alpha, s, found, uv (texture UV of the hit), uv_mesh, hit_position (world, the group's
    'Hit Position' output), hit_depth (fraction of Depth below the surface), ray (setup) and samples."""
    ray = ray_setup(incoming, normal, dpdu_obj, dpdv_obj, ii, obj_matrix, depth, uv_scale, uv_rotation, curvature)
    vector = map_vec(mesh_uv, uv_scale, uv_rotation)
    found, s, samples = march(height, ray, vector, min(int(steps), CYCLES_MAX_STEPS), refines, jitter, record)
    uv = vector + ray['vel_tex'] * s[..., None]
    uv_mesh = mesh_uv[..., :2] + ray['vel_mesh'] * s[..., None]
    inside = (np.max(np.abs(uv_mesh - 0.5), axis=-1) < 0.5 - clip_margin).astype(np.float64)
    alpha = np.maximum(found, ray['reaches_bottom']) * (inside + (1.0 - inside) * tile)
    hit_height = sample_linear(height, uv)
    alpha = alpha * (1.0 - (hit_height < floor_cut))
    if backfacing is not None:
        alpha = alpha * (1.0 - backfacing)
    hit_position = position - incoming * (s * ray['t_max'])[..., None]
    return dict(alpha=alpha, s=s, found=found, uv=uv, uv_mesh=uv_mesh, hit_position=hit_position,
                hit_depth=s * (ray['NB'] * s + ray['A']), hit_height=hit_height, ray=ray, samples=samples)
