"""Charles Schwab: the printed statement of a brokerage or retirement account, and the exports of History and Positions.

Reads what is written. What it adds up to is in investments.py. A printed statement states its totals four ways, and each
is checked against the rows: the account's value, what it holds, the cash, and the transactions.
"""
import re
from datetime import date, timedelta
from decimal import Decimal

from .base import MONTHS, Parsed, cents, parse_date

BANK = "Charles Schwab"
FIGURE = re.compile(r"\(?-?\$?\d[\d,]*\.\d{2}(?!\d)\)?")
ROW_KIND = r"Purchase|Sale|Redemption|Dividend|Interest|Deposit|Withdrawal|Contribution|Distribution|Expense|Fee|Tax|Journal|Transfer|Other Activity|Other|Adjustment"
FLOWS = {"deposits": r"Deposits", "withdrawals": r"Withdrawals", "income": r"Dividends and Interest", "moved": r"Transfer of Securities(?: ?\(In/Out\))?", "market": r"Market Appreciation/\(Depreciation\)", "fees": r"Expenses"}


def meaning(kind, action, amount):
    """What an action does, from the words Schwab uses for it."""
    said = f"{kind} {action}".lower()
    if re.search(r"\bsplit\b", said):
        return "split"
    if re.search(r"reinvest(ed)? shares|^purchase|\bbuy\b|\bbought\b", said):
        return "buy"
    if re.search(r"dividend|\bdiv\b|cap(ital)? gain|interest|in lieu|\bincome\b", said):
        return "income"
    if re.search(r"^sale|^redemption|\bsell\b|\bsold\b|redemption", said):
        return "sell"
    if re.search(r"\bfee\b|expense|\btax\b|commission|pass thru", said):
        return "fee"
    if re.search(r"security transfer|journaled shares|transfer of (assets|securities)|\btoa\b|acat|shares", said):
        return "moved"
    if re.search(r"deposit|withdraw|contribution|distribution|funds|wire|moneylink|journal|transfer|\bach\b|\bcash entry\b|credit", said) and amount:
        return "deposit" if amount > 0 else "withdrawal"
    return "other"


def money(text):
    return cents(text.replace("$", ""))


def short(value):
    """'4.0000' as '4'."""
    return re.sub(r"\.?0+$", "", value) if value and "." in value else value


def account(name, digits):
    """The account a file names. The last three digits are all that every kind of file shows."""
    kind = m[0].replace("-", " ") if (m := re.search(r"\b(SIMPLE|SEP|Roth|Contributory|Rollover|Traditional|Inherited|Custodial)[ -](Roth )?IRA\b", name, re.I)) else "IRA" if re.search(r"\bIRA\b", name) else None
    kind = re.sub(r"^simple", "SIMPLE", kind, flags=re.I) if kind else "Schwab"
    return {"name": f"{kind} {digits}", "type": "investment", "ref": f"schwab:{digits}", "currency": "USD", "last4": digits, "access": "locked" if "IRA" in kind else "invested"}


# The printed statement

def is_statement(text):
    text = re.sub(r"[ \t]+", " ", text)
    return bool(re.search(r"\bschwab\b", text, re.I) and re.search(r"(Ending|Beginning) Account Value|Positions - Summary|(Starting|Ending) Value\b.*\$", text) and _period(text))


def _period(text):
    m = re.search(rf"\b({'|'.join(MONTHS)})[a-z]*\.? (\d{{1,2}})(?:, (\d{{4}}))? ?(?:-|–|to|through) ?(?:({'|'.join(MONTHS)})[a-z]*\.? )?(\d{{1,2}}), (\d{{4}})", re.sub(r"[ \t]+", " ", text), re.I)
    if not m:
        return None
    first, last, year = MONTHS.index(m[1].lower()) + 1, MONTHS.index((m[4] or m[1]).lower()) + 1, int(m[6])
    try:
        return date(int(m[3] or (year - 1 if first > last else year)), first, int(m[2])), date(year, last, int(m[5]))
    except ValueError:
        return None


