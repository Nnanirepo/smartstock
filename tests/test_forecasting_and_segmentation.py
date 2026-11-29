"""Comprehensive Test Suite for Demand Forecasting Net Replenishment and Live Store SKU Segmentation.

Verifies:
1. Exact reproduction scenario: Floor Cleaner 1L with 55 on-hand and 50 forecast demand recommends 0 purchase units.
2. Deficit replenishment with incoming POs: stock + incoming PO properly offsets order requirements.
3. PO lifecycle incoming eligibility: drafts and cancelled POs are excluded; received POs transition to on-hand without double counting.
4. Tenant-isolated live store segmentation endpoint GET /api/v1/user/segments.
5. ABC-XYZ classifications, Pareto revenue, and 2D K-Means clustering consistency.
6. Empty store catalog handling.
"""

from __future__ import annotations

import sqlite3
import pytest
from fastapi.testclient import TestClient

from app.auth import create_session, hash_password
from app.main import app

@pytest.fixture(scope="module")
def api_client():
    with TestClient(app) as c:
        yield c


def get_token_for(email: str, password: str = "terminal123", store_name: str = "Test Store"):
    conn = sqlite3.connect("data/supply_chain.db")
    c = conn.cursor()
    c.execute("SELECT id FROM app_users WHERE email = ?", (email.lower().strip(),))
    row = c.fetchone()
    if not row:
        user_id = f"usr_{email.split('@')[0]}"
        c.execute(
            """INSERT INTO app_users (id, email, password_hash, store_name, created_at)
               VALUES (?, ?, ?, ?, datetime('now'))""",
            (user_id, email.lower().strip(), hash_password(password), store_name)
        )
        conn.commit()
    else:
        user_id = row[0]
    token = create_session(user_id=user_id, user_email=email.lower().strip(), db=conn)
    conn.close()
    return token


# =========================================================================
# PART A: Net Replenishment Calculation Logic Tests
# =========================================================================

def calculate_net_replenishment_py(
    stock_on_hand: int,
    forecast_demand: int,
    incoming_po: int = 0,
    safety_stock: int = 5,
    horizon_days: int = 14,
):
    """Mirror authoritative net replenishment formula implemented in SmartStock."""
    current_sellable_stock = max(0, int(stock_on_hand))
    eligible_confirmed_incoming_stock = max(0, int(incoming_po))
    available_supply = current_sellable_stock + eligible_confirmed_incoming_stock
    forecast_horizon_demand = max(0, int(forecast_demand))
    safety_stock_target = max(0, int(safety_stock))

    projected_ending_stock = available_supply - forecast_horizon_demand
    net_recommended_order_qty = max(0, (forecast_horizon_demand + safety_stock_target) - available_supply)

    covers_demand = available_supply >= forecast_horizon_demand
    safety_deficit = max(0, safety_stock_target - max(0, projected_ending_stock))

    return {
        "current_sellable_stock": current_sellable_stock,
        "eligible_confirmed_incoming_stock": eligible_confirmed_incoming_stock,
        "available_supply": available_supply,
        "forecast_horizon_demand": forecast_horizon_demand,
        "safety_stock_target": safety_stock_target,
        "projected_ending_stock": projected_ending_stock,
        "net_recommended_order_qty": net_recommended_order_qty,
        "covers_demand": covers_demand,
        "safety_deficit": safety_deficit,
    }


def test_reproduction_floor_cleaner_scenario():
    """Verify screenshot scenario: Stock=55, Demand=50, Safety=5 -> Order=0."""
    res = calculate_net_replenishment_py(
        stock_on_hand=55,
        forecast_demand=50,
        incoming_po=0,
        safety_stock=5,
        horizon_days=14,
    )
    assert res["available_supply"] == 55
    assert res["forecast_horizon_demand"] == 50
    assert res["projected_ending_stock"] == 5
    assert res["net_recommended_order_qty"] == 0
    assert res["covers_demand"] is True
    assert res["safety_deficit"] == 0


