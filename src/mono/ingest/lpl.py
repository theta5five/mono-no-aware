"""LPL Financial: the printed statement, for one account or several.

At the end of a quarter the rows cover the whole quarter, otherwise the month. What it states is checked against the rows:
the value of each account, what it holds, and every total of its activity.
"""
import hashlib
import re
from datetime import date, timedelta

from .base import MONTHS, Parsed, cents

BANK = "LPL"
FIGURE = r"\(?-?\$[\d,]+\.\d{2}(?!\d)\)?"
SPAN = r"(\d\d)/(\d\d) ?- ?(\d\d)/(\d\d)"
STARTS = re.compile(rf"\((\d{{4}})-(\d{{4}})\)\s+{SPAN}\s+{SPAN}")
DAY = re.compile(rf"\b({'|'.join(MONTHS)})[a-z]* (\d{{1,2}}), ?(\d{{4}})", re.I)
KINDS = {"Equities and Options": "Stocks", "Mutual Funds, Publicly Traded Funds": "Funds", "Fixed Income": "Bonds", "Alternative Investments": "Other", "Other Holdings": "Other"}
PARTS = r"Securities Activity|Income and Distributions|(?:Cash )?Inflows and Outflows|Credits, Fees|Fees and Expenses|Other Activity|Cash Sweep Activity"
# what the summary calls a total, and the rows that make it up
TOTALS = {"Securities Sold or Redeemed": "sell", "Cash Inflows": "deposit", "Dividends": "dividend", "Interest": "interest", "Capital Gains and Other Distributions": "gains",
          "Securities Purchased": "buy", "Cash Outflows": "withdrawal", "Reinvestments": "reinvest", "Fees/Expenses": "fee"}
dollars = lambda c: f"{c / 100:,.2f}"


def is_statement(text):
    return "LPL Financial" in text and bool(re.search(r"Account Statement", text) and re.search(r"Total Ending Value", text) and STARTS.search(text))


def money(text):
    return cents(text.replace("$", ""))


def read_statement(text):
    lines = text.splitlines()
    out, parts = Parsed("statement", text=text, institution=BANK), []
    firsts = [n for n, l in enumerate(lines) if re.search(r"Page 1 of \d+", l)]
    marks = [(n, m) for n, l in enumerate(lines) if (m := STARTS.search(l))]
    begin = [max((f for f in firsts if f <= n), default=0) for n, _ in marks]
    for k, (n, m) in enumerate(marks):
        stop = begin[k + 1] if k + 1 < len(marks) else len(lines)
        parts.append(_account(out, lines[begin[k]:stop], begin[k], m))
    if len(parts) == 1:
        out.accounts[parts[0]["ref"]] = parts[0]
        for f in out.trades + out.holdings:
            f["section"] = None
    else:
        out.sections = [{"key": a["ref"], "label": a["name"], "type": "investment", "last4": a["last4"], "lines": a["lines"]} for a in parts]
    out.occurred_at = max((b["as_of"] for b in out.balances), default=None)
    if not out.balances:
        out.status, out.note = "unread", "It looks like an LPL statement, but its values weren't found."
    return out


