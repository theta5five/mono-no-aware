"""Receipts and printed statements, from PDF text or OCR."""
import io
import re
import subprocess
import tempfile
from datetime import date, timedelta
from pathlib import Path

from .base import MONEY, Claim, Parsed, cents, parse_date

DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|"
                  r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}\b", re.I)
AT_END = re.compile(rf"^(.*?)\s*({MONEY.pattern})\s*[A-Z]{{0,2}}$")
TOTAL = re.compile(r"\b(grand total|total due|amount due|amount paid|total sale|fuel total|total)\b", re.I)
NOT_ITEM = re.compile(r"\b(sub\s*-?total|total|tax|change|cash|visa|mastercard|amex|discover|debit|credit|tender|balance|"
                      r"amount|payment|auth|approved|card|points|you saved|savings)\b", re.I)


def ocr(path) -> str:
    try:
        return subprocess.run(["tesseract", str(path), "-", "--psm", "4"], capture_output=True, timeout=90,
                              check=True, text=True, errors="replace").stdout
    except (FileNotFoundError, subprocess.SubprocessError):
        return ""


def pdf_text(data: bytes) -> list[str]:
    from pypdf import PdfReader
    reader = PdfReader(io.BytesIO(data))
    pages = []
    for page in reader.pages[:200]:
        try:
            pages.append(page.extract_text(extraction_mode="layout") or "")
        except Exception:
            pages.append(page.extract_text() or "")
    if sum(len(p.strip()) for p in pages) >= 40:
        return pages
    with tempfile.TemporaryDirectory() as tmp:          # scanned: no text inside
        src = Path(tmp) / "in.pdf"
        src.write_bytes(data)
        try:
            subprocess.run(["pdftoppm", "-r", "200", "-l", "20", "-png", str(src), f"{tmp}/p"],
                           timeout=120, check=True, capture_output=True)
        except (FileNotFoundError, subprocess.SubprocessError):
            return pages
        return [ocr(p) for p in sorted(Path(tmp).glob("p*.png"))]


def read_receipt(text, order="MDY", fallback_date=None) -> Parsed | None:
    """None when there's no total, so the caller can treat it as something else."""
    lines = [re.sub(r"\s+", " ", l).strip() for l in text.splitlines()]
    total, total_at = None, None
    for i, l in enumerate(lines):
        if TOTAL.search(l) and not re.search(r"sub\s*-?total|total (items|savings|tax|saved)", l, re.I):
            found = MONEY.findall(l) or (MONEY.findall(lines[i + 1]) if i + 1 < len(lines) else [])
            if found:
                total, total_at = abs(cents(found[-1])), i
    if not total:
        return None
    merchant = next((l for l in lines if len(re.findall(r"[A-Za-z]", l)) >= 3 and not DATE.search(l)
                     and not re.match(r"(receipt|welcome|thank|invoice|order|store #|tel|phone)\b", l, re.I)), "Unknown")
    when = next((d for m in DATE.finditer(text) if (d := parse_date(m[0], order)) and "2000" < d <= f"{date.today().year + 1}"), None)
    items, tax = [], 0
    for l in lines[:total_at]:
        m = AT_END.match(l)
        if not m:
            continue
        label, price = m[1].strip(" .:"), cents(m[2])
        if re.search(r"\btax\b", l, re.I) and not re.search(r"total", l, re.I):
            tax += abs(price)
            items.append({"description": label or "Tax", "quantity": None, "amount": -price})
        elif len(re.findall(r"[A-Za-z]", label)) >= 2 and not NOT_ITEM.search(label):
            q = re.match(r"(\d{1,2})\s*[xX@]?\s+(?=[A-Za-z])", label)
            items.append({"description": label[q.end():] if q else label, "quantity": float(q[1]) if q else None,
                          "amount": -price})
    adds_up = bool(items) and -sum(i["amount"] for i in items) == total
    extra = {"adds_up": adds_up}
    if g := re.search(r"(\d+\.\d{2,3})\s*(?:gal|gallons)\b|\b(?:gallons|gal)\b\.?:?\s*(\d+\.\d{2,3})", text, re.I):
        extra["gallons"] = float(g[1] or g[2])
    notes = []
    if not when:
        notes.append("No date found on the receipt" + ("; used the photo's date." if fallback_date else "; used today's date."))
    if items and not adds_up:
        notes.append("The lines read don't add up to the total, so some may be misread.")
    out = Parsed("receipt", text=text, occurred_at=when or fallback_date, note=" ".join(notes) or None)
    out.claims.append(Claim("receipt", when or fallback_date or date.today().isoformat(), -total, merchant[:80],
                            line_no=total_at + 1, confidence=.9 if adds_up and when else .6, extra=extra, lines=items))
    if o := re.search(r"\b(?:odometer|mileage|odo)\b[^\d\n]{0,12}(\d{1,3},?\d{3})\b\s*(km)?", text, re.I):
        out.readings.append((when or fallback_date or date.today().isoformat(), "odometer_km",
                             int(o[1].replace(",", "")) * (1 if o[2] else 1.609344)))
    return out


