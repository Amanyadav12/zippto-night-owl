"""Render polished print-ready PDF report (report/Zippto_Night_Owl_Report.pdf) via headless Edge."""
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT_DIR = ROOT / "report"
CHARTS = REPORT_DIR / "charts"
s = json.loads((ROOT / "results" / "analysis_summary.json").read_text(encoding="utf-8"))

def uri(filename: str) -> str:
    return (CHARTS / filename).resolve().as_uri()

# Build dynamic HTML table rows straight from results/analysis_summary.json (zero manual drift!)
hb_rows = "".join(
    f"<tr><td><b>{r['hour_band']}</b></td><td>{r['orders']:,}</td><td>₹{r['aov_gmv']:,.2f}</td>"
    f"<td>₹{r['rider_cost']:.2f}</td><td>₹{r['night_store_cost']:.2f}</td>"
    f"<td>₹{r['var_cm_ex_store']:+.2f}</td>"
    f"<td class='{'neg' if r['cm_per_order']<0 else 'pos'}'><b>₹{r['cm_per_order']:+.2f}</b></td>"
    f"<td>₹{r['total_cm']:,.0f}</td></tr>"
    for r in s["m2_unit_economics"]["by_hour_band"]
)

cf_map = {r["city"]: r for r in s["extra_diagnostics"]["counterfactual_25fee_by_city"]}
city_rows = "".join(
    f"<tr><td><b>{r['city']}</b></td><td>{r['night_orders']:,}</td>"
    f"<td>{r['orders_per_store_night']:.1f} ({cf_map[r['city']]['opsn_wk15_16']:.1f})</td>"
    f"<td class='neg'>₹{r['cm_per_night_order']:.2f}</td>"
    f"<td>₹{r['total_night_cm']:,.0f}</td>"
    f"<td class='{'pos' if cf_map[r['city']]['cf_8wk_cm_wk15_16_rate_4stores']>0 else 'neg'}'><b>₹{cf_map[r['city']]['cf_8wk_cm_wk15_16_rate_4stores']:+,.0f}</b></td>"
    f"<td class='pos'>₹{cf_map[r['city']]['cf_8wk_cm_2stores_15pct_loss']:+,.0f}</td></tr>"
    for r in sorted(s["m3_twelve_questions"]["q7"], key=lambda x: -x["orders_per_store_night"])
)

wk_rows = "".join(
    f"<tr><td>Wk {r['week_num']}{' (Launch)' if r['week_num']==9 else ''}</td>"
    f"<td>{r['mean_treat']:.4f}</td><td>{r['mean_ctrl']:.4f}</td>"
    f"<td class='{'pos' if r['lift_ci_low_pct']>0 else 'muted'}'><b>{r['lift_pct']:+.2f}%</b> [{r['lift_ci_low_pct']:+.1f}%, {r['lift_ci_high_pct']:+.1f}%]</td>"
    f"<td>{r['p_value']:.2e}</td></tr>" if r['p_value'] < 0.001 else
    f"<tr><td>Wk {r['week_num']}</td><td>{r['mean_treat']:.4f}</td><td>{r['mean_ctrl']:.4f}</td>"
    f"<td class='{'pos' if r['lift_ci_low_pct']>0 else 'muted'}'><b>{r['lift_pct']:+.2f}%</b> [{r['lift_ci_low_pct']:+.1f}%, {r['lift_ci_high_pct']:+.1f}%]</td>"
    f"<td>{r['p_value']:.4f}{' (NS)' if r['p_value']>=0.05 else ''}</td></tr>"
    for r in s["m4_experiment"]["weekly_novelty"]
)

