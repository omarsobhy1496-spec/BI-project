# Olist E-Commerce Data Warehouse, BI & ML Dashboard

## Stage 1: Problem Statement, Stakeholders & KPIs
- **Problem Statement:** Late deliveries and high freight costs across Brazilian states erode customer satisfaction and repeat purchases. This project builds an end-to-end Star Schema data warehouse, ROLAP analytics layer, leak-free predictive modeling pipeline, RFM segmentation, and interactive dashboards.
- **Stakeholders:** Logistics & Operations Team, Seller Management Team, Marketing & CRM Team, Executive Leadership.
- **Core KPIs:** Total Revenue, Total Delivered Orders, Late Delivery Rate (%), Average Review Score, Freight-to-Price Ratio, Seller Handling Time (days).

## OLAP Architecture
- **Server Type:** ROLAP (Relational OLAP) backed by a relational Star Schema (`olist_dw_backupp.sql`).
- **Why ROLAP:** Ideal for ~100k orders—no separate MOLAP cube server required, fast SQL/DataFrame aggregations, simple refreshes, and zero hosting cost on Streamlit Cloud. Supports **Slice**, **Dice**, **Roll-up**, **Drill-down**, and **Pivot**.

## Classification Target & Data Leakage Prevention
- **Target:** `is_late` (`1` if `order_delivered_customer_date > order_estimated_delivery_date`, else `0`).
- **Removed Leakage Columns:** `delay_days`, `is_late`, and actual delivery timestamps are excluded from `X` so the model only uses information available prior to delivery.

## Deliverables
- Streamlit App: `https://olist-stage6-dashboar.streamlit.app`
- Power BI Dashboard: `Olist_BI_Dashboard.pbix`
- Full Documentation Report: `Olist_Documentation_Report.md`
