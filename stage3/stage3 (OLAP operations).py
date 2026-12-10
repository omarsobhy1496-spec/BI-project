"""
Stage 3: OLAP Operations (Slice, Dice, Pivot) in Python
Data Source: olist_dw_backupp.sql (Star Schema Data Warehouse)

How to run:
1. Put this script in the same folder as 'olist_dw_backupp.sql' (or update SQL_FILE_PATH below).
2. Make sure pandas is installed: pip install pandas
3. Run: python stage3_olap_slice_dice_pivot.py
"""

import re
import sqlite3
from pathlib import Path
import pandas as pd

# Path to the cleaned Data Warehouse backup file
SQL_FILE_PATH = Path("olist_dw_backupp.sql")


def load_olist_dw_to_sqlite(sql_path: Path) -> sqlite3.Connection:
    """Loads olist_dw_backupp.sql tables and vw_orders_kpi_base into an in-memory SQLite DB."""
    if not sql_path.exists():
        raise FileNotFoundError(
            f"Could not find '{sql_path}'. Put this script in the same folder as olist_dw_backupp.sql "
            "or update SQL_FILE_PATH."
        )

    print(f"Loading Data Warehouse from {sql_path}...")
    sql_text = sql_path.read_text(encoding="utf-8", errors="replace")

    conn = sqlite3.connect(":memory:")
    cur = conn.cursor()

    # Create Star Schema tables & KPI View
    cur.executescript(
        """
        CREATE TABLE dim_customers (
            customer_key INTEGER PRIMARY KEY,
            customer_id TEXT,
            customer_unique_id TEXT,
            customer_zip_code_prefix TEXT,
            customer_city TEXT,
            customer_state TEXT
        );

        CREATE TABLE dim_date (
            date_key INTEGER PRIMARY KEY,
            full_date TEXT,
            day INTEGER,
            month INTEGER,
            month_name TEXT,
            quarter INTEGER,
            year INTEGER
        );

        CREATE TABLE dim_products (
            product_key INTEGER PRIMARY KEY,
            product_id TEXT,
            product_category_name TEXT,
            product_category_name_english TEXT,
            product_name_length INTEGER,
            product_description_length INTEGER,
            product_photos_qty INTEGER,
            product_weight_g INTEGER,
            product_length_cm INTEGER,
            product_height_cm INTEGER,
            product_width_cm INTEGER
        );

        CREATE TABLE dim_sellers (
            seller_key INTEGER PRIMARY KEY,
            seller_id TEXT,
            seller_zip_code_prefix TEXT,
            seller_city TEXT,
            seller_state TEXT
        );

        CREATE TABLE fact_order_items (
            order_item_key INTEGER PRIMARY KEY,
            order_id TEXT,
            order_item_id INTEGER,
            customer_key INTEGER,
            product_key INTEGER,
            seller_key INTEGER,
            date_key INTEGER,
            order_status TEXT,
            price REAL,
            freight_value REAL
        );

        CREATE TABLE fact_orders (
            order_key INTEGER PRIMARY KEY,
            order_id TEXT,
            customer_key INTEGER,
            date_key INTEGER,
            purchase_date TEXT,
            approved_date TEXT,
            carrier_date TEXT,
            delivered_date TEXT,
            estimated_delivery_date TEXT,
            order_status TEXT,
            average_review_score REAL,
            review_count INTEGER,
            has_negative_review INTEGER,
            total_price REAL,
            total_freight REAL,
            total_order_value REAL
        );

        CREATE VIEW vw_orders_kpi_base AS
        SELECT
            fo.order_key,
            fo.order_id,
            fo.customer_key,
            dc.customer_unique_id,
            dc.customer_city,
            dc.customer_state,
            fo.date_key,
            dd.year,
            dd.quarter,
            dd.month,
            dd.month_name,
            dd.full_date,
            fo.order_status,
            fo.purchase_date,
            fo.approved_date,
            fo.carrier_date,
            fo.delivered_date,
            fo.estimated_delivery_date,
            CASE
                WHEN fo.order_status = 'delivered'
                     AND fo.delivered_date IS NOT NULL
                     AND fo.estimated_delivery_date IS NOT NULL
                     AND fo.delivered_date > fo.estimated_delivery_date
                THEN 1 ELSE 0
            END AS is_late_delivery,
            CASE
                WHEN fo.order_status = 'delivered'
                     AND fo.delivered_date IS NOT NULL
                     AND fo.estimated_delivery_date IS NOT NULL
                     AND fo.delivered_date > fo.estimated_delivery_date
                THEN (julianday(fo.delivered_date) - julianday(fo.estimated_delivery_date))
                ELSE NULL
            END AS delay_days_if_late,
            CASE
                WHEN fo.carrier_date IS NOT NULL AND fo.approved_date IS NOT NULL
                THEN (julianday(fo.carrier_date) - julianday(fo.approved_date))
                ELSE NULL
            END AS seller_handling_days,
            fo.average_review_score,
            fo.review_count,
            fo.has_negative_review,
            fo.total_price,
            fo.total_freight,
            fo.total_order_value
        FROM fact_orders fo
        LEFT JOIN dim_customers dc ON fo.customer_key = dc.customer_key
        LEFT JOIN dim_date dd ON fo.date_key = dd.date_key;
        """
    )

    # Load all INSERT statements from the MySQL dump
    insert_pattern = re.compile(r"(INSERT INTO `(\w+)` VALUES .*?;)\s*$", re.MULTILINE | re.DOTALL)
    for match in insert_pattern.finditer(sql_text):
        stmt = match.group(1).replace("`", "").replace("\\'", "''")
        cur.execute(stmt)

    conn.commit()
    print("Data Warehouse loaded successfully!\n")
    return conn


