"""Contact: objects sinking into a Hewn floor.

POM writes no depth: an object standing on the floor is sorted against the flat mesh, so it never sinks into the joints
and the stones in front never cover its base.

Object map (build_map): '<material>_pom_objects' holds, per texel of a box in the floor's UV space around the objects,
the top and bottom of the objects inside the relief layer (and where they are). The node group marches it along with
the relief (module_pom._object_march); where the ray meets an object before the stones, the floor turns transparent to
camera and shadow rays and the object's own sunk surface shows. Only floors with the object property 'spom_objects' use
it. Re-baked (0.05-0.15 s) when the objects move or the frame changes (__init__ handlers).

The Contact Patch of 0.2.x (a dense displaced mesh around the objects) was removed after 0.2.1: migrate() turns it
into an object map when such a file is opened.
"""
import math
import zlib

import bpy
import numpy as np
from mathutils import Euler, Vector
from mathutils.bvhtree import BVHTree

try:
    from . import module_pom
except ImportError:  # tests: the add-on folder is on sys.path
    import module_pom

def pom_material(floor):
    """The floor's Hewn material (the active one first), or None."""
    if floor is None or floor.type != 'MESH':
        return None
    for mat in [floor.active_material] + [slot.material for slot in floor.material_slots]:
        if mat is not None and mat.node_tree is not None and module_pom.find_node(mat.node_tree) is not None:
            return mat
    return None


def outranks(dims_i, dims_j, name_i='', name_j=''):
    """Of two touching Hewn objects, is i the floor-like one? Rotation-invariant intrinsic dimensions, so a rotated
    3D prop (e.g. Suzanne) cannot outrank a flat floor sheet via AABB bloat: a wide flat sheet beats a bulky 3D prop
    unless the prop's principal area is > 4x larger, else the larger principal 2D footprint area ext[0]*ext[1], then
    the sorted extents, tie-broken by name."""
    ext_i, ext_j = sorted(dims_i, reverse=True), sorted(dims_j, reverse=True)
    area_i, area_j = ext_i[0] * ext_i[1], ext_j[0] * ext_j[1]
    wide = lambda e: e[0] > 1e-6 and e[2] < 0.05 * e[0] and e[1] >= 0.35 * e[0]  # noqa: E731
    bulky = lambda e: e[0] > 1e-6 and e[2] >= 0.25 * e[0]  # noqa: E731
    if wide(ext_i) and bulky(ext_j) and area_j < 4.0 * area_i:
        return True
    if wide(ext_j) and bulky(ext_i) and area_i < 4.0 * area_j:
        return False
    if abs(area_i - area_j) > 1e-5 * max(area_i, area_j, 1.0):
        return area_i > area_j
    for a, b in zip(ext_i, ext_j):
        if abs(a - b) > 1e-5:
            return a > b
    return name_i > name_j


def _alive_key(owner, key):
    """Objects in the custom dict property 'key' of 'owner' still in a scene."""
    return [o for o in owner.get(key, {}).values() if o is not None and o.users_scene]


def _alive(owner):
    """Objects in the 'spom_contacts' property of 'owner' still in a scene (a deleted object lives on while this
    property points at it)."""
    return _alive_key(owner, 'spom_contacts')


def contacts(floor):
    """Contact objects of the floor's object map."""
    return _alive(floor) if floor.get('spom_objects') else []


def _bilinear(img, u, v, repeat):
    """Bilinear sample of a bottom-row-first H,W array at UV as Blender does (texel centres at (i + .5) / W); outside
    the image: wrapped ('repeat') or 0 (clip)."""
    h, w = img.shape
    x, y = u * w - 0.5, v * h - 0.5
    x0, y0 = np.floor(x).astype(np.int64), np.floor(y).astype(np.int64)
    fx, fy = x - x0, y - y0

    def at(yy, xx):
        if repeat:
            return img[yy % h, xx % w]
        inside = (xx >= 0) & (xx < w) & (yy >= 0) & (yy < h)
        return img[np.clip(yy, 0, h - 1), np.clip(xx, 0, w - 1)] * inside
    return (at(y0, x0) * (1 - fx) + at(y0, x0 + 1) * fx) * (1 - fy) + \
           (at(y0 + 1, x0) * (1 - fx) + at(y0 + 1, x0 + 1) * fx) * fy


class _Surface:
    """Loop triangles of the evaluated floor (local space) with the POM material: corner positions, normals, UVs and
    the baked POM attributes."""

    def __init__(self, floor, material, depsgraph=None):
        evaluated = floor.evaluated_get(depsgraph or bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            if any(name not in mesh.attributes for name in ('pom_dPdu', 'pom_dPdv', 'pom_II')):
                raise ValueError(f'{floor.name} has no Hewn attributes: run Generate on it first')
            tri, loop_vert, co, uv, nrm = module_pom._mesh_arrays(mesh)
            poly = np.empty(len(tri), np.int32)
            mesh.loop_triangles.foreach_get('polygon_index', poly)
            mat_index = np.empty(len(mesh.polygons), np.int32)
            mesh.polygons.foreach_get('material_index', mat_index)
            slots = [i for i, slot in enumerate(floor.material_slots) if slot.material == material]
            tri = tri[np.isin(mat_index[poly], slots)]
            attrs = []
            for name in ('pom_dPdu', 'pom_dPdv', 'pom_II'):
                a = np.empty(len(mesh.loops) * 3, np.float32)
                mesh.attributes[name].data.foreach_get('vector', a)
                attrs.append(a.reshape(-1, 3)[tri])
            self.uv_name = next(layer.name for layer in mesh.uv_layers if layer.active_render)
        finally:
            evaluated.to_mesh_clear()
        self.floor = floor
        self.P, self.N, self.UV = co[loop_vert[tri]], nrm[tri], uv[tri]
        self.attrs = np.concatenate(attrs, -1)
        self.matrix = np.array(evaluated.matrix_world)
        self.world = self.P @ self.matrix[:3, :3].T + self.matrix[:3, 3]

    def uv_box(self, lo, hi):
        """UV bounding box of the floor inside the world box lo..hi (the box corners projected on each triangle near
        it), and world length per UV unit there. None if the floor does not reach the box."""
        near = np.nonzero(np.all((self.world.min(1) <= hi) & (self.world.max(1) >= lo), 1))[0]
        corners = np.array([[(lo, hi)[(k >> a) & 1][a] for a in range(3)] for k in range(8)])
        boxes, area, uv_area = [], 0.0, 0.0
        for t in near:
            P, UV = self.world[t], self.UV[t].astype(np.float64)
            edges = np.stack([P[1] - P[0], P[2] - P[0]], 1)
            dUV = np.stack([UV[1] - UV[0], UV[2] - UV[0]])
            bary = np.linalg.lstsq(edges, (corners - P[0]).T, rcond=None)[0]
            uv = UV[0] + bary.T @ dUV
            box_lo, box_hi = np.maximum(uv.min(0), UV.min(0)), np.minimum(uv.max(0), UV.max(0))
            if (box_lo <= box_hi).all():
                boxes.append((box_lo, box_hi))
            area += np.linalg.norm(np.cross(edges[:, 0], edges[:, 1]))
            uv_area += abs(dUV[0, 0] * dUV[1, 1] - dUV[0, 1] * dUV[1, 0])
        if not boxes or uv_area <= 0:
            return None
        return np.min([b[0] for b in boxes], 0), np.max([b[1] for b in boxes], 0), math.sqrt(area / uv_area)

    def rasterize(self, origin, step, shape):
        """Triangle index (-1: none) and barycentrics of the grid points origin + (j, i) * step, as H,W arrays (row i
        along v)."""
        h, w = shape
        tri_id = np.full((h, w), -1, np.int64)
        bary = np.zeros((h, w, 3))
        lo, hi = (self.UV.min(1) - origin) / step, (self.UV.max(1) - origin) / step
        j0, i0 = np.maximum(np.ceil(lo - 1e-6), 0).astype(np.int64).T
        j1, i1 = np.minimum(np.floor(hi + 1e-6), (w - 1, h - 1)).astype(np.int64).T
        for t in np.nonzero((j0 <= j1) & (i0 <= i1))[0]:
            a, b, c = self.UV[t].astype(np.float64)
            det = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(det) < 1e-20:
                continue
            u = origin[0] + np.arange(j0[t], j1[t] + 1) * step[0] - a[0]
            v = origin[1] + np.arange(i0[t], i1[t] + 1)[:, None] * step[1] - a[1]
            l1 = (u * (c[1] - a[1]) - v * (c[0] - a[0])) / det
            l2 = ((b[0] - a[0]) * v - (b[1] - a[1]) * u) / det
            l0 = 1 - l1 - l2
            ids = tri_id[i0[t]:i1[t] + 1, j0[t]:j1[t] + 1]
            new = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6) & (ids < 0)
            ids[new] = t
            bary[i0[t]:i1[t] + 1, j0[t]:j1[t] + 1][new] = np.stack([l0, l1, l2], -1)[new]
        return tri_id, bary

    def at(self, values, tri_id, bary):
        """Per point interpolation of per corner 'values' (T,3,C) at (tri_id, bary) (tri_id >= 0)."""
        return np.einsum('nk,nkc->nc', bary, values[tri_id])


def _object_relief(obj):
    """Relief of a contact object with its own Hewn material (Depth > 0, height image found), else None."""
    material = pom_material(obj)
    if material is None:
        return None
    try:
        relief = Relief(material)
    except ValueError:  # no height image (ground-truth copies of a material...)
        return None
    return relief if relief.depth > 0 else None


def relief_key(obj):
    """What an object's own relief depends on (contact fingerprint), None without one."""
    relief = _object_relief(obj)
    return relief and (relief.material.name, relief.depth, relief.mapping, relief.mapping_type,
                       relief.pom.inputs['Tile'].default_value)


def _object_mesh(objects, depsgraph=None, relief=False):
    """World vertices (V,3), triangles (T,3) and the index in 'objects' of each triangle of the objects' evaluated
    meshes ('depsgraph': the view layer's, or the render's while an animation renders: the original objects are not
    moved then). 'relief': also, per triangle, corner UVs (T,3,2), world unit corner normals (T,3,3) and the index in a
    list of Relief (-1: none; objects with their own Hewn material), and that list."""
    depsgraph = depsgraph or bpy.context.evaluated_depsgraph_get()
    verts, tris, count, corner_uv, corner_n, rid, reliefs = [], [], 0, [], [], [], []
    for obj in objects:
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            co = np.empty(len(mesh.vertices) * 3, np.float32)
            mesh.vertices.foreach_get('co', co)
            matrix = np.array(evaluated.matrix_world)
            det_m = float(np.linalg.det(matrix[:3, :3]))
            co = co.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
            mesh.calc_loop_triangles()
            tri = np.empty(len(mesh.loop_triangles) * 3, np.int32)
            mesh.loop_triangles.foreach_get('vertices', tri)
            tri = tri.reshape(-1, 3)
            if det_m < 0:  # mirrored object scale: restore outward triangle winding
                tri = tri[:, [0, 2, 1]]
            own = _object_relief(obj) if relief else None
            if relief:
                n_tri = len(tri)
                uv, nrm, r = np.zeros((n_tri, 3, 2)), np.zeros((n_tri, 3, 3)), np.full(n_tri, -1)
                if own is not None and mesh.uv_layers:
                    tri_loops, _, _, loop_uv, loop_n = module_pom._mesh_arrays(mesh)
                    poly = np.empty(n_tri, np.int32)
                    mesh.loop_triangles.foreach_get('polygon_index', poly)
                    mat_index = np.empty(len(mesh.polygons), np.int32)
                    mesh.polygons.foreach_get('material_index', mat_index)
                    slots = [i for i, slot in enumerate(obj.material_slots) if slot.material == own.material]
                    uv = loop_uv[tri_loops].astype(np.float64)
                    nrm = loop_n[tri_loops] @ np.linalg.inv(matrix[:3, :3])
                    if det_m < 0:  # keep corners aligned with flipped tri (M^-T already keeps normals outward)
                        uv, nrm = uv[:, [0, 2, 1]], nrm[:, [0, 2, 1]]
                    nrm /= np.maximum(np.linalg.norm(nrm, axis=2, keepdims=True), 1e-12)
                    r = np.where(np.isin(mat_index[poly], slots), len(reliefs), -1)
                    reliefs.append(own)
                corner_uv.append(uv)
                corner_n.append(nrm)
                rid.append(r)
        finally:
            evaluated.to_mesh_clear()
        verts.append(co)
        tris.append(tri + count)
        count += len(co)
    owner = np.repeat(np.arange(len(tris)), [len(t) for t in tris])
    verts, tris = np.concatenate(verts), np.concatenate(tris)
    if not len(tris):
        raise ValueError('The selected objects have no faces')
    if relief:
        return verts, tris, owner, (np.concatenate(corner_uv), np.concatenate(corner_n), np.concatenate(rid), reliefs)
    return verts, tris, owner


def _objects_bvh(objects):
    """World BVH tree and bounding box of the objects' evaluated meshes."""
    verts, tris, _ = _object_mesh(objects)
    return BVHTree.FromPolygons(verts.tolist(), tris.tolist()), verts.min(0), verts.max(0)


def _mapping(pom):
    """Mapping node feeding the group's Vector (its height lookup), or None."""
    source = module_pom.upstream(pom.inputs['Vector'])
    return source.node if source is not None and source.node.bl_idname == 'ShaderNodeMapping' else None


def _socket_float(socket):
    """Evaluates a float socket, following a linked Value node if present."""
    src = module_pom.upstream(socket)
    if src is not None and src.node.bl_idname == 'ShaderNodeValue':
        return float(src.default_value)
    return float(socket.default_value)


def _socket_vec3(socket):
    """Evaluates a Vector socket, following linked Value or CombineXYZ nodes if present."""
    src = module_pom.upstream(socket)
    if src is not None:
        if src.node.bl_idname == 'ShaderNodeValue':
            v = float(src.default_value)
            return (v, v, v)
        if src.node.bl_idname == 'ShaderNodeCombineXYZ':
            return tuple(_socket_float(src.node.inputs[k]) for k in ('X', 'Y', 'Z'))
    return tuple(socket.default_value)


def _mapping_values(node):
    if node is None:
        return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)
    return tuple(_socket_vec3(node.inputs[k]) for k in ('Location', 'Rotation', 'Scale'))


def _mapping_type(node):
    return getattr(node, 'vector_type', 'POINT') if node is not None else 'POINT'


def _mapped(uv, mapping, vector_type='POINT'):
    """Mapping of mesh UVs (N,2) -> texture UVs, matching Blender's ShaderNodeMapping ('POINT'/'TEXTURE'/'VECTOR')."""
    loc, rot, scale = (np.array(v, np.float64) for v in mapping)
    R = np.array(Euler(rot, 'XYZ').to_matrix(), np.float64)
    vec = np.column_stack([uv, np.zeros(len(uv))])
    if vector_type == 'TEXTURE':
        safe = np.where(np.abs(scale) > 1e-12, scale, 1.0)
        return (((vec - loc) @ R) / safe)[:, :2]
    if vector_type == 'VECTOR':
        return ((vec * scale) @ R.T)[:, :2]
    return ((vec * scale) @ R.T + loc)[:, :2]


class Relief:
    """The floor's relief as the shader marches it, around the objects: height image, Depth, Mapping."""

    def __init__(self, material):
        self.material = material
        self.pom = module_pom.find_node(material.node_tree)
        self.depth = self.pom.inputs['Depth'].default_value
        self.image = bpy.data.images.get(f'{material.name}_pom_height')
        if self.image is None:
            raise ValueError(f'{material.name}: height map {material.name}_pom_height not found (run Generate on this material)')
        self.mapping_node = _mapping(self.pom)
        self.mapping = _mapping_values(self.mapping_node)
        self.mapping_type = _mapping_type(self.mapping_node)
        self.sink = 0.0  # m: baked this much deeper than the shader carves it (_bake, GUARD_SINK)
        self._height = None

    @property
    def uv_scale(self):
        s = np.maximum(np.abs(np.array(self.mapping[2][:2], np.float64)), 1e-9)
        return (1.0 / s) if self.mapping_type == 'TEXTURE' else s

    def height(self, uv):
        """Relief height (0..1, 1 = floor surface) at mesh UVs (N,2)."""
        if self._height is None:
            self._height = module_pom.read_image(self.image, 0)[::-1]
        mapped = _mapped(uv, self.mapping, self.mapping_type)
        return _bilinear(self._height, mapped[:, 0], mapped[:, 1], True)


def _grid(relief, box, spacing):
    """Grid in mesh UV: one vertex every 'spacing' height texels, on texel centres when the Mapping does not rotate.
    Returns origin, step and shape covering box."""
    loc, rot, scale = relief.mapping
    size = np.array(relief.image.size, np.float64)
    texel = 1.0 / (size * relief.uv_scale)  # one height texel in mesh UV
    step = texel * spacing
    if any(rot) or relief.mapping_type == 'TEXTURE':
        step[:] = step.min()
        origin = box[0]
    else:
        # mesh u = (texture u - location) / scale, texture u on texel centres (j + .5) / size
        j = np.floor((box[0] * scale[:2] + loc[:2]) * size - 0.5 - 1)
        origin = ((j + 0.5) / size - loc[:2]) / np.where(np.abs(scale[:2]) > 1e-9, scale[:2], 1.0)
        origin = np.minimum(origin, box[0])
    shape = tuple((np.ceil((box[1] - origin) / step).astype(np.int64) + 2)[::-1])
    return origin, step, shape


