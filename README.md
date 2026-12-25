# 🦉 Zippto Night Owl — Midnight Delivery Analytics

> **Should Zippto keep midnight-to-4 AM delivery and free night delivery?**  
> **Verdict:** **End free delivery immediately** (Week 16 lift collapsed to **−0.03%**, waiver drives **82%** of losses), **keep nights open in Bengaluru & Mumbai** (both profitable at the ₹25 fee), and **consolidate 4→2 dark stores in Gurugram & Hyderabad**. Projected swing: **−₹6.32 L → +₹1.23 L to +₹2.16 L / 8 weeks** (~₹49–55 L annualized).

---

## Headline Results (12 Business Questions)

| Q | Metric | Answer |
|---|---|---|
| Q1 | Delivered orders after cleaning (all 16 wks) | **316,981** |
| Q2 | Net GMV by city since launch (ranked) | #1 **Bengaluru** ₹3,21,23,771.74 · #2 **Mumbai** ₹2,91,64,027.49 · #3 **Gurugram** ₹1,70,17,372.66 · #4 **Hyderabad** ₹1,68,15,852.52 |
| Q3 | Share of orders since launch that are night | **16.89%** (29,343 / 173,726) |
| Q4 | AOV (GMV) since launch | Night **₹475.08** · Day **₹575.30** |
| Q5 | On-time % since launch | Night **80.31%** · Day **66.58%** |
| Q6 | Contribution margin / order since launch | Night **−₹21.52** · Day **+₹97.17** |
| Q7 | Most negative city (CM / night order) | **Hyderabad (−₹52.14 / order)** |
| Q8 | Night repeat rate (2+ night orders) | **85.72%** (7,687 / 8,968 night buyers) |
| Q9 | Refund rate (refunded GMV % of GMV) | Night **2.72%** · Day **1.81%** |
| Q10 | Duplicate order rows removed | **3,702** (all statuses; 3,685 excl. test; 3,477 delivered) |
| Q11 | Raw rows stamped in UTC | **102,224** (30.04% — all `legacy_pos` rows) |
| Q12 | Free-delivery experiment lift | **0.7467 vs 0.6501** night orders/user (**+14.85%** pooled; **−0.03%** in Wk 16!) |

---

## Repository Structure

```
zippto-night-owl/
├── sql/
│   ├── 01_clean_pipeline.sql       # Canonical DuckDB cleaning + store-night spine
│   ├── 02_data_quality_audit.sql   # M1 audit queries
│   ├── 03_twelve_questions.sql     # M3 all 12 business questions
│   └── 04_unit_economics.sql       # M2 hour-band, city, break-even & experiment CM
├── scripts/
│   ├── 01_profile_raw.py           # Initial raw profiling
│   ├── 02_deep_audit.py            # Deep UTC/refund/duplicate audit
│   ├── 03_build_pipeline.py        # Builds zippto.duckdb + exports parquet
│   ├── 04_run_analysis.py          # Computes M1–M4 + Bonus -> analysis_summary.json
│   ├── 04b_extra_checks.py         # Covariate balance, OLS & counterfactual P&L
│   ├── 05_generate_charts.py       # 7 high-DPI report charts
│   └── 06_build_report_pdf.py      # Builds report/Zippto_Night_Owl_Report.pdf
├── notebooks/
│   └── zippto_night_owl_analysis.ipynb
├── dashboard/
│   ├── app.py                      # Interactive Streamlit + DuckDB app (M5 + Bonus Chat)
│   └── requirements.txt
├── report/
│   ├── CFO_MEMO.md                 # Standalone 1-page CFO memo (M6)
│   ├── REPORT.md                   # Full report (M1–M7 + Bonus)
│   ├── Zippto_Night_Owl_Report.pdf # Print-ready PDF (Page 1 = CFO Memo)
│   └── charts/                     # High-DPI PNG figures
├── data/processed/*.parquet        # Compressed cleaned datasets for instant dashboard boot
└── results/
    ├── analysis_summary.json       # Single source of truth for every number
    ├── twelve_questions_answers.csv
    └── night_demand_forecast.csv
```

---

## Key Charts

### Weekly Novelty Collapse (Experiment Readout)
![Experiment Novelty Effect](report/charts/03_experiment_novelty_effect.png)

### Unit Economics & Path to Profitable Nights
![CM Bridge](report/charts/01_cm_bridge_night_vs_day.png)
![City Break-Even](report/charts/02_city_breakeven_counterfactual.png)

---

## Quick Start

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. (Optional) Rebuild DuckDB pipeline from raw data in data/raw/
python scripts/03_build_pipeline.py
python scripts/04_run_analysis.py
python scripts/04b_extra_checks.py

# 3. Launch the interactive dashboard (uses pre-exported data/processed/*.parquet)
streamlit run dashboard/app.py
```

## Bonus Features Included
- **Day-order halo / cannibalization analysis** (causal RCT + observational DiD)
- **4-week night demand forecast** (Weeks 17–20; 14-day backtest **MAPE = 3.34%**)
- **Interactive "Ask the Data" chat** (Tab 5 in Streamlit — live DuckDB NL-to-SQL with zero API key)
- **Live Fee & Dark-Store Consolidation Simulator** (Tab 2 in Streamlit)