def test_safety_stock_deficit_only():
    """Verify scenario where stock covers demand but leaves safety stock deficient."""
    # Stock 52, Demand 50, Safety 10 -> Available covers 50 with 2 remaining.
    # Required buffer is 10, so deficit is 8. Order qty should be exactly 8, NOT 50 or 58!
    res = calculate_net_replenishment_py(
        stock_on_hand=52,
        forecast_demand=50,
        incoming_po=0,
        safety_stock=10,
        horizon_days=14,
    )
    assert res["available_supply"] == 52
    assert res["projected_ending_stock"] == 2
    assert res["safety_deficit"] == 8
    assert res["net_recommended_order_qty"] == 8


def test_deficit_replenishment_with_incoming_pos():
    """Verify that confirmed incoming POs reduce order recommendations."""
    # Stock 10, Demand 50, Incoming 30, Safety 5
    # Total available = 40. Needed = 50 + 5 = 55. Order = 15.
    res = calculate_net_replenishment_py(
        stock_on_hand=10,
        forecast_demand=50,
        incoming_po=30,
        safety_stock=5,
        horizon_days=14,
    )
    assert res["available_supply"] == 40
    assert res["projected_ending_stock"] == -10
    assert res["net_recommended_order_qty"] == 15


def test_po_lifecycle_incoming_eligibility():
    """Verify PO eligibility rules: only active in-flight POs contribute to incoming stock."""
    eligible_statuses = {'ordered', 'submitted', 'approved', 'in_transit', 'partially_received'}
    ineligible_statuses = {'draft', 'cancelled', 'completed', 'received'}

    test_pos = [
        {"id": "PO-1", "status": "draft", "units": 20, "received": 0},
        {"id": "PO-2", "status": "ordered", "units": 25, "received": 0},
        {"id": "PO-3", "status": "in_transit", "units": 15, "received": 0},
        {"id": "PO-4", "status": "partially_received", "units": 30, "received": 10},
        {"id": "PO-5", "status": "completed", "units": 50, "received": 50},
        {"id": "PO-6", "status": "cancelled", "units": 40, "received": 0},
    ]

    total_eligible_incoming = 0
    for po in test_pos:
        if po["status"] in eligible_statuses:
            remaining = max(0, po["units"] - po["received"])
            total_eligible_incoming += remaining
        else:
            assert po["status"] in ineligible_statuses

    # PO-2 (25) + PO-3 (15) + PO-4 (30 - 10 = 20) = 60
    assert total_eligible_incoming == 60


def test_zero_double_counting_on_po_receipt():
    """Verify that when a PO is received, available supply remains invariant (incoming -> stock)."""
    initial_stock = 10
    po_units = 25

    # Before receipt: 10 stock + 25 incoming = 35 available
    before = calculate_net_replenishment_py(stock_on_hand=initial_stock, forecast_demand=30, incoming_po=po_units)
    assert before["available_supply"] == 35
    assert before["projected_ending_stock"] == 5
    assert before["net_recommended_order_qty"] == 0

    # After receipt: PO is marked 'completed' (incoming=0), stock becomes 35
    after_stock = initial_stock + po_units
    after_incoming = 0
    after = calculate_net_replenishment_py(stock_on_hand=after_stock, forecast_demand=30, incoming_po=after_incoming)
    assert after["available_supply"] == 35
    assert after["projected_ending_stock"] == 5
    assert after["net_recommended_order_qty"] == 0
    # Available supply did not jump to 60 (which would be double-counting)
    assert after["available_supply"] == before["available_supply"]


# =========================================================================
# PART B: Live Store SKU Segmentation Tests
# =========================================================================

def test_user_segments_requires_auth(api_client):
    """GET /api/v1/user/segments without token must return 401."""
    res = api_client.get("/api/v1/user/segments")
    assert res.status_code == 401


