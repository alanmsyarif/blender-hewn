"""Floor v3 / 'living forest' for the tree concept (scene_tree.py --floor v3, the default).

What v2 lacked : it was a beige litter carpet with a few props. v3 is ecological and light-driven :

  * Eco maps (numpy, one grid over the ground) : distance to the nearest trunk, direct-sun exposure from the analytic
    trunk shadows along the sun direction, streaky canopy gaps, damp hollows, and from them moss / understory / bare
    litter weights. The SAME maps colour the ground shader and drive where plants are placed.
  * Ground shader : forest_leaves_04 + forrest_ground_03 litter, forrest_ground_01 grassy cover, forest_leaves_02 moss
    patches re-coloured to a physically plausible moss albedo, blended by the maps ; moss has a sheen (fuzz) lobe.
  * Plants (Poly Haven, CC0, glTF) instanced by rejection sampling on the density maps : ferns and shrubs where light
    reaches, moss at trunk feet / on logs / in shade, small forbs in drifts, grass tufts, saplings, stumps, rocks.
    Clusters (low-frequency noise), nothing tall in the camera lane to the hero trunk foot.
  * Translucent foliage : the glTF importer drops it, so every leaf / needle material gets a Translucent BSDF mix
    (backlit leaves glow yellow-green, the main 'life' cue of a low sun) and an explicit alpha cut-out.
  * Real background trees (pine_tree_01 / fir_tree_01 variants, cached by convert_tree.py) replace the procedural tubes.

Physical albedo targets (linear, scene-referred, my recollection of published leaf / moss spectra, NOT measured here) :
  green leaf, visible band  R 0.04-0.08  G 0.09-0.16  B 0.02-0.06   (chlorophyll absorbs red and blue)
  conifer needles           ~ 0.7 x that (darker)
  moss, damp                R 0.03-0.06  G 0.06-0.12  B 0.01-0.04
  dry leaf litter           R 0.10-0.20  G 0.06-0.12  B 0.03-0.07,  humus / needle duff 0.03-0.07
  leaf transmittance (visible)  ~ 0.05-0.15, peaking in green-yellow
check_albedo() prints what the scene actually uses.
"""
import math
import os
import time

import bpy
import numpy as np
from mathutils import Vector, Matrix

import forest_floor as ff

WORK = ff.WORK
MODELS = ff.MODELS
PH = ff.PH
CACHE = os.path.join(MODELS, '_cache')
GS = ff.GROUND_SIZE
GC = ff.GROUND_CENTER


def log(*a):
    print('[forest_life]', *a, flush=True)


# ------------------------------------------------------------------------
#    numpy noise
# ------------------------------------------------------------------------

def _bilin(g, xs, ys):
    h, w = g.shape
    x0 = np.floor(xs).astype(int)
    y0 = np.floor(ys).astype(int)
    fx, fy = xs - x0, ys - y0
    fx, fy = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy)
    x0, y0 = x0 % w, y0 % h
    x1, y1 = (x0 + 1) % w, (y0 + 1) % h
    return (g[y0, x0] * (1 - fx) * (1 - fy) + g[y0, x1] * fx * (1 - fy) + g[y1, x0] * (1 - fx) * fy + g[y1, x1] * fx * fy)


def fbm(X, Y, scale_m, octaves, seed, aniso=None, rough=0.5):
    """value-noise fbm in [0, 1] at world coordinates X, Y (m). aniso = (angle_rad, stretch) elongates features along angle."""
    rng = np.random.default_rng(seed)
    x, y = X.astype(np.float64), Y.astype(np.float64)
    if aniso is not None:
        a, s = aniso
        u = x * math.cos(a) + y * math.sin(a)
        v = -x * math.sin(a) + y * math.cos(a)
        x, y = u / s, v
    out = np.zeros(X.shape)
    amp, tot = 1.0, 0.0
    for o in range(octaves):
        g = rng.random((64, 64))
        f = 2 ** o / scale_m
        a_ = rng.uniform(0, math.pi)                      # a different lattice rotation per octave : no axis-aligned blocks
        xr, yr = x * math.cos(a_) + y * math.sin(a_), -x * math.sin(a_) + y * math.cos(a_)
        out += amp * _bilin(g, xr * f + rng.random() * 50, yr * f + rng.random() * 50)
        tot += amp
        amp *= rough
    return out / tot


def smooth(x, lo, hi):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


# ------------------------------------------------------------------------
#    Eco maps
# ------------------------------------------------------------------------

