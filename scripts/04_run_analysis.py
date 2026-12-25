"""
Comprehensive analysis script for Zippto Night Owl.
Reads from data/processed/zippto.duckdb (built by sql/01_clean_pipeline.sql),
runs M1, M2, M3 (12 questions), M4 (Experiment readout + SRM + CIs + novelty + heterogeneity),
and Bonus analyses (Day-order halo/habit DiD + 4-week night demand forecast).
Writes single-source-of-truth outputs to results/analysis_summary.json and CSVs.
"""
import json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "processed" / "zippto.duckdb"
RESULTS = ROOT / "results"
RESULTS.mkdir(parents=True, exist_ok=True)

con = duckdb.connect(str(DB_PATH), read_only=True)

# -----------------------------------------------------------------------------
# Helper: run SQL and return list of dicts (JSON safe)
# -----------------------------------------------------------------------------
def qdf(sql: str) -> pd.DataFrame:
    return con.execute(sql).df()

def df_to_records(df: pd.DataFrame) -> list:
    return json.loads(df.to_json(orient="records", date_format="iso"))

# -----------------------------------------------------------------------------
# M1: DATA QUALITY AUDIT
# -----------------------------------------------------------------------------
dq_sql = (ROOT / "sql" / "02_data_quality_audit.sql").read_text(encoding="utf-8")
dq_waterfall = qdf("""
SELECT 'raw_rows' AS step, COUNT(*) AS rows FROM raw_orders
UNION ALL SELECT 'after_dedup_order_id', COUNT(*) FROM stg_orders_dedup
UNION ALL SELECT 'after_remove_test_orders', COUNT(*) FROM stg_orders_clean
UNION ALL SELECT 'delivered_all_16wk', COUNT(*) FROM fct_orders_cm
UNION ALL SELECT 'cancelled_clean', COUNT(*) FROM stg_orders_clean WHERE status = 'CANCELLED'
UNION ALL SELECT 'refunded_clean', COUNT(*) FROM stg_orders_clean WHERE status = 'REFUNDED'
UNION ALL SELECT 'delivered_pre_launch', COUNT(*) FROM fct_orders_cm WHERE NOT since_launch
UNION ALL SELECT 'delivered_since_launch', COUNT(*) FROM fct_orders_cm WHERE since_launch
UNION ALL SELECT 'delivered_night_since_launch', COUNT(*) FROM fct_orders_cm WHERE since_launch AND is_night
UNION ALL SELECT 'delivered_day_since_launch', COUNT(*) FROM fct_orders_cm WHERE since_launch AND NOT is_night
""")

dq_dups = qdf("""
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
    SUM(copies - 1)::BIGINT AS extra_rows_removed,
    SUM(CASE WHEN distinct_city_raw = 1 AND distinct_source = 1 AND distinct_ts_raw = 1 THEN 1 ELSE 0 END)::BIGINT AS exact_full_row_dups,
    SUM(CASE WHEN distinct_city_raw > 1 THEN 1 ELSE 0 END)::BIGINT AS diff_city_spelling,
    SUM(CASE WHEN distinct_source > 1 THEN 1 ELSE 0 END)::BIGINT AS diff_source_tz,
    SUM(CASE WHEN distinct_ts_ist > 1 THEN 1 ELSE 0 END)::BIGINT AS diff_canonical_ist_ts
FROM dup_groups
GROUP BY 1, 2
ORDER BY 1, 2
""")

dq_cities = qdf("""
SELECT
    city_raw,
    city AS city_clean,
    COUNT(*) AS raw_rows,
    SUM(CASE WHEN city_raw <> city THEN 1 ELSE 0 END) AS non_canonical_rows
FROM stg_orders
GROUP BY 1, 2
ORDER BY 2, 3 DESC
""")

dq_tz_impact = qdf("""
WITH d AS (
    SELECT
        source_system,
        since_launch,
        is_night AS is_night_ist,
        (EXTRACT(HOUR FROM TRY_CAST(replace(created_at_raw, 'Z', '') AS TIMESTAMP)) BETWEEN 0 AND 3) AS is_night_raw
    FROM stg_orders_clean o
    JOIN fct_orders_cm f USING (order_id)
)
SELECT
    COUNT(*) AS total_clean_delivered,
    SUM(CASE WHEN source_system = 'legacy_pos' THEN 1 ELSE 0 END) AS legacy_pos_delivered,
    SUM(CASE WHEN source_system = 'legacy_pos' AND is_night_ist AND NOT is_night_raw THEN 1 ELSE 0 END) AS false_day_if_unconverted,
    SUM(CASE WHEN source_system = 'legacy_pos' AND NOT is_night_ist AND is_night_raw THEN 1 ELSE 0 END) AS false_night_if_unconverted,
    SUM(CASE WHEN source_system = 'legacy_pos' AND NOT since_launch AND is_night_raw THEN 1 ELSE 0 END) AS false_prelaunch_night_if_unconverted
FROM (
    SELECT
        o.source_system,
        f.since_launch,
        f.is_night AS is_night_ist,
        (EXTRACT(HOUR FROM CAST(replace(replace(o.created_at_raw, 'T', ' '), 'Z', '') AS TIMESTAMP)) BETWEEN 0 AND 3) AS is_night_raw
    FROM stg_orders_clean o
    JOIN fct_orders_cm f ON o.order_id = f.order_id
)
""")

dq_refund_shift = qdf("""
SELECT
    COUNT(*) AS matched_refunds,
    ROUND(SUM(r.refund_gmv), 2) AS total_refund_gmv,
    SUM(CASE WHEN o.is_night <> (EXTRACT(HOUR FROM r.refunded_at_ist) BETWEEN 0 AND 3) THEN 1 ELSE 0 END) AS crossed_night_day,
    SUM(CASE WHEN o.since_launch <> (r.refunded_at_ist >= TIMESTAMP '2026-09-28 00:00:00') THEN 1 ELSE 0 END) AS crossed_launch,
    SUM(CASE WHEN o.is_night AND o.since_launch THEN 1 ELSE 0 END) AS night_refund_count,
    ROUND(SUM(CASE WHEN o.is_night AND o.since_launch THEN r.refund_gmv ELSE 0 END), 2) AS night_refund_gmv,
    SUM(CASE WHEN NOT o.is_night AND o.since_launch THEN 1 ELSE 0 END) AS day_refund_count,
    ROUND(SUM(CASE WHEN NOT o.is_night AND o.since_launch THEN r.refund_gmv ELSE 0 END), 2) AS day_refund_gmv
FROM fct_refunds r
JOIN fct_orders_cm o ON r.parent_order_id = o.order_id
""")

# -----------------------------------------------------------------------------
# M3: THE 12 BUSINESS QUESTIONS
# -----------------------------------------------------------------------------
q1 = qdf("SELECT COUNT(*) AS delivered_orders_all_16wk FROM fct_orders_cm")

q2 = qdf("""
SELECT
    RANK() OVER (ORDER BY SUM(net_gmv) DESC)::INTEGER AS city_rank,
    city,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv
FROM fct_orders_cm
WHERE since_launch
GROUP BY city
ORDER BY city_rank
""")

