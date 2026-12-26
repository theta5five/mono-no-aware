# Working on the code

| File in `src/mono/` | Job |
|---|---|
| `migrations/`, `db.py` | tables, migrations, the undoable decision log |
| `ingest/` | one reader per kind of file |
| `correlate.py` | which records describe the same event, suggested categories |
| `transfers.py` | the rules that find transfers, and money put aside by how soon it can be used |
| `criteria.py` | when a document counts as read correctly. It must agree with `trust.py` |
| `check.py` | which categories still need checking, and settling many at once |
| `review.py` | the review desk and every decision |
| `continuity.py` | balances and odometers over time, and everything under "Doesn't add up" |
| `institutions.py` | recognising the institution and the likely account |
| `locate.py` | finding and cropping a row on the printed page |
| `rules.py` | the user's rules, expected amounts, refining, drafting from a selection |
| `regular.py` | paychecks and other regular payments: one per day due, extras, stubs as proof, proposals |
| `phone.py` | what OwnTracks sends: keys, positions, regions, Recorder files |
| `timeline.py` | positions to visits, trips and the segments of a day |
| `past.py` | exports of Life Cycle, Moves and Arc: reading, keeping, filling what the phone left open |
| `hours.py` | usual hours, holidays, hours that count, pay periods, what they should bring |
| `time_api.py` | everything under `/api/time`, and `/api/owntracks` |
| `starters.py` | turns those patterns into readable rules, once |
| `coins.py` | crypto: quantities, counts, cost, prices (`ingest/coinbase.py` reads the file) |
| `investments.py` | what brokerage accounts hold, what happened in them, and each year (`ingest/schwab.py` reads the files) |
| `ingest/mint.py` | Mint's export; its rows have the role `copy`, and `correlate.py` places them beside the bank's |
| `reading.py` | rules for reading documents, their starters and the trial run |
| `trust.py` | which amounts are proven without asking |
| `categories.py` | the starting categories and their kinds, and the patterns the starter rules are made from |
| `layout.py` | masked view of a document's layout |
| `assess.py` | how sure, exact and complete; what is enough for a task; the provenance graph |
| `prefs.py` | what you chose to leave out |
| `ledger.py` | levels of detail, account balances, car and house |
| `expect.py` | what should happen, matched with what did, day by day |
| `plan.py` | monthly plans and goals |
| `standing.py` | month-end balances, what living costs, spare money |
| `forecast.py` | repeating charges and typical months |
| `coverage.py` | which periods each account's documents cover, and missing statements |
| `ingest/structure.py` | tables on a page: titles, kinds, columns by name and by how their figures behave, and checks. Works on text and on word boxes alike |
| `ingest/what.py` | what kind of document it is, with reasons |
| `ingest/pay.py` | paycheck stubs, bills and tax forms |
| `regions.py` | boxes the user drew: reading a table from words' places, and putting its rows into a reading |
| `patterns.py` | how a bank lays out its tables, learned from its other statements when needed; nothing is stored |
| `closing.py` | which accounts look closed, and what still moves in closed ones |
| `ingest/details.py` | figures a statement states besides transactions |
| `api.py` | HTTP routes, password, request guards |
| `static/` | the web interface (`check.js` is Review, with `review.js` for what needs a look and for one item, `pageview.js` is the verdict on a document and the editor for boxes on its pages, `coverage.js` the boxes on Accounts, `select.js` what can be done to ticked items) (`upload.js` is the list of files being added), plain JavaScript with no build step |

API reference while the app runs: <http://localhost:8420/api/docs> (this page loads its viewer from a CDN).

## Rules to keep

- A new feature starts with the intake questions in [[Foundation]]. If it needs something the foundation lacks, change that first.
- Plans and expectations never write to `item`, `balance` or `record`.
- Money is whole cents, never a decimal number.
- `record` rows never change after import.
- Readers only report what a file says. They never confirm.
- User decisions go through `decide()` so they can be undone.
- Once you have real data, change tables by adding a numbered file to `migrations/`. Never edit an old one.

- Fixes the user makes to a reading live in `correction` (rows) and `region` (boxes, as shares of the page), never in `record`.
- Every guess carries its reason (`why`), and a check says whether it is proven, wrong or can't be told. Never turn those into one score (F6).
- When you improve a reader, raise its number in `VERSIONS` in `ingest/__init__.py` so old files are offered for reading again.

## Adding a reader

1. Write a function in `ingest/` that returns a `Parsed`.
2. Choose it in `read()` in `ingest/__init__.py`.
3. Add a test with a small invented file to `tests/test_readers.py`.
