"""Streamlit BI Dashboard & Database-Backed CRUD Application."""

from __future__ import annotations

from datetime import date, datetime
import re

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from scripts.generate_raw_data import main as generate_raw_data_main
from src.config import DB_PATH, RAW_FILES
from src.database import (
    create_order,
    delete_order,
    execute_readonly_query,
    read_table,
    update_order,
)
from src.pipeline import run_pipeline

st.set_page_config(
    page_title="Revenue Leakage & Profitability Analyzer",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="expanded",
)

CUSTOM_CSS = """
<style>
    .block-container {
        padding-top: 1.5rem;
        padding-bottom: 2.5rem;
    }
    .hero-card {
        background: linear-gradient(135deg, #0F172A 0%, #1E3A8A 100%);
        color: #F8FAFC;
        padding: 1.4rem 1.75rem;
        border-radius: 14px;
        margin-bottom: 1.25rem;
        box-shadow: 0 6px 20px rgba(15, 23, 42, 0.12);
    }
    .hero-title {
        font-size: 1.65rem;
        font-weight: 700;
        margin: 0 0 0.35rem 0;
        letter-spacing: -0.02em;
    }
    .hero-sub {
        font-size: 0.95rem;
        color: #CBD5E1;
        margin: 0 0 0.75rem 0;
    }
    .badge-row {
        display: flex;
        flex-wrap: wrap;
        gap: 0.5rem;
    }
    .pill-badge {
        background: rgba(255, 255, 255, 0.14);
        border: 1px solid rgba(255, 255, 255, 0.22);
        color: #F8FAFC;
        padding: 0.2rem 0.65rem;
        border-radius: 999px;
        font-size: 0.78rem;
        font-weight: 500;
    }
    div[data-testid="stMetric"] {
        background-color: #FFFFFF;
        border: 1px solid #E2E8F0;
        border-radius: 12px;
        padding: 0.9rem 1rem;
        box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
    }
    div[data-testid="stMetric"] label {
        font-size: 0.82rem;
        font-weight: 600;
        color: #475569;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 0.5rem;
        border-bottom: 1px solid #E2E8F0;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 8px 8px 0 0;
        padding: 0.55rem 1.1rem;
        font-weight: 600;
    }
</style>
"""

PALETTE = {
    "gross": "#1E40AF",
    "net_rev": "#0D9488",
    "leakage": "#E11D48",
    "contrib": "#2563EB",
    "amber": "#D97706",
    "slate": "#64748B",
}


def _ensure_warehouse_ready() -> None:
    """Bootstrap raw files and SQLite warehouse automatically if missing (cloud-safe)."""
    if not all(path.exists() for path in RAW_FILES.values()):
        generate_raw_data_main()
    if not DB_PATH.exists():
        run_pipeline()


def _load_warehouse_frames() -> dict[str, pd.DataFrame]:
    """Load core warehouse tables for dashboard rendering."""
    return {
        "orders": read_table("fact_orders"),
        "items": read_table("fact_order_items"),
        "customers": read_table("dim_customers"),
        "products": read_table("dim_products"),
        "campaigns": read_table("dim_campaigns"),
        "dq_summary": read_table("dq_summary"),
        "dq_exceptions": read_table("dq_exceptions"),
        "pipeline_runs": read_table("pipeline_runs"),
    }


def _next_order_id(orders_df: pd.DataFrame) -> str:
    """Compute a collision-free next ORD-XXXXX identifier."""
    max_num = 10500
    for oid in orders_df["order_id"].dropna():
        match = re.fullmatch(r"ORD-(\d+)", str(oid).strip())
        if match:
            max_num = max(max_num, int(match.group(1)))
    return f"ORD-{max_num + 1}"


def _apply_plotly_style(fig: go.Figure, height: int = 400) -> go.Figure:
    """Apply consistent clean styling to Plotly charts."""
    fig.update_layout(
        template="plotly_white",
        height=height,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        margin=dict(t=55, b=35, l=20, r=20),
        font=dict(family="sans-serif", size=12, color="#1E293B"),
        title=dict(font=dict(size=15, color="#0F172A")),
        legend=dict(orientation="h", yanchor="bottom", y=-0.24, xanchor="center", x=0.5, title_text=""),
    )
    return fig


