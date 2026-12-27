"""Crypto: what came in and went out, what is held, what it cost and what it is worth.

Two lenses, chosen per coin. A stablecoin counted as cash becomes an ordinary account at 1.00 a piece,
with its rewards as interest, so it stands beside the bank savings. Every other coin stays on its own
page: its value and rewards never enter the totals for money.

Quantities are exact decimals. Nothing derived is stored.
"""
import json
import urllib.request
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .db import Conflict, insert, now, one, rows

STABLE = {"USD", "USDC", "USDT", "DAI", "PYUSD", "GUSD", "USDP", "USDS"}
MEANS = {"buy": "bought", "sell": "sold", "convert": "swapped for another coin", "income": "reward, interest or gift", "spend": "used to pay", "receive": "moved in from my own wallet",
         "send": "moved out to my own wallet", "upgrade": "the same coin under a new name", "ignore": "leave it out", "unknown": "not decided yet"}
TYPES = {"buy": "buy", "advance trade buy": "buy", "advanced trade buy": "buy", "sell": "sell", "advance trade sell": "sell", "advanced trade sell": "sell", "convert": "convert",
         "credit card balance payment": "spend", "simple equity settlement": "spend", "admin debit": "spend", "card rewards redemption": "income", "credit card reward": "income", "incentives rewards payout": "income", "reward income": "income", "rewards income": "income", "staking income": "income",
         "inflation reward": "income", "learning reward": "income", "coinbase earn": "income", "interest payout": "income", "subscription rebate": "income", "retail eth2 deprecation": "upgrade", "retail unstaking transfer": "upgrade", "retail staking transfer": "upgrade",
         "deposit": "receive", "withdrawal": "send", "exchange deposit": "send", "exchange withdrawal": "receive"}
CATEGORY = "Crypto bought and sold"
URL = "https://api.coinbase.com/v2/exchange-rates?currency=USD"
ZERO, CENT = Decimal(0), Decimal("0.01")


def exact(text):
    try:
        value = Decimal(str(text).replace(",", "").strip())
        if value.is_finite() and abs(value) < Decimal(10) ** 18:
            return value
    except InvalidOperation:
        pass
    raise Conflict("Write it as a plain number, such as 0.0125.")


def show(value):
    text = f"{value:f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


cents = lambda value: int((value * 100).to_integral_value(ROUND_HALF_UP))


def coin(conn, symbol, add=insert):
    symbol = symbol.strip().upper()[:12]
    found = one(conn, "SELECT * FROM coin WHERE symbol=?", symbol)
    if not found:
        new = add(conn, "coin", symbol=symbol, cash=int(symbol in STABLE)) if add is insert else add("coin", symbol=symbol, cash=int(symbol in STABLE))
        found = one(conn, "SELECT * FROM coin WHERE id=?", new)
    return found


def type_of(conn, name, add=None):
    found = one(conn, "SELECT * FROM coin_type WHERE name=? COLLATE NOCASE", name)
    if not found:
        values = {"name": name[:60], "means": TYPES.get(name.lower(), "unknown")}
        new = add("coin_type", **values) if add else insert(conn, "coin_type", **values)
        found = one(conn, "SELECT * FROM coin_type WHERE id=?", new)
    return found


def signed(move):
    """Quantity with its direction: what the type means, or else what the file wrote."""
    size = abs(Decimal(move["quantity"]))
    way = move["way"] or {"sell": -1, "spend": -1, "send": -1}.get(move["means"], 1)
    return ZERO if move["means"] in ("ignore", "unknown") else size * way


# Taking in a file

