"""Tables on a page: where they stand, what they are called, what each column holds.

The same steps work on two kinds of input:
  - the text the readers use, where a position is a character in the line, and
  - words found on the page picture, where a position is a pixel.
A line is a list of cells: runs of words with a wide gap between them.

What a table is called comes from its title, the line just above it. What kind it is comes from
the title and the column names, by the words in KINDS. Both are shown to the user, and reading
rules can use them ("lines in a year-to-date table aren't transactions").

What a column holds comes from its heading, and from how its figures behave: a running balance is
the figure above it plus or minus the row's amount, whatever it is called. See judge(). Whatever the
user said about a column stays, and the rest is worked out around it.
"""
import re

from .base import MONEY, cents

DATEISH = re.compile(r"^\s*\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?\b|^\s*\d{4}-\d{2}-\d{2}\b|^\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2}\b|"
                     r"^\s*\d{1,2}[ -](?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b", re.I)
PERCENT = re.compile(r"\d+(?:\.\d+)?\s?%")

# What a column holds, by its name. Tried in this order.
ROLES = [
    ("running", "Running total", r"running total|cumulative"),
    ("year", "Year to date", r"\bytd\b|year[- ]?to[- ]?date|this year|\byear\b"),
    ("date", "Date", r"\bdate\b|^posted$|^post$|^eff(ective)?\.?$"),
    ("period", "This period", r"this (period|statement|cycle|month)|for this period|^current$|^period$"),
    ("quantity", "Quantity or hours", r"\bqty\b|\bquantity\b|\bhours\b|\bhrs\b"),
    ("unit", "Price each", r"unit (price|cost)|price each|^price$"),
    ("rate", "Rate", r"\brate\b|\bap[yr]\b|\byield\b|%"),
    ("balance", "Balance", r"balance"),
    ("principal", "Principal", r"\bprincipal\b"),
    ("interest", "Interest", r"interest (charges?|paid)|finance charges?"),
    ("out", "Money out", r"withdrawals?|debits?|charges?|subtractions|money out|paid out|payments?\b(?! (received|thank))|purchases"),
    ("in", "Money in", r"deposits?|credits?|additions|money in|paid in"),
    ("interest", "Interest", r"interest"),
    ("dividend", "Dividends", r"dividends?"),
    ("check", "Check number", r"\bcheck\b|\bchk\b|\bno\.?$|number|#|ref(erence)?\b"),
    ("account", "Account", r"account|\btype\b|suffix|\bshare\b|\bid\b"),
    ("description", "Description", r"description|details?|transactions?|payee|memo|merchant|particulars|activity|^item$|^name$"),
    ("amount", "Amount", r"amount|total|fees?\b|sum"),
]

ROLE_NAMES = {k: n for k, n, _ in ROLES} | {"fee": "Fee", "balance": "Running balance", "ignore": "Not used"}

# Kinds of table: (key, name, words in the title, words in the column names, roles it needs).
KINDS = [
    ("fees", "Fees", r"overdraft|returned item|\bnsf\b|fee summary|fees? (charged|summary)|total fees|item fees", None, None),
    ("earnings", "Earnings", r"^(hours (and|&) )?earnings$|gross (pay|wages|earnings)", r"^earnings\b", None),
    ("deductions", "Taxes and deductions", r"\bdeductions\b|\bwithholdings?\b|^(employee )?taxes$", r"^(deductions|taxes|withholdings?)\b", None),
    ("year", "Year to date", r"\bytd\b|year[- ]to[- ]date|for all accounts|tax (form|summary|information)|\b1099\b", r"\bytd\b|year[- ]to[- ]date", None),
    ("daily", "Daily balances", r"daily (ledger |ending |collected )?balance|balance summary", None, None),
    ("checks", "Checks", r"checks? (paid|cleared|written)|^checks$", None, None),
    ("earned", "Interest and dividends", r"dividend|interest (summary|earned|paid|charged)|apy|annual percentage yield|rate summary", None, None),
    ("rates", "Rates", r"\brates?\b", None, {"rate"}),
    ("summary", "Summary", r"summary|overview|at a glance|account (information|details)", None, None),
    ("transactions", "Transactions", r"transactions?|activity|history|deposits|withdrawals|purchases|payments|detail", None, {"date"}),
]
KIND_NAMES = {k: n for k, n, *_ in KINDS} | {"items": "Things bought", "table": "Other table", "ignore": "Left out"}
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


