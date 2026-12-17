-- Balances can wait for their account, documents can be marked accurate, categories get a kind.
CREATE TABLE balance_new (
  id INTEGER PRIMARY KEY,
  account_id INTEGER REFERENCES account(id),  -- empty until the user says which account
  as_of TEXT NOT NULL,
  amount INTEGER NOT NULL,
  basis TEXT NOT NULL,
  source_id INTEGER REFERENCES source(id),
  status TEXT NOT NULL DEFAULT 'unconfirmed',
  note TEXT,
  created_at TEXT NOT NULL
);
INSERT INTO balance_new SELECT id, account_id, as_of, amount, basis, source_id, status, note, created_at FROM balance;
DROP TABLE balance;
ALTER TABLE balance_new RENAME TO balance;
CREATE INDEX balance_account ON balance(account_id, as_of);

ALTER TABLE source ADD COLUMN trusted INTEGER NOT NULL DEFAULT 0;

CREATE TABLE category (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE,
  parent TEXT,                                -- the group it belongs to
  kind TEXT NOT NULL,                         -- income expense transfer saving debt
  need TEXT NOT NULL DEFAULT '',              -- fixed: necessary and predictable. variable: necessary, varies. choice: optional
  position INTEGER NOT NULL DEFAULT 1000
);