def _relief_grid(surface, relief, objects, spacing=3.0):
    """The relief around the objects as the shader marches it, for _settle (in memory, no object): world points of a
    grid over the floor (one every 'spacing' height texels, the floor's UV box of the objects grown by 3 Depth)
    displaced by the height image along the floor normal, its quads and the mean world normal."""
    depth = relief.depth
    _, lo, hi = _objects_bvh(objects)
    box = surface.uv_box(lo - 3 * depth, hi + 3 * depth)
    if box is None:
        raise ValueError('The selected objects are not near the floor')
    origin, step, shape = _grid(relief, box[:2], spacing)
    tri_id, bary = surface.rasterize(origin, step, shape)
    valid = tri_id >= 0
    i, j = np.nonzero(valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, 1:] & valid[1:, :-1])
    w = shape[1]
    used, quads = np.unique(np.stack([i * w + j, i * w + j + 1, (i + 1) * w + j + 1, (i + 1) * w + j], 1),
                            return_inverse=True)
    tri_id, bary = tri_id.ravel()[used], bary.reshape(-1, 3)[used]
    uv = origin + np.column_stack([used % w, used // w]) * step
    m3 = surface.matrix[:3, :3]
    inv = np.linalg.inv(m3)
    world_n = surface.at(surface.N, tri_id, bary) @ inv  # (inverse transpose)
    world_n /= np.linalg.norm(world_n, axis=1, keepdims=True)
    direction = world_n @ inv.T  # local offset per world metre along the world normal
    displaced = surface.at(surface.P, tri_id, bary) + direction * ((relief.height(uv) - 1) * depth)[:, None]
    return displaced @ m3.T + surface.matrix[:3, 3], quads.reshape(-1, 4), _unit(world_n.mean(0))


def _settle(objects, relief, world, quads, normal):
    """Moves each object along -normal until it rests on the relief (_relief_grid). Returns the drops (m, negative =
    raised out of the stones)."""
    drops = []
    lift = relief.depth * 4 + 0.01
    relief_bvh = BVHTree.FromPolygons(world.tolist(), quads.tolist())
    for obj in objects:
        bvh, lo, hi = _objects_bvh([obj])
        gaps = []
        # Object vertices down to the relief
        depsgraph = bpy.context.evaluated_depsgraph_get()
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        co = np.empty(len(mesh.vertices) * 3, np.float32)
        mesh.vertices.foreach_get('co', co)
        evaluated.to_mesh_clear()
        matrix = np.array(obj.matrix_world)
        co = co.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
        low = co[(co @ normal) < (co @ normal).min() + lift]
        for p in low + normal * lift:
            hit = relief_bvh.ray_cast(p, -normal, 2 * lift)
            if hit[0] is not None:
                gaps.append(hit[3] - lift)
        # Relief points under the object up to it (flat bottoms between the object's vertices)
        under = world[np.all((world >= lo - lift) & (world <= hi + lift), 1)]
        for p in under - normal * lift:
            hit = bvh.ray_cast(p, normal, 2 * lift)
            if hit[0] is not None:
                gaps.append(hit[3] - lift)
        if gaps:
            drop = min(gaps)
            obj.matrix_world.translation -= Vector(normal * drop)
            drops.append(drop)
    bpy.context.view_layer.update()
    return drops


def _checked(floor, objects, shared=True):
    """The floor's POM material and the contact objects (deduplicated), or ValueError. 'shared': also refuse a
    material whose contact belongs to another floor (_shared)."""
    material = pom_material(floor)
    if material is None:
        raise ValueError(f'{floor.name} has no Hewn material')
    objects = [o for o in dict.fromkeys(objects) if o is not None and o != floor and o.type == 'MESH']
    if not objects:
        raise ValueError('Select the objects touching the floor, then the floor (active)')
    if shared:
        _shared(floor, material)
    return material, objects


def _shared(floor, material):
    """ValueError if the material's object map belongs to another floor that still has contact objects."""
    other = bpy.data.images.get(f'{material.name}_pom_objects')
    owner = other.get('spom_floor') if other is not None else None
    if owner not in (None, floor.name) and owner in bpy.data.objects and contacts(bpy.data.objects[owner]):
        raise ValueError(f'{material.name} already has contact objects on {owner}: give this floor its own copy '
                             'of the material, then Generate on the copy')


def _unit(v):
    return v / max(np.linalg.norm(v), 1e-12)


# ------------------------------------------------------------------------
#    Object map: zero geometry contact
# ------------------------------------------------------------------------

# Object map resolution: texels along the longer side of the objects' footprint, never finer than TEXEL_MIN height texels
MAP_MAX = 1024
TEXEL_MIN = 1.0


def _surface_world_normals(surface, idx):
    """Outward unit world corner normals (K,3,3) of floor triangles 'idx' (inverse transpose: safe for negative scale)."""
    normals = (surface.N[idx].reshape(-1, 3) @ np.linalg.inv(surface.matrix[:3, :3])).reshape(-1, 3, 3)
    return normals / np.maximum(np.linalg.norm(normals, axis=2, keepdims=True), 1e-12)


def _filter_near(surface, near, obj_lo, obj_hi, depth):
    """Floor triangles from 'near' whose relief layer faces and overlaps the objects' world AABB (drops the side and
    opposite faces of a slab / cube floor so they don't pull points onto the wrong UV island or normal)."""
    if not len(near):
        return near
    P = surface.world[near].astype(np.float64)
    normals = _surface_world_normals(surface, near)
    nf = normals.mean(1)
    nf /= np.maximum(np.linalg.norm(nf, axis=1, keepdims=True), 1e-12)
    max_v = np.sum(np.where(nf >= 0, obj_hi, obj_lo) * nf, axis=1)
    min_v = np.sum(np.where(nf >= 0, obj_lo, obj_hi) * nf, axis=1)
    p_proj = np.sum(P * nf[:, None, :], axis=2)
    d_min = p_proj.min(1) - max_v
    d_max = p_proj.max(1) - min_v
    margin = max(0.5 * depth, 1e-4)
    keep = (d_min < depth + margin) & (d_max > -margin)
    if not keep.any():
        return near
    near_k, nf_k, above_k = near[keep], nf[keep], -d_min[keep]
    # Opposite-facing faces (e.g. top vs bottom of a thin slab): keep the side the objects protrude out of most
    best = int(np.argmax(above_k))
    opp = (nf_k @ nf_k[best]) < -0.5
    if opp.any():
        near_k = near_k[~opp]
    return near_k


def _floor_coords(surface, points, lo, hi, obj_box=None, depth=0.0):
    """Floor coordinates (u, v, depth below the floor along its normal) of world points (N,3), the sign of the
    world -> (u, v, depth) Jacobian (mirrored UVs: -1) and whether the floor is curved there. Affine where the floor is flat (one plane, affine UVs) around
    the box lo..hi, else from the nearest floor point."""
    near = np.nonzero(np.all((surface.world.min(1) <= hi) & (surface.world.max(1) >= lo), 1))[0]
    if not len(near):
        raise ValueError('The selected objects are not near the floor')
    if obj_box is not None and depth > 0:
        near = _filter_near(surface, near, obj_box[0], obj_box[1], depth)
    normals = _surface_world_normals(surface, near)
    P, UV = surface.world[near].astype(np.float64), surface.UV[near].astype(np.float64)
    n = _unit(normals.reshape(-1, 3).mean(0))
    X = np.column_stack([P.reshape(-1, 3), np.ones(3 * len(near))])
    fit = np.linalg.lstsq(np.vstack([X, np.append(n, 0.0)]), np.vstack([UV.reshape(-1, 2), [0.0, 0.0]]), rcond=None)[0]
    size = max(np.ptp(P.reshape(-1, 3), 0).max(), 1e-3)
    if (np.abs(normals.reshape(-1, 3) @ n - 1).max() < 1e-6 and np.abs((P.reshape(-1, 3) - P[0, 0]) @ n).max() < 1e-6 * size
            and np.abs(X @ fit - UV.reshape(-1, 2)).max() < 1e-6):
        J = np.vstack([fit[:3].T, -n])  # rows: d(u, v, depth) / d(world)
        coords = np.column_stack([points @ fit[:3] + fit[3], -(points - P[0, 0]) @ n])
        return coords, float(np.sign(np.linalg.det(J))), False
    # Curved floor: the point p = P(b) - N(b) x depth, P and the unit normal N interpolated over a floor triangle (as
    # the relief and true displacement go along the interpolated normal), b and depth by Newton from the nearest point
    # (the nearest point alone moves deep points sideways by depth x the normal's tilt from the face)
    bvh = BVHTree.FromPolygons(P.reshape(-1, 3).tolist(), np.arange(3 * len(near)).reshape(-1, 3).tolist())
    found = [bvh.find_nearest(p) for p in points]
    index = np.array([f[2] for f in found])
    Pt, Nt = P[index], normals[index].astype(np.float64)
    e1, e2 = Pt[:, 1] - Pt[:, 0], Pt[:, 2] - Pt[:, 0]
    dn1, dn2 = Nt[:, 1] - Nt[:, 0], Nt[:, 2] - Nt[:, 0]
    x = np.zeros((len(points), 3))  # l1, l2, depth
    g11, g12, g22 = np.einsum('ki,ki->k', e1, e1), np.einsum('ki,ki->k', e1, e2), np.einsum('ki,ki->k', e2, e2)
    det2 = g11 * g22 - g12 * g12
    ok2 = np.abs(det2) > 1e-18
    if ok2.any():
        rhs1 = np.einsum('ki,ki->k', points[ok2] - Pt[ok2, 0], e1[ok2])
        rhs2 = np.einsum('ki,ki->k', points[ok2] - Pt[ok2, 0], e2[ok2])
        x[ok2, 0] = (g22[ok2] * rhs1 - g12[ok2] * rhs2) / det2[ok2]
        x[ok2, 1] = (g11[ok2] * rhs2 - g12[ok2] * rhs1) / det2[ok2]
    n0 = Nt[:, 0] + x[:, :1] * dn1 + x[:, 1:2] * dn2
    n0 /= np.maximum(np.linalg.norm(n0, axis=1, keepdims=True), 1e-12)
    x[:, 2] = -np.einsum('ki,ki->k', points - (Pt[:, 0] + x[:, :1] * e1 + x[:, 1:2] * e2), n0)
    for _ in range(4):
        n = Nt[:, 0] + x[:, :1] * dn1 + x[:, 1:2] * dn2
        length = np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        f = Pt[:, 0] + x[:, :1] * e1 + x[:, 1:2] * e2 - x[:, 2:] * n / length - points
        jac = np.stack([e1 - x[:, 2:] * dn1 / length, e2 - x[:, 2:] * dn2 / length, -n / length], 2)
        # Guard against singular Jacobians (concave creases, degenerate triangles) so Newton never throws LinAlgError
        det3 = np.linalg.det(jac)
        ok3 = np.abs(det3) > 1e-12
        if ok3.any():
            step_x = np.linalg.solve(jac[ok3], f[ok3, :, None])[..., 0]
            # Clamp crazy jumps near degenerate creases
            good = np.all(np.isfinite(step_x), axis=1) & (np.abs(step_x[:, :2]).max(1) < 2.0)
            idx_ok = np.nonzero(ok3)[0][good]
            x[idx_ok] -= step_x[good]
    bary = np.column_stack([1 - x[:, 0] - x[:, 1], x[:, 0], x[:, 1]])
    coords = np.column_stack([np.einsum('kc,kcd->kd', bary, UV[index]), x[:, 2]])
    # Orientation of (dP/du, dP/dv, -n) on each floor triangle, majority
    dP = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    e1, e2 = UV[:, 1] - UV[:, 0], UV[:, 2] - UV[:, 0]
    det_uv = e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]
    side = np.sign(np.sum(dP * normals.mean(1), 1))
    return coords, (-1.0 if np.sum(np.sign(det_uv) * side) >= 0 else 1.0), True


REFINE_EDGE = 1.0
CULL = True  # _bake: drop the object triangles far from the floor first (tests switch it off to compare)
# Contact objects with their own Hewn material: baked from their relief surface (RELIEF off: flat mesh, the
# 0.3.0 bake). Their triangles in the floor's layer are split until edges reach RELIEF_TEXELS of their height texels
# (not finer than the floor's), at most RELIEF_MAX_TRIANGLES in all
RELIEF = True
RELIEF_TEXELS = 2.0
RELIEF_MAX_TRIANGLES = 150_000
# Two Hewn objects that touch each take an object map of the other (a wall's relief is carved behind its faces: the
# floor must show in that gap, so the wall turns transparent where the floor comes first). The two maps never agree to
# the texel, and where both called the other one first there would be a hole to the sky. So each map carries a guard
# (alpha, read at the ray's entry: module_pom 'Objects Mask'): a fragment lying inside the other object's mesh, or
# behind it if it is an open sheet, is only ever seen through that object, which has then already given way: it
# never gives way back. The guard is one value per texel: on the line where the two meshes cross, a fragment can
# still read its neighbour's. So each map also bakes the other's relief GUARD_SINK texels deeper than its shader
# carves it: across that line both draw, the nearer mesh in front. Only between two that map each other (one way,
# the object keeps its exact outline): build_map bakes the first of a pair again once the second maps it.
# ponytail: texel estimated from the objects' size before the map's own is known; bake twice if seams need < 1 cm
GUARD_PAD = 0.25  # x Depth: the map's box wider than the objects, see _bake
GUARD_SINK = 2.0


def _subdivide(verts, tris, split, corners=()):
    """Each triangle flagged in 'split' into 4 (shared edge midpoints). 'corners': per triangle corner arrays (T,3,...)
    split along (midpoints: corner means); returned after verts, tris."""
    sel = tris[split]
    pairs = np.sort(np.stack([sel, np.roll(sel, -1, 1)], 2).reshape(-1, 2), 1)  # edges (0 1) (1 2) (2 0)
    key = pairs[:, 0].astype(np.int64) * len(verts) + pairs[:, 1]  # same order as np.unique(pairs, axis=0), faster
    _, first, inverse = np.unique(key, return_index=True, return_inverse=True)
    unique = pairs[first]
    mid = len(verts) + inverse.reshape(-1, 3)
    verts = np.concatenate([verts, verts[unique].mean(1)])
    a, b, c = sel.T
    ab, bc, ca = mid.T
    new = np.concatenate([np.stack([a, ab, ca], 1), np.stack([ab, b, bc], 1), np.stack([ca, bc, c], 1),
                          np.stack([ab, bc, ca], 1)])
    out = [verts, np.concatenate([tris[~split], new])]
    for values in corners:
        s = values[split]
        A, B, C = s[:, 0], s[:, 1], s[:, 2]
        AB, BC, CA = (A + B) / 2, (B + C) / 2, (C + A) / 2
        out.append(np.concatenate([values[~split], np.stack([A, AB, CA], 1), np.stack([AB, B, BC], 1),
                                   np.stack([CA, BC, C], 1), np.stack([AB, BC, CA], 1)]))
    return out


def _relief_offsets(verts, tris, corner_uv, corner_n, rid, reliefs):
    """Per vertex world offset to the objects' relief surfaces, as their shaders carve it: -(1 - h(uv)) x Depth x the
    interpolated unit normal at each corner, averaged over the corners of a vertex (UV seams, split normals: one
    watertight surface, the shader's two sides differ there by the seam's height step)."""
    offset = np.zeros((len(tris), 3, 3))
    for k, relief in enumerate(reliefs):
        sel = rid == k
        n = corner_n[sel]
        n = n / np.maximum(np.linalg.norm(n, axis=2, keepdims=True), 1e-12)
        h = relief.height(corner_uv[sel].reshape(-1, 2)).reshape(-1, 3)
        offset[sel] = -((1 - h) * relief.depth + relief.sink)[..., None] * n
    total, count = np.zeros((len(verts), 3)), np.zeros(len(verts))
    np.add.at(total, tris.ravel(), offset.reshape(-1, 3))
    np.add.at(count, tris.ravel(), 1)
    return total / np.maximum(count, 1)[:, None]


def _relief_texel(verts, tris, corner_uv, rid, reliefs):
    """Smallest world size of a height texel over the objects' reliefs."""
    sizes = []
    for k, relief in enumerate(reliefs):
        sel = rid == k
        P, UV = verts[tris[sel]].astype(np.float64), corner_uv[sel]
        area = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1).sum()
        e1, e2 = UV[:, 1] - UV[:, 0], UV[:, 2] - UV[:, 0]
        uv_area = np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]).sum()
        if uv_area > 0:
            sizes.append(math.sqrt(area / uv_area) / (np.array(relief.image.size) * relief.uv_scale).max())
    return min(sizes) if sizes else None


def _relief_surface(verts, tris, owner, extra, band, edge_min, near_box=None):
    """The objects' triangles with their own relief, split where they reach 'band' (lo, hi along the floor's mean
    normal n: (n, lo, hi)) until edges are under 'edge_min' (or RELIEF_MAX_TRIANGLES), and displaced to the relief.
    Returns verts, tris, owner (per triangle), the number of split levels."""
    corner_uv, corner_n, rid, reliefs = extra
    n, lo, hi = band
    texel = _relief_texel(verts, tris, corner_uv, rid, reliefs)
    if texel is None:
        return verts, tris, owner, 0
    target = max(RELIEF_TEXELS * texel, edge_min)
    for level in range(16):
        moved = verts + _relief_offsets(verts, tris, corner_uv, corner_n, rid, reliefs)
        h = moved[tris] @ n
        edges = np.linalg.norm(verts[tris] - verts[np.roll(tris, 1, 1)], axis=2).max(1)
        split = (rid >= 0) & (edges > target) & (h.max(1) >= lo - 2 * edges) & (h.min(1) <= hi + 2 * edges)
        if near_box is not None:
            pad = 2 * edges[:, None]
            P0, P1 = verts[tris], moved[tris]
            split &= np.all((np.maximum(P0.max(1), P1.max(1)) >= near_box[0] - pad)
                            & (np.minimum(P0.min(1), P1.min(1)) <= near_box[1] + pad), 1)
        if not split.any():
            return moved, tris, owner, level
        budget = (RELIEF_MAX_TRIANGLES - len(tris)) // 3
        if budget <= 0:
            return moved, tris, owner, level
        if int(split.sum()) > budget:
            # Coarse-first watertight refinement: when a dense 3D SPOM mesh would exceed the budget, refine only
            # triangles with edges >= half the longest pending edge so coarser SPOM meshes catch up without T-junctions
            coarse = split & (edges >= 0.5 * float(edges[split].max()))
            if not coarse.any() or int(coarse.sum()) > budget:
                return moved, tris, owner, level
            split = coarse
        per_tri = np.repeat(np.stack([rid, owner], 1)[:, None], 3, 1)  # (T,3,2): split as corners
        verts, tris, corner_uv, corner_n, per_tri = _subdivide(verts, tris, split, (corner_uv, corner_n, per_tri))
        rid, owner = per_tri[:, 0].T.astype(np.int64)
    return verts + _relief_offsets(verts, tris, corner_uv, corner_n, rid, reliefs), tris, owner, level + 1


def _crossings_vectorized(slab, origin, step, shape, eps):
    """First and second crossing depths per texel centre (as _bake's loop over the triangles, in one pass: for many
    small triangles). Equal to the loop but where crossings of a texel lie within 'eps' of each other."""
    H, W = shape
    uv, z = slab[..., :2], slab[..., 2]
    j0, i0 = np.maximum(np.ceil((uv.min(1) - origin) / step - 0.5), 0).astype(np.int64).T
    j1, i1 = np.minimum(np.floor((uv.max(1) - origin) / step - 0.5), (W - 1, H - 1)).astype(np.int64).T
    nj, ni = np.maximum(j1 - j0 + 1, 0), np.maximum(i1 - i0 + 1, 0)
    count = nj * ni
    k = np.repeat(np.arange(len(slab)), count)
    local = np.arange(count.sum()) - np.repeat(np.cumsum(count) - count, count)
    jj, ii = j0[k] + local % nj[k], i0[k] + local // nj[k]
    a, b, c = uv[k, 0], uv[k, 1], uv[k, 2]
    det = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    u = origin[0] + (jj + 0.5) * step[0] - a[:, 0]
    v = origin[1] + (ii + 0.5) * step[1] - a[:, 1]
    with np.errstate(divide='ignore', invalid='ignore'):
        l1 = (u * (c[:, 1] - a[:, 1]) - v * (c[:, 0] - a[:, 0])) / det
        l2 = ((b[:, 0] - a[:, 0]) * v - (b[:, 1] - a[:, 1]) * u) / det
        l0 = 1 - l1 - l2
        x = l0 * z[k, 0] + l1 * z[k, 1] + l2 * z[k, 2]
    ok = (np.abs(det) >= 1e-18) & (l0 >= -1e-9) & (l1 >= -1e-9) & (l2 >= -1e-9) & (x > 0)
    idx, x = ii[ok] * W + jj[ok], x[ok]
    first, second = np.full(H * W, np.inf), np.full(H * W, np.inf)
    np.minimum.at(first, idx, x)
    later = x > first[idx] + eps
    np.minimum.at(second, idx[later], x[later])
    return first.reshape(H, W), second.reshape(H, W)


def _world_per_uv_xy(surface):
    """Area-weighted world length per mesh UV unit along u and v separately (handles non-square floors)."""
    P, UV = surface.world.astype(np.float64), surface.UV.astype(np.float64)
    dP1, dP2 = P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]
    dUV1, dUV2 = UV[:, 1] - UV[:, 0], UV[:, 2] - UV[:, 0]
    det = dUV1[:, 0] * dUV2[:, 1] - dUV1[:, 1] * dUV2[:, 0]
    area = np.linalg.norm(np.cross(dP1, dP2), axis=1)
    ok = (np.abs(det) > 1e-18) & (area > 1e-18)
    if not ok.any():
        wpu = _world_per_uv(surface)
        return np.array([wpu, wpu], np.float64)
    inv_det = 1.0 / det[ok]
    dPdu = (dUV2[ok, 1:2] * dP1[ok] - dUV1[ok, 1:2] * dP2[ok]) * inv_det[:, None]
    dPdv = (-dUV2[ok, 0:1] * dP1[ok] + dUV1[ok, 0:1] * dP2[ok]) * inv_det[:, None]
    w = area[ok]
    wsum = max(w.sum(), 1e-20)
    return np.array([float(np.sum(np.linalg.norm(dPdu, axis=1) * w) / wsum),
                     float(np.sum(np.linalg.norm(dPdv, axis=1) * w) / wsum)], np.float64)


def _bake_by_raycast(surface, verts, tris, full_verts, full_tris, depth, origin, step, shape):
    """Exact 3D raycast crossings along the floor's interpolated normal at every valid floor texel center.
    Used when the contact spans a UV seam / discontinuous floor UV islands (avoids cross-island bridge triangles).
    'full_verts/tris': unculled object meshes for the upward inside/outside parity check (CULL drops tall top caps)."""
    H, W = shape
    tri_id, bary = surface.rasterize(origin + 0.5 * step, step, (H, W))
    valid = tri_id >= 0
    first, second = np.full((H, W), np.inf), np.full((H, W), np.inf)
    inside = np.zeros((H, W), bool)
    if not valid.any():
        return first, second, inside
    ii, jj = np.nonzero(valid)
    t_idx, b = tri_id[ii, jj], bary[ii, jj]
    P_w = surface.at(surface.world, t_idx, b)
    v_lo, v_hi = verts.min(0) - depth * 1.1, verts.max(0) + depth * 1.1
    near_px = np.all((P_w >= v_lo) & (P_w <= v_hi), axis=1)
    if not near_px.any():
        return first, second, inside
    ii, jj, t_idx, b, P_w = ii[near_px], jj[near_px], t_idx[near_px], b[near_px], P_w[near_px]
    # Outward world unit normal interpolated per texel
    inv_m = np.linalg.inv(surface.matrix[:3, :3])
    N_w = surface.at(surface.N, t_idx, b) @ inv_m
    N_w /= np.maximum(np.linalg.norm(N_w, axis=1, keepdims=True), 1e-12)
    bvh = BVHTree.FromPolygons(verts.tolist(), tris.tolist())
    full_bvh = bvh if full_verts is verts else BVHTree.FromPolygons(full_verts.tolist(), full_tris.tolist())
    eps = max(depth * 1e-4, 1e-6)
    for idx_k in range(len(ii)):
        r, c = int(ii[idx_k]), int(jj[idx_k])
        p = Vector(P_w[idx_k])
        n = Vector(N_w[idx_k])
        # Count crossings upward (+n) against the unculled mesh to decide inside/outside at depth 0
        hits_up = 0
        q = p + n * eps
        for _ in range(16):
            h_loc, _, _, h_dist = full_bvh.ray_cast(q, n, 1e4)
            if h_loc is None:
                break
            hits_up += 1
            q = h_loc + n * eps
        if hits_up % 2 == 1:
            inside[r, c] = True
        # First and second crossings downward (-n) inside (0, depth]
        q = p - n * eps
        h_loc, _, _, h_dist = bvh.ray_cast(q, -n, depth)
        if h_loc is not None:
            d1 = h_dist + eps
            first[r, c] = d1
            rem2 = depth - d1 - eps
            if rem2 > 0:
                h_loc2, _, _, h_dist2 = bvh.ray_cast(h_loc - n * eps, -n, rem2)
                if h_loc2 is not None:
                    second[r, c] = d1 + h_dist2 + eps
    return first, second, inside


def _side(points, verts, tris, reach):
    """Per world point (N,3), against the mesh 'tris' (outward winding): signed distance along the normal at its
    nearest point (< 0: back side: inside a closed body, behind a sheet, under a shell) and the distance to that
    point (equal to the former's size when the mesh is straight ahead). (inf, inf) farther than 'reach' from its box."""
    signed, dist = np.full(len(points), np.inf), np.full(len(points), np.inf)
    if not len(points) or not len(tris):
        return signed, dist
    used, inverse = np.unique(tris, return_inverse=True)
    V = verts[used]
    near = np.nonzero(np.all((points >= V.min(0) - reach) & (points <= V.max(0) + reach), 1))[0]
    bvh = BVHTree.FromPolygons(V.tolist(), inverse.reshape(-1, 3).tolist())
    # ponytail: one BVH query per texel near the mesh (~5 us each, 1 s for a 10 m wall on a 1024 map): vectorize if felt
    for k, p in zip(near.tolist(), points[near].tolist()):
        loc, normal, _, d = bvh.find_nearest(p)
        if loc is not None:
            signed[k] = (p[0] - loc[0]) * normal[0] + (p[1] - loc[1]) * normal[1] + (p[2] - loc[2]) * normal[2]
            dist[k] = d
    return signed, dist


def _behind_relief(points, flat_verts, flat_tris, rel_verts, rel_tris, carve, reach):
    """Boolean mask of world points (N,3) that lie behind a Hewn sheet's carved relief surface. Uses outward-normal
    raycasting inside the carve band so steep stone side-walls never flip nearest-point normal signs."""
    behind = np.zeros(len(points), bool)
    if not len(points) or not len(flat_tris):
        return behind
    f_used, f_inv = np.unique(flat_tris, return_inverse=True)
    FV = flat_verts[f_used]
    near = np.nonzero(np.all((points >= FV.min(0) - reach) & (points <= FV.max(0) + reach), 1))[0]
    if not len(near):
        return behind
    bvh_flat = BVHTree.FromPolygons(FV.tolist(), f_inv.reshape(-1, 3).tolist())
    bvh_rel = None
    if len(rel_tris):
        r_used, r_inv = np.unique(rel_tris, return_inverse=True)
        bvh_rel = BVHTree.FromPolygons(rel_verts[r_used].tolist(), r_inv.reshape(-1, 3).tolist())
    eps = max(1e-4, 0.005 * carve)
    for k, p in zip(near.tolist(), points[near].tolist()):
        loc, normal, _, d = bvh_flat.find_nearest(p)
        if loc is None:
            continue
        s = (p[0] - loc[0]) * normal[0] + (p[1] - loc[1]) * normal[1] + (p[2] - loc[2]) * normal[2]
        if s >= 0 or -s <= 0.7 * d:
            continue
        if d > carve or bvh_rel is None:
            behind[k] = True
        else:
            behind[k] = bvh_rel.ray_cast(p, normal, d + eps)[0] is not None
    return behind


