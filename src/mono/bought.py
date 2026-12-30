"""Where each purchase was made: in a shop, online, or paid by itself, and which place you were at that day.

A bank writes a name, sometimes a city, and a day that can be late. The trackers know where you stopped. A shop's place is
learned from both: the one stop that keeps turning up on the days you paid there and hardly ever on others. Every answer
says how it was found and how sure it is. Only what the user says is stored.
"""
import json
import re
from bisect import bisect_left
from collections import Counter, OrderedDict, defaultdict
from datetime import date, timedelta
from math import comb
from statistics import median

from . import shots, whereabouts
from .correlate import general, merchant_key, similar
from .db import one, rows
from .timeline import metres, stamp

HOW = {"there": "In person", "online": "Online", "auto": "Paid by itself", "none": "Not a purchase", None: "Not known"}
SURE = {"said": "You said so", "seen": "You were seen there", "usual": "Where you always pay them", "maybe": "Only stop that fits", "city": "City from the bank", "against": "You were elsewhere", "": "Place not known"}
AUTO = {"Insurance", "Car insurance", "Home or renters insurance", "Health insurance", "Life insurance", "Dental and vision insurance", "Pet insurance", "Other insurance", "Utilities", "Electricity", "Gas and heating",
        "Water and sewer", "Trash and recycling", "Internet", "Mobile phone", "Rent", "HOA fees", "Storage unit", "Subscriptions", "Streaming video", "Cloud storage", "News and magazines", "Memberships", "Games subscriptions", "Roadside assistance"}
ONLINE = {"Online shopping", "Software and apps", "Business software", "Advertising", "Music"}
THERE = {"Fuel", "Groceries", "Eating out", "Coffee and snacks", "Alcohol and bars", "Work lunches", "Car wash", "Car repairs", "Tires", "EV charging", "Parking", "Haircut", "Dentist", "Doctor", "Eye care", "Therapy", "Pharmacy",
         "Hospital", "Fitness and gym", "Spa and massage", "Laundry and dry cleaning", "Cash withdrawal", "Vet", "Travel food", "Parks and museums", "Home improvement", "Tools", "Garden and yard"}
NOT = {"Fees", "Bank fees", "ATM fees", "Overdraft and late fees", "Interest paid", "Foreign transaction fees", "Taxes", "Federal tax", "State and local tax", "Self-employment tax", "Property tax", "Check", "Gifts", "Allowance"}
STATES = "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split()
WEB = re.compile(r"\.com|\.c[A-Z]{2}$|\bwww\b|^sp (?!\*)|\.net\b|\.org\b|\.io\b|\.co\b|https?:|\bamzn|\bamazon|\bpaypal|\bebay|\betsy|\bonline\b|\binternet\b|\bitunes\b|\bapple\.|\bgoogle \*|\bsteam|\bweb pay", re.I)
REPEATS = re.compile(r"\brecurring\b|\bauto ?pay\b|\bins prem\b|\bbill ?pay\b|\bautomatic\b|\bmembership\b", re.I)
TILL = re.compile(r"^(sq|tst|toast|clover|sp) ?\*|\batm withdrawal\b|\bpos purchase\b", re.I)
PHONE = re.compile(r"\b\d{3}[- .]\d{3}[- .]?\d{4}\b|\b8(?:00|33|44|55|66|77|88)\d{7}\b")
ON = re.compile(r"\b(?:authorized on|purchase|payment|withdrawal) (\d\d)/(\d\d)\b", re.I)
STREET = r"(?:ave|avenue|st|street|rd|road|dr|drive|blvd|pkwy|parkway|way|ln|lane|ct|court|pl|place|hwy|ter|cir)"
ADDRESS = re.compile(r"^(.*?[A-Za-z].*?)\s+(?<!#)(\d{2,5}\s+(?=[A-Za-z]|\d+(?:st|nd|rd|th)\b)(?!P\d).+?)(?:\s+(\d{5})(?:-\d{4})?(?:\s+\d{2,3}){0,2})?$", re.I)
PLAIN = {"home", "sleep", "work"}       # stops that are most of every day, so they say nothing about a payment
NEAR, REGION = 250, 40000               # metres: the same shop; the same city and what is around it
LONG = 8 * 3600
_kept = OrderedDict()


