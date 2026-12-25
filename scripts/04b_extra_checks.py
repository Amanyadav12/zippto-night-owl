"""Extra diagnostic checks: signup_date balance, city x fee counterfactual P&L, night hour breakdown, cohort retention."""
import json
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
con = duckdb.connect(str(ROOT / "data" / "processed" / "zippto.duckdb"), read_only=True)

print("=== 1. SIGNUP_DATE BALANCE CHECK ===")
sd = con.execute("""
SELECT
    e.experiment_group,
    STRFTIME(c.signup_date, '%Y-%m') AS ym,
    COUNT(*) AS users
FROM dim_experiment e
JOIN dim_customers c USING (customer_id)
GROUP BY 1, 2
ORDER BY 2, 1
""").df()
ct = sd.pivot(index="ym", columns="experiment_group", values="users").fillna(0)
ct["diff_pct"] = 100 * (ct["free_delivery"] / ct["control"] - 1)
print(ct.to_string())
chi2, p, _, _ = stats.chi2_contingency(ct[["control", "free_delivery"]])
print(f"Monthly signup chi2={chi2:.4f}, p={p:.4f}")

print("\n=== 2. COUNTERFACTUAL: RESTORE ₹25 FEE FOR ALL USERS (ZERO VOLUME LOSS AT STEADY STATE) ===")
cf = con.execute("""
WITH c_var AS (
    SELECT
        city,
        AVG(variable_cm_ex_store) AS ctrl_var_cm
    FROM fct_orders_cm
    WHERE since_launch AND is_night AND experiment_group = 'control'
    GROUP BY city
),
tot AS (
    SELECT
        city,
        COUNT(*) AS all_night_orders,
        COUNT(*)::DOUBLE / 56.0 AS orders_per_night_city
    FROM fct_orders_cm
    WHERE since_launch AND is_night
    GROUP BY city
),
late AS (
    SELECT
        city,
        COUNT(*)::DOUBLE / 14.0 AS wk15_16_orders_per_night_city
    FROM fct_orders_cm
    WHERE since_launch AND is_night AND week_num IN (15, 16)
    GROUP BY city
)
SELECT
    t.city,
    t.all_night_orders,
    ROUND(t.orders_per_night_city / 4.0, 2) AS opsn_8wk_avg,
    ROUND(l.wk15_16_orders_per_night_city / 4.0, 2) AS opsn_wk15_16,
    ROUND(cv.ctrl_var_cm, 2) AS ctrl_var_cm_25fee,
    ROUND(2300.0 / cv.ctrl_var_cm, 2) AS be_opsn_at_25fee,
    ROUND(t.all_night_orders * cv.ctrl_var_cm - 4 * 56 * 2300.0, 2) AS cf_8wk_cm_4stores,
    ROUND(l.wk15_16_orders_per_night_city * 56 * cv.ctrl_var_cm - 4 * 56 * 2300.0, 2) AS cf_8wk_cm_wk15_16_rate_4stores,
    ROUND(l.wk15_16_orders_per_night_city * 56 * cv.ctrl_var_cm - 2 * 56 * 2300.0, 2) AS cf_8wk_cm_if_2stores_same_demand,
    ROUND((l.wk15_16_orders_per_night_city * 0.85) * 56 * cv.ctrl_var_cm - 2 * 56 * 2300.0, 2) AS cf_8wk_cm_2stores_15pct_loss
FROM tot t
JOIN c_var cv USING (city)
JOIN late l USING (city)
ORDER BY cf_8wk_cm_wk15_16_rate_4stores DESC
""").df()
print(cf.to_string(index=False))

print("\n=== 3. NIGHT15 PROMO USAGE CHECK ===")
print(con.execute("""
SELECT
    experiment_group,
    COUNT(*) AS orders,
    SUM(CASE WHEN promo_code = 'NIGHT15' THEN 1 ELSE 0 END) AS night15_orders,
    ROUND(100.0 * AVG(CASE WHEN promo_code = 'NIGHT15' THEN 1.0 ELSE 0.0 END), 2) AS night15_pct,
    ROUND(AVG(discount), 2) AS avg_discount
FROM fct_orders_cm
WHERE since_launch AND is_night
GROUP BY 1
""").df().to_string(index=False))

print("\n=== 4. HOUR-BY-HOUR NIGHT CHECK (00-03 IST) ===")
print(con.execute("""
SELECT
    hour_ist,
    COUNT(*) AS orders,
    ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_night,
    ROUND(AVG(gmv), 2) AS aov,
    ROUND(AVG(variable_cm_ex_store), 2) AS var_cm_ex_store,
    ROUND(AVG(CASE WHEN experiment_group = 'control' THEN variable_cm_ex_store END), 2) AS var_cm_ctrl,
    ROUND(SUM(variable_cm_ex_store), 2) AS total_var_cm
FROM fct_orders_cm
WHERE since_launch AND is_night
GROUP BY 1
ORDER BY 1
""").df().to_string(index=False))

