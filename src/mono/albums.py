"""Photos in chosen Immich albums: receipts, gas pumps and odometers, and whether what they say can be true.

That a photo is in an album says only that somebody put it there. What it shows is read from the photo, which car it was from the
miles that car must have had that day, and whether it was paid from the payments here. Photos taken together are judged together: a
pump with price, gallons and total, and an odometer that fits, back each other up. Nothing is recorded until the user takes it in.
"""
import re
import tempfile
import threading
import time
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

from . import car, display, immich, text, turned
from .continuity import LIVE
from .correlate import days_apart, similar
from .db import Conflict, connect, insert, now, one, rows, transaction, update
from .ingest.base import parse_date
from .ingest.paper import AT_END, DATE, NOT_ITEM, cents, ocr, read_receipt
from .ledger import KM
from .prefs import prefs
from .timeline import metres

TOGETHER = 45 * 60                              # seconds between photos of one stop
PAUSED = 10 * 60                                # seconds between two photos of one pump, the first taken when one tank was full
BESIDE = 1000                                   # metres, when both say where they were taken
SETTLING = 3600                                 # seconds Immich gets to read a new photo before the app tries by itself
SLACK = 800                                     # kilometres a car may have gone beyond what is usual for it
WIDE = 30000                                    # kilometres: a range this wide fits too many cars to prove one
REF = re.compile(r"[0-9a-fA-F-]{36}")
PUMP = re.compile(r"this sale|total sale|sale \$|price per gal|price/gal|\$/gal|\bgallons?\b|\bgals?\b|unleaded|octane|\bpump\b", re.I)
DASH = re.compile(r"\bodo(?:meter)?\b|\btrip\b|\bmph\b|km/h|\brpm\b|\bmpg\b|\bmiles?\b|\bmi\b|\brange\b|\bcruise\b|\bprnd", re.I)
PER_GALLON = (200, 900)                         # cents a gallon can cost, for telling which payment was for how many gallons
WITH_UNIT = re.compile(r"(?<![\d.$:/,-])(\d{1,3},\d{3}|\d{4,7})\s*(?:mi|miles|km)\b", re.I)
LABELLED = re.compile(r"\b(?:odo(?:meter)?|mileage)\b[^\d\n]{0,12}(\d{1,3}[, ]?\d{3}|\d{3,7})(?![\d.])", re.I)
BUSY = threading.Lock()


# Looking through the albums

def connected(conn, settings):
    """What Settings shows. Asks Immich nothing."""
    found, said = immich.saved(settings), {r["key"][7:]: r["value"] for r in rows(conn, "SELECT key, value FROM preference WHERE key LIKE 'immich.%'")}
    return {"address": found and found["address"], "problem": said.get("problem") or None, "looked": said.get("looked") or None, "extra": [p for p in said.get("extra", "").split(",") if p],
            "albums": rows(conn, "SELECT a.id, a.ref, a.name, a.asset_id, a.category, a.read_at, (SELECT COUNT(*) FROM album_snap x WHERE x.album_id=a.id) photos, "
                           "(SELECT COUNT(*) FROM album_snap x JOIN snap s ON s.id=x.snap_id WHERE x.album_id=a.id AND s.source_id IS NULL AND s.said='') waiting FROM album a ORDER BY a.name COLLATE NOCASE")}


def note(conn, key, value):
    old = one(conn, "SELECT id FROM preference WHERE key=?", f"immich.{key}")
    update(conn, "preference", old["id"], value=value) if old else insert(conn, "preference", key=f"immich.{key}", value=value)


def waiting(conn):
    return one(conn, "SELECT COUNT(*) n FROM snap WHERE source_id IS NULL AND said='' AND text IS NOT NULL")["n"]


def lines_of(words):
    """Words back into lines, top to bottom and left to right, as they stand in the picture."""
    out = []
    for w in sorted(words, key=lambda w: w["y0"] + w["y1"]):
        middle, tall = (w["y0"] + w["y1"]) / 2, w["y1"] - w["y0"]
        line = next((l for l in out[::-1][:4] if abs(l["middle"] - middle) < min(l["tall"], tall) / 2), None)
        if line:
            line["words"].append(w)
        else:
            out.append({"middle": middle, "tall": tall, "words": [w]})
    return "\n".join("  ".join(w["text"].strip() for w in sorted(l["words"], key=lambda w: w["x0"])) for l in out)