# What the bank's words say

def paid_on(text, day):
    """The day the card was used, when the bank writes it beside the day it was booked."""
    m = ON.search(text)
    if not m:
        return None
    booked = date.fromisoformat(day[:10])
    for year in (booked.year, booked.year - 1):
        try:
            on = date(year, int(m[1]), int(m[2]))
        except ValueError:
            return None
        if 0 <= (booked - on).days <= 15:
            return on.isoformat()
    return None


def bare(text):
    """Without the bank's own words, card numbers and references."""
    text = re.sub(r"^.*?\b(?:authorized on|crd purchase|purchase|payment) \d\d/\d\d\s+", "", text, flags=re.I)
    text = re.sub(r"^pos purchase\s*-?\s*|\s+\?mcc=\d+.*$|\s+card \d{4}\b.*$|\s+x{4,}\d+.*$|\s+\d{12,}.*$", "", text, flags=re.I)
    return re.sub(r"\s+[SP]\d{12,}.*$", "", text).strip()


def _city(text):
    """(what comes before, city) when the bank sets the city apart with a wide gap."""
    m = re.search(rf"^(.*?\S)\s{{2,}}([A-Za-z][A-Za-z .'-]{{2,}}?)\s+({'|'.join(STATES)})$", text)
    return (m[1].strip(), f"{' '.join(m[2].split()).title()}, {m[3]}") if m else None


def _address(text):
    """(shop, street and city, zip) from newer bank texts that give the whole address, often cut short."""
    if re.search(rf"[A-Za-z]\s*({'|'.join(STATES)})$", text) and not re.search(r"\d{5}", text):
        return None
    m = ADDRESS.match(" ".join(text.split()))
    return (m[1].strip(" -"), m[2], m[3]) if m and (m[3] or re.search(rf"\b{STREET}\b|^\d+ [NSEW]\b", m[2], re.I)) else None


def _from_zip(where, code):
    """The city between the street and the zip code. Only California's state is told from the code; others stay without."""
    m = re.search(rf"^.*\b{STREET}\b\.?\s+([A-Za-z][A-Za-z .'-]{{2,}})$", where, re.I)
    return m and f"{m[1].strip().title()}" + (", CA" if 90000 <= int(code) <= 96199 else "")


def cities(conn, texts):
    """Every city some payment or receipt names clearly, longest first, to find them where the bank ran the words together."""
    found = Counter(c[1] for t in texts if (c := _city(t)))
    found.update(c for t in texts if (a := _address(t)) and a[2] and (c := _from_zip(a[1], a[2])))
    for r in rows(conn, "SELECT DISTINCT json_extract(data,'$.place') p FROM record WHERE json_extract(data,'$.place') IS NOT NULL"):
        state = Counter(x[1].upper() for t in texts if (x := re.search(rf"{re.escape(r['p'])}\s*({'|'.join(STATES)})$", t, re.I)))
        if state:
            found[f"{r['p'].title()}, {state.most_common(1)[0][0]}"] += 1
    # A number in the shop's name ends the name: THE SHOP #12 MILLTOWN PA
    more = Counter(f"{' '.join(m[1].split()).title()}, {m[2]}" for t in texts if not WEB.search(t) and not PHONE.search(t) and (m := re.search(rf"\s#?\d{{2,6}}\s*([A-Za-z][A-Za-z .'-]{{3,20}}?)\s+({'|'.join(STATES)})$", t)))
    for c in sorted(more, key=len):
        if not any(c.endswith(f" {known}") for known in found):
            found[c] += more[c]
    return sorted((c for c in found if not any(c.endswith(f" {known}") and found[known] >= found[c] for known in found)), key=len, reverse=True)


