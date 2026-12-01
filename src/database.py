"""SQLite star-schema data warehouse, pipeline run tracking, and CRUD operations."""

from __future__ import annotations

from contextlib import contextmanager
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

import pandas as pd

from src.config import DB_PATH


SCHEMA_DDL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS dim_customers (
    customer_id TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    email TEXT,
    segment TEXT NOT NULL,
    region TEXT NOT NULL,
    signup_date TEXT
);

CREATE TABLE IF NOT EXISTS dim_products (
    product_id TEXT PRIMARY KEY,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    unit_cost REAL NOT NULL,
    list_price REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_campaigns (
    campaign_id TEXT PRIMARY KEY,
    campaign_name TEXT NOT NULL,
    channel TEXT NOT NULL,
    discount_pct REAL NOT NULL,
    ad_spend REAL NOT NULL,
    start_date TEXT,
    end_date TEXT
);

CREATE TABLE IF NOT EXISTS fact_orders (
    order_id TEXT PRIMARY KEY,
    transaction_id TEXT NOT NULL,
    customer_id TEXT NOT NULL,
    order_date TEXT NOT NULL,
    order_status TEXT NOT NULL,
    campaign_id TEXT NOT NULL,
    shipping_cost REAL NOT NULL,
    item_count INTEGER NOT NULL,
    total_units INTEGER NOT NULL,
    gross_amount REAL NOT NULL,
    discount_amount REAL NOT NULL,
    cogs_raw REAL NOT NULL,
    delivery_date TEXT,
    delivery_status TEXT,
    refund_amount REAL NOT NULL,
    refund_reason TEXT,
    segment TEXT,
    region TEXT,
    campaign_name TEXT,
    channel TEXT,
    discount_pct REAL,
    cancellation_loss REAL NOT NULL,
    net_revenue REAL NOT NULL,
    effective_cogs REAL NOT NULL,
    effective_shipping REAL NOT NULL,
    total_leakage REAL NOT NULL,
    net_contribution REAL NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES dim_customers(customer_id),
    FOREIGN KEY (campaign_id) REFERENCES dim_campaigns(campaign_id)
);

CREATE TABLE IF NOT EXISTS fact_order_items (
    order_item_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    product_id TEXT NOT NULL,
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL,
    product_name TEXT,
    category TEXT,
    unit_cost REAL,
    order_date TEXT,
    order_status TEXT,
    campaign_id TEXT,
    customer_id TEXT,
    discount_pct REAL,
    line_gross REAL NOT NULL,
    line_cogs REAL NOT NULL,
    line_discount REAL NOT NULL,
    FOREIGN KEY (order_id) REFERENCES fact_orders(order_id) ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES dim_products(product_id)
);

CREATE TABLE IF NOT EXISTS fact_refunds_deliveries (
    event_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL,
    delivery_date TEXT,
    delivery_status TEXT,
    refund_amount REAL NOT NULL,
    refund_reason TEXT,
    FOREIGN KEY (order_id) REFERENCES fact_orders(order_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS dq_exceptions (
    exception_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_table TEXT NOT NULL,
    record_id TEXT NOT NULL,
    issue_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    resolution_action TEXT NOT NULL,
    raw_value TEXT
);

CREATE TABLE IF NOT EXISTS dq_summary (
    dimension TEXT PRIMARY KEY,
    before_value REAL NOT NULL,
    after_value REAL NOT NULL,
    change REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_timestamp TEXT NOT NULL,
    duration_ms REAL NOT NULL,
    raw_order_count INTEGER NOT NULL,
    clean_order_count INTEGER NOT NULL,
    exceptions_logged INTEGER NOT NULL,
    quality_score_before REAL NOT NULL,
    quality_score_after REAL NOT NULL,
    status TEXT NOT NULL
);
"""


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with FK enforcement, transaction handling, and guaranteed close."""
    target = db_path or DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=15.0)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema(db_path: Path | None = None) -> None:
    """Create all warehouse and audit tables if they do not exist."""
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_DDL)


def load_warehouse(
    cleaned_datasets: dict[str, pd.DataFrame],
    fact_orders: pd.DataFrame,
    enriched_items: pd.DataFrame,
    exceptions_df: pd.DataFrame,
    dq_summary_df: pd.DataFrame,
    run_metrics: dict[str, Any],
    db_path: Path | None = None,
) -> None:
    """Replace current warehouse snapshot with reconciled data and log the pipeline run."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        # Clear child tables before parent tables to satisfy FK constraints
        for tbl in (
            "fact_refunds_deliveries",
            "fact_order_items",
            "fact_orders",
            "dim_customers",
            "dim_products",
            "dim_campaigns",
            "dq_exceptions",
            "dq_summary",
        ):
            conn.execute(f"DELETE FROM {tbl};")

        cleaned_datasets["customers"].to_sql("dim_customers", conn, if_exists="append", index=False)
        cleaned_datasets["products"].to_sql("dim_products", conn, if_exists="append", index=False)
        cleaned_datasets["campaigns"].to_sql("dim_campaigns", conn, if_exists="append", index=False)
        fact_orders.to_sql("fact_orders", conn, if_exists="append", index=False)
        enriched_items.to_sql("fact_order_items", conn, if_exists="append", index=False)
        cleaned_datasets["refunds_deliveries"].to_sql(
            "fact_refunds_deliveries", conn, if_exists="append", index=False
        )
        if not exceptions_df.empty:
            exceptions_df.to_sql("dq_exceptions", conn, if_exists="append", index=False)
        dq_summary_df.to_sql("dq_summary", conn, if_exists="append", index=False)

        conn.execute(
            """
            INSERT INTO pipeline_runs (
                run_timestamp, duration_ms, raw_order_count, clean_order_count,
                exceptions_logged, quality_score_before, quality_score_after, status
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                run_metrics["run_timestamp"],
                run_metrics["duration_ms"],
                run_metrics["raw_order_count"],
                run_metrics["clean_order_count"],
                run_metrics["exceptions_logged"],
                run_metrics["quality_score_before"],
                run_metrics["quality_score_after"],
                run_metrics["status"],
            ),
        )


