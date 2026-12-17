"""Receipts and printed statements, from PDF text or OCR."""
import io
import re
import subprocess
import tempfile
from datetime import date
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


ROW = re.compile(rf"^\s*(\d{{1,2}}[/-]\d{{1,2}}(?:[/-]\d{{2,4}})?|[A-Za-z]{{3}} \d{{1,2}}|\d{{4}}-\d{{2}}-\d{{2}})\s+"
                 rf"(?:\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?\s+)?(.+?)\s+({MONEY.pattern})(?:\s+({MONEY.pattern}))?\s*$")
OUT = re.compile(r"withdrawal|purchases|debits|checks paid|fees|payments? (and other )?(debits|made)|money out", re.I)
IN = re.compile(r"deposits|credits|money in|payments? (received|and (other )?credits)|additions", re.I)


def read_statement(pages, order="MDY") -> Parsed | None:
    """Printed statements: lines that start with a date and end with an amount."""
    text = "\n".join(pages)
    full = [d for m in DATE.finditer(text) if (d := parse_date(m[0], order))]
    closing = next((d for m in re.finditer(r"(?:closing|ending|statement|through|as of)[^\n]{0,60}", text, re.I)
                    for k in reversed(list(DATE.finditer(m[0]))) if (d := parse_date(k[0], order))), max(full, default=None))
    year = int(closing[:4]) if closing else None
    out = Parsed("statement", text=text, occurred_at=closing)
    direction, guessed, line_no = None, 0, 0
    for p, page in enumerate(pages, start=1):
        for raw in page.splitlines() or [""]:
            line_no += 1
            m = ROW.match(raw)
            if not m:
                if len(raw.strip()) < 60 and not MONEY.search(raw):
                    direction = -1 if OUT.search(raw) else 1 if IN.search(raw) else direction
                continue
            when = parse_date(m[1], order, year)
            if when and closing and when > closing and not re.search(r"\d{4}", m[1]):
                when = parse_date(m[1], order, year - 1)        # December rows on a January statement
            amount = cents(m[3])
            if not when or amount is None:
                continue
            confidence = .85
            if amount > 0 and "+" not in m[3]:
                if direction is None:
                    amount, confidence, guessed = -amount, .5, guessed + 1
                else:
                    amount *= direction
            out.claims.append(Claim("bank", when, amount, re.sub(r"\s+", " ", m[2]).strip(), line_no=line_no, page=p,
                                    confidence=confidence, extra={"direction_guessed": True} if confidence == .5 else {}))
    if len(out.claims) < 2:
        return None
    if b := re.search(rf"(?:ending|closing|new) balance[^\n]*?({MONEY.pattern})\s*$", text, re.I | re.M):
        if closing:
            out.balances.append({"as_of": closing, "amount": cents(b[1]), "account_key": None})
    if guessed:
        out.note = f"{guessed} row(s) didn't say money in or out; treated as out. Check the sign."
    return out


def read_document(pages, order="MDY", fallback_date=None) -> Parsed:
    text = "\n".join(pages)
    found = read_statement(pages, order) or read_receipt(text, order, fallback_date)
    if found:
        return found
    when = next((d for m in DATE.finditer(text) if (d := parse_date(m[0], order))), fallback_date)
    return Parsed("document", text=text, occurred_at=when, status="read" if text.strip() else "unread",
                  note=None if text.strip() else "No text could be read from this file.")
