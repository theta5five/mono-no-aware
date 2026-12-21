"""Tables on a page: where they stand, what they are called, what each column holds.

The same steps work on two kinds of input:
  - the text the readers use, where a position is a character in the line, and
  - words found on the page picture, where a position is a pixel.
A line is a list of cells: runs of words with a wide gap between them.

What a table is called comes from its title, the line just above it. What kind it is comes from
the title and the column names, by the words in KINDS. Both are shown to the user, and reading
rules can use them ("lines in a year-to-date table aren't transactions").
"""
import re

from .base import MONEY

DATEISH = re.compile(r"^\s*\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b|^\s*\d{4}-\d{2}-\d{2}\b|^\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b", re.I)
PERCENT = re.compile(r"\d+(?:\.\d+)?\s?%")

# What a column holds, by its name. Tried in this order.
ROLES = [
    ("year", "Year to date", r"\bytd\b|year[- ]?to[- ]?date|this year|\byear\b"),
    ("date", "Date", r"\bdate\b|^posted$|^post$|^eff(ective)?\.?$"),
    ("period", "This period", r"this (period|statement|cycle|month)|for this period|^current$|^period$"),
    ("rate", "Rate", r"\brate\b|\bap[yr]\b|\byield\b|%"),
    ("balance", "Balance", r"balance"),
    ("out", "Money out", r"withdrawals?|debits?|charges?|subtractions|money out|paid out|payments?\b(?! (received|thank))|purchases"),
    ("in", "Money in", r"deposits?|credits?|additions|money in|paid in"),
    ("interest", "Interest", r"interest"),
    ("dividend", "Dividends", r"dividends?"),
    ("check", "Check number", r"\bcheck\b|\bchk\b|\bno\.?$|number|#|ref(erence)?\b"),
    ("account", "Account", r"account|\btype\b|suffix|\bshare\b|\bid\b"),
    ("description", "Description", r"description|details?|transactions?|payee|memo|merchant|particulars|activity|^item$|^name$"),
    ("amount", "Amount", r"amount|total|fees?\b|sum"),
]

# Kinds of table: (key, name, words in the title, words in the column names, roles it needs).
KINDS = [
    ("fees", "Fees", r"overdraft|returned item|\bnsf\b|fee summary|fees? (charged|summary)|total fees|item fees", None, None),
    ("year", "Year to date", r"\bytd\b|year[- ]to[- ]date|for all accounts|tax (form|summary|information)|\b1099\b", r"\bytd\b|year[- ]to[- ]date", None),
    ("daily", "Daily balances", r"daily (ledger |ending |collected )?balance|balance summary", None, None),
    ("checks", "Checks", r"checks? (paid|cleared|written)|^checks$", None, None),
    ("earned", "Interest and dividends", r"dividend|interest (summary|earned|paid|charged)|apy|annual percentage yield|rate summary", None, None),
    ("rates", "Rates", r"\brates?\b", None, {"rate"}),
    ("summary", "Summary", r"summary|overview|at a glance|account (information|details)", None, None),
    ("transactions", "Transactions", r"transactions?|activity|history|deposits|withdrawals|purchases|payments|detail", None, {"date"}),
]
KIND_NAMES = {k: n for k, n, *_ in KINDS} | {"table": "Other table"}
SKIPPED = ("fees", "year", "daily", "summary", "rates")      # rows in these aren't transactions, unless the balances need them


def role_of(name):
    words = name.strip().lower()
    return next((r for r, _, p in ROLES if re.search(p, words)), None)


def _money(text):
    return bool(MONEY.search(text)) or bool(PERCENT.search(text))


def _data(line):
    """A line that holds figures, the way rows of a table do."""
    text = " ".join(c[2] for c in line["cells"])
    return bool(line["cells"]) and (_money(text) or bool(DATEISH.match(text)))