def _row(a, with_place):
    """What is kept of a photo, or None when Immich's answer makes no sense."""
    if not REF.fullmatch(str(a.get("id"))):
        return None
    exif = a.get("exifInfo") or {}
    try:
        ts = int(datetime.fromisoformat(a["fileCreatedAt"]).timestamp())
    except (KeyError, TypeError, ValueError):
        ts = None
    lat, lon = (exif.get("latitude"), exif.get("longitude")) if with_place else (None, None)
    return {"ref": a["id"], "name": Path(str(a.get("originalFileName") or "photo")).name[:200], "taken": str(a.get("localDateTime") or "")[:19], "ts": ts,
            "lat": lat if lon is not None else None, "lon": lon if lat is not None else None}


def _listed(conn, server, album):
    """Bring one album up to date: what is new in it, and what was taken out."""
    found, place = [], prefs(conn)["location"]
    for a in server.photos(album["ref"]):
        if (row := _row(a, place)) and not a.get("isTrashed"):
            found.append(row)
    with transaction(conn):
        if not one(conn, "SELECT id FROM album WHERE id=?", album["id"]):
            return                                  # taken off the list meanwhile
        here = set()
        for row in found:
            old = one(conn, "SELECT id FROM snap WHERE ref=?", row["ref"])
            here.add(snap := old["id"] if old else insert(conn, "snap", **row))
            conn.execute("INSERT OR IGNORE INTO album_snap (album_id, snap_id) VALUES (?,?)", (album["id"], snap))
        for x in rows(conn, "SELECT snap_id FROM album_snap WHERE album_id=?", album["id"]):
            if x["snap_id"] not in here:
                conn.execute("DELETE FROM album_snap WHERE album_id=? AND snap_id=?", (album["id"], x["snap_id"]))
        tidy(conn)
        update(conn, "album", album["id"], read_at=now())


def tidy(conn):
    """Photos in no album any more, unless they became a document or were turned down."""
    conn.execute("DELETE FROM snap WHERE source_id IS NULL AND said='' AND id NOT IN (SELECT snap_id FROM album_snap)")


def _read(server, photo):
    """(text, who read it), or None while Immich may still be at it."""
    if words := server.words(photo["ref"]):
        return lines_of(words), "immich"
    if photo["ts"] and time.time() - photo["ts"] < SETTLING:
        return None
    data, _ = server.picture(photo["ref"], big=True)
    with tempfile.NamedTemporaryFile(suffix=".img") as f:
        f.write(data)
        f.flush()
        return ocr(f.name).strip(), "own"


def look(conn, settings, seconds=8, fresh=True):
    """fresh: also ask what is in the albums now. Otherwise only go on reading. Returns {read, remaining}."""
    if not BUSY.acquire(timeout=seconds):
        raise Conflict("It is looking already. Try again in a moment.")
    try:
        until, server, read, tried = time.monotonic() + seconds, immich.connect(settings), 0, 0
        waits = 0
        if fresh:
            names = {a["ref"]: a["name"] for a in server.albums()}
            for album in rows(conn, "SELECT * FROM album ORDER BY id"):
                if album["ref"] in names:
                    conn.execute("UPDATE album SET name=? WHERE id=? AND name!=?", (names[album["ref"]], album["id"], names[album["ref"]]))
                    _listed(conn, server, album)
        for s in (todo := rows(conn, "SELECT * FROM snap WHERE text IS NULL AND said='' ORDER BY ts DESC")):
            if time.monotonic() > until:
                break
            try:
                got = _read(server, s)
            except immich.Refused:                  # gone since, or a picture that can't be made
                got = "", "own"
            tried += 1
            if got:
                read += 1
                conn.execute("UPDATE snap SET text=?, reader=? WHERE id=? AND text IS NULL", (*got, s["id"]))
        for s in rows(conn, "SELECT * FROM snap WHERE text IS NOT NULL AND digits IS NULL AND said='' AND source_id IS NULL ORDER BY ts DESC"):
            if (seen := shows(s, settings.date_order))["kind"] not in ("pump", "unclear") or seen["amount"] or len(s["text"].split()) > 25:
                continue                            # nothing missing that a display would tell
            if time.monotonic() > until:
                waits += 1
                continue
            try:
                found = " ".join(display.numbers(server.picture(s["ref"], big=True)[0]))
            except (immich.Refused, OSError, ValueError):
                found = ""
            read += 1
            conn.execute("UPDATE snap SET digits=? WHERE id=? AND digits IS NULL", (found, s["id"]))
        for s in rows(conn, "SELECT * FROM snap WHERE text IS NOT NULL AND turned IS NULL AND said='' AND source_id IS NULL ORDER BY ts DESC"):
            seen = shows(s, settings.date_order)
            if not (seen["kind"] == "unclear" or (seen["kind"] == "receipt" and not seen["amount"] and not seen["comes_to"])):
                continue
            if time.monotonic() > until:
                waits += 1
                continue
            good = lambda words: (x := shows(s | {"text": words, "digits": ""}, settings.date_order))["kind"] == "receipt" and x["amount"] and len(words.split()) >= 15
            try:
                words, degrees = turned.read(server.original(s["ref"], settings.max_upload_mb * 2**20), good)
            except (immich.Refused, OSError, ValueError):
                words, degrees = None, 0
            read += 1
            conn.execute("UPDATE snap SET turned=?, text=COALESCE(?, text), reader=CASE WHEN ? IS NULL THEN reader ELSE 'own' END WHERE id=? AND turned IS NULL", (degrees, words, words, s["id"]))
        note(conn, "looked", now()), note(conn, "problem", "")
        return {"read": read, "remaining": len(todo) - tried + waits}
    except (KeyError, TypeError, AttributeError) as e:
        raise Conflict("Immich answers in a way this app doesn't know. A new version may have changed something.") from e
    finally:
        BUSY.release()


