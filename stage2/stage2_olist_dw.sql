CREATE DATABASE IF NOT EXISTS olist_dw;
USE olist_dw;

-- جداول الأبعاد (Dimensions)
CREATE TABLE IF NOT EXISTS dim_customers (
    customer_key INT AUTO_INCREMENT PRIMARY KEY,
    customer_id VARCHAR(50),
    customer_unique_id VARCHAR(50),
    customer_zip_code_prefix VARCHAR(10),
    customer_city VARCHAR(100),
    customer_state VARCHAR(5)
);

CREATE TABLE IF NOT EXISTS dim_products (
    product_key INT AUTO_INCREMENT PRIMARY KEY,
    product_id VARCHAR(50),
    product_category_name VARCHAR(150),
    product_category_name_english VARCHAR(150),
    product_name_length INT,
    product_description_length INT,
    product_photos_qty INT,
    product_weight_g INT,
    product_length_cm INT,
    product_height_cm INT,
    product_width_cm INT
);

CREATE TABLE IF NOT EXISTS dim_sellers (
    seller_key INT AUTO_INCREMENT PRIMARY KEY,
    seller_id VARCHAR(50),
    seller_zip_code_prefix VARCHAR(10),
    seller_city VARCHAR(100),
    seller_state VARCHAR(5)
);

CREATE TABLE IF NOT EXISTS dim_date (
    date_key INT PRIMARY KEY,
    full_date DATE,
    day INT,
    month INT,
    month_name VARCHAR(20),
    quarter INT,
    year INT
);

-- جداول الحقائق (Facts)
CREATE TABLE IF NOT EXISTS fact_orders (
    order_key INT AUTO_INCREMENT PRIMARY KEY,
    order_id VARCHAR(50),
    customer_key INT,
    date_key INT,
    purchase_date DATETIME,
    approved_date DATETIME,
    carrier_date DATETIME,
    delivered_date DATETIME,
    estimated_delivery_date DATETIME,
    order_status VARCHAR(30),
    average_review_score DECIMAL(3,2),
    review_count INT,
    has_negative_review TINYINT,
    total_price DECIMAL(12,2),
    total_freight DECIMAL(12,2),
    total_order_value DECIMAL(12,2),
    UNIQUE KEY unique_order (order_id)
);

CREATE TABLE IF NOT EXISTS fact_order_items (
    order_item_key INT AUTO_INCREMENT PRIMARY KEY,
    order_id VARCHAR(50),
    order_item_id INT,
    customer_key INT,
    product_key INT,
    seller_key INT,
    date_key INT,
    order_status VARCHAR(30),
    price DECIMAL(12,2),
    freight_value DECIMAL(12,2),
    UNIQUE KEY unique_order_item (order_id, order_item_id)
);

-- إزالة أي جدول ملخص قديم بعد دمجه في fact_orders
DROP TABLE IF EXISTS order_reviews_summary;
USE olist_dw;
SET SQL_SAFE_UPDATES = 0;
SET FOREIGN_KEY_CHECKS = 0;

-- 1. تعبئة dim_customers
TRUNCATE TABLE dim_customers;
INSERT IGNORE INTO dim_customers (
    customer_id,
    customer_unique_id,
    customer_zip_code_prefix,
    customer_city,
    customer_state
)
SELECT DISTINCT
    NULLIF(REPLACE(TRIM(customer_id), '\r', ''), ''),
    NULLIF(REPLACE(TRIM(customer_unique_id), '\r', ''), ''),
    NULLIF(REPLACE(TRIM(customer_zip_code_prefix), '\r', ''), ''),
    NULLIF(REPLACE(TRIM(customer_city), '\r', ''), ''),
    NULLIF(REPLACE(TRIM(customer_state), '\r', ''), '')
FROM olist_raw.customers
WHERE REPLACE(TRIM(customer_id), '\r', '') <> '';

-- 2. تعبئة dim_products مع الترجمة الإنجليزية
TRUNCATE TABLE dim_products;
INSERT IGNORE INTO dim_products (
    product_id,
    product_category_name,
    product_category_name_english,
    product_name_length,
    product_description_length,
    product_photos_qty,
    product_weight_g,
    product_length_cm,
    product_height_cm,
    product_width_cm
)
SELECT DISTINCT
    NULLIF(REPLACE(TRIM(p.product_id), '\r', ''), ''),
    NULLIF(REPLACE(TRIM(p.product_category_name), '\r', ''), ''),
    NULLIF(REPLACE(TRIM(t.product_category_name_english), '\r', ''), ''),
    p.product_name_lenght,
    p.product_description_lenght,
    p.product_photos_qty,
    p.product_weight_g,
    p.product_length_cm,
    p.product_height_cm,
    p.product_width_cm
