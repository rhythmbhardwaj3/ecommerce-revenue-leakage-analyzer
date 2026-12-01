"""ETL transformation module: cleaning, standardization, deduplication, and reconciliation."""

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import (
    CATEGORY_MAP,
    CLEANED_DATA_DIR,
    ORDER_STATUS_MAP,
    SEGMENT_MAP,
)
from src.quality import (
    canonicalize_label,
    parse_currency_float,
    parse_mixed_date,
)


def _log_exception(
    exceptions: list[dict[str, Any]],
    source_table: str,
    record_id: Any,
    issue_type: str,
    severity: str,
    resolution_action: str,
    raw_value: Any,
) -> None:
    """Append a structured data-quality exception entry."""
    exceptions.append(
        {
            "source_table": source_table,
            "record_id": str(record_id),
            "issue_type": issue_type,
            "severity": severity,
            "resolution_action": resolution_action,
            "raw_value": "" if raw_value is None else str(raw_value),
        }
    )


def _clean_customers(raw_df: pd.DataFrame, exceptions: list[dict[str, Any]]) -> pd.DataFrame:
    """Clean, deduplicate, and standardize customer records."""
    df = raw_df.copy()

    dup_mask = df.duplicated(subset=["customer_id"], keep="first")
    for _, row in df[dup_mask].iterrows():
        _log_exception(
            exceptions, "customers", row["customer_id"], "Duplicate Customer",
            "Medium", "Dropped duplicate customer row", row["customer_id"],
        )
    df = df[~dup_mask].copy()

    missing_email = df["email"].isna()
    for _, row in df[missing_email].iterrows():
        _log_exception(
            exceptions, "customers", row["customer_id"], "Missing Email",
            "Low", "Filled placeholder email", None,
        )
    df["email"] = df["email"].fillna("unknown@missing.local")

    raw_seg = df["segment"].copy()
    df["segment"] = df["segment"].apply(lambda v: canonicalize_label(v, SEGMENT_MAP, default="Regular"))
    for idx, changed in (raw_seg.astype(str) != df["segment"]).items():
        if changed:
            _log_exception(
                exceptions, "customers", df.loc[idx, "customer_id"], "Inconsistent Segment",
                "Low", f"Standardized to '{df.loc[idx, 'segment']}'", raw_seg.loc[idx],
            )

    df["signup_date"] = df["signup_date"].apply(parse_mixed_date).fillna("2025-01-01")

    if "CUST-GUEST" not in set(df["customer_id"]):
        guest_row = pd.DataFrame(
            [
                {
                    "customer_id": "CUST-GUEST",
                    "customer_name": "Guest Customer (Unattributed)",
                    "email": "guest@missing.local",
                    "segment": "New",
                    "region": "Unknown",
                    "signup_date": "2026-01-01",
                }
            ]
        )
        df = pd.concat([df, guest_row], ignore_index=True)

    return df.reset_index(drop=True)


def _clean_products(raw_df: pd.DataFrame, exceptions: list[dict[str, Any]]) -> pd.DataFrame:
    """Clean product catalog, parse prices, standardize categories, and impute missing costs."""
    df = raw_df.copy()
    df = df.drop_duplicates(subset=["product_id"], keep="first").copy()

    raw_cat = df["category"].copy()
    df["category"] = df["category"].apply(lambda v: canonicalize_label(v, CATEGORY_MAP, default="General"))
    for idx, changed in (raw_cat.astype(str) != df["category"]).items():
        if changed:
            _log_exception(
                exceptions, "products", df.loc[idx, "product_id"], "Inconsistent Category",
                "Low", f"Standardized to '{df.loc[idx, 'category']}'", raw_cat.loc[idx],
            )

    raw_price = df["list_price"].copy()
    df["list_price"] = df["list_price"].apply(parse_currency_float)
    for idx, val in raw_price.items():
        if "$" in str(val) or str(val) != str(val).strip():
            _log_exception(
                exceptions, "products", df.loc[idx, "product_id"], "Currency Format String",
                "Low", f"Parsed numeric list_price={df.loc[idx, 'list_price']}", val,
            )

    df["unit_cost"] = df["unit_cost"].apply(parse_currency_float)
    # Impute missing unit_cost using category median cost/price ratio
    valid = df.dropna(subset=["unit_cost", "list_price"]).copy()
    valid["ratio"] = valid["unit_cost"] / valid["list_price"]
    cat_ratios = valid.groupby("category")["ratio"].median().to_dict()
    global_ratio = float(valid["ratio"].median()) if not valid.empty else 0.45

    missing_cost_mask = df["unit_cost"].isna()
    for idx in df[missing_cost_mask].index:
        cat = df.loc[idx, "category"]
        price = df.loc[idx, "list_price"] or 0.0
        imputed = round(price * cat_ratios.get(cat, global_ratio), 2)
        df.loc[idx, "unit_cost"] = imputed
        _log_exception(
            exceptions, "products", df.loc[idx, "product_id"], "Missing Unit Cost",
            "High", f"Imputed via category median margin ({imputed})", None,
        )

    return df.reset_index(drop=True)


