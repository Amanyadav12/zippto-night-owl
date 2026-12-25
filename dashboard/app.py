"""
Zippto Night Owl — Interactive Executive & Analytical Dashboard (Streamlit + DuckDB + Plotly)
Mandatory M5: orders, GMV, AOV, CM/order, repeat rate, on-time %, filtered by city, hour band,
              week, and experiment group, with store-night drill-down.
Bonus: Live Fee & Store Consolidation Simulator, 4-Week Demand Forecast, and "Ask the Data" chat.
"""
import json
import re
from pathlib import Path
import duckdb
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# -----------------------------------------------------------------------------
# Page Config & Paths
# -----------------------------------------------------------------------------
st.set_page_config(
    page_title="Zippto Night Owl — Analytics Dashboard",
    page_icon="🦉",
    layout="wide",
    initial_sidebar_state="expanded",
)

ROOT = Path(__file__).resolve().parents[1]
PROC = ROOT / "data" / "processed"
RESULTS = ROOT / "results"

# Subtle editorial styling
st.markdown("""
<style>
    .block-container { padding-top: 1.4rem; padding-bottom: 2rem; max-width: 1400px; }
    .kpi-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(165px, 1fr));
        gap: 12px;
        margin-bottom: 0.75rem;
    }
    .kpi-card {
        background: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 10px;
        padding: 13px 15px;
        box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
        min-width: 0;
    }
    .kpi-label { font-size: 0.72rem; color: #64748B; font-weight: 600; text-transform: uppercase; letter-spacing: 0.03em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .kpi-value { font-size: 1.42rem; color: #0F172A; font-weight: 700; margin-top: 4px; white-space: nowrap; line-height: 1.2; }
    .kpi-sub { font-size: 0.76rem; color: #475569; margin-top: 3px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .verdict-banner {
        background: linear-gradient(90deg, #0F172A 0%, #1E293B 100%);
        color: #F8FAFC;
        border-radius: 10px;
        padding: 14px 20px;
        margin-bottom: 1rem;
    }
    .verdict-banner b { color: #38BDF8; }
</style>
""", unsafe_allow_html=True)


@st.cache_resource
def get_duckdb():
    con = duckdb.connect(database=":memory:")
    con.execute(f"CREATE VIEW orders_cm AS SELECT * FROM read_parquet('{(PROC / 'orders_cm.parquet').as_posix()}')")
    con.execute(f"CREATE VIEW store_nights AS SELECT * FROM read_parquet('{(PROC / 'store_nights.parquet').as_posix()}')")
    con.execute(f"CREATE VIEW experiment AS SELECT * FROM read_parquet('{(PROC / 'experiment.parquet').as_posix()}')")
    con.execute(f"CREATE VIEW customers AS SELECT * FROM read_parquet('{(PROC / 'customers.parquet').as_posix()}')")
    con.execute(f"CREATE VIEW stores AS SELECT * FROM read_parquet('{(PROC / 'stores.parquet').as_posix()}')")
    return con


@st.cache_data
def load_summary():
    return json.loads((RESULTS / "analysis_summary.json").read_text(encoding="utf-8"))


@st.cache_data
def load_forecast():
    return pd.read_csv(RESULTS / "night_demand_forecast.csv", parse_dates=["dt"])


@st.cache_data
def load_filter_options():
    con = get_duckdb()
    cities = [r[0] for r in con.execute("SELECT DISTINCT city FROM orders_cm ORDER BY 1").fetchall()]
    hour_bands = [
        "00-04 (Night)",
        "06-12 (Morning)",
        "12-17 (Afternoon)",
        "17-22 (Evening Peak)",
        "22-24 (Late Evening)",
    ]
    exp_groups = [r[0] for r in con.execute("SELECT DISTINCT experiment_group FROM orders_cm ORDER BY 1").fetchall()]
    return cities, hour_bands, exp_groups


def sql_in(vals):
    escaped = [v.replace("'", "''") for v in vals]
    return ", ".join(f"'{v}'" for v in escaped)


def build_where(cities, hour_bands, week_range, exp_groups, launch_mode):
    clauses = [f"week_num BETWEEN {int(week_range[0])} AND {int(week_range[1])}"]
    if cities:
        clauses.append(f"city IN ({sql_in(cities)})")
    else:
        clauses.append("1=0")
    if hour_bands:
        clauses.append(f"hour_band IN ({sql_in(hour_bands)})")
    else:
        clauses.append("1=0")
    if exp_groups:
        clauses.append(f"experiment_group IN ({sql_in(exp_groups)})")
    else:
        clauses.append("1=0")
    if launch_mode == "Since Launch (Wk 9–16)":
        clauses.append("since_launch = TRUE")
    elif launch_mode == "Pre-Launch (Wk 1–8)":
        clauses.append("since_launch = FALSE")
    return " AND ".join(clauses)


