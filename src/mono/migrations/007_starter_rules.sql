-- The suggestions that used to be hidden in the code become ordinary rules, tried after the user's own.
ALTER TABLE rule ADD COLUMN starter INTEGER NOT NULL DEFAULT 0;