AMOUNT = rf"(?:{MONEY.pattern})(?:\s?(?:CR|DR|cr|dr)\b)?"
DAY = r"\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|[A-Za-z]{3}\.? \d{1,2}(?:, \d{4})?|\d{4}-\d{2}-\d{2}"
ROW = re.compile(rf"^\s*({DAY})\s+(?:(?:{DAY})\s+)?(.+?)\s+({AMOUNT})(?:\s+({AMOUNT}))?\s*$")
ANY_DATE = DATE.pattern + r"|\b\d{1,2}/\d{1,2}\b"
PERIOD = re.compile(rf"({DATE.pattern}|\b\d{{1,2}}/\d{{1,2}}\b|\b[A-Z][a-z]+ \d{{1,2}}\b)\s*(?:through|thru|to|-|–|—)\s*({DATE.pattern})", re.I)
OPENING = re.compile(r"\b(beginning|opening|previous|starting|prior) (statement )?balance|balance (brought )?forward|balance last statement", re.I)
CLOSING = re.compile(r"\b(ending|closing|new|current) (statement )?balance|balance this statement", re.I)
DAILY = re.compile(r"daily (ending |ledger |account )?balance", re.I)
CHECKS = re.compile(rf"(?:^|\s)(?:(\d{{3,6}})\s?[*^]?\s+({DAY})|({DAY})\s+(\d{{3,6}})\s?[*^]?)\s+({AMOUNT})(?=\s|$)")
STARTS = re.compile(rf"^\s*(?:{DAY})\s+\S")
CARD = re.compile(r"minimum payment|credit limit|credit access line|payment due date", re.I)
OUT = re.compile(r"withdrawal|purchases|debits|checks paid|fees|payments? (and other )?(debits|made)|money out|subtractions", re.I)
IN = re.compile(r"deposits|credits|money in|payments? (received|and (other )?credits)|additions", re.I)


def _period(text, order, name):
    """First and last day covered, as far as the statement says."""
    for m in PERIOD.finditer(text):
        end = parse_date(m[2], order)
        if not end:
            continue
        start = parse_date(m[1], order, int(end[:4]))
        if start and start > end:
            start = parse_date(m[1], order, int(end[:4]) - 1)
        if start and 5 <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= 100:
            return start, end
    near = [d for line in text.splitlines() if re.search(r"closing|ending|statement|as of", line, re.I)
            for m in DATE.finditer(line) if (d := parse_date(m[0], order))]
    full = [d for m in DATE.finditer(text) if (d := parse_date(m[0], order))]
    if not near and (m := re.search(r"(\d{1,4})[ _.-](\d{1,2})[ _.-](\d{2,4})", name)):       # Statement 01_27_26.pdf
        near = [d] if (d := parse_date("/".join(m.groups()) if len(m[1]) < 4 else "-".join(m.groups()), order)) else []
    return None, max(near or full, default=None)


def _stated(text, pattern, summary_only=False):
    """The amount beside a label such as 'Ending balance', on its line or the next one."""
    lines = text.splitlines()
    for n, l in enumerate(lines):
        if not (m := pattern.search(l)) or len(l) > 220:
            continue
        if found := re.findall(AMOUNT, l[m.end():]):
            return cents(found[0])
        # Headings over figures: take the one sitting under this label.
        below = next((x for x in lines[n + 1:n + 4] if x.strip()), "")
        if figures := list(re.finditer(AMOUNT, below)):
            return cents(min(figures, key=lambda f: abs((f.start() + f.end()) / 2 - (m.start() + m.end()) / 2))[0])
    return None


