bl_info = {
    'name': 'Hewn',
    'description': 'Parallax relief with real outlines: a parallax occlusion material whose relief breaks the '
                   'silhouette, from a PBR texture set',
    'author': 'Amsy3D',
    'version': (0, 4, 6),
    'blender': (5, 0, 0),
    'location': 'Shader Editor > Sidebar > Hewn',
    'category': 'Material',
}


import bpy
from bpy.types import (Panel, Operator, PropertyGroup)
from bpy.props import (EnumProperty, BoolProperty, FloatProperty, PointerProperty)

# Wall & base maps of larger images are computed at this size and upsampled (their cost: pixels x wall length)
WALL_MAX_SIZE = 2048

# Scene properties


def _active_floor():
    """Active scene object if it is a Hewn floor (carries a Hewn material and is not strictly a contact prop
    resting on another Hewn floor), else None."""
    from . import module_contact
    obj = getattr(bpy.context, 'object', None)
    if obj is None or module_contact.pom_material(obj) is None:
        return None
    # Its contacts all outrank it (a Hewn wall or rock that only maps the floor it stands in): a prop, not a floor
    if module_contact.host_floors(obj) and all(
            module_contact.pom_material(c) is not None and module_contact.outranks(c.dimensions, obj.dimensions, c.name, obj.name)
            for c in module_contact.contacts(obj)):
        return None
    return obj


def _get_blend_prop(self, key, default):
    floor = _active_floor()
    if floor is not None:
        return floor.get(key, default)
    return default


def _get_blend_height(self):
    from . import module_contact
    floor = _active_floor()
    if floor is not None:
        return float(floor.get('spom_blend_height', module_contact.default_blend_height(floor)))
    return module_contact.BLEND_DEFAULTS['height']


def _set_blend_prop(self, key, value):
    floor = _active_floor()
    if floor is not None:
        floor[key] = value


def _redraw_viewports():
    for window in bpy.context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def _on_blend_bool_change(self, context):
    """Live-syncs loose-floor contact material blending toggle on the active Hewn floor."""
    from . import module_contact
    floor = _active_floor()
    if floor is None:
        return
    if floor.get('spom_blend', False):
        objs = module_contact.contacts(floor)
        if objs:
            s = module_contact.blend_settings(floor)
            module_contact.apply_blend(floor, objs, height=s['height'], coverage=s['coverage'], slope_min=s['slope_min'])
            _contact_seen[floor.name] = _contact_state(floor)[1]
            _contact_changed.pop(floor.name, None)
            _refresh_viewport(floor)
        elif context.scene.spom.contact_auto_bool:
            cands = _contact_state(floor)[0]
            if cands:
                _rebuild_contact(floor, objects=cands)
                _contact_changed.pop(floor.name, None)
                _refresh_viewport(floor)
    else:
        module_contact.remove_blend(floor, clear_floor_flag=True)
        _contact_seen[floor.name] = _contact_state(floor)[1]
        _contact_changed.pop(floor.name, None)
        _refresh_viewport(floor)


