# Mini-Project Documentation Report
**Title:** E-Commerce Revenue Leakage and Customer Profitability Analyzer  
**Course Track:** End-to-End Data Engineering Solution

---

## 1. Problem Statement & Objectives

### Problem Statement
An online retailer stores orders, order items, customer profiles, product costs, refunds, and delivery logs in separate CSV exports alongside campaign metadata from an external marketing API. Duplicate transactions, inconsistent order statuses, mixed date formats, missing cost fields, and partial refunds obscure true sales performance and hide revenue leakage. Finance and merchandising teams lack a unified, auditable view of net revenue and contribution margin. This project builds an automated ETL pipeline and database-backed analytics application that profiles and cleans raw records, reconstructs reconciled order outcomes into a SQLite star-schema warehouse, and delivers an interactive BI dashboard with CRUD operations to guide pricing, campaign, and inventory decisions.

### Objectives
1. Automate multi-source ingestion across heterogeneous CSV exports and a saved marketing API JSON response.
2. Profile raw data quality before and after transformation across completeness, uniqueness, format consistency, and validity.
3. Reconcile full order lifecycles (Delivered, Pending, Cancelled, Returned) and quantify revenue leakage components.
4. Store curated records in a normalized relational star-schema warehouse (`ecommerce_dw.db`) with audit logging.
5. Deliver a database-backed BI application supporting interactive charts, ranked summaries, and live Add/View/Update/Delete (CRUD) operations.

---

## 2. Dataset Description & Sources

To simulate a realistic multi-system retail environment without external credential dependencies, six deterministic source files (`seed=42`) are stored under `data/raw/`:

| Source File | Format | Raw Rows | Contents & Injected Real-World Defects |
| :--- | :--- | ---: | :--- |
| `orders.csv` | CSV | 465 | Order headers; 15 duplicate `order_id`s, mixed date formats (`YYYY-MM-DD`, `DD/MM/YYYY`, `MM-DD-YYYY`, `DD-Mon-YYYY`), 2 unparseable dates, messy status casings, 4 missing `customer_id`s, 3 negative shipping costs |
| `order_items.csv` | CSV | 750 | Line items; 10 duplicate items, 6 zero/negative quantities, 4 currency-formatted price strings (`" $49.99 "`), 3 orphan `product_id`s (`PROD-999`) |
| `customers.csv` | CSV | 103 | Customer profiles; 3 duplicate customers, 3 missing emails, unstandardized segments (`"vip"`, `"high value"`, `"at risk"`) |
| `products.csv` | CSV | 25 | Product catalog; 3 missing `unit_cost` values, messy categories (`"elec"`, `"clothing"`, `"home"`), 3 currency-formatted `list_price` strings |
| `refunds_deliveries.csv` | CSV | 458 | Delivery & refund events; 8 duplicate events, 3 missing delivery dates on delivered orders, 2 negative refunds, 3 excess refunds (`> gross_amount`) |
| `campaigns_api_mock.json` | JSON | 6 | Saved mock API payload (`v2.1`) providing discount percentages, channels, and ad spend |

---

## 3. Architecture & Data Flow Diagram

```mermaid
flowchart TB
    subgraph S["Stage 1: Multi-Source Ingestion"]
        S1["orders.csv / order_items.csv / customers.csv"]
        S2["products.csv / refunds_deliveries.csv"]
        S3["campaigns_api_mock.json"]
        ING["src/ingest.py\n(Header Validation & Extraction)"]
        S1 & S2 & S3 --> ING
    end

    subgraph Q1["Stage 2: Pre-Cleaning Quality Profiling"]
        PB["src/quality.py\nprofile_datasets(stage='Before')"]
        ING --> PB
    end

    subgraph T["Stage 3: Transformation & Reconciliation"]
        TR["src/transform.py\n- Standardize dates, statuses, segments, categories\n- Deduplicate primary keys\n- Impute missing costs & delivery dates\n- Quarantine invalid rows & cap excess refunds\n- Calculate net revenue & contribution"]
        PB --> TR
    end

    subgraph Q2["Stage 4: Post-Cleaning Validation"]
        PA["src/quality.py\nprofile_datasets(stage='After')"]
        TR --> PA
    end

    subgraph W["Stage 5: SQLite Star-Schema Warehouse"]
        DB[("data/warehouse/ecommerce_dw.db\ndim_* | fact_* | dq_* | pipeline_runs")]
        CSV_OUT["data/cleaned/*.csv\n(BI-Ready Exports)"]
        PA --> DB
        TR --> CSV_OUT
    end

    subgraph BI["Stage 6: BI Visualization & CRUD App"]
        ST["app.py (Streamlit + Plotly)\nDashboard | DQ Report | CRUD | SQL Explorer"]
        DB <--> ST
    end
```

---