def _render_hero_header(orders_all: pd.DataFrame, dq_summary: pd.DataFrame) -> None:
    """Render top executive banner with key environment badges."""
    q_row = dq_summary[dq_summary["dimension"] == "Overall Quality Score (%)"]
    q_after = float(q_row["after_value"].iloc[0]) if not q_row.empty else 100.0
    st.markdown(
        f"""
        <div class="hero-card">
            <div class="hero-title">E-Commerce Revenue Leakage &amp; Customer Profitability Analyzer</div>
            <div class="hero-sub">
                End-to-End Data Engineering Solution — Multi-Source ETL, Automated Quality Profiling,
                SQLite Star-Schema Warehouse &amp; Interactive BI
            </div>
            <div class="badge-row">
                <span class="pill-badge">Warehouse: SQLite Star Schema</span>
                <span class="pill-badge">Reconciled Orders: {len(orders_all):,}</span>
                <span class="pill-badge">Data Quality Score: {q_after:.1f}%</span>
                <span class="pill-badge">6 Raw Sources (5 CSV + 1 Mock API)</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_kpi_row(orders_df: pd.DataFrame, dq_summary: pd.DataFrame) -> None:
    """Display top-level revenue leakage, contribution, and quality KPIs."""
    gross = float(orders_df["gross_amount"].sum())
    leakage = float(orders_df["total_leakage"].sum())
    net_rev = float(orders_df["net_revenue"].sum())
    net_contrib = float(orders_df["net_contribution"].sum())

    leakage_pct = (leakage / gross * 100.0) if gross > 0 else 0.0
    margin_pct = (net_contrib / net_rev * 100.0) if net_rev > 0 else 0.0

    q_row = dq_summary[dq_summary["dimension"] == "Overall Quality Score (%)"]
    q_after = float(q_row["after_value"].iloc[0]) if not q_row.empty else 100.0
    q_delta = float(q_row["change"].iloc[0]) if not q_row.empty else 0.0

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Gross Order Value", f"${gross:,.2f}", f"{len(orders_df):,} filtered orders")
    c2.metric("Total Revenue Leakage", f"${leakage:,.2f}", f"-{leakage_pct:.1f}% of gross", delta_color="inverse")
    c3.metric("Reconciled Net Revenue", f"${net_rev:,.2f}", f"{(net_rev / gross * 100.0) if gross else 0:.1f}% realized")
    c4.metric("Net Contribution", f"${net_contrib:,.2f}", f"{margin_pct:.1f}% net margin")
    c5.metric("Data Quality Score", f"{q_after:.1f}%", f"+{q_delta:.1f}% vs raw")


def _render_dashboard_tab(
    orders_df: pd.DataFrame,
    items_df: pd.DataFrame,
    campaigns_df: pd.DataFrame,
    dq_summary: pd.DataFrame,
) -> None:
    """Render BI charts and ranked profitability summaries."""
    _render_kpi_row(orders_df, dq_summary)
    st.caption(
        "Reconciliation formula: Net Revenue = Gross Order Value - Cancellations - Campaign Discounts - Refunds. "
        "Net Contribution = Net Revenue - Effective COGS - Shipping Cost."
    )

    if orders_df.empty:
        st.warning("No orders match the current sidebar filters. Adjust filters in the left sidebar to view charts.")
        return

    gross = float(orders_df["gross_amount"].sum())
    cancellations = float(orders_df["cancellation_loss"].sum())
    discounts = float(orders_df["discount_amount"].sum())
    refunds = float(orders_df["refund_amount"].sum())
    net_rev = float(orders_df["net_revenue"].sum())
    cogs_ship = float(orders_df["effective_cogs"].sum() + orders_df["effective_shipping"].sum())
    net_contrib = float(orders_df["net_contribution"].sum())

    col_left, col_right = st.columns(2)

    with col_left:
        with st.container(border=True):
            fig_waterfall = go.Figure(
                go.Waterfall(
                    name="Revenue Bridge",
                    orientation="v",
                    measure=["absolute", "relative", "relative", "relative", "total", "relative", "total"],
                    x=[
                        "Gross Value",
                        "Cancellations",
                        "Discounts",
                        "Refunds",
                        "Net Revenue",
                        "COGS & Shipping",
                        "Net Contribution",
                    ],
                    y=[gross, -cancellations, -discounts, -refunds, net_rev, -cogs_ship, net_contrib],
                    text=[
                        f"${gross:,.0f}",
                        f"-${cancellations:,.0f}",
                        f"-${discounts:,.0f}",
                        f"-${refunds:,.0f}",
                        f"${net_rev:,.0f}",
                        f"-${cogs_ship:,.0f}",
                        f"${net_contrib:,.0f}",
                    ],
                    textposition="outside",
                    decreasing={"marker": {"color": PALETTE["leakage"]}},
                    increasing={"marker": {"color": PALETTE["gross"]}},
                    totals={"marker": {"color": PALETTE["net_rev"]}},
                )
            )
            fig_waterfall.update_layout(
                title="Revenue Leakage Waterfall: Gross Sales to Net Contribution",
                yaxis_title="Amount (USD)",
                xaxis_title="",
                yaxis_tickprefix="$",
                showlegend=False,
            )
            _apply_plotly_style(fig_waterfall, height=410)
            st.plotly_chart(fig_waterfall, width="stretch")

    with col_right:
        with st.container(border=True):
            monthly = orders_df.copy()
            monthly["order_month"] = monthly["order_date"].str.slice(0, 7)
            monthly_agg = (
                monthly.groupby("order_month", as_index=False)[
                    ["gross_amount", "net_revenue", "total_leakage", "net_contribution"]
                ]
                .sum()
                .sort_values("order_month")
                .rename(
                    columns={
                        "gross_amount": "Gross Value",
                        "net_revenue": "Net Revenue",
                        "total_leakage": "Total Leakage",
                        "net_contribution": "Net Contribution",
                    }
                )
            )
            fig_trend = px.line(
                monthly_agg,
                x="order_month",
                y=["Gross Value", "Net Revenue", "Total Leakage", "Net Contribution"],
                markers=True,
                title="Monthly Revenue, Leakage & Net Contribution Trend",
                labels={"order_month": "Month", "value": "Amount (USD)", "variable": "Metric"},
                color_discrete_map={
                    "Gross Value": PALETTE["gross"],
                    "Net Revenue": PALETTE["net_rev"],
                    "Total Leakage": PALETTE["leakage"],
                    "Net Contribution": PALETTE["contrib"],
                },
            )
            fig_trend.update_layout(hovermode="x unified", yaxis_tickprefix="$", xaxis_title="")
            _apply_plotly_style(fig_trend, height=410)
            st.plotly_chart(fig_trend, width="stretch")

    st.subheader("Category, Customer Segment & Campaign Profitability")
    col_a, col_b = st.columns(2)

    valid_order_ids = set(orders_df["order_id"])
    filtered_items = items_df[items_df["order_id"].isin(valid_order_ids)].copy()
    order_refund_map = orders_df.set_index("order_id")["refund_amount"].to_dict()
    order_gross_map = orders_df.set_index("order_id")["gross_amount"].to_dict()

    def _item_net_contrib(row: pd.Series) -> float:
        if row["order_status"] == "Cancelled":
            return 0.0
        o_gross = order_gross_map.get(row["order_id"], 0.0) or 1.0
        alloc_ref = order_refund_map.get(row["order_id"], 0.0) * (row["line_gross"] / o_gross)
        net = max(0.0, row["line_gross"] - row["line_discount"] - alloc_ref)
        cogs = row["line_cogs"] * (0.35 if row["order_status"] == "Returned" else 1.0)
        return net - cogs

    filtered_items["est_contribution"] = filtered_items.apply(_item_net_contrib, axis=1)

    with col_a:
        with st.container(border=True):
            cat_summary = (
                filtered_items.groupby("category", as_index=False)
                .agg(
                    units_sold=("quantity", "sum"),
                    gross_sales=("line_gross", "sum"),
                    est_contribution=("est_contribution", "sum"),
                )
                .sort_values("est_contribution", ascending=True)
            )
            fig_cat = px.bar(
                cat_summary,
                x="est_contribution",
                y="category",
                orientation="h",
                color="est_contribution",
                color_continuous_scale="Teal",
                title="Estimated Contribution by Product Category",
                labels={"est_contribution": "Estimated Contribution (USD)", "category": ""},
                text_auto="$.2s",
            )
            fig_cat.update_layout(coloraxis_showscale=False, xaxis_tickprefix="$")
            _apply_plotly_style(fig_cat, height=370)
            st.plotly_chart(fig_cat, width="stretch")

    with col_b:
        with st.container(border=True):
            seg_summary = (
                orders_df.groupby("segment", as_index=False)
                .agg(
                    orders=("order_id", "count"),
                    net_contribution=("net_contribution", "sum"),
                    total_leakage=("total_leakage", "sum"),
                )
                .sort_values("net_contribution", ascending=False)
                .rename(
                    columns={
                        "net_contribution": "Net Contribution",
                        "total_leakage": "Total Leakage",
                    }
                )
            )
            fig_seg = px.bar(
                seg_summary,
                x="segment",
                y=["Net Contribution", "Total Leakage"],
                barmode="group",
                title="Customer Segment: Net Contribution vs. Leakage",
                labels={"segment": "Customer Segment", "value": "Amount (USD)", "variable": "Metric"},
                color_discrete_map={
                    "Net Contribution": PALETTE["net_rev"],
                    "Total Leakage": PALETTE["leakage"],
                },
            )
            fig_seg.update_layout(yaxis_tickprefix="$", xaxis_title="")
            _apply_plotly_style(fig_seg, height=370)
            st.plotly_chart(fig_seg, width="stretch")

    t1, t2 = st.columns(2)
    with t1:
        with st.container(border=True):
            st.markdown("**Ranked Products by Estimated Contribution**")
            prod_summary = (
                filtered_items.groupby(["product_id", "product_name", "category"], as_index=False)
                .agg(
                    units=("quantity", "sum"),
                    gross_sales=("line_gross", "sum"),
                    est_contribution=("est_contribution", "sum"),
                )
                .sort_values("est_contribution", ascending=False)
            )
            st.dataframe(
                prod_summary,
                width="stretch",
                hide_index=True,
                column_config={
                    "product_id": "ID",
                    "product_name": "Product",
                    "category": "Category",
                    "units": st.column_config.NumberColumn("Units", format="%d"),
                    "gross_sales": st.column_config.NumberColumn("Gross Sales", format="$%.2f"),
                    "est_contribution": st.column_config.NumberColumn("Est. Contribution", format="$%.2f"),
                },
            )

    with t2:
        with st.container(border=True):
            st.markdown("**Campaign Performance & Ad-Spend ROI**")
            camp_orders = (
                orders_df.groupby("campaign_id", as_index=False)
                .agg(
                    orders=("order_id", "count"),
                    net_revenue=("net_revenue", "sum"),
                    discount_given=("discount_amount", "sum"),
                    net_contribution=("net_contribution", "sum"),
                )
                .merge(
                    campaigns_df[["campaign_id", "campaign_name", "channel", "ad_spend"]],
                    on="campaign_id",
                    how="left",
                )
            )
            camp_orders["ad_spend"] = camp_orders["ad_spend"].fillna(0.0)
            camp_orders["net_after_ad_spend"] = camp_orders["net_contribution"] - camp_orders["ad_spend"]
            camp_display = camp_orders[
                [
                    "campaign_name",
                    "channel",
                    "orders",
                    "net_revenue",
                    "discount_given",
                    "ad_spend",
                    "net_after_ad_spend",
                ]
            ].sort_values("net_after_ad_spend", ascending=False)
            st.dataframe(
                camp_display,
                width="stretch",
                hide_index=True,
                column_config={
                    "campaign_name": "Campaign",
                    "channel": "Channel",
                    "orders": st.column_config.NumberColumn("Orders", format="%d"),
                    "net_revenue": st.column_config.NumberColumn("Net Revenue", format="$%.2f"),
                    "discount_given": st.column_config.NumberColumn("Discounts", format="$%.2f"),
                    "ad_spend": st.column_config.NumberColumn("Ad Spend", format="$%.2f"),
                    "net_after_ad_spend": st.column_config.NumberColumn("Net After Ads", format="$%.2f"),
                },
            )


def _render_quality_tab(dq_summary: pd.DataFrame, dq_exceptions: pd.DataFrame) -> None:
    """Render before-and-after data quality scorecard and exception audit log."""
    st.subheader("Before vs. After ETL Data Quality Assessment")
    col1, col2 = st.columns([1, 1.35])

    with col1:
        with st.container(border=True):
            st.markdown("**Quality Scorecard Summary**")
            st.dataframe(
                dq_summary,
                width="stretch",
                hide_index=True,
                column_config={
                    "dimension": "Quality Dimension",
                    "before_value": st.column_config.NumberColumn("Before Cleaning", format="%.2f"),
                    "after_value": st.column_config.NumberColumn("After Cleaning", format="%.2f"),
                    "change": st.column_config.NumberColumn("Delta", format="%+.2f"),
                },
            )

    with col2:
        with st.container(border=True):
            dim_only = dq_summary[~dq_summary["dimension"].isin(["Total Anomalies", "Overall Quality Score (%)"])]
            melted = dim_only.melt(
                id_vars="dimension",
                value_vars=["before_value", "after_value"],
                var_name="Stage",
                value_name="Issue Count",
            )
            melted["Stage"] = melted["Stage"].map({"before_value": "Before Cleaning", "after_value": "After Cleaning"})
            fig_dq = px.bar(
                melted,
                x="dimension",
                y="Issue Count",
                color="Stage",
                barmode="group",
                title="Anomalies Detected Before vs. After Automated Cleaning",
                labels={"dimension": "", "Issue Count": "Issues Detected"},
                color_discrete_map={"Before Cleaning": PALETTE["leakage"], "After Cleaning": PALETTE["net_rev"]},
            )
            _apply_plotly_style(fig_dq, height=340)
            st.plotly_chart(fig_dq, width="stretch")

    st.subheader("Row-Level Data Quality Exception Audit Log")
    if dq_exceptions.empty:
        st.info("No data quality exceptions logged.")
        return

    with st.container(border=True):
        issue_counts = (
            dq_exceptions.groupby(["issue_type", "severity"], as_index=False)
            .size()
            .rename(columns={"size": "count"})
            .sort_values("count", ascending=False)
        )
        fig_exc = px.bar(
            issue_counts,
            x="issue_type",
            y="count",
            color="severity",
            title="Exceptions Logged by Issue Type & Severity",
            labels={"issue_type": "", "count": "Occurrences", "severity": "Severity"},
            color_discrete_map={"High": PALETTE["leakage"], "Medium": PALETTE["amber"], "Low": PALETTE["contrib"]},
        )
        _apply_plotly_style(fig_exc, height=340)
        st.plotly_chart(fig_exc, width="stretch")

    sev_options = sorted(dq_exceptions["severity"].unique().tolist())
    sev_filter = st.multiselect("Filter Exceptions by Severity", options=sev_options, default=sev_options)
    filtered_exc = dq_exceptions[dq_exceptions["severity"].isin(sev_filter)]
    st.dataframe(filtered_exc, width="stretch", hide_index=True)
    st.download_button(
        "Download Exception Audit CSV",
        data=filtered_exc.to_csv(index=False).encode("utf-8"),
        file_name="dq_exceptions.csv",
        mime="text/csv",
    )


def _render_crud_tab(
    orders_df: pd.DataFrame,
    customers_df: pd.DataFrame,
    products_df: pd.DataFrame,
    campaigns_df: pd.DataFrame,
) -> None:
    """Render database-backed Add, View, Update, Delete (CRUD) operations."""
    st.subheader("Database-Backed Order Ledger & CRUD Operations")

    if "crud_flash" in st.session_state:
        st.success(st.session_state.pop("crud_flash"))

    crud_mode = st.radio(
        "Select Operation",
        ["View Reconciled Orders", "Add New Order", "Update Order Status / Refund", "Delete Order"],
        horizontal=True,
    )

    if crud_mode == "View Reconciled Orders":
        search_id = st.text_input("Search by Order ID or Customer ID (leave blank for all)")
        view_df = orders_df.copy()
        if search_id.strip():
            q = search_id.strip().lower()
            view_df = view_df[
                view_df["order_id"].str.lower().str.contains(q, na=False)
                | view_df["customer_id"].str.lower().str.contains(q, na=False)
            ]
        display_cols = [
            "order_id", "order_date", "customer_id", "segment", "order_status",
            "campaign_id", "gross_amount", "discount_amount", "refund_amount",
            "cancellation_loss", "net_revenue", "net_contribution", "refund_reason",
        ]
        st.dataframe(
            view_df[display_cols].sort_values("order_date", ascending=False),
            width="stretch",
            hide_index=True,
            column_config={
                "gross_amount": st.column_config.NumberColumn("Gross", format="$%.2f"),
                "discount_amount": st.column_config.NumberColumn("Discount", format="$%.2f"),
                "refund_amount": st.column_config.NumberColumn("Refund", format="$%.2f"),
                "cancellation_loss": st.column_config.NumberColumn("Cancel Loss", format="$%.2f"),
                "net_revenue": st.column_config.NumberColumn("Net Rev", format="$%.2f"),
                "net_contribution": st.column_config.NumberColumn("Net Contrib", format="$%.2f"),
            },
        )
        st.download_button(
            "Download Reconciled Orders CSV",
            data=view_df.to_csv(index=False).encode("utf-8"),
            file_name="reconciled_orders.csv",
            mime="text/csv",
        )

    elif crud_mode == "Add New Order":
        with st.container(border=True):
            with st.form("add_order_form"):
                c1, c2, c3 = st.columns(3)
                new_order_id = c1.text_input("Order ID", value=_next_order_id(orders_df))
                customer_id = c2.selectbox("Customer", sorted(customers_df["customer_id"].tolist()))
                product_id = c3.selectbox(
                    "Product",
                    products_df["product_id"].tolist(),
                    format_func=lambda pid: f"{pid} — {products_df.loc[products_df['product_id'] == pid, 'product_name'].iloc[0]}",
                )
                c4, c5, c6 = st.columns(3)
                quantity = c4.number_input("Quantity", min_value=1, max_value=50, value=2)
                order_dt = c5.date_input("Order Date", value=date(2026, 10, 10))
                status = c6.selectbox("Order Status", ["Delivered", "Pending", "Returned", "Cancelled"])

                c7, c8, c9 = st.columns(3)
                campaign_id = c7.selectbox("Campaign", campaigns_df["campaign_id"].tolist())
                shipping_cost = c8.number_input("Shipping Cost ($)", min_value=0.0, value=7.50, step=0.5)
                refund_amount = c9.number_input("Refund Amount ($)", min_value=0.0, value=0.0, step=1.0)
                refund_reason = st.text_input("Refund Reason", value="None")

                submitted = st.form_submit_button("Create Order in Warehouse", type="primary")
                if submitted:
                    try:
                        create_order(
                            order_id=new_order_id.strip(),
                            customer_id=customer_id,
                            product_id=product_id,
                            quantity=int(quantity),
                            order_date=order_dt.strftime("%Y-%m-%d"),
                            order_status=status,
                            campaign_id=campaign_id,
                            shipping_cost=float(shipping_cost),
                            refund_amount=float(refund_amount),
                            refund_reason=refund_reason.strip() or "None",
                        )
                        st.session_state["crud_flash"] = (
                            f"Order '{new_order_id.strip()}' created and reconciled in SQLite warehouse."
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Could not create order: {exc}")

    elif crud_mode == "Update Order Status / Refund":
        if orders_df.empty:
            st.info("No orders available to update. Create an order first.")
            return
        with st.container(border=True):
            order_ids = sorted(orders_df["order_id"].tolist(), reverse=True)
            selected_oid = st.selectbox("Select Order ID to Update", order_ids)
            cur = orders_df[orders_df["order_id"] == selected_oid].iloc[0]
            st.info(
                f"**Current Snapshot:** Status = `{cur['order_status']}` | "
                f"Gross = `${cur['gross_amount']:.2f}` | Refund = `${cur['refund_amount']:.2f}` | "
                f"Net Contribution = `${cur['net_contribution']:.2f}`"
            )

            with st.form("update_order_form"):
                statuses = ["Delivered", "Pending", "Returned", "Cancelled"]
                new_status = st.selectbox(
                    "New Order Status",
                    statuses,
                    index=statuses.index(cur["order_status"]) if cur["order_status"] in statuses else 0,
                )
                max_ref = max(float(cur["gross_amount"]), 0.01)
                new_refund = st.number_input(
                    "Updated Refund Amount ($)",
                    min_value=0.0,
                    max_value=max_ref,
                    value=min(float(cur["refund_amount"]), max_ref),
                    step=1.0,
                )
                new_reason = st.text_input("Refund / Adjustment Reason", value=str(cur["refund_reason"]))
                if st.form_submit_button("Update Order & Recalculate Financials", type="primary"):
                    try:
                        update_order(selected_oid, new_status, float(new_refund), new_reason.strip() or "None")
                        st.session_state["crud_flash"] = (
                            f"Updated order '{selected_oid}' and recalculated warehouse financials."
                        )
                        st.rerun()
                    except Exception as exc:
                        st.error(f"Update failed: {exc}")

    elif crud_mode == "Delete Order":
        if orders_df.empty:
            st.info("No orders available to delete.")
            return
        with st.container(border=True):
            order_ids = sorted(orders_df["order_id"].tolist(), reverse=True)
            del_oid = st.selectbox("Select Order ID to Delete", order_ids)
            cur = orders_df[orders_df["order_id"] == del_oid].iloc[0]
            st.warning(
                f"Deleting **{del_oid}** ({cur['order_status']}, Gross `${cur['gross_amount']:.2f}`) "
                "will also cascade-delete its line items and delivery/refund events."
            )
            if st.button("Confirm Delete Order", type="primary"):
                deleted = delete_order(del_oid)
                if deleted:
                    st.session_state["crud_flash"] = f"Deleted order '{del_oid}' from SQLite warehouse."
                    st.rerun()
                else:
                    st.warning(f"Order '{del_oid}' not found.")


def _render_sql_tab(frames: dict[str, pd.DataFrame]) -> None:
    """Render warehouse schema overview, run history, and read-only SQL explorer."""
    st.subheader("Star-Schema Warehouse Inventory")
    inventory_rows = [
        {"Table": "dim_customers", "Role": "Dimension", "Row Count": len(frames["customers"])},
        {"Table": "dim_products", "Role": "Dimension", "Row Count": len(frames["products"])},
        {"Table": "dim_campaigns", "Role": "Dimension", "Row Count": len(frames["campaigns"])},
        {"Table": "fact_orders", "Role": "Fact", "Row Count": len(frames["orders"])},
        {"Table": "fact_order_items", "Role": "Fact", "Row Count": len(frames["items"])},
        {"Table": "dq_exceptions", "Role": "Audit", "Row Count": len(frames["dq_exceptions"])},
    ]
    c1, c2 = st.columns([1, 1.5])
    with c1:
        with st.container(border=True):
            st.markdown("**Table Row Counts**")
            st.dataframe(pd.DataFrame(inventory_rows), width="stretch", hide_index=True)
    with c2:
        with st.container(border=True):
            st.markdown("**Pipeline Run History**")
            st.dataframe(
                frames["pipeline_runs"].sort_values("run_id", ascending=False),
                width="stretch",
                hide_index=True,
            )

    st.subheader("Read-Only SQL Warehouse Explorer")
    presets = {
        "Top Categories by Gross Sales & Discounts": (
            "SELECT i.category, COUNT(DISTINCT i.order_id) AS orders, "
            "ROUND(SUM(i.line_gross), 2) AS gross_sales, "
            "ROUND(SUM(i.line_discount), 2) AS discounts "
            "FROM fact_order_items i GROUP BY i.category ORDER BY gross_sales DESC;"
        ),
        "Leakage Breakdown by Order Status": (
            "SELECT order_status, COUNT(*) AS order_count, "
            "ROUND(SUM(gross_amount), 2) AS gross_amount, "
            "ROUND(SUM(total_leakage), 2) AS total_leakage, "
            "ROUND(SUM(net_contribution), 2) AS net_contribution "
            "FROM fact_orders GROUP BY order_status ORDER BY order_count DESC;"
        ),
        "Customer Segment Profitability": (
            "SELECT segment, COUNT(*) AS orders, "
            "ROUND(AVG(gross_amount), 2) AS avg_order_value, "
            "ROUND(SUM(net_revenue), 2) AS net_revenue, "
            "ROUND(SUM(net_contribution), 2) AS net_contribution "
            "FROM fact_orders GROUP BY segment ORDER BY net_contribution DESC;"
        ),
        "Top 10 Highest-Refund Orders": (
            "SELECT order_id, order_date, order_status, segment, "
            "ROUND(gross_amount, 2) AS gross_amount, "
            "ROUND(refund_amount, 2) AS refund_amount, refund_reason "
            "FROM fact_orders WHERE refund_amount > 0 "
            "ORDER BY refund_amount DESC LIMIT 10;"
        ),
    }
    choice = st.selectbox("Preset Analytical Query", list(presets.keys()))
    sql_input = st.text_area("SQL Query (SELECT / WITH / PRAGMA read-only)", value=presets[choice], height=110)
    if st.button("Execute Query", type="primary"):
        try:
            res = execute_readonly_query(sql_input)
            st.dataframe(res, width="stretch", hide_index=True)
        except Exception as exc:
            st.error(f"Query Error: {exc}")


def main() -> None:
    """Application entry point."""
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    _ensure_warehouse_ready()

    frames = _load_warehouse_frames()
    orders_all = frames["orders"]
    _render_hero_header(orders_all, frames["dq_summary"])

    with st.sidebar:
        st.header("ETL Pipeline Controls")
        if st.button("Re-run Full ETL Pipeline", width="stretch", type="primary"):
            res = run_pipeline()
            st.session_state["etl_flash"] = (
                f"ETL finished in {res['run_metrics']['duration_ms']} ms | "
                f"Quality: {res['run_metrics']['quality_score_before']}% -> {res['run_metrics']['quality_score_after']}%"
            )
            st.rerun()

        if "etl_flash" in st.session_state:
            st.success(st.session_state.pop("etl_flash"))

        if not frames["pipeline_runs"].empty:
            latest = frames["pipeline_runs"].iloc[-1]
            with st.container(border=True):
                st.caption("Latest Pipeline Execution")
                st.markdown(
                    f"- **Timestamp:** `{latest['run_timestamp']}`\n"
                    f"- **Runtime:** `{latest['duration_ms']} ms`\n"
                    f"- **Orders:** `{latest['raw_order_count']}` raw → `{latest['clean_order_count']}` clean\n"
                    f"- **Quality:** `{latest['quality_score_before']}%` → `{latest['quality_score_after']}%`"
                )

        st.divider()
        st.header("Dashboard Filters")

        parsed_dates = pd.to_datetime(orders_all["order_date"], errors="coerce").dropna()
        if not parsed_dates.empty:
            min_dt = parsed_dates.min().date()
            max_dt = parsed_dates.max().date()
            date_range = st.date_input("Order Date Range", value=(min_dt, max_dt), min_value=min_dt, max_value=max_dt)
            if isinstance(date_range, tuple) and len(date_range) == 2:
                start_str, end_str = date_range[0].strftime("%Y-%m-%d"), date_range[1].strftime("%Y-%m-%d")
            else:
                start_str, end_str = min_dt.strftime("%Y-%m-%d"), max_dt.strftime("%Y-%m-%d")
        else:
            start_str, end_str = "2000-01-01", "2099-12-31"

        seg_opts = sorted(orders_all["segment"].dropna().unique().tolist())
        sel_segments = st.multiselect("Customer Segment", seg_opts, default=seg_opts)

        status_opts = sorted(orders_all["order_status"].dropna().unique().tolist())
        sel_statuses = st.multiselect("Order Status", status_opts, default=status_opts)

        chan_opts = sorted(orders_all["channel"].dropna().unique().tolist())
        sel_channels = st.multiselect("Marketing Channel", chan_opts, default=chan_opts)

    filtered_orders = orders_all[
        (orders_all["order_date"] >= start_str)
        & (orders_all["order_date"] <= end_str)
        & orders_all["segment"].isin(sel_segments)
        & orders_all["order_status"].isin(sel_statuses)
        & orders_all["channel"].isin(sel_channels)
    ].copy()

    tab1, tab2, tab3, tab4 = st.tabs(
        [
            "BI Revenue & Profitability",
            "Data Quality (Before vs. After)",
            "Order Ledger & CRUD",
            "Schema & SQL Explorer",
        ]
    )

    with tab1:
        _render_dashboard_tab(filtered_orders, frames["items"], frames["campaigns"], frames["dq_summary"])
    with tab2:
        _render_quality_tab(frames["dq_summary"], frames["dq_exceptions"])
    with tab3:
        _render_crud_tab(orders_all, frames["customers"], frames["products"], frames["campaigns"])
    with tab4:
        _render_sql_tab(frames)


if __name__ == "__main__":
    main()
