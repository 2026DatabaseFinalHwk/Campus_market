-- 008 订单留言。已有 001–007 的库只新增一张表，原有订单无需回填。
-- 读写权限和订单状态由后端检查，发送与结算按同一订单行串行执行。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

CREATE TABLE IF NOT EXISTS order_messages (
    message_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_id BIGINT UNSIGNED NOT NULL,
    sender_id BIGINT UNSIGNED NOT NULL,
    content VARCHAR(500) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (message_id),
    KEY idx_messages_order_id (order_id, message_id),
    KEY idx_messages_sender (sender_id),
    CONSTRAINT chk_messages_content CHECK (CHAR_LENGTH(TRIM(content)) BETWEEN 1 AND 500),
    CONSTRAINT fk_messages_order FOREIGN KEY (order_id)
        REFERENCES orders (order_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_messages_sender FOREIGN KEY (sender_id)
        REFERENCES users (user_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE = InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci
  COMMENT = 'CM008 仅供订单买卖双方沟通面交事宜';