def _header(line, loose=False):
    """Names of columns. loose: rows with a date follow right below, so names that mean nothing here are fine."""
    cells = line["cells"]
    if len(cells) < 2 or any(_money(c[2]) or DATEISH.match(c[2]) for c in cells):
        return False
    if any(len(c[2]) > 34 or len(c[2].split()) > 4 or not re.search(r"[A-Za-z]{2}", c[2]) or re.search(r"\d{3}", c[2]) for c in cells):
        return False
    known = sum(role_of(c[2]) is not None for c in cells)
    return known >= 2 and (known * 2 >= len(cells) or loose) or loose and known >= 1 and len(cells) >= 3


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


def _heads(lines, k):
    return _header(lines[k]) or (k + 1 < len(lines) and len(lines[k + 1]["cells"]) > 2 and _dated(lines[k + 1]) and _header(lines[k], True))


def _starts_rows(lines, k):
    """Whether the lines after k are rows: two with figures before anything that ends a table."""
    seen, j = 0, k
    for _ in range(6):
        j = _next(lines, j)
        if j is None or _heads(lines, j):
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
    if "quantity" in roles and "date" not in roles and {"rate", "unit", "amount", "period"} & roles:
        return ("earnings", "it has hours and rates") if "rate" in roles else ("items", "it has quantities and prices")
    if "date" in roles and {"in", "out", "amount"} & roles:
        return "transactions", "its rows start with a date and end with an amount" if dated else "it has a date column and a column of amounts"
    if roles == {"date", "balance"} or roles == {"date", "balance", "description"} and not {"in", "out", "amount"} & roles:
        return "daily", "it has only dates and balances"
    if "rate" in roles and "date" not in roles:
        return "rates", "a column holds rates"
    if columns and "date" not in roles:
        return "summary", "it has figures but no dates"
    return "table", "nothing says what it is"


SPLIT_DATE = re.compile(r"^(post(ed|ing)?|trans(action)?|eff(ective)?|value|settle(ment)?|purchase)\.?$", re.I)


def stacked(upper, header):
    """A heading over two lines, such as "Post" above "Date": the lower line with the upper word joined to it, or None."""
    if 1 < len(upper["cells"]) < len(header["cells"]):       # several names go on, as "Interest" above "Charge"
        cells, joined = list(header["cells"]), set()
        for a, b, word in upper["cells"]:
            under = [n for n, c in enumerate(cells) if min(b, c[1]) > max(a, c[0])]
            if len(under) != 1 or under[0] in joined or len(word.split()) > 2 or re.search(r"\d", word) or not re.search(r"[A-Za-z]{2}", word):
                return None
            n = under[0]
            joined.add(n)
            cells[n] = (min(a, cells[n][0]), max(b, cells[n][1]), f"{word} {cells[n][2]}")
        return _over(upper, header, cells)
    if len(upper["cells"]) != 1 or not header["cells"]:
        return None
    (a, b, word), (x0, x1, name) = upper["cells"][0], header["cells"][0]
    if not SPLIT_DATE.match(word.strip()) or role_of(name) != "date" or min(b, x1) - max(a, x0) <= 0:
        return None
    return _over(upper, header, [(min(a, x0), max(b, x1), f"{word.strip()} {name}"), *header["cells"][1:]])


def _over(upper, header, cells):
    out = {**header, "cells": cells}
    if upper.get("box") and header.get("box"):
        u, h = upper["box"], header["box"]
        out["box"] = (min(u[0], h[0]), min(u[1], h[1]), max(u[2], h[2]), max(u[3], h[3]))
    return out


