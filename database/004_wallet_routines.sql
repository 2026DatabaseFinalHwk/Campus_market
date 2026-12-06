-- 模拟钱包的业务入口（MySQL 8.4）；先导入 003_wallet_schema.sql。
-- 本脚本可重导入：仅替换本项目触发器/过程，不清空表、不重置余额。
-- 请在维护窗口执行 DDL（DDL 会隐式提交）；执行完全部脚本才恢复应用写入。
-- 过程使用 SQL SECURITY DEFINER；数据库连接必须只供可信后端使用。
-- actor_id/buyer_id 必须取自已认证的服务端会话，不能直接信任浏览器传值。
-- 不要给最终用户数据库账号或允许绕过过程直接 UPDATE 钱包/付款/订单。
-- 四个公开过程均自行管理事务。调用时 autocommit=1 且无外层事务。
-- SET TRANSACTION 位于异常回滚块之外：已有事务会被 MySQL 拒绝(1568)，
-- 绝不 START TRANSACTION 隐式提交、也不 ROLLBACK 调用者已有的事务。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

DELIMITER $$

DROP TRIGGER IF EXISTS trg_users_create_wallet$$
CREATE TRIGGER trg_users_create_wallet AFTER INSERT ON users FOR EACH ROW
BEGIN
    INSERT INTO wallets(user_id) VALUES(NEW.user_id);
END$$

DROP TRIGGER IF EXISTS trg_wallet_transactions_no_update$$
CREATE TRIGGER trg_wallet_transactions_no_update BEFORE UPDATE ON wallet_transactions FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Wallet ledger is append-only';
END$$

DROP TRIGGER IF EXISTS trg_wallet_transactions_no_delete$$
CREATE TRIGGER trg_wallet_transactions_no_delete BEFORE DELETE ON wallet_transactions FOR EACH ROW
BEGIN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Wallet ledger is append-only';
END$$

DROP TRIGGER IF EXISTS trg_products_keep_seller$$
CREATE TRIGGER trg_products_keep_seller BEFORE UPDATE ON products FOR EACH ROW
BEGIN
    IF NEW.seller_id <> OLD.seller_id THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Product seller cannot be changed';
    END IF;
END$$

DROP TRIGGER IF EXISTS trg_orders_keep_snapshot$$
CREATE TRIGGER trg_orders_keep_snapshot BEFORE UPDATE ON orders FOR EACH ROW
BEGIN
    IF NEW.product_id <> OLD.product_id OR NEW.buyer_id <> OLD.buyer_id
       OR NEW.deal_price <> OLD.deal_price
       OR BINARY NEW.product_title <> BINARY OLD.product_title THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Order parties and price/title snapshot are immutable';
    END IF;
END$$

DROP TRIGGER IF EXISTS trg_payments_keep_snapshot$$
CREATE TRIGGER trg_payments_keep_snapshot BEFORE UPDATE ON payments FOR EACH ROW
BEGIN
    IF NEW.order_id <> OLD.order_id OR NEW.buyer_id <> OLD.buyer_id
       OR NEW.seller_id <> OLD.seller_id OR NEW.amount <> OLD.amount
       OR BINARY NEW.request_key <> BINARY OLD.request_key THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Payment snapshot is immutable';
    END IF;
    IF OLD.status <> 'held' AND NEW.status <> OLD.status THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Terminal payment cannot change state';
    END IF;
END$$