def _header(line):
    cells = line["cells"]
    if len(cells) < 2 or any(_money(c[2]) or DATEISH.match(c[2]) for c in cells):
        return False
    if any(len(c[2]) > 34 or len(c[2].split()) > 4 or not re.search(r"[A-Za-z]{2}", c[2]) or re.search(r"\d{3}", c[2]) for c in cells):
        return False
    known = sum(role_of(c[2]) is not None for c in cells)
    return known >= 2 and known * 2 >= len(cells)


def _title(line):
    cells = line["cells"]
    if not cells or len(cells) > 2 or _data(line):
        return False
    text = " ".join(c[2] for c in cells).strip()
    words = text.split()
    if re.search(r"\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|\d{4}-\d{2}-\d{2}", text):     # a date in it: a line of facts, not a name
        return False
    if not (3 <= len(text) <= 90 and len(words) <= 14 and len(re.findall(r"[A-Za-z]", text)) >= 3):
        return False
    return not text.endswith((".", ",", ";")) and (not text.endswith(":") or len(words) <= 6)


def _next(lines, k, most=2):
    """Index of the next line with print, allowing `most` empty lines in between."""
    for j in range(k + 1, min(len(lines), k + 2 + most)):
        if lines[j]["cells"]:
            return j
    return None


def _starts_rows(lines, k):
    """Whether the lines after k are rows: two with figures before anything that ends a table."""
    seen, j = 0, k
    for _ in range(6):
        j = _next(lines, j)
        if j is None or _header(lines[j]):
            break
        if _data(lines[j]):
            seen += 1
            if seen == 2:
                return True
        elif _title(lines[j]):
            break
    return False


def kind_of(title, columns, dated=False):
    """(kind, why) from the words of the title, then the columns. `dated`: most rows start with a date."""
    roles = {c["role"] for c in columns} | ({"date"} if dated else set())
    names = " ".join(c["name"] for c in columns)
    for key, _, in_title, in_columns, needs in KINDS:
        if title and re.search(in_title, title, re.I) and (not needs or needs <= roles or key != "transactions"):
            if key == "transactions" and not ({"in", "out", "amount", "balance"} & roles or not columns):
                continue
            return key, f"the title says “{re.search(in_title, title, re.I)[0]}”"
    for key, _, in_title, in_columns, needs in KINDS:
        if in_columns and re.search(in_columns, names, re.I):
            return key, f"a column is called “{re.search(in_columns, names, re.I)[0]}”"
    if "date" in roles and {"in", "out", "amount"} & roles:
        return "transactions", "its rows start with a date and end with an amount" if dated else "it has a date column and a column of amounts"
    if roles == {"date", "balance"} or roles == {"date", "balance", "description"} and not {"in", "out", "amount"} & roles:
        return "daily", "it has only dates and balances"
    if "rate" in roles and "date" not in roles:
        return "rates", "a column holds rates"
    if columns and "date" not in roles:
        return "summary", "it has figures but no dates"
    return "table", "nothing says what it is"


