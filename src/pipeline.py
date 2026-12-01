"""End-to-end ETL pipeline orchestrator."""

from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import CLEANED_DATA_DIR, DB_PATH, RAW_FILES
from src.database import load_warehouse
from src.ingest import ingest_all_sources
from src.quality import build_before_after_summary, profile_datasets
from src.transform import transform_and_clean

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def run_pipeline(
    raw_files: dict[str, Path] | None = None,
    output_dir: Path | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Run the full ETL pipeline from raw sources to SQLite warehouse and CSV exports."""
    started = time.perf_counter()

    ingested = ingest_all_sources(raw_files or RAW_FILES)
    raw_datasets = ingested["datasets"]

    before_profile = profile_datasets(raw_datasets, stage="Before")
    transformed = transform_and_clean(raw_datasets, output_dir=output_dir or CLEANED_DATA_DIR)
    after_profile = profile_datasets(transformed["cleaned_datasets"], stage="After")

    dq_summary_df = build_before_after_summary(before_profile, after_profile)
    dest_dir = output_dir or CLEANED_DATA_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    dq_summary_df.to_csv(dest_dir / "dq_before_after_report.csv", index=False)

    duration_ms = round((time.perf_counter() - started) * 1000, 2)
    q_before = float(
        before_profile.loc[
            before_profile["dimension"] == "Overall Quality Score (%)", "issue_count"
        ].iloc[0]
    )
    q_after = float(
        after_profile.loc[
            after_profile["dimension"] == "Overall Quality Score (%)", "issue_count"
        ].iloc[0]
    )

    run_metrics = {
        "run_timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"),
        "duration_ms": duration_ms,
        "raw_order_count": len(raw_datasets["orders"]),
        "clean_order_count": len(transformed["fact_orders"]),
        "exceptions_logged": len(transformed["exceptions_df"]),
        "quality_score_before": q_before,
        "quality_score_after": q_after,
        "status": "SUCCESS",
    }

    load_warehouse(
        cleaned_datasets=transformed["cleaned_datasets"],
        fact_orders=transformed["fact_orders"],
        enriched_items=transformed["enriched_items"],
        exceptions_df=transformed["exceptions_df"],
        dq_summary_df=dq_summary_df,
        run_metrics=run_metrics,
        db_path=db_path or DB_PATH,
    )

    logger.info(
        "Pipeline finished in %.2f ms | Orders: %d -> %d | Quality: %.2f%% -> %.2f%%",
        duration_ms,
        run_metrics["raw_order_count"],
        run_metrics["clean_order_count"],
        q_before,
        q_after,
    )

    return {
        "run_metrics": run_metrics,
        "dq_summary": dq_summary_df,
        "fact_orders": transformed["fact_orders"],
        "exceptions_df": transformed["exceptions_df"],
        "api_meta": ingested["api_meta"],
    }


if __name__ == "__main__":
    result = run_pipeline()
    print("\n=== Pipeline Run Metrics ===")
    for k, v in result["run_metrics"].items():
        print(f"  {k}: {v}")
    print("\n=== Data Quality Before vs. After ===")
    print(result["dq_summary"].to_string(index=False))
