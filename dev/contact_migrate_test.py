"""Opening a 0.2.x file with a Contact Patch: the patch goes, an Object Map of the same objects comes (load_post).

1. Make the old file with the released add-on (a worktree of a 0.2.x commit, its own temp user scripts dir): flat
   scene (cylinder + sphere settled on the floor), Contact Patch, auto update off, camera on the cylinder at v70.
   Also writes FILE_patch.png (the old render).

   BLENDER_USER_SCRIPTS=TMP_OLD blender -b --factory-startup --python dev/contact_migrate_test.py -- \
       --make OLD_REPO --set DIR --old-blend FILE --out OUT

2. Open it with this add-on: right after loading (no render yet, auto update off in the file) no patch object, mask
   image, Geometry Nodes group or floor property is left and the floor has an object map of the patch's objects. Then
   renders: migrated (the old node group) | after Generate re-run | fresh map (Remove + Contact); object mask (floor =
   holdout) IoU / edge px in the contact crop and full-frame alpha (a hole in the floor = alpha 0) vs the fresh map.
   Writes OUT/migrate.png (old patch | migrated | regenerated | fresh, contact crops) and OUT/results.txt.

   BLENDER_USER_SCRIPTS=TMP blender -b --factory-startup --python dev/contact_migrate_test.py -- \
       --set DIR --old-blend FILE --out OUT
"""
import argparse
import glob
import os
import sys

import bpy
import numpy as np

argv = sys.argv[sys.argv.index('--') + 1:]
p = argparse.ArgumentParser()
p.add_argument('--set', required=True)
p.add_argument('--old-blend', required=True)
p.add_argument('--out', required=True)
p.add_argument('--make', default=None, help='repo of the old add-on: make the old file')
p.add_argument('--res', default='960x540')
args = p.parse_args(argv)
args.out, args.set, args.old_blend = (os.path.abspath(a) for a in (args.out, args.set, args.old_blend))
sys.path.insert(0, os.path.join(os.path.abspath(args.make), 'dev') if args.make else os.path.dirname(os.path.abspath(__file__)))
import contact_test as CT  # noqa: E402  (maps_test, pom_harness and the add-on modules of that repo)
M, H = CT.M, CT.H
os.makedirs(os.path.join(args.out, 'frames'), exist_ok=True)
M.install()
RESULTS = []


def log(*items):
    line = ' '.join(str(i) for i in items)
    print('MIGRATE', line)
    RESULTS.append(line)


def camera():
    cam = bpy.context.scene.camera
    floor = bpy.data.objects['floor']
    objects = [bpy.data.objects[n] for n in ('cylinder', 'sphere')]
    return cam, floor, objects, CT.views_for(argparse.Namespace(views='v70'), 'flat', objects, (0, 0, 1))[0]


if args.make:
    files = M.set_files(glob.glob(os.path.join(args.set, '*_diff_*'))[0])
    ctx = M.node_editor()
    sun, cam = H.setup_scene('eevee', tuple(int(v) for v in args.res.split('x')))
    scene = bpy.context.scene
    scene.spom.light, scene.spom.quality_enum = sun, 'MEDIUM'
    scene.eevee.taa_render_samples = 16
    floor, mat, objects, normal, _ = CT.build_scene(argparse.Namespace(set=args.set, scale=0.06, depth=0.0), 'flat',
                                                    ctx, files, sun)
    scene.spom.contact_auto_bool = False
    CT.contact_op(ctx, floor, objects, 2.0, 3.0, True)
    CT.place(cam, camera()[3], normal)
    CT.shot(args.out, 'old_patch')
    os.replace(os.path.join(args.out, 'frames', 'old_patch.png'), os.path.splitext(args.old_blend)[0] + '_patch.png')
    bpy.ops.wm.save_as_mainfile(filepath=args.old_blend)
    print('MIGRATE MADE', args.old_blend, [o.name for o in floor.children])
    sys.exit(0)

import module_contact  # noqa: E402

bpy.ops.wm.open_mainfile(filepath=args.old_blend, load_ui=False)  # load_post migrates
cam, floor, objects, view = camera()
mat = module_contact.pom_material(floor)
assert not bpy.context.scene.spom.contact_auto_bool, 'auto update on in the old file: the test would not isolate load_post'
assert not any(o.get('spom_patch') for o in bpy.data.objects), [o.name for o in bpy.data.objects]
assert 'SPOM Contact Patch' not in bpy.data.node_groups and 'spom_contact' not in floor
assert not [i.name for i in bpy.data.images if i.name.endswith('_pom_contact')]
assert floor.get('spom_objects') and set(module_contact.contacts(floor)) == set(objects), dict(floor)
assert mat.use_transparent_shadow
log('loaded: patch, mask, GN group and spom_contact gone; object map of', sorted(o.name for o in objects),
    'objects', len(bpy.data.objects), 'meshes', len(bpy.data.meshes))

ctx = M.node_editor()
CT.place(cam, view, (0, 0, 1))
px = CT.pixel(cam, view[5])
def frame(tag):
    img = CT.shot(args.out, tag)[0]
    floor.data.materials[0] = CT.holdout(mat)  # (after a Generate: its rebuilt group)
    mask = CT.shot(args.out, tag + '_mask')[0][..., 3]
    floor.data.materials[0] = mat
    return img, mask


migrated = frame('migrated')
mat.node_tree.nodes.active = next(n for n in mat.node_tree.nodes if n.type == 'TEX_IMAGE' and '_diff_' in n.image.name)
M.generate(ctx, floor, mat)
assert floor.get('spom_objects') and mat.use_transparent_shadow
regenerated = frame('regenerated')
CT.remove_op(ctx, floor)
CT.contact_op(ctx, floor, objects, False)
fresh = frame('fresh')

crop = lambda a: CT.crop(a, px, (240, 135))  # noqa: E731  (x 2 = a half frame at 960 x 540)
for tag, (img, mask) in (('migrated', migrated), ('regenerated', regenerated)):
    iou, edge = CT.mask_metrics(crop(mask), crop(fresh[1]))
    alpha = np.abs(img[..., 3] - fresh[0][..., 3])
    rgb = np.abs(img[..., :3] - fresh[0][..., :3])
    log(f'{tag} vs fresh map: contact mask IoU {iou:.4f} edge {edge:.2f}px, frame alpha max diff {alpha.max():.4f} '
        f'({int((alpha > 0.5).sum())} px > 0.5), rgb max {rgb.max():.4f} ({(rgb.max(-1) > 1 / 255).mean() * 100:.2f} % px > 1/255)')
    assert iou >= 0.99 and (alpha > 0.5).sum() == 0, 'contact outline differs or a hole in the floor'
d = np.abs(migrated[0] - regenerated[0])
log(f'migrated vs regenerated (old vs new node group): max {d.max():.4f}, alpha max {d[..., 3].max():.4f}')

before = os.path.splitext(args.old_blend)[0] + '_patch.png'
columns = ([H.read_rgba(before)[::-1]] if os.path.exists(before) else []) + [migrated[0], regenerated[0], fresh[0]]
up = lambda a: np.repeat(np.repeat(H.on_black(a), 2, 0), 2, 1)  # noqa: E731
M.C.save(args.out, 'migrate', [[up(crop(a)) for a in columns], [M.C.half(H.on_black(a)) for a in columns]])
with open(os.path.join(args.out, 'results.txt'), 'w') as f:
    f.write(f'# Blender {bpy.app.version_string}, {args.old_blend}\n' + '\n'.join(RESULTS) + '\n')
print('MIGRATE_TEST DONE')
