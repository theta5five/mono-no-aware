"""OFX/QFX downloads, also called Quicken files, of banks and of brokers. Handles old SGML files (unclosed tags) and XML ones.

What happens inside an investment account becomes trades and holdings, never spending or income. See investments.py.
"""
import hashlib
import html
import re
from decimal import Decimal, InvalidOperation

from .base import Claim, Parsed, cents, parse_date


def _tag(block, name):
    m = re.search(rf"<{name}>([^<\r\n]*)", block, re.I)
    return html.unescape(m[1]).strip() if m else ""


def read_ofx(text):
    out = Parsed("statement", text=text)
    for block in re.findall(r"<(?:CC)?STMTRS>.*?(?=</(?:CC)?STMTRS>|\Z)", text, re.S | re.I):
        card = block[:4].upper() == "<CCS"
        number = _tag(block, "ACCTID")
        key = hashlib.sha256(f"{_tag(block, 'BANKID')}|{number}".encode()).hexdigest()[:24]
        kind = "credit" if card else {"SAVINGS": "savings", "CREDITLINE": "loan"}.get(_tag(block, "ACCTTYPE").upper(), "checking")
        label = {"credit": "Card", "savings": "Savings", "loan": "Loan"}.get(kind, "Checking")
        out.accounts[key] = {"name": f"{label} {number[-4:]}", "type": kind, "ref": key,
                             "currency": _tag(block, "CURDEF") or None}
        for m in re.finditer(r"<STMTTRN>(.*?)(?=</STMTTRN>|<STMTTRN>|</BANKTRANLIST>|\Z)", block, re.S | re.I):
            trn = m[1]
            when, amount = parse_date(_tag(trn, "DTPOSTED")), cents(_tag(trn, "TRNAMT"))
            if not when or amount is None:
                continue
            name, memo = _tag(trn, "NAME"), _tag(trn, "MEMO")
            line_no = text.count("\n", 0, text.find(trn)) + 1
            out.claims.append(Claim("bank", when, amount, name or memo or "Unknown", line_no=line_no, account_key=key,
                                    extra={k: v for k, v in {"fitid": _tag(trn, "FITID"), "memo": memo}.items() if v}))
        if ledger := re.search(r"<LEDGERBAL>(.*?)(?=</LEDGERBAL>|<AVAILBAL>|\Z)", block, re.S | re.I):
            amount, when = cents(_tag(ledger[1], "BALAMT")), parse_date(_tag(ledger[1], "DTASOF"))
            if amount is not None and when:
                out.balances.append({"as_of": when, "amount": amount, "account_key": key})
    _investments(out, text)
    out.institution = _tag(text, "ORG") or None
    out.occurred_at = max([c.date for c in out.claims] + [t["day"] for t in out.trades] + [p["as_of"] for p in out.holdings], default=None)
    if not out.claims and not out.balances and not out.trades:
        out.status, out.note = "unread", "No transactions or balance found in this OFX file."
    return out


# Investment accounts

HAPPENED = re.compile(r"<(BUY(?:DEBT|MF|OPT|OTHER|STOCK)|SELL(?:DEBT|MF|OPT|OTHER|STOCK)|INCOME|REINVEST|RETOFCAP|INVEXPENSE|MARGININTEREST|SPLIT|TRANSFER|JRNLSEC|JRNLFUND|CLOSUREOPT|INVBANKTRAN)>(.*?)</\1>", re.S | re.I)
WORDS = {"BUY": "Buy", "SELL": "Sell", "RETOFCAP": "Return of capital", "INVEXPENSE": "Expense", "MARGININTEREST": "Margin interest", "SPLIT": "Split", "TRANSFER": "Transfer", "JRNLSEC": "Journal", "JRNLFUND": "Journal", "CLOSUREOPT": "Option closed"}
INCOME = {"DIV": "Dividend", "INTEREST": "Interest", "CGLONG": "Long term capital gain", "CGSHORT": "Short term capital gain", "MISC": "Other income"}
MEANS = {"BUY": "buy", "SELL": "sell", "RETOFCAP": "income", "INVEXPENSE": "fee", "MARGININTEREST": "fee", "SPLIT": "split", "TRANSFER": "moved", "JRNLSEC": "moved", "JRNLFUND": "other", "CLOSUREOPT": "other"}
SWEEP = re.compile(r"insured cash|bank deposit|deposit sweep|cash (?:sweep|account|reserve)|money market|sweep", re.I)


