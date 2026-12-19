-- 在 008 之后运行。新增列不回填历史订单的交易地点或截止时间。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

DELIMITER $$
DROP PROCEDURE IF EXISTS _cm_009_fields$$
CREATE PROCEDURE _cm_009_fields()
BEGIN
    DECLARE existing_cols INT;
    DECLARE marked_cols INT;
    IF DATABASE() <> 'campus_market'
       OR NOT EXISTS (SELECT 1 FROM information_schema.tables
            WHERE table_schema = DATABASE() AND table_name='order_messages'
              AND table_comment LIKE 'CM008 %') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Finish migrations 001-008 before 009';
    END IF;

    SELECT COUNT(*), COUNT(CASE WHEN column_comment LIKE 'CM009 %' THEN 1 END)
      INTO existing_cols, marked_cols
      FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='users'
       AND column_name IN ('avatar_url','campus','bio','session_version','is_suspended');
    IF existing_cols=0 THEN
        ALTER TABLE users
          ADD COLUMN avatar_url VARCHAR(1024) NULL COMMENT 'CM009 本站头像',
          ADD COLUMN campus VARCHAR(20) NULL COMMENT 'CM009 常用校区',
          ADD COLUMN bio VARCHAR(200) NULL COMMENT 'CM009 简介',
          ADD COLUMN session_version INT UNSIGNED NOT NULL DEFAULT 1 COMMENT 'CM009 登录版本',
          ADD COLUMN is_suspended BOOLEAN NOT NULL DEFAULT FALSE COMMENT 'CM009 账号停用',
          ADD CONSTRAINT chk_users_suspended CHECK (is_suspended IN (0,1));
    ELSEIF existing_cols<>5 OR marked_cols<>5 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='009 found conflicting users fields';
    END IF;

    SELECT COUNT(*), COUNT(CASE WHEN column_comment LIKE 'CM009 %' THEN 1 END)
      INTO existing_cols, marked_cols
      FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='products'
       AND column_name IN ('item_condition','original_price','negotiable','meetup_location','moderation_reason');
    IF existing_cols=0 THEN
        ALTER TABLE products
          ADD COLUMN item_condition VARCHAR(20) NULL COMMENT 'CM009 成色',
          ADD COLUMN original_price DECIMAL(10,2) NULL COMMENT 'CM009 原购入价',
          ADD COLUMN negotiable BOOLEAN NOT NULL DEFAULT FALSE COMMENT 'CM009 接受议价',
          ADD COLUMN meetup_location VARCHAR(100) NULL COMMENT 'CM009 公开面交地点',
          ADD COLUMN moderation_reason VARCHAR(255) NULL COMMENT 'CM009 管理下架原因',
          ADD CONSTRAINT chk_product_condition CHECK (item_condition IS NULL OR
             item_condition IN ('全新','几乎全新','轻微使用痕迹','明显使用痕迹','需维修')),
          ADD CONSTRAINT chk_original_price CHECK (original_price IS NULL OR original_price>=0),
          ADD CONSTRAINT chk_negotiable CHECK (negotiable IN (0,1)),
          ADD CONSTRAINT chk_product_moderation CHECK (moderation_reason IS NULL OR status='offline');
    ELSEIF existing_cols<>5 OR marked_cols<>5 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='009 found conflicting products fields';
    END IF;

    SELECT COUNT(*), COUNT(CASE WHEN column_comment LIKE 'CM009 %' THEN 1 END)
      INTO existing_cols, marked_cols
      FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='orders'
       AND column_name IN ('expires_at','campus_snapshot','category_snapshot','meetup_snapshot');
    IF existing_cols=0 THEN
        ALTER TABLE orders
          ADD COLUMN expires_at DATETIME NULL COMMENT 'CM009 待交付期限，旧订单不追溯',
          ADD COLUMN campus_snapshot VARCHAR(20) NULL COMMENT 'CM009 交易校区快照',
          ADD COLUMN category_snapshot VARCHAR(50) NULL COMMENT 'CM009 交易分类快照',
          ADD COLUMN meetup_snapshot VARCHAR(100) NULL COMMENT 'CM009 面交地点快照',
          ADD KEY idx_order_expiry (status,expires_at,order_id);
    ELSEIF existing_cols<>4 OR marked_cols<>4 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='009 found conflicting orders fields';
    END IF;
END$$
CALL _cm_009_fields()$$
DROP PROCEDURE IF EXISTS _cm_009_fields$$

CREATE TRIGGER IF NOT EXISTS trg_orders_capture_delivery
BEFORE INSERT ON orders FOR EACH ROW
BEGIN
    DECLARE v_text TEXT;
    DECLARE v_campus VARCHAR(20);
    DECLARE v_category VARCHAR(50);
    DECLARE v_location VARCHAR(100);
    SELECT REPLACE(p.description,CONCAT(CHAR(13),CHAR(10)),CHAR(10)), c.category_name, p.meetup_location
      INTO v_text, v_category, v_location
      FROM products p JOIN categories c ON c.category_id=p.category_id WHERE p.product_id=NEW.product_id;
    SET v_campus = CASE WHEN SUBSTRING_INDEX(v_text,CONCAT(CHAR(10),CHAR(10)),-1)
            IN ('交易校区：南校园','交易校区：北校园','交易校区：东校园','交易校区：珠海校区','交易校区：深圳校区')
            AND LOCATE(CONCAT(CHAR(10),CHAR(10)), v_text)>0
        THEN SUBSTRING_INDEX(v_text,'交易校区：',-1) ELSE '未标注' END;
    SET NEW.category_snapshot=v_category, NEW.campus_snapshot=v_campus,
        NEW.meetup_snapshot=v_location, NEW.expires_at=DATE_ADD(NEW.created_at,INTERVAL 48 HOUR);
END$$

CREATE TRIGGER IF NOT EXISTS trg_orders_lock_delivery
BEFORE UPDATE ON orders FOR EACH ROW
BEGIN
    IF NOT (CAST(NEW.campus_snapshot AS BINARY) <=> CAST(OLD.campus_snapshot AS BINARY))
       OR NOT (CAST(NEW.category_snapshot AS BINARY) <=> CAST(OLD.category_snapshot AS BINARY))
       OR NOT (CAST(NEW.meetup_snapshot AS BINARY) <=> CAST(OLD.meetup_snapshot AS BINARY)) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Order delivery snapshot cannot be changed';
    END IF;
END$$
DELIMITER ;
