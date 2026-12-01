"""Generate deterministic raw e-commerce CSV files and a saved mock API JSON response.

Includes realistic, controlled data quality anomalies (duplicates, missing values,
inconsistent formats, negative/excess outliers, and orphan references) so the
ETL pipeline can demonstrate verifiable before-and-after quality improvements.
"""

from __future__ import annotations

import json
import random
from datetime import date, timedelta
from pathlib import Path
import sys

import numpy as np
import pandas as pd
from faker import Faker

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.config import RAW_DATA_DIR


SEED = 42


def _format_mixed_date(dt: date, rng: random.Random) -> str:
    """Return a date string using occasionally inconsistent formats."""
    roll = rng.random()
    if roll < 0.72:
        return dt.strftime("%Y-%m-%d")
    if roll < 0.86:
        return dt.strftime("%d/%m/%Y")
    if roll < 0.95:
        return dt.strftime("%m-%d-%Y")
    return dt.strftime("%d-%b-%Y")


def generate_customers(fake: Faker, rng: random.Random, n: int = 100) -> pd.DataFrame:
    """Create customer dimension source data with messy segment labels and duplicates."""
    segments = ["VIP", "Regular", "New", "At-Risk"]
    messy_segments = {
        "VIP": ["VIP", "vip", "high value", "VIP "],
        "Regular": ["Regular", "regular", "Standard"],
        "New": ["New", "new"],
        "At-Risk": ["At-Risk", "at risk", "At Risk"],
    }
    regions = ["North", "South", "East", "West", "Central"]

    rows = []
    for i in range(1, n + 1):
        seg = rng.choices(segments, weights=[0.20, 0.45, 0.20, 0.15])[0]
        signup = date(2025, 1, 1) + timedelta(days=rng.randint(0, 420))
        rows.append(
            {
                "customer_id": f"CUST-{i:04d}",
                "customer_name": fake.name(),
                "email": None if i in (12, 47, 83) else fake.email(),
                "segment": rng.choice(messy_segments[seg]),
                "region": rng.choice(regions),
                "signup_date": signup.strftime("%Y-%m-%d"),
            }
        )

    df = pd.DataFrame(rows)
    # Inject 3 duplicate customer records
    dups = df.iloc[[4, 21, 55]].copy()
    return pd.concat([df, dups], ignore_index=True)


def generate_products(rng: random.Random) -> pd.DataFrame:
    """Create product catalog with inconsistent categories, missing costs, and string prices."""
    catalog = [
        ("Wireless Noise-Canceling Headphones", "Electronics", 95.0, 179.99),
        ("USB-C Fast Charging Hub", "elec", 14.0, 39.99),
        ("Mechanical Gaming Keyboard", "Electronics", 48.0, 109.99),
        ("4K Webcam Pro", "Electronics", 52.0, 119.99),
        ("Smart Fitness Watch", "elec", 65.0, 149.99),
        ("Portable SSD 1TB", "Electronics", 58.0, 114.99),
        ("Cotton Crewneck Sweatshirt", "Apparel", 16.0, 44.99),
        ("Slim Fit Chino Trousers", "clothing", 22.0, 59.99),
        ("Waterproof Rain Jacket", "Apparel", 38.0, 94.99),
        ("Performance Running Socks (3-Pack)", "clothing", 5.5, 19.99),
        ("Merino Wool Beanie", "Apparel", 9.0, 29.99),
        ("Ceramic Pour-Over Coffee Maker", "Home & Kitchen", 18.0, 49.99),
        ("Stainless Steel Air Fryer 5L", "home", 46.0, 119.99),
        ("Bamboo Cutting Board Set", "Home & Kitchen", 11.0, 34.99),
        ("Vacuum Insulated Travel Mug", "home", 8.5, 27.99),
        ("Cast Iron Skillet 12-Inch", "Home & Kitchen", 21.0, 54.99),
        ("Vitamin C Brightening Serum", "Beauty & Personal Care", 9.0, 38.00),
        ("Hydrating Ceramide Moisturizer", "beauty", 8.0, 32.00),
        ("Botanical Scalp Shampoo", "Beauty & Personal Care", 7.0, 26.00),
        ("Mineral Sunscreen SPF 50", "beauty", 6.5, 24.50),
        ("Adjustable Dumbbell Pair 20kg", "Sports & Fitness", 54.0, 129.99),
        ("Non-Slip TPE Yoga Mat", "sports", 12.0, 36.99),
        ("Resistance Band Training Kit", "Sports & Fitness", 9.5, 29.99),
        ("Insulated Hydration Flask 1L", "sports", 10.0, 31.99),
        ("Foam Muscle Recovery Roller", "Sports & Fitness", 8.0, 25.99),
    ]

    rows = []
    for idx, (name, cat, cost, price) in enumerate(catalog, start=1):
        unit_cost = None if idx in (3, 13, 21) else cost
        list_price = f" ${price:.2f} " if idx in (2, 9, 17) else price
        rows.append(
            {
                "product_id": f"PROD-{idx:03d}",
                "product_name": name,
                "category": cat,
                "unit_cost": unit_cost,
                "list_price": list_price,
            }
        )
    return pd.DataFrame(rows)


