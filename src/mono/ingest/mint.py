"""Mint's export of transactions, which other tools such as Monarch and Credit Karma copied.

Mint got its rows from the banks, so they are copies: they fill in what no statement covers, and bring the categories
and notes the user gave them. All amounts are written without a sign; the type says which way the money went.
"""
import re

from .base import Claim, Parsed, cents, guess_order, parse_date

NEEDED = {"date", "description", "amount", "transaction type", "category", "account name"}
# Mint's own names, and what they are called here. A name that isn't in this list was made up by the user.
NAMES = {k.lower(): v for k, v in {
    "Uncategorized": None, "Income": "Income", "Paycheck": "Pay", "Bonus": "Bonus or commission", "Interest Income": "Interest earned", "Investment Income": "Dividends", "Returned Purchase": None, "Reimbursement": "Reimbursement", "Rental Income": "Rent received",
    "Dividend & Cap Gains": "Dividends", "Transfer": "Between my accounts", "Credit Card Payment": "Credit card payment", "Transfer for Cash Spending": "Cash withdrawal", "Mortgage & Rent": "Housing", "Home": "Home", "Furnishings": "Furniture", "Home Improvement": "Home improvement",
    "Home Services": "Home services", "Home Supplies": "Household supplies", "Lawn & Garden": "Garden and yard", "Home Insurance": "Home or renters insurance", "Home Phone": "Utilities", "Bills & Utilities": "Utilities", "Utilities": "Utilities", "Internet": "Internet", "Mobile Phone": "Mobile phone", "Television": "Streaming video",
    "Food & Dining": "Food", "Groceries": "Groceries", "Restaurants": "Eating out", "Fast Food": "Eating out", "Coffee Shops": "Coffee and snacks", "Food Delivery": "Takeout and delivery", "Alcohol & Bars": "Alcohol and bars",
    "Auto & Transport": "Car", "Gas & Fuel": "Fuel", "Service & Parts": "Car maintenance", "Auto Insurance": "Car insurance", "Auto Payment": "Car loan", "Parking": "Parking", "Public Transportation": "Public transit", "Ride Share": "Rideshare and taxi",
    "Health & Fitness": "Health", "Doctor": "Doctor", "Dentist": "Dentist", "Eyecare": "Eye care", "Pharmacy": "Pharmacy", "Health Insurance": "Health insurance", "Gym": "Fitness and gym", "Sports": "Sports gear", "Life Insurance": "Life insurance",
    "Personal Care": "Personal care", "Hair": "Haircut", "Laundry": "Laundry and dry cleaning", "Spa & Massage": "Spa and massage", "Shopping": "Shopping", "Clothing": "Clothing and shoes", "Electronics & Software": "Electronics", "Books": "Books", "Hobbies": "Hobbies", "Sporting Goods": "Sports gear",
    "Entertainment": "Entertainment", "Movies & DVDs": "Movies and shows", "Music": "Music", "Arts": "Concerts and events", "Amusement": "Entertainment", "Newspapers & Magazines": "News and magazines", "Travel": "Travel", "Air Travel": "Flights", "Hotel": "Hotels and lodging", "Rental Car & Taxi": "Rental car", "Vacation": "Travel",
    "Kids": "Family", "Babysitter & Daycare": "Childcare", "Baby Supplies": "Baby and kids supplies", "Child Support": "Child support paid", "Kids Activities": "School and activities", "Allowance": "Allowance", "Toys": "Baby and kids supplies",
    "Pets": "Pets", "Pet Food & Supplies": "Pet food", "Pet Grooming": "Grooming and boarding", "Veterinary": "Vet", "Education": "Education", "Tuition": "Tuition", "Student Loan": "Student loan", "Books & Supplies": "Books and materials",
    "Gifts & Donations": "Giving", "Gift": "Gifts", "Charity": "Donations", "Taxes": "Taxes", "Federal Tax": "Federal tax", "State Tax": "State and local tax", "Local Tax": "State and local tax", "Property Tax": "Property tax", "Sales Tax": "Taxes",
    "Fees & Charges": "Fees", "Bank Fee": "Bank fees", "Service Fee": "Bank fees", "ATM Fee": "ATM fees", "Late Fee": "Overdraft and late fees", "Finance Charge": "Interest paid", "Trade Commissions": "Fees",
    "Business Services": "Business", "Advertising": "Advertising", "Legal": "Legal and professional", "Office Supplies": "Office supplies", "Printing": "Office supplies", "Shipping": "Postage and shipping", "Cash & ATM": "Cash withdrawal", "Check": "Check", "Loans": "Debt payments", "Loan Payment": "Debt payments",
    "Investments": "Saving and investing", "Buy": "Saving and investing", "Deposit": None, "Withdrawal": None, "Sell": None, "Financial": None, "Financial Advisor": "Legal and professional", "Misc Expenses": "Other spending", "Hide from Budgets & Trends": None}.items()}
