# Working on the code

Python files are in `src/mono/`, readers in `src/mono/ingest/`, screens in `src/mono/static/`. A test checks that each one is listed here.

### Foundation

| File | Job |
|---|---|
| `__main__.py`, `config.py`, `text.py` | starting the app and reading `.env`, settings, wording of amounts |
| `service.py`, `backups.py` | starting with the computer (systemd); daily copies, clearing old ones, restoring |
| `migrations/`, `db.py` | tables, migrations, the undoable decision log, sharing work within one request (`once`) |
| `api.py` | HTTP routes, password, request guards |
| `things_api.py`, `time_api.py`, `upkeep_api.py` | routes for cars, projects, prices, retirement and piles; everything under `/api/time`, and `/api/owntracks`; copies, reminders, a tax year, one loan, and taking back what was typed |
| `remind.py`, `taxyear.py` | what is worth knowing without asking, with the figures that grow old; one year put together for taxes |
| `correlate.py` | which records describe the same event, suggested categories |
| `trust.py`, `criteria.py` | which amounts are proven without asking; when a document counts as read correctly. The two must agree |
| `continuity.py` | balances and odometers over time, and everything under "Doesn't add up" |
| `assess.py` | how sure, exact and complete; what is enough for a task; the provenance graph |
| `review.py`, `check.py` | the review desk and every decision; which categories still need checking, and settling many at once |
| `prefs.py` | what you chose to leave out |

### Documents and accounts

| File | Job |
|---|---|
| `reading.py` | rules for reading documents, their starters and the trial run |
| `regions.py` | boxes the user drew: reading a table from words' places, and putting its rows into a reading |
| `patterns.py` | how a bank lays out its tables, learned from its other statements when needed; nothing is stored |
| `locate.py`, `layout.py` | finding and cropping a row on the printed page; masked view of a document's layout |
| `institutions.py` | recognising the institution and the likely account |
| `coverage.py` | which periods each account's documents cover, and missing statements |
| `closing.py`, `families.py` | which accounts look closed, and what still moves in closed ones; accounts that went on elsewhere or form a group |

### Categories, rules and regular payments

| File | Job |
|---|---|
| `categories.py`, `starters.py` | the starting categories, their kinds and patterns; turning those patterns into readable rules, once |
| `rules.py` | the user's rules, expected amounts, refining, drafting from a selection |
| `transfers.py` | the rules that find transfers, and money put aside by how soon it can be used |
| `regular.py`, `wages.py` | paychecks and other regular payments: one per day due, extras, stubs as proof, proposals; what a paycheck should have been at the pay of its time |
| `rare.py` | bills that come less often than every month, and their cost per month |
| `lone.py` | transfers whose other side isn't here, and why |
| `receipts.py` | which purchases have or need a receipt, and everything that was bought |

### Views and plans

| File | Job |
|---|---|
| `ledger.py` | levels of detail, account balances, car and house |
| `standing.py` | month-end balances, what living costs, spare money |
| `expect.py`, `forecast.py` | what should happen, matched with what did, day by day; repeating charges and typical months |
| `plan.py` | monthly plans and goals |
| `prices.py` | prices of the same thing over time, sales tax, inflation |
| `car.py`, `projects.py` | what a car costs, with its loan and fuel; projects and batches |
| `coins.py`, `investments.py` | crypto: quantities, counts, cost, prices; what brokerage accounts hold and did, year by year |
| `contributions.py`, `limits.py` | what went into IRAs per tax year; the IRS's yearly limits, **to be added to each year** |
| `retire.py`, `social.py` | what to save for retirement and savings so far; the Social Security estimate |
| `piles.py`, `steps.py` | what the money is for and what may cost money one day; the saving guides, filled in |

### Time and places

| File | Job |
|---|---|
| `phone.py`, `timeline.py` | what OwnTracks sends; positions to visits, trips and the segments of a day |
| `past.py` | exports of Life Cycle, Moves and Arc: reading, keeping, filling what the phone left open |
| `whereabouts.py` | each source of locations on its own, so they can check each other; names that borrow a position |
| `shots.py` | photos as witnesses: reads time, position and camera in place, and judges whether you were there |
| `bought.py` | where each purchase was made: in person, online or by itself, and the place learned for each shop |
| `place_api.py` | routes for purchases by place, photos and comparing sources |
| `immich.py` | asks Immich for albums, photos, their text and pictures. Only ever reads; holds the address and the key |
| `turned.py` | turns a receipt that was photographed sideways until it can be read |
| `display.py` | makes out the bar digits of a gas pump's display, as a second witness |
| `albums.py`, `album_api.py` | photos of chosen albums: what each shows, which belong to one stop, which car, and the reasons for and against; routes, and taking them in |
| `hours.py` | usual hours, holidays, hours that count, pay periods, what they should bring |

### Readers