def _pulled_apart(header, body):
    """Cells of a heading, with two names that stand close together set apart when the rows hold figures and words side by side there."""
    out = []
    for cell in header["cells"]:
        if role_of(cell[2]) in ("interest", "principal"):
            out.append(cell)
            continue
        words = [u for u in units(header) if u[0] >= cell[0] - .01 and u[1] <= cell[1] + .01]
        cut = None
        for k in range(1, len(words)):
            left, right = role_of(" ".join(w[2] for w in words[:k])), role_of(" ".join(w[2] for w in words[k:]))
            if left and right and left != right and "description" in (left, right) and re.search(r"[A-Za-z]", words[k][2]):
                cut = (k, left == "description")
                break
        if cut:
            both = some = 0
            for line in body:
                under = [c for c in _loose(line) if min(c[1], cell[1]) > max(c[0], cell[0])]
                some += bool(under)
                kinds = [bool(MONEY.fullmatch(c[2].strip()) or DATEISH.fullmatch(c[2].strip())) for c in under]
                both += (kinds[:2] == [False, True] if cut[1] else kinds[:2] == [True, False])
            if both and both * 2 >= some:
                for part in (words[:cut[0]], words[cut[0]:]):
                    part = [w for w in part if re.search(r"\w", w[2].replace("_", ""))]
                    out.append((part[0][0], part[-1][1], " ".join(w[2] for w in part)))
                continue
        out.append(cell)
    return out


def _loose(line):
    """Cells of a line, with an amount set apart from the words close after or before it."""
    out = []
    for c in _tight(line):
        inside = [u for u in units(line) if u[0] >= c[0] - .01 and u[1] <= c[1] + .01]
        if len(inside) > 1 and MONEY.fullmatch(inside[0][2]):
            out += [inside[0], (inside[1][0], c[1], " ".join(u[2] for u in inside[1:]))]
        else:
            out.append(c)
    return out


def _columns(header, body):
    """Columns from the names in the header, widened to take in the figures below them."""
    cols = [{"name": c[2].strip(), "role": role_of(c[2]), "x0": c[0], "x1": c[1]} for c in _pulled_apart(header, body)] if header else []
    if not cols:                                   # no names: dates, words, then each column of figures
        ends, dates, texts, wrapped, close = [], [], [], [], []
        for line in body:
            ws = units(line)
            day = DATEISH.match(" ".join(w[2] for w in ws[:3]))
            k = len(day[0].split()) if day else 0
            if k:
                dates.append((ws[0][0], ws[k - 1][1]))
            cells = _tight(line)
            for n, c in enumerate(cells):
                if len(cells) > len(line["cells"]) and c not in line["cells"] and MONEY.fullmatch(c[2]):
                    close.append((c[0], c[1]))     # no column of its own on the page, so its place varies
                elif _money(c[2]) and (n or MONEY.fullmatch(c[2].strip())):
                    near = next((e for e in ends if abs(e[1] - c[1]) <= max(3, (c[1] - c[0]) * .6)), None)
                    if near:
                        near[0], near[1] = min(near[0], c[0]), max(near[1], c[1])
                    else:
                        ends.append([c[0], c[1]])
                elif not n and k:
                    texts += [(w[0], w[1]) for w in ws[k:] if w[1] <= c[1]]
                else:
                    (texts if k or not dates else wrapped).append((c[0], c[1]))
        if close:
            ends.append([min(c[0] for c in close), max(c[1] for c in close)])
        if not ends:
            return []
        if len(dates) * 2 < len(body):
            texts, dates = texts + wrapped + dates, []
        cols = [{"name": "", "role": "date", "x0": min(d[0] for d in dates), "x1": max(d[1] for d in dates)}] if dates else []
        if texts:
            left = min(t[0] for t in texts)
            stop = min((e[0] for e in ends if e[0] > left), default=None)      # a long line may run on over the figures' columns
            cols.append({"name": "", "role": "description", "x0": left, "x1": max(t[1] for t in texts) if stop is None else min(stop, max(t[1] for t in texts))})
        cols += [{"name": "", "role": "amount", "x0": a, "x1": b} for a, b in sorted(ends)]
        return _apart(cols)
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
    return _apart(cols)


def _tight(line):
    """Cells of a line, with an amount set apart from words it stands close to."""
    out = []
    for c in line["cells"]:
        inside = [u for u in units(line) if u[0] >= c[0] - .01 and u[1] <= c[1] + .01]
        if len(inside) > 1 and MONEY.fullmatch(inside[-1][2]) and re.search(r"[A-Za-z]{2}", c[2]):
            out += [(c[0], inside[-2][1], " ".join(u[2] for u in inside[:-1])), inside[-1]]
        else:
            out.append(c)
    return out