def _clean_orders(
    raw_df: pd.DataFrame,
    valid_customer_ids: set[str],
    valid_campaign_ids: set[str],
    exceptions: list[dict[str, Any]],
) -> pd.DataFrame:
    """Clean, deduplicate, and standardize order headers."""
    df = raw_df.copy()

    dup_mask = df.duplicated(subset=["order_id"], keep="first")
    for _, row in df[dup_mask].iterrows():
        _log_exception(
            exceptions, "orders", row["order_id"], "Duplicate Transaction",
            "High", "Removed duplicate order_id", row["transaction_id"],
        )
    df = df[~dup_mask].copy()

    # Standardize order_date & quarantine unparseable dates
    raw_dates = df["order_date"].copy()
    df["order_date"] = df["order_date"].apply(parse_mixed_date)
    invalid_date_mask = df["order_date"].isna()
    for idx in df[invalid_date_mask].index:
        _log_exception(
            exceptions, "orders", df.loc[idx, "order_id"], "Invalid Order Date",
            "High", "Quarantined order with unparseable date", raw_dates.loc[idx],
        )
    for idx in df[~invalid_date_mask].index:
        if str(raw_dates.loc[idx]).strip() != df.loc[idx, "order_date"]:
            _log_exception(
                exceptions, "orders", df.loc[idx, "order_id"], "Non-ISO Date Format",
                "Low", f"Normalized to {df.loc[idx, 'order_date']}", raw_dates.loc[idx],
            )
    df = df[~invalid_date_mask].copy()

    # Standardize order_status
    raw_status = df["order_status"].copy()
    df["order_status"] = df["order_status"].apply(
        lambda v: canonicalize_label(v, ORDER_STATUS_MAP, default="Pending")
    )
    for idx in df.index:
        if str(raw_status.loc[idx]) != df.loc[idx, "order_status"]:
            _log_exception(
                exceptions, "orders", df.loc[idx, "order_id"], "Inconsistent Status",
                "Low", f"Standardized to '{df.loc[idx, 'order_status']}'", raw_status.loc[idx],
            )

    # Missing or unknown customer_id -> CUST-GUEST
    missing_cust = df["customer_id"].isna() | (~df["customer_id"].isin(valid_customer_ids))
    for idx in df[missing_cust].index:
        _log_exception(
            exceptions, "orders", df.loc[idx, "order_id"], "Missing/Unknown Customer",
            "Medium", "Assigned to CUST-GUEST", df.loc[idx, "customer_id"],
        )
        df.loc[idx, "customer_id"] = "CUST-GUEST"

    # Campaign fallback
    df["campaign_id"] = df["campaign_id"].where(df["campaign_id"].isin(valid_campaign_ids), "CAMP-NONE")

    # Shipping cost validation
    df["shipping_cost"] = df["shipping_cost"].apply(parse_currency_float)
    pos_ship = df.loc[df["shipping_cost"].notna() & (df["shipping_cost"] >= 0), "shipping_cost"]
    median_ship = round(float(pos_ship.median()), 2) if not pos_ship.empty else 7.50
    bad_ship = df["shipping_cost"].isna() | (df["shipping_cost"] < 0)
    for idx in df[bad_ship].index:
        _log_exception(
            exceptions, "orders", df.loc[idx, "order_id"], "Invalid Shipping Cost",
            "Medium", f"Replaced negative/null shipping with median ({median_ship})", df.loc[idx, "shipping_cost"],
        )
        df.loc[idx, "shipping_cost"] = median_ship

    return df.reset_index(drop=True)