class Eco:
    def __init__(self, trunks, sun_az_deg, sun_el_deg, n=1536, seed=5):
        """trunks : list of (x, y, r). Grid covers the ground mesh (GC, GS)."""
        self.n = n
        self.trunks = trunks
        xs = GC[0] + (np.arange(n) + 0.5) / n * GS - GS / 2
        ys = GC[1] + (np.arange(n) + 0.5) / n * GS - GS / 2
        self.X, self.Y = np.meshgrid(xs, ys)
        X, Y = self.X, self.Y
        d = np.full(X.shape, 1e9)
        shadow = np.zeros(X.shape)
        sa = math.radians(sun_az_deg)
        sx, sy = math.cos(sa), math.sin(sa)
        for tx, ty, r in trunks:
            dd = np.hypot(X - tx, Y - ty) - r
            d = np.minimum(d, dd)
            # shadow of the trunk along the (horizontal) sun direction : the point p is in shade when the trunk lies toward the sun
            ax, ay = tx - X, ty - Y
            along = ax * sx + ay * sy
            perp = np.abs(ax * sy - ay * sx)
            sh = smooth(r * 1.1 + 0.25 - perp, 0.0, 0.35) * (along > 0)
            shadow = np.maximum(shadow, sh)
        self.dist = d
        # streaky canopy gaps : noise stretched along the sun direction (a low sun lights the floor in long streaks)
        gap = fbm(X, Y, 14.0, 4, seed, aniso=(sa, 5.0))
        gap2 = fbm(X, Y, 5.0, 3, seed + 1)
        self.light = np.clip((1 - shadow) * (0.15 + 1.1 * smooth(0.65 * gap + 0.35 * gap2, 0.38, 0.62)), 0, 1)
        self.hollow = fbm(X, Y, 6.0, 3, seed + 2)                      # damp hollows
        self.cluster_a = fbm(X, Y, 3.2, 3, seed + 3)                    # drifts
        self.cluster_b = fbm(X, Y, 1.4, 3, seed + 4)
        self.cluster_c = fbm(X, Y, 7.5, 2, seed + 5)
        self.detail = fbm(X, Y, 0.45, 4, seed + 6)
        near_foot = np.exp(-np.maximum(d, 0) / 0.9)
        shade = 1 - smooth(self.light, 0.15, 0.7)
        damp = np.clip(0.6 * smooth(self.hollow, 0.45, 0.7) + 0.5 * near_foot, 0, 1)
        self.damp = damp
        # moss : trunk feet, shade, damp, in drifts (never on bare lit litter)
        self.moss = np.clip((0.9 * near_foot + 0.32 * damp * shade) * (0.35 + 0.9 * smooth(self.cluster_a, 0.35, 0.62)), 0, 1)
        # understory (ground cover, ferns, shrubs) : where light reaches, in drifts, not at trunk feet
        self.under = np.clip(smooth(self.light, 0.12, 0.6) * (0.25 + 1.0 * smooth(self.cluster_b, 0.33, 0.6)) *
                             (1 - 0.8 * near_foot), 0, 1)
        self.sun_az = sun_az_deg

    def at(self, name, x, y):
        a = getattr(self, name)
        i = np.clip(((np.asarray(y) - (GC[1] - GS / 2)) / GS * self.n).astype(int), 0, self.n - 1)
        j = np.clip(((np.asarray(x) - (GC[0] - GS / 2)) / GS * self.n).astype(int), 0, self.n - 1)
        return a[i, j]

    def save_masks(self, path):
        """RGB PNG 16 bit : R moss, G understory, B damp (no alpha : Blender would premultiply the colour by it)"""
        import OpenImageIO as oiio
        a = np.stack([self.moss, self.under, self.damp], -1).astype(np.float32)[::-1]
        b = oiio.ImageBuf(oiio.ImageSpec(self.n, self.n, 3, oiio.UINT16))
        b.set_pixels(oiio.ROI(), np.ascontiguousarray(a))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        b.write(path)
        return path


# ------------------------------------------------------------------------
#    Translucent foliage
# ------------------------------------------------------------------------

VARY_SAT = 0.93      # round 2 : slightly duller leaf albedo (the first round was plastic-bright)
VARY_VAL = 1.0


def leafify(mat, trans=0.45, tint=(1.0, 1.05, 0.55), albedo=1.0, sat=1.0, hue_shift=0.0):
    """Principled -> Principled + Translucent (backlit glow) behind an explicit alpha cut-out.
    trans : fraction of the shading that is translucent transmission (the leaf's transmittance is its albedo x tint)."""
    if not mat or not mat.use_nodes or mat.get('leafified'):
        return
    nt = mat.node_tree
    out = None
    for n in nt.nodes:
        if n.type == 'OUTPUT_MATERIAL' and n.is_active_output:
            out = n
    bsdf = None
    if out is not None and out.inputs['Surface'].is_linked:
        n = out.inputs['Surface'].links[0].from_node
        if n.type == 'BSDF_PRINCIPLED':
            bsdf = n
    if bsdf is None:
        return
    # base colour : graded, plus a per-INSTANCE variation (Object Info Random) in value and hue so no two copies match
    base = bsdf.inputs['Base Color']
    hs = nt.nodes.new('ShaderNodeHueSaturation')
    hs.inputs['Saturation'].default_value = sat * VARY_SAT
    oi = nt.nodes.new('ShaderNodeObjectInfo')
    rv = nt.nodes.new('ShaderNodeMath')
    rv.operation = 'MULTIPLY_ADD'          # value : albedo * (0.72 + 0.56 r)
    nt.links.new(oi.outputs['Random'], rv.inputs[0])
    rv.inputs[1].default_value = 0.56 * albedo * VARY_VAL
    rv.inputs[2].default_value = 0.72 * albedo * VARY_VAL
    nt.links.new(rv.outputs[0], hs.inputs['Value'])
    fr = nt.nodes.new('ShaderNodeMath')
    fr.operation = 'FRACT'
    mr = nt.nodes.new('ShaderNodeMath')
    mr.operation = 'MULTIPLY'
    mr.inputs[1].default_value = 7.31
    nt.links.new(oi.outputs['Random'], mr.inputs[0])
    nt.links.new(mr.outputs[0], fr.inputs[0])
    hh = nt.nodes.new('ShaderNodeMath')
    hh.operation = 'MULTIPLY_ADD'          # hue : 0.5 + shift + (-0.035 .. +0.035)
    nt.links.new(fr.outputs[0], hh.inputs[0])
    hh.inputs[1].default_value = 0.07
    hh.inputs[2].default_value = 0.5 + hue_shift - 0.035
    nt.links.new(hh.outputs[0], hs.inputs['Hue'])
    if base.is_linked:
        nt.links.new(base.links[0].from_socket, hs.inputs['Color'])
    else:
        hs.inputs['Color'].default_value = base.default_value
    nt.links.new(hs.outputs['Color'], base)
    # translucent lobe : same colour x tint
    tr = nt.nodes.new('ShaderNodeBsdfTranslucent')
    mul = nt.nodes.new('ShaderNodeMix')
    mul.data_type = 'RGBA'
    mul.blend_type = 'MULTIPLY'
    mul.inputs[0].default_value = 1.0
    mul.inputs[7].default_value = (*tint, 1.0)
    if base.is_linked:
        nt.links.new(base.links[0].from_socket, mul.inputs[6])
    else:
        mul.inputs[6].default_value = base.default_value
    nt.links.new(mul.outputs[2], tr.inputs['Color'])
    nrm = bsdf.inputs['Normal']
    if nrm.is_linked:
        nt.links.new(nrm.links[0].from_socket, tr.inputs['Normal'])
    m1 = nt.nodes.new('ShaderNodeMixShader')
    m1.inputs[0].default_value = trans
    nt.links.new(bsdf.outputs['BSDF'], m1.inputs[1])
    nt.links.new(tr.outputs['BSDF'], m1.inputs[2])
    # alpha
    al = bsdf.inputs['Alpha']
    m2 = None
    if al.is_linked or al.default_value < 0.999:
        tp = nt.nodes.new('ShaderNodeBsdfTransparent')
        m2 = nt.nodes.new('ShaderNodeMixShader')
        if al.is_linked:
            nt.links.new(al.links[0].from_socket, m2.inputs[0])
            for l in list(al.links):
                nt.links.remove(l)
        else:
            m2.inputs[0].default_value = al.default_value
        al.default_value = 1.0
        nt.links.new(tp.outputs['BSDF'], m2.inputs[1])
        nt.links.new(m1.outputs['Shader'], m2.inputs[2])
    nt.links.new((m2 or m1).outputs['Shader'], out.inputs['Surface'])
    mat['leafified'] = True


