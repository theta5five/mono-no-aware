-- A deposit can be told which payday it was for. Its own date stays what the bank says.
ALTER TABLE regular_answer ADD COLUMN due TEXT;            -- the payday the user chose. NULL: worked out

-- Paying a loan is a payment, not only money moved. 'Debt payments' goes by the loan's name: Car loan, Mortgage and so on.
UPDATE transfer_rule SET position=position+1 WHERE position>1;
INSERT INTO transfer_rule (name, from_type, to_type, days, words, category, enabled, position) VALUES ('Paying my loan', NULL, 'loan', 5, '', 'Debt payments', 1, 2);