def _on_blend_param_change(self, context):
    """Instant live-sync of loose-floor contact blend sliders without rebuilding node groups or re-reading maps."""
    from . import module_contact
    floor = _active_floor()
    if floor is None or not floor.get('spom_blend', False):
        return
    if not module_contact.update_blend_params(floor):
        objs = module_contact.contacts(floor)
        if objs:
            s = module_contact.blend_settings(floor)
            module_contact.apply_blend(floor, objs, height=s['height'], coverage=s['coverage'], slope_min=s['slope_min'])
            _refresh_viewport(floor)
    else:
        _redraw_viewports()
    _contact_seen[floor.name] = _contact_state(floor)[1]
    _contact_changed.pop(floor.name, None)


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
    contact_auto_bool: BoolProperty(
        description='Contact by itself: every mesh that renders and reaches into the relief of a Hewn floor '
                    'gets an Object Map contact (Remove keeps an object out, Contact brings it back), rebuilt when '
                    'objects move or Depth changes and on frame change (animation, renders). Transparent shadows are on '
                    'while a contact exists',
        default=True
    )
    contact_settle_bool: BoolProperty(
        description='Contact: first move each object down (along the floor normal) until it rests on the relief',
        default=False
    )
    contact_blend_bool: BoolProperty(
        name='Loose floor blend',
        description='Deposit floor sediment and clustered loose grains on objects where they meet a loose floor '
                    '(gravel, pebbles, soil, sand). Leave off for paving, cobbles and set stone',
        default=False,
        get=lambda self: bool(_get_blend_prop(self, 'spom_blend', False)),
        set=lambda self, v: _set_blend_prop(self, 'spom_blend', bool(v)),
        update=_on_blend_bool_change
    )
    contact_blend_smooth: BoolProperty(
        name='Smooth',
        description='Fade the objects into the floor\'s own material towards the seam (colour, roughness and '
                    'lighting run on across it), for any floor: no hard line where two meshes meet. '
                    'Off: loose sediment and grains banked against the objects',
        default=False,
        get=lambda self: bool(_get_blend_prop(self, 'spom_blend_smooth', False)),
        set=lambda self, v: _set_blend_prop(self, 'spom_blend_smooth', bool(v)),
        update=_on_blend_param_change
    )
    contact_blend_height: FloatProperty(
        name='Blend Height',
        description='Height above the floor relief reached by banked sediment and loose grains '
                    '(auto-scaled from floor Depth; raise for deep drift/pebbles)',
        default=0.012, min=0.0, soft_max=0.3, max=1.0, precision=4, unit='LENGTH',
        get=_get_blend_height,
        set=lambda self, v: _set_blend_prop(self, 'spom_blend_height', float(v)),
        update=_on_blend_param_change
    )
    contact_blend_coverage: FloatProperty(
        name='Coverage',
        description='Density of the banked contact collar and clustered loose grains along the seam',
        default=0.50, min=0.0, max=1.0, precision=2,
        get=lambda self: float(_get_blend_prop(self, 'spom_blend_coverage', 0.50)),
        set=lambda self, v: _set_blend_prop(self, 'spom_blend_coverage', float(v)),
        update=_on_blend_param_change
    )
    contact_blend_slope: FloatProperty(
        name='Slope Min',
        description='Minimum upward normal dot product (angle of repose) for coarse grains; '
                    'overhangs (<0) always shed, and raising >=0.55 clears vertical flanks completely',
        default=0.35, min=-1.0, max=1.0, precision=2,
        get=lambda self: float(_get_blend_prop(self, 'spom_blend_slope', 0.35)),
        set=lambda self, v: _set_blend_prop(self, 'spom_blend_slope', float(v)),
        update=_on_blend_param_change
    )


# Operators


class SPOM_OT_Generate(Operator):
    bl_idname = 'spom.generate'
    bl_label = 'Generate Hewn Material'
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
        # Generate blocks Blender for 1-20 s (maps of a 4K set): Blender's progress cursor shows it is working
        wm = context.window_manager
        wm.progress_begin(0, 100)
        try:
            return self._generate(context, wm.progress_update)
        finally:
            wm.progress_end()

    def _generate(self, context, progress):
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
            self.report({'ERROR'}, f'No height or normal map found for {color_image.name}. Hewn needs a '
                                   'height (displacement) map or a normal map : wired to the material (Displacement, '
                                   'Bump or Normal Map node) or next to the color image, named like it '
                                   '(e.g. stone_diff.jpg + stone_disp.png / stone_nor_gl.png).')
            return {'CANCELLED'}

        progress(10)
        color_pixels = utils.image_to_array(color_image)
        size = module_pom.texture_size(context.object, color_node)
        progress(20)
        maps, depth = existing_maps(material, color_pixels, size, found, disp, notes, props)
        t1 = time.perf_counter()
        progress(80)

        # Images, curvature bake & node group
        pom = module_pom.generate(context.object, material, color_node, maps,
                                  depth=depth, quality=props.quality_enum,
                                  tile=props.tile_bool, light=props.light,
                                  relief_shadows=props.relief_shadows_bool)
        from . import module_contact
        # Force contact & blend refresh on this floor (if it has contacts) AND on any host floor this object rests on.
        # Use a unique dirty sentinel rather than pop() so _watch_contacts never treats stale maps as first-sight fresh.
        _contact_seen[context.object.name] = object()
        if context.object.get('spom_objects') and module_contact.contacts(context.object):
            _rebuild_contact(context.object)
            _contact_changed.pop(context.object.name, None)
            _refresh_viewport(context.object)
        for hf in module_contact.host_floors(context.object):
            _contact_seen[hf.name] = object()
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
            print('Hewn :', note)
        self.report({'INFO'}, ' | '.join(notes))
        return {'FINISHED'}


