"""Shared shapes and text helpers for every reader."""
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


@dataclass
class Claim:
    """One transaction as a file describes it."""
    role: str                       # bank receipt shared
    date: str
    amount: int                     # cents, negative is money out
    merchant: str
    line_no: int | None = None
    page: int | None = None
    part: int = 0                   # several rows on one line, as in a table of checks
    confidence: float = 1.0
    added: int | None = None        # id of the correction that added this row
    extra: dict = field(default_factory=dict)     # fitid, category, notes
    lines: list = field(default_factory=list)     # [{description, quantity, amount}]
    account_key: str | None = None
    account_id: int | None = None   # only when the user moved this row to another account
    box: list | None = None         # where it stands, as shares of the page, when the text has no line for it


@dataclass
class Parsed:
    kind: str
    text: str = ""
    claims: list = field(default_factory=list)
    balances: list = field(default_factory=list)  # [{as_of, amount, account_key}]
    accounts: dict = field(default_factory=dict)  # key -> {name, type, ref}
    moves: list = field(default_factory=list)     # coins in and out, see coins.py
    holdings: list = field(default_factory=list)  # what an investment account held on a day, see investments.py
    trades: list = field(default_factory=list)    # what happened inside one
    seen: list = field(default_factory=list)      # every dated row with an amount, before rules
    applied: list = field(default_factory=list)   # what reading rules did: [{rule, does, line, ...}]
    sections: list = field(default_factory=list)  # [{key, label, type, last4, account_id}] when a document covers several accounts
    tables: list = field(default_factory=list)    # tables found in the print, see structure.py
    details: list = field(default_factory=list)   # rates, totals for the year and other figures it states, see details.py
    guesses: list = field(default_factory=list)   # what the document could be, likeliest first, see what.py
    checks: list = field(default_factory=list)    # what proves the reading: [{ok: True, False or None, says}]
    starts: list = field(default_factory=list)    # line of the text at which each page starts, from 1
    pay: dict = field(default_factory=dict)       # gross, net and date of a paycheck stub
    borrowed: list = field(default_factory=list)  # boxes laid out as on the bank's other statements, see patterns.py
    institution: str | None = None
    trips: list = field(default_factory=list)
    points: list = field(default_factory=list)    # [(at, lat, lon)]
    readings: list = field(default_factory=list)  # [(at, metric, value)]
    occurred_at: str | None = None
    lat: float | None = None
    lon: float | None = None
    status: str = "read"
    note: str | None = None


# Spaces only after a sign that calls for them: with two free runs of spaces side by side, a line with wide gaps takes seconds to try.
MONEY = re.compile(r"(?:\(\s*)?(?:[-+]\s*)?(?:[$€£]\s*)?[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2}\)?-?")


def cents(text) -> int | None:
    """'$1,234.50', '(12.00)' and '12.00-' to cents. None when it isn't an amount."""
    s = str(text or "").strip()
    if not re.search(r"\d", s):
        return None
    negative = "-" in s or (s.startswith("(") and s.endswith(")"))
    s = re.sub(r"[^\d.,]", "", s)
    if re.search(r",\d{2}$", s) and "." not in s[-3:]:      # 1.234,50
        s = s.replace(".", "").replace(",", ".")
    try:
        value = int((Decimal(s.replace(",", "")) * 100).to_integral_value())
    except InvalidOperation:
        return None
    return -value if negative else value


MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def parse_date(text, order="MDY", year=None) -> str | None:
    s = str(text or "").strip()
    try:
        if m := re.match(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s):
            return date(*map(int, m.groups())).isoformat()
        if m := re.match(r"(\d{4})(\d{2})(\d{2})(?!\d)", s[:8]):
            return date(*map(int, m.groups())).isoformat()
        if m := re.match(r"(\d{1,2})[-/.](\d{1,2})(?:[-/.](\d{4}|\d{2}))?(?!\d)", s):
            a, b = int(m[1]), int(m[2])
            y = int(m[3]) if m[3] else year
            if y is None:
                return None
            y += 2000 if y < 100 else 0
            mo, d = (b, a) if (order == "DMY" and b <= 12) or a > 12 else (a, b)
            return date(y, mo, d).isoformat()
        if m := re.match(r"([A-Za-z]{3})[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?(?:,?\s+(\d{4}))?", s):
            mo, d, y = m[1].lower(), int(m[2]), m[3]
        elif m := re.match(r"(\d{1,2})[\s-]([A-Za-z]{3})[a-z]*(?:[\s,-]+(\d{4}))?", s):
            mo, d, y = m[2].lower(), int(m[1]), m[3]
        else:
            return None
        if mo not in MONTHS or not (y or year):
            return None
        return date(int(y or year), MONTHS.index(mo) + 1, d).isoformat()
    except ValueError:
        return None


def guess_order(values, default):
    """Let the file settle day/month order when any date makes it plain."""
    for v in values:
        if m := re.match(r"\s*(\d{1,2})[-/.](\d{1,2})[-/.]\d{2,4}", str(v or "")):
            if int(m[1]) > 12:
                return "DMY", True
            if int(m[2]) > 12:
                return "MDY", True
    return default, False


def parse_time(text) -> str | None:
    """Timestamps from trackers and cars, as ISO text."""
    s = re.sub(r"\s+", " ", str(text or "").strip())
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).isoformat(timespec="seconds")
    except ValueError:
        pass
    s = re.sub(r"(\d{2}:\d{2}:\d{2})\.\d+", r"\1", s)
    for f in ("%d-%b-%Y %H:%M:%S", "%a %b %d %H:%M:%S %Y", "%m/%d/%Y %H:%M:%S", "%d/%m/%Y %H:%M:%S"):
        try:
            return datetime.strptime(re.sub(r" (GMT[+-]\d{2}:\d{2}|[A-Z]{3,4}) ", " ", s), f).isoformat()
        except ValueError:
            continue
    return None
