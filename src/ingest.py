"""Automated multi-source data ingestion module (CSV files + saved mock API JSON)."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import pandas as pd

from src.config import EXPECTED_COLUMNS, RAW_FILES

logger = logging.getLogger(__name__)


def _validate_columns(df: pd.DataFrame, table_name: str) -> None:
    """Ensure all required source columns are present in the ingested DataFrame."""
    expected = set(EXPECTED_COLUMNS[table_name])
    missing = expected - set(df.columns)
    if missing:
        raise ValueError(f"Source '{table_name}' is missing required columns: {sorted(missing)}")


def load_campaigns_from_api_mock(api_path: Path | None = None) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Load campaign discount and ad-spend data from a saved mock API JSON payload."""
    path = api_path or RAW_FILES["campaigns_api"]
    if not path.exists():
        raise FileNotFoundError(f"Campaign API mock file not found: {path}")

    with open(path, "r", encoding="utf-8") as fh:
        payload = json.load(fh)

    if payload.get("status") != "ok" or "campaigns" not in payload:
        raise ValueError(f"Invalid API mock payload structure in {path}")

    campaigns_df = pd.DataFrame(payload["campaigns"])
    meta = {
        "source": payload.get("source", "mock_api"),
        "api_version": payload.get("api_version", "unknown"),
        "fetched_at": payload.get("fetched_at", "unknown"),
        "record_count": len(campaigns_df),
    }
    return campaigns_df, meta


def ingest_all_sources(raw_files: dict[str, Path] | None = None) -> dict[str, Any]:
    """Ingest all CSV datasets and mock API campaign metadata into memory."""
    files = raw_files or RAW_FILES
    datasets: dict[str, pd.DataFrame] = {}

    for key in ("orders", "order_items", "customers", "products", "refunds_deliveries"):
        path = files[key]
        if not path.exists():
            raise FileNotFoundError(f"Required raw file not found: {path}")
        df = pd.read_csv(path, dtype=str, keep_default_na=True)
        _validate_columns(df, key)
        datasets[key] = df
        logger.info("Ingested %s: %d rows from %s", key, len(df), path.name)

    campaigns_df, api_meta = load_campaigns_from_api_mock(files["campaigns_api"])
    datasets["campaigns"] = campaigns_df
    logger.info("Ingested campaigns API mock: %d rows", len(campaigns_df))

    return {
        "datasets": datasets,
        "api_meta": api_meta,
        "raw_counts": {k: len(v) for k, v in datasets.items()},
    }