def _apart(cols):
    for a, b in zip(cols, cols[1:]):               # neighbours share the space between them
        if a["x1"] > b["x0"]:
            a["x1"] = b["x0"] = (a["x1"] + b["x0"]) / 2
    return cols


# What stands in each column

def units(line):
    """The words of a line with their places: [(x0, x1, text)]."""
    return line.get("words") or [(m.start(), m.end(), m[0]) for m in re.finditer(r"\S+", line["text"])]


def place_cells(line, columns, strict=False):
    """The text each column has on this line. strict: words outside every column are left out, as when the user drew them."""
    out = [[] for _ in columns]
    gap = lambda x, c: 0 if c["x0"] <= x <= c["x1"] else min(abs(x - c["x0"]), abs(x - c["x1"]))
    if strict:
        for x0, x1, text in units(line):
            n = next((n for n, c in enumerate(columns) if c["x0"] <= (x0 + x1) / 2 <= c["x1"]), None)
            if n is not None:
                out[n].append(text)
        return [" ".join(t) for t in out]
    for x0, x1, text in line["cells"] if columns else ():
        whole = MONEY.fullmatch(text.strip()) or not (_money(text) or DATEISH.match(text)) or len(text.split()) == 1
        parts = [(x0, x1, text)] if whole else [u for u in units(line) if u[0] >= x0 - .01 and u[1] <= x1 + .01]
        for a, b, t in parts:
            shared = [min(b, c["x1"]) - max(a, c["x0"]) for c in columns]
            n = shared.index(max(shared)) if max(shared) > 0 else min(range(len(columns)), key=lambda n: gap((a + b) / 2, columns[n]))
            out[n].append(t)
    return [" ".join(t) for t in out]


SIDE = re.compile(r"\s*\b(CR|DR)\b\s*$", re.I)
OPENS = re.compile(r"\b(beginning|opening|previous|starting|prior) (statement )?balance|balance (brought )?forward|balance last statement", re.I)
CLOSES = re.compile(r"\b(ending|closing|new|current) (statement )?balance|balance this statement|daily (ending |ledger |account )?balance", re.I)
SUM = re.compile(r"^\W*(sub-?\s?|grand )?totals?\b", re.I)
GOES_IN = re.compile(r"\b(deposits?|credits?|additions|money in|paid in)\b", re.I)
GOES_OUT = re.compile(r"\b(withdrawals?|debits?|subtractions|purchases|money out|paid out|checks? paid)\b", re.I)
OWED = re.compile(r"minimum payment|payment due date|credit access line", re.I)
MOVES = ("amount", "in", "out")
RUNS = ("balance", "running")


def figure(text):
    """Cents, when a cell holds an amount and nothing else."""
    bare = SIDE.sub("", text or "").strip()
    return cents(bare) if bare and MONEY.fullmatch(bare) else None


def number(text):
    """Any plain number in a cell, such as hours or a quantity."""
    m = re.fullmatch(r"[$]?\s*(\d[\d,]*(?:\.\d+)?)", (text or "").strip())
    return float(m[1].replace(",", "")) if m else None


def row_state(cells):
    """row, opening, closing, total or words: what a line of a table is."""
    words = " ".join(t for t in cells if t and figure(t) is None and not DATEISH.match(t))
    if not any(figure(t) is not None or number(t) is not None or PERCENT.search(t) for t in cells):
        return "words"
    return "opening" if OPENS.search(words) else "closing" if CLOSES.search(words) else "total" if SUM.search(words) else "row"


