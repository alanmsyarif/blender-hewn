"""Real Blender UI screenshots for docs/user-guide.md. Needs a window: run WITHOUT -b.

BLENDER_USER_SCRIPTS=TMP blender --factory-startup -p 0 0 1920 1080 --python dev/guide_shots.py -- \
    --set work/ph/cobblestone_floor_04 --out ABS_OUT [--scale 0.06]

TMP: temp folder with an empty 'addons' folder, created before Blender starts (the add-on is copied there).
Scene: UV sphere with the set wired as the Poly Haven add-on does (colour, roughness, Normal Map, Displacement; Bump,
Blender's default), sun, Shading workspace with a Rendered viewport. One action per timer tick (the UI only changes after
a redraw). Writes 01_before, 02_nodes_before, 08_group, 05_after (+ rects.json) to OUT; dev/guide_figures.py crops them.
The close-up before / after images are headless renders (dev/guide_renders.py), not screenshots.

OPEN EVERY PNG: frames can come out stale (seen on Blender 5.3 / Windows: the window stops refreshing after a viewport
close-up or the ~20 s Generate, so a shot repeats an earlier frame). Re-run until all four are right; --gpu-backend vulkan
was used for the shots in docs/img. A Blender window covers the screen for about 1.5 minutes.
"""
import argparse
import glob
import json
import ctypes
import math
import os
import sys

import bpy
from mathutils import Euler

DEV = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, DEV)
import maps_test as M  # noqa: E402  (install, make_material, set_files)

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
p = argparse.ArgumentParser()
p.add_argument('--set', required=True, help='Folder of a PBR set (colour file named *_diff_*)')
p.add_argument('--out', required=True)
p.add_argument('--scale', type=float, default=0.06, help='Displacement node Scale')
args = p.parse_args(argv)
OUT = os.path.abspath(args.out)
os.makedirs(OUT, exist_ok=True)
SET = os.path.abspath(args.set)
rects = {}


def win():
    return bpy.context.window_manager.windows[0]


def area(kind):
    return next(a for a in win().screen.areas if a.type == kind)


def region(a, kind):
    return next(r for r in a.regions if r.type == kind)


def on_top():
    """Screenshots read the window's front buffer: a covered window gives stale pixels. Keep Blender's windows topmost
    and park the cursor (it would leave a tooltip). Windows only: elsewhere, leave the Blender window uncovered."""
    if sys.platform != 'win32':
        return
    u, pid = ctypes.windll.user32, os.getpid()
    u.SetCursorPos(0, 0)

    @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def each(hwnd, _):
        owner = ctypes.c_ulong()
        u.GetWindowThreadProcessId(ctypes.c_void_p(hwnd), ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(ctypes.c_void_p(hwnd)):
            u.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-1), 0, 0, 0, 0, 0x3)  # HWND_TOPMOST, no move / size
        return True
    u.EnumWindows(each, None)


def shot(name, a=None):
    """Full window, or one area (also records the regions' rectangles for cropping)."""
    w = win()
    on_top()
    with bpy.context.temp_override(window=w):
        bpy.ops.wm.redraw_timer(type='DRAW_WIN', iterations=1)  # regions not redrawn since the last change read stale
    path = os.path.join(OUT, name + '.png')
    if a is None:
        with bpy.context.temp_override(window=w):
            bpy.ops.screen.screenshot(filepath=path)
    else:
        with bpy.context.temp_override(window=w, area=a, region=region(a, 'WINDOW')):
            bpy.ops.screen.screenshot_area(filepath=path)
    rects[name] = {'window': [w.width, w.height], 'areas': {f'{x.type}': [x.x, x.y, x.width, x.height] for x in w.screen.areas},
                   'regions': {f'{x.type}.{r.type}': [r.x, r.y, r.width, r.height] for x in w.screen.areas for r in x.regions}}
    with open(os.path.join(OUT, 'rects.json'), 'w') as f:
        json.dump(rects, f, indent=1)
    print('SHOT', path)


def layout_nodes(mat):
    """Readable placement of the Poly Haven style tree (make_material leaves every node at 0, 0)."""
    nodes = mat.node_tree.nodes
    pos = {'ShaderNodeTexCoord': (-1250, 0), 'ShaderNodeMapping': (-1050, 0), 'ShaderNodeNormalMap': (-350, -330),
           'ShaderNodeDisplacement': (-350, -620), 'ShaderNodeBsdfPrincipled': (0, 200), 'ShaderNodeOutputMaterial': (350, 100)}
    tex_y = {'color': 350, 'roughness': 60, 'normal': -280, 'height': -580}
    for n in nodes:
        if n.bl_idname == 'ShaderNodeTexImage':
            role = next(r for r, f in FILES.items() if os.path.basename(f) == n.image.name)
            n.location = (-750, tex_y[role])
        elif n.bl_idname in pos:
            n.location = pos[n.bl_idname]


FILES = M.set_files(glob.glob(os.path.join(SET, '*_diff_*'))[0])


def s_setup():
    bpy.ops.wm.read_homefile(use_splash=False)  # closes the splash screen