## 4. Data Quality Findings & Remediation (Before vs. After)

The automated profiler (`src/quality.py`) evaluates every table before and after `src/transform.py` executes:

| Quality Dimension | Before Cleaning | After Cleaning | Change | Remediation Strategy |
| :--- | ---: | ---: | ---: | :--- |
| **Missing Critical Values** | 14 | 0 | -14 | Missing `customer_id` routed to `CUST-GUEST`; missing `unit_cost` imputed via category median cost/price ratio; missing `delivery_date` imputed as `order_date + 3 days`; missing emails filled with placeholder |
| **Duplicate Records** | 36 | 0 | -36 | Deduplicated on primary keys (`order_id`, `order_item_id`, `customer_id`, `event_id`) keeping first valid record and logging dropped rows |
| **Inconsistent Formats** | 586 | 0 | -586 | Normalized dates to ISO `YYYY-MM-DD`; canonicalized statuses, segments, and categories via lookup maps; stripped `$` and whitespace from currency fields |
| **Invalid Entries & Outliers** | 19 | 0 | -19 | Quarantined unparseable dates, `quantity <= 0`, and orphan `product_id`s; replaced negative shipping costs with median; reset negative refunds to `0.0` and capped excess refunds at `gross_amount` |
| **Total Anomalies** | **655** | **0** | **-655** | **631 row-level audit entries logged in `dq_exceptions`** |
| **Overall Quality Score (%)** | **63.63%** | **100.00%** | **+36.37%** | Formula: `100 * (1 - total_anomalies / total_records)` |

---

## 5. Transformation Logic & Star-Schema Design

### Order Outcome & Financial Reconciliation Logic
For each reconciled order in `fact_orders`:
1. $\text{Gross Amount} = \sum (\text{quantity} \times \text{unit\_price})$
2. **If `order_status == 'Cancelled'`**:
   - $\text{Cancellation Loss} = \text{Gross Amount}$
   - $\text{Discount} = 0$, $\text{Refund} = 0$, $\text{Effective COGS} = 0$, $\text{Effective Shipping} = 0$
3. **If `order_status != 'Cancelled'`**:
   - $\text{Discount Amount} = \text{Gross Amount} \times \text{discount\_pct}$
   - $\text{Refund Amount} = \min(\max(\text{raw\_refund}, 0), \text{Gross Amount})$
   - $\text{Effective COGS} = \text{COGS}_{\text{raw}}$ for `Delivered`/`Pending`, or $0.35 \times \text{COGS}_{\text{raw}}$ (unrecovered restocking/write-off cost) for `Returned`
4. $\text{Net Revenue} = \max(0, \text{Gross Amount} - \text{Cancellation Loss} - \text{Discount Amount} - \text{Refund Amount})$
5. $\text{Total Leakage} = \text{Cancellation Loss} + \text{Discount Amount} + \text{Refund Amount}$
6. $\text{Net Contribution} = \text{Net Revenue} - \text{Effective COGS} - \text{Effective Shipping}$

### Entity-Relationship (Star Schema) Diagram

```mermaid
erDiagram
    dim_customers ||--o{ fact_orders : places
    dim_campaigns ||--o{ fact_orders : attributes
    fact_orders ||--|{ fact_order_items : contains
    dim_products ||--o{ fact_order_items : describes
    fact_orders ||--o{ fact_refunds_deliveries : tracks

    dim_customers {
        TEXT customer_id PK
        TEXT customer_name
        TEXT email
        TEXT segment
        TEXT region
        TEXT signup_date
    }

    dim_products {
        TEXT product_id PK
        TEXT product_name
        TEXT category
        REAL unit_cost
        REAL list_price
    }

    dim_campaigns {
        TEXT campaign_id PK
        TEXT campaign_name
        TEXT channel
        REAL discount_pct
        REAL ad_spend
    }

    fact_orders {
        TEXT order_id PK
        TEXT customer_id FK
        TEXT campaign_id FK
        TEXT order_date
        TEXT order_status
        REAL gross_amount
        REAL discount_amount
        REAL cancellation_loss
        REAL refund_amount
        REAL net_revenue
        REAL total_leakage
        REAL net_contribution
    }

    fact_order_items {
        TEXT order_item_id PK
        TEXT order_id FK
        TEXT product_id FK
        INTEGER quantity
        REAL unit_price
        REAL line_gross
        REAL line_cogs
    }

    fact_refunds_deliveries {
        TEXT event_id PK
        TEXT order_id FK
        TEXT delivery_date
        TEXT delivery_status
        REAL refund_amount
        TEXT refund_reason
    }
```

