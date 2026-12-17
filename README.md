# mono no aware

Personal records from any file you have: bank exports, statements, receipts, photos, location tracks and car logs. It works out what belongs together and shows you the documents. Nothing counts as true until you confirm it.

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

Or with Docker: `docker compose up -d --build`. Both use the same `data/` folder, so don't run them at the same time.

Tests: `pytest`

## Keep it safe

- Your data is in `data/` unless you set `MNA_DATA_DIR` in `.env`: one SQLite file plus copies of the files you added. Git ignores it. A folder outside the project is safer if AI tools can see the project.
- After an update, the first start saves a copy of the database in `backups/` there before changing it.
- Stop the app and copy the folder to back it up.
- The data isn't encrypted by the app. Use disk encryption.
- It only answers on this computer. For other devices, set `MNA_PASSWORD` and `MNA_HOSTS` in `.env` and put it behind HTTPS or a VPN such as WireGuard.

## Documentation

`docs/` is an Obsidian vault: choose "Open folder as vault" and pick it. Start at `Home.md`.
