-- The least that always goes in, and the savings rate until that is enough. From these follows what to put in each month.
ALTER TABLE retirement ADD COLUMN span INTEGER NOT NULL DEFAULT 12;         -- months that "what you put in now" is the average of
ALTER TABLE retirement ADD COLUMN rate REAL NOT NULL DEFAULT 25;            -- percent of income to save until the least is enough
ALTER TABLE retirement ADD COLUMN least TEXT NOT NULL DEFAULT 'ira|match';  -- parts of the least, separated by '|': ira, match, own, rest, hsa, family
ALTER TABLE retirement ADD COLUMN extra INTEGER NOT NULL DEFAULT 0;         -- cents a month in the least beside those
ALTER TABLE retirement ADD COLUMN match_pct REAL;                           -- percent of pay the employer adds. NULL: 3 with a SIMPLE IRA, or the answer under Saving steps
ALTER TABLE retirement ADD COLUMN work_plan TEXT;                           -- simple, small, 401k or none. NULL: what the statements show
ALTER TABLE retirement ADD COLUMN ease_age REAL;                            -- age from which only the least goes in. NULL: the one that `rate` leads to, worked out anew each day
