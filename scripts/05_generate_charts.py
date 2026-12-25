"""Generate publication-grade matplotlib charts for the Zippto Night Owl PDF report."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick

ROOT = Path(__file__).resolve().parents[1]
CHARTS = ROOT / "report" / "charts"
CHARTS.mkdir(parents=True, exist_ok=True)
summary = json.loads((ROOT / "results" / "analysis_summary.json").read_text(encoding="utf-8"))
fc_df = pd.read_csv(ROOT / "results" / "night_demand_forecast.csv", parse_dates=["dt"])

# Clean editorial palette
NAVY = "#0F172A"
SLATE = "#475569"
LIGHT = "#CBD5E1"
BG = "#FFFFFF"
BLUE = "#2563EB"
TEAL = "#0D9488"
AMBER = "#D97706"
RED = "#DC2626"
GREEN = "#16A34A"
PURPLE = "#7C3AED"

plt.rcParams.update({
    "figure.facecolor": BG,
    "axes.facecolor": BG,
    "axes.edgecolor": "#E2E8F0",
    "axes.spines.top": False,
    "axes.spines.right": False,
    "axes.grid": True,
    "grid.color": "#F1F5F9",
    "grid.linewidth": 0.9,
    "font.family": "DejaVu Sans",
    "font.size": 9.5,
    "axes.titlesize": 11.5,
    "axes.titleweight": "bold",
    "axes.titlecolor": NAVY,
    "axes.labelsize": 9.5,
    "axes.labelcolor": SLATE,
    "xtick.color": SLATE,
    "ytick.color": SLATE,
})

# -----------------------------------------------------------------------------
# Chart 1: Contribution Margin Bridge — Night vs Day (INR / order)
# -----------------------------------------------------------------------------
q6 = {r["period"]: r for r in summary["m3_twelve_questions"]["q6"]}
fig, axes = plt.subplots(1, 2, figsize=(10.2, 4.1), sharey=True)
for ax, period, accent in [(axes[0], "Night", RED), (axes[1], "Day", GREEN)]:
    r = q6[period]
    labels = ["GM on\nGoods", "Delivery\nFee", "Rider\nCost", "Pack-\naging", "Night\nStore", "CM /\nOrder"]
    vals = [r["gross_margin_goods_per_order"], r["delivery_fee_per_order"],
            -r["rider_cost_per_order"], -r["packaging_per_order"], -r["night_store_cost_per_order"], r["cm_per_order"]]
    bottoms, heights, colors = [], [], []
    running = 0.0
    for i, v in enumerate(vals):
        if i < 5:
            if v >= 0:
                bottoms.append(running)
                heights.append(v)
                colors.append(TEAL if i == 0 else BLUE)
            else:
                bottoms.append(running + v)
                heights.append(-v)
                colors.append("#EF4444" if i == 4 else "#F59E0B")
            running += v
        else:
            bottoms.append(min(0, v))
            heights.append(abs(v))
            colors.append(GREEN if v >= 0 else RED)
    x = np.arange(len(labels))
    bars = ax.bar(x, heights, bottom=bottoms, color=colors, width=0.62, edgecolor="white", linewidth=0.8, zorder=3)
    ax.axhline(0, color=NAVY, linewidth=0.9, zorder=2)
    for i, (b, h, v) in enumerate(zip(bottoms, heights, vals)):
        y_pos = b + h + 3 if v >= 0 else b - 4
        va = "bottom" if v >= 0 else "top"
        if abs(v) < 0.05:
            txt = "₹0.0"
        elif i in (1, 2, 3, 4, 5):
            txt = f"₹{v:+.1f}"
        else:
            txt = f"₹{v:.1f}"
        ax.text(x[i], y_pos, txt, ha="center", va=va, fontsize=8.0, fontweight="bold" if i == 5 else "normal", color=NAVY)
    ax.set_xticks(x)
    ax.set_xticklabels(labels, fontsize=8.2)
    ax.set_title(f"{period} Orders (n = {r['orders']:,})", pad=10)
    if period == "Night":
        ax.set_ylabel("INR per Delivered Order")
axes[0].set_ylim(-48, 165)
fig.suptitle("Unit Economics Bridge: Contribution Margin per Order (Since Launch, Wk 9–16)", fontsize=12.5, fontweight="bold", color=NAVY, y=1.01)
plt.tight_layout()
fig.savefig(CHARTS / "01_cm_bridge_night_vs_day.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# -----------------------------------------------------------------------------
# Chart 2: City Night Unit Economics — Orders/Store-Night vs Break-Even
# -----------------------------------------------------------------------------
cf = pd.DataFrame(summary["extra_diagnostics"]["counterfactual_25fee_by_city"])
q7 = pd.DataFrame(summary["m3_twelve_questions"]["q7"]).set_index("city")
cf["actual_cm_per_order"] = cf["city"].map(q7["cm_per_night_order"])
cf = cf.sort_values("opsn_8wk_avg", ascending=True)

fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.2, 3.85))
y = np.arange(len(cf))
ax1.barh(y - 0.17, cf["opsn_8wk_avg"], height=0.33, color=BLUE, label="8-wk avg (50% free deliv.)")
ax1.barh(y + 0.17, cf["opsn_wk15_16"], height=0.33, color=SLATE, alpha=0.85, label="Wk 15–16 steady state")
ax1.axvline(37.1, color=RED, linestyle="--", linewidth=1.6, label="Break-even @ ₹25 fee (37.1)")
ax1.axvline(61.7, color=AMBER, linestyle=":", linewidth=1.4, label="Break-even @ ₹0 fee (61.7)")
for i, row in cf.reset_index(drop=True).iterrows():
    ax1.text(row["opsn_8wk_avg"] + 0.8, i - 0.17, f"{row['opsn_8wk_avg']:.1f}", va="center", fontsize=8, color=NAVY, fontweight="bold")
ax1.set_yticks(y)
ax1.set_yticklabels(cf["city"])
ax1.set_xlabel("Orders per Store-Night")
ax1.set_title("Store-Night Utilization vs Break-Even")
ax1.set_xlim(0, 68)
ax1.legend(loc="lower right", fontsize=7.5, frameon=True, facecolor="white", edgecolor="#E2E8F0")

# Right: Actual 8-wk CM vs Counterfactual 8-wk CM (at ₹25 fee, 4 stores)
actual_tot = cf["city"].map(q7["total_night_cm"]) / 1e5
cf_4s = cf["cf_8wk_cm_wk15_16_rate_4stores"] / 1e5
cf_2s = cf["cf_8wk_cm_2stores_15pct_loss"] / 1e5
ax2.barh(y - 0.22, actual_tot, height=0.21, color=RED, alpha=0.85, label="Actual (50% free, 4 stores)")
ax2.barh(y, cf_4s, height=0.21, color=BLUE, label="₹25 fee, 4 stores (Wk 15–16 rate)")
ax2.barh(y + 0.22, cf_2s, height=0.21, color=TEAL, label="₹25 fee, 2 stores (−15% vol.)")
ax2.axvline(0, color=NAVY, linewidth=0.9)
ax2.set_yticks(y)
ax2.set_yticklabels(cf["city"])
ax2.set_xlabel("8-Week Night Contribution Margin (₹ Lakhs)")
ax2.set_title("Path to Profitable Nights by City")
ax2.legend(loc="upper center", bbox_to_anchor=(0.48, -0.22), ncol=1, fontsize=7.5, frameon=True, facecolor="white", edgecolor="#E2E8F0")
plt.tight_layout()
fig.savefig(CHARTS / "02_city_breakeven_counterfactual.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# -----------------------------------------------------------------------------
# Chart 3: Weekly Novelty Effect (THE Hero Chart!)
# -----------------------------------------------------------------------------
wk = pd.DataFrame(summary["m4_experiment"]["weekly_novelty"])
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.4, 3.95))

# Left: Orders per user by week
ax1.plot(wk["week_num"], wk["mean_treat"], marker="o", color=BLUE, linewidth=2.2, label="Free Delivery (n=21,098)")
ax1.plot(wk["week_num"], wk["mean_ctrl"], marker="s", color=SLATE, linewidth=2.0, linestyle="--", label="Control — ₹25 fee (n=20,902)")
ax1.set_title("Night Orders per Assigned User by Week")
ax1.set_xlabel("Week Number (Launch = Week 9)")
ax1.set_ylabel("Orders / Assigned User")
ax1.set_xticks(wk["week_num"])
ax1.set_ylim(0.065, 0.120)
ax1.legend(loc="upper right", fontsize=8.2, frameon=True, facecolor="white")
ax1.annotate("Launch spike\n+36.6%", xy=(9, 0.1084), xytext=(9.4, 0.114),
             fontsize=8, fontweight="bold", color=BLUE, arrowprops=dict(arrowstyle="->", color=BLUE, lw=0.9))
ax1.annotate("Converged!\n−0.03%", xy=(16, 0.0842), xytext=(14.4, 0.071),
             fontsize=8, fontweight="bold", color=RED, arrowprops=dict(arrowstyle="->", color=RED, lw=0.9))

# Right: % Lift with 95% CI
yerr_low = wk["lift_pct"] - wk["lift_ci_low_pct"]
yerr_high = wk["lift_ci_high_pct"] - wk["lift_pct"]
bar_colors = [BLUE if lo > 0 else "#94A3B8" for lo in wk["lift_ci_low_pct"]]
ax2.bar(wk["week_num"], wk["lift_pct"], color=bar_colors, width=0.58, alpha=0.85, zorder=3)
ax2.errorbar(wk["week_num"], wk["lift_pct"], yerr=[yerr_low, yerr_high], fmt="none", ecolor=NAVY, elinewidth=1.2, capsize=3.5, zorder=4)
# Trend line
z = np.polyfit(wk["week_num"], wk["lift_pct"], 1)
ax2.plot(wk["week_num"], np.polyval(z, wk["week_num"]), color=RED, linestyle="--", linewidth=1.5, label=f"Trend: {z[0]:.2f} pp/wk (p=0.002)")
ax2.axhline(0, color=NAVY, linewidth=0.9)
ax2.axhline(14.85, color=AMBER, linestyle=":", linewidth=1.2, label="8-wk pooled lift (+14.85%)")
for _, row in wk.iterrows():
    lbl = f"{row['lift_pct']:+.2f}%" if abs(row["lift_pct"]) < 0.5 else f"{row['lift_pct']:+.1f}%"
    ax2.text(row["week_num"], row["lift_ci_high_pct"] + 1.5, lbl, ha="center", fontsize=7.4, fontweight="bold", color=NAVY)
ax2.set_title("Weekly Lift (%) with 95% CI — Novelty Decay")
ax2.set_xlabel("Week Number")
ax2.set_ylabel("Order Lift vs Control (%)")
ax2.set_xticks(wk["week_num"])
ax2.set_ylim(-14, 58)
ax2.legend(loc="upper right", fontsize=7.7, frameon=True, facecolor="white")
plt.tight_layout()
fig.savefig(CHARTS / "03_experiment_novelty_effect.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# -----------------------------------------------------------------------------
# Chart 4: Hour-Band Contribution Margin & Order Volume
# -----------------------------------------------------------------------------
hb = pd.DataFrame(summary["m2_unit_economics"]["by_hour_band"])
fig, ax1 = plt.subplots(figsize=(9.5, 3.8))
x = np.arange(len(hb))
colors = [RED if v < 0 else TEAL for v in hb["cm_per_order"]]
ax1.bar(x, hb["cm_per_order"], color=colors, width=0.56, zorder=3, label="CM / Order (₹)")
ax1.axhline(0, color=NAVY, linewidth=0.9)
for i, row in hb.iterrows():
    ypos = row["cm_per_order"] + (3 if row["cm_per_order"] >= 0 else -4)
    va = "bottom" if row["cm_per_order"] >= 0 else "top"
    ax1.text(i, ypos, f"₹{row['cm_per_order']:+.1f}\n({row['orders']:,})", ha="center", va=va, fontsize=8, fontweight="bold", color=NAVY)
ax1.set_xticks(x)
ax1.set_xticklabels(hb["hour_band"], fontsize=8.8)
ax1.set_ylabel("Contribution Margin per Order (₹)")
ax1.set_ylim(-45, 130)
ax1.set_title("Contribution Margin per Order by Hour Band (Since Launch, Wk 9–16)", pad=10)
plt.tight_layout()
fig.savefig(CHARTS / "04_cm_by_hour_band.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# -----------------------------------------------------------------------------
# Chart 5: Experiment City Heterogeneity + Day-Order Halo Check
# -----------------------------------------------------------------------------
ch = pd.DataFrame(summary["m4_experiment"]["city_heterogeneity"])
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.2, 3.7))

y = np.arange(len(ch))
ax1.errorbar(ch["lift_pct"], y,
             xerr=[ch["lift_pct"] - ch["lift_ci_low_pct"], ch["lift_ci_high_pct"] - ch["lift_pct"]],
             fmt="o", color=BLUE, ecolor=NAVY, elinewidth=1.4, capsize=4, markersize=7, zorder=3)
ax1.axvline(0, color=RED, linestyle="--", linewidth=1.1)
ax1.axvline(14.85, color=AMBER, linestyle=":", linewidth=1.2, label="Overall (+14.85%)")
for i, r in ch.iterrows():
    ax1.text(r["lift_pct"], i + 0.18, f"{r['lift_pct']:+.1f}%", ha="center", fontsize=8, fontweight="bold", color=NAVY)
ax1.set_yticks(y)
ax1.set_yticklabels(ch["city"])
ax1.set_xlabel("Night Orders / User Lift (%) with 95% CI")
ax1.set_title("Free-Delivery Lift by City (Pooled 8 Weeks)")
ax1.set_ylim(-0.6, len(ch) - 0.3)
ax1.legend(loc="lower right", fontsize=8, frameon=True, facecolor="white")

# Right: Bonus 1 — Day orders per user by night-order tier (pre vs post launch)
tiers = pd.DataFrame(summary["bonus_halo"]["observational_did"]["by_night_tier"])
xt = np.arange(len(tiers))
ax2.bar(xt - 0.18, tiers["pre_day_orders"], width=0.35, color="#94A3B8", label="Pre-launch (Wk 1–8)")
ax2.bar(xt + 0.18, tiers["post_day_orders"], width=0.35, color=TEAL, label="Post-launch (Wk 9–16)")
for i, r in tiers.iterrows():
    ax2.text(i + 0.18, r["post_day_orders"] + 0.05, f"{r['day_pct_change']:+.1f}%", ha="center", fontsize=7.6, fontweight="bold", color=NAVY)
ax2.set_xticks(xt)
ax2.set_xticklabels(tiers["tier"], fontsize=8.0, rotation=12)
ax2.set_ylabel("Day Orders per User (8-week total)")
ax2.set_ylim(2.8, 3.85)
ax2.set_title("Day Orders by Night-Buyer Tier (No Halo Effect)")
ax2.legend(loc="upper right", fontsize=7.8, frameon=True, facecolor="white")
plt.tight_layout()
fig.savefig(CHARTS / "05_city_heterogeneity_and_halo.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# -----------------------------------------------------------------------------
# Chart 6: Bonus 2 — 4-Week Daily Night Demand Forecast (Log-Decay + DoW)
# -----------------------------------------------------------------------------
act = fc_df[fc_df["kind"] == "actual"]
fct = fc_df[fc_df["kind"] == "forecast"]
fig, ax = plt.subplots(figsize=(10.2, 3.75))
ax.plot(act["dt"], act["orders"], color=NAVY, linewidth=1.4, label="Actual Night Orders (Wk 9–16)")
ax.plot(fct["dt"], fct["orders"], color=BLUE, linewidth=2.0, linestyle="--", label="Forecast: Log-Decay + DoW (Wk 17–20)")
ax.fill_between(fct["dt"], fct["ci95_low"], fct["ci95_high"], color=BLUE, alpha=0.14, label="95% Prediction Interval")
ax.fill_between(fct["dt"], fct["ci80_low"], fct["ci80_high"], color=BLUE, alpha=0.25, label="80% Prediction Interval")
ax.axvline(pd.Timestamp("2026-11-22 12:00"), color=RED, linestyle=":", linewidth=1.3)
ax.text(pd.Timestamp("2026-11-23"), 642, "Forecast Horizon →\n14-day MAPE: 3.34%", fontsize=8, fontweight="bold", color=BLUE, va="top")
ax.set_ylabel("Daily Night Orders (All 4 Cities)")
ax.set_title("4-Week Night Demand Forecast (Nov 23 – Dec 20, 2026)")
ax.set_ylim(380, 665)
ax.legend(loc="lower left", fontsize=8, frameon=True, facecolor="white", ncol=2)
plt.xticks(rotation=20, ha="right", fontsize=8.2)
plt.tight_layout()
fig.savefig(CHARTS / "06_night_demand_forecast.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# -----------------------------------------------------------------------------
# Chart 7: M1 Data Quality — Raw-to-Clean Waterfall & UTC Impact
# -----------------------------------------------------------------------------
wf = pd.DataFrame(summary["m1_data_quality"]["waterfall"])
fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.2, 3.5))
steps = ["Raw\nRows", "Dedup\norder_id", "Remove\nQA Test", "Remove\nCancelled", "Remove\nRefund Rows", "Delivered\n(16 Wks)"]
vals_wf = [340249, -3702, -900, -8661, -10005, 316981]
# Note: 335647 - 316981 = 18666 = 8661 cancelled + 10005 refunded!
bot = [0, 336547, 335647, 326986, 316981, 0]
hts = [340249, 3702, 900, 8661, 10005, 316981]
cls = [SLATE, AMBER, PURPLE, "#F87171", RED, TEAL]
xw = np.arange(len(steps))
ax1.bar(xw, [h/1000 for h in hts], bottom=[b/1000 for b in bot], color=cls, width=0.6, zorder=3)
for i, (b, h, v) in enumerate(zip(bot, hts, vals_wf)):
    txt = f"{v/1000:.1f}k" if i in (0, 5) else f"{v:,}"
    y_t = (b + h)/1000 + 8 if i in (0, 5) else (b)/1000 - 12
    va = "bottom" if i in (0, 5) else "top"
    ax1.text(i, y_t, txt, ha="center", va=va, fontsize=7.6, fontweight="bold", color=NAVY)
ax1.set_xticks(xw)
ax1.set_xticklabels(steps, fontsize=8.0)
ax1.set_ylabel("Rows (Thousands)")
ax1.set_ylim(0, 390)
ax1.set_title("Cleaning Pipeline Row Waterfall")

# Right: UTC misclassification impact
tz = summary["m1_data_quality"]["tz_impact"]
cats = ["Real Night\nMisread as Day", "Day Misread\nas Night", "Pre-Launch False\nNight Orders"]
tz_vals = [tz["false_day_if_unconverted"], tz["false_night_if_unconverted"], tz["false_prelaunch_night_if_unconverted"]]
xtz = np.arange(len(cats))
ax2.bar(xtz, tz_vals, color=[RED, AMBER, PURPLE], width=0.52, zorder=3)
for i, v in enumerate(tz_vals):
    ax2.text(i, v + 220, f"{int(round(v)):,}", ha="center", fontsize=8.8, fontweight="bold", color=NAVY)
ax2.set_xticks(xtz)
ax2.set_xticklabels(cats, fontsize=8.3)
ax2.set_ylabel("Affected Delivered Orders")
ax2.set_ylim(0, 10800)
ax2.set_title("Impact of Unconverted UTC Timestamps")
plt.tight_layout()
fig.savefig(CHARTS / "07_data_quality_waterfall_tz.png", dpi=200, bbox_inches="tight")
plt.close(fig)

print(f"Generated {len(list(CHARTS.glob('*.png')))} charts in {CHARTS}")
