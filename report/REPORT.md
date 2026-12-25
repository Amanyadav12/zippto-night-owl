# Zippto Night Owl: Midnight Delivery Analytics Report

**Case Study:** India AI Open, Round 2 — Data Analyst (Build)  
**Author:** Analytics Submission  
**Dataset:** `zippto_night_owl_v1.1` (340,249 raw rows · 16 weeks: 3 Aug – 22 Nov 2026 IST)  
**Reproducibility:** All numbers derive from one canonical DuckDB pipeline (`sql/01_clean_pipeline.sql` → `results/analysis_summary.json`).

---

## Executive Summary

Zippto launched midnight-to-4 AM IST delivery across 4 cities (16 dark stores) on **28 September 2026 (Week 9)** and randomly waived the ₹25 night delivery fee for half of its 42,000 users. Over the first 8 weeks, night orders accounted for **16.89%** of volume (**29,343** delivered orders) and **₹1.36 Cr** net GMV — yet lost **₹6.32 L** in contribution margin (**−₹21.52/order** vs **+₹97.17/order** during the day).

**The CFO and Growth are both half-right:**
- **CFO is right about the cash burn:** Free delivery drove **82% of the total loss** (**−₹5.19 L**), and its headline **+14.85%** order lift was a **novelty effect that collapsed to −0.03% by Week 16** (`p = 0.994`).
- **Growth is right that nights build a repeat habit:** **85.72%** of night buyers ordered 2+ times in 8 weeks (with no significant daytime cannibalization) — though nights do **not** create a statistically significant daytime halo (`p = 0.275`).
- **The winning play is surgical:** **End free delivery immediately**, **keep nights open in Bengaluru & Mumbai** (both profitable above 37.1 orders/store-night at ₹25 fee), and **consolidate 4→2 night stores in Gurugram & Hyderabad**.

---

## M1. Data Quality Audit & Cleaning Decisions

Every raw file was profiled before modeling. Five planted/real-world issues were identified and fixed deterministically in `sql/01_clean_pipeline.sql`.

![Cleaning Pipeline Waterfall and UTC Misclassification Impact](charts/07_data_quality_waterfall_tz.png)

### Issue Summary (Before → After)

| # | Issue | Rows Affected | Fix Applied | Count Impact |
|---|---|---:|---|---|
| **1** | **Mixed UTC & IST timestamps** (`source_system = 'legacy_pos'` stamped ISO-8601 `Z`, `app` stamped naive IST) | **102,224** raw rows (30.04%) | Convert `legacy_pos` via `TIMESTAMPTZ AT TIME ZONE 'Asia/Kolkata'` (+05:30). Verified 100% against `promised_minutes=15`, `NIGHT15` promo, and `night_enabled=True`. | Without conversion (on clean delivered orders): **8,769** night orders misread as day; **6,715** day orders misread as night (incl. **3,413** pre-launch!). |
| **2** | **Duplicate `order_id` rows** (1,133 exact full-row dups + 2,569 *dirty* dups differing in `city` spelling and/or UTC vs IST source!) | **3,702** extra rows removed | `ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY app first)`. Max canonical IST timestamp diff within any duplicate group = **0.0 sec**. | `340,249 → 336,547` (3,477 delivered, 102 cancelled, 123 refunded). Naive `DISTINCT *` would miss 2,569 duplicates! |
| **3** | **Dirty city spellings** (9 variants: `Bombay`, `mumbai`, `bengaluru `, `Bangalore`, `BLR`, `Gurgaon`, `gurugram`, `hyderabad `, `Hyd`) | **102,359** raw rows (30.08%) | `CASE lower(trim(city))` mapping to 4 canonical names. Cross-checked against `stores.csv`, `riders.csv`, `customers.csv`: **0 mismatches**. | 13 raw strings → 4 canonical cities (`UNKNOWN = 0`). |
| **4** | **QA test orders** (`is_test = TRUE`, `customer_id = 'C_TEST_QA'`, `gmv = 1.0`, `T`-prefixed `order_id`) | **917** raw rows (**900** unique after dedup) | Exclude `WHERE NOT is_test`. Removing test orders also eliminated **100%** of `discount > gmv` anomalies (`163 → 0`) and **100%** of orphan `customer_id`s (`917 → 0`). | `336,547 → 335,647` clean lifecycle rows. |
| **5** | **Refund rows as separate negative rows** (`status = 'REFUNDED'`, `order_id \|\| '-R'`, stamped **+6.0 hrs** after parent order) | **10,005** unique refunds (123 dups removed) | Strip `-R` and `LEFT JOIN` back to parent delivered order (`100%` match, 0 orphans). **Crucial:** **4,303** refunds cross day↔night and **33** cross the launch boundary (`2026-09-28`) — including all `2026-11-23` timestamps! | Refunds attributed to parent order's city, hour band, and date. |

