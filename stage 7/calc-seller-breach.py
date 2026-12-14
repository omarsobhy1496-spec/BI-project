"""
Calculates the seller breach rate for the Olist dataset.

Definition used:
  An order is a "seller breach" if at least one of its items was handed to the
  carrier AFTER its seller shipping_limit_date (order_delivered_carrier_date >
  shipping_limit_date). This matches the report's wording: "at least one item
  missed its seller shipping_limit_date".

Denominator: delivered orders with both carrier and customer delivery timestamps
  (the report's evaluated-order base of 95,824, if the same filters are applied).

Usage:
  python calc-seller-breach.py --orders olist_orders_dataset.csv \
                               --items olist_order_items_dataset.csv
"""
import argparse
import pandas as pd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--orders", required=True)
    ap.add_argument("--items", required=True)
    args = ap.parse_args()

    orders = pd.read_csv(args.orders, parse_dates=[
        "order_delivered_carrier_date", "order_delivered_customer_date"])
    items = pd.read_csv(args.items, parse_dates=["shipping_limit_date"])

    delivered = orders[(orders["order_status"] == "delivered")
                       & orders["order_delivered_carrier_date"].notna()
                       & orders["order_delivered_customer_date"].notna()]
    base = delivered[["order_id", "order_delivered_carrier_date"]]

    merged = items.merge(base, on="order_id", how="inner")
    merged["breach"] = merged["order_delivered_carrier_date"] > merged["shipping_limit_date"]

    breach_orders = merged.groupby("order_id")["breach"].any()
    evaluated = base["order_id"].nunique()
    breached = int(breach_orders.sum())

    print(f"Evaluated orders (denominator): {evaluated:,}")
    print(f"Orders with >=1 seller breach:   {breached:,}")
    print(f"Seller breach rate:              {breached / evaluated * 100:.3f}%")
    print("Report reference: 8,621 breach orders of 95,824 (8.997%).")


if __name__ == "__main__":
    main()