def tend(settings):
    """Every so often while the app runs. What goes wrong is written down and shown."""
    with closing(connect(settings.db_path)) as conn:
        if not immich.saved(settings) or not one(conn, "SELECT id FROM album LIMIT 1"):
            return
        try:
            look(conn, settings, seconds=60)
        except Conflict as e:
            note(conn, "problem", str(e))


# What a photo shows

def sale(text):
    """(gallons, price, cents) where gallons times price is the amount, as on a pump or a gas receipt. Three numbers that multiply are no accident."""
    numbers = [(float(n), len(n.partition(".")[2])) for n in dict.fromkeys(re.findall(r"(?<![\d.,])\d{1,3}\.\d{2,3}(?![\d.])", text))]
    best = None
    for gallons, places in numbers:
        if places != 3 or not .3 <= gallons <= 60:
            continue
        for price, _ in numbers:
            if price == gallons or not 1 <= price <= 15:
                continue
            for total, exact in numbers:
                if exact == 2 and total not in (gallons, price) and any(abs(gallons * p - total) <= .015 for p in (price, price + .009)) and (not best or total > best[2] / 100):
                    best = gallons, price, round(total * 100)
    return best


def far(text):
    """Numbers that could be an odometer: those that say so, and the rest. A dash also has a speed scale, a range and a trip."""
    first = sorted((int(m[1].replace(",", "")) for m in WITH_UNIT.finditer(text)), reverse=True) or [n for m in LABELLED.finditer(text) if (n := int(re.sub(r"[, ]", "", m[1]))) >= 1000]
    rest = [int(n.replace(",", "")) for n in re.findall(r"(?<![\d.$:/,-])(\d{1,3},\d{3}|\d{3,7})(?![\d:/]|[.,-]\d)", text)]
    return list(dict.fromkeys(first)), list(dict.fromkeys(n for n in rest if n >= 100))


