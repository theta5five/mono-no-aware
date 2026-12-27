"""LPL's printed statement as it looked until the end of 2023, in two layouts, for one account.

Until August its rows were of the month only and the words of a table stood far apart; from September they are of the quarter
at a quarter's end. Both can be scans, where the kind of a row is often misread, so a row is known by its description.
"""
import hashlib
import re
from datetime import date, timedelta

from .base import MONTHS, Parsed, cents
from .lpl import _name

CELL = re.compile(r"\$?\(?-?\$?\(?[\d,]*\d\.\d{2}(?![\d%])\)?|(?<=\s)[—_=\-](?=\s|$)")
FIGURE = re.compile(r"(?:\(\$|\$\(|-\$|\$)[\d,]*\d\.\d{2}(?!\d)\)?")
NUMBER = re.compile(r"(?:Account Number: ?|\()(\d{4})-(\d{4})\b")
DAY = re.compile(rf"\b({'|'.join(MONTHS)})[a-z]* ?(\d{{1,2}}), ?(\d{{4}})", re.I)
STAMP = re.compile(r"\s?(?<!\d)\d{6}(?!\d).*$")
KINDS = {"equities": "Stocks", "mutual funds": "Funds", "etps": "Funds", "fixed income": "Bonds", "alternative investments": "Other", "annuities": "Other"}
TOTALS = {"Securities Purchased": ("buy",), "Securities Sold": ("sell",), "Cash Inflows": ("deposit",), "Cash Outflows": ("withdrawal",), "Dividends": ("dividend",), "Interest": ("interest",),
          "Capital Gains": ("gains",), "Reinvestments": ("reinvest",), r"Fees ?/ ?Expenses": ("fee",)}
LATER = {"Securities Purchased": ("buy",), "Securities Sold": ("sell",), "Income and Distributions": ("dividend", "interest", "gains"), "Reinvestments": ("reinvest",), "Inflows": ("deposit",),
         "Outflows": ("withdrawal",), "Fees and Other": ("fee",)}
dollars = lambda c: f"{c / 100:,.2f}"
plain = lambda text: [re.sub(r"\s+", " ", l).strip() for l in text.splitlines()]


def money(text):
    size = cents(re.sub(r"[()$\-—_=]", "", text)) if re.search(r"\d", text) else 0
    return -size if re.search(r"[(\-]", text) and size else size


def is_statement(text):
    text = re.sub(r"\s+", " ", text)
    return bool("LPL Financial" in text and "Total Ending Value" in text and "Starting Value" in text and len({m[0] + m[1] for m in NUMBER.findall(text)}) == 1 and _end(plain(text) if "\n" in text else [text]))


def _end(lines):
    for l in lines:
        if m := re.search(r"Total Ending Value \((.*?)\)", l):
            if d := DAY.search(m[1]):
                return _day(d)
    text = " ".join(lines[:60])
    spans = re.search(rf"{DAY.pattern} ?- ?{DAY.pattern}", text, re.I)
    return date(int(spans[6]), MONTHS.index(spans[4][:3].lower()) + 1, int(spans[5])) if spans else None


def _day(m):
    return date(int(m[3]), MONTHS.index(m[1][:3].lower()) + 1, int(m[2]))


