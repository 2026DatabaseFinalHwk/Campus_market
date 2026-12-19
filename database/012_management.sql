-- 演示库和项目库分别在自己的连接中运行。管理员操作只追加，保留原因及对象。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

CREATE TABLE IF NOT EXISTS admin_actions (
    action_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    admin_id BIGINT UNSIGNED NOT NULL,
    action ENUM('suspend','resume','takedown','release','cancel_order') NOT NULL,
    target_user_id BIGINT UNSIGNED NULL,
    product_id BIGINT UNSIGNED NULL,
    order_id BIGINT UNSIGNED NULL,
    reason VARCHAR(255) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_actions_admin (admin_id, action_id),
    KEY idx_actions_user (target_user_id, action_id),
    KEY idx_actions_product (product_id, action_id),
    KEY idx_actions_order (order_id, action_id),
    CONSTRAINT fk_actions_admin FOREIGN KEY (admin_id) REFERENCES users(user_id),
    CONSTRAINT fk_actions_user FOREIGN KEY (target_user_id) REFERENCES users(user_id),
    CONSTRAINT fk_actions_product FOREIGN KEY (product_id) REFERENCES products(product_id),
    CONSTRAINT fk_actions_order FOREIGN KEY (order_id) REFERENCES orders(order_id),
    CONSTRAINT chk_actions_reason CHECK (CHAR_LENGTH(TRIM(reason)) > 0),
    CONSTRAINT chk_actions_target CHECK (
        (action IN ('suspend','resume') AND target_user_id IS NOT NULL
            AND product_id IS NULL AND order_id IS NULL AND target_user_id <> admin_id)
        OR (action IN ('takedown','release') AND product_id IS NOT NULL
            AND target_user_id IS NULL AND order_id IS NULL)
        OR (action='cancel_order' AND order_id IS NOT NULL
            AND target_user_id IS NULL AND product_id IS NULL)
    )
) ENGINE=InnoDB DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci
  COMMENT='CM012 管理员操作记录';

-- 取消过程在内部提交事务。读取后端在同一连接中设置的处理原因，
-- 让管理员退款记录与退款同时提交，重复请求没有新日志也不会重复写入。
DELIMITER $$
CREATE TRIGGER IF NOT EXISTS trg_admin_cancel_audit
AFTER INSERT ON order_status_logs FOR EACH ROW
BEGIN
    DECLARE v_reason VARCHAR(255);
    IF NEW.from_status='pending' AND NEW.to_status='cancelled' THEN
        SET v_reason = CASE WHEN @cm_refund_order=NEW.order_id THEN @cm_resolution
                            ELSE @cm_admin_cancel_reason END;
        IF v_reason IS NOT NULL AND EXISTS (
            SELECT 1 FROM users WHERE user_id=NEW.actor_id AND role='admin'
        ) THEN
            INSERT INTO admin_actions (admin_id, action, order_id, reason)
            VALUES (NEW.actor_id, 'cancel_order', NEW.order_id, v_reason);
        END IF;
    END IF;
END$$
DELIMITER ;
