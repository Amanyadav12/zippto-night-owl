-- =============================================================================
-- Zippto Night Owl — Canonical Cleaning & Modeling Pipeline (DuckDB SQL)
-- =============================================================================
-- Source files expected in data/raw/
-- Key conventions from questions.md & cost_sheet.json:
--   * Night = 00:00 <= created_at_ist time < 04:00 (hour_ist IN (0, 1, 2, 3))
--   * Day   = everything else (04:00 - 23:59 IST; observed hours 06:00 - 23:59)
--   * Since launch = created_at_ist >= '2026-09-28 00:00:00' (Week 9+)
--   * Refunds are separate negative rows with status='REFUNDED' and order_id || '-R'
--   * UTC timestamps come from source_system = 'legacy_pos' (ISO-8601 ending in 'Z')
-- =============================================================================

-- 1. Load raw tables (keep orders columns typed cleanly; preserve raw string city/ts)
CREATE OR REPLACE TABLE raw_orders AS
SELECT * FROM read_csv_auto('data/raw/orders.csv', header=true, all_varchar=true);

CREATE OR REPLACE TABLE dim_customers AS
SELECT
    customer_id,
    city,
    CAST(signup_date AS DATE) AS signup_date
FROM read_csv_auto('data/raw/customers.csv', header=true);

CREATE OR REPLACE TABLE dim_stores AS
SELECT
    store_id,
    city,
    CAST(night_enabled AS BOOLEAN) AS night_enabled
FROM read_csv_auto('data/raw/stores.csv', header=true);

CREATE OR REPLACE TABLE dim_riders AS
SELECT
    rider_id,
    city
FROM read_csv_auto('data/raw/riders.csv', header=true);

CREATE OR REPLACE TABLE dim_experiment AS
SELECT
    customer_id,
    experiment_group,
    CAST(assigned_at AS DATE) AS assigned_at
FROM read_csv_auto('data/raw/experiment_assignment.csv', header=true);

CREATE OR REPLACE TABLE cost_rider_by_hour AS
SELECT
    CAST(hour AS INTEGER) AS hour_ist,
    CAST(rider_cost_per_order AS DOUBLE) AS rider_cost_per_order
FROM read_csv_auto('data/raw/cost_rider_by_hour.csv', header=true);

-- 2. Stage orders: standardize timestamps (UTC->IST), city spellings, and numeric types
CREATE OR REPLACE TABLE stg_orders AS
SELECT
    order_id,
    customer_id,
    store_id,
    rider_id,
    city AS city_raw,
    CASE lower(trim(city))
        WHEN 'bengaluru' THEN 'Bengaluru'
        WHEN 'bangalore' THEN 'Bengaluru'
        WHEN 'blr'       THEN 'Bengaluru'
        WHEN 'mumbai'    THEN 'Mumbai'
        WHEN 'bombay'    THEN 'Mumbai'
        WHEN 'gurugram'  THEN 'Gurugram'
        WHEN 'gurgaon'   THEN 'Gurugram'
        WHEN 'hyderabad' THEN 'Hyderabad'
        WHEN 'hyd'       THEN 'Hyderabad'
        ELSE 'UNKNOWN'
    END AS city,
    created_at AS created_at_raw,
    source_system,
    (source_system = 'legacy_pos') AS is_utc_raw,
    -- Convert legacy_pos UTC timestamps (+05:30) to IST naive TIMESTAMP
    -- DuckDB handles TIMESTAMPTZ -> AT TIME ZONE 'Asia/Kolkata' cleanly (IST has no DST)
    CASE
        WHEN source_system = 'legacy_pos'
            THEN (CAST(created_at AS TIMESTAMPTZ) AT TIME ZONE 'Asia/Kolkata')
        ELSE CAST(created_at AS TIMESTAMP)
    END AS created_at_ist,
    status,
    CAST(gmv AS DOUBLE) AS gmv,
    CAST(discount AS DOUBLE) AS discount,
    CAST(delivery_fee AS DOUBLE) AS delivery_fee,
    NULLIF(trim(promo_code), '') AS promo_code,
    CAST(promised_minutes AS INTEGER) AS promised_minutes,
    NULLIF(trim(delivered_minutes), '')::DOUBLE AS delivered_minutes,
    CAST(is_test AS BOOLEAN) AS is_test
