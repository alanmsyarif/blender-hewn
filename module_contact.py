"""Contact: objects sinking into a Silhouette POM floor.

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

import bpy
import numpy as np
from mathutils import Euler, Vector
from mathutils.bvhtree import BVHTree

try:
    from . import module_pom
except ImportError:  # tests: the add-on folder is on sys.path
    import module_pom

def pom_material(floor):
    """The floor's Silhouette POM material (the active one first), or None."""
    if floor is None or floor.type != 'MESH':
        return None
    for mat in [floor.active_material] + [slot.material for slot in floor.material_slots]:
        if mat is not None and mat.node_tree is not None and module_pom.NODE_NAME in mat.node_tree.nodes:
            return mat
    return None


def _alive(owner):
    """Objects in the 'spom_contacts' property of 'owner' still in a scene (a deleted object lives on while this
    property points at it)."""
    return [o for o in owner.get('spom_contacts', {}).values() if o is not None and o.users_scene]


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
                raise ValueError(f'{floor.name} has no Silhouette POM attributes: run Generate on it first')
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
    """Relief of a contact object with its own Silhouette POM material (Depth > 0, height image found), else None."""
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
    return relief and (relief.material.name, relief.depth, relief.mapping, relief.pom.inputs['Tile'].default_value)


def _object_mesh(objects, depsgraph=None, relief=False):
    """World vertices (V,3), triangles (T,3) and the index in 'objects' of each triangle of the objects' evaluated
    meshes ('depsgraph': the view layer's, or the render's while an animation renders: the original objects are not
    moved then). 'relief': also, per triangle, corner UVs (T,3,2), world unit corner normals (T,3,3) and the index in a
    list of Relief (-1: none; objects with their own Silhouette POM material), and that list."""
    depsgraph = depsgraph or bpy.context.evaluated_depsgraph_get()
    verts, tris, count, corner_uv, corner_n, rid, reliefs = [], [], 0, [], [], [], []
    for obj in objects:
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            co = np.empty(len(mesh.vertices) * 3, np.float32)
            mesh.vertices.foreach_get('co', co)
            matrix = np.array(evaluated.matrix_world)
            co = co.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
            mesh.calc_loop_triangles()
            tri = np.empty(len(mesh.loop_triangles) * 3, np.int32)
            mesh.loop_triangles.foreach_get('vertices', tri)
            own = _object_relief(obj) if relief else None
            if relief:
                n_tri = len(tri) // 3
                uv, nrm, r = np.zeros((n_tri, 3, 2)), np.zeros((n_tri, 3, 3)), np.full(n_tri, -1)
                if own is not None and mesh.uv_layers:
                    tri_loops, _, _, loop_uv, loop_n = module_pom._mesh_arrays(mesh)
                    poly = np.empty(n_tri, np.int32)
                    mesh.loop_triangles.foreach_get('polygon_index', poly)
                    mat_index = np.empty(len(mesh.polygons), np.int32)
                    mesh.polygons.foreach_get('material_index', mat_index)
                    slots = [i for i, slot in enumerate(obj.material_slots) if slot.material == own.material]
                    uv, nrm = loop_uv[tri_loops].astype(np.float64), loop_n[tri_loops] @ np.linalg.inv(matrix[:3, :3])
                    nrm /= np.maximum(np.linalg.norm(nrm, axis=2, keepdims=True), 1e-12)
                    r = np.where(np.isin(mat_index[poly], slots), len(reliefs), -1)
                    reliefs.append(own)
                corner_uv.append(uv)
                corner_n.append(nrm)
                rid.append(r)
        finally:
            evaluated.to_mesh_clear()
        verts.append(co)
        tris.append(tri.reshape(-1, 3) + count)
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


def _mapping_values(node):
    if node is None:
        return (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)
    return tuple(tuple(node.inputs[k].default_value) for k in ('Location', 'Rotation', 'Scale'))


def _mapped(uv, mapping):
    """Mapping (Point) of mesh UVs (N,2) -> texture UVs, as the material's Mapping node."""
    loc, rot, scale = (np.array(v) for v in mapping)
    vec = np.column_stack([uv, np.zeros(len(uv))]) * scale
    return (vec @ np.array(Euler(rot, 'XYZ').to_matrix()).T + loc)[:, :2]


