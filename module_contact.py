"""Contact: objects sinking into a Silhouette POM floor.

POM writes no depth: an object standing on the floor is sorted against the flat mesh, so it never sinks into the joints
and the stones in front never cover its base. Two ways around it:

Object map (default, no geometry, build_map): '<material>_pom_objects' holds, per texel of a box in the floor's UV
space around the objects, the top and bottom of the objects inside the relief layer (and where they are). The node
group marches it along with the relief (module_pom._object_march); where the ray meets an object before the stones, the
floor turns transparent to camera and shadow rays and the object's own sunk surface shows. Only floors with the
object property 'spom_objects' use it. Re-baked (0.05-0.15 s) when the objects move or the frame changes (__init__
handlers).

Contact patch (build): real displaced geometry. The patch is a dense mesh over the floor around the objects, displaced
(Geometry Nodes, live) by the material's own height image, Depth and Mapping, so its stone tops stay at the floor
surface and its joints go Depth down along the normal, as the shader marches them. It uses the floor's material with
the march turned off (object property 'spom_patch'), and custom normals = the floor's, so it shades like the POM floor.

The floor is cut, not edited: '<material>_pom_contact' is a distance field in the floor's UV space (0.5 at 'margin'
from the objects). The node group makes a floor pixel transparent when its ray hits the relief inside the margin (the
patch shows there), and makes the floor transparent to shadow rays up to 'margin + SHADOW_EXTRA x Depth' (light reaches
the patch's joints as it would through the stones around). Only objects with the property 'spom_contact' are cut.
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

GN_NAME = 'SPOM Contact Patch'
MODIFIER = 'SPOM Contact'
# Shadow rays cross the floor this far (x Depth) beyond the visible patch: sun up to atan(3) = 72 deg from the normal
SHADOW_EXTRA = 3.0
# The patch geometry runs this far (x Depth) past the cut (POM hits are a few mm off near the edge)
OVERLAP = 0.3
MASK_MAX = 1024


def pom_material(floor):
    """The floor's Silhouette POM material (the active one first), or None."""
    if floor is None or floor.type != 'MESH':
        return None
    for mat in [floor.active_material] + [slot.material for slot in floor.material_slots]:
        if mat is not None and mat.node_tree is not None and module_pom.NODE_NAME in mat.node_tree.nodes:
            return mat
    return None


def patch_object(floor):
    return next((o for o in floor.children if o.get('spom_patch')), None)


def contacts(floor):
    """Contact objects of the floor (object map or patch)."""
    owner = floor if floor.get('spom_objects') else patch_object(floor)
    # users_scene: a deleted object lives on while this property points at it
    return [o for o in owner.get('spom_contacts', {}).values() if o is not None and o.users_scene] if owner else []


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


def _object_mesh(objects, depsgraph=None):
    """World vertices (V,3) and triangles (T,3) of the objects' evaluated meshes ('depsgraph': the view layer's, or
    the render's while an animation renders: the original objects are not moved then)."""
    depsgraph = depsgraph or bpy.context.evaluated_depsgraph_get()
    verts, tris, count = [], [], 0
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
        finally:
            evaluated.to_mesh_clear()
        verts.append(co)
        tris.append(tri.reshape(-1, 3) + count)
        count += len(co)
    verts, tris = np.concatenate(verts), np.concatenate(tris)
    if not len(tris):
        raise ValueError('The selected objects have no faces')
    return verts, tris


def _objects_bvh(objects):
    """World BVH tree and bounding box of the objects' evaluated meshes."""
    verts, tris = _object_mesh(objects)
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


