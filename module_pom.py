import os
import struct
import zlib
import bpy
import numpy as np

try:
    from . import module_pbr_maps
except ImportError:  # tests : the add-on folder is on sys.path
    import module_pbr_maps


# Panel quality -> group inputs (Steps, Refine Steps, Shadow Steps, Step Texels)
QUALITY_PRESETS = {'LOW': (8, 3, 4, 32.0), 'MEDIUM': (16, 2, 6, 16.0), 'HIGH': (32, 3, 8, 8.0)}
# EEVEE per-pixel march (Step Texels > 0): most steps of a ray (default of the Max Steps input)
MAX_STEPS = 128
# Cycles unrolls the march: Steps above this overflow its SVM stack ('out of SVM stack space' at 128 on 5.3; on 5.0
# already at 64, material black; 32 works). 5.1 / 5.2 untested: treated like 5.0. Fixed in the graph at Generate.
CYCLES_MAX_STEPS = 64 if bpy.app.version >= (5, 3, 0) else 32
# Same for the object march (object map on) and sharp-edge march (4 neighbours): 32 fits, 48/64 overflow on 5.3
CYCLES_MAX_OBJECT_STEPS = 32
CYCLES_MAX_EDGE_STEPS = 32
# Lowest cosine used for the ray slope: bounds parallax travel at grazing angles
MIN_COS = 0.05
# Wall Fix fades in between these wall slopes (tangent of the wall angle)
WALL_SLOPES = (0.2, 0.5)
MAX_WALL_SLOPE = 2.5
# Range (pixels) of the wall map's edge vectors (module_pbr_maps.WALL_RANGE)
WALL_RANGE = 64
NODE_NAME = 'Hewn'
OLD_NAME = 'Silhouette POM'  # NODE_NAME before 0.4.0 (rename_old)
# Object map nodes (module_contact) and the bisection steps of brackets that hold an object
OBJECTS = 'SPOM Objects'
OBJECT_REFINES = 6
STEPS = 'SPOM Steps'
STEPS_PX = 'SPOM Steps Per Pixel'
OBJECTS_TEXELS = 'SPOM Objects Texels'


# ------------------------------------------------------------------------
#    Mesh data : UV frame & curvature baked as corner attributes
# ------------------------------------------------------------------------


def _mesh_arrays(mesh):
    """Triangle corners, corner vertex indices, vertex positions & corner UVs and normals."""
    uv_layer = next((uv for uv in mesh.uv_layers if uv.active_render), None)
    if uv_layer is None:
        raise ValueError('Mesh has no UV map')
    mesh.calc_loop_triangles()
    tri_loops = np.empty(len(mesh.loop_triangles) * 3, np.int32)
    mesh.loop_triangles.foreach_get('loops', tri_loops)
    tri_loops = tri_loops.reshape(-1, 3)
    n_loops = len(mesh.loops)
    loop_vert = np.empty(n_loops, np.int32)
    mesh.loops.foreach_get('vertex_index', loop_vert)
    co = np.empty(len(mesh.vertices) * 3, np.float32)
    mesh.vertices.foreach_get('co', co)
    uv = np.empty(n_loops * 2, np.float32)
    uv_layer.data.foreach_get('uv', uv)
    nrm = np.empty(n_loops * 3, np.float32)
    mesh.corner_normals.foreach_get('vector', nrm)
    return tri_loops, loop_vert, co.reshape(-1, 3), uv.reshape(-1, 2), nrm.reshape(-1, 3)


# Sharp edges. The relief is carved inward, so next to a convex sharp edge (a cube's) the solid also ends where the
# face across the edge is carved: seen past that edge, the outline is the neighbour's relief, which the march of a
# face never reads (it drew up to the mesh's straight edge). Per material an image holds, per neighbour face, its
# plane, UV mapping in object space, and coplanar UV bounds (4 texels: (-n, n.P0), (du/dP, u0), (dv/dP, v0),
# (u_min, v_min, u_max, v_max)); the corner attribute 'pom_edge' holds up to 4 rows of it per face. The group extends
# the march past this face's depth while still inside a neighbour's relief slab (bounded by the neighbour's UV extent
# and MIN_COS), discards rays that never enter the solid and remain outside a neighbour, and shades hits on a
# neighbour's relief with its texture and frame (build_group).
EDGE_ANGLE = 30.0  # degrees between the two faces from which an edge is sharp
EDGE_COLS, EDGE_ROWS, EDGE_TEXELS = 256, 64, 4  # neighbour faces per image row, rows, texels per neighbour
EDGE_CYCLES_NORMAL_PUSH = 0.25  # minimum dot(shading_normal, geometric_normal) in Cycles on sharp-edge meshes


def bake_edges(material):
    """Neighbour faces across convex sharp edges, for all meshes using 'material': writes 'pom_edge' on their
    corners and returns the image '<material>_pom_edges', or None if there is none (image and attribute removed)."""
    rows = [np.array([[0, 0, 0, 1e6], [0, 0, 0, 0], [0, 0, 0, 0], [-1e6, -1e6, 1e6, 1e6]], np.float32)]  # row 0: none
    meshes = {}
    for obj in bpy.data.objects:
        # ponytail: not through modifiers (they blend corner values and move the faces): bake on the evaluated
        # mesh and write the attribute with a Geometry Nodes pass if modified cubes are wanted
        if obj.type == 'MESH' and obj.data.library is None and material.name in obj.data.materials:
            meshes[obj.data] = meshes.get(obj.data, True) and not obj.modifiers
    for mesh, plain in meshes.items():
        uv_layer = next((uv for uv in mesh.uv_layers if uv.active_render), None)
        n_poly, n_loop = len(mesh.polygons), len(mesh.loops)
        values = np.zeros((n_loop, 4), np.float32)
        if plain and uv_layer is not None and n_poly:
            def get(seq, name, dtype, width=1):
                out = np.empty(len(seq) * width, dtype)
                seq.foreach_get(name, out)
                return out.reshape(-1, width) if width > 1 else out
            start, total = get(mesh.polygons, 'loop_start', np.int32), get(mesh.polygons, 'loop_total', np.int32)
            normal, center = get(mesh.polygons, 'normal', np.float32, 3), get(mesh.polygons, 'center', np.float32, 3)
            slots = [k for k, m in enumerate(mesh.materials) if m == material]
            ours = np.isin(get(mesh.polygons, 'material_index', np.int32), slots)
            loop_edge, loop_vert = get(mesh.loops, 'edge_index', np.int32), get(mesh.loops, 'vertex_index', np.int32)
            co, uv = get(mesh.vertices, 'co', np.float32, 3), get(uv_layer.data, 'uv', np.float32, 2)
            loop_poly = np.repeat(np.arange(n_poly), total)
            order = np.argsort(loop_edge, kind='stable')
            edge_sorted = loop_edge[order]
            first = np.flatnonzero(np.r_[True, edge_sorted[1:] != edge_sorted[:-1]])
            two = first[np.diff(np.r_[first, n_loop]) == 2]  # edges between exactly two faces
            a, b = loop_poly[order[two]], loop_poly[order[two + 1]]
            cos_ab = np.sum(normal[a] * normal[b], 1)
            sharp = (cos_ab < np.cos(np.radians(EDGE_ANGLE))) & ours[a] & ours[b]
            sharp &= np.sum((center[b] - center[a]) * normal[a], 1) < 0  # convex
            # Coplanar adjacency: merges subdivided faces on one side without spanning gaps between separate islands
            flat = (cos_ab > 0.999) & ours[a] & ours[b]
            copl_adj = {}
            for fa, fb in zip(a[flat].tolist(), b[flat].tolist()):
                copl_adj.setdefault(fa, []).append(fb)
                copl_adj.setdefault(fb, []).append(fa)
            comp_verts = {}
            a, b = np.r_[a[sharp], b[sharp]], np.r_[b[sharp], a[sharp]]  # face, its neighbour
            row_of = {}
            count = np.zeros(n_poly, np.int32)
            for face, other in zip(a.tolist(), b.tolist()):
                if count[face] == 4 or len(rows) + len(row_of) >= EDGE_COLS * EDGE_ROWS:
                    continue  # ponytail: 4 neighbours per face (n-gons: the first 4), 16k neighbour faces per material
                if other not in row_of:
                    l0 = start[other]
                    P, UV = co[loop_vert[l0:l0 + 3]], uv[l0:l0 + 3]
                    n = normal[other]
                    frame = np.stack([P[1] - P[0], P[2] - P[0], n])
                    if abs(np.linalg.det(frame)) < 1e-12:
                        continue
                    grad = np.linalg.solve(frame, np.stack([UV[1] - UV[0], UV[2] - UV[0], np.zeros(2)])).T  # 2 x 3
                    u0, v0 = UV[0, 0] - grad[0] @ P[0], UV[0, 1] - grad[1] @ P[0]
                    verts = comp_verts.get(other)
                    if verts is None:
                        seen, stack = {other}, [other]
                        while stack:
                            cur = stack.pop()
                            for nb in copl_adj.get(cur, ()):
                                if nb not in seen and abs((center[nb] - P[0]) @ n) < 1e-4:
                                    seen.add(nb)
                                    stack.append(nb)
                        verts = np.unique(np.concatenate([loop_vert[start[f]:start[f] + total[f]] for f in seen]))
                        for f in seen:
                            comp_verts[f] = verts
                    pts = co[verts]
                    us, vs = pts @ grad[0] + u0, pts @ grad[1] + v0
                    pu, pv = max((us.max() - us.min()) * 1e-3, 1e-4), max((vs.max() - vs.min()) * 1e-3, 1e-4)
                    row_of[other] = (len(rows) + len(row_of), np.array([
                        [*(-n), n @ P[0]], [*grad[0], u0], [*grad[1], v0],
                        [us.min() - pu, vs.min() - pv, us.max() + pu, vs.max() + pv]], np.float32))
                values[start[face]:start[face] + total[face], count[face]] = row_of[other][0]
                count[face] += 1
            rows += [data for _, data in sorted(row_of.values(), key=lambda item: item[0])]
        attr = mesh.attributes.get('pom_edge')
        if attr is not None and (attr.domain != 'CORNER' or attr.data_type != 'FLOAT_COLOR'):
            mesh.attributes.remove(attr)
            attr = None
        if attr is None and values.any():
            attr = mesh.attributes.new('pom_edge', 'FLOAT_COLOR', 'CORNER')
        if attr is not None:
            attr.data.foreach_set('color', values.ravel())
            mesh.update()
    name = f'{material.name}_pom_edges'
    image = bpy.data.images.get(name)
    if len(rows) == 1:
        if image is not None and image.users == 0:
            bpy.data.images.remove(image)
        return None if image is None or image.users == 0 else image
    width = EDGE_COLS * EDGE_TEXELS
    if image is None:
        image = bpy.data.images.new(name, width, EDGE_ROWS, alpha=True, float_buffer=True, is_data=True)
        image.alpha_mode = 'CHANNEL_PACKED'
    elif image.size[0] != width or image.size[1] != EDGE_ROWS:
        image.scale(width, EDGE_ROWS)
    pixels = np.zeros((EDGE_ROWS * EDGE_COLS, EDGE_TEXELS, 4), np.float32)
    pixels[:, 0, 3] = 1e6
    pixels[:, 3] = (-1e6, -1e6, 1e6, 1e6)
    pixels[:len(rows)] = np.stack(rows)
    image.pixels.foreach_set(pixels.ravel())
    image.pack()
    image.update_tag()
    return image


def texture_size(obj, color_node):
    """Approximate world size of the image of 'color_node' on 'obj' : sqrt(mesh area / UV area),
    divided by the scale of a Mapping node feeding the image node."""
    tri_loops, loop_vert, co, uv, _ = _mesh_arrays(obj.data)
    matrix = np.array(obj.matrix_world)
    P = (co @ matrix[:3, :3].T)[loop_vert[tri_loops]]
    UV = uv[tri_loops]
    area = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1).sum()
    dUV1, dUV2 = UV[:, 1] - UV[:, 0], UV[:, 2] - UV[:, 0]
    uv_area = np.abs(dUV1[:, 0] * dUV2[:, 1] - dUV1[:, 1] * dUV2[:, 0]).sum()
    size = np.sqrt(area / max(uv_area, 1e-12))
    source = upstream(color_node.inputs['Vector'])
    if source is not None and source.node.bl_idname == 'ShaderNodeMapping':
        scale_in = source.node.inputs['Scale']
        src_s = upstream(scale_in)
        if src_s is not None and src_s.node.bl_idname == 'ShaderNodeValue':
            sx = sy = float(src_s.default_value)
        elif src_s is not None and src_s.node.bl_idname == 'ShaderNodeCombineXYZ':
            sx = float(upstream(src_s.node.inputs['X']).default_value) if src_s.node.inputs['X'].is_linked and upstream(src_s.node.inputs['X']).node.bl_idname == 'ShaderNodeValue' else float(src_s.node.inputs['X'].default_value)
            sy = float(upstream(src_s.node.inputs['Y']).default_value) if src_s.node.inputs['Y'].is_linked and upstream(src_s.node.inputs['Y']).node.bl_idname == 'ShaderNodeValue' else float(src_s.node.inputs['Y'].default_value)
        else:
            sx, sy = scale_in.default_value[0], scale_in.default_value[1]
        factor = max(0.5 * (abs(sx) + abs(sy)), 1e-6)
        size = size * factor if source.node.vector_type == 'TEXTURE' else size / factor
    return size


def _effective_scale(scale, vector_type):
    if vector_type == 'TEXTURE':
        return tuple(1.0 / v if abs(v) > 1e-9 else 1.0 for v in scale)
    return tuple(scale)


def sync_uv_scale(material):
    """Copies the Scale and Z Rotation of the Mapping feeding the Hewn node into its unlinked 'UV Scale' and
    'UV Rotation', as Generate does (the Mapping changed since: the march would shear or misalign the relief
    against its texture). True if either changed."""
    pom = find_node(material.node_tree)
    source = upstream(pom.inputs['Vector']) if pom is not None else None
    if source is None or source.node.bl_idname != 'ShaderNodeMapping':
        return False
    changed = False
    map_node = source.node
    scale_in = map_node.inputs['Scale']
    if not pom.inputs['UV Scale'].is_linked and not scale_in.is_linked:
        eff = _effective_scale(scale_in.default_value, map_node.vector_type)
        if tuple(round(v, 7) for v in eff) != tuple(round(v, 7) for v in pom.inputs['UV Scale'].default_value):
            pom.inputs['UV Scale'].default_value = eff
            changed = True
    if 'UV Rotation' in pom.inputs and not pom.inputs['UV Rotation'].is_linked:
        rot_in = map_node.inputs['Rotation']
        if not rot_in.is_linked:
            rz = float(rot_in.default_value[2])
            if abs(rz - float(pom.inputs['UV Rotation'].default_value)) > 1e-7:
                pom.inputs['UV Rotation'].default_value = rz
                changed = True
    return changed


