-- What each account's money is for: everyday, emergency, short, invest or retire. NULL: by the kind of account
ALTER TABLE account ADD COLUMN pile TEXT;
-- Things that may cost money one day: a car, land, a wedding, rent. What the user expects, never a fact, and it touches no item or balance.
CREATE TABLE future (
  id INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,                         -- one of piles.KINDS, or other
  name TEXT NOT NULL,
  likely TEXT NOT NULL,                       -- plan, maybe or no
  amount INTEGER NOT NULL DEFAULT 0,          -- cents, once, in today's money
  monthly INTEGER NOT NULL DEFAULT 0,         -- cents a month from then on, in all, in today's money
  by TEXT,                                    -- the month it comes. NULL: not known
  until TEXT,                                 -- the last month of the monthly cost. NULL: goes on
  data TEXT NOT NULL DEFAULT '{}',            -- what the amounts were worked out from, such as a home's price or a car's miles
  goal_id INTEGER REFERENCES goal(id),        -- what is set aside for it
  created_at TEXT NOT NULL
);
