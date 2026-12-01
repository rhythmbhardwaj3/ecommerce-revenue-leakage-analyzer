"""Data quality profiling, shared parsing helpers, and before-and-after reporting."""

from __future__ import annotations

from datetime import datetime
from typing import Any

import pandas as pd

from src.config import (
    CATEGORY_MAP,
    ORDER_STATUS_MAP,
    SEGMENT_MAP,
    SUPPORTED_DATE_FORMATS,
)


def parse_currency_float(value: Any) -> float | None:
    """Parse numeric or currency-formatted string (e.g. ' $49.99 ') to float."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if text == "" or text.lower() in {"nan", "none", "null"}:
        return None
    cleaned = text.replace("$", "").replace(",", "").strip()
    try:
        return float(cleaned)
    except ValueError:
        return None


def parse_mixed_date(value: Any) -> str | None:
    """Parse a date across supported formats and return ISO YYYY-MM-DD or None."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    text = str(value).strip()
    if text == "" or text.lower() in {"nan", "none", "null"}:
        return None
    for fmt in SUPPORTED_DATE_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            if 2000 <= dt.year <= 2035:
                return dt.strftime("%Y-%m-%d")
            return None
        except ValueError:
            continue
    return None


def canonicalize_label(value: Any, mapping: dict[str, str], default: str = "Unknown") -> str:
    """Standardize categorical text via a lookup dictionary."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return default
    key = str(value).strip().lower()
    return mapping.get(key, str(value).strip().title() if key else default)


def _is_iso_date(value: Any) -> bool:
    """Return True if value already matches strict YYYY-MM-DD."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return False
    text = str(value).strip()
    try:
        dt = datetime.strptime(text, "%Y-%m-%d")
        return 2000 <= dt.year <= 2035
    except ValueError:
        return False


def _has_currency_formatting(value: Any) -> bool:
    """Return True if numeric string contains currency symbols or extra whitespace."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return False
    text = str(value)
    return "$" in text or "," in text or text != text.strip()


def profile_datasets(datasets: dict[str, pd.DataFrame], stage: str) -> pd.DataFrame:
    """Profile datasets for missing values, duplicates, format issues, and invalid outliers."""
    orders = datasets["orders"]
    items = datasets["order_items"]
    customers = datasets["customers"]
    products = datasets["products"]
    refunds = datasets["refunds_deliveries"]

    # 1. Missing values across key business fields
    missing_customer_ids = int(orders["customer_id"].isna().sum())
    missing_unit_costs = int(products["unit_cost"].isna().sum())
    missing_emails = int(customers["email"].isna().sum())
    delivered_mask = orders["order_status"].astype(str).str.strip().str.lower().isin(
        {"delivered", "delivrd", "deliv", "complete", "completed"}
    )
    delivered_ids = set(orders.loc[delivered_mask, "order_id"].dropna())
    missing_delivery_dt = int(
        refunds.loc[refunds["order_id"].isin(delivered_ids), "delivery_date"].isna().sum()
    )
    total_missing = missing_customer_ids + missing_unit_costs + missing_emails + missing_delivery_dt

    # 2. Duplicates by primary keys
    dup_orders = int(orders.duplicated(subset=["order_id"]).sum())
    dup_items = int(items.duplicated(subset=["order_item_id"]).sum())
    dup_customers = int(customers.duplicated(subset=["customer_id"]).sum())
    dup_refunds = int(refunds.duplicated(subset=["event_id"]).sum())
    total_duplicates = dup_orders + dup_items + dup_customers + dup_refunds

    # 3. Inconsistent formats
    non_iso_dates = int((~orders["order_date"].apply(_is_iso_date)).sum())
    unstd_status = int(
        (~orders["order_status"].astype(str).isin(set(ORDER_STATUS_MAP.values()))).sum()
    )
    unstd_segment = int(
        (~customers["segment"].astype(str).isin(set(SEGMENT_MAP.values()))).sum()
    )
    unstd_category = int(
        (~products["category"].astype(str).isin(set(CATEGORY_MAP.values()))).sum()
    )
    messy_prices = int(
        items["unit_price"].apply(_has_currency_formatting).sum()
        + products["list_price"].apply(_has_currency_formatting).sum()
    )
    total_format_issues = non_iso_dates + unstd_status + unstd_segment + unstd_category + messy_prices

    # 4. Invalid entries & outliers
    parsed_qty = items["quantity"].apply(parse_currency_float)
    invalid_qty = int((parsed_qty.isna() | (parsed_qty <= 0)).sum())

    parsed_ship = orders["shipping_cost"].apply(parse_currency_float)
    invalid_ship = int((parsed_ship.isna() | (parsed_ship < 0)).sum())

    parsed_ref = refunds["refund_amount"].apply(parse_currency_float)
    invalid_neg_ref = int((parsed_ref.isna() | (parsed_ref < 0)).sum())

    invalid_dates = int(orders["order_date"].apply(parse_mixed_date).isna().sum())

    valid_prods = set(products["product_id"].dropna())
    orphan_prods = int((~items["product_id"].isin(valid_prods)).sum())

    # Excess refunds (refund > order gross)
    items_tmp = items.copy()
    items_tmp["_qty"] = parsed_qty.fillna(0).clip(lower=0)
    items_tmp["_price"] = items_tmp["unit_price"].apply(parse_currency_float).fillna(0)
    items_tmp["_gross"] = items_tmp["_qty"] * items_tmp["_price"]
    order_gross_map = items_tmp.groupby("order_id")["_gross"].sum().to_dict()

    excess_refunds = 0
    for _, row in refunds.iterrows():
        ref_val = parse_currency_float(row["refund_amount"]) or 0.0
        gross_val = order_gross_map.get(row["order_id"], 0.0)
        if gross_val > 0 and ref_val > gross_val + 0.01:
            excess_refunds += 1

    total_invalid = invalid_qty + invalid_ship + invalid_neg_ref + invalid_dates + orphan_prods + excess_refunds

    total_records = len(orders) + len(items) + len(customers) + len(products) + len(refunds)
    total_defects = total_missing + total_duplicates + total_format_issues + total_invalid
    quality_score = round(max(0.0, 100.0 * (1.0 - total_defects / max(total_records, 1))), 2)

    rows = [
        {"stage": stage, "dimension": "Missing Critical Values", "issue_count": total_missing, "total_records": total_records},
        {"stage": stage, "dimension": "Duplicate Records", "issue_count": total_duplicates, "total_records": total_records},
        {"stage": stage, "dimension": "Inconsistent Formats", "issue_count": total_format_issues, "total_records": total_records},
        {"stage": stage, "dimension": "Invalid Entries & Outliers", "issue_count": total_invalid, "total_records": total_records},
        {"stage": stage, "dimension": "Total Anomalies", "issue_count": total_defects, "total_records": total_records},
        {"stage": stage, "dimension": "Overall Quality Score (%)", "issue_count": quality_score, "total_records": total_records},
    ]
    return pd.DataFrame(rows)


def build_before_after_summary(before_df: pd.DataFrame, after_df: pd.DataFrame) -> pd.DataFrame:
    """Combine before-cleaning and after-cleaning profiles into a single comparison table."""
    merged = before_df[["dimension", "issue_count"]].rename(columns={"issue_count": "before_value"}).merge(
        after_df[["dimension", "issue_count"]].rename(columns={"issue_count": "after_value"}),
        on="dimension",
    )
    merged["change"] = (merged["after_value"] - merged["before_value"]).round(2)
    return merged