def _follow(rows, b, moves):
    """Does column b run on from row to row by what the other columns say? Tried down the page and up it.

    Gives {hits, tests, misses, signs}: signs[k] are the ways b moved when column k had a figure.
    """
    best = None
    for order in (rows, rows[::-1]):                        # oldest first, or newest first
        before, waiting, hits, misses, signs = None, [], 0, [], {k: [] for k in moves}
        for r in order:
            here = figure(r["cells"][b])
            if r["state"] == "row":
                waiting += [(r["n"], k, abs(v)) for k in moves if (v := figure(r["cells"][k]))]
            if here is None:                                # some banks print the balance once a day
                continue
            if before is not None and waiting and len(waiting) <= 8:
                fits = [pick for pick in range(1 << len(waiting)) if sum(v * (1 if pick >> n & 1 else -1) for n, (_, _, v) in enumerate(waiting)) == here - before]
                if fits:
                    hits += 1
                else:
                    misses.append(r["n"])
                if len(fits) == 1:
                    for n, (_, k, _) in enumerate(waiting):
                        signs[k].append(1 if fits[0] >> n & 1 else -1)
            elif before is not None and not waiting and here != before and r["state"] == "row":
                misses.append(r["n"])
            before, waiting = here, []
        found = {"hits": hits, "tests": hits + len(misses), "misses": misses, "signs": signs, "up": order is not rows}
        if best is None or found["hits"] > best["hits"]:
            best = found
    return best


def _by_content(values):
    """(role, why) from what the cells of a column look like."""
    n = len(values)
    share = lambda test: sum(bool(test(v)) for v in values) / n if n else 0
    if not n:
        return None, "it has no print in it"
    if share(lambda v: (m := DATEISH.match(v)) and len(v) - len(m[0]) < 6) >= .6:
        return "date", "it holds dates"
    if share(lambda v: PERCENT.fullmatch(v.strip())) >= .6:
        return "rate", "it holds percentages"
    if share(lambda v: figure(v) is not None) >= .6:
        return "amount", "it holds amounts"
    if share(lambda v: re.fullmatch(r"#?\d{3,8}[*^]?", v.strip())) >= .6:
        return "check", "it holds numbers without cents"
    if share(lambda v: re.search(r"[A-Za-z]{2}", v)) >= .5:
        return "description", "it holds words"
    return None, "its contents don’t say"


def _between(rows):
    """The rows without what follows the closing balance, such as notes and rates that happen to stand below the table."""
    out, over = [], False
    for r in rows:
        over = over and r["state"] != "opening"
        if not over:
            out.append(r)
        over = over or (r["state"] == "closing" and any(x["state"] == "row" for x in out))
    return out