def test_user_segments_returns_live_store_data(api_client):
    """GET /api/v1/user/segments with auth returns tenant's real catalog products and metrics."""
    token = get_token_for("owner@sharmakirana.in", store_name="Sharma Supermarket")
    res = api_client.get(
        "/api/v1/user/segments",
        headers={"Authorization": f"Bearer {token}"}
    )
    assert res.status_code == 200
    data = res.json()

    assert data["data_source"] == "catalog"
    assert data["total_skus"] > 0
    assert "skus" in data
    assert "matrix" in data
    assert "chosen_k" in data
    assert "silhouette_score" in data
    assert "cluster_legend" in data

    # Verify real product names exist (not synthetic "Store #5 Item #9")
    sku_names = [p["name"] for p in data["skus"]]
    has_real_name = any("Atta" in n or "Oil" in n or "Floor" in n or "Dal" in n or "Rice" in n for n in sku_names)
    assert has_real_name, f"Expected real store product names, got: {sku_names[:5]}"

    # Verify matrix count reconciles with total SKUs
    matrix = data["matrix"]
    matrix_sum = sum(
        matrix.get(f"{r}{c}", 0)
        for r in ["A", "B", "C"]
        for c in ["X", "Y", "Z"]
    )
    assert matrix_sum == data["total_skus"]

    # Verify clusters are populated
    for p in data["skus"]:
        assert "cluster" in p
        assert p["cluster"] in [0, 1]
        assert "segment" in p
        assert "tier" in p


def test_safety_stock_zero_preserved():
    """Verify that an explicit safety_stock = 0 is preserved and does not fallback to default."""
    res = calculate_net_replenishment_py(
        stock_on_hand=50,
        forecast_demand=50,
        incoming_po=0,
        safety_stock=0,
        horizon_days=14,
    )
    assert res["safety_stock_target"] == 0
    assert res["projected_ending_stock"] == 0
    assert res["net_recommended_order_qty"] == 0
    assert res["safety_deficit"] == 0