### Row Waterfall

| Stage | Row Count | Notes |
|---|---:|---|
| Raw `orders.csv` | **340,249** | Aug 3 – Nov 23, 2026 IST |
| After deduplicating `order_id` | **336,547** | −3,702 duplicate rows (incl. 17 duplicate test rows) |
| After removing QA test orders | **335,647** | −900 unique test orders |
| Less `CANCELLED` rows | **−8,661** | Excluded from delivered metrics |
| Less `REFUNDED` rows (joined to parent) | **−10,005** | Joined via `order_id` (`-R` stripped) |
| **Clean `DELIVERED` orders (all 16 weeks)** | **316,981** | **Answer Q1** (143,255 pre-launch + 173,726 since launch) |
| Since launch — Day (04:00–24:00 IST) | **144,383** | 83.11% of post-launch orders |
| Since launch — Night (00:00–04:00 IST) | **29,343** | 16.89% of post-launch orders (**Answer Q3**) |

**Additional integrity checks passed:** `0` unknown cities · `0` `discount > gmv` rows · `0` night orders from non-night stores · `0` zero-order store-nights (896/896 active, min 10 orders/store-night) · Fixed store cost conservation = `₹2,060,800.00` allocated vs `₹2,060,800.00` spine (`diff = ₹0.0000`).

> **Note on ordering of Q10:** Deduplicating before removing test orders removes **3,702** duplicate rows across all statuses (3,477 delivered + 102 cancelled + 123 refunded). Removing test orders first yields **3,685** duplicates (since 17 test orders were duplicated). Both paths yield the exact same **316,981** clean delivered orders.

---

## M2. Unit Economics: Are Night Orders Margin-Positive?

**Short answer: No overall (−₹21.52/order), and NO in any city on the blended 50% free-delivery mix — but YES in Bengaluru and Mumbai once the ₹25 delivery fee is restored.**

![Unit Economics Bridge — Night vs Day](charts/01_cm_bridge_night_vs_day.png)

### Contribution Margin Build-Up (Since Launch, Weeks 9–16)

Formula per `cost_sheet.json`:  
`Net Revenue = 0.22 × (GMV − discount) + delivery_fee`  
`CM / Order = Net Revenue − rider_cost − ₹7 packaging − allocated night store cost`

| Component (INR / Order) | Night (n = 29,343) | Day (n = 144,383) | Gap (Night − Day) |
|---|---:|---:|---:|
| Average Order Value (GMV) | ₹475.08 | ₹575.30 | −₹100.22 |
| Less: Avg Discount | −₹10.84 | −₹11.73 | +₹0.89 |
| Gross Margin on Goods (22%) | ₹102.13 | ₹123.99 | −₹21.86 |
| Plus: Avg Delivery Fee | +₹11.58 | +₹15.00 | −₹3.42 |
| **Net Revenue / Order** | **₹113.71** | **₹138.99** | **−₹25.28** |
| Less: Rider Cost (₹58 night / ₹34–42 day) | −₹58.00 | −₹34.81 | −₹23.19 |
| Less: Packaging Cost | −₹7.00 | −₹7.00 | ₹0.00 |
| **Variable CM (ex-store)** | **+₹48.71** | **+₹97.17** | **−₹48.46** |
| Less: Night Store Cost (₹2,300/store-night) | −₹70.23 | ₹0.00 | −₹70.23 |
| **Contribution Margin / Order** | **−₹21.52** | **+₹97.17** | **−₹118.69** |
| *Sensitivity: Refund-margin adjusted (`22%×(GMV−ref−disc)`)* | *−₹24.36* | *+₹94.88* | *−₹119.24* |
| **Total 8-Week Contribution Margin** | **−₹6,31,513** | **+₹1,40,30,314** | — |

### Contribution Margin by Hour Band (Since Launch)

![Contribution Margin by Hour Band](charts/04_cm_by_hour_band.png)

