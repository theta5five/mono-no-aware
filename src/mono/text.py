"""Wording shared by messages."""


def money(amount, currency="USD"):
    return f"{'-' if amount < 0 else ''}{abs(amount) / 100:,.2f} {currency}"
