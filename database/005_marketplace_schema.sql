-- MySQL 8.4 | 在 001–004 的基础上补充钱包开户时间、商品标签与订单标签快照。
-- 先备份，暂停写入后按顺序运行 005、006。DDL 会隐式提交，中断后可重跑本文件。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

DELIMITER $$
DROP PROCEDURE IF EXISTS _cm_migrate_005_marketplace$$
CREATE PROCEDURE _cm_migrate_005_marketplace()
SQL SECURITY INVOKER
BEGIN
    DECLARE v_wallets INT DEFAULT 0;
    DECLARE v_products INT DEFAULT 0;
    DECLARE v_orders INT DEFAULT 0;

    -- 业务表的修改全部放在同一个 CALL 内。即使客户端在出错后继续读文件，
    -- 预检失败也只会执行文件末尾的辅助过程清理，不会继续修改业务表。
    IF NOT (DATABASE() <=> 'campus_market') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='005 refused to run in a different schema';
    END IF;
    IF (SELECT COUNT(*) FROM information_schema.tables
        WHERE table_schema=DATABASE() AND table_type='BASE TABLE' AND engine='InnoDB'
          AND table_name IN ('users','categories','products','product_images','orders',
              'order_status_logs','favorites','reviews','wallets','payments','wallet_transactions')) <> 11
       OR (SELECT COUNT(*) FROM information_schema.routines
           WHERE routine_schema=DATABASE() AND routine_type='PROCEDURE'
             AND routine_name IN ('sp_admin_top_up','sp_purchase_product','sp_complete_order',
                                  'sp_cancel_order')) <> 4
       OR (SELECT COUNT(*) FROM information_schema.triggers
           WHERE trigger_schema=DATABASE()
             AND (trigger_name,event_object_table,action_timing,event_manipulation) IN (
                 ('trg_users_create_wallet','users','AFTER','INSERT'),
                 ('trg_wallet_transactions_no_update','wallet_transactions','BEFORE','UPDATE'),
                 ('trg_wallet_transactions_no_delete','wallet_transactions','BEFORE','DELETE'),
                 ('trg_products_keep_seller','products','BEFORE','UPDATE'),
                 ('trg_orders_keep_snapshot','orders','BEFORE','UPDATE'),
                 ('trg_payments_keep_snapshot','payments','BEFORE','UPDATE'))) <> 6 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='005 requires all 11 InnoDB tables, 4 procedures and 6 triggers from 001-004';
    END IF;

    SELECT COUNT(*) INTO v_wallets FROM information_schema.columns
    WHERE table_schema=DATABASE() AND table_name='wallets' AND column_name='opened_at';
    SELECT COUNT(*) INTO v_products FROM information_schema.columns
    WHERE table_schema=DATABASE() AND table_name='products' AND column_name='listing_tag';
    SELECT COUNT(*) INTO v_orders FROM information_schema.columns
    WHERE table_schema=DATABASE() AND table_name='orders' AND column_name='product_tag_snapshot';

    -- 三个字段均带有迁移标记。遇到同名的自建列或不匹配的约束，先停下核对。
    IF EXISTS (SELECT 1 FROM information_schema.columns
        WHERE table_schema=DATABASE()
          AND (table_name,column_name) IN (('wallets','opened_at'),('products','listing_tag'),
                                          ('orders','product_tag_snapshot'))
          AND (column_comment NOT LIKE 'CM005 %' OR is_nullable<>'YES'
            OR (table_name='wallets' AND (column_type<>'datetime'
                OR extra NOT IN ('','DEFAULT_GENERATED')
                OR (column_default IS NOT NULL
                    AND UPPER(column_default) NOT IN ('CURRENT_TIMESTAMP','CURRENT_TIMESTAMP()'))))
            OR (table_name IN ('products','orders') AND (column_type<>'varchar(50)'
                OR character_set_name<>'utf8mb4' OR column_default IS NOT NULL OR extra<>''))))
       OR (SELECT COUNT(*) FROM information_schema.table_constraints
           WHERE constraint_schema=DATABASE() AND constraint_type='CHECK'
             AND constraint_name IN ('chk_products_tag','chk_orders_tag_snapshot')) <> v_products+v_orders
       OR (SELECT COUNT(*) FROM information_schema.table_constraints
           WHERE constraint_schema=DATABASE() AND constraint_type='CHECK' AND enforced='YES'
             AND table_name='products' AND constraint_name='chk_products_tag') <> v_products
       OR (SELECT COUNT(*) FROM information_schema.table_constraints
           WHERE constraint_schema=DATABASE() AND constraint_type='CHECK' AND enforced='YES'
             AND table_name='orders' AND constraint_name='chk_orders_tag_snapshot') <> v_orders THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='005 found conflicting columns or constraints. Check SHOW CREATE TABLE before retrying';
    END IF;

    -- 分两步设置默认值。历史钱包的开户时间未知，新开户由 004 的触发器自动使用当前时间。
    IF v_wallets=0 THEN
        ALTER TABLE wallets
            ADD COLUMN opened_at DATETIME NULL DEFAULT NULL COMMENT 'CM005 开户时间，历史未知时为空';
    END IF;
    IF EXISTS (SELECT 1 FROM information_schema.columns
               WHERE table_schema=DATABASE() AND table_name='wallets'
                 AND column_name='opened_at' AND column_default IS NULL) THEN
        ALTER TABLE wallets
            MODIFY COLUMN opened_at DATETIME NULL DEFAULT CURRENT_TIMESTAMP
            COMMENT 'CM005 开户时间，历史未知时为空';
    END IF;

    -- 各表的列与对应约束在同一次 ALTER 内添加。标签可选，禁止空串和纯空白。
    IF v_products=0 THEN
        ALTER TABLE products
            ADD COLUMN listing_tag VARCHAR(50) NULL COMMENT 'CM005 商品标签',
            ADD CONSTRAINT chk_products_tag
                CHECK (listing_tag IS NULL OR REGEXP_LIKE(listing_tag,'[^[:space:]]'));
    END IF;
    IF v_orders=0 THEN
        ALTER TABLE orders
            ADD COLUMN product_tag_snapshot VARCHAR(50) NULL COMMENT 'CM005 下单时的商品标签',
            ADD CONSTRAINT chk_orders_tag_snapshot
                CHECK (product_tag_snapshot IS NULL OR REGEXP_LIKE(product_tag_snapshot,'[^[:space:]]'));
    END IF;
END$$
CALL _cm_migrate_005_marketplace()$$
DROP PROCEDURE IF EXISTS _cm_migrate_005_marketplace$$
DELIMITER ;
