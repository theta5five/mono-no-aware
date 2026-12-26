-- Where time goes: what a phone reported, the places and activities the user named, usual hours, and what was said about a day.
-- Visits, trips, hours worked and pay owed are worked out from these each time and never stored.
CREATE TABLE phone (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  key_hash TEXT NOT NULL UNIQUE,              -- the key itself is shown once and not kept
  counts INTEGER NOT NULL DEFAULT 1,          -- 0: kept, but not used for visits
  created_at TEXT NOT NULL,
  last_at TEXT,
  battery INTEGER,
  problem TEXT
);
CREATE TABLE fix (                            -- one reported position. Never changed
  id INTEGER PRIMARY KEY,
  phone_id INTEGER NOT NULL REFERENCES phone(id) ON DELETE CASCADE,
  tst INTEGER NOT NULL,                       -- seconds since 1970, UTC
  lat REAL NOT NULL,
  lon REAL NOT NULL,
  acc INTEGER,
  motion TEXT,
  UNIQUE (phone_id, tst)
);
CREATE INDEX fix_tst ON fix(tst);
CREATE TABLE activity (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  kind TEXT NOT NULL,                         -- work, self, hobby, home, sleep, other
  holidays TEXT NOT NULL DEFAULT '',          -- which holidays are off, by key, separated by commas
  holiday_paid INTEGER NOT NULL DEFAULT 0,
  position INTEGER NOT NULL DEFAULT 0,        -- also decides its colour
  created_at TEXT NOT NULL
);
CREATE TABLE spot (                           -- a place with a name
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  lat REAL NOT NULL,
  lon REAL NOT NULL,
  radius INTEGER NOT NULL DEFAULT 150,        -- metres
  activity_id INTEGER REFERENCES activity(id),
  origin TEXT NOT NULL DEFAULT 'user'         -- user, or owntracks for a region set on the phone
);
CREATE TABLE usual (                          -- usual hours. Several can hold at once
  id INTEGER PRIMARY KEY,
  activity_id INTEGER NOT NULL REFERENCES activity(id),
  weekdays TEXT NOT NULL,                     -- 0 is Monday: '0,1,2,3,4'
  start TEXT NOT NULL,                        -- '08:00'
  stop TEXT NOT NULL,                         -- before start: the next morning
  unpaid INTEGER NOT NULL DEFAULT 0,          -- minutes of break that aren't paid
  first TEXT NOT NULL,
  until TEXT
);
CREATE TABLE day_off (
  id INTEGER PRIMARY KEY,
  activity_id INTEGER NOT NULL REFERENCES activity(id),
  day TEXT NOT NULL,
  name TEXT NOT NULL,
  minutes INTEGER NOT NULL DEFAULT 0,         -- paid minutes
  UNIQUE (activity_id, day)
);
CREATE TABLE stretch (                        -- hours the user said
  id INTEGER PRIMARY KEY,
  activity_id INTEGER NOT NULL REFERENCES activity(id),
  day TEXT NOT NULL,
  start TEXT,                                 -- NULL: some time that day
  minutes INTEGER NOT NULL,
  whole INTEGER NOT NULL DEFAULT 0,           -- 1: this is the day's total. 0: comes on top
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX stretch_day ON stretch(day);
CREATE TABLE pay_plan (                       -- how an activity's hours become money
  id INTEGER PRIMARY KEY,
  activity_id INTEGER NOT NULL UNIQUE REFERENCES activity(id),
  regular_id INTEGER REFERENCES regular(id) ON DELETE SET NULL,   -- the rule that finds the paychecks. NULL: owed until linked income pays it
  rate INTEGER,                               -- cents an hour before tax. NULL: learned from past paychecks
  keep INTEGER,                               -- what is left after tax and deductions, in tenths of a percent. NULL: learned
  overtime INTEGER,                           -- hours a week after which time and a half counts
  cutoffs TEXT NOT NULL DEFAULT '10,25',      -- last day of work each paycheck covers, in the order of the rule's days
  lag INTEGER NOT NULL DEFAULT 5              -- weekly pay: days between the last day covered and payday
);
CREATE TABLE item_activity (                  -- money the user tied to an activity
  id INTEGER PRIMARY KEY,
  item_id INTEGER NOT NULL UNIQUE REFERENCES item(id) ON DELETE CASCADE,
  activity_id INTEGER NOT NULL REFERENCES activity(id)
);
