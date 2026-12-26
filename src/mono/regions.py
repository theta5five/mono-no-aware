"""Boxes on a page: the tables the app found, and the ones the user drew or corrected.

A box is kept as shares of the page. Within it, columns are kept as places from left to right, each with what it
holds or nothing, in which case that is worked out again from the heading and the figures around it. So correcting
one column also improves the guesses for the others, and for tables with the same headings on other pages.

Corrected tables are read from the words' places on the page, not from the text the readers normally use, and their
rows take the place of what was read there before. See apply().
"""
import json
import re

from .db import Conflict, rows
from .ingest import structure
from .ingest.base import MONEY, Claim, cents, parse_date
from .ingest.structure import GOES_IN, GOES_OUT, KIND_NAMES, ROLE_NAMES, figure

COUNTED = ("transactions", "checks")                    # rows of these become transactions
MOST = 60


def load(conn, source_id):
    """The user's boxes. Where two cover the same place, the later one counts."""
    out = []
    for r in reversed([_open(r) for r in rows(conn, "SELECT * FROM region WHERE source_id=? ORDER BY page, id", source_id)]):
        if not any(same_place(r, o) for o in out):
            out.insert(0, r)
    return out


def shared(a, b):
    """How much of the smaller of two boxes lies in the other: 0 to 1."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    size = min((x[2] - x[0]) * (x[3] - x[1]) for x in (a, b))
    return w * h / size if w > 0 and h > 0 and size else 0


def same_place(a, b):
    return a["page"] == b["page"] and shared(a["box"], b["box"]) > .5


def _open(r):
    return {**r, "box": json.loads(r["box"]), "columns": json.loads(r["columns"]) if r["columns"] else None}


def clean(page, box, kind, columns):
    """The values to keep for a box, or a Conflict that says what is wrong with it."""
    x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in box)
    x0, x1, y0, y1 = min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)
    if x1 - x0 < .01 or y1 - y0 < .004:
        raise Conflict("That box is too small to hold anything.")
    if kind is not None and kind not in KIND_NAMES:
        raise Conflict("Choose one of the kinds listed.")
    kept = None
    if columns is not None:
        kept = []
        for c in sorted(columns, key=lambda c: min(c["x0"], c["x1"])):
            a, b = sorted((min(x1, max(x0, float(c["x0"]))), min(x1, max(x0, float(c["x1"])))))
            if c.get("role") is not None and c["role"] not in ROLE_NAMES:
                raise Conflict("Choose one of the column types listed.")
            if b - a < .002:
                raise Conflict("A column has no width inside the box. Widen it or take it away.")
            kept.append({"x0": round(a, 5), "x1": round(b, 5), "role": c.get("role")})
        for a, b in zip(kept, kept[1:]):
            if b["x0"] < a["x1"]:
                if a["x1"] - b["x0"] > .5 * min(a["x1"] - a["x0"], b["x1"] - b["x0"]):
                    raise Conflict("Two columns cover the same place. Move one of them.")
                a["x1"] = b["x0"] = round((a["x1"] + b["x0"]) / 2, 5)
        if len(kept) > MOST:
            raise Conflict("That is too many columns.")
    return {"page": page, "box": [round(v, 5) for v in (x0, y0, x1, y1)], "kind": kind, "columns": kept or None}


# Tables on one page

def _inside(w, box):
    x, y = (w[0] + w[2]) / 2, (w[1] + w[3]) / 2
    return box[0] <= x <= box[2] and box[1] <= y <= box[3]


def _pixels(region, size):
    w, h = size
    b = region["box"]
    return [b[0] * w, b[1] * h, b[2] * w, b[3] * h]


def _principal(table):
    """The column the user called money in that is the principal of a loan: each payment is it plus the interest (and fees)."""
    at = lambda *roles: [n for n, c in enumerate(table["columns"]) if c["role"] in roles]
    into, whole, interest = at("in"), at("amount", "out"), at("interest")
    if len(into) != 1 or not whole or not interest:
        return None
    get = lambda r, n: abs(figure(r["cells"][n]) or 0)
    paid = [r for r in table["rows"] if r["state"] == "row" and get(r, into[0]) and get(r, whole[0])]
    fits = [get(r, whole[0]) == get(r, into[0]) + sum(get(r, n) for n in [*interest, *whole[1:], *at("fee")]) for r in paid]
    return into[0] if fits and all(fits) and any(get(r, interest[0]) for r in paid) else None


def read_box(words, size, region, owed=False, stated=None):
    """The table in one box the user drew, from the words inside it."""
    box = _pixels(region, size)
    lines = structure.picture_lines([w for w in words if _inside(w, box)])
    full = [l for l in lines if l["cells"]]
    columns = [{"x0": c["x0"] * size[0], "x1": c["x1"] * size[0], "role": c["role"], "fixed": c["role"] is not None} for c in region["columns"]] if region["columns"] else None
    top = next((n for n, l in enumerate(full) if structure._data(l)), len(full))
    above, body = full[:top], full[top:]
    two = len(above) > 1 and structure.stacked(above[0], above[1])       # a heading over two lines
    title = above[0] if above and not two and structure._title(above[0]) and not (structure._header(above[0]) or (columns and len(above) == 1 and len(above[0]["cells"]) > 1)) else None
    headers = above if two else [l for l in above if l is not title and len(l["cells"]) > 1]
    if not body:
        body, headers = [l for l in above if l is not title], []
    if not body:
        table = {"title": " ".join(c[2] for c in title["cells"]) if title else "", "kind": region["kind"] or "table", "why": "you said so" if region["kind"] else "no figures were found in it", "columns": [
            {"name": "", "role": c["role"], "x0": c["x0"], "x1": c["x1"], "by": "you", "why": "you said so" if c["role"] else "it has no print in it"} for c in columns or []], "rows": [], "checks": [], "lines": [], "first": 0, "last": 0}
        table["kind_name"] = KIND_NAMES[table["kind"]]
    else:
        table = structure.build(title, headers, body, columns, owed, stated, kind=region["kind"])
        if columns and len(table["columns"]) == len(columns) and (n := _principal(table)) is not None:
            columns[n]["role"] = "principal"
            table = structure.build(title, headers, body, columns, owed, stated, kind=region["kind"])
            table["columns"][n]["why"] = "you said money in, and the payment is this plus the interest"
    _boxes(table, {l["n"]: l for l in lines})
    if region.get("from"):                                  # laid out as on another statement from the same bank
        for c in table["columns"]:
            if c.get("by") == "you":
                c.update(by="bank", why=f"it was so on {region['from']['name']}")
        table["why"] = f"it is laid out as on {region['from']['name']}"
        return table | {"id": None, "by": "bank", "said": None, "from": region["from"], "box": box, "page": region["page"], "drawn_columns": True}
    return table | {"id": region.get("id"), "by": "you", "said": region["kind"], "box": box, "page": region["page"], "drawn_columns": region["columns"] is not None,
                    "account_id": region.get("account_id"), "part": region.get("part"), "owner": region.get("owner")}


def _boxes(table, by_n):
    table.pop("boxes", None)
    for r in table["rows"]:
        r["box"], r["text"] = by_n[r["n"]]["box"], by_n[r["n"]]["text"]
    wrong = {n for c in table["checks"] for n in c["lines"]}
    for r in table["rows"]:
        r["ok"] = r["n"] not in wrong


def teach(drawn, pages):
    """What corrections say about tables with the same headings: {names: {kind, roles, page}}. pages: {page: (words, size)}."""
    out = {}
    for r in drawn:
        if r["kind"] != "ignore" and r["page"] in pages and (r["kind"] or any(c["role"] for c in r["columns"] or [])):
            t = read_box(*pages[r["page"]], r)
            names = tuple(c["name"].lower() for c in t["columns"])
            if sum(bool(n) for n in names) >= 2:
                out[names] = {"kind": r["kind"], "roles": [c["role"] for c in r["columns"]] if r["columns"] else [None] * len(names), "page": r["page"]}
    return out


def marked(drawn, pages, texts):
    """The tables the user drew, with rows numbered as in the text: for readers that work from tables."""
    lines, starts, n = [l for p in texts for l in (p.splitlines() or [""])], [], 1
    for p in texts:
        starts.append(n)
        n += len(p.splitlines() or [""])
    out = []
    for r in drawn:
        if r["page"] in pages and r["page"] <= len(starts):
            t = read_box(*pages[r["page"]], r)
            at = find_lines([x["text"] for x in t["rows"]], lines, starts[r["page"] - 1], (starts[r["page"]] - 1) if r["page"] < len(starts) else len(lines))
            for k, x in enumerate(t["rows"]):
                x["n"] = at.get(k, 0)
            out.append(t)
    return out


def on_page(words, size, page, drawn=(), taught=None, owed=False, stated=None):
    """Every table on a page, the user's first in say: what they drew is read as drawn, and the rest is found by the app."""
    mine = [r for r in drawn if r["page"] == page]
    out = [read_box(words, size, r, owed, stated) for r in mine]
    taken = [_pixels(r, size) for r in mine]
    lines = structure.picture_lines([w for w in words if not any(_inside(w, b) for b in taken)])
    by_n = {l["n"]: l for l in lines}

    def found(some, again=True):
        for t in structure.analyse(some, owed, stated, taught):
            boxes = t["boxes"]
            t["box"] = [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
            over = next((b for b in taken if shared(b, t["box"]) > .1), None)
            if over:                                        # what is left around a box of the user is above it or below it, not one table through it
                if again:
                    middle = lambda l: (l["box"][1] + l["box"][3]) / 2
                    held = [l for l in some if l["n"] >= t["first"] and l["n"] <= t["last"] and l["box"]]
                    found([l for l in held if middle(l) < over[1]], False)
                    found([l for l in held if middle(l) > over[3]], False)
                continue
            _boxes(t, by_n)
            out.append(t | {"id": None, "page": page, "drawn_columns": False})

    found(lines)
    return sorted(out, key=lambda t: (t["box"][1], t["box"][0])), lines


# Putting corrected tables into a reading

squash = lambda text: re.sub(r"[^a-z0-9.]", "", text.lower())
_words = lambda text: [w for w in (squash(p) for p in text.split()) if w]


def find_lines(printed, text, first, last):
    """For each printed line, the number of the same line in the text between two line numbers: {index: number}."""
    sets = {n: set(_words(text[n - 1])) for n in range(first, min(last, len(text)) + 1) if text[n - 1].strip()}
    out, used, at = {}, set(), first
    for k, p in enumerate(printed):
        mine = set(_words(p))
        if not mine:
            continue
        score = {n: len(mine & s) / len(mine) for n, s in sets.items() if n not in used}
        best = max(score.values(), default=0)
        if best < .6:
            continue
        same = [n for n, v in score.items() if v == best]
        n = next((n for n in same if n >= at), same[0])     # identical rows keep their order
        out[k] = at = n
        used.add(n)
    return out


def _way(raw, c, role):
    """Money in (1), out (-1) or not said (None) for one figure, by its own marks and its column."""
    mark = re.search(r"\b(CR|DR)\b", raw, re.I)
    if role in ("in", "out"):
        return (1 if role == "in" else -1) * (-1 if c < 0 and role == "in" else 1)
    return (1 if mark[1].upper() == "CR" else -1) if mark else -1 if c < 0 else 1 if "+" in raw else None


def _loan_row(cells, at, name, after, running):
    """One line of a loan's table as [(cents, name, sure)]: a payment comes with the interest and fees taken out of it, since only the rest lowers the balance."""
    get = lambda role: abs(next((v for n in at(role) if (v := figure(cells[n])) is not None), 0))
    paid, principal, interest, fee = get("amount") or get("in") or get("out"), get("principal"), get("interest"), get("fee")
    if not (paid or principal or interest or fee):
        return []
    paid = paid or principal + interest + fee
    if principal and not interest and paid > principal + fee:            # what isn't principal is interest, whatever its column is called
        interest = paid - principal - fee
    moved = after - running if None not in (after, running) else None
    if moved is not None and principal and abs(moved) == principal:
        payment, sure = moved < 0, .95
    else:
        payment, sure = bool(re.search(r"payment(?! (protection|insurance))|\bpmt\b", name, re.I)) or bool(interest), .5
    if not payment:
        return [(-paid, name, sure)]
    return [(paid, name, sure)] + [(-v, f"{what} on {name}"[:200] if name else what, sure) for v, what in ((interest, "Interest charge"), (fee, "Loan fee")) if v]


def claims(table, day, card, found, before, rules=None):
    """Transactions in a corrected table: [(claim, row)], and the rows a reading rule left out.

    found: {row index: line of the text}; before: {line: claim read there earlier}, whose direction helps when the table doesn't say.
    """
    roles = [c["role"] for c in table["columns"]]
    title = 1 if GOES_IN.search(table["title"]) and not GOES_OUT.search(table["title"]) else -1 if GOES_OUT.search(table["title"]) and not GOES_IN.search(table["title"]) else None
    out, skipped, date_, wait, running = [], [], None, "", None
    at = lambda role: [n for n, r in enumerate(roles) if r == role]
    for k, r in enumerate(table["rows"]):
        cells = r["cells"]
        after = next((figure(cells[n]) for n in at("balance") + at("running") if figure(cells[n]) is not None), None)
        if r["state"] in ("opening", "closing", "total"):
            running = after if after is not None else running
            continue
        written = next((d for n in at("date") if (d := day(cells[n]))), None)
        words = " ".join(cells[n] for n in at("description") if cells[n]).strip()
        number = " ".join(cells[n] for n in at("check") if cells[n]).strip()
        loan = _loan_row(cells, at, words, after, running) if "principal" in roles else []
        figures = [(role, cells[n], v) for role in ("out", "in", "amount") for n in at(role) if (v := figure(cells[n]))]
        if not figures and not loan:
            if after is not None:
                running, date_, wait = after, written or date_, ""
            elif written:                                   # the amount stands on a later line
                date_, wait = written, words
            elif words and out and not wait and k and not r["cells"][at("date")[0] if at("date") else 0]:
                out[-1][0].merchant = f"{out[-1][0].merchant} {words}"[:200]
            elif words:
                wait = f"{wait} {words}".strip()
            continue
        wait = "" if written else wait                      # a row with its own date starts afresh
        date_ = written or date_                            # printed once for several rows of one day
        name = f"{wait} {words}".strip() or (f"Check {number}" if number else "")
        wait = ""
        if not date_:
            continue
        old = before.get(found.get(k))
        if loan:
            row = {"row": name, "heading": table["title"], "amount": abs(loan[0][0]), "kind": {"loan"}, "line": found.get(k), "page": table["page"], "date": date_, "table": table["title"], "table_kind": table["kind"]}
            rule = rules.row(row) if rules else None
            if rule and rule["does"] == "skip":
                skipped.append({"rule": rule["id"], "does": "skip", "line": found.get(k), "page": table["page"], "date": date_, "amount": abs(loan[0][0]), "text": name, "key": None})
            else:
                out += [(Claim("bank", date_, c, (what if n else name) or "No description", line_no=found.get(k), page=table["page"], part=n, confidence=sure, extra={} if sure > .5 else {"direction_guessed": True}), k)
                        for n, (c, what, sure) in enumerate(loan)]
            running = after if after is not None else None
            continue
        for part, (role, raw, c) in enumerate(figures):
            size, way, sure = abs(c), _way(raw, c, role), .95
            if card and role == "amount":
                way = 1 if c < 0 or way == 1 and re.search(r"\bCR\b", raw, re.I) else None
            if way is None and after is not None and running is not None and abs(after - running) == size:
                way = (1 if after > running else -1) * (-1 if card else 1)
            row = {"row": name, "heading": table["title"], "amount": size, "kind": set(), "line": found.get(k), "page": table["page"], "date": date_, "table": table["title"], "table_kind": table["kind"]}
            rule = rules.row(row) if rules else None
            if rule and rule["does"] == "skip":
                skipped.append({"rule": rule["id"], "does": "skip", "line": found.get(k), "page": table["page"], "date": date_, "amount": size, "text": name, "key": None})
                continue
            if way is None:
                told = {"in": 1, "out": -1}.get(rule and rule["does"])
                earlier = old and abs(old.amount) == size and not old.extra.get("direction_guessed") and (1 if old.amount > 0 else -1)
                way, sure = told or title or earlier or (-1 if card else None), .85
            claim = Claim("bank", date_, size * (way or -1), name or "No description", line_no=found.get(k), page=table["page"], part=part, confidence=sure if way else .5,
                          extra={} if way else {"direction_guessed": True})
            out.append((claim, k))
        running = after if after is not None else None
    return out, skipped


def apply(parsed, drawn, pages, order="MDY", account_type=None, rules=None):
    """Put the tables the user corrected in place of what was read there. pages: {page: (words, size)}. Returns those tables."""
    from .ingest.paper import CARD, fit_opening, fit_stated
    text = parsed.text.splitlines()
    owed, stated = structure.facts([l for page in structure.text_lines([parsed.text]) for l in page])
    owed = account_type in ("credit", "loan") if account_type else owed
    taught, used = teach(drawn, pages), []
    card = account_type == "credit" or (account_type is None and bool(CARD.search(parsed.text)) and any(b["amount"] < 0 for b in parsed.balances))
    closing = max((b["as_of"] for b in parsed.balances), default=None) or (parsed.occurred_at or "")[:10] or None
    year = int(closing[:4]) if closing else None

    def day(written):
        m = structure.DATEISH.match(written)
        written = (written if re.search(r"[A-Za-z]{3}.*\d{4}", written) or not m else m[0]).strip()
        when = parse_date(written, order, year)
        if when and closing and when > closing and not re.search(r"\d{4}|\d[/-]\d{1,2}[/-]\d", written):
            when = parse_date(written, order, year - 1)      # December rows on a January statement
        return when

    for page, (words, size) in sorted(pages.items()):
        first = parsed.starts[page - 1] if page <= len(parsed.starts) else 1
        last = parsed.starts[page] - 1 if page < len(parsed.starts) else len(text)
        for t in on_page(words, size, page, drawn, taught, owed, stated)[0]:
            if t["by"] == "app":
                continue
            used.append(t)
            found = find_lines([r["text"] for r in t["rows"]], text, first, last)
            if t["kind"] == "items":
                _items(parsed, t)
                continue
            if parsed.kind != "statement":
                continue
            lines = {n: k for k, n in found.items()}
            here = [c for c in parsed.claims if c.line_no in lines and _covers(t["rows"][lines[c.line_no]]["text"], text[c.line_no - 1], c.amount)]
            moved = t.get("part") and (parsed.sections or t["part"] != "s1")
            key = _hand_over(parsed, t) if moved else next((c.account_key for c in here), None) or _part_at(parsed, min(lines, default=first))
            owes = t["owner"]["type"] in ("credit", "loan") if moved else card
            parsed.claims = [c for c in parsed.claims if c not in here]
            parsed.applied = [a for a in parsed.applied if not (a.get("line") in lines and a["does"] in ("skip", "in", "out"))]
            if t["kind"] not in COUNTED and not (t["kind"] == "table" and {"date"} & (r := {c["role"] for c in t["columns"]}) and {"in", "out", "amount"} & r):
                continue
            new, skipped = claims(t, day, owes, found, {c.line_no: c for c in here}, rules)
            spots = {(c.line_no, c.part) for c in parsed.claims}
            anchor = first
            for c, k in new:
                if c.line_no is None:                       # not in the text, as with faint print: remember the box itself
                    r = t["rows"][k]["box"]
                    c.line_no, c.box = anchor, [round(v / s, 5) for v, s in zip(r, (*size, *size))]
                    c.part += 100
                anchor = c.line_no
                while (c.line_no, c.part) in spots:
                    c.part += 1
                spots.add((c.line_no, c.part))
                c.account_key = key
                parsed.claims.append(c)
            parsed.applied += [a | {"key": key} for a in skipped]
            _balances(parsed, t, day, owes, key)
            if moved:
                _same_days(parsed, key)
            if any(c["role"] == "principal" for c in t["columns"]):     # what a loan states is owed
                for b in parsed.balances:
                    b["amount"] = -abs(b["amount"]) if b["account_key"] == key else b["amount"]
    parsed.claims.sort(key=lambda c: (c.line_no or 0, c.part))
    places = {(t["page"], tuple(r["text"] for r in t["rows"][:1])) for t in used}
    parsed.tables = [t for t in parsed.tables if not any(t["page"] == u["page"] and _same(t, u) for u in used)] + used
    if used and parsed.kind == "statement":
        fit_opening(parsed)
        fit_stated(parsed)
        settle(parsed, len(places) if any(t["by"] == "you" for t in used) else 0)
        if names := list(dict.fromkeys(t["from"]["name"] for t in used if t.get("from"))):
            parsed.note = " ".join(filter(None, [parsed.note, f"Its table is laid out as on {names[0]}."]))
    return used


def _hand_over(parsed, t):
    """A box the user put on another account: the part of the document that is that account's. Returns its key."""
    from .ingest.paper import _describe
    owner = t["owner"]
    if not parsed.sections:                                 # so far it was one account's, which keeps the rest
        parsed.sections.append({"key": "s1", **_describe(parsed.text, 1)})
        for c in parsed.claims:
            c.account_key = c.account_key or "s1"
        for x in parsed.balances:
            x["account_key"] = x["account_key"] or "s1"
        for x in parsed.applied:
            x["key"] = x.get("key") or "s1"
    if not (mine := next((s for s in parsed.sections if s["key"] == t["part"]), None)):
        parsed.sections.append(mine := {"key": t["part"], "label": owner["name"], "type": owner["type"], "last4": owner["last4"]})
    mine["account_id"] = owner["id"]
    return mine["key"]


def _same_days(parsed, key):
    """A box says which days its rows are from, the statement which it covers: its balances count for those."""
    mine = [b for b in parsed.balances if b["account_key"] == key]
    for other in dict.fromkeys(b["account_key"] for b in parsed.balances if b["account_key"] != key):
        ends = [b["as_of"] for b in parsed.balances if b["account_key"] == other]
        if len(mine) == len(ends) == 2 and ends[0] <= mine[0]["as_of"] and mine[1]["as_of"] <= ends[1]:
            mine[0]["as_of"], mine[1]["as_of"] = ends
            return


def _covers(printed, line, amount):
    """Whether a box holds this line's transaction: most of its words, or its figure when two tables stand side by side."""
    whole = set(_words(line))
    return len(whole & set(_words(printed))) >= .6 * len(whole) or any(abs(cents(m[0]) or 0) == abs(amount) for m in MONEY.finditer(printed))


def _same(a, b):
    texts = {squash(" ".join(r["cells"])) for r in a["rows"]}
    return bool(texts) and len(texts & {squash(" ".join(r["cells"])) for r in b["rows"]}) * 2 >= len(texts)


def _part_at(parsed, line):
    """Which account's part of the document a line stands in, when it covers several."""
    if not parsed.sections:
        return None
    return next((s["key"] for s in parsed.sections if s.get("lines") and s["lines"][0] <= line <= s["lines"][1]), parsed.sections[0]["key"])


def _balances(parsed, table, day, card, key):
    """Opening and closing balance from labelled rows, only when none were found elsewhere."""
    if any(b["account_key"] == key for b in parsed.balances):
        return
    from datetime import date, timedelta
    at = [n for n, c in enumerate(table["columns"]) if c["role"] in ("balance", "running")]
    when = [d for r in table["rows"] for c, t in zip(table["columns"], r["cells"]) if c["role"] == "date" and (d := day(t))]
    ends = {s: next((v for n in at if (v := figure(r["cells"][n])) is not None), None) for s in ("opening", "closing") for r in table["rows"] if r["state"] == s}
    if when and None not in (ends.get("opening"), ends.get("closing")):
        first = (date.fromisoformat(min(when)) - timedelta(days=1)).isoformat()
        parsed.balances += [{"as_of": d, "amount": a * (-1 if card else 1), "account_key": key} for d, a in ((first, ends["opening"]), (max(when), ends["closing"]))]


def _items(parsed, table):
    """Things bought, from a box on a receipt."""
    claim = next((c for c in parsed.claims if c.role == "receipt"), None)
    if not claim:
        return
    roles = [c["role"] for c in table["columns"]]
    lines = []
    for r in table["rows"]:
        price = next((v for n in reversed(range(len(roles))) if roles[n] in ("amount", "out") and (v := figure(r["cells"][n])) is not None), None)
        name = " ".join(t for t, role in zip(r["cells"], roles) if role == "description" and t).strip()
        if price is None or r["state"] != "row" or not name:
            continue
        many = next((structure.number(t) for t, role in zip(r["cells"], roles) if role == "quantity" and t), None)
        lines.append({"description": name[:200], "quantity": many, "amount": -price})
    if lines:
        taxes = [l for l in claim.lines if re.search(r"\btax\b", l["description"], re.I) and l["description"] not in {x["description"] for x in lines}]
        claim.lines = lines + taxes
        claim.extra["adds_up"] = sum(l["amount"] for l in claim.lines) == claim.amount
        parsed.note = " ".join(n for n in re.split(r"(?<=\.)\s+", parsed.note or "") if "add up" not in n) or None
        if not claim.extra["adds_up"]:
            parsed.note = " ".join(filter(None, [parsed.note, "The lines read don't add up to the total, so some may be misread."]))


def settle(parsed, drawn=0):
    """Say again whether a statement adds up, after its rows changed."""
    keep = [n for n in re.split(r"(?<=[.])\s+(?=[A-Z])", parsed.note or "") if not re.search(r"add up|closing balance|page to see|looks like a statement|You said this|draw a box|say what else|didn't say money|went the other way", n, re.I)]
    ends = {}
    for b in parsed.balances:
        ends.setdefault(b["account_key"], []).append(b["amount"])
    offs = [e[1] - e[0] - sum(c.amount for c in parsed.claims if c.account_key == k) for k, e in ends.items() if len(e) == 2]
    if offs:
        keep.append(("The rows add up to the closing balance." if len(offs) == 1 else "The rows add up for each.") if not any(offs) else
                    f"The rows miss the closing balance by {abs(sum(offs)) / 100:,.2f}, so something was misread or skipped." if len(offs) == 1 else f"The rows add up for {sum(not o for o in offs)} of {len(offs)}.")
    if unsure := sum(bool(c.extra.get("direction_guessed")) for c in parsed.claims):
        keep.append(f"{unsure} row(s) didn't say money in or out; treated as out. Check the sign.")
    if drawn:
        keep.append(f"{drawn} table{'' if drawn == 1 else 's'} read the way you marked {'it' if drawn == 1 else 'them'}.")
    parsed.note = " ".join(keep) or None
