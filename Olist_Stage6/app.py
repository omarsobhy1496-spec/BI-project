import re
import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Olist DW & Analytics Dashboard", layout="wide")


def _find_folder(folder_name: str) -> Path:
    here = Path(__file__).resolve().parent
    for candidate in (here / folder_name, here.parent / folder_name, Path(folder_name), Path("..") / folder_name):
        if candidate.exists() and candidate.is_dir():
            return candidate
    return here / folder_name


def _find_file(filename: str, extra_folders=()) -> Path:
    here = Path(__file__).resolve().parent
    candidates = [here / filename, Path(filename)]
    for folder in extra_folders:
        candidates.append(_find_folder(folder) / filename)
    for c in candidates:
        if c.exists():
            return c
    return here / filename


def _clean_dataframe(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df.columns = [str(c).strip().lower() for c in df.columns]
    df = df.loc[:, ~pd.Index(df.columns).str.startswith("unnamed")]
    if not df.empty:
        first_col = df.columns[0]
        first_vals = df[first_col].astype(str).str.strip()
        bad_mask = first_vals.str.match(r"^(<<<<<<<|=======|>>>>>>>)") | (first_vals.str.lower() == first_col)
        df = df.loc[~bad_mask].reset_index(drop=True)
    for col in ("recency", "frequency", "monetary", "avg_review", "late_rate"):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    return df


def _normalize_sql(raw_sql: str) -> str:
    raw_sql = raw_sql.lstrip("\ufeff").replace("\x00", "")
    lines = []
    for line in raw_sql.splitlines():
        s = line.strip()
        if not s or s.startswith("--") or s.startswith("#") or s.startswith("/*"):
            continue
        upper = s.upper()
        if upper.startswith((
            "CREATE DATABASE",
            "DROP DATABASE",
            "USE ",
            "SET ",
            "LOCK TABLES",
            "UNLOCK TABLES",
            "DELIMITER",
            "ALTER TABLE",
            "PRINT ",
        )):
            continue
        if upper == "GO":
            lines.append(";")
            continue
        lines.append(line)

    script = "\n".join(lines)
    script = script.replace("`", '"').replace("[", '"').replace("]", '"')
    script = script.replace("\\'", "''")
    script = re.sub(
        r'\b(CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?|INSERT(?:\s+(?:OR\s+)?IGNORE)?\s+INTO)\s+(?:"[^"]+"|\w+)\s*\.\s*',
        r"\1 ",
        script,
        flags=re.IGNORECASE,
    )
    script = re.sub(r"\)\s*ENGINE\s*=[^;]*;", ");", script, flags=re.IGNORECASE)
    script = re.sub(r'\bON\s+"PRIMARY"(?:\s+TEXTIMAGE_ON\s+"PRIMARY")?', "", script, flags=re.IGNORECASE)
    script = re.sub(r"\bAUTO_INCREMENT\b", "", script, flags=re.IGNORECASE)
    script = re.sub(r"\bIDENTITY\s*\(\s*\d+\s*,\s*\d+\s*\)", "", script, flags=re.IGNORECASE)
    script = re.sub(r"\bUNSIGNED\b", "", script, flags=re.IGNORECASE)
    script = re.sub(r"\bON UPDATE CURRENT_TIMESTAMP\b", "", script, flags=re.IGNORECASE)
    script = re.sub(r"\bN?VARCHAR\s*\(\s*(?:MAX|\d+)\s*\)", "TEXT", script, flags=re.IGNORECASE)
    script = re.sub(r"\bN?CHAR\s*\(\s*\d+\s*\)", "TEXT", script, flags=re.IGNORECASE)
    script = re.sub(r"\b(?:DATETIME2?|SMALLDATETIME|TIMESTAMP)\b(?:\s*\(\s*\d+\s*\))?", "TEXT", script, flags=re.IGNORECASE)
    script = re.sub(r"\bBIT\b", "INTEGER", script, flags=re.IGNORECASE)
    script = re.sub(r"\bINSERT\s+IGNORE\s+INTO\b", "INSERT OR IGNORE INTO", script, flags=re.IGNORECASE)
    script = re.sub(r"\bN'", "'", script)
    return script


def _split_statements(script: str):
    stmts = []
    buf = []
    in_str = False
    i = 0
    n = len(script)
    while i < n:
        ch = script[i]
        if ch == "'":
            if in_str and i + 1 < n and script[i + 1] == "'":
                buf.append("''")
                i += 2
                continue
            in_str = not in_str
            buf.append(ch)
        elif ch == ";" and not in_str:
            stmt = "".join(buf).strip()
            if stmt:
                stmts.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        stmts.append(tail)
    return stmts


def _ensure_table_from_insert(cur: sqlite3.Cursor, stmt: str):
    m = re.match(
        r'INSERT(?:\s+OR\s+IGNORE)?\s+INTO\s+"?(\w+)"?\s*\(([^)]+)\)\s*VALUES',
        stmt,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if not m:
        return
    tbl = m.group(1)
    cols = [c.strip().strip('"') for c in m.group(2).split(",")]
    col_defs = ", ".join(f'"{c}"' for c in cols)
    cur.execute(f'CREATE TABLE IF NOT EXISTS "{tbl}" ({col_defs})')


def _first_existing(df: pd.DataFrame, candidates):
    for c in candidates:
        if c in df.columns:
            return c
    return None


@st.cache_data
def load_warehouse(sql_filename: str = "olist_dw_backupp.sql"):
    conn = sqlite3.connect(":memory:")
    sql_file = _find_file(sql_filename, extra_folders=("stage2", "stage 2"))
    if sql_file.exists():
        raw_sql = None
        for enc in ("utf-8", "utf-16", "latin-1"):
            try:
                text = sql_file.read_text(encoding=enc)
                if "CREATE" in text.upper() or "INSERT" in text.upper():
                    raw_sql = text
                    break
            except UnicodeError:
                continue
        if raw_sql is None:
            raw_sql = sql_file.read_text(encoding="utf-8", errors="ignore")

        script = _normalize_sql(raw_sql)
        cur = conn.cursor()
        for stmt in _split_statements(script):
            upper = stmt.upper()
            if upper.startswith("CREATE TABLE"):
                try:
                    cur.execute(stmt)
                except sqlite3.Error:
                    m = re.match(
                        r'CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?\s+"?(\w+)"?\s*\((.*)\)\s*$',
                        stmt,
                        flags=re.IGNORECASE | re.DOTALL,
                    )
                    if m:
                        tbl = m.group(1)
                        col_names = []
                        for part in m.group(2).splitlines():
                            p = part.strip().rstrip(",")
                            if not p or p.upper().startswith(("PRIMARY KEY", "FOREIGN KEY", "CONSTRAINT", "UNIQUE", "INDEX", "KEY ", "CHECK")):
                                continue
                            col = p.split()[0].strip('"')
                            if col.isidentifier():
                                col_names.append(col)
                        if col_names:
                            col_defs = ", ".join(f'"{c}"' for c in col_names)
                            cur.execute(f'CREATE TABLE IF NOT EXISTS "{tbl}" ({col_defs})')
            elif upper.startswith("INSERT "):
                try:
                    cur.execute(stmt)
                except sqlite3.Error:
                    try:
                        _ensure_table_from_insert(cur, stmt)
                        cur.execute(stmt)
                    except sqlite3.Error:
                        pass
        conn.commit()

    tables = {
        row[0].lower(): row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }

    def _read_table(name: str) -> pd.DataFrame:
        actual = tables.get(name.lower())
        if actual:
            df = pd.read_sql_query(f'SELECT * FROM "{actual}"', conn)
            return _clean_dataframe(df)
        return pd.DataFrame()

    fact_orders = _read_table("fact_orders")
    fact_items = _read_table("fact_order_items")
    dim_customers = _read_table("dim_customers")
    dim_products = _read_table("dim_products")
    dim_sellers = _read_table("dim_sellers")
    dim_date = _read_table("dim_date")
    conn.close()

    stage5_orders_path = _find_folder("stage 5") / "olist_orders_dataset.csv"
    if not stage5_orders_path.exists():
        stage5_orders_path = _find_folder("stage5") / "olist_orders_dataset.csv"

    if stage5_orders_path.exists():
        s5_orders = _clean_dataframe(pd.read_csv(stage5_orders_path, low_memory=False))
        if len(s5_orders) >= len(fact_orders):
            if not fact_orders.empty and "order_id" in fact_orders.columns and "order_id" in s5_orders.columns:
                extra_cols = ["order_id"] + [c for c in fact_orders.columns if c not in s5_orders.columns]
                df_orders = s5_orders.merge(fact_orders[extra_cols].drop_duplicates("order_id"), on="order_id", how="left")
            else:
                df_orders = s5_orders.copy()
        else:
            df_orders = fact_orders.copy()
    else:
        df_orders = fact_orders.copy()

    if df_orders.empty:
        st.error(f"Could not find orders data. Tables loaded: {sorted(tables.values())}")
        st.stop()

    if "customer_state" not in df_orders.columns and "customer_id" in df_orders.columns and not dim_customers.empty and "customer_id" in dim_customers.columns:
        cust_cols = [c for c in ["customer_id", "customer_unique_id", "customer_state", "customer_city"] if c in dim_customers.columns]
        df_orders = df_orders.merge(dim_customers[cust_cols].drop_duplicates("customer_id"), on="customer_id", how="left")
    elif "customer_state" not in df_orders.columns:
        for folder in ("stage 5", "stage5"):
            seg_path = _find_folder(folder) / "customer_segments.csv"
            if seg_path.exists():
                seg_df = _clean_dataframe(pd.read_csv(seg_path, low_memory=False))
                join_key = _first_existing(seg_df, ["customer_unique_id", "customer_id"])
                if join_key and join_key in df_orders.columns and "customer_state" in seg_df.columns:
                    keep = [c for c in [join_key, "customer_state", "customer_city"] if c in seg_df.columns]
                    df_orders = df_orders.merge(seg_df[keep].drop_duplicates(join_key), on=join_key, how="left")
                break

    purchase_col = _first_existing(df_orders, ["order_purchase_timestamp", "purchase_date", "order_purchase_date"])
    if purchase_col:
        dt = pd.to_datetime(df_orders[purchase_col], errors="coerce")
        df_orders["year"] = dt.dt.year
        df_orders["quarter"] = "Q" + dt.dt.quarter.astype("Int64").astype(str)
        df_orders["year_month"] = dt.dt.to_period("M").astype(str)
    elif "date_key" in df_orders.columns and not dim_date.empty and "date_key" in dim_date.columns:
        date_cols = [c for c in ["date_key", "year", "month"] if c in dim_date.columns]
        df_orders = df_orders.merge(dim_date[date_cols].drop_duplicates("date_key"), on="date_key", how="left")
        if {"year", "month"}.issubset(df_orders.columns):
            m_num = pd.to_numeric(df_orders["month"], errors="coerce")
            df_orders["quarter"] = "Q" + (((m_num - 1) // 3) + 1).astype("Int64").astype(str)
            df_orders["year_month"] = (
                df_orders["year"].astype("Int64").astype(str)
                + "-"
                + df_orders["month"].astype("Int64").astype(str).str.zfill(2)
            )

    rev_col = _first_existing(df_orders, ["review_score", "average_review_score", "avg_review_score"])
    if rev_col and rev_col != "review_score":
        df_orders["review_score"] = pd.to_numeric(df_orders[rev_col], errors="coerce")

    delivered_col = _first_existing(df_orders, ["order_delivered_customer_date", "delivered_date"])
    estimated_col = _first_existing(df_orders, ["order_estimated_delivery_date", "estimated_delivery_date", "estimated_date"])
    if "is_late" not in df_orders.columns and delivered_col and estimated_col:
        d_dt = pd.to_datetime(df_orders[delivered_col], errors="coerce")
        e_dt = pd.to_datetime(df_orders[estimated_col], errors="coerce")
        valid = d_dt.notna() & e_dt.notna()
        df_orders["is_late"] = pd.NA
        df_orders.loc[valid, "is_late"] = (d_dt.loc[valid] > e_dt.loc[valid]).astype(float)

    approved_col = _first_existing(df_orders, ["order_approved_at", "approved_date"])
    carrier_col = _first_existing(df_orders, ["order_delivered_carrier_date", "carrier_date"])
    if "seller_handling_days" not in df_orders.columns and approved_col and carrier_col:
        a_dt = pd.to_datetime(df_orders[approved_col], errors="coerce")
        c_dt = pd.to_datetime(df_orders[carrier_col], errors="coerce")
        df_orders["seller_handling_days"] = (c_dt - a_dt).dt.total_seconds() / 86400.0

    fallback_rev = _first_existing(df_orders, ["order_revenue", "total_order_value", "total_value", "payment_value", "price"])
    if fallback_rev and fallback_rev != "order_revenue":
        df_orders["order_revenue"] = pd.to_numeric(df_orders[fallback_rev], errors="coerce")

    df_items = fact_items.copy()
    if not df_items.empty and "product_id" in df_items.columns and not dim_products.empty and "product_id" in dim_products.columns:
        prod_cols = [c for c in ["product_id", "product_category_name_english", "product_category_name"] if c in dim_products.columns]
        df_items = df_items.merge(dim_products[prod_cols].drop_duplicates("product_id"), on="product_id", how="left")

    if not df_items.empty and "price" in df_items.columns and "freight_value" in df_items.columns:
        price_num = pd.to_numeric(df_items["price"], errors="coerce")
        freight_num = pd.to_numeric(df_items["freight_value"], errors="coerce")
        df_items["item_total"] = price_num.fillna(0) + freight_num.fillna(0)
        df_items["freight_ratio"] = freight_num / price_num.replace(0, pd.NA)
        if "order_id" in df_items.columns and "order_id" in df_orders.columns:
            order_freight = (
                df_items.groupby("order_id", as_index=False)
                .agg(
                    order_price=("price", lambda s: pd.to_numeric(s, errors="coerce").sum()),
                    order_freight=("freight_value", lambda s: pd.to_numeric(s, errors="coerce").sum()),
                    order_revenue=("item_total", "sum"),
                )
            )
            order_freight["freight_ratio"] = order_freight["order_freight"] / order_freight["order_price"].replace(0, pd.NA)
            merged = df_orders.merge(order_freight, on="order_id", how="left", suffixes=("", "_items"))
            for col in ["order_price", "order_freight", "order_revenue", "freight_ratio"]:
                items_col = f"{col}_items"
                if items_col in merged.columns:
                    if col in merged.columns:
                        merged[col] = merged[col].combine_first(merged[items_col])
                    else:
                        merged[col] = merged[items_col]
                    merged = merged.drop(columns=[items_col])
            df_orders = merged

    return df_orders, df_items, dim_sellers


@st.cache_data
def load_stage5_data():
    def _read_first(filename: str, folders):
        for folder in folders:
            path = _find_folder(folder) / filename
            if path.exists():
                return _clean_dataframe(pd.read_csv(path, low_memory=False))
        return None

    segments_df = _read_first("customer_segments.csv", ("stage 5", "stage5"))
    if segments_df is None:
        segments_df = _read_first("rfm_data.csv", ("stage 4", "stage4"))

    return (
        _read_first("model_metrics.csv", ("stage 5", "stage5")),
        _read_first("feature_importance.csv", ("stage 5", "stage5")),
        _read_first("segment_profiles.csv", ("stage 5", "stage5")),
        segments_df,
    )


st.title("Olist Data Warehouse — Analytics, ML & RFM Dashboard")

df_orders, df_items, _ = load_warehouse("olist_dw_backupp.sql")

st.sidebar.header("Filters (Slice & Dice)")
years = sorted(df_orders["year"].dropna().unique().tolist()) if "year" in df_orders.columns else []
states = sorted(df_orders["customer_state"].dropna().unique().tolist()) if "customer_state" in df_orders.columns else []
statuses = sorted(df_orders["order_status"].dropna().unique().tolist()) if "order_status" in df_orders.columns else []

selected_years = st.sidebar.multiselect("Year", years, default=years)
selected_states = st.sidebar.multiselect("Customer State", states, default=states)
default_status = ["delivered"] if "delivered" in statuses else statuses
selected_statuses = st.sidebar.multiselect("Order Status", statuses, default=default_status)

order_mask = pd.Series(True, index=df_orders.index)
if "year" in df_orders.columns and years:
    order_mask &= df_orders["year"].isin(selected_years)
if "customer_state" in df_orders.columns and states:
    order_mask &= df_orders["customer_state"].isin(selected_states)
if "order_status" in df_orders.columns and statuses:
    order_mask &= df_orders["order_status"].isin(selected_statuses)
filtered_orders = df_orders.loc[order_mask].copy()

if not df_items.empty and "order_id" in df_items.columns and "order_id" in df_orders.columns:
    merge_cols = [c for c in ["order_id", "year", "customer_state", "order_status"] if c in df_orders.columns]
    items_merged = df_items.merge(df_orders[merge_cols].drop_duplicates("order_id"), on="order_id", how="inner")
    item_mask = pd.Series(True, index=items_merged.index)
    if "year" in items_merged.columns and years:
        item_mask &= items_merged["year"].isin(selected_years)
    if "customer_state" in items_merged.columns and states:
        item_mask &= items_merged["customer_state"].isin(selected_states)
    if "order_status" in items_merged.columns and statuses:
        item_mask &= items_merged["order_status"].isin(selected_statuses)
    filtered_items = items_merged.loc[item_mask].copy()
else:
    filtered_items = df_items.copy()

total_revenue = pd.to_numeric(filtered_orders["order_revenue"], errors="coerce").sum() if "order_revenue" in filtered_orders.columns else 0.0
total_orders = filtered_orders["order_id"].nunique() if "order_id" in filtered_orders.columns else len(filtered_orders)
late_rate = (
    pd.to_numeric(filtered_orders["is_late"], errors="coerce").mean() * 100
    if "is_late" in filtered_orders.columns and filtered_orders["is_late"].notna().any()
    else None
)
avg_review = (
    f"{pd.to_numeric(filtered_orders['review_score'], errors='coerce').mean():.2f} / 5"
    if "review_score" in filtered_orders.columns and filtered_orders["review_score"].notna().any()
    else "N/A"
)
avg_freight_ratio = (
    pd.to_numeric(filtered_orders["freight_ratio"], errors="coerce").mean() * 100
    if "freight_ratio" in filtered_orders.columns and filtered_orders["freight_ratio"].notna().any()
    else None
)
avg_handling = (
    pd.to_numeric(filtered_orders["seller_handling_days"], errors="coerce").mean()
    if "seller_handling_days" in filtered_orders.columns and filtered_orders["seller_handling_days"].notna().any()
    else None
)

r1c1, r1c2, r1c3 = st.columns(3)
r1c1.metric("Total Revenue", f"R$ {total_revenue:,.2f}")
r1c2.metric("Orders", f"{total_orders:,}")
r1c3.metric("Late Rate", f"{late_rate:.1f}%" if late_rate is not None else "N/A")

r2c1, r2c2, r2c3 = st.columns(3)
r2c1.metric("Avg Review Score", avg_review)
r2c2.metric("Freight-to-Price", f"{avg_freight_ratio:.1f}%" if avg_freight_ratio is not None else "N/A")
r2c3.metric("Seller Handling", f"{avg_handling:.1f} d" if avg_handling is not None else "N/A")

tab1, tab2, tab3, tab4, tab5, tab6 = st.tabs([
    "Revenue & Categories",
    "Delivery & SLA",
    "Regional Analysis",
    "Data Table",
    "ML & RFM (Stage 5)",
    "OLAP Operations (ROLAP)",
])

with tab1:
    if {"year_month", "order_revenue"}.issubset(filtered_orders.columns) and not filtered_orders.empty:
        monthly = filtered_orders.groupby("year_month", as_index=False)["order_revenue"].sum().sort_values("year_month")
        st.plotly_chart(px.line(monthly, x="year_month", y="order_revenue", title="Monthly Revenue"))

    cat_col = (
        "product_category_name_english"
        if "product_category_name_english" in filtered_items.columns
        else "product_category_name"
    )
    if cat_col in filtered_items.columns and "item_total" in filtered_items.columns and not filtered_items.empty:
        top_cats = (
            filtered_items.groupby(cat_col, as_index=False)["item_total"]
            .sum()
            .sort_values("item_total", ascending=False)
            .head(8)
        )
        st.plotly_chart(
            px.bar(top_cats, x="item_total", y=cat_col, orientation="h", title="Top 8 Categories by Revenue")
        )

with tab2:
    if {"year_month", "is_late"}.issubset(filtered_orders.columns) and not filtered_orders.empty:
        sla_monthly = (
            filtered_orders.groupby("year_month", as_index=False)
            .agg(late_rate=("is_late", lambda s: pd.to_numeric(s, errors="coerce").mean() * 100))
            .sort_values("year_month")
        )
        st.plotly_chart(
            px.line(sla_monthly, x="year_month", y="late_rate", title="Monthly Late Delivery Rate (%) — Stage 4 EDA")
        )
    if "seller_handling_days" in filtered_orders.columns and filtered_orders["seller_handling_days"].notna().any():
        st.plotly_chart(
            px.histogram(filtered_orders, x="seller_handling_days", nbins=30, title="Seller Handling Days Distribution")
        )

with tab3:
    if {"customer_state", "is_late"}.issubset(filtered_orders.columns) and not filtered_orders.empty:
        state_late = (
            filtered_orders.groupby("customer_state", as_index=False)
            .agg(late_rate=("is_late", lambda s: pd.to_numeric(s, errors="coerce").mean() * 100))
            .sort_values("late_rate", ascending=False)
            .head(12)
        )
        st.plotly_chart(
            px.bar(state_late, x="customer_state", y="late_rate", title="Top 12 States by Late Delivery Rate (%)")
        )

    if {"customer_state", "freight_ratio"}.issubset(filtered_orders.columns) and not filtered_orders.empty:
        state_freight = (
            filtered_orders.groupby("customer_state", as_index=False)
            .agg(avg_freight_ratio=("freight_ratio", lambda s: pd.to_numeric(s, errors="coerce").mean()))
            .sort_values("avg_freight_ratio", ascending=False)
            .head(12)
        )
        st.plotly_chart(
            px.bar(state_freight, x="customer_state", y="avg_freight_ratio", title="Top 12 States by Avg Freight-to-Price Ratio")
        )

with tab4:
    st.dataframe(filtered_orders.head(500))
    csv_bytes = filtered_orders.to_csv(index=False).encode("utf-8")
    st.download_button(
        label="Download Filtered Orders CSV",
        data=csv_bytes,
        file_name="olist_filtered_orders.csv",
        mime="text/csv",
    )

with tab5:
    metrics_df, feat_imp_df, profiles_df, segments_df = load_stage5_data()

    st.subheader("Late-Order Classification & Data Leakage Policy")
    st.markdown(
        "- **Target (`is_late`):** `1` if `order_delivered_customer_date > order_estimated_delivery_date`, else `0`.\n"
        "- **Prediction Time:** Order checkout / approval (before actual delivery occurs).\n"
        "- **Excluded Leakage Features:** `delay_days`, `is_late`, `order_delivered_customer_date`, and "
        "`order_delivered_carrier_date` are excluded from model inputs (`X`) because they are only known after delivery."
    )

    if metrics_df is not None and not metrics_df.empty:
        st.dataframe(metrics_df)
    else:
        st.info("stage 5/model_metrics.csv not found.")

    if feat_imp_df is not None and not feat_imp_df.empty:
        st.subheader("Feature Importance (Leak-Free Features)")
        num_cols = feat_imp_df.select_dtypes(include="number").columns.tolist()
        cat_cols = [c for c in feat_imp_df.columns if c not in num_cols]
        if cat_cols:
            leak_names = {"delay_days", "is_late", "order_delivered_customer_date", "order_delivered_carrier_date"}
            feat_imp_df = feat_imp_df.loc[~feat_imp_df[cat_cols[0]].astype(str).str.strip().str.lower().isin(leak_names)]
        if num_cols and cat_cols and not feat_imp_df.empty:
            imp_sorted = feat_imp_df.sort_values(num_cols[0], ascending=True)
            st.plotly_chart(
                px.bar(
                    imp_sorted,
                    x=num_cols[0],
                    y=cat_cols[0],
                    orientation="h",
                    title="Feature Importance",
                )
            )
        else:
            st.dataframe(feat_imp_df)

    st.subheader("RFM Customer Segmentation")
    if profiles_df is not None and not profiles_df.empty:
        st.dataframe(profiles_df)

    if segments_df is not None and not segments_df.empty:
        rec_col = _first_existing(segments_df, ["recency", "recency_days", "r_value"])
        mon_col = _first_existing(segments_df, ["monetary", "monetary_value", "total_spent", "m_value"])
        seg_col = _first_existing(segments_df, ["segment", "segment_name", "cluster_name", "cluster"])
        if rec_col and mon_col and seg_col:
            plot_df = segments_df.dropna(subset=[rec_col, mon_col]).sample(
                min(int(segments_df[[rec_col, mon_col]].dropna().shape[0]), 5000),
                random_state=42,
            )
            st.plotly_chart(
                px.scatter(
                    plot_df,
                    x=rec_col,
                    y=mon_col,
                    color=seg_col,
                    title="RFM Segments (Recency vs Monetary)",
                )
            )
        else:
            st.dataframe(segments_df.head(100))
    else:
        st.info("stage 5/customer_segments.csv not found.")

with tab6:
    st.subheader("OLAP Server Type: ROLAP (Relational OLAP)")
    st.markdown(
        "This warehouse uses **ROLAP** on top of a relational Star Schema (`olist_dw_backupp.sql` loaded into SQLite), "
        "rather than a pre-built multidimensional **MOLAP** cube or hybrid **HOLAP** server. "
        "ROLAP was chosen because Olist has ~100k orders, making dynamic `GROUP BY` aggregations fast, "
        "simple to refresh from new batches, and zero-cost to host on Streamlit Community Cloud. "
        "Sidebar filters implement **Slice** and **Dice**; the controls below implement **Roll-up**, **Drill-down**, and **Pivot**."
    )

    if not filtered_orders.empty:
        olap_op = st.radio(
            "Roll-up / Drill-down Level",
            ["Roll-up: Year", "Drill-down: Year -> Quarter", "Drill-down: Year-Month", "Drill-down: State -> City"],
            horizontal=True,
        )
        id_col = "order_id" if "order_id" in filtered_orders.columns else filtered_orders.columns[0]
        agg_spec = {"orders": (id_col, "nunique")}
        if "order_revenue" in filtered_orders.columns:
            agg_spec["revenue"] = ("order_revenue", "sum")

        if olap_op == "Roll-up: Year" and "year" in filtered_orders.columns:
            st.dataframe(filtered_orders.groupby("year", as_index=False).agg(**agg_spec))
        elif olap_op == "Drill-down: Year -> Quarter" and {"year", "quarter"}.issubset(filtered_orders.columns):
            st.dataframe(filtered_orders.groupby(["year", "quarter"], as_index=False).agg(**agg_spec))
        elif olap_op == "Drill-down: Year-Month" and "year_month" in filtered_orders.columns:
            st.dataframe(filtered_orders.groupby("year_month", as_index=False).agg(**agg_spec).sort_values("year_month"))
        elif olap_op == "Drill-down: State -> City" and "customer_state" in filtered_orders.columns:
            state_opts = sorted(filtered_orders["customer_state"].dropna().astype(str).unique().tolist())
            if state_opts:
                chosen_state = st.selectbox("Select State to Drill Down", state_opts)
                sub_state = filtered_orders.loc[filtered_orders["customer_state"].astype(str) == chosen_state]
                if "customer_city" in sub_state.columns:
                    st.dataframe(sub_state.groupby("customer_city", as_index=False).agg(**agg_spec))
                else:
                    st.dataframe(sub_state.groupby("customer_state", as_index=False).agg(**agg_spec))

        if {"customer_state", "year", "order_revenue"}.issubset(filtered_orders.columns):
            st.subheader("Pivot (Revenue by State vs Year)")
            swap_axes = st.checkbox("Swap Pivot Axes (Year as Rows, State as Columns)")
            idx_col, col_dim = ("year", "customer_state") if swap_axes else ("customer_state", "year")
            pivot_tbl = pd.pivot_table(
                filtered_orders,
                values="order_revenue",
                index=idx_col,
                columns=col_dim,
                aggfunc="sum",
                fill_value=0.0,
            )
            st.dataframe(pivot_tbl)