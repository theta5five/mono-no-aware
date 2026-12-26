"""Paycheck stubs, bills and tax forms. What they state is kept as figures; none of them moves money by itself.

The deposit is on the bank's statement and the payment of a bill too, so counting them here would count them twice.
"""
import re

from .base import MONEY, Parsed, cents, parse_date
from .structure import figure

GROSS = re.compile(r"\b(gross (pay|earnings|wages)|total gross|total earnings)\b", re.I)
NET = re.compile(r"\b(net (pay|check|wages|amount)|take[- ]home pay|total net)\b", re.I)
TAKEN = re.compile(r"\btotal (employee )?(taxes|deductions|withholdings?)\b|\btotal (taxes and deductions|taken off)\b", re.I)
TAX = re.compile(r"\b(federal|fed|fica|oasdi|medicare|social security|state|local|city|county|sdi|withholding|w/?h)\b", re.I)
OTHER = re.compile(r"\b401\s?\(?k|\b403\s?\(?b|\b(roth|retirement|pension|health|medical|dental|vision|life|insurance|hsa|fsa|union|garnish\w*|parking|deduction)\b", re.I)
EMPLOYER = re.compile(r"\b(employer|company) (paid|match|contribution)", re.I)
PAID_ON = re.compile(r"\b(pay(ment)?|check|advice|deposit) date\b", re.I)
ENDS = re.compile(r"\b(period end(ing|s)?|pay end|through)( date)?\b", re.I)
DUE = re.compile(r"\b(total )?(amount|balance|total) (now )?due\b|pay this amount|please pay", re.I)
DUE_ON = re.compile(r"\b(payment )?due (date|by|on)\b|\bpayment due\b", re.I)


def _figures(text):
    return [abs(cents(m[0])) for m in MONEY.finditer(text)]


def _under(lines, pattern):
    """The figures that go with a label: beside it, or under it when labels stand over figures. [(this period, year), label, line]"""
    for n, l in enumerate(lines):
        if not (m := pattern.search(l)) or len(l) > 240:
            continue
        beside = l[m.end():]
        after = [abs(cents(x[0])) for x in MONEY.finditer(beside)]
        if after:
            return after, m[0], n + 1
        for j in range(n + 1, min(n + 4, len(lines))):
            here = list(MONEY.finditer(lines[j]))
            if here:
                mid = (m.start() + m.end()) / 2
                return [abs(cents(min(here, key=lambda f: abs((f.start() + f.end()) / 2 - mid))[0]))], m[0], j + 1
            if lines[j].strip() and not re.search(r"[A-Za-z]", lines[j]):
                break
    return None


def _day(lines, patterns, order):
    for p in patterns:
        for n, l in enumerate(lines):
            if m := p.search(l):
                for where in (l[m.end():], *lines[n + 1:n + 2]):
                    for d in re.finditer(r"\d{1,4}[/-]\d{1,2}[/-]\d{2,4}|[A-Z][a-z]{2,8}\.? \d{1,2},? \d{4}", where):
                        if when := parse_date(d[0], order):
                            return when
    return None


def _detail(name, amount, line, table="", subject=""):
    return {"name": name, "subject": subject, "kind": "money", "value": f"{amount / 100:,.2f}", "amount": amount, "line": line, "page": 1, "table": table}


def _split(cells, columns):
    """(this period, year to date) on one row, by the columns' roles, else by place."""
    by = {}
    for t, c in zip(cells, columns):
        if (v := figure(t)) is not None:
            by.setdefault(c["role"], abs(v))
    now = by.get("period", by.get("amount", by.get("out", by.get("in"))))
    return now, by.get("year")


