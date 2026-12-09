"""Smooth contact blend check on any scene: the step in brightness across the seam between a Hewn floor and an object
standing in it, without blend and with the smooth blend, from a few cameras around the object. Also: the grains look
renders the same as before with Smooth off, and Remove brings back the unblended render.

    blender -b --factory-startup FILE.blend --python dev/blend_seam_check.py -- FLOOR OBJECT OUT_DIR [HEIGHT]

Passes if the seam step drops to at most SEAM_KEEP x the unblended one in most views and the band above the seam gets
no edge stronger than the seam was. The file is not saved."""
import importlib
import importlib.util
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

SEAM_KEEP = 0.5  # smooth blend: seam step at most this x the unblended step, in at least half of the views
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load():
    spec = importlib.util.spec_from_file_location('hewn_check', os.path.join(REPO, '__init__.py'),
                                                  submodule_search_locations=[REPO])
    mod = importlib.util.module_from_spec(spec)
    sys.modules['hewn_check'] = mod
    spec.loader.exec_module(mod)
    mod.register()
    return mod, importlib.import_module('hewn_check.module_contact')


def seam_profile(img, obj_mask, reach=60, nsh_raw=None, nge_raw=None, bmask_raw=None):
    """Mean |luminance step|, chromaticity step and shading-normal jump per row from 5 px below seam to 'reach' above."""
    rgb = img[..., :3]
    lum = 0.2126 * rgb[..., 0] + 0.7152 * rgb[..., 1] + 0.0722 * rgb[..., 2]
    chroma = rgb / np.maximum(rgb.sum(-1, keepdims=True), 1e-4)
    nsh_u = nge_u = None
    if nsh_raw is not None:
        nsh = nsh_raw[..., :3] * 2.0 - 1.0
        nsh_u = nsh / np.maximum(np.linalg.norm(nsh, axis=-1, keepdims=True), 1e-6)
    if nge_raw is not None:
        nge = nge_raw[..., :3] * 2.0 - 1.0
        nge_u = nge / np.maximum(np.linalg.norm(nge, axis=-1, keepdims=True), 1e-6)
    prof, cprof, nprof = [], [], []
    for x in range(0, lum.shape[1], 2):
        col = obj_mask[:, x]
        ys = np.nonzero(col[:-1] & ~col[1:])[0]
        if not len(ys):
            continue
        y = ys.max()
        if y - reach < 0 or y + 6 >= lum.shape[0] or not col[y - reach:y + 1].all():
            continue
        sl = slice(y - reach, y + 6)
        prof.append(np.abs(np.diff(lum[sl, x][::-1])))
        cprof.append(np.linalg.norm(np.diff(chroma[sl, x][::-1], axis=0), axis=-1))
        if nsh_u is not None:
            nc = nsh_u[sl, x][::-1]
            nprof.append(np.degrees(np.arccos(np.clip((nc[:-1] * nc[1:]).sum(-1), -1.0, 1.0))))
    if len(prof) < 50:
        return None
    g = np.mean(prof, 0)
    gc = np.mean(cprof, 0)
    out = dict(seam=float(g[3:7].max()), band=float(g[9:].max()),
               chroma_seam=float(gc[3:7].max()), chroma_band=float(gc[9:].max()))
    if nprof:
        gn = np.mean(nprof, 0)
        out['nrm_seam_deg'] = float(gn[3:7].max())
        out['nrm_band_deg'] = float(gn[9:].max())
    if nsh_u is not None and nge_u is not None and bmask_raw is not None:
        bp = obj_mask & (bmask_raw[..., 0] > 0.05)
        nd = (nsh_u * nge_u).sum(-1)
        out['bf_frac'] = float((nd[bp] < 0.0).mean()) if bp.any() else 0.0
    return out