def albedo_stats(mat):
    """mean linear albedo (alpha-weighted) of a material's base colour image, for check_albedo()"""
    for n in mat.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image and n.image.colorspace_settings.name == 'sRGB' and n.image.size[0] > 0:
            try:
                px = np.empty(n.image.size[0] * n.image.size[1] * 4, np.float32)
                n.image.pixels.foreach_get(px)
                px = px.reshape(-1, 4)[::97]
                return px[:, :3].mean(0)
            except Exception:
                return None
    return None


# ------------------------------------------------------------------------
#    Asset loading
# ------------------------------------------------------------------------

# Poly Haven plant textures are late-season scans (yellow-brown, some red) : for a summer forest they are re-coloured with a hue
# turn toward green + saturation + albedo gain, per asset, so that the mean base colour lands in the leaf / needle albedo range
# above (documented per asset in the README).  hue = HSV hue shift in turns (+ = yellow -> green), val = albedo gain.
def _lf(trans, tint, val, sat, hue):
    return dict(trans=trans, tint=tint, albedo=val, sat=sat, hue_shift=hue)


_LEAF = {
    'fern_02': _lf(0.6, (0.9, 1.12, 0.4), 0.95, 1.2, 0.045),
    'shrub_02': _lf(0.45, (1.0, 1.08, 0.5), 0.85, 1.5, 0.10),
    'shrub_03': _lf(0.45, (1.0, 1.08, 0.5), 0.60, 1.25, 0.07),
    'shrub_04': _lf(0.55, (0.95, 1.1, 0.45), 0.72, 1.4, 0.10),
    'celandine_01': _lf(0.55, (0.95, 1.1, 0.45), 0.9, 1.15, 0.05),
    'nettle_plant': _lf(0.55, (0.95, 1.1, 0.45), 1.4, 1.3, 0.06),
    'periwinkle_plant': _lf(0.45, (1.0, 1.08, 0.5), 0.9, 1.4, 0.14),
    'weed_plant_02': _lf(0.55, (0.95, 1.1, 0.45), 1.5, 1.3, 0.06),
    'grass_medium_01': _lf(0.5, (0.95, 1.05, 0.4), 2.2, 1.1, 0.10),
    'grass_medium_02': _lf(0.5, (0.95, 1.05, 0.4), 1.5, 1.1, 0.10),
    'pine_sapling_small': _lf(0.42, (0.9, 1.08, 0.45), 1.0, 2.2, 0.15),
    'pine_sapling_medium': _lf(0.42, (0.9, 1.08, 0.45), 1.0, 2.2, 0.15),
    'fir_sapling': _lf(0.42, (0.9, 1.08, 0.45), 1.0, 2.2, 0.15),
    'fir_sapling_medium': _lf(0.42, (0.9, 1.08, 0.45), 1.0, 2.2, 0.15),
    'moss_01': _lf(0.25, (0.8, 1.0, 0.4), 5.0, 1.5, 0.08),
    'pine_tree_01': _lf(0.42, (0.9, 1.08, 0.45), 1.0, 2.2, 0.15),
    'fir_tree_01': _lf(0.42, (0.9, 1.08, 0.45), 1.0, 2.2, 0.15),
}
_SKIP_MATS = ('bark', 'trunk', 'dead_branches', 'roots', 'rock', 'stump')


def barkify(mat):
    """tree bark of the background trees : per-instance value variation (0.6 - 1.15) and a patchy dark-green moss / lichen on the
    lower trunk (object-space z, fading out by ~4 m).  Never used on the hero trunk (a different material)."""
    if not mat or not mat.use_nodes or mat.get('barkified'):
        return
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is None:
        return
    base = bsdf.inputs['Base Color']
    src = base.links[0].from_socket if base.is_linked else None
    oi = nt.nodes.new('ShaderNodeObjectInfo')
    val = nt.nodes.new('ShaderNodeMath')
    val.operation = 'MULTIPLY_ADD'
    nt.links.new(oi.outputs['Random'], val.inputs[0])
    val.inputs[1].default_value, val.inputs[2].default_value = 0.55, 0.6
    mulc = nt.nodes.new('ShaderNodeMix')
    mulc.data_type, mulc.blend_type = 'RGBA', 'MULTIPLY'
    mulc.inputs[0].default_value = 1.0
    if src is not None:
        nt.links.new(src, mulc.inputs[6])
    else:
        mulc.inputs[6].default_value = base.default_value
    nt.links.new(val.outputs[0], mulc.inputs[7])
    tc = nt.nodes.new('ShaderNodeTexCoord')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    nt.links.new(tc.outputs['Object'], sep.inputs[0])
    nz = nt.nodes.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value, nz.inputs['Detail'].default_value = 3.2, 5.0
    nt.links.new(tc.outputs['Object'], nz.inputs['Vector'])
    zf = nt.nodes.new('ShaderNodeMapRange')            # 1 at the foot -> 0 at 4 m
    zf.inputs['From Min'].default_value, zf.inputs['From Max'].default_value = 0.3, 4.0
    zf.inputs['To Min'].default_value, zf.inputs['To Max'].default_value = 1.0, 0.0
    nt.links.new(sep.outputs['Z'], zf.inputs['Value'])
    patch = nt.nodes.new('ShaderNodeMath')
    patch.operation = 'MULTIPLY'
    nt.links.new(nz.outputs['Fac'], patch.inputs[0])
    nt.links.new(zf.outputs['Result'], patch.inputs[1])
    mr = nt.nodes.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value, mr.inputs['From Max'].default_value = 0.30, 0.52
    nt.links.new(patch.outputs[0], mr.inputs['Value'])
    mos = nt.nodes.new('ShaderNodeMix')
    mos.data_type = 'RGBA'
    nt.links.new(mr.outputs['Result'], mos.inputs[0])
    nt.links.new(mulc.outputs[2], mos.inputs[6])
    mos.inputs[7].default_value = (0.016, 0.040, 0.009, 1.0)
    nt.links.new(mos.outputs[2], base)
    mat['barkified'] = True


