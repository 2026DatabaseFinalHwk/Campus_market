-- 只读检查。升级前后都可以运行，只统计项目约定的对象，不读取用户数据。
USE campus_market;

WITH base_objects AS (
    SELECT COUNT(*) AS base_tables,
           COUNT(CASE WHEN table_name IN ('users','categories','products','product_images',
                 'orders','order_status_logs','favorites','reviews') THEN 1 END) AS core_count
    FROM information_schema.tables
    WHERE table_schema=DATABASE() AND table_type='BASE TABLE' AND engine='InnoDB'
      AND table_name IN ('users','categories','products','product_images','orders',
          'order_status_logs','favorites','reviews','wallets','payments','wallet_transactions','order_messages')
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
), message_objects AS (
    SELECT
        (SELECT COUNT(*) FROM information_schema.tables
         WHERE table_schema=DATABASE() AND table_name='order_messages') AS message_tables,
        (SELECT COUNT(*) FROM information_schema.tables
         WHERE table_schema=DATABASE() AND table_name='order_messages' AND table_type='BASE TABLE'
           AND engine='InnoDB' AND table_collation='utf8mb4_0900_ai_ci'
           AND table_comment LIKE 'CM008 %') AS valid_message_tables,
        (SELECT COUNT(*) FROM information_schema.columns
         WHERE table_schema=DATABASE() AND table_name='order_messages') AS message_columns,
        (SELECT COUNT(*) FROM information_schema.columns
         WHERE table_schema=DATABASE() AND table_name='order_messages' AND is_nullable='NO'
           AND ((column_name='message_id' AND column_type='bigint unsigned' AND extra='auto_increment')
                OR (column_name IN ('order_id','sender_id') AND column_type='bigint unsigned')
                OR (column_name='content' AND column_type='varchar(500)' AND character_set_name='utf8mb4')
                OR (column_name='created_at' AND column_type='datetime'
                    AND UPPER(column_default) IN ('CURRENT_TIMESTAMP','CURRENT_TIMESTAMP()')))) AS valid_message_columns,
        (SELECT COUNT(*) FROM (
            SELECT index_name FROM information_schema.statistics
            WHERE table_schema=DATABASE() AND table_name='order_messages'
              AND index_name IN ('PRIMARY','idx_messages_order_id')
            GROUP BY index_name
            HAVING MAX(sub_part) IS NULL AND
                ((index_name='PRIMARY' AND COUNT(*)=1 AND MAX(non_unique)=0
                    AND GROUP_CONCAT(column_name ORDER BY seq_in_index)='message_id')
                 OR (index_name='idx_messages_order_id' AND COUNT(*)=2 AND MAX(non_unique)=1
                    AND GROUP_CONCAT(column_name ORDER BY seq_in_index)='order_id,message_id'))
        ) AS message_indexes) AS valid_message_indexes,
        (SELECT COUNT(*) FROM information_schema.key_column_usage
         WHERE constraint_schema=DATABASE() AND table_name='order_messages'
           AND referenced_table_schema=DATABASE() AND ordinal_position=1
           AND ((constraint_name='fk_messages_order' AND column_name='order_id'
                    AND referenced_table_name='orders' AND referenced_column_name='order_id')
                OR (constraint_name='fk_messages_sender' AND column_name='sender_id'
                    AND referenced_table_name='users' AND referenced_column_name='user_id'))) AS valid_message_fks,
        (SELECT COUNT(*) FROM information_schema.referential_constraints
         WHERE constraint_schema=DATABASE() AND table_name='order_messages'
           AND constraint_name IN ('fk_messages_order','fk_messages_sender')
           AND delete_rule='RESTRICT' AND update_rule='RESTRICT') AS valid_message_fk_rules,
        (SELECT COUNT(*) FROM information_schema.table_constraints
         WHERE constraint_schema=DATABASE() AND table_name='order_messages'
           AND constraint_name='chk_messages_content' AND constraint_type='CHECK'
           AND enforced='YES') AS valid_message_checks
), extension_objects AS (
    SELECT
        (SELECT COUNT(*) FROM information_schema.columns
         WHERE table_schema=DATABASE() AND column_comment LIKE 'CM009 %'
           AND ((table_name='users' AND column_name IN ('avatar_url','campus','bio','session_version','is_suspended'))
             OR (table_name='products' AND column_name IN ('item_condition','original_price','negotiable','meetup_location','moderation_reason'))
             OR (table_name='orders' AND column_name IN ('expires_at','campus_snapshot','category_snapshot','meetup_snapshot')))) AS fields_009,
        (SELECT COUNT(*) FROM information_schema.triggers WHERE trigger_schema=DATABASE()
            AND trigger_name IN ('trg_orders_capture_delivery','trg_orders_lock_delivery')) AS delivery_triggers,
        (SELECT COUNT(*) FROM information_schema.triggers WHERE trigger_schema=DATABASE()
            AND trigger_name IN ('trg_protection_log','trg_protection_refund')) AS protection_triggers,
        (SELECT COUNT(*) FROM information_schema.triggers WHERE trigger_schema=DATABASE()
            AND trigger_name='trg_admin_cancel_audit') AS admin_triggers,
        (SELECT COUNT(*) FROM information_schema.routines WHERE routine_schema=DATABASE()
            AND routine_name='sp_purchase_product' AND routine_comment LIKE 'CM013 %') AS purchase_v3
), extra_tables AS (
    SELECT COUNT(*) AS extra_count,
        COUNT(CASE WHEN table_name IN ('inquiry_threads','inquiry_messages','product_offers','order_message_reads')
                    AND table_comment LIKE 'CM010 %' THEN 1 END) AS inbox_tables,
        COUNT(CASE WHEN table_name IN ('product_reports','order_disputes')
                    AND table_comment LIKE 'CM011 %' THEN 1 END) AS protection_tables,
        COUNT(CASE WHEN table_name='admin_actions' AND table_comment LIKE 'CM012 %' THEN 1 END) AS admin_tables
    FROM information_schema.tables
    WHERE table_schema=DATABASE() AND table_type='BASE TABLE' AND engine='InnoDB'
      AND table_name IN ('inquiry_threads','inquiry_messages','product_offers','order_message_reads',
          'product_reports','order_disputes','admin_actions')
), final_objects AS (
    SELECT
        (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE()
             AND table_name='products' AND column_name='campus' AND column_type='varchar(20)'
             AND column_comment LIKE 'CM014 %') AS campus_fields,
        (SELECT COUNT(*) FROM (
            SELECT table_name,index_name FROM information_schema.statistics
             WHERE table_schema=DATABASE() AND index_name IN ('idx_product_campus','idx_order_completed')
             GROUP BY table_name,index_name
             HAVING (table_name='products' AND index_name='idx_product_campus'
                      AND GROUP_CONCAT(column_name ORDER BY seq_in_index)='status,campus,created_at,product_id')
                 OR (table_name='orders' AND index_name='idx_order_completed'
                      AND GROUP_CONCAT(column_name ORDER BY seq_in_index)='status,completed_at')
        ) AS campus_keys) AS campus_indexes,
        (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE()
             AND column_comment LIKE 'CM015 %' AND (table_name,column_name) IN (
                 ('orders','delivered_at'),('order_disputes','post_delivery'),('order_disputes','system_opened'),
                 ('order_disputes','buyer_statement'),('order_disputes','seller_statement'))) AS fulfillment_fields,
        (SELECT COUNT(*) FROM information_schema.table_constraints WHERE constraint_schema=DATABASE()
             AND table_name='products' AND constraint_name='chk_product_visibility' AND enforced='YES') AS visibility_checks,
        (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE()
             AND table_name='product_reports' AND column_name='action' AND column_type LIKE '%''hide''%') AS report_fields,
        (SELECT COUNT(*) FROM information_schema.columns WHERE table_schema=DATABASE()
             AND table_name='product_offers' AND column_name='status' AND column_type LIKE '%''withdrawn''%') AS withdrawal_fields,
        (SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()
             AND table_name='notifications' AND table_type='BASE TABLE' AND engine='InnoDB'
             AND table_comment LIKE 'CM017 %') AS notification_tables
), final_triggers AS (
    SELECT COUNT(CASE WHEN trigger_name='trg_products_legacy_campus' THEN 1 END) AS campus_triggers,
           COUNT(CASE WHEN trigger_name='trg_orders_capture_delivery'
                        AND action_statement LIKE '%p.campus%' THEN 1 END) AS capture_014,
           COUNT(CASE WHEN trigger_name IN ('trg_fulfillment_order','trg_fulfillment_settle',
                    'trg_fulfillment_ledger','trg_fulfillment_refund') THEN 1 END) AS fulfillment_triggers,
           COUNT(CASE WHEN trigger_name='trg_keep_moderated_offline' THEN 1 END) AS report_triggers,
           COUNT(CASE WHEN trigger_name IN ('trg_notify_purchase','trg_notify_order','trg_notify_credit',
                    'trg_notify_report','trg_notify_dispute','trg_notify_resolution','trg_notify_moderation')
                    THEN 1 END) AS notification_triggers
      FROM information_schema.triggers WHERE trigger_schema=DATABASE()
), counts AS (
    SELECT *, procs_v2+triggers_v2+view_count AS logic_count
    FROM base_objects CROSS JOIN wallet_objects CROSS JOIN new_objects
        CROSS JOIN student_columns CROSS JOIN student_keys CROSS JOIN student_rules CROSS JOIN message_objects CROSS JOIN extension_objects CROSS JOIN extra_tables
        CROSS JOIN final_objects CROSS JOIN final_triggers
)
SELECT CASE
    WHEN base_tables=8 AND core_count=8 AND procs_v1+triggers_v1+new_columns+logic_count=0 THEN 'NEED_003'
    WHEN base_tables NOT IN (11,12) THEN 'CHECK_REQUIRED'
    WHEN procs_v1+triggers_v1+new_columns+logic_count=0 THEN 'NEED_004'
    WHEN procs_v1=3 AND triggers_v1=6 AND fields_009=14 AND extra_count=7 AND purchase_v3=0
         AND NOT EXISTS (SELECT 1 FROM information_schema.routines WHERE routine_schema=DATABASE()
                            AND routine_name='sp_purchase_product') THEN 'NEED_013'
    WHEN procs_v1<>4 OR triggers_v1<>6 THEN 'CHECK_REQUIRED'
    WHEN new_columns+tag_checks+logic_count=0 THEN 'BASELINE'
    WHEN valid_columns<>3 OR tag_checks<>2 THEN 'CHECK_REQUIRED'
    WHEN logic_count<>5 THEN 'NEED_006'
    WHEN student_fields+student_indexes+student_checks=0 THEN 'NEED_007'
    WHEN valid_student_fields<>5 OR valid_student_indexes<>2 OR enforced_checks<>3 THEN 'CHECK_REQUIRED'
    WHEN message_tables=0 THEN 'NEED_008'
    WHEN base_tables=12 AND valid_message_tables=1 AND message_columns=5 AND valid_message_columns=5
         AND valid_message_indexes=2 AND valid_message_fks=2 AND valid_message_fk_rules=2
         AND valid_message_checks=1 THEN CASE
        WHEN extra_count<>inbox_tables+protection_tables+admin_tables THEN 'CHECK_REQUIRED'
        -- 014 替换订单快照触发器时若被中断，应直接续跑 014。
        WHEN fields_009=14 AND delivery_triggers=1 AND campus_fields=1 AND purchase_v3=1
             AND NOT EXISTS (SELECT 1 FROM information_schema.triggers
                              WHERE trigger_schema=DATABASE() AND trigger_name='trg_orders_capture_delivery')
             THEN 'NEED_014'
        WHEN fields_009<>14 OR delivery_triggers<>2 THEN 'NEED_009'
        WHEN inbox_tables<>4 THEN 'NEED_010'
        WHEN protection_tables<>2 OR protection_triggers<>2 THEN 'NEED_011'
        WHEN admin_tables<>1 OR admin_triggers<>1 THEN 'NEED_012'
        WHEN purchase_v3<>1 THEN 'NEED_013'
        WHEN campus_fields+campus_triggers+capture_014+campus_indexes<>5 THEN 'NEED_014'
        WHEN fulfillment_fields<>5 OR fulfillment_triggers<>4 THEN 'NEED_015'
        WHEN visibility_checks+report_fields+report_triggers<>3 THEN 'NEED_016'
        WHEN notification_tables+withdrawal_fields+notification_triggers<>9 THEN 'NEED_017'
        ELSE 'READY' END
    ELSE 'CHECK_REQUIRED'
END AS stage, base_tables+extra_count+notification_tables AS base_tables, view_count AS views_found,
    procs_v1+procs_v2 AS procedures_found, triggers_v1+triggers_v2+delivery_triggers+protection_triggers+admin_triggers
        +campus_triggers+fulfillment_triggers+report_triggers+notification_triggers AS triggers_found,
    valid_columns AS columns_v2, tag_checks, valid_student_fields AS columns_007,
    valid_student_indexes AS unique_007, enforced_checks AS checks_007
FROM counts;