def _gn_group():
    """Displaces the patch: Set Position by spom_dir x (height - 1) x Depth, custom normals = spom_normal."""
    tree = bpy.data.node_groups.get(GN_NAME) or bpy.data.node_groups.new(GN_NAME, 'GeometryNodeTree')
    tree.nodes.clear()
    tree.interface.clear()
    for name, kind in (('Geometry', 'Geometry'), ('Height', 'Image'), ('Depth', 'Float'), ('Location', 'Vector'),
                       ('Rotation', 'Vector'), ('Scale', 'Vector')):
        tree.interface.new_socket(name, in_out='INPUT', socket_type='NodeSocket' + kind)
    tree.interface.items_tree['Scale'].default_value = (1.0, 1.0, 1.0)
    tree.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    t = module_pom._Tree(tree)
    i, o = t.node('NodeGroupInput').outputs, t.node('NodeGroupOutput').inputs

    def attr(name):
        return t.node('GeometryNodeInputNamedAttribute', name, data_type='FLOAT_VECTOR').outputs['Attribute']
    rotated = t.named('ShaderNodeVectorRotate', {'Vector': t.vmath('MULTIPLY', attr('spom_uv'), i['Scale']),
                                                 'Rotation': i['Rotation']}, rotation_type='EULER_XYZ').outputs[0]
    color = t.named('GeometryNodeImageTexture', {'Image': i['Height'], 'Vector': t.vmath('ADD', rotated, i['Location'])})
    height = t.node('FunctionNodeSeparateColor', color.outputs['Color']).outputs['Red']
    offset = t.scale(attr('spom_dir'), t.math('MULTIPLY', t.math('SUBTRACT', height, 1.0), i['Depth']))
    geometry = t.named('GeometryNodeSetPosition', {'Geometry': i['Geometry'], 'Offset': offset}).outputs[0]
    geometry = t.named('GeometryNodeSetMeshNormal', {'Mesh': geometry, 'Custom Normal': attr('spom_normal')},
                       mode='FREE', domain='POINT').outputs[0]
    t.set(o['Geometry'], geometry)
    return tree


def _drive(obj, path, index, material, source_path):
    fcurve = obj.driver_add(path, index) if index >= 0 else obj.driver_add(path)
    driver = fcurve.driver
    driver.type = 'AVERAGE'
    for var in list(driver.variables):
        driver.variables.remove(var)
    var = driver.variables.new()
    var.type = 'SINGLE_PROP'
    var.targets[0].id_type = 'MATERIAL'
    var.targets[0].id = material
    var.targets[0].data_path = source_path


class Relief:
    """The floor's relief as the shader marches it, around the objects: height image, Depth, Mapping."""

    def __init__(self, material):
        self.material = material
        self.pom = material.node_tree.nodes[module_pom.NODE_NAME]
        self.depth = self.pom.inputs['Depth'].default_value
        self.image = bpy.data.images.get(f'{material.name}_pom_height')
        if self.image is None:
            raise ValueError(f'{material.name}: height map {material.name}_pom_height not found (run Generate)')
        self.mapping_node = _mapping(self.pom)
        self.mapping = _mapping_values(self.mapping_node)
        self._height = None

    def height(self, uv):
        """Relief height (0..1, 1 = floor surface) at mesh UVs (N,2)."""
        if self._height is None:
            self._height = module_pom.read_image(self.image, 0)[::-1]
        mapped = _mapped(uv, self.mapping)
        return _bilinear(self._height, mapped[:, 0], mapped[:, 1], True)


def _patch_grid(relief, box, spacing):
    """Grid of the patch in mesh UV: one vertex every 'spacing' height texels, on texel centres when the Mapping
    does not rotate. Returns origin, step and shape covering box."""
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


def _encode(d, margin, extra):
    """Mask value of distances d (16-bit quantised): 0.5 at 'margin', higher inside."""
    value = np.clip(0.5 + (margin - d) / (2 * (margin + extra)), 0.0, 1.0)
    return np.floor(value * 65535 + 0.5) / 65535


def _settle(objects, relief, points, normal):
    """Moves each object along -normal until it rests on the relief (world points of the displaced patch). Returns
    the drops (m, negative = raised out of the stones)."""
    drops = []
    lift = relief.depth * 4 + 0.01
    relief_bvh = BVHTree.FromPolygons(points['world'].tolist(), points['quads'].tolist())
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
        under = points['world'][np.all((points['world'] >= lo - lift) & (points['world'] <= hi + lift), 1)]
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


