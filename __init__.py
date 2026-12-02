bl_info = {
    'name': 'Silhouette POM',
    'description': 'Parallax occlusion material with broken silhouettes, from a PBR texture set',
    'author': 'Amsy3D',
    'version': (0, 2, 1),
    'blender': (5, 0, 0),
    'location': 'Node Editor > SPOM',
    'category': 'Material',
}


import bpy
from bpy.types import (Panel, Operator, PropertyGroup)
from bpy.props import (EnumProperty, BoolProperty, FloatProperty, PointerProperty)

# Wall & base maps of larger images are computed at this size and upsampled (their cost: pixels x wall length)
WALL_MAX_SIZE = 2048

# Scene properties


class SPOMProperties(PropertyGroup):

    depth: FloatProperty(
        name='Depth',
        description='Relief depth, carved below the mesh surface',
        default=0.03, min=0.0, soft_max=0.2, precision=3, unit='LENGTH'
    )
    quality_enum: EnumProperty(
        name='Quality',
        description='Ray march density (Step Texels and Steps inputs of the node group, can be tweaked afterwards). '
                    'Higher is cleaner at grazing angles but slower to render',
        items=[('LOW', 'Low', 'EEVEE: a step every 32 texels of the ray, at least 8. Cycles: 8 steps'),
               ('MEDIUM', 'Medium', 'EEVEE: a step every 16 texels of the ray, at least 16. Cycles: 16 steps'),
               ('HIGH', 'High', 'EEVEE: a step every 8 texels of the ray, at least 32. Cycles: 32 steps')],
        default='MEDIUM'
    )
    tile_bool: BoolProperty(
        description='Seamless texture, relief continues across UV borders. '
                    'Off : relief is cut at the UV square borders (broken silhouette on open meshes)',
        default=False
    )
    invert_bool: BoolProperty(
        description='Flip the relief, for height maps where white is deep',
        default=False
    )
    normal_enum: EnumProperty(
        name='Normal Map',
        description='Convention of an existing normal map (green channel up or down)',
        items=[('AUTO', 'Auto', 'From the file name (gl / dx), else from the height map\'s slopes, else OpenGL'),
               ('OPENGL', 'OpenGL', 'Green up (Blender, Poly Haven nor_gl, ambientCG NormalGL)'),
               ('DIRECTX', 'DirectX', 'Green down (Unreal, nor_dx, NormalDX)')],
        default='AUTO'
    )
    light: PointerProperty(
        type=bpy.types.Object,
        name='Light',
        description='Optional light casting parallax self-shadows (no light : no self-shadowing)',
        poll=lambda self, obj: obj.type == 'LIGHT'
    )
    relief_shadows_bool: BoolProperty(
        description='The relief casts the shadows on other objects (shadow outline follows the relief). '
                    'Slower; in EEVEE a pale fringe can appear past the terminator. Off : the mesh casts them',
        default=False
    )
    contact_method_enum: EnumProperty(
        name='Method',
        description='How objects meet the relief',
        items=[('MAP', 'Object Map', 'No geometry: the objects\' part inside the relief layer is baked into a small image '
                                     'the parallax march meets like the stones; where it meets an object first, the floor '
                                     'turns transparent and the object\'s own sunk surface shows'),
               ('PATCH', 'Patch', 'Real displaced geometry around the objects (dense mesh, hundreds of thousands of '
                                  'triangles)')],
        default='MAP'
    )
    contact_margin: FloatProperty(
        name='Margin',
        description='Contact patch: how far around the objects (in relief Depths) the floor becomes real geometry. '
                    'Wider hides the base better at grazing views, more triangles',
        default=2.0, min=0.5, soft_max=6.0
    )
    contact_spacing: FloatProperty(
        name='Spacing',
        description='Contact patch: one vertex every this many height map texels (1 = full detail, 4 = 16x fewer '
                    'triangles)',
        default=3.0, min=1.0, soft_max=8.0
    )
    contact_auto_bool: BoolProperty(
        description='Contact: update it by itself when the contact objects are moved, rotated, scaled or edited, or '
                    'the Depth changes (once they stop changing; object map: also on frame change, for animation)',
        default=True
    )
    contact_settle_bool: BoolProperty(
        description='Contact: first move each object down (along the floor normal) until it rests on the relief',
        default=False
    )