GUESS = [(r"\b(paycheck|payroll|salary|wages)\b", "Pay"), (r"\bbonus\b", "Bonus or commission"), (r"\b(roth|ira|401k|retirement)\b", "Retirement contribution"), (r"\bstimulus\b", "Government benefits"), (r"\b(auto|car) loan\b", "Car loan"),
         (r"\b(car|vehicle) registration\b", "Registration and DMV"), (r"\bcash spending\b", "Cash withdrawal"), (r"\bloan interest\b", "Interest paid"), (r"\brefund\b.*\btax|\btax\b.*\brefund", "Tax refund")]
LOANS = {"Loan Payment", "Loans", "Loan Interest", "Auto Payment", "Student Loan"}
CHARGED = re.compile(r"protect|insur|\bfees?\b|interest|\bcharges?\b|capitali[sz]", re.I)       # makes a loan larger, as lending the money does
LENT = re.compile(r"disburse|\bnew loan\b|\bloan (advance|proceeds)\b", re.I)
INVESTING = re.compile(r"\b(ira|401k|403b|roth|brokerage|broker|invest\w*|retirement|hsa)\b", re.I)


def find(table):
    return next((n for n, r in enumerate(table[:15]) if NEEDED <= {c.strip().lower() for c in r}), None)


def suggest(name, known):
    """(category here or None, whether the user made the name up). known: the categories that exist."""
    low = name.strip().lower()
    if low in NAMES:
        return NAMES[low] if NAMES[low] in known else None, 0
    same = next((k for k in known if k.lower() == low), None) or next((c for p, c in GUESS if re.search(p, low)), None)
    return same if same in known else None, 1


def about(name):
    """The kind and last digits an account's name gives away."""
    kind = "investment" if INVESTING.search(name) else next((k for k, p in (("checking", r"check"), ("savings", r"sav"), ("credit", r"card|credit|visa|mastercard|amex"), ("loan", r"loan|mortgage")) if re.search(p, name, re.I)), None)
    return {"type": kind, "last4": m[1] if (m := re.search(r"(?:\.{2,}|[xX*]{2,}|\s)(\d{3,4})$", name)) else None}


def _kind(name, categories):
    """The kind of account, by its name or else by what mostly happens in it."""
    if kind := about(name)["type"]:
        return kind
    if name.strip().lower() == "cash":
        return "cash"
    if re.search(r"certificate of deposit|\bcds?\b", name, re.I):
        return "savings"
    share = lambda these: sum(c in these for c in categories) / len(categories)
    return "loan" if share(LOANS) > .5 else "credit" if share({"Credit Card Payment"}) > .3 else None


def _on_loan(row):
    """(sign, Mint's name to go by) for a row of a loan. Mint wrote either sign, depending on the bank, so the words decide.

    What arrives there is a payment that left another account, so here it is only money moved.
    """
    if LENT.search(row):
        return -1, "Transfer"
    return (-1, None) if CHARGED.search(row) else (1, "Transfer")