def _checked(floor, objects):
    """The floor's POM material and the contact objects (deduplicated), or ValueError."""
    material = pom_material(floor)
    if material is None:
        raise ValueError(f'{floor.name} has no Silhouette POM material')
    objects = [o for o in dict.fromkeys(objects) if o is not None and o != floor and not o.get('spom_patch')
               and o.type == 'MESH']
    if not objects:
        raise ValueError('Select the objects touching the floor, then the floor (active)')
    for suffix in ('contact', 'objects'):
        other = bpy.data.images.get(f'{material.name}_pom_{suffix}')
        owner = other.get('spom_floor') if other is not None else None
        if owner not in (None, floor.name) and owner in bpy.data.objects and contacts(bpy.data.objects[owner]):
            raise ValueError(f'{material.name} already has contact objects on {owner}: give this floor its own '
                             'material copy')
    return material, objects


def _region(surface, objects, reach):
    bvh, lo, hi = _objects_bvh(objects)
    box = surface.uv_box(lo - reach, hi + reach)
    if box is None:
        raise ValueError('The selected objects are not near the floor')
    return bvh, box


def _settle_objects(surface, relief, objects, margin=2.0, spacing=3.0):
    """Drops each object onto the relief (patch geometry arrays around them, no patch object). Returns the drops."""
    depth = relief.depth
    bvh, box = _region(surface, objects, (margin + SHADOW_EXTRA + 1) * depth)
    geo = _geometry(surface, relief, box, bvh, margin * depth, SHADOW_EXTRA * depth, OVERLAP * depth, spacing)
    return _settle(objects, relief, geo, geo['normal_mean'])


def build(floor, objects, margin=2.0, spacing=3.0, settle=False):
    """Creates or replaces the contact patch of 'floor' (its Silhouette POM material) around 'objects': the patch
    covers the floor within 'margin' x Depth of them, one vertex every 'spacing' height texels. 'settle': first drop
    each object along the floor normal onto the relief. Returns a dict of numbers for the report."""
    material, objects = _checked(floor, objects)
    image_name = f'{material.name}_pom_contact'
    if floor.get('spom_objects'):
        remove(floor)
    relief = Relief(material)
    surface = _Surface(floor, material)
    depth = relief.depth
    margin_m, extra = margin * depth, SHADOW_EXTRA * depth
    overlap = OVERLAP * depth
    drops = _settle_objects(surface, relief, objects, margin, spacing) if settle else []
    bvh, box = _region(surface, objects, margin_m + extra + depth)
    geo = _geometry(surface, relief, box, bvh, margin_m, extra, overlap, spacing)

    # Mask image (distance field in the floor's UV space) and the node group's cut
    image = module_pom.new_image(image_name, geo['mask'][::-1], is_float=True)
    image['spom_box'] = geo['mask_box']
    image['spom_shadow'] = geo['shadow_threshold']
    image['spom_floor'] = floor.name
    group = material.node_tree.nodes[module_pom.NODE_NAME].node_tree
    module_pom.set_contact(group, image)
    floor['spom_contact'] = 1.0
    material.use_transparent_shadow = True  # the floor lets the light through to the patch
    patch = _patch_object(floor, material, surface, relief, geo, objects)
    patch['spom_margin'], patch['spom_spacing'] = margin, spacing
    return dict(triangles=2 * len(geo['quads']), vertices=len(geo['co']), mask=geo['mask'].shape, drops=drops)