class Relief:
    """The floor's relief as the shader marches it, around the objects: height image, Depth, Mapping."""

    def __init__(self, material):
        self.material = material
        self.pom = material.node_tree.nodes[module_pom.NODE_NAME]
        self.depth = self.pom.inputs['Depth'].default_value
        self.image = bpy.data.images.get(f'{material.name}_pom_height')
        if self.image is None:
            raise ValueError(f'{material.name}: height map {material.name}_pom_height not found (run Generate on this material)')
        self.mapping_node = _mapping(self.pom)
        self.mapping = _mapping_values(self.mapping_node)
        self._height = None

    def height(self, uv):
        """Relief height (0..1, 1 = floor surface) at mesh UVs (N,2)."""
        if self._height is None:
            self._height = module_pom.read_image(self.image, 0)[::-1]
        mapped = _mapped(uv, self.mapping)
        return _bilinear(self._height, mapped[:, 0], mapped[:, 1], True)


def _grid(relief, box, spacing):
    """Grid in mesh UV: one vertex every 'spacing' height texels, on texel centres when the Mapping does not rotate.
    Returns origin, step and shape covering box."""
    loc, rot, scale = relief.mapping
    size = np.array(relief.image.size, np.float64)
    texel = 1.0 / (size * np.maximum(np.abs(scale[:2]), 1e-9))  # one height texel in mesh UV
    step = texel * spacing
    if any(rot):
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
        raise ValueError(f'{floor.name} has no Silhouette POM material')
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


def _floor_coords(surface, points, lo, hi):
    """Floor coordinates (u, v, depth below the floor along its normal) of world points (N,3), the sign of the
    world -> (u, v, depth) Jacobian (mirrored UVs: -1) and whether the floor is curved there. Affine where the floor is flat (one plane, affine UVs) around
    the box lo..hi, else from the nearest floor point."""
    near = np.nonzero(np.all((surface.world.min(1) <= hi) & (surface.world.max(1) >= lo), 1))[0]
    if not len(near):
        raise ValueError('The selected objects are not near the floor')
    normals = (surface.N[near].reshape(-1, 3) @ np.linalg.inv(surface.matrix[:3, :3])).reshape(-1, 3, 3)
    normals /= np.linalg.norm(normals, axis=2, keepdims=True)  # world (inverse transpose)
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
    x[:, :2] = np.linalg.solve(np.stack([np.einsum('ki,ki->k', e1, e1), np.einsum('ki,ki->k', e1, e2),
                                         np.einsum('ki,ki->k', e1, e2), np.einsum('ki,ki->k', e2, e2)], 1).reshape(-1, 2, 2),
                               np.stack([np.einsum('ki,ki->k', points - Pt[:, 0], e1),
                                         np.einsum('ki,ki->k', points - Pt[:, 0], e2)], 1)[..., None])[..., 0]
    for _ in range(4):
        n = Nt[:, 0] + x[:, :1] * dn1 + x[:, 1:2] * dn2
        length = np.linalg.norm(n, axis=1, keepdims=True)
        f = Pt[:, 0] + x[:, :1] * e1 + x[:, 1:2] * e2 - x[:, 2:] * n / length - points
        jac = np.stack([e1 - x[:, 2:] * dn1 / length, e2 - x[:, 2:] * dn2 / length, -n / length], 2)
        x -= np.linalg.solve(jac, f[..., None])[..., 0]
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
# Contact objects with their own Silhouette POM material: baked from their relief surface (RELIEF off: flat mesh, the
# 0.3.0 bake). Their triangles in the floor's layer are split until edges reach RELIEF_TEXELS of their height texels
# (not finer than the floor's), at most RELIEF_MAX_TRIANGLES in all
RELIEF = True
RELIEF_TEXELS = 2.0
RELIEF_MAX_TRIANGLES = 150_000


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
        offset[sel] = -((1 - h) * relief.depth)[..., None] * n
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
            scale = np.maximum(np.abs(np.array(relief.mapping[2][:2])), 1e-9)
            sizes.append(math.sqrt(area / uv_area) / (np.array(relief.image.size) * scale).max())
    return min(sizes) if sizes else None


def _relief_surface(verts, tris, owner, extra, band, edge_min):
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
        if not split.any() or len(tris) + 3 * split.sum() > RELIEF_MAX_TRIANGLES:
            return moved, tris, owner, level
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


