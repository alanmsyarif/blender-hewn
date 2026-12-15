# Explainer video: sources

Material for the Hewn explainer video. The diagrams are drawn by the shader's own maths, and every number shown comes from a script in this folder or in `dev/`.

## `hewn_ray.py`: NumPy port of the camera-ray march

A line-by-line port of what `module_pom.build_group` does for a camera ray on a smooth mesh:

1. The view ray is expressed in the (dP/du, dP/dv, N) basis, giving the UV velocity (a, b), the depth rate c and the normal curvature q.
2. The ray's depth is `d(t) = c·t − ½·q·t²`. The ray stops where it reaches `Depth` (t_bottom) or where it comes back out through the top (t_exit).
3. Linear march over `min(Steps, 64)` steps, keeping the bracket around the first hit, then `Refine Steps` secant steps.
4. Alpha is opaque where the ray hit or reached the bottom. Then the UV square (unless `Tile`), `Floor Cut` and back faces apply.

It follows Blender's node semantics: safe divide and safe sqrt, and Linear sampling with Repeat and texel centres at (i + 0.5) / W. `curvature=False` gives plain parallax, the same as removing `pom_II` from the mesh. `march(..., record=True)` returns every sample, for the diagrams.

Not ported: sharp-edge neighbour slabs, the Contact object map, Wall Fix, shading and shadows, and EEVEE's per-pixel step count.

## `check_port.py`: the port against Cycles

```
python explainer/check_port.py --set work/ph/rustic_stone_wall_02 --out ABS_OUT [--res 640x480 --samples 256 --sub 4]
```

The script needs a Python with `bpy` (`pip install bpy==5.3.1 OpenImageIO`), or Blender with `-b --python ... --`.

It builds the readme's stone post through the Generate button's own path, with `Dither` 0. That post is `rustic_stone_wall_02`, 54 mm of relief, an open cylinder 0.48 m across, tiled, quality High.

For each view, Cycles renders the coverage and, as emission, the group's `Hit Position`. The port does its own work independently: it raycasts the same triangles, interpolates the baked corner attributes, traces n×n rays per pixel and box-filters them the same way.

The script reports four things: the outline error (harness metric), coverage agreement, hit-point error in mm, and the sub-pixel x where the middle row's coverage crosses 0.5. It fails above 0.5 px of outline error or 0.5 mm median hit error.