def read_paystub(text, tables, order="MDY", fallback_date=None):
    lines = text.splitlines()
    out = Parsed("paystub", text=text, occurred_at=_day(lines, (PAID_ON, ENDS), order) or fallback_date)
    gross, net = _under(lines, GROSS), _under(lines, NET)
    items, totals, inside = {}, [], set()
    for t in tables:                                        # rows of the tables first: their columns say which figure is which
        if t["kind"] == "ignore":
            inside |= {r["n"] for r in t["rows"]}
            continue
        for r in t["rows"]:
            now, year = _split(r["cells"], t["columns"])
            label = " ".join(x for x, c in zip(r["cells"], t["columns"]) if x and figure(x) is None and c["role"] in ("description", "account", None, "out", "check")).strip()
            if now is None or not label or not re.search(r"[A-Za-z]", label):
                continue
            inside.add(r["n"])
            kind = "taken" if t["kind"] == "deductions" else "earned" if t["kind"] == "earnings" else None
            _sort(label, now, year, r["n"], kind, items, totals)
    for n, l in enumerate(lines, start=1):
        found = _figures(l)
        if n in inside or not found or len(l) > 200:
            continue
        label = re.sub(r"\s+", " ", l[:MONEY.search(l).start()]).strip(" :.$")
        _sort(label, found[0] if len(found) < 3 else found[-2], found[-1] if len(found) > 1 else None, n, None, items, totals)
    for name, found in (("Gross pay", gross), ("Net pay", net)):
        if found:
            figures, said, line = found
            out.details.append(_detail(said[:1].upper() + said[1:], figures[0], line, "This period"))
            if len(figures) > 1:
                out.details.append(_detail(f"{said[:1].upper() + said[1:]}, year to date", figures[-1], line, "Year to date"))
    for (label, kind), (now, year, line) in items.items():
        table = "Earnings" if kind == "earned" else "Taken off"
        out.details.append(_detail(label, now, line, table))
        if year is not None:
            out.details.append(_detail(f"{label}, year to date", year, line, table))
    taken = [now for (_, k), (now, _, _) in items.items() if k == "taken"]
    if not gross and (earned := [now for (_, k), (now, _, _) in items.items() if k == "earned"]):
        gross = ([sum(earned)], "", 0)
    out.pay = {"gross": gross and gross[0][0], "net": net and net[0][0], "date": out.occurred_at}
    if gross and net:
        off = gross[0][0] - net[0][0]
        ways = [("the totals taken off", sum(totals))] + [("the total taken off", t) for t in totals] + [("everything taken off", sum(taken))]
        fit = next((says for says, v in ways if v == off), None)
        if fit:
            out.checks.append({"ok": True, "says": f"Gross pay of {gross[0][0] / 100:,.2f}, minus {fit} ({off / 100:,.2f}), is the net pay of {net[0][0] / 100:,.2f}"})
        else:
            near = min((v for _, v in ways if v), key=lambda v: abs(v - off), default=0)
            out.checks.append({"ok": False, "says": f"Gross minus net is {off / 100:,.2f}, but what was read as taken off comes to {near / 100:,.2f}"})
    else:
        out.checks.append({"ok": None, "says": "No " + " or ".join(n for n, f in (("gross pay", gross), ("net pay", net)) if not f) + " was found, so it can’t be checked"})
    out.note = "A paycheck stub adds no transaction of its own: the deposit on your bank’s statement is the money."
    return out


def _sort(label, now, year, line, kind, items, totals):
    label = re.sub(r"\s+", " ", label).strip(" :.$")[:80]
    if GROSS.search(label) or NET.search(label) or not label:
        return
    if TAKEN.search(label):
        if now and now not in totals:
            totals.append(now)
        return
    if re.match(r"(sub)?total\b", label, re.I) or EMPLOYER.search(label):
        return
    kind = kind or ("taken" if TAX.search(label) or OTHER.search(label) else None)
    if kind and re.search(r"[A-Za-z]", label):
        items.setdefault((label, kind), (now, year, line))


def read_bill(text, order="MDY", fallback_date=None):
    lines = text.splitlines()
    due, by = _under(lines, DUE), _day(lines, (DUE_ON,), order)
    first = _day(lines, (re.compile(r"\b(invoice|bill(ing)?|statement|issue) date\b|\bdate\b", re.I),), order)
    out = Parsed("bill", text=text, occurred_at=first or by or fallback_date)
    if due:
        out.details.append(_detail("Amount due", due[0][0], due[2]))
    if by:
        line = next((n for n, l in enumerate(lines, 1) if DUE_ON.search(l)), None)
        out.details.append({"name": "Due date", "subject": "", "kind": "date", "value": by, "amount": None, "line": line, "page": 1, "table": ""})
    out.checks.append({"ok": None, "says": f"It asks for {due[0][0] / 100:,.2f}" + (f" by {by}" if by else "") + ". Nothing on it proves that figure" if due else "No amount due was found"})
    out.pay = {"due": due and due[0][0], "date": by}
    out.note = "A bill adds no transaction of its own: the payment on your statement or receipt does."
    return out


def read_tax(text, order="MDY", fallback_date=None):
    form = re.search(r"\b(?:form\s+)?(w-?2|1099(?:-[a-z]+)?|1098(?:-[a-z])?|1040|5498|1095(?:-[a-z])?)\b", text, re.I)
    year = re.search(r"\b(20\d\d)\b", text)
    out = Parsed("tax", text=text, occurred_at=f"{year[1]}-12-31" if year else fallback_date)
    out.checks.append({"ok": None, "says": " ".join(filter(None, ["It looks like form", form[1].upper() if form else "(no number found)", f"for {year[1]}" if year else None])) + ". Its boxes aren’t read yet, only kept and searchable"})
    out.note = "A tax form adds no transactions."
    return out
