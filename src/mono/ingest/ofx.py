"""OFX/QFX bank downloads. Handles old SGML files (unclosed tags) and XML ones."""
import hashlib
import html
import re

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
    out.institution = _tag(text, "ORG") or None
    out.occurred_at = max((c.date for c in out.claims), default=None)
    if not out.claims and not out.balances:
        out.status, out.note = "unread", "No transactions or balance found in this OFX file."
    return out
