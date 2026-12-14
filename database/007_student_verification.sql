-- MySQL 8.4 | 先导入 001–006。只保存已经核验的绑定，不在 users 中存验证码或学校密码。
SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

DELIMITER $$
DROP PROCEDURE IF EXISTS _cm_migrate_007_student_verification$$
CREATE PROCEDURE _cm_migrate_007_student_verification()
BEGIN
    DECLARE existing_columns INT;
    DECLARE marked_columns INT;
    IF NOT (DATABASE() <=> 'campus_market')
       OR NOT EXISTS (SELECT 1 FROM information_schema.tables
                      WHERE table_schema=DATABASE() AND table_name='users' AND engine='InnoDB')
       OR NOT EXISTS (SELECT 1 FROM information_schema.routines
                      WHERE routine_schema=DATABASE() AND routine_name='sp_review_order'
                        AND routine_type='PROCEDURE')
       OR (SELECT COUNT(*) FROM information_schema.views
           WHERE table_schema=DATABASE() AND table_name IN ('v_seller_ratings','v_wallet_ledger')) <> 2 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Run migrations 001 through 006 before 007';
    END IF;

    SELECT COUNT(*), COUNT(CASE WHEN column_comment LIKE 'CM007 %' THEN 1 END)
      INTO existing_columns, marked_columns
      FROM information_schema.columns
     WHERE table_schema=DATABASE() AND table_name='users'
       AND column_name IN ('student_id','school_email','is_verified','verification_method','verified_at');

    IF existing_columns=0 THEN
        -- 同一个 ALTER 添加所有列、索引和约束。原账号自动得到未认证状态。
        ALTER TABLE users
            ADD COLUMN student_id VARCHAR(30) NULL COMMENT 'CM007 经校方核验的学号',
            ADD COLUMN school_email VARCHAR(100) NULL COMMENT 'CM007 已验证的校园邮箱',
            ADD COLUMN is_verified BOOLEAN NOT NULL DEFAULT FALSE COMMENT 'CM007 已通过平台认证',
            ADD COLUMN verification_method ENUM('email','sso') NULL COMMENT 'CM007 认证方式',
            ADD COLUMN verified_at DATETIME NULL COMMENT 'CM007 最近一次认证成功时间',
            ADD UNIQUE KEY uk_users_student_id (student_id),
            ADD UNIQUE KEY uk_users_school_email (school_email),
            ADD CONSTRAINT chk_users_verification CHECK (
                (is_verified=0 AND verification_method IS NULL AND verified_at IS NULL
                    AND student_id IS NULL AND school_email IS NULL)
                OR
                (is_verified=1 AND verification_method IS NOT NULL AND verified_at IS NOT NULL
                    AND ((verification_method='email' AND school_email IS NOT NULL AND student_id IS NULL)
                      OR (verification_method='sso' AND student_id IS NOT NULL)))
            ),
            ADD CONSTRAINT chk_users_student_id CHECK (
                student_id IS NULL OR REGEXP_LIKE(student_id, '^[^[:space:]]+$')
            ),
            ADD CONSTRAINT chk_users_school_email CHECK (
                school_email IS NULL OR REGEXP_LIKE(school_email, '^[^@[:space:]]+@[^@[:space:]]+$')
            );
    ELSEIF marked_columns<>5 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='007 found conflicting users columns. Inspect SHOW CREATE TABLE users';
    END IF;
    -- 重跑时不重写现有认证或修补未知结构。用 check_marketplace.sql 复核索引和约束。
END$$
CALL _cm_migrate_007_student_verification()$$
DROP PROCEDURE IF EXISTS _cm_migrate_007_student_verification$$
DELIMITER ;