def run_olap_operations(conn: sqlite3.Connection) -> None:
    """Executes Slice, Dice, and Pivot OLAP operations and exports results to CSV."""

    # ========================================================================
    # 1. SLICE OPERATION
    # Fixing ONE dimension: Year = 2017 (delivered orders)
    # ========================================================================
    slice_query = """
    SELECT
        quarter AS Quarter,
        COUNT(order_key) AS Total_Orders,
        ROUND(SUM(total_order_value), 2) AS Total_Revenue,
        ROUND(AVG(average_review_score), 2) AS Avg_Review_Score,
        SUM(is_late_delivery) AS Late_Orders,
        ROUND((SUM(is_late_delivery) * 100.0) / COUNT(order_key), 2) AS Late_Delivery_Pct
    FROM vw_orders_kpi_base
    WHERE year = 2017
      AND order_status = 'delivered'
    GROUP BY quarter
    ORDER BY quarter;
    """
    df_slice = pd.read_sql_query(slice_query, conn)
    print("=" * 70)
    print("1. SLICE: Year = 2017 Quarterly Performance (Delivered Orders)")
    print("=" * 70)
    print(df_slice.to_string(index=False))
    df_slice.to_csv("olap_1_slice.csv", index=False)

    # ========================================================================
    # 2. DICE OPERATION
    # Filtering on MULTIPLE dimensions:
    #   - Time: 2017, 2018
    #   - Geography: SP, RJ, MG
    #   - Categories: bed_bath_table, health_beauty, watches_gifts
    # ========================================================================
    dice_query = """
    SELECT
        dd.year AS Order_Year,
        dc.customer_state AS Customer_State,
        dp.product_category_name_english AS Product_Category,
        COUNT(foi.order_item_key) AS Items_Sold,
        ROUND(SUM(foi.price), 2) AS Total_Sales,
        ROUND(SUM(foi.freight_value), 2) AS Total_Freight
    FROM fact_order_items foi
    JOIN dim_date dd ON foi.date_key = dd.date_key
    JOIN dim_customers dc ON foi.customer_key = dc.customer_key
    JOIN dim_products dp ON foi.product_key = dp.product_key
    WHERE dd.year IN (2017, 2018)
      AND dc.customer_state IN ('SP', 'RJ', 'MG')
      AND dp.product_category_name_english IN ('bed_bath_table', 'health_beauty', 'watches_gifts')
      AND foi.order_status = 'delivered'
    GROUP BY dd.year, dc.customer_state, dp.product_category_name_english
    ORDER BY dd.year, Total_Sales DESC;
    """
    df_dice = pd.read_sql_query(dice_query, conn)
    print("\n" + "=" * 70)
    print("2. DICE: Years (2017-2018) x States (SP, RJ, MG) x 3 Categories")
    print("=" * 70)
    print(df_dice.to_string(index=False))
    df_dice.to_csv("olap_2_dice.csv", index=False)

    # ========================================================================
    # 3. PIVOT OPERATION (using pandas.pivot_table)
    # Rotating Year values (2016, 2017, 2018) into columns
    # ========================================================================
    pivot_base_query = """
    SELECT
        COALESCE(dp.product_category_name_english, 'Unknown') AS Product_Category,
        dd.year AS Order_Year,
        foi.price AS Price
    FROM fact_order_items foi
    JOIN dim_date dd ON foi.date_key = dd.date_key
    JOIN dim_products dp ON foi.product_key = dp.product_key
    WHERE foi.order_status = 'delivered';
    """
    df_items = pd.read_sql_query(pivot_base_query, conn)

    df_pivot = pd.pivot_table(
        df_items,
        values="Price",
        index="Product_Category",
        columns="Order_Year",
        aggfunc="sum",
        fill_value=0.0,
    )
    df_pivot["Total_Sales"] = df_pivot.sum(axis=1)
    df_pivot = df_pivot.sort_values("Total_Sales", ascending=False).head(10).round(2)

    print("\n" + "=" * 70)
    print("3. PIVOT: Top 10 Product Categories (Rows) vs. Years (Columns)")
    print("=" * 70)
    print(df_pivot.to_string())
    df_pivot.to_csv("olap_3_pivot.csv")

    # ========================================================================
    # 4. ROLL_UP OPERATION 
    # Aggregating up to state level (Revenue, Late Delivery, Reviews)
    # ========================================================================
    rollup_query = """
SELECT
    COALESCE(customer_state, 'Unknown') AS Customer_State,
    COUNT(order_key) AS Total_Orders,
    ROUND(SUM(COALESCE(total_order_value, 0)), 2) AS Total_Revenue,
    SUM(COALESCE(is_late_delivery, 0)) AS Late_Orders,
    ROUND((SUM(COALESCE(is_late_delivery, 0)) * 100.0) / NULLIF(COUNT(order_key), 0), 2) AS Late_Delivery_Pct,
    ROUND(AVG(average_review_score), 2) AS Avg_Review_Score
FROM vw_orders_kpi_base
WHERE order_status = 'delivered'
GROUP BY COALESCE(customer_state, 'Unknown')
ORDER BY Total_Revenue DESC;
"""
    df_rollup = pd.read_sql_query(rollup_query, conn)
    print("\n" + "=" * 70)
    print("4. ROLL-UP: State-Level Revenue, Delays & Review Summary")
    print("=" * 70)
    print(df_rollup.head(15).to_string(index=False))
    df_rollup.to_csv("olap_4_rollup.csv", index=False)
    # =======================================================================
    # 5. DRILL_DOWN OPERATION
    # Time hierarchy: Year -> Quarter -> Month 
    # =======================================================================
    drilldown_query = """
    SELECT
        year AS Order_Year,
        quarter AS Order_Quarter,
        month AS Order_Month,
        month_name AS Month_Name,
        COUNT(order_key) AS Total_Orders,
        ROUND(SUM(COALESCE(total_order_value, 0)), 2) AS Total_Revenue,
        SUM(COALESCE(is_late_delivery, 0)) AS Late_Orders,
        ROUND((SUM(COALESCE(is_late_delivery, 0)) * 100.0) / NULLIF(COUNT(order_key), 0), 2) AS Late_Delivery_Pct,
        ROUND(AVG(COALESCE(delay_days_if_late, 0)), 2) AS Avg_Delay_Days_When_Late,
        ROUND(AVG(COALESCE(average_review_score, 0)), 2) AS Avg_Review_Score
    FROM vw_orders_kpi_base
    WHERE order_status = 'delivered'
      AND year IS NOT NULL
    GROUP BY year, quarter, month, month_name
    ORDER BY year, quarter, month;
    """
    df_drilldown = pd.read_sql_query(drilldown_query, conn)
    print("\n" + "=" * 70)
    print("5. DRILL-DOWN: Time Hierarchy (Year -> Quarter -> Month)")
    print("=" * 70)
    print(df_drilldown.to_string(index=False))
    df_drilldown.to_csv("olap_5_drilldown.csv", index=False)





print(
        "\nSaved CSV outputs: olap_1_slice.csv, olap_2_dice.csv, olap_3_pivot.csv, "
        "olap_4_rollup.csv, olap_5_drilldown.csv"
    )

if __name__ == "__main__":
    connection = load_olist_dw_to_sqlite(SQL_FILE_PATH)
    try:
        run_olap_operations(connection)
    finally:
        connection.close()