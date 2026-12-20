-- What the user expects and intends. None of it is knowledge: nothing here may create or change an item or a balance.
CREATE TABLE expectation (                    -- something that should happen, once or again and again
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,                         -- also what is looked for when it arrives
  amount INTEGER NOT NULL,                    -- minus is money out
  low INTEGER, high INTEGER,                  -- when it varies
  every TEXT NOT NULL,                        -- once weekly 2weeks monthly quarterly halfyear yearly
  first TEXT NOT NULL,
  until TEXT,
  category TEXT,
  account_id INTEGER REFERENCES account(id),
  currency TEXT NOT NULL DEFAULT 'USD',
  origin TEXT NOT NULL DEFAULT 'user',        -- user, pattern (accepted by the user)
  spread INTEGER NOT NULL DEFAULT 1,          -- show quarterly and yearly ones over the months they cover
  created_at TEXT NOT NULL
);
CREATE TABLE prediction (                     -- what was expected for one date, kept as it was said beforehand
  id INTEGER PRIMARY KEY,
  expectation_id INTEGER NOT NULL REFERENCES expectation(id) ON DELETE CASCADE,
  due TEXT NOT NULL,
  amount INTEGER NOT NULL,
  made_at TEXT NOT NULL,
  skipped INTEGER NOT NULL DEFAULT 0,         -- the user says it won't happen this time
  UNIQUE (expectation_id, due)
);
CREATE TABLE budget (                         -- what the user means to spend, from a month on
  id INTEGER PRIMARY KEY,
  category TEXT NOT NULL,                     -- a category, or a whole group
  month TEXT NOT NULL,
  amount INTEGER,                             -- NULL: no plan from here on
  rolls INTEGER NOT NULL DEFAULT 0,           -- what is left moves to the next month
  created_at TEXT NOT NULL,
  UNIQUE (category, month)
);
CREATE TABLE goal (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  target INTEGER NOT NULL,
  by TEXT,
  account_id INTEGER REFERENCES account(id),
  set_aside INTEGER NOT NULL DEFAULT 0,       -- part of that account's money that is spoken for. No money moves
  done INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE asset_value (                    -- what a car, house or other thing was worth on a day, as the user says
  id INTEGER PRIMARY KEY,
  asset_id INTEGER NOT NULL REFERENCES asset(id),
  as_of TEXT NOT NULL,
  amount INTEGER NOT NULL,
  note TEXT,
  created_at TEXT NOT NULL
);
ALTER TABLE account ADD COLUMN access TEXT;   -- how soon the money can be used: now days term invested locked. NULL: by type
ALTER TABLE item ADD COLUMN covers INTEGER;   -- months this amount is for, when the user says so. Only the spread view uses it
