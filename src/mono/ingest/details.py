"""What a statement says about an account, apart from its transactions: rates, totals for the year, fees, limits.

Each figure is kept with its name as printed, so the same line on next month's statement lines up
with this one. They are what the document says, never worked out.
"""
import re

from .base import MONEY, cents, parse_date
from .structure import PERCENT, _money

# Lines outside tables are only taken when their words say they are about the account.
ABOUT = re.compile(r"\b(ap[yr]|annual percentage|rate|yield|interest|dividends?|ytd|year[- ]to[- ]date|credit (limit|line)|available credit|"
                   r"minimum payment|payment due|average (daily )?balance|fees?)\b", re.I)
NOT = re.compile(r"\b(beginning|opening|previous|ending|closing|new) (statement )?balance\b", re.I)
TABLES = ("year", "fees", "earned", "rates")


def _value(text, order):
    text = text.strip()
    if m := PERCENT.search(text):
        return "percent", m[0].replace(" ", ""), None
    if m := MONEY.search(text):
        return "money", m[0].strip(), cents(m[0])
    if when := parse_date(text, order):
        return "date", when, None
    return None


def _name(*parts):
    return re.sub(r"\s+", " ", ", ".join(p.strip(" :") for p in parts if p and p.strip(" :"))).strip()


def extract(lines, tables, order="MDY"):
    """[{name, subject, kind, value, amount, line, page, table}] from numbered text lines and the tables in them."""
    out, inside = [], {n for t in tables for n in t["lines"]} | {t["header_line"] for t in tables if t["header_line"]}
    by_n = {l["n"]: l for page in lines for l in page}
    for t in tables:
        if t["kind"] not in TABLES:
            continue
        cols = t["columns"]
        subject_col = next((c for c in cols if c["role"] == "account"), None)
        for n in t["lines"]:
            cells = by_n[n]["cells"]
            values = [(c, _value(c[2], order)) for c in cells if _money(c[2]) or re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", c[2].strip())]
            label = " ".join(c[2] for c in cells if c not in [v[0] for v in values]).strip()
            for cell, v in values:
                if not v:
                    continue
                col = max(cols, key=lambda k: min(cell[1], k["x1"]) - max(cell[0], k["x0"]), default=None)
                head = col["name"] if col else ""
                subject = label if subject_col else ""
                name = _name(head) if subject_col or not label else _name(label, head)
                if name:
                    out.append({"name": name, "subject": subject, "kind": v[0], "value": v[1], "amount": v[2], "line": n, "page": by_n[n]["page"], "table": t["title"]})
    for page in lines:
        for l in page:
            if l["n"] in inside or not l["cells"] or len(l["cells"]) > 4 or NOT.search(l["text"]) or re.match(r"\s*\d{1,2}[/-]\d{1,2}", l["text"]):
                continue
            label = " ".join(c[2] for c in l["cells"] if not _money(c[2])).strip()
            values = [c for c in l["cells"] if _money(c[2])]
            if len(values) == 1 and ABOUT.search(label) and len(label) <= 70:
                kind, value, amount = _value(values[0][2], order)
                out.append({"name": _name(label), "subject": "", "kind": kind, "value": value, "amount": amount, "line": l["n"], "page": l["page"], "table": ""})
    seen, kept = set(), []
    for f in out:                                  # a figure printed twice is one figure
        key = (f["name"].lower(), f["subject"].lower(), f["value"])
        if key not in seen:
            seen.add(key)
            kept.append(f)
    return kept
