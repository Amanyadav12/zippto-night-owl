-- =============================================================================
-- Zippto Night Owl — M3: The 12 Business Questions (DuckDB SQL)
-- =============================================================================
-- Definitions:
--   Night = 00:00-04:00 IST (hour_ist IN 0,1,2,3); Day = everything else.
--   Since launch = created_at_ist >= '2026-09-28 00:00:00' IST (Weeks 9-16).
--   Cleaned delivered orders only; refunds matched to parent order_id.
-- =============================================================================

-- Q1: How many delivered orders are there after cleaning (all 16 weeks)?
SELECT COUNT(*) AS delivered_orders_all_16wk
FROM fct_orders_cm;

-- Q2: What is the net GMV (GMV minus refunds) by city since launch? Rank the cities.
SELECT
    RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS city_rank,
    city,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv
FROM fct_orders_cm
WHERE since_launch
GROUP BY city
ORDER BY city_rank;

-- Q3: What share of orders since launch are night orders (%)?
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END) AS night_orders,
    COUNT(*) AS total_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct
FROM fct_orders_cm
WHERE since_launch;

-- Q4: What is the average order value (GMV) of night orders and of day orders since launch?
SELECT
    period,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_gmv), 2) AS aov_net_gmv
FROM fct_orders_cm
WHERE since_launch
GROUP BY period
ORDER BY period;

-- Q5: What is the on-time % (delivered within promised minutes) for night and day since launch?
SELECT
    period,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END) AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_min
FROM fct_orders_cm
WHERE since_launch
GROUP BY period
ORDER BY period;

-- Q6: Contribution margin per order for night and day since launch
--     (net revenue after discounts, minus rider, packaging, and night store cost incl. zero-order store-nights)
WITH order_agg AS (
    SELECT
        period,
        COUNT(*) AS orders,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(net_revenue_net_of_refund_margin) AS net_revenue_ref_adj
    FROM fct_orders_cm
    WHERE since_launch
    GROUP BY period
),
store_cost AS (
    SELECT
        'Night' AS period,
        SUM(fixed_night_store_cost) AS night_store_cost
    FROM fct_store_nights
    UNION ALL
    SELECT 'Day', 0.0
)
SELECT
    o.period,
    o.orders,
    ROUND(o.net_revenue / o.orders, 2) AS net_rev_per_order,
    ROUND(o.rider_cost / o.orders, 2) AS rider_cost_per_order,
    ROUND(o.packaging_cost / o.orders, 2) AS packaging_per_order,
    ROUND(sc.night_store_cost / o.orders, 2) AS night_store_cost_per_order,
    ROUND((o.net_revenue - o.rider_cost - o.packaging_cost - sc.night_store_cost) / o.orders, 2) AS cm_per_order,
    ROUND((o.net_revenue_ref_adj - o.rider_cost - o.packaging_cost - sc.night_store_cost) / o.orders, 2) AS cm_per_order_refund_adj,
    ROUND(o.net_revenue - o.rider_cost - o.packaging_cost - sc.night_store_cost, 2) AS total_cm
FROM order_agg o
JOIN store_cost sc USING (period)
ORDER BY o.period;

-- Q7: Which city has the most negative contribution margin per night order?
WITH city_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(net_revenue_net_of_refund_margin) AS net_revenue_ref_adj
    FROM fct_orders_cm
    WHERE since_launch AND is_night
    GROUP BY city
),
city_store_cost AS (
    SELECT
        city,
        COUNT(*) AS store_nights,
        SUM(fixed_night_store_cost) AS night_store_cost
    FROM fct_store_nights
    GROUP BY city
)
SELECT
    o.city,
    o.night_orders,
    s.store_nights,
    ROUND(o.night_orders::DOUBLE / s.store_nights, 2) AS orders_per_store_night,
    ROUND(o.net_revenue / o.night_orders, 2) AS net_rev_per_order,
    ROUND(o.rider_cost / o.night_orders, 2) AS rider_cost_per_order,
    ROUND(o.packaging_cost / o.night_orders, 2) AS packaging_per_order,
    ROUND(s.night_store_cost / o.night_orders, 2) AS store_cost_per_order,
    ROUND((o.net_revenue - o.rider_cost - o.packaging_cost - s.night_store_cost) / o.night_orders, 2) AS cm_per_night_order,
    ROUND((o.net_revenue_ref_adj - o.rider_cost - o.packaging_cost - s.night_store_cost) / o.night_orders, 2) AS cm_per_night_order_ref_adj,
    ROUND(o.net_revenue - o.rider_cost - o.packaging_cost - s.night_store_cost, 2) AS total_night_cm
FROM city_orders o
JOIN city_store_cost s USING (city)
ORDER BY cm_per_night_order ASC;

-- Q8: Night repeat rate: of customers with >=1 night order since launch, what % placed 2 or more?
WITH cust_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders
    FROM fct_orders_cm
    WHERE since_launch AND is_night
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct
FROM cust_night;

-- Q9: Refund rate (refunded GMV as % of GMV) for night and day orders since launch
SELECT
    period,
    ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_gmv_pct,
    ROUND(100.0 * AVG(CASE WHEN is_refunded THEN 1.0 ELSE 0.0 END), 2) AS refund_rate_orders_pct
FROM fct_orders_cm
WHERE since_launch
GROUP BY period
ORDER BY period;

-- Q10: How many duplicate order rows did you remove?
SELECT
    (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM stg_orders_dedup) AS dup_rows_removed_all_statuses,
    (SELECT COUNT(*) FROM stg_orders WHERE NOT is_test) - (SELECT COUNT(*) FROM stg_orders_clean) AS dup_rows_removed_excl_test,
    (SELECT COUNT(*) FROM stg_orders WHERE status = 'DELIVERED') - (SELECT COUNT(*) FROM stg_orders_dedup WHERE status = 'DELIVERED') AS dup_rows_removed_delivered_incl_test;

-- Q11: How many raw rows have timestamps stamped in UTC?
SELECT
    COUNT(*) AS raw_utc_rows,
    SUM(CASE WHEN created_at_raw LIKE '%Z' THEN 1 ELSE 0 END) AS raw_rows_ending_Z
FROM stg_orders
WHERE source_system = 'legacy_pos';

-- Q12: Experiment — night orders per assigned user in free_delivery vs control since launch, and % lift
WITH user_night AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COUNT(o.order_id) AS night_orders
    FROM dim_experiment e
    LEFT JOIN fct_orders_cm o
        ON e.customer_id = o.customer_id
        AND o.since_launch
        AND o.is_night
    GROUP BY 1, 2
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders) AS total_night_orders,
        AVG(night_orders::DOUBLE) AS night_orders_per_user
    FROM user_night
    GROUP BY 1
)
SELECT
    experiment_group,
    assigned_users,
    total_night_orders,
    ROUND(night_orders_per_user, 4) AS night_orders_per_user,
    ROUND(100.0 * (
        (SELECT night_orders_per_user FROM grp WHERE experiment_group = 'free_delivery') /
        (SELECT night_orders_per_user FROM grp WHERE experiment_group = 'control') - 1.0
    ), 2) AS lift_pct
FROM grp
ORDER BY experiment_group;