def make_leafy(id_, objs):
    kw = _LEAF.get(id_)
    if kw is None:
        return
    done = set()
    for o in objs:
        for m in o.data.materials:
            if m is None or m.name in done:
                continue
            done.add(m.name)
            if any(s in m.name for s in _SKIP_MATS):
                if id_.endswith('_tree_01') and ('bark' in m.name.lower() or 'trunk' in m.name.lower()) and 'dead' not in m.name.lower():
                    barkify(m)
                continue
            leafify(m, **kw)


def load_asset(id_):
    vars_ = ff.load_asset(id_)
    objs = [o for col, _ in vars_ for o in col.objects]
    make_leafy(id_, objs)
    return vars_


_TREE_CACHE = {}


def load_tree(id_, v):
    """cached single-variant tree (convert_tree.py) -> (collection, trunk_r, height)"""
    key = f'{id_}_{v}'
    if key in _TREE_CACHE:
        return _TREE_CACHE[key]
    path = os.path.join(CACHE, key + '.blend')
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = list(src.objects)
    o = dst.objects[0]
    col = bpy.data.collections.new(key)
    col.objects.link(o)
    make_leafy(id_, [o])
    _TREE_CACHE[key] = (col, float(o.get('trunk_r', 0.25)), float(o.get('height', 15.0)))
    return _TREE_CACHE[key]


# ------------------------------------------------------------------------
#    Ground material v3
# ------------------------------------------------------------------------