def shows(snap, order="MDY"):
    """{kind: receipt, pump, dash or unclear, and what was read}. Goes by the photo alone, never by its album."""
    words, day = re.sub(r"(\d{1,2}/\d{1,2}/20\d\d)(?=\d{1,2}:\d\d)", r"\1 ", snap["text"] or ""), snap["taken"][:10] or None      # a day and a time read as one
    digits = (snap.get("digits") or "").split()
    lines, fuel, paper = [l for l in words.splitlines() if l.strip()], sale(words), read_receipt(words, order, day)
    printed = next((d for m in DATE.finditer(words) if (d := parse_date(m[0], order)) and "2000" < d <= f"{date.today().year + 1}"), None)
    labelled, numbers = far(words)
    out = {"kind": "unclear", "amount": None, "merchant": None, "day": printed or day, "printed": printed, "gallons": fuel and fuel[0], "price": fuel and fuel[1], "for_fuel": fuel and fuel[2], "adds_up": False, "fuel": bool(fuel or PUMP.search(words)), "odometer": labelled, "numbers": numbers, "digits": digits, "pointed": True, "comes_to": None}
    if paper and (printed or len(lines) >= 8) or (fuel and printed):
        claim = paper.claims[0] if paper else None
        out |= {"kind": "receipt", "amount": abs(claim.amount) if claim else fuel[2], "merchant": claim.merchant if claim else next((l for l in lines if len(re.findall(r"[A-Za-z]", l)) >= 3), "Unknown").strip()[:80],
                "back": bool(claim and claim.amount > 0), "adds_up": bool(claim and claim.extra.get("adds_up")), "gallons": fuel[0] if fuel else claim.extra.get("gallons")}
    elif fuel or (PUMP.search(words) and not DASH.search(words)):
        out |= {"kind": "pump", "amount": fuel[2] if fuel else None}
        if not fuel:
            out["gallons"], out["pointed"] = gallons_of(words)
    elif paper:
        out |= {"kind": "receipt", "amount": abs(paper.claims[0].amount), "merchant": paper.claims[0].merchant, "back": paper.claims[0].amount > 0, "adds_up": paper.claims[0].extra.get("adds_up")}
    elif printed and len(lines) >= 8 and (sums := things(words)):
        out |= {"kind": "receipt", "comes_to": sums, "merchant": next((l.strip() for l in lines if len(re.findall(r"[A-Za-z]", l)) >= 3), "Unknown")[:80]}
    elif digits and not words.strip("\n .,£€$") or (digits and len(words.split()) < 5 and not labelled and any(len(n) in (4, 5) for n in digits)):
        out |= {"kind": "pump", "fuel": True}       # hardly any words, but a display with numbers. Which of them are the gallons is for the user to say
    elif (labelled or numbers) and (DASH.search(words) or len(words.split()) < 25):
        out["kind"] = "dash" if labelled or any(n >= 1000 for n in numbers) else "unclear"
    return out


def gallons_of(words):
    """(gallons, whether the point was seen). A pump shows three decimals, so four or five digits without a point still tell."""
    if found := next((float(n) for n in re.findall(r"(?<![\d.,])\d{1,2}\.\d{3}(?![\d.])", words) if .3 <= float(n) <= 60), None):
        return found, True
    bare = re.findall(r"(?<![\d.,$])\d{4,5}(?![\d.,])", words)
    return next((int(n) / 1000 for n in bare if 300 <= int(n) <= 60000), None), False


def things(words):
    """What the lines of a receipt come to, for one that prints no total."""
    return sum(cents(m[2]) for l in words.splitlines() if (m := AT_END.match(re.sub(r"\s+", " ", l).strip())) and not NOT_ITEM.search(m[1]) and not re.match(r"disc\b|discount", m[1], re.I) and "total" not in m[1].lower())


# Which car

def expected(seen, day):
    """{low, high, likely} in kilometres for an odometer on a day, from the readings around it. None without any."""
    if not seen:
        return None
    before, after, same = [r for r in seen if r["at"] < day], [r for r in seen if r["at"] > day], [r for r in seen if r["at"] == day]
    span = days_apart(seen[0]["at"], seen[-1]["at"])
    rate = (seen[-1]["km"] - seen[0]["km"]) / span if span >= 30 else None
    first, last = (before or same or after)[-1 if before or same else 0], (after or same or before)[0 if after or same else -1]
    out = {"low": first["km"], "high": last["km"], "likely": car._at(seen, day), "between": bool(before and after), "rate": rate}
    if not after:
        days = days_apart(last["at"], day)
        out |= {"high": last["km"] + (rate * 3 if rate else 240) * days + SLACK, "likely": last["km"] + (rate or 60) * days}
    if not before:
        days = days_apart(day, first["at"])
        out |= {"low": max(0, first["km"] - (rate * 3 if rate else 240) * days - SLACK), "likely": out["likely"] if same and after else max(0, first["km"] - (rate or 60) * days)}
    return out


def fits(cars, labelled, numbers, day):
    """{car: {value, low, high, likely, wide}} for every car one of these numbers could belong to that day."""
    out = {}
    for c in cars:
        want, unit = expected(c["seen"], day), KM[c["distance_unit"]]
        if not want:
            continue
        # A number that says it is the odometer is the odometer, so if it doesn't fit, no other number on the dash makes up for it.
        good = [n for n in labelled or numbers if want["low"] - unit <= n * unit <= want["high"] + unit]
        if good:
            best = min(good, key=lambda n: abs(n * unit - want["likely"]))
            out[c["id"]] = {"value": best, "low": round(want["low"] / unit), "high": round(want["high"] / unit), "likely": round(want["likely"] / unit), "wide": want["high"] - want["low"] > WIDE}
    return out


def fleet(conn):
    return [c | {"seen": car.readings(conn, c)} for c in rows(conn, "SELECT * FROM asset WHERE kind='car' ORDER BY id")]