print("\n=== 5. SENSITIVITY: WHAT IF WE CONTROL FOR SIGNUP_DATE IN EXPERIMENT REGRESSION? ===")
import statsmodels.formula.api as smf
udf = con.execute("""
SELECT
    e.customer_id,
    (e.experiment_group = 'free_delivery')::INTEGER AS treat,
    c.city,
    DATEDIFF('day', DATE '2025-01-01', c.signup_date) AS signup_days,
    COALESCE(pre.n, 0) AS pre_orders,
    COALESCE(pn.n, 0) AS night_orders,
    COALESCE(pn.cm, 0.0) AS night_var_cm
FROM dim_experiment e
JOIN dim_customers c USING (customer_id)
LEFT JOIN (SELECT customer_id, COUNT(*) AS n FROM fct_orders_cm WHERE NOT since_launch GROUP BY 1) pre USING (customer_id)
LEFT JOIN (SELECT customer_id, COUNT(*) AS n, SUM(variable_cm_ex_store) AS cm FROM fct_orders_cm WHERE since_launch AND is_night GROUP BY 1) pn USING (customer_id)
""").df()
m1 = smf.ols("night_orders ~ treat", data=udf).fit(cov_type="HC3")
m2 = smf.ols("night_orders ~ treat + C(city) + signup_days + pre_orders", data=udf).fit(cov_type="HC3")
print(f"Unadjusted OLS: treat={m1.params['treat']:.5f} (se={m1.bse['treat']:.5f}, p={m1.pvalues['treat']:.2e})")
print(f"Adjusted OLS:   treat={m2.params['treat']:.5f} (se={m2.bse['treat']:.5f}, p={m2.pvalues['treat']:.2e})")
print(f"CUPED/Covariate check: signup_days coef={m2.params['signup_days']:.6f} (p={m2.pvalues['signup_days']:.4f}), pre_orders coef={m2.params['pre_orders']:.5f} (p={m2.pvalues['pre_orders']:.4f})")

print("\n=== 6. NIGHT REPEAT DISTRIBUTION & RETENTION BY EXPERIMENT GROUP ===")
print(con.execute("""
WITH cn AS (
    SELECT e.customer_id, e.experiment_group, COUNT(o.order_id) AS n
    FROM dim_experiment e
    LEFT JOIN fct_orders_cm o ON e.customer_id = o.customer_id AND o.since_launch AND o.is_night
    GROUP BY 1, 2
)
SELECT
    experiment_group,
    SUM(CASE WHEN n = 0 THEN 1 ELSE 0 END) AS ord_0,
    SUM(CASE WHEN n = 1 THEN 1 ELSE 0 END) AS ord_1,
    SUM(CASE WHEN n BETWEEN 2 AND 3 THEN 1 ELSE 0 END) AS ord_2_3,
    SUM(CASE WHEN n >= 4 THEN 1 ELSE 0 END) AS ord_4plus,
    ROUND(100.0 * SUM(CASE WHEN n >= 2 THEN 1 ELSE 0 END) / NULLIF(SUM(CASE WHEN n >= 1 THEN 1 ELSE 0 END), 0), 2) AS repeat_rate_among_buyers_pct
FROM cn
GROUP BY 1
""").df().to_string(index=False))

print("\n=== 7. DAY-OF-WEEK PATTERN FOR NIGHT ORDERS ===")
print(con.execute("""
SELECT
    EXTRACT(DOW FROM order_date_ist)::INTEGER AS dow,
    strftime(order_date_ist, '%a') AS day_name,
    COUNT(*) AS orders,
    ROUND(COUNT(*)::DOUBLE / 8.0, 1) AS avg_per_night,
    ROUND(AVG(contribution_margin), 2) AS cm_per_order
FROM fct_orders_cm
WHERE since_launch AND is_night
GROUP BY 1, 2
ORDER BY 1
""").df().to_string(index=False))

# Check store-night profitability under actual vs counterfactual
print("\n=== 8. ACTUAL STORE-NIGHT PROFITABILITY SUMMARY BY CITY ===")
print(con.execute("""
SELECT
    city,
    COUNT(*) AS store_nights,
    SUM(CASE WHEN store_night_cm > 0 THEN 1 ELSE 0 END) AS profitable_nights,
    ROUND(100.0 * AVG(CASE WHEN store_night_cm > 0 THEN 1.0 ELSE 0.0 END), 1) AS profitable_pct,
    ROUND(MIN(night_orders), 0) AS min_ord,
    ROUND(MEDIAN(night_orders), 0) AS med_ord,
    ROUND(MAX(night_orders), 0) AS max_ord
FROM fct_store_nights
GROUP BY 1
ORDER BY 1
""").df().to_string(index=False))

# Save extra diagnostics into analysis_summary.json
s_path = ROOT / "results" / "analysis_summary.json"
summary = json.loads(s_path.read_text(encoding="utf-8"))
summary["extra_diagnostics"] = {
    "signup_chi2": round(float(chi2), 4),
    "signup_chi2_p": round(float(p), 4),
    "ols_unadjusted": {"coef": round(float(m1.params["treat"]), 5), "se": round(float(m1.bse["treat"]), 5), "p": float(m1.pvalues["treat"])},
    "ols_adjusted": {"coef": round(float(m2.params["treat"]), 5), "se": round(float(m2.bse["treat"]), 5), "p": float(m2.pvalues["treat"]),
                     "signup_days_p": float(m2.pvalues["signup_days"]), "pre_orders_p": float(m2.pvalues["pre_orders"])},
    "counterfactual_25fee_by_city": json.loads(cf.to_json(orient="records")),
}
# Fix used_night15 in order_level table
n15 = con.execute("""
SELECT
    experiment_group,
    AVG(CASE WHEN promo_code = 'NIGHT15' THEN 1.0 ELSE 0.0 END) AS m,
    COUNT(*) AS n
FROM fct_orders_cm WHERE since_launch AND is_night GROUP BY 1 ORDER BY 1
""").df()
summary["extra_diagnostics"]["night15_by_group"] = json.loads(n15.to_json(orient="records"))
s_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

con.close()
