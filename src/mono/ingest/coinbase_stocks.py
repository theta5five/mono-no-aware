"""The monthly statement of stocks held at Coinbase, as Coinbase Capital Markets prints it."""
import hashlib
import re
from datetime import date, timedelta

from .base import Parsed, cents

FIGURE = r"\(?-?[\d,]+\.\d+\)?"
dollars = lambda c: f"{c / 100:,.2f}"


def money(text):
    size = cents(re.sub(r"[()\-]", "", text))
    return -size if re.search(r"[(\-]", text) else size


def is_statement(text):
    return "Coinbase Capital Markets" in text and bool(re.search(r"Statement Date:\s+\d{4}-\d\d-\d\d - \d{4}-\d\d-\d\d", text) and re.search(r"Total Net Worth\s", text))


def read_statement(text):
    lines = text.splitlines()
    out = Parsed("statement", text=text, institution="Coinbase")
    start, end = re.search(r"Statement Date:\s+(\S+) - (\S+)", text).groups()
    number = re.search(r"Account Number:\s+(\w+)", text)
    key = "coinbase-stocks:" + hashlib.sha256((number[1] if number else "").encode()).hexdigest()[:16]
    out.accounts[key] = {"name": "Stocks at Coinbase", "type": "investment", "ref": key, "currency": "USD", "access": "invested"}
    row = lambda words: next(([money(f) for f in re.findall(FIGURE, m[1])] for l in lines if (m := re.match(rf"\s*{words}\s+({FIGURE}\s+{FIGURE})\s*$", l))), None)
    worth, cash, stocks = row("Total Net Worth"), row("Cash Balance"), row("Securities Valuation")
    if not worth or not cash or not stocks:
        out.status, out.note = "unread", "It looks like a Coinbase stock statement, but its values weren't found."
        return out
    out.occurred_at = end
    out.balances = [{"as_of": (date.fromisoformat(start) - timedelta(days=1)).isoformat(), "amount": worth[0], "account_key": key}, {"as_of": end, "amount": worth[1], "account_key": key}]
    if cash[1]:
        out.holdings.append({"as_of": end, "symbol": "CASH", "name": "Cash", "kind": "Cash", "quantity": None, "price": None, "value": cash[1], "cost": cash[1], "line": None, "section": None})
    part, tidy = None, lambda v: (re.sub(r"\.?0+$", "", v) if "." in v else v).replace(",", "")
    for n, l in enumerate(lines):
        s = l.strip()
        if m := re.match(r"(PORTFOLIO|TRADING ACTIVITIES|TRADING ACTIVITY PENDING SETTLEMENT|NON-TRADING ACTIVITY)$", s):
            part = m[1]
        elif s.startswith(("Investment objectives", "Total ")):
            part = None if part in ("PORTFOLIO", "NON-TRADING ACTIVITY") else part
        elif part == "PORTFOLIO" and (m := re.match(rf"(.+?)\s{{2,}}([A-Z][A-Z.]{{0,5}})\s+({FIGURE})\s+[\d,.]+\s+({FIGURE})\s+({FIGURE})(?:\s|$)", s)):
            out.holdings.append({"as_of": end, "symbol": m[2], "name": re.sub(r"\s+", " ", m[1]), "kind": "Stocks and funds", "quantity": tidy(m[3]), "price": tidy(m[4]), "value": money(m[5]), "cost": None, "line": n + 1, "section": None})
        elif part == "TRADING ACTIVITIES" and (m := re.match(rf"(\w+)\s+(\d{{4}}-\d\d-\d\d)\s+\d{{4}}-\d\d-\d\d\s+(.+?)\s{{2,}}([A-Z][A-Z.]{{0,5}})\s+({FIGURE})\s+({FIGURE})\s+({FIGURE})(?:\s|$)", s)):
            bought = m[1].upper().startswith("BUY")
            size = abs(money(m[7]))
            out.trades.append({"day": m[2], "action": m[1].capitalize(), "means": "buy" if bought else "sell", "symbol": m[4], "name": re.sub(r"\s+", " ", m[3]), "quantity": tidy(m[5]).lstrip("-"), "price": tidy(m[6]), "fee": None,
                               "amount": -size if bought else size, "line": n + 1, "section": None})
        elif part == "NON-TRADING ACTIVITY" and (m := re.match(rf"(\d{{4}}-\d\d-\d\d)\s+([A-Z_]+(?: [A-Z_]+)*)\s+(.+?)\s{{2,}}(?:([A-Z][A-Z.]{{0,5}})\s+)?{FIGURE}\s+({FIGURE})(?:\s|$)", s)):
            kind, amount = m[2].lower(), money(m[5])
            if re.search(r"withdraw|fee|tax", kind):
                amount = -abs(amount)
            means = "income" if re.search(r"dividend|interest", kind) else "fee" if re.search(r"fee|tax", kind) else "deposit" if amount > 0 else "withdrawal"
            out.trades.append({"day": m[1], "action": m[2].capitalize(), "means": means, "symbol": m[4], "name": re.sub(r"\s+", " ", m[3]), "quantity": None, "price": None, "fee": None, "amount": amount, "line": n + 1, "section": None})
    held = sum(h["value"] for h in out.holdings)
    out.checks.append({"ok": held == worth[1], "says": f"The {len(out.holdings)} holdings make up the closing value" if held == worth[1] else f"The holdings found come to {dollars(held)}, but the closing value is {dollars(worth[1])}"})
    moved = sum(t["amount"] for t in out.trades)
    out.checks.append({"ok": cash[0] + moved == cash[1], "says": "What was put in and bought leads to the closing cash" if cash[0] + moved == cash[1] else f"What was put in and bought misses the closing cash by {dollars(abs(cash[1] - cash[0] - moved))}"})
    return out