q3 = qdf("""
SELECT
    SUM(CASE WHEN is_night THEN 1 ELSE 0 END)::BIGINT AS night_orders,
    COUNT(*)::BIGINT AS total_orders,
    ROUND(100.0 * SUM(CASE WHEN is_night THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_share_pct
FROM fct_orders_cm
WHERE since_launch
""")

q4 = qdf("""
SELECT
    period,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_gmv), 2) AS aov_net_gmv,
    ROUND(MEDIAN(gmv), 2) AS median_gmv
FROM fct_orders_cm
WHERE since_launch
GROUP BY period
ORDER BY period
""")

q5 = qdf("""
SELECT
    period,
    COUNT(*) AS orders,
    SUM(CASE WHEN is_on_time THEN 1 ELSE 0 END)::BIGINT AS on_time_orders,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
    ROUND(AVG(delivered_minutes), 2) AS avg_delivered_min,
    ROUND(AVG(promised_minutes), 2) AS avg_promised_min
FROM fct_orders_cm
WHERE since_launch
GROUP BY period
ORDER BY period
""")

q6 = qdf("""
WITH order_agg AS (
    SELECT
        period,
        COUNT(*) AS orders,
        SUM(gmv) AS gmv,
        SUM(discount) AS discount,
        SUM(delivery_fee) AS delivery_fee,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(net_revenue_net_of_refund_margin) AS net_revenue_ref_adj,
        SUM(net_revenue_full_refund_writeoff) AS net_revenue_full_wo
    FROM fct_orders_cm
    WHERE since_launch
    GROUP BY period
),
store_cost AS (
    SELECT 'Night' AS period, SUM(fixed_night_store_cost) AS night_store_cost FROM fct_store_nights
    UNION ALL SELECT 'Day', 0.0
)
SELECT
    o.period,
    o.orders,
    ROUND(o.gmv / o.orders, 2) AS aov_gmv,
    ROUND(o.discount / o.orders, 2) AS discount_per_order,
    ROUND(0.22 * (o.gmv - o.discount) / o.orders, 2) AS gross_margin_goods_per_order,
    ROUND(o.delivery_fee / o.orders, 2) AS delivery_fee_per_order,
    ROUND(o.net_revenue / o.orders, 2) AS net_rev_per_order,
    ROUND(o.rider_cost / o.orders, 2) AS rider_cost_per_order,
    ROUND(o.packaging_cost / o.orders, 2) AS packaging_per_order,
    ROUND(sc.night_store_cost / o.orders, 2) AS night_store_cost_per_order,
    ROUND((o.net_revenue - o.rider_cost - o.packaging_cost) / o.orders, 2) AS var_cm_ex_store,
    ROUND((o.net_revenue - o.rider_cost - o.packaging_cost - sc.night_store_cost) / o.orders, 2) AS cm_per_order,
    ROUND((o.net_revenue_ref_adj - o.rider_cost - o.packaging_cost - sc.night_store_cost) / o.orders, 2) AS cm_per_order_refund_adj,
    ROUND((o.net_revenue_full_wo - o.rider_cost - o.packaging_cost - sc.night_store_cost) / o.orders, 2) AS cm_per_order_full_refund_wo,
    ROUND(o.net_revenue - o.rider_cost - o.packaging_cost - sc.night_store_cost, 2) AS total_cm,
    ROUND(sc.night_store_cost, 2) AS total_night_store_cost
FROM order_agg o
JOIN store_cost sc USING (period)
ORDER BY o.period
""")

q7 = qdf("""
WITH city_orders AS (
    SELECT
        city,
        COUNT(*) AS night_orders,
        SUM(gmv) AS gmv,
        SUM(discount) AS discount,
        SUM(delivery_fee) AS delivery_fee,
        SUM(net_revenue) AS net_revenue,
        SUM(rider_cost) AS rider_cost,
        SUM(packaging_cost) AS packaging_cost,
        SUM(net_revenue_net_of_refund_margin) AS net_revenue_ref_adj,
        SUM(refund_gmv) AS refund_gmv
    FROM fct_orders_cm
    WHERE since_launch AND is_night
    GROUP BY city
),
city_store_cost AS (
    SELECT city, COUNT(*) AS store_nights, SUM(fixed_night_store_cost) AS night_store_cost
    FROM fct_store_nights GROUP BY city
)
SELECT
    o.city,
    o.night_orders,
    s.store_nights,
    ROUND(o.night_orders::DOUBLE / s.store_nights, 2) AS orders_per_store_night,
    ROUND(o.gmv / o.night_orders, 2) AS aov_gmv,
    ROUND(o.discount / o.night_orders, 2) AS discount_per_order,
    ROUND(o.delivery_fee / o.night_orders, 2) AS delivery_fee_per_order,
    ROUND(o.net_revenue / o.night_orders, 2) AS net_rev_per_order,
    ROUND(o.rider_cost / o.night_orders, 2) AS rider_cost_per_order,
    ROUND(o.packaging_cost / o.night_orders, 2) AS packaging_per_order,
    ROUND(s.night_store_cost / o.night_orders, 2) AS store_cost_per_order,
    ROUND((o.net_revenue - o.rider_cost - o.packaging_cost) / o.night_orders, 2) AS var_cm_ex_store,
    ROUND((o.net_revenue - o.rider_cost - o.packaging_cost - s.night_store_cost) / o.night_orders, 2) AS cm_per_night_order,
    ROUND((o.net_revenue_ref_adj - o.rider_cost - o.packaging_cost - s.night_store_cost) / o.night_orders, 2) AS cm_per_night_order_ref_adj,
    ROUND(o.net_revenue - o.rider_cost - o.packaging_cost - s.night_store_cost, 2) AS total_night_cm,
    ROUND(100.0 * o.refund_gmv / o.gmv, 2) AS refund_rate_gmv_pct
FROM city_orders o
JOIN city_store_cost s USING (city)
ORDER BY cm_per_night_order ASC
""")

q8 = qdf("""
WITH cust_night AS (
    SELECT customer_id, COUNT(*) AS night_orders
    FROM fct_orders_cm
    WHERE since_launch AND is_night
    GROUP BY customer_id
)
SELECT
    COUNT(*) AS night_customers,
    SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END)::BIGINT AS repeat_customers,
    SUM(CASE WHEN night_orders >= 3 THEN 1 ELSE 0 END)::BIGINT AS power_customers_3plus,
    ROUND(100.0 * SUM(CASE WHEN night_orders >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS night_repeat_rate_pct,
    ROUND(AVG(night_orders), 3) AS avg_night_orders_per_buyer
FROM cust_night
""")

q9 = qdf("""
SELECT
    period,
    ROUND(SUM(refund_gmv), 2) AS refunded_gmv,
    ROUND(SUM(gmv), 2) AS gross_gmv,
    ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_gmv_pct,
    ROUND(100.0 * AVG(CASE WHEN is_refunded THEN 1.0 ELSE 0.0 END), 2) AS refund_rate_orders_pct
FROM fct_orders_cm
WHERE since_launch
GROUP BY period
ORDER BY period
""")

