"""Where a row stands on the page, so the user can see the bank's own print beside what was read."""
import csv
import io
import os
import re
import subprocess
import tempfile
import threading
from functools import lru_cache
from pathlib import Path

from defusedxml import ElementTree
from PIL import Image, ImageOps

DPI = 150
ONE_THREAD = {**os.environ, "OMP_THREAD_LIMIT": "1"}            # several pages at once, each on many threads, is far slower
_lock = threading.Lock()


def _run(*command):
    return subprocess.run(command, capture_output=True, timeout=90, check=True, env=ONE_THREAD).stdout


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


@lru_cache(maxsize=256)
def _printed(path, stamp, page):
    """Size of a PDF page in pixels of page_image, and the words in it, if it has any inside."""
    root = ElementTree.fromstring(re.sub(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", b"", _run("pdftotext", "-bbox", "-f", str(page), "-l", str(page), str(path), "-")))
    k = DPI / 72
    sheet = next(e for e in root.iter() if e.tag.endswith("page"))
    return (float(sheet.get("width")) * k, float(sheet.get("height")) * k), [(float(w.get("xMin")) * k, float(w.get("yMin")) * k, float(w.get("xMax")) * k, float(w.get("yMax")) * k, w.text or "") for w in root.iter() if w.tag.endswith("word")]


@lru_cache(maxsize=64)
def words(path, stamp, page):
    """Words on a page: [(x0, y0, x1, y1, text)] in pixels of page_image."""
    found = _printed(path, stamp, page)[1] if page is not None else []
    return found or ocr_words(page_image(path, stamp, page))      # a scan or a photo


def size(path, stamp, page):
    return _printed(path, stamp, page)[0] if page is not None else page_image(path, stamp, page).size


def words_on(path, stamp, pages, scan_too=20):
    """{page: (words, size)} for several pages of a PDF, or page 1 of a picture. pages[0] are the ones that are needed; scans get no more than scan_too."""
    from concurrent.futures import ThreadPoolExecutor
    if pages is None:
        return {1: (words(path, stamp, None), size(path, stamp, None))}
    needed, others = pages
    scanned = needed and not _printed(path, stamp, needed[0])[1]
    every = sorted({*needed, *(others[:scan_too] if scanned else others)})
    with ThreadPoolExecutor(4) as pool:
        return dict(zip(every, pool.map(lambda p: (words(path, stamp, p), size(path, stamp, p)), every)))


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


def cut(path, stamp, page, box, pad=0.004):
    """A picture of one box, given as shares of the page."""
    image = page_image(path, stamp, page)
    x0, y0, x1, y1 = (min(1, max(0, v + p)) for v, p in zip(box, (-pad, -pad, pad, pad)))
    return image.crop((int(x0 * image.width), int(y0 * image.height), max(int(x0 * image.width) + 1, int(x1 * image.width)), max(int(y0 * image.height) + 1, int(y1 * image.height))))


def _facts(source):
    from .ingest.structure import facts, text_lines
    return facts(text_lines([source["text"]])[0])


def table(source, path, page, region):
    """One box as it would be read, before anything is kept."""
    from .regions import read_box
    stamp, at = source["sha256"], page if source["mime"] == "application/pdf" else None
    return read_box(words(path, stamp, at), size(path, stamp, at), region, *_facts(source))


def layout(conn, source, path, page):
    """What the page shows: tables with their columns and rows, and each line that was read, left out or stated as a balance."""
    import json
    from . import regions
    from .db import rows
    stamp, pdf = source["sha256"], page
    with _lock:
        image = page_image(path, stamp, page)
        found = words(path, stamp, page)
    drawn = regions.load(conn, source["id"])
    judged = json.loads((rows(conn, "SELECT judged FROM analysis WHERE source_id=? ORDER BY id DESC LIMIT 1", source["id"]) or [{"judged": "{}"}])[0]["judged"])
    borrowed = [r for r in judged.get("borrowed", []) if not any(r["page"] == d["page"] and regions.shared(r["box"], d["box"]) > .1 for d in drawn)]
    pages = words_on(path, stamp, (sorted({r["page"] for r in drawn}), []) if pdf else None) if drawn else {}
    tables, lines = regions.on_page(found, image.size, page or 1, [*drawn, *borrowed], regions.teach(drawn, pages), *_facts(source))
    printed = [(l["box"], l["text"]) for t in tables if t["by"] in ("you", "bank") for l in t["rows"]] + [(l["box"], l["text"]) for l in lines if l["cells"]]
    printed.sort(key=lambda l: l[0][1])
    text = source["text"].splitlines()
    on_page = "json_extract(r.locator,'$.page') IS ?" if page else "1=1"
    marks = []
    for r in rows(conn, f"SELECT r.id, json_extract(r.locator,'$.line') line, json_extract(r.locator,'$.box') box, i.id item_id, i.status, i.merchant, i.amount FROM record r JOIN link l ON l.record_id=r.id AND l.status!='rejected' "
                        f"JOIN item i ON i.id=l.item_id WHERE r.source_id=? AND {on_page}", source["id"], *([page] if page else [])):
        marks.append({"line": r["line"], "at": json.loads(r["box"]) if r["box"] else None, "state": "row", "item_id": r["item_id"], "says": f"{r['merchant']}, {r['amount'] / 100:,.2f}"})
    applied = (rows(conn, "SELECT applied FROM analysis WHERE source_id=? ORDER BY id DESC LIMIT 1", source["id"]) or [{"applied": "[]"}])[0]["applied"]
    for a in json.loads(applied):
        if a.get("does") == "skip" and a.get("line") and (not page or a.get("page") == page):
            marks.append({"line": a["line"], "state": "left out", "rule": a["rule"], "says": a.get("text", "")})
    out, used = [], set()
    for m in marks:
        if spot := m.pop("at", None):
            out.append(m | {"box": [v * s for v, s in zip(spot, (*image.size, *image.size))]})
            continue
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
    return {"width": image.width, "height": image.height, "tables": tables, "marks": out}