# Photos that belong together

def _apart(a, b):
    """Seconds between two photos of one stop, or None when they can't be that."""
    if a["ts"] is None or b["ts"] is None:
        return None
    gap, placed = abs(a["ts"] - b["ts"]), None not in (a["lat"], b["lat"])
    if not placed and a["taken"] and b["taken"]:       # without a place a photo doesn't know its time zone either, so go by the clock it shows
        gap = abs((datetime.fromisoformat(a["taken"]) - datetime.fromisoformat(b["taken"])).total_seconds())
    if gap > TOGETHER or (placed and metres((a["lat"], a["lon"]), (b["lat"], b["lon"])) > BESIDE):
        return None
    return int(gap)


def _same_sale(a, b):
    """Two photos that show the same fill-up, however far apart they were taken: nobody pumps the same thousandth of a gallon twice in a day."""
    x, y = a["shows"], b["shows"]
    return bool(x["fuel"] and y["fuel"] and x["gallons"] and x["gallons"] == y["gallons"] and x["day"] == y["day"] and (not x["amount"] or not y["amount"] or x["amount"] == y["amount"]))


def _miles(photo):
    return next((n for n in photo["shows"]["odometer"] or photo["shows"]["numbers"] if n >= 1000), None)


def _is(photo, kind):
    photo["shows"] = photo["shows"] | {"kind": kind}


def stops(photos):
    """Photos of one fill-up side by side: its receipt, the pump and the dash. Everything else stands alone."""
    groups = [[p] for p in photos if p["shows"]["kind"] == "receipt" or p["shows"]["kind"] == "pump"]
    heads = [g for g in groups if g[0]["shows"]["kind"] == "receipt" and g[0]["shows"]["fuel"]]
    for g in heads[:]:
        if first := next((h for h in heads if h is not g and h[0]["shows"]["kind"] == "receipt" and h[0]["id"] < g[0]["id"] and _same_sale(h[0], g[0])), None):
            _is(g[0], "again")
            first.append(g[0])
            heads.remove(g), groups.remove(g)
    for g in sorted((g for g in groups if g[0]["shows"]["kind"] == "pump"), key=lambda g: -g[0]["shows"]["gallons"] if g[0]["shows"]["gallons"] else 0):      # the most gallons first: that is where the pump ended
        mine = g[0]["shows"]["gallons"]
        end = mine and next((h for h in groups if h is not g and h[0]["shows"]["kind"] == "pump" and (h[0]["shows"]["gallons"] or 0) >= mine and (h[0]["shows"]["gallons"] > mine or h[0]["id"] < g[0]["id"])
                             and (n := _apart(h[0], g[0])) is not None and n <= PAUSED and (h[0]["shows"]["gallons"] == mine or h[0]["taken"] > g[0]["taken"])), None)
        if end:
            _is(g[0], "again" if end[0]["shows"]["gallons"] == mine else "before")
            end.append(g[0])
            groups.remove(g)
    for g in [g for g in groups if g[0]["shows"]["kind"] == "pump"]:
        amount = g[0]["shows"]["amount"]
        near = [(0 if _same_sale(h[0], g[0]) else n, h) for h in heads if not any(x["shows"]["kind"] == "pump" for x in h) and ((n := _apart(h[0], g[0])) is not None or _same_sale(h[0], g[0])) and (amount is None or amount in (h[0]["shows"]["amount"], h[0]["shows"]["for_fuel"]))]       # another amount is another fill-up
        if near:
            min(near, key=lambda x: x[0])[1].extend(g)
            groups.remove(g)
    fills = [g for g in groups if g[0]["shows"]["kind"] == "pump" or g[0]["shows"]["fuel"]]
    for kind in ("dash", "unclear"):
        for p in sorted((p for p in photos if p["shows"]["kind"] == kind), key=lambda p: not p["shows"]["odometer"]):      # one that says it is the odometer goes first
            near = [(n, g) for g in fills if not any(x["shows"]["kind"] in ("dash", "unclear") for x in g) and (n := min((d for x in g if (d := _apart(x, p)) is not None), default=None)) is not None]
            twin = next((g for g in groups if kind == "dash" and any(x["shows"]["kind"] == "dash" and _miles(x) == _miles(p) and _apart(x, p) is not None for x in g)), None)
            if twin:
                p["shows"] = p["shows"] | {"kind": "again"}
                twin.append(p)
            elif near:
                min(near, key=lambda x: x[0])[1].append(p)
            else:
                groups.append([p])
    return groups


