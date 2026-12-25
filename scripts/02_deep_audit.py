import pandas as pd
import numpy as np
from pathlib import Path

RAW = Path(r"e:\ACCIOJOB\zippto-night-owl\data\raw")
orders = pd.read_csv(RAW / "orders.csv", dtype=str, keep_default_na=False)
customers = pd.read_csv(RAW / "customers.csv")
stores = pd.read_csv(RAW / "stores.csv")
riders = pd.read_csv(RAW / "riders.csv")
exp = pd.read_csv(RAW / "experiment_assignment.csv")

# Numeric conversions
for c in ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]:
    orders[c + "_n"] = pd.to_numeric(orders[c], errors="coerce")

# Parse timestamps to IST
is_utc = orders["source_system"] == "legacy_pos"
print("source_system=='legacy_pos' count:", is_utc.sum())
print("created_at.endswith('Z') count:", orders["created_at"].str.endswith("Z").sum())
print("Exact match between legacy_pos and endswith('Z'):", (is_utc == orders["created_at"].str.endswith("Z")).all())

ts_ist = pd.Series(pd.NaT, index=orders.index, dtype="datetime64[ns]")
ts_ist.loc[is_utc] = (
    pd.to_datetime(orders.loc[is_utc, "created_at"], utc=True)
    .dt.tz_convert("Asia/Kolkata")
    .dt.tz_localize(None)
)
ts_ist.loc[~is_utc] = pd.to_datetime(orders.loc[~is_utc, "created_at"])
orders["ts_ist"] = ts_ist
orders["hour_ist"] = orders["ts_ist"].dt.hour
orders["date_ist"] = orders["ts_ist"].dt.date

print("\n=== DATE RANGE (IST) ===")
print("Min ts_ist:", orders["ts_ist"].min())
print("Max ts_ist:", orders["ts_ist"].max())
print("Total unique days:", orders["date_ist"].nunique())
launch_dt = pd.Timestamp("2026-09-28 00:00:00")
print("Days before launch:", orders.loc[orders["ts_ist"] < launch_dt, "date_ist"].nunique())
print("Days since launch:", orders.loc[orders["ts_ist"] >= launch_dt, "date_ist"].nunique())
print("Min date since launch:", orders.loc[orders["ts_ist"] >= launch_dt, "date_ist"].min())
print("Max date since launch:", orders.loc[orders["ts_ist"] >= launch_dt, "date_ist"].max())

# Check duplicate order_id with same canonical IST timestamp
orders["order_id_dup_flag"] = orders.duplicated(subset=["order_id"], keep=False)
dups = orders[orders["order_id_dup_flag"]].copy()
print("\n=== DUPLICATE ORDER_ID CHECK (AFTER UTC->IST) ===")
print("Max ts_ist diff within any duplicate order_id (sec):",
      dups.groupby("order_id")["ts_ist"].apply(lambda s: (s.max() - s.min()).total_seconds()).max())
print("Any duplicate order_id with >2 copies?", (orders["order_id"].value_counts() > 2).sum())
print("Any duplicate test orders?", orders[orders["is_test"] == "True"]["order_id"].duplicated().sum())
print("Duplicate breakdown by (status, is_test):")
print(orders[orders.duplicated(subset=["order_id"], keep="first")].groupby(["status", "is_test"]).size())

# Deduplicate
city_map = {
    "bengaluru": "Bengaluru", "bangalore": "Bengaluru", "blr": "Bengaluru",
    "mumbai": "Mumbai", "bombay": "Mumbai",
    "gurugram": "Gurugram", "gurgaon": "Gurugram",
    "hyderabad": "Hyderabad", "hyd": "Hyderabad",
}
orders["city_clean"] = orders["city"].str.strip().str.lower().map(city_map)
print("\nUnmapped city values:", orders["city_clean"].isna().sum())

# Check city mismatch vs stores, riders, customers
dedup = orders.drop_duplicates(subset=["order_id"], keep="first").copy()
dedup_nt = dedup[dedup["is_test"] != "True"].copy()
m = (dedup_nt
     .merge(stores.rename(columns={"city": "store_city"}), on="store_id", how="left")
     .merge(riders.rename(columns={"city": "rider_city"}), on="rider_id", how="left")
     .merge(customers.rename(columns={"city": "cust_city"}), on="customer_id", how="left"))
print("\n=== CITY CONSISTENCY ACROSS TABLES ===")
print("city_clean != store_city:", (m["city_clean"] != m["store_city"]).sum())
print("city_clean != rider_city:", (m["city_clean"] != m["rider_city"]).sum())
print("city_clean != cust_city:", (m["city_clean"] != m["cust_city"]).sum())
print("store_city != cust_city:", (m["store_city"] != m["cust_city"]).sum())

