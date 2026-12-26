"""How a bank lays out its tables, learned from its other statements.

Statements from one bank follow the same pattern, but the table moves on the page and has more or fewer rows. So what
is remembered is loose: the words of the heading, where the columns stand beside them, and what each column held.
On another statement the heading is looked for wherever it is, the columns move with it, and the rows go on for as
long as there are rows.

Nothing is stored. The pattern is taken from the other statements whenever it is needed, so a corrected or removed
statement can't leave a wrong one behind. And it is only a suggestion: see ingest._as_the_bank_does() for when it counts.
"""
import json
import re
from difflib import SequenceMatcher

from .db import rows
from .ingest import structure
from .regions import COUNTED, load, on_page, same_place, squash

MARKED, PROVEN = 4, 2                                       # how many statements to learn from, latest first
NEAR = .04                                                  # how far a heading's words may shift against each other, as a share of the page
WORD = lambda text: re.sub(r"[^a-z]", "", squash(text))


def _middle(w):
    return (w[0] + w[1]) / 2


def learn(words, size, page, drawn, source, owed, stated):
    """Patterns of the tables of transactions on one page."""
    width, height = size
    out = []
    for t in on_page(words, size, page, drawn, None, owed, stated)[0]:
        if t["kind"] not in COUNTED or not t["rows"] or len(t["columns"]) < 3 or (t["by"] == "app" and any(c["ok"] is False for c in t["checks"])):
            continue
        x0, _, x1, _ = t["box"]
        first = t["rows"][0]["box"]
        tall = max(8, first[3] - first[1])
        above = [w for w in words if first[1] - 4 * tall < (w[1] + w[3]) / 2 < first[1] and x0 - tall < (w[0] + w[2]) / 2 < x1 + tall]
        head = next((l for l in reversed(structure.picture_lines(above)) if len(l["cells"]) > 1), None)
        names = [(WORD(w[2]), _middle(w) / width) for w in head["words"] if len(WORD(w[2])) > 1] if head else []
        if len(names) >= 2:
            out.append({"names": names, "x": [x0 / width, x1 / width], "kind": t["kind"], "from": source,
                        "columns": [{"x0": c["x0"] / width, "x1": c["x1"] / width, "role": c["role"]} for c in t["columns"]]})
    return out


def _matches(line, names, width):
    """How far a line's words stand from the pattern's heading, when they are the same words; otherwise None."""
    free, moved = [(WORD(w[2]), _middle(w) / width) for w in line.get("words", []) if len(WORD(w[2])) > 1], []
    for name, x in names:
        same = [f for f in free if f[0] == name or (len(name) > 3 and SequenceMatcher(None, f[0], name).ratio() >= .8)]
        if same:
            hit = min(same, key=lambda f: abs(f[1] - x))
            free.remove(hit)
            moved.append(hit[1] - x)
    if len(moved) < max(2, .7 * len(names)):
        return None
    shift = sorted(moved)[len(moved) // 2]
    return shift if sum(abs(m - shift) <= NEAR for m in moved) >= max(2, .7 * len(names)) else None


def find(words, size, page, patterns):
    """Boxes on a page where a pattern fits, as regions the user could have drawn."""
    width, height = size
    lines, out = structure.picture_lines(words), []
    for k, line in enumerate(lines):
        if not line["cells"] or structure._data(line):
            continue
        fits = next(((p, s) for p in patterns if (s := _matches(line, p["names"], width)) is not None), None)
        if not fits:
            continue
        p, shift = fits
        left, right = p["x"][0] + shift, p["x"][1] + shift
        last_words = p["columns"][-1]["role"] == "description"         # words at the end may run on further than they did there
        body, blank = [], 0
        for l in lines[k + 1:]:
            mine = [w for w in l.get("words", []) if left - .01 <= _middle(w) / width and (last_words or _middle(w) / width <= right + .01)] if l["cells"] else []
            if not mine:
                blank += 1
                if blank >= 3 and body:
                    break
                continue
            if _matches(l, p["names"], width) is not None or structure._header(l):
                break
            blank = 0
            body.append(l)
            if structure.CLOSES.search(l["text"]) and structure._data(l) and any(structure._data(b) for b in body[:-1]):
                break
        while body and not structure._data(body[-1]):
            body.pop()
        if not body:
            continue
        if last_words:
            right = max(right, max(l["box"][2] for l in body) / width + .004)
        columns = [{"x0": max(0, c["x0"] + shift), "x1": min(1, c["x1"] + shift), "role": c["role"]} for c in p["columns"]]
        if last_words:
            columns[-1]["x1"] = min(1, right)
        region = {"id": None, "page": page, "kind": p["kind"], "from": p["from"], "columns": columns,
                  "box": [max(0, left - .003), max(0, line["box"][1] / height - .002), min(1, right + .003), min(1, body[-1]["box"][3] / height + .002)]}
        if not any(same_place(region, o) for o in out):
            out.append(region)
    return out


def siblings(conn, institution_id, source_id):
    """Other statements from the same bank: (those with boxes of the user, those that prove themselves, those that don't), latest first."""
    marked, proven, not_yet = [], [], []
    if institution_id:
        for s in rows(conn, "SELECT s.*, (SELECT judged FROM analysis a WHERE a.source_id=s.id ORDER BY a.id DESC LIMIT 1) judged, EXISTS (SELECT 1 FROM region r WHERE r.source_id=s.id) drawn "
                            "FROM source s WHERE s.institution_id=? AND s.id IS NOT ? AND s.kind='statement' AND (s.mime='application/pdf' OR s.mime LIKE 'image/%') ORDER BY s.occurred_at DESC, s.id DESC", institution_id, source_id):
            checks = json.loads(s["judged"] or "{}").get("checks") or []
            sure = any(c["ok"] for c in checks) and not any(c["ok"] is False for c in checks)
            (marked if s["drawn"] and sure else proven if sure else not_yet).append(s)
    return marked, proven, not_yet


def of_bank(conn, settings, institution_id, source_id):
    """Patterns from the bank's other statements that add up, those the user corrected first."""
    from . import locate
    from .ingest import original
    marked, proven, _ = siblings(conn, institution_id, source_id)
    out = []
    for s in [*marked[:MARKED], *proven[:PROVEN]]:
        path = original(conn, settings, s)
        if not path:
            continue
        try:
            drawn, pdf = load(conn, s["id"]), s["mime"] == "application/pdf"
            pages = sorted({r["page"] for r in drawn}) or list(range(1, min(4, locate.page_count(str(path), s["sha256"]) if pdf else 1) + 1))
            for page, (words, size) in locate.words_on(str(path), s["sha256"], (pages, []) if pdf else None).items():
                out += learn(words, size, page, drawn, {"id": s["id"], "name": s["name"]}, *locate._facts(s))
        except Exception:                                   # a file that can't be opened now teaches nothing
            continue
    return out
