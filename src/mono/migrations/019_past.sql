-- Visits and trips other trackers recorded: Life Cycle, Arc and Moves. Read from their exports, which stay where they are.
CREATE TABLE history (
  id INTEGER PRIMARY KEY,
  app TEXT NOT NULL UNIQUE,                   -- lifecycle, arc, moves
  counts INTEGER NOT NULL DEFAULT 1,          -- 0: kept, but not used
  read_from TEXT NOT NULL,
  read_at TEXT NOT NULL
);
CREATE TABLE past (                           -- never two at once within one app
  id INTEGER PRIMARY KEY,
  history_id INTEGER NOT NULL REFERENCES history(id) ON DELETE CASCADE,
  type TEXT NOT NULL,                         -- stay or trip
  start INTEGER NOT NULL,                     -- seconds since 1970, UTC
  stop INTEGER NOT NULL,
  since INTEGER NOT NULL,                     -- when it began, before something shorter inside it cut it up
  label TEXT,                                 -- what the app called it
  place TEXT,
  lat REAL,
  lon REAL,
  mode TEXT,
  metres INTEGER,
  path TEXT,
  zone INTEGER                                -- minutes from UTC there and then, when the app says so
);
CREATE INDEX past_time ON past(history_id, stop);
CREATE TABLE past_name (                      -- which activity a name in one of these apps stands for
  id INTEGER PRIMARY KEY,
  app TEXT NOT NULL,
  label TEXT NOT NULL,
  place TEXT NOT NULL DEFAULT '',             -- only there, such as one of several workplaces. Empty: anywhere else
  activity_id INTEGER NOT NULL REFERENCES activity(id),
  UNIQUE (app, label, place)
);
