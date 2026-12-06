-- 公共初始分类（MySQL 8.4），在 001_schema.sql 之后执行。
-- 只补充尚不存在的分类，可重复执行，不覆盖或删除已有分类。
-- 不依赖固定分类编号；业务代码应查询数据库获得 category_id。

SET NAMES utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE campus_market;

START TRANSACTION;

INSERT INTO categories (category_name)
SELECT '教材书籍'
WHERE NOT EXISTS (
    SELECT 1 FROM categories WHERE category_name = '教材书籍'
);

INSERT INTO categories (category_name)
SELECT '数码产品'
WHERE NOT EXISTS (
    SELECT 1 FROM categories WHERE category_name = '数码产品'
);

INSERT INTO categories (category_name)
SELECT '生活用品'
WHERE NOT EXISTS (
    SELECT 1 FROM categories WHERE category_name = '生活用品'
);

INSERT INTO categories (category_name)
SELECT '文体用品'
WHERE NOT EXISTS (
    SELECT 1 FROM categories WHERE category_name = '文体用品'
);

INSERT INTO categories (category_name)
SELECT '其他'
WHERE NOT EXISTS (
    SELECT 1 FROM categories WHERE category_name = '其他'
);

COMMIT;
