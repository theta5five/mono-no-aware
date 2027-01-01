"""Reads a receipt that was photographed sideways or upside down. Immich reads such words one by one at best, so its lines make no sense."""
import io
import tempfile

from PIL import Image, ImageFilter, ImageOps

from .ingest.paper import ocr


def _paper(grey):
    """Only the bright part: small print in a dark picture is passed over otherwise."""
    small = grey.copy()
    small.thumbnail((400, 400))
    small = small.filter(ImageFilter.MedianFilter(9))
    low, high = small.getextrema()
    box, k = small.point(lambda v: 255 if v > low + (high - low) * .6 else 0).getbbox(), grey.width / small.width
    return grey.crop(tuple(int(x * k) for x in box)) if box else grey


def read(data, is_good):
    """(text, degrees) for the first way up whose text is_good says yes to, or (None, 0)."""
    with Image.open(io.BytesIO(data)) as image:
        page = _paper(ImageOps.exif_transpose(image).convert("L"))
    page.thumbnail((2400, 2400))
    for degrees in (270, 90, 180, 0):
        with tempfile.NamedTemporaryFile(suffix=".png") as f:
            page.rotate(degrees, expand=True).save(f.name)
            if is_good(words := ocr(f.name).strip()):
                return words, degrees
    return None, 0
