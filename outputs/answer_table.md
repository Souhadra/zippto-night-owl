# The 12 business questions — answers and queries

All queries run on `clean_orders` built by `sql/01_clean.sql` (deduplicated, IST timestamps, canonical cities, test orders excluded from delivered metrics; refunds linked via `base_order_id`).

| # | Question | Answer |
|---|---|---|
| Q01 | How many delivered orders are there after cleaning (all 16 weeks)? | 316,981 delivered orders |
| Q02 | Net GMV (GMV minus refunds) by city since launch, ranked | 1. Bengaluru INR 32,123,771.74; 2. Mumbai INR 29,164,027.49; 3. Gurugram INR 17,017,372.66; 4. Hyderabad INR 16,815,852.52 |
| Q03 | Share of orders since launch that are night orders (%) | 16.89% (29,343 of 173,726 delivered orders since launch) |
| Q04 | Average order value (GMV) of night and day orders since launch | Night INR 475.08; Day INR 575.30 |
| Q05 | On-time % (delivered within promised minutes) for night and day orders since launch | Night 80.31%; Day 66.58% |
| Q06 | Contribution margin per order, night vs day, since launch | Night INR -21.52 per order; Day +INR 97.17 per order (night includes INR 70.23/order night store cost) |
| Q07 | Which city has the most negative contribution margin per night order? | Hyderabad (INR -52.14 per night order). All cities: Hyderabad INR -52.14; Gurugram INR -50.65; Mumbai INR -9.41; Bengaluru INR -1.77 |
| Q08 | Night repeat rate: of customers with a night order since launch, % who placed 2+ | 85.72% (7,687 of 8,968 customers with >=1 night order placed 2+) |
| Q09 | Refund rate (refunded GMV as % of GMV) for night and day orders since launch | Night 2.72%; Day 1.81% |
| Q10 | How many duplicate order rows did you remove? | 3,702 duplicate order rows removed (1,133 exact raw duplicates + 2,569 duplicates visible after city/timezone normalisation) |
| Q11 | How many raw rows have timestamps stamped in UTC? | 102,224 raw rows (30.0% of 340,249); all are source_system='legacy_pos' with a 'Z' suffix |
| Q12 | Experiment: night orders per assigned user, free-delivery vs control, since launch, and % lift | Free delivery 0.7467 vs control 0.6501 night orders per assigned user; lift +14.85% |

## Queries

### Q01 — How many delivered orders are there after cleaning (all 16 weeks)?

**Answer:** 316,981 delivered orders

```sql
SELECT COUNT(*) AS delivered_orders_after_cleaning
FROM clean_orders
WHERE status = 'DELIVERED' AND NOT is_test;
```

### Q02 — Net GMV (GMV minus refunds) by city since launch, ranked

**Answer:** 1. Bengaluru INR 32,123,771.74; 2. Mumbai INR 29,164,027.49; 3. Gurugram INR 17,017,372.66; 4. Hyderabad INR 16,815,852.52

```sql
WITH del AS (
    SELECT city, SUM(gmv) AS gmv
    FROM delivered_since_launch
    GROUP BY city
),
rf AS (
    SELECT city, SUM(refund_gmv) AS refund_gmv
    FROM linked_refunds
    WHERE post_launch
    GROUP BY city
)
SELECT
    del.city,
    ROUND(del.gmv, 2)                                  AS gmv,
    ROUND(COALESCE(rf.refund_gmv, 0), 2)               AS refunds,
    ROUND(del.gmv + COALESCE(rf.refund_gmv, 0), 2)     AS net_gmv,
    RANK() OVER (ORDER BY del.gmv + COALESCE(rf.refund_gmv, 0) DESC) AS rank
FROM del
LEFT JOIN rf ON rf.city = del.city
ORDER BY net_gmv DESC;
```

### Q03 — Share of orders since launch that are night orders (%)

**Answer:** 16.89% (29,343 of 173,726 delivered orders since launch)

```sql
SELECT
    COUNT(*) FILTER (WHERE night)                                   AS night_orders,
    COUNT(*)                                                        AS total_orders,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night) / COUNT(*), 2)      AS night_share_pct
FROM delivered_since_launch;
```

### Q04 — Average order value (GMV) of night and day orders since launch