def read_table(table_name: str, db_path: Path | None = None) -> pd.DataFrame:
    """Read an entire table from the warehouse safely."""
    allowed = {
        "dim_customers",
        "dim_products",
        "dim_campaigns",
        "fact_orders",
        "fact_order_items",
        "fact_refunds_deliveries",
        "dq_exceptions",
        "dq_summary",
        "pipeline_runs",
    }
    if table_name not in allowed:
        raise ValueError(f"Unsupported table name: {table_name}")
    with get_connection(db_path) as conn:
        return pd.read_sql_query(f"SELECT * FROM {table_name};", conn)


def _compute_order_financials(
    order_status: str,
    gross_amount: float,
    cogs_raw: float,
    shipping_cost: float,
    discount_pct: float,
    refund_amount: float,
) -> dict[str, float]:
    """Compute reconciled financial metrics for a single order consistently."""
    if order_status == "Cancelled":
        cancellation_loss = round(gross_amount, 2)
        discount_amount = 0.0
        effective_refund = 0.0
        effective_cogs = 0.0
        effective_shipping = 0.0
    else:
        cancellation_loss = 0.0
        discount_amount = round(gross_amount * discount_pct, 2)
        effective_refund = round(min(max(refund_amount, 0.0), gross_amount), 2)
        effective_cogs = round(cogs_raw * 0.35, 2) if order_status == "Returned" else round(cogs_raw, 2)
        effective_shipping = round(max(shipping_cost, 0.0), 2)

    net_revenue = round(
        max(0.0, gross_amount - cancellation_loss - discount_amount - effective_refund), 2
    )
    total_leakage = round(cancellation_loss + discount_amount + effective_refund, 2)
    net_contribution = round(net_revenue - effective_cogs - effective_shipping, 2)

    return {
        "discount_amount": discount_amount,
        "cancellation_loss": cancellation_loss,
        "refund_amount": effective_refund,
        "net_revenue": net_revenue,
        "effective_cogs": effective_cogs,
        "effective_shipping": effective_shipping,
        "total_leakage": total_leakage,
        "net_contribution": net_contribution,
    }