def ground_material(sp, mask_path):
    mat = bpy.data.materials.new('forest_floor_v3')
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    G = sp.Graph(nt)

    def tex(name, res='4k', scale_px=2048):
        d = os.path.join(PH, name)
        c = bpy.data.images.load(os.path.join(d, f'{name}_diff_{res}.jpg'))
        h = sp.load_data(os.path.join(d, f'{name}_disp_{res}.png'))
        h.scale(scale_px, scale_px)
        r = sp.load_data(os.path.join(d, f'{name}_rough_{res}.jpg'))
        r.scale(scale_px, scale_px)
        return c, h, r

    lc, lh, lr = tex('forest_leaves_04')
    nc, nh, nr = tex('forrest_ground_03')
    mc, mh, mr = tex('forest_leaves_02', '2k')
    gc, gh, gr = tex('forrest_ground_01', '2k')
    P = G.node('ShaderNodeTexCoord').outputs['Object']
    mk = bpy.data.images.load(mask_path)
    mk.colorspace_settings.name = 'Non-Color'
    mk.alpha_mode = 'CHANNEL_PACKED'
    uvm = G.vmath('ADD', G.vmath('SCALE', G.vmath('SUBTRACT', P, (GC[0], GC[1], 0.0)), None, scale=1.0 / GS), (0.5, 0.5, 0.0))
    mkn = G.node('ShaderNodeTexImage', image=mk, interpolation='Linear', extension='EXTEND')
    G.feed(mkn, 'Vector', uvm)
    sep = G.node('ShaderNodeSeparateColor')
    nt.links.new(mkn.outputs['Color'], sep.inputs['Color'])
    moss_m, under_m, damp_m = sep.outputs['Red'], sep.outputs['Green'], sep.outputs['Blue']

    la, lb = G.mapping(P, 1 / 2.0), G.mapping(P, 1 / 2.7, 0.9, (0.37, 0.21, 0.0))
    na = G.mapping(P, 1 / 2.0, 0.4, (0.11, 0.53, 0.0))
    ma = G.mapping(P, 1 / 1.7, 0.3, (0.21, 0.07, 0.0))
    ga = G.mapping(P, 1 / 1.9, 1.1, (0.61, 0.33, 0.0))
    w = G.smooth(G.noise(P, 0.3, 1.0), 0.40, 0.60)
    lcol = G.mix(w, G.image(lc, la), G.image(lc, lb), color=True)
    lhg = G.mix(w, G.image(lh, la, cubic=True), G.image(lh, lb, cubic=True))
    lrg = G.mix(w, G.split(G.image(lr, la))[0], G.split(G.image(lr, lb))[0])
    nw = G.smooth(G.noise(P, 0.22, 3.0, 0.55, offset=(5.5, 1.7, 0.0)), 0.52, 0.66)
    litter = G.mix(nw, lcol, G.image(nc, na), color=True)
    lit_h = G.mix(nw, lhg, G.image(nh, na, cubic=True))
    lit_r = G.mix(nw, lrg, G.split(G.image(nr, na))[0])
    # grade the litter : darker, damp (needle duff ~0.04-0.08, leaves ~0.10-0.18)
    hs = G.node('ShaderNodeHueSaturation')
    hs.inputs['Saturation'].default_value = 0.85
    hs.inputs['Value'].default_value = 0.62
    G.feed(hs, 'Color', litter)
    litter = hs.outputs['Color']
    dark = G.smooth(G.noise(P, 0.5, 3.0, 0.55), 0.35, 0.65, 1.0, 0.5)
    mott = G.smooth(G.noise(P, 0.18, 4.0, 0.6, offset=(1.3, 8.1, 0.0)), 0.25, 0.75, 0.62, 1.35)
    litter = G.vmath('SCALE', G.vmath('SCALE', litter, None, scale=dark), None, scale=mott)

    # grassy cover (forrest_ground_01 : green blades in litter), saturated and darkened
    g_col = G.image(gc, ga)
    hs2 = G.node('ShaderNodeHueSaturation')
    hs2.inputs['Saturation'].default_value = 1.05
    hs2.inputs['Value'].default_value = 0.48
    hs2.inputs['Hue'].default_value = 0.53
    G.feed(hs2, 'Color', g_col)
    g_col = hs2.outputs['Color']
    g_h = G.image(gh, ga, cubic=True)
    g_r = G.split(G.image(gr, ga))[0]

    # moss : forest_leaves_02's moss-rich texture -> luma -> moss-green albedo ramp (0.03,0.07,0.015) .. (0.075,0.16,0.03)
    m_tex = G.image(mc, ma)
    luma = G.node('ShaderNodeRGBToBW')
    G.feed(luma, 'Color', m_tex)
    ramp = G.node('ShaderNodeValToRGB')
    ramp.color_ramp.elements[0].position = 0.12
    ramp.color_ramp.elements[0].color = (0.016, 0.042, 0.010, 1)
    ramp.color_ramp.elements[1].position = 0.55
    ramp.color_ramp.elements[1].color = (0.048, 0.108, 0.018, 1)
    nt.links.new(luma.outputs['Val'], ramp.inputs['Fac'])
    fine = G.noise(P, 38.0, 3.0, 0.6)                     # moss shoots : fine fuzzy variation
    m_col = G.vmath('SCALE', ramp.outputs['Color'], None, scale=G.math('ADD', 0.65, G.math('MULTIPLY', fine, 0.7)))
    m_h = G.mix(0.5, G.image(mh, ma, cubic=True), fine)

    # weights
    n_d = G.noise(P, 1.1, 4.0, 0.6, offset=(2.0, 6.0, 0.0))
    moss_w = G.smooth(G.math('ADD', moss_m, G.math('MULTIPLY', G.math('SUBTRACT', n_d, 0.5), 0.9)), 0.44, 0.62)
    grass_w = G.smooth(G.math('ADD', under_m, G.math('MULTIPLY', G.math('SUBTRACT', n_d, 0.5), 1.2)), 0.66, 0.98, 0.0, 0.26)
    col = G.mix(grass_w, litter, g_col, color=True)
    col = G.mix(moss_w, col, m_col, color=True)
    col = G.vmath('SCALE', col, None, scale=G.math('SUBTRACT', 1.0, G.math('MULTIPLY', damp_m, 0.35)))
    # far from the camera the pixel-scale confetti of leaves is averaged by the lens / the atmosphere : fade the texture's
    # contrast toward a blurred version (a second, large-scale sample of the same maps) beyond ~8 m
    cd = G.node('ShaderNodeCameraData')
    far = G.smooth(cd.outputs['View Z Depth'], 7.0, 28.0, 0.0, 0.4)
    blur_c = G.mix(moss_w, G.mix(grass_w, G.vmath('SCALE', G.image(lc, G.mapping(P, 1 / 14.0)), None, scale=0.42), g_col, color=True), m_col, color=True)
    col = G.mix(far, col, blur_c, color=True)
    hgt = G.mix(moss_w, G.mix(grass_w, lit_h, g_h), m_h)
    rgh = G.mix(moss_w, G.mix(grass_w, lit_r, g_r), 0.95)
    ao = G.node('ShaderNodeAmbientOcclusion', samples=8, only_local=False)
    ao.inputs['Distance'].default_value = 0.5
    G.feed(ao, 'Color', col)
    col = ao.outputs['Color']

    disp = G.node('ShaderNodeDisplacement', space='OBJECT')
    disp.inputs['Midlevel'].default_value = 0.5
    disp.inputs['Scale'].default_value = 0.05
    G.feed(disp, 'Height', hgt)
    bump = G.node('ShaderNodeBump')
    bump.inputs['Strength'].default_value = 1.0
    bump.inputs['Distance'].default_value = 0.02
    G.feed(bump, 'Height', hgt)
    bsdf = G.node('ShaderNodeBsdfPrincipled')
    G.feed(bsdf, 'Base Color', col)
    G.feed(bsdf, 'Roughness', G.math('ADD', G.math('MULTIPLY', rgh, 0.4), 0.58, clamp=True))      # round 2 : dry, matt (the path looked wet)
    bsdf.inputs['Specular IOR Level'].default_value = 0.2
    G.feed(bsdf, 'Sheen Weight', G.math('MULTIPLY', moss_w, 0.8))
    bsdf.inputs['Sheen Roughness'].default_value = 0.45
    bsdf.inputs['Sheen Tint'].default_value = (0.55, 0.85, 0.45, 1)
    nt.links.new(bump.outputs['Normal'], bsdf.inputs['Normal'])
    if os.environ.get('GREEN_DBG'):        # debug : show the weights (R moss, G grass, B far-fade) as emission
        cmb = G.node('ShaderNodeCombineColor')
        G.feed(cmb, 'Red', moss_w)
        G.feed(cmb, 'Green', grass_w)
        G.feed(cmb, 'Blue', far)
        nt.links.new(cmb.outputs['Color'], bsdf.inputs['Emission Color'])
        bsdf.inputs['Emission Strength'].default_value = 1.0
        bsdf.inputs['Base Color'].default_value = (0, 0, 0, 1)
        for l in list(bsdf.inputs['Base Color'].links):
            nt.links.remove(l)
    out = G.node('ShaderNodeOutputMaterial')
    nt.links.new(bsdf.outputs['BSDF'], out.inputs['Surface'])
    nt.links.new(disp.outputs['Displacement'], out.inputs['Displacement'])
    mat.displacement_method = 'DISPLACEMENT'
    return mat


def make_ground(sp, mask_path):
    g = ff.make_ground_mesh()
    mod = g.modifiers.new('adaptive', 'SUBSURF')
    mod.subdivision_type = 'SIMPLE'
    mod.use_adaptive_subdivision = True
    mod.adaptive_pixel_size = 1.0
    bpy.context.scene.cycles.dicing_rate = float(os.environ.get("GREEN_DICING", 2.0))   # px per micropolygon; memory ~ 1/dicing^2
    bpy.context.scene.cycles.max_subdivisions = 10
    g.data.materials.append(ground_material(sp, mask_path))
    return g


