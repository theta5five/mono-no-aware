-- Card statements read before now lost the day a purchase was posted, so one made before the period it is printed in
-- was counted on the statement before. Documents offers to read them again.
UPDATE analysis SET stale=1 WHERE id IN (SELECT MAX(n.id) FROM analysis n JOIN source s ON s.id=n.source_id JOIN account a ON a.id=s.account_id
  WHERE s.kind='statement' AND a.type='credit' AND (s.text LIKE '%capitalone.com%' OR s.text LIKE '%wellsfargo.com%' OR s.text LIKE '%citicards.com%' OR s.text LIKE '%citi.com%') GROUP BY s.id);