# Operators


class SPOM_OT_Generate(Operator):
    bl_idname = 'spom.generate'
    bl_label = 'Generate Silhouette POM Material'
    bl_description = ('Parallax occlusion material with broken silhouettes on the active object, from the selected '
                      'color image and the height / normal / roughness / AO maps wired to the material or named like '
                      'it in its folder (missing maps are derived)')

    @classmethod
    def poll(self, context):
        if context.active_node is not None and context.object is not None:
            # Object mode : edit mode mesh data would be stale and the baked attributes lost
            return (context.area.type == 'NODE_EDITOR'
                    and context.active_node.bl_idname == 'ShaderNodeTexImage'
                    and context.object.type == 'MESH' and context.mode == 'OBJECT')
        return False

    def execute(self, context):
        from . import module_pom, utils
        import time

        color_node = context.active_node
        color_image = color_node.image
        if color_image is None:
            self.report({'WARNING'}, 'Selected image node must have an image assigned to it.')
            return {'CANCELLED'}
        if not context.object.data.uv_layers:
            self.report({'WARNING'}, 'Active object must have a UV map.')
            return {'CANCELLED'}
        t0 = time.perf_counter()
        material, props = context.material, context.scene.spom
        found, disp, notes = module_pom.find_maps(material, color_node)
        if 'height' not in found and 'normal' not in found:
            self.report({'ERROR'}, f'No height or normal map found for {color_image.name}. Silhouette POM needs a '
                                   'height (displacement) map or a normal map : wired to the material (Displacement, '
                                   'Bump or Normal Map node) or next to the color image, named like it '
                                   '(e.g. stone_diff.jpg + stone_disp.png / stone_nor_gl.png).')
            return {'CANCELLED'}

        color_pixels = utils.image_to_array(color_image)
        size = module_pom.texture_size(context.object, color_node)
        maps, depth = existing_maps(material, color_pixels, size, found, disp, notes, props)
        t1 = time.perf_counter()

        # Images, curvature bake & node group
        pom = module_pom.generate(context.object, material, color_node, maps,
                                  depth=depth, quality=props.quality_enum,
                                  tile=props.tile_bool, light=props.light,
                                  relief_shadows=props.relief_shadows_bool)
        # Sources for a re-run (the BSDF's inputs now come from the group)
        pom['spom_maps'] = {role: {'image': image.name, 'channel': -1 if channel is None else channel}
                            for role, (image, channel) in found.items()}
        # True displacement would add the relief a second time (Cycles, EEVEE), as the bump of it would
        output = next((n for n in material.node_tree.nodes if n.bl_idname == 'ShaderNodeOutputMaterial'
                       and n.is_active_output), None)
        for link in output.inputs['Displacement'].links if output else ():
            if not link.is_muted:
                link.is_muted = True
                notes.append('Material Output Displacement link muted (unmute it to go back to true displacement)')
        notes.append(f'Depth {depth * 1000:.1f} mm, maps {t1 - t0:.1f} s, material {time.perf_counter() - t1:.1f} s')
        for note in notes:
            print('Silhouette POM :', note)
        self.report({'INFO'}, ' | '.join(notes))
        return {'FINISHED'}