FROM raw_orders;

-- 3. Deduplicate on order_id (preferring 'app' row when both app and legacy_pos exist
--    for canonical city/source consistency; timestamps & amounts are identical post-UTC->IST)
CREATE OR REPLACE TABLE stg_orders_dedup AS
WITH ranked AS (
    SELECT
        *,
        ROW_NUMBER() OVER (
            PARTITION BY order_id
            ORDER BY
                CASE WHEN source_system = 'app' THEN 0 ELSE 1 END,
                city_raw
        ) AS rn
    FROM stg_orders
)
SELECT * EXCLUDE (rn)
FROM ranked
WHERE rn = 1;

-- 4. Remove QA test orders (is_test = TRUE, customer_id = 'C_TEST_QA')
CREATE OR REPLACE TABLE stg_orders_clean AS
SELECT *
FROM stg_orders_dedup
WHERE NOT is_test;

-- 5. Extract refunds linked to parent order_id (strip '-R' suffix)
--    Aggregate in case an order ever had multiple refund rows (defensive coding)
CREATE OR REPLACE TABLE fct_refunds AS
SELECT
    regexp_replace(order_id, '-R$', '') AS parent_order_id,
    COUNT(*) AS refund_count,
    SUM(ABS(gmv)) AS refund_gmv,
    MIN(created_at_ist) AS refunded_at_ist
FROM stg_orders_clean
WHERE status = 'REFUNDED'
GROUP BY 1;

-- 6. Build delivered-order fact table enriched with refunds, dimensions, time flags & costs
CREATE OR REPLACE TABLE fct_orders_delivered AS
WITH base AS (
    SELECT
        o.order_id,
        o.customer_id,
        o.store_id,
        o.rider_id,
        o.city,
        o.created_at_ist,
        CAST(o.created_at_ist AS DATE) AS order_date_ist,
        EXTRACT(HOUR FROM o.created_at_ist)::INTEGER AS hour_ist,
        EXTRACT(DOW FROM o.created_at_ist)::INTEGER AS dow_ist, -- 0=Sun..6=Sat
        strftime(o.created_at_ist, '%a') AS day_name,
        CAST(date_trunc('week', o.created_at_ist) AS DATE) AS week_start_date,
        (CAST(floor(date_diff('day', DATE '2026-08-03', CAST(o.created_at_ist AS DATE)) / 7.0) AS INTEGER) + 1) AS week_num,
        (o.created_at_ist >= TIMESTAMP '2026-09-28 00:00:00') AS since_launch,
        (EXTRACT(HOUR FROM o.created_at_ist) BETWEEN 0 AND 3) AS is_night,
        CASE WHEN EXTRACT(HOUR FROM o.created_at_ist) BETWEEN 0 AND 3 THEN 'Night' ELSE 'Day' END AS period,
        CASE
            WHEN EXTRACT(HOUR FROM o.created_at_ist) BETWEEN 0 AND 3   THEN '00-04 (Night)'
            WHEN EXTRACT(HOUR FROM o.created_at_ist) BETWEEN 4 AND 11  THEN '06-12 (Morning)'
            WHEN EXTRACT(HOUR FROM o.created_at_ist) BETWEEN 12 AND 16 THEN '12-17 (Afternoon)'
            WHEN EXTRACT(HOUR FROM o.created_at_ist) BETWEEN 17 AND 21 THEN '17-22 (Evening Peak)'
            ELSE '22-24 (Late Evening)'
        END AS hour_band,
        o.source_system,
        o.is_utc_raw,
        o.gmv,
        o.discount,
        o.delivery_fee,
        o.promo_code,
        o.promised_minutes,
        o.delivered_minutes,
        (o.delivered_minutes <= o.promised_minutes) AS is_on_time,
        COALESCE(r.refund_gmv, 0.0) AS refund_gmv,
        (COALESCE(r.refund_gmv, 0.0) > 0) AS is_refunded,
        (o.gmv - COALESCE(r.refund_gmv, 0.0)) AS net_gmv,
        s.night_enabled,
        c.signup_date,
        e.experiment_group,
        e.assigned_at,
        rc.rider_cost_per_order AS rider_cost,
        7.0 AS packaging_cost,
        -- Gross-level net revenue per cost_sheet.json: 22% * (GMV - discount) + delivery_fee
        (0.22 * (o.gmv - o.discount) + o.delivery_fee) AS net_revenue,
        -- Sensitivity: refund-adjusted net revenue (22% * (GMV - refund - discount) + delivery_fee)
        --   Note: assumes refunded goods cost is NOT recovered (or 100% lost if subtracting full refund)
        (0.22 * (o.gmv - COALESCE(r.refund_gmv, 0.0) - o.discount) + o.delivery_fee) AS net_revenue_net_of_refund_margin,
        (0.22 * (o.gmv - o.discount) + o.delivery_fee - COALESCE(r.refund_gmv, 0.0)) AS net_revenue_full_refund_writeoff
    FROM stg_orders_clean o
    LEFT JOIN fct_refunds r ON o.order_id = r.parent_order_id
    LEFT JOIN dim_stores s ON o.store_id = s.store_id
    LEFT JOIN dim_customers c ON o.customer_id = c.customer_id
    LEFT JOIN dim_experiment e ON o.customer_id = e.customer_id
    LEFT JOIN cost_rider_by_hour rc ON EXTRACT(HOUR FROM o.created_at_ist)::INTEGER = rc.hour_ist
    WHERE o.status = 'DELIVERED'
)
SELECT * FROM base;