FROM olist_raw.products p
LEFT JOIN olist_raw.category_translation t
    ON REPLACE(TRIM(p.product_category_name), '\r', '') = REPLACE(TRIM(t.product_category_name), '\r', '')
WHERE REPLACE(TRIM(p.product_id), '\r', '') <> '';

-- 3. تعبئة dim_sellers
TRUNCATE TABLE dim_sellers;
INSERT IGNORE INTO dim_sellers (
    seller_id,
    seller_zip_code_prefix,
    seller_city,
    seller_state
)
SELECT DISTINCT
    NULLIF(REPLACE(TRIM(seller_id), '\r', ''), ''),
    NULLIF(REPLACE(TRIM(seller_zip_code_prefix), '\r', ''), ''),
    NULLIF(REPLACE(TRIM(seller_city), '\r', ''), ''),
    NULLIF(REPLACE(TRIM(seller_state), '\r', ''), '')
FROM olist_raw.sellers
WHERE REPLACE(TRIM(seller_id), '\r', '') <> '';

-- 4. تعبئة dim_date
TRUNCATE TABLE dim_date;
INSERT IGNORE INTO dim_date (
    date_key,
    full_date,
    day,
    month,
    month_name,
    quarter,
    year
)
SELECT DISTINCT
    DATE_FORMAT(dt, '%Y%m%d') + 0,
    DATE(dt),
    DAY(dt),
    MONTH(dt),
    MONTHNAME(dt),
    QUARTER(dt),
    YEAR(dt)
FROM (
    SELECT STR_TO_DATE(NULLIF(REPLACE(TRIM(order_purchase_timestamp), '\r', ''), ''), '%Y-%m-%d %H:%i:%s') AS dt
    FROM olist_raw.orders
) src
WHERE dt IS NOT NULL;

-- 5. ملخص التقييمات لكل طلب
DROP TEMPORARY TABLE IF EXISTS tmp_reviews_summary;
CREATE TEMPORARY TABLE tmp_reviews_summary AS
SELECT
    REPLACE(TRIM(order_id), '\r', '') AS order_id,
    AVG(CAST(NULLIF(REPLACE(TRIM(review_score), '\r', ''), '') AS UNSIGNED)) AS average_review_score,
    COUNT(*) AS review_count,
    MAX(CASE
        WHEN CAST(NULLIF(REPLACE(TRIM(review_score), '\r', ''), '') AS UNSIGNED) <= 2 THEN 1
        ELSE 0
    END) AS has_negative_review
FROM olist_raw.order_reviews
WHERE REPLACE(TRIM(order_id), '\r', '') <> ''
GROUP BY REPLACE(TRIM(order_id), '\r', '');

-- 6. تعبئة fact_orders دفعة واحدة نظيفة
TRUNCATE TABLE fact_orders;
INSERT IGNORE INTO fact_orders (
    order_id,
    customer_key,
    date_key,
    purchase_date,
    approved_date,
    carrier_date,
    delivered_date,
    estimated_delivery_date,
    order_status,
    average_review_score,
    review_count,
    has_negative_review,
    total_price,
    total_freight,
    total_order_value
)
SELECT
    REPLACE(TRIM(o.order_id), '\r', ''),
    c.customer_key,
    DATE_FORMAT(
        STR_TO_DATE(NULLIF(REPLACE(TRIM(o.order_purchase_timestamp), '\r', ''), ''), '%Y-%m-%d %H:%i:%s'),
        '%Y%m%d'
    ) + 0,
    STR_TO_DATE(NULLIF(REPLACE(TRIM(o.order_purchase_timestamp), '\r', ''), ''), '%Y-%m-%d %H:%i:%s'),
    STR_TO_DATE(NULLIF(REPLACE(TRIM(o.order_approved_at), '\r', ''), ''), '%Y-%m-%d %H:%i:%s'),
    STR_TO_DATE(NULLIF(REPLACE(TRIM(o.order_delivered_carrier_date), '\r', ''), ''), '%Y-%m-%d %H:%i:%s'),
    STR_TO_DATE(NULLIF(REPLACE(TRIM(o.order_delivered_customer_date), '\r', ''), ''), '%Y-%m-%d %H:%i:%s'),
    STR_TO_DATE(NULLIF(REPLACE(TRIM(o.order_estimated_delivery_date), '\r', ''), ''), '%Y-%m-%d %H:%i:%s'),
    NULLIF(REPLACE(TRIM(o.order_status), '\r', ''), ''),
    r.average_review_score,
    COALESCE(r.review_count, 0),
    COALESCE(r.has_negative_review, 0),
    COALESCE(i.total_price, 0),
    COALESCE(i.total_freight, 0),
    COALESCE(i.total_price, 0) + COALESCE(i.total_freight, 0)
