-- 面交后款项仍冻结。保留原钱包过程，在同一事务内处理管理员裁决与商品状态。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

DELIMITER $$
DROP PROCEDURE IF EXISTS _cm_015_fields$$
CREATE PROCEDURE _cm_015_fields()
BEGIN
    IF DATABASE()<>'campus_market' OR NOT EXISTS (
        SELECT 1 FROM information_schema.triggers
         WHERE trigger_schema=DATABASE() AND trigger_name='trg_protection_log'
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Apply previous marketplace migrations first';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE()
                   AND table_name='orders' AND column_name='delivered_at') THEN
        ALTER TABLE orders ADD COLUMN delivered_at DATETIME NULL COMMENT 'CM015 卖家申报交付时间';
    END IF;

    -- 交付前被驳回的争议应保留，也不能妨碍交付后超时转入人工处理。
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns WHERE table_schema=DATABASE()
                   AND table_name='order_disputes' AND column_name='post_delivery') THEN
        ALTER TABLE order_disputes
            ADD COLUMN post_delivery TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'CM015 交付后争议',
            ADD COLUMN system_opened TINYINT(1) NOT NULL DEFAULT 0 COMMENT 'CM015 超时转人工',
            ADD COLUMN buyer_statement VARCHAR(500) NULL COMMENT 'CM015 买家补充说明',
            ADD COLUMN seller_statement VARCHAR(500) NULL COMMENT 'CM015 卖家补充说明',
            MODIFY COLUMN action ENUM('refund','dismiss','settle') NULL,
            ADD UNIQUE KEY uk_disputes_phase (order_id,post_delivery),
            ADD CONSTRAINT chk_disputes_phase CHECK (
                post_delivery IN (0,1) AND system_opened IN (0,1) AND system_opened<=post_delivery
                AND (action IS NULL OR action='refund' OR (action='dismiss' AND post_delivery=0)
                        OR (action='settle' AND post_delivery=1))
            );
    END IF;
    IF EXISTS (SELECT 1 FROM information_schema.statistics WHERE table_schema=DATABASE()
               AND table_name='order_disputes' AND index_name='uk_disputes_order') THEN
        ALTER TABLE order_disputes DROP INDEX uk_disputes_order;
    END IF;
END$$
CALL _cm_015_fields()$$
DROP PROCEDURE IF EXISTS _cm_015_fields$$

-- 卖家申报不可撤销。直接调用原取消过程也不得在交付后退回买家。
CREATE TRIGGER IF NOT EXISTS trg_fulfillment_order
BEFORE UPDATE ON orders FOR EACH ROW
BEGIN
    IF NOT (OLD.delivered_at <=> NEW.delivered_at) THEN
        IF OLD.delivered_at IS NOT NULL OR OLD.status<>'pending' OR NEW.status<>'pending'
           OR OLD.expires_at<=CURRENT_TIMESTAMP OR EXISTS (
               SELECT 1 FROM order_disputes WHERE order_id=OLD.order_id AND status='open'
           ) THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Delivery cannot be changed';
        END IF;
        SET NEW.delivered_at=CURRENT_TIMESTAMP;
        SET NEW.expires_at=CURRENT_TIMESTAMP + INTERVAL 48 HOUR;
    END IF;
    IF OLD.status='pending' AND OLD.delivered_at IS NOT NULL AND NEW.status='cancelled'
       AND (NOT (@cm_refund_order <=> OLD.order_id) OR NOT EXISTS (
           SELECT 1 FROM order_disputes WHERE order_id=OLD.order_id AND status='open' AND post_delivery=1
       )) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Delivered orders require an administrator refund decision';
    END IF;
END$$

-- 004 先将订单标为 cancelled，再释放商品。已交付退款后需卖家核实实物并自行重新上架。
CREATE TRIGGER IF NOT EXISTS trg_fulfillment_refund
BEFORE UPDATE ON products FOR EACH ROW
BEGIN
    IF OLD.status='reserved' AND NEW.status='on_sale' AND @cm_refund_order IS NOT NULL
       AND EXISTS (SELECT 1 FROM orders WHERE order_id=@cm_refund_order AND product_id=OLD.product_id
                   AND delivered_at IS NOT NULL AND status='cancelled') THEN
        SET NEW.status='offline';
    END IF;
END$$

-- 管理员裁决复用 004 的结算锁顺序与余额检查。流水与日志均归属真实处理人。
CREATE TRIGGER IF NOT EXISTS trg_fulfillment_ledger
BEFORE INSERT ON wallet_transactions FOR EACH ROW
BEGIN
    IF NEW.kind IN ('settle_in','settle_out') AND @cm_settle_order IS NOT NULL
       AND EXISTS (SELECT 1 FROM payments WHERE payment_id=NEW.payment_id AND order_id=@cm_settle_order) THEN
        SET NEW.actor_id=@cm_settle_admin, NEW.remark='管理员裁决结算';
    END IF;
END$$

-- 先验证身份与交付阶段，再原子结案。后续 011 的保护触发器仍会阻止未裁决的收货。
CREATE TRIGGER IF NOT EXISTS trg_fulfillment_settle
BEFORE INSERT ON order_status_logs FOR EACH ROW PRECEDES trg_protection_log
BEGIN
    IF NEW.from_status='pending' AND NEW.to_status='completed' AND @cm_settle_order=NEW.order_id THEN
        IF @cm_resolution IS NULL OR NOT EXISTS (
            SELECT 1 FROM payments p JOIN users u ON u.user_id=@cm_settle_admin
             WHERE p.order_id=NEW.order_id AND p.status='settled' AND u.role='admin'
               AND u.is_suspended=0 AND u.user_id NOT IN (p.buyer_id,p.seller_id)
        ) THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Invalid settlement decision';
        END IF;
        UPDATE order_disputes
           SET status='resolved', action='settle', resolution=@cm_resolution,
               resolved_by=@cm_settle_admin, resolved_at=CURRENT_TIMESTAMP
         WHERE order_id=NEW.order_id AND status='open' AND post_delivery=1;
        IF ROW_COUNT()<>1 THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='A delivery dispute is required';
        END IF;
        SET NEW.actor_id=@cm_settle_admin, NEW.remark='管理员裁决结算';
    END IF;
END$$
DELIMITER ;