**Answer:** Night INR 475.08; Day INR 575.30

```sql
SELECT
    CASE WHEN night THEN 'night' ELSE 'day' END AS hour_band,
    COUNT(*)                                    AS orders,
    ROUND(AVG(gmv), 2)                          AS aov_gmv
FROM delivered_since_launch
GROUP BY 1
ORDER BY 1;
```

### Q05 — On-time % (delivered within promised minutes) for night and day orders since launch

**Answer:** Night 80.31%; Day 66.58%

```sql
SELECT
    CASE WHEN night THEN 'night' ELSE 'day' END AS hour_band,
    COUNT(*)                                    AS orders,
    ROUND(100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM delivered_since_launch
GROUP BY 1
ORDER BY 1;
```

### Q06 — Contribution margin per order, night vs day, since launch

**Answer:** Night INR -21.52 per order; Day +INR 97.17 per order (night includes INR 70.23/order night store cost)

```sql
-- Net revenue = 22% x (GMV - discount) + delivery fee
-- Rider cost by IST hour from cost_rider_by_hour.csv; packaging = INR 7/order.
-- Night store cost = INR 2,300 x 16 night-enabled stores x 56 nights (28 Sep - 22 Nov 2026)
-- = INR 2,060,800, charged to the night P&L in full (including any store-night with no orders).
WITH params AS (
    SELECT 2300.0 * (SELECT COUNT(*) FROM stores_dim WHERE night_enabled) * 56 AS night_store_cost
),
orders AS (
    SELECT
        d.night,
        (0.22 * (d.gmv - d.discount) + d.delivery_fee) AS net_revenue,
        rc.rider_cost_per_order                        AS rider_cost,
        7.0                                            AS packaging_cost
    FROM delivered_since_launch d
    JOIN rider_costs rc ON rc.hour = d.hour
),
agg AS (
    SELECT
        night,
        COUNT(*)                                                   AS orders,
        SUM(net_revenue)                                           AS net_revenue,
        SUM(rider_cost)                                            AS rider_cost,
        SUM(packaging_cost)                                        AS packaging_cost,
        SUM(net_revenue - rider_cost - packaging_cost)             AS order_level_cm
    FROM orders
    GROUP BY night
)
SELECT
    CASE WHEN a.night THEN 'night' ELSE 'day' END                                            AS hour_band,
    a.orders,
    ROUND(a.net_revenue / a.orders, 2)                                                       AS net_revenue_per_order,
    ROUND(a.rider_cost / a.orders, 2)                                                        AS rider_cost_per_order,
    ROUND(7.0, 2)                                                                            AS packaging_per_order,
    ROUND(a.order_level_cm / a.orders, 2)                                                    AS order_level_cm_per_order,
    ROUND(CASE WHEN a.night THEN p.night_store_cost / a.orders ELSE 0 END, 2)               AS night_store_cost_per_order,
    ROUND((a.order_level_cm - CASE WHEN a.night THEN p.night_store_cost ELSE 0 END) / a.orders, 2) AS contribution_margin_per_order
FROM agg a
CROSS JOIN params p
ORDER BY hour_band;
```

### Q07 — Which city has the most negative contribution margin per night order?

**Answer:** Hyderabad (INR -52.14 per night order). All cities: Hyderabad INR -52.14; Gurugram INR -50.65; Mumbai INR -9.41; Bengaluru INR -1.77

```sql
WITH params AS (
    SELECT city, 2300.0 * COUNT(*) * 56 AS city_night_store_cost
    FROM stores_dim
    WHERE night_enabled
    GROUP BY city
),
orders AS (
    SELECT
        d.city,
        (0.22 * (d.gmv - d.discount) + d.delivery_fee) - rc.rider_cost_per_order - 7.0 AS order_level_cm
    FROM delivered_since_launch d
    JOIN rider_costs rc ON rc.hour = d.hour
    WHERE d.night
),
agg AS (
    SELECT city, COUNT(*) AS night_orders, SUM(order_level_cm) AS order_level_cm
    FROM orders
    GROUP BY city
)
SELECT
    a.city,
    a.night_orders,
    ROUND(a.order_level_cm / a.night_orders, 2)                                      AS order_level_cm_per_order,
    ROUND(p.city_night_store_cost / a.night_orders, 2)                               AS night_store_cost_per_order,
    ROUND((a.order_level_cm - p.city_night_store_cost) / a.night_orders, 2)         AS contribution_margin_per_night_order
FROM agg a
JOIN params p ON p.city = a.city
ORDER BY contribution_margin_per_night_order ASC;
```