def split(text, known):
    """(shop, city or None, address or None) from the bank's words without its own."""
    if a := _address(text):
        low = a[1].lower()
        city = next((c for c in known if low.endswith(" " + c.lower().rsplit(", ", 1)[0])), None)
        street = a[1][:-len(city.rsplit(", ", 1)[0])].strip() if city else a[1]
        return a[0], city or (a[2] and _from_zip(a[1], a[2])) or None, street
    text = " ".join(text.split()) if not _city(text) else text
    low = " ".join(text.split()).lower()
    for c in known:
        if ", " not in c:
            continue
        name, state = c.lower().rsplit(", ", 1)
        if (m := re.search(rf"^(.{{3,}}?)\s*{re.escape(name)}\s*{state}$", low)):
            return " ".join(text.split())[:len(m[1])].strip(" -"), c, None
    if got := _city(text):
        return *got, None
    return re.sub(rf"\s+({'|'.join(STATES)})$", "", text), None, None


def shop_of(name, city):
    """One shop of a chain: the name and its number, or else the city."""
    number = re.search(r"#\s?0*(\d{2,6})\b|\b0*(\d{3,5})$", PHONE.sub("", name).strip())
    return f"{merchant_key(name)}|{(number[1] or number[2]) if number else (city or '').lower()}"


def _title(name):
    name = re.sub(r"^(sq|tst|sp) ?\*\s*", "", " ".join(name.split()), flags=re.I)
    name = re.sub(r"(#\d+)(?:\s+\d+)+$", r"\1", name)            # the bank repeats the number
    return name.title().replace("'S", "'s") if name.isupper() or name.islower() else name


def _how(i, text, city, receipt, rule, around):
    """(how, why)"""
    c = i["category"]
    if i["pair_id"] or i["kind"] in ("transfer", "saving", "debt", "income") or c in NOT:
        return "none", "Money moved, a fee or a tax rather than something bought"
    if re.match(r"zelle\b|venmo\b|cash app\b", i["merchant"], re.I):
        return "none", "Sent to a person"
    if receipt:
        if receipt.get("online"):
            return "online", "The receipt is an online order"
        if receipt.get("place") or receipt.get("shop_no"):
            return "there", "The receipt names the shop it was printed in"
    if rule:
        return "auto", "One of your regular payments"
    if REPEATS.search(i["merchant"]):
        return "auto", "The bank calls it a repeating payment"
    if c in AUTO:
        return "auto", f"{c} is normally paid by itself"
    if WEB.search(text):
        return "online", "The name is that of a website"
    if PHONE.search(text):
        return "online", "It gives a phone number where a shop’s city would be"
    if TILL.search(text) or TILL.search(i["merchant"]):
        return "there", "Paid at a till or a machine"
    if c in ONLINE:
        return "online", f"Its category is {c}"
    if city and (not i["address"] or city in around):            # web shops give the address of their office
        return "there", f"The bank names {city.split(',')[0]}"
    if c in THERE:
        return "there", f"{c} is normally paid in person"
    return None, "Nothing says how it was paid"


# Stops