def payment(conn, amount, day, merchant=None):
    """Payments of exactly this amount from the days around, likeliest first."""
    found = rows(conn, f"SELECT i.id, i.date, i.amount, i.merchant, i.category, i.asset_id, EXISTS (SELECT 1 FROM link l JOIN record r ON r.id=l.record_id WHERE l.item_id=i.id AND l.status!='rejected' AND r.role='receipt') has_receipt "
                       f"FROM item i WHERE {LIVE} AND i.amount=? AND i.date BETWEEN ? AND ?", amount, (date.fromisoformat(day) - timedelta(days=1)).isoformat(), (date.fromisoformat(day) + timedelta(days=6)).isoformat())
    return sorted(found, key=lambda i: (-(similar(i["merchant"], merchant) if merchant else i["category"] == "Fuel"), abs(days_apart(day, i["date"])), i["id"]))[:5]


def filled_for(conn, day, gallons, digits):
    """The one gas payment this fill-up can be, when the pump's amount wasn't read: {payment, read: its amount is among the digits made out}, or None.

    Of several that could be it, only one whose amount was made out on the pump counts.
    """
    found = rows(conn, f"SELECT i.id, i.date, i.amount, i.merchant, i.category, i.asset_id, 0 has_receipt FROM item i WHERE {LIVE} AND i.category='Fuel' AND i.amount<0 AND i.date BETWEEN ? AND date(?,'+4 days') ORDER BY i.date, i.id", day, day)
    found = [i for i in found if not gallons or PER_GALLON[0] <= -i["amount"] / gallons <= PER_GALLON[1]]
    read = [i for i in found if str(-i["amount"]) in digits]
    if len(read) == 1:
        return {"payment": read[0], "read": True}
    same = [i for i in found if i["date"] == day]
    return {"payment": (same or found)[0], "read": False} if len(same or found) == 1 else None