def _columns(line):
    """Where 'deposits', 'withdrawals' and 'balance' columns end, when a table has such a heading."""
    found = {}
    for sign, pattern in ((1, r"deposits?(/| and |/?\s?)(additions|credits)?|credits?\b|additions|money in"),
                          (-1, r"withdrawals?(/| and |/?\s?)(subtractions|debits)?|debits?\b|subtractions|money out|charges"), (0, r"balance")):
        if m := re.search(pattern, line, re.I):
            found[sign] = m.end()
    return found if {1, -1} <= found.keys() else None


def read_statement(pages, order="MDY", account_type=None, name="") -> Parsed | None:
    """Printed statements: lines that start with a date and end with an amount.

    Money in or out is decided by the best clue there is: a sign, the running balance, the
    column, the section heading. Whatever is left is guessed, and says so.
    """
    text = "\n".join(pages)
    card = account_type == "credit" or (account_type is None and bool(CARD.search(text)))
    start, closing = _period(text, order, name)
    year = int(closing[:4]) if closing else None
    opening_amount, closing_amount = _stated(text, OPENING), _stated(text, CLOSING)
    out = Parsed("statement", text=text, occurred_at=closing)

    def day(written):
        when = parse_date(written, order, year)
        if when and closing and when > closing and not re.search(r"\d{4}", written):
            when = parse_date(written, order, year - 1)         # December rows on a January statement
        return when

    direction, columns, running, used = None, None, None if card else opening_amount, False
    weak = []                                                   # rows whose direction came from a heading or a column
    found = list(_rows_of(pages))
    doubles = sum(bool((m := ROW.match(r)) and m[4] and re.search(r"[A-Za-z]{3}", re.sub(DAY, " ", m[2]))) for _, _, r in found)
    singles = sum(bool((m := ROW.match(r)) and not m[4]) for _, _, r in found)
    for p, line_no, raw in found:
        m = ROW.match(raw)
        if not m or len(re.findall(r"[A-Za-z]", re.sub(DAY, " ", m[2]))) < 2:
            checks = [] if card else list(CHECKS.finditer(raw))
            for part, c in enumerate(checks):
                when, amount = day(c[2] or c[3]), cents(c[5])
                if when and amount:
                    out.claims.append(Claim("bank", when, -abs(amount), f"Check {c[1] or c[4]}", line_no=line_no, page=p, part=part, confidence=.85))
                    running = running - abs(amount) if running is not None else None
            if not checks and not m:
                if columns and not used and MONEY.search(raw):
                    columns = None                              # that heading was for a summary, not for the rows
                if raw.strip() and len(raw.strip()) < 110 and not MONEY.search(raw):
                    if cols := _columns(raw):
                        columns, used = cols, False
                    elif len(raw.strip()) < 60 and (OUT.search(raw) or IN.search(raw)):
                        direction = -1 if OUT.search(raw) else 1
            continue
        label = m[2]
        if OPENING.search(label) or CLOSING.search(label) or DAILY.search(label) or re.match(r"(sub)?total\b", label, re.I):
            continue
        when, first, last = day(m[1]), m[3], m[4]
        if not when or cents(first) is None:
            continue
        end = m.end(3)
        if last and running is not None and abs(cents(last) - running) != abs(cents(first)) and doubles <= singles / 2 and not (columns and 0 in columns):
            label, first, last, end = f"{label} {first}", last, None, m.end(4)       # a number in the name, not a balance
        amount, balance = cents(first), cents(last) if last else None
        size, sign, sure, used = abs(amount), None, .85, True
        mark = first.strip()[-2:].upper()
        if card:                                                # on a card, plain amounts are purchases
            sign = 1 if amount < 0 or mark == "CR" or (direction == 1 and re.search(r"payment|credit|refund", label, re.I)) else -1
        elif mark in ("CR", "DR"):
            sign = 1 if mark == "CR" else -1
        elif amount < 0:
            sign = -1
        elif "+" in first:
            sign = 1
        if sign is None and balance is not None and running is not None and abs(balance - running) == size:
            sign, sure = (1 if balance > running else -1), .95
        inferred = sign is None
        if sign is None and columns and not (last is None and 0 in columns and abs(end - columns[0]) < min(abs(end - columns[1]), abs(end - columns[-1]))):
            sign = min((1, -1), key=lambda k: abs(end - columns[k]))
        if sign is None and direction is not None:
            sign = direction
        guessed = sign is None
        amount = size * (sign or -1)
        if not card:
            running = balance if balance is not None else running + amount if running is not None else None
        claim = Claim("bank", when, amount, re.sub(r"\s+", " ", label).strip(), line_no=line_no, page=p, confidence=.5 if guessed else sure,
                      extra={"direction_guessed": True} if guessed else {})
        out.claims.append(claim)
        if inferred and not guessed:
            weak.append(claim)
    if len(out.claims) < 2 and not (out.claims and closing_amount is not None):
        return None
    if closing and closing_amount is not None:
        owed = -1 if card else 1
        first = start or min(c.date for c in out.claims)
        before = (date.fromisoformat(first) - timedelta(days=1)).isoformat()
        if opening_amount is not None:
            settled = _settle_guesses(out.claims, weak, (closing_amount - opening_amount) * owed)
            out.balances.append({"as_of": before, "amount": opening_amount * owed, "account_key": None})
        out.balances.append({"as_of": closing, "amount": closing_amount * owed, "account_key": None})
    notes, guessed = [], sum(bool(c.extra.get("direction_guessed")) for c in out.claims)
    if len(out.balances) == 2:
        off = out.balances[1]["amount"] - out.balances[0]["amount"] - sum(c.amount for c in out.claims)
        notes.append("The rows add up to the closing balance." if not off else f"The rows miss the closing balance by {abs(off) / 100:,.2f}, so something was misread or skipped. "
                     "Open the document's page to see what could explain it.")
        if not off and settled:
            notes.append(f"The balances showed that {settled} row(s) went the other way than they first looked.")
        openings = {cents(x) for l in text.splitlines() if (m := OPENING.search(l)) for x in re.findall(AMOUNT, l[m.end():])[:1]}
        if off and len(openings) > 1:
            notes.append("It states more than one opening balance, so it may cover several accounts.")
    elif not out.balances:
        notes.append("No opening and closing balance were found. You can type them in on the document's page.")
    if guessed:
        notes.append(f"{guessed} row(s) didn't say money in or out; treated as out. Check the sign.")
    out.note = " ".join(notes) or None
    return out