### Storage & Distributed Processing Justification
- **Why SQL (SQLite Star Schema) over NoSQL:** E-commerce order reconciliation requires strict referential integrity (`PRAGMA foreign_keys = ON`), ACID transactions during CRUD updates, and multi-table analytical joins across customers, products, campaigns, and orders. A relational star schema eliminates duplication in dimension attributes while enabling fast aggregations. SQLite requires zero external server installation, making the project 100% reproducible on any reviewer's laptop, and its `.db` file can also be opened directly in DB Browser, DBeaver, or Metabase/Power BI (via ODBC/CSV).
- **Why Distributed Processing (e.g., Apache Spark) Was Not Needed:** The current dataset comprises ~1,800 total raw records (~465 orders), which executes end-to-end (ingestion, profiling, cleaning, reconciliation, and SQLite loading) in **~250 ms** on a single CPU core using vectorized Pandas operations. Introducing Spark JVM/cluster overhead would slow execution and add unnecessary deployment complexity. However, the pipeline stages (`ingest` → `quality` → `transform` → `load_warehouse`) are cleanly decoupled so `transform.py` could be ported to PySpark DataFrames if daily order volume grew to tens of millions of rows.

---

## 6. Tools & Technologies Used

| Layer | Technology | Justification |
| :--- | :--- | :--- |
| Ingestion & ETL | Python 3.13, Pandas | Vectorized transformations, clean CSV/JSON parsing, rapid prototyping |
| Data Warehouse | SQLite (`sqlite3`) | Serverless ACID relational storage with foreign-key enforcement and SQL queryability |
| BI Dashboard & CRUD | Streamlit + Plotly | Interactive labelled charts, KPIs, live database-backed CRUD forms, and built-in SQL Explorer |
| Data Generation | Faker + `random` | Deterministic synthetic dataset creation (`seed=42`) with controllable quality anomalies |
| Testing | `unittest` | Automated verification of ingestion, DQ metrics, financial math, and CRUD persistence |

---

## 7. Key Insights, Challenges & Solutions

### Key Business & Pipeline Findings
- **Pipeline Performance:** 465 raw order rows reconciled into 444 valid unique orders in **~250 ms**, raising data quality from **63.63% to 100.00%**.
- **Revenue Leakage Breakdown:** Across **\$71,765.17** in Gross Order Value, **\$28,099.07 (39.2%)** was lost to:
  - Refunds: **\$10,895.25**
  - Cancellations: **\$9,007.31** (59 cancelled orders)
  - Campaign Discounts: **\$8,196.51**
- **Return Margin Drag:** The 70 `Returned` orders generated \$1,534.39 in residual net revenue but resulted in **-\$630.79** net contribution due to unrecovered restocking/write-off COGS and shipping.
- **Campaign ROI Asymmetry:** `CAMP-MEGA30` (30% discount) produced \$1,293.39 in contribution before ad spend against \$3,800.00 in ad spend (**-\$2,506.61** net loss), whereas `CAMP-SPRING20` (+\$1,991.37 net of ad spend) and `CAMP-WELCOME10` (+\$1,824.30 net of ad spend) delivered positive ROI.

### Challenges Faced & Solutions
1. **Pandas `NaN` vs. `None` Checks on Missing Delivery Dates:** Using `is None` missed `np.nan` values parsed from CSVs. Switching to `pd.isna(...)` ensured all missing delivery dates on delivered orders were properly imputed and logged.
2. **SQLite File Locking on Windows During Automated Tests:** Python's `with sqlite3.connect(...) as conn:` commits transactions but does not close the connection handle. Wrapping `get_connection()` in a `@contextmanager` with explicit `conn.close()` in `finally` eliminated `ResourceWarning` and Windows file-lock errors.
3. **Double-Counting Leakage on Cancelled Orders:** Applying discounts or refunds on already-cancelled orders overstates leakage. Enforcing mutually exclusive stage rules in `_compute_order_financials()` keeps the revenue waterfall exact.

---

## 8. 10–12 Minute Viva & Live Demo Guide
1. **Minutes 0–2 (Problem & Architecture):** Walk through the 5-line problem statement and the Mermaid architecture diagram.
2. **Minutes 2–4 (Raw Data & Quality Profiling):** Show `data/raw/` messy files and Tab 2 (*Data Quality Before vs. After*), highlighting the jump from 63.63% to 100.00%.
3. **Minutes 4–7 (BI Insights):** Walk through Tab 1's Revenue Leakage Waterfall, Monthly Trend, Category Contribution, and Campaign ROI table (`CAMP-MEGA30` negative ROI finding).
4. **Minutes 7–10 (Live CRUD & SQL Demo):** In Tab 3, add a new order or update an existing order to `Returned` with a partial refund and show KPIs updating immediately; run a preset SQL query in Tab 4.
5. **Minutes 10–12 (Engineering Defense & Q&A):** Explain why SQLite Star Schema was chosen over NoSQL, why Spark wasn't needed at ~1.8k rows, and show passing `unittest` results.