def weigh(conn, group, cars, albums, currency):
    """One stop, what it says in all, which car, and every reason for and against."""
    by = {k: next((p["shows"] for p in group if p["shows"]["kind"] == k), None) for k in ("receipt", "pump", "before", "dash")}
    money = lambda cents: text.money(cents, currency)
    receipt, pump, dash = by["receipt"], by["pump"], by["dash"]
    matched, checks, say = False, [], lambda ok, text: checks.append({"ok": ok, "says": text})
    names, mine = {c["id"]: c["name"] for c in cars}, {i for p in group for i in p["albums"]}
    hints = sorted({albums[i]["asset_id"] for i in mine if albums[i]["asset_id"]})
    day = (receipt and receipt["day"]) or next((p["taken"][:10] for p in group if p["taken"]), None) or date.today().isoformat()
    main = receipt or pump
    amount = next((x["amount"] for x in (receipt, pump) if x and x["amount"]), None)
    gallons = next((x["gallons"] for x in (receipt, pump) if x and x["gallons"]), None)
    for_fuel = next((x["for_fuel"] for x in (receipt, pump) if x and x["for_fuel"]), None)
    fuel = bool(pump or gallons or (receipt and receipt["fuel"]))

    pump_digits, by_bank = [n for p in group for n in p["shows"]["digits"]], None
    if pump and not amount:
        by_bank = filled_for(conn, day, gallons, pump_digits)
        if by_bank:
            amount = -by_bank["payment"]["amount"]
        elif gallons:                               # no payment to go by yet: what was made out, if it could be the price of that many gallons
            could = {int(n) for n in pump_digits if len(n) in (4, 5) and int(n) != round(gallons * 1000) and PER_GALLON[0] <= int(n) / gallons <= PER_GALLON[1]}
            amount = could.pop() if len(could) == 1 else None
    guessed = bool(pump and amount and not by_bank and not for_fuel and not receipt)

    # The money
    rest = None
    if by["before"] and gallons and (more := round(gallons - by["before"]["gallons"], 3)) > 0:
        rest = {"gallons": more, "amount": round((for_fuel or amount) * more / gallons) if amount else None}
        say(None, f"The pump showed {by['before']['gallons']:.3f} gallons first and {gallons:.3f} in the end. If the last {more:.3f} gallons" + (f", {money(rest['amount'])}," if rest["amount"] else "") + " went into a can, say what they count as.")
    solid = bool(for_fuel or (receipt and receipt["adds_up"]))          # the amount is backed by something other than itself
    if for_fuel:
        say(True, f"Gallons times the price per gallon is {money(for_fuel)}" + ("." if for_fuel == amount else f", part of the {money(amount)} paid."))
    elif solid:
        say(True, "The lines add up to the total.")
    if receipt and pump and pump["amount"]:
        solid = True
        say(True, "The pump and the receipt show the same amount.")
    if receipt and receipt["printed"] and group[0]["taken"]:
        off = days_apart(receipt["printed"], group[0]["taken"])
        if off < -1:
            say(False, f"The day printed on it, {receipt['printed']}, is after the photo was taken. It may be misread.")
        elif off > 31:
            say(None, f"It is from {receipt['printed']}, and the photo was taken {off} days later.")
    elif receipt and not receipt["printed"]:
        say(None, "No date was found on it, so the day of the photo is used.")
    if receipt and receipt["comes_to"]:
        say(None, f"No total is printed on it. Its lines come to {money(receipt['comes_to'])}, perhaps before tax.")
        near = rows(conn, f"SELECT i.id, i.date, i.amount, i.merchant, i.category, i.asset_id, 0 has_receipt FROM item i WHERE {LIVE} AND i.amount BETWEEN ? AND ? AND i.date BETWEEN ? AND date(?,'+6 days')", -round(receipt["comes_to"] * 1.12), -receipt["comes_to"], day, day)
        near = [i for i in near if similar(i["merchant"], receipt["merchant"]) >= .6]
        amount = -near[0]["amount"] if len(near) == 1 else None
    if pump and not gallons:
        say(None, "The gallons couldn’t be read. Type in what the photo shows.")
    elif pump and not pump["pointed"]:
        say(None, f"The gallons were read without their point, as {gallons:.3f}. Compare them with the photo.")
    if by_bank:
        solid, best = True, by_bank["payment"]
        each = f", {money(round(amount / gallons))} a gallon" if gallons else ""
        say(True if by_bank["read"] or (gallons and best["date"] == day) else None, (f"{money(amount)} was made out on the pump, and paid to {best['merchant'][:40]} on {best['date']}" if by_bank["read"] else
            f"The amount on the pump couldn’t be read. The only gas payment that fits is {money(amount)} to {best['merchant'][:40]} on {best['date']}") + each + ".")
    elif guessed:
        say(None, f"The amount is the app’s own reading of the display, {money(round(amount / gallons))} a gallon. Compare it with the photo.")
    paid = [by_bank["payment"]] if by_bank else payment(conn, amount if receipt and receipt.get("back") else -amount, day, receipt and receipt["merchant"]) if amount else []
    if by_bank:
        matched = True
    elif paid:
        best = paid[0]
        solid = True
        alike = bool(receipt) and similar(best["merchant"], receipt["merchant"]) >= .6
        matched = alike or (fuel and best["category"] == "Fuel")
        say(True if matched else None, f"{money(amount)} was paid to {best['merchant'][:40]} on {best['date']}." + ("" if matched or not receipt else f" The receipt says {receipt['merchant'][:40]}."))
        if matched and not alike and receipt:
            receipt["merchant"] = best["merchant"][:80]         # what stands first on the paper isn't always the shop, and the bank knows its name
        if best["has_receipt"]:
            say(None, "That payment has a receipt already. This may be the same one.")
    elif amount:
        say(None, f"No payment of {money(amount)} around {day} is here yet. Its statement may still be missing.")
    elif main and not (receipt and receipt["comes_to"]):
        say(None, "The amount couldn’t be read." + (" Type in what the photo shows." if pump else ""))

    # The car
    fit = fits(cars, dash["odometer"], dash["numbers"], day) if dash else {}
    backed = [i for i, f in fit.items() if not f["wide"]]
    chosen, odometer = None, None
    if dash:
        known = [c for c in cars if c["seen"]]
        if len(fit) == 1:
            (chosen, f), = fit.items()
            odometer = f["value"]
            unit = next(c["distance_unit"] for c in cars if c["id"] == chosen)
            say(True if backed else None, f"{odometer:,} {unit} fits {names[chosen]}, which must have had between {f['low']:,} and {f['high']:,} that day." + ("" if backed else " That range is too wide to prove it."))
        elif fit:
            chosen = hints[0] if len(hints) == 1 and hints[0] in fit else min(fit, key=lambda i: abs(fit[i]["value"] - fit[i]["likely"]))
            odometer = fit[chosen]["value"]
            say(None, f"The odometer could be that of {' or '.join(names[i] for i in fit)}.")
        else:
            odometer = next((n for n in dash["odometer"] or dash["numbers"] if n >= 1000), None)
            if known and odometer is not None:
                says = []
                for c in [c for c in known if c["id"] in hints] or known:
                    want, unit = expected(c["seen"], day), c["distance_unit"]
                    says.append(f"{c['name']} must have had between {round(want['low'] / KM[unit]):,} and {round(want['high'] / KM[unit]):,} {unit} that day.")
                say(False, "No number on the dash fits. " + " ".join(says))
            elif odometer is not None:
                say(None, "No car here has an odometer reading yet, so there is nothing to check it against. Once you take one in, the others are compared with it.")
        for c in cars:
            if c["id"] in hints and not c["seen"] and known:
                say(None, f"{c['name']} has no odometer reading yet, so it can’t be checked.")
    if chosen and hints and chosen not in hints:
        say(False, f"The album is for {' and '.join(names[i] for i in hints if i in names)}, but the miles are those of {names[chosen]}.")
    if not chosen and len(hints) == 1:
        chosen = hints[0]
        if not dash:
            say(None, f"Only the album says it is about {names.get(chosen, 'this car')}; nothing in the photo does.")
    elif not chosen and len(hints) > 1:
        say(None, "It is in the albums of more than one car.")
    unclear = [p for p in group if p["shows"]["kind"] == "unclear"]
    if unclear and len(group) > 1:
        say(None, "A photo taken with it couldn’t be read. If it is the dash, type in the miles.")
    if fuel and len(group) > 1:
        minutes = max((_apart(a, b) or 0 for a in group for b in group)) // 60
        if any(_apart(group[0], p) is None for p in group):
            say(True, "The receipt was photographed apart from the pump, but shows the same gallons on the same day.")
        say(None if unclear or not dash else True, f"{len(group)} photos taken " + (f"within {minutes} minutes of each other." if minutes > 1 else "right after each other."))

    car_sure = bool(dash) and len(fit) == 1 and bool(backed)
    good = (solid and not guessed and not rest and bool(gallons) and (not pump or pump["pointed"] or bool(receipt)) and car_sure) if main and fuel else (matched and not hints) if main else car_sure
    categories = {albums[i]["category"] for i in mine if albums[i]["category"]}
    return {"key": "-".join(str(p["id"]) for p in group), "what": "fuel" if main and fuel else "receipt" if main else "dash" if dash else "unclear", "state": "against" if any(c["ok"] is False for c in checks) else "good" if good else "look", "checks": checks,
            "day": day, "amount": amount, "for_fuel": for_fuel, "back": bool(receipt and receipt.get("back")), "merchant": receipt and receipt["merchant"], "gallons": gallons, "rest": rest, "odometer": odometer, "asset_id": chosen, "category": categories.pop() if receipt and len(categories) == 1 else None, "payment": paid[0] if paid else None,
            "albums": sorted({albums[i]["name"] for i in mine}), "photos": [{"id": p["id"], "name": p["name"], "taken": p["taken"], "kind": p["shows"]["kind"]} for p in group]}