def _stamp_vertical_sheets(slab_obj, origin, step, shape, depth):
    """Rasterizes nearly-vertical / open-sheet triangles as a 1.5-texel-radius capsule along their clipped UV segment,
    returning (present, top, bottom) so single-sided walls / thin sheets register cleanly without scanline leaks."""
    H, W = shape
    pres = np.zeros((H, W), bool)
    top = np.zeros((H, W), np.float64)
    bot = np.ones((H, W), np.float64)
    rad = 1.5  # texels (gives cubic SDF a clean B > 0.5 ridge)
    for tri in slab_obj:
        # Clip triangle corners/edges to 0 <= d <= depth
        pts = [p for p in tri if 0.0 <= p[2] <= depth]
        for i, j in ((0, 1), (1, 2), (2, 0)):
            a, b = tri[i], tri[j]
            for level in (0.0, depth):
                if (a[2] - level) * (b[2] - level) < 0:
                    f = (level - a[2]) / (b[2] - a[2])
                    pts.append(a + f * (b - a))
        if len(pts) < 2:
            continue
        pts = np.asarray(pts, np.float64)
        # Project endpoints into texel-center coordinates
        uv_px = (pts[:, :2] - origin) / step - 0.5
        # Pick the two farthest points in UV to form the 2D sheet segment
        d2 = np.sum((uv_px[:, None, :] - uv_px[None, :, :]) ** 2, axis=-1)
        ia, ib = np.unravel_index(int(np.argmax(d2)), d2.shape)
        p0, p1 = uv_px[ia], uv_px[ib]
        d_lo, d_hi = float(pts[:, 2].min()), float(pts[:, 2].max())
        t_val, b_val = 1.0 - d_lo / depth, 1.0 - d_hi / depth
        j0 = max(int(math.floor(min(p0[0], p1[0]) - rad)), 0)
        j1 = min(int(math.ceil(max(p0[0], p1[0]) + rad)), W - 1)
        i0 = max(int(math.floor(min(p0[1], p1[1]) - rad)), 0)
        i1 = min(int(math.ceil(max(p0[1], p1[1]) + rad)), H - 1)
        if j0 > j1 or i0 > i1:
            continue
        jj, ii = np.meshgrid(np.arange(j0, j1 + 1), np.arange(i0, i1 + 1))
        seg = p1 - p0
        seg_l2 = float(seg[0] * seg[0] + seg[1] * seg[1])
        if seg_l2 > 1e-12:
            t_seg = np.clip(((jj - p0[0]) * seg[0] + (ii - p0[1]) * seg[1]) / seg_l2, 0.0, 1.0)
        else:
            t_seg = 0.0
        dist2 = (jj - (p0[0] + t_seg * seg[0])) ** 2 + (ii - (p0[1] + t_seg * seg[1])) ** 2
        hit = dist2 <= rad * rad
        if not hit.any():
            continue
        p_blk, t_blk, b_blk = pres[i0:i1 + 1, j0:j1 + 1], top[i0:i1 + 1, j0:j1 + 1], bot[i0:i1 + 1, j0:j1 + 1]
        p_blk[hit] = True
        t_blk[hit] = np.maximum(t_blk[hit], t_val)
        b_blk[hit] = np.minimum(b_blk[hit], b_val)
    return pres, top, np.where(pres, bot, 0.0)


def _rasterize_planar_relief(planar_T, planar_uv, planar_cos, planar_rid, planar_owner, reliefs, origin, step, shape, depth):
    """Exact direct per-texel height-field rasterization for upward-facing planar SPOM relief sheets (e.g. a cobble
    or rock patch embedded in a sand/gravel floor). Evaluates each sheet's height map directly at every object-map
    texel without triangle subdivision, giving exact 1:1 stone-by-stone height blending at zero triangle-budget cost."""
    H, W = shape
    pres = np.zeros((H, W), bool)
    in_mesh = np.zeros((H, W), bool)
    top = np.zeros((H, W), np.float64)
    owners_hit = set()
    # Pre-read per-relief shader settings once
    r_cfg = []
    for r in reliefs:
        tile_flag = bool(r.pom.inputs['Tile'].default_value > 0.5) if 'Tile' in r.pom.inputs else True
        clip_margin = float(r.pom.inputs['Clip Margin'].default_value) if 'Clip Margin' in r.pom.inputs else 0.0
        floor_cut = float(r.pom.inputs['Floor Cut'].default_value) if 'Floor Cut' in r.pom.inputs else 0.0
        r_cfg.append((r, tile_flag, clip_margin, floor_cut))

    uv_f = planar_T[..., :2]
    j0 = np.maximum(np.ceil((uv_f[..., 0].min(1) - origin[0]) / step[0] - 0.5), 0).astype(np.int64)
    j1 = np.minimum(np.floor((uv_f[..., 0].max(1) - origin[0]) / step[0] - 0.5), W - 1).astype(np.int64)
    i0 = np.maximum(np.ceil((uv_f[..., 1].min(1) - origin[1]) / step[1] - 0.5), 0).astype(np.int64)
    i1 = np.minimum(np.floor((uv_f[..., 1].max(1) - origin[1]) / step[1] - 0.5), H - 1).astype(np.int64)

    for k in np.nonzero((j0 <= j1) & (i0 <= i1))[0]:
        a, b, c = uv_f[k]
        det = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        if abs(det) < 1e-18:
            continue
        u = origin[0] + (np.arange(j0[k], j1[k] + 1) + 0.5) * step[0] - a[0]
        v = origin[1] + (np.arange(i0[k], i1[k] + 1)[:, None] + 0.5) * step[1] - a[1]
        l1 = (u * (c[1] - a[1]) - v * (c[0] - a[0])) / det
        l2 = ((b[0] - a[0]) * v - (b[1] - a[1]) * u) / det
        l0 = 1.0 - l1 - l2
        in_tri = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        if not in_tri.any():
            continue
        li, lj = np.nonzero(in_tri)
        in_mesh[i0[k] + li, j0[k] + lj] = True
        w0, w1, w2 = l0[li, lj], l1[li, lj], l2[li, lj]
        uv_o = w0[:, None] * planar_uv[k, 0] + w1[:, None] * planar_uv[k, 1] + w2[:, None] * planar_uv[k, 2]
        d_base = w0 * planar_T[k, 0, 2] + w1 * planar_T[k, 1, 2] + w2 * planar_T[k, 2, 2]
        cos_v = w0 * planar_cos[k, 0] + w1 * planar_cos[k, 1] + w2 * planar_cos[k, 2]
        r_obj, tile_flag, clip_margin, floor_cut = r_cfg[int(planar_rid[k])]
        h_obj = r_obj.height(uv_o)
        keep_px = np.ones(len(h_obj), bool)
        if floor_cut > 0.0:
            keep_px &= h_obj >= floor_cut
        if not tile_flag:
            keep_px &= (np.abs(uv_o[:, 0] - 0.5) <= 0.5 - clip_margin) & (np.abs(uv_o[:, 1] - 0.5) <= 0.5 - clip_margin)
        d_carved = d_base + (1.0 - h_obj) * r_obj.depth * cos_v
        hit = keep_px & (d_carved <= depth)
        if not hit.any():
            continue
        if (hit & (d_carved > -1e-5)).any():
            owners_hit.add(int(planar_owner[k]))
        ii_h, jj_h = i0[k] + li[hit], j0[k] + lj[hit]
        top_px = np.clip(1.0 - d_carved[hit] / depth, 0.0, 1.0)
        pres[ii_h, jj_h] = True
        top[ii_h, jj_h] = np.maximum(top[ii_h, jj_h], top_px)
    return pres, top, in_mesh, owners_hit


def _bake(surface, relief, objects, depsgraph=None):
    """Object map: per texel of a box in the floor's mesh UV, the top and bottom (relief heights, 1 = floor surface,
    0 = Depth below) of the objects' first interval inside the relief layer, (0, 0) where none. Returns the C,H,W
    array (bottom row first), the box (u0, v0, width, height) and numbers for the report."""
    depth = relief.depth
    verts, tris, owner, extra = _object_mesh(objects, depsgraph, relief=True)
    full_verts, full_tris = verts, tris
    if not RELIEF:
        extra = (*extra[:3], [])
    corner_uv, corner_n, rid, reliefs = extra
    rid = np.where(rid < len(reliefs), rid, -1)
    # Hewn objects: winding as their normals say (custom normals, flipped faces): the guard asks which side is out
    geo_n = np.cross(verts[tris[:, 1]] - verts[tris[:, 0]], verts[tris[:, 2]] - verts[tris[:, 0]])
    flip = (rid >= 0) & (np.einsum('ti,ti->t', geo_n, corner_n.sum(1)) < 0)
    tris, corner_uv, corner_n = tris.copy(), corner_uv.copy(), corner_n.copy()
    tris[flip], corner_uv[flip], corner_n[flip] = tris[flip][:, [0, 2, 1]], corner_uv[flip][:, [0, 2, 1]], corner_n[flip][:, [0, 2, 1]]
    full_tris, full_owner, full_rid, planar_ids = tris, owner, rid, set()
    carve = max([r.depth for r in reliefs], default=0.0)  # their relief lies up to this inside their mesh
    empty = np.zeros((3, 4, 4), np.float32), (0.0, 0.0, 1e-6, 1e-6), dict(slab_triangles=0, shape=(4, 4), touching=[])
    obj_box = (verts.min(0), verts.max(0))
    box = lo, hi = obj_box[0] - 2 * depth - carve, obj_box[1] + 2 * depth + carve  # (same floor triangles with or without cull)
    near_idx = np.nonzero(np.all((surface.world.min(1) <= hi) & (surface.world.max(1) >= lo), 1))[0]
    near_idx = _filter_near(surface, near_idx, obj_box[0], obj_box[1], depth + carve)
    near = surface.world[near_idx]
    if CULL:
        # Only the triangles in the band of the nearby floor along its outward mean normal, +- 2 Depth (one big mesh
        # above the floor would otherwise go through the floor coordinates, a Python loop per vertex on curved floors)
        if not len(near):
            return empty
        n = _unit(_surface_world_normals(surface, near_idx).reshape(-1, 3).mean(0))
        h, vh = near.reshape(-1, 3) @ n, verts @ n
        th = vh[tris]
        keep = (th.max(1) >= h.min() - 2 * depth - carve) & (th.min(1) <= h.max() + 2 * depth + carve)
        if not keep.any():
            return empty
        used, inverse = np.unique(tris[keep], return_inverse=True)
        verts, tris, owner = verts[used], inverse.reshape(-1, 3), owner[keep]
        corner_uv, corner_n, rid = corner_uv[keep], corner_n[keep], rid[keep]
    wpu_xy = _world_per_uv_xy(surface)
    wpu_mean = math.sqrt(wpu_xy[0] * wpu_xy[1])

    # Separate upward-facing planar SPOM relief sheets (flat floor only) for exact direct per-texel height-field
    # rasterization: avoids triangle-budget starvation and diagonal low-poly facets when 3+ SPOM objects overlap.
    planar_T = None
    planar_uv = planar_cos = planar_rid = planar_owner = None
    planar_pts = np.empty((0, 2))
    has_planar_relief = False
    if (rid >= 0).any() and len(near):
        n_fl = _unit(_surface_world_normals(surface, near_idx).reshape(-1, 3).mean(0))
        _, _, fl_curved = _floor_coords(surface, verts[:1], *box, obj_box=obj_box, depth=depth + carve)
        if not fl_curved:
            planar_mask = np.zeros(len(tris), bool)
            for obj_id in np.unique(owner[rid >= 0]):
                sel = owner == obj_id
                if (rid[sel] >= 0).all():
                    dots = np.einsum('tci,i->tc', corner_n[sel], n_fl)
                    if float(dots.min()) > 0.985:
                        planar_mask |= sel
            if planar_mask.any():
                planar_ids = {int(k) for k in np.unique(owner[planar_mask])}
                p_used, p_inv = np.unique(tris[planar_mask], return_inverse=True)
                p_verts, p_tris = verts[p_used], p_inv.reshape(-1, 3)
                p_coords, _, _ = _floor_coords(surface, p_verts, *box, obj_box=obj_box, depth=depth + carve)
                p_T = p_coords[p_tris]
                p_uv, p_n = corner_uv[planar_mask], corner_n[planar_mask]
                p_rid, p_owner = rid[planar_mask], owner[planar_mask]
                p_cos = np.einsum('tci,i->tc', p_n, n_fl)
                r_depths = np.array([reliefs[k].depth for k in p_rid], np.float64)
                surf_uv = surface.UV[near_idx].reshape(-1, 2)
                suv_lo, suv_hi = surf_uv.min(0), surf_uv.max(0)
                uv_ov = ((p_T[..., 0].max(1) >= suv_lo[0]) & (p_T[..., 0].min(1) <= suv_hi[0]) &
                         (p_T[..., 1].max(1) >= suv_lo[1]) & (p_T[..., 1].min(1) <= suv_hi[1]))
                p_keep = uv_ov & (p_T[..., 2].min(1) < depth) & (p_T[..., 2].max(1) + r_depths * p_cos.max(1) > -1e-5)
                if p_keep.any():
                    planar_T = p_T[p_keep]
                    planar_uv, planar_cos = p_uv[p_keep], p_cos[p_keep]
                    planar_rid, planar_owner = p_rid[p_keep], p_owner[p_keep]
                    planar_pts = np.clip(planar_T[..., :2].reshape(-1, 2), suv_lo, suv_hi)
                    has_planar_relief = True
                mesh_mask = ~planar_mask
                if mesh_mask.any():
                    m_used, m_inv = np.unique(tris[mesh_mask], return_inverse=True)
                    verts, tris, owner = verts[m_used], m_inv.reshape(-1, 3), owner[mesh_mask]
                    corner_uv, corner_n, rid = corner_uv[mesh_mask], corner_n[mesh_mask], rid[mesh_mask]
                else:
                    verts = np.empty((0, 3), np.float32)
                    tris = np.empty((0, 3), np.int64)
                    owner = np.empty((0,), np.int64)
                    corner_uv = np.empty((0, 3, 2))
                    corner_n = np.empty((0, 3, 3))
                    rid = np.empty((0,), np.int64)

    splits, relief_used, ground = 0, bool(len(tris) and (rid >= 0).any() and len(near)), set()
    if relief_used:
        # Objects with their own relief: their relief surface, finely split in the floor's layer
        n = _unit(_surface_world_normals(surface, near_idx).reshape(-1, 3).mean(0))
        h = near.reshape(-1, 3) @ n
        floor_texel = float(np.min(wpu_xy / (np.array(relief.image.size) * relief.uv_scale)))
        # Open Hewn sheets (meshes with boundary edges, e.g. floor planes or upright single-sided walls) cannot use
        # closed cross-section winding: mark everything behind their relief solid via _side below.
        open_hewn = set()
        for k in np.unique(owner[rid >= 0]):
            ft = full_tris[full_owner == int(k)]
            if len(ft):
                fe = np.sort(np.stack([ft, np.roll(ft, -1, 1)], 2).reshape(-1, 2), 1)
                _, ec = np.unique(fe[:, 0].astype(np.int64) * (int(fe.max()) + 1) + fe[:, 1], return_counts=True)
                if (ec == 1).any():
                    open_hewn.add(int(k))
        # Open Hewn sheets that outrank this floor (the ground a wall or rock stands in): solid behind their relief
        ground = {int(k) for k in np.unique(owner[rid >= 0])
                  if outranks(objects[k].dimensions, surface.floor.dimensions, objects[k].name, surface.floor.name)} | open_hewn
        near_pts = near.reshape(-1, 3)
        inter_lo = np.maximum(obj_box[0], near_pts.min(0) - depth)
        inter_hi = np.minimum(obj_box[1], near_pts.max(0) + depth)
        inter_span = float(np.maximum(inter_hi - inter_lo, 0.0).max()) or float((obj_box[1] - obj_box[0]).max())
        est_span = inter_span + 2.0 * (carve + GUARD_PAD * depth)
        sink = GUARD_SINK * max(est_span / MAP_MAX, floor_texel * TEXEL_MIN)
        mutual = [k for k in np.unique(rid[rid >= 0]) if surface.floor in contacts(objects[owner[rid == k][0]])]
        for k in mutual:
            obj_k = objects[owner[rid == k][0]]
            if outranks(obj_k.dimensions, surface.floor.dimensions, obj_k.name, surface.floor.name):
                # Carry the pair's full guard margin (2 * GUARD_SINK) on the outranked object alone so the host floor
                # keeps exact silhouette accuracy (sink = 0) while the mesh-crossing line never opens partial sky holes.
                reliefs[k].sink = 2.0 * sink
        near_box = (near_pts.min(0) - depth - carve, near_pts.max(0) + depth + carve)
        verts, tris, owner, splits = _relief_surface(verts, tris, owner, (corner_uv, corner_n, rid, reliefs),
                                                     (n, h.min() - depth, h.max()), floor_texel * TEXEL_MIN, near_box)
    if len(tris):
        coords, orient, curved = _floor_coords(surface, verts, *box, obj_box=obj_box, depth=depth + carve)
        d = coords[tris, 2]
        touching = [objects[k] for k in np.unique(owner[(d.min(1) < depth) & (d.max(1) > 0)])]
        # Curved / seamed floor: straight object edges are curves in floor coordinates; split long triangles near the layer
        for _ in range(6 if curved else 0):
            d = coords[tris, 2]
            edges = np.linalg.norm(verts[tris] - verts[np.roll(tris, 1, 1)], axis=2).max(1)
            split = (edges > REFINE_EDGE * depth) & (d.min(1) < depth + edges) & (d.max(1) > -edges)
            if not split.any():
                break
            per_tri = np.repeat(owner[:, None], 3, 1)
            verts, tris, per_tri = _subdivide(verts, tris, split, (per_tri,))
            owner = per_tri[:, 0].astype(np.int64)
            coords, orient, curved = _floor_coords(surface, verts, *box, obj_box=obj_box, depth=depth + carve)
        T = coords[tris]  # (T, 3 corners, (u, v, depth))
        d = T[..., 2]
        slab_mask = (d.min(1) < depth) & (d.max(1) > 0)
        slab = T[slab_mask]
        slab_owner = owner[slab_mask]
    else:
        orient, curved = 1.0, False
        touching = []
        T = np.empty((0, 3, 3))
        d = np.empty((0, 3))
        slab_mask = np.zeros(0, bool)
        slab = np.empty((0, 3, 3))
        slab_owner = np.empty((0,), np.int64)

    # Detect floor UV seams straddled by slab triangles (UV jump much larger than world edge length)
    has_uv_seam = False
    seam_edge_ok = None
    if curved and len(slab):
        slab_verts = verts[tris[slab_mask]]
        w_e = np.linalg.norm(slab_verts - np.roll(slab_verts, -1, 1), axis=2)  # (S, 3) edges 0-1, 1-2, 2-0
        uv_d = (slab[..., :2] - np.roll(slab[..., :2], -1, 1)) * wpu_xy[None, None, :]
        uv_e = np.linalg.norm(uv_d, axis=2)
        seam_edge_ok = uv_e <= np.maximum(2.5 * w_e + 0.5 * depth, 2.0 * depth)
        has_uv_seam = bool((~seam_edge_ok).any())

    # Footprint: the slab triangles clipped to 0 <= depth <= Depth (skip seam-bridging edges) + planar relief sheets
    pts = [slab[..., :2][(slab[..., 2] >= 0) & (slab[..., 2] <= depth)]] if len(slab) else []
    for e_idx, (i, j) in enumerate(((0, 1), (1, 2), (2, 0))):
        if not len(slab):
            break
        a, b = slab[:, i], slab[:, j]
        e_ok = np.ones(len(slab), bool) if seam_edge_ok is None else seam_edge_ok[:, e_idx]
        for level in (0.0, depth):
            with np.errstate(divide='ignore', invalid='ignore'):
                f = (level - a[:, 2]) / (b[:, 2] - a[:, 2])
            ok = e_ok & (f >= 0) & (f <= 1)
            pts.append((a[ok] + f[ok, None] * (b[ok] - a[ok]))[:, :2])
    if len(planar_pts):
        pts.append(planar_pts)
    pts = np.concatenate(pts) if pts else np.empty((0, 2))
    guarded = sorted({int(k) for k in np.unique(full_owner[full_rid >= 0])} - planar_ids)  # see 'Two Hewn objects'
    if guarded and len(pts):
        # The guard is read where the ray enters the floor, most often outside the map: there its border texels
        # answer (module_pom.set_objects: Extend), so the border must lie clear of the objects' meshes. On the floor
        # only: the ground reaches far past it
        surf_uv = surface.UV.reshape(-1, 2)
        pad = (carve + GUARD_PAD * depth) / wpu_xy  # (the footprint is the relief's: the mesh is up to 'carve' off it)
        pts = np.clip(np.concatenate([pts.min(0, keepdims=True) - pad, pts, pts.max(0, keepdims=True) + pad]),
                      surf_uv.min(0), surf_uv.max(0))
    info = dict(slab_triangles=len(slab), touching=touching, relief_levels=splits, mutual=bool(relief_used and mutual),
                relief_triangles=len(tris) if relief_used else 0,
                relief_planar=len(planar_T) if has_planar_relief else 0)
    if not len(pts):
        return empty[0], empty[1], dict(info, shape=(4, 4))
    # Texel: MAP_MAX over the footprint, not finer than TEXEL_MIN height texels; square in world units (per axis)
    height_texel = float(np.min(wpu_xy / (np.array(relief.image.size) * relief.uv_scale)))
    lo, hi = pts.min(0), pts.max(0)
    world_span = float(np.max((hi - lo) * wpu_xy))
    texel = max(world_span / (MAP_MAX - 4), height_texel * TEXEL_MIN)
    step = texel / wpu_xy
    pad = np.where((hi - lo) < 2 * step, 4, 2)
    origin = lo - pad * step
    W, H = (np.ceil((hi - lo) / step).astype(np.int64) + 2 * pad)
    info.update(shape=(int(H), int(W)), texel_mm=texel * 1000)

    reach = 4 * depth + carve

    def texels(cache=[]):
        """Rows, columns and world positions of the texel centres on the floor's surface."""
        if not cache:
            tri_id, bary = surface.rasterize(origin + 0.5 * step, step, (H, W))
            ii, jj = np.nonzero(tri_id >= 0)
            cache.append((ii, jj, surface.at(surface.world, tri_id[ii, jj], bary[ii, jj])))
        return cache[0]

    eps = depth * 1e-4
    if not len(slab):
        first, second = np.full((H, W), np.inf), np.full((H, W), np.inf)
        inside = np.zeros((H, W), bool)
        thin_present = np.zeros((H, W), bool)
        thin_top = np.zeros((H, W), np.float64)
        thin_bot = np.zeros((H, W), np.float64)
    elif has_uv_seam:
        # Floor UV seam under the contact: exact 3D raycast per valid floor texel avoids seam-bridge artifacts
        first, second, inside = _bake_by_raycast(surface, verts, tris, full_verts, full_tris, depth, origin, step, (H, W))
        thin_present = np.zeros((H, W), bool)
        thin_top = np.zeros((H, W), np.float64)
        thin_bot = np.zeros((H, W), np.float64)
    else:
        # First and second crossing depths below the floor surface per texel centre (triangles with an area in UV)
        first, second = np.full((H, W), np.inf), np.full((H, W), np.inf)
        uv = slab[..., :2]
        j0, i0 = np.maximum(np.ceil((uv.min(1) - origin) / step - 0.5), 0).astype(np.int64).T
        j1, i1 = np.minimum(np.floor((uv.max(1) - origin) / step - 0.5), (W - 1, H - 1)).astype(np.int64).T
        if relief_used:  # many small triangles: in one pass (the loop below: ~20 us per triangle, kept for flat meshes)
            first, second = _crossings_vectorized(slab, origin, step, (H, W), eps)
        for k in (np.nonzero((j0 <= j1) & (i0 <= i1))[0] if not relief_used else ()):
            a, b, c = uv[k]
            det = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
            if abs(det) < 1e-18:
                continue
            u = origin[0] + (np.arange(j0[k], j1[k] + 1) + 0.5) * step[0] - a[0]
            v = origin[1] + (np.arange(i0[k], i1[k] + 1)[:, None] + 0.5) * step[1] - a[1]
            l1 = (u * (c[1] - a[1]) - v * (c[0] - a[0])) / det
            l2 = ((b[0] - a[0]) * v - (b[1] - a[1]) * u) / det
            l0 = 1 - l1 - l2
            x = l0 * slab[k, 0, 2] + l1 * slab[k, 1, 2] + l2 * slab[k, 2, 2]
            ok = (l0 >= -1e-9) & (l1 >= -1e-9) & (l2 >= -1e-9) & (x > 0)
            if not ok.any():
                continue
            f_blk, s_blk = first[i0[k]:i1[k] + 1, j0[k]:j1[k] + 1], second[i0[k]:i1[k] + 1, j0[k]:j1[k] + 1]
            x, f = x[ok], f_blk[ok]
            low, high = np.minimum(f, x), np.maximum(f, x)
            s_blk[ok] = np.minimum(s_blk[ok], np.where(high > low + eps, high, np.inf))
            f_blk[ok] = low

        # Inside the objects at the floor surface: per-object winding number of their section (depth 0)
        # Inverted normals flip winding to -1 on closed loops -> auto-oriented; open curves don't leak across rows
        inside = np.zeros((H, W), bool)
        cross_mask = (d.min(1) <= 0) & (d.max(1) > 0)
        open_owners = set()
        if cross_mask.any():
            cross_all = T[cross_mask]
            cross_owner = owner[cross_mask]
            for obj_id in np.unique(cross_owner):
                if int(obj_id) in ground:  # no closed section: solid below, further down
                    continue
                cross = cross_all[cross_owner == obj_id]
                normal_u = np.cross(cross[:, 1] - cross[:, 0], cross[:, 2] - cross[:, 0])[:, 0] * orient
                ends = []
                for i, j in ((0, 1), (1, 2), (2, 0)):
                    a, b = cross[:, i], cross[:, j]
                    ok = (a[:, 2] > 0) != (b[:, 2] > 0)
                    f = np.where(ok, -a[:, 2] / np.where(ok, b[:, 2] - a[:, 2], 1.0), np.nan)
                    ends.append(a[:, :2] + f[:, None] * (b[:, :2] - a[:, :2]))
                ends = np.stack(ends, 1)  # exactly 2 of the 3 edges cross
                order = np.argsort(np.isnan(ends[..., 0]), axis=1, kind='stable')[:, :2]
                p, q = np.take_along_axis(ends, order[..., None], 1).transpose(1, 0, 2)
                r0 = np.clip(np.ceil((np.minimum(p[:, 1], q[:, 1]) - origin[1]) / step[1] - 0.5), 0, H).astype(np.int64)
                r1 = np.clip(np.ceil((np.maximum(p[:, 1], q[:, 1]) - origin[1]) / step[1] - 0.5), 0, H).astype(np.int64)
                count = np.maximum(r1 - r0, 0)  # rows r0 .. r1 - 1: centres in [v min, v max)
                if not count.sum():
                    open_owners.add(int(obj_id))
                    continue
                which = np.repeat(np.arange(len(p)), count)
                rows = np.arange(count.sum()) - np.repeat(np.cumsum(count) - count, count) + r0[which]
                vc = origin[1] + (rows + 0.5) * step[1]
                pw, qw = p[which], q[which]
                uc = pw[:, 0] + (vc - pw[:, 1]) * (qw[:, 0] - pw[:, 0]) / (qw[:, 1] - pw[:, 1])
                jc = np.clip(np.ceil((uc - origin[0]) / step[0] - 0.5), 0, W).astype(np.int64)
                sign = np.sign(normal_u[which])
                acc = np.zeros((H, W + 1))
                np.add.at(acc, (rows, np.zeros_like(rows)), sign)
                np.add.at(acc, (rows, jc), -sign)
                # Closed rows balance back to 0 at column W; non-zero rows come from an open sheet/curve
                row_closed = np.abs(acc.sum(axis=1)) < 0.5
                if not row_closed.all():
                    open_owners.add(int(obj_id))
                w_num = np.cumsum(acc[:, :-1], 1)
                if (w_num[row_closed] < -0.5).sum() > (w_num[row_closed] > 0.5).sum():
                    w_num = -w_num  # inverted-normal closed mesh: restore positive interior winding
                inside |= row_closed[:, None] & (w_num > 0.5)

        # Open / single-sided vertical sheets (e.g. planes, thin walls without closed interior): rasterize as thin ridge
        thin_present = np.zeros((H, W), bool)
        thin_top = np.zeros((H, W), np.float64)
        thin_bot = np.ones((H, W), np.float64)
        for obj_id in np.unique(slab_owner):
            if int(obj_id) in ground:  # not a thin ridge the march steps over: everything behind the relief
                ii, jj, P_w = texels()
                rel_k = next((reliefs[int(r)] for r in np.unique(full_rid[full_owner == obj_id]) if r >= 0), None)
                carve_k = (rel_k.depth + rel_k.sink) if rel_k is not None else _object_relief(objects[obj_id]).depth
                behind = _behind_relief(P_w, full_verts, full_tris[full_owner == obj_id],
                                        verts, tris[owner == obj_id], carve_k, reach)
                inside[ii[behind], jj[behind]] = True
                continue
            obj_slab = slab[slab_owner == obj_id]
            uv_o = obj_slab[..., :2]
            det_o = np.abs((uv_o[:, 1, 0] - uv_o[:, 0, 0]) * (uv_o[:, 2, 1] - uv_o[:, 0, 1]) -
                           (uv_o[:, 1, 1] - uv_o[:, 0, 1]) * (uv_o[:, 2, 0] - uv_o[:, 0, 0]))
            all_vertical = bool((det_o < 0.1 * step[0] * step[1]).all())
            if int(obj_id) in open_owners or (all_vertical and not inside.any()):
                tp, tt, tb = _stamp_vertical_sheets(obj_slab, origin, step, (H, W), depth)
                thin_top = np.maximum(thin_top, tt)
                thin_bot = np.where(tp, np.minimum(thin_bot, tb), thin_bot)
                thin_present |= tp
        thin_bot = np.where(thin_present, thin_bot, 0.0)

    height = lambda x: np.where(x <= depth, 1 - x / depth, 0.0)  # noqa: E731
    present = inside | (first <= depth)
    top = np.where(inside, 1.0, height(first))
    bottom = np.where(present, height(np.where(inside, first, second)), 0.0)
    # Guard single-crossing glancing hits on closed meshes (outside at depth 0, entered at 'first', missed exit ->
    # second = inf): clamp so shallow 3D bodies never grow stalactites, while open horizontal sheets keep bottom = 0
    if len(slab) and bool(inside.any() or (second <= depth).any()):
        d_deep = float(np.clip(slab[..., 2].max(), 0.0, depth))
        bot_floor = max(0.0, 1.0 - d_deep / depth)
        glancing = (~inside) & (first <= depth) & np.isinf(second) & (d_deep < depth * 0.99)
        bottom = np.where(glancing, top, np.where(present, np.maximum(bottom, bot_floor), 0.0))
    if thin_present.any():
        top = np.where(thin_present, np.where(present, np.maximum(top, thin_top), thin_top), top)
        bottom = np.where(thin_present, np.where(present, np.minimum(bottom, thin_bot), thin_bot), bottom)
        present = present | thin_present
    present_3d = present.copy()
    planar_mask_a = None
    if has_planar_relief:
        p_pres, p_top, p_mesh, p_owners = _rasterize_planar_relief(
            planar_T, planar_uv, planar_cos, planar_rid, planar_owner, reliefs, origin, step, (H, W), depth)
        if p_owners:
            touching = list(dict.fromkeys(touching + [objects[k] for k in sorted(p_owners)]))
            info['touching'] = touching
        if p_pres.any():
            use_p_bot = p_pres & (~present | (bottom <= p_top))
            top = np.where(p_pres, np.where(present, np.maximum(top, p_top), p_top), top)
            bottom = np.where(use_p_bot, 0.0, bottom)
            present = present | p_pres
            # Alpha edge mask for planar open sheets: 0.0 outside sheet mesh, 0.5 strictly inside sheet mesh (eroded
            # 1 texel so zero sub-texel boundary rays miss the sheet), 1.0 on 3D object footprints (dilated 2 texels)
            pad_m = np.pad(p_mesh, 1, constant_values=False)
            in_safe = (pad_m[1:-1, 1:-1] & pad_m[:-2, 1:-1] & pad_m[2:, 1:-1]
                       & pad_m[1:-1, :-2] & pad_m[1:-1, 2:])
            is_3d = present_3d
            if is_3d.any():
                p3 = np.pad(is_3d, 2, constant_values=False)
                is_3d = np.zeros_like(present_3d)
                for dy in range(5):
                    for dx in range(5):
                        is_3d |= p3[dy:dy + H, dx:dx + W]
            planar_mask_a = np.where(is_3d, 1.0, np.where(in_safe, 0.5, 0.0))
    if not present.any():
        return empty[0], empty[1], dict(info, shape=(4, 4), touching=[])
    # Guard (see above 'Two Hewn objects'): no giving way to a Hewn object from inside / behind its mesh
    guard = np.ones((H, W))
    for k in guarded:
        ii, jj, P_w = texels()
        behind = _side(P_w, full_verts, full_tris[full_owner == k], reach)[0] < 0
        guard[ii[behind], jj[behind]] = 0.0
    if (guard < 1).any():
        planar_mask_a = guard if planar_mask_a is None else planar_mask_a * guard
        info['guard'] = True
    rgb = _distance_field(present, top, bottom)  # sampled Cubic (module_pom.set_objects)
    data = np.stack((*rgb, planar_mask_a) if planar_mask_a is not None else rgb).astype(np.float32)
    return data, (*origin, *(step * (W, H))), info