def _geometry(surface, relief, box, bvh, margin, extra, overlap, spacing):
    """Mask (distance field) and patch mesh arrays."""
    lo, hi, world_per_uv = box
    # Mask: a texel every margin / 4 (the distance field is smooth: bilinear sampling keeps its 0.5 line exact)
    reach = margin + extra
    step = np.full(2, max(margin / 4, (hi - lo).max() * world_per_uv / (MASK_MAX - 4)) / world_per_uv)
    origin = lo - 2 * step
    shape = tuple((np.ceil((hi - lo) / step).astype(np.int64) + 4)[::-1])
    tri_id, bary = surface.rasterize(origin + step / 2, step, shape)
    on = tri_id >= 0
    points = surface.at(surface.world, tri_id[on], bary[on])
    d = np.full(shape, np.inf)
    found = np.full(len(points), np.inf)
    for k, p in enumerate(points):
        hit = bvh.find_nearest(p, 2 * reach)
        if hit[0] is not None:
            found[k] = hit[3]
    d[on] = found
    mask = _encode(d, margin, extra)
    size = step * shape[::-1]
    mask_box = (*origin, *size)

    def mask_at(uv):
        return _bilinear(mask, (uv[:, 0] - origin[0]) / size[0], (uv[:, 1] - origin[1]) / size[1], False)

    # Patch: grid points inside the floor where the mask says < margin + overlap
    threshold = float(_encode(np.array(margin + overlap), margin, extra))
    inside = np.argwhere(mask >= threshold)
    if not len(inside):
        raise ValueError('No floor within the margin of the selected objects')
    patch_box = (origin + (inside.min(0)[::-1] - 1) * step, origin + (inside.max(0)[::-1] + 2) * step)
    g_origin, g_step, g_shape = _patch_grid(relief, patch_box, spacing)
    tri_id, bary = surface.rasterize(g_origin, g_step, g_shape)
    jj, ii = np.meshgrid(np.arange(g_shape[1]), np.arange(g_shape[0]))
    uv_grid = np.stack([g_origin[0] + jj * g_step[0], g_origin[1] + ii * g_step[1]], -1)
    valid = tri_id >= 0
    valid[valid] = mask_at(uv_grid[valid]) >= threshold
    quad = valid[:-1, :-1] & valid[:-1, 1:] & valid[1:, 1:] & valid[1:, :-1]
    i, j = np.nonzero(quad)
    flat = np.stack([i * g_shape[1] + j, i * g_shape[1] + j + 1, (i + 1) * g_shape[1] + j + 1, (i + 1) * g_shape[1] + j],
                    1)  # counter-clockwise in UV
    used, quads = np.unique(flat, return_inverse=True)
    quads = quads.reshape(-1, 4)
    tri_id, bary, uv = tri_id.ravel()[used], bary.reshape(-1, 3)[used], uv_grid.reshape(-1, 2)[used]

    m3 = surface.matrix[:3, :3]
    inv = np.linalg.inv(m3)
    co = surface.at(surface.P, tri_id, bary)
    normal = surface.at(surface.N, tri_id, bary)
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    world_n = normal @ inv  # (inverse transpose)
    world_n /= np.linalg.norm(world_n, axis=1, keepdims=True)
    direction = world_n @ inv.T  # local offset per world metre along the world normal
    # Mirrored UVs: quads counter-clockwise in UV would face down
    t = surface.P[tri_id]
    face_n = np.cross(t[:, 1] - t[:, 0], t[:, 2] - t[:, 0])
    t_uv = surface.UV[tri_id]
    det = (t_uv[:, 1, 0] - t_uv[:, 0, 0]) * (t_uv[:, 2, 1] - t_uv[:, 0, 1]) - \
          (t_uv[:, 1, 1] - t_uv[:, 0, 1]) * (t_uv[:, 2, 0] - t_uv[:, 0, 0])
    if np.mean(np.sign(det) * np.sign(np.sum(face_n * normal, 1))) < 0:
        quads = quads[:, ::-1]
    displaced = co + direction * ((relief.height(uv) - 1) * relief.depth)[:, None]
    world = displaced @ m3.T + surface.matrix[:3, 3]
    return dict(mask=mask.astype(np.float32), mask_box=mask_box, shadow_threshold=float(_encode(np.array(reach), margin, extra)),
                co=co, normal=normal, uv=uv, direction=direction, attrs=surface.at(surface.attrs, tri_id, bary),
                quads=quads, world=world, normal_mean=_unit(world_n.mean(0)))


def _unit(v):
    return v / max(np.linalg.norm(v), 1e-12)


