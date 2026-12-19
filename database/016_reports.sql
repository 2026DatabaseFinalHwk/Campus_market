-- 举报成立后隐藏商品展示，保留有效订单的预订或售出状态。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

DELIMITER $$
DROP PROCEDURE IF EXISTS _cm_016_reports$$
CREATE PROCEDURE _cm_016_reports()
BEGIN
    DECLARE action_type VARCHAR(255);
    SELECT column_type INTO action_type FROM information_schema.columns
     WHERE table_schema=DATABASE() AND table_name='product_reports' AND column_name='action';
    IF DATABASE()<>'campus_market' OR action_type IS NULL OR action_type NOT IN (
        'enum(''takedown'',''dismiss'')', 'enum(''takedown'',''dismiss'',''hide'')'
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='016 requires the original product_reports schema';
    END IF;
    IF EXISTS (SELECT 1 FROM information_schema.table_constraints
        WHERE table_schema=DATABASE() AND table_name='products'
          AND constraint_type='CHECK' AND constraint_name='chk_product_moderation') THEN
        ALTER TABLE products
          DROP CHECK chk_product_moderation,
          ADD CONSTRAINT chk_product_visibility CHECK (
              moderation_reason IS NULL OR status IN ('offline','reserved','sold')
          );
    ELSEIF NOT EXISTS (SELECT 1 FROM information_schema.table_constraints
        WHERE table_schema=DATABASE() AND table_name='products' AND enforced='YES'
          AND constraint_type='CHECK' AND constraint_name='chk_product_visibility') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='016 requires the product moderation constraint';
    END IF;
    IF action_type='enum(''takedown'',''dismiss'')' THEN
        ALTER TABLE product_reports MODIFY COLUMN action ENUM('takedown','dismiss','hide') NULL;
    END IF;
END$$
CALL _cm_016_reports()$$
DROP PROCEDURE IF EXISTS _cm_016_reports$$

-- 取消和超时退款均调用原钱包过程。只改变受限商品的回架结果，不干涉结算或退款。
CREATE TRIGGER IF NOT EXISTS trg_keep_moderated_offline
BEFORE UPDATE ON products FOR EACH ROW
BEGIN
    IF OLD.status='reserved' AND NEW.status='on_sale' AND NEW.moderation_reason IS NOT NULL THEN
        SET NEW.status='offline';
    END IF;
END$$
DELIMITER ;