class SPOM_OT_Contact(Operator):
    bl_idname = 'spom.contact'
    bl_label = 'Contact'
    bl_description = ('The selected objects sink into the active object\'s Hewn floor: the stones in front '
                      'cover their base (Object Map: no geometry)')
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
        for obj in context.selected_objects:  # back in after a Remove
            if 'spom_no_contact' in obj:
                del obj['spom_no_contact']
        objects = list(context.selected_objects) + module_contact.contacts(floor)
        if props.contact_blend_bool:
            floor['spom_blend'] = True
            floor['spom_blend_height'] = props.contact_blend_height
            floor['spom_blend_coverage'] = props.contact_blend_coverage
            floor['spom_blend_slope'] = props.contact_blend_slope
        try:
            info = module_contact.build_map(floor, objects, props.contact_settle_bool)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        # Remember manually added objects so auto-update / F12 never silently drops them (e.g. equal/larger Hewn mesh)
        manual = [o for o in dict.fromkeys(list(module_contact._alive_key(floor, 'spom_manual_contacts'))
                                           + [o for o in context.selected_objects if o != floor and o.type == 'MESH'])]
        if manual:
            floor['spom_manual_contacts'] = {str(k): o for k, o in enumerate(manual)}
        _contact_seen[floor.name] = _contact_state(floor)[1]  # settle moved objects: no auto rebuild for that
        _contact_changed.pop(floor.name, None)
        _refresh_viewport(floor)
        drops = ''.join(f', settled {d * 1000:+.1f} mm' for d in info['drops'])
        self.report({'INFO'}, f'Contact: object map {info["shape"][1]} x {info["shape"][0]}{drops}, '
                              f'{time.perf_counter() - t0:.2f} s')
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
        removed = [o for o in context.selected_objects if o != floor] or module_contact.contacts(floor)
        try:
            module_contact.remove(floor, removed)
        except ValueError as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}
        for obj in removed:  # or auto contact puts them straight back (Contact with them selected: back in)
            obj['spom_no_contact'] = True
        if 'spom_manual_contacts' in floor:
            rem_manual = [o for o in module_contact._alive_key(floor, 'spom_manual_contacts') if o not in removed]
            if rem_manual:
                floor['spom_manual_contacts'] = {str(k): o for k, o in enumerate(rem_manual)}
            else:
                del floor['spom_manual_contacts']
        _contact_seen[floor.name] = _contact_state(floor)[1]
        _contact_changed.pop(floor.name, None)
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
    bl_label = 'Hewn'
    bl_space_type = 'NODE_EDITOR'
    bl_region_type = 'UI'
    bl_category = 'Hewn'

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
        pom = module_pom.find_node(mat.node_tree) if mat and mat.node_tree else None
        if pom is not None and 'Steps' in pom.inputs:
            steps = pom.inputs['Steps'].default_value
            if steps > module_pom.CYCLES_MAX_STEPS:
                layout.label(text=f'Cycles marches {module_pom.CYCLES_MAX_STEPS} of the {steps} Steps', icon='INFO')
            if steps > module_pom.CYCLES_MAX_OBJECT_STEPS and context.object.get('spom_objects'):
                layout.label(text=f'Cycles: object map marches {module_pom.CYCLES_MAX_OBJECT_STEPS} steps', icon='INFO')
        layout.label(text='Contact (auto: objects in the relief)')
        warning = _contact_warning.get(context.object.name)
        if warning:  # wrapped: a panel label cuts long text
            import textwrap
            for k, line in enumerate(textwrap.wrap(warning, 40)):
                layout.label(text=line, icon='ERROR' if k == 0 else 'BLANK1')
        layout.prop(props, 'contact_settle_bool', text='Settle objects')
        layout.prop(props, 'contact_auto_bool', text='Auto update')
        from . import module_contact
        floor = _active_floor()
        hosts = module_contact.host_floors(context.object) if floor is None else []
        if hosts:
            names = ', '.join(h.name for h in hosts[:3])
            layout.label(text=f'Contact on: {names}', icon='INFO')
            layout.label(text='Select floor to edit blend', icon='BLANK1')
        else:
            col = layout.column()
            col.enabled = floor is not None
            col.prop(props, 'contact_blend_bool', text='Blend into floor')
            if floor is not None and props.contact_blend_bool:
                if not module_contact.contacts(floor):
                    col.label(text='No contacts yet (click Contact)', icon='INFO')
                col.prop(props, 'contact_blend_smooth')
                col.prop(props, 'contact_blend_height')
                if not props.contact_blend_smooth:
                    col.prop(props, 'contact_blend_coverage')
                    col.prop(props, 'contact_blend_slope')
        row = layout.row()
        row.operator('spom.contact')
        row.operator('spom.contact_remove')


