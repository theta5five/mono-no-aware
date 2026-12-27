-- An account that went on somewhere else, such as a loan refinanced at another bank: the one that took its place.
ALTER TABLE account ADD COLUMN moved_to INTEGER REFERENCES account(id);
-- Accounts that belong together, such as a ladder of certificates. NULL: by their names; empty: on its own.
ALTER TABLE account ADD COLUMN family TEXT;