| Hour Band (IST) | Orders | AOV (₹) | Rider Cost (₹) | Store Cost (₹) | Var CM ex-Store (₹) | CM / Order (₹) | Total CM (₹) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **00–04 (Night)** | 29,343 | ₹475.08 | ₹58.00 | ₹70.23 | +₹48.71 | **−₹21.52** | −₹6,31,513 |
| 06–12 (Morning) | 30,545 | ₹573.51 | ₹34.00 | ₹0.00 | +₹97.61 | +₹97.61 | +₹29,81,613 |
| 12–17 (Afternoon) | 39,435 | ₹579.37 | ₹34.00 | ₹0.00 | +₹98.88 | +₹98.88 | +₹38,99,385 |
| 17–22 (Evening Peak) | 59,747 | ₹573.48 | ₹34.00 | ₹0.00 | +₹97.58 | +₹97.58 | +₹58,29,943 |
| 22–24 (Late Evening) | 14,656 | ₹575.48 | ₹42.00 | ₹0.00 | +₹90.02 | +₹90.02 | +₹13,19,373 |

### Night Economics by City & Store-Night Break-Even

![Store-Night Utilization vs Break-Even and Counterfactual CM](charts/02_city_breakeven_counterfactual.png)

**Break-even formula:** `Orders / Store-Night = ₹2,300 ÷ Variable CM per order`  
- At **₹0 free delivery** (var CM = **₹37.26**): break-even = **61.7 orders/store-night** (nearly impossible!).
- At **₹25 control fee** (var CM = **₹61.99**): break-even = **37.1 orders/store-night** — **already exceeded in Bengaluru and Mumbai!**

| City | Night Orders | Orders / Store-Night | Actual CM / Order | Actual 8-Wk CM | Profitable Nights | Counterfactual ₹25 Fee (4 stores, Wk 15–16 rate) | Counterfactual ₹25 Fee (2 stores, −15% vol.) |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Bengaluru** | 10,070 | **45.0** (Wk15–16: 42.8) | −₹1.77 | −₹17,816 | 43.8% (98/224) | **+₹77,633** | — *(keep 4)* |
| **Mumbai** | 8,973 | **40.1** (Wk15–16: 39.6) | −₹9.41 | −₹84,422 | 18.8% (42/224) | **+₹34,512** | — *(keep 4)* |
| **Gurugram** | 5,239 | **23.4** (Wk15–16: 22.9) | −₹50.65 | −₹2,65,380 | 0.0% (0/224) | −₹2,02,234 | **+₹8,421** |
| **Hyderabad** | 5,061 | **22.6** (Wk15–16: 21.6) | **−₹52.14** | −₹2,63,896 | 0.4% (1/224) | −₹2,09,442 | **+₹2,294** |

> **Key Strategic Finding:** Restoring the ₹25 fee flips **Bengaluru and Mumbai profitable immediately** (+₹1.12 L / 8 weeks at steady state), while consolidating Gurugram and Hyderabad from 4 → 2 stores pushes total night CM to **+₹1.23 L / 8 weeks** even under a conservative 15% catchment-loss haircut (+₹2.16 L with zero loss).

---

## M3. The 12 Business Questions — Answer Table & SQL

All queries live in [`sql/03_twelve_questions.sql`](../sql/03_twelve_questions.sql) and execute directly against `data/processed/zippto.duckdb`.

