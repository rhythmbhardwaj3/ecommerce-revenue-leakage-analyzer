"""Automated test suite for ingestion, quality profiling, ETL, reconciliation, and CRUD."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.config import RAW_FILES
from src.database import (
    create_order,
    delete_order,
    execute_readonly_query,
    read_table,
    update_order,
)
from src.ingest import ingest_all_sources
from src.pipeline import run_pipeline


class TestEcommercePipeline(unittest.TestCase):
    """End-to-end tests using isolated temporary output and SQLite database files."""

    def test_ingest_all_sources(self) -> None:
        result = ingest_all_sources(RAW_FILES)
        datasets = result["datasets"]
        self.assertEqual(
            set(datasets.keys()),
            {"orders", "order_items", "customers", "products", "refunds_deliveries", "campaigns"},
        )
        self.assertGreater(len(datasets["orders"]), 400)
        self.assertEqual(result["api_meta"]["status"] if "status" in result["api_meta"] else "ok", "ok")
        self.assertGreaterEqual(len(datasets["campaigns"]), 5)

    def test_pipeline_quality_and_reconciliation_math(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            res = run_pipeline(
                raw_files=RAW_FILES,
                output_dir=tmp_path / "cleaned",
                db_path=tmp_path / "test_dw.db",
            )
            metrics = res["run_metrics"]
            self.assertEqual(metrics["status"], "SUCCESS")
            self.assertLess(metrics["quality_score_before"], 80.0)
            self.assertEqual(metrics["quality_score_after"], 100.0)
            self.assertGreater(metrics["exceptions_logged"], 100)

            fact_orders = res["fact_orders"]
            self.assertFalse(fact_orders.empty)
            self.assertEqual(fact_orders["order_id"].duplicated().sum(), 0)

            # Verify exact reconciliation identities across every order
            for _, row in fact_orders.iterrows():
                expected_net = round(
                    max(
                        0.0,
                        row["gross_amount"]
                        - row["cancellation_loss"]
                        - row["discount_amount"]
                        - row["refund_amount"],
                    ),
                    2,
                )
                self.assertAlmostEqual(row["net_revenue"], expected_net, places=2)
                expected_contrib = round(
                    row["net_revenue"] - row["effective_cogs"] - row["effective_shipping"],
                    2,
                )
                self.assertAlmostEqual(row["net_contribution"], expected_contrib, places=2)
                self.assertLessEqual(row["refund_amount"], row["gross_amount"] + 0.01)

    def test_sqlite_crud_and_readonly_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            db_file = tmp_path / "crud_dw.db"
            run_pipeline(
                raw_files=RAW_FILES,
                output_dir=tmp_path / "cleaned",
                db_path=db_file,
            )

            # Create
            create_order(
                order_id="ORD-TEST-001",
                customer_id="CUST-0001",
                product_id="PROD-001",
                quantity=2,
                order_date="2026-10-12",
                order_status="Delivered",
                campaign_id="CAMP-NONE",
                shipping_cost=8.00,
                refund_amount=0.0,
                refund_reason="None",
                db_path=db_file,
            )
            orders_df = read_table("fact_orders", db_path=db_file)
            created = orders_df[orders_df["order_id"] == "ORD-TEST-001"]
            self.assertEqual(len(created), 1)
            self.assertAlmostEqual(float(created["gross_amount"].iloc[0]), 359.98, places=2)

            # Update to partial refund / returned
            update_order(
                order_id="ORD-TEST-001",
                order_status="Returned",
                refund_amount=150.00,
                refund_reason="Partial Defect",
                db_path=db_file,
            )
            updated_df = read_table("fact_orders", db_path=db_file)
            updated = updated_df[updated_df["order_id"] == "ORD-TEST-001"].iloc[0]
            self.assertEqual(updated["order_status"], "Returned")
            self.assertAlmostEqual(float(updated["refund_amount"]), 150.00, places=2)
            self.assertAlmostEqual(float(updated["net_revenue"]), 209.98, places=2)

            # Read-only SQL guard (including multiline DML and PRAGMA assignment)
            select_df = execute_readonly_query(
                "SELECT order_status, COUNT(*) AS cnt FROM fact_orders GROUP BY order_status;",
                db_path=db_file,
            )
            self.assertFalse(select_df.empty)
            pragma_df = execute_readonly_query("PRAGMA table_info(fact_orders);", db_path=db_file)
            self.assertFalse(pragma_df.empty)
            with self.assertRaises(ValueError):
                execute_readonly_query("DELETE\nFROM fact_orders;", db_path=db_file)
            with self.assertRaises(ValueError):
                execute_readonly_query("PRAGMA foreign_keys = OFF;", db_path=db_file)

            # Duplicate & empty order_id validation
            with self.assertRaises(ValueError):
                create_order(
                    order_id="ORD-TEST-001",
                    customer_id="CUST-0001",
                    product_id="PROD-001",
                    quantity=1,
                    order_date="2026-10-12",
                    order_status="Delivered",
                    campaign_id="CAMP-NONE",
                    shipping_cost=5.0,
                    db_path=db_file,
                )
            with self.assertRaises(ValueError):
                create_order(
                    order_id="   ",
                    customer_id="CUST-0001",
                    product_id="PROD-001",
                    quantity=1,
                    order_date="2026-10-12",
                    order_status="Delivered",
                    campaign_id="CAMP-NONE",
                    shipping_cost=5.0,
                    db_path=db_file,
                )

            # Delete (verify cascade)
            deleted = delete_order("ORD-TEST-001", db_path=db_file)
            self.assertEqual(deleted, 1)
            items_df = read_table("fact_order_items", db_path=db_file)
            self.assertEqual(len(items_df[items_df["order_id"] == "ORD-TEST-001"]), 0)


if __name__ == "__main__":
    unittest.main()