def s_scene():
    M.install()
    scene = bpy.context.scene
    for ob in list(scene.objects):
        if ob.type in ('MESH', 'LIGHT'):
            bpy.data.objects.remove(ob)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=96, ring_count=48, radius=1.0)
    sphere = bpy.context.object
    sphere.name = 'Sphere'
    bpy.ops.object.shade_smooth()
    # Texture tile about 1.5 m on a 1 m radius sphere (as dev/maps_test.py)
    mat = M.make_material('Cobblestone', FILES, 'linked', args.scale, (4, 2))
    mat.displacement_method = 'BUMP'  # Blender's default (make_material sets Both for the tests)
    layout_nodes(mat)
    sphere.data.materials.append(mat)
    sun = bpy.data.objects.new('Sun', bpy.data.lights.new('Sun', 'SUN'))
    sun.data.energy, sun.data.angle = 3.0, math.radians(2)
    sun.rotation_euler = (math.radians(50), 0, math.radians(-40))
    scene.collection.objects.link(sun)
    scene.spom.tile_bool = True   # closed mesh: relief continues across the UV seam
    scene.spom.light = sun
    win().workspace = bpy.data.workspaces['Shading']


def s_areas():
    # File browser on the texture folder (not the user's home), image editor on the colour map
    fb = area('FILE_BROWSER').spaces.active
    fb.params.directory = (SET + os.sep).encode()
    fb.params.display_type = 'LIST_VERTICAL'
    ie = area('IMAGE_EDITOR').spaces.active
    ie.image = bpy.data.images[os.path.basename(FILES['color'])]
    v3d = area('VIEW_3D')
    sp = v3d.spaces.active
    sp.shading.type = 'RENDERED'
    sp.shading.use_scene_world_render = False
    sp.shading.studiolight_background_alpha = 0.0
    sp.shading.studiolight_intensity = 0.5
    sp.overlay.show_floor = sp.overlay.show_axis_x = sp.overlay.show_axis_y = False
    r3d = sp.region_3d
    r3d.view_rotation = Euler((math.radians(72), 0, math.radians(40))).to_quaternion()
    r3d.view_distance, r3d.view_location, r3d.view_perspective = 4.2, (0, 0, 0), 'PERSP'
    ne = area('NODE_EDITOR')
    ne.spaces.active.show_region_ui = True
    mat = bpy.context.object.active_material
    for n in mat.node_tree.nodes:
        n.select = False
    color = next(n for n in mat.node_tree.nodes if n.bl_idname == 'ShaderNodeTexImage'
                 and n.image.name == os.path.basename(FILES['color']))
    color.select = True
    mat.node_tree.nodes.active = color


def s_category():
    region(area('NODE_EDITOR'), 'UI').active_panel_category = 'Hewn'
    ne = area('NODE_EDITOR')
    with bpy.context.temp_override(window=win(), area=ne, region=region(ne, 'WINDOW')):
        bpy.ops.node.view_all()


def s_wait():
    pass


def s_before():
    shot('01_before')


def s_node_max():
    ne = area('NODE_EDITOR')
    with bpy.context.temp_override(window=win(), area=ne, region=region(ne, 'WINDOW')):
        bpy.ops.screen.screen_full_area()


def s_node_view():
    ne = area('NODE_EDITOR')
    with bpy.context.temp_override(window=win(), area=ne, region=region(ne, 'WINDOW')):
        bpy.ops.node.view_all()


def s_nodes_before():
    shot('02_nodes_before', area('NODE_EDITOR'))


def s_generate():
    ne = area('NODE_EDITOR')
    mat = bpy.context.object.active_material
    with bpy.context.temp_override(window=win(), area=ne, region=region(ne, 'WINDOW'), material=mat):
        print('GENERATE', bpy.ops.spom.generate())


def s_select_group():
    nt = bpy.context.object.active_material.node_tree
    for n in nt.nodes:
        n.select = n.bl_idname == 'ShaderNodeGroup'
    nt.nodes.active = next(n for n in nt.nodes if n.bl_idname == 'ShaderNodeGroup')
    region(area('NODE_EDITOR'), 'UI').active_panel_category = 'Node'  # shows the group inputs


def s_group_shot():
    shot('08_group', area('NODE_EDITOR'))


def s_after():
    shot('05_after')


def s_quit():
    bpy.ops.wm.quit_blender()


# (action, seconds before the next one): shader compiles and the viewport need time
STEPS = [(s_setup, 2), (s_scene, 2), (s_areas, 1), (s_category, 1), (s_wait, 25), (s_before, 1),
         (s_node_max, 1), (s_node_view, 1), (s_nodes_before, 1), (s_node_max, 1),
         (s_generate, 25), (s_select_group, 1), (s_node_max, 1), (s_node_view, 1), (s_group_shot, 1), (s_node_max, 3),
         (s_after, 1), (s_quit, 1)]


def tick():
    action, wait = STEPS.pop(0)
    print('STEP', action.__name__)
    action()
    sys.stdout.flush()
    return wait if STEPS else None


if sys.platform == 'win32':
    ctypes.windll.user32.DisableProcessWindowsGhosting()  # Generate blocks ~20 s: no "Not Responding" ghost window
bpy.app.timers.register(tick, first_interval=2.0, persistent=True)