def generate_campaigns_api_mock() -> dict:
    """Create saved mock API payload simulating an external marketing campaign service."""
    return {
        "status": "ok",
        "api_version": "v2.1",
        "source": "mock_marketing_campaigns_api",
        "fetched_at": "2026-10-15T09:30:00Z",
        "campaigns": [
            {
                "campaign_id": "CAMP-NONE",
                "campaign_name": "Organic / Direct",
                "channel": "Direct",
                "discount_pct": 0.0,
                "ad_spend": 0.0,
                "start_date": "2026-01-01",
                "end_date": "2026-12-31",
            },
            {
                "campaign_id": "CAMP-SPRING20",
                "campaign_name": "Spring Refresh 20%",
                "channel": "Email",
                "discount_pct": 0.20,
                "ad_spend": 1450.0,
                "start_date": "2026-03-01",
                "end_date": "2026-05-31",
            },
            {
                "campaign_id": "CAMP-SUMMER15",
                "campaign_name": "Summer Flash 15%",
                "channel": "Paid Social",
                "discount_pct": 0.15,
                "ad_spend": 2600.0,
                "start_date": "2026-06-01",
                "end_date": "2026-08-31",
            },
            {
                "campaign_id": "CAMP-VIP25",
                "campaign_name": "VIP Loyalty Exclusive 25%",
                "channel": "Email",
                "discount_pct": 0.25,
                "ad_spend": 900.0,
                "start_date": "2026-04-01",
                "end_date": "2026-10-31",
            },
            {
                "campaign_id": "CAMP-MEGA30",
                "campaign_name": "Mega Clearance 30%",
                "channel": "Search Ads",
                "discount_pct": 0.30,
                "ad_spend": 3800.0,
                "start_date": "2026-07-01",
                "end_date": "2026-09-30",
            },
            {
                "campaign_id": "CAMP-WELCOME10",
                "campaign_name": "New Customer 10% Off",
                "channel": "Affiliate",
                "discount_pct": 0.10,
                "ad_spend": 1100.0,
                "start_date": "2026-01-01",
                "end_date": "2026-10-31",
            },
        ],
    }


