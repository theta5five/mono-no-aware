-- What an investment account held on a day, as a statement or export says. Quantities and prices are exact decimal text.
CREATE TABLE holding (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  section TEXT,                               -- the part of the document, when it covers several accounts
  as_of TEXT NOT NULL,
  symbol TEXT NOT NULL,                       -- 'CASH' for cash and sweep funds
  name TEXT NOT NULL,
  kind TEXT,                                  -- as the document groups them: Equities, Mutual Funds
  quantity TEXT, price TEXT,
  value INTEGER NOT NULL,                     -- cents
  cost INTEGER,                               -- cents, NULL when not stated
  line INTEGER
);
CREATE INDEX holding_source ON holding(source_id);
CREATE TABLE trade (                          -- one thing that happened inside an investment account. Never an item: it isn't spending or income
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES source(id),
  section TEXT,
  day TEXT NOT NULL,
  action TEXT NOT NULL,                       -- in the document's own words
  means TEXT NOT NULL,                        -- buy sell income deposit withdrawal fee moved other
  symbol TEXT, name TEXT NOT NULL DEFAULT '',
  quantity TEXT, price TEXT,
  fee INTEGER,
  amount INTEGER,                             -- cents, negative leaves the cash. For 'moved': what the securities were worth
  line INTEGER
);
CREATE INDEX trade_source ON trade(source_id);
CREATE TABLE tracker_name (                   -- what another tool's category means here
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  category TEXT,                              -- NULL: not decided
  own INTEGER NOT NULL DEFAULT 0              -- 1: the user made this name up over there, so it says more than a guess
);
CREATE TABLE coin_choice (                    -- what one coin move was, where its type alone doesn't say
  id INTEGER PRIMARY KEY,
  ref TEXT NOT NULL UNIQUE,                   -- coin_move.ref
  means TEXT NOT NULL
);