def _patch_object(floor, material, surface, relief, geo, objects):
    """(Re)creates the patch object: child of the floor (local space = the floor's), floor material, Geometry Nodes
    displacement driven by the material's Depth and Mapping."""
    name = f'{floor.name} SPOM Contact'
    old = patch_object(floor)
    if old is not None:
        old_mesh = old.data
        bpy.data.objects.remove(old)
        if old_mesh.users == 0:
            bpy.data.meshes.remove(old_mesh)
    co, quads = geo['co'], geo['quads']
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(co))
    mesh.vertices.foreach_set('co', co.astype(np.float32).ravel())
    mesh.loops.add(quads.size)
    mesh.loops.foreach_set('vertex_index', quads.astype(np.int32).ravel())
    mesh.polygons.add(len(quads))
    mesh.polygons.foreach_set('loop_start', np.arange(0, quads.size, 4, dtype=np.int32))
    mesh.update(calc_edges=True)
    mesh.polygons.foreach_set('use_smooth', np.ones(len(quads), bool))
    corner = quads.ravel()
    uv_layer = mesh.uv_layers.new(name=surface.uv_name)
    uv_layer.data.foreach_set('uv', geo['uv'][corner].astype(np.float32).ravel())
    for k, attr_name in enumerate(('pom_dPdu', 'pom_dPdv', 'pom_II')):
        attr = mesh.attributes.new(attr_name, 'FLOAT_VECTOR', 'CORNER')
        attr.data.foreach_set('vector', geo['attrs'][corner, 3 * k:3 * k + 3].astype(np.float32).ravel())
    uv3 = np.column_stack([geo['uv'], np.zeros(len(co))])
    for attr_name, values in (('spom_uv', uv3), ('spom_dir', geo['direction']), ('spom_normal', geo['normal'])):
        mesh.attributes.new(attr_name, 'FLOAT_VECTOR', 'POINT').data.foreach_set('vector', values.astype(np.float32).ravel())
    mesh.materials.append(material)
    mesh.update()

    patch = bpy.data.objects.new(name, mesh)
    for collection in floor.users_collection:
        collection.objects.link(patch)
    patch.parent = floor  # identity parent inverse: same local space as the floor
    patch['spom_patch'] = 1.0
    patch['spom_contacts'] = {str(k): o for k, o in enumerate(objects)}
    patch.hide_select = True

    modifier = patch.modifiers.new(MODIFIER, 'NODES')
    modifier.node_group = bpy.data.node_groups.get(GN_NAME) or _gn_group()
    ids = {item.name: item.identifier for item in modifier.node_group.interface.items_tree if item.in_out == 'INPUT'}
    # Modifier inputs: modifier.properties.inputs.<id>.value (5.3), ID properties modifier[<id>] (5.0)
    new_api = hasattr(modifier, 'properties')
    path = lambda name: f'modifiers["{MODIFIER}"]' + (f'.properties.inputs.{ids[name]}.value' if new_api else f'["{ids[name]}"]')

    def set_input(name, value):
        if new_api:
            getattr(modifier.properties.inputs, ids[name]).value = value
        else:
            modifier[ids[name]] = value
    set_input('Height', relief.image)
    set_input('Depth', relief.depth)
    _drive(patch, path('Depth'), -1, material, f'node_tree.nodes["{module_pom.NODE_NAME}"].inputs["Depth"].default_value')
    node = relief.mapping_node
    for name, value in zip(('Location', 'Rotation', 'Scale'), relief.mapping):
        set_input(name, value)
        if node is not None and not node.inputs[name].is_linked:
            for k in range(3):
                _drive(patch, path(name), k, material, f'node_tree.nodes["{node.name}"].inputs["{name}"].default_value[{k}]')
    patch.update_tag()
    bpy.context.view_layer.update()
    return patch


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


def _subdivide(verts, tris, split):
    """Each triangle flagged in 'split' into 4 (shared edge midpoints)."""
    sel = tris[split]
    pairs = np.sort(np.stack([sel, np.roll(sel, -1, 1)], 2).reshape(-1, 2), 1)  # edges (0 1) (1 2) (2 0)
    unique, inverse = np.unique(pairs, axis=0, return_inverse=True)
    mid = len(verts) + inverse.reshape(-1, 3)
    verts = np.concatenate([verts, verts[unique].mean(1)])
    a, b, c = sel.T
    ab, bc, ca = mid.T
    new = np.concatenate([np.stack([a, ab, ca], 1), np.stack([ab, b, bc], 1), np.stack([ca, bc, c], 1),
                          np.stack([ab, bc, ca], 1)])
    return verts, np.concatenate([tris[~split], new])