def read_statement(text):
    lines = [re.sub(r"\s+", " ", l).strip() for l in text.splitlines()]
    start, end = _period(text)
    out = Parsed("statement", text=text, institution=BANK, occurred_at=end.isoformat())
    labelled = lambda words: next((money(m[1]) for l in lines if (m := re.search(rf"{words}:? ({FIGURE.pattern})", l))), None)
    opening, closing = labelled(r"(?:Beginning Account|Starting) Value"), labelled(r"(?:Ending Account|Ending) Value(?: on [\d/]+)?")
    digits = next((m[1] for l in lines if (m := re.search(r"(?<![\d-])(?:\d{4}|[*X]{4})-[\d*X]?(\d{3})\b", l))), None)
    about = account(" ".join(lines[:60]), digits or "")
    if digits:
        out.accounts[about["ref"]] = about
    key = about["ref"] if digits else None
    if opening is not None:
        out.balances.append({"as_of": (start - timedelta(days=1)).isoformat(), "amount": opening, "account_key": key})
    if closing is not None:
        out.balances.append({"as_of": end.isoformat(), "amount": closing, "account_key": key})
    check = lambda ok, yes, no: out.checks.append({"ok": ok, "says": yes if ok else no})
    dollars = lambda c: f"{c / 100:,.2f}"

    flows = {k: labelled(words) for k, words in FLOWS.items()}
    if opening is not None and closing is not None and any(v is not None for v in flows.values()):
        off = closing - opening - sum(v or 0 for v in flows.values())
        check(not off, "What came in, went out and changed in value leads from the opening to the closing value", f"What it says came in, went out and changed in value misses the closing value by {dollars(abs(off))}")

    _holdings(out, lines, end.isoformat())
    if out.holdings and closing is not None:
        off = closing - sum(p["value"] for p in out.holdings)
        check(not off, f"The {len(out.holdings)} holdings make up the closing value", f"The holdings found come to {dollars(closing - off)}, but the closing value is {dollars(closing)}")

    stated = _trades(out, lines, start, end)
    listed = sum(t["amount"] or 0 for t in out.trades)
    if stated is not None:
        check(listed == stated, f"The {len(out.trades)} transactions add up to their total", f"The transactions found come to {dollars(listed)}, but their total is {dollars(stated)}")
    cash = _after(lines, r"Beginning Cash\*?", 7)
    if cash and stated is not None:
        check(cash[7 if len(cash) > 7 else -1] - cash[0] == listed, "They lead from the opening to the closing cash", "They don't lead from the opening to the closing cash")
    if flows["moved"]:                                          # securities that came or went, which no amount in the cash shows
        out.trades = [t for t in out.trades if t["means"] != "moved" or t["amount"]]
        out.trades.append({"day": end.isoformat(), "action": "Transfer of securities", "means": "moved", "symbol": None, "name": "Worth of what was moved in or out this period", "quantity": None, "price": None, "fee": None, "amount": flows["moved"], "line": None})
    if closing is None:
        out.note = "The closing value wasn't found, so this statement can't be placed in time. Schwab's older layout may differ."
        if not out.holdings and not out.trades:
            out.status = "unread"
    return out


def _after(lines, heading, least):
    """The first row with enough figures under a heading."""
    for n, l in enumerate(lines):
        if re.search(heading, l):
            for below in lines[n:n + 6]:
                if len(found := [money(x) for x in FIGURE.findall(below)]) >= least:
                    return found
    return None


HELD = re.compile(r"^([A-Z0-9][A-Z0-9./]{0,11}) (.+?) (\(?[\d,]+\.\d{4}\)?) ([\d,]+\.\d{2,5}|N/A) (\(?[\d,]+\.\d{2}\)?)(?: (\(?[\d,]+\.\d{2}\)?|N/A))?(?= |$)")


def _holdings(out, lines, day):
    kind = None
    for n, l in enumerate(lines, start=1):
        if m := re.match(r"Total Cash and Cash Investments (.+)", l):
            figures = [money(x) for x in FIGURE.findall(m[1])]
            if figures and not any(p["symbol"] == "CASH" for p in out.holdings):
                amount = figures[1] if len(figures) > 1 else figures[0]
                if amount:
                    out.holdings.append({"as_of": day, "symbol": "CASH", "name": "Cash and cash investments", "kind": "Cash", "quantity": None, "price": None, "value": amount, "cost": amount, "line": n})
        elif m := re.match(r"Positions - (?!Summary)([A-Z][A-Za-z ,/&-]+?)(?: \(continued\))?$", l):
            kind = m[1].strip()
        elif re.match(r"Total [A-Z]|Transactions - Summary|Transaction Details|Estimated Annual Income", l):
            kind = None
        elif kind and (m := HELD.match(l)):
            name = re.sub(r"[\s,]*[^\x00-\x7f]*$", "", re.sub(r"\s*(\(M\)|◊|,)(?=[\s,◊(]|$)", "", m[2])).strip()
            quantity = ("-" if m[3].startswith("(") else "") + m[3].strip("()").replace(",", "")
            out.holdings.append({"as_of": day, "symbol": m[1], "name": name, "kind": kind, "quantity": short(quantity), "price": None if m[4] == "N/A" else short(m[4].replace(",", "")), "value": money(m[5]),
                                 "cost": money(m[6]) if m[6] and m[6] != "N/A" else None, "line": n})


