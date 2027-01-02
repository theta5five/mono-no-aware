"""HTTP surface. Thin: every rule lives in the modules it calls."""
import asyncio
import base64
import calendar
import hashlib
import json
import re
import secrets
from contextlib import asynccontextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import album_api, albums, backups, check, coverage, assess, categories, coins, contributions, correlate, criteria, expect, families, forecast, institutions, investments, ledger, locate, lone, place_api, plan, prices, rare, reading, receipts, regions, regular, review, rules, standing, things_api, time_api, transfers, trust, upkeep_api
from .config import Settings
from .db import Conflict, connect, decide, migrate, now, one, rows, transaction, undo
from .ingest.paper import READ_AS
from .ingest import ingest, look, needs, original as find_original, outdated, reread, trial
from .ingest.structure import KIND_NAMES, ROLE_NAMES
from .ingest.photo import preview
from .ingest import shared
from .ingest.shared import FORMAT
from .prefs import DEFAULTS, prefs
from .text import money

STATIC = Path(__file__).with_name("static")
SAFE_INLINE = {"image/jpeg", "image/png", "image/webp", "application/pdf"}
CONVERT = {"image/heic", "image/heif", "image/tiff"}
DAY = r"^\d{4}-\d{2}-\d{2}$"
CENTS = Field(ge=-10**12, le=10**12)


class Fields(BaseModel):
    date: str | None = Field(None, pattern=DAY)
    amount: int | None = Field(None, ge=-10**12, le=10**12)
    merchant: str | None = Field(None, min_length=1, max_length=200)
    category: str | None = Field(None, min_length=1, max_length=60)
    account_id: int | None = None
    asset_id: int | None = None


class Confirm(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=1000)
    fields: Fields | None = None


class NewItem(BaseModel):
    date: str = Field(pattern=DAY)
    amount: int = CENTS
    merchant: str = Field(min_length=1, max_length=200)
    category: str | None = Field(None, max_length=60)
    account_id: int | None = None
    asset_id: int | None = None
    amount_about: bool = False                       # "about $50"
    date_about: str = Field("day", pattern="^(day|few|month)$")


class Folder(BaseModel):
    path: str = Field(min_length=1, max_length=1000)
    read_photos: bool = False


class Dismiss(BaseModel):
    key: str = Field(min_length=1, max_length=300)


class Values(BaseModel):
    category: str | None = Field(None, min_length=1, max_length=60)
    account_id: int | None = None
    asset_id: int | None = None


class Bulk(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20000)
    set: Values = Values()
    confirm: bool = False


class SourcesEdit(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=2000)
    read_as: str | None = Field(None, max_length=20)          # one of ingest/what.py KINDS, or "auto"
    account_id: int | None = None
    institution: str | None = Field(None, max_length=80)
    trusted: bool | None = None


class ShopSaid(BaseModel):
    key: str = Field(min_length=1, max_length=200)
    incoming: bool
    category: str | None = Field(None, max_length=120)
    back: bool = False


class SourceEdit(BaseModel):
    account_id: int | None = None
    section: str | None = None
    trusted: bool | None = None
    institution: str | None = Field(None, max_length=80)


class DocumentPart(BaseModel):
    source_id: int
    section: str | None = None


class PlaceMany(BaseModel):
    account_id: int
    documents: list[DocumentPart] = Field(min_length=1, max_length=2000)


class Stated(BaseModel):
    opening_date: str | None = Field(None, pattern=DAY)
    opening: int | None = Field(None, ge=-10**12, le=10**12)
    closing_date: str = Field(pattern=DAY)
    closing: int = CENTS
    section: str | None = None


class Pages(BaseModel):
    pages: dict[str, int] = Field(max_length=500)        # page number to account, 0 for a page without transactions


class Column(BaseModel):
    x0: float = Field(ge=0, le=1)
    x1: float = Field(ge=0, le=1)
    role: str | None = Field(None, max_length=20)        # empty: worked out


class Box(BaseModel):
    """A table marked on a page. Places are shares of the page's width and height."""
    page: int = Field(1, ge=1, le=5000)
    box: list[Annotated[float, Field(ge=0, le=1)]] = Field(min_length=4, max_length=4)
    kind: str | None = Field(None, max_length=20)
    columns: list[Column] | None = Field(None, max_length=60)
    account_id: int | None = None                           # None: goes with the part of the document around it
    id: int | None = None


class Try(BaseModel):
    """What to try out on a document, without keeping it."""
    box: Box | None = None
    read_as: str | None = Field(None, max_length=20)