q10 = qdf("""
SELECT
    (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM stg_orders_dedup) AS dup_rows_removed_all_statuses,
    (SELECT COUNT(*) FROM stg_orders WHERE NOT is_test) - (SELECT COUNT(*) FROM stg_orders_clean) AS dup_rows_removed_excl_test,
    (SELECT COUNT(*) FROM stg_orders WHERE status = 'DELIVERED') - (SELECT COUNT(*) FROM stg_orders_dedup WHERE status = 'DELIVERED') AS dup_rows_removed_delivered_incl_test,
    (SELECT COUNT(*) FROM stg_orders WHERE status = 'DELIVERED' AND NOT is_test) - (SELECT COUNT(*) FROM fct_orders_cm) AS dup_rows_removed_delivered_excl_test
""")

q11 = qdf("""
SELECT
    COUNT(*) AS raw_utc_rows,
    SUM(CASE WHEN created_at_raw LIKE '%Z' THEN 1 ELSE 0 END)::BIGINT AS raw_rows_ending_Z,
    ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM raw_orders), 2) AS pct_of_raw
FROM stg_orders
WHERE source_system = 'legacy_pos'
""")

q12 = qdf("""
WITH user_night AS (
    SELECT
        e.customer_id,
        e.experiment_group,
        COUNT(o.order_id) AS night_orders
    FROM dim_experiment e
    LEFT JOIN fct_orders_cm o
        ON e.customer_id = o.customer_id AND o.since_launch AND o.is_night
    GROUP BY 1, 2
),
grp AS (
    SELECT
        experiment_group,
        COUNT(*) AS assigned_users,
        SUM(night_orders)::BIGINT AS total_night_orders,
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
ORDER BY experiment_group
""")

# -----------------------------------------------------------------------------
# M2: UNIT ECONOMICS DETAIL
# -----------------------------------------------------------------------------
ue_hour_band = qdf("""
SELECT
    hour_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(0.22 * (gmv - discount)), 2) AS gm_goods,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
    ROUND(AVG(rider_cost), 2) AS rider_cost,
    ROUND(AVG(packaging_cost), 2) AS packaging_cost,
    ROUND(AVG(night_store_cost_alloc), 2) AS night_store_cost,
    ROUND(AVG(variable_cm_ex_store), 2) AS var_cm_ex_store,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm
FROM fct_orders_cm
WHERE since_launch
GROUP BY hour_band
ORDER BY hour_band
""")

ue_city_period = qdf("""
SELECT
    city,
    period,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
    ROUND(AVG(rider_cost), 2) AS rider_cost,
    ROUND(AVG(packaging_cost), 2) AS packaging_cost,
    ROUND(AVG(night_store_cost_alloc), 2) AS night_store_cost,
    ROUND(AVG(variable_cm_ex_store), 2) AS var_cm_ex_store,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM fct_orders_cm
WHERE since_launch
GROUP BY city, period
ORDER BY period DESC, cm_per_order ASC
""")

ue_city_hourband = qdf("""
SELECT
    city,
    hour_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
    ROUND(AVG(rider_cost), 2) AS rider_cost,
    ROUND(AVG(packaging_cost), 2) AS packaging_cost,
    ROUND(AVG(night_store_cost_alloc), 2) AS night_store_cost,
    ROUND(AVG(variable_cm_ex_store), 2) AS var_cm_ex_store,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm
FROM fct_orders_cm
WHERE since_launch
GROUP BY city, hour_band
ORDER BY city, hour_band
""")

ue_night_hour = qdf("""
SELECT
    hour_ist,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
    ROUND(AVG(rider_cost), 2) AS rider_cost,
    ROUND(AVG(packaging_cost), 2) AS packaging_cost,
    ROUND(AVG(night_store_cost_alloc), 2) AS store_cost_alloc,
    ROUND(AVG(variable_cm_ex_store), 2) AS var_cm_ex_store,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm
FROM fct_orders_cm
WHERE since_launch AND is_night
GROUP BY hour_ist
ORDER BY hour_ist
""")

ue_breakeven = qdf("""
SELECT
    city,
    COUNT(*) AS night_orders,
    ROUND(AVG(variable_cm_ex_store), 2) AS var_cm_per_order,
    ROUND(2300.0 / NULLIF(AVG(variable_cm_ex_store), 0), 1) AS breakeven_orders_per_store_night,
    ROUND(COUNT(*)::DOUBLE / (4 * 56), 1) AS actual_orders_per_store_night,
    ROUND((COUNT(*)::DOUBLE / (4 * 56)) - (2300.0 / NULLIF(AVG(variable_cm_ex_store), 0)), 1) AS gap_to_breakeven
FROM fct_orders_cm
WHERE since_launch AND is_night
GROUP BY city
ORDER BY gap_to_breakeven ASC
""")

# Break-even under CONTROL ONLY (₹25 delivery fee) vs FREE_DELIVERY (₹0 fee)!
ue_exp_cm = qdf("""
SELECT
    experiment_group,
    COUNT(*) AS night_orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
    ROUND(AVG(rider_cost), 2) AS rider_cost,
    ROUND(AVG(packaging_cost), 2) AS packaging_cost,
    ROUND(AVG(variable_cm_ex_store), 2) AS var_cm_ex_store,
    ROUND(AVG(night_store_cost_alloc), 2) AS store_cost_alloc,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(variable_cm_ex_store), 2) AS total_var_cm_ex_store,
    ROUND(SUM(contribution_margin), 2) AS total_cm
FROM fct_orders_cm
WHERE since_launch AND is_night
GROUP BY experiment_group
ORDER BY experiment_group
""")

ue_city_exp_cm = qdf("""
SELECT
    city,
    experiment_group,
    COUNT(*) AS night_orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(delivery_fee), 2) AS avg_delivery_fee,
    ROUND(AVG(variable_cm_ex_store), 2) AS var_cm_ex_store,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(variable_cm_ex_store), 2) AS total_var_cm_ex_store
FROM fct_orders_cm
WHERE since_launch AND is_night
GROUP BY city, experiment_group
ORDER BY city, experiment_group
""")

# Also check store-night distribution (which stores/days are profitable!)
ue_store_nights = qdf("""
SELECT
    city,
    store_id,
    COUNT(*) AS nights,
    SUM(night_orders) AS total_orders,
    ROUND(AVG(night_orders), 1) AS avg_orders_per_night,
    ROUND(AVG(store_night_cm), 2) AS avg_cm_per_night,
    SUM(CASE WHEN store_night_cm > 0 THEN 1 ELSE 0 END)::BIGINT AS profitable_nights,
    ROUND(SUM(store_night_cm), 2) AS total_cm
FROM fct_store_nights
GROUP BY city, store_id
ORDER BY city, store_id
""")

