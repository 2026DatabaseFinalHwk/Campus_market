-- 只读检查。升级前后都可以运行，只统计项目约定的对象，不读取用户数据。
USE campus_market;

WITH base_objects AS (
    SELECT COUNT(*) AS base_tables,
           COUNT(CASE WHEN table_name IN ('users','categories','products','product_images',
                 'orders','order_status_logs','favorites','reviews') THEN 1 END) AS core_count
    FROM information_schema.tables
    WHERE table_schema=DATABASE() AND table_type='BASE TABLE' AND engine='InnoDB'
      AND table_name IN ('users','categories','products','product_images','orders',
          'order_status_logs','favorites','reviews','wallets','payments','wallet_transactions')
), wallet_objects AS (
    SELECT
        (SELECT COUNT(*) FROM information_schema.routines
         WHERE routine_schema=DATABASE() AND routine_type='PROCEDURE'
           AND routine_name IN ('sp_admin_top_up','sp_purchase_product','sp_complete_order',
                                'sp_cancel_order')) AS procs_v1,
        (SELECT COUNT(*) FROM information_schema.triggers
         WHERE trigger_schema=DATABASE()
           AND trigger_name IN ('trg_users_create_wallet','trg_wallet_transactions_no_update',
               'trg_wallet_transactions_no_delete','trg_products_keep_seller',
               'trg_orders_keep_snapshot','trg_payments_keep_snapshot')) AS triggers_v1
), new_objects AS (
    SELECT
        (SELECT COUNT(*) FROM information_schema.columns
         WHERE table_schema=DATABASE() AND (table_name,column_name) IN (
             ('wallets','opened_at'),('products','listing_tag'),('orders','product_tag_snapshot'))
        ) AS new_columns,
        (SELECT COUNT(*) FROM information_schema.columns
         WHERE table_schema=DATABASE() AND column_comment LIKE 'CM005 %' AND is_nullable='YES'
           AND ((table_name='wallets' AND column_name='opened_at' AND column_type='datetime'
                 AND UPPER(column_default) IN ('CURRENT_TIMESTAMP','CURRENT_TIMESTAMP()'))
                OR ((table_name,column_name) IN (('products','listing_tag'),('orders','product_tag_snapshot'))
                    AND column_type='varchar(50)' AND character_set_name='utf8mb4'))
        ) AS valid_columns,
        (SELECT COUNT(*) FROM information_schema.table_constraints
         WHERE constraint_schema=DATABASE() AND constraint_type='CHECK' AND enforced='YES'
           AND (table_name,constraint_name) IN (('products','chk_products_tag'),
                                                ('orders','chk_orders_tag_snapshot'))) AS tag_checks,
        (SELECT COUNT(*) FROM information_schema.views
         WHERE table_schema=DATABASE() AND table_name IN ('v_seller_ratings','v_wallet_ledger')) AS view_count,
        (SELECT COUNT(*) FROM information_schema.routines
         WHERE routine_schema=DATABASE() AND routine_type='PROCEDURE'
           AND routine_name='sp_review_order') AS procs_v2,
        (SELECT COUNT(*) FROM information_schema.triggers
         WHERE trigger_schema=DATABASE() AND event_object_table='orders' AND action_timing='BEFORE'
           AND (trigger_name,event_manipulation) IN (('trg_orders_capture_tag','INSERT'),
                                                     ('trg_orders_lock_tag','UPDATE'))) AS triggers_v2
), student_columns AS (
    SELECT COUNT(*) AS student_fields,
           COUNT(CASE WHEN column_comment LIKE 'CM007 %' AND
              ((column_name='is_verified' AND column_type='tinyint(1)'
                  AND is_nullable='NO' AND column_default='0') OR
               (is_nullable='YES' AND column_default IS NULL AND
                    ((column_name='student_id' AND column_type='varchar(30)') OR
                     (column_name='school_email' AND column_type='varchar(100)') OR
                     (column_name='verification_method' AND column_type='enum(''email'',''sso'')') OR
                     (column_name='verified_at' AND column_type='datetime'))))
              THEN 1 END) AS valid_student_fields
    FROM information_schema.columns
    WHERE table_schema=DATABASE() AND table_name='users'
      AND column_name IN ('student_id','school_email','is_verified','verification_method','verified_at')
), student_keys AS (
    SELECT COUNT(*) AS student_indexes,
           COUNT(CASE WHEN parts=1 AND non_unique=0 AND prefix_len IS NULL
                        AND index_name=CONCAT('uk_users_',field_name) THEN 1 END) AS valid_student_indexes
    FROM (
        SELECT index_name, COUNT(*) AS parts, MAX(non_unique) AS non_unique,
               MAX(sub_part) AS prefix_len, MAX(column_name) AS field_name
        FROM information_schema.statistics
        WHERE table_schema=DATABASE() AND table_name='users'
          AND index_name IN ('uk_users_student_id','uk_users_school_email')
        GROUP BY index_name
    ) AS indexes_found
), student_rules AS (
    SELECT COUNT(*) AS student_checks, COUNT(CASE WHEN enforced='YES' THEN 1 END) AS enforced_checks
    FROM information_schema.table_constraints
    WHERE constraint_schema=DATABASE() AND table_name='users' AND constraint_type='CHECK'
      AND constraint_name IN ('chk_users_verification','chk_users_student_id','chk_users_school_email')
), counts AS (
    SELECT *, procs_v2+triggers_v2+view_count AS logic_count
    FROM base_objects CROSS JOIN wallet_objects CROSS JOIN new_objects
        CROSS JOIN student_columns CROSS JOIN student_keys CROSS JOIN student_rules
)
SELECT CASE
    WHEN base_tables=8 AND core_count=8 AND procs_v1+triggers_v1+new_columns+logic_count=0 THEN 'NEED_003'
    WHEN base_tables<>11 THEN 'CHECK_REQUIRED'
    WHEN procs_v1+triggers_v1+new_columns+logic_count=0 THEN 'NEED_004'
    WHEN procs_v1<>4 OR triggers_v1<>6 THEN 'CHECK_REQUIRED'
    WHEN new_columns+tag_checks+logic_count=0 THEN 'BASELINE'
    WHEN valid_columns<>3 OR tag_checks<>2 THEN 'CHECK_REQUIRED'
    WHEN logic_count<>5 THEN 'NEED_006'
    WHEN student_fields+student_indexes+student_checks=0 THEN 'NEED_007'
    WHEN valid_student_fields=5 AND valid_student_indexes=2 AND enforced_checks=3 THEN 'READY'
    ELSE 'CHECK_REQUIRED'
END AS stage, base_tables, view_count AS views_found,
    procs_v1+procs_v2 AS procedures_found, triggers_v1+triggers_v2 AS triggers_found,
    valid_columns AS columns_v2, tag_checks, valid_student_fields AS columns_007,
    valid_student_indexes AS unique_007, enforced_checks AS checks_007
FROM counts;