def judge(columns, rows, owed=False, stated=None, title=""):
    """Say what each column holds and why, in place. Columns with `fixed` were settled by the user and only inform the rest.

    The heading comes first, unless the contents contradict it. Then the figures are tried against each other.
    owed: the balance is money owed, so it goes up when money goes out. stated: totals a summary gives for in and out.
    """
    said = {n for n, c in enumerate(columns) if c.get("fixed")}
    rows = _between(rows)
    values = [[r["cells"][n] for r in rows if r["cells"][n]] for n in range(len(columns))]
    for n, c in enumerate(columns):
        if n in said:
            continue
        looks, seems = _by_content([r["cells"][n] for r in rows if r["cells"][n] and r["state"] == "row"] or values[n])
        named = role_of(c["name"]) if c["name"] else None
        clash = looks and named and len(values[n]) > 1 and ((named in (*MOVES, *RUNS, "unit") and looks in ("date", "description")) or (named == "description" and looks in ("amount", "date")) or (named == "date" and looks in ("amount", "description")))
        if named and not clash:
            c.update(role=named, by="heading", why=f"it is headed “{c['name']}”")
        elif looks:
            c.update(role=looks, by="contents", why=seems + (f", although it is headed “{c['name']}”" if clash else ""))
        else:
            c.update(role=c["role"] if not c["name"] and values[n] else None, by="contents", why=seems)
    loan = [n for n in range(len(columns)) if columns[n]["role"] == "principal"]
    for n, c in enumerate(columns):
        if loan and n not in said and c["role"] == "amount" and re.search(r"\bfees?\b", c["name"], re.I):
            c["role"] = "fee"
    money = [n for n in range(len(columns)) if columns[n]["role"] in (*MOVES, *RUNS, "principal") and any(figure(v) is not None for v in values[n])]
    counted = [r for r in rows if r["state"] != "total"]
    told = next((n for n in money if n in said and columns[n]["role"] in RUNS), None)
    tries = {}
    for b in [told] if told is not None else [n for n in money if n not in said]:
        moves = [n for n in money if n != b and not (n in said and columns[n]["role"] not in MOVES) and (columns[n]["role"] in MOVES or not columns[n]["name"])]
        if loan:                                            # what is owed moves by the principal, not by the whole payment
            moves = [n for n in loan if n != b]
        if moves:
            tries[b] = _follow(counted, b, moves)
    named = next((b for b in tries if columns[b]["role"] in RUNS), None)
    proven = [b for b, t in tries.items() if t["hits"] >= 2 and t["hits"] >= t["tests"] * .6]
    b = max(proven, key=lambda n: (tries[n]["hits"], n == named, n), default=None)
    if b is None and named is None and len(tries) == 2:       # one step only: weak, so only for the last column
        b = next((n for n, t in tries.items() if n == max(tries) and t["hits"] == t["tests"] == 1 and not columns[n]["name"]), None)
    run = None
    if b is not None or named is not None:
        at = b if b is not None else named
        run = {"column": at, "owed": owed, **tries[at]}
        if b is not None and b not in said:
            c = columns[b]
            first = next((r for r in counted if figure(r["cells"][b]) is not None), None)
            starts = first and first["state"] == "row" and any(figure(first["cells"][k]) and abs(figure(first["cells"][k])) == figure(first["cells"][b]) for k in run["signs"])
            follows = f"each figure is the {'next' if run['up'] else 'last'} one plus or minus the row’s amount ({run['hits']} of {run['tests']})"
            if c["role"] not in RUNS:
                c.update(role="running" if starts else "balance", by="numbers", why=follows + (f", although it is headed “{c['name']}”" if c["name"] else ""))
            else:
                c["why"] += f", and {follows}"
        if named is not None and b not in (None, named) and named not in said:
            columns[named].update(role="amount", by="numbers", why="another column behaves like the balance")
        for k, ways in run["signs"].items():
            c = columns[k]
            if k in said or not ways or run["hits"] < run["tests"] * .6:
                continue
            way = {1: "in", -1: "out"}.get(ways[0] * (-1 if owed else 1)) if len(set(ways)) == 1 and len([n for n in run["signs"] if run["signs"][n]]) > 1 else None
            if way and c["role"] == "amount":
                c.update(role=way, by="numbers", why=f"the balance goes {'up' if ways[0] > 0 else 'down'} by these figures ({len(ways)} of {len(ways)})")
            elif c["role"] in ("in", "out") and way == c["role"]:
                c["why"] += f", and the balance goes {'up' if ways[0] > 0 else 'down'} by these figures"
    for n, c in enumerate(columns):                          # a summary elsewhere gives the total of what came in or went out
        if n in said or c["role"] != "amount" or not stated:
            continue
        total = sum(abs(figure(r["cells"][n]) or 0) for r in rows if r["state"] == "row")
        way = [w for w in ("in", "out") if total and total in stated[w]]
        if len(way) == 1:
            c.update(role=way[0], by="numbers", why=f"it adds up to {total / 100:,.2f}, the total stated for money {way[0]}")
    _multiply(columns, rows, said)
    return run


def _multiply(columns, rows, said):
    """Quantity times price is the amount: three columns that do this say what each other are."""
    held = [n for n in range(len(columns)) if columns[n]["role"] in ("quantity", "unit", "rate", "amount", "period", "check", None)]
    if any(columns[n]["role"] in RUNS for n in range(len(columns))) or not 3 <= len(held) <= 7:
        return
    for a in held:
        for b in held:
            for c in held:
                if not a < b < c:
                    continue
                three = [(number(r["cells"][a]), number(r["cells"][b]), number(r["cells"][c])) for r in rows if r["state"] == "row"]
                three = [t for t in three if None not in t and t[2]]
                if len(three) < 2 or len({t[2] for t in three}) < 2 or any(abs(x * y - z) > .011 for x, y, z in three) or all(1 in t[:2] for t in three):
                    continue
                for n, role in ((a, "quantity"), (b, "unit"), (c, "amount")):
                    if n not in said and columns[n]["role"] in ("amount", "check", None):
                        columns[n].update(role=role, by="numbers", why="quantity times price gives the amount on every row")
                return


