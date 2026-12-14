-- MySQL 8.4 | 仅在 005 成功后执行。保留原四个钱包过程及其调用方式。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

-- 检查 005 的列是否存在。批处理客户端如果发现缺列，应立即停止。
SELECT w.opened_at, p.listing_tag, o.product_tag_snapshot
FROM wallets w CROSS JOIN products p CROSS JOIN orders o
LIMIT 0;

DELIMITER $$

-- 下单过程已锁住商品行。沿用原有成交价格和标题快照，单独记录可选标签。
CREATE TRIGGER IF NOT EXISTS trg_orders_capture_tag
BEFORE INSERT ON orders FOR EACH ROW
BEGIN
    SET NEW.product_tag_snapshot = (
        SELECT p.listing_tag FROM products AS p WHERE p.product_id = NEW.product_id
    );
END$$

-- 旧订单的未知标签也不能事后补成当前标签。二进制比较可识别大小写变化。
CREATE TRIGGER IF NOT EXISTS trg_orders_lock_tag
BEFORE UPDATE ON orders FOR EACH ROW
BEGIN
    IF NOT (CAST(NEW.product_tag_snapshot AS BINARY) <=> CAST(OLD.product_tag_snapshot AS BINARY)) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Order tag snapshot cannot be changed';
    END IF;
END$$

-- 后端从登录会话传入 p_actor_id，仅授予应用执行权限，不开放 reviews 的直接写入。
-- 和钱包过程一样，调用时 autocommit=1 且没有外层事务。
CREATE PROCEDURE IF NOT EXISTS sp_review_order(
    IN p_actor_id BIGINT UNSIGNED,
    IN p_order_id BIGINT UNSIGNED,
    IN p_rating DECIMAL(65,30),
    IN p_content TEXT
)
SQL SECURITY DEFINER
BEGIN
    DECLARE v_buyer_id BIGINT UNSIGNED DEFAULT NULL;
    DECLARE v_status VARCHAR(16);
    DECLARE v_review_id BIGINT UNSIGNED;

    IF @@session.autocommit <> 1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Review requires autocommit=1 and no outer transaction';
    END IF;
    IF p_actor_id IS NULL OR p_order_id IS NULL OR p_rating IS NULL
       OR p_rating NOT BETWEEN 1 AND 5 OR p_rating <> TRUNCATE(p_rating,0) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Supply a buyer, an order and an integer rating from 1 to 5';
    END IF;

    SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
    BEGIN
        DECLARE EXIT HANDLER FOR SQLEXCEPTION
        BEGIN
            ROLLBACK;
            RESIGNAL;
        END;
        START TRANSACTION;
        SELECT buyer_id, status INTO v_buyer_id, v_status
        FROM orders WHERE order_id=p_order_id FOR UPDATE;
        IF v_buyer_id IS NULL OR v_buyer_id <> p_actor_id OR v_status <> 'completed' THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Only the buyer of a completed order may review it';
        END IF;
        IF EXISTS (SELECT 1 FROM reviews WHERE order_id=p_order_id) THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Order already reviewed';
        END IF;
        INSERT INTO reviews(order_id, rating, content) VALUES(p_order_id, p_rating, p_content);
        SET v_review_id=LAST_INSERT_ID();
        COMMIT;
    END;
    SELECT v_review_id AS review_id;
END$$
DELIMITER ;

-- 每个用户一行。没有有效评价时平均分为空，评价数为零。
CREATE OR REPLACE SQL SECURITY INVOKER VIEW v_seller_ratings AS
SELECT u.user_id AS seller_id, ROUND(AVG(r.rating),2) AS star_rating,
       COUNT(r.review_id) AS review_count
FROM users AS u
LEFT JOIN products AS p ON p.seller_id=u.user_id
LEFT JOIN orders AS o ON o.product_id=p.product_id AND o.status='completed'
LEFT JOIN reviews AS r ON r.order_id=o.order_id
GROUP BY u.user_id;

-- 充值没有对应订单，LEFT JOIN 保留这些流水。订单编号只在付款记录中存一份。
CREATE OR REPLACE SQL SECURITY INVOKER VIEW v_wallet_ledger AS
SELECT t.transaction_id, t.user_id, t.payment_id, p.order_id, t.kind,
       t.available_delta, t.frozen_delta, t.available_after, t.frozen_after,
       t.actor_id, t.request_key, t.remark, t.created_at
FROM wallet_transactions AS t
LEFT JOIN payments AS p ON p.payment_id=t.payment_id;