def read_statement(text):
    lines = plain(text)
    out, end, number = Parsed("statement", text=text, institution="LPL"), _end(lines), next(m for l in lines if (m := NUMBER.search(l)))
    ira = re.search(r"\b(?:(ROTH|SEP|SIMPLE|ROLLOVER|TRADITIONAL|INHERITED) )?IRA ?(?=FBO|$)", " ".join(lines[:40]))
    last4, key = number[2], hashlib.sha256(f"LPL.COM|{number[1]}{number[2]}".encode()).hexdigest()[:24]
    name = f"LPL {((ira[1] or '').title() + ' IRA ').lstrip().replace('Sep ', 'SEP ') if ira else ''}{last4}"
    out.accounts[key] = {"name": name, "type": "investment", "ref": key, "currency": "USD", "last4": last4, "access": "locked" if ira else "invested"}
    check = lambda ok, yes, no: out.checks.append({"ok": ok, "says": f"{name}: {yes if ok else no}"})

    def row(words, first=0):
        """The first column of a line in a table of totals. A dash is nothing."""
        for l in lines[first:]:
            if (m := re.search(rf"(?:^|\s){words}(?: ?\([^$]*?\d{{4}}\))?\d?((?: (?:{CELL.pattern}))+)", " " + l)) and (found := CELL.findall(m[1])):
                return money(found[0])

    opening, closing = row("Starting Value"), row("Total Ending Value")
    three = next((f for l in lines[:60] if len(f := FIGURE.findall(l)) == 3 and not re.search(r"[A-Za-z]{3}", l)), None)
    if closing is None:
        out.status, out.note = "unread", "It looks like an LPL statement, but its values weren't found."
        return out
    if three and money(three[2]) == closing:
        out.balances += [{"as_of": day.isoformat(), "amount": money(f), "account_key": key} for day, f in {date(end.year - 1, 12, 31): three[0], end.replace(day=1) - timedelta(days=1): three[1]}.items()]
    out.balances.append({"as_of": end.isoformat(), "amount": closing, "account_key": key})
    out.occurred_at = end.isoformat()
    if opening is not None:
        off = closing - opening - sum(row(w) or 0 for w in ("Inflows", "Outflows", "Investment Returns"))
        check(not off, "what came in, went out and changed in value leads to the closing value", f"what came in, went out and changed in value misses the closing value by {dollars(abs(off))}")
    out.holdings = [{**h, "section": None} for h in _holdings(lines, end.isoformat())]
    found = sum(h["value"] for h in out.holdings)
    check(found == closing, f"the {len(out.holdings)} holdings make up the closing value", f"the holdings found come to {dollars(found)}, but the closing value is {dollars(closing)}")
    did = _activity(lines, end)
    out.trades = [{k: v for k, v in t.items() if k != "of"} | {"section": None} for t in did]
    since = next((n for n, l in enumerate(lines) if re.match(r"Cash Activity Summary|CASH AND NON-CASH", l)), len(lines))
    missed, stated = [], 0
    totals = LATER if since < len(lines) and lines[since].startswith("CASH AND") else TOTALS
    for words, of in totals.items():
        if (total := row(words, since)) is not None:
            stated += 1
            if (listed := sum(t["amount"] or 0 for t in did if t["of"] in of)) != total:
                missed.append(f"{words.replace(' ?', ' ').lower()} come to {dollars(listed)}, not {dollars(total)}")
    if stated:
        check(not missed, f"what happened adds up to each of its {stated} totals", "; ".join(missed))
    return out


def _holdings(lines, day):
    out, kind, cash, inside = [], None, False, False
    for n, l in enumerate(lines):
        if re.match(r"Cash Activity Summary|CASH AND NON-CASH", l):
            break
        inside = inside or bool(re.match(r"account holdings|cash and cash equivalents$", l, re.I))
        if not inside:
            continue
        if "$" not in l and (head := next((k for h, k in KINDS.items() if l.lower().startswith(h)), None)):
            kind = head
            continue
        if not kind:
            if not cash and re.match(r"Total (Cash and Cash Equivalents )?.*\$", l) and "INSURED" not in l.upper():
                cash = True
                value = money(FIGURE.findall(l)[-1])
                out.append({"as_of": day, "symbol": "CASH", "name": "Insured cash account", "kind": "Cash", "quantity": None, "price": None, "value": value, "cost": value, "line": n + 1})
            continue
        if m := re.match(r"([A-Z][A-Z.]{0,5}) (.+?) ([\d,]+(?:\.\d+)?) \$([\d,]+\.\d+) ([\d,]+\.\d{2})(?!\d)", l):
            name, quantity, price, value = m[2], m[3], m[4], m[5]
        elif m := re.match(r"([A-Z][A-Z.]{0,5}) (.+?) ([\d,]+\.\d{3,4}) \$([\d,]+\.\d{2})(?!\d)", l):
            after = next((x for x in lines[n + 1:n + 4] if "$" in x), "")
            more = re.match(r"(.*?) ?\$([\d,]+\.\d+)", after)
            name, quantity, price, value = f"{m[2]} {more[1] if more else ''}", m[3], more and more[2], m[4]
        else:
            continue
        tidy = lambda v: v and (re.sub(r"\.?0+$", "", v) if "." in v else v).replace(",", "")
        out.append({"as_of": day, "symbol": m[1], "name": _name(name), "kind": kind, "quantity": tidy(quantity), "price": tidy(price), "value": cents(value), "cost": None, "line": n + 1})
    return out