def checks_of(columns, rows, run):
    """What can be proven about a table: [{ok, says, lines}]. lines are the rows it goes wrong at."""
    out = []
    if run and run["tests"]:
        ok = run["hits"] == run["tests"]
        out.append({"ok": ok, "says": f"The {ROLE_NAMES[columns[run['column']]['role']].lower() if columns[run['column']]['role'] in RUNS else 'balance'} follows from row to row" + (f" ({run['tests']} of {run['tests']})" if ok else f" in only {run['hits']} of {run['tests']} rows"), "lines": run["misses"]})
        for k, ways in run["signs"].items():
            goes = {"in": 1, "out": -1}.get(columns[k]["role"], 0) * (-1 if run["owed"] else 1)
            if goes and len(ways) > 1 and sum(w == goes for w in ways) * 2 < len(ways):
                out.append({"ok": False, "says": f"The balance goes {'down' if goes > 0 else 'up'} by the figures in “{columns[k]['name'] or ROLE_NAMES[columns[k]['role']]}”, so they look like money {'out' if columns[k]['role'] == 'in' else 'in'}", "lines": []})
    for n, c in enumerate(columns):
        if c["role"] not in (*MOVES, "period", "year", "interest", "dividend"):
            continue
        total = 0
        some = 0
        for r in rows:
            v = figure(r["cells"][n])
            if v is None:
                continue
            if r["state"] == "row":
                total, some = total + v, some + 1
            elif r["state"] == "total" and some > 1:
                ok = abs(total) == abs(v)
                out.append({"ok": ok, "says": f"{c['name'] or ROLE_NAMES[c['role']]} adds up to the printed total of {abs(v) / 100:,.2f}" if ok else f"{c['name'] or ROLE_NAMES[c['role']]} adds up to {abs(total) / 100:,.2f}, but {abs(v) / 100:,.2f} is printed", "lines": [] if ok else [r["n"]]})
                break
    return out


def build(title, headers, body, columns=None, owed=False, stated=None, taught=None, kind=None):
    """A table from its lines. `columns` are places the user drew; `kind` what the user said it is.

    taught: {names of columns: {kind, roles, page}} from tables the user corrected elsewhere in this document.
    """
    strict = columns is not None
    if strict:
        columns = [{"name": "", "role": None, "fixed": False, **c} for c in columns]
        for c, parts in zip(columns, zip(*[place_cells(h, columns, True) for h in headers]) if headers else [()] * len(columns)):
            c["name"] = " ".join(p for p in parts if p).strip()
    else:
        columns = _columns(headers[-1] if headers else None, body)
    by, where = "you" if strict or kind else "app", None
    known = (taught or {}).get(tuple(c["name"].lower() for c in columns)) if not strict else None
    if known:
        by, where = "same", known["page"]
        kind = kind or known["kind"]
        for c, role in zip(columns, known["roles"]):
            if role:
                c.update(role=role, fixed=True, by="same", why=f"you said so for the same columns on page {where}")
    for c in columns:
        if c.get("fixed") and "why" not in c:
            c.update(by="you", why="you said so")
    rows = []
    for l in body:
        cells = place_cells(l, columns, strict)
        rows.append({"n": l["n"], "cells": cells, "state": row_state(cells)})
    name = " ".join(c[2] for c in title["cells"]).strip().rstrip(":") if title else ""
    run = judge(columns, rows, owed, stated, name)
    figures = [l for l in body if _money(" ".join(c[2] for c in l["cells"]))]
    dated = sum(bool(DATEISH.match(" ".join(c[2] for c in l["cells"]))) for l in body) * 2 >= max(1, len(figures))
    if kind:
        why = "you said so" if by == "you" else f"you said so for the same columns on page {where}"
    else:
        kind, why = kind_of(name, columns, dated)
    top = title or (headers[0] if headers else body[0])
    return {"title": name, "title_line": title and title["n"], "header_line": headers[-1]["n"] if headers else None, "first": top["n"], "last": body[-1]["n"] if body else top["n"],
            "columns": columns, "kind": kind, "kind_name": KIND_NAMES[kind], "why": why, "by": by, "lines": [l["n"] for l in body], "rows": rows, "checks": checks_of(columns, rows, run),
            "boxes": [l["box"] for l in ([title] if title else []) + list(headers) + body if l.get("box")]}