class SPOM_OT_ContactPatch(Operator):
    bl_idname = 'spom.contact_patch'
    bl_label = 'Contact'
    bl_description = ('The selected objects sink into the active object\'s Silhouette POM floor: the stones in front '
                      'cover their base. Object Map: no geometry; Patch: displaced mesh around them')
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(self, context):
        from . import module_contact
        return context.mode == 'OBJECT' and module_contact.pom_material(context.object) is not None

    def execute(self, context):
        from . import module_contact
        import time
        floor, props = context.object, context.scene.spom
        t0 = time.perf_counter()
        objects = list(context.selected_objects) + module_contact.contacts(floor)
        try:
            if props.contact_method_enum == 'MAP':
                info = module_contact.build_map(floor, objects, props.contact_settle_bool)
            else:
                info = module_contact.build(floor, objects, props.contact_margin, props.contact_spacing,
                                            props.contact_settle_bool)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        _contact_seen[floor.name] = _contact_fingerprint(floor)  # settle moved objects: no auto rebuild for that
        _refresh_viewport(floor)
        drops = ''.join(f', settled {d * 1000:+.1f} mm' for d in info['drops'])
        what = f'object map {info["shape"][1]} x {info["shape"][0]}' if props.contact_method_enum == 'MAP' else \
            f'patch, {info["triangles"]:,} triangles'
        self.report({'INFO'}, f'Contact: {what}{drops}, {time.perf_counter() - t0:.2f} s')
        return {'FINISHED'}


class SPOM_OT_ContactRemove(Operator):
    bl_idname = 'spom.contact_remove'
    bl_label = 'Remove'
    bl_description = ('Remove the selected objects from the active floor\'s contact objects, or all of them if only '
                      'the floor is selected')
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(self, context):
        from . import module_contact
        return context.mode == 'OBJECT' and context.object is not None and \
            bool(module_contact.contacts(context.object))

    def execute(self, context):
        from . import module_contact
        floor = context.object
        try:
            module_contact.remove(floor, [o for o in context.selected_objects if o != floor])
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        _refresh_viewport(floor)
        return {'FINISHED'}


def existing_maps(material, color_img, size, found, disp, notes, props):
    """Maps for module_pom.generate from the user's maps 'found' (module_pom.find_maps) and the colour image (C,H,W
    numpy), and the relief depth : Displacement Scale x the height range used if there is a Displacement node,
    else the panel's Depth. Missing maps are derived : normal & AO from the height, height from the normal."""
    from . import module_pbr_maps, module_pom
    shape, seamless = color_img.shape[1:], props.tile_bool
    read = lambda role, channel=None: module_pom.read_image(found[role][0], found[role][1] if channel is None else channel, shape)
    normal_img = found['normal'][0] if 'normal' in found else None
    convention = props.normal_enum if props.normal_enum != 'AUTO' else \
        normal_img and module_pbr_maps.map_role(normal_img.filepath or normal_img.name)[2]
    normal = None
    depth = props.depth
    if 'height' in found:
        height, lo, hi = module_pbr_maps.height_from_file(read('height', found['height'][1] or 0), seamless)
        if disp is not None:
            scale = disp.inputs['Scale'].default_value
            if disp.space == 'OBJECT':
                scale *= sum(bpy.context.object.matrix_world.to_scale()) / 3
            depth = scale * (hi - lo)
            notes.append(f'Depth = Displacement Scale {scale:g} x height range {lo:.3f}..{hi:.3f} used')
        if normal_img is not None and convention is None:
            normal = read('normal')
            convention, red, green = module_pbr_maps.normal_convention(normal, height)
            if abs(green) < 0.1:
                convention = 'OPENGL'
                notes.append(f'normal map convention unclear from its slopes (green {green:+.2f}) : OpenGL assumed')
            else:
                notes.append(f'normal map {convention} from its slopes vs the height (red {red:+.2f}, green {green:+.2f})')
            if red < 0:
                notes.append('WARNING : the height map looks inverted relative to the normal map (try Invert relief)')
        if props.invert_bool:
            height = 1 - height
        maps = module_pbr_maps.maps_from_height(color_img, height, depth / size, seamless, normal=normal_img is None,
                                                ao='ao' not in found, max_size=WALL_MAX_SIZE)
        if normal_img is None:
            notes.append('normal derived from the height')
    else:
        normal = read('normal')
        gl = normal.copy()
        if convention == 'DIRECTX':
            gl[1] = 1 - gl[1]
        maps = module_pbr_maps.apply(color_img, seamless, normal=gl, depth=depth / size, invert=props.invert_bool,
                                     max_size=WALL_MAX_SIZE)
        del maps['normal'], maps['roughness']  # (the user's normal map is used below; roughness is not invented)
        if 'ao' in found:
            del maps['ao']
        notes.append('height integrated from the normal map')
    if normal_img is not None:
        notes.append(f'normal map convention {convention or "OPENGL (default)"}')
        if convention != 'DIRECTX' and not props.invert_bool:
            maps['normal'] = normal_img
        else:
            normal = read('normal') if normal is None else normal
            if convention == 'DIRECTX':
                normal[1] = 1 - normal[1]
            if props.invert_bool:
                normal[:2] = 1 - normal[:2]
            maps['normal'] = module_pom.new_image(f'{material.name}_pom_normal', normal, is_float=normal_img.is_float)
    if 'ao' not in found:
        notes.append('AO derived from the height')
    for role in ('ao', 'roughness'):
        if role in found:
            image, channel = found[role]
            maps[role] = image if channel is None else \
                module_pom.new_image(f'{material.name}_pom_{role}', read(role), is_float=False)
    if props.invert_bool:
        notes.append('relief inverted')
    return maps, depth