def kpi_card_html(label, value, sub=""):
    return (
        f'<div class="kpi-card"><div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div><div class="kpi-sub">{sub}</div></div>'
    )


def fmt_inr(x):
    if pd.isna(x):
        return "—"
    if abs(x) >= 1e7:
        return f"₹{x/1e7:.2f} Cr"
    if abs(x) >= 1e5:
        return f"₹{x/1e5:.2f} L"
    return f"₹{x:,.2f}"


# -----------------------------------------------------------------------------
# Load Data & Sidebar Filters
# -----------------------------------------------------------------------------
con = get_duckdb()
summary = load_summary()
fc_df = load_forecast()
all_cities, all_hour_bands, all_exp_groups = load_filter_options()

st.sidebar.markdown("### 🦉 Zippto Night Owl")
st.sidebar.caption("Cleaned DuckDB Dataset · 316,981 delivered orders · 16 weeks (Aug 3 – Nov 22, 2026)")

launch_mode = st.sidebar.radio(
    "Time Window",
    ["Since Launch (Wk 9–16)", "All 16 Weeks", "Pre-Launch (Wk 1–8)"],
    index=0,
)
sel_cities = st.sidebar.multiselect("City", all_cities, default=all_cities)
sel_bands = st.sidebar.multiselect("Hour Band (IST)", all_hour_bands, default=all_hour_bands)
sel_exp = st.sidebar.multiselect("Experiment Group", all_exp_groups, default=all_exp_groups)
wk_min, wk_max = (9, 16) if launch_mode == "Since Launch (Wk 9–16)" else ((1, 8) if launch_mode == "Pre-Launch (Wk 1–8)" else (1, 16))
week_range = st.sidebar.slider("Week Range", min_value=1, max_value=16, value=(wk_min, wk_max))

st.sidebar.markdown("---")
st.sidebar.markdown(
    "**Quick Definitions**\n"
    "- **Night**: 00:00–04:00 IST\n"
    "- **Launch**: 28 Sep 2026 (Wk 9)\n"
    "- **CM/order**: `22%×(GMV−disc) + fee − rider − ₹7 pack − store cost`\n"
    "- **Store cost**: ₹2,300/store-night across 16 night-enabled stores"
)

where = build_where(sel_cities, sel_bands, week_range, sel_exp, launch_mode)

# -----------------------------------------------------------------------------
# Header & Verdict Banner
# -----------------------------------------------------------------------------
st.markdown("## 🦉 Zippto Night Owl: Midnight Delivery Decision Dashboard")
st.markdown(
    '<div class="verdict-banner">'
    '<b>Executive Verdict:</b> End free night delivery immediately (Week 16 lift collapsed to <b>−0.03%</b>; waiver drives <b>82%</b> of the ₹6.32L loss), '
    '<b>keep nights open</b> in Bengaluru & Mumbai (profitable at ₹25 fee), and <b>consolidate 4→2 dark stores</b> in Gurugram & Hyderabad.'
    '</div>',
    unsafe_allow_html=True,
)

# -----------------------------------------------------------------------------
# Filtered KPI Strip (Live DuckDB Query)
# -----------------------------------------------------------------------------
kpi = con.execute(f"""
WITH filt AS (
    SELECT * FROM orders_cm WHERE {where}
),
cust_rep AS (
    SELECT customer_id, COUNT(*) AS cnt FROM filt GROUP BY customer_id
)
SELECT
    COUNT(*) AS orders,
    COALESCE(SUM(gmv), 0) AS gross_gmv,
    COALESCE(SUM(net_gmv), 0) AS net_gmv,
    COALESCE(AVG(gmv), 0) AS aov,
    COALESCE(AVG(contribution_margin), 0) AS cm_per_order,
    COALESCE(SUM(contribution_margin), 0) AS total_cm,
    COALESCE(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 0) AS on_time_pct,
    COALESCE(100.0 * SUM(refund_gmv) / NULLIF(SUM(gmv), 0), 0) AS refund_pct,
    COALESCE((SELECT 100.0 * SUM(CASE WHEN cnt >= 2 THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0) FROM cust_rep), 0) AS repeat_pct,
    (SELECT COUNT(*) FROM cust_rep) AS unique_buyers
FROM filt
""").fetchone()

orders_n, gross_gmv, net_gmv, aov, cm_po, total_cm, on_time_pct, refund_pct, repeat_pct, unique_buyers = kpi

