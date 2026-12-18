-- Coin amounts are exact decimal text: cents, or even 64-bit whole numbers, can't hold them.
CREATE TABLE coin (
  id INTEGER PRIMARY KEY,
  symbol TEXT NOT NULL UNIQUE,
  cash INTEGER NOT NULL DEFAULT 0             -- 1: counts as 1.00 and lives in the ordinary accounts, like savings
);
CREATE TABLE coin_type (                      -- what the exchange's own words mean. The user can change them
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  means TEXT NOT NULL                         -- buy sell convert income spend receive send upgrade ignore unknown
);
CREATE TABLE coin_move (                      -- one coin going in or out, as a file or the user says
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  coin_id INTEGER NOT NULL REFERENCES coin(id),
  type_id INTEGER NOT NULL REFERENCES coin_type(id),
  ref TEXT NOT NULL,                          -- the exchange's ID, with the coin. The same one in two files counts once
  at TEXT NOT NULL,                           -- UTC, as written
  day TEXT NOT NULL,                          -- where the user is
  quantity TEXT NOT NULL,                     -- as written
  way INTEGER NOT NULL DEFAULT 0,             -- 1 in, -1 out, when the file says. 0: goes by the type
  price TEXT, value TEXT, fee TEXT,           -- value: what it was worth, fees included
  other TEXT,                                 -- the coin on the other side
  note TEXT,
  line INTEGER
);
CREATE INDEX coin_move_source ON coin_move(source_id);
CREATE TABLE coin_price (
  id INTEGER PRIMARY KEY,
  coin_id INTEGER NOT NULL REFERENCES coin(id),
  at TEXT NOT NULL,
  price TEXT NOT NULL,
  by TEXT NOT NULL                            -- user, lookup
);
CREATE TABLE coin_count (                     -- what the user saw they held, at the end of a day
  id INTEGER PRIMARY KEY,
  coin_id INTEGER NOT NULL REFERENCES coin(id),
  as_of TEXT NOT NULL,
  quantity TEXT NOT NULL,
  created_at TEXT NOT NULL
);
INSERT INTO category (name, parent, kind, need) SELECT 'Crypto bought and sold', 'Transfer', 'transfer', '' WHERE NOT EXISTS (SELECT 1 FROM category WHERE name='Crypto bought and sold') AND EXISTS (SELECT 1 FROM category);