def store(conn, source_id, parsed):
    """Keep the moves, and turn the ones in cash-like coins into rows of an ordinary account."""
    from .ingest.base import Claim
    conn.execute("DELETE FROM coin_move WHERE source_id=?", (source_id,))
    unknown = set()
    said = choices(conn)
    swapped = {(m["ref"], m["coin"]) for m in parsed.moves if "convert" in m["type"].lower()}
    for m in parsed.moves:
        c, t = coin(conn, m["coin"]), type_of(conn, m["type"])
        ref = f"{m['ref']}:{c['symbol']}"
        if (m["ref"], m["coin"]) in swapped and "convert" not in m["type"].lower():     # a reward swapped at once has the swap's ID
            ref += f":{m['type'].lower()}"
        t = t | {"means": said.get(ref, t["means"])}
        if t["means"] == "unknown":
            unknown.add(t["name"])
        insert(conn, "coin_move", source_id=source_id, coin_id=c["id"], type_id=t["id"], ref=ref, **{k: m[k] for k in ("at", "day", "quantity", "way", "price", "value", "fee", "other", "note", "line")})
        if not c["cash"]:
            continue
        amount = cents(signed({**m, "means": t["means"]}))
        if not amount:
            continue
        key = f"coinbase:{c['symbol']}"
        parsed.accounts.setdefault(key, {"name": f"{c['symbol']} at Coinbase", "type": "checking" if c["symbol"] == "USD" else "savings", "ref": key, "currency": "USD"})
        name, category = row_name(t["name"], t["means"], c["symbol"], m["other"], amount)
        parsed.claims.append(Claim("bank", m["day"], amount, name, line_no=m["line"], part=0 if m["price"] else 1, account_key=key, extra={"category": category} | ({} if "|" in ref else {"fitid": ref})))     # older files have no IDs to go by
    if not parsed.claims:
        parsed.kind = "coins"
    if unknown:
        parsed.note = " ".join(filter(None, [parsed.note, f"Say on the Crypto page what these mean: {', '.join(sorted(unknown))}."]))


def choices(conn):
    """{ref: means} for moves the user explained one by one."""
    return {r["ref"]: r["means"] for r in rows(conn, "SELECT ref, means FROM coin_choice")}


def row_name(written, means, symbol, other, amount):
    """What a row in a cash-like coin is called in the ledger, and its category."""
    if "equity" in written.lower() and means in ("spend", "income"):
        return ("Stocks bought with USDC", "Brokerage contribution") if amount < 0 else ("Paid out by stocks", "Dividends")
    if means == "income":
        return f"{symbol} {written}", "Cashback and rewards" if "card" in written.lower() else "Interest earned"
    if means == "spend":
        return f"{written} with {symbol}", "Credit card payment" if "card" in written.lower() else "Uncategorised"
    if other and other not in STABLE:
        return f"{'Bought' if amount < 0 else 'Sold'} {other} for {symbol}", CATEGORY
    return f"Transfer {'to' if amount > 0 else 'from'} {symbol}", "Between my accounts"


# What is known

def moves(conn, coin_id=None):
    """Every move once, oldest first. One the user typed gives way to the same one in a file, and a row without an ID (older files) to the one with."""
    found = rows(conn, "SELECT m.*, c.symbol, c.cash, t.name type, t.means, s.name source, s.kind='typed' typed, s.trusted FROM coin_move m JOIN coin c ON c.id=m.coin_id JOIN coin_type t ON t.id=m.type_id "
                 "JOIN source s ON s.id=m.source_id WHERE m.coin_id=? OR ? IS NULL ORDER BY m.at, m.id", coin_id, coin_id)
    out, seen, said, exactly = [], set(), choices(conn), {}
    for m in found:
        if not m["typed"] and "|" not in m["ref"]:
            exactly.setdefault(m["coin_id"], []).append((datetime.fromisoformat(m["at"]), Decimal(m["quantity"])))
    for m in found:
        if m["ref"] in seen or ("|" in m["ref"] and any(abs((at - datetime.fromisoformat(m["at"])).total_seconds()) <= 2 and abs(q - Decimal(m["quantity"])) <= q / 10**6 for at, q in exactly.get(m["coin_id"], []))):
            continue
        seen.add(m["ref"])
        m |= {"chosen": said.get(m["ref"]), "means": said.get(m["ref"], m["means"])}
        out.append(m | {"signed": signed(m)})
    filed = [m for m in out if not m["typed"]]
    near = lambda a, b: a["coin_id"] == b["coin_id"] and abs((date.fromisoformat(a["day"]) - date.fromisoformat(b["day"])).days) <= 1 and a["signed"] * b["signed"] > 0 and abs(a["signed"] - b["signed"]) <= abs(b["signed"]) / 200
    return [m for m in out if not m["typed"] or not any(near(m, f) for f in filed)]