def bake_surface_attributes(mesh):
    """Stores per corner, in object space : 'pom_dPdu', 'pom_dPdv' (position derivatives
    w.r.t. the active render UV map) and 'pom_II' = (L, 2M, N), the second fundamental form
    in UV coordinates (how fast the surface bends away below its tangent plane)."""
    tri_loops, loop_vert, co, uv, nrm = _mesh_arrays(mesh)
    if not len(loop_vert):  # mesh without faces (all geometry deleted): nothing to bake
        return
    # Per triangle : solve [du dv] @ [dX/du ; dX/dv] = dX along two edges, for X = P, N
    P, N, UV = co[loop_vert[tri_loops]], nrm[tri_loops], uv[tri_loops]
    dP, dN, dUV = P[:, 1:] - P[:, :1], N[:, 1:] - N[:, :1], UV[:, 1:] - UV[:, :1]
    det = dUV[:, 0, 0] * dUV[:, 1, 1] - dUV[:, 0, 1] * dUV[:, 1, 0]
    valid = np.abs(det) > 1e-12
    dUV[~valid] = np.eye(2)
    inv = np.linalg.inv(dUV)
    Pu, Pv = np.swapaxes(inv @ dP, 0, 1)
    Nu, Nv = np.swapaxes(inv @ dN, 0, 1)
    II = np.stack([np.sum(Nu * Pu, 1), np.sum(Nu * Pv + Nv * Pu, 1), np.sum(Nv * Pv, 1)], 1)
    values = np.concatenate([Pu, Pv, II], 1)
    # Area weights, degenerate UV triangles ignored
    weight = np.linalg.norm(np.cross(dP[:, 0], dP[:, 1]), axis=1) * valid

    # Average to corners sharing vertex, UV, normal and UV orientation (respects UV seams, sharp
    # edges & mirror seams, where mirrored islands share UVs but have opposite frames)
    mirrored = np.zeros(len(loop_vert))
    mirrored[tri_loops] = (det < 0)[:, None]
    keys = np.column_stack([loop_vert, np.round(uv * 1e5), np.round(nrm * 1e3), mirrored]).astype(np.int64)
    _, group = np.unique(keys, axis=0, return_inverse=True)
    group = group.ravel()
    acc = np.zeros((group.max() + 1, 9))
    wsum = np.zeros(group.max() + 1)
    tri_groups = group[tri_loops]
    for k in range(3):
        np.add.at(acc, tri_groups[:, k], values * weight[:, None])
        np.add.at(wsum, tri_groups[:, k], weight)
    corner_values = (acc / np.maximum(wsum, 1e-30)[:, None])[group].astype(np.float32)

    for i, name in enumerate(('pom_dPdu', 'pom_dPdv', 'pom_II')):
        attr = mesh.attributes.get(name)
        if attr is not None and (attr.domain != 'CORNER' or attr.data_type != 'FLOAT_VECTOR'):
            mesh.attributes.remove(attr)
            attr = None
        if attr is None:
            attr = mesh.attributes.new(name, 'FLOAT_VECTOR', 'CORNER')
        attr.data.foreach_set('vector', corner_values[:, 3 * i:3 * i + 3].ravel())
    mesh.update()


# ------------------------------------------------------------------------
#    Images
# ------------------------------------------------------------------------


def _png(img):
    """PNG file bytes of a H,W,C (C = 1, 3 or 4, top row first) uint8 or uint16 array."""
    rows = np.ascontiguousarray(img, img.dtype.newbyteorder('>')).view(np.uint8).reshape(img.shape[0], -1)
    up = rows.copy()
    up[1:] -= rows[:-1]  # 'Up' filter : smooth maps compress better

    def chunk(tag, data):
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))
    header = struct.pack('>IIBBBBB', img.shape[1], img.shape[0], 8 * img.itemsize, {1: 0, 3: 2, 4: 6}[img.shape[2]], 0, 0, 0)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', header) +
            chunk(b'IDAT', zlib.compress(np.insert(up, 0, 2, axis=1).tobytes(), 1)) + chunk(b'IEND', b''))


def new_image(name, np_img, is_float):
    """Creates (or updates in-place) a Non-Color image from a C,H,W or H,W array in [0,1], packed in the
    .blend as a PNG (16 bit if 'is_float' : 6x smaller than the float EXR Blender would pack)."""
    img = np.moveaxis(np_img[None] if np_img.ndim == 2 else np_img[:4], 0, -1)
    dtype = np.uint16 if is_float else np.uint8
    data = _png((np.clip(img, 0, 1) * np.iinfo(dtype).max + 0.5).astype(dtype))
    bl_img = bpy.data.images.get(name)
    if bl_img is None or bl_img.library is not None:
        bl_img = bpy.data.images.new(name, 1, 1)
    # Update the existing Image datablock in-place instead of user_remap + images.remove: removing an Image
    # frees ima->tiles while EEVEE's cached GPUMaterial may still reference it, crashing image_acquire_ibuf.
    bl_img.pack(data=data, data_len=len(data))
    bl_img.filepath_raw = f'//{bpy.path.clean_name(name)}.png'  # where File > External Data > Unpack would write it
    bl_img.source = 'FILE'
    bl_img.colorspace_settings.name = 'Non-Color'
    bl_img.buffers_free()
    bl_img.update_tag()
    return bl_img


# ------------------------------------------------------------------------
#    Node groups
# ------------------------------------------------------------------------


# Subtle dark-theme tints for NodeFrame stage containers inside generated node groups
_FRAME_COLORS = {
    'setup':   (0.14, 0.18, 0.24),
    'edges':   (0.19, 0.15, 0.24),
    'ray':     (0.13, 0.20, 0.22),
    'march':   (0.12, 0.22, 0.20),
    'contact': (0.24, 0.18, 0.12),
    'alpha':   (0.24, 0.14, 0.15),
    'pbr':     (0.14, 0.22, 0.16),
    'wall':    (0.22, 0.21, 0.13),
    'shadow':  (0.18, 0.14, 0.22),
    'output':  (0.19, 0.19, 0.21),
}

_NODE_EXTRA_H = {
    'ShaderNodeMath': 52.0,
    'ShaderNodeVectorMath': 28.0,
    'ShaderNodeMapRange': 76.0,
    'ShaderNodeTexNoise': 72.0,
    'ShaderNodeTexVoronoi': 96.0,
    'ShaderNodeTexWhiteNoise': 28.0,
    'ShaderNodeVectorTransform': 105.0,
    'ShaderNodeVectorRotate': 52.0,
    'ShaderNodeNormalMap': 56.0,
    'ShaderNodeAttribute': 56.0,
    'ShaderNodeSeparateColor': 28.0,
    'ShaderNodeValue': 26.0,
    'GeometryNodeRepeatInput': 34.0,
    'GeometryNodeRepeatOutput': 34.0,
    'NodeGroupInput': 16.0,
    'NodeGroupOutput': 16.0,
}


def _node_size(n):
    """Conservative Blender 5.x Shader Editor bounding box (width, height) for overlap-free layout."""
    w = max(float(n.width), 140.0)
    if n.bl_idname == 'ShaderNodeTexImage':
        return (max(w, 240.0), 285.0)
    h = 38.0 + _NODE_EXTRA_H.get(n.bl_idname, 16.0)
    for s in n.outputs:
        if s.enabled and not s.hide:
            h += 22.0
    for s in n.inputs:
        if s.enabled and not s.hide:
            h += 84.0 if (s.type == 'VECTOR' and not s.is_linked and not s.hide_value) else 22.0
    return (w, h)


def _layout_dag(items, sizes, edges, order, col_gap=55.0, row_gap=28.0, fixed_left=None, fixed_right=None):
    """Layered left-to-right Sugiyama layout for an acyclic subgraph. Returns ({item: (x, y)}, W, H)
    in top-left local coordinates [0, W] x [-H, 0] (Blender node y grows upward)."""
    if not items:
        return {}, 0.0, 0.0
    item_set = set(items)
    preds = {u: [] for u in items}
    succs = {u: [] for u in items}
    for u, v in edges:
        if u in item_set and v in item_set and u != v:
            if v not in succs[u]:
                succs[u].append(v)
                preds[v].append(u)

    # 1. Longest-path ASAP column rank
    rank = {}
    visiting = set()

    def get_rank(u):
        if u in rank:
            return rank[u]
        if u == fixed_left:
            rank[u] = 0
            return 0
        if u in visiting:
            return 0
        visiting.add(u)
        if preds[u]:
            r = 1 + max(get_rank(p) for p in preds[u])
        else:
            r = 1 if fixed_left is not None else 0
        visiting.remove(u)
        rank[u] = r
        return r

    for u in sorted(items, key=lambda x: order.get(x, 0)):
        if u != fixed_right:
            get_rank(u)
    if fixed_right is not None:
        rank[fixed_right] = max((rank[u] for u in items if u != fixed_right), default=0) + 1

    # 2. Gentle ALAP right-pull for internal nodes with consumers so inputs sit beside what uses them
    by_rank_desc = sorted((u for u in items if u not in (fixed_left, fixed_right)),
                          key=lambda u: (-rank[u], order.get(u, 0)))
    for u in by_rank_desc:
        if succs[u]:
            target = min(rank[c] for c in succs[u]) - 1
            if fixed_left is not None:
                target = max(target, 1)
            if target > rank[u]:
                rank[u] = target

    # Compress non-empty rank indices to 0..C-1
    used_ranks = sorted(set(rank.values()))
    remap = {r: idx for idx, r in enumerate(used_ranks)}
    cols = [[] for _ in used_ranks]
    for u in items:
        c = remap[rank[u]]
        rank[u] = c
        cols[c].append(u)
    for c in cols:
        c.sort(key=lambda u: order.get(u, 0))

    # 3. Crossing reduction via alternating barycenter sweeps (creation order preserves parallel bands)
    pos_y = {}

    def refresh_norm(col_idx):
        col = cols[col_idx]
        n = max(len(col) - 1, 1)
        for i, u in enumerate(col):
            pos_y[u] = i / n if len(col) > 1 else 0.5

    for ci in range(len(cols)):
        refresh_norm(ci)
    for _ in range(4):
        for ci in range(1, len(cols)):
            def key_l(u):
                ps = [pos_y[p] for p in preds[u] if p in pos_y]
                return (sum(ps) / len(ps) if ps else pos_y[u], order.get(u, 0))
            cols[ci].sort(key=key_l)
            refresh_norm(ci)
        for ci in range(len(cols) - 2, -1, -1):
            def key_r(u):
                ss = [pos_y[s] for s in succs[u] if s in pos_y]
                return (sum(ss) / len(ss) if ss else pos_y[u], order.get(u, 0))
            cols[ci].sort(key=key_r)
            refresh_norm(ci)

    # 4. Exact non-overlapping (x, y) coordinates, each column vertically centered around y = 0
    col_x = []
    cur_x = 0.0
    for col in cols:
        col_x.append(cur_x)
        cur_x += max(sizes[u][0] for u in col) + col_gap
    total_w = max(cur_x - col_gap, 0.0)

    col_heights = [sum(sizes[u][1] for u in col) + row_gap * max(len(col) - 1, 0) for col in cols]
    total_h = max(col_heights, default=0.0)

    coords = {}
    for ci, col in enumerate(cols):
        y = -(total_h - col_heights[ci]) * 0.5
        for u in col:
            coords[u] = (col_x[ci], y)
            y -= sizes[u][1] + row_gap
    return coords, total_w, total_h


