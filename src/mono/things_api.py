"""Cars and what they cost, projects such as brewing, prices and sales tax, and saving for retirement."""
import json
from datetime import date
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from . import car, ledger, piles, prices, projects, receipts, retire, social, steps
from .db import Conflict, decide, now, one, rows

DAY = r"^\d{4}-\d{2}-\d{2}$"


class CarSetup(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    takes: list[str] = Field([], max_length=60)
    since: str | None = Field(None, pattern=DAY)
    loans: list[int] = Field([], max_length=20)
    earlier: dict[int, str] = {}                # loan: words in payments from before its first statement


class Fill(BaseModel):
    at: str = Field(pattern=DAY)
    gallons: float = Field(gt=0, lt=500)
    amount: int | None = Field(None, gt=0, lt=10_000_000)
    whole: bool = True
    odometer: float | None = Field(None, gt=0, lt=10_000_000)
    item_id: int | None = None
    source_id: int | None = None


class Seen(BaseModel):
    at: str = Field(pattern=DAY)
    value: float = Field(gt=0, lt=10_000_000)
    source_id: int | None = None


class Project(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    words: str = Field("", max_length=300)
    unit: str = Field("bottle", min_length=1, max_length=20)


class Place(BaseModel):
    item_ids: list[int] = Field(min_length=1, max_length=500)
    part: str
    line_id: int | None = None


class Batch(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    made_on: str = Field(pattern=DAY)
    ready_on: str | None = Field(None, pattern=DAY)
    units: int | None = Field(None, ge=0, le=1_000_000)
    litres: float | None = Field(None, gt=0, lt=1_000_000)
    note: str = Field("", max_length=2000)


class Use(BaseModel):
    project_item_id: int
    amount: int = Field(ge=0, lt=10**10)


class Uses(BaseModel):
    uses: list[Use] = Field([], max_length=500)


class Rate(BaseModel):
    place: str = Field(min_length=2, max_length=60)
    since: str = Field(pattern=DAY)
    rate: float = Field(ge=0, le=30)


class Index(BaseModel):
    period: str = Field(pattern=r"^\d{4}(-(0[1-9]|1[0-2]))?$")
    value: float = Field(gt=0, lt=100_000)


class Choice(BaseModel):
    inflation: str | None = Field(None, pattern=r"^(auto|off|-?\d{1,2}(\.\d{1,2})?)$")
    tax_place: str | None = Field(None, max_length=60)


class Retirement(BaseModel):
    model: str = Field(pattern=r"^(moneyguy|fidelity|own)$")
    born: str = Field(pattern=r"^(19|20)\d{2}-(0[1-9]|1[0-2])$")
    age: float = Field(ge=30, le=90)
    goal: int | None = Field(None, gt=0, lt=10**13)
    income: int | None = Field(None, gt=0, lt=10**12)
    replace_pct: float = Field(gt=0, le=200)
    takeout: float = Field(gt=0, le=20)
    other: int = Field(0, ge=0, lt=10**10)
    growth: float | None = Field(None, ge=-5, le=20)
    inflation: float = Field(ge=-5, le=20)
    raises: float = Field(ge=-5, le=20)
    unseen: int = Field(0, ge=0, lt=10**10)
    accounts: list[int] = Field([], max_length=50)
    span: int = Field(12, ge=1, le=60)
    rate: float = Field(25, gt=0, le=100)
    least: list[Literal["ira", "match", "own", "rest", "hsa", "family"]] = Field(["ira", "match"], max_length=6)
    extra: int = Field(0, ge=0, lt=10**10)
    match_pct: float | None = Field(None, ge=0, le=100)
    work_plan: Literal["simple", "small", "401k", "none"] | None = None
    ease_age: float | None = Field(None, ge=0, le=90)
    skip: list[str] = Field([], max_length=5)


class SocialChoice(BaseModel):
    claim: int | None = Field(None, ge=62, le=70)
    share: float | None = Field(None, ge=0, le=100)
    begun: int | None = Field(None, ge=1950, le=2100)


class Spare(BaseModel):
    cushion: float | None = Field(None, ge=0, le=100)         # percent of spending kept back when all that is left over goes to retirement
    over: Literal[3, 6, 12] | None = None                     # months that living costs are the average of
    room: bool | None = None                                  # whether what is planned under Piles is paid first


class PileChoice(BaseModel):
    account_id: int
    pile: Literal["everyday", "emergency", "short", "invest", "retire"] | None = None


class Everyday(BaseModel):
    months: float = Field(ge=0, le=24)


class Future(BaseModel):
    kind: Literal[(*piles.KINDS, "other")]
    name: str = Field(min_length=1, max_length=80)
    likely: Literal["plan", "maybe", "no"]
    amount: int = Field(0, ge=0, lt=10**12)
    monthly: int = Field(0, ge=0, lt=10**10)
    by: str | None = Field(None, pattern=r"^20\d{2}-(0[1-9]|1[0-2])$")
    until: str | None = Field(None, pattern=r"^20\d{2}-(0[1-9]|1[0-2])$")
    data: dict[Literal["price", "down", "rate", "years", "tax", "upkeep", "miles", "a_year", "last", "raise", "start", "resale", "ramp", "cost", "sales", "fixed", "each", "other", "off", "wage", "match", "mine", "want", "inflation"], float] = Field({}, max_length=20)


class SetAside(BaseModel):
    account_id: int | None = None
    set_aside: int = Field(0, ge=0, lt=10**12)


class Earnings(BaseModel):
    text: str | None = Field(None, max_length=20000)          # lines copied from the statement
    years: dict[int, int | None] = Field({}, max_length=100)  # cents. None: not known again


class ReceiptChoice(BaseModel):
    about: str = Field(pattern=r"^(item|shop|category)$")
    key: str = Field(min_length=1, max_length=120)
    wants: bool | None = None                  # None: as usual again


class Least(BaseModel):
    least: int = Field(ge=0, lt=10**9)


class Answer(BaseModel):
    key: str = Field(max_length=40)
    value: str | None = Field(None, max_length=40)


def add(app, Db, settings, real_day):
    def known(conn, table, row_id):
        if row_id is not None and not one(conn, f"SELECT id FROM {table} WHERE id=?", row_id):
            raise HTTPException(404, "That isn't here any more.")
        return row_id

    @app.get("/api/cars")
    def cars(conn=Db):
        return {"cars": [car.overview(conn, a) for a in rows(conn, "SELECT * FROM asset WHERE kind='car' ORDER BY id")], "photos": car.photos(conn), "starters": list(car.STARTERS),
                "loans": rows(conn, "SELECT id, name, asset_id, earlier FROM account WHERE type='loan' AND archived=0 ORDER BY name")}

    @app.put("/api/cars/{asset_id}")
    def set_up(asset_id: int, body: CarSetup, conn=Db):
        known(conn, "asset", asset_id)
        if one(conn, "SELECT id FROM asset WHERE name=? AND id!=?", body.name.strip(), asset_id):
            raise Conflict("There's already something with that name.")
        names = {c["name"] for c in rows(conn, "SELECT name FROM category")}
        if set(body.takes) - names:
            raise Conflict("One of those categories is gone.")
        with decide(conn, "edit", f"Set up what belongs to {body.name.strip()}") as d:
            d.update("asset", asset_id, name=body.name.strip(), takes="|".join(sorted(set(body.takes))), since=real_day(body.since) if body.since else None)
            for a in rows(conn, "SELECT id, asset_id FROM account WHERE type='loan'"):
                want = asset_id if a["id"] in body.loans else None if a["asset_id"] == asset_id else a["asset_id"]
                if want != a["asset_id"]:
                    d.update("account", a["id"], asset_id=want)
                if a["id"] in body.earlier and a["id"] in body.loans:
                    d.update("account", a["id"], earlier=body.earlier[a["id"]].strip()[:200])
        return {"ok": True}

    @app.post("/api/cars/{asset_id}/fills")
    def fill_up(asset_id: int, body: Fill, conn=Db):
        known(conn, "asset", asset_id), known(conn, "item", body.item_id), known(conn, "source", body.source_id)
        unit = ledger.KM[one(conn, "SELECT distance_unit u FROM asset WHERE id=?", asset_id)["u"]]
        with decide(conn, "add", f"Filled up on {body.at}") as d:
            new = d.insert("fill", asset_id=asset_id, at=real_day(body.at), gallons=body.gallons, amount=body.amount, whole=int(body.whole), odometer_km=body.odometer and body.odometer * unit, item_id=body.item_id, source_id=body.source_id, created_at=now())
            if body.item_id and one(conn, "SELECT asset_id a FROM item WHERE id=?", body.item_id)["a"] is None:
                d.update("item", body.item_id, asset_id=asset_id)
        return {"id": new}

    @app.delete("/api/fills/{fill_id}")
    def drop_fill(fill_id: int, conn=Db):
        known(conn, "fill", fill_id)
        with decide(conn, "remove", "Took a fill-up away") as d:
            d.touch("fill", fill_id)
            conn.execute("DELETE FROM fill WHERE id=?", (fill_id,))
        return {"ok": True}

    @app.post("/api/cars/{asset_id}/readings")
    def read_odometer(asset_id: int, body: Seen, conn=Db):
        known(conn, "asset", asset_id), known(conn, "source", body.source_id)
        unit = ledger.KM[one(conn, "SELECT distance_unit u FROM asset WHERE id=?", asset_id)["u"]]
        with decide(conn, "estimate", f"Odometer on {body.at}") as d:
            return {"id": d.insert("reading", asset_id=asset_id, source_id=body.source_id, at=real_day(body.at), metric="odometer_km", value=body.value * unit, status="confirmed")}

    @app.delete("/api/readings/{reading_id}")
    def drop_reading(reading_id: int, conn=Db):
        known(conn, "reading", reading_id)
        with decide(conn, "remove", "Took an odometer reading away") as d:
            d.update("reading", reading_id, status="rejected")
        return {"ok": True}

    @app.get("/api/payments-near")
    def near(day: str, amount: int | None = None, conn=Db):
        return car.payments_near(conn, real_day(day), amount)

    # Projects
    @app.get("/api/projects")
    def every_project(conn=Db):
        return [projects.overview(conn, p["id"]) for p in rows(conn, "SELECT id FROM project ORDER BY name")]

    def named(conn, body, project_id=0):
        name = body.name.strip()
        if one(conn, "SELECT id FROM project WHERE name=? AND id!=?", name, project_id):
            raise Conflict("There's already a project with that name.")
        return {"name": name, "words": body.words.strip(), "unit": body.unit.strip()}

    @app.post("/api/projects")
    def add_project(body: Project, conn=Db):
        with decide(conn, "add", f"Added project {body.name.strip()}") as d:
            return {"id": d.insert("project", **named(conn, body), created_at=now())}

    @app.put("/api/projects/{project_id}")
    def edit_project(project_id: int, body: Project, conn=Db):
        known(conn, "project", project_id)
        with decide(conn, "edit", f"Changed project {body.name.strip()}") as d:
            d.update("project", project_id, **named(conn, body, project_id))
        return {"ok": True}

    @app.delete("/api/projects/{project_id}")
    def drop_project(project_id: int, conn=Db):
        """The payments stay as they are. Only what was said about them goes."""
        known(conn, "project", project_id)
        with decide(conn, "remove", f"Removed project {one(conn, 'SELECT name FROM project WHERE id=?', project_id)['name']}") as d:
            for table, where in (("batch_use", "batch_id IN (SELECT id FROM batch WHERE project_id=?)"), ("batch", "project_id=?"), ("project_item", "project_id=?"), ("project", "id=?")):
                for r in rows(conn, f"SELECT id FROM {table} WHERE {where}", project_id):
                    d.touch(table, r["id"])
                conn.execute(f"DELETE FROM {table} WHERE {where}", (project_id,))
        return {"ok": True}

    @app.post("/api/projects/{project_id}/items")
    def place(project_id: int, body: Place, conn=Db):
        known(conn, "project", project_id)
        with decide(conn, "edit", f"{len(body.item_ids)} for {one(conn, 'SELECT name FROM project WHERE id=?', project_id)['name']}: {projects.PARTS.get(body.part, body.part).lower()}") as d:
            for i in dict.fromkeys(body.item_ids):
                known(conn, "item", i)
                projects.place(conn, d, project_id, i, body.part, body.line_id)
        return {"ok": True}

    @app.delete("/api/project-items/{row_id}")
    def take_out(row_id: int, conn=Db):
        known(conn, "project_item", row_id)
        with decide(conn, "edit", "Took something out of a project") as d:
            projects.take_out(conn, d, row_id)
        return {"ok": True}

    def batch_values(body):
        made, ready = real_day(body.made_on), real_day(body.ready_on) if body.ready_on else None
        if ready and ready < made:
            raise Conflict("It can't be ready before it was made.")
        return body.model_dump() | {"name": body.name.strip(), "made_on": made, "ready_on": ready}

    @app.post("/api/projects/{project_id}/batches")
    def add_batch(project_id: int, body: Batch, conn=Db):
        known(conn, "project", project_id)
        with decide(conn, "add", f"Added batch {body.name.strip()}") as d:
            return {"id": d.insert("batch", project_id=project_id, **batch_values(body), created_at=now())}

    @app.put("/api/batches/{batch_id}")
    def edit_batch(batch_id: int, body: Batch, conn=Db):
        known(conn, "batch", batch_id)
        with decide(conn, "edit", f"Changed batch {body.name.strip()}") as d:
            d.update("batch", batch_id, **batch_values(body))
        return {"ok": True}

    @app.put("/api/batches/{batch_id}/uses")
    def fill_batch(batch_id: int, body: Uses, conn=Db):
        known(conn, "batch", batch_id)
        with decide(conn, "edit", f"What went into {one(conn, 'SELECT name FROM batch WHERE id=?', batch_id)['name']}") as d:
            projects.use(conn, d, batch_id, [u.model_dump() for u in body.uses])
        return {"ok": True}

    @app.delete("/api/batches/{batch_id}")
    def drop_batch(batch_id: int, conn=Db):
        known(conn, "batch", batch_id)
        with decide(conn, "remove", f"Removed batch {one(conn, 'SELECT name FROM batch WHERE id=?', batch_id)['name']}") as d:
            for u in rows(conn, "SELECT id FROM batch_use WHERE batch_id=?", batch_id):
                d.touch("batch_use", u["id"])
            d.touch("batch", batch_id)
            conn.execute("DELETE FROM batch_use WHERE batch_id=?", (batch_id,))
            conn.execute("DELETE FROM batch WHERE id=?", (batch_id,))
        return {"ok": True}

    # Prices, sales tax, inflation
    @app.get("/api/prices")
    def look_at_prices(conn=Db):
        return prices.overview(conn)

    @app.post("/api/prices/choice")
    def choose(body: Choice, conn=Db):
        with decide(conn, "edit", "Changed how prices are counted") as d:
            for key, value in body.model_dump(exclude_unset=True).items():
                old = one(conn, "SELECT id FROM preference WHERE key=?", key)
                d.update("preference", old["id"], value=value or "") if old else d.insert("preference", key=key, value=value or "")
        return {"ok": True}

    def put(conn, table, where, args, values, said):
        old = one(conn, f"SELECT id FROM {table} WHERE {where}", *args)
        with decide(conn, "edit", said) as d:
            d.update(table, old["id"], **values) if old else d.insert(table, **values)
        return {"ok": True}

    @app.post("/api/prices/rates")
    def add_rate(body: Rate, conn=Db):
        place, since = " ".join(body.place.split()), real_day(body.since)
        return put(conn, "tax_rate", "place=? AND since=?", (place, since), {"place": place, "since": since, "rate": body.rate}, f"Sales tax in {place} from {since}: {body.rate}%")

    @app.delete("/api/prices/rates/{rate_id}")
    def drop_rate(rate_id: int, conn=Db):
        known(conn, "tax_rate", rate_id)
        with decide(conn, "remove", "Took a sales tax rate away") as d:
            d.touch("tax_rate", rate_id)
            conn.execute("DELETE FROM tax_rate WHERE id=?", (rate_id,))
        return {"ok": True}

    @app.post("/api/prices/index")
    def add_index(body: Index, conn=Db):
        return put(conn, "price_index", "period=?", (body.period,), body.model_dump(), f"Consumer prices for {body.period}: {body.value}")

    # Retirement
    @app.get("/api/retirement")
    def look_ahead(conn=Db):
        cost = piles.living(conn, settings.currency)
        return retire.overview(conn) | retire.choices(conn) | {"living": cost, "ahead": piles.ahead(conn, cost), "spare": {"cushion": piles.number(conn, "spare.cushion", "10"), "over": int(piles.number(conn, "spare.over", "12")), "room": bool(piles.number(conn, "spare.room", "1"))}}

    @app.post("/api/retirement/spare")
    def spare(body: Spare, conn=Db):
        with decide(conn, "edit", "Changed how spare money is worked out") as d:
            for key, value in body.model_dump(exclude_none=True).items():
                keep(conn, d, f"spare.{key}", f"{float(value):g}")
        return {"ok": True}

    def keep(conn, d, key, value):
        old = one(conn, "SELECT id FROM preference WHERE key=?", key)
        d.update("preference", old["id"], value=value) if old else d.insert("preference", key=key, value=value)

    @app.put("/api/retirement")
    def plan(body: Retirement, conn=Db):
        today = date.today().isoformat()
        if retire.at_age(body.born, body.age) <= today:
            raise Conflict("That age is already past.")
        for a in body.accounts:
            known(conn, "account", a)
        # A goal and other income are in the money of the day they were written, so changing something else must not move that day.
        old = one(conn, "SELECT goal, other, set_on FROM retirement ORDER BY id DESC LIMIT 1")
        since = old["set_on"] if old and (old["goal"], old["other"]) == (body.goal, body.other) else today
        return put(conn, "retirement", "1=1", (), body.model_dump(exclude={"accounts", "least", "skip"}) | {"skip": "|".join(x for x in retire.IN if x in body.skip), "accounts": "|".join(map(str, body.accounts)), "least": "|".join(dict.fromkeys(body.least)), "set_on": since, "created_at": now()}, "Set what retirement should have")

    @app.delete("/api/retirement")
    def drop_plan(conn=Db):
        with decide(conn, "remove", "Took the retirement goal away") as d:
            for r in rows(conn, "SELECT id FROM retirement"):
                d.touch("retirement", r["id"])
            conn.execute("DELETE FROM retirement")
        return {"ok": True}

    # Social Security
    @app.get("/api/social")
    def social_security(conn=Db):
        return social.overview(conn)

    @app.post("/api/social/choice")
    def social_choice(body: SocialChoice, conn=Db):
        with decide(conn, "edit", "Changed the Social Security estimate") as d:
            for key, value in body.model_dump(exclude_unset=True).items():
                key, value = f"social.{key}", "" if value is None else f"{value:g}"
                old = one(conn, "SELECT id FROM preference WHERE key=?", key)
                d.update("preference", old["id"], value=value) if old else d.insert("preference", key=key, value=value)
        return {"ok": True}

    @app.post("/api/social/earnings")
    def social_earnings(body: Earnings, conn=Db):
        found, left = social.read_statement(body.text) if body.text else ({}, [])
        years, this = found | body.years, date.today().year
        if not years:
            raise HTTPException(422, "No line there starts with a year and an amount, such as 2019 $41,200.")
        if any(not 1950 <= y <= this or (v is not None and not 0 <= v < 10**11) for y, v in years.items()):
            raise HTTPException(422, f"Years go from 1950 to {this}, and amounts can’t be below 0.")
        with decide(conn, "edit", "Wrote what was earned in " + (str(*years) if len(years) == 1 else f"{len(years)} years")) as d:
            for y, v in years.items():
                old = one(conn, "SELECT id FROM earning WHERE year=?", y)
                if v is None:
                    if old:
                        d.touch("earning", old["id"])
                        conn.execute("DELETE FROM earning WHERE id=?", (old["id"],))
                elif old:
                    d.update("earning", old["id"], amount=v)
                else:
                    d.insert("earning", year=y, amount=v, created_at=now())
        return {"ok": True, "count": len(years), "left": left[:20]}

    # Ideas that might earn money
    @app.get("/api/ventures")
    def ventures(conn=Db):
        return piles.ventures(conn, settings.currency)

    # What the money is for, and what may cost money one day
    @app.get("/api/piles")
    def look_at_piles(conn=Db):
        return piles.overview(conn, settings.currency)

    @app.post("/api/piles/account")
    def choose_pile(body: PileChoice, conn=Db):
        known(conn, "account", body.account_id)
        a = one(conn, "SELECT name, type FROM account WHERE id=?", body.account_id)
        if a["type"] in ("credit", "loan"):
            raise Conflict("What is owed belongs to no pile.")
        with decide(conn, "edit", f"{a['name']}: {piles.PILES[body.pile] if body.pile else 'the usual pile'}") as d:
            d.update("account", body.account_id, pile=body.pile)
        return {"ok": True}

    @app.post("/api/piles/everyday")
    def everyday(body: Everyday, conn=Db):
        with decide(conn, "edit", "Changed how much everyday money to keep") as d:
            keep(conn, d, "everyday_months", f"{body.months:g}")
        return {"ok": True}

    def written(body):
        if body.until and (not body.by or body.until < body.by):
            raise HTTPException(422, "The last month has to come after the first.")
        return body.model_dump(exclude={"data"}) | {"name": " ".join(body.name.split()), "data": json.dumps(body.data)}

    @app.post("/api/future")
    def add_future(body: Future, conn=Db):
        with decide(conn, "plan", f"{body.name}: {'not planned' if body.likely == 'no' else 'added to what may come'}") as d:
            return {"id": d.insert("future", **written(body), created_at=now())}

    @app.put("/api/future/{future_id}")
    def edit_future(future_id: int, body: Future, conn=Db):
        known(conn, "future", future_id)
        old = one(conn, "SELECT goal_id FROM future WHERE id=?", future_id)
        with decide(conn, "plan", f"Changed {body.name}") as d:
            d.update("future", future_id, **written(body))
            if old["goal_id"] and body.amount:             # what is saved for goes along
                d.update("goal", old["goal_id"], name=body.name, target=body.amount, by=body.by and body.by + "-01")
        return {"ok": True}

    @app.delete("/api/future/{future_id}")
    def drop_future(future_id: int, conn=Db):
        known(conn, "future", future_id)
        with decide(conn, "remove", f"Took away {one(conn, 'SELECT name FROM future WHERE id=?', future_id)['name']}") as d:
            d.touch("future", future_id)
            conn.execute("DELETE FROM future WHERE id=?", (future_id,))
        return {"ok": True}

    @app.post("/api/future/{future_id}/aside")
    def set_aside(future_id: int, body: SetAside, conn=Db):
        known(conn, "future", future_id)
        known(conn, "account", body.account_id)
        f = one(conn, "SELECT * FROM future WHERE id=?", future_id)
        if not f["amount"]:
            raise Conflict("Write what it costs first.")
        with decide(conn, "plan", f"Set aside for {f['name']}") as d:
            values = {"account_id": body.account_id, "set_aside": body.set_aside, "done": 0}
            if f["goal_id"]:
                d.update("goal", f["goal_id"], **values)
            else:
                d.update("future", future_id, goal_id=d.insert("goal", name=f["name"], target=f["amount"], by=f["by"] and f["by"] + "-01", created_at=now(), **values))
        return {"ok": True}

    # Receipts and everything bought
    @app.get("/api/receipts")
    def look_at_receipts(conn=Db):
        return receipts.overview(conn, settings.currency)

    @app.get("/api/purchases")
    def bought(start: str | None = None, end: str | None = None, find: str | None = None, category: str | None = None, show: str = "bought", conn=Db):
        if show not in ("bought", "listed", "missing", "all"):
            raise HTTPException(422, "Unknown choice.")
        return receipts.purchases(conn, settings.currency, real_day(start) if start else "0000", real_day(end) if end else "9999", find, category, show)

    @app.post("/api/receipts/choice")
    def receipt_choice(body: list[ReceiptChoice], conn=Db):
        if not body or len(body) > 2000:
            raise HTTPException(422, "Choose something first.")
        for c in body:
            if c.about == "item":
                known(conn, "item", int(c.key) if c.key.isdigit() else 0)
            elif c.about == "category" and not one(conn, "SELECT id FROM category WHERE name=?", c.key):
                raise HTTPException(404, "That category isn't here any more.")
        what = body[0].key if body[0].about != "item" else f"{len(body)} purchase{'s' if len(body) > 1 else ''}"
        with decide(conn, "edit", f"Receipts for {what}: {'as usual' if body[0].wants is None else 'expected' if body[0].wants else 'none needed'}") as d:
            for c in body:
                old = one(conn, "SELECT id FROM receipt_choice WHERE about=? AND key=?", c.about, c.key)
                if c.wants is None:
                    if old:
                        d.touch("receipt_choice", old["id"])
                        conn.execute("DELETE FROM receipt_choice WHERE id=?", (old["id"],))
                elif old:
                    d.update("receipt_choice", old["id"], wants=int(c.wants))
                else:
                    d.insert("receipt_choice", about=c.about, key=c.key, wants=int(c.wants), created_at=now())
        return {"ok": True}

    @app.post("/api/receipts/least")
    def receipt_least(body: Least, conn=Db):
        return put(conn, "preference", "key='receipt_least'", (), {"key": "receipt_least", "value": str(body.least)}, "Changed from what amount a receipt is expected")

    # Steps of saving
    @app.get("/api/steps")
    def saving_steps(conn=Db):
        return steps.overview(conn, settings.currency)

    @app.post("/api/steps/answer")
    def say_step(body: Answer, conn=Db):
        rate = body.key.startswith("rate:")
        if rate:
            known(conn, "account", int(body.key[5:]) if body.key[5:].isdigit() else 0)
        elif body.key not in steps.ASKS:
            raise HTTPException(422, "Unknown question.")
        if body.value is None:
            old = one(conn, "SELECT id FROM step_answer WHERE key=?", body.key)
            with decide(conn, "remove", "Took back an answer about saving steps") as d:
                if old:
                    d.touch("step_answer", old["id"])
                    conn.execute("DELETE FROM step_answer WHERE id=?", (old["id"],))
            return {"ok": True}
        try:
            value = steps.check(body.key, body.value)
        except ValueError:
            raise HTTPException(422, "That answer doesn't fit the question.")
        return put(conn, "step_answer", "key=?", (body.key,), {"key": body.key, "value": value, "created_at": now()}, "Answered a question about saving steps")