# UI


class SPOM_PT_Panel(Panel):
    bl_idname = 'SPOM_PT_Panel'
    bl_label = 'Silhouette POM'
    bl_space_type = 'NODE_EDITOR'
    bl_region_type = 'UI'
    bl_category = 'SPOM'

    @classmethod
    def poll(self, context):
        return context.object is not None

    def draw(self, context):
        layout = self.layout
        props = context.scene.spom
        layout.prop(props, 'depth')
        row = layout.row()
        row.label(text='Quality')
        row.prop(props, 'quality_enum', text='')
        layout.prop(props, 'tile_bool', text='Seamless (tile)')
        layout.prop(props, 'invert_bool', text='Invert relief')
        row = layout.row()
        row.label(text='Normal Map')
        row.prop(props, 'normal_enum', text='')
        layout.prop(props, 'light')
        layout.prop(props, 'relief_shadows_bool', text='Relief Shadows')
        layout.operator('spom.generate')
        from . import module_pom
        mat = context.object.active_material
        pom = mat.node_tree.nodes.get(module_pom.NODE_NAME) if mat and mat.node_tree else None
        if pom is not None and 'Steps' in pom.inputs:
            steps = pom.inputs['Steps'].default_value
            if steps > module_pom.CYCLES_MAX_STEPS:
                layout.label(text=f'Cycles marches {module_pom.CYCLES_MAX_STEPS} of the {steps} Steps', icon='INFO')
            if steps > module_pom.CYCLES_MAX_OBJECT_STEPS and context.object.get('spom_objects'):
                layout.label(text=f'Cycles: object map marches {module_pom.CYCLES_MAX_OBJECT_STEPS} steps', icon='INFO')
        layout.label(text='Contact (objects, then floor)')
        layout.row().prop(props, 'contact_method_enum', expand=True)
        if props.contact_method_enum == 'PATCH':
            row = layout.row()
            row.prop(props, 'contact_margin')
            row.prop(props, 'contact_spacing')
        layout.prop(props, 'contact_settle_bool', text='Settle objects')
        layout.prop(props, 'contact_auto_bool', text='Auto update')
        row = layout.row()
        row.operator('spom.contact_patch')
        row.operator('spom.contact_remove')


# Registration


