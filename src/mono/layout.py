"""python -m mono layout 2

Prints how document 2 is laid out, safe to share when a file reads badly: every digit becomes 9
and every word that isn't ordinary statement wording becomes x.
"""
import re

from .config import Settings
from .db import connect, one

PLAIN = set("""statement period beginning ending balance balances previous new opening closing deposits deposit withdrawals withdrawal credits credit debits debit
other checks check paid fees fee interest earned total totals account summary date dates description amount transaction transactions history detail details daily
page number from to through and for available average annual percentage yield purchases payments payment additions subtractions electronic this year days in on as
running savings checking activity posted posting reference pending minimum due cash advances continued forward ledger prior last current limit of the""".split())


def mask(line):
    line = re.sub(r"[^\W\d_][\w'&-]*", lambda m: m[0] if m[0].lower() in PLAIN else "x" * min(len(m[0]), 6), line)
    return re.sub(r"\d", "9", line)


def show(source_id):
    conn = connect(Settings().db_path)
    source = one(conn, "SELECT text, kind FROM source WHERE id=?", source_id)
    if not source:
        return print("There is no document with that number.")
    for n, line in enumerate(source["text"].splitlines(), 1):
        if line.strip():
            print(f"{n:4} {mask(line)[:160]}")