DROP PROCEDURE IF EXISTS sp_admin_top_up$$
CREATE PROCEDURE sp_admin_top_up(
    IN p_actor_id BIGINT UNSIGNED,
    IN p_user_id BIGINT UNSIGNED,
    IN p_amount DECIMAL(65,30),
    IN p_request_key VARCHAR(255),
    IN p_remark VARCHAR(255)
)
SQL SECURITY DEFINER
top_up: BEGIN
    DECLARE v_role VARCHAR(10);
    DECLARE v_available DECIMAL(12,2);
    DECLARE v_frozen DECIMAL(12,2);
    DECLARE v_transaction_id BIGINT UNSIGNED;
    DECLARE v_old_user BIGINT UNSIGNED;
    DECLARE v_old_amount DECIMAL(12,2);
    DECLARE v_old_remark VARCHAR(255);
    IF @@session.autocommit <> 1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Call wallet procedures with autocommit=1 and no outer transaction';
    END IF;
    IF p_actor_id IS NULL OR p_user_id IS NULL OR p_amount IS NULL
       OR p_amount <= 0 OR p_amount > 9999999999.99
       OR p_amount <> TRUNCATE(p_amount,2) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Top-up requires a positive amount with at most two decimal places';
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
        SELECT role INTO v_role FROM users WHERE user_id=p_actor_id FOR SHARE;
        IF v_role IS NULL OR v_role <> 'admin' THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Only an administrator can top up a wallet';
        END IF;
        SELECT available_balance,frozen_balance INTO v_available,v_frozen
        FROM wallets WHERE user_id=p_user_id FOR UPDATE;
        IF v_available IS NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Target wallet does not exist';
        END IF;
        -- 同一钱包的重复请求在行锁之后读最新流水；不可重复发放余额。
        SELECT transaction_id,user_id,available_delta,remark
        INTO v_transaction_id,v_old_user,v_old_amount,v_old_remark
        FROM wallet_transactions
        WHERE actor_id=p_actor_id AND request_key=CONVERT(p_request_key USING ascii) COLLATE ascii_bin;
        IF v_transaction_id IS NOT NULL THEN
            IF v_old_user <> p_user_id OR v_old_amount <> p_amount
               OR NOT (BINARY v_old_remark <=> BINARY p_remark) THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Request key was already used with different top-up data';
            END IF;
        ELSE
            IF v_available + v_frozen + p_amount > 9999999999.99 THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Wallet capacity exceeded';
            END IF;
            SET v_available=v_available+p_amount;
            UPDATE wallets SET available_balance=v_available WHERE user_id=p_user_id;
            INSERT INTO wallet_transactions
                (user_id,payment_id,kind,available_delta,frozen_delta,
                 available_after,frozen_after,actor_id,request_key,remark)
            VALUES(p_user_id,NULL,'top_up',p_amount,0,v_available,v_frozen,
                   p_actor_id,p_request_key,p_remark);
            SET v_transaction_id=LAST_INSERT_ID();
        END IF;
        COMMIT;
    END;
    SELECT v_transaction_id AS transaction_id,p_user_id AS user_id,
           v_available AS available_balance,v_frozen AS frozen_balance;
END$$

DROP PROCEDURE IF EXISTS sp_purchase_product$$
CREATE PROCEDURE sp_purchase_product(
    IN p_buyer_id BIGINT UNSIGNED,
    IN p_product_id BIGINT UNSIGNED,
    IN p_expected_price DECIMAL(65,30),
    IN p_request_key VARCHAR(255)
)
SQL SECURITY DEFINER
purchase: BEGIN
    DECLARE v_seller_id BIGINT UNSIGNED;
    DECLARE v_product_status VARCHAR(20);
    DECLARE v_price DECIMAL(10,2);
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
        SELECT seller_id,status,price,title INTO v_seller_id,v_product_status,v_price,v_title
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
            IF v_product_status <> 'on_sale' THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Product is no longer available';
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