# Verify UTC->IST conversion using operational signals!
deliv = m[m["status"] == "DELIVERED"].copy()
deliv["is_night_ist"] = deliv["hour_ist"].between(0, 3)
deliv["since_launch"] = deliv["ts_ist"] >= launch_dt
print("\n=== UTC->IST SANITY CHECK (using promised_minutes, NIGHT15, night_enabled, delivery_fee) ===")
print("By (source_system, is_night_ist, promised_minutes):")
print(deliv[deliv["since_launch"]].groupby(["source_system", "is_night_ist", "promised_minutes_n"]).size())
print("\nNIGHT15 promo vs is_night_ist:")
print(deliv[deliv["promo_code"] == "NIGHT15"].groupby(["source_system", "is_night_ist", "since_launch"]).size())
print("\nnight_enabled=False orders during night (IST):")
print(deliv[deliv["is_night_ist"]].groupby(["source_system", "night_enabled", "since_launch"]).size())
print("\nNight orders BEFORE launch (IST):")
print(deliv[(~deliv["since_launch"]) & (deliv["is_night_ist"])].shape[0])
print("Check if raw UTC timestamp wrongly looks like night when converted isn't:")
raw_hr = pd.to_datetime(deliv["created_at"].str.replace("Z", "", regex=False), format="mixed").dt.hour
print("  legacy_pos raw hour 0-3:", ((deliv["source_system"] == "legacy_pos") & raw_hr.between(0, 3)).sum())
print("  legacy_pos IST hour 0-3:", ((deliv["source_system"] == "legacy_pos") & deliv["is_night_ist"]).sum())
print("  legacy_pos shifted INTO night (IST 0-3, raw not 0-3):", ((deliv["source_system"] == "legacy_pos") & deliv["is_night_ist"] & ~raw_hr.between(0, 3)).sum())
print("  legacy_pos shifted OUT OF night (raw 0-3, IST not 0-3):", ((deliv["source_system"] == "legacy_pos") & ~deliv["is_night_ist"] & raw_hr.between(0, 3)).sum())
print("  legacy_pos raw hour 0-3 before launch vs after:", ((deliv["source_system"] == "legacy_pos") & (~deliv["since_launch"]) & raw_hr.between(0, 3)).sum())

# Inspect discount > gmv
dg = deliv[deliv["discount_n"] > deliv["gmv_n"]]
print(f"\n=== DISCOUNT > GMV ({len(dg)} rows) ===")
print(dg[["order_id", "gmv_n", "discount_n", "promo_code", "delivery_fee_n", "ts_ist", "city_clean"]].head(15).to_string())
print("promo_code counts in discount > gmv:", dg["promo_code"].value_counts().to_dict())
print("discount values in discount > gmv:", dg["discount_n"].value_counts().head(10).to_dict())
print("gmv min/max in discount > gmv:", dg["gmv_n"].min(), dg["gmv_n"].max())

# Check all promo code behaviors
print("\n=== PROMO CODE BEHAVIOR ===")
for pc in ["", "SAVE15", "NIGHT15"]:
    sub = deliv[deliv["promo_code"] == pc]
    ratio = sub["discount_n"] / sub["gmv_n"]
    print(f"  {pc or '(none)'}: n={len(sub):,}, disc min={sub['discount_n'].min()}, max={sub['discount_n'].max()}, median ratio={ratio.median():.4f}, disc>gmv={(sub['discount_n']>sub['gmv_n']).sum()}")

# Check discount==0 or >0 for non-promo
# Check REFUNDED vs parent DELIVERED
ref = dedup_nt[dedup_nt["status"] == "REFUNDED"].copy()
ref["parent_order_id"] = ref["order_id"].str.replace(r"-R$", "", regex=True)
rm = ref.merge(deliv[["order_id", "gmv_n", "ts_ist", "hour_ist", "is_night_ist", "since_launch", "city_clean", "store_id", "delivery_fee_n", "discount_n"]],
               left_on="parent_order_id", right_on="order_id", suffixes=("_ref", "_ord"))