def _account(out, lines, offset, mark):
    number, last4 = mark[1] + mark[2], mark[2]
    key = hashlib.sha256(f"LPL.COM|{number}".encode()).hexdigest()[:24]           # the same as in LPL's Quicken files
    ira = next((m[0] for l in lines[:40] if (m := re.search(r"\b(?:ROTH|SEP|SIMPLE|ROLLOVER|TRADITIONAL|INHERITED)? ?IRA\b", l))), None)
    name = f"LPL {ira.strip().title().replace('Ira', 'IRA').replace('Sep ', 'SEP ') + ' ' if ira else ''}{last4}"
    about = {"name": name, "type": "investment", "ref": key, "currency": "USD", "last4": last4, "access": "locked" if ira else "invested", "lines": (offset + 1, offset + len(lines))}
    dates = [date(int(d[3]), MONTHS.index(d[1][:3].lower()) + 1, int(d[2])) for l in lines[:60] for d in DAY.finditer(l)]
    end = max(dates, default=None)
    if not end or (end.month, end.day) != (int(mark[5]), int(mark[6])):
        return about
    month, quarter = date(end.year, int(mark[3]), int(mark[4])), date(end.year, int(mark[7]), int(mark[8]))
    whole = end.month % 3 == 0                                                      # then the rows are of the quarter
    start = quarter if whole else month
    row = lambda words: next((f for l in lines[:80] if (m := re.search(rf"{words}\s+(.*)", l)) and (f := [money(x) for x in re.findall(FIGURE, m[1])])), [])
    opening, closing = row("Starting Value"), row("Total Ending Value")
    check = lambda ok, yes, no: out.checks.append({"ok": ok, "says": f"{name}: {yes if ok else no}"})
    if closing:
        for day, amount in {(month - timedelta(days=1)): opening[:1], (start - timedelta(days=1)): opening[int(whole):int(whole) + 1]}.items():
            if amount:
                out.balances.append({"as_of": day.isoformat(), "amount": amount[0], "account_key": key})
        out.balances.append({"as_of": end.isoformat(), "amount": closing[0], "account_key": key})
        if opening:
            off = closing[0] - opening[0] - sum((row(w) or [0])[0] for w in ("Inflows", "Outflows", "Change in Market Value"))
            check(not off, "what came in, went out and changed in value leads to the closing value", f"what came in, went out and changed in value misses the closing value by {dollars(abs(off))}")
    held = _holdings(lines, offset, end.isoformat())
    out.holdings += [{**h, "section": key} for h in held]
    if closing:
        found = sum(h["value"] for h in held)
        check(found == closing[0], f"the {len(held)} holdings make up the closing value", f"the holdings found come to {dollars(found)}, but the closing value is {dollars(closing[0])}")
    did = _activity(lines, offset, start, end)
    out.trades += [{k: v for k, v in t.items() if k != "of"} | {"section": key} for t in did]
    missed, stated = [], 0
    for words, of in TOTALS.items():
        found = next((f for l in lines if (m := re.match(rf"\s*{re.escape(words)}\d?\s+(\(?-?\$.*)", l)) and len(f := [money(x) for x in re.findall(FIGURE, m[1])]) >= 2), None)
        if found:
            stated += 1
            if (listed := sum(t["amount"] or 0 for t in did if t["of"] == of)) != found[int(whole)]:
                missed.append(f"{words.lower()} come to {dollars(listed)}, not {dollars(found[int(whole)])}")
    if stated:
        check(not missed, f"what happened adds up to each of its {stated} totals", "; ".join(missed))
    return about


def _name(text):
    """Without the mark for how dividends are paid, which can stick to the last word or be misread."""
    text = re.sub(r"\bCL ?([A-C])\W?[a-z¢®©]{0,2}$", r"CL \1", re.sub(r"\s+[RC]$", "", re.sub(r"[;\s]+$", "", text)))
    return re.sub(r"(?:\s+|(?<=INC)|(?<=ETF)|(?<=CL [A-C]))[RCcg¢®©,.]$", "", re.sub(r"\s+", " ", text).strip()).strip(" ,")


def _holdings(lines, offset, day):
    out, kind, inside, priced = [], None, False, None
    for n, l in enumerate(lines):
        s = re.sub(r"\s+", " ", l).strip()
        if re.match(r"Total Account Holdings", s):
            break
        if m := re.match(r"Total Cash and Cash Equivalents (.*)", s):
            figures = re.findall(FIGURE, m[1])
            if figures and money(figures[-1]):
                out.append({"as_of": day, "symbol": "CASH", "name": "Insured cash account", "kind": "Cash", "quantity": None, "price": None, "value": money(figures[-1]), "cost": money(figures[-1]), "line": offset + n + 1})
            inside = True
            continue
        if head := next((k for h, k in KINDS.items() if s.startswith(h) and "$" not in s), None):
            kind, inside, costs = head, True, False
        if not inside or not kind:
            continue
        costs = costs or "Cost Basis" in s
        if m := re.match(r"([A-Z][A-Z.]{0,5}) (.+?) ([\d,]+\.\d{3,4}) (\$[\d,]+\.\d{2})(?!\d) ?(.*)$", s):
            more = re.findall(FIGURE, m[5])
            priced = {"as_of": day, "symbol": m[1], "name": m[2], "kind": kind, "quantity": re.sub(r"\.?0+$", "", m[3].replace(",", "")), "price": None, "value": money(m[4]),
                      "cost": money(more[0]) if costs and more else None, "line": offset + n + 1}
            out.append(priced)
        elif priced and priced["price"] is None and (m := re.match(r"(.*?)\$([\d,]+\.\d{4})\b", s)):
            rest = re.sub(r"Avg unit cost:?.*", "", m[1]).strip()
            priced["price"], priced["name"] = re.sub(r"\.?0+$", "", m[2].replace(",", "")), f"{priced['name']} {rest}".strip()
    for h in out:
        h["name"] = _name(h["name"])
    return out


