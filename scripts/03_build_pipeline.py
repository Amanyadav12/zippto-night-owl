"""Build zippto.duckdb from raw CSVs using sql/01_clean_pipeline.sql and export parquet for dashboard."""
import os
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)

PROCESSED = ROOT / "data" / "processed"
PROCESSED.mkdir(parents=True, exist_ok=True)
DB_PATH = PROCESSED / "zippto.duckdb"
if DB_PATH.exists():
    DB_PATH.unlink()

con = duckdb.connect(str(DB_PATH))
sql = (ROOT / "sql" / "01_clean_pipeline.sql").read_text(encoding="utf-8")
con.execute(sql)

# Quick verification summary
print("=== PIPELINE ROW COUNT CHECK ===")
checks = [
    ("raw_orders", "SELECT COUNT(*) FROM raw_orders"),
    ("stg_orders_dedup", "SELECT COUNT(*) FROM stg_orders_dedup"),
    ("stg_orders_clean (no test)", "SELECT COUNT(*) FROM stg_orders_clean"),
    ("fct_refunds (unique refunded orders)", "SELECT COUNT(*) FROM fct_refunds"),
    ("fct_orders_delivered (all 16 wk)", "SELECT COUNT(*) FROM fct_orders_delivered"),
    ("fct_orders_delivered (since launch)", "SELECT COUNT(*) FROM fct_orders_delivered WHERE since_launch"),
    ("fct_orders_delivered (night)", "SELECT COUNT(*) FROM fct_orders_delivered WHERE since_launch AND is_night"),
    ("fct_store_nights (spine)", "SELECT COUNT(*) FROM fct_store_nights"),
    ("zero-order store-nights", "SELECT COUNT(*) FROM fct_store_nights WHERE night_orders = 0"),
    ("unknown cities", "SELECT COUNT(*) FROM stg_orders WHERE city = 'UNKNOWN'"),
    ("discount > gmv (clean deliv)", "SELECT COUNT(*) FROM fct_orders_cm WHERE discount > gmv"),
    ("night orders from non-night stores", "SELECT COUNT(*) FROM fct_orders_cm WHERE is_night AND NOT night_enabled"),
    ("refunds sum match check", "SELECT COUNT(*) FROM fct_refunds r LEFT JOIN fct_orders_delivered o ON r.parent_order_id = o.order_id WHERE o.order_id IS NULL"),
]
for label, q in checks:
    val = con.execute(q).fetchone()[0]
    print(f"  {label:40s}: {val:,}")

# Verify SUM(night_store_cost_alloc) == SUM(fixed_night_store_cost)
s1 = float(con.execute("SELECT ROUND(SUM(night_store_cost_alloc), 2) FROM fct_orders_cm WHERE since_launch AND is_night").fetchone()[0])
s2 = float(con.execute("SELECT ROUND(SUM(fixed_night_store_cost), 2) FROM fct_store_nights").fetchone()[0])
print(f"\nStore cost conservation: allocated={s1:,.2f} vs spine={s2:,.2f} (diff={s1-s2:.4f})")

# Export parquet files for fast Streamlit dashboard
con.execute(f"COPY fct_orders_cm TO '{(PROCESSED / 'orders_cm.parquet').as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")
con.execute(f"COPY fct_store_nights TO '{(PROCESSED / 'store_nights.parquet').as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")
con.execute(f"COPY dim_experiment TO '{(PROCESSED / 'experiment.parquet').as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")
con.execute(f"COPY dim_customers TO '{(PROCESSED / 'customers.parquet').as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")
con.execute(f"COPY dim_stores TO '{(PROCESSED / 'stores.parquet').as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)")

print("\nExported parquet files:")
for p in sorted(PROCESSED.glob("*.parquet")):
    print(f"  {p.name}: {p.stat().st_size / 1e6:.2f} MB")

con.close()
print("Done!")
