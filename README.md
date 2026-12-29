# mono no aware

Personal records from any file you have: bank exports, statements, receipts, paycheck stubs, photos, location tracks and car logs. It works out what belongs together and shows you the documents. Nothing counts as true until you confirm it or the bank's own balances prove it.

On top of the records it shows where your money stands and goes, what is coming up, what a car or a project costs, where your hours go, and what to save for retirement.

## Run it

Python 3.10 or newer. Scanned PDFs and photos also need Tesseract and Poppler (`sudo apt install tesseract-ocr poppler-utils` on Debian or Ubuntu).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
python -m mono            # http://localhost:8420
```

Try it with invented data first, in a separate data folder:

```bash
python samples/make_samples.py
MNA_DATA_DIR=data-demo python -m mono
```

To have it start with the computer, run this once in the same folder (Linux with systemd):

```bash
python -m mono service install     # also: status, remove
```

Or with Docker: `docker compose up -d --build`. Both use the same `data/` folder, so don't run them at the same time.

Tests: `pytest`

## Keep it safe

- Your data is in `data/` unless you set `MNA_DATA_DIR` in `.env`: one SQLite file plus copies of the files you added. Git ignores it. A folder outside the project is safer if AI tools can see the project.
- After an update, the first start saves a copy of the database in `backups/` there before changing it.
- While it runs it makes a copy of the records and the added files once a day, by default in `backups/` in the same folder. Choose a folder on another disk under Settings: copies beside the original don't help when that disk breaks.
- Settings also goes back to any copy. If the app itself won't start: stop it, unpack `auto-….db.gz` over `mono.db`, remove `mono.db-wal` and `mono.db-shm`, and copy `backups/auto-files/` over `files/`.
- The data isn't encrypted by the app. Use disk encryption.
- It only answers on this computer. For other devices, set `MNA_PASSWORD` and `MNA_HOSTS` in `.env` and put it behind HTTPS or a VPN such as WireGuard.

## Documentation

`docs/` is an Obsidian vault: choose "Open folder as vault" and pick it. Start at `Home.md`.