def overview(conn, settings):
    """Everything that waits, newest first."""
    albums, inside = {a["id"]: a for a in rows(conn, "SELECT * FROM album")}, {}
    for x in rows(conn, "SELECT * FROM album_snap"):
        inside.setdefault(x["snap_id"], []).append(x["album_id"])
    photos = [s | {"shows": shows(s, settings.date_order), "albums": inside.get(s["id"], [])} for s in rows(conn, "SELECT * FROM snap WHERE source_id IS NULL AND said='' AND text IS NOT NULL ORDER BY ts, id")]
    cars = fleet(conn)
    found = [weigh(conn, g, cars, albums, settings.currency) for g in stops(photos)]
    by_payment = {}
    for s in found:
        if s["payment"]:
            by_payment.setdefault(s["payment"]["id"], []).append(s)
    for s in (s for same in by_payment.values() if len(same) > 1 for s in same):
        s["checks"].append({"ok": None, "says": "Another stop here goes by the same payment. Only one of them can be right."})
        s["state"] = "look" if s["state"] == "good" else s["state"]
    return {"stops": sorted(found, key=lambda g: (g["day"], g["key"]), reverse=True), "cars": [{k: c[k] for k in ("id", "name", "distance_unit")} for c in cars], "connected": bool(immich.saved(settings)),
            "unread": one(conn, "SELECT COUNT(*) n FROM snap WHERE text IS NULL AND said=''")["n"], "problem": connected(conn, settings)["problem"], "albums": len(albums)}
