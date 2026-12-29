-- Reminders the user put off. until NULL: don't say it again
CREATE TABLE snooze (
  id INTEGER PRIMARY KEY,
  key TEXT NOT NULL UNIQUE,
  until TEXT
);
-- A name for an item that means the same everywhere, given when it is first shared. The number of an item only means something here.
CREATE TABLE shared_item (
  item_id INTEGER PRIMARY KEY REFERENCES item(id) ON DELETE CASCADE,
  uid TEXT NOT NULL UNIQUE,
  first_at TEXT NOT NULL
);