SDF_TEXELS = 4  # object map B: signed distance to the outline, clamped to +- this many texels


def _distance_field(present, top, bottom, r=SDF_TEXELS):
    """(top, bottom, B) for filtered sampling (Green 2007, distance fields for alpha tested magnification): B = 0.5 +
    the signed distance (texels, > 0 inside) from each texel centre to the nearest texel of the other side, minus half a
    texel, / 2r: the outline is B = 0.5 and interpolates to a smooth line instead of the texel staircase. Top and bottom
    are carried r texels outward from the nearest texel inside, so interpolation at the outline never mixes in the empty
    (0, 0) texels."""
    H, W = present.shape
    P = np.pad(present, r)
    T, Bt = np.pad(top, r), np.pad(bottom, r)
    to_out, to_in = np.full((H, W), np.inf), np.full((H, W), np.inf)
    top, bottom = top.copy(), bottom.copy()
    for dist, dy, dx in sorted((math.hypot(dx, dy), dy, dx) for dy in range(-r, r + 1) for dx in range(-r, r + 1)
                               if 0 < math.hypot(dx, dy) <= r + 0.5):
        window = (slice(r + dy, r + dy + H), slice(r + dx, r + dx + W))
        p = P[window]
        to_out[~p & np.isinf(to_out)] = dist  # offsets in increasing distance: the first one found is the nearest
        new_in = p & np.isinf(to_in)
        to_in[new_in] = dist
        carry = new_in & ~present
        top[carry], bottom[carry] = T[window][carry], Bt[window][carry]
    # Farther out, from the nearest such texel along the row (else the column): no (0, 0) left for a wider filter
    # (Cubic reads 2 texels around; Linear's mip levels read more). ponytail: likely removable with Cubic, untested
    top, bottom = _fill(np.stack([top, bottom]), present | ~np.isinf(to_in))
    d = np.clip(np.where(present, to_out - 0.5, 0.5 - to_in), -r, r)
    return top, bottom, 0.5 + d / (2 * r)


def _fill(values, valid):
    """'values' (C,H,W) where not 'valid' taken from the nearest valid texel of the row, rows without one from the
    nearest filled row."""
    def along(values, valid):  # last axis
        n = valid.shape[-1]
        j = np.arange(n)
        left = np.maximum.accumulate(np.where(valid, j, -1), -1)
        right = np.minimum.accumulate(np.where(valid, j, n)[..., ::-1], -1)[..., ::-1]
        pick = np.where((left < 0) | ((right < n) & (right - j < j - left)), right, left)
        pick = np.broadcast_to(np.clip(pick, 0, n - 1), values.shape)
        return np.take_along_axis(values, pick, -1), valid.any(-1)
    values, rows = along(values, valid)
    if rows.all() or not rows.any():
        return values
    cols, _ = along(values.transpose(0, 2, 1), np.broadcast_to(rows, valid.T.shape))
    return cols.transpose(0, 2, 1)


def _world_per_uv(surface):
    """World length per mesh UV unit of the floor (area ratio of its triangles)."""
    P, UV = surface.world.astype(np.float64), surface.UV.astype(np.float64)
    area = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1).sum()
    e1, e2 = UV[:, 1] - UV[:, 0], UV[:, 2] - UV[:, 0]
    return math.sqrt(area / max(np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]).sum(), 1e-20))


# ------------------------------------------------------------------------
#    Contact material blending (loose floors -> objects & SPOM-on-SPOM)
# ------------------------------------------------------------------------

BLEND_NODE = 'Hewn Contact Blend'
BLEND_GEO = 'Hewn Contact Blend Geo'
BLEND_GROUP_PREFIX = 'Hewn Contact Blend '
BLEND_ATTR_PREFIX = 'spom_cb_'
BLEND_DEFAULTS = dict(height=0.012, coverage=0.50, grain_size=0.0, slope_min=0.35)
# Smooth blend (floor['spom_blend_smooth']): the object fades into the floor's own material towards the seam, fully
# at the seam (colour, roughness, specular and shading normal continuous across it), over Blend Height above the
# floor's relief, the limit broken up by noise. Not sediment: no grains, no slope gate, any floor.
SMOOTH_HEIGHT = 0.05  # m, default Blend Height of the smooth blend
SMOOTH_COLOR, SMOOTH_DARKEN = 0.5, 0.25  # share of the other's colour at the seam, and how much darker there
# ... and the floor meets it half way: within Blend Height of the objects it takes SMOOTH_COLOR of their fill colour
# (its joints first), from a field of the distance to them baked in its UV (flat floors)
FLOOR_BLEND = 'Hewn Floor Blend'  # (not BLEND_GROUP_PREFIX: that one plus a material's name is an object-side group)
FLOOR_FIELD_MAX = 512  # texels along the field's longer side
BLEND_SURF_MAX = 512
BLEND_SURF_MAX_SEAM = 768
BLEND_CHANNELS = (
    ('Base Color', 'Base Color'),
    ('Roughness', 'Roughness'),
    ('Specular', 'Specular IOR Level'),
    ('Metallic', 'Metallic'),
    ('Coat Weight', 'Coat Weight'),
    ('Normal', 'Normal'),
)


def host_floors(obj):
    """Live Hewn floor objects whose active contact list currently includes 'obj'."""
    if obj is None:
        return []
    return [o for o in bpy.data.objects if o != obj and o.users_scene and obj in contacts(o)]


def default_blend_height(floor):
    """Scale-aware default Blend Height (m) proportional to the floor's relief depth (clamped 10..55 mm)."""
    if floor is not None and floor.get('spom_blend_smooth'):
        return SMOOTH_HEIGHT
    mat = pom_material(floor) if floor is not None else None
    if mat is not None and mat.node_tree is not None:
        pom = module_pom.find_node(mat.node_tree)
        if pom is not None and 'Depth' in pom.inputs:
            depth = float(pom.inputs['Depth'].default_value)
            if depth > 0:
                return float(np.clip(0.24 * depth, 0.010, 0.055))
    return BLEND_DEFAULTS['height']


def _blend_node_name(floor_material, idx=0):
    base = f'{BLEND_NODE} ({floor_material.name})'
    return base if idx == 0 else f'{base} [{idx}]'


def _blend_attr(floor_material):
    """Collision-free per-floor instance gate attribute name on contact objects."""
    return f'{BLEND_ATTR_PREFIX}{zlib.crc32(floor_material.name.encode("utf-8")):08x}'


def _is_blend_node(node):
    if node is None or node.bl_idname != 'ShaderNodeGroup':
        return False
    if node.name == BLEND_NODE or node.name.startswith(BLEND_NODE + ' ('):
        return True
    return node.node_tree is not None and node.node_tree.name.startswith(BLEND_GROUP_PREFIX)


def find_blend_nodes(node_tree, floor_material=None):
    """All Contact Blend group nodes spliced into 'node_tree' (optionally filtered to 'floor_material')."""
    if node_tree is None:
        return []
    nodes = [n for n in node_tree.nodes if _is_blend_node(n)]
    if floor_material is None:
        return nodes
    grp_name = BLEND_GROUP_PREFIX + floor_material.name
    prefix = _blend_node_name(floor_material)
    return [n for n in nodes if (n.node_tree is not None and n.node_tree.name == grp_name)
            or n.name == prefix or n.name.startswith(prefix + ' [')]


def find_blend_node(node_tree, floor_material=None):
    """First Contact Blend group node for 'floor_material' (or any if None), or None."""
    nodes = find_blend_nodes(node_tree, floor_material)
    return nodes[0] if nodes else None


def _sync_blend_summary(obj):
    """Keeps summary flag 'spom_contact_blend' = 1.0 iff 'obj' has any active per-floor blend gate."""
    has_any = any(k.startswith(BLEND_ATTR_PREFIX) for k in obj.keys())
    if has_any:
        obj['spom_contact_blend'] = 1.0
    elif 'spom_contact_blend' in obj:
        del obj['spom_contact_blend']


def blend_settings(floor):
    """Per-floor contact material blend settings (off by default: paving / cobbles)."""
    default_h = default_blend_height(floor)
    return dict(
        enabled=bool(floor.get('spom_blend', False)),
        height=float(floor.get('spom_blend_height', default_h)),
        coverage=float(floor.get('spom_blend_coverage', BLEND_DEFAULTS['coverage'])),
        grain_size=float(floor.get('spom_blend_grain', BLEND_DEFAULTS['grain_size'])),
        slope_min=float(floor.get('spom_blend_slope', BLEND_DEFAULTS['slope_min'])),
        smooth=bool(floor.get('spom_blend_smooth', False)),
    )


def _image_ok(img):
    return img is not None and img.size[0] > 0 and img.size[1] > 0


def _floor_maps(material):
    """Floor's height, colour (+ packed base/detail fallback), roughness, AO, Floor Cut, Clip Margin, Tile & AO Strength."""
    nt = material.node_tree
    pom = module_pom.find_node(nt)
    height = bpy.data.images.get(f'{material.name}_pom_height')
    color = bpy.data.images.get(pom.get('spom_color', '')) if pom is not None else None
    color_detail = None
    if not _image_ok(color) and pom is not None and pom.node_tree is not None:
        out_node = next((n for n in pom.node_tree.nodes if n.bl_idname == 'NodeGroupOutput'), None)
        if out_node is not None and 'Base Color' in out_node.inputs:
            todo, seen = [module_pom.upstream(out_node.inputs['Base Color'])], set()
            while todo:
                sock = todo.pop()
                if sock is None or sock.node.name in seen:
                    continue
                seen.add(sock.node.name)
                n = sock.node
                if n.bl_idname == 'ShaderNodeTexImage':
                    if _image_ok(n.image) and not n.image.name.startswith(f'{material.name}_pom_'):
                        color = n.image
                        break
                else:
                    for inp in n.inputs:
                        if inp.is_linked:
                            todo.append(module_pom.upstream(inp))
    if not _image_ok(color):
        # Packed fallback when external diffuse map is missing/unpacked: combine pom_base * (pom_detail * 2)
        base = bpy.data.images.get(f'{material.name}_pom_base')
        detail = bpy.data.images.get(f'{material.name}_pom_detail')
        color = base if _image_ok(base) else None
        if color is not None and _image_ok(detail):
            color_detail = detail

    rough = bpy.data.images.get(f'{material.name}_pom_roughness')
    rough_ch = None
    if not _image_ok(rough) and pom is not None:
        rec = pom.get('spom_maps', {}).get('roughness')
        if rec is not None:
            cand = bpy.data.images.get(rec['image'])
            if _image_ok(cand):
                rough = cand
                ch = int(rec.get('channel', -1))
                rough_ch = ch if 0 <= ch <= 2 else None
    if not _image_ok(rough) and pom is not None and pom.node_tree is not None:
        out_node = next((n for n in pom.node_tree.nodes if n.bl_idname == 'NodeGroupOutput'), None)
        if out_node is not None and 'Roughness' in out_node.inputs:
            src = module_pom.upstream(out_node.inputs['Roughness'])
            if src is not None and src.node.bl_idname == 'ShaderNodeTexImage' and _image_ok(src.node.image):
                rough = src.node.image
                rough_ch = None
    if not _image_ok(rough):
        rough = None
        rough_ch = None

    ao = bpy.data.images.get(f'{material.name}_pom_ao')
    ao_ch = None
    if not _image_ok(ao) and pom is not None:
        rec = pom.get('spom_maps', {}).get('ao')
        if rec is not None:
            cand = bpy.data.images.get(rec['image'])
            if _image_ok(cand):
                ao = cand
                ch = int(rec.get('channel', -1))
                ao_ch = ch if 0 <= ch <= 2 else None
    if not _image_ok(ao):
        ao = None
        ao_ch = None

    bsdf = next((n for n in nt.nodes if n.bl_idname == 'ShaderNodeBsdfPrincipled'), None)
    # When Roughness is linked to an unpacked/missing texture, BSDF.default_value stays Blender's glossy 0.5 -> use matte 0.82
    if bsdf is not None and not bsdf.inputs['Roughness'].is_linked:
        rough_val = float(bsdf.inputs['Roughness'].default_value)
    else:
        rough_val = 0.82
    tile = bool(pom.inputs['Tile'].default_value > 0.5) if pom is not None and 'Tile' in pom.inputs else True
    floor_cut = float(pom.inputs['Floor Cut'].default_value) if pom is not None and 'Floor Cut' in pom.inputs else 0.0
    clip_margin = float(pom.inputs['Clip Margin'].default_value) if pom is not None and 'Clip Margin' in pom.inputs else 0.0
    ao_strength = float(pom.inputs['AO Strength'].default_value) if pom is not None and 'AO Strength' in pom.inputs else 1.0
    matrix_col = _estimate_matrix_color(height, color)
    return dict(
        height=height, color=color, color_detail=color_detail, matrix_col=matrix_col,
        mean_col=tuple(height['spom_mean_col']) if matrix_col is not None else None,
        top_h=height['spom_top_h2'] if matrix_col is not None else 1.0,
        roughness=rough, rough_ch=rough_ch, rough_val=rough_val,
        ao=ao, ao_ch=ao_ch, ao_strength=ao_strength,
        tile=tile, floor_cut=floor_cut, clip_margin=clip_margin,
    )


