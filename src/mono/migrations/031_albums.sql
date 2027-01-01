-- Albums of a photo program (Immich) that are looked through for receipts, pumps and odometers. The photos stay there until one is taken in.
CREATE TABLE album (
  id INTEGER PRIMARY KEY,
  ref TEXT NOT NULL UNIQUE,                   -- its id in Immich
  name TEXT NOT NULL,
  asset_id INTEGER REFERENCES asset(id) ON DELETE SET NULL,      -- the car it is meant for. A hint: every photo is still checked
  category TEXT NOT NULL DEFAULT '',          -- proposed for payments whose receipt is in it. A hint too
  added_at TEXT NOT NULL,
  read_at TEXT                                -- NULL: not looked through to the end yet
);
CREATE TABLE snap (                           -- a photo in one of them, and what it says. What that means is worked out, never stored
  id INTEGER PRIMARY KEY,
  ref TEXT NOT NULL UNIQUE,                   -- its id in Immich
  name TEXT NOT NULL,
  taken TEXT NOT NULL DEFAULT '',             -- by the clock where it was taken
  ts INTEGER,                                 -- seconds since 1970, UTC
  lat REAL,
  lon REAL,
  text TEXT,                                  -- NULL: its text wasn't asked for yet
  reader TEXT NOT NULL DEFAULT '',            -- who read the text: immich or own
  said TEXT NOT NULL DEFAULT '',              -- no: the user doesn't want it here
  source_id INTEGER REFERENCES source(id) ON DELETE SET NULL      -- the document it became
);
CREATE TABLE album_snap (
  album_id INTEGER NOT NULL REFERENCES album(id) ON DELETE CASCADE,
  snap_id INTEGER NOT NULL REFERENCES snap(id) ON DELETE CASCADE,
  PRIMARY KEY (album_id, snap_id)
);
ALTER TABLE fill ADD COLUMN dash_id INTEGER REFERENCES source(id);      -- the photo its odometer was read from
