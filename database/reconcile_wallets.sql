-- 只读核账。先手动选择目标库，整个查询共用一个 InnoDB 快照。
-- 分别按用户和支付单汇总，防止结算的多条流水把支付额、钱包余额重复累加。
WITH ledger AS (
    SELECT user_id, SUM(available_delta) AS available, SUM(frozen_delta) AS frozen,
           SUM(IF(kind='top_up',available_delta,0)) AS issued, COUNT(*) AS entries
      FROM wallet_transactions GROUP BY user_id
), holds AS (
    SELECT buyer_id, SUM(amount) AS held FROM payments WHERE status='held' GROUP BY buyer_id
), balances AS (
    SELECT u.user_id, w.available_balance, w.frozen_balance, l.issued, l.entries, h.held,
           (w.user_id IS NULL OR w.available_balance<>COALESCE(l.available,0)
            OR w.frozen_balance<>COALESCE(l.frozen,0)
            OR w.frozen_balance<>COALESCE(h.held,0)) AS mismatch
      FROM users u LEFT JOIN wallets w ON w.user_id=u.user_id
      LEFT JOIN ledger l ON l.user_id=u.user_id LEFT JOIN holds h ON h.buyer_id=u.user_id
), totals AS (
    SELECT COUNT(*) AS users_checked, COALESCE(SUM(entries),0) AS entries_checked,
           COALESCE(SUM(issued),0) AS issued, COALESCE(SUM(available_balance),0) AS available,
           COALESCE(SUM(frozen_balance),0) AS frozen, COALESCE(SUM(held),0) AS held,
           COALESCE(SUM(mismatch),0) AS wallet_errors,
           MIN(IF(mismatch,user_id,NULL)) AS first_user_id
      FROM balances
), movements AS (
    -- 同时校验笔数、方向、角色和金额，零元商品也必须有对应的冻结及结算记录。
    SELECT p.payment_id, COUNT(t.transaction_id) AS n,
           COUNT(IF(t.kind='hold' AND t.user_id=p.buyer_id AND t.frozen_delta=p.amount,1,NULL)) AS locked,
           COUNT(IF(t.kind='refund' AND t.user_id=p.buyer_id AND t.available_delta=p.amount,1,NULL)) AS returned,
           COUNT(IF(t.kind='settle_out' AND t.user_id=p.buyer_id AND t.frozen_delta=-p.amount,1,NULL)) AS paid,
           COUNT(IF(t.kind='settle_in' AND t.user_id=p.seller_id AND t.available_delta=p.amount,1,NULL)) AS received
      FROM payments p LEFT JOIN wallet_transactions t ON t.payment_id=p.payment_id
     GROUP BY p.payment_id
), checks AS (
    SELECT o.order_id, p.payment_id,
           (p.payment_id IS NOT NULL AND (
               o.buyer_id<>p.buyer_id OR item.seller_id<>p.seller_id OR o.deal_price<>p.amount
               OR m.locked<>1 OR NOT (
                   (o.status='pending' AND p.status='held' AND m.n=1)
                   OR (o.status='cancelled' AND p.status='refunded' AND m.n=2 AND m.returned=1)
                   OR (o.status='completed' AND p.status='settled' AND m.n=3 AND m.paid=1 AND m.received=1)
               )
           )) AS mismatch
      FROM orders o JOIN products item ON item.product_id=o.product_id
      LEFT JOIN payments p ON p.order_id=o.order_id
      LEFT JOIN movements m ON m.payment_id=p.payment_id
), payment_totals AS (
    SELECT COUNT(payment_id) AS payments_checked, COUNT(*)-COUNT(payment_id) AS unlinked_orders,
           COALESCE(SUM(mismatch),0) AS payment_errors,
           MIN(IF(mismatch,order_id,NULL)) AS first_order_id,
           MIN(IF(payment_id IS NULL,order_id,NULL)) AS first_unlinked_id
      FROM checks
)
SELECT NOW() AS checked_at, totals.*, payment_totals.*,
       issued-available-frozen AS difference
  FROM totals CROSS JOIN payment_totals;
