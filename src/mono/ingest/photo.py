"""Photos: when and where from EXIF, then OCR in case it's a receipt."""
import io
import tempfile
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps

from .base import Parsed
from .paper import ocr, ocr_layout, read_document, read_receipt

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass


def _degrees(values, ref):
    d, m, s = (float(v) for v in values)
    return round((d + m / 60 + s / 3600) * (-1 if ref in ("S", "W") else 1), 6)


def read_photo(data: bytes, order="MDY", text_too=True, read_as=None) -> Parsed:
    image = Image.open(io.BytesIO(data))
    exif = image.getexif()
    detail, gps = exif.get_ifd(0x8769), exif.get_ifd(0x8825)
    taken = None
    try:
        taken = datetime.strptime(str(detail.get(36867) or exif.get(306)), "%Y:%m:%d %H:%M:%S").isoformat()
    except ValueError:
        pass
    lat = lon = None
    try:
        lat, lon = _degrees(gps[2], gps.get(1)), _degrees(gps[4], gps.get(3))
    except (KeyError, TypeError, ValueError, ZeroDivisionError):
        pass
    if not text_too:                                   # the cheap look: time and place only
        out = Parsed("photo", occurred_at=taken, lat=lat, lon=lon)
        out.points += [(taken, lat, lon)] if lat is not None else []
        return out
    upright = ImageOps.exif_transpose(image).convert("L")
    upright.thumbnail((3000, 3000))
    if upright.width < 1000:
        upright = upright.resize((upright.width * 2, upright.height * 2))
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "page.png"
        upright.save(path)
        text = ocr(path) if read_as != "statement" else (ocr_layout(path) or ocr(path))
    if read_as == "statement":
        out = read_document([text], order, taken[:10] if taken else None, read_as="statement")
    elif read_as == "document":
        out = Parsed("photo", text=text)
    else:
        out = read_receipt(text, order, taken[:10] if taken else None) or Parsed("photo", text=text)
    out.occurred_at = (out.occurred_at or taken) if read_as == "statement" else (taken or out.occurred_at)
    out.lat, out.lon = lat, lon
    if lat is not None:
        out.points.append((taken, lat, lon))
    return out


def preview(path) -> bytes:
    image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    image.thumbnail((1800, 1800))
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=85)
    return buf.getvalue()