class Rule(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    conditions: dict
    expected: dict = {"mode": "any"}
    category: str = Field(min_length=1, max_length=60)
    asset_id: int | None = None
    decides: bool = False
    enabled: bool = True
    belong: list[int] = Field([], max_length=20000)       # only when creating
    exclude: list[int] = Field([], max_length=20000)


class RulePreview(BaseModel):
    id: int | None = None
    conditions: dict
    expected: dict = {"mode": "any"}
    belong: list[int] = []
    exclude: list[int] = []


class ReadingRule(BaseModel):
    id: int | None = None                                # only used by the preview
    name: str = Field("", max_length=120)
    does: str
    conditions: dict
    institution: str | None = Field(None, max_length=80)
    account_id: int | None = None
    enabled: bool = True


class RuleStart(BaseModel):
    source_id: int
    line: int | None = None
    section: str | None = None


Number = Annotated[str, Field(min_length=1, max_length=40)]


class CoinPrice(BaseModel):
    price: Number
    at: str


class CoinCount(BaseModel):
    quantity: Number
    as_of: str


class CoinEdit(BaseModel):
    cash: bool


class CoinMeans(BaseModel):
    means: str


class MoveMeans(BaseModel):
    ref: str = Field(min_length=1, max_length=300)
    means: str | None = None


class TrackerName(BaseModel):
    category: str | None = None


class NewMove(BaseModel):
    symbol: str = Field(pattern="^[A-Za-z0-9]{2,12}$")
    means: Literal["buy", "sell", "income", "spend", "receive", "send"]
    quantity: Number
    price: Number | None = None
    total: Number | None = None
    fee: Number | None = None
    date: str
    note: str | None = Field(None, max_length=300)


class Ids(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20000)


class Said(Ids):
    belongs: bool | None = None


class Aspects(BaseModel):
    fields: list[str] = Field(min_length=1, max_length=20)


class Move(BaseModel):
    by: int = Field(ge=-1, le=1)


class RowFix(BaseModel):
    line: int | None = None                          # the row being corrected, if the reader found it
    part: int = 0
    from_line: int | None = None                     # for a missed row: where it stands in the document
    skip: bool = False
    section: str | None = None                       # the part of the document it belongs to
    date: str | None = Field(None, pattern=DAY)
    amount: int | None = Field(None, ge=-10**12, le=10**12)
    merchant: str | None = Field(None, min_length=1, max_length=200)


class Category(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    parent: str | None = Field(None, max_length=60)
    kind: str = Field("expense", pattern="^(income|expense|debt|saving|transfer)$")
    need: str = Field("", pattern="^(fixed|variable|choice|)$")
    access: str | None = Field(None, pattern="^(days|term|invested|locked)$")


class Check(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20000)
    category: str | None = Field(None, min_length=1, max_length=60)


class Answers(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=5000)
    yes: bool
    category: str | None = Field(None, max_length=60)


class TwoSides(BaseModel):
    a: int
    b: int


class TransferRule(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    from_type: str | None = Field(None, pattern="^(checking|savings|cash|credit|loan|investment)$")
    to_type: str | None = Field(None, pattern="^(checking|savings|cash|credit|loan|investment)$")
    days: int = Field(5, ge=0, le=14)
    words: str = Field("", max_length=500)
    category: str = Field("Between my accounts", min_length=1, max_length=60)
    decides: bool = False
    enabled: bool = True


class Account(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    type: str = Field("checking", pattern="^(checking|savings|cash|credit|loan|investment)$")
    currency: str = Field("USD", pattern="^[A-Z]{3}$")
    institution: str | None = Field(None, max_length=80)
    last4: str | None = Field(None, pattern=r"^(\d{4})?$")
    access: Literal["now", "days", "term", "invested", "locked", "owed"] | None = None
    family: str | None = Field(None, max_length=80)             # None: by its name; empty: on its own


class Closed(BaseModel):
    on: str = Field(max_length=10)


class Moved(BaseModel):
    to: int | None = None
    on: str | None = Field(None, max_length=10)


MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"


class Expect(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    amount: int = CENTS
    low: int | None = None
    high: int | None = None
    every: Literal["once", "weekly", "2weeks", "monthly", "2months", "quarterly", "halfyear", "yearly", "2years", "3years"]
    first: str = Field(pattern=DAY)
    until: str | None = Field(None, pattern=DAY)
    category: str | None = Field(None, max_length=60)
    account_id: int | None = None
    spread: bool = True
    origin: Literal["user", "pattern"] = "user"


class Regular(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    words: str = Field(min_length=1, max_length=300)
    amount: int | None = None
    low: int = CENTS
    high: int = CENTS
    every: Literal["weekly", "2weeks", "twice", "monthly", "quarterly", "halfyear", "yearly"] = "monthly"
    days: str | None = Field(None, pattern=r"^([1-9]|[12]\d|3[01]),([1-9]|[12]\d|3[01])$")
    shift: Literal["before", "after"] | None = None
    early: int = Field(4, ge=0, le=15)
    late: int = Field(10, ge=0, le=31)
    first: str = Field(pattern=DAY)
    until: str | None = Field(None, pattern=DAY)
    category: str = Field(min_length=1, max_length=60)
    account_id: int | None = None
    employer: str | None = Field(None, max_length=120)
    decides: bool = False
    learns: bool = False
    enabled: bool = True
    origin: Literal["user", "pattern"] = "user"


class RegularAnswer(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=2000)
    said: Literal["yes", "no", "bonus", "correction"] | None
    due: str | None = Field(None, pattern=DAY)      # the payday it was for


class Skip(BaseModel):
    due: str = Field(pattern=DAY)
    skip: bool


class Budget(BaseModel):
    category: str = Field(min_length=1, max_length=60)
    month: str = Field(pattern=MONTH)
    amount: int | None = Field(None, ge=0, le=10**12)
    rolls: bool = False


class Goal(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    target: int = Field(gt=0, le=10**12)
    by: str | None = Field(None, pattern=DAY)
    account_id: int | None = None
    set_aside: int = Field(0, ge=0, le=10**12)
    done: bool = False


class Worth(BaseModel):
    amount: int = Field(ge=0, le=10**13)
    as_of: str = Field(pattern=DAY)
    note: str | None = Field(None, max_length=300)


class Part(BaseModel):
    description: str = Field("", max_length=200)
    category: str = Field(min_length=1, max_length=60)
    amount: int = CENTS


class Parts(BaseModel):
    parts: list[Part] = Field(max_length=50)


class Covers(BaseModel):
    months: int | None = Field(None, ge=1, le=36)


class Buffer(BaseModel):
    months: float = Field(ge=0, le=60)


class Asset(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: str = Field(pattern="^(car|house|other)$")
    distance_unit: str = Field("mi", pattern="^(mi|km)$")


class Manual(BaseModel):
    amount: int = CENTS
    as_of: str = Field(pattern=DAY)
    note: str | None = Field(None, max_length=300)


class Note(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    item_id: int | None = None
    about_date: str | None = Field(None, pattern=DAY)


class Answer(BaseModel):
    yes: bool


class Settle(BaseModel):
    accept: bool
    asset_id: int | None = None


class Snooze(BaseModel):
    days: int = Field(7, ge=1, le=366)


class Odometer(BaseModel):
    at: str = Field(pattern=DAY)
    value: float = Field(gt=0, lt=10_000_000)


class Share(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=1000)
    include_lines: bool = True


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    async def tend():
        await asyncio.sleep(60)                     # opening the app comes first
        while True:
            await run_in_threadpool(backups.tend, settings)
            await run_in_threadpool(albums.tend, settings)
            await asyncio.sleep(1800)

    @asynccontextmanager
    async def lifespan(app):
        conn = connect(settings.db_path)
        migrate(conn, settings.data_dir / "backups")
        conn.close()
        tending = asyncio.create_task(tend())
        yield
        tending.cancel()

    app = FastAPI(title="mono-no-aware", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    if "*" not in settings.hosts:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.hosts))

    turn = asyncio.Semaphore(1)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        phone = request.url.path == time_api.INTAKE and request.method == "POST"      # it has a key of its own, which opens nothing else
        if settings.password and not phone and request.url.path != "/api/health":
            given = ""
            try:
                scheme, _, value = request.headers.get("authorization", "").partition(" ")
                if scheme.lower() == "basic":
                    given = base64.b64decode(value).decode().partition(":")[2]
            except ValueError:
                pass
            if not secrets.compare_digest(given.encode(), settings.password.encode()):
                return Response("Password needed", 401, {"WWW-Authenticate": 'Basic realm="mono-no-aware"'})
        # Other sites can't set this header without permission, which blocks forged requests.
        if request.method not in ("GET", "HEAD") and not phone and request.headers.get("x-mono") != "1":
            return JSONResponse({"detail": "Missing X-Mono header."}, 403)
        path = request.url.path
        if request.method == "GET" and path.startswith("/api/") and path != "/api/health" and not path.startswith(("/api/sources/", "/api/albums/photos/")):
            async with turn:            # figures one after another: side by side they hold each other up and all take longer. Files and pictures of pages needn't wait
                response = await call_next(request)
        else:
            response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if not request.url.path.startswith(("/api/docs", "/api/sources")):
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; "
                "frame-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        return response

    @app.exception_handler(Conflict)
    async def conflict(_, e):
        return JSONResponse({"detail": str(e)}, 409)

    def db(request: Request):
        conn = connect(settings.db_path)
        conn.remembers = request.method == "GET"            # several parts of a page ask for the same balances and proofs
        try:
            yield conn
        finally:
            conn.close()

    Db = Depends(db)

    def known(conn, table, row_id):
        if row_id is not None and not one(conn, f"SELECT id FROM {table} WHERE id=?", row_id):
            raise HTTPException(404, f"No such {table}.")

    def real_day(text):
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            raise HTTPException(422, "That isn't a real date.")

    def account_values(conn, body):
        return body.model_dump(exclude={"institution"}) | {"institution_id": institutions.get_or_add(conn, body.institution), "last4": body.last4 or None}

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/status")
    def status(conn=Db):
        q = review.queue(conn)
        return {"owner": settings.owner, "currency": settings.currency,
                "waiting": sum(len(q[k]) for k in ("findings", "items", "new_evidence", "trips", "readings")) + sum(x["kind"] == "duplicate" for x in q["questions"]), "look": sum(len(q[k]) for k in ("findings", "new_evidence", "trips", "readings")) + sum(x["kind"] == "duplicate" for x in q["questions"]), "new": check.counts(conn), "receipts": receipts.recent(conn), "album_photos": albums.waiting(conn), "albums": one(conn, "SELECT COUNT(*) n FROM album")["n"], "proposed": [{k: x[k] for k in ("key", "says", "name")} for x in regular.propose(conn)], "access": standing.ACCESS,
                "sources": one(conn, "SELECT COUNT(*) n FROM source")["n"], "prefs": prefs(conn),
                "accounts": rows(conn, "SELECT a.id,a.name,a.type,a.currency,a.closed_on,n.name institution FROM account a LEFT JOIN institution n ON n.id=a.institution_id WHERE archived=0 ORDER BY a.name"),
                "institutions": rows(conn, "SELECT n.id, n.name, (SELECT COUNT(*) FROM account a WHERE a.institution_id=n.id AND archived=0) + (SELECT COUNT(*) FROM source s WHERE s.institution_id=n.id) used "
                                     "FROM institution n ORDER BY used DESC, n.name"), "known_institutions": institutions.KNOWN,
                "assets": rows(conn, "SELECT * FROM asset ORDER BY name"),
                "prices_due": coins.due(conn, prefs(conn)["prices"]), "categories": categories.listing(conn), "to_sort": len(review.to_sort(conn)),
                "table_kinds": list(rules.table_kinds().items()), "read_as": list(READ_AS.items()), "box_kinds": list(KIND_NAMES.items()), "column_roles": list(ROLE_NAMES.items())}

    # Rules
    def rule_values(conn, body):
        conditions = rules.clean(body.conditions)
        if "op" not in conditions or not rules.leaves(conditions):
            raise Conflict("Add at least one condition. Without one, the rule would fit everything.")
        known(conn, "asset", body.asset_id)
        return {"name": body.name.strip(), "conditions": conditions, "expected": rules.clean_expected(body.expected), "category": body.category,
                "asset_id": body.asset_id, "decides": int(body.decides), "enabled": int(body.enabled)}

    @app.get("/api/rules")
    def list_rules(conn=Db):
        return rules.overview(conn)

    @app.post("/api/rules")
    def add_rule(body: Rule, conn=Db):
        values = rule_values(conn, body)
        for i in {*body.belong, *body.exclude}:
            known(conn, "item", i)
        with decide(conn, "rule", f"Added rule {values['name']}") as d:
            new = rules.save(conn, d, values)
            rules.say(conn, d, new, dict.fromkeys(body.belong), True)
            rules.say(conn, d, new, [i for i in dict.fromkeys(body.exclude) if i not in set(body.belong)], False)
            rules.recategorise(conn, d)
        return {"id": new}

    @app.post("/api/rules/starters")
    def switch_starters(body: Answer, conn=Db):
        with decide(conn, "rule", f"Turned all starter rules {'on' if body.yes else 'off'}") as d:
            for r in rows(conn, "SELECT id FROM rule WHERE starter=1 AND enabled!=?", int(body.yes)):
                d.update("rule", r["id"], enabled=int(body.yes))
            rules.recategorise(conn, d)
        return {"ok": True}

    @app.post("/api/rules/preview")
    def preview_rule(body: RulePreview, conn=Db):
        conditions = rules.clean(body.conditions)
        old = rules.load(conn, body.id)[0] if body.id and one(conn, "SELECT id FROM rule WHERE id=?", body.id) else None
        said = old["said"] if old else {i: False for i in body.exclude} | {i: True for i in body.belong}
        return rules.preview(conn, {"id": body.id, "position": old and old["position"], "starter": old and old["starter"], "conditions": conditions, "expected": rules.clean_expected(body.expected), "said": said})

    @app.post("/api/rules/draft")
    def draft_rule(body: Ids, conn=Db):
        return rules.draft(conn, body.ids)

    @app.put("/api/rules/{rule_id}")
    def edit_rule(rule_id: int, body: Rule, conn=Db):
        known(conn, "rule", rule_id)
        values = rule_values(conn, body)
        with decide(conn, "rule", f"Changed rule {values['name']}") as d:
            rules.save(conn, d, values, rule_id)
            rules.recategorise(conn, d)
        return {"id": rule_id}

    @app.delete("/api/rules/{rule_id}")
    def delete_rule(rule_id: int, conn=Db):
        known(conn, "rule", rule_id)
        with decide(conn, "rule", f"Deleted rule {one(conn, 'SELECT name n FROM rule WHERE id=?', rule_id)['n']}") as d:
            d.touch("rule", rule_id)
            for m in rows(conn, "SELECT id FROM rule_member WHERE rule_id=?", rule_id):
                d.touch("rule_member", m["id"])
            conn.execute("DELETE FROM rule_member WHERE rule_id=?", (rule_id,))
            conn.execute("DELETE FROM rule WHERE id=?", (rule_id,))
            rules.recategorise(conn, d)
        return {"ok": True}

    @app.post("/api/rules/{rule_id}/enabled")
    def switch_rule(rule_id: int, body: Answer, conn=Db):
        known(conn, "rule", rule_id)
        with decide(conn, "rule", f"Turned a rule {'on' if body.yes else 'off'}") as d:
            d.update("rule", rule_id, enabled=int(body.yes))
            rules.recategorise(conn, d)
        return {"ok": True}

    @app.post("/api/rules/{rule_id}/duplicate")
    def copy_rule(rule_id: int, conn=Db):
        """A copy starts switched off, so two rules don't compete while it is being changed."""
        known(conn, "rule", rule_id)
        old = rules.load(conn, rule_id)[0]
        with decide(conn, "rule", f"Duplicated rule {old['name']}") as d:
            new = rules.save(conn, d, {k: old[k] for k in ("conditions", "expected", "category", "asset_id", "decides")} | {"name": f"{old['name']} (copy)"[:120], "enabled": 0})
        return {"id": new}

    @app.post("/api/rules/{rule_id}/move")
    def move_rule(rule_id: int, body: Move, conn=Db):
        known(conn, "rule", rule_id)
        order = [r["id"] for r in rows(conn, "SELECT id FROM rule WHERE starter=0 ORDER BY position, id")]
        if rule_id not in order:
            raise Conflict("Starter rules always come after your own. Duplicate one to place it yourself.")
        at = order.index(rule_id)
        to = max(0, min(len(order) - 1, at + body.by))
        order.insert(to, order.pop(at))
        with decide(conn, "rule", "Changed the order of rules") as d:
            for n, i in enumerate(order, start=1):
                d.update("rule", i, position=n)
            rules.recategorise(conn, d)
        return {"ok": True}

    @app.post("/api/rules/{rule_id}/members")
    def rule_members(rule_id: int, body: Said, conn=Db):
        known(conn, "rule", rule_id)
        for i in body.ids:
            known(conn, "item", i)
        with decide(conn, "rule", f"Answered about {len(body.ids)} item(s) for a rule") as d:
            rules.say(conn, d, rule_id, body.ids, body.belongs)
            rules.recategorise(conn, d)
        return {"ok": True}

    @app.get("/api/rules/{rule_id}/refine")
    def refine_options(rule_id: int, conn=Db):
        known(conn, "rule", rule_id)
        return rules.refinements(conn, rules.load(conn, rule_id)[0])

    @app.post("/api/rules/{rule_id}/refine")
    def refine_rule(rule_id: int, body: Aspects, conn=Db):
        known(conn, "rule", rule_id)
        rule, every = rules.load(conn, rule_id)[0], rules.contexts(conn)
        found = rules.aspects([every[i] for i, yes in rule["said"].items() if yes and i in every]) if any(rule["said"].values()) else {}
        chosen = {f: found[f] for f in body.fields if f in found}
        if not chosen:
            raise Conflict("There's nothing to narrow there any more.")
        with decide(conn, "rule", f"Refined rule {rule['name']}") as d:
            d.update("rule", rule_id, conditions=json.dumps(rules.narrowed(rule["conditions"], chosen)))
            rules.recategorise(conn, d)
        return {"ok": True}

    # Crypto
    @app.get("/api/crypto")
    def crypto(conn=Db):
        return coins.overview(conn) | {"lookup": prefs(conn)["prices"]}

    @app.post("/api/crypto/lookup")
    def look_up_prices(conn=Db):
        try:
            rates = coins.fetch()
        except (OSError, ValueError, KeyError):
            raise HTTPException(502, "The price list couldn't be reached. Your last prices are still shown.")
        with transaction(conn):
            return {"found": coins.look_up(conn, rates)}

    @app.post("/api/crypto/coins/{coin_id}/price")
    def type_price(coin_id: int, body: CoinPrice, conn=Db):
        known(conn, "coin", coin_id)
        price = coins.exact(body.price)
        if price <= 0:
            raise Conflict("A price has to be more than zero.")
        with decide(conn, "estimate", f"Typed a price for {one(conn, 'SELECT symbol s FROM coin WHERE id=?', coin_id)['s']}") as d:
            d.insert("coin_price", coin_id=coin_id, at=real_day(body.at), price=coins.show(price), by="user")
        return {"ok": True}

    @app.delete("/api/crypto/prices/{price_id}")
    def drop_price(price_id: int, conn=Db):
        known(conn, "coin_price", price_id)
        with decide(conn, "estimate", "Removed a typed price") as d:
            d.touch("coin_price", price_id)
            conn.execute("DELETE FROM coin_price WHERE id=? AND by='user'", (price_id,))
        return {"ok": True}

    @app.post("/api/crypto/coins/{coin_id}/count")
    def count_coin(coin_id: int, body: CoinCount, conn=Db):
        """What the user holds at the end of a day. For a coin that counts as cash, the account follows."""
        known(conn, "coin", coin_id)
        c, held = one(conn, "SELECT * FROM coin WHERE id=?", coin_id), coins.exact(body.quantity)
        if held < 0:
            raise Conflict("You can't hold less than nothing.")
        day = real_day(body.as_of)
        with decide(conn, "estimate", f"Counted {coins.show(held)} {c['symbol']} on {day}") as d:
            d.insert("coin_count", coin_id=coin_id, as_of=day, quantity=coins.show(held), created_at=now())
            account = one(conn, "SELECT id FROM account WHERE external_ref=?", f"coinbase:{c['symbol']}")
            if c["cash"] and account:
                d.insert("balance", account_id=account["id"], as_of=day, amount=coins.cents(held), note=f"Counted {coins.show(held)} {c['symbol']}", basis="manual", created_at=now())
        return {"ok": True}

    @app.patch("/api/crypto/coins/{coin_id}")
    def edit_coin(coin_id: int, body: CoinEdit, conn=Db):
        known(conn, "coin", coin_id)
        with decide(conn, "edit", f"{one(conn, 'SELECT symbol s FROM coin WHERE id=?', coin_id)['s']} {'counts' if body.cash else 'no longer counts'} as cash") as d:
            d.update("coin", coin_id, cash=int(body.cash))
            return {"again": coins.to_read_again(conn, coin_id=coin_id)}

    @app.put("/api/crypto/types/{type_id}")
    def edit_type(type_id: int, body: CoinMeans, conn=Db):
        known(conn, "coin_type", type_id)
        if body.means not in coins.MEANS:
            raise HTTPException(422, "Unknown meaning.")
        with decide(conn, "rule", f"Changed what {one(conn, 'SELECT name n FROM coin_type WHERE id=?', type_id)['n']} means") as d:
            d.update("coin_type", type_id, means=body.means)
            return {"again": coins.to_read_again(conn, type_id=type_id)}

    @app.put("/api/crypto/choices")
    def explain_move(body: MoveMeans, conn=Db):
        """What one coin move was, whatever its type means otherwise. null goes back to the type."""
        moved = one(conn, "SELECT m.*, c.symbol FROM coin_move m JOIN coin c ON c.id=m.coin_id WHERE m.ref=? LIMIT 1", body.ref)
        if not moved:
            raise HTTPException(404, "Not found.")
        if body.means is not None and body.means not in coins.MEANS:
            raise HTTPException(422, "Unknown meaning.")
        old = one(conn, "SELECT * FROM coin_choice WHERE ref=?", body.ref)
        with decide(conn, "edit", f"Said what {coins.show(coins.exact(moved['quantity']))} {moved['symbol']} on {moved['day']} was") as d:
            if body.means is None:
                if old:
                    d.touch("coin_choice", old["id"])
                    conn.execute("DELETE FROM coin_choice WHERE id=?", (old["id"],))
            elif old:
                d.update("coin_choice", old["id"], means=body.means)
            else:
                d.insert("coin_choice", ref=body.ref, means=body.means)
            return {"again": coins.to_read_again(conn, ref=body.ref) if one(conn, "SELECT cash FROM coin WHERE id=?", moved["coin_id"])["cash"] else []}

    # Investments
    @app.get("/api/investments")
    def invested(conn=Db):
        return investments.overview(conn) | {"contributions": contributions.overview(conn)}

    @app.get("/api/tracker-names")
    def tracker_names(conn=Db):
        used = {}
        for r in rows(conn, "SELECT json_extract(r.data,'$.category') name, COUNT(DISTINCT i.id) n FROM record r JOIN link l ON l.record_id=r.id AND l.status!='rejected' JOIN item i ON i.id=l.item_id WHERE r.role='copy' AND i.status IN ('confirmed','unconfirmed') GROUP BY name"):
            used[r["name"]] = r["n"]
        return [{**t, "used": used.get(t["name"], 0)} for t in rows(conn, "SELECT * FROM tracker_name ORDER BY category IS NOT NULL, name")]

    @app.put("/api/tracker-names/{name_id}")
    def edit_tracker_name(name_id: int, body: TrackerName, conn=Db):
        known(conn, "tracker_name", name_id)
        if body.category is not None and not one(conn, "SELECT id FROM category WHERE name=?", body.category):
            raise HTTPException(422, "There's no category with that name.")
        with decide(conn, "rule", f"Mint's “{one(conn, 'SELECT name n FROM tracker_name WHERE id=?', name_id)['n']}” means {body.category or 'nothing here'}") as d:
            d.update("tracker_name", name_id, category=body.category, own=1)
            rules.recategorise(conn, d)
        return {"ok": True}

    @app.post("/api/crypto/moves")
    def type_move(body: NewMove, conn=Db):
        """Something the user did with a coin, at the price they give. Gives way to the same thing in a file."""
        day, quantity = real_day(body.date), coins.exact(body.quantity)
        price, total, fee = (coins.exact(x) if x else None for x in (body.price, body.total, body.fee))
        if quantity <= 0 or any(x is not None and x < 0 for x in (price, total, fee)):
            raise Conflict("Write amounts without a minus. The kind says which way it went.")
        if total is None and price is not None:
            total = quantity * price + (fee or 0) * (-1 if body.means in ("sell", "spend", "send") else 1)
        if price is None and total is not None:
            price = total / quantity
        symbol, stamp, label = body.symbol.upper(), now(), {"buy": "Buy", "sell": "Sell", "income": "Reward Income", "spend": "Payment", "receive": "Deposit", "send": "Withdrawal"}[body.means]
        said = f"You typed: {label} {coins.show(quantity)} {symbol}{f' at {coins.show(price)}' if price is not None else ''} on {day}"
        with decide(conn, "add", f"Added {label.lower()} of {coins.show(quantity)} {symbol} by hand") as d:
            add = lambda table, **values: d.insert(table, **values)
            c, kind = coins.coin(conn, symbol, add), one(conn, "SELECT * FROM coin_type WHERE means=? ORDER BY name=? DESC, id LIMIT 1", body.means, label) or coins.type_of(conn, label, add)
            if kind["means"] != body.means:                      # the user gave that word another meaning
                kind = {"id": d.insert("coin_type", name=f"{label} (typed)", means=body.means), "name": label, "means": body.means}
            source_id = d.insert("source", sha256=hashlib.sha256(f"{said}|{stamp}|{secrets.token_hex(8)}".encode()).hexdigest(), name="Typed by you", mime="text/plain", kind="typed", path="", kept=0,
                                 size=len(said), added_at=stamp, occurred_at=day, text=said)
            run = d.insert("analysis", source_id=source_id, reader="you", version=1, ran_at=stamp, status="read")
            move = {"quantity": coins.show(quantity), "way": 0, "price": price is not None and coins.show(price) or None, "value": total is not None and coins.show(total) or None, "fee": fee is not None and coins.show(fee) or None,
                    "other": None, "note": body.note, "line": 1, "day": day, "at": f"{day}T12:00:00+00:00"}
            ref = f"typed-{source_id}:{symbol}"
            d.insert("coin_move", source_id=source_id, coin_id=c["id"], type_id=kind["id"], ref=ref, **move)
            amount = coins.cents(coins.signed({**move, "means": body.means}))
            if c["cash"] and amount:
                key = f"coinbase:{symbol}"
                account = one(conn, "SELECT id FROM account WHERE external_ref=?", key)
                account = account["id"] if account else d.insert("account", name=f"{symbol} at Coinbase", type="savings", external_ref=key, currency="USD")
                name, category = coins.row_name(label, body.means, symbol, None, amount)
                record_id = d.insert("record", source_id=source_id, analysis_id=run, role="typed", locator=json.dumps({"line": 1}),
                                     data=json.dumps({"date": day, "amount": amount, "merchant": name, "currency": "USD", "account_id": account, "asset_id": None, "category": category, "fitid": ref}))
                correlate.place(conn, record_id, d)
            rules.recategorise(conn, d)
        return {"ok": True}

    # Rules for reading documents. Each change answers with the documents it concerns, to be read again.
    def reading_values(conn, body, adding=False):
        known(conn, "account", body.account_id)
        name = (body.institution or "").strip()
        bank = (institutions.get_or_add(conn, name) if adding else (one(conn, "SELECT id FROM institution WHERE name=?", name) or {"id": -1})["id"]) if name else None
        return reading.clean(conn, body.name or "New rule", body.does, body.conditions, bank, body.account_id)

    def change_reading(conn, summary, rule_ids, change):
        with decide(conn, "rule", summary) as d:
            before = [r for i in rule_ids for r in reading.load(conn, i)]
            made = change(d)
            after = [r for i in {*rule_ids, *([made] if made else [])} for r in reading.load(conn, i)]
            return {"id": made or (rule_ids[0] if rule_ids else None), "again": reading.mark(conn, settings, *before, *after)}

    @app.get("/api/reading-rules")
    def reading_rules(conn=Db):
        return reading.overview(conn)

    def stored(values):
        return {**values, "conditions": json.dumps(values["conditions"])}

    @app.post("/api/reading-rules")
    def add_reading_rule(body: ReadingRule, conn=Db):
        def change(d):
            last = one(conn, "SELECT COALESCE(MAX(position),0) p FROM reading_rule WHERE starter=0")["p"]
            return d.insert("reading_rule", **stored(reading_values(conn, body, True)), enabled=int(body.enabled), position=last + 1, created_at=now())
        return change_reading(conn, f"Added reading rule {body.name.strip()}", [], change)

    @app.post("/api/reading-rules/preview")
    def preview_reading_rule(body: ReadingRule, conn=Db):
        return reading.preview(conn, settings, {**reading_values(conn, body), "id": body.id, "bank": (body.institution or "").strip()})

    @app.post("/api/reading-rules/draft")
    def draft_reading_rule(body: RuleStart, conn=Db):
        known(conn, "source", body.source_id)
        return reading.draft(conn, settings, body.source_id, body.line, body.section)

    @app.put("/api/reading-rules/{rule_id}")
    def edit_reading_rule(rule_id: int, body: ReadingRule, conn=Db):
        known(conn, "reading_rule", rule_id)
        return change_reading(conn, f"Changed reading rule {body.name.strip()}", [rule_id], lambda d: d.update("reading_rule", rule_id, **stored(reading_values(conn, body, True)), enabled=int(body.enabled)))

    @app.delete("/api/reading-rules/{rule_id}")
    def delete_reading_rule(rule_id: int, conn=Db):
        known(conn, "reading_rule", rule_id)

        def change(d):
            d.touch("reading_rule", rule_id)
            conn.execute("DELETE FROM reading_rule WHERE id=?", (rule_id,))
        return change_reading(conn, f"Deleted reading rule {reading.load(conn, rule_id)[0]['name']}", [rule_id], change)

    @app.post("/api/reading-rules/{rule_id}/enabled")
    def switch_reading_rule(rule_id: int, body: Answer, conn=Db):
        known(conn, "reading_rule", rule_id)
        return change_reading(conn, f"Turned reading rule {reading.load(conn, rule_id)[0]['name']} {'on' if body.yes else 'off'}", [rule_id], lambda d: d.update("reading_rule", rule_id, enabled=int(body.yes)))

    @app.post("/api/reading-rules/{rule_id}/duplicate")
    def copy_reading_rule(rule_id: int, conn=Db):
        known(conn, "reading_rule", rule_id)
        old = reading.load(conn, rule_id)[0]

        def change(d):
            last = one(conn, "SELECT COALESCE(MAX(position),0) p FROM reading_rule WHERE starter=0")["p"]
            return d.insert("reading_rule", **stored({k: old[k] for k in ("does", "conditions", "institution_id", "account_id")}), name=f"{old['name']} (copy)"[:120], enabled=0, position=last + 1, created_at=now())
        return change_reading(conn, f"Duplicated reading rule {old['name']}", [], change)

    @app.post("/api/reading-rules/{rule_id}/move")
    def move_reading_rule(rule_id: int, body: Move, conn=Db):
        known(conn, "reading_rule", rule_id)
        order = [r["id"] for r in rows(conn, "SELECT id FROM reading_rule WHERE starter=0 ORDER BY position, id")]
        if rule_id not in order:
            raise Conflict("Starter rules always come after your own. Duplicate one to place it yourself.")
        at = order.index(rule_id)
        order.insert(max(0, min(len(order) - 1, at + body.by)), order.pop(at))
        return change_reading(conn, "Changed the order of reading rules", [rule_id], lambda d: [d.update("reading_rule", i, position=n) for n, i in enumerate(order, start=1)] and None)

    # Documents
    @app.post("/api/sources")
    def upload(files: list[UploadFile] = File(...), account_id: int | None = Form(None), asset_id: int | None = Form(None),
               institution: str | None = Form(None, max_length=80), conn=Db):
        known(conn, "account", account_id)
        known(conn, "asset", asset_id)
        out, limit = [], settings.max_upload_mb * 1024 * 1024
        for f in files:
            data = f.file.read(limit + 1)
            if len(data) > limit:
                out.append({"name": f.filename, "error": f"Larger than {settings.max_upload_mb} MB."})
            elif not data:
                out.append({"name": f.filename, "error": "The file is empty."})
            else:
                out.append(ingest(conn, settings, f.filename or "file", data, account_id, asset_id, institution=institution))
        return out

    @app.get("/api/sources")
    def sources(conn=Db):
        found = rows(conn, "SELECT s.id,s.name,s.kept,s.kind,s.read_as,s.mime,s.size,s.added_at,s.occurred_at,s.status,s.note,s.lat,s.lon,COALESCE(a.name,(SELECT GROUP_CONCAT(COALESCE(x.name,c.label||' (no account yet)'),', ') FROM section c LEFT JOIN account x ON x.id=c.account_id WHERE c.source_id=s.id)) account,"
                    "t.name asset,n.name institution,"
                    "(SELECT COUNT(DISTINCT r.id) FROM record r JOIN link l ON l.record_id=r.id WHERE r.source_id=s.id AND l.status!='rejected') records,"
                    "(SELECT MAX(version) FROM analysis n WHERE n.source_id=s.id) version,(SELECT stale FROM analysis n WHERE n.source_id=s.id ORDER BY id DESC LIMIT 1) stale,"
                    "(SELECT path FROM location o WHERE o.source_id=s.id ORDER BY seen_at DESC LIMIT 1) at_path FROM source s LEFT JOIN account a ON a.id=s.account_id "
                    "LEFT JOIN asset t ON t.id=s.asset_id LEFT JOIN institution n ON n.id=s.institution_id WHERE s.kind!='typed' ORDER BY s.id DESC")
        judged = review.badges(conn)
        return [{**s, "outdated": outdated(s), "badge": judged[s["id"]][0], "badge_says": judged[s["id"]][1]} for s in found]

    @app.get("/api/sources/{source_id}")
    def source(source_id: int, conn=Db):
        known(conn, "source", source_id)
        s = one(conn, "SELECT * FROM source WHERE id=?", source_id)
        s.pop("path")
        s["text"] = s["text"][:200_000]
        s["items"] = rows(conn, "SELECT i.id,i.date,i.merchant,i.amount,i.currency,i.status,l.status link_status FROM link l JOIN record r ON "
                          "r.id=l.record_id JOIN item i ON i.id=l.item_id WHERE r.source_id=? AND l.status!='rejected' AND i.status!='merged' ORDER BY i.date", source_id)
        return s

    @app.get("/api/sources/{source_id}/file")
    def original(source_id: int, conn=Db):
        known(conn, "source", source_id)
        s = one(conn, "SELECT * FROM source WHERE id=?", source_id)
        if s["kind"] == "typed":
            return Response(s["text"], media_type="text/plain; charset=utf-8")
        path = find_original(conn, settings, s)
        if not path:
            raise HTTPException(404, "The original can't be found any more, or it has changed since it was read.")
        if s["mime"] in CONVERT:
            return Response(preview(path), media_type="image/jpeg")
        # Anything that could run script is shown as plain text.
        kind = s["mime"] if s["mime"] in SAFE_INLINE else "text/plain; charset=utf-8"
        return FileResponse(path, media_type=kind, filename=s["name"], content_disposition_type="inline")

    @app.delete("/api/sources/{source_id}")
    def remove(source_id: int, never_again: bool = False, conn=Db):
        review.remove_source(conn, settings, source_id, never_again)
        return {"ok": True}

    @app.get("/api/sources/{source_id}/document")
    def document(source_id: int, conn=Db):
        known(conn, "source", source_id)
        return review.document(conn, settings, source_id)

    @app.post("/api/sources/accounts")
    def place_many(body: PlaceMany, conn=Db):
        """One account for many documents. Answers with what every document still needs."""
        known(conn, "account", body.account_id)
        for p in body.documents:
            known(conn, "source", p.source_id)
        with rules.together(conn):
            for n, p in enumerate(body.documents, start=1):
                review.set_account(conn, settings, p.source_id, body.account_id, p.section, follow=n == len(body.documents))
        return {"needs": {s["id"]: needs(conn, s["id"]) for s in rows(conn, "SELECT id FROM source WHERE kind='statement'")}}

    @app.post("/api/sources/many")
    def edit_sources(body: SourcesEdit, conn=Db):
        """Say the same about many documents. Saying what kind they are reads them again, one by one."""
        if body.read_as is not None and body.read_as not in (*READ_AS, "auto"):
            raise HTTPException(422, "Choose one of the kinds of document listed.")
        known(conn, "account", body.account_id)
        for i in body.ids:
            known(conn, "source", i)
        out = {"changed": 0, "failed": []}
        if body.institution is not None:
            with decide(conn, "edit", f"Changed the institution of {len(body.ids)} document(s)") as d:
                place = institutions.get_or_add(conn, body.institution)
                for i in body.ids:
                    d.update("source", i, institution_id=place, institution_by="user" if body.institution.strip() else None)
        for i in body.ids:
            try:
                if body.trusted is not None:
                    review.set_trusted(conn, i, body.trusted)
                if body.read_as is not None:
                    review.read_as(conn, settings, i, None if body.read_as == "auto" else body.read_as)
                if body.account_id:
                    s = one(conn, "SELECT kind FROM source WHERE id=?", i)
                    parts = rows(conn, "SELECT key FROM section WHERE source_id=?", i)
                    if s["kind"] == "statement" and len(parts) <= 1:
                        review.set_account(conn, settings, i, body.account_id, parts[0]["key"] if parts else None)
                    else:
                        raise Conflict("It covers several accounts; choose them on its page." if parts else "Only statements and exports belong to an account.")
                out["changed"] += 1
            except (Conflict, HTTPException) as e:
                out["failed"].append({"id": i, "why": getattr(e, "detail", None) or str(e)})
        return out

    @app.patch("/api/sources/{source_id}")
    def edit_source(source_id: int, body: SourceEdit, conn=Db):
        known(conn, "source", source_id)
        known(conn, "account", body.account_id)
        if body.account_id:
            review.set_account(conn, settings, source_id, body.account_id, body.section)
        if body.institution is not None:
            with decide(conn, "edit", "Changed a document's institution") as d:
                d.update("source", source_id, institution_id=institutions.get_or_add(conn, body.institution), institution_by="user" if body.institution.strip() else None)
        if body.trusted is not None:
            review.set_trusted(conn, source_id, body.trusted)
        return {"ok": True}

    @app.put("/api/sources/{source_id}/balances")
    def state_balances(source_id: int, body: Stated, conn=Db):
        known(conn, "source", source_id)
        closing_day = real_day(body.closing_date)
        stated = [(closing_day, body.closing)]
        if body.opening is not None:
            if not body.opening_date or real_day(body.opening_date) >= closing_day:
                raise HTTPException(422, "The opening date has to be before the closing date.")
            stated.insert(0, (body.opening_date, body.opening))
        review.set_balances(conn, source_id, stated, body.section)
        return {"ok": True}

    @app.post("/api/sources/{source_id}/rows")
    def correct_row(source_id: int, body: RowFix, conn=Db):
        known(conn, "source", source_id)
        if body.skip and body.line is not None:
            data = {"skip": True}
        elif body.date and body.amount and body.merchant:
            data = {"date": real_day(body.date), "amount": body.amount, "merchant": body.merchant}
            if body.line is None and body.from_line:
                data["from_line"] = body.from_line
        elif body.line is not None and body.section:
            data = {}
        else:
            raise HTTPException(422, "A row needs a date, a name and an amount.")
        if body.section:
            data["section"] = body.section
        return review.correct(conn, settings, source_id, body.line, body.part, data)

    @app.delete("/api/sources/{source_id}/rows")
    def drop_corrections(source_id: int, added: int | None = None, conn=Db):
        known(conn, "source", source_id)
        conn.execute("DELETE FROM correction WHERE source_id=? AND (id=? OR ? IS NULL)", (source_id, added, added))
        return reread(conn, settings, source_id)

    @app.put("/api/sources/{source_id}/pages")
    def assign_pages(source_id: int, body: Pages, conn=Db):
        known(conn, "source", source_id)
        for page, account in body.pages.items():
            if not page.isdigit():
                raise HTTPException(422, "Pages are numbers.")
            known(conn, "account", account or None)
        return review.set_pages(conn, settings, source_id, body.pages)

    def picture(conn, source_id):
        known(conn, "source", source_id)
        s = one(conn, "SELECT * FROM source WHERE id=?", source_id)
        path = find_original(conn, settings, s) if s["mime"] == "application/pdf" or s["mime"].startswith("image/") else None
        if not path:
            raise HTTPException(404, "There is no picture of this document.")
        return s, str(path)

    def image_reply(image):
        return Response(locate.png(image), media_type="image/png", headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/sources/{source_id}/pages/{page}")
    def page_picture(source_id: int, page: int, large: bool = False, conn=Db):
        s, path = picture(conn, source_id)
        try:
            image = locate.page_image(path, s["sha256"], page if s["mime"] == "application/pdf" else None).copy()
        except Exception:
            raise HTTPException(404, "That page can't be shown.")
        image.thumbnail((1700, 2200) if large else (420, 560))
        return image_reply(image)

    @app.get("/api/sources/{source_id}/pages/{page}/layout")
    def page_layout(source_id: int, page: int, conn=Db):
        """Tables and columns found on the page, and which lines were read as what. In pixels of the page picture."""
        s, path = picture(conn, source_id)
        try:
            return locate.layout(conn, s, path, page if s["mime"] == "application/pdf" else None)
        except Exception:
            raise HTTPException(404, "That page can't be looked at.")

    def region_values(conn, body):
        if body.account_id is not None:
            known(conn, "account", body.account_id)
        return regions.clean(body.page, body.box, body.kind, body.columns and [c.model_dump() for c in body.columns]) | {"account_id": body.account_id}

    def own_box(conn, source_id, region_id):
        found = one(conn, "SELECT * FROM region WHERE id=? AND source_id=?", region_id, source_id)
        if not found:
            raise HTTPException(404, "That box isn't there any more.")
        return found

    @app.get("/api/sources/{source_id}/pages/{page}/part")
    def page_part(source_id: int, page: int, x0: float, y0: float, x1: float, y1: float, conn=Db):
        """A cropped picture of one box."""
        s, path = picture(conn, source_id)
        try:
            image = locate.cut(path, s["sha256"], page if s["mime"] == "application/pdf" else None, (x0, y0, x1, y1), 0)
        except Exception:
            raise HTTPException(404, "That part of the page can't be shown.")
        return image_reply(image)

    @app.post("/api/sources/{source_id}/boxes/try")
    def try_box(source_id: int, body: Box, conn=Db):
        """What one box would be read as. Columns without a role are guessed again around the ones that have one."""
        s, path = picture(conn, source_id)
        values = region_values(conn, body)
        try:
            return locate.table(s, path, values["page"], {**values, "id": body.id})
        except Exception:
            raise HTTPException(404, "That part of the page can't be read.")

    @app.post("/api/sources/{source_id}/try")
    def try_document(source_id: int, body: Try, conn=Db):
        """What the whole document would be read as with a box or as another kind. Nothing is kept."""
        known(conn, "source", source_id)
        changes = {}
        if body.read_as is not None:
            if body.read_as not in (*READ_AS, "auto"):
                raise HTTPException(422, "Choose one of the kinds of document listed.")
            changes = {"read_as": None if body.read_as == "auto" else body.read_as, "wrong": []}
        if body.box:
            box = {**region_values(conn, body.box), "id": body.box.id}
            changes["drawn"] = [r for r in regions.load(conn, source_id) if r["id"] != body.box.id and not regions.same_place(r, box)] + [box]
        return trial(conn, settings, source_id, **changes)

    @app.post("/api/sources/{source_id}/boxes")
    def keep_box(source_id: int, body: Box, conn=Db):
        s, path = picture(conn, source_id)
        values = region_values(conn, body)
        if values["page"] > (locate.page_count(path, s["sha256"]) if s["mime"] == "application/pdf" else 1):
            raise HTTPException(422, "The document has no such page.")
        if body.id is not None:
            own_box(conn, source_id, body.id)
        return review.draw(conn, settings, source_id, values, body.id)

    @app.delete("/api/sources/{source_id}/boxes/{region_id}")
    def drop_box(source_id: int, region_id: int, conn=Db):
        return review.undraw(conn, settings, own_box(conn, source_id, region_id))

    @app.post("/api/sources/{source_id}/wrong")
    def wrong_kind(source_id: int, conn=Db):
        """The guess is wrong: rule it out and guess again."""
        known(conn, "source", source_id)
        return review.not_that(conn, settings, source_id)

    @app.get("/api/sources/{source_id}/crop")
    def crop(source_id: int, line: int, page: int | None = None, conn=Db):
        """The bank's own print for one row."""
        s, path = picture(conn, source_id)
        first = 1
        if s["mime"] == "application/pdf" and page:
            first = one(conn, "SELECT MIN(json_extract(locator,'$.line')) n FROM record WHERE source_id=? AND json_extract(locator,'$.page')=?", source_id, page)["n"] or 1
        try:
            image = locate.crop(path, s["sha256"], (page or 1) if s["mime"] == "application/pdf" else None, s["text"], line, first)
        except Exception:
            image = None
        if not image:
            raise HTTPException(404, "That row couldn't be found on the page.")
        return image_reply(image)

    # Categories, many at once, one by one
    @app.post("/api/categories")
    def add_category(body: Category, conn=Db):
        name = body.name.strip()
        if one(conn, "SELECT id FROM category WHERE name=? COLLATE NOCASE", name) or name.lower() == categories.UNKNOWN.lower():
            raise Conflict("There's already a category with that name.")
        with decide(conn, "add", f"Added category {name}") as d:
            return {"id": categories.add(conn, d, name, body.parent or None, body.kind, body.need, body.access)}

    @app.patch("/api/categories/{category_id}")
    def edit_category(category_id: int, body: Category, conn=Db):
        known(conn, "category", category_id)
        old, name = one(conn, "SELECT * FROM category WHERE id=?", category_id), body.name.strip()
        if one(conn, "SELECT id FROM category WHERE name=? COLLATE NOCASE AND id!=?", name, category_id) or name.lower() == categories.UNKNOWN.lower():
            raise Conflict("There's already a category with that name.")
        with decide(conn, "edit", f"Changed category {old['name']}") as d:
            d.update("category", category_id, name=name, kind=body.kind, need=body.need, access=body.access)
            if name != old["name"]:
                for table, column in (("item", "category"), ("line", "category"), ("rule", "category"), ("transfer_rule", "category"), ("tracker_name", "category"), ("expectation", "category"), ("shop_choice", "category"), ("category", "parent")):
                    for r in rows(conn, f"SELECT id FROM {table} WHERE {column}=?", old["name"]):
                        d.update(table, r["id"], **{column: name})
                for a in rows(conn, "SELECT id, takes FROM asset WHERE '|'||takes||'|' LIKE '%|'||?||'|%'", old["name"]):
                    d.update("asset", a["id"], takes="|".join(name if c == old["name"] else c for c in a["takes"].split("|")))
        return {"ok": True}

    @app.post("/api/bulk")
    def bulk(body: Bulk, conn=Db):
        values = {k: v for k, v in body.set.model_dump(exclude_unset=True).items()}
        if values.get("category", "") is None:
            raise HTTPException(422, "Choose a category.")
        known(conn, "account", values.get("account_id"))
        known(conn, "asset", values.get("asset_id"))
        if not values and not body.confirm:
            raise HTTPException(422, "Nothing to change.")
        review.bulk(conn, body.ids, values, body.confirm)
        return {"ok": True}

    @app.get("/api/check")
    def to_check(source_id: int | None = None, checked: bool = False, conn=Db):
        return check.overview(conn, source_id, checked)

    @app.post("/api/check")
    def settle_categories(body: Check, conn=Db):
        """The categories are right as they are, or this one is, for all of them."""
        check.settle(conn, body.ids, body.category)
        return {"ok": True}

    @app.post("/api/items/{item_id}/recheck")
    def recheck(item_id: int, conn=Db):
        check.reopen(conn, item_id)
        return {"ok": True}

    @app.post("/api/transfers")
    def answer_transfers(body: Answers, conn=Db):
        ids = list(dict.fromkeys(body.ids))
        if any((one(conn, "SELECT kind FROM question WHERE id=?", i) or {}).get("kind") != "transfer" for i in ids):
            raise HTTPException(404, "Not found.")
        check.answer(conn, ids, body.yes, body.category)
        return {"ok": True}

    @app.get("/api/transfers/alone")
    def lone_transfers(conn=Db):
        return lone.overview(conn)

    @app.post("/api/transfers/join")
    def join_transfer(body: TwoSides, conn=Db):
        with decide(conn, "answer", "Two sides of one transfer") as d:
            lone.join(conn, d, body.a, body.b)
            rules.recategorise(conn, d)
        return {"ok": True}

    @app.get("/api/transfer-rules")
    def transfer_rules(conn=Db):
        return transfers.overview(conn)

    def change_transfers(conn, summary, change):
        with decide(conn, "rule", summary) as d:
            change(d)
            transfers.find(conn, d, again=True)
            rules.recategorise(conn, d)
        return {"ok": True}

    @app.post("/api/transfer-rules")
    def add_transfer_rule(body: TransferRule, conn=Db):
        values = transfers.check(conn, body.model_dump())
        last = one(conn, "SELECT COALESCE(MAX(position),0) n FROM transfer_rule")["n"]
        return change_transfers(conn, f"Added transfer rule {body.name}", lambda d: d.insert("transfer_rule", **values, position=last + 1))

    @app.put("/api/transfer-rules/{rule_id}")
    def edit_transfer_rule(rule_id: int, body: TransferRule, conn=Db):
        known(conn, "transfer_rule", rule_id)
        values = transfers.check(conn, body.model_dump())
        return change_transfers(conn, f"Changed transfer rule {body.name}", lambda d: d.update("transfer_rule", rule_id, **values))

    @app.delete("/api/transfer-rules/{rule_id}")
    def drop_transfer_rule(rule_id: int, conn=Db):
        known(conn, "transfer_rule", rule_id)

        def change(d):
            d.touch("transfer_rule", rule_id)
            conn.execute("DELETE FROM transfer_rule WHERE id=?", (rule_id,))
        return change_transfers(conn, "Deleted a transfer rule", change)

    @app.get("/api/criteria")
    def reading_criteria():
        return criteria.explained()

    @app.get("/api/sort")
    def sort(show: str = "category", source_id: int | None = None, account_id: int | None = None, conn=Db):
        if show not in ("category", "unconfirmed", "all"):
            raise HTTPException(422, "Unknown choice.")
        return review.to_sort(conn, show, source_id, account_id)

    @app.post("/api/sources/{source_id}/reread")
    def read_again(source_id: int, conn=Db):
        return reread(conn, settings, source_id)

    # Folders looked at in place
    @app.get("/api/folders")
    def folders(conn=Db):
        return rows(conn, "SELECT * FROM folder ORDER BY path")

    @app.post("/api/folders")
    def add_folder(body: Folder, conn=Db):
        path = Path(body.path).expanduser()
        if not path.is_absolute() or not path.is_dir():
            raise Conflict("That folder doesn't exist on the computer running the app. Write the full path, such as /home/you/Photos.")
        path = path.resolve()
        if path == settings.data_dir or settings.data_dir in path.parents:
            raise Conflict("That's the app's own data folder.")
        if one(conn, "SELECT id FROM folder WHERE path=?", str(path)):
            raise Conflict("That folder is already on the list.")
        with decide(conn, "add", f"Added folder {path}") as d:
            return {"id": d.insert("folder", path=str(path), read_photos=int(body.read_photos), added_at=now())}

    @app.patch("/api/folders/{folder_id}")
    def edit_folder(folder_id: int, body: Folder, conn=Db):
        known(conn, "folder", folder_id)
        with decide(conn, "edit", "Changed what is read from a folder") as d:
            d.update("folder", folder_id, read_photos=int(body.read_photos))
        return {"ok": True}

    @app.delete("/api/folders/{folder_id}")
    def drop_folder(folder_id: int, conn=Db):
        known(conn, "folder", folder_id)
        conn.execute("DELETE FROM folder WHERE id=?", (folder_id,))
        return {"ok": True}

    @app.post("/api/folders/{folder_id}/look")
    def look_in(folder_id: int, conn=Db):
        known(conn, "folder", folder_id)
        return look(conn, settings, folder_id)

    # What the user doesn't want
    @app.get("/api/ignored")
    def ignored(conn=Db):
        return rows(conn, "SELECT id, name, at FROM ignored ORDER BY id DESC")

    @app.delete("/api/ignored/{ignored_id}")
    def allow(ignored_id: int, conn=Db):
        conn.execute("DELETE FROM ignored WHERE id=?", (ignored_id,))
        return {"ok": True}

    @app.post("/api/prefs")
    def set_prefs(body: dict[str, bool], conn=Db):
        if set(body) - set(DEFAULTS):
            raise HTTPException(422, "Unknown setting.")
        with decide(conn, "edit", "Changed what to keep track of") as d:
            for key, value in body.items():
                old = one(conn, "SELECT id FROM preference WHERE key=?", key)
                d.update("preference", old["id"], value=str(int(value))) if old else d.insert("preference", key=key, value=str(int(value)))
        return {"ok": True}

    @app.post("/api/findings/dismiss")
    def dismiss(body: Dismiss, conn=Db):
        if not one(conn, "SELECT id FROM dismissal WHERE key=?", body.key):
            with decide(conn, "dismiss", "Set aside something that didn't add up") as d:
                d.insert("dismissal", key=body.key, at=now())
        return {"ok": True}

    # Review
    @app.get("/api/review")
    def queue(conn=Db):
        return review.queue(conn)

    @app.get("/api/items/{item_id}")
    def item(item_id: int, conn=Db):
        known(conn, "item", item_id)
        i = one(conn, "SELECT * FROM item WHERE id=?", item_id)
        return review.bundle(conn, item_id) | {"receipt": receipts.state_of(conn, i), "expected": next(({"id": e["id"], "name": e["name"], "every": e["every"]} for e in expect.load(conn) if expect.answers(e, i)), None)}

    @app.get("/api/items/{item_id}/graph")
    def item_graph(item_id: int, conn=Db):
        known(conn, "item", item_id)
        return assess.graph(conn, item_id)

    @app.post("/api/items")
    def add_item(body: NewItem, conn=Db):
        """Something the user reports. It is kept as a source of its own, and joins the real record when that arrives."""
        known(conn, "account", body.account_id)
        known(conn, "asset", body.asset_id)
        day = date.fromisoformat(real_day(body.date))
        currency = one(conn, "SELECT currency FROM account WHERE id=?", body.account_id)["currency"] if body.account_id else settings.currency
        data = {"date": day.isoformat(), "amount": body.amount, "merchant": body.merchant, "currency": currency,
                "account_id": body.account_id, "asset_id": body.asset_id}
        if body.category:
            data["category"] = body.category
        if body.amount_about:
            give = max(abs(body.amount) // 10, 100)          # "about 100" covers 90 to 110
            data["amount_range"] = [body.amount - give, body.amount + give]
        if body.date_about == "few":
            data["date_range"] = [(day - timedelta(days=3)).isoformat(), (day + timedelta(days=3)).isoformat()]
        elif body.date_about == "month":
            data["date_range"] = [day.replace(day=1).isoformat(), day.replace(day=calendar.monthrange(day.year, day.month)[1]).isoformat()]
        said = (f"You typed: {body.merchant}, {'about ' if body.amount_about else ''}{money(body.amount, currency)}, "
                f"{dict(day='on', few='around', month='some time in the month of')[body.date_about]} {day}")
        stamp = now()
        with decide(conn, "add", f"Added {body.merchant} by hand") as d:
            source_id = d.insert("source", sha256=hashlib.sha256(f"{said}|{stamp}|{secrets.token_hex(8)}".encode()).hexdigest(), name="Typed by you",
                                 mime="text/plain", kind="typed", path="", kept=0, size=len(said), added_at=stamp, occurred_at=day.isoformat(), text=said)
            run = d.insert("analysis", source_id=source_id, reader="you", version=1, ran_at=stamp, status="read")
            record_id = d.insert("record", source_id=source_id, analysis_id=run, role="typed", locator=json.dumps({"line": 1}), data=json.dumps(data))
            matched = correlate.place(conn, record_id, d)
            new = one(conn, "SELECT item_id FROM link WHERE record_id=?", record_id)["item_id"]
            rules.recategorise(conn, d)
        return {"id": new, "matched": matched}

    @app.post("/api/confirm")
    def confirm(body: Confirm, conn=Db):
        fields = body.fields.model_dump(exclude_unset=True) if body.fields else {}
        if any(fields.get(k, "") is None for k in ("date", "amount", "merchant", "category")):
            raise HTTPException(422, "Date, amount, merchant and category can't be empty.")
        if "date" in fields:
            fields["date"] = real_day(fields["date"])
        known(conn, "account", fields.get("account_id"))
        known(conn, "asset", fields.get("asset_id"))
        review.confirm(conn, list(dict.fromkeys(body.ids)), fields)
        return {"ok": True}

    @app.post("/api/items/{item_id}/reject")
    def reject(item_id: int, conn=Db):
        review.set_status(conn, item_id, "rejected")
        return {"ok": True}

    @app.post("/api/items/{item_id}/reopen")
    def reopen(item_id: int, conn=Db):
        review.set_status(conn, item_id, "unconfirmed")
        return {"ok": True}

    @app.post("/api/items/{item_id}/snooze")
    def snooze(item_id: int, body: Snooze, conn=Db):
        review.snooze(conn, item_id, body.days)
        return {"ok": True}

    @app.post("/api/links/{link_id}/split")
    def split(link_id: int, conn=Db):
        return {"new_item": review.split(conn, link_id)}

    @app.post("/api/questions/{question_id}")
    def answer(question_id: int, body: Answer, conn=Db):
        review.answer(conn, question_id, body.yes)
        return {"ok": True}

    @app.post("/api/settle/{table}/{row_id}")
    def settle(table: str, row_id: int, body: Settle, conn=Db):
        known(conn, "asset", body.asset_id)
        changes = {"asset_id": body.asset_id} if body.asset_id and table in ("trip", "reading") else {}
        review.settle(conn, table, row_id, body.accept, **changes)
        return {"ok": True}

    @app.get("/api/decisions")
    def decisions(before: int = 2**62, conn=Db):
        return rows(conn, "SELECT id,at,action,summary,undone_at FROM decision WHERE id<? ORDER BY id DESC LIMIT 300", before)

    @app.post("/api/decisions/{decision_id}/undo")
    def undo_decision(decision_id: int, conn=Db):
        undo(conn, decision_id)
        changes = json.loads(one(conn, "SELECT changes FROM decision WHERE id=?", decision_id)["changes"])
        with transaction(conn):
            for c in changes:
                if c["table"] == "expectation" and c["before"]:
                    expect.changed(conn, c["id"])
        for i in {(c["before"] or c["after"])["source_id"] for c in changes if c["table"] == "region"} | {c["id"] for c in changes if c["table"] == "source" and c["before"] and c["after"] and any(c["before"].get(k) != c["after"].get(k) for k in ("read_as", "not_as"))}:
            try:
                reread(conn, settings, i)                  # how it was read follows from what was taken back
            except Conflict:
                conn.execute("UPDATE analysis SET stale=1 WHERE id=(SELECT MAX(id) FROM analysis WHERE source_id=?)", (i,))
        told = [c for c in changes if c["table"] == "reading_rule"]
        if told:
            with transaction(conn):
                reading.mark(conn, settings, *[{**r, "conditions": json.loads(r["conditions"])} for c in told for r in (c["before"], c["after"]) if r])
        return {"ok": True}

    # Books
    @app.get("/api/ledger")
    def books(level: str = "item", start: str | None = None, end: str | None = None, trust: str = "all", asset_id: int | None = None,
              account_id: int | None = None, source_id: int | None = None, category: str | None = None, find: str | None = None,
              currency: str | None = None, lens: str = "exact", way: str | None = None, low: int | None = None, high: int | None = None,
              chosen: str | None = None, conn=Db):
        if lens not in ledger.LENSES or (lens != "exact" and level not in ("month", "category")):
            raise HTTPException(422, "That view is for months and categories.")
        if level not in ("month", "category", "item", "line") or trust not in ("all", "confirmed"):
            raise HTTPException(422, "Unknown level or trust.")
        start = real_day(start) if start else "0001-01-01" if source_id else (date.today() - timedelta(days=365)).isoformat()
        end = real_day(end) if end else "9999-12-31"
        out = ledger.explore(conn, level, start, end, trust, currency or settings.currency, lens, asset_id=asset_id, account_id=account_id,
                             source_id=source_id, category=category, find=find, way=way, low=low, high=high, chosen=chosen)
        if level == "item":
            state = {i["id"]: i["receipt"] for i in receipts.judge(conn, out["rows"])}
            out["rows"] = [r | {"receipt": state.get(r["id"])} for r in out["rows"]]
        return out

    @app.get("/api/coverage")
    def documents_by_time(conn=Db):
        return coverage.coverage(conn, review.badges(conn))

    @app.get("/api/accounts/{account_id}/details")
    def account_details(account_id: int, conn=Db):
        known(conn, "account", account_id)
        return review.account_details(conn, account_id)

    @app.get("/api/shops")
    def remembered(conn=Db):
        return rules.shops(conn)

    @app.put("/api/shops")
    def remember(body: ShopSaid, conn=Db):
        if body.category is not None and not one(conn, "SELECT id FROM category WHERE name=?", body.category):
            raise HTTPException(422, "Choose a category from the list.")
        rules.say_shop(conn, body.key, body.incoming, body.category, body.back)
        return {"ok": True}

    @app.get("/api/accounts")
    def accounts(conn=Db):
        near = families.about(conn)
        return [a | near[a["id"]] for a in ledger.accounts(conn)]

    @app.post("/api/accounts")
    def add_account(body: Account, conn=Db):
        if one(conn, "SELECT id FROM account WHERE name=?", body.name):
            raise Conflict("There's already an account with that name.")
        with decide(conn, "add", f"Added account {body.name}") as d:
            return {"id": d.insert("account", **account_values(conn, body))}

    @app.patch("/api/accounts/{account_id}")
    def edit_account(account_id: int, body: Account, conn=Db):
        known(conn, "account", account_id)
        if one(conn, "SELECT id FROM account WHERE name=? AND id!=?", body.name, account_id):
            raise Conflict("There's already an account with that name.")
        with decide(conn, "edit", f"Edited account {body.name}") as d:
            values = account_values(conn, body)
            d.update("account", account_id, **{k: v for k, v in values.items() if k not in ("access", "family") or k in body.model_fields_set})
        return {"ok": True}

    @app.put("/api/accounts/{account_id}/closed")
    def close_account(account_id: int, body: Closed, conn=Db):
        """From that day on it holds nothing, and no statements or repeating items are expected from it. Its history stays."""
        known(conn, "account", account_id)
        name, on = one(conn, "SELECT name FROM account WHERE id=?", account_id)["name"], real_day(body.on)
        if on > date.today().isoformat():
            raise HTTPException(422, "Choose the day it closed, today or earlier.")
        with decide(conn, "edit", f"Closed {name} on {on}") as d:
            d.update("account", account_id, closed_on=on)
        return {"ok": True}

    @app.delete("/api/accounts/{account_id}/closed")
    def reopen_account(account_id: int, conn=Db):
        known(conn, "account", account_id)
        name = one(conn, "SELECT name FROM account WHERE id=?", account_id)["name"]
        with decide(conn, "edit", f"Opened {name} again") as d:
            d.update("account", account_id, closed_on=None)
        return {"ok": True}

    @app.get("/api/accounts/moves")
    def account_moves(conn=Db):
        return families.moves(conn)

    @app.put("/api/accounts/{account_id}/moved")
    def account_moved(account_id: int, body: Moved, conn=Db):
        """It went on in another account, which stands beside it from now on. Without one, the link is taken away."""
        known(conn, "account", account_id)
        if body.to:
            known(conn, "account", body.to)
        on = real_day(body.on) if body.on else None
        names = [one(conn, "SELECT name FROM account WHERE id=?", i)["name"] for i in (account_id, body.to) if i]
        with decide(conn, "edit", f"{names[0]} went on in {names[1]}" if body.to else f"{names[0]} isn't linked to another account") as d:
            families.link(conn, d, account_id, body.to, on)
        return {"ok": True}

    @app.post("/api/accounts/{account_id}/estimate")
    def manual(account_id: int, body: Manual, conn=Db):
        known(conn, "account", account_id)
        with decide(conn, "estimate", "Entered a current balance by hand") as d:
            d.insert("balance", account_id=account_id, as_of=real_day(body.as_of), amount=body.amount, note=body.note,
                     basis="manual", created_at=now())
        return {"ok": True}

    @app.get("/api/assets")
    def assets(conn=Db):
        return ledger.assets(conn)

    @app.post("/api/assets")
    def add_asset(body: Asset, conn=Db):
        if one(conn, "SELECT id FROM asset WHERE name=?", body.name):
            raise Conflict("There's already something with that name.")
        with decide(conn, "add", f"Added {body.name}") as d:
            return {"id": d.insert("asset", **body.model_dump())}

    @app.post("/api/assets/{asset_id}/odometer")
    def odometer(asset_id: int, body: Odometer, conn=Db):
        known(conn, "asset", asset_id)
        unit = one(conn, "SELECT distance_unit u FROM asset WHERE id=?", asset_id)["u"]
        with decide(conn, "estimate", "Entered an odometer reading by hand") as d:
            d.insert("reading", asset_id=asset_id, at=real_day(body.at), metric="odometer_km", value=body.value * ledger.KM[unit])
        return {"ok": True}

    @app.get("/api/places")
    def places(conn=Db):
        trips = rows(conn, "SELECT t.*, s.name source_name, a.name asset FROM trip t JOIN source s ON s.id=t.source_id LEFT JOIN asset a "
                     "ON a.id=t.asset_id WHERE t.status!='rejected' ORDER BY t.started_at DESC LIMIT 200")
        for t in trips:
            t["data"] = json.loads(t["data"])
            pts = rows(conn, "SELECT lat,lon FROM point WHERE source_id=? AND (at IS NULL OR (at>=? AND at<=?)) ORDER BY at,id", t["source_id"],
                       t["started_at"] or "", t["ended_at"] or "9999")
            step = max(1, len(pts) // 200)
            t["path"] = [[p["lat"], p["lon"]] for p in pts[::step]]
        photos = rows(conn, "SELECT id,name,occurred_at,lat,lon,kind FROM source WHERE lat IS NOT NULL ORDER BY occurred_at DESC LIMIT 500")
        return {"trips": trips, "photos": photos}

    @app.get("/api/forecast")
    def predict(months: int = 6, trust: str = "all", asset_id: int | None = None, conn=Db):
        own = prices.ahead(conn)
        return forecast.project(conn, max(1, min(months, 24)), trust, settings.currency, asset_id=asset_id, inflation=own["rate"]) | {"prices": own}

    # What is expected, and what is meant
    @app.get("/api/rare")
    def rare_bills(conn=Db):
        """Bills that come less often than every month, when they fall and what they cost per month."""
        return rare.overview(conn, settings.currency)

    @app.get("/api/expectations")
    def expectations(conn=Db):
        return expect.overview(conn)

    def expected_values(conn, body):
        known(conn, "account", body.account_id)
        if not body.amount:
            raise Conflict("Write an amount. A guess is fine.")
        if (body.low is None) != (body.high is None) or (body.low is not None and not body.low <= body.amount <= body.high):
            raise Conflict("The lowest and highest amount have to lie around the expected one.")
        first, until = real_day(body.first), real_day(body.until) if body.until else None
        if until and until < first:
            raise Conflict("It can't end before it starts.")
        currency = one(conn, "SELECT currency FROM account WHERE id=?", body.account_id)["currency"] if body.account_id else settings.currency
        return body.model_dump(exclude={"origin"}) | {"first": first, "until": until, "currency": currency, "spread": int(body.spread), "name": body.name.strip()}

    @app.post("/api/expectations")
    def add_expectation(body: Expect, conn=Db):
        with decide(conn, "plan", f"Expecting {body.name}") as d:
            new = d.insert("expectation", **expected_values(conn, body), origin=body.origin, created_at=now())
            expect.record(conn)
        return {"id": new}

    @app.put("/api/expectations/{expectation_id}")
    def edit_expectation(expectation_id: int, body: Expect, conn=Db):
        known(conn, "expectation", expectation_id)
        if one(conn, "SELECT 1 x FROM regular WHERE expectation_id=?", expectation_id):
            raise Conflict("A regular rule looks after this one. Change it there.")
        with decide(conn, "plan", f"Changed what to expect from {body.name}") as d:
            d.update("expectation", expectation_id, **expected_values(conn, body))
            expect.changed(conn, expectation_id)
        return {"ok": True}

    @app.delete("/api/expectations/{expectation_id}")
    def drop_expectation(expectation_id: int, conn=Db):
        known(conn, "expectation", expectation_id)
        with decide(conn, "plan", f"No longer expecting {expect.load(conn, expectation_id)[0]['name']}") as d:
            d.touch("expectation", expectation_id)
            regular.drop(conn, d, expectation_id)
            for p in rows(conn, "SELECT id FROM prediction WHERE expectation_id=?", expectation_id):
                d.touch("prediction", p["id"])
            conn.execute("DELETE FROM expectation WHERE id=?", (expectation_id,))
            rules.recategorise(conn, d)
        return {"ok": True}

    # Regular payments and paychecks
    def regular_values(conn, body):
        """(what is due, what recognizes it)"""
        known(conn, "account", body.account_id)
        low, high = sorted((body.low, body.high))
        if not low or not high or (low < 0) != (high < 0):
            raise Conflict("Write the lowest and the highest usual amount.")
        if body.amount is not None and not low <= body.amount <= high:
            raise Conflict("The expected amount has to lie between the lowest and the highest.")
        if not regular.words_of(body.words):
            raise Conflict("Write a word the bank uses for it.")
        if not one(conn, "SELECT id FROM category WHERE name=?", body.category):
            raise Conflict("Choose a category.")
        first, until = real_day(body.first), real_day(body.until) if body.until else None
        if until and until < first:
            raise Conflict("It can't end before it starts.")
        days = ",".join(map(str, sorted({int(n) for n in (body.days or "15,31").split(",")}))) if body.every == "twice" else None
        if days and "," not in days:
            raise Conflict("Choose two different days.")
        currency = one(conn, "SELECT currency FROM account WHERE id=?", body.account_id)["currency"] if body.account_id else settings.currency
        return ({"name": body.name.strip(), "amount": body.amount or round((low + high) / 2), "low": low, "high": high, "every": body.every, "days": days, "shift": body.shift, "first": first, "until": until, "category": body.category, "account_id": body.account_id, "currency": currency},
                {"words": ", ".join(regular.words_of(body.words)), "early": body.early, "late": body.late, "decides": int(body.decides), "learns": int(body.learns), "enabled": int(body.enabled)})

    def one_regular(conn, rule_id):
        if not (e := next(iter(regular.load(conn, rule_id)), None)):
            raise HTTPException(404, "That rule is gone.")
        return e

    @app.get("/api/regular")
    def regular_rules(conn=Db):
        return regular.overview(conn)

    @app.get("/api/regular/{rule_id}")
    def regular_rule(rule_id: int, conn=Db):
        e = one_regular(conn, rule_id)
        return {"rule": {**e, "says": regular.says(e)}, **regular.detail(conn, e)}

    @app.post("/api/regular/preview")
    def try_regular(body: Regular, rule_id: int | None = None, conn=Db):
        """What it would find, without saving anything."""
        due, finds = regular_values(conn, body)
        old = one_regular(conn, rule_id) if rule_id else {}
        e = {**due, **finds, "rule_id": rule_id, "employer": body.employer, **{k: old.get(k) for k in ("employer_id", "cutoffs", "lag")}}
        return {"says": regular.says(e), **regular.detail(conn, e)}

    @app.post("/api/regular")
    def add_regular(body: Regular, conn=Db):
        due, finds = regular_values(conn, body)
        with decide(conn, "rule", f"Added regular rule {due['name']}") as d:
            e = d.insert("expectation", **due, spread=1, origin=body.origin, created_at=now())
            new = d.insert("regular", expectation_id=e, **finds, employer_id=regular.employer(conn, d, body.employer))
            rules.recategorise(conn, d)
            expect.record(conn)
        return {"id": new}

    @app.put("/api/regular/{rule_id}")
    def edit_regular(rule_id: int, body: Regular, conn=Db):
        old, (due, finds) = one_regular(conn, rule_id), regular_values(conn, body)
        with decide(conn, "rule", f"Changed regular rule {due['name']}") as d:
            d.update("expectation", old["id"], **due)
            d.update("regular", rule_id, **finds, employer_id=regular.employer(conn, d, body.employer, old["employer_id"]))
            rules.recategorise(conn, d)
            expect.changed(conn, old["id"])
        return {"ok": True}

    @app.post("/api/regular/{rule_id}/earlier")
    def earlier_pay(rule_id: int, conn=Db):
        """Let the rule begin where the same pay first shows up, judged by the pay of its time."""
        e = one_regular(conn, rule_id)
        found = regular.raises(conn, e, expect._items(conn))
        if not found or not found["earlier"]:
            raise Conflict("No earlier paychecks were found.")
        with decide(conn, "rule", f"{e['name']}: {found['earlier']['count']} earlier paychecks since {found['earlier']['first']}") as d:
            d.update("expectation", e["id"], first=found["earlier"]["first"])
            d.update("regular", rule_id, learns=1)
            rules.recategorise(conn, d)
            expect.changed(conn, e["id"])
        return {"count": found["earlier"]["count"]}

    @app.post("/api/regular/{rule_id}/answer")
    def answer_regular(rule_id: int, body: RegularAnswer, conn=Db):
        """Which of these it was: the regular one, a bonus, a correction, or nothing to do with it. None takes the answer back."""
        e, items = one_regular(conn, rule_id), [review.get_item(conn, i) for i in dict.fromkeys(body.ids)]
        said = {"yes": "is the regular one", "no": "isn't part of it", "bonus": "is a bonus", "correction": "is a correction", None: "to be asked again"}[body.said]
        with decide(conn, "rule", f"{e['name']}: {items[0]['date'] if len(items) == 1 else f'{len(items)} items'} {said}{f' for {body.due}' if body.due else ''}") as d:
            regular.answer(conn, d, rule_id, [i["id"] for i in items], body.said, body.due)
            rules.recategorise(conn, d)
        return {"ok": True}

    @app.delete("/api/regular/{rule_id}")
    def drop_regular(rule_id: int, conn=Db):
        return drop_expectation(one_regular(conn, rule_id)["id"], conn)

    @app.post("/api/expectations/{expectation_id}/skip")
    def skip_expected(expectation_id: int, body: Skip, conn=Db):
        """Not this time. The rest of the series stays."""
        known(conn, "expectation", expectation_id)
        e, due = expect.load(conn, expectation_id)[0], real_day(body.due)
        if due not in expect.due_dates(e, due, due):
            raise Conflict("It isn't expected on that day.")
        with decide(conn, "plan", f"{e['name']} {'skipped' if body.skip else 'expected again'} for {due}") as d:
            p = one(conn, "SELECT id FROM prediction WHERE expectation_id=? AND due=?", expectation_id, due)
            if p:
                d.update("prediction", p["id"], skipped=int(body.skip))
            else:
                d.insert("prediction", expectation_id=expectation_id, due=due, amount=e["amount"], made_at=now(), skipped=int(body.skip))
        return {"ok": True}

    @app.post("/api/expectations/record")
    def write_down(conn=Db):
        """Keeps what is expected for the coming weeks as it is today, to compare with later."""
        with transaction(conn):
            return {"written": expect.record(conn)}

    @app.get("/api/ahead")
    def ahead(days: int = 60, conn=Db):
        return expect.day_by_day(conn, max(7, min(days, 400)), settings.currency)

    @app.get("/api/plan")
    def see_plan(month: str | None = None, conn=Db):
        if month and not re.match(MONTH, month):
            raise HTTPException(422, "Write the month like 2026-12.")
        return plan.overview(conn, month, settings.currency)

    @app.post("/api/plan")
    def set_budget(body: Budget, conn=Db):
        """From this month on. Earlier months keep the plan they had."""
        if not one(conn, "SELECT id FROM category WHERE name=?", body.category):
            raise Conflict("There's no category with that name.")
        with decide(conn, "plan", f"Planned {money(body.amount, settings.currency)} a month for {body.category}" if body.amount is not None else f"No plan for {body.category} from {body.month}") as d:
            old = one(conn, "SELECT id FROM budget WHERE category=? AND month=?", body.category, body.month)
            values = {"amount": body.amount, "rolls": int(body.rolls)}
            d.update("budget", old["id"], **values) if old else d.insert("budget", category=body.category, month=body.month, created_at=now(), **values)
        return {"ok": True}

    @app.post("/api/goals")
    def add_goal(body: Goal, conn=Db):
        known(conn, "account", body.account_id)
        with decide(conn, "plan", f"Added goal {body.name}") as d:
            return {"id": d.insert("goal", **body.model_dump(exclude={"done", "by"}), by=real_day(body.by) if body.by else None, created_at=now())}

    @app.put("/api/goals/{goal_id}")
    def edit_goal(goal_id: int, body: Goal, conn=Db):
        known(conn, "goal", goal_id)
        known(conn, "account", body.account_id)
        with decide(conn, "plan", f"Changed goal {body.name}") as d:
            d.update("goal", goal_id, **body.model_dump(exclude={"done", "by"}), by=real_day(body.by) if body.by else None, done=int(body.done))
        return {"ok": True}

    @app.delete("/api/goals/{goal_id}")
    def drop_goal(goal_id: int, conn=Db):
        known(conn, "goal", goal_id)
        with decide(conn, "plan", f"Removed goal {one(conn, 'SELECT name FROM goal WHERE id=?', goal_id)['name']}") as d:
            for f in rows(conn, "SELECT id FROM future WHERE goal_id=?", goal_id):
                d.update("future", f["id"], goal_id=None)
            d.touch("goal", goal_id)
            conn.execute("DELETE FROM goal WHERE id=?", (goal_id,))
        return {"ok": True}

    @app.get("/api/standing")
    def where_it_stands(months: int = 12, conn=Db):
        return standing.overview(conn, max(1, min(months, 60)), settings.currency)

    @app.post("/api/standing/buffer")
    def set_buffer(body: Buffer, conn=Db):
        with decide(conn, "plan", f"Keep {body.months:g} months of necessary spending at hand") as d:
            old = one(conn, "SELECT id FROM preference WHERE key='buffer_months'")
            d.update("preference", old["id"], value=str(body.months)) if old else d.insert("preference", key="buffer_months", value=str(body.months))
        return {"ok": True}

    @app.post("/api/assets/{asset_id}/value")
    def say_worth(asset_id: int, body: Worth, conn=Db):
        known(conn, "asset", asset_id)
        with decide(conn, "estimate", "Entered what something is worth") as d:
            d.insert("asset_value", asset_id=asset_id, as_of=real_day(body.as_of), amount=body.amount, note=body.note, created_at=now())
        return {"ok": True}

    @app.delete("/api/values/{value_id}")
    def drop_worth(value_id: int, conn=Db):
        known(conn, "asset_value", value_id)
        with decide(conn, "estimate", "Removed a worth you entered") as d:
            d.touch("asset_value", value_id)
            conn.execute("DELETE FROM asset_value WHERE id=?", (value_id,))
        return {"ok": True}

    @app.post("/api/items/{item_id}/parts")
    def divide(item_id: int, body: Parts, conn=Db):
        known(conn, "item", item_id)
        for p in body.parts:
            if not one(conn, "SELECT id FROM category WHERE name=?", p.category):
                raise Conflict(f"There's no category called {p.category}.")
        review.divide(conn, item_id, [p.model_dump() for p in body.parts])
        return {"ok": True}

    @app.post("/api/items/{item_id}/covers")
    def say_covers(item_id: int, body: Covers, conn=Db):
        known(conn, "item", item_id)
        with decide(conn, "edit", f"Said how many months {one(conn, 'SELECT merchant m FROM item WHERE id=?', item_id)['m']} is for") as d:
            d.update("item", item_id, covers=body.months)
        return {"ok": True}

    # Notes, search, sharing
    @app.get("/api/observations")
    def observations(conn=Db):
        return rows(conn, "SELECT o.*, i.merchant, i.amount, i.currency FROM observation o LEFT JOIN item i ON i.id=o.item_id ORDER BY o.id DESC")

    @app.post("/api/observations")
    def observe(body: Note, conn=Db):
        known(conn, "item", body.item_id)
        with decide(conn, "note", "Wrote a note") as d:
            about = real_day(body.about_date) if body.about_date else None
            return {"id": d.insert("observation", text=body.text, item_id=body.item_id, about_date=about, created_at=now())}

    @app.get("/api/search")
    def search(q: str, conn=Db):
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return {"items": rows(conn, "SELECT id,date,merchant,amount,currency,status FROM item WHERE merchant LIKE ? ESCAPE '\\' AND status!='merged' ORDER BY date DESC LIMIT 30", like),
                "sources": rows(conn, "SELECT id,name,kind,occurred_at FROM source WHERE name LIKE ? ESCAPE '\\' OR text LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT 20", like, like),
                "observations": rows(conn, "SELECT id,text,created_at FROM observation WHERE text LIKE ? ESCAPE '\\' LIMIT 20", like)}

    @app.post("/api/share")
    def share(body: Share, conn=Db):
        """Only confirmed items and those a bank's balances prove, and never account names, notes or original files.

        Each carries how it is known and a name of its own, so an update of the same item can be told from a second one.
        """
        items, sure = [], trust.accepted(conn)
        for i in body.ids:
            item = review.get_item(conn, i)
            if item["status"] != "confirmed" and i not in sure:
                raise Conflict(f"{item['merchant']} isn't confirmed or proven yet. Only those can be shared.")
            items.append({k: item[k] for k in ("date", "amount", "currency", "merchant", "category")} | {
                "id": shared.name_of(conn, i), "known": "confirmed" if item["status"] == "confirmed" else "proven",
                "lines": [{"description": n["description"], "amount": n["amount"]} for n in review.lines_for(conn, i)] if body.include_lines else []})
        return Response(json.dumps({"format": FORMAT, "from": settings.owner, "items": items}, indent=1), media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="shared-{date.today()}.json"'})

    time_api.add(app, Db, settings)
    things_api.add(app, Db, settings, real_day)
    upkeep_api.add(app, Db, settings)
    place_api.add(app, Db, settings)
    album_api.add(app, Db, settings, real_day)

    @app.get("/static/{stamp}/{name}")
    def screen(stamp: str, name: str):
        """The address changes with the content, so a browser can't keep using an old screen after an update."""
        path = STATIC / name
        if path.parent != STATIC or not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, headers={"Cache-Control": "no-cache"})

    @app.get("/")
    def home():
        digest = hashlib.sha256(b"".join(p.read_bytes() for p in sorted(STATIC.iterdir()) if p.is_file())).hexdigest()[:12]
        return Response((STATIC / "index.html").read_text("utf-8").replace("/static/", f"/static/{digest}/"), media_type="text/html; charset=utf-8",
                        headers={"Cache-Control": "no-store"})

    return app