def _estimate_matrix_color(height_img, color_img):
    """Median linear RGB of the floor's lowest 35% height pixels (interstitial sand/soil/grit matrix between cobbles),
    cached on 'height_img' so coarse pebble floors transfer sediment rather than bright solid cobble tops."""
    if not _image_ok(height_img) or not _image_ok(color_img):
        return None
    cache_key = f'{color_img.name}:{color_img.size[0]}x{color_img.size[1]}:{color_img.colorspace_settings.name}'
    if height_img.get('spom_matrix_key') == cache_key and 'spom_matrix_col' in height_img and 'spom_top_h2' in height_img:
        return tuple(float(v) for v in height_img['spom_matrix_col'])
    try:
        hw, hh, hc = height_img.size[0], height_img.size[1], height_img.channels
        cw, ch, cc = color_img.size[0], color_img.size[1], color_img.channels
        hp = np.empty(hw * hh * hc, np.float32)
        height_img.pixels.foreach_get(hp)
        h = hp.reshape(hh, hw, hc)[..., 0]
        cp = np.empty(cw * ch * cc, np.float32)
        color_img.pixels.foreach_get(cp)
        c = cp.reshape(ch, cw, cc)[..., :3]
        ny, nx = min(128, hh, ch), min(128, hw, cw)
        hy = np.linspace(0, hh - 1, ny).astype(np.int64)
        hx = np.linspace(0, hw - 1, nx).astype(np.int64)
        cy = np.linspace(0, ch - 1, ny).astype(np.int64)
        cx = np.linspace(0, cw - 1, nx).astype(np.int64)
        hs = h[np.ix_(hy, hx)]
        cs = c[np.ix_(cy, cx)]
        low = hs <= np.percentile(hs, 35.0)
        rgb = np.median(cs[low], axis=0).astype(np.float64) if low.any() else np.median(cs.reshape(-1, 3), axis=0).astype(np.float64)
        if color_img.colorspace_settings.name == 'sRGB':
            rgb = np.where(rgb <= 0.04045, rgb / 12.92, np.power(np.maximum((rgb + 0.055) / 1.055, 0.0), 2.4))
        val = (float(np.clip(rgb[0], 0.0, 1.0)), float(np.clip(rgb[1], 0.0, 1.0)), float(np.clip(rgb[2], 0.0, 1.0)), 1.0)
        mean = cs.reshape(-1, 3).astype(np.float64)
        if color_img.colorspace_settings.name == 'sRGB':
            mean = np.where(mean <= 0.04045, mean / 12.92, np.power(np.maximum((mean + 0.055) / 1.055, 0.0), 2.4))
        mean = [float(v) for v in np.clip(mean.mean(0), 0.0, 1.0)]
    except Exception:
        return None
    height_img['spom_mean_col'] = mean  # the whole surface (smooth blend: what it reads as from afar)
    height_img['spom_top_h2'] = float(np.percentile(hs, 90.0))  # level of its stone tops
    height_img['spom_matrix_key'] = cache_key
    height_img['spom_matrix_col'] = val
    return val