def _activity(lines, offset, start, end):
    out, part, last, turned = [], None, None, False
    for n, l in enumerate(lines):
        s = l.strip()
        if m := re.match(rf"({PARTS})", s):
            if "$" not in s:
                part, last = m[1], None
                continue
        if re.match(r"Messages|Account Statement|Activity Details|Date\b", s):
            last = None
            if s.startswith("Messages"):
                break
            if s.startswith("Date"):                                    # until mid 2024 the kind of row stood before its description
                turned = "ransaction" in s and "Description" in s and s.index("ransaction") < s.index("Description")
            continue
        if not part or part.startswith("Cash Sweep"):
            continue
        m = re.match(rf"(\d\d)/(\d\d)(?:/\d{{4}})?\s+(.*?)\s*({FIGURE})$", s)
        if m:
            try:
                day = date(end.year, int(m[1]), int(m[2]))
            except ValueError:
                continue
            columns = re.split(r"\s{2,}", m[3])
            if turned:
                columns = [*columns[1:], columns[0]]
            if columns[-1].startswith("Sweep"):
                last = None
                continue
            last = {"day": day.isoformat(), "part": part, "said": columns[0] if len(columns) == 1 else " ".join(columns[:-1]), "action": columns[-1] if len(columns) > 1 else "", "amount": money(m[4]), "line": offset + n + 1}
            out.append(last)
        elif last and s and "$" not in s and len(s) < 90 and n - (last["line"] - offset - 1) <= 2:
            last["said"] += " " + re.sub(r"\s+", " ", s)
        else:
            last = None
    return [_meant(t) for t in out]


def _meant(t):
    words, amount = f"{t['action']} {t['said']}", t["amount"]
    low, part = t["action"].lower(), t["part"]
    if re.search(r"return of (capital|principal)", low):                  # LPL lists it with fees, and counts it with gains
        part = "Income and Distributions"
    quantity = price = None
    if m := re.search(r"(?:Bought|Sold)\s+([\d,]+\.\d+) at \$([\d,]+\.\d+)|Quantity\s+([\d,]+\.\d+)", words):
        quantity, price = (m[1] or m[3]).replace(",", ""), m[2] and m[2].replace(",", "")
    if part == "Securities Activity":
        means = "buy" if re.search(r"bought|purchase", words, re.I) else "sell" if re.search(r"sold|redeem|sell", words, re.I) else "moved"
        of = means
    elif part.startswith("Income"):
        if "reinvest" in low or "reinvest" in words.lower() and amount < 0:
            means, of = "buy", "reinvest"
        else:
            means, of = "income", "interest" if re.search(r"\binterest\b|\bint\b", words, re.I) else "gains" if re.search(r"gain|return of (capital|principal)|distribution", low) else "dividend"
    elif "Inflows" in part:
        means = of = "deposit" if amount > 0 else "withdrawal"
    elif "Fees" in part:
        means = of = "fee" if re.search(r"\bfee|charge|expense", words, re.I) or amount < 0 else "other"
    else:
        means, of = "other", "other"
    said = t["said"]
    symbol = m[1] if part in ("Securities Activity", "Income and Distributions") and (m := re.match(r"([A-Z][A-Z.]{0,5})\s+(?=[A-Z&])", said)) and m[1] != "INT" else None
    if symbol:
        said = said[len(symbol):]
        price = price or ((m := re.search(r"REINVEST\s+AT\s+([\d.,]+)", said)) and m[1].replace(",", ""))
    said = re.sub(r"\s+REINVEST(\s+AT)?\b.*$|\s+\d{6}\b.*$|\s*TRACE # ?\d+.*$", "", said)
    short = lambda v: v and (re.sub(r"\.?0+$", "", v) if "." in v else v)
    return {"day": t["day"], "action": re.sub(r"\s*(Quantity)?\s*[\d,]+\.\d+( at \$[\d,.]+)?$", "", t["action"]) or part, "means": means, "symbol": symbol, "name": re.sub(r"\s+", " ", said).strip(), "quantity": short(quantity), "price": short(price),
            "fee": None, "amount": amount, "line": t["line"], "of": of}