FROM olist_raw.orders o
LEFT JOIN dim_customers c
    ON REPLACE(TRIM(o.customer_id), '\r', '') = c.customer_id
LEFT JOIN tmp_reviews_summary r
    ON REPLACE(TRIM(o.order_id), '\r', '') = r.order_id
LEFT JOIN (
    SELECT
        REPLACE(TRIM(order_id), '\r', '') AS order_id,
        SUM(CAST(NULLIF(REPLACE(TRIM(price), '\r', ''), '') AS DECIMAL(10,2))) AS total_price,
        SUM(CAST(NULLIF(REPLACE(TRIM(freight_value), '\r', ''), '') AS DECIMAL(10,2))) AS total_freight
    FROM olist_raw.order_items
    GROUP BY REPLACE(TRIM(order_id), '\r', '')
) i
    ON REPLACE(TRIM(o.order_id), '\r', '') = i.order_id;

-- 7. تعبئة fact_order_items دفعة واحدة نظيفة
TRUNCATE TABLE fact_order_items;
INSERT IGNORE INTO fact_order_items (
    order_id,
    order_item_id,
    customer_key,
    product_key,
    seller_key,
    date_key,
    order_status,
    price,
    freight_value
)
SELECT
    REPLACE(TRIM(oi.order_id), '\r', ''),
    oi.order_item_id,
    c.customer_key,
    p.product_key,
    s.seller_key,
    d.date_key,
    NULLIF(REPLACE(TRIM(o.order_status), '\r', ''), ''),
    oi.price,
    oi.freight_value
FROM olist_raw.order_items oi
JOIN olist_raw.orders o
    ON REPLACE(TRIM(oi.order_id), '\r', '') = REPLACE(TRIM(o.order_id), '\r', '')
LEFT JOIN dim_customers c
    ON REPLACE(TRIM(o.customer_id), '\r', '') = c.customer_id
LEFT JOIN dim_products p
    ON REPLACE(TRIM(oi.product_id), '\r', '') = p.product_id
LEFT JOIN dim_sellers s
    ON REPLACE(TRIM(oi.seller_id), '\r', '') = s.seller_id
LEFT JOIN dim_date d
    ON DATE(STR_TO_DATE(NULLIF(REPLACE(TRIM(o.order_purchase_timestamp), '\r', ''), ''), '%Y-%m-%d %H:%i:%s')) = d.full_date;

SET FOREIGN_KEY_CHECKS = 1;
SET SQL_SAFE_UPDATES = 1;
USE olist_dw;