class Stops:
    """Every stop of the trackers, by day and by place."""

    def __init__(self, stays):
        self.places, self.by_day, grid = [], defaultdict(list), defaultdict(list)
        for s in stays:
            low = (s["label"] or s["name"] or "").lower()
            s["plain"] = low in PLAIN or s["lent"]
            s["at"] = None
            if s["lat"] is not None and not s["lent"]:
                cell = round(s["lat"] / .003), round(s["lon"] / .003)
                near = [n for a in (-1, 0, 1) for b in (-1, 0, 1) for n in grid[cell[0] + a, cell[1] + b] if metres(self.places[n]["spot"], (s["lat"], s["lon"])) <= whereabouts.SAME]
                if near:
                    n = min(near, key=lambda n: metres(self.places[n]["spot"], (s["lat"], s["lon"])))
                else:
                    n = len(self.places)
                    grid[cell].append(n)
                    self.places.append({"spot": (s["lat"], s["lon"]), "all": [], "names": Counter(), "days": set(), "seconds": 0})
                p = self.places[n]
                s["at"] = n
                p["all"].append((s["lat"], s["lon"]))
                p["days"].add(s["day"])
                p["seconds"] += s["stop"] - s["start"]
                if s["name"] and s["name"] != "Unknown Place":
                    p["names"][s["name"]] += 1
            first, last = date.fromisoformat(s["day"]), whereabouts.day_at(s["stop"])
            while first.isoformat() <= max(last, s["day"]):
                self.by_day[first.isoformat()].append(s)
                first += timedelta(days=1)
        for p in self.places:
            p["lat"], p["lon"] = median(x[0] for x in p["all"]), median(x[1] for x in p["all"])
            p["name"] = p["names"].most_common(1)[0][0] if p["names"] else None
        busy = sorted(self.places, key=lambda p: -p["seconds"])
        total = sum(p["seconds"] for p in self.places) or 1
        self.plain = {id(p) for p in busy if p["seconds"] > .08 * total or (p["name"] or "").lower() in PLAIN}
        self.days = {d for d, some in self.by_day.items() if any(s["lat"] is not None for s in some)}

    def on(self, days):
        """Stops that could be a shop."""
        return [s for d in days for s in self.by_day.get(d, []) if not s["plain"] and s["stop"] - s["start"] < LONG and (s["at"] is None or id(self.places[s["at"]]) not in self.plain)]


def _days(i, exact):
    """The days it may have been paid on. A bank account books a card payment up to four days late, a card statement gives the day itself or the one after."""
    if exact:
        return [exact]
    on = date.fromisoformat(i["date"][:10])
    return [(on - timedelta(days=n)).isoformat() for n in range(2 if i["type"] == "credit" else 5)]


def _same(item, name):
    """Whether a tracker's name for a place is this shop. Many places are only called by their address, which counts when the bank gives the same one."""
    if name[0].isdigit():
        return bool(item["address"]) and item["address"].lower().split()[:2] == name.lower().split()[:2]
    return similar(item["name"], name) >= .8


def _learn(shops, stops):
    """{shop: {at, times, of, named}}: the stop that turns up on the days you pay there and rarely on other days around then."""
    out, days = {}, sorted(stops.days)
    for key, some in shops.items():
        some = [x for x in some if x["how"] == "there"]
        hits, seen, around = defaultdict(set), 0, set()
        for n, x in enumerate(some):
            if not any(d in stops.days for d in x["days"]):
                continue
            seen += 1
            on = date.fromisoformat(x["days"][0])
            around.update(days[bisect_left(days, (on - timedelta(days=45)).isoformat()):bisect_left(days, (on + timedelta(days=46)).isoformat())])
            for s in stops.on(x["days"]):
                if s["at"] is not None:
                    hits[s["at"]].add(n)
        wide, found = round(median(len(x["days"]) for x in some)) if some else 1, []
        for at, who in hits.items():
            p = stops.places[at]
            like = not general(merchant_key(some[0]["name"])) and any(_same(some[0], n) for n in p["names"])
            usual, share = 1 - (1 - min(1, len(p["days"] & around) / max(30, len(around)))) ** wide, len(who) / seen      # by chance on any such days; a month at least, as photos alone know few days
            luck = sum(comb(seen, k) * usual ** k * (1 - usual) ** (seen - k) for k in range(len(who), seen + 1))
            if like or (len(who) >= 3 and share >= (.4 if wide <= 2 else .6) and luck < .03) or (len(who) == 2 and wide <= 2 and share >= .6 and luck < .003):
                found.append(((like, -luck, share), {"at": at, "times": len(who), "of": seen, "named": like}))
        out[key] = [f[1] for f in sorted(found, key=lambda f: f[0], reverse=True)]
    # One place is one shop. The trackers' own name for it comes first, then the shop paid there most
    taken, final = {}, {}
    for key, l in sorted(((k, l) for k, found in out.items() for l in found), key=lambda x: (-x[1]["named"], -x[1]["times"])):
        chain = key.split(" ")[0].split("|")[0]
        if key not in final and (l["at"] not in taken or (taken[l["at"]].split(" ")[0].split("|")[0] == chain and _number(taken[l["at"]]) in (_number(key), ""))):
            final[key] = l
            taken.setdefault(l["at"], key)
    for key in shops:                                           # the filling station and the shop beside it share their number
        if key not in final and (n := _number(key)):
            twin = next((k for k in final if _number(k) == n and k.split(" ")[0] == key.split(" ")[0]), None)
            if twin:
                final[key] = final[twin] | {"twin": True}
    return final, set(taken)