def _estimate_grain_size(surface, relief):
    """Estimates the floor's characteristic loose grain diameter (world metres) via height-gradient autocorrelation
    around ~1 mm/px, cached on the height image by world texel size to avoid 4K reads / FFTs on live updates."""
    wpu_xy = _world_per_uv_xy(surface)
    texel = float(np.mean(wpu_xy / (np.array(relief.image.size) * relief.uv_scale)))
    cache_key = f'{texel:.6f}'
    if relief.image.get('spom_grain_key') == cache_key and 'spom_grain_val' in relief.image:
        return float(relief.image['spom_grain_val'])
    h = module_pom.read_image(relief.image, 0)
    k = max(1, int(round(0.001 / max(texel, 1e-6))))
    sub = h[::k, ::k].astype(np.float64)
    if max(sub.shape) > 512:
        sub = sub[:512, :512]
    if min(sub.shape) < 6:
        val = 0.008
    else:
        dx = k * texel
        gx = sub[:-1, 1:] - sub[:-1, :-1]
        gy = sub[1:, :-1] - sub[:-1, :-1]
        H, W = gx.shape
        win = np.outer(np.hanning(H), np.hanning(W))
        fgx = np.fft.rfft2((gx - gx.mean()) * win)
        fgy = np.fft.rfft2((gy - gy.mean()) * win)
        ac = np.fft.irfft2(fgx * np.conj(fgx) + fgy * np.conj(fgy), s=(H, W))
        ac /= max(float(ac[0, 0]), 1e-12)
        max_r = min(40, min(H, W) // 4)
        half_r = float(max_r)
        for r in range(1, max_r):
            v = 0.5 * (ac[0, r] + ac[r, 0])
            if v < 0.35:
                prev = 0.5 * (ac[0, r - 1] + ac[r - 1, 0])
                half_r = (r - 1) + (prev - 0.35) / max(prev - v, 1e-9)
                break
        # Characteristic loose grain diameter ~2.5x gradient correlation radius (3 mm fine sand .. 18 mm coarse gravel)
        val = float(np.clip(2.5 * half_r * dx, 0.003, 0.018))
    relief.image['spom_grain_key'] = cache_key
    relief.image['spom_grain_val'] = val
    return val


def _bake_blend_surface(surface, relief, near_idx, obj_lo, obj_hi, P_c, t1, t2, n_floor, tile, clip_margin):
    """Rasterizes the exact contact-facing floor mesh onto its local tangent frame (t1, t2) into a 16-bit RGBA map:
    R = exact mesh height z_mesh along n_floor (normalized), G/B = exact mapped texture UV (normalized),
    A = local normal cosine dot(N_local, n_floor) inside valid floor mesh (0.0 outside).
    Handles sculpted/curved/frustum floors, circular/irregular outlines, multi-object terrains, warped UVs & seams."""
    depth = relief.depth
    P_tri = surface.world[near_idx].astype(np.float64)
    UV_tri = surface.UV[near_idx].astype(np.float64)
    N_tri = _surface_world_normals(surface, near_idx).astype(np.float64)

    # Project floor triangles into local orthonormal frame (x1, x2, z)
    dp_tri = P_tri - P_c[None, None, :]
    x1_t = np.einsum('tci,i->tc', dp_tri, t1)
    x2_t = np.einsum('tci,i->tc', dp_tri, t2)
    z_t = np.einsum('tci,i->tc', dp_tri, n_floor)

    # Compute local (x1, x2) box around contact objects padded by 2*depth + 0.08 m, clamped to near floor extent
    corners = np.array([[(obj_lo, obj_hi)[(k >> a) & 1][a] for a in range(3)] for k in range(8)], np.float64) - P_c
    pad_xy = max(2.0 * depth, 0.08)
    o_x1, o_x2 = corners @ t1, corners @ t2
    x1_lo = max(float(o_x1.min()) - pad_xy, float(x1_t.min()) - 0.02)
    x1_hi = min(float(o_x1.max()) + pad_xy, float(x1_t.max()) + 0.02)
    x2_lo = max(float(o_x2.min()) - pad_xy, float(x2_t.min()) - 0.02)
    x2_hi = min(float(o_x2.max()) + pad_xy, float(x2_t.max()) + 0.02)
    if x1_hi <= x1_lo + 1e-5 or x2_hi <= x2_lo + 1e-5:
        x1_lo, x1_hi = float(x1_t.min()), float(x1_t.max())
        x2_lo, x2_hi = float(x2_t.min()), float(x2_t.max())

    # Pre-check UV seams across floor triangles to pick crisp resolution if Closest UV lookup is needed
    w_e = np.linalg.norm(P_tri - np.roll(P_tri, -1, 1), axis=2)
    wpu_xy = _world_per_uv_xy(surface)
    uv_e = np.linalg.norm((UV_tri - np.roll(UV_tri, -1, 1)) * wpu_xy[None, None, :], axis=2)
    tri_seam = bool((uv_e > np.maximum(2.5 * w_e + 0.5 * depth, 2.0 * depth)).any())
    max_res = BLEND_SURF_MAX_SEAM if tri_seam else BLEND_SURF_MAX

    span = max(x1_hi - x1_lo, x2_hi - x2_lo, 1e-4)
    texel = max(span / (max_res - 8), 0.0015)
    pad = 4
    W = max(32, min(max_res, int(math.ceil((x1_hi - x1_lo) / texel)) + 2 * pad))
    H = max(32, min(max_res, int(math.ceil((x2_hi - x2_lo) / texel)) + 2 * pad))
    origin = np.array([x1_lo - pad * texel, x2_lo - pad * texel], np.float64)
    size_xy = np.array([W * texel, H * texel], np.float64)

    z_grid = np.full((H, W), -np.inf, np.float64)
    u_grid = np.zeros((H, W), np.float64)
    v_grid = np.zeros((H, W), np.float64)
    cos_grid = np.zeros((H, W), np.float64)
    valid = np.zeros((H, W), bool)

    j0 = np.maximum(np.ceil((x1_t.min(1) - origin[0]) / texel - 0.5), 0).astype(np.int64)
    j1 = np.minimum(np.floor((x1_t.max(1) - origin[0]) / texel - 0.5), W - 1).astype(np.int64)
    i0 = np.maximum(np.ceil((x2_t.min(1) - origin[1]) / texel - 0.5), 0).astype(np.int64)
    i1 = np.minimum(np.floor((x2_t.max(1) - origin[1]) / texel - 0.5), H - 1).astype(np.int64)

    for k in np.nonzero((j0 <= j1) & (i0 <= i1))[0]:
        ax, bx, cx = x1_t[k]
        ay, by, cy = x2_t[k]
        det = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
        if abs(det) < 1e-18:
            continue
        xs = origin[0] + (np.arange(j0[k], j1[k] + 1) + 0.5) * texel - ax
        ys = origin[1] + (np.arange(i0[k], i1[k] + 1)[:, None] + 0.5) * texel - ay
        l1 = (xs * (cy - ay) - ys * (cx - ax)) / det
        l2 = ((bx - ax) * ys - (by - ay) * xs) / det
        l0 = 1.0 - l1 - l2
        hit = (l0 >= -1e-6) & (l1 >= -1e-6) & (l2 >= -1e-6)
        if not hit.any():
            continue
        li, lj = np.nonzero(hit)
        w0, w1, w2 = l0[li, lj], l1[li, lj], l2[li, lj]
        uv_m = w0[:, None] * UV_tri[k, 0] + w1[:, None] * UV_tri[k, 1] + w2[:, None] * UV_tri[k, 2]
        if not tile:
            in_sq = ((np.abs(uv_m[:, 0] - 0.5) <= 0.5 - clip_margin)
                     & (np.abs(uv_m[:, 1] - 0.5) <= 0.5 - clip_margin))
            if not in_sq.any():
                continue
            li, lj, w0, w1, w2, uv_m = li[in_sq], lj[in_sq], w0[in_sq], w1[in_sq], w2[in_sq], uv_m[in_sq]
        z_val = w0 * z_t[k, 0] + w1 * z_t[k, 1] + w2 * z_t[k, 2]
        n_loc = w0[:, None] * N_tri[k, 0] + w1[:, None] * N_tri[k, 1] + w2[:, None] * N_tri[k, 2]
        n_loc /= np.maximum(np.linalg.norm(n_loc, axis=1, keepdims=True), 1e-12)
        c_val = np.clip(n_loc @ n_floor, 0.15, 1.0)
        ii, jj = i0[k] + li, j0[k] + lj
        better = z_val > z_grid[ii, jj]
        if not better.any():
            continue
        ii, jj = ii[better], jj[better]
        z_grid[ii, jj] = z_val[better]
        u_grid[ii, jj] = uv_m[better, 0]
        v_grid[ii, jj] = uv_m[better, 1]
        cos_grid[ii, jj] = c_val[better]
        valid[ii, jj] = True

    if not valid.any():
        return None

    # Map valid mesh UVs -> exact floor texture UVs
    uv_tex_valid = _mapped(np.column_stack([u_grid[valid], v_grid[valid]]), relief.mapping, relief.mapping_type)
    u_tex = np.zeros((H, W), np.float64)
    v_tex = np.zeros((H, W), np.float64)
    u_tex[valid] = uv_tex_valid[:, 0]
    v_tex[valid] = uv_tex_valid[:, 1]

    # Detect UV seams directly on the rasterized valid grid (adjacent valid texels jumping across UV islands/wrap)
    has_uv_seam = tri_seam
    if not has_uv_seam:
        vh = valid[:, :-1] & valid[:, 1:]
        vv = valid[:-1, :] & valid[1:, :]
        du_h = np.abs(u_tex[:, 1:] - u_tex[:, :-1])[vh] if vh.any() else np.zeros(1)
        dv_h = np.abs(v_tex[:, 1:] - v_tex[:, :-1])[vh] if vh.any() else np.zeros(1)
        du_v = np.abs(u_tex[1:, :] - u_tex[:-1, :])[vv] if vv.any() else np.zeros(1)
        dv_v = np.abs(v_tex[1:, :] - v_tex[:-1, :])[vv] if vv.any() else np.zeros(1)
        step_u = max(float(np.median(np.concatenate([du_h, du_v]))), 1e-5)
        step_v = max(float(np.median(np.concatenate([dv_h, dv_v]))), 1e-5)
        max_du = float(max(du_h.max(initial=0.0), du_v.max(initial=0.0)))
        max_dv = float(max(dv_h.max(initial=0.0), dv_v.max(initial=0.0)))
        has_uv_seam = (max_du > max(8.0 * step_u, 0.08)) or (max_dv > max(8.0 * step_v, 0.08))

    z_min, z_max = float(z_grid[valid].min()), float(z_grid[valid].max())
    z_span = max(z_max - z_min, 1e-4)
    u_min, u_max = float(u_tex[valid].min()), float(u_tex[valid].max())
    u_span = max(u_max - u_min, 1e-4)
    v_min, v_max = float(v_tex[valid].min()), float(v_tex[valid].max())
    v_span = max(v_max - v_min, 1e-4)

    r_norm = np.where(valid, (z_grid - z_min) / z_span, 0.0)
    g_norm = np.where(valid, (u_tex - u_min) / u_span, 0.0)
    b_norm = np.where(valid, (v_tex - v_min) / v_span, 0.0)
    # Extrapolate valid R, G, B outward so Linear filtering at irregular/circular boundaries never mixes in 0
    rgb_filled = _fill(np.stack([r_norm, g_norm, b_norm]), valid)
    a_chan = np.where(valid, cos_grid, 0.0)
    rgba = np.concatenate([rgb_filled, a_chan[None]], axis=0).astype(np.float32)

    img_name = f'{relief.material.name}_pom_blend_surf'
    surf_img = module_pom.new_image(img_name, rgba[:, ::-1], is_float=True)
    return dict(
        image=surf_img,
        origin=(float(origin[0]), float(origin[1])),
        inv_size=(float(1.0 / size_xy[0]), float(1.0 / size_xy[1])),
        z_min=z_min, z_span=z_span,
        u_min=u_min, u_span=u_span,
        v_min=v_min, v_span=v_span,
        has_uv_seam=has_uv_seam,
        shape=(H, W),
        z_grid=np.where(valid, z_grid, z_min).astype(np.float32),
        valid=valid,
    )


def _floor_projection(surface, relief, objects, depsgraph=None, maps=None):
    """Exact world -> floor texture UV + height-above-floor-mesh around 'objects'.
    Uses fast analytic plane math on truly flat, affine-UV, full-rectangle floors; automatically switches to an
    exact 16-bit projected Floor Surface Map on curved, sculpted, circular, multi-object, warped-UV or seamed floors."""
    if not len(surface.world):
        raise ValueError('Floor material has no faces on this mesh')
    verts, _, _ = _object_mesh(objects, depsgraph, relief=False)
    obj_lo, obj_hi = verts.min(0), verts.max(0)
    depth = relief.depth
    pad = max(2.0 * depth, 0.15)
    box_lo, box_hi = obj_lo - pad, obj_hi + pad
    near_idx = np.nonzero(np.all((surface.world.min(1) <= box_hi) & (surface.world.max(1) >= box_lo), 1))[0]
    near_idx = _filter_near(surface, near_idx, obj_lo, obj_hi, depth + 0.08)
    if len(near_idx) < 2:
        near_idx = np.arange(len(surface.world))
    normals = _surface_world_normals(surface, near_idx)
    n_floor = _unit(normals.reshape(-1, 3).mean(0))
    P = surface.world[near_idx].reshape(-1, 3).astype(np.float64)
    UV = surface.UV[near_idx].reshape(-1, 2).astype(np.float64)
    P_c = P.mean(0)
    # Orthonormal tangent frame (t1, t2) perpendicular to n_floor
    ref = np.array([1.0, 0.0, 0.0]) if abs(n_floor[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    t1 = _unit(np.cross(n_floor, ref))
    t2 = _unit(np.cross(n_floor, t1))

    # Affine world -> mesh UV constrained orthogonal to n_floor
    X = np.column_stack([P - P_c, np.ones(len(P))])
    fit = np.linalg.lstsq(np.vstack([X, np.append(n_floor, 0.0)]),
                          np.vstack([UV, [0.0, 0.0]]), rcond=None)[0]
    M_mesh, b_mesh = fit[:3], fit[3]  # (3,2), (2,)
    uv_fit = (P - P_c) @ M_mesh + b_mesh
    scale_arr = np.maximum(np.abs(np.array(relief.mapping[2][:2], np.float64)), 1e-9)
    tex_size = np.array(relief.image.size, np.float64)
    uv_fit_err_px = float(np.max(np.abs(uv_fit - UV) * (tex_size * scale_arr)))

    # Compose with floor Mapping (Location, Rotation, Scale, vector_type) -> exact world -> texture UV
    loc, rot, scale = (np.array(v, np.float64) for v in relief.mapping)
    R2 = np.array(Euler(rot, 'XYZ').to_matrix(), np.float64)[:2, :2]
    if relief.mapping_type == 'TEXTURE':
        safe_s = np.where(np.abs(scale[:2]) > 1e-12, scale[:2], 1.0)
        A_map = np.diag(1.0 / safe_s) @ R2.T
        M_tex = M_mesh @ A_map.T
        b_tex = (b_mesh - loc[:2]) @ A_map.T
    elif relief.mapping_type == 'VECTOR':
        A_map = R2 @ np.diag(scale[:2])
        M_tex = M_mesh @ A_map.T
        b_tex = b_mesh @ A_map.T
    else:
        A_map = R2 @ np.diag(scale[:2])
        M_tex = M_mesh @ A_map.T
        b_tex = b_mesh @ A_map.T + loc[:2]
    tu_vec, tv_vec = M_tex[:, 0], M_tex[:, 1]
    tu_off = float(b_tex[0] - np.dot(P_c, tu_vec))
    tv_off = float(b_tex[1] - np.dot(P_c, tv_vec))

    # Mesh UV bounds and polygon rectangular fill ratio (catches circular / irregular meshes like Circle)
    uv_all = surface.UV.reshape(-1, 2)
    uv_lo, uv_hi = uv_all.min(0), uv_all.max(0)
    uv_bbox_area = max(float((uv_hi[0] - uv_lo[0]) * (uv_hi[1] - uv_lo[1])), 1e-12)
    dUV1 = surface.UV[:, 1] - surface.UV[:, 0]
    dUV2 = surface.UV[:, 2] - surface.UV[:, 0]
    uv_mesh_area = float(0.5 * np.abs(dUV1[:, 0] * dUV2[:, 1] - dUV1[:, 1] * dUV2[:, 0]).sum())
    rect_fill = uv_mesh_area / uv_bbox_area
    wpu_xy = _world_per_uv_xy(surface)
    uv_pad = (float(min(0.02, 0.005 / max(wpu_xy[0], 1e-4))),
              float(min(0.02, 0.005 / max(wpu_xy[1], 1e-4))))
    mu_vec, mv_vec = M_mesh[:, 0], M_mesh[:, 1]
    mu_off = float(b_mesh[0] - np.dot(P_c, mu_vec))
    mv_off = float(b_mesh[1] - np.dot(P_c, mv_vec))

    # Flatness check: use exact 16-bit projected Floor Surface Map whenever analytic plane would deviate > 0.25 mm,
    # UV fit exceeds 0.5 height texel, or floor outline is non-rectangular (e.g. Circle)
    z_s = (P - P_c) @ n_floor
    flat_err = float(np.abs(z_s).max())
    tile = maps['tile'] if maps is not None else True
    clip_margin = maps['clip_margin'] if maps is not None else 0.0
    need_surf = (flat_err > 2.5e-4) or (uv_fit_err_px > 0.5) or (rect_fill < 0.985)
    surf_map = None
    if need_surf:
        surf_map = _bake_blend_surface(surface, relief, near_idx, obj_lo, obj_hi, P_c, t1, t2, n_floor, tile, clip_margin)
    return dict(
        n_floor=tuple(float(v) for v in n_floor),
        n_off=float(-np.dot(P_c, n_floor)),
        P_c=tuple(float(v) for v in P_c),
        tu_vec=tuple(float(v) for v in tu_vec), tu_off=tu_off,
        tv_vec=tuple(float(v) for v in tv_vec), tv_off=tv_off,
        mu_vec=tuple(float(v) for v in mu_vec), mu_off=mu_off,
        mv_vec=tuple(float(v) for v in mv_vec), mv_off=mv_off,
        uv_lo=tuple(float(v) for v in uv_lo), uv_hi=tuple(float(v) for v in uv_hi), uv_pad=uv_pad,
        curved=bool(surf_map is not None),
        t1=tuple(float(v) for v in t1), t2=tuple(float(v) for v in t2),
        surf_map=surf_map,
        depth=float(depth),
        grain_size=_estimate_grain_size(surface, relief),
    )


def _sample_channel(t, img, uv, ext, ch=None):
    """Samples 'img' at 'uv', optionally extracting RGB channel 'ch' (0..2) for packed ARM/ORM maps."""
    col = t.named('ShaderNodeTexImage', {'Vector': uv}, image=img, extension=ext).outputs['Color']
    if ch is None:
        return col
    return t.node('ShaderNodeSeparateColor', col).outputs[['Red', 'Green', 'Blue'][ch]]


def _build_blend_group(floor_material, proj, maps):
    """Builds or updates 'Hewn Contact Blend <floor_material.name>': evaluates exact height above the floor's carved
    relief at Position (Hewn.Hit Position for SPOM objects, Geometry.Position for plain meshes), uses exact local
    Voronoi grain normals (zero world-origin bias, front-hemisphere guaranteed), organic banked contact collar +
    clustered angular grains + SPOM crevice settlement, respects Floor Cut & Clip Margin, preserves order-independent
    Slope Min via Base Normal, and blends Base Color (with floor AO), Roughness, Specular, Metallic, Coat & Normal."""
    name = BLEND_GROUP_PREFIX + floor_material.name
    default_h = float(np.clip(0.24 * proj['depth'], 0.010, 0.055)) if proj['depth'] > 0 else BLEND_DEFAULTS['height']
    inputs = [
        ('Position', 'Vector'),
        ('Base Color', 'Color', (0.5, 0.5, 0.5, 1.0)),
        ('Roughness', 'Float', 0.5),
        ('Specular', 'Float', 0.5),
        ('Metallic', 'Float', 0.0),
        ('Coat Weight', 'Float', 0.0),
        ('Normal', 'Vector'),
        ('Base Normal', 'Vector'),
        ('Cavity', 'Float', 0.0),
        ('Blend Height', 'Float', default_h),
        ('Coverage', 'Float', BLEND_DEFAULTS['coverage']),
        ('Grain Size', 'Float', proj['grain_size']),
        ('Slope Min', 'Float', BLEND_DEFAULTS['slope_min']),
        ('Depth', 'Float', proj['depth']),
        ('Smooth', 'Float', 0.0), ('Fill Color', 'Color', (0.18, 0.18, 0.18, 1.0)),
    ]
    outputs = [
        ('Base Color', 'Color'),
        ('Roughness', 'Float'),
        ('Specular', 'Float'),
        ('Metallic', 'Float'),
        ('Coat Weight', 'Float'),
        ('Normal', 'Vector'),
        ('Mask', 'Float'),
        ('Height Above Relief', 'Float'),
    ]
    # Reuse existing node group socket interface when it matches so rebuilding NEVER drops external links
    nt = bpy.data.node_groups.get(name)
    in_sig = [(n, 'NodeSocket' + ty) for n, ty, *_ in inputs]
    out_sig = [(n, 'NodeSocket' + ty) for n, ty in outputs]
    same_iface = False
    if nt is not None:
        cur_in = [(s.name, s.socket_type) for s in nt.interface.items_tree if s.in_out == 'INPUT']
        cur_out = [(s.name, s.socket_type) for s in nt.interface.items_tree if s.in_out == 'OUTPUT']
        same_iface = (cur_in == in_sig and cur_out == out_sig)
    if same_iface:
        nt.nodes.clear()
        for socket_name, _, *default in inputs:
            if default:
                nt.interface.items_tree[socket_name].default_value = default[0]
        t = module_pom._Tree(nt)
        i, o = t.node('NodeGroupInput').outputs, t.node('NodeGroupOutput').inputs
    else:
        t, i, o = module_pom._new_group(name, inputs, outputs)
    for sock_name, lo, hi in (('Blend Height', 0.0, 1.0), ('Coverage', 0.0, 1.0), ('Smooth', 0.0, 1.0),
                              ('Grain Size', 0.001, 0.2), ('Slope Min', -1.0, 1.0),
                              ('Depth', 0.0, 1.0), ('Cavity', 0.0, 1.0)):
        sock = t.nt.interface.items_tree[sock_name]
        sock.min_value, sock.max_value = lo, hi

    P = i['Position']
    n_floor = proj['n_floor']
    with t.section('1. Floor Projection & Height', col=0, row=0, color='setup'):
        # Per-floor per-instance isolation: only objects touching THIS floor receive this floor's blending
        gate = t.node('ShaderNodeAttribute', attribute_type='OBJECT',
                      attribute_name=_blend_attr(floor_material)).outputs['Fac']

        # World -> floor texture UV, exact normal distance d_mesh, and exact floor footprint mask
        surf = proj.get('surf_map')
        if surf is not None:
            dp = t.vmath('SUBTRACT', P, proj['P_c'])
            x1 = t.vmath('DOT_PRODUCT', dp, proj['t1'])
            x2 = t.vmath('DOT_PRODUCT', dp, proj['t2'])
            z_p = t.vmath('DOT_PRODUCT', dp, n_floor)
            sx = t.math('MULTIPLY', t.math('SUBTRACT', x1, surf['origin'][0]), surf['inv_size'][0])
            sy = t.math('MULTIPLY', t.math('SUBTRACT', x2, surf['origin'][1]), surf['inv_size'][1])
            uv_surf = t.node('ShaderNodeCombineXYZ', sx, sy, 0.0).outputs[0]
            surf_lin = t.named('ShaderNodeTexImage', {'Vector': uv_surf},
                               image=surf['image'], extension='CLIP', interpolation='Linear', label='Surface Map')
            s_rgb = t.node('ShaderNodeSeparateColor', surf_lin.outputs['Color']).outputs
            s_alpha = surf_lin.outputs['Alpha']
            z_mesh = t.math('MULTIPLY_ADD', s_rgb['Red'], surf['z_span'], surf['z_min'])
            cos_n = t.math('MAXIMUM', s_alpha, 0.25)
            d_mesh = t.math('MULTIPLY', t.math('SUBTRACT', z_p, z_mesh), cos_n)
            in_bounds = t.named('ShaderNodeMapRange', {
                'Value': s_alpha, 'From Min': 0.05, 'From Max': 0.14, 'To Min': 0.0, 'To Max': 1.0,
            }, interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
            if surf['has_uv_seam']:
                surf_uv_node = t.named('ShaderNodeTexImage', {'Vector': uv_surf},
                                       image=surf['image'], extension='CLIP', interpolation='Closest', label='Surface UV')
                uv_rgb = t.node('ShaderNodeSeparateColor', surf_uv_node.outputs['Color']).outputs
            else:
                uv_rgb = s_rgb
            u_tex = t.math('MULTIPLY_ADD', uv_rgb['Green'], surf['u_span'], surf['u_min'])
            v_tex = t.math('MULTIPLY_ADD', uv_rgb['Blue'], surf['v_span'], surf['v_min'])
            uv_floor = t.node('ShaderNodeCombineXYZ', u_tex, v_tex, 0.0).outputs[0]
        else:
            d_mesh = t.math('ADD', t.vmath('DOT_PRODUCT', P, n_floor), proj['n_off'])
            u_tex = t.math('ADD', t.vmath('DOT_PRODUCT', P, proj['tu_vec']), proj['tu_off'])
            v_tex = t.math('ADD', t.vmath('DOT_PRODUCT', P, proj['tv_vec']), proj['tv_off'])
            uv_floor = t.node('ShaderNodeCombineXYZ', u_tex, v_tex, 0.0).outputs[0]
            pad_u, pad_v = proj.get('uv_pad', (0.005, 0.005))
            u_m = t.math('ADD', t.vmath('DOT_PRODUCT', P, proj['mu_vec']), proj['mu_off'])
            v_m = t.math('ADD', t.vmath('DOT_PRODUCT', P, proj['mv_vec']), proj['mv_off'])
            lo_u, hi_u = proj['uv_lo'][0] - pad_u, proj['uv_hi'][0] + pad_u
            lo_v, hi_v = proj['uv_lo'][1] - pad_v, proj['uv_hi'][1] + pad_v
            if not maps['tile']:
                cm = maps.get('clip_margin', 0.0)
                lo_u, hi_u = max(lo_u, cm), min(hi_u, 1.0 - cm)
                lo_v, hi_v = max(lo_v, cm), min(hi_v, 1.0 - cm)
            in_u = t.math('MULTIPLY', t.math('GREATER_THAN', u_m, lo_u), t.math('LESS_THAN', u_m, hi_u))
            in_v = t.math('MULTIPLY', t.math('GREATER_THAN', v_m, lo_v), t.math('LESS_THAN', v_m, hi_v))
            in_bounds = t.math('MULTIPLY', in_u, in_v)

        # Exact height above the floor's carved relief: d_mesh + (1 - h_floor(uv)) * Depth
        ext = 'REPEAT' if maps['tile'] else 'EXTEND'
        h_node = t.named('ShaderNodeTexImage', {'Vector': uv_floor}, image=maps['height'], extension=ext, label='Floor Height')
        h_floor = h_node.outputs['Color']
        h_above = t.math('MULTIPLY_ADD', t.math('SUBTRACT', 1.0, h_floor), i['Depth'], d_mesh)
        t.set(o['Height Above Relief'], h_above)

        # Respect Floor Cut so transparent cutouts never produce ghost blending in open void
        floor_cut = float(maps.get('floor_cut', 0.0))
        if floor_cut > 1e-5:
            cut_ok = t.named('ShaderNodeMapRange', {
                'Value': h_floor, 'From Min': floor_cut - 0.01, 'From Max': floor_cut + 0.01,
                'To Min': 0.0, 'To Max': 1.0,
            }, clamp=True).outputs['Result']
            in_bounds = t.math('MULTIPLY', in_bounds, cut_ok)

    with t.section('2. Slope & Breakup Noise', col=1, row=0, color='ray'):
        # Order-independent two-regime slope gating using unmodified Base Normal (+ Cavity boost for steep crevices):
        # - Smooth vertical POM stone cliffs / glossy vertical posts stay clean at default Slope Min (zero vertical combing!)
        # - Recessed mortar joints & crevices (Cavity > 0) trap banked fine sediment even on steeper brick/stone flanks
        # - Overhangs (dot < 0) strictly shed; lowering Slope Min allows wet/sticky sediment on smooth verticals
        n_in = t.vmath('NORMALIZE', i['Normal'])
        n_base = t.vmath('NORMALIZE', i['Base Normal'])
        geo_n = t.vmath('NORMALIZE', t.node('ShaderNodeNewGeometry').outputs['Normal'])
        n_dot = t.vmath('DOT_PRODUCT', n_base, n_floor)
        n_dot_eff = t.math('MULTIPLY_ADD', i['Cavity'], 0.30, n_dot)
        slope_coarse = t.named('ShaderNodeMapRange', {
            'Value': n_dot_eff,
            'From Min': t.math('SUBTRACT', i['Slope Min'], 0.15),
            'From Max': t.math('ADD', i['Slope Min'], 0.25),
            'To Min': 0.0, 'To Max': 1.0,
        }, interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
        no_overhang = t.named('ShaderNodeMapRange', {
            'Value': n_dot,
            'From Min': t.math('MINIMUM', -0.15, t.math('SUBTRACT', i['Slope Min'], 0.35)),
            'From Max': t.math('MINIMUM', 0.0, t.math('SUBTRACT', i['Slope Min'], 0.10)),
            'To Min': 0.0, 'To Max': 1.0,
        }, interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
        collar_slope_raw = t.named('ShaderNodeMapRange', {
            'Value': n_dot_eff,
            'From Min': t.math('SUBTRACT', i['Slope Min'], 0.28),
            'From Max': t.math('ADD', i['Slope Min'], 0.06),
            'To Min': 0.0, 'To Max': 1.0,
        }, interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
        slope_collar = t.math('MULTIPLY', collar_slope_raw, no_overhang)

        # Organic multi-scale breakup + crevice/mortar-joint boost (Cavity from Hewn relief depth)
        grain_safe = t.math('MAXIMUM', i['Grain Size'], 1e-4)
        scale_coarse = t.math('DIVIDE', 1.0, grain_safe)
        n_macro_node = t.named('ShaderNodeTexNoise', {
            'Vector': P, 'Scale': t.math('MULTIPLY', scale_coarse, 0.22), 'Detail': 3.5, 'Roughness': 0.62,
        }, noise_dimensions='3D')
        n_macro = n_macro_node.outputs['Fac']
        n_micro_node = t.named('ShaderNodeTexNoise', {
            'Vector': P, 'Scale': t.math('MULTIPLY', scale_coarse, 1.25), 'Detail': 3.0, 'Roughness': 0.65,
        }, noise_dimensions='3D')
        n_micro = n_micro_node.outputs['Fac']
        # Domain-warp Voronoi coordinates for angular crushed-grit shapes instead of uniform polka-dot circles
        warp_vec = t.scale(t.vmath('SUBTRACT', n_micro_node.outputs['Color'], (0.5, 0.5, 0.5)),
                           t.math('MULTIPLY', grain_safe, 0.45))
        P_warp = t.vmath('ADD', P, warp_vec)

        # Effective height (crevices/mortar joints trap loose sand & grit higher than protruding faces)
        h_eff = t.math('MULTIPLY', t.math('MAXIMUM', i['Blend Height'], 1e-5),
                       t.math('MULTIPLY_ADD', i['Cavity'], 0.70, 1.0))
        neg_lim = t.math('MULTIPLY', t.math('MAXIMUM', 0.01, t.math('MULTIPLY', i['Depth'], 0.25)), -1.0)
        in_h = t.math('MULTIPLY', t.math('GREATER_THAN', h_above, neg_lim),
                      t.math('GREATER_THAN', i['Blend Height'], 1e-5))
        h_norm = t.math('DIVIDE', t.math('MAXIMUM', h_above, 0.0), h_eff)
        # Smooth: height above the level of the floor's stone tops, not above its relief (the limit of the band would
        # trace each stone and joint under it up the object: arcs, combing along a carved wall whose hits lie at many
        # depths)
        h_smooth = t.math('DIVIDE', t.math('MAXIMUM', t.math(
            'MULTIPLY_ADD', i['Depth'], 1.0 - maps.get('top_h', 1.0), d_mesh), 0.0), h_eff)

    with t.section('3. Collar, Grains & Smooth Mask', col=2, row=0, color='contact'):
        # Regime A: organic banked fine-sediment collar with bold bays & peninsulas (never an even ribbon)
        cov_on = t.named('ShaderNodeMapRange', {
            'Value': i['Coverage'], 'From Min': 0.0, 'From Max': 0.08, 'To Min': 0.0, 'To Max': 1.0,
        }, clamp=True).outputs['Result']
        macro_bay = t.named('ShaderNodeMapRange', {
            'Value': n_macro, 'From Min': 0.24, 'From Max': 0.76, 'To Min': 0.18, 'To Max': 1.38,
        }, interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
        collar_top = t.math('MULTIPLY',
                            t.math('MULTIPLY', t.math('MULTIPLY_ADD', i['Coverage'], 0.42, 0.24), slope_collar),
                            t.math('MULTIPLY', macro_bay, t.math('MULTIPLY_ADD', n_micro, 0.55, 0.65)))
        collar_on = t.named('ShaderNodeMapRange', {
            'Value': collar_top, 'From Min': 0.0, 'From Max': 0.045, 'To Min': 0.0, 'To Max': 1.0,
        }, clamp=True).outputs['Result']
        collar_mask = t.math('MULTIPLY', t.named('ShaderNodeMapRange', {
            'Value': h_norm,
            'From Min': t.math('ADD', collar_top, 0.045),
            'From Max': t.math('SUBTRACT', collar_top, 0.045),
            'To Min': 0.0, 'To Max': 1.0,
        }, clamp=True).outputs['Result'], t.math('MULTIPLY', cov_on, collar_on))

        # Regime B: clustered angular coarse loose grains + anti-aliased fine grit + micro contact-AO rim
        vor = t.named('ShaderNodeTexVoronoi', {'Vector': P_warp, 'Scale': scale_coarse, 'Randomness': 1.0},
                      voronoi_dimensions='3D', feature='F1', distance='EUCLIDEAN')
        v_col = t.node('ShaderNodeSeparateColor', vor.outputs['Color']).outputs
        cid = v_col['Red']
        r_max = t.lerp(0.42, 0.62, i['Coverage'])
        grain_disc = t.named('ShaderNodeMapRange', {
            'Value': vor.outputs['Distance'],
            'From Min': t.math('SUBTRACT', r_max, 0.028),
            'From Max': t.math('ADD', r_max, 0.028),
            'To Min': 1.0, 'To Max': 0.0,
        }, clamp=True).outputs['Result']
        cluster = t.named('ShaderNodeMapRange', {
            'Value': n_macro, 'From Min': 0.22, 'From Max': 0.78, 'To Min': 0.0, 'To Max': 1.0,
        }, interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
        h_decay = t.named('ShaderNodeMapRange', {
            'Value': h_norm, 'From Min': 0.0, 'From Max': 1.0, 'To Min': 1.0, 'To Max': 0.0,
        }, interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
        prob = t.math('MULTIPLY',
                      t.math('MULTIPLY', t.math('MULTIPLY', i['Coverage'], slope_coarse), h_decay),
                      t.math('MULTIPLY_ADD', cluster, 2.3, 0.55))
        grain_alive = t.math('LESS_THAN', cid, prob)
        grains = t.math('MULTIPLY', grain_disc, grain_alive)

        # Micro contact-AO shadow ring right outside each surviving coarse grain (grounds pebbles onto rock!)
        ring_outer = t.named('ShaderNodeMapRange', {
            'Value': vor.outputs['Distance'],
            'From Min': r_max, 'From Max': t.math('ADD', r_max, 0.14), 'To Min': 1.0, 'To Max': 0.0,
        }, interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
        grain_ring = t.math('MULTIPLY',
                            t.math('MULTIPLY', ring_outer, t.math('SUBTRACT', 1.0, grain_disc)),
                            t.math('MULTIPLY', grain_alive, t.math('MULTIPLY', t.math('MULTIPLY', in_h, in_bounds), gate)),
                            clamp=True)
        ring_ao = t.math('MULTIPLY_ADD', grain_ring, -0.38, 1.0)

        # Anti-aliased fine grit (1.8x coarse scale avoids sub-pixel TV-static stippling on 3 mm sand)
        scale_fine = t.math('MULTIPLY', scale_coarse, 1.8)
        vor_f = t.named('ShaderNodeTexVoronoi', {'Vector': P_warp, 'Scale': scale_fine, 'Randomness': 1.0},
                        voronoi_dimensions='3D', feature='F1', distance='EUCLIDEAN')
        cid_f = t.node('ShaderNodeSeparateColor', vor_f.outputs['Color']).outputs['Red']
        fine_disc = t.named('ShaderNodeMapRange', {
            'Value': vor_f.outputs['Distance'], 'From Min': 0.42, 'From Max': 0.52, 'To Min': 1.0, 'To Max': 0.0,
        }, clamp=True).outputs['Result']
        h_fine = t.named('ShaderNodeMapRange', {
            'Value': h_norm, 'From Min': 0.0, 'From Max': 0.65, 'To Min': 1.0, 'To Max': 0.0,
        }, interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
        slope_fine = t.math('MAXIMUM', slope_coarse, t.math('MULTIPLY', slope_collar, 0.55))
        prob_f = t.math('MULTIPLY',
                        t.math('MULTIPLY', t.math('MULTIPLY', i['Coverage'], slope_fine), h_fine),
                        t.math('MULTIPLY_ADD', cluster, 1.8, 0.50))
        fines = t.math('MULTIPLY', fine_disc, t.math('LESS_THAN', cid_f, prob_f))

        raw_mask = t.math('MULTIPLY', t.math('MAXIMUM', collar_mask, t.math('MAXIMUM', grains, fines)),
                          t.math('MULTIPLY', in_h, in_bounds))
        mask = t.math('MULTIPLY', raw_mask, gate, clamp=True)
        # Smooth: the floor's material up to Blend Height x (0.3 .. 1.7, noise; h_eff: higher in crevices) above its
        # relief, then the object's own within the last third: a broken limit, not a gradient. No slope gate, no
        # Coverage, and no lower limit (the object's sunk part seen between the stones is floor too)
        reach = t.math('MULTIPLY', h_smooth, t.math('DIVIDE', 1.0, t.math('MULTIPLY_ADD', t.math(
            'MULTIPLY_ADD', n_micro, 0.3, t.math('MULTIPLY', n_macro, 0.7)), 1.4, 0.3)))
        reach = t.math('MULTIPLY', reach, t.lerp(1.6, 0.6, i['Cavity']))  # its ridges stand clear, its hollows fill
        fade = t.named('ShaderNodeMapRange', {
            'Value': reach, 'From Min': 0.3, 'From Max': 1.0, 'To Min': 1.0, 'To Max': 0.0,
        }, interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
        smooth_mask = t.math('MULTIPLY', fade, t.math('MULTIPLY', t.math(
            'MULTIPLY', t.math('GREATER_THAN', i['Blend Height'], 1e-5), in_bounds), gate), clamp=True)
        mask = t.lerp(mask, smooth_mask, i['Smooth'])
        t.set(o['Mask'], mask)

    with t.section('4. Floor PBR Sampling', col=3, row=0, color='pbr'):
        # Coherent multi-channel floor PBR:
        # Mix toward the floor's interstitial matrix palette over high solid stone/cobble peaks so bright cobbles never
        # paint white frosting onto dark objects, then apply floor AO and subtle per-grain luminance variation.
        if maps['color'] is not None:
            fl_col = t.named('ShaderNodeTexImage', {'Vector': uv_floor}, image=maps['color'], extension=ext,
                             label='Floor Color').outputs['Color']
            if maps.get('color_detail') is not None:
                det = t.named('ShaderNodeTexImage', {'Vector': uv_floor}, image=maps['color_detail'], extension=ext,
                              label='Floor Detail').outputs['Color']
                fl_col = t.scale(fl_col, t.math('MULTIPLY', det, 2.0))
            if maps.get('matrix_col') is not None:
                high_stone = t.named('ShaderNodeMapRange', {
                    'Value': h_floor, 'From Min': 0.55, 'From Max': 0.85, 'To Min': 0.0, 'To Max': 0.65,
                }, interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
                fl_col = module_pom._vlerp(t, fl_col, maps['matrix_col'][:3], high_stone)
        else:
            fl_col = (0.35, 0.32, 0.28, 1.0)
        fl_ao = 1.0
        if maps.get('ao') is not None and maps.get('ao_strength', 1.0) > 1e-4:
            ao_tex = _sample_channel(t, maps['ao'], uv_floor, ext, maps.get('ao_ch'))
            fl_ao = t.lerp(1.0, ao_tex, maps['ao_strength'])
            fl_col = t.scale(fl_col, fl_ao)
        grain_tint = t.math('MULTIPLY_ADD', v_col['Green'], 0.16, 0.92)
        # Smooth: not the floor's texture (its stones would show through the object as through glass, or smear up a
        # wall) but its fill colour, carrying the object's own light and dark (Base Color against its Fill Color): the
        # object reads as dusted with the floor, its detail kept. The floor does the same the other way (_floor_side),
        # so at SMOOTH_COLOR 0.5 both reach the mean of the two fills at the seam, each with its own detail
        luma = (0.2126, 0.7152, 0.0722)
        detail = t.math('DIVIDE', t.vmath('DOT_PRODUCT', i['Base Color'], luma),
                        t.math('MAXIMUM', t.vmath('DOT_PRODUCT', i['Fill Color'], luma), 1e-3))
        detail = t.math('MINIMUM', t.math('MAXIMUM', detail, 0.4), 2.0)
        fl_fill = (maps.get('mean_col') or (0.35, 0.32, 0.28))[:3]
        fl_col = module_pom._vlerp(t, t.scale(fl_col, grain_tint), t.scale(fl_fill, detail), i['Smooth'])

        if maps['roughness'] is not None:
            fl_rough = _sample_channel(t, maps['roughness'], uv_floor, ext, maps.get('rough_ch'))
        else:
            fl_rough = maps['rough_val']
        fl_rough = t.math('ADD', fl_rough, t.lerp(0.04, 0.0, i['Smooth']), clamp=True)
        fl_spec = t.math('MULTIPLY', fl_ao, t.lerp(0.35, 0.5, i['Smooth']))  # (0.5 x AO: module_pom's own Specular)

    with t.section('5. Grain & Seam Normals', col=3, row=1, color='edges'):
        # Exact local world-space spherical-cap grain normal anchored to Geometry.Normal (NOT tangent-space normal map):
        # Guarantees 0.0000% backfacing normals even inside deep normal-mapped crevices/mortar joints!
        d_c = t.scale(t.vmath('SUBTRACT', P_warp, vor.outputs['Position']), scale_coarse)
        d_f = t.scale(t.vmath('SUBTRACT', P_warp, vor_f.outputs['Position']), scale_fine)
        d_local = module_pom._vlerp(t, t.scale(d_f, 0.35), t.scale(d_c, 0.58), grains)
        geo_up = t.math('MAXIMUM', t.vmath('DOT_PRODUCT', geo_n, n_floor), 0.0)
        n_ref = t.vmath('NORMALIZE', module_pom._vlerp(
            t, geo_n, n_floor, t.math('MULTIPLY', t.math('MULTIPLY', slope_coarse, geo_up), 0.30)))
        d_tan = t.vmath('SUBTRACT', d_local, t.scale(n_ref, t.vmath('DOT_PRODUCT', d_local, n_ref)))
        n_grain = t.vmath('NORMALIZE', t.vmath('ADD', n_ref, d_tan))

    with t.section('6. Final Mix & Output', col=4, row=0, color='output'):
        ring_ao = t.lerp(ring_ao, 1.0, i['Smooth'])
    with t.section('5. Grain & Seam Normals', col=3, row=1, color='edges'):
        n_grain = module_pom._vlerp(t, n_grain, n_floor, i['Smooth'])  # smooth: lit as the floor at the seam
    with t.section('6. Final Mix & Output', col=4, row=0, color='output'):
        obj_col = t.scale(i['Base Color'], ring_ao)
        obj_spec = t.math('MULTIPLY', i['Specular'], ring_ao)
        # Smooth: the colour goes SMOOTH_COLOR of the way only (a light floor on a dark rock would read as a painted
        # band), darkened towards the seam (dirt and occlusion gather in a junction); roughness and specular all the way
        col_mask = t.math('MULTIPLY', mask, t.lerp(1.0, SMOOTH_COLOR, i['Smooth']))
        blended_col = module_pom._vlerp(t, obj_col, fl_col, col_mask)
        smooth_dim = t.math('MULTIPLY_ADD', t.math('MULTIPLY', mask, i['Smooth']), -0.5 * SMOOTH_DARKEN, 1.0)
        t.set(o['Base Color'], t.scale(blended_col, smooth_dim))
        t.set(o['Roughness'], t.lerp(i['Roughness'], fl_rough, mask))
        t.set(o['Specular'], t.lerp(obj_spec, fl_spec, mask))
        t.set(o['Metallic'], t.lerp(i['Metallic'], 0.0, mask))
        t.set(o['Coat Weight'], t.lerp(i['Coat Weight'], 0.0, mask))
    with t.section('5. Grain & Seam Normals', col=3, row=1, color='edges'):
        # Smooth: the seam shows by its light before its colour (an upright face against a lit floor), so towards it
        # the object is lit as the floor: its face's normal swapped for the floor's, its relief (shading normal against
        # the face's) kept on top, clamped strictly inside the geometric front hemisphere so Cycles never blacks out.
        nf_dot = t.vmath('DOT_PRODUCT', n_floor, geo_n)
        nf_push = t.math('MAXIMUM', t.math('SUBTRACT', 0.25, nf_dot), 0.0)
        n_target = t.vmath('NORMALIZE', t.vmath('MULTIPLY_ADD', geo_n, nf_push, n_floor))
        n_in_tan = t.vmath('SUBTRACT', n_in, t.scale(geo_n, t.vmath('DOT_PRODUCT', n_in, geo_n)))
        d_proj = t.scale(t.vmath('SUBTRACT', n_in_tan, t.scale(n_target, t.vmath('DOT_PRODUCT', n_in_tan, n_target))),
                         t.math('MULTIPLY_ADD', mask, -0.45, 1.0))
        n_goal = t.vmath('NORMALIZE', t.vmath('ADD', n_target, d_proj))
        n_mix = t.vmath('NORMALIZE', module_pom._vlerp(t, n_in, n_goal, mask))
        n_push = t.math('MAXIMUM', t.math('SUBTRACT', 0.20, t.vmath('DOT_PRODUCT', n_mix, geo_n)), 0.0)
        n_lit = t.vmath('NORMALIZE', t.vmath('MULTIPLY_ADD', geo_n, n_push, n_mix))
    with t.section('6. Final Mix & Output', col=4, row=0, color='output'):
        t.set(o['Normal'], t.vmath('NORMALIZE', module_pom._vlerp(
            t, module_pom._vlerp(t, n_in, n_grain, mask), n_lit, i['Smooth'])))
    t.layout()
    t.nt.update_tag()
    return t.nt


def _find_object_bsdfs(material):
    """All active Principled BSDF nodes reachable from the material's active Material Output (never unused BSDFs)."""
    if material is None or not material.use_nodes or material.node_tree is None:
        return []
    nt = material.node_tree
    out = next((n for n in nt.nodes if n.bl_idname == 'ShaderNodeOutputMaterial' and n.is_active_output), None)
    if out is None or not out.inputs['Surface'].is_linked:
        return []
    found, seen = [], set()
    todo = [module_pom.upstream(out.inputs['Surface'])]
    while todo:
        sock = todo.pop()
        if sock is None or sock.node.name in seen:
            continue
        seen.add(sock.node.name)
        n = sock.node
        if n.bl_idname == 'ShaderNodeBsdfPrincipled':
            found.append(n)
            continue
        for inp in n.inputs:
            if inp.is_linked:
                todo.append(module_pom.upstream(inp))
    return found


def _find_object_bsdf(material):
    """First active Principled BSDF of a contact object's material, or None."""
    bsdfs = _find_object_bsdfs(material)
    return bsdfs[0] if bsdfs else None


def _ensure_geo_node(nodes, blend):
    geo = nodes.get(BLEND_GEO)
    if geo is None:
        geo = nodes.new('ShaderNodeNewGeometry')
        geo.name = geo.label = BLEND_GEO
        geo.location = (blend.location[0] - 220, blend.location[1] + 80)
    return geo


def _original_normal_socket(bsdf, nodes, blend):
    """Finds the unmodified pre-blend object shading normal feeding 'bsdf' (so chained floors share Base Normal)."""
    cur = module_pom.upstream(bsdf.inputs['Normal']) if 'Normal' in bsdf.inputs else None
    seen = set()
    while cur is not None and _is_blend_node(cur.node) and cur.node.name not in seen:
        seen.add(cur.node.name)
        if 'Base Normal' in cur.node.inputs and cur.node.inputs['Base Normal'].is_linked:
            return module_pom.upstream(cur.node.inputs['Base Normal'])
        if 'Normal' in cur.node.inputs and cur.node.inputs['Normal'].is_linked:
            cur = module_pom.upstream(cur.node.inputs['Normal'])
        else:
            cur = None
    if cur is not None:
        return cur
    return _ensure_geo_node(nodes, blend).outputs['Normal']


def _is_wired_to_bsdf(blend, bsdf):
    """True only if 'blend' sits in the live Base Color and Normal chain feeding 'bsdf'."""
    for b_name, bsdf_name in (('Base Color', 'Base Color'), ('Normal', 'Normal')):
        if b_name not in blend.outputs or bsdf_name not in bsdf.inputs:
            continue
        cur = module_pom.upstream(bsdf.inputs[bsdf_name])
        seen, hit = set(), False
        while cur is not None and _is_blend_node(cur.node) and cur.node.name not in seen:
            seen.add(cur.node.name)
            if cur.node == blend:
                hit = True
                break
            cur = module_pom.upstream(cur.node.inputs[b_name]) if b_name in cur.node.inputs else None
        if not hit:
            return False
    return True


def _splice_blend_single(nt, bsdf, floor_material, group, settings, idx):
    """Splices or updates a single Contact Blend node before 'bsdf'."""
    nodes, links = nt.nodes, nt.links
    node_name = _blend_node_name(floor_material, idx)
    blend = nodes.get(node_name)
    if blend is None and idx == 0:
        blend = find_blend_node(nt, floor_material)
    is_new = blend is None
    if is_new:
        for prev_b in find_blend_nodes(nt):
            prev_b.location = (prev_b.location[0] - 260, prev_b.location[1])
        blend = nodes.new('ShaderNodeGroup')
        blend.name = blend.label = node_name
        blend.location = (bsdf.location[0] - 260, bsdf.location[1])
        blend.width = 210
        blend.node_tree = group
    elif blend.node_tree != group:
        blend.node_tree = group

    # Wire Position (SPOM Hit Position, upgrading legacy 0.3.x/0.4.0 groups cleanly) & Cavity
    obj_pom = module_pom.find_node(nt)
    if obj_pom is not None:
        module_pom.ensure_hit_position(obj_pom)
    if obj_pom is not None and 'Hit Position' in obj_pom.outputs:
        pos_sock = obj_pom.outputs['Hit Position']
    else:
        pos_sock = _ensure_geo_node(nodes, blend).outputs['Position']
    for lk in list(blend.inputs['Position'].links):
        links.remove(lk)
    links.new(pos_sock, blend.inputs['Position'])

    if 'Cavity' in blend.inputs:
        for lk in list(blend.inputs['Cavity'].links):
            links.remove(lk)
        if obj_pom is not None and 'Cavity' in obj_pom.outputs:
            links.new(obj_pom.outputs['Cavity'], blend.inputs['Cavity'])
        else:
            blend.inputs['Cavity'].default_value = 0.0

    # Wire Base Normal from the unmodified object shading normal (order-independent Slope Min in multi-floor chains)
    base_n_sock = _original_normal_socket(bsdf, nodes, blend)
    if 'Base Normal' in blend.inputs:
        for lk in list(blend.inputs['Base Normal'].links):
            links.remove(lk)
        links.new(base_n_sock, blend.inputs['Base Normal'])

    if is_new or not _is_wired_to_bsdf(blend, bsdf):
        for b_name, bsdf_name in BLEND_CHANNELS:
            if b_name not in blend.inputs or b_name not in blend.outputs or bsdf_name not in bsdf.inputs:
                continue
            dst = bsdf.inputs[bsdf_name]
            src = blend.inputs[b_name]
            # Avoid self-loop if partially wired on re-splice
            if dst.is_linked and dst.links[0].from_node == blend:
                continue
            for lk in list(src.links):
                links.remove(lk)
            if dst.is_linked:
                orig_from = dst.links[0].from_socket
                for lk in list(dst.links):
                    links.remove(lk)
                links.new(orig_from, src)
                if b_name == 'Normal':
                    blend['spom_normal_unlinked'] = 0
            else:
                if b_name == 'Normal':
                    links.new(_ensure_geo_node(nodes, blend).outputs['Normal'], src)
                    blend['spom_normal_unlinked'] = 1
                else:
                    src.default_value = dst.default_value[:] if hasattr(dst.default_value, '__len__') else dst.default_value
            links.new(blend.outputs[b_name], dst)
        blend['spom_floor_group'] = group.name
    else:
        # Ensure newly added channels (Metallic / Coat Weight) are wired when upgrading an older blend node
        for b_name, bsdf_name in (('Metallic', 'Metallic'), ('Coat Weight', 'Coat Weight')):
            if b_name in blend.inputs and b_name in blend.outputs and bsdf_name in bsdf.inputs:
                if not blend.outputs[b_name].is_linked:
                    dst = bsdf.inputs[bsdf_name]
                    src = blend.inputs[b_name]
                    if dst.is_linked and dst.links[0].from_node != blend:
                        orig_from = dst.links[0].from_socket
                        for lk in list(dst.links):
                            links.remove(lk)
                        links.new(orig_from, src)
                    elif not dst.is_linked:
                        src.default_value = dst.default_value
                    links.new(blend.outputs[b_name], dst)

    blend.inputs['Blend Height'].default_value = settings['height']
    blend.inputs['Coverage'].default_value = settings['coverage']
    blend.inputs['Grain Size'].default_value = (settings['grain_size'] if settings['grain_size'] > 0
                                                else group.interface.items_tree['Grain Size'].default_value)
    blend.inputs['Slope Min'].default_value = settings['slope_min']
    blend.inputs['Smooth'].default_value = 1.0 if settings.get('smooth') else 0.0
    blend.inputs['Fill Color'].default_value = (*settings.get('fill', (0.18, 0.18, 0.18)), 1.0)
    blend.inputs['Depth'].default_value = group.interface.items_tree['Depth'].default_value


def _splice_blend(material, floor_material, group, settings):
    """Non-destructively splices (or updates) per-floor Contact Blend node(s) before every active Principled BSDF."""
    bsdfs = _find_object_bsdfs(material)
    if not bsdfs:
        return False
    nt = material.node_tree
    settings = dict(settings, fill=_material_fill(material))
    for idx, bsdf in enumerate(bsdfs):
        _splice_blend_single(nt, bsdf, floor_material, group, settings, idx)
    nt.update_tag()
    material.update_tag()
    return True


def _unsplice_blend(material, floor_material=None):
    """Removes 'floor_material's Contact Blend node(s) (or all if None) from 'material', seamlessly reconnecting
    upstream inputs to downstream nodes or restoring Principled BSDF byte-identically."""
    if material is None or not material.use_nodes or material.node_tree is None:
        return
    nt = material.node_tree
    nodes, links = nt.nodes, nt.links
    targets = find_blend_nodes(nt, floor_material)
    if not targets:
        return
    channels = tuple(b for b, _ in BLEND_CHANNELS)
    for blend in targets:
        group = blend.node_tree
        for b_name in channels:
            if b_name not in blend.outputs or b_name not in blend.inputs:
                continue
            out_links = list(blend.outputs[b_name].links)
            dst_sockets = [lk.to_socket for lk in out_links]
            for lk in out_links:
                links.remove(lk)
            src = blend.inputs[b_name]
            was_unlinked_norm = (b_name == 'Normal' and bool(blend.get('spom_normal_unlinked')))
            up_sock = src.links[0].from_socket if src.is_linked else None
            # If user manually wired a non-BLEND_GEO normal into Blend.Normal, preserve it instead of dropping it
            if was_unlinked_norm and up_sock is not None and up_sock.node.name != BLEND_GEO:
                was_unlinked_norm = False
            val = None if src.is_linked else (src.default_value[:] if hasattr(src.default_value, '__len__') else src.default_value)
            for dst in dst_sockets:
                if was_unlinked_norm:
                    if _is_blend_node(dst.node):
                        if up_sock is not None:
                            links.new(up_sock, dst)
                        dst.node['spom_normal_unlinked'] = 1
                elif up_sock is not None:
                    links.new(up_sock, dst)
                elif val is not None:
                    dst.default_value = val
        nodes.remove(blend)
        if group is not None and group.users == 0:
            bpy.data.node_groups.remove(group)
    geo = nodes.get(BLEND_GEO)
    if geo is not None and not any(o.is_linked for o in geo.outputs):
        nodes.remove(geo)
    nt.update_tag()
    material.update_tag()


def _material_still_blended(material, floor_material=None, exclude=()):
    """True if any live scene object (not in 'exclude') using 'material' still carries this floor's blend gate
    (or any blend gate if floor_material is None)."""
    excl = set(exclude)
    attr = _blend_attr(floor_material) if floor_material is not None else 'spom_contact_blend'
    for o in bpy.data.objects:
        if o in excl or not o.users_scene or not o.get(attr):
            continue
        if any(slot.material == material for slot in o.material_slots):
            return True
    return False


def update_blend_params(floor, height=None, coverage=None, grain_size=None, slope_min=None):
    """Fast live parameter update: writes Blend Height / Coverage / Grain Size / Slope Min directly to existing
    Contact Blend sockets with zero mesh eval, zero 4K height read, zero FFT, and zero shader recompile."""
    floor_mat = bpy.data.materials.get(floor.get('spom_blend_mat', '')) or pom_material(floor)
    if floor_mat is None:
        return False
    grp = bpy.data.node_groups.get(BLEND_GROUP_PREFIX + floor_mat.name)
    if grp is None:
        return False
    settings = blend_settings(floor)
    if height is not None:
        settings['height'] = float(height)
        floor['spom_blend_height'] = settings['height']
    if coverage is not None:
        settings['coverage'] = float(coverage)
        floor['spom_blend_coverage'] = settings['coverage']
    if grain_size is not None:
        settings['grain_size'] = float(grain_size)
        floor['spom_blend_grain'] = settings['grain_size']
    if slope_min is not None:
        settings['slope_min'] = float(slope_min)
        floor['spom_blend_slope'] = settings['slope_min']
    # Smooth blend stays live while Blend Height fits inside the baked distance-field envelope
    fl_node = None
    if floor.get('spom_blend_smooth'):
        fl_node = floor_mat.node_tree.nodes.get(FLOOR_BLEND) if floor_mat.node_tree else None
        field_reach = float(floor.get('spom_blend_field_reach', 0.0))
        if settings['height'] > 1e-5 and (fl_node is None or 4.0 * settings['height'] > field_reach + 1e-6):
            return 0
    grain_val = (settings['grain_size'] if settings['grain_size'] > 0
                 else grp.interface.items_tree['Grain Size'].default_value)
    updated = 0
    for mat in bpy.data.materials:
        if mat is None or not mat.use_nodes or mat.node_tree is None:
            continue
        bnodes = find_blend_nodes(mat.node_tree, floor_mat)
        if not bnodes:
            continue
        for b in bnodes:
            if 'Blend Height' in b.inputs:
                b.inputs['Blend Height'].default_value = settings['height']
            if 'Coverage' in b.inputs:
                b.inputs['Coverage'].default_value = settings['coverage']
            if 'Grain Size' in b.inputs:
                b.inputs['Grain Size'].default_value = grain_val
            if 'Slope Min' in b.inputs:
                b.inputs['Slope Min'].default_value = settings['slope_min']
            if 'Smooth' not in b.inputs:  # group built before the smooth blend: rebuild (apply_blend)
                return 0
            b.inputs['Smooth'].default_value = 1.0 if settings.get('smooth') else 0.0
            updated += 1
        mat.node_tree.update_tag()
        mat.update_tag()
    if fl_node is not None and 'Blend Height' in fl_node.inputs:
        fl_node.inputs['Blend Height'].default_value = settings['height']
        floor_mat.node_tree.update_tag()
        floor_mat.update_tag()
    return updated > 0


def apply_blend(floor, objects, height=None, coverage=None, grain_size=None, slope_min=None, depsgraph=None):
    """Applies physically grounded loose-floor contact material blending to 'objects' standing on 'floor'.
    Supports exact curved/sculpted/circular/seamed floor projection, multi-BSDF materials, chaining multiple floors
    with order-independent Slope Min, and per-floor per-instance isolation."""
    material, objects = _checked(floor, objects, shared=False)
    # If floor's active Hewn material changed since last blend, cleanly remove the previous floor material's blend
    prev_mat_name = floor.get('spom_blend_mat')
    if prev_mat_name and prev_mat_name != material.name:
        remove_blend(floor, (), clear_floor_flag=False)
    relief = Relief(material)
    surface = _Surface(floor, material, depsgraph)
    if not len(surface.world):
        return None
    maps = _floor_maps(material)
    if maps['height'] is None:
        return None
    settings = blend_settings(floor)
    if height is not None:
        settings['height'] = float(height)
    if coverage is not None:
        settings['coverage'] = float(coverage)
    if grain_size is not None:
        settings['grain_size'] = float(grain_size)
    if slope_min is not None:
        settings['slope_min'] = float(slope_min)
    proj = _floor_projection(surface, relief, objects, depsgraph, maps=maps)
    group = _build_blend_group(material, proj, maps)
    # Drop any unused blend surface image when floor switched back to fast analytic flat projection
    if proj.get('surf_map') is None:
        old_surf = bpy.data.images.get(f'{material.name}_pom_blend_surf')
        if old_surf is not None and old_surf.users == 0:
            bpy.data.images.remove(old_surf)
    floor['spom_blend'] = True
    floor['spom_blend_mat'] = material.name
    floor['spom_blend_height'] = settings['height']
    floor['spom_blend_coverage'] = settings['coverage']
    floor['spom_blend_grain'] = settings['grain_size']
    floor['spom_blend_slope'] = settings['slope_min']
    # Clear blend flag on objects that were previously blended by this floor but are no longer touching
    prev = _alive_key(floor, 'spom_blend_objects')
    current_set = set(objects)
    dropped = [o for o in prev if o not in current_set]
    if dropped:
        remove_blend(floor, dropped, clear_floor_flag=False)
    attr = _blend_attr(material)
    blended = []
    for obj in objects:
        ok = False
        for slot in obj.material_slots:
            if slot.material is not None and slot.material != material:
                ok |= _splice_blend(slot.material, material, group, settings)
        if ok:
            obj[attr] = 1.0
            _sync_blend_summary(obj)
            # Refresh DATA along with OBJECT so Blender 5.3 render depsgraph keeps Subsurf / Geometry Nodes evaluated
            obj.update_tag(refresh={'OBJECT', 'DATA'})
            blended.append(obj)
    floor['spom_blend_objects'] = {str(k): o for k, o in enumerate(blended)}
    two_sided = _floor_side(floor, material, proj, blended, settings, depsgraph)
    return dict(proj=proj, blended=[o.name for o in blended], group=group.name, two_sided=two_sided)


def _image_mean_linear(img):
    """Subsampled mean linear RGB of a Blender image, cached on the image datablock."""
    if not _image_ok(img):
        return None
    w, h, ch = img.size[0], img.size[1], img.channels
    cs = getattr(img.colorspace_settings, 'name', 'sRGB')
    cache_key = f'{w}x{h}:{cs}'
    if img.get('spom_fill_key') == cache_key and 'spom_fill_col' in img:
        return tuple(float(c) for c in img['spom_fill_col'][:3])
    try:
        buf = np.empty(w * h * ch, np.float32)
        img.pixels.foreach_get(buf)
        arr = buf.reshape(h, w, ch)[..., :3]
        ny, nx = min(128, h), min(128, w)
        sub = arr[np.ix_(np.linspace(0, h - 1, ny).astype(np.int64),
                         np.linspace(0, w - 1, nx).astype(np.int64))].reshape(-1, 3).astype(np.float64)
        if cs == 'sRGB':
            sub = np.where(sub <= 0.04045, sub / 12.92, np.power(np.clip((sub + 0.055) / 1.055, 0.0, 1.0), 2.4))
        col = tuple(float(np.clip(c, 0.0, 10.0)) for c in sub.mean(0))
    except Exception:
        return None
    img['spom_fill_key'] = cache_key
    img['spom_fill_col'] = list(col)
    return col


def _eval_color_input(inp, depth=0):
    """Best-effort mean linear RGB of a Base Color input socket (unwrapping Contact Blend and simple colour ops)."""
    if inp is None or depth > 8:
        return None
    seen = set()
    while inp.is_linked:
        src = module_pom.upstream(inp)
        if src is None or src.node.name in seen:
            return None
        seen.add(src.node.name)
        if _is_blend_node(src.node) and 'Base Color' in src.node.inputs:
            inp = src.node.inputs['Base Color']
            continue
        node = src.node
        bt = node.bl_idname
        if bt == 'ShaderNodeTexImage':
            return _image_mean_linear(node.image)
        if bt == 'ShaderNodeRGB':
            return tuple(float(c) for c in node.outputs[0].default_value[:3])
        if bt == 'ShaderNodeHueSaturation':
            col = _eval_color_input(node.inputs.get('Color'), depth + 1)
            if col is None:
                return None
            val = float(node.inputs['Value'].default_value) if not node.inputs['Value'].is_linked else 1.0
            sat = float(node.inputs['Saturation'].default_value) if not node.inputs['Saturation'].is_linked else 1.0
            luma = 0.2126 * col[0] + 0.7152 * col[1] + 0.0722 * col[2]
            return tuple(float(max(0.0, (luma + (c - luma) * sat) * val)) for c in col)
        if bt == 'ShaderNodeBrightContrast':
            col = _eval_color_input(node.inputs.get('Color'), depth + 1)
            if col is None:
                return None
            br = float(node.inputs['Bright'].default_value) if not node.inputs['Bright'].is_linked else 0.0
            return tuple(float(max(0.0, c + br)) for c in col)
        if bt == 'ShaderNodeGamma':
            col = _eval_color_input(node.inputs.get('Color'), depth + 1)
            if col is None:
                return None
            gam = float(node.inputs['Gamma'].default_value) if not node.inputs['Gamma'].is_linked else 1.0
            return tuple(float(max(0.0, c) ** gam) for c in col)
        if bt == 'ShaderNodeMix' and getattr(node, 'data_type', None) == 'RGBA':
            a = _eval_color_input(node.inputs.get('A'), depth + 1)
            b = _eval_color_input(node.inputs.get('B'), depth + 1)
            fac = float(node.inputs['Factor'].default_value) if not node.inputs['Factor'].is_linked else 0.5
            if a is not None and b is not None:
                if node.blend_type == 'MULTIPLY':
                    return tuple(float((1.0 - fac) * ca + fac * ca * cb) for ca, cb in zip(a, b))
                if node.blend_type == 'MIX':
                    return tuple(float((1.0 - fac) * ca + fac * cb) for ca, cb in zip(a, b))
            return a if a is not None else b
        return None
    val = inp.default_value
    return tuple(float(c) for c in val[:3]) if hasattr(val, '__len__') and len(val) >= 3 else None


def _material_fill(material):
    """Linear RGB a material reads as from afar: its Hewn colour map's mean, else its Base Color value."""
    if material is not None and material.node_tree is not None:
        if module_pom.find_node(material.node_tree) is not None:
            col = _floor_maps(material).get('mean_col')
            if col is not None:
                return tuple(float(c) for c in col[:3])
        bsdf = _find_object_bsdf(material)
        if bsdf is not None and 'Base Color' in bsdf.inputs:
            col = _eval_color_input(bsdf.inputs['Base Color'])
            if col is not None:
                return col
    return (0.18, 0.18, 0.18)  # ponytail: textured, not Hewn: a mid grey, mean of its colour image if it shows


def _fill_color(obj):
    """'_material_fill' of an object's first material."""
    return _material_fill(next((slot.material for slot in obj.material_slots if slot.material is not None), None))


def _remove_floor_side(material):
    """Takes the floor's own half of the smooth blend out of its material."""
    nt = material.node_tree
    node = nt.nodes.get(FLOOR_BLEND)
    if node is not None:
        src = module_pom.upstream(node.inputs['Base Color'])
        for link in list(node.outputs['Base Color'].links):
            if src is not None:
                nt.links.new(src, link.to_socket)
        group = node.node_tree
        nt.nodes.remove(node)
        if group is not None and group.users == 0:
            bpy.data.node_groups.remove(group)
    image = bpy.data.images.get(f'{material.name}_pom_blend_field')
    if image is not None and image.users == 0:
        bpy.data.images.remove(image)


def _floor_side(floor, material, proj, objects, settings, depsgraph=None):
    """The floor's own half of the smooth blend (see FLOOR_BLEND): bakes the field (RGB the nearest object's fill
    colour, A 1 at its mesh .. 0 at 'reach') and puts the group between the Hewn node's Base Color and its users."""
    _remove_floor_side(material)
    pom = module_pom.find_node(material.node_tree)
    # ponytail: flat floors only (analytic world -> UV); curved floors keep the one-sided blend, bake in the
    # 'surf_map' frame if they need it
    if not settings.get('smooth') or settings['height'] <= 1e-5 or not objects:
        if 'spom_blend_field_reach' in floor:
            del floor['spom_blend_field_reach']
        return False
    depsgraph = depsgraph or bpy.context.evaluated_depsgraph_get()
    # Envelope reach >= 0.40 m so dragging Blend Height up to 10 cm updates live without rebaking the distance field
    reach = max(0.40, 4.0 * settings['height'])
    surf = proj.get('surf_map')
    n = np.array(proj['n_floor'], np.float64)
    if surf is not None:
        ax_u = np.array(proj['t1'], np.float64)
        ax_v = np.array(proj['t2'], np.float64)
        P_c = np.array(proj['P_c'], np.float64)
        o_u, o_v, o_n = float(-np.dot(P_c, ax_u)), float(-np.dot(P_c, ax_v)), float(-np.dot(P_c, n))
        box_lo = np.array(surf['origin'], np.float64)
        box_hi = box_lo + 1.0 / np.array(surf['inv_size'], np.float64)
        ax_scale = np.array([1.0, 1.0], np.float64)
    else:
        ax_u = np.array(proj['mu_vec'], np.float64)
        ax_v = np.array(proj['mv_vec'], np.float64)
        o_u, o_v, o_n = float(proj['mu_off']), float(proj['mv_off']), float(proj['n_off'])
        box_lo = np.array(proj['uv_lo'], np.float64)
        box_hi = np.array(proj['uv_hi'], np.float64)
        ax_scale = np.array([np.linalg.norm(ax_u), np.linalg.norm(ax_v)], np.float64)
    to_uv = np.stack([ax_u, ax_v, n])
    offset = np.array([o_u, o_v, o_n])
    trees, colors, corners, obj_boxes = [], [], [], []
    for obj in objects:
        ev = obj.evaluated_get(depsgraph)
        mesh = ev.to_mesh()
        mesh.calc_loop_triangles()
        verts = np.empty(len(mesh.vertices) * 3)
        mesh.vertices.foreach_get('co', verts)
        tris = np.empty(len(mesh.loop_triangles) * 3, np.int32)
        mesh.loop_triangles.foreach_get('vertices', tris)
        ev.to_mesh_clear()
        if not len(tris):
            continue
        world = verts.reshape(-1, 3) @ np.array(ev.matrix_world.to_3x3()).T + np.array(ev.matrix_world.translation)
        trees.append(BVHTree.FromPolygons(world.tolist(), tris.reshape(-1, 3).tolist()))
        colors.append(_fill_color(obj))
        if surf is not None:
            near = world
        else:
            near = world[np.abs(world @ n + o_n) < reach + proj['depth']]  # its part at the floor
        uv_pts = (near if len(near) else world) @ to_uv[:2].T + offset[:2]
        corners.append(uv_pts)
        obj_boxes.append((uv_pts.min(0) - reach * ax_scale, uv_pts.max(0) + reach * ax_scale))
    if not trees:
        return False
    pad = reach * ax_scale
    pts = np.concatenate(corners)
    lo = np.maximum(pts.min(0) - pad, box_lo)
    hi = np.minimum(pts.max(0) + pad, box_hi)
    if (hi - lo).min() <= 0:
        return False
    span = (hi - lo) / np.maximum(ax_scale, 1e-9)  # world size of the box
    W, H = np.maximum(np.round(span / span.max() * FLOOR_FIELD_MAX), 4).astype(int)
    u, v = np.meshgrid(lo[0] + (np.arange(W) + 0.5) / W * (hi[0] - lo[0]),
                       lo[1] + (np.arange(H) + 0.5) / H * (hi[1] - lo[1]))
    if surf is not None:
        # Lift each (x1, x2) cell onto the curved floor mesh via surf_map's rasterized z_grid
        sh, sw = surf['shape']
        sx = np.clip((u - surf['origin'][0]) * surf['inv_size'][0] * sw - 0.5, 0.0, sw - 1.0)
        sy = np.clip((v - surf['origin'][1]) * surf['inv_size'][1] * sh - 0.5, 0.0, sh - 1.0)
        x0, y0 = np.floor(sx).astype(np.int64), np.floor(sy).astype(np.int64)
        x1, y1 = np.minimum(x0 + 1, sw - 1), np.minimum(y0 + 1, sh - 1)
        fx, fy = sx - x0, sy - y0
        zg = surf['z_grid']
        z_surf = ((1 - fy) * ((1 - fx) * zg[y0, x0] + fx * zg[y0, x1])
                  + fy * ((1 - fx) * zg[y1, x0] + fx * zg[y1, x1]))
        world = P_c[None] + u.ravel()[:, None] * ax_u[None] + v.ravel()[:, None] * ax_v[None] + z_surf.ravel()[:, None] * n[None]
    else:
        world = (np.stack([u.ravel(), v.ravel(), np.zeros(u.size)], 1) - offset) @ np.linalg.inv(to_uv).T
    uv_flat = np.stack([u.ravel(), v.ravel()], 1)
    data = np.zeros((4, H * W))
    best = np.full(H * W, np.inf)
    # ponytail: one BVH query per texel and object (~1 s per object at 512 x 512), vectorize or coarsen if felt
    for tree, color, (blo, bhi) in zip(trees, colors, obj_boxes):
        cand = np.nonzero((uv_flat[:, 0] >= blo[0]) & (uv_flat[:, 0] <= bhi[0])
                          & (uv_flat[:, 1] >= blo[1]) & (uv_flat[:, 1] <= bhi[1]))[0]
        for k in cand.tolist():
            p = world[k].tolist()
            loc, normal, _, dist = tree.find_nearest(p, reach)
            if dist is None:
                continue
            # Under the object (behind its faces): at it. Its relief is carved in there, the seam lies inside
            if (p[0] - loc[0]) * normal[0] + (p[1] - loc[1]) * normal[1] + (p[2] - loc[2]) * normal[2] < 0:
                dist = 0.0
            if dist < best[k]:
                best[k] = dist
                data[:3, k] = color
    data[3] = np.clip(1.0 - best / reach, 0.0, 1.0)
    image = module_pom.new_image(f'{material.name}_pom_blend_field', data.reshape(4, H, W)[:, ::-1], is_float=True)
    floor['spom_blend_field_reach'] = float(reach)

    name = f'{FLOOR_BLEND} {material.name}'
    old = bpy.data.node_groups.get(name)
    if old is not None:
        old.name = name + ' old'
    t, i, o = module_pom._new_group(name, [('Position', 'Vector'), ('Base Color', 'Color', (0.5, 0.5, 0.5, 1.0)),
                                           ('Cavity', 'Float', 0.0), ('Blend Height', 'Float', settings['height'])],
                                    [('Base Color', 'Color')])
    if old is not None:
        bpy.data.node_groups.remove(old)
    P = i['Position']
    with t.section('1. Distance Field & Mask', col=0, row=0, color='contact'):
        uv = t.node('ShaderNodeCombineXYZ',
                    t.math('DIVIDE', t.math('ADD', t.vmath('DOT_PRODUCT', P, tuple(ax_u)), float(o_u - lo[0])), float(hi[0] - lo[0])),
                    t.math('DIVIDE', t.math('ADD', t.vmath('DOT_PRODUCT', P, tuple(ax_v)), float(o_v - lo[1])), float(hi[1] - lo[1])),
                    0.0).outputs[0]
        field = t.named('ShaderNodeTexImage', {'Vector': uv}, image=image, extension='CLIP', interpolation='Linear',
                        label='Object Blend Field')
        noise = t.named('ShaderNodeTexNoise', {'Vector': P, 'Scale': 14.0, 'Detail': 3.0, 'Roughness': 0.6},
                        noise_dimensions='3D').outputs['Fac']
        # As far out as 2 Blend Height (it lies flat, seen foreshortened) x (0.3 .. 1.7, noise), farther in its joints
        # (Cavity), fading over the last 2/3
        away = t.math('MULTIPLY', t.math('SUBTRACT', 1.0, field.outputs['Alpha']), reach)
        out = t.math('DIVIDE', t.math('DIVIDE', away, t.math('MAXIMUM', t.math('MULTIPLY', i['Blend Height'], 2.0), 1e-5)),
                     t.math('MULTIPLY_ADD', noise, 1.4, 0.3))
        out = t.math('MULTIPLY', out, t.lerp(1.8, 0.6, i['Cavity']))
        fade = t.named('ShaderNodeMapRange', {'Value': out, 'From Min': 0.3, 'From Max': 1.0, 'To Min': 1.0, 'To Max': 0.0},
                       interpolation_type='SMOOTHSTEP', clamp=True).outputs['Result']
        in_field = t.math('MULTIPLY', t.math('GREATER_THAN', field.outputs['Alpha'], 0.0),
                          t.math('GREATER_THAN', i['Blend Height'], 1e-5))
        fade_ok = t.math('MULTIPLY', fade, in_field)
        weight = t.math('MULTIPLY', fade_ok, SMOOTH_COLOR)
    with t.section('2. Color Tint & Dim', col=1, row=0, color='output'):
        # (its own texture kept, brought to the object's colour: fill against fill, symmetric darkening with object side)
        floor_fill = _floor_maps(material).get('mean_col') or (0.35, 0.32, 0.28)
        ratio = t.vmath('MULTIPLY', field.outputs['Color'], tuple(1.0 / max(float(c), 0.02) for c in floor_fill[:3]))
        ratio = t.vmath('MINIMUM', t.vmath('MAXIMUM', ratio, (0.04,) * 3), (4.0,) * 3)
        tint = t.vmath('MULTIPLY', i['Base Color'], ratio)
        blended_fl = module_pom._vlerp(t, i['Base Color'], tint, weight)
        fl_dim = t.math('MULTIPLY_ADD', fade_ok, -0.5 * SMOOTH_DARKEN, 1.0)
        t.set(o['Base Color'], t.scale(blended_fl, fl_dim))
    t.layout()

    nt = material.node_tree
    module_pom.ensure_hit_position(pom)
    users = [link.to_socket for link in pom.outputs['Base Color'].links]
    node = nt.nodes.new('ShaderNodeGroup')
    node.name = node.label = FLOOR_BLEND
    node.node_tree = t.nt
    node.location = (pom.location[0] + 260, pom.location[1] + 160)
    nt.links.new(pom.outputs['Base Color'], node.inputs['Base Color'])
    nt.links.new(pom.outputs['Hit Position'], node.inputs['Position'])
    if 'Cavity' in pom.outputs:
        nt.links.new(pom.outputs['Cavity'], node.inputs['Cavity'])
    for sock in users:
        nt.links.new(node.outputs['Base Color'], sock)
    material.update_tag()
    return True


def remove_blend(floor, objects=(), clear_floor_flag=True, reset_params=False):
    """Removes THIS floor's contact material blending from 'objects' (or all blended objects of 'floor'), preserving
    other floors' blends on shared/multi-floor objects, cleaning up any orphaned material nodes even after object
    deletion/material-slot swaps, and preserving user blend parameters across A/B toggle unless reset_params=True."""
    floor_mat = bpy.data.materials.get(floor.get('spom_blend_mat', '')) or pom_material(floor)
    if floor_mat is not None and not objects:
        _remove_floor_side(floor_mat)
        if 'spom_blend_field_reach' in floor:
            del floor['spom_blend_field_reach']
    attr = _blend_attr(floor_mat) if floor_mat is not None else None
    all_blended = _alive_key(floor, 'spom_blend_objects')
    targets = list(objects) if objects else all_blended
    mats = set()
    for obj in targets:
        changed = False
        if attr is not None and attr in obj:
            del obj[attr]
            changed = True
        elif attr is None:
            for k in [k for k in obj.keys() if k.startswith(BLEND_ATTR_PREFIX)]:
                del obj[k]
                changed = True
        had_summary = 'spom_contact_blend' in obj
        _sync_blend_summary(obj)
        if changed or (had_summary != ('spom_contact_blend' in obj)):
            obj.update_tag(refresh={'OBJECT', 'DATA'})
        for slot in obj.material_slots:
            if slot.material is not None:
                mats.add(slot.material)
    # Also scan all scene materials referencing this floor's blend group so deleted/reassigned objects never orphan nodes
    if floor_mat is not None:
        for mat in bpy.data.materials:
            if mat is not None and mat.use_nodes and mat.node_tree is not None and find_blend_nodes(mat.node_tree, floor_mat):
                mats.add(mat)
    for mat in mats:
        if not _material_still_blended(mat, floor_mat, exclude=targets):
            _unsplice_blend(mat, floor_mat)
    keep = [o for o in all_blended if o not in targets]
    if keep:
        floor['spom_blend_objects'] = {str(k): o for k, o in enumerate(keep)}
    elif 'spom_blend_objects' in floor:
        del floor['spom_blend_objects']
    if not keep:
        if clear_floor_flag:
            if 'spom_blend' in floor:
                del floor['spom_blend']
            if 'spom_blend_mat' in floor:
                del floor['spom_blend_mat']
            if reset_params:
                for key in ('spom_blend_height', 'spom_blend_coverage', 'spom_blend_grain', 'spom_blend_slope'):
                    if key in floor:
                        del floor[key]
        if floor_mat is not None:
            grp = bpy.data.node_groups.get(BLEND_GROUP_PREFIX + floor_mat.name)
            if grp is not None and grp.users == 0:
                bpy.data.node_groups.remove(grp)
            surf_img = bpy.data.images.get(f'{floor_mat.name}_pom_blend_surf')
            if surf_img is not None and surf_img.users == 0:
                bpy.data.images.remove(surf_img)


def build_map(floor, objects, settle=False, depsgraph=None, auto=False, pair=True):
    """Creates or replaces the object map of 'floor' (its Hewn material): the objects' part inside the relief
    layer, baked in the floor's UV space. The march meets it like the relief; a hit on an object makes the floor
    transparent (camera and shadow rays), so the object's own sunk surface shows between the stones. No geometry.
    'settle': first drop each object along the floor normal onto the relief. 'depsgraph': where the objects are (default
    the view layer's). 'auto': nothing is written when no object reaches the relief layer (info['touching'] empty; an
    object without faces or away from the floor counts as not touching). Returns a dict of numbers."""
    import time
    material, objects = _checked(floor, objects, shared=not auto)
    for mat in {material, *(pom_material(o) for o in objects)} - {None}:
        module_pom.sync_uv_scale(mat)  # a Mapping scaled after Generate: the shader marched the old scale
    relief = Relief(material)
    surface = _Surface(floor, material, depsgraph)
    drops = _settle(objects, relief, *_relief_grid(surface, relief, objects)) if settle else []
    t0 = time.perf_counter()
    try:
        data, box, info = _bake(surface, relief, objects, depsgraph)
    except np.linalg.LinAlgError:
        raise
    except ValueError:  # no faces, not near the floor
        if not auto:
            raise
        info = dict(touching=[])
    t1 = time.perf_counter()
    if auto:
        if not info['touching']:
            return dict(info, bake=t1 - t0, image=0.0, triangles=0, drops=drops)
        _shared(floor, material)
    image = module_pom.new_image(f'{material.name}_pom_objects', data[:, ::-1], is_float=True)
    image['spom_box'] = box
    image['spom_floor'] = floor.name
    image['spom_sdf'] = 1  # B is a distance field: sampled Cubic (module_pom.set_objects)
    image['spom_relief'] = 1 if (info.get('relief_triangles', 0) > 0 or info.get('relief_planar', 0) > 0) else 0
    image['spom_planar'] = 1 if info.get('relief_planar', 0) > 0 or info.get('guard') else 0  # alpha: entry mask
    # ponytail: a coplanar patch and a guarded object in one map: Clip wins, rays entering outside the box do not give way
    image['spom_guard'] = 1 if info.get('guard') and not info.get('relief_planar', 0) else 0
    has_hits = bool(info['touching'])
    active_contacts = info['touching'] or objects
    has_ground_contact = any(outranks(o.dimensions, floor.dimensions, o.name, floor.name) for o in active_contacts)
    image['spom_shadow_guard'] = 1 if (image['spom_guard'] and not has_ground_contact) else 0
    image['spom_mutual'] = 1 if (has_hits and info.get('mutual')) else 0
    module_pom.set_objects(module_pom.find_node(material.node_tree).node_tree, image)
    floor['spom_objects'] = 1.0
    floor['spom_contacts'] = {str(k): o for k, o in enumerate(info['touching'])} if has_hits else {}
    material.use_transparent_shadow = True  # light reaches the objects' sunk part between the stones
    if floor.get('spom_blend'):
        apply_blend(floor, active_contacts, depsgraph=depsgraph)
    result = dict(info, bake=t1 - t0, image=time.perf_counter() - t1, triangles=0, drops=drops)
    for o in (info['touching'] if (pair and has_hits) else ()):  # a Hewn object that mapped this floor first: again, as a pair (once)
        other = bpy.data.images.get(f'{pom_material(o).name}_pom_objects') if pom_material(o) else None
        if (other is not None and floor in contacts(o) and not other.get('spom_mutual')
                and outranks(floor.dimensions, o.dimensions, floor.name, o.name)):
            build_map(o, contacts(o), depsgraph=depsgraph, auto=auto, pair=False)
    return result


def remove(floor, objects=()):
    """Removes 'objects' from the floor's contact objects (object map rebuilt around the others), or all of it if none
    of them remains or 'objects' is empty: object map, contact material blend, and the floor's transparent shadows."""
    material = pom_material(floor)
    keep = [o for o in contacts(floor) if o not in objects] if objects else []
    if objects:
        remove_blend(floor, objects, clear_floor_flag=False)
    if keep:
        return build_map(floor, keep)
    remove_blend(floor, (), clear_floor_flag=False)
    for key in ('spom_objects', 'spom_contacts', 'spom_manual_contacts'):
        if key in floor:
            del floor[key]
    if material is not None:
        pom = module_pom.find_node(material.node_tree)
        module_pom.set_objects(pom.node_tree, None)
        for mat in bpy.data.materials:
            if mat.node_tree is not None and any(
                n.bl_idname == 'ShaderNodeGroup' and n.node_tree == pom.node_tree for n in mat.node_tree.nodes
            ):
                mat.node_tree.update_tag()
                mat.update_tag()
        image = bpy.data.images.get(f'{material.name}_pom_objects')
        if image is not None and image.users == 0:
            bpy.data.images.remove(image)
        material.use_transparent_shadow = bool(pom.get('spom_relief_shadows', False))
    return None


def migrate():
    """0.2.x files: each Contact Patch (child object 'spom_patch' of its floor) becomes an object map of the same
    objects (no settle). The patch object and mesh, its Geometry Nodes group, the mask images '<material>_pom_contact'
    and the floors' 'spom_contact' go (the 0.2.x node group's cut reads that property: off without it; also on a floor
    whose patch the user deleted). Returns the floors changed."""
    floors = {}
    for patch in [o for o in bpy.data.objects if o.get('spom_patch')]:
        floor, objects, mesh = patch.parent, _alive(patch), patch.data
        bpy.data.objects.remove(patch)
        if mesh is not None and mesh.users == 0:
            bpy.data.meshes.remove(mesh)
        if floor is not None:
            floors[floor] = objects
    for floor in [o for o in bpy.data.objects if 'spom_contact' in o]:
        del floor['spom_contact']
        floors.setdefault(floor, [])
    for image in [i for i in bpy.data.images if i.name.endswith('_pom_contact') and 'spom_shadow' in i]:
        bpy.data.images.remove(image)
    group = bpy.data.node_groups.get('SPOM Contact Patch')
    if group is not None and group.users == 0:
        bpy.data.node_groups.remove(group)
    for floor, objects in floors.items():
        try:
            build_map(floor, objects) if objects else remove(floor)
        except ValueError as e:
            remove(floor)
            print(f'Hewn : the contact patch of {floor.name} was removed, no object map :', e)
    return list(floors)
