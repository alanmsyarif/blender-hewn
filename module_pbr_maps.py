import numpy as np


def _fast_len(n):
    """Smallest 5-smooth integer >= n (fast FFT size)."""
    while True:
        m = n
        for p in (2, 3, 5):
            while m % p == 0:
                m //= p
        if m == 1:
            return n
        n += 1


def _freqs(rows, cols):
    """Angular frequencies (rad/pixel) matching an rfft2 of a rows x cols array."""
    v = (2 * np.pi * np.fft.fftfreq(rows)).astype(np.float32)[:, None]
    u = (2 * np.pi * np.fft.rfftfreq(cols)).astype(np.float32)[None, :]
    return u, v


def _pad(img, margin, seamless):
    """Wrap-around images are used as is, others are mirrored to a fast FFT size."""
    if seamless:
        return img
    rows, cols = img.shape
    pr = _fast_len(rows + 2 * margin) - rows
    pc = _fast_len(cols + 2 * margin) - cols
    return np.pad(img, ((pr // 2, pr - pr // 2), (pc // 2, pc - pc // 2)), mode="symmetric")


def _crop(img, shape):
    tr, tc = (img.shape[0] - shape[0]) // 2, (img.shape[1] - shape[1]) // 2
    return img[tr : tr + shape[0], tc : tc + shape[1]]


def _upsample(img, k, shape, seamless):
    """Bilinear upsampling by integer factor k (inverse of a k x k block mean), cropped to shape.
    Columns then rows, each as k interleaved row slices of the transposed image (fast)."""
    for n in (shape[1], shape[0]):
        img = np.pad(img.T, ((1, 1), (0, 0)), mode="wrap" if seamless else "edge")
        out = np.empty(((img.shape[0] - 2) * k, img.shape[1]), np.float32)
        for j in range(k):
            x = (j + 0.5) / k - 0.5  # position relative to the source pixel
            a, b, w = (img[:-2], img[1:-1], 1 + x) if x < 0 else (img[1:-1], img[2:], x)
            np.multiply(a, 1 - w, out=out[j::k])
            out[j::k] += b * w
        img = out[:n]
    return img


def _block_factor(shape, k, seamless):
    """Integer downsampling factor <= k (dividing the size if seamless: whole blocks wrap)."""
    k = max(int(k), 1)
    while seamless and (shape[0] % k or shape[1] % k):
        k -= 1
    return k


def _downsample(img, k, seamless):
    """k x k block mean."""
    rows, cols = -(-img.shape[0] // k) * k, -(-img.shape[1] // k) * k
    pad = ((0, rows - img.shape[0]), (0, cols - img.shape[1]))
    img = np.pad(img, pad, mode="wrap" if seamless else "edge")
    return img.reshape(rows // k, k, cols // k, k).mean((1, 3))


def blur(img, sigma, seamless):
    """Gaussian blur through FFT. Large blurs run on a block mean then upsample."""
    k = _block_factor(img.shape, sigma / 3, seamless)
    if k > 1:
        small = blur(_downsample(img, k, seamless), sigma / k, seamless)
        return _upsample(small, k, img.shape, seamless)
    p = _pad(img, int(3 * sigma) + 1, seamless)
    u, v = _freqs(*p.shape)
    a = 0.5 * sigma**2 * (u**2 + v**2)
    f = np.fft.rfft2(p)
    # Hard zero instead of float32 denormals, which make exp and the FFT several times slower
    f *= np.exp(-np.minimum(a, 30)) * (a < 30)
    return _crop(np.fft.irfft2(f, s=p.shape), img.shape).astype(np.float32)


def normals_to_gradients(normal, max_slope=3.0):
    """Height gradients (d/dcolumn, d/drow) from an OpenGL normal map in [0,1].
    The global tilt is removed (a constant gradient is a plane, not relief)."""
    n = normal[:3].astype(np.float32) * 2 - 1
    nz = np.maximum(n[2], 1 / max_slope)
    gx, gy = -n[0] / nz, n[1] / nz
    return gx - gx.mean(), gy - gy.mean()


def integrate(gx, gy, scale, seamless):
    """Screened Poisson integration of a gradient field: least squares fit of the
    gradients plus a (1/scale)^2 penalty on height, i.e. Frankot-Chellappa whose
    wavelengths longer than ~'scale' pixels are attenuated. This removes the
    low frequency drift that a normal map's small gradient errors accumulate into."""
    rows, cols = gx.shape
    px, py = _pad(gx, int(scale / 2), seamless), _pad(gy, int(scale / 2), seamless)
    if not seamless:
        # Mirroring a height field flips the sign of its gradient across the mirror
        tr, tc = (px.shape[0] - rows) // 2, (px.shape[1] - cols) // 2
        px[:, :tc] *= -1
        px[:, tc + cols :] *= -1
        py[:tr] *= -1
        py[tr + rows :] *= -1
    shape = px.shape
    u, v = _freqs(*shape)
    f = np.fft.rfft2(px)
    del px
    f *= -1j * u
    g = np.fft.rfft2(py)
    del py
    g *= -1j * v
    f += g
    del g
    f /= u**2 + v**2 + 1 / scale**2
    return _crop(np.fft.irfft2(f, s=shape), (rows, cols)).astype(np.float32)


def robust_normalize(img, lo=0.5, hi=99.5):
    """Maps the lo/hi percentiles to 0/1 (so a few outlier pixels can't squash the range)."""
    a, b = np.percentile(img, [lo, hi])
    return np.clip((img - a) / max(b - a, 1e-8), 0, 1).astype(np.float32)


def local_brightness(color_img, radius, seamless):
    """How much brighter each pixel is than its surroundings, in local standard deviations
    of log luminance (in [-3,3])."""
    c = color_img
    # log of sRGB luma: proportional to log linear luminance, which the z-score ignores
    lum = np.log(np.clip(0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2], 0, 1) + 0.1)
    lum = lum.astype(np.float32)
    mean = blur(lum, radius, seamless)
    std = np.sqrt(np.maximum(blur(lum * lum, radius, seamless) - mean * mean, 1e-6))
    return np.clip((lum - mean) / std, -3, 3)


def max_filter(img, radius, seamless):
    """Square max filter (separable, log(radius) passes per axis)."""
    for axis in (0, 1):
        pad = [(radius, radius) if a == axis else (0, 0) for a in (0, 1)]
        p = np.moveaxis(np.pad(img, pad, mode="wrap" if seamless else "edge"), axis, 0)
        width = 1
        while width < 2 * radius + 1:
            step = min(width, 2 * radius + 1 - width)
            p = np.maximum(p[:-step], p[step:])
            width += step
        img = np.moveaxis(p, 0, axis)
    return img


def height_map(normal, brightness, radius, crevice_detail, seamless):
    """Height in [0,1] from the normal map. Plain integration of a normal map
    drifts (whole stones end up much lower than their neighbours), so the integrated
    height is split with a morphological closing into a top surface and the crevices
    (valleys narrower than 2*radius). The crevices are kept as is, the top surface (stone
    to stone offsets, remaining drift) is high-passed and attenuated."""
    gx, gy = normals_to_gradients(normal)
    # Steepen the steepest 10% of gradients (crevice walls) for cleaner POM silhouettes
    m = np.sqrt(gx * gx + gy * gy)
    m = np.sqrt(np.maximum(m / np.percentile(m, 90), 1))
    gx *= m
    gy *= m
    del m
    h = integrate(gx, gy, max(normal.shape[1:]) / 8, seamless)
    del gx, gy
    h /= np.percentile(np.abs(h - np.median(h)), 95)

    # The top surface is smooth: compute it on a block mean (also removes noise spikes)
    k = _block_factor(h.shape, radius / 6, seamless)
    r = round(radius / k)
    closed = -max_filter(-max_filter(_downsample(h, k, seamless), r, seamless), r, seamless)
    top = _upsample(blur(closed, r / 2, seamless), k, h.shape, seamless)
    crevices = h - top
    top -= blur(top, 4 * radius, seamless)  # (also removes what's left of the drift)

    # Inside clearly deep crevices only, pixels darker than their surroundings are pushed
    # deeper: crisper crevice outlines and mortar grit. Dark marks on flat stone are not
    # in a crevice, so they stay untouched.
    deep = max(np.percentile(-crevices, 99), 0.5)
    cavity = np.clip((-crevices / deep - 0.3) / 0.4, 0, 1)
    dark = np.clip(blur(-brightness, 1.2, seamless) - 0.5, 0, 2.5)
    return robust_normalize(crevices + 0.25 * top - crevice_detail * cavity * dark)


def ambient_occlusion(height, depth_px, radius, seamless, dirs=8):
    """Horizon based AO of a height field ('depth_px' = height of 1.0 in pixels).
    For each of 'dirs' directions the highest horizon angle within 'radius' pixels is
    searched (geometric steps) and the cosine weighted visible part of the hemisphere,
    cos^2(horizon elevation), is averaged."""
    rows, cols = height.shape
    h = height.astype(np.float32) * depth_px
    p = np.pad(h, radius, mode="wrap" if seamless else "edge")
    steps = []
    for a in 2 * np.pi * np.arange(dirs) / dirs:
        offsets, r = [], 1.0
        while r <= radius:
            o = (int(round(r * np.sin(a))), int(round(r * np.cos(a))))
            if o not in offsets:
                offsets.append(o)
            r *= 1.5
        steps.append([(dy, dx, 1 / np.hypot(dy, dx)) for dy, dx in offsets])
    ao = np.empty_like(h)
    # Row strips keep the working set in CPU cache (several times faster at 4K)
    strip = max(8, 65536 // cols)
    for y0 in range(0, rows, strip):
        y1 = min(y0 + strip, rows)
        c = h[y0:y1]
        vis, tan, tmp = np.zeros_like(c), np.empty_like(c), np.empty_like(c)
        for offsets in steps:
            tan.fill(0)
            for dy, dx, inv_dist in offsets:
                np.subtract(p[radius + y0 + dy : radius + y1 + dy, radius + dx : radius + dx + cols], c, out=tmp)
                tmp *= inv_dist
                np.maximum(tan, tmp, out=tan)
            vis += 1 / (1 + tan * tan)
        ao[y0:y1] = vis / dirs
    return ao


def blur_along(img, vx, vy, where, sigma, seamless, weight=None):
    """Gaussian blur of 'img' (H,W or C,H,W) perpendicular to the direction (vx, vy) (x = columns,
    y = up), at the pixels 'where' (others unchanged), averaging the pixels of 'weight' (nearest taps)."""
    rows, cols = where.shape
    flat = img.reshape(-1, where.size)
    idx = np.flatnonzero(where)
    r0, c0 = np.divmod(idx, cols)
    dr, dc = vx.ravel()[idx], vy.ravel()[idx]  # perpendicular, in rows & columns
    norm = np.maximum(np.hypot(dr, dc), 1e-8)
    dr, dc = dr / norm, dc / norm
    acc, wsum = np.zeros((len(flat), len(idx)), np.float32), np.zeros(len(idx), np.float32)
    n = int(2.5 * sigma)
    for k in range(-n, n + 1, max(1, n // 6)):
        r, c = np.rint(r0 + k * dr).astype(int), np.rint(c0 + k * dc).astype(int)
        r, c = (r % rows, c % cols) if seamless else (np.clip(r, 0, rows - 1), np.clip(c, 0, cols - 1))
        j = r * cols + c
        w = np.exp(-0.5 * (k / sigma) ** 2) * (1 if weight is None else weight.ravel()[j])
        acc += w * flat[:, j]
        wsum += w
    out = flat.copy()
    out[:, idx] = acc / np.maximum(wsum, 1e-6)
    return out.reshape(img.shape)


# Range (pixels) of the wall map's edge vectors (module_pom.WALL_RANGE)
WALL_RANGE = 64


def wall_map(height, depth_px, seamless, scale=1):
    """Steep relief walls cover a few texels of the photo, stretched over the whole wall by POM. This
    map lets the shader texture them with the plateau above, folded over the wall's top edge.
    3,H,W in [0,1]: xy = uphill direction (x = columns, y = up) times 1 + the distance in pixels to
    the top edge of the wall, on and around walls (slopes steeper than ~15 degrees dropping more than
    3 pixels; 0 elsewhere), / WALL_RANGE *0.5+0.5; z = height climbed from the pixel to that edge (on
    walls, 0 elsewhere; unlike the height drop it never decreases down a
    rough wall, which would fold back and forth). 'depth_px' = height of 1.0 in pixels.
    'scale': 'height' is the image downsampled 'scale' times (so is the result); distances, ranges and smoothing
    stay in pixels of the full image."""
    h = blur(height, 0.5 / scale, seamless)
    gy, gx = np.gradient(h)
    g = np.maximum(np.hypot(gx, gy), 1e-8)
    steep = g * depth_px > 0.3
    ux, uy = gx / g, gy / g  # uphill unit step in pixels (columns, rows)
    rows, cols = h.shape

    def walk(sign):
        """Walk straight up (down) until the slope is gentle: the wall's top edge (foot). Returns the
        height climbed (descended) on the way and the number of steps. Only pixels still walking are
        processed."""
        climb, steps = np.zeros(h.size, np.float32), np.zeros(h.size, np.float32)
        idx = np.flatnonzero(steep)
        r0, c0 = np.divmod(idx, cols)
        dr, dc = sign * uy.ravel()[idx], sign * ux.ravel()[idx]
        # (climbed on the unblurred height: the fold must follow the bilinear surface POM hits)
        prev = height.ravel()[idx]
        for k in range(1, (WALL_RANGE - 1) // scale):
            r, c = np.rint(r0 + k * dr).astype(int), np.rint(c0 + k * dc).astype(int)
            r, c = (r % rows, c % cols) if seamless else (np.clip(r, 0, rows - 1), np.clip(c, 0, cols - 1))
            j = r * cols + c
            climb[idx] += np.maximum(sign * (height.ravel()[j] - prev), 0)
            steps[idx] = k
            going = steep.ravel()[j]
            idx, r0, c0, dr, dc, prev = idx[going], r0[going], c0[going], dr[going], dc[going], height.ravel()[j[going]]
        return climb.reshape(h.shape), steps.reshape(h.shape)
    climb, dist = walk(1)
    # Not the bumps of a rough top: those don't cover enough pixels to streak
    wall = steep & ((climb + walk(-1)[0]) * depth_px * scale > 3)
    # Smoothed along the walls (texel to texel noise would be stretched into streaks again; across
    # them the profile must stay), the fold direction more (where it turns, at corners, far folds would
    # sweep / cross). Edge vectors extended 3 pixels around walls (bilinear filtering at their borders)
    mask = wall.astype(np.float32)
    smooth = lambda a, s: blur(a * mask, s, seamless) / np.maximum(blur(mask, s, seamless), 1e-3)
    # (orientation smoothed as a doubled angle, the sign taken back from the gradient: the two facing
    # walls of a narrow groove would cancel out)
    ax, ay = ux, -uy
    angle = np.arctan2(smooth(2 * ax * ay, 4 / scale), smooth(ax * ax - ay * ay, 4 / scale)) / 2
    vx, vy = np.cos(angle), np.sin(angle)
    sign = np.where(vx * ax + vy * ay < 0, -1, 1)
    vx, vy = vx * sign, vy * sign
    climb, dist = (blur_along(a, vx, vy, wall, 2 / scale, seamless, weight=mask) for a in (climb, dist))
    dist = np.where(wall, dist, smooth(dist, 1.5 / scale))
    near = max_filter(mask, max(1, round(3 / scale)), seamless) > 0
    climb *= mask
    length = near * (dist * scale + 1) / (np.maximum(np.hypot(vx, vy), 1e-8) * WALL_RANGE)
    vx, vy = vx * length, vy * length
    return np.clip(np.stack([vx * 0.5 + 0.5, vy * 0.5 + 0.5, climb]), 0, 1).astype(np.float32)


def detail_maps(color_img, wall, seamless, sigma=6):
    """Wall texture maps: 'base' = colour blurred along the walls of the wall map (3,H,W, sRGB encoded;
    across walls the photo keeps its profile, e.g. dark mortar) and 'detail' (see detail_map). base at a
    wall x detail at the plateau: the wall's tone, the plateau's grain. 'sigma': blur in pixels."""
    lin = np.clip(color_img[:3], 0, 1).astype(np.float32) ** 2.2
    base = blur_along(lin, wall[0] * 2 - 1, wall[1] * 2 - 1, np.hypot(*(wall[:2] * 2 - 1)) > 0, sigma, seamless)
    return (base ** (1 / 2.2)).astype(np.float32), detail_map(color_img, seamless)


def detail_map(color_img, seamless):
    """Photo / blurred photo luminance ratio, / 2 (H,W): the grain the walls take from the plateau."""
    lin = np.clip(color_img[:3], 0, 1).astype(np.float32) ** 2.2
    lum = 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]
    detail = lum / np.maximum(blur(lum, 2, seamless), 1e-4)  # (blur of the luminance = luminance of the blurs)
    return np.clip(detail / 2, 0, 1).astype(np.float32)


# ------------------------------------------------------------------------
#    Existing PBR maps (height / normal / roughness / AO from the user's texture set)
# ------------------------------------------------------------------------


# File name tokens of each map, lower case ('base color' = 'base' + 'color')
MAP_TOKENS = {
    "color": ("diff", "diffuse", "albedo", "basecolor", "col", "color", "colour"),
    "height": ("disp", "displacement", "height", "heightmap", "bump"),
    "normal": ("nor", "normal", "nrm", "norm", "normalgl", "normaldx"),
    "roughness": ("rough", "roughness"),
    "ao": ("ao", "ambientocclusion", "occlusion"),
    "arm": ("arm", "orm"),  # packed R = AO, G = roughness, B = metal
}
IMAGE_EXTENSIONS = (".exr", ".tif", ".tiff", ".png", ".jpg", ".jpeg", ".tga", ".webp", ".bmp")


def map_role(filename):
    """(role, key, convention) of a texture file name: role from MAP_TOKENS (None if no map token), key = the
    other tokens (shared by the files of one set), convention 'OPENGL' / 'DIRECTX' for normals if the name says.
    The last map token wins: 'rough_stone_ao.png' is an AO map."""
    import os
    import re

    stem, ext = os.path.splitext(os.path.basename(filename).lower())
    tokens = [t for t in re.split(r"[^a-z0-9]+", stem) if t]
    for i in range(len(tokens) - 1, -1, -1):
        role = next((r for r, names in MAP_TOKENS.items() if tokens[i] in names), None)
        if role is None:
            continue
        drop, convention = {i}, None
        if role == "color" and i > 0 and tokens[i - 1] == "base":
            drop.add(i - 1)
        if tokens[i] in ("normalgl", "normaldx"):
            convention = "OPENGL" if tokens[i].endswith("gl") else "DIRECTX"
        elif role == "normal" and i + 1 < len(tokens) and tokens[i + 1] in ("gl", "dx", "opengl", "directx"):
            drop.add(i + 1)
            convention = "DIRECTX" if tokens[i + 1] in ("dx", "directx") else "OPENGL"
        return role, tuple(t for k, t in enumerate(tokens) if k not in drop), convention
    return None, tuple(tokens), None


def sibling_maps(color_file, filenames):
    """{role: (file name, convention)} of the maps among 'filenames' (same folder) belonging to the same set as
    the colour image 'color_file': same tokens once the map token is removed. Resolution tokens ('4k') must
    match when such a file exists, else any resolution; for equal names exr > tif > png > jpg (bit depth)."""
    import re

    is_res = lambda t: re.fullmatch(r"\d+k", t) is not None
    _, key, _ = map_role(color_file)
    loose = tuple(t for t in key if not is_res(t))
    best = {}
    for f in filenames:
        ext = f[f.rfind("."):].lower()
        if ext not in IMAGE_EXTENSIONS:
            continue
        role, k, convention = map_role(f)
        if role in (None, "color"):
            continue
        if k == key:
            rank = 0
        elif tuple(t for t in k if not is_res(t)) == loose:
            rank = 1
        else:
            continue
        if role == "normal" and convention == "DIRECTX":
            rank += 0.5  # both conventions present: no conversion needed with the OpenGL one
        rank = (rank, IMAGE_EXTENSIONS.index(ext))
        if role not in best or rank < best[role][0]:
            best[role] = (rank, f, convention)
    return {role: (f, convention) for role, (_, f, convention) in best.items()}


def is_8bit(img):
    """True if all values sit on the 1/255 levels of an 8-bit file (whatever the container)."""
    s = img[::7, ::7]
    return bool(np.abs(s * 255 - np.round(s * 255)).max() < 1e-3)


def dequantize(img, seamless):
    """Removes the terraces of an 8-bit height: blurred (wide, then finer), but never further than half a level
    from the file value. Gentle slopes, where one level spans many pixels, become ramps; steep walls, where the
    blur moves far, stay where the file has them."""
    lo, hi = img - 0.5 / 255, img + 0.5 / 255
    out = img
    for sigma in (16, 8, 4, 2):
        out = np.clip(blur(out, sigma, seamless), lo, hi)
    return out.astype(np.float32)


# Used height range: the top is kept (clipping plateaus would flatten the relief where the silhouette is), the
# deepest 0.1 % (pit bottoms, scan holes) is clipped so a few deep pixels don't spread the march steps thinner
HEIGHT_PERCENTILES = (0.1, 99.99)


def height_from_file(values, seamless):
    """Height map file values (H,W in [0,1], white = high) -> (height H,W in [0,1] with 1 = top surface, lo, hi):
    lo..hi = file values mapped to 0..1 (true relief depth = (hi - lo) x displacement scale). 8-bit files are
    de-terraced first."""
    values = values.astype(np.float32)
    if is_8bit(values):
        values = dequantize(values, seamless)
    lo, hi = np.percentile(values[::2, ::2], HEIGHT_PERCENTILES)
    return np.clip((values - lo) / max(hi - lo, 1e-6), 0, 1).astype(np.float32), float(lo), float(hi)


def height_normal(height, depth_px, seamless):
    """OpenGL normal map (3,H,W in [0,1]) of a height field, 'depth_px' = height of 1.0 in pixels."""
    p = np.pad(height, 1, mode="wrap" if seamless else "edge")
    gx = (p[1:-1, 2:] - p[1:-1, :-2]) * (depth_px / 2)
    gy = (p[2:, 1:-1] - p[:-2, 1:-1]) * (depth_px / 2)
    n = np.stack([-gx, gy, np.ones_like(gx)])  # OpenGL: green = up = -row
    return (n / np.linalg.norm(n, axis=0) * 0.5 + 0.5).astype(np.float32)


def normal_convention(normal, height):
    """('OPENGL' | 'DIRECTX', red, green): convention of a normal map (3,H,W in [0,1]) from its slopes vs the
    height's. red / green = correlation of the red / green channel with the height's -d/dcolumn / d/drow (both
    > 0 for OpenGL). Judged on their product, which an inverted height doesn't change; red < 0 means the height
    is inverted relative to the normal map."""
    k = max(1, max(height.shape) // 1024)
    small = lambda a: _downsample(a.astype(np.float32), k, False)
    gy, gx = np.gradient(small(height))
    red = np.corrcoef(small(normal[0]).ravel(), -gx.ravel())[0, 1]
    green = np.corrcoef(small(normal[1]).ravel(), gy.ravel())[0, 1]
    return ("DIRECTX" if red * green < 0 else "OPENGL"), float(red), float(green)


def maps_from_height(color_img, height, depth, seamless, normal=True, ao=True, max_size=None):
    """Maps for the POM material from an existing height (H,W, 1 = top, e.g. from height_from_file) and the colour
    image (C,H,W sRGB, same size): 'height', 'wall', 'base', 'detail', plus 'normal' derived from the height if
    'normal' and 'ao' from the height if 'ao'. 'depth' = relief depth as a fraction of the image size.
    'max_size': the wall & base maps of larger images are computed on a block mean (at most this size) and kept
    at that size (their cost grows with pixels x wall length; the shader's bilinear filtering upsamples them, the
    wall map's distances are in pixels of the colour image whatever its size). None: full resolution."""
    size = max(height.shape)
    maps = {"height": height}
    if normal:
        maps["normal"] = height_normal(height, depth * size, seamless)
    if ao:
        maps["ao"] = height_ao(height, depth, seamless)
    k = _block_factor(height.shape, size / max_size, seamless) if max_size else 1
    if k == 1:
        maps["wall"] = wall_map(height, depth * size, seamless)
        maps["base"], maps["detail"] = detail_maps(color_img, maps["wall"], seamless)
        return maps
    small = lambda a: _downsample(a, k, seamless)
    maps["wall"] = wall_map(small(height), depth * size / k, seamless, scale=k)
    maps["base"] = detail_maps(np.stack([small(c) for c in color_img[:3]]), maps["wall"], seamless, sigma=6 / k)[0]
    maps["detail"] = detail_map(color_img, seamless)
    return maps


def height_ao(height, depth, seamless):
    """ambient_occlusion with the add-on's settings ('depth' = relief depth / image size)."""
    size = max(height.shape)
    # ponytail: AO of images above 2K runs on a 2x2 block mean (4x faster, slightly softer)
    k = _block_factor(height.shape, size / 2048, seamless)
    h = blur(_downsample(height, k, seamless), 1, seamless)
    ao = ambient_occlusion(h, depth * size / k, max(4, size // 32 // k), seamless)
    return _upsample(ao, k, height.shape, seamless) if k > 1 else ao


def roughness_map(ao, brightness):
    """Heuristic roughness: rough stone base, rougher (dirt, grit) in occluded crevices,
    slightly smoother where the photo is locally brighter (worn, polished tops)."""
    crevice = np.clip((1 - ao) * 3, 0, 1)
    return np.clip(0.72 + 0.2 * crevice - 0.02 * brightness, 0, 1).astype(np.float32)


def apply(color_img, seamless=False, *, normal, crevice_width=1 / 40, crevice_detail=0.3, depth=0.01, invert=False,
          max_size=None):
    """Maps for parallax occlusion mapping from a color image ('color_img': C,H,W numpy array, sRGB in
    [0,1]) and its OpenGL normal map ('normal': 3,H,W in [0,1]), for texture sets without a height map: the
    height is integrated from the normals. Returns a dict of float32 arrays: 'normal' (3,H,W, OpenGL),
    'height' (H,W, 1 = highest), 'ao' (H,W, 1 = unoccluded), 'roughness' (H,W, heuristic), 'wall'
    (3,H,W, see wall_map), 'base' & 'detail' (see detail_maps).
    'crevice_width': widest crevice / mortar joint, as a fraction of the image size. Wider
        valleys are treated as (flattened) surface undulation.
    'crevice_detail': how much dark pixels inside crevices are deepened (0 disables).
    'depth': relief depth as a fraction of the image size, used for AO & walls; use the same value
        for the material displacement / POM depth.
    'invert': flip the relief (normal x/y, hence height, AO, roughness).
    'max_size': see maps_from_height."""
    normal = normal[:3].astype(np.float32)
    if invert:
        normal[:2] = 1 - normal[:2]
    size = max(normal.shape[1:])
    radius = max(2, int(crevice_width * size / 2))
    brightness = local_brightness(color_img, radius, seamless)
    height = height_map(normal, brightness, radius, crevice_detail, seamless)
    ao = height_ao(height, depth, seamless)
    roughness = roughness_map(ao, brightness)
    maps = maps_from_height(color_img, height, depth, seamless, normal=False, ao=False, max_size=max_size)
    return {"normal": normal, "ao": ao, "roughness": roughness, **maps}


if __name__ == "__main__":
    # Self-check on a synthetic normal map: 36x28 px stones, 4 px wide grooves, one bump
    rows, cols = 128, 160
    y, x = np.mgrid[0:rows, 0:cols]
    stones = ((x % 40 >= 4) & (y % 32 >= 4)).astype(np.float32)
    bump = np.exp(-((x - 60) ** 2 + (y - 50) ** 2) / 50.0)
    true_h = 4 * blur(stones, 1.0, True) + 2 * bump
    dx = (np.roll(true_h, -1, 1) - np.roll(true_h, 1, 1)) / 2
    dy = (np.roll(true_h, -1, 0) - np.roll(true_h, 1, 0)) / 2
    n = np.stack([-dx, dy, np.ones_like(dx)])  # OpenGL: green = up = -row
    normal = n / np.linalg.norm(n, axis=0) * 0.5 + 0.5
    color = np.full((3, rows, cols), 0.5, np.float32)
    color[:, 78:83, 98:103] = 0.05  # dark paint on a flat stone (rows 68-95, cols 84-119)

    for seamless in (False, True):
        maps = apply(color, seamless, normal=normal, depth=0.05)
        h = maps["height"]
        assert set(maps) == {"normal", "height", "ao", "roughness", "wall", "base", "detail"}
        for k, v in maps.items():
            assert v.dtype == np.float32 and v.shape[-2:] == (rows, cols), k
            assert v.min() >= 0 and v.max() <= 1, k
        assert h[50, 60] > h[80, 112] + 0.05, "bump must be above a flat stone"
        assert h[80, 112] > h[65, 100] + 0.3, "stones must be well above the grooves"
        assert h[78:83, 98:103].min() > h[80, 112] - 0.05, "dark paint on flat stone must not dig a hole"
        assert maps["ao"][65, 100] < maps["ao"][80, 112] - 0.05, "grooves must be more occluded"
        # Wall from the groove (rows 64-67) up to the stone above: uphill = +v, the top edge one more
        # pixel away per pixel down, climbing to the stone top
        v = (maps["wall"][:2, 63:66, 112] * 2 - 1) * WALL_RANGE
        assert (v[1] > 2).all() and (np.abs(v[0]) < 0.2).all() and (np.diff(v[1]) > 0.8).all(), v
        assert abs(maps["wall"][2, 65, 112] - (h[56, 112] - h[65, 112])) < 0.1, "climb to the stone top"
        assert np.abs(maps["wall"][:, 80, 112] - (0.5, 0.5, 0)).max() < 0.01, "no wall on a flat stone"
        assert np.allclose(maps["base"][:, 80, 100], color[:, 80, 100], atol=0.01), "base = photo off walls"
        assert abs(maps["detail"][80, 112] - 0.5) < 0.01, "no detail on a uniform colour"
        hx, hy = (h[:, 2:] - h[:, :-2]).ravel(), (h[2:] - h[:-2]).ravel()
        assert np.corrcoef(hx, dx[:, 1:-1].ravel())[0, 1] > 0.9, "x gradient sign"
        assert np.corrcoef(hy, dy[1:-1].ravel())[0, 1] > 0.9, "y gradient sign"

    # Mirrored (non-seamless) integration recovers a bump cut by the image border
    edge_bump = np.exp(-((x - 4) ** 2 + (y - 50) ** 2) / 40.0)
    h = integrate(np.gradient(edge_bump, axis=1), np.gradient(edge_bump, axis=0), cols, False)
    assert np.corrcoef(h.ravel(), edge_bump.ravel())[0, 1] > 0.99, "border integration"

    # Invert: flipped normal map, and the bump becomes the deepest point of its stone
    inv = apply(color, False, normal=normal, depth=0.05, invert=True)
    assert np.allclose(inv["normal"][:2], 1 - normal[:2]) and np.allclose(inv["normal"][2], normal[2])
    assert inv["height"][50, 60] < inv["height"][45:56, 48:76].mean() - 0.05, "inverted bump"

    # Seamless: shifting the input shifts the output (also on an odd size, no whole blocks)
    for r, c in ((rows, cols), (99, 157)):
        a = apply(color[:, :r, :c], True, normal=normal[:, :r, :c])
        b = apply(np.roll(color[:, :r, :c], (13, 37), (1, 2)), True, normal=np.roll(normal[:, :r, :c], (13, 37), (1, 2)))
        for k in a:
            err = np.abs(np.roll(a[k], (13, 37), (-2, -1)) - b[k]).max()
            assert err < 0.02, (k, r, c, err)

    # Existing maps: file names of a set (Poly Haven, ambientCG, common), resolution matched to the colour
    ph = ["rough_stone_diff_4k.jpg", "rough_stone_disp_4k.png", "rough_stone_disp_2k.png", "rough_stone_nor_dx_4k.png",
          "rough_stone_nor_gl_4k.exr", "rough_stone_rough_4k.jpg", "rough_stone_arm_4k.jpg", "rough_stone_4k.blend",
          "other_rough_4k.jpg", "rough_stone_disp_4k.exr"]
    assert sibling_maps(ph[0], ph) == {"height": ("rough_stone_disp_4k.exr", None), "normal": ("rough_stone_nor_gl_4k.exr", "OPENGL"),
                                       "roughness": ("rough_stone_rough_4k.jpg", None), "arm": ("rough_stone_arm_4k.jpg", None)}
    assert sibling_maps("rough_stone_diff_8k.jpg", ph)["height"][0] == "rough_stone_disp_4k.exr", "other resolution"
    acg = ["Rocks011_4K-JPG_Color.jpg", "Rocks011_4K-JPG_Displacement.jpg", "Rocks011_4K-JPG_NormalDX.jpg",
           "Rocks011_4K-JPG_Roughness.jpg", "Rocks011_4K-JPG_AmbientOcclusion.jpg", "Rocks011_2K-JPG_NormalGL.jpg"]
    assert sibling_maps(acg[0], acg) == {"height": (acg[1], None), "normal": (acg[2], "DIRECTX"), "roughness": (acg[3], None),
                                         "ao": (acg[4], None)}
    common = ["brick_albedo.png", "brick_height.png", "brick_nrm.png", "brick-roughness.png", "brick_ao.png", "Wall Base Color.png",
              "Wall Normal.png", "IMG_1234.jpg", "IMG_1234_normal.png", "IMG_1234_bump.png"]
    assert sibling_maps("brick_albedo.png", common) == {"height": ("brick_height.png", None), "normal": ("brick_nrm.png", None),
                                                        "roughness": ("brick-roughness.png", None), "ao": ("brick_ao.png", None)}
    assert sibling_maps("Wall Base Color.png", common) == {"normal": ("Wall Normal.png", None)}
    assert sibling_maps("IMG_1234.jpg", common) == {"normal": ("IMG_1234_normal.png", None), "height": ("IMG_1234_bump.png", None)}

    # Height files: 16-bit range kept (one hot pixel or a deep pit doesn't squash it), 8-bit de-terraced
    spiky = (0.2 + 0.2 * blur(stones, 1.0, True)).astype(np.float32)
    spiky[5, 5], spiky[90, 90] = 1.0, 0.0
    h, lo, hi = height_from_file(spiky, False)
    assert 0.38 < hi < 0.42 and 0.19 < lo < 0.21 and h.min() == 0 and h.max() == 1, (lo, hi)
    # Broad gentle ramp (one 8-bit level every ~20 px) beside a groove
    ramp = (0.2 + 0.04 * x / cols - 0.1 * blur(((y >= 64) & (y < 68)).astype(np.float32), 1.0, False)).astype(np.float32)
    q = np.round(ramp * 255) / 255
    assert is_8bit(q) and not is_8bit(ramp)
    h, lo, hi = height_from_file(ramp, False)
    h8, lo8, hi8 = height_from_file(q, False)
    level = 1 / 255 / (hi - lo)  # one 8-bit level in height units
    for r in (20, 100):
        assert np.abs(np.diff(h8[r, 20:140])).max() < 0.35 * level, "8-bit terraces (1 level steps) smoothed"
    assert np.abs(dequantize(q, False) - q).max() <= 0.5 / 255 + 1e-6, "within half a level of the file"
    assert np.abs(h8[60:72, 80] - h[60:72, 80]).max() < level, "groove walls stay sharp"

    # Normal from height & convention detection (OpenGL, DirectX, inverted height)
    gl = height_normal(true_h / true_h.max(), true_h.max(), True)
    assert np.abs(gl - normal).max() < 1e-5, "height_normal matches the self-check's OpenGL normal map"
    dx = gl.copy()
    dx[1] = 1 - dx[1]
    assert normal_convention(gl, true_h)[0] == "OPENGL" and normal_convention(dx, true_h)[0] == "DIRECTX"
    conv, red, green = normal_convention(dx, -true_h)
    assert conv == "DIRECTX" and red < -0.5, "inverted height: same convention, red < 0"
    assert set(maps_from_height(color, h, 0.05, False)) == {"height", "normal", "ao", "wall", "base", "detail"}

    # Capped wall & base maps (half size): same walls, fold distances still in pixels of the full image
    big_h, big_c = np.kron(true_h / true_h.max(), np.ones((2, 2))), np.kron(color, np.ones((1, 2, 2)))
    full = maps_from_height(big_c, big_h, 0.05, True, normal=False, ao=False)
    capped = maps_from_height(big_c, big_h, 0.05, True, normal=False, ao=False, max_size=cols)
    assert capped["wall"].shape == (3, rows, cols) and capped["base"].shape == (3, rows, cols)
    assert capped["detail"].shape == big_h.shape
    length = lambda w: np.hypot(*(w[:2] * 2 - 1)) * WALL_RANGE
    a, b = length(full["wall"][:, ::2, ::2]), length(capped["wall"])
    both = (a > 1) & (b > 1)
    assert both.sum() > 0.8 * (a > 1).sum() and np.median(np.abs(a - b)[both]) < 1.5, "same walls, same distances"
    print("module_pbr_maps self-check passed")
