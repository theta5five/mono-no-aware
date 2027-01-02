"""Synchrony's statement of one certificate of deposit. It names the certificate by number, so each gets an account of its own.

The balance printed beside a row says which way the money went: the words alone don't always.
"""
import re
from datetime import date, timedelta

from .base import Claim, Parsed, cents, parse_date

DAY = r"\d\d/\d\d/\d{4}"
HEADING = re.compile(r"^\s*(\S.*?) - [Xx*]{4,}(\d{4})(?: \(continued\))?\s*$", re.M)
ROW = re.compile(rf"^\s*({DAY})\s+(?:{DAY}\s+)?(\S.*?)\s+(-?\$-?[\d,]+\.\d\d)\s+(-?\$-?[\d,]+\.\d\d)\s*$")
CERTIFICATE = re.compile(r"\bCD\b|certificate", re.I)
dollars = lambda c: f"{c / 100:,.2f}"


def is_statement(text):
    """Only when a single certificate is all it is about. One with a savings account beside it is read like any other."""
    found = HEADING.findall(text)
    return bool(re.search(r"synchrony", text, re.I) and re.search(r"^\s*Certificate Summary", text, re.M)) and len({n for _, n in found}) == 1 and all(CERTIFICATE.search(name) for name, _ in found)


def read_statement(text):
    out, last4 = Parsed("statement", text=text, institution="Synchrony"), HEADING.search(text)[2]
    key = f"synchrony-cd:{last4}"
    out.accounts[key] = {"name": f"CD {last4}", "type": "savings", "ref": key, "currency": "USD", "last4": last4}
    opening, closing = (re.search(rf"({DAY})\s+{w} Balance\s+(-?\$[\d,]+\.\d\d)", text) for w in ("Beginning", "Ending"))
    if not opening or not closing:
        out.status, out.note = "unread", "It looks like a statement of a certificate, but its balances weren't found."
        return out
    start, end, held = parse_date(opening[1]), parse_date(closing[1]), cents(opening[2])
    wrong = None
    for n, line in enumerate(text.splitlines(), 1):
        if not (m := ROW.match(line)):
            continue
        amount, after = abs(cents(m[3])), cents(m[4])
        if abs(after - held) != amount:
            wrong = wrong or f"The balance printed on {m[1]} isn't the one before it with {dollars(amount)} added or taken off"
        interest = re.search(r"\binterest\b", m[2], re.I) and after >= held
        out.claims.append(Claim("bank", parse_date(m[1]), amount if after >= held else -amount, re.sub(r"\s+", " ", m[2]), line_no=n, account_key=key,
                                extra={"category": "Interest earned" if interest else "Between my accounts"}))      # nothing else moves in a certificate
        held = after
    first = min([start, *(c.date for c in out.claims)])             # the first statement can begin a day after the deposit
    out.balances += [{"as_of": (date.fromisoformat(first) - timedelta(days=1)).isoformat(), "amount": cents(opening[2]), "account_key": key}, {"as_of": end, "amount": cents(closing[2]), "account_key": key}]
    if out.claims:
        out.checks.append({"ok": not wrong, "says": wrong or "Every row leads to the balance printed beside it"})
    lines = text.splitlines()
    for name, kind, pattern in (("Interest rate", "percent", r"Interest Rate\s+([\d.]+%)"), ("Maturity date", "date", rf"Maturity Date\s+({DAY})"), ("Interest paid this year", "money", r"Interest Paid YTD\s+(\$[\d,]+\.\d\d)")):
        if at := next(((n, m[1]) for n, l in enumerate(lines, 1) if (m := re.search(pattern, l))), None):
            out.details.append({"name": name, "subject": "", "kind": kind, "value": parse_date(at[1]) if kind == "date" else at[1], "amount": cents(at[1]) if kind == "money" else None, "line": at[0], "page": None, "table": ""})
    out.occurred_at = end
    return out