def counts(conn, coin_id):
    """One per day, the last one typed."""
    return list({c["as_of"]: c for c in rows(conn, "SELECT * FROM coin_count WHERE coin_id=? ORDER BY as_of, id", coin_id)}.values())


def stretches(conn, coin_id, every):
    """Between two counts, the moves should explain the change exactly."""
    out, stops = [], counts(conn, coin_id)
    for a, b in zip(stops, stops[1:]):
        between = [m for m in every if a["as_of"] < m["day"] <= b["as_of"]]
        out.append({"from": a["as_of"], "to": b["as_of"], "moves": between, "gap": Decimal(b["quantity"]) - Decimal(a["quantity"]) - sum((m["signed"] for m in between), ZERO)})
    return out


def proven_refs(conn):
    """Moves that counts on both sides account for, to the last digit."""
    out = set()
    for c in rows(conn, "SELECT DISTINCT coin_id FROM coin_count"):
        for s in stretches(conn, c["coin_id"], moves(conn, c["coin_id"])):
            if not s["gap"]:
                out |= {m["ref"] for m in s["moves"]}
    return out


def proven_items(conn):
    refs = proven_refs(conn)
    if not refs:
        return set()
    return {r["item_id"] for r in rows(conn, "SELECT l.item_id, json_extract(r.data,'$.fitid') ref FROM link l JOIN record r ON r.id=l.record_id WHERE l.status!='rejected' AND json_extract(r.data,'$.fitid') IS NOT NULL") if r["ref"] in refs}


def paid(conn):
    """{item id: move} for bank payments that bought coins straight from the bank."""
    buys = [m for m in moves(conn) if not m["cash"] and m["means"] == "buy" and m["signed"] > 0 and m["value"] and (m["other"] in (None, "USD"))]
    if not buys:
        return {}
    out, used = {}, set()
    for i in rows(conn, "SELECT i.* FROM item i WHERE i.status IN ('confirmed','unconfirmed') AND i.amount<0 AND i.merchant LIKE '%coinbase%' ORDER BY i.date, i.id"):
        fit = [m for m in buys if m["id"] not in used and cents(Decimal(m["value"])) == -i["amount"] and -2 <= (date.fromisoformat(i["date"]) - date.fromisoformat(m["day"])).days <= 7]
        if fit:
            best = min(fit, key=lambda m: abs((date.fromisoformat(i["date"]) - date.fromisoformat(m["day"])).days))
            used.add(best["id"])
            out[i["id"]] = best
    return out


def lots(every):
    """First in, first out. {symbol: {"lots": [[quantity, cost]], "unknown", "gains": {year: ...}, "income": {year: ...}}}

    Cost is what was paid, fees included, or what a reward was worth when it came. `unknown` counts coins
    that went out without any record of coming in, so their cost isn't known. Coins sent to the user's own
    wallet are still theirs: they wait in "away" with their cost, and take it along when they come back.
    """
    out = {}
    side = lambda s: out.setdefault(s, {"lots": [], "unknown": ZERO, "gains": {}, "income": {}, "away": []})
    moving = {}

    def take(pile, size):
        """The oldest coins first: ([[quantity, cost]], how many were missing)."""
        taken = []
        while size and pile:
            lot = pile[0]
            use = min(size, lot[0])
            part = None if lot[1] is None else lot[1] * use / lot[0]
            taken.append([use, part])
            if use == lot[0]:
                pile.pop(0)
            else:
                lot[0], lot[1] = lot[0] - use, None if part is None else lot[1] - part
            size -= use
        return taken, size
    for m in sorted(every, key=lambda m: (m["at"], m["signed"] > 0)):
        here, size, value, year = side(m["symbol"]), abs(m["signed"]), Decimal(m["value"] or 0), m["day"][:4]
        if not size:
            continue
        if m["signed"] > 0:
            if m["means"] == "upgrade" and moving.get("cost") is not None:
                here["lots"] += moving.pop("cost")
            elif m["means"] == "receive":                       # back from the own wallet; what it cost before that isn't in any file
                back, more = take(here["away"], size)
                here["lots"] += back + ([[more, None]] if more else [])
            else:
                here["lots"].append([size, value if m["value"] else None])
            if m["means"] == "income":
                here["income"][year] = here["income"].get(year, ZERO) + value
            continue
        taken, left = take(here["lots"], size)
        cost, sure = sum((p for _, p in taken if p is not None), ZERO), all(p is not None for _, p in taken)
        here["unknown"] += left
        if m["means"] == "upgrade":
            moving["cost"] = taken
        elif m["means"] == "send":
            here["away"] += taken + ([[left, None]] if left else [])
        else:
            year_ = here["gains"].setdefault(year, {"gain": ZERO, "incomplete": False})
            if left or not sure:
                year_["incomplete"] = True
            else:
                year_["gain"] += value - cost
    return out