# -----------------------------------------------------------------------------
# M4: EXPERIMENT READOUT (RIGOROUS STATISTICAL ANALYSIS)
# -----------------------------------------------------------------------------
users = qdf("""
WITH pre AS (
    SELECT
        customer_id,
        COUNT(*) AS pre_day_orders,
        SUM(gmv) AS pre_day_gmv,
        SUM(variable_cm_ex_store) AS pre_day_cm
    FROM fct_orders_cm
    WHERE NOT since_launch
    GROUP BY customer_id
),
post_night AS (
    SELECT
        customer_id,
        COUNT(*) AS night_orders,
        SUM(gmv) AS night_gmv,
        SUM(net_gmv) AS night_net_gmv,
        SUM(net_revenue) AS night_net_rev,
        SUM(variable_cm_ex_store) AS night_var_cm,
        SUM(contribution_margin) AS night_cm_alloc,
        SUM(refund_gmv) AS night_refund_gmv
    FROM fct_orders_cm
    WHERE since_launch AND is_night
    GROUP BY customer_id
),
post_day AS (
    SELECT
        customer_id,
        COUNT(*) AS post_day_orders,
        SUM(gmv) AS post_day_gmv,
        SUM(variable_cm_ex_store) AS post_day_cm
    FROM fct_orders_cm
    WHERE since_launch AND NOT is_night
    GROUP BY customer_id
)
SELECT
    e.customer_id,
    e.experiment_group,
    c.city,
    c.signup_date,
    COALESCE(pre.pre_day_orders, 0) AS pre_day_orders,
    COALESCE(pre.pre_day_gmv, 0.0) AS pre_day_gmv,
    COALESCE(pre.pre_day_cm, 0.0) AS pre_day_cm,
    COALESCE(pn.night_orders, 0) AS night_orders,
    (COALESCE(pn.night_orders, 0) > 0)::INTEGER AS converted_night,
    COALESCE(pn.night_gmv, 0.0) AS night_gmv,
    COALESCE(pn.night_net_gmv, 0.0) AS night_net_gmv,
    COALESCE(pn.night_net_rev, 0.0) AS night_net_rev,
    COALESCE(pn.night_var_cm, 0.0) AS night_var_cm,
    COALESCE(pn.night_cm_alloc, 0.0) AS night_cm_alloc,
    COALESCE(pn.night_refund_gmv, 0.0) AS night_refund_gmv,
    COALESCE(pd.post_day_orders, 0) AS post_day_orders,
    COALESCE(pd.post_day_gmv, 0.0) AS post_day_gmv,
    COALESCE(pd.post_day_cm, 0.0) AS post_day_cm,
    (COALESCE(pn.night_orders, 0) + COALESCE(pd.post_day_orders, 0)) AS total_post_orders,
    (COALESCE(pn.night_var_cm, 0.0) + COALESCE(pd.post_day_cm, 0.0)) AS total_post_var_cm
FROM dim_experiment e
JOIN dim_customers c USING (customer_id)
LEFT JOIN pre USING (customer_id)
LEFT JOIN post_night pn USING (customer_id)
LEFT JOIN post_day pd USING (customer_id)
""")

users["is_treat"] = (users["experiment_group"] == "free_delivery").astype(int)
n_t = int(users["is_treat"].sum())
n_c = int(len(users) - n_t)

# 1. Sample Ratio Mismatch (SRM) chi-square test
srm_chi2, srm_p = stats.chisquare([n_t, n_c], f_exp=[len(users) / 2, len(users) / 2])

# 2. Pre-experiment balance checks (city distribution, pre_day_orders, pre_day_gmv, signup_date)
city_ct = pd.crosstab(users["city"], users["experiment_group"])
city_chi2, city_p, _, _ = stats.chi2_contingency(city_ct)

def welch_diff(col: str, df: pd.DataFrame = users, rel_lift: bool = True) -> dict:
    a = df.loc[df["experiment_group"] == "free_delivery", col].to_numpy(dtype=float)
    b = df.loc[df["experiment_group"] == "control", col].to_numpy(dtype=float)
    ma, mb = a.mean(), b.mean()
    diff = ma - mb
    va, vb = a.var(ddof=1), b.var(ddof=1)
    se = np.sqrt(va / len(a) + vb / len(b))
    # Welch-Satterthwaite df
    df_w = (va / len(a) + vb / len(b)) ** 2 / ((va / len(a)) ** 2 / (len(a) - 1) + (vb / len(b)) ** 2 / (len(b) - 1))
    t_crit = stats.t.ppf(0.975, df_w)
    t_stat, p_val = stats.ttest_ind(a, b, equal_var=False)
    res = {
        "metric": col,
        "n_treat": int(len(a)),
        "n_ctrl": int(len(b)),
        "mean_treat": round(float(ma), 5),
        "mean_ctrl": round(float(mb), 5),
        "diff": round(float(diff), 5),
        "se": round(float(se), 5),
        "ci_low": round(float(diff - t_crit * se), 5),
        "ci_high": round(float(diff + t_crit * se), 5),
        "t_stat": round(float(t_stat), 4),
        "p_value": float(p_val),
    }
    if rel_lift and mb != 0:
        lift = diff / mb
        # Delta method SE for ratio ma/mb - 1
        se_ratio = abs(ma / mb) * np.sqrt((va / len(a)) / (ma ** 2) + (vb / len(b)) / (mb ** 2))
        res["lift_pct"] = round(float(100 * lift), 2)
        res["lift_ci_low_pct"] = round(float(100 * (lift - 1.96 * se_ratio)), 2)
        res["lift_ci_high_pct"] = round(float(100 * (lift + 1.96 * se_ratio)), 2)
    return res

# Two-proportion z-test for conversion
p_t = users.loc[users["is_treat"] == 1, "converted_night"].mean()
p_c = users.loc[users["is_treat"] == 0, "converted_night"].mean()
p_pool = users["converted_night"].mean()
z_conv = (p_t - p_c) / np.sqrt(p_pool * (1 - p_pool) * (1 / n_t + 1 / n_c))
p_conv = 2 * (1 - stats.norm.cdf(abs(z_conv)))

# Pre-launch balance
users["signup_days"] = (pd.to_datetime(users["signup_date"]) - pd.Timestamp("2025-01-01")).dt.days
balance_checks = [
    welch_diff("pre_day_orders"),
    welch_diff("pre_day_gmv"),
    welch_diff("signup_days", rel_lift=False),
]

# Primary ITT outcomes (per assigned user)
exp_itt = [
    welch_diff("converted_night"),
    welch_diff("night_orders"),
    welch_diff("night_gmv"),
    welch_diff("night_net_rev"),
    welch_diff("night_var_cm"),
    welch_diff("night_cm_alloc"),
    welch_diff("post_day_orders"),
    welch_diff("post_day_cm"),
    welch_diff("total_post_orders"),
    welch_diff("total_post_var_cm"),
]

# Conditional outcomes (among night buyers / order-level)
buyers = users[users["night_orders"] > 0].copy()
buyers["night_repeat_2plus"] = (buyers["night_orders"] >= 2).astype(int)
exp_buyers = [
    welch_diff("night_orders", buyers),
    welch_diff("night_repeat_2plus", buyers),
]