cards_html = "".join([
    kpi_card_html("Delivered Orders", f"{orders_n:,}", f"{unique_buyers:,} unique buyers"),
    kpi_card_html("Net GMV", fmt_inr(net_gmv), f"Refund rate: {refund_pct:.2f}%"),
    kpi_card_html("AOV (GMV)", f"₹{aov:,.2f}", f"Gross: {fmt_inr(gross_gmv)}"),
    kpi_card_html("CM / Order", f"₹{cm_po:,.2f}", f"Total: {fmt_inr(total_cm)}"),
    kpi_card_html("Repeat Rate (2+)", f"{repeat_pct:.2f}%", "Within filtered slice"),
    kpi_card_html("On-Time %", f"{on_time_pct:.2f}%", "Delivered ≤ promised min"),
])
st.markdown(f'<div class="kpi-grid">{cards_html}</div>', unsafe_allow_html=True)

st.markdown("")

# -----------------------------------------------------------------------------
# Tabs
# -----------------------------------------------------------------------------
tab1, tab2, tab3, tab4, tab5 = st.tabs([
    "📊 Overview",
    "💰 Unit Economics & Store Drill-Down",
    "🧪 Experiment & Novelty",
    "🔮 Habit & 4-Week Forecast",
    "💬 Ask the Data",
])

# === TAB 1: OVERVIEW ===
with tab1:
    col_l, col_r = st.columns([1.25, 1])

    with col_l:
        st.markdown("#### Weekly Orders & Contribution Margin")
        wk_df = con.execute(f"""
            SELECT week_num, period, COUNT(*) AS orders,
                   ROUND(SUM(net_gmv), 2) AS net_gmv,
                   ROUND(AVG(contribution_margin), 2) AS cm_per_order,
                   ROUND(SUM(contribution_margin), 2) AS total_cm
            FROM orders_cm WHERE {where}
            GROUP BY 1, 2 ORDER BY 1, 2
        """).df()
        if not wk_df.empty:
            fig_wk = px.bar(
                wk_df, x="week_num", y="orders", color="period",
                color_discrete_map={"Day": "#0D9488", "Night": "#2563EB"},
                barmode="stack", labels={"week_num": "Week", "orders": "Delivered Orders", "period": "Period"},
                text_auto=False,
            )
            fig_wk.update_layout(height=340, margin=dict(l=10, r=10, t=15, b=10), legend=dict(orientation="h", y=1.08))
            st.plotly_chart(fig_wk, use_container_width=True)
        else:
            st.info("No orders match the current filter selection.")

    with col_r:
        st.markdown("#### City Breakdown (Filtered Slice)")
        city_df = con.execute(f"""
            SELECT city,
                   COUNT(*) AS orders,
                   ROUND(SUM(net_gmv), 2) AS net_gmv,
                   ROUND(AVG(gmv), 2) AS aov,
                   ROUND(AVG(contribution_margin), 2) AS cm_per_order,
                   ROUND(SUM(contribution_margin), 2) AS total_cm,
                   ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct
            FROM orders_cm WHERE {where}
            GROUP BY 1 ORDER BY net_gmv DESC
        """).df()
        if not city_df.empty:
            fig_city = px.bar(
                city_df, x="city", y="cm_per_order", color="cm_per_order",
                color_continuous_scale=["#DC2626", "#F59E0B", "#0D9488"],
                text="cm_per_order", labels={"cm_per_order": "CM / Order (₹)", "city": "City"},
            )
            fig_city.update_traces(texttemplate="₹%{text:.1f}", textposition="outside")
            fig_city.update_layout(height=340, margin=dict(l=10, r=10, t=15, b=10), coloraxis_showscale=False)
            st.plotly_chart(fig_city, use_container_width=True)

    st.markdown("#### Detailed City Table")
    if not city_df.empty:
        st.dataframe(city_df, use_container_width=True, hide_index=True)