NUMBER = re.compile(r"^\(?-?\$?[\d,]*\.\d{2,6}\)?$")


def _trades(out, lines, start, end):
    """The rows under Transaction Details. Returns the total printed below them."""
    inside, day, known = False, None, {p["symbol"] for p in out.holdings}
    for n, l in enumerate(lines, start=1):
        if re.match(r"Transaction Details\b", l):
            inside = True
            continue
        if inside and (m := re.match(rf"Total Transactions ({FIGURE.pattern})", l)):
            return money(m[1])
        m = inside and re.match(rf"(?:(\d\d)/(\d\d)\*? )?({ROW_KIND})\b ?(.*)$", l)
        if not m:
            continue
        if m[1]:
            try:
                day = date(end.year - (int(m[1]) > end.month), int(m[1]), int(m[2])).isoformat()
            except ValueError:
                continue
        words, figures = re.sub(r",? ?\((ST|LT|S|L)\)", "", m[4]).split(), []
        while words and (NUMBER.match(words[-1]) or words[-1] in ("◊", ",")):
            word = words.pop()
            if NUMBER.match(word):
                figures.insert(0, word)
        places = lambda f: len(f.strip("()").split(".")[1])
        quantity = price = fee = None
        if figures and places(figures[0]) >= 4:
            quantity = figures.pop(0)
            if figures and places(figures[0]) >= 3:
                price = figures.pop(0)
        plain = [money(f) for f in figures if places(f) == 2]
        amount = None
        if plain and quantity and price:                        # a fee can stand before the amount, and a gain after it
            size = abs(Decimal(quantity.strip("()").replace(",", "")) * Decimal(price.strip("()").replace(",", ""))) * 100
            at = min(range(len(plain)), key=lambda k: abs(abs(plain[k]) - size))
            amount, fee = plain[at], abs(plain[0]) if at else None
        elif plain:
            amount = plain[-1]
        if not day or (amount is None and not quantity):
            continue
        last = max((k for k, w in enumerate(words[:5]) if re.search(r"[a-z]", w)), default=-1)
        action, rest = " ".join(words[:last + 1]), words[last + 1:]
        symbol = rest.pop(0) if rest and (rest[0] in known or re.fullmatch(r"[A-Z]{1,5}|[A-Z0-9]{9}", rest[0]) and m[3] not in ("Deposit", "Withdrawal", "Contribution", "Distribution", "Interest")) else None
        clean = lambda f: f and short(("-" if f.startswith("(") else "") + f.strip("()").replace(",", ""))
        out.trades.append({"day": day, "action": f"{m[3]}{', ' + action if action else ''}", "means": meaning(m[3], action, amount), "symbol": symbol, "name": " ".join(rest), "quantity": clean(quantity), "price": clean(price),
                           "fee": fee, "amount": amount, "line": n})
    return None


# The exports

def find(table):
    """'history' or 'positions' with the line of the headings, or None."""
    for n, row in enumerate(table[:15]):
        heads = [c.strip().lower() for c in row]
        if {"date", "action", "symbol", "amount"} <= set(heads) and any(h.startswith("fees") for h in heads):
            return "history", n
        if heads[:1] == ["symbol"] and any("market value" in h for h in heads) and any(h.startswith("cost basis") for h in heads):
            return "positions", n
    return None


def _named(table, name):
    """(account name, last three digits) from the title in the file, or else from the file's own name."""
    title = " ".join(table[0]) if table else ""
    if m := re.search(r"(?:Transactions|Positions) +for (?:account )?(.+?)(?:\.\.\.|[X*]+-?\d?)(\d{3})\b", title):
        return m[1], m[2]
    m = re.match(r"(.*?)[-_ .X*]*(\d{3})[-_ ]+(?:Transactions|Positions)", name or "", re.I)
    return (m[1].replace("_", " "), m[2]) if m else (None, None)