def main():
    floor_name, obj_name, out = sys.argv[sys.argv.index('--') + 1:][:3]
    height = float(sys.argv[sys.argv.index('--') + 4]) if len(sys.argv) > sys.argv.index('--') + 4 else None
    addon, mc = load()
    sc = bpy.context.scene
    floor, obj = bpy.data.objects[floor_name], bpy.data.objects[obj_name]
    addon._contact_seen.clear()
    addon._contact_frame(sc)
    assert obj in mc.contacts(floor), f'{obj_name} is not a contact of {floor_name}'
    cam = bpy.data.objects.new('Check', bpy.data.cameras.new('Check'))
    sc.collection.objects.link(cam)
    sc.camera = cam
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = 1280, 720, 100
    sc.render.image_settings.file_format, sc.render.image_settings.color_mode = 'OPEN_EXR', 'RGBA'
    sc.render.image_settings.color_depth = '32'
    vl = sc.view_layers[0]
    for nm, ty in (('AOV_NShad', 'COLOR'), ('AOV_NGeom', 'COLOR'), ('AOV_Mask', 'VALUE')):
        if nm not in [a.name for a in vl.aovs]:
            a = vl.aovs.add()
            a.name, a.type = nm, ty
    cnt = bpy.data.node_groups.new('BlendCheckComp', 'CompositorNodeTree')
    sc.compositing_node_group = cnt
    rl = cnt.nodes.new('CompositorNodeRLayers')
    rl.scene, rl.layer = sc, vl.name
    fo = cnt.nodes.new('CompositorNodeOutputFile')
    fo.directory = out
    fo.format.media_type = 'IMAGE'
    fo.format.file_format, fo.format.color_depth, fo.format.color_mode = 'OPEN_EXR', '32', 'RGBA'
    fo.file_output_items.clear()
    for oname, iname in (('AOV_NShad', 'NShad'), ('AOV_NGeom', 'NGeom'), ('AOV_Mask', 'Mask')):
        if oname in rl.outputs:
            fo.file_output_items.new('RGBA', iname)
            cnt.links.new(rl.outputs[oname], fo.inputs[iname])
    cnt.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
    cnt.links.new(rl.outputs['Image'], cnt.nodes.new('NodeGroupOutput').inputs[0])

    def _load_exr(path):
        im = bpy.data.images.load(path, check_existing=False)
        px = np.empty(im.size[0] * im.size[1] * 4, np.float32)
        im.pixels.foreach_get(px)
        arr = px.reshape(im.size[1], im.size[0], 4)[::-1].copy()
        bpy.data.images.remove(im)
        return arr

    def _tap_aovs(mat, floor_mat):
        nt = mat.node_tree
        bsdf = next((n for n in nt.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled'), None)
        if bsdf is None:
            return []
        added = []
        geo = nt.nodes.new('ShaderNodeNewGeometry')
        added.append(geo)
        for sock, aname in ((bsdf.inputs['Normal'].links[0].from_socket if bsdf.inputs['Normal'].is_linked
                             else geo.outputs['Normal'], 'AOV_NShad'), (geo.outputs['Normal'], 'AOV_NGeom')):
            ma = nt.nodes.new('ShaderNodeVectorMath')
            ma.operation = 'MULTIPLY_ADD'
            ma.inputs[1].default_value = (0.5, 0.5, 0.5)
            ma.inputs[2].default_value = (0.5, 0.5, 0.5)
            nt.links.new(sock, ma.inputs[0])
            ao = nt.nodes.new('ShaderNodeOutputAOV')
            ao.aov_name = aname
            nt.links.new(ma.outputs[0], ao.inputs['Color'])
            added.extend([ma, ao])
        bn = mc.find_blend_node(nt, floor_mat)
        aom = nt.nodes.new('ShaderNodeOutputAOV')
        aom.aov_name = 'AOV_Mask'
        if bn is not None and 'Mask' in bn.outputs:
            nt.links.new(bn.outputs['Mask'], aom.inputs['Value'])
        else:
            aom.inputs['Value'].default_value = 0.0
        added.append(aom)
        return added

    # Cameras: around the object's footprint on the floor, 2.5 m off the nearest side, three heights
    corners = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
    lo, hi = np.min(corners, 0), np.max(corners, 0)
    z = float((floor.matrix_world @ Vector(floor.bound_box[0])).z)
    views = {}
    for name, (side, elev) in dict(low=(-0.3, 12), mid=(0.25, 30), high=(0.0, 60)).items():
        target = Vector((lo[0] + (0.5 + side) * (hi[0] - lo[0]), lo[1], z + 0.1))
        e = math.radians(elev)
        views[name] = (target + Vector((0.6 * side, -2.5 * math.cos(e), 2.5 * math.sin(e))), target)

    def shot(tag, name, transparent=False, aovs=False):
        loc, target = views[name]
        cam.location = loc
        cam.rotation_euler = (target - loc).to_track_quat('-Z', 'Y').to_euler()
        sc.render.film_transparent = transparent
        fo.file_name = f'{name}_{tag}_'
        sc.render.filepath = os.path.join(out, f'{name}_{tag}.exr')
        taps = []
        if aovs:
            fmat = floor.data.materials[0]
            for m in (obj.data.materials[0], fmat):
                taps.append((m, _tap_aovs(m, fmat)))
        bpy.ops.render.render(write_still=True)
        for m, nodes in taps:
            for n in nodes:
                if n.name in m.node_tree.nodes:
                    m.node_tree.nodes.remove(n)
        rgb = _load_exr(sc.render.filepath)
        if not aovs:
            return rgb
        return (rgb, _load_exr(os.path.join(out, f'{name}_{tag}_NShad.exr')),
                _load_exr(os.path.join(out, f'{name}_{tag}_NGeom.exr')),
                _load_exr(os.path.join(out, f'{name}_{tag}_Mask.exr')))

    masks = {}
    for name in views:
        floor.is_holdout = True
        masks[name] = shot('mask', name, True)[..., 3] > 0.5
        floor.is_holdout = False

    def blend(smooth, h=None):
        floor['spom_blend'], floor['spom_blend_smooth'] = True, smooth
        if h is not None:
            floor['spom_blend_height'] = h
        elif 'spom_blend_height' in floor:
            del floor['spom_blend_height']
        s = mc.blend_settings(floor)
        mc.apply_blend(floor, [obj], height=s['height'], coverage=s['coverage'], slope_min=s['slope_min'])

    res = {}
    for tag in ('none', 'grain', 'smooth', 'grain_after', 'removed'):
        if tag == 'grain':
            blend(False)
        elif tag == 'smooth':
            blend(True, height)
            assert mc.update_blend_params(floor, height=mc.blend_settings(floor)['height']), 'smooth live update failed'
        elif tag == 'grain_after':
            blend(False)
        elif tag == 'removed':
            mc.remove_blend(floor)
        res[tag] = {name: shot(tag, name, aovs=(tag in ('none', 'smooth'))) for name in views}
    good = measured = 0
    for name in views:
        n_rgb, n_ns, n_ng, n_mk = res['none'][name]
        s_rgb, s_ns, s_ng, s_mk = res['smooth'][name]
        a = seam_profile(n_rgb, masks[name], nsh_raw=n_ns, nge_raw=n_ng, bmask_raw=n_mk)
        b = seam_profile(s_rgb, masks[name], nsh_raw=s_ns, nge_raw=s_ng, bmask_raw=s_mk)
        left = float(np.abs(res['removed'][name] - n_rgb).max())
        grain_diff = float(np.abs(res['grain_after'][name] - res['grain'][name]).max())
        print('BLEND CHECK', name, json.dumps(dict(none=a, smooth=b, removed_max_diff=round(left, 6),
                                                   grain_parity_diff=round(grain_diff, 6))))
        assert left < 1e-3, f'{name}: Remove leaves the render changed ({left:.6f})'
        assert grain_diff < 1e-3, f'{name}: Smooth off grain mode changed ({grain_diff:.6f})'
        if b and 'bf_frac' in b:
            assert b['bf_frac'] < 0.01, f'{name}: backfacing normals in smooth blend ({b["bf_frac"]:.3%})'
        if a and b:
            measured += 1
            good += b['seam'] <= SEAM_KEEP * a['seam']
            assert b['band'] <= max(a['seam'], a['band']), f'{name}: new edge in the band {b["band"]:.3f}'
    assert measured and good * 2 >= measured, f'seam step halved in {good} of {measured} views'
    print('BLEND CHECK DONE', good, 'of', measured)


main()
