"""Turns a dataset image into model input. Training and live inspection must both use this."""
import numpy as np
from PIL import Image

from .images import read_image, read_mask

SIZE = 256
# Channel mean and spread of ImageNet, which the pretrained networks expect
MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def image_array(file, size: int = SIZE) -> np.ndarray:
    """Colour, height, width. The whole picture is kept: cropping could cut off a defect at the edge."""
    image = read_image(file).resize((size, size), Image.Resampling.BILINEAR)
    pixels = np.asarray(image, dtype=np.float32) / 255
    return ((pixels - MEAN) / STD).transpose(2, 0, 1)


def mask_array(file, size: int = SIZE) -> np.ndarray:
    """Height, width. 1 marks a defect. Nearest-neighbour resizing keeps the mask strictly 0 or 1."""
    mask = read_mask(file).resize((size, size), Image.Resampling.NEAREST)
    return (np.asarray(mask) > 0).astype(np.uint8)