DROP PROCEDURE IF EXISTS sp_complete_order$$
CREATE PROCEDURE sp_complete_order(IN p_actor_id BIGINT UNSIGNED,IN p_order_id BIGINT UNSIGNED)
SQL SECURITY DEFINER
complete_order: BEGIN
    DECLARE v_product_id BIGINT UNSIGNED;
    DECLARE v_product_status VARCHAR(20);
    DECLARE v_buyer_id BIGINT UNSIGNED;
    DECLARE v_seller_id BIGINT UNSIGNED;
    DECLARE v_order_status VARCHAR(20);
    DECLARE v_payment_id BIGINT UNSIGNED;
    DECLARE v_status VARCHAR(20);
    DECLARE v_amount DECIMAL(12,2);
    DECLARE v_available DECIMAL(12,2);
    DECLARE v_frozen DECIMAL(12,2);
    DECLARE v_seller_available DECIMAL(12,2);
    DECLARE v_seller_frozen DECIMAL(12,2);
    IF @@session.autocommit <> 1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Call wallet procedures with autocommit=1 and no outer transaction';
    END IF;
    IF p_actor_id IS NULL OR p_order_id IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Actor and order are required';
    END IF;
    SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
    BEGIN
        DECLARE EXIT HANDLER FOR SQLEXCEPTION
        BEGIN
            ROLLBACK;
            RESIGNAL;
        END;
        START TRANSACTION;
        -- 先读不可变 product_id 定位商品，然后按统一顺序加锁并重读订单。
        SELECT product_id INTO v_product_id FROM orders WHERE order_id=p_order_id;
        IF v_product_id IS NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Order does not exist';
        END IF;
        SELECT status INTO v_product_status FROM products WHERE product_id=v_product_id FOR UPDATE;
        SELECT buyer_id,status INTO v_buyer_id,v_order_status
        FROM orders WHERE order_id=p_order_id FOR UPDATE;
        IF p_actor_id <> v_buyer_id THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Only the buyer can confirm receipt';
        END IF;
        SELECT payment_id,seller_id,amount,status INTO v_payment_id,v_seller_id,v_amount,v_status
        FROM payments WHERE order_id=p_order_id FOR UPDATE;
        IF v_payment_id IS NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Legacy order has no wallet payment; cannot settle it';
        END IF;
        IF v_order_status='completed' AND v_status='settled' THEN
            -- 同一确认收货请求重试：返回现有成功结果，不再转账。
            COMMIT;
        ELSE
            IF v_order_status <> 'pending' OR v_status <> 'held' OR v_product_status <> 'reserved' THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Only a pending order with held payment can be completed';
            END IF;
            IF v_buyer_id < v_seller_id THEN
                SELECT available_balance,frozen_balance INTO v_available,v_frozen
                FROM wallets WHERE user_id=v_buyer_id FOR UPDATE;
                SELECT available_balance,frozen_balance INTO v_seller_available,v_seller_frozen
                FROM wallets WHERE user_id=v_seller_id FOR UPDATE;
            ELSE
                SELECT available_balance,frozen_balance INTO v_seller_available,v_seller_frozen
                FROM wallets WHERE user_id=v_seller_id FOR UPDATE;
                SELECT available_balance,frozen_balance INTO v_available,v_frozen
                FROM wallets WHERE user_id=v_buyer_id FOR UPDATE;
            END IF;
            IF v_available IS NULL OR v_seller_available IS NULL OR v_frozen < v_amount THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Wallet or frozen balance is inconsistent';
            END IF;
            IF v_seller_available + v_seller_frozen + v_amount > 9999999999.99 THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Seller wallet capacity exceeded';
            END IF;
            SET v_frozen=v_frozen-v_amount;
            SET v_seller_available=v_seller_available+v_amount;
            UPDATE wallets SET frozen_balance=v_frozen WHERE user_id=v_buyer_id;
            UPDATE wallets SET available_balance=v_seller_available WHERE user_id=v_seller_id;
            UPDATE payments SET status='settled',settled_at=CURRENT_TIMESTAMP
            WHERE payment_id=v_payment_id;
            UPDATE orders SET status='completed',completed_at=CURRENT_TIMESTAMP
            WHERE order_id=p_order_id;
            UPDATE products SET status='sold' WHERE product_id=v_product_id;
            INSERT INTO wallet_transactions
                (user_id,payment_id,kind,available_delta,frozen_delta,
                 available_after,frozen_after,actor_id,remark)
            VALUES
                (v_buyer_id,v_payment_id,'settle_out',0,-v_amount,
                 v_available,v_frozen,p_actor_id,'Receipt confirmed: buyer settled'),
                (v_seller_id,v_payment_id,'settle_in',v_amount,0,
                 v_seller_available,v_seller_frozen,p_actor_id,'Receipt confirmed: seller credited');
            INSERT INTO order_status_logs(order_id,actor_id,from_status,to_status,remark)
            VALUES(p_order_id,p_actor_id,'pending','completed','Receipt confirmed; seller credited');
            SET v_status='settled';
            COMMIT;
        END IF;
    END;
    SELECT p_order_id AS order_id,v_payment_id AS payment_id,v_status AS payment_status;
END$$