def _rows_of(pages):
    """(page, line number, text), with a description that wraps onto the next lines joined to its amount."""
    n = 0
    for p, page in enumerate(pages, start=1):
        lines = page.splitlines() or [""]
        for k, raw in enumerate(lines):
            if STARTS.match(raw) and not MONEY.search(raw):
                joined = raw.rstrip()
                for after in lines[k + 1:k + 4]:
                    if not after.strip():
                        continue
                    if STARTS.match(after) or OPENING.search(after) or CLOSING.search(after) or re.match(r"\s*(sub)?total\b", after, re.I):
                        break
                    # Keep the amount where it stood, so its column still tells which way it went.
                    gap = len(after) - len(after.lstrip())
                    joined = joined + " " + after.strip() if gap <= len(joined) else joined.ljust(gap) + after.strip()
                    if MONEY.search(after):
                        raw = joined if ROW.match(joined) else raw
                        break
            yield p, n + k + 1, raw
        n += len(lines)


def _settle_guesses(claims, weak, change):
    """Use the balances to settle directions: every unstated one, and at most one that a heading or column suggested.

    Applied only when exactly one combination makes the statement add up. Returns how many were changed.
    """
    off = change - sum(c.amount for c in claims)
    unsure = [c for c in claims if c.extra.get("direction_guessed")]
    if len(unsure) > 12:
        return 0
    fits = [(pick, None) for pick in range(1 << len(unsure)) if sum(-2 * c.amount for n, c in enumerate(unsure) if pick >> n & 1) == off]
    if not fits and off and len(unsure) <= 6:
        fits = [(pick, w) for w in weak for pick in range(1 << len(unsure))
                if -2 * w.amount + sum(-2 * c.amount for n, c in enumerate(unsure) if pick >> n & 1) == off]
    if len(fits) != 1:
        return 0
    pick, other = fits[0]
    turned = [c for n, c in enumerate(unsure) if pick >> n & 1] + ([other] if other else [])
    for c in turned:
        c.amount, c.confidence = -c.amount, .9
    for c in unsure:
        c.confidence = .9
        del c.extra["direction_guessed"]
    return len(turned)


def read_document(pages, order="MDY", fallback_date=None, account_type=None, name="") -> Parsed:
    text = "\n".join(pages)
    found = read_statement(pages, order, account_type, name) or read_receipt(text, order, fallback_date)
    if found:
        return found
    when = next((d for m in DATE.finditer(text) if (d := parse_date(m[0], order))), fallback_date)
    return Parsed("document", text=text, occurred_at=when, status="read" if text.strip() else "unread",
                  note=None if text.strip() else "No text could be read from this file.")