def _number(key):
    n = key.rsplit("|", 1)[1]
    return n if n.isdigit() else ""


def _labels(items, stops):
    """{category: names} that a tracker gives stops on days with such a payment much more often than on others. It has no positions, only names."""
    every, named, by = 0, Counter(), defaultdict(lambda: [0, Counter()])
    for d, some in stops.by_day.items():
        labels = {s["label"] for s in some if s["app"] == "Life Cycle" and s["label"]}
        if labels:
            every += 1
            named.update(labels)
    for x in items:
        if x["how"] != "there":
            continue
        labels = {s["label"] for s in stops.on(x["days"]) if s["app"] == "Life Cycle" and s["label"]}
        if any(d in stops.by_day for d in x["days"]):
            by[x["category"]][0] += 1
            by[x["category"]][1].update(labels)
    out = {}
    for c, (n, found) in by.items():
        out[c] = {l for l, k in found.items() if k >= 5 and k / n >= .15 and k / n >= 3 * named[l] / max(1, every)}
    return out


def _elsewhere(tracks, x, spot):
    """How far off you were at the closest, when every tracker that knew had you far from there on every day it could have been."""
    best = None
    for d in x["days"]:
        lo, hi, known = stamp(d, "07:00"), stamp(d, "22:00"), []
        for app, t in tracks.items():
            n = max(0, bisect_left(t["starts"], lo) - 3)
            while n < len(t["entries"]) and t["entries"][n]["start"] < hi:
                e = t["entries"][n]
                n += 1
                if e["stop"] <= lo or (off := whereabouts._off(e, *spot)) is None:
                    continue
                known.append((min(e["stop"], hi) - max(e["start"], lo), off, app))
        if sum(k[0] for k in known) < .7 * (hi - lo):
            return None                                         # not known well enough to say
        near = min(known, key=lambda k: k[1])
        if near[1] < REGION * 1.5:
            return None
        best = min(best or near, near, key=lambda k: k[1])
    return best and (best[1], best[2])


