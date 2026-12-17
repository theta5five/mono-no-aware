-- Money is always an integer in minor units (cents). Dates are ISO text.
--
--   source  ->  record  ->  link  ->  item
--   a file      what it     "is        one real-world
--               claims      evidence   event, counted once
--                           for"

CREATE TABLE account (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  type TEXT NOT NULL DEFAULT 'checking',      -- checking savings cash credit loan investment
  currency TEXT NOT NULL DEFAULT 'USD',
  external_ref TEXT,                          -- hashed bank account number from OFX
  archived INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE asset (                          -- car, house, other
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,
  name TEXT NOT NULL UNIQUE,
  distance_unit TEXT NOT NULL DEFAULT 'mi'
);

CREATE TABLE source (
  id INTEGER PRIMARY KEY,
  sha256 TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  mime TEXT NOT NULL,
  kind TEXT NOT NULL,                         -- statement receipt photo track obd shared document
  path TEXT NOT NULL,
  size INTEGER NOT NULL,
  added_at TEXT NOT NULL,
  occurred_at TEXT,                           -- when the document says it happened
  lat REAL, lon REAL,
  status TEXT NOT NULL DEFAULT 'read',        -- read unread
  note TEXT,
  text TEXT NOT NULL DEFAULT '',
  account_id INTEGER REFERENCES account(id),
  asset_id INTEGER REFERENCES asset(id)
);

CREATE TABLE record (                         -- immutable: exactly what a file claimed
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  role TEXT NOT NULL,                         -- bank receipt shared typed
  locator TEXT NOT NULL DEFAULT '{}',         -- where in the file: line, page
  data TEXT NOT NULL,
  confidence REAL NOT NULL DEFAULT 1.0
);

CREATE TABLE item (                           -- one real transaction
  id INTEGER PRIMARY KEY,
  status TEXT NOT NULL DEFAULT 'unconfirmed', -- unconfirmed confirmed rejected merged
  amount INTEGER NOT NULL,                    -- negative is money out
  currency TEXT NOT NULL,
  date TEXT NOT NULL,
  merchant TEXT NOT NULL,
  category TEXT NOT NULL DEFAULT 'Uncategorised',
  account_id INTEGER REFERENCES account(id),
  asset_id INTEGER REFERENCES asset(id),
  basis TEXT NOT NULL DEFAULT '{}',           -- per field: document, suggested or user
  held_for INTEGER REFERENCES item(id),       -- possible duplicate of; left out of totals
  merged_into INTEGER REFERENCES item(id),
  pair_id INTEGER REFERENCES item(id),        -- other side of a transfer
  snoozed_until TEXT,
  created_at TEXT NOT NULL,
  decided_at TEXT
);
CREATE INDEX item_date ON item(date);
CREATE INDEX item_amount ON item(amount, currency);

CREATE TABLE link (
  id INTEGER PRIMARY KEY,
  item_id INTEGER NOT NULL REFERENCES item(id),
  record_id INTEGER NOT NULL REFERENCES record(id),
  status TEXT NOT NULL DEFAULT 'proposed',    -- proposed confirmed rejected
  reason TEXT NOT NULL DEFAULT '',
  UNIQUE (item_id, record_id)
);
CREATE INDEX link_record ON link(record_id);

CREATE TABLE line (                           -- receipt detail
  id INTEGER PRIMARY KEY,
  record_id INTEGER NOT NULL REFERENCES record(id),
  ordinal INTEGER NOT NULL,
  description TEXT NOT NULL,
  quantity REAL,
  amount INTEGER NOT NULL,                    -- same sign as the item
  category TEXT,
  status TEXT NOT NULL DEFAULT 'unconfirmed'
);

CREATE TABLE question (                       -- things only the user can settle
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,                         -- duplicate transfer
  a_id INTEGER NOT NULL REFERENCES item(id),
  b_id INTEGER NOT NULL REFERENCES item(id),
  reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',        -- open yes no
  UNIQUE (kind, a_id, b_id)
);

CREATE TABLE balance (
  id INTEGER PRIMARY KEY,
  account_id INTEGER NOT NULL REFERENCES account(id),
  as_of TEXT NOT NULL,
  amount INTEGER NOT NULL,
  basis TEXT NOT NULL,                        -- statement, or manual (estimates only)
  source_id INTEGER REFERENCES source(id),
  status TEXT NOT NULL DEFAULT 'unconfirmed',
  note TEXT,
  created_at TEXT NOT NULL
);

CREATE TABLE trip (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  asset_id INTEGER REFERENCES asset(id),
  started_at TEXT, ended_at TEXT,
  distance_m REAL,
  data TEXT NOT NULL DEFAULT '{}',            -- per-minute series, peaks, fault codes
  status TEXT NOT NULL DEFAULT 'unconfirmed'
);

CREATE TABLE reading (
  id INTEGER PRIMARY KEY,
  source_id INTEGER REFERENCES source(id),
  asset_id INTEGER REFERENCES asset(id),
  at TEXT NOT NULL,
  metric TEXT NOT NULL,                       -- odometer_km
  value REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'unconfirmed'
);

CREATE TABLE point (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  at TEXT, lat REAL NOT NULL, lon REAL NOT NULL
);
CREATE INDEX point_at ON point(at);

CREATE TABLE observation (                    -- what the user thinks or noticed; never a fact
  id INTEGER PRIMARY KEY,
  created_at TEXT NOT NULL,
  about_date TEXT,
  text TEXT NOT NULL,
  item_id INTEGER REFERENCES item(id)
);

CREATE TABLE decision (                       -- append-only history, with undo
  id INTEGER PRIMARY KEY,
  at TEXT NOT NULL,
  action TEXT NOT NULL,
  summary TEXT NOT NULL,
  changes TEXT NOT NULL,                      -- [{table,id,before,after}]
  undone_at TEXT
);
