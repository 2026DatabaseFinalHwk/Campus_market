-- Campus Market 基础表结构（MySQL 8.4）。
-- 此脚本只创建尚不存在的数据库和表，不删除已有数据。
-- CREATE TABLE IF NOT EXISTS 不会修改或迁移已有表：首次导入前，应使用
-- SHOW CREATE TABLE 表名 比对已有结构；后续结构调整应另写迁移脚本。
-- 业务范围：单件二手商品、同一用户可买可卖、线下交付，不接真实支付。

SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;

CREATE DATABASE IF NOT EXISTS campus_market
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_0900_ai_ci;

USE campus_market;

-- 1. 用户。password_hash 保存后端生成的密码哈希，不保存明文密码。
CREATE TABLE IF NOT EXISTS users (
    user_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    username VARCHAR(50) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    nickname VARCHAR(50) NOT NULL,
    role ENUM('user', 'admin') NOT NULL DEFAULT 'user',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (user_id),
    UNIQUE KEY uk_users_username (username)
) ENGINE = InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci
  COMMENT = '用户：同时具有买家和卖家身份';

-- 2. 商品分类。
CREATE TABLE IF NOT EXISTS categories (
    category_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    category_name VARCHAR(50) NOT NULL,

    PRIMARY KEY (category_id),
    UNIQUE KEY uk_categories_name (category_name)
) ENGINE = InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci
  COMMENT = '商品分类';

