-- Folders whose photos are only looked at for time and position. The files stay where they are and are not listed as documents.
CREATE TABLE shot_folder (
  id INTEGER PRIMARY KEY,
  path TEXT NOT NULL UNIQUE,
  added_at TEXT NOT NULL,
  read_at TEXT                                -- NULL: not looked through to the end yet
);
CREATE TABLE shot_dir (                       -- a folder inside it, so one that didn't change is skipped next time
  id INTEGER PRIMARY KEY,
  folder_id INTEGER NOT NULL REFERENCES shot_folder(id) ON DELETE CASCADE,
  path TEXT NOT NULL UNIQUE,
  mtime REAL NOT NULL,
  upto TEXT,                                  -- the last file read when time ran out. NULL: all of them
  files INTEGER NOT NULL DEFAULT 0,
  placed INTEGER NOT NULL DEFAULT 0,          -- with a position in them, copies included
  broken INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE shot (                           -- what a photo says about itself. Whether that is true is worked out, never stored
  id INTEGER PRIMARY KEY,
  folder_id INTEGER NOT NULL REFERENCES shot_folder(id) ON DELETE CASCADE,
  path TEXT NOT NULL,
  taken TEXT NOT NULL DEFAULT '',             -- by the camera's own clock
  ts INTEGER,                                 -- seconds since 1970, UTC
  fuzz INTEGER,                               -- by how many seconds that may be off, going by how the time zone was found
  late INTEGER,                               -- seconds between the camera's clock and that of the position
  lat REAL NOT NULL,
  lon REAL NOT NULL,
  acc INTEGER,                                -- metres, when the photo says so
  camera TEXT NOT NULL DEFAULT '',
  software TEXT NOT NULL DEFAULT '',
  said INTEGER,                               -- 1: the user was there, 0: was not
  UNIQUE (camera, taken, lat, lon)            -- copies in several folders count once
);
CREATE INDEX shot_ts ON shot(ts);
CREATE TABLE camera (                         -- only those the user said something about
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  mine INTEGER NOT NULL
);
-- Where a purchase was made, when the user says so. how: there, online, auto (paid by itself)
CREATE TABLE item_place (
  id INTEGER PRIMARY KEY,
  item_id INTEGER NOT NULL UNIQUE REFERENCES item(id) ON DELETE CASCADE,
  how TEXT NOT NULL,
  lat REAL,
  lon REAL,
  name TEXT NOT NULL DEFAULT ''
);
CREATE TABLE shop_place (                     -- the same for every payment to one shop
  id INTEGER PRIMARY KEY,
  shop TEXT NOT NULL UNIQUE,
  how TEXT NOT NULL,
  lat REAL,
  lon REAL,
  name TEXT NOT NULL DEFAULT ''
);