print(f"\n=== REFUNDS MATCHED TO PARENT ORDERS ({len(rm):,}) ===")
rm["ref_ratio"] = (-rm["gmv_n_ref"]) / rm["gmv_n_ord"]
print("ref_ratio quantiles:", rm["ref_ratio"].quantile([0, 0.01, 0.1, 0.5, 0.9, 0.99, 1.0]).to_dict())
print("Refunds where ref_gmv == -order_gmv (within 0.01):", ((rm["gmv_n_ref"] + rm["gmv_n_ord"]).abs() < 0.01).sum())
print("Refunds where ts_ist differs from parent order:", (rm["ts_ist_ref"] != rm["ts_ist_ord"]).sum())
rm["diff_hours"] = (rm["ts_ist_ref"] - rm["ts_ist_ord"]).dt.total_seconds() / 3600.0
print("diff_hours quantiles:", rm["diff_hours"].quantile([0, 0.1, 0.5, 0.9, 1.0]).to_dict())
print("Refunds crossing day->night or night->day boundary:", (rm["hour_ist_ref"].between(0,3) != rm["is_night_ist"]).sum())
print("Refunds crossing launch boundary:", ((rm["ts_ist_ref"] >= launch_dt) != rm["since_launch"]).sum())
print("Refund delivery_fee unique:", rm["delivery_fee_n_ref"].unique())
print("Refund discount unique:", rm["discount_n_ref"].unique())

# Check delivery fee vs experiment group for night orders since launch
dexp = deliv.merge(exp, on="customer_id", how="left")
print("\n=== DELIVERY FEE vs EXPERIMENT GROUP (since launch) ===")
print(dexp[dexp["since_launch"]].groupby(["is_night_ist", "experiment_group", "delivery_fee_n"]).size())

# Check store-nights activity since launch
print("\n=== NIGHT STORE-NIGHTS SINCE LAUNCH ===")
night_stores = stores[stores["night_enabled"] == True]["store_id"].tolist()
night_dates = sorted(deliv[deliv["since_launch"]]["date_ist"].unique().tolist())
print(f"Night-enabled stores: {len(night_stores)}, Night dates since launch: {len(night_dates)}, Total store-nights: {len(night_stores)*len(night_dates)}")
night_deliv = deliv[deliv["since_launch"] & deliv["is_night_ist"]]
active_sn = night_deliv.groupby(["store_id", "date_ist"]).size()
print(f"Active store-nights (with >=1 order): {len(active_sn)}, Zero-order store-nights: {len(night_stores)*len(night_dates) - len(active_sn)}")
print("Orders per active store-night quantiles:", active_sn.quantile([0, 0.1, 0.25, 0.5, 0.75, 0.9, 1.0]).to_dict())
print("Orders by store (night since launch):")
print(night_deliv.groupby(["city_clean", "store_id"]).size())
print("Any night orders from night_enabled=False stores?", night_deliv[~night_deliv["store_id"].isin(night_stores)].shape[0])

# Check hourly distribution pre-launch vs post-launch
print("\n=== HOURLY ORDER COUNTS (PRE vs POST LAUNCH) ===")
hr_tbl = deliv.groupby(["hour_ist", "since_launch"]).size().unstack(fill_value=0)
print(hr_tbl.to_string())

# Check day-of-week & week numbering
print("\n=== WEEKLY ORDER COUNTS ===")
deliv["week_start"] = deliv["ts_ist"].dt.to_period("W-SUN").apply(lambda p: p.start_time.date())
deliv["week_num"] = ((deliv["ts_ist"] - pd.Timestamp("2026-08-03")).dt.days // 7) + 1
wk = deliv.groupby(["week_num", "week_start", "is_night_ist"]).size().unstack(fill_value=0)
print(wk.to_string())

print("\n=== INSPECT LAST DAY (2026-11-22 & 2026-11-23) ===")
last2 = deliv[deliv["date_ist"] >= pd.Timestamp("2026-11-22").date()]
print(last2.groupby(["date_ist", "hour_ist"]).size().unstack(fill_value=0).to_string())
print("\n=== INSPECT FIRST DAY (2026-08-03) & LAUNCH DAY (2026-09-28) ===")
first_l = deliv[deliv["date_ist"].isin([pd.Timestamp("2026-08-03").date(), pd.Timestamp("2026-09-27").date(), pd.Timestamp("2026-09-28").date(), pd.Timestamp("2026-09-29").date()])]
print(first_l.groupby(["date_ist", "hour_ist"]).size().unstack(fill_value=0).to_string())
print("\n=== CHECK IF NIGHT ORDERS EXIST ON ALL 56 vs 57 DATES ===")
print("Night orders by date_ist (first 5 & last 5):")
nd = deliv[deliv["is_night_ist"]].groupby("date_ist").size()
print("count of dates with night orders:", len(nd), "min date:", nd.index.min(), "max date:", nd.index.max())
print(nd.head(5))
print(nd.tail(5))

