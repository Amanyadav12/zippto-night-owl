import json
from pathlib import Path
import pandas as pd
import numpy as np

RAW = Path(r"e:\ACCIOJOB\zippto-night-owl\data\raw")

orders = pd.read_csv(RAW / "orders.csv", dtype=str, keep_default_na=False)
customers = pd.read_csv(RAW / "customers.csv", dtype=str, keep_default_na=False)
stores = pd.read_csv(RAW / "stores.csv", dtype=str, keep_default_na=False)
riders = pd.read_csv(RAW / "riders.csv", dtype=str, keep_default_na=False)
exp = pd.read_csv(RAW / "experiment_assignment.csv", dtype=str, keep_default_na=False)
cost_rider = pd.read_csv(RAW / "cost_rider_by_hour.csv")
cost_sheet = json.loads((RAW / "cost_sheet.json").read_text())

print("=== ROW COUNTS ===")
for name, df in [("orders", orders), ("customers", customers), ("stores", stores), ("riders", riders), ("experiment", exp)]:
    print(f"{name}: {len(df):,} rows, cols={list(df.columns)}")

print("\n=== ORDERS MISSING / EMPTY ===")
for col in orders.columns:
    empties = (orders[col].str.strip() == "").sum()
    print(f"  {col}: {empties:,} empty")

print("\n=== SOURCE SYSTEM vs TIMESTAMP FORMAT ===")
orders["has_Z"] = orders["created_at"].str.endswith("Z")
orders["has_T"] = orders["created_at"].str.contains("T", regex=False)
orders["has_plus"] = orders["created_at"].str.contains("+", regex=False)
orders["has_tz_minus"] = orders["created_at"].str.match(r".*T.*-\d\d:?\d\d$")
print(orders.groupby(["source_system", "has_Z", "has_T", "has_plus", "has_tz_minus"]).size())
print("\nSample created_at by source_system:")
for ss in orders["source_system"].unique():
    print(f"  {ss}:", orders.loc[orders["source_system"] == ss, "created_at"].head(5).tolist())
    # Check unusual patterns
    sub = orders.loc[orders["source_system"] == ss, "created_at"]
    non_std = sub[~sub.str.match(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}Z?$")]
    print(f"    non-standard patterns ({len(non_std)}):", non_std.head(10).tolist())

print("\n=== CITY RAW VALUES ===")
print("orders.city:")
print(orders["city"].value_counts(dropna=False).to_dict())
print("customers.city:", customers["city"].value_counts(dropna=False).to_dict())
print("stores.city:", stores["city"].value_counts(dropna=False).to_dict())
print("riders.city:", riders["city"].value_counts(dropna=False).to_dict())

print("\n=== STATUS & IS_TEST ===")
print(orders.groupby(["status", "is_test"]).size())

print("\n=== PROMO CODES ===")
print(orders["promo_code"].value_counts(dropna=False).to_dict())

print("\n=== DUPLICATES ===")
print("Exact full-row duplicates:", orders.duplicated().sum())
print("Duplicate order_id (all statuses):", orders.duplicated(subset=["order_id"]).sum())
print("Duplicate order_id by status:")
print(orders[orders.duplicated(subset=["order_id"], keep=False)].groupby("status")["order_id"].agg(["count", "nunique"]))
# Check if duplicate order_ids ever differ in any column
dup_ids = orders[orders.duplicated(subset=["order_id"], keep=False)]["order_id"].unique()
diff_cols = {}
dup_df = orders[orders["order_id"].isin(dup_ids)]
for col in orders.columns:
    if col in ("order_id", "has_Z", "has_T", "has_plus", "has_tz_minus"):
        continue
    n_diff = (dup_df.groupby("order_id")[col].nunique() > 1).sum()
    if n_diff > 0:
        diff_cols[col] = int(n_diff)
print("Columns differing within duplicate order_id groups:", diff_cols)
if diff_cols:
    for col in diff_cols:
        ex_id = dup_df.groupby("order_id")[col].nunique()
        ex_id = ex_id[ex_id > 1].index[:2].tolist()
        print(f"  Example diff on {col}:")
        print(dup_df[dup_df["order_id"].isin(ex_id)].sort_values("order_id")[["order_id", "status", "city", "created_at", "source_system", "gmv", "discount", "delivery_fee", "is_test"]].to_string())

print("\n=== REFUND ROWS CHECK ===")
ref = orders[orders["status"] == "REFUNDED"].copy()
print("Refund count:", len(ref))
print("Refund order_id ends with -R:", ref["order_id"].str.endswith("-R").sum())
print("Non-refund order_id ends with -R:", orders[(orders["status"] != "REFUNDED") & (orders["order_id"].str.endswith("-R"))].shape[0])
ref_base_ids = set(ref["order_id"].str.replace(r"-R$", "", regex=True))
deliv_ids = set(orders[orders["status"] == "DELIVERED"]["order_id"])
print("Refunds matching a DELIVERED order:", len(ref_base_ids & deliv_ids))
print("Refunds NOT matching a DELIVERED order:", len(ref_base_ids - deliv_ids))
orphan_ids = list(ref_base_ids - deliv_ids)[:10]
if orphan_ids:
    print("  Sample unmatched refund base IDs:", orphan_ids)
    print(orders[orders["order_id"].isin(orphan_ids + [x + "-R" for x in orphan_ids])][["order_id", "status", "gmv", "is_test", "created_at"]].to_string())

print("\n=== NUMERIC RANGES ===")
for col in ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]:
    s = pd.to_numeric(orders[col], errors="coerce")
    bad = s.isna() & (orders[col].str.strip() != "")
    print(f"  {col}: non-numeric={bad.sum()}, null={s.isna().sum()}, min={s.min()}, p1={s.quantile(0.01):.2f}, p50={s.median():.2f}, p99={s.quantile(0.99):.2f}, max={s.max()}")

