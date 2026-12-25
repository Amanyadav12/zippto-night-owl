-- =============================================================================
-- Zippto Night Owl — M1 Data Quality Audit Queries (DuckDB SQL)
-- =============================================================================

-- A1. Row waterfall: raw -> dedup -> remove test -> status split
SELECT '1_raw_rows' AS step, COUNT(*) AS rows FROM raw_orders
UNION ALL
SELECT '2_after_dedup_order_id', COUNT(*) FROM stg_orders_dedup
UNION ALL
SELECT '3_after_remove_test_orders', COUNT(*) FROM stg_orders_clean
UNION ALL
SELECT '4_delivered_clean_all_16wk', COUNT(*) FROM fct_orders_delivered
UNION ALL
SELECT '5_delivered_since_launch', COUNT(*) FROM fct_orders_delivered WHERE since_launch
UNION ALL
SELECT '6_delivered_night_since_launch', COUNT(*) FROM fct_orders_delivered WHERE since_launch AND is_night;

-- A2. Exact duplicates vs dirty duplicates (same order_id, differing city/tz/source)
WITH dup_groups AS (
    SELECT
        order_id,
        COUNT(*) AS copies,
        COUNT(DISTINCT city_raw) AS distinct_city_raw,
        COUNT(DISTINCT source_system) AS distinct_source,
        COUNT(DISTINCT created_at_raw) AS distinct_ts_raw,
        COUNT(DISTINCT created_at_ist) AS distinct_ts_ist,
        BOOL_OR(is_test) AS is_test,
        MIN(status) AS status
    FROM stg_orders
    GROUP BY order_id
    HAVING COUNT(*) > 1
)
SELECT
    status,
    is_test,
    COUNT(*) AS duplicate_order_ids,
    SUM(copies - 1) AS extra_rows_removed,
    SUM(CASE WHEN distinct_city_raw = 1 AND distinct_source = 1 AND distinct_ts_raw = 1 THEN 1 ELSE 0 END) AS exact_full_row_dups,
    SUM(CASE WHEN distinct_city_raw > 1 THEN 1 ELSE 0 END) AS diff_city_spelling,
    SUM(CASE WHEN distinct_source > 1 THEN 1 ELSE 0 END) AS diff_source_tz,
    SUM(CASE WHEN distinct_ts_ist > 1 THEN 1 ELSE 0 END) AS diff_canonical_ist_ts
FROM dup_groups
GROUP BY 1, 2
ORDER BY 1, 2;

-- A3. City spelling normalization (raw rows vs cleaned delivered)
SELECT
    city_raw,
    city AS city_clean,
    COUNT(*) AS raw_rows,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_raw
FROM stg_orders
GROUP BY 1, 2
ORDER BY 2, 3 DESC;

-- A4. UTC vs IST timestamp impact (raw hour 0-3 vs IST hour 0-3)
SELECT
    source_system,
    COUNT(*) AS raw_rows,
    SUM(CASE WHEN is_utc_raw THEN 1 ELSE 0 END) AS utc_rows
FROM stg_orders
GROUP BY 1
ORDER BY 1;

-- A5. Test orders impact
SELECT
    status,
    COUNT(*) AS raw_test_rows,
    SUM(CASE WHEN gmv < discount THEN 1 ELSE 0 END) AS discount_gt_gmv_rows
FROM stg_orders
WHERE is_test
GROUP BY 1;

-- A6. Refund linkage & timestamp boundary shift
WITH ref_join AS (
    SELECT
        r.parent_order_id,
        r.refund_gmv,
        r.refunded_at_ist,
        o.created_at_ist AS order_at_ist,
        o.is_night AS order_is_night,
        (EXTRACT(HOUR FROM r.refunded_at_ist) BETWEEN 0 AND 3) AS refund_is_night,
        o.since_launch AS order_since_launch,
        (r.refunded_at_ist >= TIMESTAMP '2026-09-28 00:00:00') AS refund_since_launch
    FROM fct_refunds r
    JOIN fct_orders_delivered o ON r.parent_order_id = o.order_id
)
SELECT
    COUNT(*) AS matched_refunds,
    ROUND(SUM(refund_gmv), 2) AS total_refund_gmv,
    SUM(CASE WHEN order_is_night <> refund_is_night THEN 1 ELSE 0 END) AS crossed_night_day_boundary,
    SUM(CASE WHEN order_since_launch <> refund_since_launch THEN 1 ELSE 0 END) AS crossed_launch_boundary
FROM ref_join;