itt_labels = {
    "converted_night": "Night conversion (≥1 ord)",
    "night_orders": "Night orders / user",
    "night_gmv": "Night GMV / user (₹)",
    "night_net_rev": "Night net rev / user (₹)",
    "night_var_cm": "Night var CM / user (₹)",
    "post_day_orders": "Post-launch day orders / user",
    "total_post_var_cm": "Total post var CM (Day+Night, ₹)",
}
itt_rows = "".join(
    f"<tr><td><b>{itt_labels[r['metric']]}</b></td>"
    f"<td>{r['mean_treat']:.4f}</td><td>{r['mean_ctrl']:.4f}</td>"
    f"<td>{r['diff']:+.4f} [{r['ci_low']:+.4f}, {r['ci_high']:+.4f}]</td>"
    f"<td class='{'neg' if r['diff']<0 and r['p_value']<0.05 else ('pos' if r['diff']>0 and r['p_value']<0.05 else 'muted')}'><b>{r['lift_pct']:+.2f}%</b></td>"
    f"<td>{r['p_value']:.2e}</td></tr>" if r['p_value'] < 0.001 else
    f"<tr><td><b>{itt_labels[r['metric']]}</b></td>"
    f"<td>{r['mean_treat']:.4f}</td><td>{r['mean_ctrl']:.4f}</td>"
    f"<td>{r['diff']:+.4f} [{r['ci_low']:+.4f}, {r['ci_high']:+.4f}]</td>"
    f"<td class='{'neg' if r['diff']<0 and r['p_value']<0.05 else ('pos' if r['diff']>0 and r['p_value']<0.05 else 'muted')}'><b>{r['lift_pct']:+.2f}%</b></td>"
    f"<td>{r['p_value']:.4f}{' (NS)' if r['p_value']>=0.05 else ''}</td></tr>"
    for r in s["m4_experiment"]["itt_outcomes"] if r["metric"] in itt_labels
)

fc_rows = "".join(
    f"<tr><td><b>Wk {r['week_num']}</b></td><td>{r['forecast_orders']:,.0f}</td>"
    f"<td>[{r['ci80_low']:,.0f}, {r['ci80_high']:,.0f}]</td>"
    f"<td>[{r['ci95_low']:,.0f}, {r['ci95_high']:,.0f}]</td>"
    f"<td>₹{r['est_gmv']/1e5:.2f} L</td><td class='neg'>₹{r['est_cm']:,.0f}</td></tr>"
    for r in s["bonus_forecast"]["weekly_forecast"]
)

bt_rows = "".join(
    f"<tr><td>{'<b>'+r['model']+' (selected)</b>' if r['model']==s['bonus_forecast']['selected_model'] else r['model']}</td>"
    f"<td>{r['mae']:.2f}</td><td>{r['rmse']:.2f}</td><td>{r['mape_pct']:.2f}%</td></tr>"
    for r in sorted(s["bonus_forecast"]["backtest_14d"], key=lambda x: x["rmse"])
)