def _bake(surface, relief, objects, depsgraph=None):
    """Object map: per texel of a box in the floor's mesh UV, the top and bottom (relief heights, 1 = floor surface,
    0 = Depth below) of the objects' first interval inside the relief layer, (0, 0) where none. Returns the C,H,W
    array (bottom row first), the box (u0, v0, width, height) and numbers for the report."""
    depth = relief.depth
    verts, tris = _object_mesh(objects, depsgraph)
    box = verts.min(0) - 2 * depth, verts.max(0) + 2 * depth
    coords, orient, curved = _floor_coords(surface, verts, *box)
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
    info = dict(slab_triangles=len(slab))
    if not len(pts):
        return np.zeros((3, 4, 4), np.float32), (0.0, 0.0, 1e-6, 1e-6), dict(info, shape=(4, 4))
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
    for k in np.nonzero((j0 <= j1) & (i0 <= i1))[0]:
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
    data = np.stack([top, bottom, present]).astype(np.float32)  # sampled without filtering (module_pom._objects)
    return data, (*origin, *(step * (W, H))), info


def _world_per_uv(surface):
    """World length per mesh UV unit of the floor (area ratio of its triangles)."""
    P, UV = surface.world.astype(np.float64), surface.UV.astype(np.float64)
    area = np.linalg.norm(np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0]), axis=1).sum()
    e1, e2 = UV[:, 1] - UV[:, 0], UV[:, 2] - UV[:, 0]
    return math.sqrt(area / max(np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0]).sum(), 1e-20))


def build_map(floor, objects, settle=False, depsgraph=None):
    """Creates or replaces the object map of 'floor' (its Silhouette POM material): the objects' part inside the relief
    layer, baked in the floor's UV space. The march meets it like the relief; a hit on an object makes the floor
    transparent (camera and shadow rays), so the object's own sunk surface shows between the stones. No geometry.
    'settle': first drop each object along the floor normal onto the relief. 'depsgraph': where the objects are (default
    the view layer's). Returns a dict of numbers."""
    import time
    material, objects = _checked(floor, objects)
    if patch_object(floor) is not None:
        remove(floor)
    relief = Relief(material)
    surface = _Surface(floor, material, depsgraph)
    drops = _settle_objects(surface, relief, objects) if settle else []
    t0 = time.perf_counter()
    data, box, info = _bake(surface, relief, objects, depsgraph)
    t1 = time.perf_counter()
    image = module_pom.new_image(f'{material.name}_pom_objects', data[:, ::-1], is_float=True)
    image['spom_box'] = box
    image['spom_floor'] = floor.name
    module_pom.set_objects(material.node_tree.nodes[module_pom.NODE_NAME].node_tree, image)
    floor['spom_objects'] = 1.0
    floor['spom_contacts'] = {str(k): o for k, o in enumerate(objects)}
    material.use_transparent_shadow = True  # light reaches the objects' sunk part between the stones
    return dict(info, bake=t1 - t0, image=time.perf_counter() - t1, triangles=0, drops=drops)


def remove(floor, objects=()):
    """Removes 'objects' from the floor's contact objects (object map or patch rebuilt around the others), or all of
    it if none of them remains or 'objects' is empty: object map / patch object and mask, and the floor's transparent
    shadows."""
    patch = patch_object(floor)
    material = pom_material(floor)
    keep = [o for o in contacts(floor) if o not in objects] if objects else []
    if floor.get('spom_objects') and keep:
        return build_map(floor, keep)
    if patch is not None and keep:
        return build(floor, keep, patch.get('spom_margin', 2.0), patch.get('spom_spacing', 3.0))
    if patch is not None:
        mesh = patch.data
        bpy.data.objects.remove(patch)
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    for key in ('spom_contact', 'spom_objects', 'spom_contacts'):
        if key in floor:
            del floor[key]
    if material is not None:
        pom = material.node_tree.nodes[module_pom.NODE_NAME]
        module_pom.set_contact(pom.node_tree, None)
        module_pom.set_objects(pom.node_tree, None)
        for suffix in ('contact', 'objects'):
            image = bpy.data.images.get(f'{material.name}_pom_{suffix}')
            if image is not None:
                bpy.data.images.remove(image)
        material.use_transparent_shadow = bool(pom.get('spom_relief_shadows', False))
    return None