def read_mint(table, at, text, order):
    heads = [c.strip().lower() for c in table[at]]
    where = {k: heads.index(k) for k in (*NEEDED, "original description", "labels", "notes") if k in heads}
    cell = lambda row, k: row[where[k]].strip() if k in where and where[k] < len(row) else ""
    body = [(n, r) for n, r in enumerate(table[at + 1:], start=at + 2) if cell(r, "date") or cell(r, "description")]
    order, _ = guess_order([cell(r, "date") for _, r in body], order)
    out, skipped, found = Parsed("statement", text=text), 0, {}
    for n, r in body:
        when, amount, way = parse_date(cell(r, "date"), order), cents(cell(r, "amount")), cell(r, "transaction type").lower()
        if not when or amount is None or way not in ("debit", "credit") or not cell(r, "account name"):
            skipped += 1
            continue
        found.setdefault(cell(r, "account name"), []).append((n, when, -amount if way == "debit" else amount, r))
    for k, (name, mine) in enumerate(sorted(found.items(), key=lambda f: (-len(f[1]), f[0])), start=1):
        key, kind, twice = f"m{k}", about(name) | {"type": _kind(name, [cell(m[3], "category") for m in mine])}, set()
        out.sections.append({"key": key, "label": name, "type": kind["type"], "last4": kind["last4"], "lines": (min(m[0] for m in mine), max(m[0] for m in mine))})
        for n, when, amount, r in mine:
            written, shown = cell(r, "original description") or cell(r, "description"), cell(r, "description")
            if kind["type"] == "investment":                     # what happens inside these isn't spending or income
                out.trades.append({"section": key, "day": when, "action": cell(r, "category") or "From Mint", "means": _investing(cell(r, "category"), written, amount), "symbol": None, "name": written, "quantity": None, "price": None, "fee": None, "amount": amount, "line": n})
                continue
            category = cell(r, "category")
            if kind["type"] == "loan":
                sign, instead = _on_loan(written)
                amount, category = sign * abs(amount), instead or category
                was = cell(r, "transaction type").lower()
                if sign < 0 and any((when, amount, w) in twice for w in {"debit", "credit"} - {was}):      # one charge, written once with each sign
                    continue
                twice.add((when, amount, was))
            extra = {"tracker": "Mint", "category": category, "said": cell(r, "category") if category != cell(r, "category") else "", "called": shown if shown.lower() != written.lower() else "", "labels": cell(r, "labels"), "notes": cell(r, "notes")}
            out.claims.append(Claim("copy", when, amount, written, line_no=n, account_key=key, extra={a: b for a, b in extra.items() if b}))
    out.occurred_at = max([c.date for c in out.claims] + [t["day"] for t in out.trades], default=None)
    out.checks.append({"ok": None, "says": "These are Mint's copies of what your banks said. Statements go before them, and prove them where they meet"})
    out.note = f"{skipped} row(s) had no usable date, amount, type or account." if skipped else None
    if not found:
        out.status, out.note = "unread", "It looks like an export from Mint, but no transactions were found in it."
    return out


def _investing(category, written, amount):
    """What a row inside an investment account was. Mint's own category often only says "Investments", so the broker's words decide."""
    word, name = category.strip().lower(), written.lower().strip()
    said, amount = f"{word} {name}", amount or 0
    if word in ("buy", "sell"):                                # a fund can have "Dividend" in its name
        return word
    if amount <= 0 and re.search(r"from (dividend|(long|short)[- ]term cap)|reinvest|(?<![a-z])edp$|deposiedp$", said):
        return "buy" if amount else "moved"                    # nothing paid: the shares left for another broker
    if not amount:
        return "moved"
    if "solicited" in name:                                    # an order for shares of a fund, whatever the fund is called
        return "buy" if amount < 0 else "sell"
    if re.search(r"bank deposit (sweep )?@|brokerage activity", name):      # cash moved to where the broker keeps it, and back
        return "buy" if amount < 0 else "sell"
    if re.search(r"\btoa\b|acat|transfer of assets", said):
        return "moved"
    if re.search(r"dividend|\bcash div\b|cap gains?\b|cap gn\b|interest|bank int\b|income\b(?! f(un)?d)", name) and amount > 0 or re.search(r"dividend|cap gain|interest|income", word):
        return "income"
    if amount > 0 and re.search(r"(bank deposit( sweep)?|fd cl.*\*)\s*\d{6} [\d.]+$", name):        # what it paid on that many shares
        return "income"
    if re.search(r"\bfees?\b|mgmt ?fee|commission|advisor", said):
        return "fee"
    if re.search(r"\bbuy\b|\bbought\b|purchase", said):
        return "buy"
    if re.search(r"\bsell\b|\bsold\b|sale", said):
        return "sell"
    if re.search(r"contribution|deferral|deposit|transfer|electronic tfr|withdraw", said):
        return "deposit" if amount > 0 else "withdrawal"
    if amount < 0 and re.search(r"\bf(un)?ds?\b|\b(r\d|f\d|k)$|@ \$", name):
        return "buy"
    return "other"
