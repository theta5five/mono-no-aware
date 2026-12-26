-- Transfers between the user's own accounts are found by rules the user can see and change.
CREATE TABLE transfer_rule (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  from_type TEXT, to_type TEXT,               -- kind of account; NULL: any
  days INTEGER NOT NULL DEFAULT 5,            -- how far apart the two sides may be
  words TEXT NOT NULL DEFAULT '',             -- one of these has to be in either name, separated by commas. Empty: none needed
  category TEXT NOT NULL DEFAULT 'Between my accounts',
  decides INTEGER NOT NULL DEFAULT 0,         -- 0: the user is asked. 1: settled without asking
  enabled INTEGER NOT NULL DEFAULT 1,
  position INTEGER NOT NULL
);
INSERT INTO transfer_rule (id, name, from_type, to_type, days, words, category, enabled, position) VALUES
  (1, 'Paying my credit card', NULL, 'credit', 5, '', 'Credit card payment', 1, 1),
  (2, 'Between my accounts', NULL, NULL, 5, 'transfer, xfer, autopay, auto pay, thank you, epayment, e-payment, card payment, payment received, crd pmt', 'Between my accounts', 1, 2),
  (3, 'Same amount, though nothing says transfer', NULL, NULL, 2, '', 'Between my accounts', 0, 3);
ALTER TABLE question ADD COLUMN rule_id INTEGER;     -- the transfer rule that found it. status can also be 'gone': no rule finds it any more
UPDATE question SET rule_id=2 WHERE kind='transfer';

-- How soon money moved into a category could be used again. NULL: it isn't put aside.
ALTER TABLE category ADD COLUMN access TEXT;
UPDATE category SET access='days' WHERE name IN ('Saving and investing', 'Emergency fund', 'Savings goal');
UPDATE category SET access='invested' WHERE name IN ('Brokerage contribution', 'Extra investing on dips', 'Crypto bought and sold');
UPDATE category SET access='locked' WHERE name IN ('Retirement contribution', 'HSA contribution', 'College savings');
INSERT INTO category (name, parent, kind, need, position, access)
  SELECT 'Short-term savings', name, kind, need, position, 'days' FROM category WHERE name='Saving and investing' AND parent IS NULL AND NOT EXISTS (SELECT 1 FROM category WHERE name='Short-term savings');
