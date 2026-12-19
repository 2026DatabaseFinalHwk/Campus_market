-- 010 商品私信、专属议价、订单沟通已读位置。已有订单留言保留在 008。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

-- 同一件商品与同一位买家只有一个会话。卖家由商品表取得，004 禁止换卖家。
CREATE TABLE IF NOT EXISTS inquiry_threads (
    thread_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    product_id BIGINT UNSIGNED NOT NULL,
    buyer_id BIGINT UNSIGNED NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    PRIMARY KEY (thread_id),
    UNIQUE KEY uk_inquiry_parties (product_id, buyer_id),
    KEY idx_inquiry_buyer (buyer_id),
    CONSTRAINT fk_inquiry_product FOREIGN KEY (product_id) REFERENCES products (product_id),
    CONSTRAINT fk_inquiry_buyer FOREIGN KEY (buyer_id) REFERENCES users (user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='CM010 商品私信会话';

-- 每位买家的待回复与已同意报价合计最多一条。历史记录的 active_slot 为 NULL。
CREATE TABLE IF NOT EXISTS product_offers (
    offer_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    product_id BIGINT UNSIGNED NOT NULL,
    buyer_id BIGINT UNSIGNED NOT NULL,
    listed_price DECIMAL(10,2) NOT NULL,
    amount DECIMAL(10,2) NOT NULL,
    status ENUM('pending','accepted','rejected','expired','used') NOT NULL DEFAULT 'pending',
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    updated_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
    active_slot TINYINT GENERATED ALWAYS AS (IF(status IN ('pending','accepted'),1,NULL)) STORED,
    PRIMARY KEY (offer_id),
    UNIQUE KEY uk_active_offer (product_id, buyer_id, active_slot),
    KEY idx_offers_status (product_id, status),
    CONSTRAINT fk_offer_inquiry FOREIGN KEY (product_id, buyer_id)
        REFERENCES inquiry_threads (product_id, buyer_id),
    CONSTRAINT chk_offer_amount CHECK (amount > 0 AND amount < listed_price)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='CM010 商品私有议价记录';

-- 双方会话中，发送者以外的一方就是唯一收件人。议价各阶段也产生一条消息。
CREATE TABLE IF NOT EXISTS inquiry_messages (
    message_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    thread_id BIGINT UNSIGNED NOT NULL,
    sender_id BIGINT UNSIGNED NOT NULL,
    content VARCHAR(500) NOT NULL,
    offer_id BIGINT UNSIGNED NULL,
    created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
    read_at DATETIME(6) NULL,
    PRIMARY KEY (message_id),
    KEY idx_inquiry_latest (thread_id, message_id),
    KEY idx_inquiry_unread (thread_id, read_at, sender_id),
    CONSTRAINT fk_inquiry_message_thread FOREIGN KEY (thread_id) REFERENCES inquiry_threads (thread_id),
    CONSTRAINT fk_inquiry_message_sender FOREIGN KEY (sender_id) REFERENCES users (user_id),
    CONSTRAINT fk_inquiry_message_offer FOREIGN KEY (offer_id) REFERENCES product_offers (offer_id),
    CONSTRAINT chk_inquiry_text CHECK (CHAR_LENGTH(TRIM(content)) BETWEEN 1 AND 500)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='CM010 商品私信与报价通知';

-- 买卖双方各自保留一个已读位置，按消息编号递增，避免同一秒发送的消息被漏算。
CREATE TABLE IF NOT EXISTS order_message_reads (
    order_id BIGINT UNSIGNED NOT NULL,
    user_id BIGINT UNSIGNED NOT NULL,
    last_message_id BIGINT UNSIGNED NOT NULL,
    PRIMARY KEY (order_id, user_id),
    CONSTRAINT fk_order_read_order FOREIGN KEY (order_id) REFERENCES orders (order_id),
    CONSTRAINT fk_order_read_user FOREIGN KEY (user_id) REFERENCES users (user_id),
    CONSTRAINT fk_order_read_message FOREIGN KEY (last_message_id) REFERENCES order_messages (message_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
  COMMENT='CM010 订单留言已读位置';