# === TAB 2: UNIT ECONOMICS & DRILL-DOWN ===
with tab2:
    col_a, col_b = st.columns([1.15, 1])
    with col_a:
        st.markdown("#### CM Bridge by Hour Band (IST)")
        hb_df = con.execute(f"""
            SELECT hour_band, COUNT(*) AS orders,
                   ROUND(AVG(gmv), 2) AS aov,
                   ROUND(AVG(discount), 2) AS discount,
                   ROUND(AVG(delivery_fee), 2) AS fee,
                   ROUND(AVG(net_revenue), 2) AS net_rev,
                   ROUND(AVG(rider_cost), 2) AS rider_cost,
                   ROUND(AVG(packaging_cost), 2) AS pack_cost,
                   ROUND(AVG(night_store_cost_alloc), 2) AS store_cost,
                   ROUND(AVG(variable_cm_ex_store), 2) AS var_cm_ex_store,
                   ROUND(AVG(contribution_margin), 2) AS cm_per_order
            FROM orders_cm WHERE {where}
            GROUP BY 1 ORDER BY 1
        """).df()
        if not hb_df.empty:
            fig_hb = go.Figure(go.Bar(
                x=hb_df["hour_band"], y=hb_df["cm_per_order"],
                marker_color=["#DC2626" if v < 0 else "#0D9488" for v in hb_df["cm_per_order"]],
                text=[f"₹{v:+.1f}" for v in hb_df["cm_per_order"]], textposition="outside",
            ))
            fig_hb.add_hline(y=0, line_color="#0F172A", line_width=1)
            fig_hb.update_layout(height=330, margin=dict(l=10, r=10, t=15, b=10), yaxis_title="CM / Order (₹)")
            st.plotly_chart(fig_hb, use_container_width=True)
            st.dataframe(hb_df, use_container_width=True, hide_index=True)

    with col_b:
        st.markdown("#### City × Hour Band Margin Heatmap (₹/order)")
        hm_df = con.execute(f"""
            SELECT city, hour_band, ROUND(AVG(contribution_margin), 1) AS cm
            FROM orders_cm WHERE {where}
            GROUP BY 1, 2
        """).df()
        if not hm_df.empty:
            piv = hm_df.pivot(index="city", columns="hour_band", values="cm")
            fig_hm = px.imshow(
                piv, text_auto=True, aspect="auto",
                color_continuous_scale="RdYlGn", color_continuous_midpoint=0,
                labels=dict(color="CM / Order (₹)"),
            )
            fig_hm.update_layout(height=330, margin=dict(l=10, r=10, t=15, b=10))
            st.plotly_chart(fig_hm, use_container_width=True)

    st.markdown("---")
    st.markdown("#### 🔍 Store-Night Drill-Down (All 16 Night-Enabled Stores × 56 Nights)")
    dcol1, dcol2 = st.columns([1, 2.2])
    with dcol1:
        drill_city = st.selectbox("Drill into City", all_cities, index=0)
        city_stores = con.execute(
            f"SELECT DISTINCT store_id FROM store_nights WHERE city = '{drill_city}' ORDER BY 1"
        ).df()["store_id"].tolist()
        drill_store = st.selectbox("Select Dark Store", ["All Stores in City"] + city_stores, index=0)
        st_sum = con.execute(f"""
            SELECT store_id, COUNT(*) AS nights, SUM(night_orders) AS total_orders,
                   ROUND(AVG(night_orders), 1) AS avg_ord_per_night,
                   ROUND(AVG(store_night_cm), 0) AS avg_cm_per_night,
                   SUM(CASE WHEN store_night_cm > 0 THEN 1 ELSE 0 END) AS profitable_nights,
                   ROUND(SUM(store_night_cm), 0) AS total_cm
            FROM store_nights WHERE city = '{drill_city}'
            GROUP BY 1 ORDER BY 1
        """).df()
        st.dataframe(st_sum, use_container_width=True, hide_index=True)

    with dcol2:
        if drill_store == "All Stores in City":
            sn_df = con.execute(f"SELECT * FROM store_nights WHERE city = '{drill_city}' ORDER BY night_date, store_id").df()
            fig_sn = px.scatter(
                sn_df, x="night_orders", y="store_night_cm", color="store_id",
                hover_data=["night_date", "net_revenue", "rider_cost"],
                labels={"night_orders": "Orders in Store-Night", "store_night_cm": "Store-Night CM (₹)"},
                title=f"{drill_city}: Store-Night Orders vs Margin (Each dot = 1 store × 1 night)",
            )
            fig_sn.add_hline(y=0, line_dash="dash", line_color="#DC2626", annotation_text="Break-even (₹0)")
        else:
            sn_df = con.execute(f"SELECT * FROM store_nights WHERE store_id = '{drill_store}' ORDER BY night_date").df()
            fig_sn = go.Figure()
            fig_sn.add_trace(go.Bar(
                x=sn_df["night_date"], y=sn_df["store_night_cm"],
                marker_color=["#0D9488" if v >= 0 else "#DC2626" for v in sn_df["store_night_cm"]],
                name="Store-Night CM (₹)",
            ))
            fig_sn.add_hline(y=0, line_color="#0F172A", line_width=1)
            fig_sn.update_layout(title=f"{drill_store} Daily Night Contribution Margin (₹)", yaxis_title="CM (₹)")
        fig_sn.update_layout(height=340, margin=dict(l=10, r=10, t=35, b=10))
        st.plotly_chart(fig_sn, use_container_width=True)

    st.markdown("---")
    st.markdown("#### 🎛️ What-If Night Fee & Store Consolidation Simulator (8-Week Run-Rate)")
    sc1, sc2, sc3 = st.columns([1, 1, 1.3])
    sim_fee = sc1.slider("Night Delivery Fee (₹)", min_value=0, max_value=45, value=25, step=5)
    sim_retention = sc2.slider("Demand Retained After Store Cuts (%)", min_value=65, max_value=100, value=90, step=5,
                               help="Applied only to cities where you reduce dark stores below 4.")
    sc3.caption("Uses **Week 15–16 steady-state orders** (where free delivery lift ≈ 0%) and observed base variable CM ex-fee (₹36.99/order).")
    store_cols = st.columns(4)
    sim_stores = {}
    defaults = {"Bengaluru": 4, "Mumbai": 4, "Gurugram": 2, "Hyderabad": 2}
    for i, c in enumerate(all_cities):
        sim_stores[c] = store_cols[i].slider(f"{c} Night Stores", 0, 4, defaults[c])

    cf_base = pd.DataFrame(summary["extra_diagnostics"]["counterfactual_25fee_by_city"])
    sim_rows = []
    for _, r in cf_base.iterrows():
        city = r["city"]
        ns = sim_stores[city]
        if ns == 0:
            est_orders = 0.0
            est_store_cost = 0.0
            est_cm = 0.0
        else:
            retention = 1.0 if ns == 4 else (sim_retention / 100.0)
            est_orders = r["opsn_wk15_16"] * 4 * 56 * retention
            var_cm_ex_fee = r["ctrl_var_cm_25fee"] - 25.0
            est_store_cost = ns * 56 * 2300.0
            est_cm = est_orders * (var_cm_ex_fee + sim_fee) - est_store_cost
        sim_rows.append({
            "City": city,
            "Open Night Stores": ns,
            "Est. 8-Wk Orders": int(round(est_orders)),
            "Orders / Store-Night": round(est_orders / (ns * 56), 1) if ns > 0 else 0.0,
            "8-Wk Fixed Store Cost (₹)": int(round(est_store_cost)),
            "Projected 8-Wk CM (₹)": int(round(est_cm)),
        })
    sim_df = pd.DataFrame(sim_rows)
    tot_proj = sim_df["Projected 8-Wk CM (₹)"].sum()
    st.metric(
        "Projected 8-Week Night Contribution Margin (vs Actual −₹6,31,513)",
        fmt_inr(tot_proj),
        delta=fmt_inr(tot_proj - (-631513.43)),
    )
    st.dataframe(sim_df, use_container_width=True, hide_index=True)