def _work(conn, tracks, photos):
    from . import regular
    said = {r["item_id"]: r for r in rows(conn, "SELECT * FROM item_place")}
    ruled, shops_said = regular.found(conn), {r["shop"]: r for r in rows(conn, "SELECT * FROM shop_place")}
    papers = {}
    for r in rows(conn, "SELECT l.item_id, r.data, s.occurred_at FROM record r JOIN link l ON l.record_id=r.id JOIN source s ON s.id=r.source_id WHERE r.role='receipt'"):
        papers[r["item_id"]] = json.loads(r["data"]) | {"clock": r["occurred_at"][11:16] if r["occurred_at"] and len(r["occurred_at"]) > 15 else None, "day": r["occurred_at"] and r["occurred_at"][:10]}
    words = {}
    for r in rows(conn, "SELECT l.item_id, json_extract(r.data,'$.merchant') m FROM record r JOIN link l ON l.record_id=r.id WHERE r.role='bank'"):
        words[r["item_id"]] = r["m"]
    items = rows(conn, "SELECT i.id, i.date, i.amount, i.merchant, i.category, i.pair_id, i.account_id, a.type, a.name account, c.kind FROM item i LEFT JOIN account a ON a.id=i.account_id LEFT JOIN category c ON c.name=i.category "
                 "WHERE i.amount<0 AND i.merged_into IS NULL AND i.status!='rejected' ORDER BY i.date DESC, i.id DESC")
    texts = {i["id"]: bare(words.get(i["id"]) or i["merchant"] or "") for i in items}
    known, shops = cities(conn, list(texts.values())), defaultdict(list)
    for i in items:
        i["name"], i["city"], i["address"] = split(texts[i["id"]], known)
    around = {i["city"] for i in items if i["city"] and i["category"] in THERE and not WEB.search(texts[i["id"]])}
    for i in items:
        receipt, text = papers.get(i["id"]), texts[i["id"]]
        if receipt and receipt.get("shop_no"):
            i["name"] = f"{receipt['merchant']} #{receipt['shop_no']}"
        if receipt and receipt.get("place") and not i["city"]:
            i["city"] = next((c for c in known if c.lower().startswith(receipt["place"].lower() + ",")), receipt["place"])
        i["shop"] = shop_of(i["name"], i["city"])
        i["how"], i["how_why"] = _how(i, text, i["city"], receipt, i["id"] in ruled, around)
        i["exact"] = (receipt and receipt["day"]) or paid_on(words.get(i["id"]) or i["merchant"] or "", i["date"])
        i["clock"] = receipt and receipt["clock"]
        i["days"] = _days(i, i["exact"])
        i["by"] = "app"
        for word, by in ((shops_said.get(i["shop"]), "shop"), (said.get(i["id"]), "you")):
            if word:
                i["how"], i["how_why"], i["by"] = word["how"], "You said so" if by == "you" else "You said so for this shop", by
                i["word"] = word if word["lat"] is not None else None
        shops[i["shop"]].append(i)
    for key, some in shops.items():                             # one shop, one city: from the payments that name it
        named = Counter(x["city"] for x in some if x["city"]).most_common(1)
        for x in some:
            if named and _number(key):
                x["city"] = named[0][0]
            x["address"] = x["address"] or next((y["address"] for y in some if y["address"]), None)
    stops = Stops(whereabouts.stays(tracks, sorted((p for p in photos.values() if p["state"] in shots.USABLE), key=lambda p: p["ts"])))
    (learned, claimed), labels = _learn(shops, stops), _labels(items, stops)
    middle = defaultdict(list)
    for key, l in learned.items():
        if c := shops[key][0]["city"]:
            middle[c].append((stops.places[l["at"]]["lat"], stops.places[l["at"]]["lon"]))
    middle = {c: (median(p[0] for p in some), median(p[1] for p in some)) for c, some in middle.items()}
    for key in [k for k, l in learned.items() if (c := shops[k][0]["city"]) in middle and metres(middle[c], stops.places[l["at"]]["spot"]) > REGION]:
        del learned[key]                                        # it doesn't fit the other shops in that city
    for i in items:
        _place(i, tracks, stops, learned.get(i["shop"]), labels, middle, claimed)
    return items, shops, stops, learned