# Order-level AOV & CM (note: post-treatment selection caveat!)
night_ord_df = qdf("""
SELECT
    experiment_group,
    city,
    week_num,
    gmv,
    discount,
    delivery_fee,
    net_revenue,
    variable_cm_ex_store,
    contribution_margin,
    is_on_time::INTEGER AS is_on_time,
    is_refunded::INTEGER AS is_refunded,
    (promo_code = 'NIGHT15')::INTEGER AS used_night15
FROM fct_orders_cm
WHERE since_launch AND is_night
""")
exp_order_level = [
    welch_diff("gmv", night_ord_df),
    welch_diff("net_revenue", night_ord_df),
    welch_diff("variable_cm_ex_store", night_ord_df),
    welch_diff("contribution_margin", night_ord_df),
    welch_diff("is_on_time", night_ord_df),
    welch_diff("is_refunded", night_ord_df),
    welch_diff("used_night15", night_ord_df),
]

# Weekly novelty effect check (Weeks 9 to 16)
wk_user = qdf("""
SELECT
    e.experiment_group,
    w.week_num,
    COUNT(DISTINCT e.customer_id) AS assigned_users,
    COUNT(o.order_id) AS night_orders,
    COUNT(DISTINCT o.customer_id) AS active_night_users,
    COALESCE(SUM(o.gmv), 0.0) AS night_gmv,
    COALESCE(SUM(o.variable_cm_ex_store), 0.0) AS night_var_cm
FROM dim_experiment e
CROSS JOIN (SELECT DISTINCT week_num FROM fct_orders_cm WHERE since_launch) w
LEFT JOIN fct_orders_cm o
    ON e.customer_id = o.customer_id
    AND o.since_launch
    AND o.is_night
    AND o.week_num = w.week_num
GROUP BY 1, 2
ORDER BY 2, 1
""")

# Compute week-by-week lift & 95% CI on night_orders per assigned user (exact Poisson/Welch via user-week table)
wk_rows = []
wk_user_raw = qdf("""
SELECT
    w.week_num,
    e.customer_id,
    e.experiment_group,
    COUNT(o.order_id) AS night_orders
FROM dim_experiment e
CROSS JOIN (SELECT DISTINCT week_num FROM fct_orders_cm WHERE since_launch) w
LEFT JOIN fct_orders_cm o
    ON e.customer_id = o.customer_id AND o.since_launch AND o.is_night AND o.week_num = w.week_num
GROUP BY 1, 2, 3
""")
for wk in sorted(wk_user_raw["week_num"].unique()):
    sub = wk_user_raw[wk_user_raw["week_num"] == wk]
    wres = welch_diff("night_orders", sub)
    wres["week_num"] = int(wk)
    wres["orders_treat"] = int(sub.loc[sub["experiment_group"] == "free_delivery", "night_orders"].sum())
    wres["orders_ctrl"] = int(sub.loc[sub["experiment_group"] == "control", "night_orders"].sum())
    wres["conv_treat_pct"] = round(100 * float((sub.loc[sub["experiment_group"] == "free_delivery", "night_orders"] > 0).mean()), 3)
    wres["conv_ctrl_pct"] = round(100 * float((sub.loc[sub["experiment_group"] == "control", "night_orders"] > 0).mean()), 3)
    wk_rows.append(wres)

# Test novelty trend: linear regression of weekly lift % on week_num (9..16)
wk_df = pd.DataFrame(wk_rows)
slope_lift, intercept_lift, r_lift, p_trend_lift, se_lift = stats.linregress(wk_df["week_num"], wk_df["lift_pct"])
slope_ctrl, _, _, p_trend_ctrl, _ = stats.linregress(wk_df["week_num"], wk_df["mean_ctrl"])
slope_treat, _, _, p_trend_treat, _ = stats.linregress(wk_df["week_num"], wk_df["mean_treat"])

# Early (Weeks 9-10) vs Late (Weeks 15-16) lift comparison
early = wk_user_raw[wk_user_raw["week_num"].isin([9, 10])].groupby(["customer_id", "experiment_group"])["night_orders"].sum().reset_index()
late = wk_user_raw[wk_user_raw["week_num"].isin([15, 16])].groupby(["customer_id", "experiment_group"])["night_orders"].sum().reset_index()
early_res = welch_diff("night_orders", early)
late_res = welch_diff("night_orders", late)

# City-level experiment heterogeneity
city_exp_rows = []
for city in sorted(users["city"].unique()):
    sub = users[users["city"] == city]
    r_ord = welch_diff("night_orders", sub)
    r_cm = welch_diff("night_var_cm", sub)
    r_conv = welch_diff("converted_night", sub)
    city_exp_rows.append({
        "city": city,
        "n_treat": r_ord["n_treat"],
        "n_ctrl": r_ord["n_ctrl"],
        "orders_per_user_treat": r_ord["mean_treat"],
        "orders_per_user_ctrl": r_ord["mean_ctrl"],
        "lift_pct": r_ord["lift_pct"],
        "lift_ci_low_pct": r_ord["lift_ci_low_pct"],
        "lift_ci_high_pct": r_ord["lift_ci_high_pct"],
        "orders_p_value": r_ord["p_value"],
        "conv_treat_pct": round(100 * r_conv["mean_treat"], 2),
        "conv_ctrl_pct": round(100 * r_conv["mean_ctrl"], 2),
        "var_cm_per_user_treat": r_cm["mean_treat"],
        "var_cm_per_user_ctrl": r_cm["mean_ctrl"],
        "var_cm_diff_per_user": r_cm["diff"],
        "var_cm_p_value": r_cm["p_value"],
    })

# -----------------------------------------------------------------------------
# BONUS 1: DO NIGHT USERS ORDER MORE DURING THE DAY TOO? (Halo vs Cannibalization)
# -----------------------------------------------------------------------------
# A) Experimental (causal!) test: free_delivery increases night orders by ~15%;
#    if night ordering causes a day-order halo (or cannibalization), post_day_orders
#    should differ between free_delivery and control!
# B) Observational Difference-in-Differences (pre Wk 1-8 vs post Wk 9-16):
#    compare day-order change of users who became night buyers vs never-night users.
#    (Plus explain selection bias / why the RCT test is stronger!)
users["is_night_buyer"] = (users["night_orders"] > 0).astype(int)
users["day_delta"] = users["post_day_orders"] - users["pre_day_orders"]
users["day_gmv_delta"] = users["post_day_gmv"] - users["pre_day_gmv"]
users["day_cm_delta"] = users["post_day_cm"] - users["pre_day_cm"]

nb = users[users["is_night_buyer"] == 1]
nnb = users[users["is_night_buyer"] == 0]
did_t, did_p = stats.ttest_ind(nb["day_delta"], nnb["day_delta"], equal_var=False)
did_diff = nb["day_delta"].mean() - nnb["day_delta"].mean()

# Heavy night buyers (2+ orders) vs 1 order vs 0 orders
tier_rows = []
for label, mask in [("0 night orders", users["night_orders"] == 0),
                    ("1 night order", users["night_orders"] == 1),
                    ("2-3 night orders", users["night_orders"].between(2, 3)),
                    ("4+ night orders", users["night_orders"] >= 4)]:
    s = users[mask]
    tier_rows.append({
        "tier": label,
        "users": int(len(s)),
        "pre_day_orders": round(float(s["pre_day_orders"].mean()), 3),
        "post_day_orders": round(float(s["post_day_orders"].mean()), 3),
        "day_delta": round(float(s["day_delta"].mean()), 3),
        "day_pct_change": round(100 * float((s["post_day_orders"].mean() / s["pre_day_orders"].mean()) - 1), 2) if s["pre_day_orders"].mean() > 0 else 0.0,
        "total_post_orders": round(float(s["total_post_orders"].mean()), 3),
    })