def _columns(header, body):
    """Columns from the names in the header, widened to take in the figures below them."""
    cols = [{"name": c[2].strip(), "role": role_of(c[2]), "x0": c[0], "x1": c[1]} for c in header["cells"]] if header else []
    if not cols:                                   # no names: a label, then each column of figures
        ends = []
        for line in body:
            for c in line["cells"][1:]:
                if _money(c[2]):
                    near = next((e for e in ends if abs(e[1] - c[1]) <= max(3, (c[1] - c[0]) * .6)), None)
                    if near:
                        near[0], near[1] = min(near[0], c[0]), max(near[1], c[1])
                    else:
                        ends.append([c[0], c[1]])
        firsts = [l["cells"][0] for l in body if l["cells"]]
        if not firsts or not ends:
            return []
        cols = [{"name": "", "role": "description", "x0": min(c[0] for c in firsts), "x1": max(c[1] for c in firsts if not _money(c[2])) if any(not _money(c[2]) for c in firsts) else min(c[0] for c in firsts) + 1}]
        cols += [{"name": "", "role": "amount", "x0": a, "x1": b} for a, b in sorted(ends)]
        return cols
    labels = [l["cells"][0] for l in body if l["cells"] and l["cells"][0][1] < cols[0]["x0"] and not _money(l["cells"][0][2])]
    if labels:                                     # names of rows, under no heading of their own
        cols.insert(0, {"name": "", "role": "description", "x0": min(c[0] for c in labels), "x1": max(c[1] for c in labels)})
    for line in body:
        for c in line["cells"]:
            overlap = [(min(c[1], k["x1"]) - max(c[0], k["x0"]), n) for n, k in enumerate(cols)]
            best, n = max(overlap)
            if best <= 0:                          # under no name: the nearest edge decides
                n = min(range(len(cols)), key=lambda n: min(abs(c[0] - cols[n]["x0"]), abs(c[1] - cols[n]["x1"])))
            if _money(c[2]) or DATEISH.match(c[2]) or cols[n]["role"] in ("description", None):
                cols[n]["x0"], cols[n]["x1"] = min(cols[n]["x0"], c[0]), max(cols[n]["x1"], c[1])
    for a, b in zip(cols, cols[1:]):               # neighbours share the space between them
        if a["x1"] > b["x0"]:
            a["x1"] = b["x0"] = (a["x1"] + b["x0"]) / 2
    return cols


def analyse(lines):
    """Tables in a list of lines, top to bottom. A line: {"n", "cells": [(x0, x1, text)], "box"}.

    Each table: {title, title_line, header_line, first, last, columns, kind, kind_name, why, lines}.
    `lines` are the n of every line in its body.
    """
    out, k = [], 0
    while k < len(lines):
        line = lines[k]
        header = title = None
        if _header(line):
            header = line
            back = k - 1
            while back >= 0 and not lines[back]["cells"] and k - back <= 3:
                back -= 1
            if back >= 0 and _title(lines[back]) and not any(t["last"] == lines[back]["n"] for t in out):
                title = lines[back]
        elif _title(line) and _starts_rows(lines, k):
            title = line
        else:
            k += 1
            continue
        body, j, blank = [], k, 0
        while True:
            j += 1
            if j >= len(lines):
                break
            l = lines[j]
            if not l["cells"]:
                blank += 1
                if blank >= 3:
                    break
                continue
            left = min((b["cells"][0][0] for b in body if b["cells"]), default=l["cells"][0][0])
            if _header(l) or (_title(l) and l["cells"][0][0] <= left + max(1, (l["cells"][0][1] - l["cells"][0][0]) / max(1, len(l["cells"][0][2])) * 1.5) and (_starts_rows(lines, j) or (_next(lines, j) is not None and _header(lines[_next(lines, j)])))):
                break
            if blank and not _data(l) and not (body and len(l["cells"]) == 1 and body[-1]["cells"] and not blank > 1):
                break
            blank = 0
            body.append(l)
        while body and not _data(body[-1]):        # trailing words belong to what comes next
            body.pop()
        if not any(_data(l) for l in body):
            k += 1
            continue
        columns = _columns(header, body)
        name = " ".join(c[2] for c in title["cells"]).strip().rstrip(":") if title else ""
        figures = [l for l in body if _money(" ".join(c[2] for c in l["cells"]))]
        dated = sum(bool(DATEISH.match(" ".join(c[2] for c in l["cells"]))) for l in body) * 2 >= max(1, len(figures))
        kind, why = kind_of(name, columns, dated)
        top = title or header
        out.append({"title": name, "title_line": title and title["n"], "header_line": header and header["n"], "first": top["n"], "last": body[-1]["n"],
                    "columns": columns, "kind": kind, "kind_name": KIND_NAMES[kind], "why": why, "lines": [l["n"] for l in body],
                    "boxes": [l["box"] for l in ([title] if title else []) + ([header] if header else []) + body if l.get("box")]})
        k = lines.index(body[-1]) + 1
    return out


