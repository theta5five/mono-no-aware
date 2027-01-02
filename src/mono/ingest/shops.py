"""Receipts and orders of shops whose layout is known, and online orders that only state a total.

The general reader (paper.read_receipt) takes the first words for the shop and only sees lines with a name and a price. These
print the address first, put "2@3.50" and the price on a line of their own, and write money given back with a minus. Costco
prints a discount by the number of what it is for, and what it saved in all below the total.
Each reading says whether its lines make up the total.
"""
import re

from .base import MONEY, Claim, Parsed, cents, parse_date

DEPOT = "The Home Depot"
TILL = re.compile(r"^\s*(\d{4})\s+(\d{5})\s+(\d{5})\s+(\d{2}/\d{2}/\d{2})\s+\d{1,2}:\d{2}", re.M)      # shop, till, number, date
PLACE = re.compile(r"([A-Z][A-Z .]+?),?\s+[A-Z]{2}\b\.?(?:\s+\d{5})?")
CARD = re.compile(r"(?:X{6,}|\*{3,}|ending (?:in|with)\s+)(\d{4})\b", re.I)
PRICE = r"-?\$?[\d,]+\.\d\d"
ITEM = re.compile(rf"^\s*(\d{{12,14}}|\d{{4}}-\d{{3}}-\d{{3}})\s+(.+?)(?:\s*<\w>)?(?:\s{{2,}}({PRICE}))?\s*$")
EACH = re.compile(rf"^\s*(\d+)\s*@\s*({PRICE})\s+({PRICE})\s*$")
OFF = re.compile(rf"^\s*(.*(?:savings|discount|coupon|% off).*?)\s{{2,}}(-\$?[\d,]+\.\d\d)\s*$", re.I)
SUM = re.compile(rf"^\s*(subtotal|sales tax|total)\s+({PRICE.replace('-?', '(?:-)?')})\s*$", re.I)


def _title(text):
    return " ".join(w.capitalize() for w in text.split())


def _done(text, day, total, merchant, lines, line_no, extra):
    """total and lines: what was paid, as printed. Money paid is negative here."""
    adds = bool(lines) and sum(n["amount"] for n in lines) == total
    out = Parsed("receipt", text=text, occurred_at=day, note=None if adds or not lines else "The lines read don't add up to the total, so some may be misread.")
    lines = [{**n, "amount": -n["amount"]} for n in lines]
    out.claims.append(Claim("receipt", day, -total, merchant, line_no=line_no, confidence=.95 if adds else .7, extra={"adds_up": adds, **{k: v for k, v in extra.items() if v}}, lines=lines))
    return out


def _till(text):
    """A paper receipt, as The Home Depot prints and mails it."""
    top = TILL.search(text)
    if not top or not re.search(r"RETURN POLICY DEFINITIONS|homedepot|HOME DEPOT|REFUND-CUSTOMER COPY", text):
        return None
    rows, lines, sums, waiting, at = text.splitlines(), [], {}, None, None
    start = text[:top.start()].count("\n")
    for n, row in enumerate(rows[start:], start=start + 1):
        if m := SUM.match(row):
            sums[m[1].lower()] = cents(m[2])
            if m[1].lower() == "total":
                at = n
                break
        elif m := ITEM.match(row):
            waiting = {"description": m[2].strip(), "quantity": None, "amount": None}
            lines.append(waiting)
            if m[3]:
                waiting["amount"] = cents(m[3])
        elif m := EACH.match(row):
            if waiting and waiting["amount"] is None:
                waiting |= {"quantity": float(m[1]), "amount": cents(m[3])}
        elif (m := OFF.match(row)) and lines:
            lines.append({"description": f"{m[1].strip()}, {lines[-1]['description']}", "quantity": None, "amount": cents(m[2])})
        elif waiting and not waiting.get("long") and re.search(r"[A-Za-z]{2}", row) and not MONEY.search(row):
            waiting |= {"description": row.strip(), "long": True}          # the second line names it in more words
    if "total" not in sums or not at:
        return None
    lines = [{k: n[k] for k in ("description", "quantity", "amount")} for n in lines if n["amount"] is not None]
    if sums.get("sales tax"):
        lines.append({"description": "Sales tax", "quantity": None, "amount": sums["sales tax"]})
    head = "\n".join(rows[:start])
    place = PLACE.search(head.splitlines()[1] if len(head.splitlines()) > 1 and "," in head.splitlines()[1] else re.sub(r"^.*(?:PKWY|BLVD|AVE|ST|RD|DR|WAY)\.\s+", "", head.splitlines()[0]) if head.strip() else "")
    job = re.search(r"PO/JOB NAME:[ \t]*(.*[A-Za-z].*)", text)
    back = re.search(r"ORIG REC:\s*(\d{4})\s+(\d{3})\s+(\d{5})\s+(\S+)", text)
    card = CARD.search(text)
    return _done(text, parse_date(top[4], "MDY"), sums["total"], DEPOT, lines, at, {"place": _title(place[1]) if place else None, "shop_no": top[1], "order": f"{top[1]} {top[2]} {top[3]}",
                 "card": card and card[1], "job": job and job[1].strip(), "refund_of": back and f"{back[1]} {back[2].zfill(5)} {back[3]}"})


