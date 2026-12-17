CREATE TABLE institution (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE COLLATE NOCASE);
ALTER TABLE account ADD COLUMN institution_id INTEGER REFERENCES institution(id);
ALTER TABLE account ADD COLUMN last4 TEXT;
ALTER TABLE source ADD COLUMN institution_id INTEGER REFERENCES institution(id);
ALTER TABLE source ADD COLUMN page_map TEXT;     -- {"3": account id, "4": 0 for "not transactions"}; set by the user
ALTER TABLE source ADD COLUMN expected INTEGER NOT NULL DEFAULT 0;   -- 1: its account is the app's guess
ALTER TABLE balance ADD COLUMN section TEXT;     -- which part of the document stated it

CREATE TABLE section (                           -- one account's part of a document that covers several
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  key TEXT NOT NULL,
  label TEXT NOT NULL,
  type TEXT,
  last4 TEXT,
  account_id INTEGER REFERENCES account(id),
  expected INTEGER NOT NULL DEFAULT 0,           -- 1: the app's guess, not yet checked by the user
  UNIQUE (source_id, key)
);
