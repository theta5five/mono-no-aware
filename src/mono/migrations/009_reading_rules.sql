CREATE TABLE reading_rule (                   -- how to read documents; see reading.py
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  starter INTEGER NOT NULL DEFAULT 0,         -- came with the app; tried after the user's own
  position INTEGER NOT NULL,                  -- the first rule that fits wins
  conditions TEXT NOT NULL,
  does TEXT NOT NULL,                         -- skip in out keep (a printed row), belongs (a whole document)
  institution_id INTEGER REFERENCES institution(id),
  account_id INTEGER REFERENCES account(id),
  created_at TEXT NOT NULL
);
ALTER TABLE analysis ADD COLUMN applied TEXT NOT NULL DEFAULT '[]';   -- what reading rules did in this run
ALTER TABLE analysis ADD COLUMN stale INTEGER NOT NULL DEFAULT 0;     -- a rule that concerns it changed since
ALTER TABLE source ADD COLUMN institution_by TEXT;                    -- user, rule or text. NULL: not recorded
ALTER TABLE section ADD COLUMN first_line INTEGER;                    -- where this account's part stands in the text
ALTER TABLE section ADD COLUMN last_line INTEGER;
