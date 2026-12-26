-- An account can be closed on a day, and a box on a page can belong to another account than the rest of the document.
ALTER TABLE account ADD COLUMN closed_on TEXT;                                 -- NULL: open. From this day on it holds nothing and no statements are expected
ALTER TABLE region ADD COLUMN account_id INTEGER REFERENCES account(id);       -- NULL: goes with the part of the document around it