def _order(text):
    """An online order of The Home Depot: the page of the order, or the confirmation."""
    number = re.search(r"Order (?:Number:|#)\s*(W[A-Z]\d+)", text)
    when = re.search(r"(?:Date Ordered|Placed on):\s*(.+)", text)
    if not number or not when:
        return None
    amount = lambda name: cents(m[1]) if (m := re.search(rf"\b{name}:?\s+({PRICE})", text)) else None
    total = amount("Order Total") or amount(r"(?<!Sub)(?<!Line )Total")
    rows = text.splitlines()
    head = next((n for n, l in enumerate(rows) if re.match(r"\s*Item\s{3,}.*(Qty|Price)", l)), None)
    if not total or head is None:
        return None
    lines, last, at = [], None, next(n for n, l in enumerate(rows, 1) if re.search(r"\bTotal:?\s+\$", l) and not re.search("Subtotal", l))
    ends = lambda l: re.match(r"\s*(Payment Information|Subtotal)\b", l)
    for l in rows[head + 1:]:
        if ends(l):
            break
        found = MONEY.findall(l)
        q = re.search(rf"\s{{2,}}(\d+)\s{{2,}}", l)
        if found and q:
            last = {"description": re.split(r"\s{2,}", l.strip())[0], "quantity": float(q[1]) if q[1] != "1" else None, "amount": cents(found[-1])}
            lines.append(last)
        elif last and l.strip() and not re.match(r"\s*(Model|Store SKU|Available|Item picked)", l) and not found:
            last["description"] += " " + l.strip()
        elif re.match(r"\s*(Model|Store SKU|Available)", l):
            last = None
    subtotal, off, tax, delivery = amount("Subtotal"), amount("Discount"), amount("Sales Tax"), amount("Delivery")
    if off and lines and sum(n["amount"] for n in lines) == subtotal:      # else the prices shown have it taken off already
        lines.append({"description": "Discount", "quantity": None, "amount": -abs(off)})
    for name, v in (("Delivery", delivery), ("Sales tax", tax)):
        if v:
            lines.append({"description": name, "quantity": None, "amount": v})
    card = CARD.search(text)
    return _done(text, parse_date(when[1].strip(), "MDY"), total, DEPOT, lines, at, {"order": number[1], "card": card and card[1], "online": True})


def _checkout(text, name, made):
    """The last page of an online checkout: a number, a total, the card. It has no date, so the day the file was made stands for it."""
    if not re.search(r"Your order is confirmed", text) or not made:
        return None
    total = re.search(rf"Show order summary\s+({PRICE})", text) or re.search(rf"ending with \d{{4}}\s*-\s*({PRICE})", text)
    if not total:
        return None
    shop = re.search(r"-\s*([^-]+?)\s*-\s*Checkout", name)
    number, card = re.search(r"\bOrder\s+#?(\w*\d+)", text), CARD.search(text)
    out = _done(text, made, cents(total[1]), shop[1] if shop else "Online shop", [], next(n for n, l in enumerate(text.splitlines(), 1) if total[1] in l), {"order": number and number[1], "card": card and card[1], "online": True})
    out.note = "It only states a total, not what was bought. It has no date either, so the day the page was saved is used."
    return out


COSTCO = re.compile(r"^\s*(\S.*?)\s+#(\d{2,4})\s*$", re.M)
SOLD = re.compile(rf"^\s*(?:[A-Z]\s+)?(\d{{1,8}})\s+(\S.*?)\s+({PRICE}-?)(?:\s+[A-Z])?\s*$")
LESS = re.compile(rf"^\s*\d{{1,8}}\s*/\s*(\S.*?)\s+({PRICE}-)(?:\s+[A-Z])?\s*$")
TENDER = re.compile(rf"^\s*([A-Z][A-Z ]*?(?:REBATE|REWARD|SHOP CARD|GIFT CARD|CERTIFICATE)[A-Z ]*?)\s+({PRICE})\s*$")