| # | Question | Answer | Exact SQL Query (abbreviated reference) |
|---|---|---|---|
| **Q1** | Delivered orders after cleaning (all 16 weeks) | **316,981** | `SELECT COUNT(*) FROM fct_orders_cm;` |
| **Q2** | Net GMV (GMV − refunds) by city since launch, ranked | **#1 Bengaluru:** ₹3,21,23,771.74<br>**#2 Mumbai:** ₹2,91,64,027.49<br>**#3 Gurugram:** ₹1,70,17,372.66<br>**#4 Hyderabad:** ₹1,68,15,852.52 | `SELECT RANK() OVER (ORDER BY SUM(net_gmv) DESC), city, ROUND(SUM(net_gmv),2) FROM fct_orders_cm WHERE since_launch GROUP BY city;` |
| **Q3** | Share of orders since launch that are night (%) | **16.89%** (29,343 / 173,726) | `SELECT ROUND(100.0*SUM(is_night::INT)/COUNT(*),2) FROM fct_orders_cm WHERE since_launch;` |
| **Q4** | Average order value (GMV) since launch | **Night:** ₹475.08<br>**Day:** ₹575.30 | `SELECT period, ROUND(AVG(gmv),2) FROM fct_orders_cm WHERE since_launch GROUP BY period;` |
| **Q5** | On-time % (delivered ≤ promised min) since launch | **Night:** 80.31% (15-min SLA)<br>**Day:** 66.58% (10-min SLA) | `SELECT period, ROUND(100.0*AVG(is_on_time::INT),2) FROM fct_orders_cm WHERE since_launch GROUP BY period;` |
| **Q6** | Contribution margin per order since launch (incl. zero-order store-nights) | **Night:** **−₹21.52**<br>**Day:** **+₹97.17** | `WITH o AS (...), s AS (SELECT 'Night', SUM(fixed_night_store_cost) FROM fct_store_nights ...) SELECT (net_rev - rider - pack - store)/orders ...;` |
| **Q7** | City with most negative CM per night order | **Hyderabad (−₹52.14 / order)** *(Gurugram is close behind at −₹50.65)* | `SELECT city, (SUM(net_rev)-SUM(rider)-SUM(pack)-SUM(store_cost))/COUNT(*) AS cm FROM ... GROUP BY city ORDER BY cm ASC LIMIT 1;` |
| **Q8** | Night repeat rate (2+ night orders since launch) | **85.72%** (7,687 / 8,968 night buyers) | `WITH c AS (SELECT customer_id, COUNT(*) n FROM fct_orders_cm WHERE since_launch AND is_night GROUP BY 1) SELECT ROUND(100.0*AVG((n>=2)::INT),2) FROM c;` |
| **Q9** | Refund rate (refunded GMV as % of GMV) since launch | **Night:** 2.72%<br>**Day:** 1.81% | `SELECT period, ROUND(100.0*SUM(refund_gmv)/SUM(gmv),2) FROM fct_orders_cm WHERE since_launch GROUP BY period;` |
| **Q10** | Duplicate order rows removed | **3,702** (all statuses; 3,685 excl. test; 3,477 delivered incl. test) | `SELECT (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM stg_orders_dedup);` |
| **Q11** | Raw rows with timestamps in UTC | **102,224** (30.04% — all `legacy_pos` rows ending in `Z`) | `SELECT COUNT(*) FROM stg_orders WHERE source_system = 'legacy_pos';` |
| **Q12** | Experiment: night orders / assigned user & % lift | **free_delivery:** 0.7467 (15,754 / 21,098)<br>**control:** 0.6501 (13,589 / 20,902)<br>**Lift:** **+14.85%** | `SELECT experiment_group, COUNT(o.order_id)::DOUBLE/COUNT(DISTINCT e.customer_id) FROM dim_experiment e LEFT JOIN fct_orders_cm o ON ... GROUP BY 1;` |

---

## M4. Free-Delivery Experiment Readout

### 1. Randomization & Integrity Checks
- **Sample Ratio Mismatch (SRM):** `free_delivery = 21,098` vs `control = 20,902` (50.23% / 49.77%) — χ² = `0.9147`, **p = 0.3389 → PASS**.
- **City balance:** χ² = `2.4062`, **p = 0.4925 → PASS**.
- **Pre-launch order balance (Wk 1–8):** `pre_day_orders` 3.4076 vs 3.4141 (**p = 0.8257 → PASS**); `pre_day_gmv` ₹1,961.78 vs ₹1,972.91 (**p = 0.5337 → PASS**).
- **Flagged covariate (`signup_date`):** mean difference ≈ 2.95 days (`p = 0.0088`), though monthly chi-square is non-significant (`χ² = 21.51, p = 0.0892`). **Sensitivity check:** OLS adjusting for `city + signup_days + pre_orders` moves the treatment estimate from **+0.09658 → +0.09683** (+0.26%, `p = 1.50 × 10⁻¹⁰`), confirming **zero bias**!
- **Fee compliance:** 100.0% exact — all 15,754 `free_delivery` night orders paid ₹0; all 13,589 `control` night orders paid ₹25.

### 2. Primary Intention-to-Treat (ITT) Results (n = 42,000 Assigned Users)

