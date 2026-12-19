-- 在 013 之后执行。升级期间暂停网站写入。保留已有订单的校区、分类和交付地点快照。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

DELIMITER $$
DROP PROCEDURE IF EXISTS _cm_014_campus$$
CREATE PROCEDURE _cm_014_campus()
BEGIN
    DECLARE v_suffix VARCHAR(160);
    IF DATABASE() <> 'campus_market' OR NOT EXISTS (
        SELECT 1 FROM information_schema.routines
        WHERE routine_schema=DATABASE() AND routine_name='sp_purchase_product'
          AND routine_comment LIKE 'CM013 %'
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Finish migrations 001-013 before 014';
    END IF;

    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
          WHERE table_schema=DATABASE() AND table_name='products' AND column_name='campus') THEN
        ALTER TABLE products
          ADD COLUMN campus VARCHAR(20) NULL COMMENT 'CM014 交易校区',
          ADD CONSTRAINT chk_product_campus CHECK (
            campus IS NULL OR campus IN ('南校园','北校园','东校园','珠海校区','深圳校区')),
          ADD INDEX idx_product_campus (status, campus, created_at, product_id);
    ELSEIF NOT EXISTS (SELECT 1 FROM information_schema.columns
          WHERE table_schema=DATABASE() AND table_name='products' AND column_name='campus'
            AND column_type='varchar(20)' AND column_comment LIKE 'CM014 %') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='014 found conflicting products.campus';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.statistics
          WHERE table_schema=DATABASE() AND table_name='orders' AND index_name='idx_order_completed') THEN
        ALTER TABLE orders ADD INDEX idx_order_completed (status, completed_at);
    END IF;

    -- 仅拆除旧前端在最后单独附加的校区段落。正文中的地名、原有换行、修改时间须保留。
    SET v_suffix = CONCAT('(',CHAR(13),'?',CHAR(10),'){2}交易校区：',
                          '(南校园|北校园|东校园|珠海校区|深圳校区)[[:space:]]*$');
    UPDATE products SET
        campus=REGEXP_REPLACE(SUBSTRING_INDEX(description,'交易校区：',-1),'[[:space:]]+$',''),
        description=REGEXP_REPLACE(description,v_suffix,''),
        updated_at=updated_at
    WHERE campus IS NULL AND REGEXP_LIKE(description,v_suffix)
      AND CHAR_LENGTH(TRIM(REGEXP_REPLACE(description,v_suffix,'')))>0;
END$$
CALL _cm_014_campus()$$
DROP PROCEDURE IF EXISTS _cm_014_campus$$

-- 兼容仍在写入老格式描述的种子脚本。正常发布直接写入 campus，无需解析。
CREATE TRIGGER IF NOT EXISTS trg_products_legacy_campus
BEFORE INSERT ON products FOR EACH ROW
BEGIN
    DECLARE v_suffix VARCHAR(160);
    IF NEW.campus IS NULL THEN
        SET v_suffix = CONCAT('(',CHAR(13),'?',CHAR(10),'){2}交易校区：',
                              '(南校园|北校园|东校园|珠海校区|深圳校区)[[:space:]]*$');
        IF REGEXP_LIKE(NEW.description,v_suffix)
           AND CHAR_LENGTH(TRIM(REGEXP_REPLACE(NEW.description,v_suffix,'')))>0 THEN
            SET NEW.campus=REGEXP_REPLACE(SUBSTRING_INDEX(NEW.description,'交易校区：',-1),'[[:space:]]+$','');
            SET NEW.description=REGEXP_REPLACE(NEW.description,v_suffix,'');
        END IF;
    END IF;
END$$

-- 替换 009 的描述解析。未填校区的新订单固定为“未标注”，旧订单的 NULL 仍由查询兜底。
DROP TRIGGER IF EXISTS trg_orders_capture_delivery$$
CREATE TRIGGER trg_orders_capture_delivery
BEFORE INSERT ON orders FOR EACH ROW
BEGIN
    DECLARE v_campus VARCHAR(20);
    DECLARE v_category VARCHAR(50);
    DECLARE v_location VARCHAR(100);
    SELECT p.campus,c.category_name,p.meetup_location
      INTO v_campus,v_category,v_location
      FROM products p JOIN categories c ON c.category_id=p.category_id
      WHERE p.product_id=NEW.product_id;
    SET NEW.category_snapshot=v_category, NEW.campus_snapshot=COALESCE(v_campus,'未标注'),
        NEW.meetup_snapshot=v_location, NEW.expires_at=DATE_ADD(NEW.created_at,INTERVAL 48 HOUR);
END$$
DELIMITER ;
