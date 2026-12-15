"""Reads images and masks, and draws the ground truth on top. Needs only Pillow."""
import io

from PIL import Image, ImageChops, ImageFilter

VIEWS = ("original", "mask", "overlay")
MARK = (255, 59, 48)


def read_image(file) -> Image.Image:
    with Image.open(file) as image:
        return image.convert("RGB")


def read_mask(file) -> Image.Image:
    """Return a black and white mask: 255 where the dataset marks a defect.

    VisA stores a small class number per pixel (1, 2, ...), which looks almost black.
    Any value above zero is a defect.
    """
    with Image.open(file) as image:
        if image.mode == "P":  # use the stored numbers, not the colours they map to
            image = Image.frombytes("L", image.size, image.tobytes())
        return image.convert("L").point(lambda value: 255 if value else 0)


def shrink_mask(mask: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Resize for display without losing defects that are only a few pixels wide."""
    return mask.resize(size, Image.Resampling.BOX).point(lambda value: 255 if value else 0)


def render(image_file, mask_file=None, view: str = "original", size: int = 512) -> bytes:
    """Return a JPEG no larger than size on its longest side."""
    image = read_image(image_file)
    image.thumbnail((size, size))
    if view != "original":
        mask = shrink_mask(read_mask(mask_file), image.size) if mask_file else Image.new("L", image.size)
        if view == "mask":
            image = mask.convert("RGB")
        else:
            outline = ImageChops.subtract(mask.filter(ImageFilter.MaxFilter(5)), mask)
            colour = Image.new("RGB", image.size, MARK)
            image = Image.composite(colour, image, mask.point(lambda value: value * 35 // 100))
            image = Image.composite(colour, image, outline)
    out = io.BytesIO()
    image.save(out, "JPEG", quality=85)
    return out.getvalue()
