# E-Commerce Revenue Leakage & Customer Profitability Analyzer

An end-to-end Data Engineering solution and database-backed BI application that ingests multi-source e-commerce data, performs automated before-and-after data quality profiling, cleans and reconciles order lifecycles into a SQLite star-schema warehouse, and surfaces actionable insights through an interactive Streamlit + Plotly dashboard with full CRUD support.

---

## 1. Problem Statement
An online retailer stores orders, order items, customer profiles, product costs, refunds, and delivery logs in separate CSV exports alongside campaign metadata from an external marketing API. Duplicate transactions, inconsistent order statuses, mixed date formats, missing cost fields, and partial refunds obscure true sales performance and hide revenue leakage. Finance and merchandising teams lack a unified, auditable view of net revenue and contribution margin. This project builds an automated ETL pipeline and database-backed analytics application that profiles and cleans raw records, reconstructs reconciled order outcomes into a relational star-schema warehouse, and delivers an interactive dashboard with CRUD capabilities to guide pricing, campaign, and inventory decisions.

---

## 2. Architecture & Data Flow

```mermaid
flowchart LR
    subgraph Sources["1. Raw Data Sources"]
        CSV["5 CSV Files\n(orders, order_items, customers,\nproducts, refunds_deliveries)"]
        API["campaigns_api_mock.json\n(Saved Marketing API Payload)"]
    end

    subgraph ETL["2. Python ETL & Quality Engine"]
        ING["src/ingest.py\nSchema-Validated Ingestion"]
        PROF_B["src/quality.py\nBefore-Cleaning Profiler"]
        TRANS["src/transform.py\nClean, Deduplicate & Reconcile"]
        PROF_A["src/quality.py\nAfter-Cleaning Profiler"]
    end

    subgraph Storage["3. Warehouse & Exports"]
        DW[("data/warehouse/ecommerce_dw.db\nSQLite Star Schema")]
        CLEAN["data/cleaned/*.csv\nReconciled Exports"]
    end

    subgraph BI["4. Interactive App"]
        APP["app.py (Streamlit + Plotly)\nBI Charts, DQ Report, CRUD, SQL Explorer"]
    end

    CSV & API --> ING --> PROF_B --> TRANS --> PROF_A
    TRANS --> DW
    TRANS --> CLEAN
    PROF_A --> DW
    DW <--> APP
```

---

## 3. Repository Structure

```text
ecommerce-revenue-leakage-analyzer/
├── app.py                          # Streamlit BI dashboard, DQ report, CRUD & SQL Explorer
├── requirements.txt                # Python dependencies
├── README.md                       # Setup and execution guide
├── docs/
│   └── project_report.md           # Full mini-project report & 10-12 min viva script
├── scripts/
│   └── generate_raw_data.py        # Deterministic raw CSV + mock API JSON generator
├── src/
│   ├── __init__.py
│   ├── config.py                   # Paths, canonical maps & validation constants
│   ├── ingest.py                   # Multi-source CSV + JSON loader
│   ├── quality.py                  # Before/after profiling & shared parsers
│   ├── transform.py                # Cleaning, imputation & order financial reconciliation
│   ├── database.py                 # SQLite star-schema DDL, loader, CRUD & read-only SQL
│   └── pipeline.py                 # End-to-end ETL orchestrator CLI
├── data/
│   ├── raw/                        # Raw CSVs & saved mock API JSON
│   ├── cleaned/                    # Reconciled CSV outputs & DQ audit reports
│   └── warehouse/                  # SQLite database (ecommerce_dw.db)
└── tests/
    └── test_pipeline.py            # Automated unit & integration tests
```

---

## 4. Setup & How to Run

### Prerequisites
- Python 3.10+ (verified on Python 3.13.2)

### Installation
```bash
pip install -r requirements.txt
```

### 1. (Optional) Regenerate Raw Sample Data
Pre-generated raw data already lives in `data/raw/`. To regenerate it deterministically:
```bash
python scripts/generate_raw_data.py
```

### 2. Run the End-to-End ETL Pipeline
```bash
python -m src.pipeline
```
This ingests all raw sources, runs before/after quality checks, writes reconciled CSVs to `data/cleaned/`, and populates `data/warehouse/ecommerce_dw.db`.

### 3. Launch the Interactive BI Dashboard & CRUD App
```bash
streamlit run app.py
```

### 4. Run Automated Tests
```bash
python -m unittest discover -s tests -v
```

### 5. Deploy to Streamlit Community Cloud
1. Push this repository to GitHub (the raw files in `data/raw/` and `.streamlit/config.toml` are included).
2. Go to [share.streamlit.io](https://share.streamlit.io), select your repository, branch `main`, and main file path `app.py`.
3. Deploy — on first boot, `app.py` automatically runs the ETL pipeline and initializes the SQLite warehouse in ~250 ms.

---

## 5. Key Pipeline Results (Latest Verified Run)
- **Execution Time:** ~250 ms
- **Records Reconciled:** 465 raw order rows → 444 unique valid orders
- **Data Quality Improvement:** **63.63% → 100.00%** (+36.37 percentage points; 655 raw anomalies detected and resolved)
- **Financial Insights:** Across \$71,765.17 in gross order value, \$28,099.07 was lost to refunds (\$10,895.25), cancellations (\$9,007.31), and discounts (\$8,196.51), yielding \$44,333.60 net revenue and \$19,896.62 net contribution.

---

## 6. Academic Integrity & Attribution
- All synthetic datasets are generated deterministically via `scripts/generate_raw_data.py` using `Faker` and Python's standard `random` module (`seed=42`).
- No passwords, API keys, or sensitive credentials are stored in code.
- Where AI coding assistance was used to structure boilerplate or documentation, all ETL rules, schema designs, reconciliation formulas, and tests were verified end-to-end locally.
