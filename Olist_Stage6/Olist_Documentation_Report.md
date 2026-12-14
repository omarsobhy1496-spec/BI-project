# Olist E-Commerce Analytics — Full Project Documentation (Stages 1–7)

## Stage 1: Problem Definition, Stakeholders & KPIs
- **Business Problem:** Delivery delays and disproportionate shipping costs negatively impact customer review scores and retention across geographically dispersed Brazilian states.
- **Stakeholders:** Operations & Logistics, Seller Performance Management, CRM & Marketing, Executive Management.
- **KPIs:** Total Revenue, Delivered Order Volume, Late Delivery Rate (%), Average Review Score, Freight-to-Price Ratio, and Seller Handling Time (days).

## Stage 2: Data Ingestion, Cleaning & ETL
- Standardized timestamps (`order_purchase_timestamp`, `order_approved_at`, `order_delivered_carrier_date`, `order_delivered_customer_date`, `order_estimated_delivery_date`).
- Filtered completed analyses to delivered orders where appropriate, removed index artifacts (`Unnamed: 0`) and merge conflict markers, and handled missing categorical/numeric attributes cleanly.
- Derived operational metrics including `freight_to_price`, `seller_handling_days`, `estimated_days`, and `is_late`.

## Stage 3: Data Warehouse Design (Star Schema)
- Built a relational Star Schema exported in `olist_dw_backupp.sql` and `powerbi_data`.
- **Fact Table:** Order items / order delivery facts capturing `price`, `freight_value`, item quantities, review scores, and delivery SLA indicators.
- **Dimension Tables:** Customers (`customer_unique_id`, `customer_city`, `customer_state`), Sellers, Products & Categories, Order Status, and Calendar Date (`year`, `quarter`, `month`).

## Stage 4: Exploratory Data Analysis (EDA)
- Evaluated delivery performance across states and product categories, highlighting the relationship between delivery delays, seller handling duration, freight-to-price ratio, and customer review scores.

## Stage 5: Machine Learning Classification & RFM Segmentation
- **Target Variable:** `is_late` (`1` when actual customer delivery exceeds estimated delivery date; `0` otherwise).
- **Data Leakage Prevention:** Post-delivery columns (`delay_days`, `is_late`, `order_delivered_customer_date`, `order_delivered_carrier_date`) are removed from feature matrix `X` prior to training and evaluation so predictions rely solely on pre-delivery features.
- **RFM Segmentation:** Grouped customers by Recency, Frequency, and Monetary value into actionable tiers exported cleanly without index columns (`index=False`).

## Stage 6: OLAP Layer, Streamlit App & Power BI Dashboard
- **OLAP Server Type:** **ROLAP (Relational OLAP)** over the SQLite/SQL Star Schema. Chosen for low operational overhead, simple refresh workflows, zero infrastructure cost, and strong performance at Olist's ~100k-order scale. (Power BI Desktop imports the Star Schema tables into its internal VertiPaq engine inside `Olist_BI_Dashboard.pbix`.)
- **OLAP Operations:** Slice, Dice, Roll-up (`Month -> Quarter -> Year`), Drill-down (`Year -> Quarter -> Month` and `State -> City`), and Pivot (swapping row/column dimensions across revenue and orders).
- **Deliverables:** `app.py` deployed on Streamlit Community Cloud (`https://olist-stage6-dashboard.streamlit.app`) and `Olist_BI_Dashboard.pbix`.

## Stage 7: Business Insights & Recommendations
1. Target carrier SLA renegotiations and regional distribution partnerships in the highest-delay states.
2. Monitor seller handling time prior to carrier handoff and incentivize rapid dispatch.
3. Reduce freight-to-price friction on low-value orders through bundling and free-shipping thresholds.
4. Tailor CRM retention campaigns by RFM segment (rewards for Champions, win-back offers for At-Risk customers).
5. Operationalize the leak-free `is_late` classifier to flag high-risk orders early and notify customers proactively.