html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<title>Zippto Night Owl — Analytics Report &amp; CFO Memo</title>
<style>
  @page {{ size: A4; margin: 10mm 12mm 10mm 12mm; }}
  * {{ box-sizing: border-box; }}
  body {{ font-family: 'Segoe UI', Arial, sans-serif; color: #0F172A; font-size: 8.4pt; line-height: 1.36; margin: 0; }}
  h1 {{ font-size: 17.5pt; margin: 0 0 3px 0; color: #0F172A; letter-spacing: -0.02em; }}
  h2 {{ font-size: 11.8pt; margin: 8px 0 5px 0; padding-bottom: 3px; border-bottom: 2px solid #0F172A; color: #0F172A; }}
  h3 {{ font-size: 9.2pt; margin: 7px 0 3px 0; color: #1E293B; }}
  p {{ margin: 3px 0 5px 0; }}
  ul {{ margin: 2px 0 5px 17px; padding: 0; }}
  li {{ margin-bottom: 2px; }}
  .hero {{ background: #0F172A; color: #F8FAFC; padding: 11px 15px; border-radius: 7px; margin-bottom: 7px; }}
  .hero h1 {{ color: #FFFFFF; font-size: 15.8pt; }}
  .hero .meta {{ color: #CBD5E1; font-size: 7.7pt; margin-top: 2px; }}
  .verdict {{ background: #EFF6FF; border-left: 4px solid #2563EB; padding: 7px 11px; border-radius: 4px; margin: 6px 0 7px 0; font-size: 8.2pt; }}
  .kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 7px; margin: 6px 0 7px 0; }}
  .kpi {{ border: 1px solid #E2E8F0; border-radius: 6px; padding: 6px 9px; background: #F8FAFC; }}
  .kpi .lbl {{ font-size: 6.5pt; color: #64748B; text-transform: uppercase; font-weight: 700; letter-spacing: 0.03em; }}
  .kpi .val {{ font-size: 12.2pt; font-weight: 700; color: #0F172A; margin-top: 1px; }}
  .kpi .sub {{ font-size: 6.8pt; color: #475569; }}
  table {{ width: 100%; border-collapse: collapse; margin: 5px 0 7px 0; font-size: 7.45pt; }}
  th {{ background: #0F172A; color: #FFFFFF; text-align: left; padding: 4px 5px; font-weight: 600; }}
  td {{ padding: 3.4px 5px; border-bottom: 1px solid #E2E8F0; vertical-align: top; }}
  tr:nth-child(even) td {{ background: #F8FAFC; }}
  .pos {{ color: #15803D; font-weight: 600; }}
  .neg {{ color: #B91C1C; font-weight: 600; }}
  .muted {{ color: #64748B; }}
  img {{ width: 100%; height: auto; border: 1px solid #E2E8F0; border-radius: 5px; margin: 4px 0 5px 0; display: block; }}
  img.cfo-img {{ max-height: 60mm; width: auto; max-width: 100%; margin: 5px auto; }}
  img.p6-img {{ max-height: 50mm; width: auto; max-width: 100%; margin: 3px auto; }}
  .pb {{ page-break-before: always; }}
  .code {{ font-family: Consolas, monospace; font-size: 6.8pt; background: #F1F5F9; padding: 1px 3px; border-radius: 3px; }}
  .callout {{ background: #FEF3C7; border-left: 4px solid #D97706; padding: 6px 9px; font-size: 7.8pt; border-radius: 4px; margin: 5px 0; }}
  .small {{ font-size: 7.2pt; color: #475569; }}
  .two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 9px; }}
</style>
</head>
<body>

<!-- ==================== PAGE 1: 1-PAGE CFO MEMO ==================== -->
<div class="hero">
  <div style="font-size:7.6pt; text-transform:uppercase; letter-spacing:0.08em; color:#38BDF8; font-weight:700;">M6 · Executive CFO Memorandum (1 Page)</div>
  <h1>Zippto Night Owl: Midnight–4 AM Delivery Decision</h1>
  <div class="meta"><b>To:</b> Chief Financial Officer &nbsp;|&nbsp; <b>From:</b> Data Analytics &nbsp;|&nbsp; <b>Date:</b> 25 Dec 2026 &nbsp;|&nbsp; <b>Data:</b> 316,981 clean delivered orders (16 wks, 3 Aug–22 Nov 2026 IST)</div>
</div>

<div class="verdict">
  <b style="color:#1D4ED8; font-size:9.6pt;">DECISION: DO NOT SHUT DOWN NIGHTS — AND DO NOT KEEP THEM FREE.</b><br/>
  Execute a three-part reset next week: <b>(1)</b> End the ₹0 free-delivery waiver and restore the <b>₹25 night delivery fee</b>; <b>(2)</b> Keep all 4 night-enabled stores open in <b>Bengaluru &amp; Mumbai</b>; <b>(3)</b> Consolidate <b>Gurugram &amp; Hyderabad from 4 → 2 night dark stores</b> (or pause after a 4-week pilot).<br/>
  <b>Projected P&amp;L swing:</b> from <b>−₹6.32 L / 8 wks</b> (−₹41.1 L/yr) to <b>+₹1.23 L to +₹2.16 L / 8 wks</b> (+₹8.0–14.0 L/yr) — an <b>~₹7.5–8.5 L swing every 8 weeks</b>.
</div>

<div class="kpis">
  <div class="kpi"><div class="lbl">Night Share (Wk 9–16)</div><div class="val">16.89%</div><div class="sub">29,343 of 173,726 orders</div></div>
  <div class="kpi"><div class="lbl">Night CM / Order</div><div class="val" style="color:#B91C1C;">−₹21.52</div><div class="sub">Day: +₹97.17 · Total: −₹6.32 L</div></div>
  <div class="kpi"><div class="lbl">Wk 16 Free-Deliv. Lift</div><div class="val" style="color:#B91C1C;">−0.03%</div><div class="sub">Down from +36.6% in Wk 9</div></div>
  <div class="kpi"><div class="lbl">Night Repeat Rate</div><div class="val" style="color:#15803D;">85.72%</div><div class="sub">7,687 / 8,968 night buyers</div></div>
</div>

<h3>Three Pieces of Evidence</h3>
<p><b>1. The cash burn comes from free delivery and under-utilized stores — not night demand itself.</b><br/>
Nights earn <b>+₹48.71/order variable CM</b> before fixed store costs (₹2,300/store-night = ₹20.61 L across 896 store-nights). Against the <b>₹25-fee break-even of 37.1 orders/store-night</b>, <b>Bengaluru (45.0)</b> and <b>Mumbai (40.1)</b> already clear break-even at full fee, whereas <b>Gurugram (23.4)</b> and <b>Hyderabad (22.6)</b> sit ~38% below and generate <b>84% of total losses (−₹5.29 L)</b>. Critically, <b>82% of Zippto's total night loss (−₹5.19 L of −₹6.32 L)</b> occurred inside the <b>free-delivery arm</b> (−₹32.91 vs −₹8.31 CM/order in control).</p>

<p><b>2. Free delivery’s “+14.85% lift” is a novelty effect that completely vanished by Week 16.</b><br/>
Pooled over 8 weeks, <span class="code">free_delivery</span> generated 0.7467 vs 0.6501 night orders/user (+14.85%, p = 1.66×10⁻¹⁰). Disaggregated by week, lift decayed monotonically: <b>+36.6% (Wk 9) → +27.2% (Wk 10) → +12.1% (Wk 11) → +7.5% (Wk 15, NS) → −0.03% (Wk 16, p = 0.994)</b> (slope −4.26 pp/wk, p = 0.0022). Control stayed flat while treatment converged back down. Free delivery destroyed <b>−₹12.48/user</b> in night variable CM (p = 5.5×10⁻⁴⁸) and <b>−₹7.47/user across day + night combined</b> (p = 0.020).</p>

<p><b>3. Nights build a sticky night-only habit — NOT a daytime halo.</b><br/>
Growth is right that night buyers repeat heavily (<b>85.72%</b> placed 2+ orders; 39.8% placed 4+) and do <b>not</b> cannibalize daytime orders (total day volume rose +0.79% pre→post). However, the daytime-halo hypothesis fails both tests: causal RCT <span class="code">post_day_orders</span> diff is <b>+0.033 (p = 0.275, NS)</b>, and observational DiD is <b>−0.053 (p = 0.089, NS)</b>. Nights must stand on night-only unit economics.</p>

<img class="cfo-img" src="{uri('03_experiment_novelty_effect.png')}" alt="Weekly Novelty Effect"/>

<h3>Key Risks &amp; Mitigations</h3>
<table>
  <tr><th style="width:22%;">Risk</th><th style="width:36%;">Why It Matters</th><th style="width:42%;">Mitigation</th></tr>
  <tr><td><b>Price-restoration churn</b></td><td>Removing a visible ₹0 badge could cause short-term backlash (5–10% dip) even with Wk 16 lift at −0.03%.</td><td>Phase out ₹0 fee for new/low-frequency users first; track Wk 17–20 retention vs a 10% holdout.</td></tr>
  <tr><td><b>Store-cut SLA drop (4→2)</b></td><td>Longer rider routes in Gurugram/Hyderabad could erode the 80.3% on-time rate or push loss &gt;15%.</td><td>Keep the 2 densest stores per city; widen promise to 18–20 min only if P90 exceeds 15 min.</td></tr>
  <tr><td><b>Refund rate gap</b></td><td>Night refund rate is 50% higher than day (2.72% vs 1.81% of GMV, ~₹2.84/order drag).</td><td>Audit top-refund SKUs and 00:00–03:00 picking errors before expanding hours further.</td></tr>
  <tr><td><b>Competitive pressure</b></td><td>Rivals keeping free midnight delivery could pull price-sensitive users in BLR/MUM.</td><td>Use a ₹499+ minimum-order waiver or targeted NIGHT15 cap rather than blanket ₹0 fees.</td></tr>
  <tr><td><b>8-week horizon limit</b></td><td>Steady state is observed over only 2 weeks; Dec–Jan holiday seasonality is unobserved.</td><td>Re-test fee elasticity after 4 weeks at ₹25 fee; monitor weekly via the live dashboard.</td></tr>
</table>

<p class="small" style="margin-top:8px; text-align:center;"><i>Full analytical report follows (M1 Data Quality, M2 Unit Economics, M3 12 Questions + SQL, M4 Experiment, M5 Dashboard, M7 AI Judgment &amp; Bonus Analyses).</i></p>

<!-- ==================== PAGE 2: M1 DATA QUALITY ==================== -->
<div class="pb"></div>
<h2>M1. Data Quality Audit &amp; Cleaning Pipeline</h2>
<p>Every raw file was profiled prior to modeling and cleaned deterministically in DuckDB (<span class="code">sql/01_clean_pipeline.sql</span>). Raw row count: <b>340,249</b> → clean delivered orders (all 16 weeks): <b>316,981</b>.</p>

<img src="{uri('07_data_quality_waterfall_tz.png')}" alt="Data Quality Waterfall and UTC Impact"/>

<table>
  <tr><th>#</th><th>Issue Found</th><th>Rows Affected</th><th>Root Fix Applied</th><th>Impact / Verification</th></tr>
  <tr><td><b>1</b></td><td><b>Mixed UTC &amp; IST timestamps</b> (<span class="code">legacy_pos</span> ISO <span class="code">Z</span> vs <span class="code">app</span> naive IST)</td><td><b>102,224</b> raw (30.04%)</td><td>Convert <span class="code">legacy_pos</span> via <span class="code">TIMESTAMPTZ AT TIME ZONE 'Asia/Kolkata'</span> (+05:30).</td><td>100% verified vs <span class="code">promised_minutes=15</span>, <span class="code">NIGHT15</span>, and <span class="code">night_enabled</span>. Prevents <b>8,769</b> false day + <b>6,715</b> false night misreads (incl. <b>3,413</b> pre-launch).</td></tr>
  <tr><td><b>2</b></td><td><b>Duplicate <span class="code">order_id</span> rows</b> (1,133 exact + 2,569 <i>dirty</i> dups differing in city/tz)</td><td><b>3,702</b> removed</td><td><span class="code">ROW_NUMBER() OVER (PARTITION BY order_id ORDER BY app first)</span>.</td><td>Max canonical IST diff within dup pairs = <b>0.0 sec</b>. Naive <span class="code">DISTINCT *</span> misses 2,569 duplicates!</td></tr>
  <tr><td><b>3</b></td><td><b>City spelling variants</b> (9 dirty strings: <span class="code">Bombay</span>, <span class="code">BLR</span>, <span class="code">Gurgaon</span>, trailing spaces)</td><td><b>102,359</b> raw (30.08%)</td><td><span class="code">CASE lower(trim(city))</span> → 4 canonical names.</td><td>0 unknown cities; 0 mismatches vs <span class="code">stores.csv</span>, <span class="code">riders.csv</span>, <span class="code">customers.csv</span>.</td></tr>
  <tr><td><b>4</b></td><td><b>QA test orders</b> (<span class="code">is_test=TRUE</span>, <span class="code">C_TEST_QA</span>, GMV ₹1.0)</td><td><b>917</b> raw (900 unique)</td><td>Filter <span class="code">WHERE NOT is_test</span>.</td><td>Removes 100% of <span class="code">discount &gt; gmv</span> (163 → 0) and 100% of orphan customer IDs (917 → 0).</td></tr>
  <tr><td><b>5</b></td><td><b>Refund negative rows</b> (<span class="code">-R</span>, stamped +6.0 hrs after parent)</td><td><b>10,005</b> unique (123 dups)</td><td>Strip <span class="code">-R</span>, aggregate &amp; <span class="code">LEFT JOIN</span> to parent delivered order.</td><td><b>100% matched (0 orphans)</b>. Prevents <b>4,303</b> day↔night and <b>33</b> launch-boundary misattributions (incl. all <span class="code">2026-11-23</span> rows!).</td></tr>
</table>

<div class="callout">
  <b>Integrity &amp; Conservation Checks Passed:</b> 896 / 896 store-nights active (0 zero-order store-nights, min 10 orders/night; spine logic handles zeros generally via <span class="code">CROSS JOIN</span>). Fixed night store cost allocated = <b>₹2,060,800.00</b> vs spine = <b>₹2,060,800.00</b> (<span class="code">diff = ₹0.0000</span>). Q10 note: dedup-first removes <b>3,702</b> rows (3,685 if test orders removed first; both yield 316,981 delivered orders).
</div>

<div class="pb"></div>
<h2>M2. Unit Economics: Margin Build-Up &amp; Path to Profitability</h2>
<p>Formula per <span class="code">cost_sheet.json</span>: <span class="code">Net Revenue = 22% × (GMV − discount) + delivery fee</span>; <span class="code">CM = Net Revenue − rider cost − ₹7 packaging − allocated night store cost</span>.</p>

<img src="{uri('01_cm_bridge_night_vs_day.png')}" alt="Contribution Margin Bridge"/>

<table>
  <tr><th>Hour Band (IST)</th><th>Orders</th><th>AOV (₹)</th><th>Rider (₹)</th><th>Store (₹)</th><th>Var CM ex-Store</th><th>CM / Order</th><th>Total CM (₹)</th></tr>
  {hb_rows}
</table>

<img src="{uri('02_city_breakeven_counterfactual.png')}" alt="City Break-Even and Counterfactual"/>

<table>
  <tr><th>City</th><th>Night Orders</th><th>Orders/Store-Night (Wk15–16)</th><th>Actual CM/Ord</th><th>Actual 8-Wk CM</th><th>₹25 Fee, 4 Stores (Wk15–16)</th><th>₹25 Fee, 2 Stores (−15% vol.)</th></tr>
  {city_rows}
</table>
<p class="small"><b>Break-even orders/store-night:</b> At <b>₹0 free delivery</b> (var CM ₹37.26) = <b>61.7</b> orders/night. At <b>₹25 control fee</b> (var CM ₹61.99) = <b>37.1</b> orders/night. Bengaluru &amp; Mumbai exceed break-even immediately; Gurugram &amp; Hyderabad require 4→2 consolidation.</p>

<!-- ==================== PAGE 3: M3 12 QUESTIONS ==================== -->
<div class="pb"></div>
<h2>M3. The 12 Business Questions — Answer Table &amp; DuckDB SQL</h2>
<p class="small">Definitions: Night = 00:00–04:00 IST. Since launch = ≥ 28 Sep 2026 00:00 IST (Wk 9–16). Full executable file: <span class="code">sql/03_twelve_questions.sql</span>.</p>

<table>
  <tr><th style="width:5%;">Q</th><th style="width:27%;">Question</th><th style="width:24%;">Answer</th><th style="width:44%;">DuckDB SQL Query</th></tr>
  <tr><td><b>Q1</b></td><td>Delivered orders after cleaning (all 16 weeks)</td><td><b>316,981</b></td><td class="code">SELECT COUNT(*) FROM fct_orders_cm;</td></tr>
  <tr><td><b>Q2</b></td><td>Net GMV by city since launch (ranked)</td><td>#1 <b>Bengaluru:</b> ₹3,21,23,771.74<br/>#2 <b>Mumbai:</b> ₹2,91,64,027.49<br/>#3 <b>Gurugram:</b> ₹1,70,17,372.66<br/>#4 <b>Hyderabad:</b> ₹1,68,15,852.52</td><td class="code">SELECT RANK() OVER (ORDER BY SUM(net_gmv) DESC), city, ROUND(SUM(net_gmv),2) FROM fct_orders_cm WHERE since_launch GROUP BY city;</td></tr>
  <tr><td><b>Q3</b></td><td>Night share of orders since launch (%)</td><td><b>16.89%</b> (29,343 / 173,726)</td><td class="code">SELECT ROUND(100.0*SUM(is_night::INT)/COUNT(*),2) FROM fct_orders_cm WHERE since_launch;</td></tr>
  <tr><td><b>Q4</b></td><td>AOV (GMV) night &amp; day since launch</td><td><b>Night:</b> ₹475.08<br/><b>Day:</b> ₹575.30</td><td class="code">SELECT period, ROUND(AVG(gmv),2) FROM fct_orders_cm WHERE since_launch GROUP BY period;</td></tr>
  <tr><td><b>Q5</b></td><td>On-time % night &amp; day since launch</td><td><b>Night:</b> 80.31% (15-min SLA)<br/><b>Day:</b> 66.58% (10-min SLA)</td><td class="code">SELECT period, ROUND(100.0*AVG(is_on_time::INT),2) FROM fct_orders_cm WHERE since_launch GROUP BY period;</td></tr>
  <tr><td><b>Q6</b></td><td>Contribution margin / order since launch (incl. store-nights w/ 0 orders)</td><td><b>Night: −₹21.52</b><br/><b>Day: +₹97.17</b><br/><span class="muted">(Ref-adj: −₹24.36 / +₹94.88)</span></td><td class="code">WITH o AS (...), s AS (SELECT 'Night', SUM(fixed_night_store_cost) FROM fct_store_nights ...) SELECT (net_rev-rider-pack-store)/orders FROM o JOIN s USING(period);</td></tr>
  <tr><td><b>Q7</b></td><td>City w/ most negative CM per night order</td><td><b>Hyderabad (−₹52.14 / ord)</b><br/><span class="muted">(Gurugram: −₹50.65)</span></td><td class="code">SELECT city, (SUM(net_rev)-SUM(rider)-SUM(pack)-SUM(store))/COUNT(*) cm FROM ... WHERE since_launch AND is_night GROUP BY city ORDER BY cm LIMIT 1;</td></tr>
  <tr><td><b>Q8</b></td><td>Night repeat rate (2+ night orders since launch)</td><td><b>85.72%</b> (7,687 / 8,968 buyers)</td><td class="code">WITH c AS (SELECT customer_id, COUNT(*) n FROM fct_orders_cm WHERE since_launch AND is_night GROUP BY 1) SELECT ROUND(100.0*AVG((n&gt;=2)::INT),2) FROM c;</td></tr>
  <tr><td><b>Q9</b></td><td>Refund rate (refunded GMV % of GMV) since launch</td><td><b>Night:</b> 2.72%<br/><b>Day:</b> 1.81%</td><td class="code">SELECT period, ROUND(100.0*SUM(refund_gmv)/SUM(gmv),2) FROM fct_orders_cm WHERE since_launch GROUP BY period;</td></tr>
  <tr><td><b>Q10</b></td><td>Duplicate order rows removed</td><td><b>3,702</b> (all statuses)<br/><span class="muted">3,685 excl. test · 3,477 deliv.</span></td><td class="code">SELECT (SELECT COUNT(*) FROM raw_orders) - (SELECT COUNT(*) FROM stg_orders_dedup);</td></tr>
  <tr><td><b>Q11</b></td><td>Raw rows with UTC timestamps</td><td><b>102,224</b> (30.04%)</td><td class="code">SELECT COUNT(*) FROM stg_orders WHERE source_system = 'legacy_pos';</td></tr>
  <tr><td><b>Q12</b></td><td>Experiment: night orders/user &amp; % lift</td><td><b>free_delivery:</b> 0.7467 (15,754/21,098)<br/><b>control:</b> 0.6501 (13,589/20,902)<br/><b>Lift: +14.85%</b></td><td class="code">SELECT experiment_group, COUNT(o.order_id)::DOUBLE/COUNT(DISTINCT e.customer_id) FROM dim_experiment e LEFT JOIN fct_orders_cm o ON ... GROUP BY 1;</td></tr>
</table>

<img src="{uri('04_cm_by_hour_band.png')}" alt="Contribution Margin by Hour Band"/>

<div class="pb"></div>
<h2>M4. Free-Delivery Experiment Readout</h2>
<p><b>Randomization checks:</b> SRM χ² = 0.9147 (<b>p = 0.3389, PASS</b>: 21,098 treat vs 20,902 ctrl). City balance χ² = 2.4062 (<b>p = 0.4925, PASS</b>). Pre-launch orders p = 0.8257; pre-launch GMV p = 0.5337. Monthly signup χ² p = 0.0892; mean <span class="code">signup_days</span> diff ~2.95d (p = 0.0088) — adjusted OLS controlling for <span class="code">city + signup_days + pre_orders</span> moves lift from <b>+0.09658 → +0.09683 (+0.26%)</b>, confirming zero bias. <b>Fee compliance:</b> 100.0% exact (₹0 treat / ₹25 control).</p>

<table>
  <tr><th>ITT Metric (n = 42,000 assigned users)</th><th>Free Delivery</th><th>Control</th><th>Diff [95% CI]</th><th>% Lift</th><th>p-value</th></tr>
  {itt_rows}
</table>

<table>
  <tr><th>Week</th><th>Free Delivery (ord/user)</th><th>Control (ord/user)</th><th>Lift % [95% CI]</th><th>p-value</th></tr>
  {wk_rows}
</table>
<p class="small"><b>Novelty decay slope:</b> −4.26 pp/week (p = 0.0022). Control is flat (+0.00047/wk, p = 0.227) while treatment decays (−0.00291/wk, p = 0.0017). Order-level AOV (₹475.54 vs ₹474.54, p = 0.707), on-time % (80.4% vs 80.3%, p = 0.822), refund % (4.7% vs 4.6%, p = 0.598), and NIGHT15 share (18.01% vs 18.25%) are all unchanged.</p>

<!-- ==================== PAGE 4: M7 + BONUS + DASHBOARD ==================== -->
<div class="pb"></div>
<h2>M5. Dashboard, M7. AI Judgment &amp; Bonus Analyses</h2>

<h3>M5. Interactive Dashboard (Streamlit + DuckDB + Plotly)</h3>
<p>Runs over compressed parquet (<span class="code">orders_cm.parquet</span>, 14.7 MB) with zero login required. Filters: <b>Time Window</b>, <b>City</b>, <b>Hour Band</b>, <b>Experiment Group</b>, <b>Week Range (1–16)</b>. Includes KPI strip (Orders, Net GMV, AOV, CM/order, Repeat %, On-Time %), <b>Store-Night Drill-Down</b> across all 16 stores × 56 nights, a <b>Live Fee &amp; Store Consolidation Simulator</b>, experiment novelty charts, 4-week forecast, and a bonus <b>"Ask the Data" NL-to-SQL chat</b> (Tab 5).</p>

<h3>M7. AI Judgment: Help, Verification &amp; Concrete Mistakes Caught</h3>
<ul>
  <li><b>Where AI helped:</b> Rapid DuckDB SQL pipeline scaffolding, vectorized Welch/delta-method CI calculations, high-DPI chart styling, and Streamlit dashboard architecture — freeing time for economic diagnosis and anomaly checks.</li>
  <li><b>How we verified:</b> (a) Conservation check (<span class="code">SUM(alloc) == SUM(spine) == ₹2,060,800.00</span>); (b) UTC→IST cross-validation against 3 independent signals (<span class="code">promised_minutes</span>, <span class="code">NIGHT15</span>, <span class="code">night_enabled</span>); (c) dual-engine pandas vs DuckDB reconciliation; (d) single-source-of-truth <span class="code">results/analysis_summary.json</span>; (e) HC3-robust adjusted OLS covariate check.</li>
  <li><b>Mistake #1 caught (code bug):</b> <span class="code">(promo_code = 'NIGHT15')::INTEGER</span> in DuckDB returned <span class="code">NULL</span> on blank promo rows, yielding <span class="code">NaN</span> in Welch's t-test. Caught on stdout audit and fixed with <span class="code">COALESCE(..., FALSE)</span> (true parity: 18.01% vs 18.25%).</li>
  <li><b>Mistake #2 caught (analytical trap):</b> Initial summary reported only the pooled <b>+14.85% lift</b> (p = 1.66×10⁻¹⁰), which makes free delivery look like a growth win — missing the Week 16 collapse to <b>−0.03%</b>! Similarly, naive <span class="code">DISTINCT *</span> misses 2,569 dirty duplicate orders.</li>
</ul>

<h3>Bonus 1: Do Night Users Order More During the Day Too? &amp; City Heterogeneity</h3>
<img class="p6-img" src="{uri('05_city_heterogeneity_and_halo.png')}" alt="City Heterogeneity and Day Halo"/>
<p><b>Verdict:</b> No daytime halo — and no significant cannibalization. Causal RCT <span class="code">post_day_orders</span> diff = <b>+0.0326 (p = 0.275, NS)</b>; observational DiD (night buyers vs non-buyers, Wk 1–8 → Wk 9–16) = <b>−0.0530 (p = 0.089, NS)</b>. Total day orders rose <b>+0.79%</b> pre→post (143,255 → 144,383). Lift is positive in every city on the 8-week pool, led by Gurugram (+21.9%) and Mumbai (+18.1%), yet variable CM/user is significantly negative in <b>all 4 cities</b> (−₹10.43 to −₹14.23/user, all p &lt; 10⁻⁶).</p>

<h3>Bonus 2: 4-Week Night Demand Forecast (Weeks 17–20: Nov 23 – Dec 20, 2026)</h3>
<img class="p6-img" src="{uri('06_night_demand_forecast.png')}" alt="4-Week Night Demand Forecast"/>

<div class="two-col">
  <div>
    <table>
      <tr><th>Backtest Model (14-day holdout)</th><th>MAE</th><th>RMSE</th><th>MAPE</th></tr>
      {bt_rows}
    </table>
  </div>
  <div>
    <table>
      <tr><th>Week</th><th>Orders</th><th>80% PI</th><th>95% PI</th><th>GMV</th><th>Est. CM*</th></tr>
      {fc_rows}
    </table>
  </div>
</div>
<p class="small">*Est. CM reflects status quo (50% free delivery, 4 stores/city). Applying the CFO reset (₹25 fee + 4→2 consolidation in Gurugram/Hyderabad) flips Weeks 17–20 cash-flow positive.</p>

</body>
</html>
"""

html_path = REPORT_DIR / "report.html"
pdf_path = REPORT_DIR / "Zippto_Night_Owl_Report.pdf"
html_path.write_text(html, encoding="utf-8")

edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
if not Path(edge).exists():
    edge = r"C:\Program Files\Google\Chrome\Application\chrome.exe"

cmd = [
    edge,
    "--headless",
    "--disable-gpu",
    "--no-pdf-header-footer",
    f"--print-to-pdf={pdf_path}",
    html_path.resolve().as_uri(),
]
res = subprocess.run(cmd, capture_output=True, text=True)
print("Edge exit:", res.returncode)
if pdf_path.exists():
    print(f"Generated PDF: {pdf_path} ({pdf_path.stat().st_size / 1024:.1f} KB)")
else:
    print("STDERR:", res.stderr)