| Metric (per assigned user, 8 wks) | Free Delivery (₹0) | Control (₹25) | Diff [95% CI] | % Lift | p-value (Welch) |
|---|---:|---:|---:|---:|---:|
| Night conversion (≥1 order) | 21.53% | 21.17% | +0.35 pp [−0.43, +1.14] | +1.67% | 0.377 (NS) |
| **Night orders / user** | **0.7467** | **0.6501** | **+0.0966 [+0.0670, +0.1262]** | **+14.85%** | **1.66e-10** |
| Night GMV / user (₹) | ₹355.09 | ₹308.51 | +₹46.57 [+32.03, +61.11] | +15.10% | 3.47e-10 |
| Night net revenue / user (₹) | ₹76.36 | ₹82.56 | **−₹6.20 [−9.67, −2.73]** | **−7.51%** | 4.61e-04 |
| **Night variable CM / user (₹)** | **₹27.82** | **₹40.30** | **−₹12.48 [−14.16, −10.80]** | **−30.96%** | **5.50e-48** |
| Post-launch day orders / user | 3.4539 | 3.4213 | +0.0326 [−0.0260, +0.0912] | +0.95% | 0.275 (NS) |
| **Total post var CM / user (Day+Night)** | **₹364.37** | **₹371.84** | **−₹7.47 [−13.77, −1.16]** | **−2.01%** | **0.020** |

*Order-level checks (caveated by mild buyer-mix selection):* AOV is **identical** (₹475.54 vs ₹474.54, `p = 0.707`), on-time % identical (80.4% vs 80.3%, `p = 0.822`), refund % identical (4.7% vs 4.6%, `p = 0.598`), `NIGHT15` usage identical (18.01% vs 18.25%). **Among night buyers**, repeat rate is higher (88.11% vs 83.26%) because free delivery increased order frequency — *not* new-user trial (`p = 0.377`)!

### 3. The Novelty Effect (Why the Pooled +14.85% Is Misleading!)

![Weekly Novelty Effect — Free Delivery vs Control](charts/03_experiment_novelty_effect.png)

| Week | Free Delivery (ord/user) | Control (ord/user) | Lift % [95% CI] | p-value |
|---:|---:|---:|---:|---:|
| **9 (Launch)** | 0.1084 | 0.0794 | **+36.57%** [+26.6%, +46.5%] | 5.61e-17 |
| 10 | 0.1003 | 0.0789 | **+27.19%** [+17.9%, +36.5%] | 1.31e-10 |
| 11 | 0.0954 | 0.0851 | +12.05% [+3.9%, +20.3%] | 0.0023 |
| 12 | 0.0904 | 0.0790 | +14.42% [+5.9%, +22.9%] | 0.0004 |
| 13 | 0.0883 | 0.0801 | +10.19% [+1.9%, +18.5%] | 0.0112 |
| 14 | 0.0917 | 0.0815 | +12.51% [+4.2%, +20.8%] | 0.0017 |
| 15 | 0.0880 | 0.0819 | +7.47% [−0.7%, +15.6%] | **0.0620 (NS)** |
| **16** | **0.0842** | **0.0843** | **−0.03%** [−7.5%, +7.4%] | **0.9940 (NS)** |

- **Linear decay slope:** **−4.26 percentage points per week** (`p = 0.0022`).
- **Control arm is stationary** (`+0.00047/wk`, `p = 0.227`), proving the collapse comes from **treatment decay** (`−0.00291/wk`, `p = 0.0017`), not seasonality!
- **Early (Wk 9–10) vs Late (Wk 15–16):** **+31.90%** → **+3.67%**!

![Experiment City Heterogeneity and Day-Order Halo Check](charts/05_city_heterogeneity_and_halo.png)

---

## M5. Interactive Dashboard

Built with **Streamlit + DuckDB + Plotly**, running directly over ZSTD-compressed parquet exports (`data/processed/orders_cm.parquet`, ~14.7 MB) with zero login required:
- **KPI Strip:** Delivered Orders, Net GMV, AOV, CM/Order, Repeat Rate (2+), On-Time %.
- **Global Filters:** Time Window, City, Hour Band (IST), Experiment Group, Week Range (1–16).
- **5 Tabs:** Overview · Unit Economics + **Store-Night Drill-Down** + **Live Fee/Store What-If Simulator** · Experiment & Novelty · Habit & 4-Week Forecast · **Bonus "Ask the Data" NL-to-SQL Chat**.

---

## M7. AI Judgment: Where AI Helped, Verification & One Concrete Mistake

- **Where AI helped:** Accelerated DuckDB SQL scaffolding (`01_clean_pipeline.sql`), vectorized Welch/delta-method CI computations, matplotlib/Plotly chart layout, and Streamlit dashboard boilerplate — letting us focus time on economic logic and anomaly diagnosis.
- **How we verified every number:**
  1. Built an **independent conservation check** asserting `SUM(allocated_store_cost) == SUM(fixed_night_store_cost) == ₹2,060,800.00` (`diff = ₹0.0000`).
  2. Cross-validated UTC→IST conversion against **three independent operational signals** (`promised_minutes = 15`, `NIGHT15` promo code, and `night_enabled = TRUE` — 100.0% match on all 29,343 night orders).
  3. Cross-checked key metrics across **two engines** (pandas audit scripts vs DuckDB SQL pipeline) and persisted a single `results/analysis_summary.json` consumed by charts, dashboard, and report.
  4. Verified experiment covariate sensitivity via HC3-robust adjusted OLS (`+0.09658` vs `+0.09683`).