# Registration


classes = (SPOMProperties, SPOM_OT_Generate, SPOM_OT_Contact, SPOM_OT_ContactRemove, SPOM_PT_Panel)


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


# Contact auto update : the object map is built around the objects as they were. When they (or the Depth) change,
# rebuild it once they have stopped changing for CONTACT_QUIET seconds and no modal operator (grab, scale...) runs.
CONTACT_QUIET = 0.4
_contact_seen = {}  # floor name -> fingerprint of what its object map was built from
_contact_changed = {}  # floor name -> time of the last change not built yet


def _contact_fingerprint(floor, objects, depsgraph=None):
    """What the floor's contact is built from ('objects': its contact objects). 'depsgraph': the render's while an
    animation renders (the original objects do not move then)."""
    from . import module_contact, module_pom
    at = (lambda o: o.evaluated_get(depsgraph)) if depsgraph is not None else (lambda o: o)  # noqa: E731
    material = module_contact.pom_material(floor)
    items = [tuple(map(tuple, at(floor).matrix_world)), tuple(at(floor).dimensions),
             bool(floor.get('spom_objects')), tuple(module_contact.blend_settings(floor).items())]  # map lost (undo...): rebuilt
    if material is not None:
        pom = module_pom.find_node(material.node_tree)
        map_node = module_contact._mapping(pom)
        items += [material.name, pom.inputs['Depth'].default_value,
                  pom.inputs['Tile'].default_value if 'Tile' in pom.inputs else 0.0,
                  pom.inputs['Floor Cut'].default_value if 'Floor Cut' in pom.inputs else 0.0,
                  pom.inputs['Clip Margin'].default_value if 'Clip Margin' in pom.inputs else 0.0,
                  module_contact._mapping_values(map_node), module_contact._mapping_type(map_node)]
    for obj in objects:
        items += [obj.name, tuple(map(tuple, at(obj).matrix_world)), tuple(at(obj).dimensions),  # dimensions: edits
                  module_contact.relief_key(obj)]  # its own Hewn relief (Depth, Mapping): baked from it
    return hash(tuple(items))