def yearly_rate(every, opening, today):
    """Interest over the last year against the average held. None when too little is known."""
    if not every:
        return None
    last = max(m["day"] for m in every)
    start = max(min(m["day"] for m in every), (date.fromisoformat(last) - timedelta(days=364)).isoformat())
    days = (date.fromisoformat(last) - date.fromisoformat(start)).days + 1
    if days < 60:
        return None
    held = opening + sum((m["signed"] for m in every if m["day"] < start), ZERO)
    by_day, total = {}, ZERO
    for m in every:
        if m["day"] >= start:
            by_day[m["day"]] = by_day.get(m["day"], ZERO) + m["signed"]
    for n in range(days):
        held += by_day.get((date.fromisoformat(start) + timedelta(days=n)).isoformat(), ZERO)
        if held < 0:                                            # some of the history is missing
            return None
        total += held
    earned = sum((m["signed"] for m in every if m["means"] == "income" and m["day"] >= start), ZERO)
    return float(earned / total * 365 * 100) if total and earned else None


def overview(conn, today=None):
    today = today or date.today().isoformat()
    every, coins, months, proven = moves(conn), [], {}, proven_refs(conn)
    cost, paying = lots(every), {m["id"]: i for i, m in paid(conn).items()}
    sure = lambda m: bool(m["typed"] or m["trusted"] or m["ref"] in proven)
    for c in rows(conn, "SELECT * FROM coin ORDER BY cash DESC, symbol"):
        mine, stops = [m for m in every if m["coin_id"] == c["id"]], counts(conn, c["id"])
        known = [s for s in stops if s["as_of"] <= today]
        base = known[-1] if known else None
        added = sum((m["signed"] for m in mine), ZERO)
        held = Decimal(base["quantity"]) + sum((m["signed"] for m in mine if base["as_of"] < m["day"] <= today), ZERO) if base else added
        opening = held - added
        latest = one(conn, "SELECT price, at, by FROM coin_price WHERE coin_id=? AND by='lookup' ORDER BY at DESC, id DESC LIMIT 1", c["id"])
        filed = max((m for m in mine if m["price"] and not m["typed"]), key=lambda m: m["at"], default=None)
        if filed and (not latest or filed["at"] > latest["at"]):
            latest = {"price": filed["price"], "at": filed["at"], "by": "file"}
        own = one(conn, "SELECT id, price, at FROM coin_price WHERE coin_id=? AND by='user' ORDER BY at DESC, id DESC LIMIT 1", c["id"])
        book = cost.get(c["symbol"], {"lots": [], "unknown": ZERO, "gains": {}, "income": {}, "away": []})
        away = ZERO if c["cash"] else sum((q for q, _ in book["away"]), ZERO)      # in the user's own wallet, and still theirs
        worth = lambda p: cents((held + away) * (Decimal(1) if c["cash"] else Decimal(p["price"]))) if p or c["cash"] else None
        every_lot = book["lots"] + ([] if c["cash"] else book["away"])
        have = sum((q for q, _ in book["lots"]), ZERO)
        complete = have == held and not book["unknown"] and all(v is not None for _, v in every_lot)
        paid_for = cents(sum((v for _, v in every_lot if v is not None), ZERO))
        coins.append({**c, "held": show(held), "away": show(away) if away else None, "counted": base and {"as_of": base["as_of"], "quantity": base["quantity"], "id": base["id"]}, "moves": len(mine), "first": mine[0]["day"] if mine else None,
                      "gaps": [{"from": s["from"], "to": s["to"], "gap": show(s["gap"])} for s in stretches(conn, c["id"], mine) if s["gap"]], "price": latest, "own_price": own, "worth": worth(latest), "own_worth": worth(own) if own else None,
                      "cost": paid_for, "complete": complete, "gain": worth(latest) - paid_for if complete and worth(latest) is not None else None,
                      "gains": [{"year": y, "gain": cents(g["gain"]), "incomplete": g["incomplete"]} for y, g in sorted(book["gains"].items(), reverse=True)],
                      "income": [{"year": y, "value": cents(v)} for y, v in sorted(book["income"].items(), reverse=True)], "negative": held < 0,
                      "sure": bool(base) and all(sure(m) for m in mine if m["day"] > base["as_of"]), "rate": yearly_rate(mine, opening, today) if c["cash"] else None,
                      "account_id": (one(conn, "SELECT id FROM account WHERE external_ref=?", f"coinbase:{c['symbol']}") or {}).get("id")})
    plain = lambda m: {k: m[k] for k in ("id", "day", "symbol", "cash", "type", "means", "price", "fee", "note", "source", "source_id", "other")} | {
        "quantity": show(m["signed"] or Decimal(m["quantity"])), "value": m["value"], "ref": m["ref"], "chosen": bool(m["chosen"]), "typed": bool(m["typed"]), "sure": sure(m), "paid_by": paying.get(m["id"])}
    for m in every:
        if m["means"] == "income":
            g = months.setdefault((m["day"][:7], m["symbol"], m["type"]), {"month": m["day"][:7], "symbol": m["symbol"], "cash": m["cash"], "type": m["type"], "quantity": ZERO, "value": ZERO, "rows": []})
            g["quantity"] += m["signed"]
            g["value"] += Decimal(m["value"] or 0)
            g["rows"].append(plain(m))
    types = rows(conn, "SELECT t.*, COUNT(m.id) used FROM coin_type t LEFT JOIN coin_move m ON m.type_id=t.id GROUP BY t.id ORDER BY t.means='unknown' DESC, t.name")
    return {"coins": coins, "rewards": [{**g, "quantity": show(g["quantity"]), "value": cents(g["value"]), "count": len(g["rows"])} for g in sorted(months.values(), key=lambda g: (g["month"], g["symbol"], g["type"]), reverse=True)],
            "moves": [plain(m) for m in reversed(every) if m["means"] not in ("income", "ignore") or m["chosen"]], "types": types, "means": MEANS, "last_lookup": last_lookup(conn), "covers": covers(conn, every, today), "check": to_check(conn, every, types)}