| File in `ingest/` | Reads |
|---|---|
| `__init__.py`, `base.py` | takes in one file, chooses the reader, reads again; shared shapes and helpers |
| `what.py`, `structure.py` | what kind of document it is, with reasons; tables on a page: titles, kinds, columns by name and by how their figures behave |
| `paper.py`, `details.py` | receipts and statements in general, from PDF text or OCR; figures a statement states besides transactions |
| `cards.py`, `student.py`, `certificates.py` | credit cards of Citi, Capital One and Wells Fargo; federal student loans; certificates of deposit at Synchrony |
| `schwab.py`, `lpl.py`, `lpl_older.py` | Schwab's statements and exports; LPL's statements, now and until 2023 |
| `coinbase.py`, `coinbase_stocks.py` | Coinbase's history and coins; its statement of stocks |
| `mint.py` | Mint's export; its rows have the role `copy`, and `correlate.py` places them beside the bank's |
| `ofx.py`, `tables.py` | OFX and Quicken files of banks and brokers; CSV of banks, cards and OBD2 logs |
| `shops.py`, `pay.py`, `photo.py` | receipts and orders of known shops; paycheck stubs, bills and tax forms; photos |
| `track.py`, `shared.py` | GPX; files shared from another instance |

### Screens

Plain JavaScript with no build step.

| File in `static/` | Shows |
|---|---|
| `app.js`, `where.js`, `theme.js` | menu, prompt bar, keyboard and Back; the address of every page; the chosen colours, before anything is drawn |
| `lib.js`, `chart.js` | the parts every page is made of: tables, choices, fields, sliders with a box to type in, questions; the line chart |
| `views.js` | the Ledger, Forecast, Categories, Documents and one document, Notes, Decisions, Settings, search |
| `check.js`, `lone.js`, `review.js`, `select.js` | Review; transfers without another side; what needs a look, and one item; what can be done to ticked items |
| `pageview.js`, `upload.js` | the verdict on a document and the boxes on its pages; files being added |
| `accounts.js`, `coverage.js` | Accounts; the boxes for months with statements |
| `rules.js`, `conditions.js`, `regular.js`, `reading.js` | category rules; the editor for conditions; regular payments; rules for reading |
| `standing.js`, `plan.js`, `ahead.js`, `outlook.js` | Where it stands; Plan; Coming up; Prices and tax |
| `investments.js`, `crypto.js`, `receipts.js`, `things.js` | Investments; Crypto; receipts and Purchases; cars and Projects |
| `retire.js`, `nest.js`, `social.js`, `steps.js` | Retirement, and its arithmetic, which must match `retire.py`; Social Security; Saving steps |
| `piles.js`, `future.js`, `idea.js`, `venture.js` | Piles, and the arithmetic of what's ahead; "Would it pay?" and its arithmetic |
| `albums.js` | photos waiting from Immich, in Review; the connection and the albums, in Settings |
| `time.js`, `place.js` | Time; Places, and the part of an item that says where it was paid |
| `upkeep.js`, `taxes.js`, `loan.js` | copies, starting, colours, reminders and changing notes; a tax year; paying one loan off sooner |

### One look

- Colours, corners and sizes of type are named once, at the top of `app.css`, light and dark side by side. Everything else uses the names.
- A table, a row of choices, a field, a slider, an empty page or a question comes from `lib.js`. No page makes its own.
- A page that switches between parts of its own tells its address with `app.here(…)`, and a step deeper goes through `app.go(…)`, so Back returns from it.
- `test_pages_share_their_parts_and_use_named_colours` fails when one of the first two is broken.

The app serves these files straight from the folder, so a saved change is live at the next reload, while changed Python needs a restart. A screen should therefore cope with answers from the version before it.

API reference while the app runs: <http://localhost:8420/api/docs> (this page loads its viewer from a CDN).

## Rules to keep

- A new feature starts with the intake questions in [[Foundation]]. If it needs something the foundation lacks, change that first.
- Plans and expectations never write to `item`, `balance` or `record`.
- Money is whole cents, never a decimal number.
- `record` rows never change after import.
- Readers only report what a file says. They never confirm.
- User decisions go through `decide()` so they can be undone.
- Once you have real data, change tables by adding a numbered file to `migrations/`. Never edit an old one.
- What `once()` gives is shared by the whole page: copy it before changing it.
- Fixes the user makes to a reading live in `correction` (rows) and `region` (boxes, as shares of the page), never in `record`.
- Every guess carries its reason (`why`), and a check says whether it is proven, wrong or can't be told. Never turn those into one score (F6).
- When you improve a reader, raise its number in `VERSIONS` in `ingest/__init__.py` so old files are offered for reading again.

## Adding a reader

1. Write a function in `ingest/` that returns a `Parsed`.
2. Choose it in `read()` in `ingest/__init__.py`.
3. Add a test with a small invented file to `tests/test_readers.py`.