def generate_orders_items_refunds(
    customers_df: pd.DataFrame,
    products_df: pd.DataFrame,
    campaigns: list[dict],
    rng: random.Random,
    n_orders: int = 450,
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Generate orders, line items, and refund/delivery records with realistic anomalies."""
    clean_customers = customers_df["customer_id"].unique().tolist()
    campaign_ids = [c["campaign_id"] for c in campaigns]
    campaign_weights = [0.32, 0.16, 0.18, 0.10, 0.12, 0.12]

    # Map product_id -> numeric list_price
    prod_prices: dict[str, float] = {}
    for _, row in products_df.iterrows():
        raw_p = str(row["list_price"]).replace("$", "").strip()
        prod_prices[row["product_id"]] = float(raw_p)
    product_ids = list(prod_prices.keys())

    messy_delivered = ["Delivered", "delivered", "DELIVERED ", "delivrd", "Complete"]
    messy_cancelled = ["Cancelled", "canceled", "CANCELLED", "cancel"]
    messy_returned = ["Returned", "returned", "RETURNED", "refunded"]
    messy_pending = ["Pending", "pending", "In Transit"]

    orders_rows = []
    items_rows = []
    refunds_rows = []

    start_dt = date(2026, 3, 1)
    item_seq = 1
    event_seq = 1

    for i in range(1, n_orders + 1):
        order_id = f"ORD-{10000 + i}"
        tx_id = f"TXN-{50000 + i}"
        cust_id = None if i in (18, 94, 211, 340) else rng.choice(clean_customers)
        order_dt = start_dt + timedelta(days=rng.randint(0, 215))

        # Status distribution
        st_roll = rng.random()
        if st_roll < 0.68:
            canonical_status = "Delivered"
            raw_status = rng.choice(messy_delivered)
        elif st_roll < 0.81:
            canonical_status = "Cancelled"
            raw_status = rng.choice(messy_cancelled)
        elif st_roll < 0.94:
            canonical_status = "Returned"
            raw_status = rng.choice(messy_returned)
        else:
            canonical_status = "Pending"
            raw_status = rng.choice(messy_pending)

        camp_id = rng.choices(campaign_ids, weights=campaign_weights)[0]
        shipping_cost = round(rng.uniform(4.50, 14.00), 2)
        if i in (55, 188, 302):
            shipping_cost = -abs(shipping_cost)  # Invalid negative shipping anomaly

        order_date_str = "2099-13-45" if i in (77, 260) else _format_mixed_date(order_dt, rng)

        orders_rows.append(
            {
                "order_id": order_id,
                "transaction_id": tx_id,
                "customer_id": cust_id,
                "order_date": order_date_str,
                "order_status": raw_status,
                "campaign_id": camp_id,
                "shipping_cost": shipping_cost,
            }
        )

        # Generate 1-3 items per order
        n_items = rng.choices([1, 2, 3], weights=[0.48, 0.37, 0.15])[0]
        chosen_prods = rng.sample(product_ids, k=n_items)
        order_gross = 0.0

        for pid in chosen_prods:
            qty = rng.choices([1, 2, 3, 4], weights=[0.55, 0.28, 0.12, 0.05])[0]
            price = prod_prices[pid]

            # Inject controlled item anomalies
            raw_pid = pid
            raw_qty = qty
            raw_price: float | str = price

            if item_seq in (25, 190, 412, 610):
                raw_qty = -qty  # Negative quantity anomaly
            elif item_seq in (88, 333):
                raw_qty = 0  # Zero quantity anomaly

            if item_seq in (42, 275, 518):
                raw_pid = "PROD-999"  # Orphan product ID

            if item_seq in (15, 120, 299, 444):
                raw_price = f" ${price:.2f} "  # String currency anomaly

            order_gross += max(qty, 1) * price
            items_rows.append(
                {
                    "order_item_id": f"ITEM-{item_seq:05d}",
                    "order_id": order_id,
                    "product_id": raw_pid,
                    "quantity": raw_qty,
                    "unit_price": raw_price,
                }
            )
            item_seq += 1

        # Delivery & refund record
        delivery_dt = order_dt + timedelta(days=rng.randint(2, 7))
        delivery_date_str: str | None = _format_mixed_date(delivery_dt, rng)
        delivery_status = "Delivered"
        refund_amount = 0.0
        refund_reason = "None"

        if canonical_status == "Cancelled":
            delivery_date_str = None
            delivery_status = "Cancelled"
            refund_amount = 0.0
            refund_reason = "Order Cancelled Pre-Dispatch"
        elif canonical_status == "Pending":
            delivery_date_str = None
            delivery_status = "In Transit"
        elif canonical_status == "Returned":
            delivery_status = "Delivered_Returned"
            # Full or partial refund
            if rng.random() < 0.65:
                refund_amount = round(order_gross, 2)
                refund_reason = rng.choice(["Defective Item", "Wrong Size", "Not as Described"])
            else:
                refund_amount = round(order_gross * rng.uniform(0.30, 0.70), 2)
                refund_reason = "Partial Return"
        else:
            # Some delivered orders still suffer partial goodwill refunds (revenue leakage!)
            if rng.random() < 0.14:
                refund_amount = round(order_gross * rng.uniform(0.10, 0.35), 2)
                refund_reason = rng.choice(["Late Delivery Credit", "Damaged Packaging", "Price Match"])
            # Inject missing delivery date on a couple delivered orders
            if i in (31, 145, 290):
                delivery_date_str = None

        # Inject excess refund (> order_gross) and negative refund anomalies
        if i in (66, 199, 355):
            refund_amount = round(order_gross * 1.45, 2)
            refund_reason = "Duplicate Refund Entry Error"
        elif i in (112, 278):
            refund_amount = -25.00

        refunds_rows.append(
            {
                "event_id": f"EVT-{event_seq:05d}",
                "order_id": order_id,
                "delivery_date": delivery_date_str,
                "delivery_status": delivery_status,
                "refund_amount": refund_amount,
                "refund_reason": refund_reason,
            }
        )
        event_seq += 1

    orders_df = pd.DataFrame(orders_rows)
    items_df = pd.DataFrame(items_rows)
    refunds_df = pd.DataFrame(refunds_rows)

    # Inject duplicate transactions in orders (15 duplicates), items (10), refunds (8)
    dup_orders = orders_df.sample(n=15, random_state=SEED).copy()
    orders_df = pd.concat([orders_df, dup_orders], ignore_index=True)

    dup_items = items_df.sample(n=10, random_state=SEED).copy()
    items_df = pd.concat([items_df, dup_items], ignore_index=True)

    dup_refunds = refunds_df.sample(n=8, random_state=SEED).copy()
    refunds_df = pd.concat([refunds_df, dup_refunds], ignore_index=True)

    return orders_df, items_df, refunds_df


def main() -> None:
    """Generate and persist all raw CSV files and the mock API JSON response."""
    RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)
    np.random.seed(SEED)
    fake = Faker()
    Faker.seed(SEED)

    customers_df = generate_customers(fake, rng)
    products_df = generate_products(rng)
    campaigns_payload = generate_campaigns_api_mock()
    orders_df, items_df, refunds_df = generate_orders_items_refunds(
        customers_df, products_df, campaigns_payload["campaigns"], rng
    )

    customers_df.to_csv(RAW_DATA_DIR / "customers.csv", index=False)
    products_df.to_csv(RAW_DATA_DIR / "products.csv", index=False)
    orders_df.to_csv(RAW_DATA_DIR / "orders.csv", index=False)
    items_df.to_csv(RAW_DATA_DIR / "order_items.csv", index=False)
    refunds_df.to_csv(RAW_DATA_DIR / "refunds_deliveries.csv", index=False)

    with open(RAW_DATA_DIR / "campaigns_api_mock.json", "w", encoding="utf-8") as fh:
        json.dump(campaigns_payload, fh, indent=2)

    print(
        f"Generated raw data in {RAW_DATA_DIR}: "
        f"orders={len(orders_df)}, items={len(items_df)}, "
        f"customers={len(customers_df)}, products={len(products_df)}, "
        f"refunds_deliveries={len(refunds_df)}, campaigns={len(campaigns_payload['campaigns'])}"
    )


if __name__ == "__main__":
    main()
