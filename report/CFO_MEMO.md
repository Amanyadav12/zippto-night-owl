# CFO MEMORANDUM — Zippto Night Owl (Midnight–4 AM Delivery)

**To:** Chief Financial Officer, Zippto  
**From:** Data Analytics Team  
**Date:** 25 December 2026  
**Subject:** Decision Recommendation — Night Delivery (00:00–04:00 IST) & Free-Delivery Experiment  

---

## DECISION

**Do NOT shut down night delivery outright — and do NOT keep it free.** Execute a **three-part reset** starting next week:

1. **End the ₹0 free-delivery waiver immediately** and restore the **₹25 night delivery fee** for all customers.
2. **Keep all 4 night-enabled stores open in Bengaluru and Mumbai** — both clear break-even once the ₹25 fee is restored.
3. **Consolidate Gurugram and Hyderabad from 4 to 2 night-enabled dark stores** (or run a 4-week pilot on 2 stores before deciding whether to pause).

**Expected P&L impact:** Shifts night delivery from **−₹6.32 L / 8 weeks** (−₹41.1 L annualized) to **+₹1.23 L to +₹2.16 L / 8 weeks** (+₹8.0 L to +₹14.0 L annualized) — an **~₹7.5–8.5 L swing every 8 weeks** (≈ ₹49–55 L/year).

---

## THREE PIECES OF EVIDENCE

### 1. Night demand is real — the loss comes from free delivery and under-utilized stores
- Over Weeks 9–16, nights generated **29,343 delivered orders** (**16.89%** of all volume) and **₹1.36 Cr** net GMV with **₹48.71/order positive variable CM** (before fixed store cost).
- **Fixed store cost (₹2,300/store-night = ₹20.61 L total)** creates a stark city split against the **₹25-fee break-even of 37.1 orders/store-night**:
  - **Bengaluru (45.0 orders/store-night)** and **Mumbai (40.1)** are **above break-even** at ₹25 fee (projected 8-week CM at Wk 15–16 run-rate: **+₹77.6k** and **+₹34.5k**).
  - **Gurugram (23.4)** and **Hyderabad (22.6)** are **~38% below break-even**, driving **84%** of total night losses (**−₹5.29 L** combined).
- **82% of the total night loss (−₹5.19 L of −₹6.32 L)** occurred in the **free-delivery arm** (−₹32.91 CM/order vs −₹8.31 CM/order in control).

### 2. Free delivery’s “+14.85% lift” is a novelty effect that completely vanished by Week 16
- Across all 8 weeks, `free_delivery` produced **0.7467 vs 0.6501** night orders per assigned user (**+14.85%**, p = 1.66 × 10⁻¹⁰).
- **Weekly disaggregation exposes the trap:** lift collapsed monotonically from **+36.6% (Week 9)** → **+12.1% (Week 11)** → **+7.5% (Week 15, NS)** → **−0.03% (Week 16, p = 0.994)** (slope **−4.26 pp/week**, p = 0.0022). Control stayed flat while treatment decayed back down to control.
- Financially, free delivery destroyed **−₹12.48/user** in night variable CM (p = 5.5 × 10⁻⁴⁸) and **−₹7.47/user** across **day + night combined** (p = 0.020).

### 3. Nights build a strong night-only habit, NOT a daytime halo
- **85.72%** of night buyers (7,687 / 8,968) placed 2+ night orders in 8 weeks (and 39.8% placed 4+).
- However, Growth’s daytime-habit claim is **not supported**: free delivery did **not** lift daytime orders (causal RCT diff **+0.033 orders/user**, p = 0.275), and observational DiD of night buyers vs non-buyers is **−0.053** (p = 0.089, NS). Nights are incremental (no material cannibalization), so they must stand on **night-only unit economics**.

---

## KEY RISKS & MITIGATIONS

| Risk | Why It Matters | Mitigation |
|---|---|---|
| **Price-restoration churn** | Even though Wk 16 lift is −0.03%, removing a *visible* ₹0 badge could trigger short-term backlash or ~5–10% dip vs control. | Phase restoration: remove ₹0 fee for new/low-frequency users first; track Wk 17–20 retention vs a 10% holdout group. |
| **SLA drop from store consolidation (4→2)** | Longer rider distances in Gurugram/Hyderabad could hurt the **80.31%** night on-time rate or push volume down >15% (break-even buffer is thin: +₹8.4k / +₹2.3k at −15% vol.). | Pick the 2 highest-density stores per city; relax promise to 18–20 min only if P90 exceeds 15 min; cap rollout at 4 weeks. |
| **Refund rate gap (2.72% vs 1.81% day)** | Night refunds are 50% higher than day refunds (~₹2.84/order extra margin drag). | Audit top-refund SKUs and 00:00–03:00 fulfillment errors before scaling night hours further. |
| **Competitive response** | If rivals keep free midnight delivery, Zippto may lose price-sensitive cohorts in Bengaluru/Mumbai. | Replace blanket ₹0 fees with a **₹499+ minimum-order waiver** or targeted **NIGHT15** cap to protect CM/order. |
| **Experiment window limit (8 wks)** | Post-Week-16 steady state is measured over only 2 weeks; external seasonality (Dec–Jan holidays) is unobserved. | Re-run a 2-week clean holdout test after restoring the ₹25 fee in Bengaluru & Mumbai. |

---

*Supporting analysis: full M1–M7 report, reproducible DuckDB SQL (`sql/`), interactive Streamlit dashboard, and forecast backtest (3.34% 14-day MAPE).*