# ------------------------------------------------------------------------
#    Placement
# ------------------------------------------------------------------------

class Placer:
    def __init__(self, eco, cams, hero, rng, avoid):
        """cams : dict name -> (x, y, yaw_deg of view direction, half-fov_deg + margin, range_max)"""
        self.eco, self.cams, self.hero, self.rng, self.avoid = eco, cams, hero, rng, list(avoid)
        self.placed = {}
        self.pts = []      # (x, y, r) of what is placed, for crude spacing

    def visible(self, x, y, rmin=0.0, rmax=60.0, only=None):
        for nm, (cx, cy, yaw, hf, rr) in self.cams.items():
            if only is not None and nm not in only:
                continue
            dx, dy = x - cx, y - cy
            r = math.hypot(dx, dy)
            if r < 0.3 or r > min(rr, rmax):
                continue
            a = math.degrees(math.atan2(dy, dx))
            da = (a - yaw + 180) % 360 - 180
            if abs(da) <= hf:
                return r >= rmin
        return False

    def free(self, x, y, extra=0.0):
        for ax, ay, ar in self.avoid:
            if math.hypot(x - ax, y - ay) < ar + extra:
                return False
        return True

    def in_edge_cone(self, x, y, r_max=32.0):
        """the backdrop of the 'edge' camera's limb : nothing tall within ~9 deg to the right of the limb (protects the rim contrast)"""
        if 'edge' not in self.cams:
            return False
        cx, cy, yaw = self.cams['edge'][:3]
        if math.hypot(x - cx, y - cy) > r_max:
            return False
        da = (math.degrees(math.atan2(y - cy, x - cx)) - yaw + 180) % 360 - 180
        return -9.0 < da < 1.0

    def in_lane(self, x, y, width=1.1):
        """the camera lane to the hero foot (hook and payoff cameras) : nothing tall there"""
        hx, hy = self.hero
        for name in ('hook', 'payoff'):
            if name not in self.cams:
                continue
            cx, cy = self.cams[name][:2]
            vx, vy = hx - cx, hy - cy
            L = math.hypot(vx, vy)
            vx, vy = vx / L, vy / L
            t = (x - cx) * vx + (y - cy) * vy
            off = abs((x - cx) * vy - (y - cy) * vx)
            if 0 < t < L + 0.8 and off < width:
                return True
        return False

    def sample(self, n_target, dens, rmin, rmax, tries=400000, tall=False, extra=0.0, min_sep=0.0, batch=20000, only=None):
        """rejection sampling : accept with probability dens(x, y) (0..1)"""
        rng = self.rng
        out = []
        t = 0
        names = [n for n in self.cams if only is None or n in only]
        while len(out) < n_target and t < tries:
            # candidates drawn inside a random camera's wedge
            cx, cy, yaw, hf, rr = self.cams[names[rng.integers(len(names))]]
            r = np.sqrt(rng.uniform(rmin ** 2, min(rmax, rr) ** 2, batch))
            a = np.radians(yaw + rng.uniform(-hf, hf, batch))
            x, y = cx + r * np.cos(a), cy + r * np.sin(a)
            p = dens(x, y)
            keep = rng.random(batch) < p
            for xi, yi in zip(x[keep], y[keep]):
                t += 1
                if not self.visible(xi, yi, rmin, rmax, only) or not self.free(xi, yi, extra):
                    continue
                if tall and (self.in_lane(xi, yi) or self.in_edge_cone(xi, yi)):
                    continue
                if min_sep > 0 and any((xi - px) ** 2 + (yi - py) ** 2 < min_sep ** 2 for px, py in out[-60:]):
                    continue
                out.append((float(xi), float(yi)))
                if len(out) >= n_target:
                    break
            t += batch // 50
        return out

    def put(self, id_, vars_, pts, smin, smax, sink=0.01, tilt=0.0, yaw=None, tag=None, weights=None):
        n = 0
        for x, y in pts:
            col, dims = vars_[self.rng.choice(len(vars_), p=weights) if weights is not None else self.rng.integers(len(vars_))]
            sc = self.rng.uniform(smin, smax)
            e = ff.instance(col, x, y, float(ff.height(x, y)) - sink, self.rng.uniform(0, 2 * math.pi) if yaw is None else yaw,
                            sc, (self.rng.normal(0, tilt), self.rng.normal(0, tilt)), name=tag or id_)
            # round 2 : no two copies alike : mirrored half the time, width and height scaled independently
            e.scale = (sc * self.rng.uniform(0.85, 1.2) * (1 if self.rng.random() < 0.5 else -1), sc * self.rng.uniform(0.85, 1.2),
                       sc * self.rng.uniform(0.8, 1.25))
            n += 1
        self.placed[tag or id_] = self.placed.get(tag or id_, 0) + n


def real_trees(spec, rng, avoid_out):
    """spec : [(x, y, r_tube, ...)] the old tube positions. Returns the instances ; avoid_out gets (x, y, r) of each foot."""
    objs = []
    near = ('pine_tree_01', 'b'), ('fir_tree_01', 'b')      # (pine c is 6 M polys : dropped, RAM)
    far = ('fir_tree_01', 'c'), ('fir_tree_01', 'c')
    for i, s in enumerate(spec):
        x, y, r0 = s[0], s[1], s[2]
        d = math.hypot(x, y + 5.0)
        pool = near if d < 22 else far
        # pine b / c alternate, far ones are mostly the cheap fir c
        id_, v = pool[0 if i % 3 else 1] if d < 22 else far[0]
        col, tr, h = load_tree(id_, v)
        sc = rng.uniform(1.15, 1.6) if id_.startswith('pine') else rng.uniform(1.4, 1.9)
        o = ff.instance(col, x, y, float(ff.height(x, y)) - 0.15, rng.uniform(0, 2 * math.pi), sc,
                        (rng.normal(0, 0.03), rng.normal(0, 0.03)), name=f'tree_{id_}_{v}')
        w = rng.uniform(0.8, 1.3)       # trunk diameter varies independently of the height
        o.scale = (sc * w, sc * w, sc * rng.uniform(0.85, 1.15))
        avoid_out.append((x, y, max(0.3, tr * sc) + 0.35))
        objs.append(o)
    return objs


