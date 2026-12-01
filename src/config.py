"""Central configuration, file paths, and standardization rules for the ETL pipeline."""

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
RAW_DATA_DIR = DATA_DIR / "raw"
CLEANED_DATA_DIR = DATA_DIR / "cleaned"
WAREHOUSE_DIR = DATA_DIR / "warehouse"
DB_PATH = WAREHOUSE_DIR / "ecommerce_dw.db"

RAW_FILES = {
    "orders": RAW_DATA_DIR / "orders.csv",
    "order_items": RAW_DATA_DIR / "order_items.csv",
    "customers": RAW_DATA_DIR / "customers.csv",
    "products": RAW_DATA_DIR / "products.csv",
    "refunds_deliveries": RAW_DATA_DIR / "refunds_deliveries.csv",
    "campaigns_api": RAW_DATA_DIR / "campaigns_api_mock.json",
}

ORDER_STATUS_MAP = {
    "delivered": "Delivered",
    "delivrd": "Delivered",
    "deliv": "Delivered",
    "complete": "Delivered",
    "completed": "Delivered",
    "cancelled": "Cancelled",
    "canceled": "Cancelled",
    "cancel": "Cancelled",
    "returned": "Returned",
    "return": "Returned",
    "refunded": "Returned",
    "pending": "Pending",
    "processing": "Pending",
    "in transit": "Pending",
}

SEGMENT_MAP = {
    "vip": "VIP",
    "high value": "VIP",
    "regular": "Regular",
    "standard": "Regular",
    "new": "New",
    "at-risk": "At-Risk",
    "at risk": "At-Risk",
}

CATEGORY_MAP = {
    "electronics": "Electronics",
    "elec": "Electronics",
    "apparel": "Apparel",
    "clothing": "Apparel",
    "home & kitchen": "Home & Kitchen",
    "home": "Home & Kitchen",
    "beauty": "Beauty & Personal Care",
    "beauty & personal care": "Beauty & Personal Care",
    "sports": "Sports & Fitness",
    "sports & fitness": "Sports & Fitness",
}

SUPPORTED_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%m-%d-%Y",
    "%Y/%m/%d",
    "%d-%b-%Y",
)

EXPECTED_COLUMNS = {
    "orders": ["order_id", "transaction_id", "customer_id", "order_date", "order_status", "campaign_id", "shipping_cost"],
    "order_items": ["order_item_id", "order_id", "product_id", "quantity", "unit_price"],
    "customers": ["customer_id", "customer_name", "email", "segment", "region", "signup_date"],
    "products": ["product_id", "product_name", "category", "unit_cost", "list_price"],
    "refunds_deliveries": ["event_id", "order_id", "delivery_date", "delivery_status", "refund_amount", "refund_reason"],
}