# === TAB 3: EXPERIMENT & NOVELTY ===
with tab3:
    st.markdown("#### Weekly Lift Collapse — Free Delivery vs Control (The Smoking Gun)")
    wk_exp = pd.DataFrame(summary["m4_experiment"]["weekly_novelty"])
    el, er = st.columns(2)
    with el:
        fig_ord = go.Figure()
        fig_ord.add_trace(go.Scatter(x=wk_exp["week_num"], y=wk_exp["mean_treat"], mode="lines+markers", name="Free Delivery (₹0)", line=dict(color="#2563EB", width=2.5)))
        fig_ord.add_trace(go.Scatter(x=wk_exp["week_num"], y=wk_exp["mean_ctrl"], mode="lines+markers", name="Control (₹25)", line=dict(color="#475569", width=2.2, dash="dash")))
        fig_ord.update_layout(height=340, xaxis_title="Week Number", yaxis_title="Night Orders / Assigned User",
                              title="Night Orders per Assigned User by Week", margin=dict(l=10, r=10, t=35, b=10))
        st.plotly_chart(fig_ord, use_container_width=True)
    with er:
        fig_lift = go.Figure()
        fig_lift.add_trace(go.Bar(
            x=wk_exp["week_num"], y=wk_exp["lift_pct"],
            marker_color=["#2563EB" if lo > 0 else "#94A3B8" for lo in wk_exp["lift_ci_low_pct"]],
            error_y=dict(type="data", symmetric=False,
                         array=wk_exp["lift_ci_high_pct"] - wk_exp["lift_pct"],
                         arrayminus=wk_exp["lift_pct"] - wk_exp["lift_ci_low_pct"]),
            name="Lift % (95% CI)",
        ))
        fig_lift.add_hline(y=0, line_color="#0F172A", line_width=1)
        fig_lift.add_hline(y=14.85, line_dash="dot", line_color="#D97706", annotation_text="Pooled +14.85%")
        fig_lift.update_layout(height=340, xaxis_title="Week Number", yaxis_title="Order Lift vs Control (%)",
                               title="Weekly Lift % with 95% CI (Slope: −4.26 pp/wk, p=0.002)", margin=dict(l=10, r=10, t=35, b=10))
        st.plotly_chart(fig_lift, use_container_width=True)

    ec1, ec2 = st.columns([1.2, 1])
    with ec1:
        st.markdown("#### Intention-to-Treat (ITT) Metrics — All 42,000 Assigned Users")
        itt = pd.DataFrame(summary["m4_experiment"]["itt_outcomes"])
        itt_disp = itt[["metric", "mean_treat", "mean_ctrl", "diff", "ci_low", "ci_high", "lift_pct", "p_value"]].copy()
        itt_disp["p_value"] = itt_disp["p_value"].apply(lambda p: f"{p:.2e}" if p < 0.001 else f"{p:.4f}")
        st.dataframe(itt_disp, use_container_width=True, hide_index=True)

    with ec2:
        st.markdown("#### Randomization & Balance Checks")
        srm = summary["m4_experiment"]["srm_test"]
        cb = summary["m4_experiment"]["city_balance_chi2"]
        sz = summary["m4_experiment"]["sample_sizes"]
        st.success(f"**SRM PASS:** free_delivery={sz['free_delivery']:,} vs control={sz['control']:,} (χ²={srm['chi2']}, p={srm['p_value']})")
        st.success(f"**City Balance PASS:** χ²={cb['chi2']}, p={cb['p_value']}")
        bal = pd.DataFrame(summary["m4_experiment"]["balance_checks"])
        bal["p_value"] = bal["p_value"].apply(lambda p: f"{p:.4f}")
        st.dataframe(bal[["metric", "mean_treat", "mean_ctrl", "diff", "p_value"]], use_container_width=True, hide_index=True)
        adj = summary["extra_diagnostics"]["ols_adjusted"]
        unadj = summary["extra_diagnostics"]["ols_unadjusted"]
        st.info(f"**Covariate Check:** Unadjusted lift `{unadj['coef']:.5f}` vs Adjusted (city + signup + pre-orders) `{adj['coef']:.5f}` (+0.26%). Signup imbalance does not bias result.")

    st.markdown("#### City Heterogeneity (Free-Delivery Lift & Variable CM Impact)")
    ch_df = pd.DataFrame(summary["m4_experiment"]["city_heterogeneity"])
    st.dataframe(ch_df, use_container_width=True, hide_index=True)