# Text, as the readers see it

def cells_of(text, gap=2):
    """Cells in a line of text: runs of words separated by `gap` or more spaces."""
    return [(m.start(), m.end(), m[0]) for m in re.finditer(rf"\S+(?: {{1,{gap - 1}}}\S+)*", text)]


def text_lines(pages):
    """Lines numbered as the readers number them: through all pages, from 1."""
    out, n = [], 0
    for p, page in enumerate(pages, start=1):
        lines = page.splitlines() or [""]
        out.append([{"n": n + k + 1, "page": p, "cells": cells_of(l), "text": l} for k, l in enumerate(lines)])
        n += len(lines)
    return out


def in_text(pages):
    """Tables of every page, and {line number: table} for the lines in their bodies."""
    tables, where = [], {}
    for p, lines in enumerate(text_lines(pages), start=1):
        for t in analyse(lines):
            t["page"] = p
            tables.append(t)
            for n in t["lines"]:
                where[n] = t
    return tables, where


# Words on the page picture

def picture_lines(words):
    """Words [(x0, y0, x1, y1, text)] in pixels to lines of cells, with empty lines where the gap is wide."""
    rows = []
    for w in sorted(words, key=lambda w: (w[1] + w[3]) / 2):
        middle, height = (w[1] + w[3]) / 2, w[3] - w[1]
        if rows and abs(rows[-1]["middle"] - middle) < max(height, 8) * .5:
            rows[-1]["words"].append(w)
        else:
            rows.append({"middle": middle, "words": [w]})
    heights = sorted(max(w[3] - w[1] for w in r["words"]) for r in rows) or [10]
    tall = heights[len(heights) // 2]
    out, last = [], None
    for r in rows:
        ws = sorted(r["words"])
        widths = [(w[2] - w[0]) / max(1, len(w[4])) for w in ws]
        char = sorted(widths)[len(widths) // 2]
        cells, cur = [], None
        for w in ws:
            if cur and w[0] - cur[1] <= char * 1.6:
                cur = [cur[0], w[2], cur[2] + " " + w[4], min(cur[3], w[1]), max(cur[4], w[3])]
            else:
                if cur:
                    cells.append(cur)
                cur = [w[0], w[2], w[4], w[1], w[3]]
        cells.append(cur)
        top, bottom = min(w[1] for w in ws), max(w[3] for w in ws)
        if last is not None:
            for _ in range(min(3, int((top - last) / (tall * 1.15)))):
                out.append({"n": len(out) + 1, "cells": [], "box": None})
        out.append({"n": len(out) + 1, "cells": [(c[0], c[1], c[2]) for c in cells], "box": (min(c[0] for c in cells), top, max(c[1] for c in cells), bottom),
                    "text": " ".join(c[2] for c in cells)})
        last = bottom
    return out


def on_picture(words):
    """Tables with boxes in pixels, for drawing on the page."""
    lines = picture_lines(words)
    by_n = {l["n"]: l for l in lines}
    found = []
    for t in analyse(lines):
        boxes = t.pop("boxes")
        box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
        top = by_n[t["header_line"]]["box"][1] if t["header_line"] else by_n[t["lines"][0]]["box"][1]
        bottom = by_n[t["last"]]["box"][3]
        cols = [{"name": c["name"], "role": c["role"], "box": (c["x0"], top, c["x1"], bottom)} for c in t["columns"]]
        found.append({"title": t["title"], "kind": t["kind"], "kind_name": t["kind_name"], "why": t["why"], "box": box, "columns": cols,
                      "title_box": by_n[t["title_line"]]["box"] if t["title_line"] else None, "rows": len(t["lines"]),
                      "lines": [(by_n[n]["box"], by_n[n]["text"]) for n in t["lines"]]})
    return found, lines
