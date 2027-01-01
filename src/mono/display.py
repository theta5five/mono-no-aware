"""Reads the numbers on a gas pump's display. Their digits are made of separate bars, which ordinary text reading passes over.

It is right often enough to be a second witness and wrong too often to be believed alone, so it gives every number it made out.
"""
import io
import re
import subprocess
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PIL import Image, ImageChops, ImageFilter, ImageOps

from .locate import ONE_THREAD


def _try(path, mode):
    try:
        found = subprocess.run(["tesseract", str(path), "-", "--psm", mode, "-c", "tessedit_char_whitelist=0123456789."], capture_output=True, timeout=20, env=ONE_THREAD, check=True, text=True, errors="replace").stdout
    except (FileNotFoundError, subprocess.SubprocessError):
        return []
    return [n for x in re.findall(r"[\d.]{3,}", found) if 3 <= len(n := x.replace(".", "")) <= 6]


def numbers(data):
    """Digits without their point, those made out most often first."""
    with Image.open(io.BytesIO(data)) as image:
        grey = ImageOps.grayscale(ImageOps.exif_transpose(image))
    grey.thumbnail((1000, 1000))
    dark = ImageChops.subtract(grey.filter(ImageFilter.BoxBlur(60)), grey)      # darker than what is around it, so glare matters less
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(4) as pool:
        jobs = []
        for least in (30, 50):
            path = Path(folder) / f"{least}.png"
            dark.point(lambda v: 0 if v > least else 255).filter(ImageFilter.MinFilter(9)).filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(1)).save(path)      # thicker, so the bars of one digit meet
            jobs += [pool.submit(_try, path, mode) for mode in ("6", "11")]
        return [n for n, _ in Counter(n for j in jobs for n in j.result()).most_common(12)]