def create_order(
    order_id: str,
    customer_id: str,
    product_id: str,
    quantity: int,
    order_date: str,
    order_status: str,
    campaign_id: str,
    shipping_cost: float,
    refund_amount: float = 0.0,
    refund_reason: str = "None",
    db_path: Path | None = None,
) -> None:
    """Insert a new single-item order into the warehouse and compute its financials."""
    order_id = order_id.strip()
    if not order_id:
        raise ValueError("Order ID cannot be empty.")
    if quantity <= 0:
        raise ValueError("Quantity must be greater than 0.")
    if shipping_cost < 0 or refund_amount < 0:
        raise ValueError("Shipping cost and refund amount cannot be negative.")

    with get_connection(db_path) as conn:
        exists = conn.execute(
            "SELECT 1 FROM fact_orders WHERE order_id = ?;", (order_id,)
        ).fetchone()
        if exists:
            raise ValueError(f"Order ID '{order_id}' already exists in the warehouse.")
        cust = conn.execute(
            "SELECT segment, region FROM dim_customers WHERE customer_id = ?;", (customer_id,)
        ).fetchone()
        if not cust:
            raise ValueError(f"Unknown customer_id: {customer_id}")

        prod = conn.execute(
            "SELECT product_name, category, unit_cost, list_price FROM dim_products WHERE product_id = ?;",
            (product_id,),
        ).fetchone()
        if not prod:
            raise ValueError(f"Unknown product_id: {product_id}")

        camp = conn.execute(
            "SELECT campaign_name, channel, discount_pct FROM dim_campaigns WHERE campaign_id = ?;",
            (campaign_id,),
        ).fetchone()
        if not camp:
            raise ValueError(f"Unknown campaign_id: {campaign_id}")

        product_name, category, unit_cost, list_price = prod
        segment, region = cust
        campaign_name, channel, discount_pct = camp

        gross_amount = round(quantity * float(list_price), 2)
        cogs_raw = round(quantity * float(unit_cost), 2)
        fin = _compute_order_financials(
            order_status=order_status,
            gross_amount=gross_amount,
            cogs_raw=cogs_raw,
            shipping_cost=shipping_cost,
            discount_pct=float(discount_pct),
            refund_amount=refund_amount,
        )

        tx_id = f"TXN-{datetime.now(timezone.utc).strftime('%H%M%S%f')[:10]}"
        item_id = f"ITEM-{order_id}"
        event_id = f"EVT-{order_id}"
        delivery_status = (
            "Cancelled" if order_status == "Cancelled"
            else ("In Transit" if order_status == "Pending" else "Delivered")
        )
        delivery_date = order_date if order_status in ("Delivered", "Returned") else None

        conn.execute(
            """
            INSERT INTO fact_orders (
                order_id, transaction_id, customer_id, order_date, order_status, campaign_id,
                shipping_cost, item_count, total_units, gross_amount, discount_amount, cogs_raw,
                delivery_date, delivery_status, refund_amount, refund_reason, segment, region,
                campaign_name, channel, discount_pct, cancellation_loss, net_revenue,
                effective_cogs, effective_shipping, total_leakage, net_contribution
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                order_id, tx_id, customer_id, order_date, order_status, campaign_id,
                round(shipping_cost, 2), 1, quantity, gross_amount, fin["discount_amount"], cogs_raw,
                delivery_date, delivery_status, fin["refund_amount"], refund_reason, segment, region,
                campaign_name, channel, float(discount_pct), fin["cancellation_loss"], fin["net_revenue"],
                fin["effective_cogs"], fin["effective_shipping"], fin["total_leakage"], fin["net_contribution"],
            ),
        )

        conn.execute(
            """
            INSERT INTO fact_order_items (
                order_item_id, order_id, product_id, quantity, unit_price, product_name,
                category, unit_cost, order_date, order_status, campaign_id, customer_id,
                discount_pct, line_gross, line_cogs, line_discount
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                item_id, order_id, product_id, quantity, float(list_price), product_name,
                category, float(unit_cost), order_date, order_status, campaign_id, customer_id,
                float(discount_pct), gross_amount, cogs_raw, fin["discount_amount"],
            ),
        )

        conn.execute(
            """
            INSERT INTO fact_refunds_deliveries (
                event_id, order_id, delivery_date, delivery_status, refund_amount, refund_reason
            ) VALUES (?, ?, ?, ?, ?, ?);
            """,
            (event_id, order_id, delivery_date, delivery_status, fin["refund_amount"], refund_reason),
        )