# Also check pre->post TOTAL day orders across all users (week 1-8 vs week 9-16)
overall_day_pre = qdf("SELECT COUNT(*) AS n, ROUND(SUM(gmv), 2) AS gmv FROM fct_orders_cm WHERE NOT since_launch")
overall_day_post = qdf("SELECT COUNT(*) AS n, ROUND(SUM(gmv), 2) AS gmv FROM fct_orders_cm WHERE since_launch AND NOT is_night")

# Bonus 1 causal test: DiD on day orders across experiment arms (free_delivery vs control)
exp_day_did = welch_diff("day_delta", users, rel_lift=False)

# -----------------------------------------------------------------------------
# BONUS 2: 4-WEEK NIGHT DEMAND FORECAST (Weeks 17-20: Nov 23 - Dec 20, 2026)
# -----------------------------------------------------------------------------
daily_night = qdf("""
SELECT
    order_date_ist AS dt,
    week_num,
    EXTRACT(DOW FROM order_date_ist)::INTEGER AS dow,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(SUM(variable_cm_ex_store), 2) AS var_cm_ex_store,
    ROUND(SUM(contribution_margin), 2) AS cm
FROM fct_orders_cm
WHERE since_launch AND is_night
GROUP BY 1, 2, 3
ORDER BY 1
""")
daily_night["t"] = np.arange(len(daily_night))
daily_night["dt"] = pd.to_datetime(daily_night["dt"])

# Compare 3 models cleanly with a 14-day holdout backtest (train Wk 9-14 = 42 days, test Wk 15-16 = 14 days):
#   Model A: Seasonal Naive (same day-of-week avg from last 4 weeks)
#   Model B: Trend + Day-of-Week OLS (capturing post-launch novelty decay)
#   Model C: Log-linear Damped Trend (sqrt(t+1) or 1/(t+1) novelty decay) + Day-of-Week OLS
#   (Plus check residual std for 80% & 95% prediction intervals!)
train = daily_night.iloc[:42].copy()
test = daily_night.iloc[42:].copy()

def fit_predict_dow_ols(tr_df, fut_df, mode="linear"):
    X_tr = pd.get_dummies(tr_df["dow"], prefix="d", drop_first=True, dtype=float)
    X_fu = pd.get_dummies(fut_df["dow"], prefix="d", drop_first=True, dtype=float).reindex(columns=X_tr.columns, fill_value=0.0)
    if mode == "linear":
        X_tr["trend"] = tr_df["t"].to_numpy(dtype=float)
        X_fu["trend"] = fut_df["t"].to_numpy(dtype=float)
    elif mode == "log_decay":
        X_tr["trend"] = np.log1p(tr_df["t"].to_numpy(dtype=float))
        X_fu["trend"] = np.log1p(fut_df["t"].to_numpy(dtype=float))
    elif mode == "steady":
        pass  # day-of-week only (post-novelty steady state)
    X_tr.insert(0, "const", 1.0)
    X_fu.insert(0, "const", 1.0)
    y_tr = tr_df["orders"].to_numpy(dtype=float)
    beta, _, _, _ = np.linalg.lstsq(X_tr.to_numpy(), y_tr, rcond=None)
    pred_tr = X_tr.to_numpy() @ beta
    pred_fu = X_fu.to_numpy() @ beta
    resid = y_tr - pred_tr
    rmse = float(np.sqrt(np.mean(resid ** 2)))
    return pred_fu, rmse, resid, beta

# Backtest
bt_metrics = []
for mname in ["steady", "linear", "log_decay"]:
    pf, _, _, _ = fit_predict_dow_ols(train, test, mode=mname)
    mae = float(np.mean(np.abs(test["orders"].to_numpy() - pf)))
    mape = float(np.mean(np.abs((test["orders"].to_numpy() - pf) / test["orders"].to_numpy())) * 100)
    rmse = float(np.sqrt(np.mean((test["orders"].to_numpy() - pf) ** 2)))
    bt_metrics.append({"model": mname, "mae": round(mae, 2), "rmse": round(rmse, 2), "mape_pct": round(mape, 2)})

# Also seasonal naive (last 28 days of train mean by dow)
sn_map = train.iloc[-28:].groupby("dow")["orders"].mean().to_dict()
sn_pred = test["dow"].map(sn_map).to_numpy(dtype=float)
bt_metrics.append({
    "model": "seasonal_naive_4wk",
    "mae": round(float(np.mean(np.abs(test["orders"].to_numpy() - sn_pred))), 2),
    "rmse": round(float(np.sqrt(np.mean((test["orders"].to_numpy() - sn_pred) ** 2))), 2),
    "mape_pct": round(float(np.mean(np.abs((test["orders"].to_numpy() - sn_pred) / test["orders"].to_numpy())) * 100), 2),
})

# Pick best backtest model (lowest RMSE) and generate 28-day forecast (Weeks 17-20)
best_model = min(bt_metrics, key=lambda x: x["rmse"])["model"]
fut_dates = pd.date_range("2026-11-23", periods=28, freq="D")
fut_df = pd.DataFrame({
    "dt": fut_dates,
    "t": np.arange(len(daily_night), len(daily_night) + 28),
    "dow": fut_dates.dayofweek.map(lambda d: (d + 1) % 7),  # Match DuckDB DOW: 0=Sun..6=Sat
    "week_num": np.repeat([17, 18, 19, 20], 7),
})

# Fit log_decay (and linear) on all 56 days for forecasting
fc_mode = best_model if best_model in ("steady", "linear", "log_decay") else "log_decay"
fc_pred, fc_rmse, fc_resid, _ = fit_predict_dow_ols(daily_night, fut_df, mode=fc_mode)
# Also compute steady-state baseline (last 4 weeks) for comparison
fc_steady, _, _, _ = fit_predict_dow_ols(daily_night.iloc[28:], fut_df, mode="steady")
fut_df["forecast_orders"] = np.round(fc_pred, 1)
fut_df["ci80_low"] = np.round(fc_pred - 1.2816 * fc_rmse, 1)
fut_df["ci80_high"] = np.round(fc_pred + 1.2816 * fc_rmse, 1)
fut_df["ci95_low"] = np.round(fc_pred - 1.96 * fc_rmse, 1)
fut_df["ci95_high"] = np.round(fc_pred + 1.96 * fc_rmse, 1)
fut_df["forecast_steady_orders"] = np.round(fc_steady, 1)

# Weekly forecast summary
avg_var_cm_night = float(q6.loc[q6["period"] == "Night", "var_cm_ex_store"].iloc[0])
avg_gmv_night = float(q4.loc[q4["period"] == "Night", "aov_gmv"].iloc[0])
wk_forecast = (fut_df.groupby("week_num", as_index=False)
               .agg(forecast_orders=("forecast_orders", "sum"),
                    ci80_low=("ci80_low", "sum"),
                    ci80_high=("ci80_high", "sum"),
                    ci95_low=("ci95_low", "sum"),
                    ci95_high=("ci95_high", "sum"),
                    steady_orders=("forecast_steady_orders", "sum")))