def _clean_order_items(
    raw_df: pd.DataFrame,
    valid_order_ids: set[str],
    valid_product_ids: set[str],
    exceptions: list[dict[str, Any]],
) -> pd.DataFrame:
    """Clean order line items, remove duplicates, invalid quantities, and orphan products."""
    df = raw_df.copy()

    dup_mask = df.duplicated(subset=["order_item_id"], keep="first")
    for _, row in df[dup_mask].iterrows():
        _log_exception(
            exceptions, "order_items", row["order_item_id"], "Duplicate Order Item",
            "Medium", "Dropped duplicate line item", row["order_id"],
        )
    df = df[~dup_mask].copy()

    raw_price = df["unit_price"].copy()
    df["unit_price"] = df["unit_price"].apply(parse_currency_float)
    for idx in df.index:
        raw_val = str(raw_price.loc[idx])
        if "$" in raw_val or raw_val != raw_val.strip():
            _log_exception(
                exceptions, "order_items", df.loc[idx, "order_item_id"], "Currency Format String",
                "Low", f"Parsed numeric unit_price={df.loc[idx, 'unit_price']}", raw_val,
            )

    df["quantity"] = df["quantity"].apply(parse_currency_float)
    invalid_qty = df["quantity"].isna() | (df["quantity"] <= 0)
    for idx in df[invalid_qty].index:
        _log_exception(
            exceptions, "order_items", df.loc[idx, "order_item_id"], "Invalid Quantity (<=0)",
            "High", "Quarantined invalid line item", df.loc[idx, "quantity"],
        )
    df = df[~invalid_qty].copy()
    df["quantity"] = df["quantity"].astype(int)

    orphan_prod = ~df["product_id"].isin(valid_product_ids)
    for idx in df[orphan_prod].index:
        _log_exception(
            exceptions, "order_items", df.loc[idx, "order_item_id"], "Orphan Product ID",
            "High", "Quarantined unmapped product reference", df.loc[idx, "product_id"],
        )
    df = df[~orphan_prod].copy()

    df = df[df["order_id"].isin(valid_order_ids)].copy()
    return df.reset_index(drop=True)


def _clean_refunds(
    raw_df: pd.DataFrame,
    orders_df: pd.DataFrame,
    order_gross_map: dict[str, float],
    exceptions: list[dict[str, Any]],
) -> pd.DataFrame:
    """Clean delivery & refund events, normalize dates, and cap invalid refund values."""
    df = raw_df.copy()

    dup_mask = df.duplicated(subset=["event_id"], keep="first")
    for _, row in df[dup_mask].iterrows():
        _log_exception(
            exceptions, "refunds_deliveries", row["event_id"], "Duplicate Refund/Delivery Event",
            "Medium", "Dropped duplicate event", row["order_id"],
        )
    df = df[~dup_mask].copy()
    df = df[df["order_id"].isin(set(orders_df["order_id"]))].copy()

    order_date_map = orders_df.set_index("order_id")["order_date"].to_dict()
    order_status_map = orders_df.set_index("order_id")["order_status"].to_dict()

    raw_dates = df["delivery_date"].copy()
    df["delivery_date"] = df["delivery_date"].apply(parse_mixed_date)

    for idx in df.index:
        oid = df.loc[idx, "order_id"]
        status = order_status_map.get(oid)
        if pd.isna(df.loc[idx, "delivery_date"]) and status == "Delivered":
            base_dt = datetime.strptime(order_date_map[oid], "%Y-%m-%d")
            imputed_dt = (base_dt + timedelta(days=3)).strftime("%Y-%m-%d")
            df.loc[idx, "delivery_date"] = imputed_dt
            _log_exception(
                exceptions, "refunds_deliveries", df.loc[idx, "event_id"], "Missing Delivery Date",
                "Low", f"Imputed order_date + 3d ({imputed_dt})", raw_dates.loc[idx],
            )

    df["refund_amount"] = df["refund_amount"].apply(parse_currency_float).fillna(0.0)
    for idx in df.index:
        oid = df.loc[idx, "order_id"]
        ref = df.loc[idx, "refund_amount"]
        gross = order_gross_map.get(oid, 0.0)
        if ref < 0:
            _log_exception(
                exceptions, "refunds_deliveries", df.loc[idx, "event_id"], "Negative Refund Amount",
                "High", "Reset negative refund to 0.0", ref,
            )
            df.loc[idx, "refund_amount"] = 0.0
        elif gross > 0 and ref > gross + 0.01:
            _log_exception(
                exceptions, "refunds_deliveries", df.loc[idx, "event_id"], "Excess Refund (> Gross)",
                "High", f"Capped refund from {ref:.2f} to order gross {gross:.2f}", ref,
            )
            df.loc[idx, "refund_amount"] = round(gross, 2)

    df["refund_reason"] = df["refund_reason"].fillna("None")
    return df.reset_index(drop=True)