def _costco(text):
    """A receipt of a Costco warehouse or its pumps. What a rebate or a shop card paid is taken off, so the amount is what the
    card was charged. The card's number is left alone: paying by phone prints another one than the card's own."""
    shop = COSTCO.search(text)
    if not shop or not re.search(r"costco", text, re.I):
        return None
    city = PLACE.search("\n".join(text[shop.end():].strip().splitlines()[1:2]).strip())
    extra, rows = {"shop_no": shop[2], "place": _title(city[1]) if city else None}, text.splitlines()
    find = lambda pattern: re.search(pattern, text, re.M)
    if (gallons := find(rf"^\s*Pump\s+Gallons\s+Price\s*\n\s*\d+\s+(\d+\.\d{{2,3}})\s+\$?(\d+\.\d{{2,3}})")) and (total := find(rf"^\s*Total Sale\s+({PRICE})\s*$")):
        day, clock, number = find(r"^\s*Date:\s+(\d\d/\d\d/\d\d(?:\d\d)?)"), find(r"^\s*Time:\s+(\d\d:\d\d)"), find(r"^\s*Invoice#\s+(\d+)")
        if not day:
            return None
        product = re.search(rf"^\s*Product\s+Amount\s*\n((?:.*\n)*?)\s*Total Sale", text, re.M)
        lines = [{"description": m[1], "quantity": float(gallons[1]), "amount": cents(m[2])} for l in (product[1] if product else "").splitlines() if (m := re.match(rf"\s*(\S.*?)\s+({PRICE})\s*$", l))]
        if len(lines) != 1:
            lines = [n | {"quantity": None} for n in lines]
        name, paid, extra = "Costco Gas", cents(total[1]), extra | {"gallons": float(gallons[1]), "order": number and number[1]}
    else:
        end = next((n for n, l in enumerate(rows, 1) if re.match(rf"\s*\*+\s+TOTAL\s+{PRICE}-?\s*$", l)), None)
        day = find(r"^\s*(\d\d/\d\d/\d{4})\s+(\d\d:\d\d)\b")
        if not end or not day:
            return None
        clock, number = re.search(r"\d\d:\d\d", day[0]), find(r"Trm:\s*(\d+)\s+Trn:\s*(\d+)")
        lines, by_number, each = [], {}, None
        for l in rows[text[:shop.end()].count("\n") + 1:end - 1]:
            if m := LESS.match(l):
                of = by_number.get(m[1], m[1] if re.search("[A-Za-z]", m[1]) else None)
                lines.append({"description": "Instant savings" + (f", {of}" if of else ""), "quantity": None, "amount": cents(m[2])})
            elif re.match(rf"\s*(SUBTOTAL|TAX)\s+{PRICE}-?\s*$", l):
                if "TAX" in l and (tax := cents(MONEY.findall(l)[-1])):
                    lines.append({"description": "Sales tax", "quantity": None, "amount": tax})
            elif m := re.match(rf"\s*(\d+)\s*@\s*{PRICE}\s*$", l):
                each = float(m[1])
            elif m := SOLD.match(l):
                by_number[m[1]] = m[2]
                lines.append({"description": m[2], "quantity": each, "amount": cents(m[3])})
                each = None
            elif (m := re.match(r"\s*[A-Z]{2}/(\d+)\s*$", l)) and lines:                   # what the deposit on the line above is for
                lines[-1]["description"] += f", {by_number[m[1]]}" if m[1] in by_number else ""
            elif lines and re.match(r"\s+[A-Z][A-Z0-9 &'.-]+$", l):                         # a long name goes on
                lines[-1]["description"] += " " + l.strip()
        name, total = "Costco", cents(MONEY.findall(rows[end - 1])[-1])
        given = [(m[1], cents(m[2])) for l in rows[end:] if (m := TENDER.match(l))]
        rest = total - sum(v for _, v in given)
        if given and total > 0 and rest > 0:
            lines += [{"description": f"Paid with {k.capitalize()}", "quantity": None, "amount": -v} for k, v in given]
            total = rest
        paid, extra = total, extra | {"order": number and f"{number[1]} {number[2]}"}
    at = next(n for n, l in enumerate(rows, 1) if re.match(r"\s*(\*+\s+TOTAL|Total Sale)\b", l))
    out = _done(text, parse_date(day[1], "MDY"), paid, name, lines, at, extra)
    if clock:
        out.occurred_at += f"T{clock[1] if clock.re.groups else clock[0]}:00"
    return out


def read(text, name="", made=None):
    """None when this is none of them. made: the day the file was made, as it says itself."""
    return _till(text) or _costco(text) or _order(text) or _checkout(text, name, made)


def made_on(data):
    """The day a PDF says it was made."""
    m = re.search(rb"/CreationDate\s*\(D:(\d{4})(\d{2})(\d{2})", data)
    return b"-".join(m.groups()).decode() if m else None