def covers(conn, every, today):
    """How far the files go, and what the bank paid Coinbase or got from it since. Without them, what is held is what was held then."""
    filed = [m["day"] for m in every if not m["typed"]]
    if not filed:
        return None
    last, years = max(filed), {d[:4] for d in filed}
    later = rows(conn, "SELECT id, date, merchant, amount FROM item WHERE status IN ('confirmed','unconfirmed') AND held_for IS NULL AND date>? AND merchant LIKE '%coinbase%' AND account_id NOT IN "
                 "(SELECT id FROM account WHERE type='credit' OR external_ref LIKE 'coinbase:%') ORDER BY date", (date.fromisoformat(last) + timedelta(days=5)).isoformat())
    return {"from": min(filed), "to": last, "old": (date.fromisoformat(today) - date.fromisoformat(last)).days > 45, "later": {"count": len(later), "amount": sum(i["amount"] for i in later)},
            "years_missing": [str(y) for y in range(int(min(years)), int(last[:4])) if str(y) not in years]}


SMALL = 5       # dollars: a coin that came in for less is a reward for watching a video, not worth a question


def to_check(conn, every, types):
    """What the files make doubtful, each with answers. Nothing changes until the user picks one."""
    out = []
    for m in every:                                             # one word for several things: from a stranger, from the own wallet, a gift
        if m["type"].lower() in ("receive", "send") and not m["typed"] and not m["chosen"]:
            if m["type"].lower() == "receive" and m["value"] and Decimal(m["value"]) < SMALL:
                continue
            way = "came from" if m["type"].lower() == "receive" else "went to"
            answers = ["receive", "income", "buy"] if way == "came from" else ["send", "spend", "ignore"]
            out.append({"kind": "move", "ref": m["ref"], "day": m["day"], "symbol": m["symbol"], "quantity": show(abs(Decimal(m["quantity"]))), "value": m["value"], "note": m["note"], "now": m["means"], "answers": answers,
                        "says": f"{show(abs(Decimal(m['quantity'])))} {m['symbol']} {way} outside Coinbase on {m['day']}"})
    # Rows left out that come in pairs, the same amount out of one coin and into another: the coin only changed its name.
    for t in types:
        if t["means"] not in ("ignore", "unknown"):
            continue
        mine, pairs = [m for m in every if m["type"] == t["name"]], set()
        for a in mine:
            for b in mine:
                if a["way"] < 0 and b["id"] != a["id"] and b["way"] >= 0 and a["symbol"] != b["symbol"] and Decimal(a["quantity"]) == Decimal(b["quantity"]) and a["at"][:16] == b["at"][:16]:
                    pairs.add((a["symbol"], b["symbol"], show(Decimal(a["quantity"]))))
        if pairs:
            out.append({"kind": "type", "type_id": t["id"], "name": t["name"], "now": t["means"], "answers": ["upgrade"], "says": f"“{t['name']}” is {'left out' if t['means'] == 'ignore' else 'not decided'}, but " + " and ".join(f"it turned {q} {a} into {b}" for a, b, q in sorted(pairs))})
    return out