def _place(i, tracks, stops, learned, labels, middle, claimed):
    i.update(sure="", lat=None, lon=None, place=None, start=None, stop=None, app=None, why="")
    if i["how"] != "there":
        return
    city, some = i["city"] and i["city"].split(",")[0], stops.on(i["days"])
    if i["clock"]:                                              # the receipt says when, so only stops at that moment count
        at = stamp(i["days"][0], i["clock"])
        some = [s for s in some if s["start"] - 1800 <= at <= s["stop"] + 1800]
    def seen(s, sure, why):
        i.update(sure=sure, start=s["start"], stop=s["stop"], app=s["app"], why=why)
    if i.get("word"):
        i.update(sure="said", lat=i["word"]["lat"], lon=i["word"]["lon"], place=i["word"]["name"] or None, why="You said so" if i["by"] == "you" else "You said so for this shop")
        near = [s for s in some if s["lat"] is not None and metres((s["lat"], s["lon"]), (i["lat"], i["lon"])) <= NEAR]
        if near:
            i.update(start=near[0]["start"], stop=near[0]["stop"], app=near[0]["app"])
        return
    timed = next((s for d in i["days"] for s in some if s["app"] == "Life Cycle" and s["label"] in labels.get(i["category"], ()) and s["day"] == d), None)
    if learned:
        p = stops.places[learned["at"]]
        i.update(lat=round(p["lat"], 6), lon=round(p["lon"], 6), place=p["name"])
        near = [s for s in some if s["at"] is not None and metres(stops.places[s["at"]]["spot"], p["spot"]) <= NEAR]
        if near:
            s = next((s for d in i["days"] for s in near if s["day"] == d), near[0])
            seen(s, "seen", f"{s['app']} had you there" + ("" if s["day"] == i["days"][0] else ", before the bank booked it"))
        else:
            i.update(sure="usual", why="Known from the other half of this shop, which has the same number" if learned.get("twin") else "A tracker knows a place by this name" if learned["named"] else f"You stopped there on {learned['times']} of the {learned['of']} days you paid them and something knew where you were")
            if timed:
                i.update(start=timed["start"], stop=timed["stop"], app=timed["app"], why=f"Life Cycle noted “{timed['label']}” then. The position is the one known for this shop")
    else:
        fits = [s for s in some if s["at"] is not None and s["at"] not in claimed and 180 <= s["stop"] - s["start"] <= 3 * 3600]
        if i["city"] in middle:
            fits = [s for s in fits if metres(middle[i["city"]], (s["lat"], s["lon"])) <= REGION / 2]
        places = {s["at"] for s in fits}
        if len(places) == 1 and (i["exact"] or i["type"] == "credit") and (not i["city"] or i["city"] in middle):
            s = fits[0]
            p = stops.places[s["at"]]
            i.update(lat=round(p["lat"], 6), lon=round(p["lon"], 6), place=p["name"])
            seen(s, "maybe", f"The only short stop {s['app']} knows of" + (f" in or near {city}" if i["city"] in middle else "") + " that day")
        elif city:
            i.update(sure="city", place=i["city"], why="The bank gives the address, nothing knows the position" if i["address"] else "The bank names the city, nothing says which place in it")
        if timed and not i["start"]:
            i.update(start=timed["start"], stop=timed["stop"], app=timed["app"], why=(i["why"] + ". " if i["why"] else "") + f"Life Cycle noted “{timed['label']}” then")
    spot = (i["lat"], i["lon"]) if i["sure"] == "usual" else middle.get(i["city"]) if i["sure"] in ("city", "") else None
    if spot and i["start"] is None and (off := _elsewhere(tracks, i, spot)):
        i.update(sure="against", why=f"{off[1]} never had you nearer than {shots.far(off[0])} on the days it could have been paid. Someone else may have used the card, it was ordered from afar, or the tracker is wrong")


def everything(conn):
    """(items newest first, shops, stops, learned). Kept until something changes."""
    (tracks, photos, _), key = whereabouts.everything(conn)
    key = (*key, *one(conn, "SELECT (SELECT COUNT(*) FROM item) a, (SELECT COALESCE(SUM(amount),0) FROM item) b, (SELECT COUNT(*) FROM record) c, (SELECT COUNT(*) FROM item WHERE status='rejected' OR merged_into IS NOT NULL) d, (SELECT COALESCE(MAX(id),0) FROM link) e, (SELECT COALESCE(MAX(id),0) FROM decision) f, (SELECT COUNT(undone_at) FROM decision) g").values(), date.today())
    if key not in _kept:
        _kept[key] = _work(conn, tracks, photos)
        while len(_kept) > 2:
            _kept.popitem(last=False)
    return _kept[key]


def on_day(conn, day):
    """What was bought that day: on the day you were seen there, or else the day the bank gives."""
    out = []
    for i in everything(conn)[0]:
        if i["how"] != "none" and (whereabouts.day_at(i["start"]) if i["start"] else i["exact"] or i["date"][:10]) == day:
            out.append({"id": i["id"], "title": _title(i["name"]), "amount": i["amount"], "start": i["start"], "says": (i["place"] or i["address"] or i["city"] or HOW[i["how"]]) if i["how"] == "there" else HOW[i["how"]]})
    return sorted(out, key=lambda i: i["start"] or 0)
