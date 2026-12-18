"""What the user cares about. Anything switched off is left out on purpose, not missing."""
from .db import rows

DEFAULTS = {
    "location": True,      # read where photos, tracks and car logs were
    "receipt": True,       # point out purchases without a receipt
    "account": True,       # point out items without an account
    "asset": False,        # point out items not tied to a car, house or other thing
    "prices": True,        # look up crypto prices about once a day
}


def prefs(conn):
    return DEFAULTS | {r["key"]: r["value"] == "1" for r in rows(conn, "SELECT key, value FROM preference") if r["key"] in DEFAULTS}