classes = (SPOMProperties, SPOM_OT_Generate, SPOM_OT_ContactPatch, SPOM_OT_ContactRemove, SPOM_PT_Panel)


# Mesh refresh : the baked UV frame and curvature (pom_* attributes) go stale when the mesh is edited (extrude,
# unwrap, shading...). Re-bake them, in milliseconds, whenever a mesh carrying them changes in Object mode
# (leaving Edit / Sculpt mode included). Keyed by mesh, compared by a fingerprint of what the bake reads.
_baked = {}


def _fingerprint(mesh):
    import numpy as np
    uv_layer = next((layer for layer in mesh.uv_layers if layer.active_render), None)
    parts = []
    for data, attr, n, dtype in ((mesh.vertices, 'co', 3, np.float32), (mesh.loops, 'vertex_index', 1, np.int32),
                                 (mesh.corner_normals, 'vector', 3, np.float32),
                                 (uv_layer.uv if uv_layer else (), 'vector', 2, np.float32)):
        a = np.empty(len(data) * n, dtype)
        if len(data):
            data.foreach_get(attr, a)
        parts.append(a.tobytes())
    return hash(tuple(parts))


# Contact patch auto update : the patch is built around the objects as they were. When they (or the Depth) change,
# rebuild it once they have stopped changing for CONTACT_QUIET seconds and no modal operator (grab, scale...) runs.
CONTACT_QUIET = 0.4
_contact_seen = {}  # floor name -> fingerprint of what its patch was built from
_contact_changed = {}  # floor name -> time of the last change not built yet


def _contact_fingerprint(floor, depsgraph=None):
    """What the floor's contact was built from. 'depsgraph': the render's while an animation renders (the original
    objects do not move then)."""
    from . import module_contact, module_pom
    at = (lambda o: o.evaluated_get(depsgraph)) if depsgraph is not None else (lambda o: o)  # noqa: E731
    material = module_contact.pom_material(floor)
    items = [tuple(map(tuple, at(floor).matrix_world))]
    if material is not None:
        items.append(material.node_tree.nodes[module_pom.NODE_NAME].inputs['Depth'].default_value)
    for obj in module_contact.contacts(floor):
        items += [obj.name, tuple(map(tuple, at(obj).matrix_world)), tuple(at(obj).dimensions)]  # dimensions: edits
    return hash(tuple(items))


def _refresh_viewport(floor):
    """EEVEE's viewport can keep drawing the floor with its material's previous object map / contact state after
    the node group changes in a running session (seen on 5.3 with 0.1.0 and 0.2.0; final renders and reopened files
    are right). A change of a material setting re-syncs it: flip backface culling twice around a depsgraph update."""
    from . import module_contact
    material = module_contact.pom_material(floor)
    if material is None:
        return
    material.use_backface_culling = not material.use_backface_culling
    bpy.context.view_layer.update()
    material.use_backface_culling = not material.use_backface_culling


def _contact_timer():
    import time
    from . import module_contact
    context = bpy.context
    busy = context.mode != 'OBJECT' or any(window.modal_operators for window in context.window_manager.windows)
    now = time.monotonic()
    for name, changed in list(_contact_changed.items()):
        if busy or now - changed < CONTACT_QUIET:
            continue
        del _contact_changed[name]
        floor = bpy.data.objects.get(name)
        if floor is not None:
            _rebuild_contact(floor)
            _refresh_viewport(floor)
    return CONTACT_QUIET / 2 if _contact_changed else None


def _rebuild_contact(floor, depsgraph=None):
    """Rebuilds the floor's object map or patch around its contact objects (no settle)."""
    from . import module_contact
    objects = module_contact.contacts(floor)
    patch = module_contact.patch_object(floor)
    if not objects:  # its objects were deleted: no hole left behind
        module_contact.remove(floor)
    elif floor.get('spom_objects') or patch:
        try:
            if floor.get('spom_objects'):
                module_contact.build_map(floor, objects, depsgraph=depsgraph)
            else:
                module_contact.build(floor, objects, patch['spom_margin'], patch['spom_spacing'])
        except ValueError as e:
            print('Silhouette POM : contact not updated :', e)
    _contact_seen[floor.name] = _contact_fingerprint(floor, depsgraph)


