-- Zippto Night Owl — data cleaning in DuckDB
-- Input : raw CSVs in project root
-- Output: clean_orders (one row per order_id, timestamps in IST, canonical city)
--
-- Cleaning rules
--   1. Timestamps: source_system='legacy_pos' is UTC (Z suffix) -> add 05:30 to get IST.
--      source_system='app' is already IST.
--   2. City: 13 raw spellings -> 4 canonical cities.
--   3. Duplicates: keep one row per order_id (duplicates are identical once city and
--      timezone are normalised). Duplicate refund/cancelled/test rows are removed the same way.
--   4. Test orders: is_test = TRUE (customer C_TEST_QA) excluded from all delivered metrics.
--   5. Refunds: status='REFUNDED' rows are negative GMV rows whose order_id is '<base_id>-R'.
--      They are kept separate, linked via base_order_id, and never counted as delivered orders.
--   6. Cancelled: status='CANCELLED' kept in clean_orders but excluded from delivered metrics.

CREATE OR REPLACE VIEW raw_orders AS
SELECT
    order_id,
    customer_id,
    store_id,
    rider_id,
    city                       AS city_raw,
    created_at                 AS created_at_raw,
    source_system,
    status,
    CAST(gmv               AS DOUBLE)  AS gmv,
    CAST(discount          AS DOUBLE)  AS discount,
    CAST(delivery_fee      AS DOUBLE)  AS delivery_fee,
    NULLIF(promo_code, '')     AS promo_code,
    CAST(promised_minutes  AS INTEGER) AS promised_minutes,
    CAST(NULLIF(delivered_minutes, '') AS DOUBLE) AS delivered_minutes,
    CAST(is_test           AS BOOLEAN) AS is_test
FROM read_csv('orders.csv', header = true, all_varchar = true);

CREATE OR REPLACE VIEW normalised_orders AS
SELECT
    order_id,
    customer_id,
    store_id,
    rider_id,
    CASE lower(trim(city_raw))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
    END AS city,
    created_at_raw,
    source_system,
    status,
    gmv,
    discount,
    delivery_fee,
    promo_code,
    promised_minutes,
    delivered_minutes,
    is_test,
    CASE
        WHEN source_system = 'legacy_pos' OR created_at_raw LIKE '%Z'
            THEN strptime(replace(created_at_raw, 'Z', ''), '%Y-%m-%dT%H:%M:%S')
                 + INTERVAL 330 MINUTE              -- UTC -> IST (+05:30)
        ELSE strptime(created_at_raw, '%Y-%m-%d %H:%M:%S')  -- app: already IST
    END AS ts_ist
FROM raw_orders;

CREATE OR REPLACE TABLE clean_orders AS
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY created_at_raw) AS rn
    FROM normalised_orders
)
SELECT
    order_id,
    customer_id,
    store_id,
    rider_id,
    city,
    ts_ist,
    CAST(ts_ist AS DATE)                              AS order_date,
    CAST(date_part('hour', ts_ist) AS INTEGER)         AS hour,
    (date_part('hour', ts_ist) < 4)                    AS night,        -- 00:00-03:59 IST
    (ts_ist >= TIMESTAMP '2026-09-28 00:00:00')       AS post_launch,  -- launch 28 Sep 2026 00:00 IST
    CAST(floor(date_diff('day', DATE '2026-08-03', CAST(ts_ist AS DATE)) / 7) + 1 AS INTEGER) AS week,
    source_system,
    status,
    gmv,
    discount,
    delivery_fee,
    promo_code,
    promised_minutes,
    delivered_minutes,
    is_test,
    (source_system = 'legacy_pos')                     AS was_utc,
    (order_id LIKE '%-R')                              AS is_refund,
    CASE WHEN order_id LIKE '%-R' THEN regexp_replace(order_id, '-R$', '') ELSE order_id END AS base_order_id,
    (ts_ist >= TIMESTAMP '2026-09-28 00:00:00' AND date_part('hour', ts_ist) < 4) AS post_launch_night
FROM ranked
WHERE rn = 1;

-- Cost dimensions ------------------------------------------------------------
CREATE OR REPLACE VIEW rider_costs AS
SELECT CAST(hour AS INTEGER) AS hour,
       CAST(rider_cost_per_order AS DOUBLE) AS rider_cost_per_order
FROM read_csv('cost_rider_by_hour.csv', header = true);

CREATE OR REPLACE VIEW stores_dim AS
SELECT store_id, city, CAST(night_enabled AS BOOLEAN) AS night_enabled
FROM read_csv('stores.csv', header = true);

-- Handy views -------------------------------------------------------------
CREATE OR REPLACE VIEW delivered_orders AS
SELECT * FROM clean_orders
WHERE status = 'DELIVERED' AND NOT is_test;

CREATE OR REPLACE VIEW delivered_since_launch AS
SELECT * FROM delivered_orders
WHERE post_launch;

-- Refunds linked to their (delivered, non-test) base order.
-- Bucket attributes (city / night / week / post_launch) come from the base order,
-- because the refund row's own created_at is base created_at + 6 hours.
CREATE OR REPLACE VIEW linked_refunds AS
SELECT
    r.order_id              AS refund_order_id,
    r.base_order_id,
    r.gmv                   AS refund_gmv,
    d.customer_id,
    d.city,
    d.store_id,
    d.ts_ist                AS order_ts_ist,
    d.order_date,
    d.hour,
    d.night,
    d.post_launch,
    d.week,
    d.gmv                   AS order_gmv
FROM clean_orders r
JOIN delivered_orders d ON d.order_id = r.base_order_id
WHERE r.status = 'REFUNDED';
