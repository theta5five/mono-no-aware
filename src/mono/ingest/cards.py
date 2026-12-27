"""Credit card statements printed by Citi (Costco card), Capital One and Wells Fargo.

Each states the balance before and after and how it got there, so a reading is proven when its rows lead from one to the other.
"""
import hashlib
import re
from datetime import date, timedelta

from .base import MONTHS, Claim, Parsed, cents

MONEY = r"-?\s?\$[\d,]*\d\.\d{2}"
SHORT = r"(?:" + "|".join(m.title() for m in MONTHS) + r")[a-z]*\.? \d{1,2}"
dollars = lambda c: f"{c / 100:,.2f}"
tidy = lambda s: re.sub(r"\s+", " ", s).strip()

# Each: words only this issuer prints, the last digits, the billing period, and the names of its summary
CITI = {"name": "Citi", "is": (r"www\.citi(?:cards)?\.com", r"Billing Period:", r"Previous balance\s+-?\$"), "last4": r"Account number ending in:? (\d{4})", "period": r"Billing Period:\s*(\d\d/\d\d/\d\d)\s?-\s?(\d\d/\d\d/\d\d)",
        "from": "Previous balance", "to": "New balance", "fees": "Fees", "interest": "Interest"}
CAPITAL = {"name": "Capital One", "is": (r"capitalone\.com", r"days in Billing Cycle", r"Previous Balance\s+-?\s?\$"), "last4": r"ending in (\d{4})", "period": rf"({SHORT}, \d{{4}})\s+\S\s+({SHORT}, \d{{4}})",
           "from": "Previous Balance", "to": "New Balance", "fees": "Fees Charged", "interest": "Interest Charged"}
WELLS = {"name": "Wells Fargo", "is": (r"wellsfargo\.com", r"Statement Period .{0,12}to \d\d/", r"=\s+New Balance"), "last4": r"Account ending in (\d{4})", "period": r"Statement Period (\d\d/\d\d/\d{4} )?\s*to (\d\d/\d\d/\d{4})",
         "from": "Previous Balance", "to": r"=\s+New Balance", "fees": r"\+\s+Fees Charged", "interest": r"\+\s+Interest Charged"}


def _issuer(text):
    return next((i for i in (CITI, CAPITAL, WELLS) if all(re.search(p, text) for p in (*i["is"], i["last4"], i["period"]))), None)


def is_statement(text):
    return bool(_issuer(text))


def _day(text):
    if m := re.match(r"(\d\d)/(\d\d)/(\d{2,4})$", text):
        return date(int(m[3]) + (2000 if len(m[3]) == 2 else 0), int(m[1]), int(m[2]))
    m = re.match(r"([A-Z][a-z]{2})[a-z]*\.? (\d+), (\d{4})", text)
    return date(int(m[3]), MONTHS.index(m[1].lower()) + 1, int(m[2]))


def _dated(text, end):
    """A day without its year: the last one not after the statement."""
    month, day = (int(x) for x in text.split("/")) if "/" in text else (MONTHS.index(text[:3].lower()) + 1, int(text.split()[-1]))
    for year in range(end.year, end.year - 5, -1):              # a 29 February needs its own year
        try:
            if (found := date(year, month, day)) <= end:
                return found.isoformat()
        except ValueError:
            continue


def _counted(day, printed, start, end):
    """The day a printed row counts: when it was posted, and always within the statement it stands on.

    Something bought on the last day of one period, or before, is often printed on the next statement."""
    posted = _dated(printed, end) if printed else day
    if not posted or posted < day:                              # posted just after the last day, so it seemed a year earlier
        posted = day if posted is None else end.isoformat()
    return max(posted, start.isoformat()) if start else posted


def money(text):
    size = cents(re.sub(r"[-$\s]", "", text))
    return -size if "-" in text else size