class _Tree:
    """Small helper to write node math as code. Values are linked if they are
    sockets, otherwise set as default values. None leaves an input untouched."""

    class _SectionCtx:
        def __init__(self, tree, sec):
            self.tree, self.sec, self.prev = tree, sec, None

        def __enter__(self):
            self.prev = self.tree._active_sec
            self.tree._active_sec = self.sec
            return self.sec

        def __exit__(self, *exc):
            self.tree._active_sec = self.prev

    def __init__(self, node_tree):
        self.nt = node_tree
        self._sections = []
        self._sec_by_title = {}
        self._active_sec = None
        self._order = {}

    def section(self, title, col=0, row=0, color=None):
        """Groups nodes created inside this context into a labeled, color-coded NodeFrame stage."""
        sec = self._sec_by_title.get(title)
        if sec is None:
            rgb = _FRAME_COLORS.get(color, color) if isinstance(color, str) else color
            sec = dict(title=title, col=col, row=row, color=rgb, nodes=[])
            self._sections.append(sec)
            self._sec_by_title[title] = sec
        return self._SectionCtx(self, sec)

    def node(self, type, *inputs, **props):
        n = self.nt.nodes.new(type)
        count = len(self.nt.nodes)
        n.location = (200 * (count // 8), -150 * (count % 8))
        self._order[n] = len(self._order)
        if self._active_sec is not None and type not in ('NodeGroupInput', 'NodeGroupOutput', 'NodeFrame'):
            self._active_sec['nodes'].append(n)
        for name, value in props.items():
            setattr(n, name, value)
        for socket, value in zip(n.inputs, inputs):
            self.set(socket, value)
        if type == 'ShaderNodeTexImage':
            # Setting the (identity) texture mapping marks it as such: EEVEE then skips a 4x4 matrix per lookup
            n.texture_mapping.scale = (1.0, 1.0, 1.0)
        return n

    def set(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.nt.links.new(value, socket)
        elif value is not None:
            socket.default_value = value

    def math(self, op, *inputs, clamp=False):
        return self.node('ShaderNodeMath', *inputs, operation=op, use_clamp=clamp).outputs[0]

    def vmath(self, op, *inputs):
        n = self.node('ShaderNodeVectorMath', *inputs, operation=op)
        return n.outputs['Value'] if op in ('DOT_PRODUCT', 'LENGTH') else n.outputs['Vector']

    def scale(self, vector, factor):
        n = self.node('ShaderNodeVectorMath', vector, operation='SCALE')
        self.set(n.inputs['Scale'], factor)
        return n.outputs['Vector']

    def lerp(self, a, b, factor):
        return self.math('MULTIPLY_ADD', self.math('SUBTRACT', b, a), factor, a)

    def named(self, type, inputs, **props):
        """Node with inputs set by socket name (socket order differs between Blender versions)."""
        n = self.node(type, **props)
        for name, value in inputs.items():
            self.set(n.inputs[name], value)
        return n

    def tex(self, image, vector, label=''):
        n = self.named('ShaderNodeTexImage', {'Vector': vector}, image=image)
        if label:
            n.label = label
        return n.outputs['Color']

    def repeat(self, iterations, **items):
        """Repeat zone with float 'items' (initial values). Returns the zone input outputs (the items
        at the current iteration, and 'Iteration') and the zone output node: link each item's next
        value to its input, read the final values from its outputs."""
        zone_in, zone_out = self.node('GeometryNodeRepeatInput'), self.node('GeometryNodeRepeatOutput')
        zone_in.pair_with_output(zone_out)
        for name, value in items.items():
            zone_out.repeat_items.new('FLOAT', name)
            self.set(zone_in.inputs[name], value)
        self.set(zone_in.inputs['Iterations'], iterations)
        return zone_in.outputs, zone_out

    def layout(self):
        """Arranges all nodes into non-overlapping left-to-right stage NodeFrames with Repeat zones
        cleanly wrapped around their iteration bodies and Group Input / Output at the far left / right."""
        nt = self.nt
        non_frames = [n for n in nt.nodes if n.bl_idname != 'NodeFrame']
        gi = next((n for n in non_frames if n.bl_idname == 'NodeGroupInput'), None)
        go = next((n for n in non_frames if n.bl_idname == 'NodeGroupOutput'), None)
        if gi is not None:
            gi.width = max(gi.width, 170.0)
        if go is not None:
            go.width = max(go.width, 170.0)

        # Ensure every non-IO node belongs to a section (recover any stray nodes via neighbor section)
        node_sec = {}
        for sec in self._sections:
            sec['nodes'] = [n for n in sec['nodes'] if n.name in nt.nodes]
            for n in sec['nodes']:
                node_sec[n] = sec
        strays = [n for n in non_frames if n not in node_sec and n not in (gi, go)]
        if strays:
            for lk in nt.links:
                if lk.from_node in node_sec and lk.to_node in strays and lk.to_node not in node_sec:
                    node_sec[lk.to_node] = node_sec[lk.from_node]
                    node_sec[lk.from_node]['nodes'].append(lk.to_node)
                elif lk.to_node in node_sec and lk.from_node in strays and lk.from_node not in node_sec:
                    node_sec[lk.from_node] = node_sec[lk.to_node]
                    node_sec[lk.to_node]['nodes'].append(lk.from_node)
            rem = [n for n in strays if n not in node_sec]
            if rem:
                fallback = self._sections[-1] if self._sections else dict(
                    title='Nodes', col=0, row=0, color=_FRAME_COLORS['setup'], nodes=[])
                if fallback not in self._sections:
                    self._sections.append(fallback)
                fallback['nodes'].extend(rem)

        active_secs = [sec for sec in self._sections if sec['nodes']]
        if not active_secs:
            return

        sizes = {n: _node_size(n) for n in non_frames}
        adj = {n: set() for n in non_frames}
        radj = {n: set() for n in non_frames}
        for lk in nt.links:
            if lk.from_node in adj and lk.to_node in adj:
                adj[lk.from_node].add(lk.to_node)
                radj[lk.to_node].add(lk.from_node)

        zone_pad_x, zone_pad_y = 35.0, 30.0
        frame_pad_x, frame_pad_top, frame_pad_bot = 45.0, 75.0, 40.0
        frame_gap_x, frame_gap_y = 160.0, 140.0

        # Lay out each section independently (contracting any Repeat Zones into atomic macro-blocks)
        sec_layouts = {}
        for sec in active_secs:
            vset = set(sec['nodes'])
            sec_edges = [(lk.from_node, lk.to_node) for lk in nt.links
                         if lk.from_node in vset and lk.to_node in vset]

            # Identify Repeat Zones inside this section and lay out each zone body first
            node_to_macro = {}
            macro_sizes = {}
            macro_order = {}
            zone_locals = {}
            for zi in sec['nodes']:
                if zi.bl_idname != 'GeometryNodeRepeatInput':
                    continue
                zo = getattr(zi, 'paired_output', None)
                if zo is None or zo not in vset:
                    continue
                fwd, st = set(), [x for x in adj[zi] if x in vset and x != zo]
                while st:
                    u = st.pop()
                    if u not in fwd and u != zo:
                        fwd.add(u)
                        st.extend(x for x in adj[u] if x in vset and x != zo)
                bwd, st = set(), [x for x in radj[zo] if x in vset and x != zi]
                while st:
                    u = st.pop()
                    if u not in bwd and u != zi:
                        bwd.add(u)
                        st.extend(x for x in radj[u] if x in vset and x != zi)
                zset = (fwd & bwd) | {zi, zo}
                z_edges = [(u, v) for u, v in sec_edges if u in zset and v in zset]
                z_pos, zw, zh = _layout_dag(
                    list(zset), sizes, z_edges, self._order,
                    col_gap=48.0, row_gap=26.0, fixed_left=zi, fixed_right=zo)
                zkey = ('zone', zi.name)
                zone_locals[zkey] = z_pos
                macro_sizes[zkey] = (zw + 2.0 * zone_pad_x, zh + 2.0 * zone_pad_y)
                macro_order[zkey] = min(self._order.get(u, 0) for u in zset)
                for u in zset:
                    node_to_macro[u] = zkey

            macro_items = []
            seen_macros = set()
            for n in sec['nodes']:
                m = node_to_macro.get(n, n)
                if m not in seen_macros:
                    seen_macros.add(m)
                    macro_items.append(m)
                    if m is n:
                        macro_sizes[m] = sizes[n]
                        macro_order[m] = self._order.get(n, 0)
            macro_edges = [(node_to_macro.get(u, u), node_to_macro.get(v, v)) for u, v in sec_edges]
            m_pos, sw, sh = _layout_dag(macro_items, macro_sizes, macro_edges, macro_order,
                                        col_gap=55.0, row_gap=28.0)

            local_pos = {}
            for m, (mx, my) in m_pos.items():
                if isinstance(m, tuple) and m[0] == 'zone':
                    for u, (ux, uy) in zone_locals[m].items():
                        local_pos[u] = (mx + zone_pad_x + ux, my - zone_pad_y + uy)
                else:
                    local_pos[m] = (mx, my)
            sec_layouts[sec['title']] = (local_pos, sw, sh)

        # Compress non-empty grid columns and position frames left-to-right, rows top-to-bottom per column
        used_cols = sorted({sec['col'] for sec in active_secs})
        grid_cols = {c: sorted((s for s in active_secs if s['col'] == c), key=lambda s: (s['row'], s['title']))
                     for c in used_cols}
        cur_x = 0.0
        col_bounds = []
        for c in used_cols:
            secs_in_col = grid_cols[c]
            col_w = max(sec_layouts[s['title']][1] + 2.0 * frame_pad_x for s in secs_in_col)
            cur_y = 0.0
            for sec in secs_in_col:
                local_pos, sw, sh = sec_layouts[sec['title']]
                frame = nt.nodes.new('NodeFrame')
                frame.name = f'Frame {sec["title"]}'
                frame.label = sec['title']
                frame.label_size = 28
                frame.location = (0.0, 0.0)
                frame.shrink = True
                if sec['color'] is not None:
                    frame.use_custom_color = True
                    frame.color = sec['color']
                ox = cur_x + frame_pad_x
                oy = cur_y - frame_pad_top
                for n, (nx, ny) in local_pos.items():
                    n.parent = frame
                    n.location = (ox + nx, oy + ny)
                cur_y -= frame_pad_top + sh + frame_pad_bot + frame_gap_y
            col_h = max(-cur_y - frame_gap_y, 0.0)
            col_bounds.append((cur_x, cur_x + col_w, col_h))
            cur_x += col_w + frame_gap_x

        total_w = max(cur_x - frame_gap_x, 0.0)
        if gi is not None:
            gi_w, gi_h = sizes[gi]
            first_h = col_bounds[0][2] if col_bounds else gi_h
            gi.parent = None
            gi.location = (-frame_gap_x - gi_w, -max(0.0, (first_h - gi_h) * 0.25))
        if go is not None:
            go_w, go_h = sizes[go]
            last_h = col_bounds[-1][2] if col_bounds else go_h
            go.parent = None
            go.location = (total_w + frame_gap_x, -max(0.0, (last_h - go_h) * 0.25))


def _vlerp(t, a, b, factor):
    return t.vmath('MULTIPLY_ADD', t.vmath('SUBTRACT', b, a), factor, a)


def _new_group(name, inputs, outputs):
    node_tree = bpy.data.node_groups.get(name)
    if node_tree is None:
        node_tree = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    node_tree.nodes.clear()
    node_tree.interface.clear()
    for socket_name, socket_type, *default in inputs:
        socket = node_tree.interface.new_socket(socket_name, in_out='INPUT', socket_type='NodeSocket' + socket_type)
        if default:
            socket.default_value = default[0]
    for socket_name, socket_type in outputs:
        node_tree.interface.new_socket(socket_name, in_out='OUTPUT', socket_type='NodeSocket' + socket_type)
    tree = _Tree(node_tree)
    return tree, tree.node('NodeGroupInput').outputs, tree.node('NodeGroupOutput').inputs


def _objects(t, ray, uv, below, below_prev=None):
    """Object map (module_contact) at box coordinates uv, the ray 'below' = -(its height) there. The map holds per floor
    texel the top (R) and bottom (G) of the objects inside the relief layer as heights (1 = floor surface) and where
    they are (B = 1). Returns gated
    signed distances (> 0: true; -1000 without a map): 'point' the ray is inside an object, 'top' inside an outline
    and below its top, 'swept' (with 'below_prev', the ray at the previous step) the step went through an object; and
    'present' (1 inside an outline)."""
    # Interpolation set by set_objects: Cubic for maps with a distance field (module_contact._distance_field), whose
    # outline then interpolates to a smooth line (Closest drew the texel staircase in close-ups). Not Linear: EEVEE picks
    # its mip level from the screen derivatives of the jittered march UV (pole 82 deg: IoU .87 -> .74); Cubic keeps .87
    node = t.named('ShaderNodeTexImage', {'Vector': uv}, extension='CLIP', interpolation='Closest')
    node.label = OBJECTS
    rgb = t.node('ShaderNodeSeparateColor', node.outputs['Color']).outputs
    gate = lambda x: t.math('MULTIPLY_ADD', x, ray['ObjGate'], ray['ObjOff'])  # noqa: E731
    edge = t.math('MULTIPLY_ADD', rgb['Blue'], 1000.0, -500.0)  # sharp, continuous outline at B = 0.5
    under_top = t.math('MINIMUM', t.math('ADD', rgb['Red'], below), edge)
    over_bottom = lambda b: t.math('MULTIPLY', t.math('ADD', rgb['Green'], b), -1.0)  # noqa: E731
    out = dict(point=gate(t.math('MINIMUM', under_top, over_bottom(below))), top=gate(under_top),
               present=t.math('MULTIPLY', t.math('GREATER_THAN', rgb['Blue'], 0.5), ray['ObjGate']))
    if below_prev is not None:
        out['swept'] = gate(t.math('MINIMUM', under_top, over_bottom(below_prev)))
    return out


def _obj_uv(t, ray, s):
    return t.vmath('MULTIPLY_ADD', ray['ObjVel'], s, ray['ObjUV'])


def _below(t, ray, s):
    """Ray depth minus 1 (= -ray height) at ray fraction s."""
    return t.math('MULTIPLY_ADD', t.math('MULTIPLY_ADD', ray['NB'], s, ray['A']), s, -1.0)


def _ray_f(t, ray, s, label='', interpolation='Linear'):
    """Signed distance (in depth units) of the ray below the height field at ray fraction s.
    Ray depth is r(s) = s * (A + NB * s) (quadratic : the surface bends away under the ray)."""
    node = t.named('ShaderNodeTexImage', {'Vector': t.vmath('MULTIPLY_ADD', ray['Vel'], s, ray['UV'])},
                   image=ray['height'], interpolation=interpolation)
    node.label = label
    f = t.math('ADD', node.outputs['Color'], _below(t, ray, s))
    for edge in ray.get('Edges', ()):  # sharp edges (build_group): under the neighbour faces' relief too
        f = t.math('MINIMUM', f, t.math('ADD', t.named('ShaderNodeTexImage', {'Vector': t.vmath(
            'MULTIPLY_ADD', edge['Vel'], s, edge['UV'])}, image=ray['height'], interpolation=interpolation).outputs['Color'],
            t.math('MULTIPLY_ADD', edge['Rate'], s, edge['Under'])))
    return f


def _secant(t, state):
    w = t.math('DIVIDE', state['FLo'], t.math('SUBTRACT', state['FLo'], state['FHi']), clamp=True)
    return t.lerp(state['SLo'], state['SHi'], w)


def _linear(t, ray, steps, count, jitter, init, per_pixel=False):
    """'count' march steps of 1 / 'steps' (ray fraction) from the bracket state 'init'. 'per_pixel': fractional
    'steps' (s at most 1), height sampled Closest: EEVEE picks Linear's mip level from the screen derivatives of the
    jittered march UV (a mip of about one step length: blurred relief at grazing views), Closest reads the full
    resolution, and is cheaper (cobble plane 82 deg: edge 0.28 -> 0.18 px, 5.75 -> 4.87 ms)"""
    state, zone = t.repeat(count, **init)
    state['Iteration'].node.label = 'Per-Pixel March (EEVEE)' if per_pixel else 'Linear March (Fixed)'
    # min(jitter, Found) = jitter (<= 0; Found in {0, 1}), tied to the loop state so Cycles compiles the unrolled
    # steps sequentially instead of holding every step's march UVs & edge reads on the SVM stack at once
    tied = jitter if per_pixel else t.math('MINIMUM', jitter, state['Found'])
    s = t.math('ADD', t.math('DIVIDE', t.math('ADD', state['Iteration'], 1.0), steps), tied)
    if per_pixel:
        s = t.math('MINIMUM', s, 1.0)
    if ray.get('Warp') is not None:  # extended sharp-edge march: denser steps near [0, t_base], linear when Warp = 0
        w = ray['Warp']
        s = t.math('MULTIPLY', s, t.math('MULTIPLY_ADD', w, s, t.math('SUBTRACT', 1.0, w)))
    f = _ray_f(t, ray, s, 'SPOM Per Pixel March' if per_pixel else 'SPOM March', 'Closest' if per_pixel else 'Linear')
    found = t.math('MAXIMUM', state['Found'], t.math('GREATER_THAN', f, 0.0))
    t.set(zone.inputs['Found'], found)
    t.set(zone.inputs['SLo'], t.lerp(s, state['SLo'], found))
    t.set(zone.inputs['FLo'], t.lerp(f, state['FLo'], found))
    t.set(zone.inputs['SHi'], t.lerp(s, state['SHi'], state['Found']))
    t.set(zone.inputs['FHi'], t.lerp(f, state['FHi'], state['Found']))
    return {k: zone.outputs[k] for k in ('Found', 'SLo', 'FLo', 'SHi', 'FHi')}


def _march(t, ray, steps, refines, jitter, per_pixel=None):
    """Linear march keeping the bracket (SLo, FLo) .. (SHi, FHi) around the first hit, then secant
    (regula falsi) refinement. 'per_pixel' = (steps, count, jitter, count of the first march): a second linear march
    after the first (each runs 0 times when the other one is used, see build_group). Returns the final state."""
    init = dict(Found=0.0, SLo=0.0, FLo=-1.0, SHi=0.0, FHi=0.0)
    state = _linear(t, ray, steps, steps if per_pixel is None else per_pixel[3], jitter, init)
    if per_pixel is not None:
        state = _linear(t, ray, *per_pixel[:3], state, per_pixel=True)

    state, zone = t.repeat(refines, **state)
    state['Iteration'].node.label = 'Secant Refine'
    s = _secant(t, state)
    f = _ray_f(t, ray, s, 'Height (Refine)')
    hit = t.math('GREATER_THAN', f, 0.0)
    t.set(zone.inputs['Found'], state['Found'])
    t.set(zone.inputs['SLo'], t.lerp(s, state['SLo'], hit))
    t.set(zone.inputs['FLo'], t.lerp(f, state['FLo'], hit))
    t.set(zone.inputs['SHi'], t.lerp(state['SHi'], s, hit))
    t.set(zone.inputs['FHi'], t.lerp(state['FHi'], f, hit))
    return zone.outputs


def _obj_linear(t, ray, steps, jitter, init, label, per_pixel=False):
    """One linear march pass of the object map (Iterations set by set_objects: 0 without a map)."""
    state, zone = t.repeat(0, **init)
    state['Iteration'].node.label = label
    # min(jitter, SIn) = jitter (<= 0; SIn >= 0), but tied to the loop state: Cycles unrolls the steps and compiles them
    # in sweeps over ready nodes, so values that depend only on the step index are computed for every step up front and
    # held on the SVM stack (Blender 5.3, object map: overflow from Steps 32 without the tie, from 64 with it)
    tied = t.math('MINIMUM', jitter, state['SIn'])
    s = t.math('ADD', t.math('DIVIDE', t.math('ADD', state['Iteration'], 1.0), steps), tied)
    if per_pixel:
        s = t.math('MINIMUM', s, 1.0)
    prev = t.math('SUBTRACT', s, t.math('DIVIDE', 1.0, steps))
    obj = _objects(t, ray, _obj_uv(t, ray, s), _below(t, ray, s), _below(t, ray, prev))
    for found, lo, hi, test in (('Found', 'SLo', 'SHi', obj['swept']), ('PFound', 'PLo', 'PHi', obj['point'])):
        t.set(zone.inputs[found], t.math('MAXIMUM', state[found], t.math('GREATER_THAN', test, 0.0)))
        t.set(zone.inputs[lo], t.lerp(prev, state[lo], state[found]))
        t.set(zone.inputs[hi], t.lerp(s, state[hi], state[found]))
    # First sample inside an outline (at any depth): shadow rays (see build_group)
    t.set(zone.inputs['In'], t.math('MAXIMUM', state['In'], obj['present']))
    t.set(zone.inputs['SIn'], t.lerp(state['SIn'], s, t.math('MULTIPLY', obj['present'], t.math('SUBTRACT', 1.0, state['In']))))
    return {k: zone.outputs[k] for k in init}


def _object_march(t, ray, steps, jitter, per_pixel=None):
    """First object of the object map along the ray (fixed count in Cycles; adaptive per-pixel & box-culled in EEVEE
    when Step Texels > 0 so thin planks / walls at grazing angles are not stepped over). Two candidates, each refined by
    bisection: A, the first step that went through an object, bisected on 'inside an outline and below its top' then
    kept if the ray is inside the object there; B, the first sample inside an object, bisected on 'inside'. A first,
    else B. Iterations are set by set_objects (0 without a map). Returns (hit 0/1, ray fraction, ray fraction where it
    first is inside an outline (2: never))."""
    init = dict(Found=0.0, SLo=0.0, SHi=0.0, PFound=0.0, PLo=0.0, PHi=0.0, In=0.0, SIn=2.0)
    state = _obj_linear(t, ray, steps, jitter, init, OBJECTS + ' March', per_pixel=False)
    step_inv = t.math('DIVIDE', 1.0, steps)
    if per_pixel is not None:
        n_px, jitter_px, use_px = per_pixel
        state = _obj_linear(t, ray, n_px, jitter_px, state, OBJECTS + ' Per Pixel March', per_pixel=True)
        step_inv = t.lerp(step_inv, t.math('DIVIDE', 1.0, n_px), use_px)
    s_in = state['SIn']

    keys = ('Found', 'SLo', 'SHi', 'PFound', 'PLo', 'PHi')
    # The outline entry is bisected too (ILo .. IHi): the first sample inside is up to a step late, and a light ray that
    # skims a stone top and enters the outline right behind it then counts the stone as first: the floor shadowed the
    # objects' sunk part in a jittered band along the stones (dark spiky fringe on a box face, 2026-12-03)
    state, zone = t.repeat(0, **{k: state[k] for k in keys}, IHi=s_in,
                           ILo=t.math('SUBTRACT', s_in, step_inv))
    state['Iteration'].node.label = OBJECTS + ' Refine'
    for k in ('Found', 'PFound'):
        t.set(zone.inputs[k], state[k])
    for lo, hi, test in (('SLo', 'SHi', 'top'), ('PLo', 'PHi', 'point'), ('ILo', 'IHi', 'present')):
        s = t.math('MULTIPLY', t.math('ADD', state[lo], state[hi]), 0.5)
        up = t.math('GREATER_THAN', _objects(t, ray, _obj_uv(t, ray, s), _below(t, ray, s))[test], 0.0)
        t.set(zone.inputs[lo], t.lerp(s, state[lo], up))
        t.set(zone.inputs[hi], t.lerp(state[hi], s, up))

    s = zone.outputs['SHi']
    point = _objects(t, ray, _obj_uv(t, ray, s), _below(t, ray, s))['point']
    hit_a = t.math('MULTIPLY', zone.outputs['Found'], t.math('GREATER_THAN', point, 0.0))
    hit = t.math('MAXIMUM', hit_a, zone.outputs['PFound'])
    return hit, t.lerp(zone.outputs['PHi'], s, hit_a), zone.outputs['IHi']


def _is_eevee(t):
    """1 in EEVEE, 0 in Cycles: Cycles unrolls Repeat zones and runs one with a count that is not a constant 0 times
    (Blender 5.0 - 5.3), EEVEE loops per pixel. Constant in Cycles, so counts computed from it stay constant there."""
    count = t.node('ShaderNodeAttribute', attribute_type='OBJECT', attribute_name='spom_engine').outputs['Fac']
    state_ev, zone = t.repeat(t.math('MAXIMUM', count, 1.0), Eevee=0.0)
    state_ev['Iteration'].node.label = 'EEVEE Check'
    t.set(zone.inputs['Eevee'], 1.0)
    return zone.outputs['Eevee']


def build_group(name, color_img, images, shadow, relief_shadows=False, mapping_type='POINT'):
    """Builds (or rebuilds) the POM node group 'name'. 'images' holds Blender images for 'height',
    'normal' and optionally 'ao', 'roughness' & 'wall' (with 'base' & 'detail'). 'relief_shadows' : shadow
    rays reaching a back face run the march too, seen from the front (see generate)."""
    steps, refines, shadow_steps, step_texels = QUALITY_PRESETS['MEDIUM']
    inputs = [('Vector', 'Vector'), ('Depth', 'Float', 0.03), ('UV Scale', 'Vector', (1.0, 1.0, 1.0)),
              ('UV Rotation', 'Float', 0.0), ('Tile', 'Float', 0.0), ('Clip Margin', 'Float', 0.0),
              ('Steps', 'Int', steps), ('Refine Steps', 'Int', refines), ('Normal Strength', 'Float', 1.0),
              ('AO Strength', 'Float', 1.0), ('Dither', 'Float', 1.0), ('Wall Fix', 'Float', 1.0),
              ('Floor Cut', 'Float', 0.0), ('Step Texels', 'Float', step_texels), ('Max Steps', 'Int', MAX_STEPS)]
    if shadow:
        inputs += [('Shadow Steps', 'Int', shadow_steps), ('Shadow Strength', 'Float', 1.0),
                   ('Shadow Softness', 'Float', 0.2), ('Light Direction', 'Vector', (0.0, 0.0, 1.0))]
    outputs = [('Base Color', 'Color'), ('Roughness', 'Float'), ('Specular', 'Float'),
               ('Normal', 'Vector'), ('Alpha', 'Float'), ('Hit Position', 'Vector'),
               ('Cavity', 'Float')]
    t, i, o = _new_group(name, inputs, outputs)
    t.nt.interface.items_tree['UV Rotation'].subtype = 'ANGLE'
    floor_cut = t.nt.interface.items_tree['Floor Cut']
    floor_cut.min_value, floor_cut.max_value = 0.0, 1.0

    # Linear Jacobian of the upstream Mapping node (2D mesh UV delta <-> texture UV delta):
    # POINT/VECTOR: dt = R(+rot) * (scale * du); TEXTURE: dt = (1/scale) * (R(-rot) * du) with 1/scale in UV Scale.
    with t.section('1. Surface Frame & Curvature', col=0, row=0, color='setup'):
        neg_rot = t.math('MULTIPLY', i['UV Rotation'], -1.0)
        is_tex_map = mapping_type == 'TEXTURE'

        def map_vec(v):
            if is_tex_map:
                rot_v = t.named('ShaderNodeVectorRotate', {'Vector': v, 'Angle': neg_rot},
                                rotation_type='Z_AXIS').outputs['Vector']
                return t.vmath('MULTIPLY', rot_v, i['UV Scale'])
            return t.named('ShaderNodeVectorRotate', {'Vector': t.vmath('MULTIPLY', v, i['UV Scale']),
                                                      'Angle': i['UV Rotation']},
                           rotation_type='Z_AXIS').outputs['Vector']

        def unmap_vec(v):
            if is_tex_map:
                return t.named('ShaderNodeVectorRotate', {'Vector': t.vmath('DIVIDE', v, i['UV Scale']),
                                                          'Angle': i['UV Rotation']},
                               rotation_type='Z_AXIS').outputs['Vector']
            rot_v = t.named('ShaderNodeVectorRotate', {'Vector': v, 'Angle': neg_rot},
                            rotation_type='Z_AXIS').outputs['Vector']
            return t.vmath('DIVIDE', rot_v, i['UV Scale'])

        # World space frame : UV derivatives (baked) & shading normal
        geo = t.node('ShaderNodeNewGeometry').outputs
        view, normal, back = geo['Incoming'], geo['Normal'], geo['Backfacing']
        # Object map (module_contact) gate: object property 'spom_objects' of the floor, 1 with a map
        obj_gate = t.node('ShaderNodeAttribute', attribute_type='OBJECT', attribute_name='spom_objects').outputs['Fac']
        path = t.node('ShaderNodeLightPath').outputs
        is_shadow = path['Is Shadow Ray']
        # Back faces : incoming & normal flipped to the front, kept for shadow rays (they march the relief) with Relief
        # Shadows. With an object map, for every ray but camera rays: Cycles shadow and bounce rays from the objects' sunk
        # part hit the floor from below, and must meet the stones between them and the light / the scene above
        under = t.math('MULTIPLY', t.math('SUBTRACT', 1.0, path['Is Camera Ray']), obj_gate)
        flip = t.math('MAXIMUM', is_shadow, under) if relief_shadows else under
        sign = t.math('MULTIPLY_ADD', back if relief_shadows else t.math('MULTIPLY', back, flip), -2.0, 1.0)
        view, normal = t.scale(view, sign), t.scale(normal, sign)
        back = t.math('MULTIPLY', back, t.math('SUBTRACT', 1.0, flip))
        def attribute(attr_name):
            return t.node('ShaderNodeAttribute', attribute_name=attr_name).outputs['Vector']
        def to_world(vector):
            return t.named('ShaderNodeVectorTransform', {'Vector': vector}, vector_type='VECTOR',
                           convert_from='OBJECT', convert_to='WORLD').outputs['Vector']
        tu_obj, tv_obj = attribute('pom_dPdu'), attribute('pom_dPdv')
        tu, tv = to_world(tu_obj), to_world(tv_obj)
        tv_x_n = t.vmath('CROSS_PRODUCT', tv, normal)
        n_x_tu = t.vmath('CROSS_PRODUCT', normal, tu)
        tu_x_tv = t.vmath('CROSS_PRODUCT', tu, tv)
        inv_det = t.math('DIVIDE', 1.0, t.vmath('DOT_PRODUCT', tu, tv_x_n))

        def decompose(vector):
            """Coordinates of a world vector in the (dP/du, dP/dv, N) basis."""
            v = t.scale(vector, inv_det)
            return [t.vmath('DOT_PRODUCT', v, axis) for axis in (tv_x_n, n_x_tu, tu_x_tv)]

        # View ray going into the surface : UV velocity (a, b) & depth rate c per world unit
        a, b, c = decompose(t.scale(view, -1.0))
        c = t.math('MAXIMUM', t.math('MULTIPLY', c, -1.0), MIN_COS)
        vel = t.node('ShaderNodeCombineXYZ', a, b, 0.0).outputs[0]

        # Normal curvature along the ray (world units) : q = (a², ab, b²).(L, 2M, N) * object scale
        ab2 = t.node('ShaderNodeCombineXYZ', t.math('MULTIPLY', a, a), t.math('MULTIPLY', a, b),
                     t.math('MULTIPLY', b, b)).outputs[0]
        obj_scale = t.math('SQRT', t.math('DIVIDE', t.vmath('LENGTH', tu_x_tv),
                                          t.vmath('LENGTH', t.vmath('CROSS_PRODUCT', tu_obj, tv_obj))))
        q = t.math('MULTIPLY', t.vmath('DOT_PRODUCT', ab2, attribute('pom_II')), obj_scale)
        q = t.math('MAXIMUM', q, 0.0)  # concave / saddle directions : plain POM

        # Ray depth below the curved surface : d(t) = c t - q t² / 2. March until it reaches 'Depth',
        # or until it exits back through the top (convex surface, near silhouettes) -> discard
        depth = i['Depth']
        disc = t.math('MULTIPLY_ADD', t.math('MULTIPLY', q, depth), -2.0, t.math('MULTIPLY', c, c))
        reaches_bottom = t.math('GREATER_THAN', disc, 0.0)
        t_bottom = t.math('DIVIDE', t.math('MULTIPLY', depth, 2.0), t.math('ADD', c, t.math('SQRT', disc)))
        # Select with products, not a lerp : t_exit can be huge when q ~ 0 (inf - inf = NaN)
        t_exit = t.math('MINIMUM', t.math('DIVIDE', t.math('MULTIPLY', c, 2.0), q), 1e4)
        t_base = t.math('MULTIPLY_ADD', t_bottom, reaches_bottom,
                        t.math('MULTIPLY', t_exit, t.math('SUBTRACT', 1.0, reaches_bottom)))
        t_max = t_base
        mesh_uv = t.node('ShaderNodeTexCoord').outputs['UV']

    # Sharp edges (bake_edges): read neighbour planes & UV maps before computing march travel so rays entering inside
    # a neighbour's relief slab can march on until they leave that slab (bounded by the neighbour's UV extent, away-
    # facing exits and Depth / MIN_COS) instead of stopping at this face's depth and stretching a 1D band along the edge
    raw_edges = []
    if images.get('edges') is not None:
        with t.section('2. Sharp Edges', col=1, row=0, color='edges'):
            to_object = dict(convert_from='WORLD', convert_to='OBJECT')
            p_obj = t.named('ShaderNodeVectorTransform', {'Vector': geo['Position']}, vector_type='POINT', **to_object).outputs[0]
            dir_obj = t.named('ShaderNodeVectorTransform', {'Vector': t.scale(view, -1.0)},
                              vector_type='VECTOR', **to_object).outputs[0]
            rows = t.node('ShaderNodeAttribute', attribute_name='pom_edge').outputs
            t_cap = t.math('DIVIDE', depth, MIN_COS)
            t_curve_cap = t.lerp(1e4, t_exit, t.math('GREATER_THAN', q, 1e-6))
            t_need = t_base
            t_out_min = t_curve_cap
            for row in list(t.node('ShaderNodeSeparateXYZ', rows['Color']).outputs) + [rows['Alpha']]:
                whole = t.math('ROUND', row)
                valid = t.math('MULTIPLY', t.math('GREATER_THAN', whole, 0.5),  # (a blend of rows: none)
                               t.math('LESS_THAN', t.math('ABSOLUTE', t.math('SUBTRACT', row, whole)), 0.01))
                y = t.math('FLOOR', t.math('DIVIDE', t.math('ADD', whole, 0.5), EDGE_COLS))
                x = t.math('MULTIPLY_ADD', y, -EDGE_COLS, whole)
                plane, to_u, to_v, bnd = (t.named('ShaderNodeTexImage', {'Vector': t.node(
                    'ShaderNodeCombineXYZ', t.math('DIVIDE', t.math('MULTIPLY_ADD', x, float(EDGE_TEXELS), k + 0.5),
                                                   float(EDGE_COLS * EDGE_TEXELS)),
                    t.math('DIVIDE', t.math('ADD', y, 0.5), float(EDGE_ROWS)), 0.0).outputs[0]}, image=images['edges'],
                    interpolation='Closest', extension='EXTEND', label='Edge Table').outputs for k in range(EDGE_TEXELS))
                per_depth = t.math('DIVIDE', t.vmath('LENGTH', t.named(  # object units along its normal -> Depth units
                    'ShaderNodeVectorTransform', {'Vector': plane['Color']}, vector_type='VECTOR',
                    convert_from='OBJECT', convert_to='WORLD').outputs[0]), depth)
                under = t.math('MULTIPLY', t.math('ADD', t.vmath('DOT_PRODUCT', p_obj, plane['Color']), plane['Alpha']), per_depth)
                c_edge = t.math('MULTIPLY', t.vmath('DOT_PRODUCT', dir_obj, plane['Color']), per_depth)
                u_at = t.math('ADD', t.vmath('DOT_PRODUCT', p_obj, to_u['Color']), to_u['Alpha'])
                v_at = t.math('ADD', t.vmath('DOT_PRODUCT', p_obj, to_v['Color']), to_v['Alpha'])
                du = t.vmath('DOT_PRODUCT', dir_obj, to_u['Color'])
                dv = t.vmath('DOT_PRODUCT', dir_obj, to_v['Color'])
                there = t.node('ShaderNodeCombineXYZ', u_at, v_at, 0.0).outputs[0]
                vel_dir = t.node('ShaderNodeCombineXYZ', du, dv, 0.0).outputs[0]
                # Distance along the ray until (u, v) exits the neighbour's coplanar UV box (prevents phantom hits past thin walls)
                b_rgb = t.node('ShaderNodeSeparateXYZ', bnd['Color']).outputs
                u_dist = t.math('MAXIMUM', t.lerp(t.math('SUBTRACT', u_at, b_rgb[0]), t.math('SUBTRACT', b_rgb[2], u_at),
                                                  t.math('GREATER_THAN', du, 0.0)), 0.0)
                v_dist = t.math('MAXIMUM', t.lerp(t.math('SUBTRACT', v_at, b_rgb[1]), t.math('SUBTRACT', bnd['Alpha'], v_at),
                                                  t.math('GREATER_THAN', dv, 0.0)), 0.0)
                t_box = t.math('MINIMUM', t.math('DIVIDE', u_dist, t.math('MAXIMUM', t.math('ABSOLUTE', du), 1e-6)),
                               t.math('DIVIDE', v_dist, t.math('MAXIMUM', t.math('ABSOLUTE', dv), 1e-6)))
                # Its frame in world space (unit dP/du, dP/dv and normal), to shade what its relief shows
                to_world_kw = dict(convert_from='OBJECT', convert_to='WORLD')
                n_there = t.scale(plane['Color'], -1.0)
                along_u, along_v = t.vmath('CROSS_PRODUCT', to_v['Color'], n_there), t.vmath('CROSS_PRODUCT', n_there, to_u['Color'])
                frame = [t.vmath('NORMALIZE', t.named('ShaderNodeVectorTransform', {'Vector': vector}, vector_type=kind,
                                                    **to_world_kw).outputs[0])
                         for vector, kind in ((t.scale(along_u, t.vmath('DOT_PRODUCT', along_u, to_u['Color'])), 'VECTOR'),
                                              (t.scale(along_v, t.vmath('DOT_PRODUCT', along_v, to_v['Color'])), 'VECTOR'),
                                              (n_there, 'NORMAL'))]
                is_away = t.math('LESS_THAN', c_edge, 0.0)
                in_front = t.math('MULTIPLY', t.math('SUBTRACT', 1.0, is_away), t.math('LESS_THAN', under, 1.0))
                in_away = t.math('MULTIPLY', is_away, t.math('LESS_THAN', t.math('MULTIPLY_ADD', c_edge, t_base, under), 1.0))
                t_front = t.math('MINIMUM', t.math('DIVIDE', t.math('MAXIMUM', t.math('SUBTRACT', 1.002, under), 0.0),
                                                   t.math('MAXIMUM', c_edge, 1e-6)), t_cap)
                t_away_exit = t.math('DIVIDE', t.math('MAXIMUM', under, 0.0),
                                     t.math('MAXIMUM', t.math('MULTIPLY', c_edge, -1.0), 1e-6))
                t_away = t.math('MINIMUM', t_away_exit, t_cap)
                t_e = t.math('MULTIPLY', valid, t.math('MINIMUM', t_box, t.math(
                    'MULTIPLY_ADD', t_front, in_front, t.math('MULTIPLY', t_away, in_away))))
                t_need = t.math('MAXIMUM', t_need, t_e)
                t_out_min = t.math('MINIMUM', t_out_min, t.lerp(1e4, t_away_exit, t.math('MULTIPLY', valid, is_away)))
                raw_edges.append(dict(valid=valid, under=under, c_edge=c_edge, there=there, vel_dir=vel_dir,
                                      frame=frame, is_away=is_away,
                                      active=t.math('MULTIPLY', valid, t.math('MAXIMUM', in_front, in_away))))
            t_max = t.lerp(t_base, t.math('MAXIMUM', t_base, t.math('MINIMUM', t_need, t_out_min)), reaches_bottom)

    with t.section('3. Ray & Step Setup', col=2, row=0, color='ray'):
        # In ray fraction s = t / t_max, depth fraction r(s) = s (A + NB s)
        A = t.math('DIVIDE', t.math('MULTIPLY', c, t_max), depth)
        NB = t.math('DIVIDE', t.math('MULTIPLY', t.math('MULTIPLY', t_max, t_max), q),
                    t.math('MULTIPLY', depth, -2.0))
        vel_mesh = t.scale(vel, t_max)
        vel_tex = map_vec(vel_mesh)

        # Object map in mesh UV, box (origin, size) set by set_objects: uv -> (uv - origin) / size
        obj_map = t.node('ShaderNodeVectorMath', mesh_uv, operation='MULTIPLY_ADD')
        obj_map.name = OBJECTS + ' Map'
        obj_scale = t.node('ShaderNodeVectorMath', vel_mesh, operation='MULTIPLY')
        obj_scale.name = OBJECTS + ' Scale'
        # Per neighbour face, along the ray over s = 0 .. 1: texture coordinate (UV + Vel s) and depth minus 1 (Under + Rate s)
        edges = []
        for re in raw_edges:
            edges.append(dict(
                Frame=re['frame'],
                UV=t.vmath('ADD', map_vec(t.vmath('SUBTRACT', re['there'], mesh_uv)), i['Vector']),
                Vel=map_vec(t.scale(re['vel_dir'], t_max)),
                Under=t.math('SUBTRACT', t.lerp(10.0, re['under'], re['valid']), 1.0),
                Rate=t.math('MULTIPLY', t.math('MULTIPLY', re['c_edge'], t_max), re['valid']),
                Away=t.math('MULTIPLY', re['valid'], re['is_away']),
                Active=re['active'], Valid=re['valid']))
        warp = t.math('SUBTRACT', 1.0, t.math('DIVIDE', t_base, t_max, clamp=True)) if edges else None
        ray = dict(height=images['height'], UV=i['Vector'], Vel=vel_tex, A=A, NB=NB, ObjUV=obj_map.outputs['Vector'],
                   Edges=edges, Warp=warp,
                   ObjVel=obj_scale.outputs['Vector'], ObjGate=obj_gate,
                   ObjOff=t.math('MULTIPLY', t.math('SUBTRACT', obj_gate, 1.0), 1000.0))
        # Per pixel random start (changes every render sample) : turns step banding into noise
        noise = t.named('ShaderNodeTexWhiteNoise', {'Vector': t.scale(geo['Position'], 1e3)}, noise_dimensions='3D')
        dither = t.math('MULTIPLY', noise.outputs['Value'], i['Dither'])
        # Steps, at most CYCLES_MAX_STEPS in Cycles (constant there); the object march at most CYCLES_MAX_OBJECT_STEPS
        eevee = _is_eevee(t)
        cycles_max = lambda n: t.math('MULTIPLY_ADD', i['Steps'], eevee, t.math(  # noqa: E731
            'MULTIPLY', t.math('MINIMUM', i['Steps'], n), t.math('SUBTRACT', 1.0, eevee)))
        steps = cycles_max(CYCLES_MAX_EDGE_STEPS if edges else CYCLES_MAX_STEPS)
        jitter = t.math('DIVIDE', dither, t.math('MULTIPLY', steps, -1.0))
        obj_steps = cycles_max(CYCLES_MAX_OBJECT_STEPS)
        # Step Texels > 0, EEVEE: as many steps as the ray crosses texels of the height map / Step Texels (grazing rays
        # cross hundreds, near normal ones a few), between Steps and Max Steps. Cycles keeps Steps (constant count).
        # At least Steps, not 4: at 45 deg rays cross only 9-12 steps' worth of texels at Step Texels 16, too few on stone
        # wall (plane FLIP .0732 at 4, .0638 at 16 = Steps of the preset, ~+0.2 ms; nothing changes at 82 deg)
        per_pixel = t.math('MULTIPLY', eevee, t.math('GREATER_THAN', i['Step Texels'], 0.0))
        texels = t.vmath('LENGTH', t.vmath('MULTIPLY', vel_tex, (*images['height'].size, 0.0)))
        for edge in edges:  # edge rays travel mostly along the neighbour's UV: scale EEVEE's adaptive step count to match
            e_texels = t.math('MULTIPLY', t.vmath('LENGTH', t.vmath('MULTIPLY', edge['Vel'], (*images['height'].size, 0.0))),
                              edge['Active'])
            texels = t.math('MAXIMUM', texels, e_texels)
        n_px = t.math('MINIMUM', t.math('MAXIMUM', t.math('DIVIDE', texels, i['Step Texels']), i['Steps']), i['Max Steps'])
        # Object march counts: Cycles runs constant min(Steps, CYCLES_MAX_OBJECT_STEPS) in Zone 1 and skips Zone 2;
        # EEVEE (Step Texels > 0) skips Zone 1 and runs Zone 2 only on rays crossing the object box [0,1]^2, at >= 0.5
        # step per object-map texel (so thin planks / walls at grazing angles are not stepped over)
        obj_count_fixed = t.math('MULTIPLY', obj_steps, t.math('SUBTRACT', 1.0, per_pixel))
        obj_count_fixed.node.name = STEPS
        obj_texel_node = t.node('ShaderNodeVectorMath', ray['ObjVel'], (1.0, 1.0, 0.0), operation='MULTIPLY')
        obj_texel_node.name = OBJECTS_TEXELS
        obj_len = t.vmath('LENGTH', obj_texel_node.outputs['Vector'])
        obj_n_px = t.math('MINIMUM', t.math('MAXIMUM', t.math('MULTIPLY', obj_len, 0.5), i['Steps']), i['Max Steps'])
        uv0, uv1 = ray['ObjUV'], t.vmath('ADD', ray['ObjUV'], ray['ObjVel'])
        bmin = t.node('ShaderNodeSeparateXYZ', t.vmath('MINIMUM', uv0, uv1)).outputs
        bmax = t.node('ShaderNodeSeparateXYZ', t.vmath('MAXIMUM', uv0, uv1)).outputs
        ray_in_box = t.math('MULTIPLY',
                            t.math('MULTIPLY', t.math('GREATER_THAN', bmax[0], 0.0), t.math('LESS_THAN', bmin[0], 1.0)),
                            t.math('MULTIPLY', t.math('GREATER_THAN', bmax[1], 0.0), t.math('LESS_THAN', bmin[1], 1.0)))
        obj_count_px = t.math('MULTIPLY', t.math('MULTIPLY', t.math('CEIL', obj_n_px), per_pixel), ray_in_box)
        obj_count_px.node.name = STEPS_PX

    with t.section('4. Relief Ray March', col=3, row=0, color='march'):
        state = _march(t, ray, steps, i['Refine Steps'], jitter,
                       (n_px, t.math('MULTIPLY', t.math('CEIL', n_px), per_pixel),
                        t.math('DIVIDE', dither, t.math('MULTIPLY', n_px, -1.0)),
                        t.math('MULTIPLY', steps, t.math('SUBTRACT', 1.0, per_pixel))))
        found = state['Found']
        s = t.lerp(1.0, _secant(t, state), found)
        uv = t.vmath('MULTIPLY_ADD', vel_tex, s, i['Vector'])
        # Sharp edges: the hit is on the relief of the face the ray is the least under: a neighbour's -> its texture and
        # its frame (the shading normal, found in this face's frame, is turned into it below)
        least = t.math('ADD', t.tex(images['height'], uv, 'Height (Hit)'), _below(t, ray, s))
        frame_here = [t.vmath('NORMALIZE', tu), t.vmath('NORMALIZE', tv), t.vmath('NORMALIZE', normal)]
        frame_hit = frame_here
        hit_depth = t.math('MULTIPLY', s, t.math('MULTIPLY_ADD', NB, s, A))
        edge_fs = []
        for edge in ray['Edges']:
            uv_there = t.vmath('MULTIPLY_ADD', edge['Vel'], s, edge['UV'])
            d_there_m1 = t.math('MULTIPLY_ADD', edge['Rate'], s, edge['Under'])
            f_there = t.math('ADD', t.tex(images['height'], uv_there, 'Height (Edge)'), d_there_m1)
            edge_fs.append((f_there, edge))
            theirs = t.math('LESS_THAN', f_there, least)
            least = t.math('MINIMUM', least, f_there)
            uv = _vlerp(t, uv, uv_there, theirs)
            frame_hit = [_vlerp(t, a, b, theirs) for a, b in zip(frame_hit, edge['Frame'])]
            hit_depth = t.lerp(hit_depth, t.math('ADD', d_there_m1, 1.0, clamp=True), theirs)
        uv_mesh = t.vmath('MULTIPLY_ADD', vel_mesh, s, mesh_uv)
        # Marched world hit point on the carved relief surface (Position - view * s * t_max) for SPOM-on-SPOM contact blend
        t_hit = t.math('MULTIPLY', s, t_max)
        hit_pos = t.vmath('MULTIPLY_ADD', view, t.math('MULTIPLY', t_hit, -1.0), geo['Position'])
        t.set(o['Hit Position'], hit_pos)

    with t.section('5B. Alpha, Floor Cut & Cavity', col=4, row=1, color='alpha'):
        # Alpha : ray hit (or reached bottom), inside UV square (minus margin) unless tiling, front faces only.
        # Floor Cut : hits below that height are transparent (the geometry under the relief shows)
        centered = t.vmath('ABSOLUTE', t.vmath('SUBTRACT', uv_mesh, (0.5, 0.5, 0.0)))
        centered = t.node('ShaderNodeSeparateXYZ', centered).outputs
        inside = t.math('LESS_THAN', t.math('MAXIMUM', centered[0], centered[1]),
                        t.math('SUBTRACT', 0.5, i['Clip Margin']))
        alpha = t.math('MULTIPLY', t.math('MAXIMUM', found, reaches_bottom), t.lerp(inside, 1.0, i['Tile']))
        # Sharp edges: discard rays that never entered the solid and ended open outside any neighbour (away-facing exits,
        # or grazing front-facing neighbours that ran past the neighbour's UV box or t_cap)
        missed = t.math('SUBTRACT', 1.0, found)
        for f_there, edge in edge_fs:
            open_there = t.math('LESS_THAN', f_there, -1e-4)
            discard = t.math('MULTIPLY', open_there, t.math('MAXIMUM', t.math('MULTIPLY', missed, edge['Valid']), edge['Away']))
            alpha = t.math('MULTIPLY', alpha, t.math('SUBTRACT', 1.0, discard))
        hit_height = t.tex(images['height'], uv, 'Height (Floor Cut)')
        t.set(o['Cavity'], t.math('SUBTRACT', 1.0, hit_height, clamp=True))
        keep = t.math('SUBTRACT', 1.0, t.math('LESS_THAN', hit_height, i['Floor Cut']))
        alpha = t.math('MULTIPLY', t.math('MULTIPLY', alpha, keep), t.math('SUBTRACT', 1.0, back))

    with t.section('5A. Contact Object Map', col=3, row=1, color='contact'):
        # Object map: the ray met an object (high end of the final bracket inside one) -> transparent, the object's own
        # sunk surface behind the floor shows; to shadow rays too (light reaches it between the stones)
        obj_hit, s_obj, s_in = _object_march(
            t, ray, obj_steps, t.math('DIVIDE', dither, t.math('MULTIPLY', obj_steps, -1.0)),
            (obj_n_px, t.math('DIVIDE', dither, t.math('MULTIPLY', obj_n_px, -1.0)), per_pixel))

    with t.section('5B. Alpha, Floor Cut & Cavity', col=4, row=1, color='alpha'):
        # Planar open-sheet edge guard: prevents oblique rays entering outside a coplanar sheet's mesh from turning the
        # host floor transparent into empty sky (A = 1.0 on 3D hits & 3-ch maps, 0.5 inside planar sheet, 0.0 outside)
        obj_a0 = t.named('ShaderNodeTexImage', {'Vector': ray['ObjUV']}, extension='CLIP', interpolation='Closest')
        obj_a0.label = OBJECTS + ' Mask'
        obj_ah = t.named('ShaderNodeTexImage', {'Vector': _obj_uv(t, ray, s_obj)}, extension='CLIP', interpolation='Closest')
        obj_ah.label = OBJECTS + ' Mask'
        planar_ok = t.math('MAXIMUM', t.math('GREATER_THAN', obj_a0.outputs['Alpha'], 0.25),
                           t.math('GREATER_THAN', obj_ah.outputs['Alpha'], 0.75))
        obj_first = t.math('MULTIPLY', t.math('MULTIPLY', obj_hit, t.math('LESS_THAN', s_obj, s)), planar_ok)
        alpha = t.math('MULTIPLY', alpha, t.math('SUBTRACT', 1.0, obj_first))
        # Shadow rays: only the objects' sunk parts receive light through the floor (the floor shades itself at its surface
        # with its own march), so the floor lets a light ray through once it reaches an object's outline before the stones,
        # whatever its depth there: a thin 'ray meets the object' band would be lost in the shadow map's texels (EEVEE)
        clear = t.math('SUBTRACT', 1.0, t.math('LESS_THAN', s_in, s))
        # Guarded Hewn contacts: the neighbour's baked relief sits behind its flat mesh (where EEVEE shades its sunk
        # surface). If the shadow ray crossed behind that mesh (Mask Alpha = 0) before hitting a floor stone at s, let
        # light through so the floor does not cast a black band across the sunk relief.
        obj_as = t.named('ShaderNodeTexImage', {'Vector': _obj_uv(t, ray, s)}, extension='CLIP', interpolation='Closest')
        obj_as.label = OBJECTS + ' Mask'
        guard_val = t.node('ShaderNodeValue')
        guard_val.name = OBJECTS + ' Guard'
        guard_val.outputs[0].default_value = 0.0
        clear = t.math('MULTIPLY', clear, t.lerp(1.0, t.math('GREATER_THAN', obj_as.outputs['Alpha'], 0.25),
                                                 guard_val.outputs[0]))
        # Shadow rays (transparent shadows on): the relief casts (Relief Shadows) or the mesh does
        shadow_alpha = t.math('MULTIPLY', alpha, clear) if relief_shadows else clear
        t.set(o['Alpha'], t.lerp(alpha, shadow_alpha, is_shadow))

    with t.section('6. PBR Maps & Normal', col=4, row=0, color='pbr'):
        # Shading from the maps at the displaced UV
        occlusion = 1.0
        if 'ao' in images:
            occlusion = t.lerp(1.0, t.tex(images['ao'], uv, 'AO'), i['AO Strength'])
        t.set(o['Specular'], t.math('MULTIPLY', occlusion, 0.5))
        if 'roughness' in images:
            t.set(o['Roughness'], t.tex(images['roughness'], uv, 'Roughness'))
        # Rotate tangent-space normal XY by J^T (R(-rot) for POINT/VECTOR, R(+rot) for TEXTURE) and preserve negative
        # scale sign flips so lighting matches rotated/flipped textures in mesh tangent space (identity at rot=0, scale>0).
        n_raw = t.tex(images['normal'], uv, 'Normal')
        n_dec = t.vmath('MULTIPLY_ADD', n_raw, (2.0, 2.0, 2.0), (-1.0, -1.0, -1.0))
        sc_xyz = t.node('ShaderNodeSeparateXYZ', i['UV Scale']).outputs
        n_sign = t.node('ShaderNodeCombineXYZ',
                        t.math('MULTIPLY_ADD', t.math('LESS_THAN', sc_xyz[0], 0.0), -2.0, 1.0),
                        t.math('MULTIPLY_ADD', t.math('LESS_THAN', sc_xyz[1], 0.0), -2.0, 1.0), 1.0).outputs[0]
        if is_tex_map:
            n_rot = t.named('ShaderNodeVectorRotate', {'Vector': t.vmath('MULTIPLY', n_dec, n_sign),
                                                       'Angle': i['UV Rotation']},
                            rotation_type='Z_AXIS').outputs['Vector']
        else:
            n_rot = t.vmath('MULTIPLY', t.named('ShaderNodeVectorRotate', {'Vector': n_dec, 'Angle': neg_rot},
                                                rotation_type='Z_AXIS').outputs['Vector'], n_sign)
        n_enc = t.vmath('MULTIPLY_ADD', n_rot, (0.5, 0.5, 0.5), (0.5, 0.5, 0.5))
        shading_normal = t.named('ShaderNodeNormalMap', {'Strength': i['Normal Strength'],
                                                         'Color': n_enc}).outputs['Normal']
        color = t.tex(color_img, uv, 'Base Color')

    if 'wall' in images:
        with t.section('7. Wall Fix', col=5, row=0, color='wall'):
            # Steep walls cover a few photo texels, stretched into streaks. Fold the plateau over the
            # wall's top edge : the grain comes from the plateau, as far beyond the edge as the hit is
            # below it, the tone from the blurred photo at the hit (dark mortar stays dark)
            wall_tex = t.named('ShaderNodeTexImage', {'Vector': uv}, image=images['wall'],
                               interpolation='Closest' if ray['Edges'] else 'Linear', label='Wall Map').outputs['Color']
            wall = t.node('ShaderNodeSeparateXYZ', wall_tex).outputs
            to_edge = t.node('ShaderNodeCombineXYZ', t.math('MULTIPLY_ADD', wall[0], 2.0 * WALL_RANGE, -WALL_RANGE),
                             t.math('MULTIPLY_ADD', wall[1], 2.0 * WALL_RANGE, -WALL_RANGE), 0.0).outputs[0]
            length = t.vmath('LENGTH', to_edge)
            edge = t.math('MAXIMUM', t.math('SUBTRACT', length, 1.0), 0.0)  # pixels to the edge
            # One pixel uphill in texture space & in world space
            up_tex = t.vmath('DIVIDE', t.scale(to_edge, t.math('DIVIDE', 1.0, t.math('MAXIMUM', length, 1e-3))),
                             (*color_img.size, 1.0))
            up_mesh = t.node('ShaderNodeSeparateXYZ', unmap_vec(up_tex)).outputs
            up_world = t.vmath('MULTIPLY_ADD', tu, up_mesh[0], t.scale(tv, up_mesh[1]))
            texel = t.math('MAXIMUM', t.vmath('LENGTH', up_world), 1e-9)
            # Pixels below the plateau (map, not the ray depth: the march's error would ripple the fold)
            drop = t.math('DIVIDE', t.math('MULTIPLY', wall[2], depth), texel)
            # Live slope (follows the Depth input) : only steep walls, not the bumps of the tops
            slope = t.math('DIVIDE', drop, t.math('MAXIMUM', edge, 0.5))
            mask = t.math('MULTIPLY', t.named('ShaderNodeMapRange', {'Value': slope, 'From Min': WALL_SLOPES[0],
                                                                      'From Max': WALL_SLOPES[1]},
                                              interpolation_type='SMOOTHSTEP').outputs['Result'], i['Wall Fix'])
            fold = t.vmath('MULTIPLY_ADD', up_tex, t.math('ADD', edge, drop), uv)
            fixed = t.scale(t.tex(images['base'], uv, 'Wall Base'), t.math('MULTIPLY', t.tex(images['detail'], fold, 'Wall Detail'), 2.0))
            color = _vlerp(t, color, fixed, mask)
            # Height field normal (the photo's normal map is meaningless on walls), tilted at most
            # MAX_WALL_SLOPE : EEVEE shades near horizontal bent normals with black blotches
            tilt = t.math('MINIMUM', slope, MAX_WALL_SLOPE)
            wall_normal = t.vmath('NORMALIZE', t.vmath('MULTIPLY_ADD', up_world,
                                                       t.math('DIVIDE', tilt, t.math('MULTIPLY', texel, -1.0)), normal))
            shading_normal = t.vmath('NORMALIZE', _vlerp(t, shading_normal, wall_normal, mask))

    if shadow:
        with t.section('8. Self-Shadows', col=5, row=1, color='shadow'):
            # Soft self-shadow : march from the hit point towards the light up to the top surface
            light = t.vmath('NORMALIZE', i['Light Direction'])
            la, lb, lc = decompose(light)
            travel = t.math('DIVIDE', t.math('MULTIPLY', hit_depth, depth), t.math('MAXIMUM', lc, MIN_COS))
            light_mesh = t.scale(t.node('ShaderNodeCombineXYZ', la, lb, 0.0).outputs[0], travel)
            light_vel = map_vec(light_mesh)
            # Sample at fraction f of the way up, occlusion weighted by g = 1 - f (near occluders: harder). Objects in the
            # relief layer (object map) are not occluders here: their cast shadow (EEVEE / Cycles) already removes the
            # light, and this darkening scales the base colour, so it would remove the sky light too (black where true
            # displacement is dim; measured worse against it)
            state, zone = t.repeat(i['Shadow Steps'], Occ=0.0)
            state['Iteration'].node.label = 'Self-Shadow March'
            f = t.math('DIVIDE', t.math('ADD', state['Iteration'], 1.0), t.math('ADD', i['Shadow Steps'], 1.0))
            g = t.math('SUBTRACT', 1.0, f)
            h = t.tex(images['height'], t.vmath('MULTIPLY_ADD', light_vel, f, uv), 'Height (Shadow)')
            below = t.math('MULTIPLY_ADD', hit_depth, g, -1.0)
            occ = t.math('MULTIPLY', t.math('ADD', h, below), g)
            t.set(zone.inputs['Occ'], t.math('MAXIMUM', state['Occ'], occ))
            darkening = t.math('MULTIPLY', t.math('DIVIDE', zone.outputs['Occ'], i['Shadow Softness'], clamp=True),
                               i['Shadow Strength'])
            occlusion = t.math('MULTIPLY', occlusion, t.math('SUBTRACT', 1.0, darkening))

    with t.section('9. Final Shading & Output', col=6, row=0, color='output'):
        if ray['Edges']:
            shading_normal = t.vmath('NORMALIZE', t.vmath('ADD', t.vmath('ADD', *(
                t.scale(b, t.vmath('DOT_PRODUCT', shading_normal, a)) for a, b in zip(frame_here[:2], frame_hit[:2]))),
                t.scale(frame_hit[2], t.vmath('DOT_PRODUCT', shading_normal, frame_here[2]))))
            # Cycles turns BSDFs black when a rotated neighbour normal tilts behind this face's geometric normal; lift it
            # slightly into the front hemisphere in Cycles only (EEVEE shades seamlessly at 90 deg)
            push = t.math('MULTIPLY', t.math('MAXIMUM', t.math(
                'SUBTRACT', EDGE_CYCLES_NORMAL_PUSH, t.vmath('DOT_PRODUCT', shading_normal, normal)), 0.0),
                t.math('SUBTRACT', 1.0, eevee))
            shading_normal = t.vmath('NORMALIZE', t.vmath('MULTIPLY_ADD', normal, push, shading_normal))
        if relief_shadows and shadow:
            # EEVEE does not reject direct light when N_geom . L <= 0; carving the shadow-map rim with Relief Shadows
            # lets sun leak onto normal-mapped flanks past the terminator. Project N_shading into N . L <= 0 there
            # (EEVEE only; Cycles enforces the geometric hemisphere natively).
            geom_n = frame_hit[2] if ray['Edges'] else normal
            clip = t.math('MULTIPLY', t.math('MAXIMUM', t.vmath('DOT_PRODUCT', shading_normal, light), 0.0),
                          t.math('MULTIPLY', eevee, t.math('LESS_THAN', t.vmath('DOT_PRODUCT', geom_n, light), 0.0)))
            shading_normal = t.vmath('NORMALIZE', t.vmath('MULTIPLY_ADD', light, t.math('MULTIPLY', clip, -1.0),
                                                          shading_normal))
        t.set(o['Normal'], shading_normal)
        t.set(o['Base Color'], t.scale(color, occlusion))
    set_objects(t.nt, images.get('objects'))
    t.layout()
    return t.nt


def ensure_planar_guard(group):
    """Upgrades a 0.3.x / 0.4.0 Hewn node group in-place with the planar open-sheet edge mask (reads Alpha of
    SPOM Objects at s=0 and s=s_obj with Closest filtering so oblique rays entering outside a coplanar sheet never
    punch sky holes through the host floor)."""
    if group is None or group.library is not None:
        return False
    if any(n.label == OBJECTS + ' Mask' for n in group.nodes):
        return True
    obj_map = group.nodes.get(OBJECTS + ' Map')
    obj_scale = group.nodes.get(OBJECTS + ' Scale')
    ref_in = next((n for n in group.nodes if n.label == OBJECTS + ' Refine'), None)
    if obj_map is None or obj_scale is None or ref_in is None or not getattr(ref_in, 'paired_output', None):
        return False
    ref_out = ref_in.paired_output
    if 'PHi' not in ref_out.outputs:
        return False

    def _downstream(sock):
        out, todo, seen = [], list(sock.links), set()
        while todo:
            lk = todo.pop()
            n = lk.to_node
            if n.bl_idname == 'NodeReroute':
                if n.name not in seen:
                    seen.add(n.name)
                    todo.extend(n.outputs[0].links)
            else:
                out.append((n, lk.to_socket))
        return out

    s_obj_node = next((n for n, _ in _downstream(ref_out.outputs['PHi'])
                       if n.bl_idname == 'ShaderNodeMath' and n.operation == 'MULTIPLY_ADD'), None)
    if s_obj_node is None:
        return False
    lt_node = next((n for n, _ in _downstream(s_obj_node.outputs[0])
                    if n.bl_idname == 'ShaderNodeMath' and n.operation == 'LESS_THAN'), None)
    if lt_node is None:
        return False
    obj_first_node = next((n for n, _ in _downstream(lt_node.outputs[0])
                           if n.bl_idname == 'ShaderNodeMath' and n.operation == 'MULTIPLY'), None)
    if obj_first_node is None:
        return False
    out_links = list(obj_first_node.outputs[0].links)
    if not out_links:
        return False
    dst_sockets = [lk.to_socket for lk in out_links]
    for lk in out_links:
        group.links.remove(lk)

    t = _Tree(group)
    uv0 = obj_map.outputs['Vector']
    uv_hit = t.vmath('MULTIPLY_ADD', obj_scale.outputs['Vector'], s_obj_node.outputs[0], uv0)
    a0 = t.named('ShaderNodeTexImage', {'Vector': uv0}, extension='CLIP', interpolation='Closest')
    a0.label = OBJECTS + ' Mask'
    ah = t.named('ShaderNodeTexImage', {'Vector': uv_hit}, extension='CLIP', interpolation='Closest')
    ah.label = OBJECTS + ' Mask'
    planar_ok = t.math('MAXIMUM', t.math('GREATER_THAN', a0.outputs['Alpha'], 0.25),
                       t.math('GREATER_THAN', ah.outputs['Alpha'], 0.75))
    gated = t.math('MULTIPLY', obj_first_node.outputs[0], planar_ok)
    for dst in dst_sockets:
        group.links.new(gated, dst)
    group.update_tag()
    return True


def set_objects(group, image):
    """Object map of the group (module_contact), None: none. The image holds its UV box (origin, size)."""
    if image is not None and image.get('spom_planar'):
        ensure_planar_guard(group)
    box = tuple(image['spom_box']) if image is not None else (0.0, 0.0, 1.0, 1.0)
    # Solid objects step at >= 0.5 step/texel (catches thin planks & poles at grazing views); carved SPOM-on-SPOM
    # objects step at Steps so the floor does not over-detect 1 mm grazing overhangs that the object's own POM carves
    if image is not None and not image.get('spom_relief'):
        size = (float(image.size[0]), float(image.size[1]), 0.0)
    else:
        size = (0.0, 0.0, 0.0)
    guard_flag = 1.0 if image is not None and image.get('spom_shadow_guard') else 0.0
    for node in group.nodes:
        if node.label == OBJECTS:
            node.image = image
            # Cubic for maps with a distance field (see _objects), Closest for 0.2.x binary maps
            node.interpolation = 'Cubic' if image is None or image.get('spom_sdf') else 'Closest'
        elif node.label == OBJECTS + ' Mask':
            node.image = image
            node.interpolation = 'Closest'
            # Coplanar sheets: nothing outside the map. Guard of a Hewn contact (module_contact): as at the map's border
            node.extension = 'EXTEND' if image is not None and image.get('spom_guard') else 'CLIP'
        elif node.label == OBJECTS + ' Refine':
            node.inputs['Iterations'].default_value = OBJECT_REFINES if image is not None else 0
        elif node.label == OBJECTS + ' March':  # fixed count (Cycles: at most CYCLES_MAX_OBJECT_STEPS; EEVEE: 0 when per-pixel)
            clamped = group.nodes.get(STEPS)  # (groups before Step Texels: none)
            steps = clamped.outputs[0] if clamped else next(n for n in group.nodes if n.bl_idname == 'NodeGroupInput').outputs['Steps']
            if image is None:
                for link in list(node.inputs['Iterations'].links):
                    group.links.remove(link)
                node.inputs['Iterations'].default_value = 0
            elif not node.inputs['Iterations'].is_linked:
                group.links.new(steps, node.inputs['Iterations'])
        elif node.label == OBJECTS + ' Per Pixel March':  # adaptive & box-culled EEVEE object march (0 in Cycles)
            px = group.nodes.get(STEPS_PX)
            if image is None or px is None:
                for link in list(node.inputs['Iterations'].links):
                    group.links.remove(link)
                node.inputs['Iterations'].default_value = 0
            elif not node.inputs['Iterations'].is_linked:
                group.links.new(px.outputs[0], node.inputs['Iterations'])
        elif node.name == OBJECTS_TEXELS:
            node.inputs[1].default_value = size
        elif node.name == OBJECTS + ' Guard':
            node.outputs[0].default_value = guard_flag
        elif node.name.startswith(OBJECTS + ' Scale'):
            node.inputs[1].default_value = (1 / box[2], 1 / box[3], 0.0)
        elif node.name == OBJECTS + ' Map':
            node.inputs[1].default_value = (1 / box[2], 1 / box[3], 0.0)
            node.inputs[2].default_value = (-box[0] / box[2], -box[1] / box[3], 0.0)
    group.update_tag()


# ------------------------------------------------------------------------
#    Existing maps of the material
# ------------------------------------------------------------------------


def upstream(socket):
    """Output socket linked into 'socket' (through reroutes), or None."""
    while socket.is_linked:
        link = socket.links[0]
        if link.from_node.bl_idname != 'NodeReroute':
            return link.from_socket
        socket = link.from_node.inputs[0]
    return None


def _image(socket):
    """(image, channel) feeding 'socket' : an Image Texture (channel None) or one channel of it through a
    Separate Color node (channel 0..2), else None."""
    out = upstream(socket)
    if out is None:
        return None
    node, channel = out.node, None
    if node.bl_idname == 'ShaderNodeSeparateColor' and node.mode == 'RGB':
        channel = ('Red', 'Green', 'Blue').index(out.name)
        out = upstream(node.inputs['Color'])
        node = out.node if out else None
    if node is not None and node.bl_idname == 'ShaderNodeTexImage' and node.image is not None:
        return node.image, channel
    return None


def find_bsdf(color_node, pom=None):
    """Principled BSDF whose Base Color the colour node (through any nodes) or the POM group feeds, or None."""
    todo, seen = [color_node] + ([pom] if pom else []), set()
    while todo:
        for out in todo.pop().outputs:
            for link in out.links:
                node = link.to_node
                if node.bl_idname == 'ShaderNodeBsdfPrincipled' and link.to_socket.name == 'Base Color':
                    return node
                if node.name not in seen:
                    seen.add(node.name)
                    todo.append(node)
    return None


def find_node(node_tree):
    """The Hewn group node of a material's node tree (also under its 0.3.x name), or None."""
    return node_tree.nodes.get(NODE_NAME) or node_tree.nodes.get(OLD_NAME)


def rename_old(material):
    """0.3.x material: its group node 'Silhouette POM', the node's group 'Silhouette POM <material>', the UV node and
    the drivers take the Hewn names (else a re-run builds a second group). Returns True if renamed."""
    nt = material.node_tree
    pom = nt.nodes.get(OLD_NAME) if nt is not None and material.library is None else None
    if pom is None or pom.bl_idname != 'ShaderNodeGroup':
        return False
    pom.name = NODE_NAME
    if pom.label == OLD_NAME:
        pom.label = NODE_NAME
    group = pom.node_tree
    if group is not None and group.library is None and group.name.startswith(OLD_NAME):
        group.name = NODE_NAME + group.name[len(OLD_NAME):]
    uv = nt.nodes.get(OLD_NAME + ' UV')
    if uv is not None:
        uv.name = uv.label = NODE_NAME + ' UV'
    for fcurve in nt.animation_data.drivers if nt.animation_data else ():
        fcurve.data_path = fcurve.data_path.replace(f'nodes["{OLD_NAME}"]', f'nodes["{NODE_NAME}"]')
    return True


def ensure_hit_position(pom):
    """Ensures a Hewn group node exposes both 'Hit Position' and 'Cavity' output sockets (upgrades 0.3.x / 0.4.x
    groups in-place without rebuilding or dropping any existing external links). Returns True if 'Hit Position' is
    available."""
    if pom is None or pom.node_tree is None:
        return False
    need_pos = 'Hit Position' not in pom.outputs
    need_cav = 'Cavity' not in pom.outputs
    if not need_pos and not need_cav:
        return True
    ng = pom.node_tree
    if ng.library is not None:
        return 'Hit Position' in pom.outputs
    gi = next((n for n in ng.nodes if n.bl_idname == 'NodeGroupInput'), None)
    go = next((n for n in ng.nodes if n.bl_idname == 'NodeGroupOutput'), None)
    geo = next((n for n in ng.nodes if n.bl_idname == 'ShaderNodeNewGeometry'), None)
    if gi is None or go is None or geo is None or 'Vector' not in gi.outputs:
        return 'Hit Position' in pom.outputs

    def _downstream(sock):
        out, todo, seen = [], list(sock.links), set()
        while todo:
            lk = todo.pop()
            n = lk.to_node
            if n.bl_idname == 'NodeReroute':
                if n.name not in seen:
                    seen.add(n.name)
                    todo.extend(n.outputs[0].links)
            else:
                out.append((n, lk.to_socket))
        return out

    # Final shading hit uv = MULTIPLY_ADD(vel_tex, s, GroupInput.Vector) feeding shading maps (not march loop)
    cands = []
    for n, _ in _downstream(gi.outputs['Vector']):
        if n.bl_idname == 'ShaderNodeVectorMath' and n.operation == 'MULTIPLY_ADD':
            ds = _downstream(n.outputs['Vector'])
            if any(dn.label in ('SPOM March', 'SPOM Per Pixel March') for dn, _ in ds):
                continue
            cands.append((len(ds), n))
    if not cands:
        return 'Hit Position' in pom.outputs
    cands.sort(key=lambda x: x[0], reverse=True)
    uv_node = cands[0][1]
    t = _Tree(ng)
    changed = False

    if need_pos:
        # Flipped view vector = SCALE(geo.Incoming, sign) where Scale is linked (not constant -1.0 in decompose)
        view_sock = geo.outputs['Incoming']
        for n, _ in _downstream(geo.outputs['Incoming']):
            if n.bl_idname == 'ShaderNodeVectorMath' and n.operation == 'SCALE' and n.inputs['Scale'].is_linked:
                view_sock = n.outputs['Vector']
                break
        s_sock = upstream(uv_node.inputs[1])
        vel_tex_sock = upstream(uv_node.inputs[0])
        if s_sock is not None and vel_tex_sock is not None:
            vel_tex = vel_tex_sock.node
            if vel_tex.bl_idname == 'ShaderNodeVectorMath' and vel_tex.operation == 'MULTIPLY':
                a0, a1 = upstream(vel_tex.inputs[0]), upstream(vel_tex.inputs[1])
                vel_mesh_sock = a0 if (a0 is not None and a0.node != gi) else a1
                if (vel_mesh_sock is not None and vel_mesh_sock.node.bl_idname == 'ShaderNodeVectorMath'
                        and vel_mesh_sock.node.operation == 'SCALE'):
                    t_max_sock = upstream(vel_mesh_sock.node.inputs['Scale'])
                    if t_max_sock is not None:
                        ng.interface.new_socket('Hit Position', in_out='OUTPUT', socket_type='NodeSocketVector')
                        t_hit = t.math('MULTIPLY', s_sock, t_max_sock)
                        hit_pos = t.vmath('MULTIPLY_ADD', view_sock, t.math('MULTIPLY', t_hit, -1.0), geo.outputs['Position'])
                        t.set(go.inputs['Hit Position'], hit_pos)
                        changed = True

    if need_cav:
        # Height sample at final shading uv -> Cavity = clamp(1 - hit_height, 0, 1)
        h_node = next((dn for dn, _ in _downstream(uv_node.outputs['Vector'])
                       if dn.bl_idname == 'ShaderNodeTexImage' and dn.image is not None
                       and dn.image.name.endswith('_pom_height')), None)
        if h_node is not None:
            ng.interface.new_socket('Cavity', in_out='OUTPUT', socket_type='NodeSocketFloat')
            t.set(go.inputs['Cavity'], t.math('SUBTRACT', 1.0, h_node.outputs['Color'], clamp=True))
            changed = True

    if changed:
        ng.update_tag()
    return 'Hit Position' in pom.outputs


def _is_blend_group_node(node):
    """True if 'node' is a Hewn Contact Blend group node spliced before Principled BSDF."""
    if node is None or node.bl_idname != 'ShaderNodeGroup':
        return False
    if node.name == 'Hewn Contact Blend' or node.name.startswith('Hewn Contact Blend ('):
        return True
    return node.node_tree is not None and node.node_tree.name.startswith(('Hewn Contact Blend ', 'Hewn Floor Blend '))


def _unwrap_blend(socket, channel):
    """Steps upstream past any Hewn Contact Blend chain on 'channel' so find_maps inspects the original source."""
    out = upstream(socket)
    seen = set()
    while out is not None and _is_blend_group_node(out.node) and out.node.name not in seen:
        seen.add(out.node.name)
        if channel not in out.node.inputs:
            break
        out = upstream(out.node.inputs[channel])
    return out


def find_maps(material, color_node):
    """Existing maps around the colour image node : ({role: (image, channel)}, displacement node, notes) for the
    roles 'height', 'normal', 'roughness' & 'ao' (channel None = whole image, else 0..2 of a packed map). Looked
    for in : the Principled BSDF's inputs and a Displacement node, the record of a previous run (the BSDF's inputs
    then come from the group), files next to the colour image named like it (loaded as Non-Color)."""
    nt = material.node_tree
    pom = find_node(nt)
    found, notes = {}, []

    def add(role, source, how):
        if source is not None and role not in found:
            found[role] = source
            notes.append(f'{role} = {source[0].name}{"" if source[1] is None else " " + "RGB"[source[1]]} ({how})')

    disp = None
    for node in nt.nodes:
        if node.bl_idname == 'ShaderNodeDisplacement' and _image(node.inputs['Height']):
            if disp is None or node.outputs['Displacement'].is_linked:
                disp = node
    if disp is not None:
        add('height', _image(disp.inputs['Height']), 'Displacement node')

    bsdf = find_bsdf(color_node, pom)
    if bsdf is not None:
        r_src = _unwrap_blend(bsdf.inputs['Roughness'], 'Roughness')
        if r_src is not None:
            r_img = _image(bsdf.inputs['Roughness'])
            if r_img is None:
                if r_src.node.bl_idname == 'ShaderNodeTexImage' and r_src.node.image is not None:
                    r_img = (r_src.node.image, None)
                elif r_src.node.bl_idname == 'ShaderNodeSeparateColor':
                    img_sock = upstream(r_src.node.inputs['Color'])
                    if img_sock is not None and img_sock.node.bl_idname == 'ShaderNodeTexImage' and img_sock.node.image is not None:
                        r_img = (img_sock.node.image, ['Red', 'Green', 'Blue'].index(r_src.name))
            add('roughness', r_img, 'linked')
        if 'roughness' not in found and r_src is not None and r_src.node != pom:
            notes.append(f'roughness : linked through {r_src.node.name}, left as it is (not parallax shifted)')
        out = _unwrap_blend(bsdf.inputs['Normal'], 'Normal')
        while out is not None and out.node.bl_idname == 'ShaderNodeBump':
            add('height', _image(out.node.inputs['Height']), 'Bump node')
            out = upstream(out.node.inputs['Normal'])
        if out is not None and out.node.bl_idname == 'ShaderNodeNormalMap':
            add('normal', _image(out.node.inputs['Color']), 'linked')
        # Base colour chain : AO multiplied in is used, other nodes are bypassed (Contact Blend nodes preserved)
        todo, seen = [_unwrap_blend(bsdf.inputs['Base Color'], 'Base Color')], set()
        while todo:
            out = todo.pop()
            if out is None or out.node in (color_node, pom) or out.node.name in seen:
                continue
            seen.add(out.node.name)
            node = out.node
            if _is_blend_group_node(node):
                if 'Base Color' in node.inputs and node.inputs['Base Color'].is_linked:
                    todo.append(upstream(node.inputs['Base Color']))
                continue
            multiply = node.bl_idname == 'ShaderNodeMix' and node.blend_type == 'MULTIPLY'
            for socket in node.inputs:
                image = _image(socket) if multiply else None
                if image is not None and image[0] != color_node.image:
                    add('ao', image, f'multiplied by {node.name}')
                elif socket.is_linked:
                    todo.append(upstream(socket))
            if not multiply:
                notes.append(f'base color : {node.name} bypassed')
    # ARM / ORM packed map : AO in red
    rough = found.get('roughness')
    if rough is not None and rough[1] == 1 and module_pbr_maps.map_role(rough[0].filepath or rough[0].name)[0] == 'arm':
        add('ao', (rough[0], 0), 'red of the ARM map')

    if pom is not None:
        for role, record in pom.get('spom_maps', {}).items():
            image = bpy.data.images.get(record['image'])
            if image is not None:
                add(role, (image, None if record['channel'] < 0 else record['channel']), 'as in the last run')

    path = bpy.path.abspath(color_node.image.filepath) if color_node.image.source == 'FILE' else ''
    if os.path.isfile(path):
        folder = os.path.dirname(path)
        siblings = module_pbr_maps.sibling_maps(os.path.basename(path), os.listdir(folder))
        for role, (name, _) in sorted(siblings.items(), key=lambda item: item[0] == 'arm'):  # own files first
            for role, channel in ((('ao', 0), ('roughness', 1)) if role == 'arm' else ((role, None),)):
                if role not in found:
                    image = bpy.data.images.load(os.path.join(folder, name), check_existing=True)
                    image.colorspace_settings.name = 'Non-Color'
                    add(role, (image, channel), 'file name')
    return found, disp, notes


def read_image(image, channel=None, shape=None):
    """Data values of 'image' (top row first, float32) : H,W of 'channel' or C,H,W RGB if None, whatever its colour
    space (read from a Non-Color copy if needed), resized to 'shape' (H,W) if given."""
    img = image
    if image.colorspace_settings.name != 'Non-Color' or (shape is not None and tuple(image.size)[::-1] != tuple(shape)):
        img = image.copy()
        img.colorspace_settings.name = 'Non-Color'
        if shape is not None:
            img.scale(shape[1], shape[0])
    width, height, channels = img.size[0], img.size[1], img.channels
    pixels = np.empty(width * height * channels, np.float32)
    img.pixels.foreach_get(pixels)
    if img is not image:
        bpy.data.images.remove(img)
    pixels = pixels.reshape(height, width, channels)[::-1]
    if channel is not None:
        return pixels[..., min(channel, channels - 1)].copy()
    return np.ascontiguousarray(np.moveaxis(pixels[..., [0, min(1, channels - 1), min(2, channels - 1)]], -1, 0))


# ------------------------------------------------------------------------
#    Material setup
# ------------------------------------------------------------------------


def _set_light_drivers(node, light, obj):
    """Light Direction (world, towards the light) follows the light object."""
    socket = node.inputs['Light Direction']
    for k in range(3):
        driver = socket.driver_add('default_value', k).driver
        driver.type = 'SCRIPTED'
        if light.data.type == 'SUN':
            # Sun shines along its local -Z : direction to the light is its world Z axis
            var = driver.variables.new()
            var.name, var.type = 'z', 'SINGLE_PROP'
            var.targets[0].id = light
            var.targets[0].data_path = f'matrix_world[2][{k}]'  # RNA matrices are column major
            driver.expression = 'z'
        else:
            # Positional lights : direction from the object origin (approximation)
            for var_name, target in (('light', light), ('obj', obj)):
                var = driver.variables.new()
                var.name, var.type = var_name, 'TRANSFORMS'
                var.targets[0].id = target
                var.targets[0].transform_type = 'LOC_' + 'XYZ'[k]
                var.targets[0].transform_space = 'WORLD_SPACE'
            driver.expression = 'light - obj'


def generate(obj, material, color_node, maps, depth=0.03, quality='MEDIUM', tile=False, light=None,
             relief_shadows=False):
    """Creates the map images, bakes 'obj' surface attributes and wires a POM node group between
    'color_node' and the Principled BSDF of 'material'. 'maps' : dict of numpy arrays (C,H,W or H,W)
    with 'height' (1 = top surface) & 'normal', optionally 'ao', 'roughness', 'wall', 'base' & 'detail'.
    'relief_shadows' : the relief casts the shadows (marched along the light) instead of the mesh."""
    node_tree = material.node_tree
    nodes, links = node_tree.nodes, node_tree.links
    rename_old(material)  # (a material appended from a 0.3.x file: load_post did not see it)
    pom = nodes.get(NODE_NAME)
    tweaked = {s.name: s.default_value[:] if s.type == 'VECTOR' else s.default_value
               for s in pom.inputs if hasattr(s, 'default_value')} if pom else {}

    # Principled BSDF the color image was connected to (or the one already wired), else new one.
    # Looked up first : rebuilding the group below drops the links of its outputs.
    # Also record any Contact Blend chain currently feeding 'bsdf' so re-running Generate preserves it cleanly.
    bsdf = find_bsdf(color_node, pom)
    blend_chain = []
    if bsdf is not None:
        cur = upstream(bsdf.inputs['Base Color'])
        seen_b = set()
        while cur is not None and _is_blend_group_node(cur.node) and cur.node.name not in seen_b:
            seen_b.add(cur.node.name)
            blend_chain.append(cur.node)
            cur = upstream(cur.node.inputs['Base Color']) if 'Base Color' in cur.node.inputs else None
        blend_chain.reverse()  # head (closest to Hewn) -> tail (closest to BSDF)

    # Images per material (as the group) : two materials using the same photo keep their own maps.
    # Blender images in 'maps' (the user's own maps) are used as they are
    images = {key: maps[key] if isinstance(maps[key], bpy.types.Image) else
              new_image(f'{material.name}_pom_{key}', maps[key], is_float=(key == 'height'))
              for key in ('height', 'normal', 'ao', 'roughness', 'wall', 'base', 'detail') if key in maps}
    if 'base' in images:
        images['base'].colorspace_settings.name = color_node.image.colorspace_settings.name
    objects = bpy.data.images.get(f'{material.name}_pom_objects')  # object map (module_contact) kept on re-run
    if objects is not None:
        images['objects'] = objects
    bake_surface_attributes(obj.data)
    edges = bake_edges(material)
    if edges is not None:
        images['edges'] = edges
    source = upstream(color_node.inputs['Vector'])
    map_node = source.node if source is not None and source.node.bl_idname == 'ShaderNodeMapping' else None
    mapping_type = map_node.vector_type if map_node is not None else 'POINT'
    # One group per material : rebuilding a group drops the output links of all its users
    group = build_group(f'{NODE_NAME} {material.name}', color_node.image, images, shadow=light is not None,
                        relief_shadows=relief_shadows, mapping_type=mapping_type)

    if node_tree.animation_data is not None:
        for fcurve in list(node_tree.animation_data.drivers):
            if fcurve.data_path.startswith(f'nodes["{NODE_NAME}"]'):
                node_tree.animation_data.drivers.remove(fcurve)
    if pom is None:
        pom = nodes.new('ShaderNodeGroup')
        pom.name = pom.label = NODE_NAME
        pom.location = (color_node.location[0] + color_node.width * 1.3, color_node.location[1])
        pom.width = 220
    pom.node_tree = group
    # Re-run keeps the inputs the user tweaked (rebuilt sockets would otherwise read 0)
    for item in group.interface.items_tree:
        if item.in_out == 'INPUT' and hasattr(item, 'default_value'):
            pom.inputs[item.name].default_value = tweaked.get(item.name, item.default_value)
    pom.inputs['Depth'].default_value = depth
    for name, value in zip(('Steps', 'Refine Steps', 'Shadow Steps', 'Step Texels'), QUALITY_PRESETS[quality]):
        if name in pom.inputs:
            pom.inputs[name].default_value = value
    pom.inputs['Tile'].default_value = float(tile)

    # Same texture coordinates as the color image (e.g. from a Mapping node, whose scale and Z rotation are used)
    for sock_name in ('UV Scale', 'UV Rotation'):
        for lk in list(pom.inputs[sock_name].links):
            links.remove(lk)
    pom.inputs['UV Scale'].default_value = (1.0, 1.0, 1.0)
    pom.inputs['UV Rotation'].default_value = 0.0
    used_helpers = set()
    if map_node is not None:
        scale_in = map_node.inputs['Scale']
        if scale_in.is_linked:
            if mapping_type == 'TEXTURE':
                inv_name = NODE_NAME + ' UV Scale Inv'
                inv_node = nodes.get(inv_name) or nodes.new('ShaderNodeVectorMath')
                inv_node.name = inv_node.label = inv_name
                inv_node.operation = 'DIVIDE'
                inv_node.inputs[0].default_value = (1.0, 1.0, 1.0)
                inv_node.location = (pom.location[0] - 180, pom.location[1] - 120)
                links.new(upstream(scale_in), inv_node.inputs[1])
                links.new(inv_node.outputs['Vector'], pom.inputs['UV Scale'])
                used_helpers.add(inv_name)
            else:
                links.new(upstream(scale_in), pom.inputs['UV Scale'])
        else:
            pom.inputs['UV Scale'].default_value = _effective_scale(scale_in.default_value, mapping_type)
        rot_in = map_node.inputs['Rotation']
        if rot_in.is_linked:
            src_r = upstream(rot_in)
            if src_r.node.bl_idname == 'ShaderNodeCombineXYZ':
                z_in = src_r.node.inputs['Z']
                if z_in.is_linked:
                    links.new(upstream(z_in), pom.inputs['UV Rotation'])
                else:
                    pom.inputs['UV Rotation'].default_value = z_in.default_value
            else:
                rot_name = NODE_NAME + ' UV Rot'
                rot_node = nodes.get(rot_name) or nodes.new('ShaderNodeSeparateXYZ')
                rot_node.name = rot_node.label = rot_name
                rot_node.location = (pom.location[0] - 180, pom.location[1] - 240)
                links.new(src_r, rot_node.inputs['Vector'])
                links.new(rot_node.outputs['Z'], pom.inputs['UV Rotation'])
                used_helpers.add(rot_name)
        else:
            pom.inputs['UV Rotation'].default_value = rot_in.default_value[2]
    elif source is None:
        uv_node = nodes.get(NODE_NAME + ' UV') or nodes.new('ShaderNodeTexCoord')
        uv_node.name = uv_node.label = NODE_NAME + ' UV'
        uv_node.location = (color_node.location[0] - 200, color_node.location[1])
        source = uv_node.outputs['UV']
    for helper_name in (NODE_NAME + ' UV Scale Inv', NODE_NAME + ' UV Rot'):
        if helper_name not in used_helpers and helper_name in nodes:
            nodes.remove(nodes[helper_name])
    pom['spom_mapping_type'] = mapping_type
    links.new(source, pom.inputs['Vector'])

    if bsdf is None:
        bsdf = nodes.new('ShaderNodeBsdfPrincipled')
        bsdf.location = (pom.location[0] + 300, pom.location[1])
        output = next((n for n in nodes if n.bl_idname == 'ShaderNodeOutputMaterial'), None)
        if output is None:
            output = nodes.new('ShaderNodeOutputMaterial')
            output.location = (bsdf.location[0] + 300, bsdf.location[1])
        links.new(bsdf.outputs['BSDF'], output.inputs['Surface'])
    links.new(pom.outputs['Alpha'], bsdf.inputs['Alpha'])
    if blend_chain:
        # Preserve spliced Contact Blend chain: feed head of chain and wire Hit Position / Cavity / Base Normal to all
        head = blend_chain[0]
        head_wiring = [('Base Color', 'Base Color'), ('Specular', 'Specular'), ('Normal', 'Normal')]
        if 'roughness' in images:
            head_wiring.append(('Roughness', 'Roughness'))
        for from_name, to_name in head_wiring:  # (a floor's own Hewn Floor Blend carries Base Color only)
            target = next((b.inputs[to_name] for b in blend_chain if to_name in b.inputs), None)
            links.new(pom.outputs[from_name], target if target is not None else
                      bsdf.inputs['Specular IOR Level' if to_name == 'Specular' else to_name])
        for bnode in blend_chain:
            if 'Position' in bnode.inputs and 'Hit Position' in pom.outputs:
                links.new(pom.outputs['Hit Position'], bnode.inputs['Position'])
            if 'Cavity' in bnode.inputs and 'Cavity' in pom.outputs:
                links.new(pom.outputs['Cavity'], bnode.inputs['Cavity'])
            if 'Base Normal' in bnode.inputs:
                links.new(pom.outputs['Normal'], bnode.inputs['Base Normal'])
    else:
        wiring = [('Base Color', 'Base Color'), ('Specular', 'Specular IOR Level'), ('Normal', 'Normal')]
        if 'roughness' in images:
            wiring.append(('Roughness', 'Roughness'))
        for from_name, to_name in wiring:
            links.new(pom.outputs[from_name], bsdf.inputs[to_name])

    if light is not None:
        _set_light_drivers(pom, light, obj)

    # Binary alpha : dithered (no sorting) in EEVEE. Transparent shadows (EEVEE shadow maps and Cycles
    # shadow rays, 5.3) march the relief from the light : cast shadow outlines match true displacement, but
    # EEVEE then lights a pale fringe on the dark side near the terminator. Off : opaque mesh shadows (an object map
    # turns them on: light reaches the objects' sunk part between the stones, elsewhere the shadow alpha stays 1)
    material.surface_render_method = 'DITHERED'
    # Back faces are transparent to camera rays anyway (Alpha): culled, EEVEE no longer marches them in its depth
    # prepass (sphere frame -13 % at 16 steps). Shadows keep them (use_backface_culling_shadow untouched)
    material.use_backface_culling = True
    material.use_transparent_shadow = relief_shadows or objects is not None
    pom['spom_relief_shadows'] = relief_shadows
    if color_node.image is not None:
        pom['spom_color'] = color_node.image.name
    return pom