def extra_trees(n, rng, avoid_out, cams, hero=(0.0, 0.0)):
    """more trees so the forest reads as a forest : Poisson-ish in the camera wedges, out of the sun corridor (az 64 +- 7 deg
    from the hero : the sun must reach the trunk) and, close to the edge camera, out of its backdrop cone."""
    objs = []
    names = list(cams)
    tries = 0
    # clustered, irregular spacing : a few stand centres, trees drawn round them (plus some loners)
    centres = []
    while len(centres) < 5 and tries < 5000:
        tries += 1
        cx, cy, yaw, hf, rr = cams[names[rng.integers(len(names))]]
        r = rng.uniform(8.0, 40.0)
        a = math.radians(yaw + rng.uniform(-hf, hf))
        centres.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    tries = 0
    while len(objs) < n and tries < 30000:
        tries += 1
        if rng.random() < 0.7 and centres:
            ccx, ccy = centres[rng.integers(len(centres))]
            rad, ang = abs(rng.normal(0, 5.0)), rng.uniform(0, 2 * math.pi)
            x, y = ccx + rad * math.cos(ang), ccy + rad * math.sin(ang)
        else:
            cx, cy, yaw, hf, rr = cams[names[rng.integers(len(names))]]
            r = rng.uniform(6.0, 46.0)
            a = math.radians(yaw + rng.uniform(-hf - 12, hf + 12))
            x, y = cx + r * math.cos(a), cy + r * math.sin(a)
        if math.hypot(x, y) < 3.5 or abs(y) > 80:
            continue
        ah = math.degrees(math.atan2(y - hero[1], x - hero[0]))
        if abs(ah - 64.0) < 7.0:
            continue
        ex, ey, eyaw, ehf, _ = cams.get('edge', (0, 0, 0, 0, 0))
        ae = (math.degrees(math.atan2(y - ey, x - ex)) - eyaw + 180) % 360 - 180
        if -9.0 < ae < 1.0 and math.hypot(x - ex, y - ey) < 32:
            continue
        if any(math.hypot(x - ax, y - ay) < ar + 1.6 for ax, ay, ar in avoid_out):
            continue
        d = math.hypot(x, y + 5.0)
        id_, v = (('pine_tree_01', 'b') if rng.random() < 0.35 else ('fir_tree_01', 'b' if rng.random() < 0.4 else 'c')) if d < 26 \
            else ('fir_tree_01', 'c')
        col, tr, h = load_tree(id_, v)
        sc = rng.uniform(0.85, 1.55) if id_.startswith('pine') else rng.uniform(0.9, 2.0)
        o = ff.instance(col, x, y, float(ff.height(x, y)) - 0.15, rng.uniform(0, 2 * math.pi), sc,
                        (rng.normal(0, 0.035), rng.normal(0, 0.035)), name=f'tree_{id_}_{v}')
        w = rng.uniform(0.75, 1.35)
        o.scale = (sc * w, sc * w, sc * rng.uniform(0.85, 1.2))
        objs.append(o)
        avoid_out.append((x, y, max(0.3, tr * sc * w) + 0.35))
    return objs


