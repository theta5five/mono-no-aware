-- What a document is, as the user says; figures a statement states about an account; names whose category isn't remembered.
ALTER TABLE source ADD COLUMN read_as TEXT;      -- statement receipt document. NULL: the print decides

CREATE TABLE detail (                            -- a figure a document states, apart from transactions: a rate, a total for the year
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  section TEXT,                                  -- which account's part, when it covers several
  name TEXT NOT NULL,                            -- as printed, so next month's lines up with this one
  subject TEXT NOT NULL DEFAULT '',              -- the row it stood in, when a table lists several accounts
  kind TEXT NOT NULL,                            -- money percent date
  value TEXT NOT NULL,
  amount INTEGER,
  line INTEGER,
  page INTEGER,
  table_title TEXT NOT NULL DEFAULT ''
);
CREATE INDEX detail_source ON detail(source_id);

CREATE TABLE shop_choice (                       -- what the user said about using their last category for a name
  id INTEGER PRIMARY KEY,
  key TEXT NOT NULL,
  incoming INTEGER NOT NULL,
  category TEXT,                                 -- NULL: don't use it for this name
  created_at TEXT NOT NULL,
  UNIQUE (key, incoming)
);
