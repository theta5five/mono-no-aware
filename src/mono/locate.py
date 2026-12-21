"""Where a row stands on the page, so the user can see the bank's own print beside what was read."""
import csv
import io
import re
import subprocess
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from defusedxml import ElementTree
from PIL import Image, ImageOps

DPI = 150
_lock = threading.Lock()


def _run(*command):
    return subprocess.run(command, capture_output=True, timeout=90, check=True).stdout


@lru_cache(maxsize=64)
def page_count(path, stamp):
    from pypdf import PdfReader
    return len(PdfReader(path).pages)


@lru_cache(maxsize=16)
def page_image(path, stamp, page):
    if page is None:
        image = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
        image.thumbnail((2200, 2200))
        return image
    return Image.open(io.BytesIO(_run("pdftoppm", "-r", str(DPI), "-f", str(page), "-l", str(page), "-png", str(path)))).convert("RGB")


@lru_cache(maxsize=32)
def words(path, stamp, page):
    """Words on a page: [(x0, y0, x1, y1, text)] in pixels of page_image."""
    found = []
    if page is not None:
        root = ElementTree.fromstring(re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", _run("pdftotext", "-bbox", "-f", str(page), "-l", str(page), str(path), "-")))
        k = DPI / 72
        found = [(float(w.get("xMin")) * k, float(w.get("yMin")) * k, float(w.get("xMax")) * k, float(w.get("yMax")) * k, w.text or "") for w in root.iter() if w.tag.endswith("word")]
    if not found:                                               # a scan or a photo
        found = ocr_words(page_image(path, stamp, page))
    return found


def ocr_words(image):
    with tempfile.TemporaryDirectory() as tmp:
        image.save(Path(tmp) / "p.png")
        table = _run("tesseract", f"{tmp}/p.png", "-", "--psm", "4", "tsv").decode("utf-8", "replace")
    out = []
    for r in csv.DictReader(io.StringIO(table), delimiter="\t", quoting=csv.QUOTE_NONE):
        if (r.get("text") or "").strip():
            x, y, w, h = (float(r[c]) for c in ("left", "top", "width", "height"))
            out.append((x, y, x + w, y + h, r["text"]))
    return out


@lru_cache(maxsize=32)
def _lines(path, stamp, page):
    """Lines of print on a page, top to bottom: [(box, text)], in pixels of page_image."""
    lines = []
    for w in sorted(words(path, stamp, page), key=lambda w: (w[1] + w[3]) / 2):
        middle, height = (w[1] + w[3]) / 2, w[3] - w[1]
        if lines and abs(lines[-1]["middle"] - middle) < max(height, 8) * .5:
            lines[-1]["words"].append(w)
        else:
            lines.append({"middle": middle, "words": [w]})
    return [((min(w[0] for w in l["words"]), min(w[1] for w in l["words"]), max(w[2] for w in l["words"]), max(w[3] for w in l["words"])),
             " ".join(w[4] for w in sorted(l["words"]))) for l in lines]


def _squash(text):
    return re.sub(r"[^a-z0-9.]", "", text.lower())


def crop(path, stamp, page, text, line, first_line):
    """A picture of one line of a document. text is all its text, first_line where the page starts in it."""
    every = text.splitlines()
    wanted = _squash(every[line - 1]) if 0 < line <= len(every) else ""
    if not wanted:
        return None
    with _lock:                                                 # many rows ask at once; read the page only once
        printed = _lines(path, stamp, page)
        image = page_image(path, stamp, page)
    same = [n for n, (_, t) in enumerate(printed) if _squash(t) == wanted]
    if not same:
        parts = {w for w in (_squash(p) for p in every[line - 1].split()) if w}
        share = lambda t: len(parts & {_squash(p) for p in t.split()}) / len(parts)
        best = max((share(t) for _, t in printed), default=0)
        if best < .5:
            return None
        same = [n for n, (_, t) in enumerate(printed) if share(t) == best]
    earlier = sum(_squash(l) == wanted for l in every[first_line - 1:line - 1])      # identical rows: keep their order
    at = same[min(earlier, len(same) - 1)]
    last = at
    if not re.search(r"\d\.\d{2}", printed[at][1]):              # wrapped: go on to the line with the amount
        last = next((n for n in range(at + 1, min(at + 4, len(printed))) if re.search(r"\d\.\d{2}", printed[n][1])), at)
    boxes = [printed[n][0] for n in range(at, last + 1)]
    pad = 5
    box = (max(0, min(b[0] for b in boxes) - pad * 2), max(0, min(b[1] for b in boxes) - pad), min(image.width, max(b[2] for b in boxes) + pad * 2), min(image.height, max(b[3] for b in boxes) + pad))
    return image.crop(tuple(int(v) for v in box))


def png(image):
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def layout(conn, source, path, page):
    """What the page shows: tables with their columns, and each line that was read, left out or stated as a balance."""
    import json
    from .db import rows
    from .ingest.structure import on_picture
    stamp = source["sha256"]
    with _lock:
        image = page_image(path, stamp, page)
        found = words(path, stamp, page)
    tables, lines = on_picture(found)
    printed = [(l["box"], l["text"]) for l in lines if l["cells"]]
    text = source["text"].splitlines()
    on_page = "json_extract(r.locator,'$.page') IS ?" if page else "1=1"
    marks = []
    for r in rows(conn, f"SELECT r.id, json_extract(r.locator,'$.line') line, i.id item_id, i.status, i.merchant, i.amount FROM record r JOIN link l ON l.record_id=r.id AND l.status!='rejected' "
                        f"JOIN item i ON i.id=l.item_id WHERE r.source_id=? AND {on_page}", source["id"], *([page] if page else [])):
        marks.append({"line": r["line"], "state": "row", "item_id": r["item_id"], "says": f"{r['merchant']}, {r['amount'] / 100:,.2f}"})
    applied = (rows(conn, "SELECT applied FROM analysis WHERE source_id=? ORDER BY id DESC LIMIT 1", source["id"]) or [{"applied": "[]"}])[0]["applied"]
    for a in json.loads(applied):
        if a.get("does") == "skip" and a.get("line") and (not page or a.get("page") == page):
            marks.append({"line": a["line"], "state": "left out", "rule": a["rule"], "says": a.get("text", "")})
    out, used = [], set()
    for m in marks:
        if not m["line"] or m["line"] > len(text) or not (wanted := _squash(text[m["line"] - 1])):
            continue
        same = [n for n, (_, t) in enumerate(printed) if _squash(t) == wanted and n not in used]
        if not same:
            parts = {w for w in (_squash(p) for p in text[m["line"] - 1].split()) if w}
            share = lambda t: len(parts & {_squash(p) for p in t.split()}) / max(1, len(parts))
            best = max((share(t) for n, (_, t) in enumerate(printed) if n not in used), default=0)
            same = [n for n, (_, t) in enumerate(printed) if n not in used and share(t) == best] if best >= .6 else []
        if same:
            used.add(same[0])
            out.append(m | {"box": printed[same[0]][0]})
    return {"width": image.width, "height": image.height, "tables": [{k: v for k, v in t.items() if k != "lines"} for t in tables], "marks": out}
