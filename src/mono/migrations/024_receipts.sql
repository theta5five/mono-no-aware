-- Which purchases should have a receipt, where the user said so: for one purchase, a shop or a category. The rest goes by the category.
CREATE TABLE receipt_choice (
  id INTEGER PRIMARY KEY,
  about TEXT NOT NULL,                        -- item, shop, category
  key TEXT NOT NULL,                          -- item.id, the shop's key with the way the money went, or the category
  wants INTEGER NOT NULL,                     -- 1: a receipt is expected. 0: none is, or there is none
  created_at TEXT NOT NULL,
  UNIQUE (about, key)
);
-- What the user said about their own situation, where no record can tell: a deductible, the employer's match, children
CREATE TABLE step_answer (
  id INTEGER PRIMARY KEY,
  key TEXT NOT NULL UNIQUE,
  value TEXT NOT NULL,
  created_at TEXT NOT NULL
);
-- Receipts of shops whose layout is known now, and Mint's rows inside investment accounts, are offered for reading again
UPDATE analysis SET stale=1 WHERE id IN (SELECT MAX(n.id) FROM analysis n JOIN source s ON s.id=n.source_id
  WHERE (s.mime='application/pdf' AND (s.text LIKE '%RETURN POLICY DEFINITIONS%' OR s.text LIKE '%REFUND-CUSTOMER COPY%' OR s.text LIKE '%Order%WD%' OR s.text LIKE '%Order%WM%' OR s.text LIKE '%Your order is confirmed%') AND s.kind IN ('receipt','statement','document'))
    OR s.id IN (SELECT source_id FROM trade WHERE means='other' AND section IS NOT NULL AND action<>'') GROUP BY s.id);