def _contact_floors(scene):
    from . import module_contact
    # ponytail: scans the scene's objects on every update; a floor registry if scenes get huge
    return [obj for obj in scene.objects if (obj.get('spom_objects') or obj.get('spom_contact'))
            and (module_contact.contacts(obj) or module_contact.pom_material(obj))]  # no contacts left: cleared


@bpy.app.handlers.persistent
def _contact_frame(scene, depsgraph=None):
    """Frame change (animation, renders): object maps follow their objects at once (a bake takes milliseconds)."""
    if not scene.spom.contact_auto_bool:
        return
    render = depsgraph if depsgraph is not None and depsgraph.mode == 'RENDER' else None
    for floor in _contact_floors(scene):
        if floor.get('spom_objects') and _contact_seen.get(floor.name) != _contact_fingerprint(floor, render):
            _contact_changed.pop(floor.name, None)
            _rebuild_contact(floor, render)
            if render is not None:
                render.update()  # the frame about to render sees the new map


def _watch_contacts(scene):
    import time
    if not scene.spom.contact_auto_bool:
        return
    for floor in _contact_floors(scene):
        fingerprint = _contact_fingerprint(floor)
        if _contact_seen.setdefault(floor.name, fingerprint) != fingerprint:  # first sight: trust the patch
            _contact_seen[floor.name] = fingerprint
            _contact_changed[floor.name] = time.monotonic()
            if not bpy.app.timers.is_registered(_contact_timer):
                bpy.app.timers.register(_contact_timer, first_interval=CONTACT_QUIET)


@bpy.app.handlers.persistent
def _refresh_meshes(scene, depsgraph):
    from . import module_pom
    # Not while rendering: the original objects keep their pre-render pose then, and watching them would mark the
    # map as built for that pose, so the frame that matches it would skip its bake (_contact_frame bakes for renders)
    if depsgraph.mode != 'RENDER' and not bpy.app.is_job_running('RENDER'):
        _watch_contacts(scene)
    for update in depsgraph.updates:
        obj = getattr(update.id, 'original', None)
        if (not update.is_updated_geometry or not isinstance(obj, bpy.types.Object) or obj.type != 'MESH'
                or obj.mode != 'OBJECT' or 'spom_patch' in obj):  # contact patches carry the floor's values
            continue
        mesh = obj.data
        if mesh.library is not None or 'pom_dPdu' not in mesh.attributes or not mesh.uv_layers:
            continue
        # ponytail: fingerprint costs ~1 ms per 20k corners on every geometry update of these meshes
        fingerprint = _fingerprint(mesh)
        if _baked.get(mesh.session_uid) != fingerprint:
            module_pom.bake_surface_attributes(mesh)  # writes attributes only: the fingerprint stays valid
            _baked[mesh.session_uid] = fingerprint


def register():
    # Reinstalled / re-enabled in a running Blender: only this file is reloaded, the other modules stay the old
    # ones in memory. Reload them too, dependencies first.
    import importlib
    import sys
    for name in ('utils', 'module_pbr_maps', 'module_pom', 'module_contact'):
        module = sys.modules.get(f'{__package__}.{name}')
        if module is not None:
            importlib.reload(module)
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.spom = PointerProperty(type=SPOMProperties)
    bpy.app.handlers.depsgraph_update_post.append(_refresh_meshes)
    bpy.app.handlers.frame_change_post.append(_contact_frame)


def unregister():
    if _refresh_meshes in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_refresh_meshes)
    if _contact_frame in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(_contact_frame)
    for cls in classes:
        bpy.utils.unregister_class(cls)
    del bpy.types.Scene.spom