def update_order(
    order_id: str,
    order_status: str,
    refund_amount: float,
    refund_reason: str,
    db_path: Path | None = None,
) -> None:
    """Update an order's status and refund details, recalculating all revenue metrics."""
    if refund_amount < 0:
        raise ValueError("Refund amount cannot be negative.")

    with get_connection(db_path) as conn:
        row = conn.execute(
            """
            SELECT gross_amount, cogs_raw, shipping_cost, discount_pct
            FROM fact_orders WHERE order_id = ?;
            """,
            (order_id,),
        ).fetchone()
        if not row:
            raise ValueError(f"Order not found: {order_id}")

        gross_amount, cogs_raw, shipping_cost, discount_pct = row
        fin = _compute_order_financials(
            order_status=order_status,
            gross_amount=float(gross_amount),
            cogs_raw=float(cogs_raw),
            shipping_cost=float(shipping_cost),
            discount_pct=float(discount_pct or 0.0),
            refund_amount=refund_amount,
        )

        delivery_status = (
            "Cancelled" if order_status == "Cancelled"
            else ("In Transit" if order_status == "Pending" else ("Delivered_Returned" if order_status == "Returned" else "Delivered"))
        )

        conn.execute(
            """
            UPDATE fact_orders
            SET order_status = ?,
                delivery_status = ?,
                discount_amount = ?,
                cancellation_loss = ?,
                refund_amount = ?,
                refund_reason = ?,
                net_revenue = ?,
                effective_cogs = ?,
                effective_shipping = ?,
                total_leakage = ?,
                net_contribution = ?
            WHERE order_id = ?;
            """,
            (
                order_status,
                delivery_status,
                fin["discount_amount"],
                fin["cancellation_loss"],
                fin["refund_amount"],
                refund_reason,
                fin["net_revenue"],
                fin["effective_cogs"],
                fin["effective_shipping"],
                fin["total_leakage"],
                fin["net_contribution"],
                order_id,
            ),
        )
        conn.execute(
            "UPDATE fact_order_items SET order_status = ? WHERE order_id = ?;",
            (order_status, order_id),
        )
        conn.execute(
            """
            UPDATE fact_refunds_deliveries
            SET delivery_status = ?, refund_amount = ?, refund_reason = ?
            WHERE order_id = ?;
            """,
            (delivery_status, fin["refund_amount"], refund_reason, order_id),
        )


def delete_order(order_id: str, db_path: Path | None = None) -> int:
    """Delete an order (cascades to line items and refund events) and return rows deleted."""
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM fact_orders WHERE order_id = ?;", (order_id,))
        return cur.rowcount


def execute_readonly_query(sql: str, db_path: Path | None = None) -> pd.DataFrame:
    """Execute a safe read-only SELECT query against the SQLite warehouse."""
    normalized = sql.strip().lstrip("(").upper()
    if not (normalized.startswith("SELECT") or normalized.startswith("WITH") or normalized.startswith("PRAGMA")):
        raise ValueError("Only read-only SELECT / WITH / PRAGMA queries are permitted in the SQL Explorer.")
    if re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|REPLACE|ATTACH|DETACH|VACUUM)\b", normalized):
        raise ValueError("Write or DDL statements are blocked in the read-only SQL Explorer.")
    if normalized.startswith("PRAGMA") and "=" in normalized:
        raise ValueError("Write PRAGMA assignments are blocked in the read-only SQL Explorer.")

    with get_connection(db_path) as conn:
        return pd.read_sql_query(sql, conn)