def reconcile_order_financials(
    orders_df: pd.DataFrame,
    items_df: pd.DataFrame,
    products_df: pd.DataFrame,
    customers_df: pd.DataFrame,
    campaigns_df: pd.DataFrame,
    refunds_df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Reconstruct order outcomes, revenue leakage components, and net contribution."""
    prod_lookup = products_df[["product_id", "product_name", "category", "unit_cost"]].copy()
    camp_lookup = campaigns_df[["campaign_id", "campaign_name", "channel", "discount_pct"]].copy()
    camp_lookup["discount_pct"] = camp_lookup["discount_pct"].astype(float)

    enriched_items = (
        items_df.merge(prod_lookup, on="product_id", how="left")
        .merge(orders_df[["order_id", "order_date", "order_status", "campaign_id", "customer_id"]], on="order_id", how="left")
        .merge(camp_lookup[["campaign_id", "discount_pct"]], on="campaign_id", how="left")
    )
    enriched_items["discount_pct"] = enriched_items["discount_pct"].fillna(0.0)
    enriched_items["line_gross"] = (enriched_items["quantity"] * enriched_items["unit_price"]).round(2)
    enriched_items["line_cogs"] = (enriched_items["quantity"] * enriched_items["unit_cost"]).round(2)
    enriched_items["line_discount"] = (
        enriched_items["line_gross"] * enriched_items["discount_pct"]
    ).where(enriched_items["order_status"] != "Cancelled", 0.0).round(2)

    order_aggs = (
        enriched_items.groupby("order_id", as_index=False)
        .agg(
            item_count=("order_item_id", "count"),
            total_units=("quantity", "sum"),
            gross_amount=("line_gross", "sum"),
            discount_amount=("line_discount", "sum"),
            cogs_raw=("line_cogs", "sum"),
        )
    )

    refund_aggs = (
        refunds_df.groupby("order_id", as_index=False)
        .agg(
            delivery_date=("delivery_date", "first"),
            delivery_status=("delivery_status", "first"),
            refund_amount=("refund_amount", "sum"),
            refund_reason=("refund_reason", "first"),
        )
    )

    fact_orders = (
        orders_df.merge(order_aggs, on="order_id", how="inner")
        .merge(refund_aggs, on="order_id", how="left")
        .merge(customers_df[["customer_id", "segment", "region"]], on="customer_id", how="left")
        .merge(camp_lookup[["campaign_id", "campaign_name", "channel", "discount_pct"]], on="campaign_id", how="left")
    )

    fact_orders["refund_amount"] = fact_orders["refund_amount"].fillna(0.0).round(2)
    fact_orders["refund_reason"] = fact_orders["refund_reason"].fillna("None")

    is_cancelled = fact_orders["order_status"] == "Cancelled"
    is_returned = fact_orders["order_status"] == "Returned"

    fact_orders["cancellation_loss"] = fact_orders["gross_amount"].where(is_cancelled, 0.0).round(2)
    fact_orders["discount_amount"] = fact_orders["discount_amount"].where(~is_cancelled, 0.0).round(2)
    fact_orders["refund_amount"] = fact_orders["refund_amount"].where(~is_cancelled, 0.0).round(2)

    # Cap total discount + refund so net_revenue never goes negative
    fact_orders["net_revenue"] = (
        fact_orders["gross_amount"]
        - fact_orders["cancellation_loss"]
        - fact_orders["discount_amount"]
        - fact_orders["refund_amount"]
    ).clip(lower=0.0).round(2)

    # Cancelled orders incur 0 COGS & 0 shipping; Returned orders absorb 35% restocking/write-off cost
    fact_orders["effective_cogs"] = fact_orders["cogs_raw"].where(~is_cancelled, 0.0)
    fact_orders.loc[is_returned, "effective_cogs"] = (fact_orders.loc[is_returned, "cogs_raw"] * 0.35)
    fact_orders["effective_cogs"] = fact_orders["effective_cogs"].round(2)

    fact_orders["effective_shipping"] = fact_orders["shipping_cost"].where(~is_cancelled, 0.0).round(2)
    fact_orders["total_leakage"] = (
        fact_orders["cancellation_loss"] + fact_orders["discount_amount"] + fact_orders["refund_amount"]
    ).round(2)
    fact_orders["net_contribution"] = (
        fact_orders["net_revenue"] - fact_orders["effective_cogs"] - fact_orders["effective_shipping"]
    ).round(2)

    return fact_orders, enriched_items


def transform_and_clean(
    raw_datasets: dict[str, pd.DataFrame],
    output_dir: Path | None = None,
) -> dict[str, Any]:
    """Execute full cleaning, standardization, reconciliation, and CSV export."""
    exceptions: list[dict[str, Any]] = []

    campaigns_df = raw_datasets["campaigns"].copy()
    campaigns_df["discount_pct"] = campaigns_df["discount_pct"].astype(float)
    campaigns_df["ad_spend"] = campaigns_df["ad_spend"].astype(float)

    customers_df = _clean_customers(raw_datasets["customers"], exceptions)
    products_df = _clean_products(raw_datasets["products"], exceptions)
    orders_df = _clean_orders(
        raw_datasets["orders"],
        set(customers_df["customer_id"]),
        set(campaigns_df["campaign_id"]),
        exceptions,
    )
    items_df = _clean_order_items(
        raw_datasets["order_items"],
        set(orders_df["order_id"]),
        set(products_df["product_id"]),
        exceptions,
    )

    # Keep only orders that still have at least 1 valid item
    orders_with_items = set(items_df["order_id"])
    orders_df = orders_df[orders_df["order_id"].isin(orders_with_items)].reset_index(drop=True)

    order_gross_map = (
        items_df.assign(_g=items_df["quantity"] * items_df["unit_price"])
        .groupby("order_id")["_g"]
        .sum()
        .to_dict()
    )
    refunds_df = _clean_refunds(
        raw_datasets["refunds_deliveries"],
        orders_df,
        order_gross_map,
        exceptions,
    )

    fact_orders, enriched_items = reconcile_order_financials(
        orders_df, items_df, products_df, customers_df, campaigns_df, refunds_df
    )
    exceptions_df = pd.DataFrame(exceptions)

    cleaned_datasets = {
        "orders": orders_df,
        "order_items": items_df,
        "customers": customers_df,
        "products": products_df,
        "refunds_deliveries": refunds_df,
        "campaigns": campaigns_df,
    }

    dest_dir = output_dir or CLEANED_DATA_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    fact_orders.to_csv(dest_dir / "reconciled_orders.csv", index=False)
    enriched_items.to_csv(dest_dir / "reconciled_order_items.csv", index=False)
    customers_df.to_csv(dest_dir / "clean_customers.csv", index=False)
    products_df.to_csv(dest_dir / "clean_products.csv", index=False)
    if not exceptions_df.empty:
        exceptions_df.to_csv(dest_dir / "dq_exceptions.csv", index=False)

    return {
        "cleaned_datasets": cleaned_datasets,
        "fact_orders": fact_orders,
        "enriched_items": enriched_items,
        "exceptions_df": exceptions_df,
    }
