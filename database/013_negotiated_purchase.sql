-- 013 保留 004 下单过程签名、幂等键和事务。执行时暂停网站写入。
-- 不修改已有订单、余额和流水。更新前先核对依赖的表与字段。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;
SELECT u.is_suspended,p.negotiable,p.moderation_reason,o.active_slot,o.amount
FROM users u, products p, product_offers o LIMIT 0;

DELIMITER $$
DROP PROCEDURE IF EXISTS sp_purchase_product$$
CREATE PROCEDURE sp_purchase_product(
    IN p_buyer_id BIGINT UNSIGNED,
    IN p_product_id BIGINT UNSIGNED,
    IN p_expected_price DECIMAL(65,30),
    IN p_request_key VARCHAR(255)
)
SQL SECURITY DEFINER
COMMENT 'CM013 buyer-specific checkout'
purchase: BEGIN
    DECLARE v_seller_id BIGINT UNSIGNED;
    DECLARE v_product_status VARCHAR(20);
    DECLARE v_price DECIMAL(10,2);
    DECLARE v_negotiable BOOLEAN;
    DECLARE v_moderation VARCHAR(255);
    DECLARE v_buyer_off BOOLEAN;
    DECLARE v_seller_off BOOLEAN;
    DECLARE v_offer_id BIGINT UNSIGNED DEFAULT NULL;
    DECLARE v_agreed DECIMAL(10,2);
    DECLARE v_title VARCHAR(120);
    DECLARE v_available DECIMAL(12,2);
    DECLARE v_frozen DECIMAL(12,2);
    DECLARE v_seller_available DECIMAL(12,2);
    DECLARE v_seller_frozen DECIMAL(12,2);
    DECLARE v_order_id BIGINT UNSIGNED;
    DECLARE v_payment_id BIGINT UNSIGNED;
    DECLARE v_old_product BIGINT UNSIGNED;
    DECLARE v_amount DECIMAL(12,2);
    DECLARE v_status VARCHAR(20);
    IF @@session.autocommit <> 1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Call wallet procedures with autocommit=1 and no outer transaction';
    END IF;
    IF p_buyer_id IS NULL OR p_product_id IS NULL OR p_expected_price IS NULL
       OR p_expected_price < 0 OR p_expected_price > 99999999.99
       OR p_expected_price <> TRUNCATE(p_expected_price,2) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Invalid buyer, product or expected price';
    END IF;
    IF p_request_key IS NULL OR CHAR_LENGTH(p_request_key) NOT BETWEEN 1 AND 64
       OR REGEXP_LIKE(p_request_key,'[^A-Za-z0-9_.:-]','c')
       OR NOT REGEXP_LIKE(LEFT(p_request_key,1),'[A-Za-z0-9]','c') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Request key must be 1-64 ASCII letters/digits or ._:-';
    END IF;
    SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
    BEGIN
        DECLARE EXIT HANDLER FOR SQLEXCEPTION
        BEGIN
            ROLLBACK;
            RESIGNAL;
        END;
        START TRANSACTION;
        -- 所有商品交易按 商品 -> 已有订单 -> 用户编号从小到大的钱包 顺序加锁。
        SELECT seller_id,status,price,title,negotiable,moderation_reason
          INTO v_seller_id,v_product_status,v_price,v_title,v_negotiable,v_moderation
        FROM products WHERE product_id=p_product_id FOR UPDATE;
        IF v_seller_id IS NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Product does not exist';
        END IF;
        IF v_seller_id=p_buyer_id THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='A seller cannot buy their own product';
        END IF;
        IF p_buyer_id < v_seller_id THEN
            SELECT available_balance,frozen_balance INTO v_available,v_frozen
            FROM wallets WHERE user_id=p_buyer_id FOR UPDATE;
            SELECT available_balance,frozen_balance INTO v_seller_available,v_seller_frozen
            FROM wallets WHERE user_id=v_seller_id FOR UPDATE;
        ELSE
            SELECT available_balance,frozen_balance INTO v_seller_available,v_seller_frozen
            FROM wallets WHERE user_id=v_seller_id FOR UPDATE;
            SELECT available_balance,frozen_balance INTO v_available,v_frozen
            FROM wallets WHERE user_id=p_buyer_id FOR UPDATE;
        END IF;
        IF v_available IS NULL OR v_seller_available IS NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Buyer or seller wallet does not exist';
        END IF;
        -- 必须在锁定钱包之后重读，读取的是已经提交的最新数据。
        SELECT pay.payment_id,pay.order_id,pay.amount,pay.status,o.product_id
        INTO v_payment_id,v_order_id,v_amount,v_status,v_old_product
        FROM payments AS pay JOIN orders AS o ON o.order_id=pay.order_id
        WHERE pay.buyer_id=p_buyer_id
          AND pay.request_key=CONVERT(p_request_key USING ascii) COLLATE ascii_bin;
        IF v_payment_id IS NOT NULL THEN
            IF v_old_product <> p_product_id OR v_amount <> p_expected_price THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Request key was already used with different purchase data';
            END IF;
        ELSE
            -- 同一请求标识的成功重试先返回历史结果。新订单才检查最新管控状态。
            SELECT is_suspended INTO v_buyer_off FROM users WHERE user_id=p_buyer_id FOR SHARE;
            SELECT is_suspended INTO v_seller_off FROM users WHERE user_id=v_seller_id FOR SHARE;
            IF v_buyer_off=1 OR v_seller_off=1 OR v_moderation IS NOT NULL
               OR v_product_status <> 'on_sale' THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Product is no longer available';
            END IF;
            -- 卖家同意的价格只对本次谈价的买家生效，前端金额只负责确认。
            IF v_negotiable=1 THEN
                SELECT offer_id, amount INTO v_offer_id, v_agreed
                  FROM product_offers
                 WHERE product_id=p_product_id AND buyer_id=p_buyer_id
                   AND active_slot=1 AND status='accepted' AND listed_price=v_price
                 FOR UPDATE;
                IF v_offer_id IS NOT NULL THEN
                    SET v_price=v_agreed;
                END IF;
            END IF;
            IF v_price <> p_expected_price THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Product price changed; refresh before purchasing';
            END IF;
            IF v_available < v_price THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Insufficient available balance';
            END IF;
            INSERT INTO orders(product_id,buyer_id,deal_price,product_title)
            VALUES(p_product_id,p_buyer_id,v_price,v_title);
            SET v_order_id=LAST_INSERT_ID();
            INSERT INTO payments(order_id,buyer_id,seller_id,amount,request_key)
            VALUES(v_order_id,p_buyer_id,v_seller_id,v_price,p_request_key);
            SET v_payment_id=LAST_INSERT_ID();
            SET v_status='held';
            SET v_available=v_available-v_price;
            SET v_frozen=v_frozen+v_price;
            UPDATE wallets SET available_balance=v_available,frozen_balance=v_frozen
            WHERE user_id=p_buyer_id;
            UPDATE products SET status='reserved' WHERE product_id=p_product_id;
            -- 已成交报价保留历史。其它仍有效的报价作废，取消后再次出售需重新议价。
            UPDATE product_offers SET status=IF(offer_id=v_offer_id,'used','expired')
             WHERE product_id=p_product_id AND status IN ('pending','accepted');
            INSERT INTO wallet_transactions
                (user_id,payment_id,kind,available_delta,frozen_delta,
                 available_after,frozen_after,actor_id,remark)
            VALUES(p_buyer_id,v_payment_id,'hold',-v_price,v_price,
                   v_available,v_frozen,p_buyer_id,'Purchase: funds held until receipt');
            INSERT INTO order_status_logs(order_id,actor_id,from_status,to_status,remark)
            VALUES(v_order_id,p_buyer_id,NULL,'pending','Wallet payment held; awaiting delivery');
        END IF;
        COMMIT;
    END;
    SELECT v_order_id AS order_id,v_payment_id AS payment_id,v_status AS payment_status;
END$$

DELIMITER ;