def populate(sp, eco, cams, hero_xy, tree_foot_avoid, seed=7, budget=1.0):
    """budget scales the instance counts (0.3 for fast previews)."""
    rng = np.random.default_rng(seed)
    hx, hy = hero_xy
    avoid = [(hx, hy, 0.6)] + list(tree_foot_avoid)
    P = Placer(eco, cams, hero_xy, rng, avoid)
    H = ff.height

    # ---- hero foot : roots, a litter apron, moss hugging the trunk (<= 0.4 m high : the edge camera looks at 1.4-2.6 m)
    roots = load_asset('pine_roots')
    for k, a in enumerate((0.35, 2.6, 4.4)):
        col, dims = roots[k % len(roots)]
        x, y = hx + math.cos(a) * (dims[0] / 2 + 0.12), hy + math.sin(a) * (dims[0] / 2 + 0.12)
        ff.instance(col, x, y, float(H(x, y)) - 0.06, a, 1.0, name=f'roots_{k}')
    P.placed['roots'] = 3
    mvars = load_asset('moss_01')
    mcols = [c for c, _ in mvars]
    pts = []
    for _ in range(int(1800 * budget)):
        a, r = rng.uniform(0, 2 * math.pi), 0.30 + abs(rng.normal(0, 0.28))
        pts.append((hx + r * math.cos(a), hy + r * math.sin(a)))
    P.put('moss_01', mvars, pts, 0.9, 1.7, sink=0.004, tag='moss_foot')

    # ---- moss clumps at the feet of the other trunks and in damp shade (density from the eco map)
    def moss_dens(x, y):
        return np.clip(eco.at('moss', x, y) * 1.4, 0, 1) * (0.2 + 0.8 * eco.at('cluster_b', x, y))
    pts = P.sample(int(5200 * budget), moss_dens, 1.5, 34, extra=0.05)
    P.put('moss_01', mvars, pts, 0.8, 1.8, sink=0.004, tag='moss_ecology')

    # ---- logs and stumps (moss on them)
    trunk = ff.load_asset('dead_tree_trunk')
    logs = [(-2.4, 1.6, 0.5, 1.0), (3.6, 7.5, 2.2, 1.25), (-5.2, 9.0, 4.0, 1.0)]
    for k, (x, y, yaw, s) in enumerate(logs):
        ff.instance(trunk[0][0], x, y, float(H(x, y)) - 0.08, yaw, s, name=f'deadtrunk_{k}')
        P.avoid.append((x, y, 1.7 * s))
        # moss along the log (log ~ 3 m long along its x axis, ~0.35 m radius, top at ~0.4 m)
        lp = []
        for _ in range(int(120 * budget)):
            t = rng.uniform(-1.4, 1.4) * s
            off = rng.normal(0, 0.12)
            lx, ly = x + t * math.cos(yaw) - off * math.sin(yaw), y + t * math.sin(yaw) + off * math.cos(yaw)
            lp.append((lx, ly))
        for (lx, ly) in lp:
            ff.instance(mcols[rng.integers(len(mcols))], lx, ly, float(H(x, y)) + 0.26 * s + rng.uniform(-0.04, 0.08), rng.uniform(0, 6.28),
                        rng.uniform(0.9, 1.5), name='moss_log')
        P.placed['moss_log'] = P.placed.get('moss_log', 0) + len(lp)
    stumps = load_asset('tree_stump_01') + load_asset('tree_stump_02')
    for (x, y, s) in ((2.2, 3.3, 0.9), (-3.8, 4.8, 1.1), (6.5, 5.5, 1.0)):
        col, dims = stumps[rng.integers(len(stumps))]
        ff.instance(col, x, y, float(H(x, y)) - 0.05, rng.uniform(0, 6.28), s, name='stump')
        P.avoid.append((x, y, 0.9 * s))
        for _ in range(int(40 * budget)):
            a, r = rng.uniform(0, 6.28), abs(rng.normal(0, 0.35)) * s
            ff.instance(mcols[rng.integers(len(mcols))], x + r * math.cos(a), y + r * math.sin(a), float(H(x, y)) + 0.42 * s,
                        rng.uniform(0, 6.28), rng.uniform(0.8, 1.3), name='moss_stump')
    P.placed['stumps'] = 3

    # ---- dry branches and litter debris : more where it is dark (bare litter under dense canopy)
    def litter_dens(x, y):
        return 0.15 + 0.85 * (1 - eco.at('under', x, y))
    br = load_asset('dry_branches_medium_01')
    P.put('dry_branches_medium_01', br, P.sample(int(170 * budget), litter_dens, 1.0, 30, extra=0.3), 0.5, 1.3, sink=0.02,
          tilt=0.04)

    # ---- root flare : root clusters at the feet of the nearer visible trees (they were bare cylinders going into the ground)
    rc = load_asset('root_cluster_01')
    for (tx, ty, tr_) in list(tree_foot_avoid):
        if P.visible(tx, ty, 2.0, 30.0) and rng.random() < 0.6:
            col, dims = rc[rng.integers(len(rc))]
            e = ff.instance(col, tx, ty, float(H(tx, ty)) - 0.08, rng.uniform(0, 6.28), rng.uniform(0.26, 0.4), name='tree_roots')
    P.placed['tree_roots'] = 1

    # ---- ferns : where light reaches (semi-shade preferred), drifts, not on the lane
    def fern_dens(x, y):
        lit = eco.at('light', x, y)
        semi = smooth(lit, 0.05, 0.35) * (1 - 0.4 * smooth(lit, 0.8, 1.0))
        return np.clip(semi * smooth(eco.at('cluster_c', x, y), 0.34, 0.56) * 1.8 * (0.4 + 0.6 * eco.at('under', x, y)), 0, 1)
    ferns = load_asset('fern_02')
    P.put('fern_02', ferns, P.sample(int(1500 * budget), fern_dens, 2.5, 34, tall=True, extra=0.2), 0.7, 1.35, tilt=0.03)

    # ---- shrubs / saplings in light gaps (sparse, a few big ones to give depth layers)
    def gap_dens(x, y):
        return smooth(eco.at('light', x, y), 0.45, 0.85) * smooth(eco.at('cluster_c', x, y), 0.42, 0.65)
    shr = load_asset('shrub_02')
    P.put('shrub_02', shr, P.sample(int(130 * budget), gap_dens, 4.0, 36, tall=True, extra=0.5, min_sep=1.0), 0.8, 1.5, tilt=0.03)
    for sid, n, smin, smax in (('shrub_04', 700, 1.5, 3.0), ('celandine_01', 320, 1.2, 2.0),
                               ('nettle_plant', 200, 1.4, 2.2), ('weed_plant_02', 160, 1.2, 2.0)):
        v = load_asset(sid)

        def d(x, y):
            return np.clip(eco.at('under', x, y) * 1.3 * smooth(eco.at('cluster_a', x, y), 0.4, 0.62), 0, 1)
        P.put(sid, v, P.sample(int(n * budget), d, 1.6, 26, extra=0.1), smin, smax, tilt=0.05)

    # ---- foreground framing : backlit, out-of-focus ferns / shrubs close to the lens in the lower corners (never in the lane)
    fgcams = [n for n in ('hook', 'payoff') if n in cams]
    for fid, n, smin, smax, rmin_, rmax_ in (('fern_02', 34, 1.1, 1.7, 1.3, 3.4), ('grass_medium_02', 26, 1.6, 2.4, 1.3, 3.2)):
        v = load_asset(fid)
        P.put(fid, v, P.sample(int(n * budget) + 1, lambda x, y: 1.0, rmin_, rmax_, tall=True, extra=0.1, only=fgcams), smin, smax,
              tilt=0.05, tag=fid + '_fg')

    # ---- grass tufts and saplings
    def grass_dens(x, y):
        return np.clip(eco.at('under', x, y) * 1.4 * (0.25 + 0.75 * smooth(eco.at('cluster_b', x, y), 0.4, 0.62)), 0, 1)
    for gid, n in (('grass_medium_01', 80), ('grass_medium_02', 110)):
        v = load_asset(gid)
        P.put(gid, v, P.sample(int(n * budget), grass_dens, 1.5, 30, tall=True, extra=0.1), 0.9, 1.7, tilt=0.07)
    for sid, n in (('pine_sapling_small', 26), ('fir_sapling', 30), ('fir_sapling_medium', 5)):
        v = load_asset(sid)
        P.put(sid, v, P.sample(int(n * budget) + 1, lambda x, y: 0.25 + 0.75 * gap_dens(x, y), 9.5, 26, tall=True, extra=0.6), 0.9 if sid != 'fir_sapling_medium' else 0.28, 1.6 if sid != 'fir_sapling_medium' else 0.5, tilt=0.03)

    # ---- mossy rocks
    rk = load_asset('rock_moss_set_01') + load_asset('rock_moss_set_02')
    P.put('rocks', rk, P.sample(int(10 * budget) + 1, lambda x, y: 0.3 + 0.7 * eco.at('damp', x, y), 10.0, 28, extra=0.8),
          0.18, 0.34, sink=0.1, tag='rocks')
    return P.placed