# Note: weekly sum CI uses sqrt(7)*rmse for proper aggregation variance
wk_forecast["ci95_low"] = np.round(wk_forecast["forecast_orders"] - 1.96 * np.sqrt(7) * fc_rmse, 0)
wk_forecast["ci95_high"] = np.round(wk_forecast["forecast_orders"] + 1.96 * np.sqrt(7) * fc_rmse, 0)
wk_forecast["ci80_low"] = np.round(wk_forecast["forecast_orders"] - 1.2816 * np.sqrt(7) * fc_rmse, 0)
wk_forecast["ci80_high"] = np.round(wk_forecast["forecast_orders"] + 1.2816 * np.sqrt(7) * fc_rmse, 0)
wk_forecast["est_gmv"] = np.round(wk_forecast["forecast_orders"] * avg_gmv_night, 0)
wk_forecast["est_fixed_store_cost"] = 16 * 7 * 2300.0
wk_forecast["est_cm"] = np.round(wk_forecast["forecast_orders"] * avg_var_cm_night - wk_forecast["est_fixed_store_cost"], 0)

# Save forecast CSV for dashboard
daily_export = pd.concat([
    daily_night[["dt", "week_num", "orders"]].assign(kind="actual", ci80_low=np.nan, ci80_high=np.nan, ci95_low=np.nan, ci95_high=np.nan),
    fut_df[["dt", "week_num", "forecast_orders", "ci80_low", "ci80_high", "ci95_low", "ci95_high"]].rename(columns={"forecast_orders": "orders"}).assign(kind="forecast"),
], ignore_index=True)
daily_export.to_csv(RESULTS / "night_demand_forecast.csv", index=False)

# Also weekly actuals for charts
weekly_actuals = qdf("""
SELECT
    week_num,
    MIN(order_date_ist) AS week_start,
    period,
    COUNT(*) AS orders,
    ROUND(SUM(gmv), 2) AS gmv,
    ROUND(SUM(net_gmv), 2) AS net_gmv,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm,
    ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
FROM fct_orders_cm
GROUP BY 1, 3
ORDER BY 1, 3
""")

# -----------------------------------------------------------------------------
# COMPILE SINGLE-SOURCE-OF-TRUTH JSON
# -----------------------------------------------------------------------------
summary = {
    "m1_data_quality": {
        "waterfall": df_to_records(dq_waterfall),
        "duplicates": df_to_records(dq_dups),
        "city_spellings": df_to_records(dq_cities),
        "tz_impact": df_to_records(dq_tz_impact)[0],
        "refund_shift": df_to_records(dq_refund_shift)[0],
    },
    "m3_twelve_questions": {
        "q1": df_to_records(q1)[0],
        "q2": df_to_records(q2),
        "q3": df_to_records(q3)[0],
        "q4": df_to_records(q4),
        "q5": df_to_records(q5),
        "q6": df_to_records(q6),
        "q7": df_to_records(q7),
        "q8": df_to_records(q8)[0],
        "q9": df_to_records(q9),
        "q10": df_to_records(q10)[0],
        "q11": df_to_records(q11)[0],
        "q12": df_to_records(q12),
    },
    "m2_unit_economics": {
        "by_hour_band": df_to_records(ue_hour_band),
        "by_city_period": df_to_records(ue_city_period),
        "by_city_hour_band": df_to_records(ue_city_hourband),
        "night_by_hour": df_to_records(ue_night_hour),
        "breakeven_by_city": df_to_records(ue_breakeven),
        "night_by_experiment_group": df_to_records(ue_exp_cm),
        "night_by_city_experiment_group": df_to_records(ue_city_exp_cm),
        "store_nights": df_to_records(ue_store_nights),
    },
    "m4_experiment": {
        "sample_sizes": {"free_delivery": n_t, "control": n_c, "total": int(len(users))},
        "srm_test": {"chi2": round(float(srm_chi2), 4), "p_value": round(float(srm_p), 4)},
        "city_balance_chi2": {"chi2": round(float(city_chi2), 4), "p_value": round(float(city_p), 4)},
        "conversion_z_test": {"p_treat": round(float(p_t), 5), "p_ctrl": round(float(p_c), 5), "z": round(float(z_conv), 4), "p_value": float(p_conv)},
        "balance_checks": balance_checks,
        "itt_outcomes": exp_itt,
        "buyer_conditional": exp_buyers,
        "order_level": exp_order_level,
        "weekly_novelty": wk_rows,
        "novelty_trends": {
            "lift_pct_slope_per_week": round(float(slope_lift), 3),
            "lift_pct_p_value": round(float(p_trend_lift), 4),
            "ctrl_orders_per_user_slope": round(float(slope_ctrl), 5),
            "ctrl_p_value": round(float(p_trend_ctrl), 4),
            "treat_orders_per_user_slope": round(float(slope_treat), 5),
            "treat_p_value": round(float(p_trend_treat), 4),
            "early_wk9_10": early_res,
            "late_wk15_16": late_res,
        },
        "city_heterogeneity": city_exp_rows,
    },
    "bonus_halo": {
        "causal_exp_post_day_orders": [x for x in exp_itt if x["metric"] in ("post_day_orders", "post_day_cm", "total_post_orders", "total_post_var_cm")],
        "causal_exp_day_did": exp_day_did,
        "observational_did": {
            "night_buyer_n": int(len(nb)),
            "non_night_buyer_n": int(len(nnb)),
            "night_buyer_day_delta": round(float(nb["day_delta"].mean()), 4),
            "non_night_buyer_day_delta": round(float(nnb["day_delta"].mean()), 4),
            "did_diff": round(float(did_diff), 4),
            "did_t_stat": round(float(did_t), 4),
            "did_p_value": float(did_p),
            "by_night_tier": tier_rows,
        },
        "overall_day_volume": {
            "pre_orders": int(overall_day_pre["n"].iloc[0]),
            "post_orders": int(overall_day_post["n"].iloc[0]),
            "pct_change": round(100 * (float(overall_day_post["n"].iloc[0]) / float(overall_day_pre["n"].iloc[0]) - 1), 2),
        },
    },
    "bonus_forecast": {
        "backtest_14d": bt_metrics,
        "selected_model": fc_mode,
        "in_sample_rmse_daily": round(float(fc_rmse), 2),
        "weekly_forecast": df_to_records(wk_forecast),
        "total_4wk_forecast_orders": round(float(wk_forecast["forecast_orders"].sum()), 0),
        "total_4wk_forecast_cm": round(float(wk_forecast["est_cm"].sum()), 0),
    },
    "weekly_actuals": df_to_records(weekly_actuals),
}