def _number(text):
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None


def _plain(text):
    """'59.879000' as '59.879'."""
    n = _number(text)
    return None if n is None else f"{n.normalize():f}"


def _said(memo):
    """'VANECK GOLD MINERS ETF 122625   25... AS OF 12-26-25' without the figures brokers tack on."""
    return re.sub(r"\s+", " ", re.sub(r"\s+TRACE # ?\d+.*$", "", re.sub(r"(\s+\d{6})?\s*[\d,.]*\.\.\. AS OF.*$", "", memo))).strip()


def _investments(out, text):
    blocks = [(m.start(), m[0]) for m in re.finditer(r"<INVSTMTRS>.*?(?=</INVSTMTRS>|\Z)", text, re.S | re.I)]
    if not blocks:
        return
    papers = {}
    for m in re.finditer(r"<SECINFO>.*?(?=</SECINFO>|\Z)", text, re.S | re.I):
        name = re.sub(r"\s+", " ", re.sub(r"\s*\^?\s*\([A-Z0-9]{6,9}\)$|\s*\^\s*$", "", _tag(m[0], "SECNAME"))).strip()
        papers[_tag(m[0], "UNIQUEID")] = {"symbol": _tag(m[0], "TICKER"), "name": name}
    for _, block in blocks:                                    # a row can say more than the list, which may only have 'Rate: 10.000%' or a brand
        for m in HAPPENED.finditer(block):
            if uid := _tag(m[2], "UNIQUEID"):
                paper, said = papers.setdefault(uid, {"symbol": "", "name": ""}), _said(_tag(m[2], "MEMO"))
                if said and (paper["name"].startswith("Rate:") or len(said) > len(paper["name"])):
                    paper["name"] = said
    broker = _tag(text, "ORG")
    parts = []
    for at, block in blocks:
        number = _tag(block, "ACCTID")
        key = hashlib.sha256(f"{_tag(block, 'BROKERID')}|{number}".encode()).hexdigest()[:24]
        sweep = lambda uid: bool(SWEEP.search(papers.get(uid, {}).get("name", ""))) and not papers[uid]["symbol"]
        done = []
        for m in HAPPENED.finditer(block):
            done += _event(m[1].upper(), m[2], papers, sweep, text.count("\n", 0, at + m.start()) + 1)
        held, unpriced = _held(block, papers, sweep, text, at)
        ira = any(re.search(r"\bIRA\b", t["name"]) for t in done if t["means"] in ("deposit", "withdrawal"))
        about = {"name": " ".join(filter(None, [broker, "IRA" if ira else None, number[-4:]])), "type": "investment", "ref": key, "currency": _tag(block, "CURDEF") or None,
                 "last4": number[-4:], "access": "locked" if ira else "invested"}
        out.trades += [{**t, "section": key} for t in done]
        if held:
            day = max(p["as_of"] for p in held)
            cash, loan = cents(_tag(block, "AVAILCASH")) or 0, cents(_tag(block, "MARGINBALANCE")) or 0
            paper = sum(p["value"] for p in held if p["symbol"] != "CASH")
            if loan == -paper:                                # LPL writes what the holdings are worth here, with a minus. Nothing was borrowed
                loan = 0
            if cash and not any(p["symbol"] == "CASH" for p in held):
                held.append({"as_of": day, "symbol": "CASH", "name": "Cash", "kind": "Cash", "quantity": None, "price": None, "value": cash, "cost": cash, "line": None})
            if loan:
                held.append({"as_of": day, "symbol": "MARGIN", "name": "Borrowed from the broker", "kind": "Cash", "quantity": None, "price": None, "value": loan, "cost": None, "line": None})
            out.holdings += [{**p, "as_of": day, "section": key} for p in held]
            out.balances.append({"as_of": day, "amount": sum(p["value"] for p in held), "account_key": key})
            out.checks.append({"ok": not unpriced, "says": f"Shares times price gives the value of each of the {len(held)} holdings in {about['name']}" if not unpriced
                               else f"Shares times price doesn't give the value of {', '.join(unpriced[:4])} in {about['name']}"})
        parts.append(about)
    if len(parts) + len(out.accounts) == 1:
        out.accounts[parts[0]["ref"]] = parts[0]
        for f in out.trades + out.holdings:
            f["section"] = None
    else:                                                      # several accounts in one file: each is a part that gets its own account
        out.sections = [{"key": a["ref"], "label": a["name"], "type": a["type"], "last4": a.get("last4") or a["name"][-4:]} for a in [*out.accounts.values(), *parts]]
        out.accounts = {}
    if out.trades:
        out.checks.append({"ok": None, "says": "A Quicken file states no totals for what happened, so nothing proves those rows"})


