"""The monthly statement of federal student loans, as Aidvantage prints it: one document, a column for each loan.

What is owed is counted as the unpaid principal, since that is what the payments lead to exactly. Interest not yet paid is a few cents beside it.
"""
import re
from datetime import date, timedelta

from .base import Claim, Parsed, cents, parse_date

FIGURE = r"-?\$?[\d,]+\.\d{2}(?!\d)"
PROGRAMS = {"DLSUB": "subsidized", "DLUNSUB": "unsubsidized"}
dollars = lambda c: f"{c / 100:,.2f}"


def is_statement(text):
    return all(re.search(p, text) for p in (r"Loan Information as of", r"Loan ID\s+\d+-\d+", r"Unpaid Principal\s", r"Applied to Principal", r"Life of Loan Payments"))


def read_statement(text):
    lines = text.splitlines()
    out = Parsed("statement", text=text, institution="Aidvantage")
    head = next(n for n, l in enumerate(lines) if re.search(r"Loan ID\s+\d+-\d+", l))
    loans = re.findall(r"\d+-\d+", lines[head])
    first = max((n for n in range(head) if "Loan Information as of" in lines[n]), default=0)

    def row(words):
        """(line, a figure for each loan, the total)"""
        for n, l in enumerate(lines[first:], start=first):
            if m := re.match(rf"\s*{words}[‡\d]?\s+(.*)$", l):
                figures = [cents(f.replace("$", "")) for f in re.findall(FIGURE, m[1])]
                if len(figures) == len(loans) + 1:
                    return n, figures[:-1], figures[-1]
        return None, None, None

    span = re.search(r"Billing Period Summary\s+(\S+) to (\S+)", text)
    start, end = (parse_date(d) for d in span.groups()) if span else (None, None)
    of = {k: row(w) for k, w in {"principal": "Unpaid Principal", "interest": "Unpaid Interest", "balance": "Current Balance", "paid": "Payments Received", "to_interest": "Applied to Interest",
                                 "to_principal": "Applied to Principal", "original": "Original Principal", "capitalized": "Capitalized Interest", "reduction": "Principal Reduction"}.items()}
    if not end or any(of[k][1] is None for k in ("principal", "paid", "to_interest", "to_principal")):
        out.status, out.note = "unread", "It looks like a student loan statement, but its figures weren't found."
        return out
    programs = next((p for l in lines if (p := re.findall(r"\b[A-Z]{4,}\b", l)) and re.match(r"\s*Loan Program", l)), [])
    days = next((d for l in lines if re.match(r"\s*Last Payment Effective", l) and (d := re.findall(r"\d\d/\d\d/\d\d(?:\d\d)?", l))), [])
    before = (date.fromisoformat(start) - timedelta(days=1)).isoformat()
    wrong = []
    for n, loan in enumerate(loans):
        at = lambda k: of[k][1][n] if of[k][1] else None
        kind = PROGRAMS.get(programs[n] if len(programs) == len(loans) else "", "")
        group, number = loan.split("-")
        out.sections.append({"key": loan, "label": f"Student loan {loan}" + (f", {kind}" if kind else ""), "type": "loan", "last4": f"{int(group):02}{int(number):02}", "lines": (first + 1, len(lines))})
        if at("paid"):
            day = parse_date(days[n]) if len(days) == len(loans) else end
            out.claims.append(Claim("bank", day, at("paid"), "Payment received", line_no=of["paid"][0] + 1, part=n, account_key=loan, extra={"category": "Between my accounts"}))
            if at("to_interest"):
                out.claims.append(Claim("bank", day, -at("to_interest"), "Interest charged", line_no=of["to_interest"][0] + 1, part=n, account_key=loan, extra={"category": "Interest paid"}))
        out.balances += [{"as_of": before, "amount": -(at("principal") + at("to_principal")), "account_key": loan}, {"as_of": end, "amount": -at("principal"), "account_key": loan}]
        if at("paid") != at("to_interest") + at("to_principal"):
            wrong.append(f"loan {loan}: the payment isn't its interest and principal together")
        if at("balance") is not None and at("interest") is not None and at("balance") != at("principal") + at("interest"):
            wrong.append(f"loan {loan}: principal and interest don't make up its balance")
        if None not in (at("original"), at("capitalized"), at("reduction")) and at("original") + at("capitalized") + at("reduction") != at("principal"):
            wrong.append(f"loan {loan}: what was borrowed and paid back doesn't lead to its principal")
    wrong += [f"{k.replace('_', ' ')} adds up to {dollars(sum(v[1]))}, not {dollars(v[2])}" for k, v in of.items() if v[1] and sum(v[1]) != v[2]]
    out.checks.append({"ok": not wrong, "says": "; ".join(wrong) or f"What was borrowed, paid and applied leads to the principal of each of the {len(loans)} loans, and every total adds up"})
    out.occurred_at = end
    return out
