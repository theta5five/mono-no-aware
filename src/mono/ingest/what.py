"""What is this document? Every kind is weighed by what the print says, and the reasons are kept to show.

A guess is only where reading starts. What settles it is whether the reading can be proven: rows that lead from
one balance to the next, lines that make up a total, pay minus deductions that leaves the net. See prove().
"""
import re

KINDS = {"statement": "Statement", "receipt": "Receipt", "paystub": "Paycheck stub", "bill": "Bill or invoice", "tax": "Tax form", "document": "Other document, nothing to count"}

# kind: [(weight, pattern, what to say when it is there)]
SIGNS = {
    "statement": [
        (2, r"statement (period|date)|for the period|statement closing", "it names a statement period"),
        (2, r"(beginning|opening|previous|starting) (statement )?balance|balance (brought )?forward", "it states an opening balance"),
        (2, r"(ending|closing|new) (statement )?balance", "it states a closing balance"),
        (1, r"account (number|no\b)", "it has an account number"),
        (1, r"page \d+ of \d+", "its pages are numbered"),
    ],
    "receipt": [
        (2, r"\b(grand total|total sale|amount paid|fuel total)\b|^\s*total\b", "it has a total"),
        (2, r"\b(change due|cash tend|tender(ed)?|approved|auth(orization)? (code|no)|card ?#|entry method|visa|mastercard)\b", "it says how it was paid"),
        (2, r"\b(sub\s?-?total)\b", "it has a subtotal"),
        (1, r"\b(thank you|cashier|register|store #|receipt|server|table \d+)\b", "it has the wording of a shop"),
    ],
    "paystub": [
        (3, r"\bgross (pay|earnings|wages)\b|\btotal gross\b", "it states gross pay"),
        (3, r"\bnet (pay|check|wages)\b|take[- ]home pay", "it states net pay"),
        (2, r"\bpay (period|date)\b|\b(check|payment|advice) date\b|\bpay (begin|end)", "it has a pay period or pay date"),
        (3, r"\b(federal (income )?(tax|withholding)|fed(eral)? w/?h|fica|oasdi|medicare|social security (tax|employee))\b", "it lists taxes taken from pay"),
        (1, r"\b(deductions|earnings statement|employee (id|name|no)|ytd|hourly)\b", "it has the wording of payroll"),
    ],
    "bill": [
        (3, r"\binvoice\b|\bbill to\b", "it calls itself an invoice"),
        (2, r"\b(amount|balance|total) (now )?due\b|pay this amount|please pay", "it asks for an amount"),
        (2, r"\bdue (date|by|on)\b|\bpayment due\b", "it has a due date"),
        (2, r"\b(service address|meter (reading|number)|kwh|therms|billing period)\b", "it bills for a service"),
    ],
    "tax": [
        (6, r"\bform\s+(w-?2|1099(-[a-z]+)?|1098(-[a-z])?|1040|5498|1095)\b|wage and tax statement", "it names a tax form"),
        (2, r"\btax year\b|\bomb no\b", "it has the wording of a tax form"),
        (1, r"internal revenue service", "it mentions the tax office"),
    ],
}
PAID = re.compile(SIGNS["receipt"][1][1], re.I)
ALONE = ("paystub", "bill", "tax")                          # kinds no other reader should get to first, when the print is plain


def guess(text, tables=(), drawn=(), wrong=()):
    """Kinds from most to least likely: [{kind, name, score, why, wrong}]. drawn: kinds of table the user marked."""
    found = []
    for kind, signs in SIGNS.items():
        hits = [(w, says) for w, p, says in signs if re.search(p, text, re.I | re.M)]
        score, why = sum(w for w, _ in hits), [s for _, s in hits]
        if kind == "statement":
            rows = [t for t in tables if t["kind"] == "transactions" and sum(r["state"] == "row" for r in t["rows"]) > 1]
            if rows:
                score, why = score + 2, why + ["it has a table of dated rows with amounts"]
            if any(c["ok"] and "follows from row" in c["says"] for t in tables for c in t["checks"]):
                score, why = score + 2, why + ["it has a running balance"]
            if {"transactions", "checks"} & set(drawn):
                score, why = score + 20, ["you marked a table of transactions on it", *why]
        elif kind == "receipt" and "items" in drawn:
            score, why = score + 20, ["you marked the things bought on it", *why]
        elif kind == "paystub" and {"earnings", "deductions"} & set(drawn):
            score, why = score + 20, ["you marked earnings or deductions on it", *why]
        elif kind == "bill" and PAID.search(text):
            score = max(0, score - 3)
        found.append({"kind": kind, "name": KINDS[kind], "score": score, "why": why, "wrong": kind in wrong})
    found.append({"kind": "document", "name": KINDS["document"], "score": 1, "why": ["nothing in it can be counted"], "wrong": "document" in wrong})
    return sorted(found, key=lambda g: (g["wrong"], -g["score"]))


def plain(guesses):
    """The kind to try first when the print leaves little doubt, or None."""
    first, second = guesses[0], next((g for g in guesses[1:] if not g["wrong"]), {"score": 0})
    return first["kind"] if first["score"] >= 6 and first["score"] >= second["score"] + 2 else None