-- 7. Store-night spine (ALL night-enabled stores x ALL nights since launch)
--    Explicitly captures zero-order store-nights so fixed store costs are NEVER dropped.
CREATE OR REPLACE TABLE fct_store_nights AS
WITH calendar AS (
    SELECT CAST(d AS DATE) AS night_date
    FROM generate_series(DATE '2026-09-28', DATE '2026-11-22', INTERVAL 1 DAY) AS t(d)
),
spine AS (
    SELECT
        s.store_id,
        s.city,
        c.night_date,
        2300.0 AS fixed_night_store_cost
    FROM dim_stores s
    CROSS JOIN calendar c
    WHERE s.night_enabled = TRUE
),
agg AS (
    SELECT
        store_id,
        order_date_ist AS night_date,
        COUNT(*) AS night_orders,
        SUM(gmv) AS gmv,
        SUM(net_gmv) AS net_gmv,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost
    FROM fct_orders_delivered
    WHERE since_launch AND is_night
    GROUP BY 1, 2
)
SELECT
    sp.store_id,
    sp.city,
    sp.night_date,
    COALESCE(a.night_orders, 0) AS night_orders,
    COALESCE(a.gmv, 0.0) AS gmv,
    COALESCE(a.net_gmv, 0.0) AS net_gmv,
    COALESCE(a.net_revenue, 0.0) AS net_revenue,
    COALESCE(a.rider_cost, 0.0) AS rider_cost,
    COALESCE(a.packaging_cost, 0.0) AS packaging_cost,
    sp.fixed_night_store_cost,
    CASE WHEN COALESCE(a.night_orders, 0) > 0
         THEN sp.fixed_night_store_cost / a.night_orders
         ELSE NULL
    END AS allocated_store_cost_per_order,
    (COALESCE(a.net_revenue, 0.0) - COALESCE(a.rider_cost, 0.0) - COALESCE(a.packaging_cost, 0.0) - sp.fixed_night_store_cost) AS store_night_cm
FROM spine sp
LEFT JOIN agg a
    ON sp.store_id = a.store_id AND sp.night_date = a.night_date;

-- 8. Enrich fct_orders_delivered with allocated night store cost per order (for easy slicing/dashboarding)
CREATE OR REPLACE TABLE fct_orders_cm AS
SELECT
    o.*,
    CASE
        WHEN o.since_launch AND o.is_night THEN sn.allocated_store_cost_per_order
        ELSE 0.0
    END AS night_store_cost_alloc,
    (o.net_revenue
     - o.rider_cost
     - o.packaging_cost
     - CASE WHEN o.since_launch AND o.is_night THEN sn.allocated_store_cost_per_order ELSE 0.0 END
    ) AS contribution_margin,
    (o.net_revenue - o.rider_cost - o.packaging_cost) AS variable_cm_ex_store
FROM fct_orders_delivered o
LEFT JOIN fct_store_nights sn
    ON o.store_id = sn.store_id AND o.order_date_ist = sn.night_date;