### Q08 — Night repeat rate: of customers with a night order since launch, % who placed 2+

**Answer:** 85.72% (7,687 of 8,968 customers with >=1 night order placed 2+)

```sql
WITH customer_nights AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM delivered_since_launch
    WHERE night
    GROUP BY customer_id
)
SELECT
    COUNT(*)                                                               AS customers_with_night_order,
    COUNT(*) FILTER (WHERE night_orders >= 2)                              AS repeat_customers,
    ROUND(100.0 * COUNT(*) FILTER (WHERE night_orders >= 2) / COUNT(*), 2) AS repeat_rate_pct
FROM customer_nights;
```

### Q09 — Refund rate (refunded GMV as % of GMV) for night and day orders since launch

**Answer:** Night 2.72%; Day 1.81%

```sql
WITH base AS (
    SELECT order_id, night, gmv
    FROM delivered_since_launch
),
joined AS (
    SELECT b.night, b.gmv, COALESCE(r.refund_gmv, 0) AS refund_gmv
    FROM base b
    LEFT JOIN linked_refunds r ON r.base_order_id = b.order_id
)
SELECT
    CASE WHEN night THEN 'night' ELSE 'day' END AS hour_band,
    ROUND(SUM(gmv), 2)                          AS gmv,
    ROUND(-SUM(refund_gmv), 2)                  AS refunded_gmv,
    ROUND(100.0 * (-SUM(refund_gmv)) / SUM(gmv), 2) AS refund_rate_pct
FROM joined
GROUP BY 1
ORDER BY 1;
```

### Q10 — How many duplicate order rows did you remove?

**Answer:** 3,702 duplicate order rows removed (1,133 exact raw duplicates + 2,569 duplicates visible after city/timezone normalisation)

```sql
SELECT
    COUNT(*)                       AS raw_rows,
    COUNT(DISTINCT order_id)       AS unique_orders,
    COUNT(*) - COUNT(DISTINCT order_id) AS duplicate_rows_removed
FROM raw_orders;
```

### Q11 — How many raw rows have timestamps stamped in UTC?

**Answer:** 102,224 raw rows (30.0% of 340,249); all are source_system='legacy_pos' with a 'Z' suffix

```sql
SELECT
    COUNT(*)                                             AS raw_rows_with_utc_timestamp,
    COUNT(*) FILTER (WHERE source_system = 'legacy_pos') AS legacy_pos_utc_rows
FROM raw_orders
WHERE created_at_raw LIKE '%Z';
```

### Q12 — Experiment: night orders per assigned user, free-delivery vs control, since launch, and % lift

**Answer:** Free delivery 0.7467 vs control 0.6501 night orders per assigned user; lift +14.85%

```sql
WITH assigned AS (
    SELECT experiment_group, COUNT(*) AS assigned_users
    FROM read_csv('experiment_assignment.csv', header = true)
    GROUP BY experiment_group
),
night_orders AS (
    SELECT a.experiment_group, COUNT(*) AS night_orders
    FROM delivered_since_launch d
    JOIN read_csv('experiment_assignment.csv', header = true) a USING (customer_id)
    WHERE d.night
    GROUP BY a.experiment_group
),
rates AS (
    SELECT a.experiment_group, a.assigned_users, COALESCE(n.night_orders, 0) AS night_orders,
           COALESCE(n.night_orders, 0) * 1.0 / a.assigned_users AS night_orders_per_user
    FROM assigned a
    LEFT JOIN night_orders n USING (experiment_group)
)
SELECT
    r.experiment_group,
    r.assigned_users,
    r.night_orders,
    ROUND(r.night_orders_per_user, 4) AS night_orders_per_assigned_user,
    ROUND(100.0 * ((SELECT night_orders_per_user FROM rates WHERE experiment_group = 'free_delivery') /
                   (SELECT night_orders_per_user FROM rates WHERE experiment_group = 'control') - 1), 2) AS lift_pct
FROM rates r
ORDER BY r.experiment_group;
```