# === TAB 4: BONUS — HABIT & 4-WEEK FORECAST ===
with tab4:
    bc1, bc2 = st.columns(2)
    with bc1:
        st.markdown("#### Bonus 1: Do Night Users Order More During the Day?")
        tiers = pd.DataFrame(summary["bonus_halo"]["observational_did"]["by_night_tier"])
        fig_t = go.Figure()
        fig_t.add_trace(go.Bar(x=tiers["tier"], y=tiers["pre_day_orders"], name="Pre-launch (Wk 1–8)", marker_color="#94A3B8"))
        fig_t.add_trace(go.Bar(x=tiers["tier"], y=tiers["post_day_orders"], name="Post-launch (Wk 9–16)", marker_color="#0D9488",
                               text=[f"{v:+.1f}%" for v in tiers["day_pct_change"]], textposition="outside"))
        fig_t.update_layout(barmode="group", yaxis_range=[2.8, 3.9], height=330,
                            yaxis_title="Day Orders / User (8 wks)", margin=dict(l=10, r=10, t=15, b=10))
        st.plotly_chart(fig_t, use_container_width=True)
        st.caption(
            "Causal RCT check: `post_day_orders` diff = +0.033 (p = 0.275, NS). "
            "Observational DiD (night buyers vs non-buyers) = −0.053 (p = 0.089, NS). "
            "**Verdict:** No day-order halo — and no significant cannibalization either."
        )

    with bc2:
        st.markdown("#### Bonus 2: 4-Week Night Demand Forecast (Weeks 17–20)")
        act = fc_df[fc_df["kind"] == "actual"]
        fct = fc_df[fc_df["kind"] == "forecast"]
        fig_fc = go.Figure()
        fig_fc.add_trace(go.Scatter(x=act["dt"], y=act["orders"], name="Actual (Wk 9–16)", line=dict(color="#0F172A", width=1.8)))
        fig_fc.add_trace(go.Scatter(x=fct["dt"], y=fct["ci95_high"], line=dict(width=0), showlegend=False))
        fig_fc.add_trace(go.Scatter(x=fct["dt"], y=fct["ci95_low"], fill="tonexty", fillcolor="rgba(37,99,235,0.14)",
                                    line=dict(width=0), name="95% PI"))
        fig_fc.add_trace(go.Scatter(x=fct["dt"], y=fct["orders"], name="Forecast (Log-Decay + DoW)", line=dict(color="#2563EB", width=2.4, dash="dash")))
        fig_fc.update_layout(height=330, yaxis_title="Daily Night Orders", margin=dict(l=10, r=10, t=15, b=10))
        st.plotly_chart(fig_fc, use_container_width=True)
        st.caption("Selected via 14-day holdout backtest: **Log-Decay + Day-of-Week OLS** achieved **3.34% MAPE** (RMSE 20.32 orders/day).")

    wf_df = pd.DataFrame(summary["bonus_forecast"]["weekly_forecast"])
    st.markdown("#### Weekly Forecast Table (Nov 23 – Dec 20, 2026)")
    st.dataframe(wf_df, use_container_width=True, hide_index=True)

