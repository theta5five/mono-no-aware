-- Boxes the user drew on a page or corrected. Applied again on every later reading.
CREATE TABLE region (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  page INTEGER NOT NULL,                       -- from 1; a picture is page 1
  box TEXT NOT NULL,                           -- [left, top, right, bottom] as shares of the page, so any size of picture fits
  kind TEXT,                                   -- what kind of table it is, or ignore. NULL: worked out from the print
  columns TEXT,                                -- [{x0, x1, role}] across the page; role NULL: worked out. NULL: the app finds the columns
  at TEXT NOT NULL
);
CREATE INDEX region_source ON region(source_id);
ALTER TABLE source ADD COLUMN not_as TEXT;                            -- ["receipt"]: kinds of document the user ruled out
ALTER TABLE analysis ADD COLUMN judged TEXT NOT NULL DEFAULT '{}';    -- {guesses, checks, starts}: what it could be, what proves it, where pages start