- **Two concrete places where initial/naive AI logic was wrong (and how we caught them):**
  1. **Real bug caught in analysis code:** In `04_run_analysis.py`, computing `used_night15` with `(promo_code = 'NIGHT15')::INTEGER` in DuckDB returned `NULL` (propagating to `NaN` in Welch's t-test) whenever `promo_code` was blank/NULL. Auditing the stdout caught `nan` immediately; fixing it with `COALESCE(..., FALSE)` revealed exact parity (`18.01%` vs `18.25%`).
  2. **Analytical trap caught before reporting:** A naive first-pass experiment script checks only the **8-week pooled lift (+14.85%, p = 1.66×10⁻¹⁰)** and declares free delivery a statistically significant growth win — missing that weekly lift collapsed to **−0.03% in Week 16**! Similarly, naive `DISTINCT *` deduplication drops only **1,133** exact duplicates and silently misses **2,569** dirty duplicates differing by city spelling or UTC source.

---

## Bonus Analyses (+30)

### B1. Do Night Users Order More During the Day Too? (Habit / Halo vs Cannibalization)
- **Causal RCT test** (strongest evidence): Free delivery lifted night orders +14.85%, yet `post_day_orders` moved by just **+0.0326** (`[−0.026, +0.091]`, `p = 0.275`, NS) and `day_delta` DiD moved **+0.0392** (`p = 0.125`, NS).
- **Observational DiD** (`night buyers` vs `non-night buyers`, pre Wk 1–8 vs post Wk 9–16): **−0.0530** (`p = 0.089`, NS).
- **Verdict:** Growth is right that nights are **not** cannibalizing daytime demand (total daytime volume actually rose +0.79% pre→post: 143,255 → 144,383), **and** repeat night engagement is remarkably sticky (**85.72%**). However, **there is no statistically significant daytime halo.**

### B2. 4-Week Night Demand Forecast (Weeks 17–20: Nov 23 – Dec 20, 2026)

![4-Week Night Demand Forecast](charts/06_night_demand_forecast.png)

Backtested on a **14-day holdout** (train Weeks 9–14 = 42 days, test Weeks 15–16 = 14 days):

| Model | Holdout MAE | Holdout RMSE | Holdout MAPE |
|---|---:|---:|---:|
| **Log-Decay Trend + Day-of-Week OLS** *(selected)* | **16.69** | **20.32** | **3.34%** |
| Seasonal Naive (last 4 wks DoW mean) | 18.29 | 23.96 | 3.70% |
| Linear Trend + Day-of-Week OLS | 23.60 | 26.70 | 4.61% |
| Steady-State (DoW mean only) | 23.40 | 29.34 | 4.76% |

| Week (2026) | Forecast Orders | 80% PI | 95% PI | Est. GMV (₹) | Est. CM at current 50% fee mix (₹) |
|---|---:|---:|---:|---:|---:|
| Wk 17 (Nov 23–29) | **3,517** | [3,441, 3,592] | [3,401, 3,632] | ₹16.71 L | −₹86,292 |
| Wk 18 (Nov 30–Dec 6) | **3,501** | [3,425, 3,576] | [3,385, 3,616] | ₹16.63 L | −₹87,091 |
| Wk 19 (Dec 7–13) | **3,486** | [3,410, 3,561] | [3,370, 3,601] | ₹16.56 L | −₹87,807 |
| Wk 20 (Dec 14–20) | **3,472** | [3,397, 3,548] | [3,357, 3,588] | ₹16.50 L | −₹88,464 |
| **4-Week Total** | **13,976** | — | — | **₹66.40 L** | **−₹3,49,654** *(flips positive w/ our reset!)* |

### B3. "Ask the Data" Chat
Included as **Tab 5** in the live Streamlit dashboard (`dashboard/app.py`): accepts natural-language business questions, executes live DuckDB SQL against the 316,981-row cleaned parquet table, and returns an executive answer, the exact SQL query, and the result table — zero external API key required.
