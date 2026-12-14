import shutil
import sqlite3
from pathlib import Path

import pandas as pd

SQL_PATH = Path("olist_dw_backupp.sql")
OUTPUT_DIR = Path("powerbi_data")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

TABLES = [
    "fact_orders",
    "fact_order_items",
    "dim_customers",
    "dim_products",
    "dim_sellers",
    "dim_date",
]

STAGE5_FILES = [
    "stage5_model_metrics.csv",
    "stage5_late_predictions.csv",
    "stage5_rfm_segments.csv",
]


def main():
    conn = sqlite3.connect(":memory:")
    with SQL_PATH.open("r", encoding="utf-8") as f:
        conn.executescript(f.read())

    for table in TABLES:
        df = pd.read_sql_query(f"SELECT * FROM {table}", conn)
        out_path = OUTPUT_DIR / f"{table}.csv"
        df.to_csv(out_path, index=False)
        print(f"Exported {table} ({len(df)} rows) -> {out_path}")

    conn.close()

    for filename in STAGE5_FILES:
        src = Path(filename)
        if src.exists():
            shutil.copy2(src, OUTPUT_DIR / filename)
            print(f"Copied {filename} -> {OUTPUT_DIR / filename}")
        else:
            print(f"Skipped (not found): {filename}")


if __name__ == "__main__":
    main()