# Automatic contact: every Hewn floor gets an object map of the meshes that reach into its relief layer.
# Candidates = world bounding box overlapping the floor's grown by Depth; the bake decides (no triangle in the layer:
# not a contact).
_contact_warning = {}  # floor name -> why its contact could not be built (shared material)


def _rendering(view_layer):
    """Original objects that render: own hide_render off and in a collection reached from the scene collection
    through collections that are neither disabled in renders nor excluded from the view layer (any such path)."""
    found, todo = set(), [view_layer.layer_collection]
    while todo:
        layer = todo.pop()
        if layer.exclude or layer.collection.hide_render:
            continue
        found.update(o.original for o in layer.collection.objects if not o.original.hide_render)
        todo += layer.children
    return found


def _boxes(view_layer, original=None):
    """Objects of the view layer that render (originals), their world bounding boxes (lo, hi: N,3) and rotation-
    invariant intrinsic world dimensions (dims: N,3), read in one pass. 'view_layer': an evaluated one (render
    depsgraph, with its 'original') gives the evaluated poses."""
    import numpy as np
    layer_objects = view_layer.objects
    objects = list(layer_objects)
    n = len(objects)
    if not n:
        empty = np.empty((0, 3), np.float32)
        return [], empty, empty, empty
    m, b = np.empty(n * 16, np.float32), np.empty(n * 24, np.float32)
    if None in objects:  # the base of an object just deleted, until the view layer syncs: one by one
        objects = [o for o in objects if o is not None]
        n = len(objects)
        if not n:
            empty = np.empty((0, 3), np.float32)
            return [], empty, empty, empty
        m = np.array([np.array(o.matrix_world).T for o in objects], np.float32)
        b = np.array([[tuple(c) for c in o.bound_box] for o in objects], np.float32)
    else:
        layer_objects.foreach_get('matrix_world', m)  # column-major
        layer_objects.foreach_get('bound_box', b)
    m = m.reshape(n, 4, 4)
    b3 = b.reshape(n, 8, 3)
    corners = np.einsum('nkj,nji->nki', b3, m[:, :3, :3]) + m[:, None, 3, :3]
    dims = (b3.max(1) - b3.min(1)) * np.linalg.norm(m[:, :3, :3], axis=2)
    rendering = _rendering(original or view_layer)
    keep = np.array([o.original in rendering for o in objects], bool)
    return [o.original for o, k in zip(objects, keep) if k], corners.min(1)[keep], corners.max(1)[keep], dims[keep]


def _floors(boxes):
    """(index, floor) of the visible Hewn floors (generated: baked attributes)."""
    from . import module_contact
    return [(k, o) for k, o in enumerate(boxes[0]) if o.type == 'MESH'
            and 'pom_dPdu' in o.data.attributes and module_contact.pom_material(o) is not None]


def _candidates(k, floor, boxes):
    """Meshes whose bounding box reaches the floor's grown by Depth (a conservative box for curved floors)."""
    import numpy as np
    from . import module_contact, module_pom
    objects, lo, hi, *rest = boxes
    dims = rest[0] if rest else (hi - lo)
    depth = module_pom.find_node(module_contact.pom_material(floor).node_tree).inputs['Depth'].default_value
    if depth <= 0:  # no relief layer (ground-truth copies of the material)
        return []
    hit = np.all((lo <= hi[k] + depth) & (hi >= lo[k] - depth), 1)
    hit[k] = False
    # Two Hewn objects touching: each takes the other as a contact (module_contact: guard), so the floor
    # shows where a wall's or rock's relief is carved behind its mesh. Not two sheets lying in one plane (a patch on
    # a floor: same thinnest world axis): there only the larger / floor-like one (outranks) takes the other. Nor,
    # silently, a prop whose material already carries the contact of another object (one object map per material).
    ext = np.sort(dims, axis=1)[:, ::-1]
    sheet = (ext[:, 0] > 1e-6) & (ext[:, 2] < 0.05 * ext[:, 0])
    thin = np.argmin(hi - lo, axis=1)
    try:
        module_contact._shared(floor, module_contact.pom_material(floor))
        own_map = True
    except ValueError:
        own_map = False

    def _reverse_only(i):  # i is Hewn and outranks the floor: contact i only if a mutual pair
        if module_contact.pom_material(objects[i]) is None or not module_contact.outranks(dims[i], dims[k], objects[i].name, floor.name):
            return False
        return not own_map or (sheet[i] and sheet[k] and thin[i] == thin[k])
    auto = [objects[i] for i in np.nonzero(hit)[0] if objects[i].type == 'MESH'
            and not objects[i].get('spom_no_contact') and not _reverse_only(i)]
    # Keep explicitly added manual contacts that still render and are not opted out
    rendering_set = set(objects)
    manual = [o for o in module_contact._alive_key(floor, 'spom_manual_contacts')
              if o != floor and o.type == 'MESH' and o in rendering_set and not o.get('spom_no_contact')]
    return list(dict.fromkeys(auto + manual))


