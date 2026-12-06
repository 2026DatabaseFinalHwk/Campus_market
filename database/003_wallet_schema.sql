-- 站内模拟钱包；先执行 001_schema.sql、002_seed_categories.sql。
-- 只新增表及已有用户的零余额钱包，不为旧订单补造付款，不修改已有余额。
-- 迁移时暂停应用写入；IF NOT EXISTS 不会修正同名但结构不同的旧表。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

CREATE TABLE IF NOT EXISTS wallets (
    user_id BIGINT UNSIGNED NOT NULL,
    available_balance DECIMAL(12,2) NOT NULL DEFAULT 0.00,
    frozen_balance DECIMAL(12,2) NOT NULL DEFAULT 0.00,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id),
    CONSTRAINT fk_wallets_user FOREIGN KEY (user_id) REFERENCES users(user_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT chk_wallets_nonnegative CHECK (available_balance >= 0 AND frozen_balance >= 0),
    CONSTRAINT chk_wallets_capacity CHECK (available_balance + frozen_balance <= 9999999999.99)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
COMMENT='每个用户一个模拟钱包；冻结金额不能消费';

CREATE TABLE IF NOT EXISTS payments (
    payment_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_id BIGINT UNSIGNED NOT NULL,
    buyer_id BIGINT UNSIGNED NOT NULL,
    seller_id BIGINT UNSIGNED NOT NULL,
    amount DECIMAL(12,2) NOT NULL,
    status ENUM('held','settled','refunded') NOT NULL DEFAULT 'held',
    request_key VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    settled_at DATETIME NULL,
    refunded_at DATETIME NULL,
    PRIMARY KEY (payment_id),
    UNIQUE KEY uk_payments_order (order_id),
    UNIQUE KEY uk_payments_request (buyer_id,request_key),
    KEY idx_payments_seller_created (seller_id,created_at),
    CONSTRAINT fk_payments_order FOREIGN KEY (order_id) REFERENCES orders(order_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_payments_buyer FOREIGN KEY (buyer_id) REFERENCES wallets(user_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_payments_seller FOREIGN KEY (seller_id) REFERENCES wallets(user_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT chk_payments_parties CHECK (buyer_id <> seller_id),
    CONSTRAINT chk_payments_amount CHECK (amount >= 0),
    CONSTRAINT chk_payments_request CHECK (CHAR_LENGTH(TRIM(request_key)) > 0),
    CONSTRAINT chk_payments_terminal CHECK (
        (status='held' AND settled_at IS NULL AND refunded_at IS NULL)
        OR (status='settled' AND settled_at IS NOT NULL AND refunded_at IS NULL)
        OR (status='refunded' AND settled_at IS NULL AND refunded_at IS NOT NULL)
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
COMMENT='下单付款快照：冻结、结算或退回；一单一付款';

CREATE TABLE IF NOT EXISTS wallet_transactions (
    transaction_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    user_id BIGINT UNSIGNED NOT NULL,
    payment_id BIGINT UNSIGNED NULL,
    kind ENUM('top_up','hold','settle_out','settle_in','refund') NOT NULL,
    available_delta DECIMAL(12,2) NOT NULL,
    frozen_delta DECIMAL(12,2) NOT NULL,
    available_after DECIMAL(12,2) NOT NULL,
    frozen_after DECIMAL(12,2) NOT NULL,
    actor_id BIGINT UNSIGNED NOT NULL,
    request_key VARCHAR(64) CHARACTER SET ascii COLLATE ascii_bin NULL,
    remark VARCHAR(255) NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (transaction_id),
    UNIQUE KEY uk_wallet_transactions_top_up (actor_id,request_key),
    UNIQUE KEY uk_wallet_transactions_payment (payment_id,user_id,kind),
    KEY idx_wallet_transactions_user_time (user_id,created_at,transaction_id),
    CONSTRAINT fk_wallet_transactions_wallet FOREIGN KEY (user_id) REFERENCES wallets(user_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_wallet_transactions_payment FOREIGN KEY (payment_id) REFERENCES payments(payment_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_wallet_transactions_actor FOREIGN KEY (actor_id) REFERENCES users(user_id)
        ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT chk_wallet_transactions_balances CHECK (
        available_after >= 0 AND frozen_after >= 0
        AND available_after + frozen_after <= 9999999999.99
        AND available_after - available_delta >= 0
        AND frozen_after - frozen_delta >= 0
    ),
    CONSTRAINT chk_wallet_transactions_kind CHECK (
        (kind='top_up' AND payment_id IS NULL AND request_key IS NOT NULL
            AND CHAR_LENGTH(TRIM(request_key)) > 0 AND available_delta > 0 AND frozen_delta=0)
        OR (kind='hold' AND payment_id IS NOT NULL AND request_key IS NULL
            AND available_delta <= 0 AND frozen_delta=-available_delta)
        OR (kind='settle_out' AND payment_id IS NOT NULL AND request_key IS NULL
            AND available_delta=0 AND frozen_delta <= 0)
        OR (kind='settle_in' AND payment_id IS NOT NULL AND request_key IS NULL
            AND available_delta >= 0 AND frozen_delta=0)
        OR (kind='refund' AND payment_id IS NOT NULL AND request_key IS NULL
            AND available_delta >= 0 AND frozen_delta=-available_delta)
    )
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
COMMENT='只追加的资金流水；充值唯一产生模拟资金，其余业务守恒';

-- 不覆盖任何已有余额。004 为之后的新用户自动创建零余额钱包。
INSERT INTO wallets(user_id)
SELECT u.user_id FROM users AS u
WHERE NOT EXISTS (SELECT 1 FROM wallets AS w WHERE w.user_id=u.user_id);
