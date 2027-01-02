"""SQLite access, migrations and the undoable decision log."""
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

# Add files here, never edit old ones: 001 is version 1, 002 is version 2, and so on.
MIGRATIONS = sorted(Path(__file__).with_name("migrations").glob("*.sql"))
TABLES = {"item", "link", "line", "question", "balance", "trip", "reading", "observation", "account", "asset", "source",
          "record", "analysis", "ignored", "preference", "dismissal", "folder", "category", "section", "institution", "rule", "rule_member", "reading_rule", "coin", "coin_type", "coin_move", "coin_price", "coin_count",
          "expectation", "prediction", "budget", "goal", "asset_value", "detail", "shop_choice", "region", "holding", "trade", "tracker_name", "coin_choice", "transfer_rule", "employer", "regular", "regular_answer",
          "activity", "spot", "usual", "day_off", "stretch", "pay_plan", "item_activity", "past_name", "fill", "project", "project_item", "batch", "batch_use", "tax_rate", "price_index", "retirement", "receipt_choice", "step_answer", "earning", "future", "snooze", "shot", "camera", "item_place", "shop_place", "snap"}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Connection(sqlite3.Connection):
    """Can remember what was worked out while one page is put together. Only requests that read turn this on."""
    remembers = False

    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self.known, self.known_at = {}, 0


def once(conn, key, make):
    """make(), or what it gave before in this request. Any write through this connection forgets everything.

    The answer is shared, so whoever changes what it gets has to copy it first.
    """
    if not getattr(conn, "remembers", False):
        return make()
    if conn.known_at != conn.total_changes:
        conn.known, conn.known_at = {}, conn.total_changes
    if key not in conn.known:
        conn.known[key] = make()
    return conn.known[key]


def connect(path) -> sqlite3.Connection:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15, check_same_thread=False, isolation_level=None, factory=Connection)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def migrate(conn, backups=None):
    """Bring the database up to date, after saving a copy of it when it already holds data."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if 0 < version < len(MIGRATIONS) and backups:
        Path(backups).mkdir(parents=True, exist_ok=True)
        copy = sqlite3.connect(Path(backups) / f"mono-before-v{len(MIGRATIONS)}-{datetime.now():%Y%m%d-%H%M%S}.db")
        conn.backup(copy)
        copy.close()
    for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
        conn.executescript(f"BEGIN IMMEDIATE;\n{script.read_text()}\nPRAGMA user_version={number};\nCOMMIT;")
    if version < 9:
        from . import reading
        with transaction(conn):
            reading.seed(conn)
    elif version < 12:
        from . import reading
        with transaction(conn):
            reading.seed(conn, only=reading.NEW_IN[12])
    if version < 7:
        from . import categories, rules, starters
        with transaction(conn):
            if version < 3:
                categories.seed(conn)
            starters.seed(conn)
            rules.recategorise(conn)
    elif version < 16:
        from . import rules, starters, transfers
        with transaction(conn):
            starters.seed(conn, later=True)
            transfers.find(conn, again=True)
            rules.recategorise(conn)
    elif version < 34:
        from . import rules, transfers
        with transaction(conn):
            transfers.find(conn, again=True)
            rules.recategorise(conn)


@contextmanager
def transaction(conn):
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def one(conn, sql, *args):
    row = conn.execute(sql, args).fetchone()
    return dict(row) if row else None


def rows(conn, sql, *args):
    return [dict(r) for r in conn.execute(sql, args)]


def insert(conn, table, **values) -> int:
    cols = ",".join(values)
    marks = ",".join("?" * len(values))
    return conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(values.values())).lastrowid


def update(conn, table, row_id, **values):
    sets = ",".join(f"{c}=?" for c in values)
    conn.execute(f"UPDATE {table} SET {sets} WHERE id=?", [*values.values(), row_id])


class Conflict(Exception):
    """The request can't be done as things stand. The message is shown to the user."""


class Decision:
    """Collects before/after copies of every row a user decision touches."""

    def __init__(self, conn):
        self.conn, self.before, self.id = conn, {}, None

    def touch(self, table, row_id):
        assert table in TABLES
        self.before.setdefault((table, row_id), one(self.conn, f"SELECT * FROM {table} WHERE id=?", row_id))

    def update(self, table, row_id, **values):
        self.touch(table, row_id)
        update(self.conn, table, row_id, **values)

    def insert(self, table, **values):
        assert table in TABLES
        row_id = insert(self.conn, table, **values)
        self.before[(table, row_id)] = None
        return row_id


@contextmanager
def decide(conn, action, summary):
    with transaction(conn):
        d = Decision(conn)
        yield d
        changes = [{"table": t, "id": i, "before": b, "after": one(conn, f"SELECT * FROM {t} WHERE id=?", i)}
                   for (t, i), b in d.before.items()]
        d.id = insert(conn, "decision", at=now(), action=action, summary=summary, changes=json.dumps(changes))


def undo(conn, decision_id):
    with transaction(conn):
        dec = one(conn, "SELECT * FROM decision WHERE id=?", decision_id)
        if not dec or dec["undone_at"]:
            raise Conflict("That decision is already undone or doesn't exist.")
        changes = json.loads(dec["changes"])
        for c in changes:
            row = one(conn, f"SELECT * FROM {c['table']} WHERE id=?", c["id"])
            if row and c["table"] == "source" and c["before"] and c["after"]:       # a later reading fills in the rest of the row, so only what was decided counts
                decided = {k for k, v in c["after"].items() if v != c["before"].get(k)}
                c["before"], c["after"] = ({k: v for k, v in c[s].items() if k in decided or k == "id"} for s in ("before", "after"))
            # A newer version of the app may have added columns since. Only what the decision saw is compared.
            if (row and {k: v for k, v in row.items() if k in (c["after"] or {})}) != c["after"]:
                raise Conflict("Something here changed after that decision. Undo the later decision first.")
        conn.execute("PRAGMA defer_foreign_keys=ON")
        for c in reversed(changes):
            if c["before"] is None:
                conn.execute(f"DELETE FROM {c['table']} WHERE id=?", (c["id"],))
            elif c["after"] is None:                        # it was deleted
                insert(conn, c["table"], **c["before"])
            else:
                update(conn, c["table"], c["id"], **{k: v for k, v in c["before"].items() if k != "id"})
        update(conn, "decision", decision_id, undone_at=now())