def _event(tag, body, papers, sweep, line):
    uid, day = _tag(body, "UNIQUEID"), parse_date(_tag(body, "DTTRADE") or _tag(body, "DTPOSTED"))
    if not day:
        return []
    paper, verb = papers.get(uid, {"symbol": "", "name": ""}), re.match(r"BUY|SELL|\w+", tag)[0]
    amount = cents(_tag(body, "TOTAL") or _tag(body, "TRNAMT"))
    fees = sum(abs(cents(_tag(body, f)) or 0) for f in ("COMMISSION", "FEES", "TAXES", "LOAD"))
    row = {"day": day, "action": WORDS.get(verb, verb.title()), "means": MEANS.get(verb, "other"), "symbol": paper["symbol"] or None, "name": paper["name"] or _said(_tag(body, "MEMO")),
           "quantity": _plain(_tag(body, "UNITS")), "price": _plain(_tag(body, "UNITPRICE")), "fee": fees or None, "amount": amount, "line": line}
    if verb in ("BUY", "SELL") and sweep(uid):                 # cash moving to where the broker keeps cash
        return []
    if verb == "INVBANKTRAN":
        kind, said = _tag(body, "TRNTYPE").upper(), _said(_tag(body, "MEMO") or _tag(body, "NAME"))
        means = "fee" if kind in ("FEE", "SRVCHG") else "income" if kind in ("INT", "DIV") else "deposit" if (amount or 0) > 0 else "withdrawal"
        return [{**row, "action": {"fee": "Fee", "income": "Interest" if kind == "INT" else "Dividend", "deposit": "Deposit", "withdrawal": "Withdrawal"}[means], "means": means, "name": said, "symbol": None}]
    if verb == "INCOME":
        return [{**row, "action": INCOME.get(_tag(body, "INCOMETYPE").upper(), "Income"), "means": "income"}]
    if verb == "REINVEST":                                     # one record for what came in and what it bought
        size = abs(amount or 0)
        return [{**row, "action": INCOME.get(_tag(body, "INCOMETYPE").upper(), "Income"), "means": "income", "amount": size, "quantity": None, "price": None, "fee": None}, {**row, "action": "Reinvest", "means": "buy", "amount": -size}]
    if verb == "INVEXPENSE" and amount:
        row["amount"] = -abs(amount)
    return [row]


def _held(block, papers, sweep, text, at):
    """(holdings, names whose shares times price miss the stated value by more than rounding)"""
    out, off = [], []
    for m in re.finditer(r"<POS(STOCK|MF|OTHER|DEBT|OPT)>.*?(?=</POS\1>|\Z)", block, re.S | re.I):
        uid, value, day = _tag(m[0], "UNIQUEID"), cents(_tag(m[0], "MKTVAL")), parse_date(_tag(m[0], "DTPRICEASOF"))
        if not value or not day:
            continue
        paper = papers.get(uid, {"symbol": "", "name": ""})
        if sweep(uid):
            out.append({"as_of": day, "symbol": "CASH", "name": paper["name"], "kind": "Cash", "quantity": None, "price": None, "value": value, "cost": value, "line": text.count("\n", 0, at + m.start()) + 1})
            continue
        units, price = _number(_tag(m[0], "UNITS")), _number(_tag(m[0], "UNITPRICE"))
        if m[1].upper() in ("STOCK", "MF") and units is not None and price is not None and abs(units * price * 100 - value) > max(1, abs(units) / 2 + 1):      # a price in whole cents
            off.append(paper["symbol"] or paper["name"])
        out.append({"as_of": day, "symbol": paper["symbol"] or uid, "name": paper["name"], "kind": {"STOCK": "Stocks and funds on the exchange", "MF": "Mutual funds", "DEBT": "Bonds", "OPT": "Options"}.get(m[1].upper(), "Other"),
                    "quantity": _plain(_tag(m[0], "UNITS")), "price": _plain(_tag(m[0], "UNITPRICE")), "value": value, "cost": None, "line": text.count("\n", 0, at + m.start()) + 1})
    return out, off