# Prices

def last_lookup(conn):
    return one(conn, "SELECT MAX(at) at FROM coin_price WHERE by='lookup'")["at"]


def due(conn, wanted):
    """Once a day, when the app is opened, and only if there is a coin to price."""
    if not wanted or not one(conn, "SELECT id FROM coin WHERE cash=0 LIMIT 1"):
        return False
    last = last_lookup(conn)
    return not last or datetime.fromisoformat(last) < datetime.now(timezone.utc) - timedelta(hours=20)


def fetch():
    """The public list of rates for every coin. Asking for all of them tells nobody which ones are held."""
    with urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "mono-no-aware"}), timeout=12) as r:
        return json.loads(r.read(2_000_000))["data"]["rates"]


def look_up(conn, rates):
    stamp, n = now(), 0
    for c in rows(conn, "SELECT * FROM coin WHERE symbol!='USD'"):
        try:
            rate = Decimal(str(rates[c["symbol"]]))
            price = (1 / rate).quantize(Decimal("1e-8")) if rate > 0 else None
        except (KeyError, InvalidOperation):
            continue
        if not price:
            continue
        conn.execute("DELETE FROM coin_price WHERE coin_id=? AND by='lookup' AND substr(at,1,10)=?", (c["id"], stamp[:10]))      # one a day is enough
        insert(conn, "coin_price", coin_id=c["id"], at=stamp, price=show(price), by="lookup")
        n += 1
    return n


def to_read_again(conn, **which):
    """Files whose rows in cash-like coins change with this coin or type."""
    (key, value), = which.items()
    ids = [r["source_id"] for r in rows(conn, f"SELECT DISTINCT m.source_id FROM coin_move m JOIN source s ON s.id=m.source_id WHERE m.{key}=? AND s.kind!='typed'", value)]
    for i in ids:
        conn.execute("UPDATE analysis SET stale=1 WHERE id=(SELECT MAX(id) FROM analysis WHERE source_id=?)", (i,))
    return ids
