-- 先执行至 016。通知与原业务事务一起提交或回滚，重放迁移不会重置已读状态。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;
SELECT o.delivered_at, d.system_opened, d.buyer_statement, d.seller_statement
  FROM orders o, order_disputes d LIMIT 0;

-- 保留原枚举顺序，既有 active_slot 表达式会自动释放买家撤回的报价。
ALTER TABLE product_offers MODIFY COLUMN status
    ENUM('pending','accepted','rejected','expired','used','withdrawn') NOT NULL DEFAULT 'pending';

CREATE TABLE IF NOT EXISTS notifications (
    notification_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT PRIMARY KEY,
    user_id BIGINT UNSIGNED NOT NULL,
    event_type ENUM('sale','delivered','completed','cancelled','top_up','report',
                    'takedown','release','dispute','resumed','expires','confirm_due') NOT NULL,
    -- 同一业务事件的来源编号，分别对应订单、资金流水、举报、管理操作或争议。
    source_id BIGINT UNSIGNED NOT NULL,
    order_id BIGINT UNSIGNED NULL,
    product_id BIGINT UNSIGNED NULL,
    content VARCHAR(255) NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    read_at DATETIME(6) NULL,
    UNIQUE KEY uk_notify_event (user_id,event_type,source_id),
    KEY idx_notify_feed (user_id,notification_id),
    KEY idx_notify_unread (user_id,read_at),
    KEY idx_notify_order (order_id,event_type),
    CONSTRAINT fk_notify_user FOREIGN KEY (user_id) REFERENCES users(user_id),
    CONSTRAINT fk_notify_order FOREIGN KEY (order_id) REFERENCES orders(order_id),
    CONSTRAINT fk_notify_product FOREIGN KEY (product_id) REFERENCES products(product_id),
    CONSTRAINT chk_notify_content CHECK (CHAR_LENGTH(TRIM(content))>0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='CM017 站内业务通知';

DELIMITER $$
-- 以冻结成功为准。买家在结算页已获确认，卖家即使没有任何留言也可直达新订单。
CREATE TRIGGER IF NOT EXISTS trg_notify_purchase
AFTER INSERT ON payments FOR EACH ROW
BEGIN
    IF NEW.status='held' THEN
        INSERT INTO notifications (user_id,event_type,source_id,order_id,content)
        VALUES (NEW.seller_id,'sale',NEW.order_id,NEW.order_id,
                CONCAT('买家已下单，¥',NEW.amount,' 已冻结。请联系买家面交。'));
    END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_notify_order
AFTER UPDATE ON orders FOR EACH ROW
BEGIN
    IF OLD.delivered_at IS NULL AND NEW.delivered_at IS NOT NULL AND NEW.status='pending' THEN
        UPDATE notifications SET read_at=NOW(6)
         WHERE order_id=NEW.order_id AND event_type='expires' AND read_at IS NULL;
        INSERT INTO notifications (user_id,event_type,source_id,order_id,content)
        VALUES (NEW.buyer_id,'delivered',NEW.order_id,NEW.order_id,
                '卖家已标记交付。请核实商品后确认收货，如有问题可发起争议。');
    END IF;
    IF OLD.status='pending' AND NEW.status IN ('completed','cancelled') THEN
        UPDATE notifications SET read_at=NOW(6)
         WHERE order_id=NEW.order_id AND event_type IN ('expires','confirm_due') AND read_at IS NULL;
        INSERT INTO notifications (user_id,event_type,source_id,order_id,content)
        SELECT p.seller_id, NEW.status, NEW.order_id, NEW.order_id,
               IF(NEW.status='completed',CONCAT('交易完成，¥',p.amount,' 已存入钱包。'),
                  '订单已取消，冻结款已退回买家。')
          FROM payments p WHERE p.order_id=NEW.order_id;
        INSERT INTO notifications (user_id,event_type,source_id,order_id,content)
        SELECT p.buyer_id, NEW.status, NEW.order_id, NEW.order_id,
               IF(NEW.status='completed',CONCAT('交易完成，¥',p.amount,' 已支付给卖家。'),
                  CONCAT('订单已取消，¥',p.amount,' 已退回可用余额。'))
          FROM payments p WHERE p.order_id=NEW.order_id;
    END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_notify_credit
AFTER INSERT ON wallet_transactions FOR EACH ROW
BEGIN
    IF NEW.kind='top_up' THEN
        INSERT INTO notifications (user_id,event_type,source_id,content)
        VALUES (NEW.user_id,'top_up',NEW.transaction_id,
                CONCAT('收到模拟充值 ¥',NEW.available_delta,'，点击查看钱包流水。'));
    END IF;
END$$

-- 举报结果不包含管理员的内部备注或举报人身份。
CREATE TRIGGER IF NOT EXISTS trg_notify_report
AFTER UPDATE ON product_reports FOR EACH ROW
BEGIN
    IF OLD.status='open' AND NEW.status='resolved' THEN
        INSERT INTO notifications (user_id,event_type,source_id,content)
        VALUES (NEW.reporter_id,'report',NEW.report_id,
                CONCAT('举报 #',NEW.report_id,IF(NEW.action='dismiss',' 经核实未成立。',' 已核实并处理。')));
    END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_notify_moderation
AFTER INSERT ON admin_actions FOR EACH ROW
BEGIN
    IF NEW.action IN ('takedown','release') THEN
        INSERT INTO notifications (user_id,event_type,source_id,product_id,content)
        SELECT p.seller_id, NEW.action, NEW.action_id, NEW.product_id,
               IF(NEW.action='takedown','商品已被限制展示，请查看处理原因。','商品展示限制已解除，请核对当前状态。')
          FROM products p WHERE p.product_id=NEW.product_id;
    END IF;
END$$

CREATE TRIGGER IF NOT EXISTS trg_notify_dispute
AFTER INSERT ON order_disputes FOR EACH ROW
BEGIN
    IF NEW.status='open' THEN
        UPDATE notifications SET read_at=NOW(6)
         WHERE order_id=NEW.order_id AND event_type IN ('expires','confirm_due') AND read_at IS NULL;
        INSERT INTO notifications (user_id,event_type,source_id,order_id,content)
        SELECT IF(side.is_buyer,p.buyer_id,p.seller_id), 'dispute', NEW.dispute_id, NEW.order_id,
               IF(NEW.system_opened,'交付确认已逾期，订单转人工处理。请及时补充说明。',
                  '对方发起了订单争议，请及时查看并补充说明。')
          FROM payments p CROSS JOIN (SELECT 1 AS is_buyer UNION ALL SELECT 0) side
         WHERE p.order_id=NEW.order_id
           AND (NEW.system_opened OR IF(side.is_buyer,p.buyer_id,p.seller_id)<>NEW.reporter_id);
    END IF;
END$$

-- 裁定退款/放款会产生订单终态通知，这里只发送恢复交易通知。
CREATE TRIGGER IF NOT EXISTS trg_notify_resolution
AFTER UPDATE ON order_disputes FOR EACH ROW
BEGIN
    IF OLD.status='open' AND NEW.status='resolved' AND NEW.action='dismiss' THEN
        INSERT INTO notifications (user_id,event_type,source_id,order_id,content)
        SELECT IF(side.is_buyer,p.buyer_id,p.seller_id), 'resumed', NEW.dispute_id, NEW.order_id,
               '争议已处理，订单恢复交易。请查看处理结果及新的截止时间。'
          FROM payments p CROSS JOIN (SELECT 1 AS is_buyer UNION ALL SELECT 0) side
         WHERE p.order_id=NEW.order_id;
    END IF;
END$$
DELIMITER ;

-- 只为升级前仍在进行中的订单补一次入口，不推送已结束的历史交易。
INSERT INTO notifications (user_id,event_type,source_id,order_id,content,created_at)
SELECT p.seller_id,'sale',o.order_id,o.order_id,'这笔订单仍在进行中，请查看最新进度。',o.created_at
  FROM payments p JOIN orders o ON o.order_id=p.order_id
 WHERE p.status='held' AND o.status='pending'
   AND NOT EXISTS (SELECT 1 FROM notifications n WHERE n.user_id=p.seller_id
                    AND n.event_type='sale' AND n.source_id=o.order_id);
