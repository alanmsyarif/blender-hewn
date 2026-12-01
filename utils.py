"""Blender image to numpy."""
import numpy as np


def image_to_array(image):
    """RGB pixels of a Blender image as a float32 (3, height, width) array, top row first."""
    width, height = image.size
    flat = np.empty(width * height * image.channels, np.float32)
    image.pixels.foreach_get(flat)  # np.array(image.pixels) takes ~10 s at 4K
    # Blender stores rows bottom first, channels interleaved
    rgb = flat.reshape(height, width, image.channels)[::-1, :, :3]
    return np.ascontiguousarray(rgb.transpose(2, 0, 1))