def _contact_state(floor, depsgraph=None):
    """The floor's contact objects now and their fingerprint."""
    boxes = (_boxes(depsgraph.view_layer_eval, depsgraph.view_layer) if depsgraph is not None
             else _boxes(bpy.context.view_layer))
    k = next((i for i, o in enumerate(boxes[0]) if o == floor), None)
    objects = _candidates(k, floor, boxes) if k is not None else []
    return objects, _contact_fingerprint(floor, objects, depsgraph)


def _refresh_viewport(floor):
    """EEVEE's viewport can keep drawing the floor or blended contact objects with stale maps/node groups after
    updates in a running session. Tag the floor's node group, material, packed maps, AND all contact objects'
    blended materials without mutating floor.location (which would pollute Auto-Keying)."""
    from . import module_contact, module_pom
    material = module_contact.pom_material(floor)
    if material is None:
        return
    pom = module_pom.find_node(material.node_tree)
    if pom is not None and pom.node_tree is not None:
        pom.node_tree.update_tag()
    for suffix in ('_pom_objects', '_pom_blend_surf'):
        img = bpy.data.images.get(f'{material.name}{suffix}')
        if img is not None:
            img.update_tag()
    blend_grp = bpy.data.node_groups.get(module_contact.BLEND_GROUP_PREFIX + material.name)
    if blend_grp is not None:
        blend_grp.update_tag()
    material.node_tree.update_tag()
    material.update_tag()
    material.use_backface_culling = not material.use_backface_culling
    bpy.context.view_layer.update()
    material.use_backface_culling = not material.use_backface_culling
    floor.update_tag(refresh={'OBJECT', 'DATA'})
    # Also tag every contact object and its blended materials so live EEVEE viewport reflects blend changes immediately
    for obj in module_contact.contacts(floor):
        obj.update_tag(refresh={'OBJECT', 'DATA'})
        for slot in obj.material_slots:
            if slot.material is not None and slot.material != material:
                if slot.material.node_tree is not None:
                    slot.material.node_tree.update_tag()
                slot.material.update_tag()
    _redraw_viewports()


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


def _rebuild_contact(floor, depsgraph=None, objects=None):
    """Rebuilds the floor's object map around the objects in its relief layer ('objects': the candidates, default
    found now; no settle). Nothing left: the contact is removed."""
    from . import module_contact
    if objects is None:
        objects = _contact_state(floor, depsgraph)[0]
    try:
        info = module_contact.build_map(floor, objects, depsgraph=depsgraph, auto=True) if objects else {}
        _contact_warning.pop(floor.name, None)
        if not info.get('touching') and floor.get('spom_objects'):
            module_contact.remove(floor)  # no hole left behind
    except ValueError as e:
        _contact_warning[floor.name] = str(e)
        # Duplicated floor sharing another floor's material: clear any inherited spom_objects so no ghost hole appears
        if 'already has contact objects on' in str(e):
            for key in ('spom_objects', 'spom_contacts', 'spom_manual_contacts'):
                if key in floor:
                    del floor[key]
        print('Hewn : contact not updated :', e)
    _contact_seen[floor.name] = _contact_fingerprint(floor, objects, depsgraph)