def _bake(surface, relief, objects, depsgraph=None):
    """Object map: per texel of a box in the floor's mesh UV, the top and bottom (relief heights, 1 = floor surface,
    0 = Depth below) of the objects' first interval inside the relief layer, (0, 0) where none. Returns the C,H,W
    array (bottom row first), the box (u0, v0, width, height) and numbers for the report."""
    depth = relief.depth
    verts, tris, owner, extra = _object_mesh(objects, depsgraph, relief=True)
    if not RELIEF:
        extra = (*extra[:3], [])
    corner_uv, corner_n, rid, reliefs = extra
    rid = np.where(rid < len(reliefs), rid, -1)
    carve = max([r.depth for r in reliefs], default=0.0)  # their relief lies up to this inside their mesh
    empty = np.zeros((3, 4, 4), np.float32), (0.0, 0.0, 1e-6, 1e-6), dict(slab_triangles=0, shape=(4, 4), touching=[])
    box = lo, hi = verts.min(0) - 2 * depth - carve, verts.max(0) + 2 * depth + carve  # (same floor triangles with or without cull)
    near = surface.world[np.all((surface.world.min(1) <= hi) & (surface.world.max(1) >= lo), 1)]
    if CULL:
        # Only the triangles in the band of the nearby floor along its mean normal, +- 2 Depth (one big mesh above
        # the floor would otherwise go through the floor coordinates, a Python loop per vertex on curved floors)
        if not len(near):
            return empty
        n = _unit(np.cross(near[:, 1] - near[:, 0], near[:, 2] - near[:, 0]).sum(0))
        h, vh = near.reshape(-1, 3) @ n, verts @ n
        th = vh[tris]
        keep = (th.max(1) >= h.min() - 2 * depth - carve) & (th.min(1) <= h.max() + 2 * depth + carve)
        if not keep.any():
            return empty
        used, inverse = np.unique(tris[keep], return_inverse=True)
        verts, tris, owner = verts[used], inverse.reshape(-1, 3), owner[keep]
        corner_uv, corner_n, rid = corner_uv[keep], corner_n[keep], rid[keep]
    splits, relief_used = 0, bool((rid >= 0).any() and len(near))
    if relief_used:
        # Objects with their own relief: their relief surface, finely split in the floor's layer
        n = _unit(np.cross(near[:, 1] - near[:, 0], near[:, 2] - near[:, 0]).sum(0))
        h = near.reshape(-1, 3) @ n
        floor_texel = _world_per_uv(surface) / (np.array(relief.image.size)
                                                * np.maximum(np.abs(np.array(relief.mapping[2][:2])), 1e-9)).max()
        verts, tris, owner, splits = _relief_surface(verts, tris, owner, (corner_uv, corner_n, rid, reliefs),
                                                     (n, h.min() - depth, h.max()), floor_texel * TEXEL_MIN)
    coords, orient, curved = _floor_coords(surface, verts, *box)
    d = coords[tris, 2]
    touching = [objects[k] for k in np.unique(owner[(d.min(1) < depth) & (d.max(1) > 0)])]
    # Curved floor: straight object edges are curves in floor coordinates; split the long triangles near the layer
    # (midpoints) until their edges are under REFINE_EDGE x Depth
    for _ in range(6 if curved else 0):
        d = coords[tris, 2]
        edges = np.linalg.norm(verts[tris] - verts[np.roll(tris, 1, 1)], axis=2).max(1)
        split = (edges > REFINE_EDGE * depth) & (d.min(1) < depth + edges) & (d.max(1) > -edges)
        if not split.any():
            break
        verts, tris = _subdivide(verts, tris, split)
        coords, orient, curved = _floor_coords(surface, verts, *box)
    T = coords[tris]  # (T, 3 corners, (u, v, depth))
    d = T[..., 2]
    slab = T[(d.min(1) < depth) & (d.max(1) > 0)]
    # Footprint: the slab triangles clipped to 0 <= depth <= Depth (corners inside + edge crossings)
    pts = [slab[..., :2][(slab[..., 2] >= 0) & (slab[..., 2] <= depth)]]
    for i, j in ((0, 1), (1, 2), (2, 0)):
        a, b = slab[:, i], slab[:, j]
        for level in (0.0, depth):
            with np.errstate(divide='ignore', invalid='ignore'):
                f = (level - a[:, 2]) / (b[:, 2] - a[:, 2])
            ok = (f >= 0) & (f <= 1)
            pts.append((a[ok] + f[ok, None] * (b[ok] - a[ok]))[:, :2])
    pts = np.concatenate(pts)
    info = dict(slab_triangles=len(slab), touching=touching, relief_levels=splits, relief_triangles=len(tris) if relief_used else 0)
    if not len(pts):
        return empty[0], empty[1], dict(info, shape=(4, 4))
    # Texel: MAP_MAX over the footprint, not finer than TEXEL_MIN height texels; square in world units
    world_per_uv = _world_per_uv(surface)
    scale = np.maximum(np.abs(np.array(relief.mapping[2][:2])), 1e-9)
    height_texel = world_per_uv / (np.array(relief.image.size) * scale).max()
    lo, hi = pts.min(0), pts.max(0)
    texel = max((hi - lo).max() * world_per_uv / (MAP_MAX - 4), height_texel * TEXEL_MIN)
    step = np.full(2, texel / world_per_uv)
    origin = lo - 2 * step
    W, H = (np.ceil((hi - lo) / step).astype(np.int64) + 4)
    info.update(shape=(int(H), int(W)), texel_mm=texel * 1000)

    # First and second crossing depths below the floor surface per texel centre (triangles with an area in UV)
    first, second = np.full((H, W), np.inf), np.full((H, W), np.inf)
    eps = depth * 1e-4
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

    # Inside the objects at the floor surface: winding number of their section (depth 0) along each texel row
    inside = np.zeros((H, W), bool)
    cross = T[(d.min(1) <= 0) & (d.max(1) > 0)]
    if len(cross):
        normal_u = np.cross(cross[:, 1] - cross[:, 0], cross[:, 2] - cross[:, 0])[:, 0] * orient  # outward, u part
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
        which = np.repeat(np.arange(len(p)), count)
        rows = np.arange(count.sum()) - np.repeat(np.cumsum(count) - count, count) + r0[which]
        vc = origin[1] + (rows + 0.5) * step[1]
        pw, qw = p[which], q[which]
        uc = pw[:, 0] + (vc - pw[:, 1]) * (qw[:, 0] - pw[:, 0]) / (qw[:, 1] - pw[:, 1])
        jc = np.clip(np.ceil((uc - origin[0]) / step[0] - 0.5), 0, W).astype(np.int64)  # texels left of the crossing
        sign = np.sign(normal_u[which])
        acc = np.zeros((H, W + 1))
        np.add.at(acc, (rows, np.zeros_like(rows)), sign)
        np.add.at(acc, (rows, jc), -sign)
        inside = np.cumsum(acc[:, :-1], 1) > 0.5

    height = lambda x: np.where(x <= depth, 1 - x / depth, 0.0)  # noqa: E731
    present = inside | (first <= depth)
    top = np.where(inside, 1.0, height(first))
    bottom = np.where(present, height(np.where(inside, first, second)), 0.0)
    data = np.stack(_distance_field(present, top, bottom)).astype(np.float32)  # sampled Cubic (module_pom.set_objects)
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


