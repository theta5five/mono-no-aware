-- From the Structural Provenance spec of August 2026 (docs/Architecture.md).

CREATE TABLE analysis (                       -- one run of one reader over one source
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  reader TEXT NOT NULL,
  version INTEGER NOT NULL,
  options TEXT NOT NULL DEFAULT '{}',         -- what was and wasn't examined
  ran_at TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT
);
CREATE INDEX analysis_source ON analysis(source_id);
ALTER TABLE record ADD COLUMN analysis_id INTEGER REFERENCES analysis(id);
CREATE INDEX record_source ON record(source_id);

ALTER TABLE source ADD COLUMN kept INTEGER NOT NULL DEFAULT 1;   -- 0: left where it is, only referenced
ALTER TABLE item ADD COLUMN approx INTEGER NOT NULL DEFAULT 0;   -- amount or date is a rough report

CREATE TABLE folder (
  id INTEGER PRIMARY KEY,
  path TEXT NOT NULL UNIQUE,
  read_photos INTEGER NOT NULL DEFAULT 0,     -- 0: time and place only. 1: also read text
  added_at TEXT NOT NULL,
  last_look TEXT
);
CREATE TABLE location (                       -- every place a file has been seen
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  path TEXT NOT NULL UNIQUE,
  size INTEGER NOT NULL,
  mtime REAL NOT NULL,
  seen_at TEXT NOT NULL
);
CREATE INDEX location_source ON location(source_id);

CREATE TABLE ignored (                        -- unwanted, not untrue. Only the fingerprint is kept
  id INTEGER PRIMARY KEY,
  sha256 TEXT NOT NULL UNIQUE,
  name TEXT NOT NULL,
  at TEXT NOT NULL
);
CREATE TABLE preference (id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, value TEXT NOT NULL);
CREATE TABLE dismissal (id INTEGER PRIMARY KEY, key TEXT NOT NULL UNIQUE, at TEXT NOT NULL);

INSERT INTO analysis (source_id, reader, version, ran_at, status, note)
  SELECT id, '', 1, added_at, status, note FROM source;
UPDATE record SET analysis_id = (SELECT id FROM analysis a WHERE a.source_id = record.source_id);