SET @fk1 := (
    SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
    WHERE CONSTRAINT_SCHEMA = 'olist_dw' AND TABLE_NAME = 'fact_orders' AND CONSTRAINT_NAME = 'fk_orders_customer'
);
SET @sql := IF(@fk1 = 0,
    'ALTER TABLE fact_orders ADD CONSTRAINT fk_orders_customer FOREIGN KEY (customer_key) REFERENCES dim_customers(customer_key)',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @fk2 := (
    SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
    WHERE CONSTRAINT_SCHEMA = 'olist_dw' AND TABLE_NAME = 'fact_orders' AND CONSTRAINT_NAME = 'fk_orders_date'
);
SET @sql := IF(@fk2 = 0,
    'ALTER TABLE fact_orders ADD CONSTRAINT fk_orders_date FOREIGN KEY (date_key) REFERENCES dim_date(date_key)',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @fk3 := (
    SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
    WHERE CONSTRAINT_SCHEMA = 'olist_dw' AND TABLE_NAME = 'fact_order_items' AND CONSTRAINT_NAME = 'fk_items_customer'
);
SET @sql := IF(@fk3 = 0,
    'ALTER TABLE fact_order_items ADD CONSTRAINT fk_items_customer FOREIGN KEY (customer_key) REFERENCES dim_customers(customer_key)',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @fk4 := (
    SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
    WHERE CONSTRAINT_SCHEMA = 'olist_dw' AND TABLE_NAME = 'fact_order_items' AND CONSTRAINT_NAME = 'fk_items_product'
);
SET @sql := IF(@fk4 = 0,
    'ALTER TABLE fact_order_items ADD CONSTRAINT fk_items_product FOREIGN KEY (product_key) REFERENCES dim_products(product_key)',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @fk5 := (
    SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
    WHERE CONSTRAINT_SCHEMA = 'olist_dw' AND TABLE_NAME = 'fact_order_items' AND CONSTRAINT_NAME = 'fk_items_seller'
);
SET @sql := IF(@fk5 = 0,
    'ALTER TABLE fact_order_items ADD CONSTRAINT fk_items_seller FOREIGN KEY (seller_key) REFERENCES dim_sellers(seller_key)',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

SET @fk6 := (
    SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLE_CONSTRAINTS
    WHERE CONSTRAINT_SCHEMA = 'olist_dw' AND TABLE_NAME = 'fact_order_items' AND CONSTRAINT_NAME = 'fk_items_date'
);
SET @sql := IF(@fk6 = 0,
    'ALTER TABLE fact_order_items ADD CONSTRAINT fk_items_date FOREIGN KEY (date_key) REFERENCES dim_date(date_key)',
    'SELECT 1');
PREPARE stmt FROM @sql; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- View مساعدة لـ KPIs وعمليات OLAP
CREATE OR REPLACE VIEW vw_orders_kpi_base AS
SELECT
    fo.order_key,
    fo.order_id,
    fo.customer_key,
    dc.customer_unique_id,
    dc.customer_city,
    dc.customer_state,
    fo.date_key,
    dd.year,
    dd.quarter,
    dd.month,
    dd.month_name,
    dd.full_date,
    fo.order_status,
    fo.purchase_date,
    fo.approved_date,
    fo.carrier_date,
    fo.delivered_date,
    fo.estimated_delivery_date,
    CASE
        WHEN fo.order_status = 'delivered'
         AND fo.delivered_date IS NOT NULL
         AND fo.estimated_delivery_date IS NOT NULL
         AND fo.delivered_date > fo.estimated_delivery_date
        THEN 1 ELSE 0
    END AS is_late_delivery,
    CASE
        WHEN fo.order_status = 'delivered'
         AND fo.delivered_date IS NOT NULL
         AND fo.estimated_delivery_date IS NOT NULL
         AND fo.delivered_date > fo.estimated_delivery_date
        THEN TIMESTAMPDIFF(SECOND, fo.estimated_delivery_date, fo.delivered_date) / 86400.0
        ELSE NULL
    END AS delay_days_if_late,
    CASE
        WHEN fo.carrier_date IS NOT NULL AND fo.approved_date IS NOT NULL
        THEN TIMESTAMPDIFF(SECOND, fo.approved_date, fo.carrier_date) / 86400.0
        ELSE NULL
    END AS seller_handling_days,
    fo.average_review_score,
    fo.review_count,
    fo.has_negative_review,
    fo.total_price,
    fo.total_freight,
    fo.total_order_value
FROM fact_orders fo
LEFT JOIN dim_customers dc
    ON fo.customer_key = dc.customer_key
LEFT JOIN dim_date dd
    ON fo.date_key = dd.date_key;

-- فحص سريع لعدد الصفوف وسلامة الجداول
SELECT 'dim_customers' AS table_name, COUNT(*) AS total_rows FROM dim_customers
UNION ALL SELECT 'dim_products', COUNT(*) FROM dim_products
UNION ALL SELECT 'dim_sellers', COUNT(*) FROM dim_sellers
UNION ALL SELECT 'dim_date', COUNT(*) FROM dim_date
UNION ALL SELECT 'fact_orders', COUNT(*) FROM fact_orders
UNION ALL SELECT 'fact_order_items', COUNT(*) FROM fact_order_items;