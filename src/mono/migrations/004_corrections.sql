-- What the user fixed about how a document was read. Applied again on every later reading.
CREATE TABLE correction (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  line INTEGER,                               -- the row it corrects; empty for a row the reader missed
  part INTEGER NOT NULL DEFAULT 0,
  data TEXT NOT NULL,                         -- {date, amount, merchant} or {skip: true}
  at TEXT NOT NULL
);
CREATE UNIQUE INDEX correction_row ON correction(source_id, line, part) WHERE line IS NOT NULL;