def _activity(lines, end):
    out, on = [], False
    for n, l in enumerate(lines):
        if re.match(r"Account Activity\b.*\d{4}|INCOME AND DISTRIBUTIONS AND|INFLOWS AND OUTFLOWS|SECURITIES (ACTIVITY|PURCHASED)|CREDITS, FEES", l):
            on = True
        if re.match(r"Messages", l, re.I):
            on = False
        m = on and re.match(r"(\d\d)/(\d\d)/(\d{4}) (.*)$", l)
        if not m or int(m[3]) != end.year or not (figures := FIGURE.findall(m[4])):
            continue
        said, amount = m[4][:m[4].rindex(figures[-1])], money(figures[-1])
        after = []
        for x in lines[n + 1:n + 6]:
            if re.match(r"\d\d/\d\d/\d{4}|Page|Date\b", x):
                break
            after.append(x)
        if not (t := _meant(re.sub(r"[_=]\s?[—\-]*(?=[\d,])", "", said).strip(), after, amount, figures[:-1])):
            continue
        out.append({"day": f"{m[3]}-{m[1]}-{m[2]}", **t, "fee": None, "amount": amount, "line": n + 1})
    return out


def _meant(said, after, amount, priced):
    stamped, cash = bool(re.search(r"(?<!\d)\d{6}(?!\d)", said)), "INSURED CASH ACCOUNT" in said
    said = re.sub(r"\b09999227 ", "", said)
    more = next((x[0] for l in after if (x := re.search(r"(?<![\d/#])\d[\d,]*(?:\.\d+)?(?= ?[—_=-]?$)", l)) and "#" not in l and len(x[0]) < 12), None)
    symbol = quantity = price = None
    text = re.sub(r"^(Cash( Dividend)?|Dividend( Reinvest)?|Purchase|Sale|Sold|Bought|Contribution|Distribution|Fee|Interest|Sweep|\(Interest|(Long|Short)[- ]Term.*?Gain) (?=[A-Z0-9])", "", said)
    if m := re.match(r"([A-Z]{2,5}) (?=[A-Z]+ .*(?:REINVEST|\d{6}))", text) if re.search(r"Dividend|Gain|Reinvest", said) and not re.match(r"Cash |Dividend ", said) else None:
        symbol, text = m[1], text[m.end():]
    elif m := re.search(r" ([A-Z]{2,5})(?: [—_=\-]+)?(?: \$[\d.,]+)?$", text.strip()):
        symbol, text = m[1], text[:m.start()]
    if re.search(r"REINVEST AT", said):
        means, of, action = "buy", "reinvest", "Dividend Reinvest"
        quantity, price = more, (m := re.search(r"REINVEST AT ([\d.,]+)", said)) and m[1]
    elif re.search(r"IRA CONTRIBUTION|^Contribution", said):
        means, of, action, symbol, text = "deposit", "deposit", "Contribution", None, said if "IRA" in said else "IRA CONTRIBUTION"
    elif re.search(r"\bFEE\b", said):
        means, of, action, symbol, text = "fee", "fee", "Fee", None, said
    elif cash:
        if not stamped:
            return None                                                             # money moving to and from the sweep account
        means, of, action, symbol = "income", "interest", "Interest", None
    elif stamped:
        gain = re.search(r"gain|return of", " ".join([said, *after[:2]]), re.I)
        means, of, action = "income", "gains" if gain else "dividend", "Capital Gain" if gain else "Cash Dividend"
    elif priced:
        means = of = "buy" if amount < 0 else "sell"
        action, quantity, price = ("Bought", "Sold")[amount > 0], more, priced[0].strip("$()")
    else:
        means = of = "deposit" if amount > 0 else "withdrawal"
        action, symbol = "Transfer", None
    text = re.sub(r"^(Contribution|Fee) (?=[A-Z0-9])| Fee$", "", text)
    text = re.sub(r" REINVEST AT.*$| PERIODIC CONTRIBUTION.*$| TRACE.*$| 0\.000.*$| [—_=\-](?: .*)?$| \$[\d.,]+$", "", STAMP.sub("", text) if stamped else text)
    tidy = lambda v: v and (re.sub(r"\.?0+$", "", v) if "." in v else v).replace(",", "")
    return {"action": action, "means": means, "symbol": symbol, "name": _name(text), "quantity": tidy(quantity), "price": tidy(price), "of": of}