DROP PROCEDURE IF EXISTS sp_cancel_order$$
CREATE PROCEDURE sp_cancel_order(IN p_actor_id BIGINT UNSIGNED,IN p_order_id BIGINT UNSIGNED)
SQL SECURITY DEFINER
cancel_order: BEGIN
    DECLARE v_product_id BIGINT UNSIGNED;
    DECLARE v_product_status VARCHAR(20);
    DECLARE v_buyer_id BIGINT UNSIGNED;
    DECLARE v_seller_id BIGINT UNSIGNED;
    DECLARE v_order_status VARCHAR(20);
    DECLARE v_role VARCHAR(10);
    DECLARE v_payment_id BIGINT UNSIGNED;
    DECLARE v_status VARCHAR(20);
    DECLARE v_amount DECIMAL(12,2);
    DECLARE v_available DECIMAL(12,2);
    DECLARE v_frozen DECIMAL(12,2);
    IF @@session.autocommit <> 1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Call wallet procedures with autocommit=1 and no outer transaction';
    END IF;
    IF p_actor_id IS NULL OR p_order_id IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Actor and order are required';
    END IF;
    SET TRANSACTION ISOLATION LEVEL READ COMMITTED;
    BEGIN
        DECLARE EXIT HANDLER FOR SQLEXCEPTION
        BEGIN
            ROLLBACK;
            RESIGNAL;
        END;
        START TRANSACTION;
        SELECT product_id INTO v_product_id FROM orders WHERE order_id=p_order_id;
        IF v_product_id IS NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Order does not exist';
        END IF;
        SELECT status INTO v_product_status FROM products WHERE product_id=v_product_id FOR UPDATE;
        SELECT buyer_id,status INTO v_buyer_id,v_order_status
        FROM orders WHERE order_id=p_order_id FOR UPDATE;
        SELECT payment_id,seller_id,amount,status INTO v_payment_id,v_seller_id,v_amount,v_status
        FROM payments WHERE order_id=p_order_id FOR UPDATE;
        IF v_payment_id IS NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Legacy order has no wallet payment; cannot refund it';
        END IF;
        SELECT role INTO v_role FROM users WHERE user_id=p_actor_id FOR SHARE;
        IF v_role IS NULL OR (p_actor_id <> v_buyer_id AND p_actor_id <> v_seller_id AND v_role <> 'admin') THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Only buyer, seller or administrator can cancel this order';
        END IF;
        IF v_order_status='cancelled' AND v_status='refunded' THEN
            -- 已取消订单即使商品后来再次出售，也只返回原取消结果。
            COMMIT;
        ELSE
            IF v_order_status <> 'pending' OR v_status <> 'held' OR v_product_status <> 'reserved' THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Only a pending order with held payment can be cancelled';
            END IF;
            SELECT available_balance,frozen_balance INTO v_available,v_frozen
            FROM wallets WHERE user_id=v_buyer_id FOR UPDATE;
            IF v_available IS NULL OR v_frozen < v_amount THEN
                SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Wallet or frozen balance is inconsistent';
            END IF;
            SET v_available=v_available+v_amount;
            SET v_frozen=v_frozen-v_amount;
            UPDATE wallets SET available_balance=v_available,frozen_balance=v_frozen
            WHERE user_id=v_buyer_id;
            UPDATE payments SET status='refunded',refunded_at=CURRENT_TIMESTAMP
            WHERE payment_id=v_payment_id;
            UPDATE orders SET status='cancelled',cancelled_at=CURRENT_TIMESTAMP
            WHERE order_id=p_order_id;
            UPDATE products SET status='on_sale' WHERE product_id=v_product_id;
            INSERT INTO wallet_transactions
                (user_id,payment_id,kind,available_delta,frozen_delta,
                 available_after,frozen_after,actor_id,remark)
            VALUES(v_buyer_id,v_payment_id,'refund',v_amount,-v_amount,
                   v_available,v_frozen,p_actor_id,'Order cancelled: funds released');
            INSERT INTO order_status_logs(order_id,actor_id,from_status,to_status,remark)
            VALUES(p_order_id,p_actor_id,'pending','cancelled','Order cancelled; funds released');
            SET v_status='refunded';
            COMMIT;
        END IF;
    END;
    SELECT p_order_id AS order_id,v_payment_id AS payment_id,v_status AS payment_status;
END$$

DELIMITER ;
