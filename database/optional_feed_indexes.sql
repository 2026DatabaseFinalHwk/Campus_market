-- 001～017 之后可选。请先 USE 目标库，在低峰执行。不会修改数据或改变 READY 判断。
-- 长期保留的读优化有额外写入、存储开销，先用 verify_performance.py 在独立库评估。
DELIMITER $$
DROP PROCEDURE IF EXISTS _cm_add_feed_indexes$$
CREATE PROCEDURE _cm_add_feed_indexes()
BEGIN
    IF NOT EXISTS (SELECT 1 FROM information_schema.columns
            WHERE table_schema=DATABASE() AND table_name='products' AND column_name='moderation_reason')
       OR NOT EXISTS (SELECT 1 FROM information_schema.columns
            WHERE table_schema=DATABASE() AND table_name='orders' AND column_name='delivered_at') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Select an upgraded Campus Market database first';
    END IF;
    -- 同名但顺序或方向不同的索引需要人工核查，避免静默跳过或删除现有索引。
    IF EXISTS (
        SELECT index_name FROM information_schema.statistics
         WHERE table_schema=DATABASE() AND table_name='products'
           AND index_name IN ('idx_products_latest','idx_products_price')
         GROUP BY index_name
        HAVING GROUP_CONCAT(CONCAT(column_name,':',collation) ORDER BY seq_in_index)
               <> IF(index_name='idx_products_latest','status:A,created_at:D,product_id:D',
                      'status:A,price:D,created_at:D,product_id:D')
            OR MIN(is_visible)='NO' OR MIN(non_unique)=0
    ) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Existing feed index differs; inspect SHOW INDEX FROM products';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.statistics WHERE table_schema=DATABASE()
               AND table_name='products' AND index_name='idx_products_latest') THEN
        ALTER TABLE products ADD INDEX idx_products_latest (status,created_at DESC,product_id DESC);
    END IF;
    IF NOT EXISTS (SELECT 1 FROM information_schema.statistics WHERE table_schema=DATABASE()
               AND table_name='products' AND index_name='idx_products_price') THEN
        ALTER TABLE products ADD INDEX idx_products_price (status,price DESC,created_at DESC,product_id DESC);
    END IF;
END$$
CALL _cm_add_feed_indexes()$$
DROP PROCEDURE _cm_add_feed_indexes$$
DELIMITER ;
