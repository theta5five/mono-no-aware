"""Receipts and printed statements, from PDF text or OCR."""
import hashlib
import io
import re
import subprocess
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

from . import details, pay, structure, what
from .base import MONEY, Claim, Parsed, cents, parse_date

DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b|\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|"
                  r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+\d{1,2},?\s+\d{4}\b", re.I)
AT_END = re.compile(rf"^(.*?)\s*({MONEY.pattern})\s*[A-Z]{{0,2}}$")
TOTAL = re.compile(r"\b(grand total|total due|amount due|amount paid|total sale|fuel total|total)\b", re.I)
NOT_ITEM = re.compile(r"\b(sub\s*-?total|total|tax|change|cash|visa|mastercard|amex|discover|debit|credit|tender|balance|"
                      r"amount|payment|auth|approved|card|points|you saved|savings)\b", re.I)


def ocr(path) -> str:
    from ..locate import ONE_THREAD
    try:
        return subprocess.run(["tesseract", str(path), "-", "--psm", "4"], capture_output=True, timeout=90, env=ONE_THREAD,
                              check=True, text=True, errors="replace").stdout
    except (FileNotFoundError, subprocess.SubprocessError):
        return ""


def ocr_layout(path) -> str:
    """Text of a scan with its columns kept: each word placed where it stands, as a text PDF would give it."""
    from ..locate import ocr_words
    from PIL import Image
    try:
        words = ocr_words(Image.open(path))
    except (FileNotFoundError, subprocess.SubprocessError, OSError):
        return ""
    if not words:
        return ""
    char = sorted((w[2] - w[0]) / max(1, len(w[4])) for w in words)[len(words) // 2] or 8
    out = []
    for line in structure.picture_lines(words):
        if not line["cells"]:
            out.append("")
            continue
        text = ""
        for x0, _, cell in line["cells"]:
            at = int(round(x0 / char))
            text = text + (" " * max(2 if text else 0, at - len(text))) + cell
        out.append(text)
    return "\n".join(out)


_texts, _reading = {}, threading.Lock()


def pdf_text(data: bytes) -> list[str]:
    """Text of each page. The last few are remembered: trying a box and then keeping it shouldn't recognise a scan twice."""
    stamp = hashlib.sha256(data).digest()
    with _reading:
        if stamp not in _texts:
            _texts[stamp] = _pdf_text(data)
            while len(_texts) > 8:
                _texts.pop(next(iter(_texts)))
        return list(_texts[stamp])


def _pdf_text(data):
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
        with ThreadPoolExecutor(4) as pool:
            return list(pool.map(lambda p: ocr_layout(p) or ocr(p), sorted(Path(tmp).glob("p*.png"))))


STREET = re.compile(r"\d+\s+(?:[A-Z]\.?\s+)?\w.*\b(?:st|street|ave|avenue|blvd|boulevard|rd|road|dr|drive|pkwy|parkway|hwy|highway|way|ln|lane)\b", re.I)


def read_receipt(text, order="MDY", fallback_date=None) -> Parsed | None:
    """None when there's no total, so the caller can treat it as something else."""
    lines = [re.sub(r"\s+", " ", l).strip() for l in text.splitlines()]
    total, total_at = None, None
    for i, l in enumerate(lines):
        if TOTAL.search(l) and not re.search(r"sub\s*-?total|total (number|items|savings|tax|saved|discount)|\btotal\b.*\bsavings\b", l, re.I):
            below = lines[i + 1] if i + 1 < len(lines) else ""
            found = MONEY.findall(l) or (MONEY.findall(below) if not re.search(r"savings|saved|discount|change", below, re.I) else [])      # the amount may stand on the next line, but not one with a name of its own
            if found:
                total, total_at = cents(found[-1]), i
    if not total:
        return None
    back = total < 0 and bool(re.search(r"\brefund|\breturn(ed)?\b(?! policy)", text, re.I))      # money given back, printed with a minus
    total = abs(total)
    merchant = next((l for l in lines if len(re.findall(r"[A-Za-z]", l)) >= 3 and not DATE.search(l)
                     and not re.match(r"(receipt|welcome|thank|invoice|order|store #|tel|phone|billing|shipping|delivery|pick ?up)\b", l, re.I)
                     and not STREET.match(l)), "Unknown")
    when = next((d for m in DATE.finditer(text) if (d := parse_date(m[0], order)) and "2000" < d <= f"{date.today().year + 1}"), None)
    items, tax, named = [], 0, None
    for l in lines[:total_at]:
        m = AT_END.match(l)
        if not m:
            named = l if len(re.findall(r"[A-Za-z]", l)) >= 3 else named
            continue
        label, price = m[1].strip(" .:"), cents(m[2])
        if (q := re.fullmatch(r"(\d{1,3})\s*[xX@]\s*[$€£]?[\d,.]+(?:\s*(?:ea|each))?", label)) and named:      # "2 @ 3.50   7.00", with the name on the line above
            items.append({"description": named, "quantity": float(q[1]), "amount": -price})
            named = None
        elif re.search(r"\btax\b", l, re.I) and not re.search(r"total", l, re.I):
            tax += abs(price)
            items.append({"description": label or "Tax", "quantity": None, "amount": -price})
        elif len(re.findall(r"[A-Za-z]", label)) >= 2 and not NOT_ITEM.search(label):
            q = re.match(r"(\d{1,2})\s*[xX@]?\s+(?=[A-Za-z])", label)
            items.append({"description": label[q.end():] if q else label, "quantity": float(q[1]) if q else None,
                          "amount": -price})
    if back:
        items = [{**i, "amount": abs(i["amount"])} for i in items]
    adds_up = bool(items) and abs(sum(i["amount"] for i in items)) == total
    extra = {"adds_up": adds_up}
    if g := re.search(r"(\d+\.\d{2,3})\s*(?:gal|gallons)\b|\b(?:gallons|gal)\b\.?:?\s*(\d+\.\d{2,3})", text, re.I):
        extra["gallons"] = float(g[1] or g[2])
    notes = []
    if not when:
        notes.append("No date found on the receipt" + ("; used the photo's date." if fallback_date else "; used today's date."))
    if items and not adds_up:
        notes.append("The lines read don't add up to the total, so some may be misread.")
    out = Parsed("receipt", text=text, occurred_at=when or fallback_date, note=" ".join(notes) or None)
    out.claims.append(Claim("receipt", when or fallback_date or date.today().isoformat(), total if back else -total, merchant[:80],
                            line_no=total_at + 1, confidence=.9 if adds_up and when else .6, extra=extra, lines=items))
    if o := re.search(r"\b(?:odometer|mileage|odo)\b[^\d\n]{0,12}(\d{1,3},?\d{3})\b\s*(km)?", text, re.I):
        out.readings.append((when or fallback_date or date.today().isoformat(), "odometer_km",
                             int(o[1].replace(",", "")) * (1 if o[2] else 1.609344)))
    return out


AMOUNT = rf"(?:{MONEY.pattern})(?:\s?(?:CR|DR|cr|dr)\b)?"
DAY = r"\d{1,2}[/-]\d{1,2}(?:[/-]\d{2,4})?|[A-Za-z]{3}\.? \d{1,2}(?:, \d{4})?|\d{4}-\d{2}-\d{2}"
ROW = re.compile(rf"^\s*({DAY})\s+(?:(?:{DAY})\s+)?(.+?)\s+({AMOUNT})(?:\s+({AMOUNT}))?\s*$")
ENDS = re.compile(r"\.\d{2}\)?-?(?:\s?(?:CR|DR|cr|dr))?$")


def row_of(line):
    """ROW, tried only on lines that end with an amount: the others can't match, and finding that out is slow."""
    line = line.rstrip()
    return ROW.match(line) if ENDS.search(line, max(0, len(line) - 9)) else None


ANY_DATE = DATE.pattern + r"|\b\d{1,2}/\d{1,2}\b"
PERIOD = re.compile(rf"({DATE.pattern}|\b\d{{1,2}}/\d{{1,2}}\b|\b[A-Z][a-z]+ \d{{1,2}}\b)\s*(?:through|thru|to|-|–|—)\s*({DATE.pattern})", re.I)
OPENING = re.compile(r"\b(beginning|opening|previous|starting|prior) (statement )?balance|balance (brought )?forward|balance last statement", re.I)
CLOSING = re.compile(r"\b(ending|closing|new|current) (statement )?balance|balance this statement", re.I)
DAILY = re.compile(r"daily (ending |ledger |account )?balance", re.I)
CHECKS = re.compile(rf"(?:^|\s)(?:(\d{{3,6}})\s?[*^]?\s+({DAY})|({DAY})\s+(\d{{3,6}})\s?[*^]?)\s+({AMOUNT})(?=\s|$)")
STARTS = re.compile(rf"^\s*(?:{DAY})\s+\S")
TITLE = re.compile(r"transaction|summary|history|information|activity|account|details|checks|reminder|notice", re.I)
CARD = re.compile(r"minimum payment|credit limit|credit access line|payment due date", re.I)
OUT = re.compile(r"withdrawal|purchases|debits|checks paid|fees|payments? (and other )?(debits|made)|money out|subtractions", re.I)
IN = re.compile(r"deposits|credits|money in|payments? (received|and (other )?credits)|additions", re.I)


ON = re.compile(rf"\s*(?:on|as of|at|:|,|-|\()?\s*({DATE.pattern}|\d{{1,2}}/\d{{1,2}}(?![\d/])|[A-Z][a-z]{{2,8}}\.? \d{{1,2}}(?:,? \d{{4}})?(?!\d))", re.I)


CYCLE = re.compile(r"\b(?:number of )?days in (?:the |this )?(?:statement |billing |dividend )?(?:cycle|period)\b[^\d\n]{0,60}(\d{1,3})\b(?![./-]\d)", re.I)


def _beside(text, pattern):
    """The date written right after a label, as in 'Beginning balance on 10/27'."""
    return next((d[1] for l in text.splitlines() if len(l) <= 220 and (m := pattern.search(l)) and (d := ON.match(l, m.end()))), None)


def _in_year(written, order, dates):
    """A date that may lack its year. The year comes from the full dates printed around it."""
    if when := parse_date(written, order):
        return when
    today = date.today()
    recent = [d for d in dates if d <= (today + timedelta(days=90)).isoformat()]
    recent = [date.fromisoformat(d) for d in recent if int(d[:4]) >= int(max(recent)[:4]) - 1]
    options = [date.fromisoformat(d) for y in {d.year + n for d in recent for n in (-1, 0, 1)} or {today.year, today.year - 1} if (d := parse_date(written, order, y))]
    if not recent:
        return max((o for o in options if o <= today), default=None)
    return min(options, key=lambda o: min(abs((o - d).days) for d in recent), default=None)


def _period(text, order, name, hint=None):
    """First and last day covered. The dates written on the balances themselves come first."""
    start, closing = _printed_period(text, order, name)
    opened, ended = _beside(text, OPENING), _beside(text, CLOSING)
    named = re.search(r"(\d{1,4})[ _.-]?(\d{2})[ _.-]?(\d{2,4})", name)
    dates = [d for m in DATE.finditer(text) if (d := parse_date(m[0], order))] + ([hint] if hint else [])
    if not dates and named and (d := parse_date("/".join(named.groups()) if len(named[1]) < 4 else "-".join(named.groups()), order)):
        dates = [d]
    if ended and (d := _in_year(ended, order, dates)):
        closing = str(d)
        start = start if start and 0 <= (date.fromisoformat(closing) - date.fromisoformat(start)).days <= 100 else None
    if opened and closing:
        first = parse_date(opened, order, int(closing[:4]))
        if first and first > closing:
            first = parse_date(opened, order, int(closing[:4]) - 1)
        if first and (date.fromisoformat(closing) - date.fromisoformat(first)).days <= 100:
            start = first
    if closing and not start and (m := CYCLE.search(text)) and 5 <= int(m[1]) <= 100:
        start = (date.fromisoformat(closing) - timedelta(days=int(m[1]) - 1)).isoformat()
    return start, closing


def _printed_period(text, order, name):
    """First and last day, from a range such as '10/27/2026 - 11/25/2026' or the dates near the word statement."""
    m = re.search(rf"\bstatement (?:closing |ending )?date\b\s*:?\s*({DATE.pattern})", text, re.I)
    labelled = parse_date(m[1], order) if m else None
    for m in PERIOD.finditer(text):
        end = parse_date(m[2], order)
        if not end:
            continue
        start = parse_date(m[1], order, int(end[:4]))
        if start and start > end:
            start = parse_date(m[1], order, int(end[:4]) - 1)
        if start and labelled and start > labelled:         # an offer's dates, not the statement's
            continue
        if start and 5 <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= 100:
            return start, end
    if labelled:
        return None, labelled                               # notices on later pages may name later dates
    near = [d for line in text.splitlines() if re.search(r"closing|ending|statement|as of", line, re.I) and not re.search(r"\b(next|previous|prior|last|due)\b", line, re.I)
            for m in DATE.finditer(line) if (d := parse_date(m[0], order))]
    full = [d for m in DATE.finditer(text) if (d := parse_date(m[0], order))]
    if not near and (m := re.search(r"(\d{1,4})[ _.-](\d{1,2})[ _.-](\d{2,4})", name)):       # Statement 01_27_26.pdf
        near = [d] if (d := parse_date("/".join(m.groups()) if len(m[1]) < 4 else "-".join(m.groups()), order)) else []
    return None, max(near or full, default=None)


def _stated(text, pattern):
    """The amount beside a label such as 'Ending balance', on its line or the next one."""
    return next(_every_stated(text, pattern), None)


def _every_stated(text, pattern):
    """That amount from each place it is printed: statements often repeat a balance, and one copy may be misread."""
    lines = text.splitlines()
    for n, l in enumerate(lines):
        if not (m := pattern.search(l)) or len(l) > 220:
            continue
        if found := re.findall(AMOUNT, l[m.end():]):
            yield cents(found[0])
            continue
        if len(found := re.findall(AMOUNT, l[:m.start()])) == 1:         # the balance column stands before the words
            yield cents(found[0])
            continue
        # Headings over figures: take the one sitting under this label.
        below = next((x for x in lines[n + 1:n + 4] if x.strip()), "")
        if figures := list(re.finditer(AMOUNT, below)):
            yield cents(min(figures, key=lambda f: abs((f.start() + f.end()) / 2 - (m.start() + m.end()) / 2))[0])


def _slip(a, b):
    """Whether two figures differ as a misreading does: one digit lost, added or changed."""
    a, b = sorted((str(abs(a)), str(abs(b))), key=len)
    if len(a) == len(b):
        return sum(x != y for x, y in zip(a, b)) == 1
    return len(b) - len(a) == 1 and any(b[:n] + b[n + 1:] == a for n in range(len(b)))


def _other_ends(text, opening, closing):
    """The two balances again, with one of them as it is printed elsewhere on the statement: [(opening, closing, what to say)].

    Only copies that differ by a digit: any other figure is another balance, and using it could hide rows that were missed.
    """
    if None in (opening, closing):
        return []
    say = lambda name, was, now: (f"Under “{name}”, {abs(was) / 100:,.2f} was read in one place and {abs(now) / 100:,.2f} in another. "
                                  f"The rows only fit {abs(now) / 100:,.2f}, so that is used")
    text = "\n".join("" if re.search(r"forward", l, re.I) else l for l in text.splitlines())      # carried over between pages
    lasts, firsts = (dict.fromkeys(v for v in _every_stated(text, p) if v is not None) for p in (CLOSING, OPENING))
    return [(opening, v, say("Ending balance", closing, v)) for v in lasts if _slip(v, closing)] + [(v, closing, say("Beginning balance", opening, v)) for v in firsts if _slip(v, opening)]


def fit_stated(parsed):
    """After the rows changed: where they miss a balance that is printed twice, take the copy they do lead to."""
    lines = parsed.text.splitlines()
    for key in dict.fromkeys(b["account_key"] for b in parsed.balances):
        ends, mine = [b for b in parsed.balances if b["account_key"] == key], [c.amount for c in parsed.claims if c.account_key == key]
        if len(ends) != 2 or not mine or ends[1]["amount"] - ends[0]["amount"] == sum(mine):
            continue
        part = next((s["lines"] for s in parsed.sections or [] if s["key"] == key and s.get("lines")), (1, len(lines)))
        sign = -1 if ends[0]["amount"] < 0 or ends[1]["amount"] < 0 else 1
        fits = [t for t in _other_ends("\n".join(lines[part[0] - 1:part[1]]), *(b["amount"] * sign for b in ends)) if (t[1] - t[0]) * sign == sum(mine)]
        if len(fits) == 1:
            ends[0]["amount"], ends[1]["amount"] = fits[0][0] * sign, fits[0][1] * sign
            parsed.checks.append({"ok": None, "says": fits[0][2]})


def _outside(claims, start, closing, change):
    """Rows dated outside the period. Either they were bought earlier and count from its first day, or they aren't
    transactions at all (a reminder, an example). Only the balances can tell, so without them nothing is changed."""
    out = [c for c in claims if not start <= c.date <= closing]
    if not out:
        return 0
    if sum(c.amount for c in claims) == change:
        for c in out:
            c.extra["posted"] = start if c.date < start else closing
        return 0
    if sum(c.amount for c in claims if c not in out) == change:
        claims[:] = [c for c in claims if c not in out]
        return len(out)
    return 0


def _columns(line):
    """Where 'deposits', 'withdrawals' and 'balance' columns end, when a table has such a heading."""
    found = {}
    for sign, pattern in ((1, r"deposits?(/| and |/?\s?)(additions|credits)?|credits?\b|additions|money in"),
                          (-1, r"withdrawals?(/| and |/?\s?)(subtractions|debits)?|debits?\b|subtractions|money out|charges"), (0, r"balance")):
        if m := re.search(pattern, line, re.I):
            found[sign] = m.end()
    return found if {1, -1} <= found.keys() else None


def read_statement(pages, order="MDY", account_type=None, name="", period=None, rules=None, layout=None, by_table=True) -> Parsed | None:
    """Printed statements: lines that start with a date and end with an amount.

    Money in or out is decided by the best clue there is: a sign, the running balance, the
    column, the section heading. Whatever is left is guessed, and says so.
    """
    if rules is None:
        from ..reading import default
        rules = default()
    text = "\n".join(pages)
    about = _describe(text, 1)["type"]
    if by_table and layout is None:
        layout = structure.in_text(pages)[1]
    if by_table and not (account_type is None and CARD.search(text)):      # two ways to tell the columns: the one that adds up is right
        first = read_statement(pages, order, account_type, name, period, rules, layout, None)
        if first and len(first.balances) == 2 and not _adds_up(first) and layout and _adds_up(other := read_statement(pages, order, account_type, name, period, rules, layout, False)):
            return other
        return first
    if account_type is None and CARD.search(text):              # a card, or an account whose statement mentions a limit
        card, plain = (read_statement(pages, order, t, name, period, rules, layout) for t in ("credit", "plain"))
        likely, other = (plain, card) if about in ("checking", "savings") else (card, plain)
        return other if _adds_up(other) and not _adds_up(likely) else likely or other
    card = account_type == "credit"
    if layout is None:
        layout = structure.in_text(pages)[1]
    lines = text.splitlines()
    tabs = [t for t in {id(t): t for t in layout.values()}.values() if t["kind"] == "transactions" and any(r["n"] <= len(lines) and lines[r["n"] - 1].strip() for r in t["rows"])]
    owes = card or bool(tabs) and all(any(c["role"] == "principal" for c in t["columns"]) for t in tabs)      # a loan states what is owed, as a card does
    start, closing = _period(text, order, name, period and period[1])
    if period and not (start and closing):                      # one account's part: the dates may stand elsewhere
        start, closing = period
    year = int(closing[:4]) if closing else None
    opening_amount, closing_amount = _stated(text, OPENING), _stated(text, CLOSING)
    out = Parsed("statement", text=text, occurred_at=closing)

    def day(written):
        when = parse_date(written, order, year)
        if when and closing and when > closing and not re.search(r"\d{4}", written):
            when = parse_date(written, order, year - 1)         # December rows on a January statement
        return when

    kind = {about if account_type in (None, "plain") else account_type} - {None}
    heading, disputed = "", []                                  # disputed: rows where a rule and the layout disagree
    direction, columns, running, used = None, None, None if card else opening_amount, False
    weak = []                                                   # rows whose direction came from a heading or a column
    tabled = []                                                 # rows left out because of the kind of table they stand in
    found = list(_rows_of(pages))
    doubles = sum(bool((m := row_of(r)) and m[4] and re.search(r"[A-Za-z]{3}", re.sub(DAY, " ", m[2]))) for _, _, r in found)
    singles = sum(bool((m := row_of(r)) and not m[4]) for _, _, r in found)
    for p, line_no, raw in found:
        m = row_of(raw)
        if not m or len(re.findall(r"[A-Za-z]", re.sub(DAY, " ", m[2]))) < 2:
            checks = [] if card else list(CHECKS.finditer(raw))
            for part, c in enumerate(checks):
                when, amount = day(c[2] or c[3]), cents(c[5])
                if when and amount:
                    out.claims.append(Claim("bank", when, -abs(amount), f"Check {c[1] or c[4]}", line_no=line_no, page=p, part=part, confidence=.85))
                    running = running - abs(amount) if running is not None else None
            table, last_claim = layout.get(line_no), out.claims[-1] if out.claims else None
            pieces = structure.cells_of(raw)
            if (not checks and not m and table and table["kind"] == "transactions" and last_claim and last_claim.line_no in table["lines"]
                    and 0 < line_no - last_claim.line_no <= 2 and len(pieces) == 1 and not MONEY.search(raw) and not STARTS.match(raw)):
                where = {c["role"]: c for c in table["columns"]}
                if "description" in where and pieces[0][0] >= where["description"]["x0"] - 1 and pieces[0][1] <= where["description"]["x1"] + 2:
                    last_claim.merchant = f"{last_claim.merchant} {pieces[0][2]}"[:200]      # the name goes on under the row
                    continue
            if not checks and not m:
                if columns and not used and MONEY.search(raw):
                    columns = None                              # that heading was for a summary, not for the rows
                if raw.strip() and len(raw.strip()) < 110 and not MONEY.search(raw):
                    if len(raw.strip()) < 60 and not re.search(r"\d", raw) and (OUT.search(raw) or IN.search(raw) or TITLE.search(raw)):
                        heading = re.sub(r"\s+", " ", raw).strip()
                    if cols := _columns(raw):
                        columns, used = cols, False
                    elif len(raw.strip()) < 60 and (OUT.search(raw) or IN.search(raw)):
                        direction = -1 if OUT.search(raw) else 1
            continue
        label = m[2]
        when, first, last = day(m[1]), m[3], m[4]
        table, here, spans = layout.get(line_no), columns, {}
        if by_table is not False and table and {"in", "out"} <= {c["role"] for c in table["columns"]}:     # the table's own columns say more than a heading far above
            at = {c["role"]: c["x1"] for c in reversed(table["columns"])}
            here = {1: at["in"], -1: at["out"]} | ({0: at["balance"]} if "balance" in at else {})
            spans = {k: (c["x0"], c["x1"]) for c in reversed(table["columns"]) for k, role in ((1, "in"), (-1, "out"), (0, "balance")) if c["role"] == role}
        if not when or cents(first) is None:
            continue
        end = m.end(3)
        if last and running is not None and abs(cents(last) - running) != abs(cents(first)) and doubles <= singles / 2 and not (here and 0 in here):
            label, first, last, end = f"{label} {first}", last, None, m.end(4)       # a number in the name, not a balance
        amount, balance = cents(first), cents(last) if last else None
        size, sign, sure = abs(amount), None, .85
        stands = [k for k, (a, b) in spans.items() if min(end, b) - max(m.start(3), a) > 0] if end == m.end(3) else []      # the column it stands in, before the nearest edge
        nearest = lambda: stands[0] if len(stands) == 1 and stands[0] else min((1, -1), key=lambda k: abs(end - here[k]))
        row = {"row": re.sub(r"\s+", " ", label).strip(), "heading": heading, "amount": size, "kind": kind, "line": line_no, "page": p, "date": when,
               "table": table["title"] if table else "", "table_kind": table["kind"] if table else "none"}
        out.seen.append(row)
        rule = rules.row(row)
        did = rule and {"rule": rule["id"], "does": rule["does"], "line": line_no, "page": p, "date": when, "amount": size, "text": row["row"], "key": None}
        if rule and rule["does"] == "skip":
            out.applied.append(did)
            if table and table["kind"] in structure.SKIPPED:
                guess = nearest() if here and {1, -1} <= here.keys() else None
                tabled.append((Claim("bank", when, size, re.sub(r"\s+", " ", label).strip(), line_no=line_no, page=p, confidence=.6), guess, did))
            continue
        used, told = True, {"in": 1, "out": -1}.get(rule and rule["does"])
        mark = first.strip()[-2:].upper()
        if card:                                                # on a card, plain amounts are purchases
            sign = 1 if amount < 0 or mark == "CR" or (direction == 1 and re.search(r"payment|credit|refund", label, re.I)) else told or -1
            if told and sign != told:
                told = None
        elif mark in ("CR", "DR"):
            sign = 1 if mark == "CR" else -1
        elif amount < 0:
            sign = -1
        elif "+" in first:
            sign = 1
        if sign is None and balance is not None and running is not None and abs(balance - running) == size:
            sign, sure = (1 if balance > running else -1), .95
        inferred = sign is None
        if sign is None and here and not (last is None and 0 in here and abs(end - here[0]) < min(abs(end - here[1]), abs(end - here[-1])) and len(stands) != 1):
            sign = nearest()
        if sign is None and direction is not None:
            sign = direction
        printed = sign
        if inferred and told:                                   # a rule says more than the layout, unless the balances object
            sign = told
        guessed = sign is None
        amount = size * (sign or -1)
        if not card:
            running = balance if balance is not None else running + amount if running is not None else None
        claim = Claim("bank", when, amount, re.sub(r"\s+", " ", label).strip(), line_no=line_no, page=p, confidence=.5 if guessed else sure,
                      extra={"direction_guessed": True} if guessed else {})
        out.claims.append(claim)
        if told and told == sign and (inferred or card):
            out.applied.append(did)
        if inferred and told and printed and printed != told:
            disputed.append((claim, did))
        if inferred and not guessed:
            weak.append(claim)
    change = (closing_amount - opening_amount) * (-1 if owes else 1) if None not in (opening_amount, closing_amount) else None
    if (sum(c.amount for c in out.claims) != change if change is not None else not out.claims) and _by_columns(out, layout, day, card, rules, change):
        disputed, weak, tabled = [], [], []
    if change is not None and sum(c.amount for c in out.claims) != change:       # one copy of a balance may be misread
        ways = [(t, (t[1] - t[0]) * (-1 if owes else 1)) for t in _other_ends(text, opening_amount, closing_amount)]
        fits = [t for t, c in ways if out.claims and c == sum(x.amount for x in out.claims)]
        if not fits and (t := next((t for t, c in ways if c and _by_columns(out, layout, day, card, rules, c)), None)):
            fits, disputed, weak, tabled = [t], [], [], []
        if len(fits) == 1:
            opening_amount, closing_amount, said = fits[0]
            out.checks.append({"ok": None, "says": said})
    if len(out.claims) < 2 and not ((out.claims or out.applied) and closing_amount is not None) and not (period and (out.claims or None not in (opening_amount, closing_amount))):
        return None
    if disputed and None not in (opening_amount, closing_amount):
        off = (closing_amount - opening_amount) * (-1 if owes else 1) - sum(c.amount for c in out.claims)
        if off and off == sum(-2 * c.amount for c, _ in disputed):
            for c, did in disputed:
                c.amount = -c.amount
                out.applied.remove(did)
    strays = _outside(out.claims, start, closing, (closing_amount - opening_amount) * (-1 if owes else 1)) if None not in (start, closing, opening_amount, closing_amount) else 0
    if closing and closing_amount is not None:
        owed = -1 if owes else 1
        first = start or min((c.date for c in out.claims), default=closing)
        before = (date.fromisoformat(first) - timedelta(days=1)).isoformat()
        if opening_amount is not None:
            settled = _settle_guesses(out.claims, weak, (closing_amount - opening_amount) * owed)
            out.balances.append({"as_of": before, "amount": opening_amount * owed, "account_key": None} | ({} if start else {"guessed": True}))
        out.balances.append({"as_of": closing, "amount": closing_amount * owed, "account_key": None})
    notes, guessed = [], sum(bool(c.extra.get("direction_guessed")) for c in out.claims)
    if tabled and len(out.balances) == 2 and (off := out.balances[1]["amount"] - out.balances[0]["amount"] - sum(c.amount for c in out.claims)):
        tries = [[g or k for _, g, _ in tabled] for k in (-1, 1)]
        fit = next((t for t in tries if sum(k * c.amount for k, (c, _, _) in zip(t, tabled)) == off), None)
        if fit:                                                 # it only adds up with them, so they are transactions after all
            for k, (c, _, did) in zip(fit, tabled):
                c.amount *= k
                out.claims.append(c)
                out.applied.remove(did)
            out.claims.sort(key=lambda c: c.line_no or 0)
            notes.append(f"{len(tabled)} row(s) in a summary table were counted, because the statement only adds up with them.")
    if len(out.balances) == 2:
        off = out.balances[1]["amount"] - out.balances[0]["amount"] - sum(c.amount for c in out.claims)
        notes.append("The rows add up to the closing balance." if not off else f"The rows miss the closing balance by {abs(off) / 100:,.2f}, so something was misread or skipped. "
                     "Open the document's page to see what could explain it.")
        if not off and settled:
            notes.append(f"The balances showed that {settled} row(s) went the other way than they first looked.")
        openings = {cents(x) for l in text.splitlines() if (m := OPENING.search(l)) for x in re.findall(AMOUNT, l[m.end():])[:1]}
        if off and len(openings) > 1:
            notes.append("It states more than one opening balance, so it may cover several accounts.")
    if strays:
        notes.append(f"{strays} line(s) dated outside the statement's period were left out, because it adds up without them.")
    if not out.balances:
        notes.append("No opening and closing balance were found. You can type them in on the document's page.")
    if guessed:
        notes.append(f"{guessed} row(s) didn't say money in or out; treated as out. Check the sign.")
    out.note = " ".join(notes) or None
    return out


def _by_columns(out, layout, day, card, rules, change):
    """Rows read by their table's columns, for banks that print the description last or leave cells empty.

    Taken only when they lead from one balance to the other, or when nothing else was read and no balances can tell.
    """
    from ..regions import claims
    text, new, skipped, lines = out.text.splitlines(), [], [], set()
    for t in {id(t): t for t in layout.values()}.values():
        roles = {c["role"] for c in t["columns"]}
        if t["kind"] in structure.SKIPPED or "date" not in roles or not {"in", "out", "amount"} & roles:
            continue
        mine = [r for r in t["rows"] if r["n"] <= len(text) and text[r["n"] - 1].strip()]      # not another account's part
        got, left = claims({**t, "rows": mine}, day, card, {k: r["n"] for k, r in enumerate(mine)}, {}, rules)
        new += [c for c, _ in got]
        skipped += left
        lines |= {r["n"] for r in mine}
    every = new + [c for c in out.claims if c.line_no not in lines]      # nothing that was read elsewhere is dropped to make it fit
    if not new or (sum(c.amount for c in every) != change if change is not None else len(new) < 2) or {c.line_no for c in out.claims} - {c.line_no for c in every}:
        return False
    out.claims = sorted(every, key=lambda c: (c.line_no or 0, c.part))
    out.applied = [a for a in out.applied if a.get("line") not in lines] + skipped
    return True


def fit_opening(parsed):
    """When a statement doesn't say where it starts, its opening balance stands before its first row, whenever that row was found."""
    for b in parsed.balances:
        first = min((c.extra.get("posted") or c.date for c in parsed.claims if c.account_key == b["account_key"]), default=None)
        if b.get("guessed") and first and first <= b["as_of"]:
            b["as_of"] = (date.fromisoformat(first) - timedelta(days=1)).isoformat()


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
                        raw = joined if row_of(joined) else raw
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


HEADING = re.compile(r"account|acct|savings|checking|\bshare\b|money market|certificate|\bCD\b|credit card|line of credit|\bloan\b", re.I)
KINDS = [("credit", r"credit card|\bvisa\b|mastercard"), ("loan", r"\bloan\b|line of credit|mortgage"), ("savings", r"savings|money market|certificate|\bshare(?! draft)\b"), ("checking", r"checking|share draft|draft")]
NUMBER = re.compile(r"(?:loan(?= ?[*xX•]{2,}| (?:number|no\b|#))|account|acct|share|suffix|ending in|number|no\.?|#)[^\n\d]{0,30}([\dXx*•.\-]{0,24}\d{4})(?!\d|[./-]\d)", re.I)


def _adds_up(p):
    return bool(p) and len(p.balances) == 2 and p.balances[1]["amount"] - p.balances[0]["amount"] == sum(c.amount for c in p.claims)


def _only(pages, keep):
    """The same pages with every other line blanked, so line numbers still point at the right place.

    Blank means a space: an empty last line would be dropped, and every later number would slip.
    """
    out, n = [], 0
    for page in pages:
        lines = page.splitlines() or [""]
        out.append("\n".join((l or " ") if keep(n + k) else " " for k, l in enumerate(lines)))
        n += len(lines)
    return out


def _describe(text, n):
    top = [l for l in text.splitlines() if l.strip()][:14]
    kind = next((k for l in top for k, p in KINDS if re.search(p, l, re.I)), None)
    number = next((m[1][-4:] for l in top if (m := NUMBER.search(l))), None)
    return {"type": kind, "last4": number, "label": " ".join(filter(None, [(kind or "account").capitalize(), number or (None if kind else str(n))]))}


def _parts(pages):
    """Line ranges that each start with an opening balance of their own."""
    lines = [l for page in pages for l in (page.splitlines() or [""])]
    starts, amount, floor = [], None, 0
    for n, l in enumerate(lines):
        if not OPENING.search(l) or len(l) > 220:
            continue
        stated = _stated("\n".join(lines[n:n + 4]), OPENING)
        if stated is None or stated == amount:
            continue
        # The part begins at its heading, a few lines above, but below the previous part's last figure.
        begin = n
        for back in range(n - 1, max(floor, n - 15) - 1, -1):
            if back <= floor or (MONEY.search(lines[back]) and not HEADING.search(lines[back])):
                break
            if HEADING.search(lines[back]):
                begin = back
        starts.append(begin)
        amount, floor = stated, n
    return [(a, b) for a, b in zip(starts, [*starts[1:], len(lines)])]


def read_accounts(pages, order="MDY", account_type=None, name="", page_map=None, types=None, rules=None, layout=None) -> Parsed | None:
    """A printed statement, split by account when it covers several."""
    types, text = types or {}, "\n".join(pages)
    if layout is None:
        layout = structure.in_text(pages)[1]
    period = _period(text, order, name)
    if page_map:                                                # the user said which page is whose
        found, starts, n = [], [], 0
        for page in pages:
            size = len(page.splitlines() or [""])
            starts.append(range(n, n + size))
            n += size
        for account in dict.fromkeys(v for _, v in sorted(page_map.items(), key=lambda x: int(x[0])) if v):
            mine = {n for p, v in page_map.items() if v == account and int(p) <= len(starts) for n in starts[int(p) - 1]}
            only = _only(pages, mine.__contains__)
            part = read_statement(only, order, types.get(account), name, period, rules, layout)
            found.append((f"a{account}", _describe("\n".join(only), len(found) + 1) | {"account_id": account}, part or Parsed("statement")))
    else:
        whole = read_statement(pages, order, account_type, name, rules=rules, layout=layout)
        ranges, sound = _parts(pages), _adds_up(whole)
        if sound and len(ranges) < 2:
            return whole
        found = []
        for k, (a, b) in enumerate(ranges, start=1):
            only = _only(pages, range(a, b).__contains__)
            part = read_statement(only, order, types.get(f"s{k}"), name, period, rules, layout)
            if part and (part.claims or not any(p.balances and [x["amount"] for x in p.balances] == [x["amount"] for x in part.balances] for _, _, p in found)):
                found.append((f"s{k}", _describe("\n".join(only), k) | {"lines": (a + 1, b)}, part))
        if sound and not (len(found) > 1 and all(_adds_up(p) and p.claims for _, _, p in found)):
            return whole                                    # one account proves itself: split only when every part does
        if len(found) < 2 or not any(_adds_up(p) and p.claims for _, _, p in found):
            return whole
    out = Parsed("statement", text=text, occurred_at=period[1])
    labels = [d["label"] for _, d, _ in found]
    for k, (key, about, part) in enumerate(found):
        if labels.count(about["label"]) > 1:
            about["label"] += f" (part {k + 1})"
        out.sections.append({"key": key, **about})
        for c in part.claims:
            c.account_key = key
        out.claims += part.claims
        out.seen += part.seen
        out.checks += [c | {"says": f"{about['label']}: {c['says']}"} for c in part.checks]
        out.applied += [a | {"key": key} for a in part.applied]
        out.balances += [b | {"account_key": key} for b in part.balances]
    good = sum(_adds_up(p) for _, _, p in found)
    out.note = (f"It covers {len(found)} accounts. " if len(found) > 1 else "") + (
        "The rows add up for each." if good == len(found) else f"The rows add up for {good} of {len(found)}.")
    return out


LOOKS_LIKE_STATEMENT = [r"statement (period|date)|for the period", r"(beginning|opening|previous) balance", r"(ending|closing|new) balance", r"account (number|no)", r"page \d+ of \d+"]
READ_AS = what.KINDS


def page_starts(pages):
    """The number of the line each page starts at, counted through the whole text."""
    out, n = [], 1
    for page in pages:
        out.append(n)
        n += len(page.splitlines() or [""])
    return out


def read_document(pages, order="MDY", fallback_date=None, account_type=None, name="", page_map=None, types=None, rules=None, read_as=None, wrong=(), drawn=()) -> Parsed:
    """Whatever it is. `read_as` is what the user said it is; otherwise the print decides, and the reading that can be proven wins.

    wrong: kinds the user ruled out. drawn: tables the user marked on it, as regions.marked() gives them.
    """
    pages = [p.rstrip() for p in pages]
    text = "\n".join(pages)
    if rules:
        rules.begin(text, name)
    tables, layout = structure.in_text(pages)
    kinds = [t["kind"] for t in drawn]
    guesses = what.guess(text, tables, kinds, wrong)
    marked = bool({"transactions", "checks"} & set(kinds))
    statement_like = sum(bool(re.search(p, text, re.I)) for p in LOOKS_LIKE_STATEMENT) >= 2 or marked

    def bare(note):
        """A statement whose rows weren't found. Balances are kept when the user marked the rows, so those can be checked."""
        period = _period(text, order, name)
        out = Parsed("statement", text=text, occurred_at=period[1], note=note)
        first, last = _stated(text, OPENING), _stated(text, CLOSING)
        if marked and period[1] and None not in (first, last):
            owed = -1 if account_type == "credit" or (account_type is None and CARD.search(text)) else 1
            before = (date.fromisoformat(period[0] or period[1]) - timedelta(days=1)).isoformat()
            out.balances = [{"as_of": before, "amount": first * owed, "account_key": None} | ({} if period[0] else {"guessed": True}), {"as_of": period[1], "amount": last * owed, "account_key": None}]
        return out

    def attempt(kind):
        if kind == "statement":
            return read_accounts(pages, order, account_type, name, page_map, types, rules, layout) or (bare(NO_ROWS) if statement_like and not wrong else None)
        if kind == "receipt":
            return read_receipt(text, order, fallback_date)
        if kind == "paystub":
            theirs = {r["n"] for t in drawn for r in t["rows"]}
            return pay.read_paystub(text, [*drawn, *(t for t in tables if len(theirs & set(t["lines"])) * 2 < len(t["lines"]))], order, fallback_date)
        return pay.read_bill(text, order, fallback_date) if kind == "bill" else pay.read_tax(text, order, fallback_date) if kind == "tax" else None

    found, sure = None, what.plain(guesses)
    if read_as:
        found = attempt(read_as) if read_as != "document" else None
        if not found and read_as == "statement":
            found = bare("You said this is a statement, but no rows with a date and an amount were found. Draw a box around them under “What was pulled from where”, or type its balances below.")
    elif wrong or marked or {"items", "earnings", "deductions"} & set(kinds):      # the user corrected something: go down the list again
        for g in guesses:
            if not g["wrong"] and g["score"] and (found := attempt(g["kind"])):
                break
    elif sure in what.ALONE:
        found = attempt(sure)
    else:
        found = read_accounts(pages, order, account_type, name, page_map, types, rules, layout)
        if found and not found.balances and not statement_like and (other := read_receipt(text, order, fallback_date)) and other.claims[0].extra["adds_up"]:
            found = other                                   # its lines make up the total, which is proof; dated rows alone aren't
        if not found and not statement_like:
            found = read_receipt(text, order, fallback_date)
        if not found and statement_like:
            found = bare(NO_ROWS)
    if not found:
        when = next((d for m in DATE.finditer(text) if (d := parse_date(m[0], order))), fallback_date)
        found = Parsed("document", text=text, occurred_at=when, status="read" if text.strip() else "unread",
                       note=None if text.strip() else "No text could be read from this file.")
    if found.kind == "statement":                           # tables the user gave to another account only confuse the reading of the rest
        parts = {s["key"] for s in found.sections} or {"s1"}
        away = {r["n"] for t in drawn if t.get("part") and t["part"] not in parts for r in t["rows"] if r["n"]}
        if away and (rest := read_accounts(_only(pages, lambda n: n + 1 not in away), order, account_type, name, page_map, types, rules, layout)):
            rest.text, found = text, rest
    found.guesses, found.starts = guesses, page_starts(pages)
    found.tables = [{k: v for k, v in t.items() if k != "boxes"} for t in tables]
    if found.kind in what.ALONE:
        for d in found.details:
            d["page"] = sum(s <= (d["line"] or 1) for s in found.starts)
    else:
        found.details = details.extract(structure.text_lines(pages), tables, order)
    return found


NO_ROWS = ("It looks like a statement, but no rows with a date and an amount could be read. Draw a box around them under “What was pulled from where”, "
           "or say what else it is.")


def prove(parsed):
    """What shows that a reading is right, or that it can't be: [{ok: True, False, or None when nothing tells, says}]."""
    out = list(parsed.checks)
    if parsed.kind == "statement" and not parsed.holdings and not parsed.trades and not any(c.role == "copy" for c in parsed.claims):
        for key in dict.fromkeys(b["account_key"] for b in parsed.balances):
            ends = [b["amount"] for b in parsed.balances if b["account_key"] == key]
            name = next((s["label"] + ": " for s in parsed.sections if s["key"] == key), "")
            if len(ends) == 2:
                off = ends[1] - ends[0] - sum(c.amount for c in parsed.claims if c.account_key == key)
                out.append({"ok": not off, "says": name + ("The rows lead from the opening to the closing balance" if not off else f"The rows miss the closing balance by {abs(off) / 100:,.2f}")})
        if not parsed.balances:
            out.append({"ok": None, "says": "No opening and closing balance were found, so nothing proves the rows"})
        proven = any(c["ok"] for c in out) and not any(c["ok"] is False for c in out)
        for t in parsed.tables:
            # The balances prove the rows, so where the app's own columns don't fit, it's the columns that were seen wrong.
            sure = [c for c in t["checks"] if c["ok"] or not proven or t.get("by") == "you"]
            out += [{"ok": c["ok"], "table": t.get("by") != "you", "says": (f"“{t['title'][:50]}”: " if t["title"] else "") + c["says"]} for c in sure if t["kind"] in ("transactions", "checks")]
    elif parsed.kind == "receipt" and (mine := next((c for c in parsed.claims if c.role == "receipt"), None)):
        if mine.lines:
            ok = sum(l["amount"] for l in mine.lines) == mine.amount
            out.append({"ok": ok, "says": f"The {len(mine.lines)} lines add up to the total of {abs(mine.amount) / 100:,.2f}" if ok else f"The lines come to {abs(sum(l['amount'] for l in mine.lines)) / 100:,.2f}, but the total is {abs(mine.amount) / 100:,.2f}"})
        else:
            out.append({"ok": None, "says": f"Only the total of {abs(mine.amount) / 100:,.2f} was found, with no lines to check it against"})
    return out