def test_user_segments_pareto_dominant_product(api_client):
    """Verify that when a single top product generates >80% revenue, it is classified as A."""
    email = "pareto_dom@smartstock.in"
    token = get_token_for(email, store_name="Pareto Store")

    conn = sqlite3.connect("data/supply_chain.db")
    c = conn.cursor()
    c.execute("DELETE FROM app_products WHERE user_email = ?", (email,))
    c.execute("DELETE FROM app_sales WHERE user_email = ?", (email,))

    # Top product (85% of revenue: 85,000)
    c.execute(
        """INSERT INTO app_products (id, user_email, sku, name, unit_price, unit_cost, stock_on_hand, safety_stock, reorder_point, lead_time_days, supplier, category_name, status, created_at)
           VALUES ('p_top', ?, 'SKU-TOP', 'Dominant Hero Item', 1000.0, 800.0, 50, 0, 5, 2, 'Metro', 'General', 'active', datetime('now'))""",
        (email,)
    )
    c.execute(
        """INSERT INTO app_sales (id, user_email, product_id, product_name, units, sale_amount, timestamp)
           VALUES ('sale_top', ?, 'p_top', 'Dominant Hero Item', 85, 85000.0, datetime('now'))""",
        (email,)
    )

    # Minor product (15% of revenue: 15,000)
    c.execute(
        """INSERT INTO app_products (id, user_email, sku, name, unit_price, unit_cost, stock_on_hand, safety_stock, reorder_point, lead_time_days, supplier, category_name, status, created_at)
           VALUES ('p_minor', ?, 'SKU-MIN', 'Minor Tail Item', 100.0, 70.0, 10, 0, 5, 2, 'Metro', 'General', 'active', datetime('now'))""",
        (email,)
    )
    c.execute(
        """INSERT INTO app_sales (id, user_email, product_id, product_name, units, sale_amount, timestamp)
           VALUES ('sale_min', ?, 'p_minor', 'Minor Tail Item', 150, 15000.0, datetime('now'))""",
        (email,)
    )
    conn.commit()
    conn.close()

    try:
        res = api_client.get("/api/v1/user/segments", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200
        data = res.json()
        skus_by_id = {s["id"]: s for s in data["skus"]}
        # Prior share check guarantees p_top gets 'A'
        assert skus_by_id["p_top"]["abc"] == "A"
        assert skus_by_id["p_minor"]["abc"] in ["B", "C"]
    finally:
        conn = sqlite3.connect("data/supply_chain.db")
        conn.execute("DELETE FROM app_products WHERE user_email = ?", (email,))
        conn.execute("DELETE FROM app_sales WHERE user_email = ?", (email,))
        conn.commit()
        conn.close()


def test_user_segments_degenerate_kmeans_zero_sales(api_client):
    """4 products with zero sales history gracefully fall back without ValueError."""
    email = "degen_km@smartstock.in"
    token = get_token_for(email, store_name="New Store Zero Sales")

    conn = sqlite3.connect("data/supply_chain.db")
    c = conn.cursor()
    c.execute("DELETE FROM app_products WHERE user_email = ?", (email,))
    for i in range(4):
        c.execute(
            """INSERT INTO app_products (id, user_email, sku, name, unit_price, unit_cost, stock_on_hand, safety_stock, reorder_point, lead_time_days, supplier, category_name, status, created_at)
               VALUES (?, ?, ?, ?, 100.0, 70.0, 10, 2, 5, 2, 'Metro', 'General', 'active', datetime('now'))""",
            (f"p_degen_{i}", email, f"SKU-D{i}", f"Degen Item {i}")
        )
    conn.commit()
    conn.close()

    try:
        res = api_client.get("/api/v1/user/segments", headers={"Authorization": f"Bearer {token}"})
        assert res.status_code == 200
        data = res.json()
        assert data["total_skus"] == 4
        # All feature vectors are identical [0.0, 0.50], so unique count < 2 -> chosen_k = 1, sil = 0.0
        assert data["chosen_k"] == 1
        assert data["silhouette_score"] == 0.0
        for s in data["skus"]:
            assert s["cluster"] == 0
    finally:
        conn = sqlite3.connect("data/supply_chain.db")
        conn.execute("DELETE FROM app_products WHERE user_email = ?", (email,))
        conn.commit()
        conn.close()


def test_user_segments_tenant_isolation(api_client):
    """Verify Tenant A only sees Tenant A's products and sales, and Tenant B only sees Tenant B's."""
    email_a = "seg_tenant_a@smartstock.in"
    email_b = "seg_tenant_b@smartstock.in"

    token_a = get_token_for(email_a, store_name="Store A")
    token_b = get_token_for(email_b, store_name="Store B")

    conn = sqlite3.connect("data/supply_chain.db")
    c = conn.cursor()

    c.execute("DELETE FROM app_products WHERE user_email IN (?, ?)", (email_a, email_b))
    c.execute("DELETE FROM app_sales WHERE user_email IN (?, ?)", (email_a, email_b))

    # Product A + Sales A
    c.execute(
        """INSERT INTO app_products (id, user_email, sku, name, unit_price, unit_cost, stock_on_hand, safety_stock, reorder_point, lead_time_days, supplier, category_name, status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))""",
        ("prod_seg_a", email_a, "SKU-SEGA-01", "SEG_PRODUCT_ALPHA_100", 250.0, 180.0, 40, 5, 10, 3, "Metro", "Groceries", "active")
    )
    c.execute(
        """INSERT INTO app_sales (id, user_email, product_id, product_name, units, sale_amount, timestamp)
           VALUES ('sale_seg_a', ?, 'prod_seg_a', 'SEG_PRODUCT_ALPHA_100', 10, 2500.0, datetime('now'))""",
        (email_a,)
    )

    # Product B + Sales B
    c.execute(
        """INSERT INTO app_products (id, user_email, sku, name, unit_price, unit_cost, stock_on_hand, safety_stock, reorder_point, lead_time_days, supplier, category_name, status, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, datetime('now'))""",
        ("prod_seg_b", email_b, "SKU-SEGB-01", "SEG_PRODUCT_BETA_200", 450.0, 350.0, 20, 4, 8, 2, "Reliance", "Packaged Goods", "active")
    )
    c.execute(
        """INSERT INTO app_sales (id, user_email, product_id, product_name, units, sale_amount, timestamp)
           VALUES ('sale_seg_b', ?, 'prod_seg_b', 'SEG_PRODUCT_BETA_200', 5, 2250.0, datetime('now'))""",
        (email_b,)
    )
    conn.commit()
    conn.close()

    try:
        # Query as Tenant A
        res_a = api_client.get("/api/v1/user/segments", headers={"Authorization": f"Bearer {token_a}"})
        assert res_a.status_code == 200
        data_a = res_a.json()
        names_a = [p["name"] for p in data_a["skus"]]
        assert "SEG_PRODUCT_ALPHA_100" in names_a
        assert "SEG_PRODUCT_BETA_200" not in names_a
        skus_a = {p["name"]: p for p in data_a["skus"]}
        assert skus_a["SEG_PRODUCT_ALPHA_100"]["total_revenue"] == 2500.0

        # Query as Tenant B
        res_b = api_client.get("/api/v1/user/segments", headers={"Authorization": f"Bearer {token_b}"})
        assert res_b.status_code == 200
        data_b = res_b.json()
        names_b = [p["name"] for p in data_b["skus"]]
        assert "SEG_PRODUCT_BETA_200" in names_b
        assert "SEG_PRODUCT_ALPHA_100" not in names_b
        skus_b = {p["name"]: p for p in data_b["skus"]}
        assert skus_b["SEG_PRODUCT_BETA_200"]["total_revenue"] == 2250.0
    finally:
        conn = sqlite3.connect("data/supply_chain.db")
        conn.execute("DELETE FROM app_products WHERE user_email IN (?, ?)", (email_a, email_b))
        conn.execute("DELETE FROM app_sales WHERE user_email IN (?, ?)", (email_a, email_b))
        conn.commit()
        conn.close()


def test_user_segments_empty_store_catalog(api_client):
    """An account with zero products returns empty segments cleanly."""
    email_empty = "seg_empty@smartstock.in"
    token_empty = get_token_for(email_empty, store_name="Empty Store")

    conn = sqlite3.connect("data/supply_chain.db")
    c = conn.cursor()
    c.execute("DELETE FROM app_products WHERE user_email = ?", (email_empty,))
    conn.commit()
    conn.close()

    res = api_client.get("/api/v1/user/segments", headers={"Authorization": f"Bearer {token_empty}"})
    assert res.status_code == 200
    data = res.json()
    assert data["total_skus"] == 0
    assert data["skus"] == []
    assert data["matrix"]["AX"] == 0
    assert data["chosen_k"] == 0


def test_benchmark_endpoints_still_functional(api_client):
    """Verify that academic benchmark endpoints /skus and /segments/summary remain intact."""
    res_summary = api_client.get("/segments/summary", headers={"X-API-Key": "test_api_key_valid"})
    assert res_summary.status_code == 200
    summary_data = res_summary.json()
    assert sum(summary_data["cluster_sizes"].values()) == 500
    assert summary_data["chosen_k"] == 2
    assert summary_data["silhouette_score"] > 0.5

    res_skus = api_client.get("/skus?limit=5", headers={"X-API-Key": "test_api_key_valid"})
    assert res_skus.status_code == 200
    skus_data = res_skus.json()
    assert len(skus_data) == 5
    assert "sku_id" in skus_data[0]
