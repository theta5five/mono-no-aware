-- Items set aside as possible duplicates before their accounts were known. Two accounts can't share one transaction.
UPDATE question SET status='no' WHERE status='open' AND kind='duplicate' AND EXISTS (
  SELECT 1 FROM item a, item b WHERE a.id=question.a_id AND b.id=question.b_id AND b.held_for=a.id AND a.account_id<>b.account_id);
UPDATE item SET held_for=NULL WHERE held_for IS NOT NULL AND account_id<>(SELECT a.account_id FROM item a WHERE a.id=item.held_for);
