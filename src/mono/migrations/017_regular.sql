-- Rules for one regular payment or paycheck: how to recognize it and who it comes from. When it is due is kept in `expectation`.
-- An expectation still never touches an item. Only the rule beside it may give a category, like any other rule.
CREATE TABLE employer (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  created_at TEXT NOT NULL
);
CREATE TABLE regular (
  id INTEGER PRIMARY KEY,
  expectation_id INTEGER NOT NULL UNIQUE REFERENCES expectation(id) ON DELETE CASCADE,
  words TEXT NOT NULL,                        -- one of these is in the bank's text, separated by commas
  early INTEGER NOT NULL DEFAULT 4,           -- days before and after the expected day that still count
  late INTEGER NOT NULL DEFAULT 10,
  employer_id INTEGER REFERENCES employer(id),
  decides INTEGER NOT NULL DEFAULT 0,         -- 1: a usual one counts as checked
  enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE regular_answer (                 -- what the user said about one item
  id INTEGER PRIMARY KEY,
  regular_id INTEGER NOT NULL REFERENCES regular(id) ON DELETE CASCADE,
  item_id INTEGER NOT NULL REFERENCES item(id),
  said TEXT NOT NULL,                         -- yes, no, bonus, correction
  UNIQUE (regular_id, item_id)
);
ALTER TABLE expectation ADD COLUMN days TEXT;   -- for twice a month: '15,31'. 31 is the last day of any month
ALTER TABLE expectation ADD COLUMN shift TEXT;  -- on a weekend: before or after, the nearest workday. NULL: stays