@bpy.app.handlers.persistent
def _contact_frame(scene, depsgraph=None):
    """Frame change (animation, renders): object maps follow their objects at once (a bake takes milliseconds)."""
    if not scene.spom.contact_auto_bool:
        return
    render = depsgraph if depsgraph is not None and depsgraph.mode == 'RENDER' else None
    boxes = (_boxes(render.view_layer_eval, render.view_layer) if render is not None
             else _boxes(bpy.context.view_layer))
    for k, floor in _floors(boxes):
        objects = _candidates(k, floor, boxes)
        # Pending (seen by _watch_contacts, its timer not run yet: a render right after a change, background Blender)
        # counts as not built
        if floor.name in _contact_changed or _contact_seen.get(floor.name) != _contact_fingerprint(floor, objects, render):
            _contact_changed.pop(floor.name, None)
            _rebuild_contact(floor, render, objects)
            if render is not None:
                render.update()  # the frame about to render sees the new map


def _watch_contacts(scene, view_layer):
    import time
    from . import module_contact
    if not scene.spom.contact_auto_bool:
        return
    boxes = _boxes(view_layer)
    for k, floor in _floors(boxes):
        objects = _candidates(k, floor, boxes)
        fingerprint = _contact_fingerprint(floor, objects)
        seen = _contact_seen.get(floor.name)
        if seen is None and set(objects) == set(module_contact.contacts(floor)):  # first sight, built for these
            _contact_seen[floor.name] = fingerprint
        elif seen != fingerprint:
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
        _watch_contacts(scene, depsgraph.view_layer)
    for update in depsgraph.updates:
        obj = getattr(update.id, 'original', None)
        if (not update.is_updated_geometry or not isinstance(obj, bpy.types.Object) or obj.type != 'MESH'
                or obj.mode != 'OBJECT'):
            continue
        mesh = obj.data
        if mesh.library is not None or 'pom_dPdu' not in mesh.attributes or not mesh.uv_layers:
            continue
        # ponytail: fingerprint costs ~1 ms per 20k corners on every geometry update of these meshes
        fingerprint = _fingerprint(mesh)
        stale = _baked.get(mesh.session_uid) != fingerprint
        if stale:
            module_pom.bake_surface_attributes(mesh)  # writes attributes only: the fingerprint stays valid
            _baked[mesh.session_uid] = fingerprint
        # Sharp edges: the neighbour faces moved with the mesh, or a modifier came (none through modifiers)
        if 'pom_edge' in mesh.attributes and (stale or obj.modifiers):
            for material in mesh.materials:
                if material is not None and f'{material.name}_pom_edges' in bpy.data.images:
                    module_pom.bake_edges(material)


@bpy.app.handlers.persistent
def _migrate(*args):
    """0.3.x files: the 'Silhouette POM' nodes and groups take the name Hewn (module_pom.rename_old). 0.2.x files: a
    Contact Patch becomes an object map of the same objects (module_contact.migrate)."""
    from . import module_contact, module_pom
    _baked.clear()
    _contact_seen.clear()
    _contact_changed.clear()
    _contact_warning.clear()
    for material in bpy.data.materials:
        module_pom.rename_old(material)
    for floor in module_contact.migrate():
        print(f'Hewn : {floor.name}: contact patch (removed after 0.2.1) replaced by an object map')
    return None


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
    bpy.app.handlers.load_post.append(_migrate)
    if not bpy.app.timers.is_registered(_migrate):  # a file already open when the add-on is enabled / updated
        bpy.app.timers.register(_migrate, first_interval=0)


def unregister():
    if _refresh_meshes in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_refresh_meshes)
    if _contact_frame in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(_contact_frame)
    if _migrate in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_migrate)
    for cls in classes:
        bpy.utils.unregister_class(cls)
    del bpy.types.Scene.spom