-- 3. 商品。每条记录表示一件商品，price = 0 表示赠送。
-- on_sale：在售；reserved：已被订单预订；sold：已成交；offline：下架。
CREATE TABLE IF NOT EXISTS products (
    product_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    seller_id BIGINT UNSIGNED NOT NULL,
    category_id BIGINT UNSIGNED NOT NULL,
    title VARCHAR(120) NOT NULL,
    description TEXT NOT NULL,
    price DECIMAL(10, 2) NOT NULL,
    status ENUM('on_sale', 'reserved', 'sold', 'offline')
        NOT NULL DEFAULT 'on_sale',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,

    PRIMARY KEY (product_id),
    KEY idx_products_status_category_created (status, category_id, created_at),
    KEY idx_products_seller_created (seller_id, created_at),
    KEY idx_products_category (category_id),
    CONSTRAINT chk_products_price CHECK (price >= 0),
    CONSTRAINT chk_products_title CHECK (CHAR_LENGTH(TRIM(title)) > 0),
    CONSTRAINT fk_products_seller FOREIGN KEY (seller_id)
        REFERENCES users (user_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_products_category FOREIGN KEY (category_id)
        REFERENCES categories (category_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE = InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci
  COMMENT = '单件二手商品';

-- 4. 商品图片。只保存图片地址或相对路径，不保存图片二进制内容。
-- 展示时按 sort_order、image_id 排序；同一排列序号允许多张图片。
CREATE TABLE IF NOT EXISTS product_images (
    image_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    product_id BIGINT UNSIGNED NOT NULL,
    image_url VARCHAR(1024) NOT NULL,
    sort_order SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (image_id),
    KEY idx_product_images_product_sort (product_id, sort_order, image_id),
    CONSTRAINT chk_product_images_url CHECK (CHAR_LENGTH(TRIM(image_url)) > 0),
    CONSTRAINT fk_product_images_product FOREIGN KEY (product_id)
        REFERENCES products (product_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci
  COMMENT = '商品图片及展示顺序';

-- 5. 订单。一个订单购买一件商品，卖家通过 products.seller_id 查询。
-- deal_price、product_title 为下单时的快照，不随商品后续编辑而改变。
-- pending：待交付；completed：已完成；cancelled：已取消。
-- active_product_id 由数据库计算：唯一索引阻止同一商品存在多个有效订单，
-- 已取消订单的该列为 NULL，因此允许保留取消历史并再次下单。
-- 下单仍必须在事务中锁定商品，检查在售且买家不是卖家，再同时更新商品、
-- 订单及日志。外键和此唯一索引不能代替这些跨表业务检查。
-- 完成/取消订单时，需要在同一 UPDATE 语句中设置状态及对应终结时间。
CREATE TABLE IF NOT EXISTS orders (
    order_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    product_id BIGINT UNSIGNED NOT NULL,
    buyer_id BIGINT UNSIGNED NOT NULL,
    deal_price DECIMAL(10, 2) NOT NULL,
    product_title VARCHAR(120) NOT NULL,
    status ENUM('pending', 'completed', 'cancelled') NOT NULL DEFAULT 'pending',
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    completed_at DATETIME NULL,
    cancelled_at DATETIME NULL,
    active_product_id BIGINT UNSIGNED GENERATED ALWAYS AS (
        CASE WHEN status IN ('pending', 'completed') THEN product_id ELSE NULL END
    ) STORED,

    PRIMARY KEY (order_id),
    UNIQUE KEY uk_orders_active_product (active_product_id),
    KEY idx_orders_product_created (product_id, created_at),
    KEY idx_orders_buyer_status_created (buyer_id, status, created_at),
    CONSTRAINT chk_orders_deal_price CHECK (deal_price >= 0),
    CONSTRAINT chk_orders_product_title CHECK (CHAR_LENGTH(TRIM(product_title)) > 0),
    CONSTRAINT chk_orders_terminal_time CHECK (
        (status = 'pending' AND completed_at IS NULL AND cancelled_at IS NULL)
        OR (status = 'completed' AND completed_at IS NOT NULL AND cancelled_at IS NULL)
        OR (status = 'cancelled' AND completed_at IS NULL AND cancelled_at IS NOT NULL)
    ),
    CONSTRAINT fk_orders_product FOREIGN KEY (product_id)
        REFERENCES products (product_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_orders_buyer FOREIGN KEY (buyer_id)
        REFERENCES users (user_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE = InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci
  COMMENT = '单件商品订单及成交快照';

-- 6. 订单状态日志。首次创建订单的 from_status 为 NULL。
-- 后端需校验操作人的权限和合法状态迁移，并在订单事务中写入日志。
CREATE TABLE IF NOT EXISTS order_status_logs (
    log_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_id BIGINT UNSIGNED NOT NULL,
    actor_id BIGINT UNSIGNED NOT NULL,
    from_status ENUM('pending', 'completed', 'cancelled') NULL,
    to_status ENUM('pending', 'completed', 'cancelled') NOT NULL,
    remark VARCHAR(255) NULL,
    changed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (log_id),
    KEY idx_order_status_logs_order_changed (order_id, changed_at, log_id),
    KEY idx_order_status_logs_actor (actor_id),
    CONSTRAINT chk_order_status_logs_change CHECK (
        from_status IS NULL OR from_status <> to_status
    ),
    CONSTRAINT fk_order_status_logs_order FOREIGN KEY (order_id)
        REFERENCES orders (order_id) ON DELETE RESTRICT ON UPDATE RESTRICT,
    CONSTRAINT fk_order_status_logs_actor FOREIGN KEY (actor_id)
        REFERENCES users (user_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE = InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci
  COMMENT = '订单状态变更历史';

-- 7. 收藏。联合主键保证同一用户不能重复收藏同一商品。
CREATE TABLE IF NOT EXISTS favorites (
    user_id BIGINT UNSIGNED NOT NULL,
    product_id BIGINT UNSIGNED NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (user_id, product_id),
    KEY idx_favorites_product (product_id),
    CONSTRAINT fk_favorites_user FOREIGN KEY (user_id)
        REFERENCES users (user_id) ON DELETE CASCADE ON UPDATE RESTRICT,
    CONSTRAINT fk_favorites_product FOREIGN KEY (product_id)
        REFERENCES products (product_id) ON DELETE CASCADE ON UPDATE RESTRICT
) ENGINE = InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci
  COMMENT = '用户收藏的商品';

-- 8. 交易评价。首版一个订单只能由买家评价一次，评价人通过订单查询。
-- 后端必须验证：订单已完成，且当前登录用户为 orders.buyer_id。
-- 此处外键只能保证订单存在，不能保证上述业务条件。
CREATE TABLE IF NOT EXISTS reviews (
    review_id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    order_id BIGINT UNSIGNED NOT NULL,
    rating TINYINT UNSIGNED NOT NULL,
    content TEXT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (review_id),
    UNIQUE KEY uk_reviews_order (order_id),
    CONSTRAINT chk_reviews_rating CHECK (rating BETWEEN 1 AND 5),
    CONSTRAINT fk_reviews_order FOREIGN KEY (order_id)
        REFERENCES orders (order_id) ON DELETE RESTRICT ON UPDATE RESTRICT
) ENGINE = InnoDB
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci
  COMMENT = '买家对已完成交易的评价';
