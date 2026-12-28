-- What was earned in a year, as Social Security counts it: typed in or copied from the statement at ssa.gov
CREATE TABLE earning (
  id INTEGER PRIMARY KEY,
  year INTEGER NOT NULL UNIQUE,
  amount INTEGER NOT NULL,                    -- cents. 0: nothing earned
  created_at TEXT NOT NULL
);
