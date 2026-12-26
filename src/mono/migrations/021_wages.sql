-- Pay is judged by the rate of its time: the steps are found in the deposits each time and never stored.
ALTER TABLE regular ADD COLUMN learns INTEGER NOT NULL DEFAULT 0;   -- 1: what a paycheck should have been goes by its workdays and the pay of its time

-- What a car costs: categories that belong to it without saying so on each item, its loans, and every time it was filled up.
ALTER TABLE asset ADD COLUMN takes TEXT NOT NULL DEFAULT '';        -- categories, separated by '|'
ALTER TABLE asset ADD COLUMN since TEXT;                            -- from this day on. NULL: always
ALTER TABLE account ADD COLUMN asset_id INTEGER REFERENCES asset(id);   -- the car or house a loan is for
ALTER TABLE account ADD COLUMN earlier TEXT NOT NULL DEFAULT '';        -- words in payments to this loan from before its first statement here
CREATE TABLE fill (
  id INTEGER PRIMARY KEY,
  asset_id INTEGER NOT NULL REFERENCES asset(id),
  at TEXT NOT NULL,
  gallons REAL NOT NULL,
  amount INTEGER,                             -- cents, what it cost
  whole INTEGER NOT NULL DEFAULT 1,           -- 1: filled to the top, so the distance since the last full one tells the use
  odometer_km REAL,
  item_id INTEGER REFERENCES item(id),        -- the payment, when the user chose one
  source_id INTEGER REFERENCES source(id),    -- the receipt or photo
  created_at TEXT NOT NULL
);

-- Something money is spent on across categories, such as brewing. A category says what kind of spending it is; this says what it was for.
CREATE TABLE project (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE COLLATE NOCASE,
  words TEXT NOT NULL DEFAULT '',             -- names that are proposed, separated by commas
  unit TEXT NOT NULL DEFAULT 'bottle',        -- what a batch is counted in
  created_at TEXT NOT NULL
);
CREATE TABLE project_item (
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES project(id),
  item_id INTEGER NOT NULL REFERENCES item(id) ON DELETE CASCADE,
  line_id INTEGER REFERENCES line(id) ON DELETE CASCADE,      -- one line of its receipt. NULL: all of it
  part TEXT NOT NULL,                         -- equipment, ingredients, packaging, other
  UNIQUE (item_id, line_id)
);
CREATE TABLE batch (
  id INTEGER PRIMARY KEY,
  project_id INTEGER NOT NULL REFERENCES project(id),
  name TEXT NOT NULL,
  made_on TEXT NOT NULL,
  ready_on TEXT,
  units INTEGER,                              -- how many came out
  litres REAL,
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE TABLE batch_use (                      -- how much of a purchase went into a batch
  id INTEGER PRIMARY KEY,
  batch_id INTEGER NOT NULL REFERENCES batch(id),
  project_item_id INTEGER NOT NULL REFERENCES project_item(id) ON DELETE CASCADE,
  amount INTEGER NOT NULL,                    -- cents
  UNIQUE (batch_id, project_item_id)
);

-- Sales tax by place and day, for payments without a receipt. From the CDTFA's tables of city and county rates, read 2026-12-26: those of April 2019, April 2021, 2023, October 2024 and later.
CREATE TABLE tax_rate (
  id INTEGER PRIMARY KEY,
  place TEXT NOT NULL COLLATE NOCASE,
  since TEXT NOT NULL,
  rate REAL NOT NULL,                         -- percent
  UNIQUE (place, since)
);
INSERT INTO tax_rate (place, since, rate) VALUES
  ('San Diego','2019-04-01',7.75), ('Escondido','2019-04-01',7.75), ('Escondido','2025-04-01',8.75), ('San Marcos','2019-04-01',7.75), ('San Marcos','2025-04-01',8.75),
  ('Vista','2019-04-01',8.25), ('Oceanside','2019-04-01',8.25), ('Carlsbad','2019-04-01',7.75), ('Encinitas','2019-04-01',7.75), ('Solana Beach','2019-04-01',7.75), ('Solana Beach','2023-04-01',8.75),
  ('Del Mar','2019-04-01',8.75), ('Poway','2019-04-01',7.75), ('Chula Vista','2019-04-01',8.75), ('National City','2019-04-01',8.75), ('La Mesa','2019-04-01',8.5), ('El Cajon','2019-04-01',8.25), ('Santee','2019-04-01',7.75),
  ('Coronado','2019-04-01',7.75), ('Imperial Beach','2019-04-01',7.75), ('Imperial Beach','2021-04-01',8.75), ('Lemon Grove','2019-04-01',7.75), ('Lemon Grove','2025-07-01',8.75);

-- Consumer prices in the United States (CPI-U, all items, not adjusted for the season), from the BLS. Years are averages, months are months.
CREATE TABLE price_index (id INTEGER PRIMARY KEY, period TEXT NOT NULL UNIQUE, value REAL NOT NULL);
INSERT INTO price_index (period, value) VALUES
  ('2015',237.017), ('2016',240.007), ('2017',245.120), ('2018',251.107), ('2019',255.657), ('2020',258.811), ('2021',270.970), ('2022',292.655), ('2023',304.702), ('2024',313.689), ('2025',321.943),
  ('2024-01',308.417), ('2024-02',310.326), ('2024-03',312.332), ('2024-04',313.548), ('2024-05',314.069), ('2024-06',314.175), ('2024-07',314.540), ('2024-08',314.796), ('2024-09',315.301), ('2024-10',315.664), ('2024-11',315.493), ('2024-12',315.605),
  ('2025-01',317.671), ('2025-02',319.082), ('2025-03',319.799), ('2025-04',320.795), ('2025-05',321.465), ('2025-06',322.561), ('2025-07',323.048), ('2025-08',323.976), ('2025-09',324.800), ('2025-11',324.122), ('2025-12',324.054),
  ('2026-01',325.252), ('2026-02',326.785), ('2026-03',330.213), ('2026-04',333.020), ('2026-05',335.123), ('2026-06',333.952), ('2026-07',333.918), ('2026-08',334.980), ('2026-09',336.940), ('2026-10',337.511), ('2026-11',336.040);

-- What retirement should have, and what is assumed on the way. What to save follows from it, from income, and from what the accounts are worth.
CREATE TABLE retirement (
  id INTEGER PRIMARY KEY,
  model TEXT NOT NULL,                        -- moneyguy, fidelity or own: where the assumptions came from
  born TEXT NOT NULL,                         -- year and month
  age REAL NOT NULL,                          -- at which work ends
  goal INTEGER,                               -- cents, in the money of set_on. NULL: worked out from income
  income INTEGER,                             -- cents a year before tax. NULL: what came in over the last 12 months
  replace_pct REAL NOT NULL,                  -- percent of the last income that the savings have to bring in each year
  takeout REAL NOT NULL,                      -- percent of the savings used in the first year
  other INTEGER NOT NULL DEFAULT 0,           -- cents a month from elsewhere, such as Social Security, in the money of set_on
  growth REAL,                                -- percent a year before inflation. NULL: by age, 10 at 20 and 0.1 less for each year after
  inflation REAL NOT NULL,                    -- percent a year
  raises REAL NOT NULL,                       -- percent a year that income grows
  unseen INTEGER NOT NULL DEFAULT 0,          -- cents a month saved before pay reaches the bank, the employer's part included
  accounts TEXT NOT NULL DEFAULT '',          -- ids separated by '|'. Empty: every investment account
  set_on TEXT NOT NULL,
  created_at TEXT NOT NULL
);