def _dated(line):
    return bool(line["cells"]) and bool(DATEISH.match(line["cells"][0][2])) and len(line["cells"]) > 1 and (bool(MONEY.search(line["cells"][-1][2])) or any(MONEY.fullmatch(c[2].strip()) for c in line["cells"][1:]))


def _run_of_dates(lines, k):
    """Three rows in a row that start with a date and hold an amount: a table nobody gave a heading."""
    for _ in range(3):
        if k is None or not _dated(lines[k]):
            return False
        k = _next(lines, k)
    return True


def analyse(lines, owed=False, stated=None, taught=None):
    """Tables in a list of lines, top to bottom. A line: {"n", "cells": [(x0, x1, text)], "box"}.

    Each table: {title, title_line, header_line, first, last, columns, kind, kind_name, why, lines, rows, checks}.
    `lines` are the n of every line in its body.
    """
    out, k = [], 0
    while k < len(lines):
        line = lines[k]
        header = title = None
        if _heads(lines, k):
            header = line
            back = k - 1
            while back >= 0 and not lines[back]["cells"] and k - back <= 3:
                back -= 1
            above = stacked(lines[back], header) if back >= 0 and len(lines[back]["cells"]) > 1 else None
            if above:
                header = above
            elif back >= 0 and _title(lines[back]) and not any(t["last"] == lines[back]["n"] for t in out):
                title = lines[back]
                if joined := stacked(title, header):
                    header, title = joined, None
        elif _title(line) and _starts_rows(lines, k):
            title = line
        elif not _run_of_dates(lines, k):
            k += 1
            continue
        body, j, blank = [], k if header or title else k - 1, 0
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
            if _heads(lines, j) or (_title(l) and l["cells"][0][0] <= left + max(1, (l["cells"][0][1] - l["cells"][0][0]) / max(1, len(l["cells"][0][2])) * 1.5) and (_starts_rows(lines, j) or (_next(lines, j) is not None and _heads(lines, _next(lines, j))))):
                break
            if header and body and _run_of_dates(lines, j) and not any(role_of(c[2]) == "date" for c in header["cells"]) and not any(DATEISH.match(b["cells"][0][2]) for b in body if b["cells"]):
                break                              # rows with dates under a heading without one: another table
            if not header and DATEISH.match(l["cells"][0][2]) and len(plain := [b for b in body if _data(b)]) >= 2 and not any(DATEISH.match(b["cells"][0][2]) for b in plain):
                break                              # balances under a title, then the transactions
            if blank and not _data(l) and not (body and len(l["cells"]) == 1 and body[-1]["cells"] and not blank > 1):
                break
            blank = 0
            body.append(l)
        while body and not _data(body[-1]):        # trailing words belong to what comes next
            body.pop()
        if not any(_data(l) for l in body):
            k += 1
            continue
        out.append(build(title, [header] if header else [], body, owed=owed, stated=stated, taught=taught))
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


def facts(lines):
    """What the whole document says that helps to read its tables: is the balance owed, and the totals stated for in and out."""
    stated = {"in": set(), "out": set()}
    for l in lines:
        text = l.get("text", "")
        found = [cents(m[0]) for m in MONEY.finditer(text)]
        if len(found) != 1 or not found[0] or DATEISH.match(text) or len(l["cells"]) > 4 or re.search(r"\bbalance\b", text, re.I):
            continue
        way = [w for w, p in (("in", GOES_IN), ("out", GOES_OUT)) if p.search(text)]
        if len(way) == 1:
            stated[way[0]].add(abs(found[0]))
    return any(OWED.search(l.get("text", "")) for l in lines), stated


def in_text(pages):
    """Tables of every page, and {line number: table} for the lines in their bodies."""
    tables, where, every = [], {}, text_lines(pages)
    owed, stated = facts([l for page in every for l in page])
    for p, lines in enumerate(every, start=1):
        for t in analyse(lines, owed, stated):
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
                    "text": " ".join(c[2] for c in cells), "words": [(w[0], w[2], w[4]) for w in ws]})
        last = bottom
    return out
