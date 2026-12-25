-- =============================================================================
-- Zippto Night Owl — M2 Unit Economics Breakdowns (DuckDB SQL)
-- =============================================================================

-- U1. Contribution margin bridge by hour band (since launch)
SELECT
    hour_band,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(discount), 2) AS avg_discount,
    ROUND(AVG(0.22 * (gmv - discount)), 2) AS gross_margin_goods,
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
ORDER BY hour_band;

-- U2. Contribution margin by city x night/day (since launch)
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
    ROUND(SUM(contribution_margin), 2) AS total_cm
FROM fct_orders_cm
WHERE since_launch
GROUP BY city, period
ORDER BY period, cm_per_order;

-- U3. Night orders by individual hour (00, 01, 02, 03 IST)
--     Allocate store fixed cost evenly across store-night orders (or by hour share for intuition)
SELECT
    hour_ist,
    COUNT(*) AS orders,
    ROUND(AVG(gmv), 2) AS aov_gmv,
    ROUND(AVG(net_revenue), 2) AS net_rev_per_order,
    ROUND(AVG(rider_cost), 2) AS rider_cost,
    ROUND(AVG(packaging_cost), 2) AS packaging_cost,
    ROUND(AVG(night_store_cost_alloc), 2) AS store_cost_alloc,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm
FROM fct_orders_cm
WHERE since_launch AND is_night
GROUP BY hour_ist
ORDER BY hour_ist;

-- U4. Break-even orders per store-night by city (with avg variable CM per night order)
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
ORDER BY gap_to_breakeven;

-- U5. Night CM by experiment group (free_delivery vs control) — huge business insight!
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
    ROUND(AVG(contribution_margin), 2) AS cm_per_order,
    ROUND(SUM(contribution_margin), 2) AS total_cm
FROM fct_orders_cm
WHERE since_launch AND is_night
GROUP BY experiment_group
ORDER BY experiment_group;
