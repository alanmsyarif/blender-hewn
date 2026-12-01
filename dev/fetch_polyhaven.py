"""Downloads Poly Haven (CC0) assets: python fetch_polyhaven.py OUT_DIR ASSET [ASSET...] [--res 4k] [--kind textures]

--kind textures (default): the texture maps (diff, disp, nor_gl, nor_dx, rough, ao, arm) into OUT_DIR/ASSET/.
--kind models: the .blend and the textures it references, into OUT_DIR/ASSET/ (relative paths kept).
--kind hdris: the .hdr, into OUT_DIR/ASSET_RES.hdr.
"""
import json, os, sys, urllib.request

WANT = {'Diffuse': 'jpg', 'Displacement': 'png', 'nor_gl': 'png', 'nor_dx': 'png', 'Rough': 'jpg', 'AO': 'jpg', 'arm': 'jpg'}


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'texture-fetch'})).read()


def save(url, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        with open(path, 'wb') as f:
            f.write(get(url))
    print(path, os.path.getsize(path))


args = sys.argv[1:]
res = args.pop(args.index('--res') + 1) if '--res' in args else '4k'
kind = args.pop(args.index('--kind') + 1) if '--kind' in args else 'textures'
args = [a for a in args if a not in ('--res', '--kind')]
out_dir, assets = args[0], args[1:]
for asset in assets:
    files = json.loads(get(f'https://api.polyhaven.com/files/{asset}'))
    if kind == 'hdris':
        save(files['hdri'][res]['hdr']['url'], os.path.join(out_dir, f'{asset}_{res}.hdr'))
        continue
    if kind == 'models':
        blend = files['blend'][res]['blend']
        save(blend['url'], os.path.join(out_dir, asset, os.path.basename(blend['url'])))
        for rel, entry in blend['include'].items():
            save(entry['url'], os.path.join(out_dir, asset, rel))
        continue
    os.makedirs(os.path.join(out_dir, asset), exist_ok=True)
    for key, fmt in WANT.items():
        if key not in files:
            print('missing', asset, key)
            continue
        entry = files[key][res].get(fmt) or next(iter(files[key][res].values()))
        save(entry['url'], os.path.join(out_dir, asset, os.path.basename(entry['url'])))