def _citi(lines):
    rows = []
    for n, l in enumerate(lines):
        if not (m := re.match(rf"\s*(?:(\d\d/\d\d)\s+)?(\d\d/\d\d)\s+(?:(\S.*?)\s*)?({MONEY})(?:\s|$)", l)):
            continue
        what = m[3]
        if not what:                                            # the words can stand on lines of their own, just above and below
            near = lambda way: next((x[:90].strip() for x in way if x[:90].strip()), "")
            above, below = near(reversed(lines[max(0, n - 60):n])), near(lines[n + 1:n + 60])
            what = " ".join(w for w in (above, below) if w and not re.search(r"\$|\d\d/\d\d", w)) or "No description printed"
        rows.append((m[1] or m[2], what, -money(m[4]), n, m[2]))
    return rows


def _capital(lines):
    return [(m[1], m[3], -money(m[4]), n, m[2]) for n, l in enumerate(lines) if (m := re.match(rf"\s*({SHORT})\s+({SHORT})\s+(\S.*?)\s+({MONEY})(?:\s|$)", l))]


def _wells(lines):
    rows, sign = [], -1
    for n, l in enumerate(lines):
        s = l.strip()
        if s in ("Payments", "Other Credits"):
            sign = 1
        elif s in ("Purchases, Balance Transfers & Other Charges", "Cash Advances", "Fees Charged", "Interest Charged"):
            sign = -1
        elif m := re.match(r"(?:\d{4}\s+)?(\d\d/\d\d)\s+(\d\d/\d\d)\s+(?:[A-Z0-9]{12,}\s+)?(\S.*?)\s+\$?([\d,]*\d\.\d{2})$", s):
            rows.append((m[1], m[3], sign * money(m[4]), n, m[2]))
    return rows


def read_statement(text):
    lines, how = text.splitlines(), _issuer(text)
    out, last4 = Parsed("statement", text=text, institution=how["name"]), re.search(how["last4"], text)[1]
    start, end = (d and _day(tidy(d)) for d in re.search(how["period"], text).groups())
    key = "card:" + hashlib.sha256(f"{how['name']}|{last4}".encode()).hexdigest()[:20]
    out.accounts[key] = {"name": f"{how['name']} card {last4}", "type": "credit", "ref": key, "currency": "USD", "last4": last4}

    def stated(words):
        return next(((n, money(m[1])) for n, l in enumerate(lines) if (m := re.search(rf"(?:^|\s){words}\s+[+=]?\s?({MONEY})(?:\s|$)", l))), None)
    before, after = stated(how["from"]), stated(how["to"])
    if not before or not after:
        out.status, out.note = "unread", f"It looks like a {how['name']} card statement, but its balances weren't found."
        return out
    rows = {"Citi": _citi, "Capital One": _capital, "Wells Fargo": _wells}[how["name"]](lines)
    # Fees and interest often stand in the summary only
    left = -(after[1] - before[1]) - sum(r[2] for r in rows)
    extra = [(words, f) for words, f in (("Fees charged", stated(how["fees"])), ("Interest charged", stated(how["interest"]))) if f and f[1]]
    for chosen in ([extra] if len(extra) < 2 else [extra, extra[:1], extra[1:]]):
        if chosen and left == -sum(f[1] for _, f in chosen):
            rows += [(None, words, -f[1], f[0], None) for words, f in chosen]
            break
    for when, what, amount, n, printed in rows:
        paid = amount > 0 and re.search(r"auto\s?pay|automatic payment|payment.{0,3}thank you|\bpymt\b|(online|mobile|electronic) (payment|pymt)", what, re.I)
        day = _dated(when, end) if when else end.isoformat()
        counted = _counted(day, printed, start, end)
        out.claims.append(Claim("bank", day, amount, tidy(what), line_no=n + 1, account_key=key, extra=({"category": "Credit card payment"} if paid else {}) | ({"posted": counted} if counted != day else {})))
    if start:                                                   # a month without anything can leave it out
        out.balances.append({"as_of": (start - timedelta(days=1)).isoformat(), "amount": -before[1], "account_key": key})
    out.balances += [{"as_of": end.isoformat(), "amount": -after[1], "account_key": key}]
    off = -after[1] + before[1] - sum(r[2] for r in rows)
    out.checks.append({"ok": not off, "says": f"The rows miss the closing balance by {dollars(abs(off))}" if off else "The rows lead from the opening to the closing balance"})
    out.occurred_at = end.isoformat()
    return out
