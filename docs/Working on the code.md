# Working on the code

| File in `src/mono/` | Job |
|---|---|
| `migrations/`, `db.py` | tables, migrations, the undoable decision log |
| `ingest/` | one reader per kind of file |
| `correlate.py` | which records describe the same event, transfers, suggested categories |
| `review.py` | the review desk and every decision |
| `continuity.py` | balances and odometers over time, and everything under "Doesn't add up" |
| `institutions.py` | recognising the institution and the likely account |
| `locate.py` | finding and cropping a row on the printed page |
| `rules.py` | the user's rules, expected amounts, refining, drafting from a selection |
| `starters.py` | turns those patterns into readable rules, once |
| `coins.py` | crypto: quantities, counts, cost, prices (`ingest/coinbase.py` reads the file) |
| `reading.py` | rules for reading documents, their starters and the trial run |
| `trust.py` | what is taken as true without asking |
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
| `ingest/structure.py` | tables on a page: titles, kinds, columns. Works on text and on word boxes alike |
| `ingest/details.py` | figures a statement states besides transactions |
| `api.py` | HTTP routes, password, request guards |
| `static/` | the web interface (`pageview.js` draws how a page was read, `coverage.js` the boxes on Accounts, `select.js` what can be done to ticked items) (`upload.js` is the list of files being added), plain JavaScript with no build step |

API reference while the app runs: <http://localhost:8420/api/docs> (this page loads its viewer from a CDN).

## Rules to keep

- A new feature starts with the intake questions in [[Foundation]]. If it needs something the foundation lacks, change that first.
- Plans and expectations never write to `item`, `balance` or `record`.
- Money is whole cents, never a decimal number.
- `record` rows never change after import.
- Readers only report what a file says. They never confirm.
- User decisions go through `decide()` so they can be undone.
- Once you have real data, change tables by adding a numbered file to `migrations/`. Never edit an old one.

- Fixes the user makes to a reading live in `correction`, never in `record`.
- When you improve a reader, raise its number in `VERSIONS` in `ingest/__init__.py` so old files are offered for reading again.

## Adding a reader

1. Write a function in `ingest/` that returns a `Parsed`.
2. Choose it in `read()` in `ingest/__init__.py`.
3. Add a test with a small invented file to `tests/test_readers.py`.