def build_map(floor, objects, settle=False, depsgraph=None, auto=False):
    """Creates or replaces the object map of 'floor' (its Silhouette POM material): the objects' part inside the relief
    layer, baked in the floor's UV space. The march meets it like the relief; a hit on an object makes the floor
    transparent (camera and shadow rays), so the object's own sunk surface shows between the stones. No geometry.
    'settle': first drop each object along the floor normal onto the relief. 'depsgraph': where the objects are (default
    the view layer's). 'auto': nothing is written when no object reaches the relief layer (info['touching'] empty; an
    object without faces or away from the floor counts as not touching). Returns a dict of numbers."""
    import time
    material, objects = _checked(floor, objects, shared=not auto)
    relief = Relief(material)
    surface = _Surface(floor, material, depsgraph)
    drops = _settle(objects, relief, *_relief_grid(surface, relief, objects)) if settle else []
    t0 = time.perf_counter()
    try:
        data, box, info = _bake(surface, relief, objects, depsgraph)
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
    module_pom.set_objects(material.node_tree.nodes[module_pom.NODE_NAME].node_tree, image)
    floor['spom_objects'] = 1.0
    floor['spom_contacts'] = {str(k): o for k, o in enumerate(info['touching'] or objects)}
    material.use_transparent_shadow = True  # light reaches the objects' sunk part between the stones
    return dict(info, bake=t1 - t0, image=time.perf_counter() - t1, triangles=0, drops=drops)


def remove(floor, objects=()):
    """Removes 'objects' from the floor's contact objects (object map rebuilt around the others), or all of it if none
    of them remains or 'objects' is empty: object map, and the floor's transparent shadows."""
    material = pom_material(floor)
    keep = [o for o in contacts(floor) if o not in objects] if objects else []
    if keep:
        return build_map(floor, keep)
    for key in ('spom_objects', 'spom_contacts'):
        if key in floor:
            del floor[key]
    if material is not None:
        pom = material.node_tree.nodes[module_pom.NODE_NAME]
        module_pom.set_objects(pom.node_tree, None)
        image = bpy.data.images.get(f'{material.name}_pom_objects')
        if image is not None:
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
            print(f'Silhouette POM : the contact patch of {floor.name} was removed, no object map :', e)
    return list(floors)
