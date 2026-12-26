"""CSV readers: bank and card exports, and OBD2 logs."""
import csv
import io
import re
from datetime import datetime

from . import coinbase, mint, schwab
from .base import Claim, Parsed, cents, guess_order, parse_date, parse_time

BANK_COLUMNS = {
    "date": r"^(transaction |trans\.? |booking )?date$|^date$|^posted date$|^posting date$",
    "posted": r"^post(ed|ing)? date$|^post date$",
    "merchant": r"^(description|payee|merchant|name|details|transaction description|memo|narrative|original description)$",
    "amount": r"^(amount|transaction amount|value)( \(?[a-z]{3}\)?)?$",
    "debit": r"^(debit|withdrawals?|money out|paid out|debit amount)$",
    "credit": r"^(credit|deposits?|money in|paid in|credit amount)$",
    "balance": r"^(balance|running balance|running bal\.?)$",
    "category": r"^category$",
}


def _rows(text):
    try:
        dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return list(csv.reader(io.StringIO(text), dialect))


def _find_columns(header):
    found = {}
    for i, cell in enumerate(header):
        name = re.sub(r"\s+", " ", cell.replace("_", " ").strip().lower())
        for key, pattern in BANK_COLUMNS.items():
            if key not in found and re.match(pattern, name):
                found[key] = i
                break
    if "date" not in found and "posted" in found:
        found["date"] = found["posted"]
    return found


def read_csv(text, account_type=None, order="MDY", name=""):
    table = _rows(text)
    if (at := coinbase.find(table)) is not None:
        return coinbase.read_coinbase(table, at, text)
    if (at := mint.find(table)) is not None:
        return mint.read_mint(table, at, text, order)
    if found := schwab.find(table):
        return (schwab.read_history if found[0] == "history" else schwab.read_positions)(table, found[1], text, name)
    for i, header in enumerate(table[:15]):
        lowered = " ".join(header).lower()
        if re.search(r"engine rpm|rpm|coolant|speed \(obd\)|odometer", lowered) and len(header) >= 2:
            return read_obd(header, table[i + 1:], text)
        cols = _find_columns(header)
        if {"date", "merchant"} <= cols.keys() and ({"amount"} <= cols.keys() or {"debit", "credit"} & cols.keys()):
            return _read_bank(table, i, cols, text, account_type, order)
    return Parsed("document", text=text, status="unread",
                  note="No date, description and amount columns found, so nothing was extracted.")


def _read_bank(table, header_at, cols, text, account_type, order):
    cell = lambda row, key: row[cols[key]].strip() if key in cols and cols[key] < len(row) else ""
    body = [(n, r) for n, r in enumerate(table[header_at + 1:], start=header_at + 2) if any(c.strip() for c in r)]
    order, certain = guess_order([cell(r, "date") for _, r in body], order)
    out, skipped, balances = Parsed("statement", text=text), 0, []
    for n, r in body:
        when = parse_date(cell(r, "date"), order)
        if "amount" in cols:
            amount = cents(cell(r, "amount"))
        else:
            debit, credit = cents(cell(r, "debit")), cents(cell(r, "credit"))
            amount = -abs(debit) if debit else (abs(credit) if credit else None)
        if not when or amount is None or not cell(r, "merchant"):
            skipped += 1
            continue
        out.claims.append(Claim("bank", when, amount, cell(r, "merchant"), line_no=n,
                                extra={k: v for k, v in {"category": cell(r, "category")}.items() if v}))
        if (b := cents(cell(r, "balance"))) is not None:
            balances.append((when, b))
    notes, flipped = [], False
    amounts = [c.amount for c in out.claims]
    if account_type == "credit" and "amount" in cols and amounts and sum(a > 0 for a in amounts) > len(amounts) * .7:
        for c in out.claims:
            c.amount = -c.amount
        flipped = True
        notes.append("This card export lists purchases as positive, so signs were flipped.")
    if balances:
        # Keep the end of the first and last day, so everything between can be checked against them.
        # Exports run newest-first or oldest-first; the day's end is its first or last row.
        newest_first, day_end = balances[0][0] > balances[-1][0], {}
        for when, b in reversed(balances) if newest_first else balances:
            day_end[when] = -b if flipped else b
        out.balances += [{"as_of": when, "amount": day_end[when], "account_key": None} for when in sorted({min(day_end), max(day_end)})]
    if skipped:
        notes.append(f"{skipped} row(s) had no usable date, description or amount.")
    if not certain and any("/" in cell(r, "date") for _, r in body):
        notes.append(f"Dates could be read two ways; used {'day/month' if order == 'DMY' else 'month/day'}.")
    out.occurred_at = max((c.date for c in out.claims), default=None)
    out.note = " ".join(notes) or None
    if not out.claims:
        out.status = "unread"
    return out


