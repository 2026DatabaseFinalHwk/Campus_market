-- 订单争议与商品举报。先执行 009，加上新订单的到期时间与面交快照。
SET NAMES utf8mb4;
USE campus_market;

-- 每笔订单仅有一次争议，避免反复提交让交易无限期延期。
CREATE TABLE IF NOT EXISTS order_disputes (
    dispute_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    order_id BIGINT UNSIGNED NOT NULL,
    reporter_id BIGINT UNSIGNED NOT NULL,
    reason VARCHAR(500) NOT NULL,
    status ENUM('open','resolved') NOT NULL DEFAULT 'open',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    action ENUM('refund','dismiss') NULL,
    resolution VARCHAR(255) NULL,
    resolved_by BIGINT UNSIGNED NULL,
    resolved_at DATETIME NULL,
    UNIQUE KEY uk_disputes_order (order_id),
    KEY idx_disputes_queue (status, created_at, dispute_id),
    CONSTRAINT fk_disputes_order FOREIGN KEY (order_id) REFERENCES orders(order_id),
    CONSTRAINT fk_disputes_reporter FOREIGN KEY (reporter_id) REFERENCES users(user_id),
    CONSTRAINT fk_disputes_resolver FOREIGN KEY (resolved_by) REFERENCES users(user_id),
    CONSTRAINT chk_disputes_reason CHECK (CHAR_LENGTH(TRIM(reason)) > 0),
    CONSTRAINT chk_disputes_resolution CHECK (
        (status='open' AND action IS NULL AND resolution IS NULL AND resolved_by IS NULL AND resolved_at IS NULL)
        OR (status='resolved' AND action IS NOT NULL AND resolution IS NOT NULL
            AND CHAR_LENGTH(TRIM(resolution)) > 0 AND resolved_by IS NOT NULL AND resolved_at IS NOT NULL)
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='CM011 订单争议和处理结论';

CREATE TABLE IF NOT EXISTS product_reports (
    report_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    product_id BIGINT UNSIGNED NOT NULL,
    reporter_id BIGINT UNSIGNED NOT NULL,
    reason VARCHAR(500) NOT NULL,
    status ENUM('open','resolved') NOT NULL DEFAULT 'open',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    action ENUM('takedown','dismiss') NULL,
    resolution VARCHAR(255) NULL,
    resolved_by BIGINT UNSIGNED NULL,
    resolved_at DATETIME NULL,
    -- 同一人对同一件商品只能有一条待处理举报。结案后可再举报新情况。
    open_product_id BIGINT UNSIGNED GENERATED ALWAYS AS
        (CASE WHEN status='open' THEN product_id ELSE NULL END) STORED,
    UNIQUE KEY uk_reports_open (reporter_id, open_product_id),
    KEY idx_reports_queue (status, created_at, report_id),
    CONSTRAINT fk_reports_product FOREIGN KEY (product_id) REFERENCES products(product_id),
    CONSTRAINT fk_reports_reporter FOREIGN KEY (reporter_id) REFERENCES users(user_id),
    CONSTRAINT fk_reports_resolver FOREIGN KEY (resolved_by) REFERENCES users(user_id),
    CONSTRAINT chk_reports_reason CHECK (CHAR_LENGTH(TRIM(reason)) > 0),
    CONSTRAINT chk_reports_resolution CHECK (
        (status='open' AND action IS NULL AND resolution IS NULL AND resolved_by IS NULL AND resolved_at IS NULL)
        OR (status='resolved' AND action IS NOT NULL AND resolution IS NOT NULL
            AND CHAR_LENGTH(TRIM(resolution)) > 0 AND resolved_by IS NOT NULL AND resolved_at IS NOT NULL)
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='CM011 商品举报和处理结论';

-- 004 的取消过程自行提交事务。利用其订单日志写入点，让争议退款与结案一起成功或回滚。
-- 系统超时借用买家编号满足旧过程的外键要求，实际操作者在订单日志和钱包备注中明确标记。
DELIMITER $$
CREATE TRIGGER IF NOT EXISTS trg_protection_log
BEFORE INSERT ON order_status_logs FOR EACH ROW
BEGIN
    IF NEW.from_status='pending' THEN
        IF NEW.to_status='cancelled' AND @cm_expiry_order=NEW.order_id THEN
            SET NEW.remark='system:expired';
        END IF;
        IF EXISTS(SELECT 1 FROM order_disputes WHERE order_id=NEW.order_id AND status='open') THEN
            IF NEW.to_status='cancelled' AND @cm_refund_order=NEW.order_id
               AND @cm_resolution IS NOT NULL AND EXISTS(
                    SELECT 1 FROM users WHERE user_id=NEW.actor_id AND role='admin'
               ) THEN
                UPDATE order_disputes
                   SET status='resolved', action='refund', resolution=@cm_resolution,
                       resolved_by=NEW.actor_id, resolved_at=CURRENT_TIMESTAMP
                 WHERE order_id=NEW.order_id AND status='open';
            ELSE
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Order dispute pending';
            END IF;
        END IF;
    END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_protection_refund
BEFORE INSERT ON wallet_transactions FOR EACH ROW
BEGIN
    IF NEW.kind='refund' AND @cm_expiry_order IS NOT NULL THEN
        SET NEW.remark='系统超时取消，退回冻结款';
    END IF;
END$$
DELIMITER ;
