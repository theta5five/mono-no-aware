CREATE TABLE rule (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  position INTEGER NOT NULL,                  -- the first rule that matches wins
  conditions TEXT NOT NULL,                   -- {"op": "all", "of": [...]}; see rules.py
  expected TEXT NOT NULL DEFAULT '{"mode": "any"}',
  category TEXT NOT NULL,
  asset_id INTEGER REFERENCES asset(id),
  decides INTEGER NOT NULL DEFAULT 0,         -- 0: suggests the category. 1: counts as chosen
  created_at TEXT NOT NULL
);
CREATE TABLE rule_member (                    -- what the user said about a match. Matches themselves aren't stored
  id INTEGER PRIMARY KEY,
  rule_id INTEGER NOT NULL REFERENCES rule(id),
  item_id INTEGER NOT NULL REFERENCES item(id),
  belongs INTEGER NOT NULL,
  UNIQUE (rule_id, item_id)
);