deliv = orders[orders["status"] == "DELIVERED"].copy()
for col in ["gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes"]:
    deliv[col + "_n"] = pd.to_numeric(deliv[col], errors="coerce")
print("\nDelivered anomalies:")
print("  gmv <= 0:", (deliv["gmv_n"] <= 0).sum())
print("  gmv > 5000:", (deliv["gmv_n"] > 5000).sum())
print("  gmv > 10000:", (deliv["gmv_n"] > 10000).sum())
print("  discount < 0:", (deliv["discount_n"] < 0).sum())
print("  discount > gmv:", (deliv["discount_n"] > deliv["gmv_n"]).sum())
print("  delivery_fee < 0:", (deliv["delivery_fee_n"] < 0).sum())
print("  delivery_fee unique:", sorted(deliv["delivery_fee_n"].dropna().unique().tolist()))
print("  promised_minutes unique:", sorted(deliv["promised_minutes_n"].dropna().unique().tolist()))
print("  delivered_minutes <= 0:", (deliv["delivered_minutes_n"] <= 0).sum())
print("  delivered_minutes isna:", deliv["delivered_minutes_n"].isna().sum())
print("  delivered_minutes > 60:", (deliv["delivered_minutes_n"] > 60).sum())

print("\nNon-delivered non-refunded rows:")
other = orders[~orders["status"].isin(["DELIVERED", "REFUNDED"])]
print(other["status"].value_counts())
print(other.head(5)[["order_id", "status", "gmv", "discount", "delivery_fee", "promised_minutes", "delivered_minutes", "is_test"]].to_string())

print("\n=== TEST ORDERS DETAILS ===")
test_df = orders[orders["is_test"].str.lower() == "true"]
print("is_test == True count:", len(test_df))
print(test_df["status"].value_counts())
print("Test customer_ids sample:", test_df["customer_id"].value_counts().head(10).to_dict())
print("Test order_ids matching non-test pattern?", test_df.head(5)[["order_id", "customer_id", "store_id", "city", "created_at", "gmv", "is_test"]].to_string())
# Also check for customer_ids NOT in customers.csv or looking like TEST
print("customer_ids containing 'TEST' (case-insens):", orders["customer_id"].str.contains("TEST", case=False).sum())
print("order_ids containing 'TEST' (case-insens):", orders["order_id"].str.contains("TEST", case=False).sum())

print("\n=== REFERENTIAL INTEGRITY ===")
print("orders.customer_id not in customers:", (~orders["customer_id"].isin(customers["customer_id"])).sum())
print("  (non-test) orders.customer_id not in customers:", (~orders[orders["is_test"].str.lower() != "true"]["customer_id"].isin(customers["customer_id"])).sum())
print("orders.customer_id not in experiment:", (~orders["customer_id"].isin(exp["customer_id"])).sum())
print("customers not in experiment:", (~customers["customer_id"].isin(exp["customer_id"])).sum())
print("experiment duplicate customer_id:", exp.duplicated(subset=["customer_id"]).sum())
print("customers duplicate customer_id:", customers.duplicated(subset=["customer_id"]).sum())
print("orders.store_id not in stores:", (~orders["store_id"].isin(stores["store_id"])).sum())
print("orders.rider_id not in riders:", (~orders["rider_id"].isin(riders["rider_id"])).sum())
print("experiment_group values:", exp["experiment_group"].value_counts(dropna=False).to_dict())
print("experiment assigned_at values:", exp["assigned_at"].value_counts(dropna=False).to_dict())

print("\n=== NEGATIVE/EXTREME GMV SAMPLES ===")
if (deliv["gmv_n"] <= 0).sum() > 0:
    print("gmv <= 0:", deliv[deliv["gmv_n"] <= 0][["order_id", "status", "gmv", "is_test"]].head(5).to_string())
if (deliv["gmv_n"] > 5000).sum() > 0:
    print("top 10 gmv:", deliv.nlargest(10, "gmv_n")[["order_id", "customer_id", "city", "gmv", "discount", "promo_code", "is_test"]].to_string())