def read_history(table, at, text, name):
    heads = [c.strip().lower() for c in table[at]]
    where = {k: next((n for n, h in enumerate(heads) if h.startswith(k)), None) for k in ("date", "action", "symbol", "description", "quantity", "price", "fees", "amount")}
    out, skipped, unsure = Parsed("statement", text=text, institution=BANK), 0, 0
    title, digits = _named(table, name)
    if digits:
        about = account(title, digits)
        out.accounts[about["ref"]] = about
    for n, row in enumerate(table[at + 1:], start=at + 2):
        cell = lambda k: row[where[k]].strip() if where[k] is not None and where[k] < len(row) else ""
        if not any(c.strip() for c in row) or "total" in cell("date").lower():
            continue
        when, amount = parse_date(cell("date")), money(cell("amount")) if cell("amount") else None      # "11/16/2023 as of 11/15/2023": the first is when it was booked
        if not when or not cell("action"):
            skipped += 1
            continue
        bare = lambda k: short(re.sub(r"[$,]", "", cell(k))) or None
        means = meaning("", cell("action"), amount)
        unsure += means == "other"
        out.trades.append({"day": when, "action": cell("action"), "means": means, "symbol": cell("symbol") or None, "name": cell("description"), "quantity": bare("quantity"), "price": bare("price"),
                           "fee": money(cell("fees")) if cell("fees") else None, "amount": amount, "line": n})
    out.occurred_at = max((t["day"] for t in out.trades), default=None)
    out.note = " ".join(filter(None, [skipped and f"{skipped} row(s) had no usable date or action.", unsure and f"{unsure} row(s) have an action the app doesn't know. They are listed but not counted."])) or None
    out.checks.append({"ok": None, "says": "An export states no totals, so nothing proves its rows"})
    if not out.trades:
        out.status, out.note = "unread", "It looks like a Schwab history, but no transactions were found in it."
    return out


def read_positions(table, at, text, name):
    out = Parsed("statement", text=text, institution=BANK)
    title = " ".join(table[0])
    day = next((d for m in re.finditer(r"\d{4}/\d{1,2}/\d{1,2}|\d{1,2}/\d{1,2}/\d{4}", title) if (d := parse_date(m[0]))), None)
    if not day and (m := re.search(r"(20\d\d)-?(\d\d)-?(\d\d)", name or "")):
        day = parse_date(f"{m[1]}-{m[2]}-{m[3]}")
    title, digits = _named(table, name)
    if not day:
        out.status, out.note = "unread", "It looks like a Schwab positions export, but it doesn't say of which day."
        return out
    if digits:
        about = account(title, digits)
        out.accounts[about["ref"]] = about
    elif len([r for r in table if r and r[0].strip().lower() == "symbol"]) > 1:
        out.status, out.note = "unread", "This export covers all your accounts at once. Export Positions with one account chosen."
        return out
    heads = [c.strip().lower() for c in table[at]]
    col = lambda test: next((n for n, h in enumerate(heads) if test(h)), None)
    where = {"symbol": 0, "name": col(lambda h: h.startswith("description")), "quantity": col(lambda h: "quantity" in h), "price": col(lambda h: h == "price"), "value": col(lambda h: "market value" in h),
             "cost": col(lambda h: h.startswith("cost basis")), "kind": col(lambda h: h in ("security type", "asset type"))}
    total = None
    for n, row in enumerate(table[at + 1:], start=at + 2):
        cell = lambda k: row[where[k]].strip() if where[k] is not None and where[k] < len(row) else ""
        value = money(cell("value")) if cell("value") else None
        if value is None:
            continue
        if re.search(r"\btotal\b", cell("symbol"), re.I):
            total = value
            continue
        cash = cell("symbol").lower().startswith("cash")
        bare = lambda k: short(re.sub(r"[$,]", "", cell(k))) if re.search(r"\d", cell(k)) else None
        out.holdings.append({"as_of": day, "symbol": "CASH" if cash else cell("symbol"), "name": "Cash and cash investments" if cash else cell("name"), "kind": cell("kind").strip("-") or None, "quantity": None if cash else bare("quantity"),
                             "price": None if cash else bare("price"), "value": value, "cost": value if cash else money(cell("cost")) if re.search(r"\d", cell("cost")) else None, "line": n})
    found = sum(p["value"] for p in out.holdings)
    if total is not None:
        out.checks.append({"ok": found == total, "says": f"The {len(out.holdings)} holdings make up the account total" if found == total else f"The holdings come to {found / 100:,.2f}, but the account total is {total / 100:,.2f}"})
    if out.holdings:
        out.balances.append({"as_of": day, "amount": total if total is not None else found, "account_key": next(iter(out.accounts), None)})
    else:
        out.status, out.note = "unread", "It looks like a Schwab positions export, but no holdings were found in it."
    out.occurred_at = day
    return out