(RESULTS / "analysis_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

# Save clean answer table CSV
answer_rows = [
    ("Q1", "Delivered orders after cleaning (all 16 weeks)", f"{summary['m3_twelve_questions']['q1']['delivered_orders_all_16wk']:,}"),
    ("Q2", "Net GMV by city since launch (ranked)", "; ".join(f"#{r['city_rank']} {r['city']}: INR {r['net_gmv']:,.2f}" for r in summary['m3_twelve_questions']['q2'])),
    ("Q3", "Share of orders since launch that are night (%)", f"{summary['m3_twelve_questions']['q3']['night_share_pct']:.2f}% ({summary['m3_twelve_questions']['q3']['night_orders']:,} / {summary['m3_twelve_questions']['q3']['total_orders']:,})"),
    ("Q4", "Average order value (GMV) since launch", "; ".join(f"{r['period']}: INR {r['aov_gmv']:,.2f}" for r in summary['m3_twelve_questions']['q4'])),
    ("Q5", "On-time % since launch", "; ".join(f"{r['period']}: {r['on_time_pct']:.2f}%" for r in summary['m3_twelve_questions']['q5'])),
    ("Q6", "Contribution margin per order since launch", "; ".join(f"{r['period']}: INR {r['cm_per_order']:,.2f}" for r in summary['m3_twelve_questions']['q6'])),
    ("Q7", "City with most negative CM per night order", f"{summary['m3_twelve_questions']['q7'][0]['city']} (INR {summary['m3_twelve_questions']['q7'][0]['cm_per_night_order']:,.2f}/order)"),
    ("Q8", "Night repeat rate (2+ night orders since launch)", f"{summary['m3_twelve_questions']['q8']['night_repeat_rate_pct']:.2f}% ({summary['m3_twelve_questions']['q8']['repeat_customers']:,} / {summary['m3_twelve_questions']['q8']['night_customers']:,})"),
    ("Q9", "Refund rate (refunded GMV % of GMV) since launch", "; ".join(f"{r['period']}: {r['refund_rate_gmv_pct']:.2f}%" for r in summary['m3_twelve_questions']['q9'])),
    ("Q10", "Duplicate order rows removed", f"{summary['m3_twelve_questions']['q10']['dup_rows_removed_all_statuses']:,} (all statuses); {summary['m3_twelve_questions']['q10']['dup_rows_removed_excl_test']:,} excl. test; {summary['m3_twelve_questions']['q10']['dup_rows_removed_delivered_incl_test']:,} delivered"),
    ("Q11", "Raw rows stamped in UTC", f"{summary['m3_twelve_questions']['q11']['raw_utc_rows']:,} ({summary['m3_twelve_questions']['q11']['pct_of_raw']:.2f}%)"),
    ("Q12", "Night orders per assigned user & % lift", f"free_delivery: {summary['m3_twelve_questions']['q12'][1]['night_orders_per_user']:.4f}, control: {summary['m3_twelve_questions']['q12'][0]['night_orders_per_user']:.4f}, lift: +{summary['m3_twelve_questions']['q12'][0]['lift_pct']:.2f}%"),
]
pd.DataFrame(answer_rows, columns=["Question", "Metric", "Answer"]).to_csv(RESULTS / "twelve_questions_answers.csv", index=False)

# Pretty-print headline results
print("================ HEADLINE 12 QUESTIONS ================")
for q, m, a in answer_rows:
    print(f"  {q:4s} | {m:50s} | {a}")

print("\n================ Q6 UNIT ECONOMICS (NIGHT vs DAY) ================")
print(q6[["period", "orders", "aov_gmv", "discount_per_order", "delivery_fee_per_order", "net_rev_per_order", "rider_cost_per_order", "packaging_per_order", "night_store_cost_per_order", "var_cm_ex_store", "cm_per_order", "cm_per_order_refund_adj", "total_cm"]].to_string(index=False))

print("\n================ Q7 NIGHT CM BY CITY ================")
print(q7[["city", "night_orders", "orders_per_store_night", "aov_gmv", "net_rev_per_order", "rider_cost_per_order", "store_cost_per_order", "var_cm_ex_store", "cm_per_night_order", "total_night_cm"]].to_string(index=False))

print("\n================ NIGHT CM BY EXPERIMENT GROUP ================")
print(ue_exp_cm[["experiment_group", "night_orders", "aov_gmv", "avg_delivery_fee", "net_rev_per_order", "rider_cost", "var_cm_ex_store", "cm_per_order", "total_cm"]].to_string(index=False))

print("\n================ M4 EXPERIMENT SUMMARY ================")
print(f"SRM: free_delivery={n_t:,}, control={n_c:,}, chi2={srm_chi2:.4f}, p={srm_p:.4f}")
print(f"City balance chi2={city_chi2:.4f}, p={city_p:.4f}")
for r in balance_checks:
    print(f"  Balance {r['metric']:18s}: treat={r['mean_treat']:.4f}, ctrl={r['mean_ctrl']:.4f}, p={r['p_value']:.4f}")
print("\nITT Outcomes:")
for r in exp_itt:
    print(f"  {r['metric']:20s}: treat={r['mean_treat']:8.4f}, ctrl={r['mean_ctrl']:8.4f}, diff={r['diff']:+8.4f} [{r['ci_low']:+.4f}, {r['ci_high']:+.4f}], lift={r.get('lift_pct', 0):+6.2f}%, p={r['p_value']:.2e}")
print("\nOrder-level (caveat: selection):")
for r in exp_order_level:
    print(f"  {r['metric']:20s}: treat={r['mean_treat']:8.3f}, ctrl={r['mean_ctrl']:8.3f}, diff={r['diff']:+8.3f}, p={r['p_value']:.2e}")
print("\nWeekly Novelty:")
print(wk_df[["week_num", "mean_treat", "mean_ctrl", "lift_pct", "lift_ci_low_pct", "lift_ci_high_pct", "p_value"]].to_string(index=False))
print(f"Lift trend: slope={slope_lift:.3f} pp/wk, p={p_trend_lift:.4f} | ctrl slope={slope_ctrl:.5f} (p={p_trend_ctrl:.4f}) | treat slope={slope_treat:.5f} (p={p_trend_treat:.4f})")
print(f"Early (Wk 9-10) lift: {early_res['lift_pct']:+.2f}% | Late (Wk 15-16) lift: {late_res['lift_pct']:+.2f}%")

print("\nCity Heterogeneity:")
print(pd.DataFrame(city_exp_rows)[["city", "orders_per_user_treat", "orders_per_user_ctrl", "lift_pct", "lift_ci_low_pct", "lift_ci_high_pct", "var_cm_diff_per_user", "var_cm_p_value"]].to_string(index=False))

print("\n================ BONUS 1: HALO / CANNIBALIZATION ================")
print(f"Causal (exp post_day_orders delta): diff={exp_day_did['diff']:+.4f}, p={exp_day_did['p_value']:.4f}")
print(f"Observational DiD (night buyer vs non): diff={did_diff:+.4f}, p={did_p:.2e}")
print(pd.DataFrame(tier_rows).to_string(index=False))

print("\n================ BONUS 2: 4-WEEK FORECAST ================")
print("Backtest (14-day holdout):", bt_metrics)
print(f"Selected model: {fc_mode}, daily RMSE: {fc_rmse:.2f}")
print(wk_forecast.to_string(index=False))

con.close()
print("\nSaved results/analysis_summary.json and results/twelve_questions_answers.csv")