def _col(header, pattern):
    return next((i for i, h in enumerate(header) if re.search(pattern, h, re.I)), None)


def read_obd(header, body, text):
    """Torque, Car Scanner and similar: one row per sample."""
    idx = {
        "time": _col(header, r"^\s*(device time|gps time|time|timestamp|date)"),
        "speed": _col(header, r"speed \(obd\)|vehicle speed|^\s*speed"),
        "rpm": _col(header, r"rpm"),
        "coolant": _col(header, r"coolant"),
        "odometer": _col(header, r"odometer"),
        "lat": _col(header, r"latitude"), "lon": _col(header, r"longitude"),
        "codes": _col(header, r"dtc|fault|trouble"),
    }
    unit = lambda key: header[idx[key]].lower() if idx[key] is not None else ""
    kmh = 1.609344 if "mph" in unit("speed") or "mi/h" in unit("speed") else 1.0
    km = 1.609344 if re.search(r"mile|\bmi\b", unit("odometer")) else 1.0
    fahrenheit = re.search(r"°f|\bf\b|\(f\)", unit("coolant"))

    def num(row, key):
        try:
            return float(row[idx[key]])
        except (TypeError, ValueError, IndexError):
            return None

    out = Parsed("obd", text="\n".join(text.splitlines()[:40]))
    samples, codes = [], set()
    for r in body:
        at = parse_time(r[idx["time"]]) if idx["time"] is not None and idx["time"] < len(r) else None
        if not at:
            continue
        speed, coolant, odo = num(r, "speed"), num(r, "coolant"), num(r, "odometer")
        samples.append({"at": at, "kmh": speed * kmh if speed is not None else None, "rpm": num(r, "rpm"),
                        "coolant_c": (coolant - 32) * 5 / 9 if fahrenheit and coolant is not None else coolant,
                        "odometer_km": odo * km if odo else None})
        lat, lon = num(r, "lat"), num(r, "lon")
        if lat and lon:
            out.points.append((at, lat, lon))
        if idx["codes"] is not None and idx["codes"] < len(r):
            codes |= set(re.findall(r"\b[PCBU]\d{4}\b", r[idx["codes"]]))
    if not samples:
        out.status, out.note = "unread", "Looks like an OBD2 log, but no timestamps could be read."
        return out
    metres, prev = 0.0, None
    for s in samples:
        if prev and s["kmh"] is not None and prev["kmh"] is not None:
            seconds = (datetime.fromisoformat(s["at"]) - datetime.fromisoformat(prev["at"])).total_seconds()
            if 0 < seconds <= 60:                    # a longer gap means logging stopped
                metres += (s["kmh"] + prev["kmh"]) / 2 / 3.6 * seconds
        prev = s
    minutes = {}
    for s in samples:
        minutes.setdefault(s["at"][:16], []).append(s)
    top = lambda group, key: max((s[key] for s in group if s[key] is not None), default=None)
    series = [{"at": m, "kmh": top(g, "kmh"), "rpm": top(g, "rpm"), "coolant_c": top(g, "coolant_c")}
              for m, g in sorted(minutes.items())]
    out.trips.append({"started_at": samples[0]["at"], "ended_at": samples[-1]["at"], "distance_m": metres,
                      "data": {"samples": len(samples), "max_kmh": top(samples, "kmh"), "max_rpm": top(samples, "rpm"),
                               "max_coolant_c": top(samples, "coolant_c"), "codes": sorted(codes), "series": series}})
    if (last := next((s for s in reversed(samples) if s["odometer_km"]), None)):
        out.readings.append((last["at"], "odometer_km", last["odometer_km"]))
    out.occurred_at = samples[0]["at"]
    return out