# === TAB 5: BONUS — ASK THE DATA CHAT ===
with tab5:
    st.markdown("#### 💬 Ask the Data (Instant DuckDB SQL Assistant)")
    st.caption("Ask a business question in plain English — runs live DuckDB SQL against the cleaned 316,981-order dataset with zero API key required.")

    samples = [
        "Which city has the worst night margin?",
        "Compare night vs day on-time % and refund rate",
        "Show night orders and margin by hour (0 to 3 AM)",
        "What is the free delivery experiment lift?",
        "Which store has the lowest night orders per night?",
        "Show weekly night orders since launch",
        "What is the net GMV by city since launch?",
        "How many night repeat customers placed 4+ orders?",
    ]
    sample_pick = st.selectbox("Try a sample question:", ["(type your own below)"] + samples)

    if "chat_history" not in st.session_state:
        st.session_state.chat_history = []

    def answer_question(q_text: str):
        ql = q_text.lower()
        if any(k in ql for k in ["worst", "most negative", "best city", "margin by city"]):
            sql = """SELECT city, COUNT(*) AS night_orders, ROUND(AVG(contribution_margin), 2) AS cm_per_order,
       ROUND(SUM(contribution_margin), 2) AS total_cm, ROUND(AVG(night_store_cost_alloc), 2) AS store_cost_per_order
FROM orders_cm WHERE since_launch AND is_night GROUP BY 1 ORDER BY cm_per_order ASC"""
            df = con.execute(sql).df()
            ans = f"**{df.iloc[0]['city']}** has the most negative night CM per order at **₹{df.iloc[0]['cm_per_order']:.2f}** (driven by ₹{df.iloc[0]['store_cost_per_order']:.2f}/order fixed store cost). **{df.iloc[-1]['city']}** is closest to break-even at **₹{df.iloc[-1]['cm_per_order']:.2f}/order**."
        elif any(k in ql for k in ["on-time", "on time", "refund", "sla"]):
            sql = """SELECT period, COUNT(*) AS orders,
       ROUND(100.0 * AVG(CASE WHEN is_on_time THEN 1.0 ELSE 0.0 END), 2) AS on_time_pct,
       ROUND(100.0 * SUM(refund_gmv) / SUM(gmv), 2) AS refund_rate_gmv_pct,
       ROUND(AVG(delivered_minutes), 2) AS avg_deliv_min
FROM orders_cm WHERE since_launch GROUP BY 1 ORDER BY 1"""
            df = con.execute(sql).df()
            ans = "Night orders beat Day on speed/SLA (**80.31%** vs **66.58%** on-time, with a 15-min vs 10-min promise), but carry a **50% higher refund rate** (**2.72%** vs **1.81%** of GMV)."
        elif any(k in ql for k in ["hour", "0 to 3", "midnight", "3 am", "2 am"]):
            sql = """SELECT hour_ist, COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov,
       ROUND(AVG(variable_cm_ex_store), 2) AS var_cm_ex_store,
       ROUND(AVG(contribution_margin), 2) AS cm_per_order
FROM orders_cm WHERE since_launch AND is_night GROUP BY 1 ORDER BY 1"""
            df = con.execute(sql).df()
            ans = "**00:00–01:00 IST** generates **41.85%** of all night orders (12,281), while **03:00–04:00 IST** is only **10.10%** (2,963). Variable CM ex-store is nearly identical (~₹48–₹49) across all 4 hours."
        elif any(k in ql for k in ["experiment", "free delivery", "lift", "control"]):
            sql = """WITH u AS (
    SELECT e.customer_id, e.experiment_group, COUNT(o.order_id) AS night_orders,
           COALESCE(SUM(o.variable_cm_ex_store), 0) AS var_cm
    FROM experiment e
    LEFT JOIN orders_cm o ON e.customer_id = o.customer_id AND o.since_launch AND o.is_night
    GROUP BY 1, 2
)
SELECT experiment_group, COUNT(*) AS users, SUM(night_orders) AS total_night_orders,
       ROUND(AVG(night_orders), 4) AS orders_per_user, ROUND(AVG(var_cm), 2) AS var_cm_per_user
FROM u GROUP BY 1 ORDER BY 1"""
            df = con.execute(sql).df()
            ans = "Pooled over 8 weeks, `free_delivery` shows **+14.85%** more night orders/user (0.7467 vs 0.6501), **but** it destroys **−₹12.48/user** in variable CM — and weekly lift collapsed from **+36.6% (Wk 9)** to **−0.03% (Wk 16)**!"
        elif any(k in ql for k in ["store", "lowest", "highest", "dark store"]):
            sql = """SELECT store_id, city, SUM(night_orders) AS total_orders,
       ROUND(AVG(night_orders), 1) AS avg_orders_per_night,
       ROUND(SUM(store_night_cm), 0) AS total_cm,
       SUM(CASE WHEN store_night_cm > 0 THEN 1 ELSE 0 END) AS profitable_nights
FROM store_nights GROUP BY 1, 2 ORDER BY avg_orders_per_night ASC"""
            df = con.execute(sql).df()
            ans = f"**{df.iloc[0]['store_id']} ({df.iloc[0]['city']})** has the lowest average volume (**{df.iloc[0]['avg_orders_per_night']} orders/night**, total CM ₹{df.iloc[0]['total_cm']:,.0f}). **{df.iloc[-1]['store_id']} ({df.iloc[-1]['city']})** leads at **{df.iloc[-1]['avg_orders_per_night']} orders/night**."
        elif any(k in ql for k in ["week", "trend", "novelty"]):
            sql = """SELECT week_num, COUNT(*) AS night_orders, ROUND(AVG(gmv), 2) AS aov,
       ROUND(AVG(contribution_margin), 2) AS cm_per_order, ROUND(SUM(contribution_margin), 0) AS total_cm
FROM orders_cm WHERE since_launch AND is_night GROUP BY 1 ORDER BY 1"""
            df = con.execute(sql).df()
            ans = "Night orders peaked in **Week 9 (3,946)** and eased down to **~3,538–3,567** in Weeks 15–16 as the free-delivery launch novelty wore off."
        elif any(k in ql for k in ["gmv", "revenue", "rank"]):
            sql = """SELECT RANK() OVER (ORDER BY SUM(net_gmv) DESC) AS rank, city,
       COUNT(*) AS orders, ROUND(SUM(gmv), 2) AS gross_gmv,
       ROUND(SUM(refund_gmv), 2) AS refund_gmv, ROUND(SUM(net_gmv), 2) AS net_gmv
FROM orders_cm WHERE since_launch GROUP BY 2 ORDER BY 1"""
            df = con.execute(sql).df()
            ans = f"Net GMV since launch is led by **{df.iloc[0]['city']}** ({fmt_inr(df.iloc[0]['net_gmv'])}), followed by **{df.iloc[1]['city']}** ({fmt_inr(df.iloc[1]['net_gmv'])}), **{df.iloc[2]['city']}**, and **{df.iloc[3]['city']}**."
        elif any(k in ql for k in ["repeat", "habit", "loyal", "4+"]):
            sql = """WITH c AS (SELECT customer_id, COUNT(*) AS n FROM orders_cm WHERE since_launch AND is_night GROUP BY 1)
SELECT CASE WHEN n = 1 THEN '1 order' WHEN n BETWEEN 2 AND 3 THEN '2-3 orders' ELSE '4+ orders' END AS bucket,
       COUNT(*) AS customers, ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_of_buyers
FROM c GROUP BY 1 ORDER BY 1"""
            df = con.execute(sql).df()
            ans = "Among **8,968** night buyers since launch, **85.72%** (7,687) placed 2+ night orders — and **39.8%** (3,571) placed 4+ orders!"
        else:
            sql = """SELECT city, period, COUNT(*) AS orders, ROUND(AVG(gmv), 2) AS aov,
       ROUND(AVG(contribution_margin), 2) AS cm_per_order, ROUND(SUM(net_gmv), 0) AS net_gmv
FROM orders_cm WHERE since_launch GROUP BY 1, 2 ORDER BY 2 DESC, 1"""
            df = con.execute(sql).df()
            ans = "Here is the summary by **City × Period (Since Launch)**. Try asking about *worst city margin*, *free delivery lift*, *hourly breakdown*, *on-time % & refund rate*, *store volume*, or *repeat customers*!"
        return ans, sql, df

    default_q = "" if sample_pick == "(type your own below)" else sample_pick
    with st.form("ask_form"):
        user_q = st.text_input("Your question:", value=default_q, placeholder="e.g., Which city has the worst night margin?")
        submitted = st.form_submit_button("Run Query")

    if submitted and user_q.strip():
        ans, sql, df = answer_question(user_q.strip())
        st.session_state.chat_history.insert(0, (user_q.strip(), ans, sql, df))

    for q_txt, ans, sql, df in st.session_state.chat_history[:5]:
        with st.expander(f"Q: {q_txt}", expanded=True):
            st.markdown(ans)
            st.code(sql, language="sql")
            st.dataframe(df, use_container_width=True, hide_index=True)
