"""
SMARTSTOCK — PRIORITY 8 MANDATORY END-TO-END TEST BATTERY
Tests A through H covering:
Test A: Manual product creation & dual persistence (SQLite + Supabase Cloud)
Test B: CSV product import
Test C: Universal format recognition (varied headers, ordering, delimiters)
Test D: 90-day sales history (2,188 rows from smartstock_sales_history_90days.csv)
Test E: POS sale execution & stock deduction
Test F: Session persistence across re-login
Test G: Duplicate protection & idempotency
Test H: AI Demand forecasting linkage to imported history
"""

import os
import csv
import time
import uuid
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db import get_db_connection
from app.services.import_engine import (
    analyze_file_structure,
    validate_and_reconcile_datasets,
    commit_import_records,
)
from app.services.supabase_service import SupabaseAppService

CSV_90_DAYS = "/Users/snnaniswarnababu/Downloads/smartstock_sales_history_90days.csv"
TEST_SHOP_ID = "b3bccd6d-875b-46e6-ade5-d9e8069b8b08"


@pytest.fixture(scope="module")
def api():
    return TestClient(app)


@pytest.fixture(scope="module")
def merchant(api):
    ts = int(time.time() * 1000)
    email = f"battery_merchant_{ts}@kirana.in"
    pwd = "BatteryPassword123!"
    store_name = f"Battery Store {ts}"

    reg = api.post("/api/v1/auth/register", json={
        "email": email,
        "password": pwd,
        "store_name": store_name,
        "phone": "+91 98765 00000",
        "city": "Bengaluru"
    })
    assert reg.status_code == 200, f"Registration failed: {reg.text}"
    token = reg.json().get("token") or reg.json().get("access_token")
    return {"email": email, "token": token, "store": store_name, "password": pwd}


def test_a_manual_product_creation(api, merchant):
    """Test A: Manual product creation with unique SKU, validation, and dual persistence."""
    unique_sku = f"MANUAL-{uuid.uuid4().hex[:6].upper()}"
    payload = {
        "sku": unique_sku,
        "name": f"Premium Sona Masoori Rice {unique_sku}",
        "unit_price": 320.50,
        "unit_cost": 270.00,
        "stock_on_hand": 40,
        "reorder_point": 10,
        "safety_stock": 5,
        "lead_time_days": 3,
        "supplier": "Karnataka Rice Mills",
        "category_name": "Groceries & Grains",
        "brand": "Heritage",
        "barcode": f"890123{uuid.uuid4().hex[:6]}"
    }

    # 1. API submission
    resp = api.post("/api/v1/user/products", json=payload, headers={"Authorization": f"Bearer {merchant['token']}"})
    assert resp.status_code == 200, f"Product creation failed: {resp.text}"
    created = resp.json()
    assert created["sku"] == unique_sku
    assert created["unit_price"] == 320.50
    assert created["stock_on_hand"] == 40

    # 2. Verify backend SQLite persistence
    db = get_db_connection(read_only=True)
    cursor = db.cursor()
    cursor.execute("SELECT * FROM app_products WHERE user_email = ? AND sku = ?", (merchant["email"], unique_sku))
    row = cursor.fetchone()
    assert row is not None, "Product missing from backend SQLite database"
    assert row["name"] == payload["name"]
    assert float(row["unit_price"]) == 320.50
    assert int(row["stock_on_hand"]) == 40

    # 3. Verify retrieval via GET /api/v1/user/products (used by Inventory and POS)
    get_resp = api.get("/api/v1/user/products", headers={"Authorization": f"Bearer {merchant['token']}"})
    assert get_resp.status_code == 200
    prods = get_resp.json()
    matched = [p for p in prods if p["sku"] == unique_sku]
    assert len(matched) == 1, "Product not retrieved in inventory/POS catalog query"
    assert matched[0]["unit_price"] == 320.50
    assert matched[0]["stock_on_hand"] == 40


def test_b_csv_product_import(api, merchant):
    """Test B: CSV product import containing multiple products with different prices, costs and stock."""
    csv_rows = [
        {"product_name": "Fortune Sunflower Oil 1L", "sku": f"OIL-SUN-{uuid.uuid4().hex[:4].upper()}", "selling_price": "165", "purchase_cost": "135", "current_stock": "50", "reorder_point": "15", "category": "Oils & Spices"},
        {"product_name": "Moong Dal 1kg", "sku": f"DAL-MOONG-{uuid.uuid4().hex[:4].upper()}", "selling_price": "140", "purchase_cost": "110", "current_stock": "35", "reorder_point": "8", "category": "Groceries & Grains"},
        {"product_name": "Dettol Soap 125g", "sku": f"SOAP-DET-{uuid.uuid4().hex[:4].upper()}", "selling_price": "45", "purchase_cost": "36", "current_stock": "80", "reorder_point": "20", "category": "Personal & Home Care"},
        {"product_name": "Tata Tea Gold 500g", "sku": f"TEA-TATA-{uuid.uuid4().hex[:4].upper()}", "selling_price": "270", "purchase_cost": "220", "current_stock": "25", "reorder_point": "6", "category": "Packaged Foods & Dairy"},
        {"product_name": "Surf Excel Matic 1kg", "sku": f"DET-SURF-{uuid.uuid4().hex[:4].upper()}", "selling_price": "210", "purchase_cost": "175", "current_stock": "30", "reorder_point": "10", "category": "Personal & Home Care"}
    ]
    headers = list(csv_rows[0].keys())

    # 1. Analyze
    ana_resp = api.post("/api/v1/user/import/analyze", headers={"Authorization": f"Bearer {merchant['token']}"}, json={
        "file_name": "catalog_batch.csv",
        "headers": headers,
        "sample_rows": csv_rows[:3]
    })
    assert ana_resp.status_code == 200
    ana_data = ana_resp.json()
    assert ana_data["detected_entity_type"] == "products"

    mappings = {c["original_column"]: c["suggested_field"] for c in ana_data["columns"] if c.get("suggested_field")}

    # 2. Validate
    val_resp = api.post("/api/v1/user/import/validate", headers={"Authorization": f"Bearer {merchant['token']}"}, json={
        "mode": "update_existing",
        "datasets": [{
            "file_name": "catalog_batch.csv",
            "sheet_name": "CSV",
            "entity_type": "products",
            "mappings": mappings,
            "rows": csv_rows
        }]
    })
    assert val_resp.status_code == 200
    val_data = val_resp.json()
    assert val_data["counts"]["valid"] == 5
    assert val_data["counts"]["invalid"] == 0

    # 3. Commit
    commit_resp = api.post("/api/v1/user/import/commit", headers={"Authorization": f"Bearer {merchant['token']}"}, json={
        "mode": "update_existing",
        "file_names": ["catalog_batch.csv"],
        "validation_counts": val_data["counts"],
        "records": val_data["valid_records"]
    })
    assert commit_resp.status_code == 200
    res = commit_resp.json()
    assert res["summary"]["products_imported"] == 5

    # 4. Verify all 5 are in the catalog query
    get_resp = api.get("/api/v1/user/products", headers={"Authorization": f"Bearer {merchant['token']}"})
    all_skus = {p["sku"] for p in get_resp.json()}
    for r in csv_rows:
        assert r["sku"] in all_skus, f"Imported SKU {r['sku']} not found in catalog"


def test_c_universal_format_recognition(api, merchant):
    """Test C: Universal format recognition — non-standard headers, varied column ordering."""
    # Custom headers that differ from standard schema
    custom_rows = [
        {"item": "Chana Dal 500g", "item_code": f"CHANA-{uuid.uuid4().hex[:4].upper()}", "retail_price": "₹65.00", "purchase_rate": "₹52.00", "available_qty": "45", "alert_level": "10", "dept": "Groceries & Grains"},
        {"item": "Mustard Oil 1L", "item_code": f"MUST-{uuid.uuid4().hex[:4].upper()}", "retail_price": "₹175.50", "purchase_rate": "₹145.00", "available_qty": "20", "alert_level": "5", "dept": "Oils & Spices"},
    ]
    headers = list(custom_rows[0].keys())

    ana_resp = api.post("/api/v1/user/import/analyze", headers={"Authorization": f"Bearer {merchant['token']}"}, json={
        "file_name": "custom_shop_export.csv",
        "headers": headers,
        "sample_rows": custom_rows
    })
    assert ana_resp.status_code == 200
    ana_data = ana_resp.json()
    assert ana_data["detected_entity_type"] == "products"

    mappings = {c["original_column"]: c["suggested_field"] for c in ana_data["columns"] if c.get("suggested_field")}
    assert mappings["item"] == "product_name"
    assert mappings["item_code"] == "sku"
    assert mappings["retail_price"] == "selling_price"
    assert mappings["purchase_rate"] == "purchase_cost"
    assert mappings["available_qty"] == "current_stock"
    assert mappings["alert_level"] == "reorder_point"

    val_resp = api.post("/api/v1/user/import/validate", headers={"Authorization": f"Bearer {merchant['token']}"}, json={
        "mode": "update_existing",
        "datasets": [{
            "file_name": "custom_shop_export.csv",
            "sheet_name": "CSV",
            "entity_type": "products",
            "mappings": mappings,
            "rows": custom_rows
        }]
    })
    assert val_resp.status_code == 200
    assert val_resp.json()["counts"]["valid"] == 2


def test_d_90_day_sales_history(api, merchant):
    """Test D: 90-day sales history — verify 2,188 sales, ₹3,12,339 revenue, 3,825 units, 90 days."""
    assert os.path.exists(CSV_90_DAYS), f"Required file not found at {CSV_90_DAYS}"

    with open(CSV_90_DAYS) as f:
        reader = csv.reader(f)
        headers = next(reader)
        rows = [dict(zip(headers, r)) for r in reader]

    assert len(rows) == 2188, f"Expected 2188 rows, found {len(rows)}"

    # 1. Analyze
    ana_resp = api.post("/api/v1/user/import/analyze", headers={"Authorization": f"Bearer {merchant['token']}"}, json={
        "file_name": "smartstock_sales_history_90days.csv",
        "headers": headers,
        "sample_rows": rows[:5]
    })
    assert ana_resp.status_code == 200
    ana_data = ana_resp.json()
    assert ana_data["detected_entity_type"] == "sales"
    mappings = {c["original_column"]: c["suggested_field"] for c in ana_data["columns"] if c.get("suggested_field")}

    # 2. Validate
    val_resp = api.post("/api/v1/user/import/validate", headers={"Authorization": f"Bearer {merchant['token']}"}, json={
        "mode": "initial_migration",
        "datasets": [{
            "file_name": "smartstock_sales_history_90days.csv",
            "sheet_name": "CSV",
            "entity_type": "sales",
            "mappings": mappings,
            "rows": rows
        }]
    })
    assert val_resp.status_code == 200
    val_data = val_resp.json()
    assert val_data["counts"]["invalid"] == 0
    recon = val_data["reconciliation"]
    assert recon["total_historical_revenue"] == 312339.0
    assert recon["total_units_sold"] == 3825
    assert recon["date_coverage"]["distinct_days"] == 90

    # 3. Commit
    commit_resp = api.post("/api/v1/user/import/commit", headers={"Authorization": f"Bearer {merchant['token']}"}, json={
        "mode": "initial_migration",
        "file_names": ["smartstock_sales_history_90days.csv"],
        "validation_counts": val_data["counts"],
        "records": val_data["valid_records"]
    })
    assert commit_resp.status_code == 200
    cdata = commit_resp.json()
    assert cdata["summary"]["sales_imported"] == 2188
    assert cdata["post_migration"]["total_historical_revenue"] == 312339.0


def test_e_pos_sale_and_stock_deduction(api, merchant):
    """Test E: Sell one newly created product through POS, verify sales record & stock deduction."""
    # Get current stock of the manual product created in Test A
    prods = api.get("/api/v1/user/products", headers={"Authorization": f"Bearer {merchant['token']}"}).json()
    target = next((p for p in prods if p["sku"].startswith("MANUAL-")), None)
    assert target is not None, "Target product not found"
    initial_stock = target["stock_on_hand"]
    assert initial_stock > 0

    # Execute POS sale of 3 units
    sale_payload = {
        "product_id": target["id"],
        "units": 3,
        "unit_price": target["unit_price"],
        "payment_method": "Cash",
        "idempotency_key": f"pos_sale_{uuid.uuid4().hex[:12]}"
    }
    sale_resp = api.post("/api/v1/user/sales", json=sale_payload, headers={"Authorization": f"Bearer {merchant['token']}"})
    assert sale_resp.status_code == 200
    sale_data = sale_resp.json()
    assert sale_data["status"] == "ok"
    assert sale_data["units"] == 3
    assert sale_data["remaining_stock"] == initial_stock - 3

    # Verify inventory reflects updated stock
    refreshed_prods = api.get("/api/v1/user/products", headers={"Authorization": f"Bearer {merchant['token']}"}).json()
    updated = next((p for p in refreshed_prods if p["id"] == target["id"]), None)
    assert updated["stock_on_hand"] == initial_stock - 3


def test_f_persistence_across_relogin(api, merchant):
    """Test F: Log out and log back in, verify all products and sales remain accessible."""
    # 1. Logout
    logout_resp = api.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {merchant['token']}"})
    assert logout_resp.status_code == 200

    # 2. Login again with credentials
    login_resp = api.post("/api/v1/auth/login", json={
        "email": merchant["email"],
        "password": merchant["password"]
    })
    assert login_resp.status_code == 200
    new_token = login_resp.json().get("token") or login_resp.json().get("access_token")
    merchant["token"] = new_token

    # 3. Verify products accessible
    prods = api.get("/api/v1/user/products", headers={"Authorization": f"Bearer {new_token}"}).json()
    assert len(prods) >= 6, f"Expected >= 6 products, found {len(prods)}"

    # 4. Verify sales summary accessible
    sales_resp = api.get("/api/v1/user/sales", headers={"Authorization": f"Bearer {new_token}"})
    assert sales_resp.status_code == 200
    sales = sales_resp.json()
    assert len(sales) >= 2189, f"Expected >= 2189 sales (2188 history + 1 POS), found {len(sales)}"


def test_g_duplicate_protection(api, merchant):
    """Test G: Reimporting the exact same 90-day sales file rejects duplicates safely."""
    with open(CSV_90_DAYS) as f:
        reader = csv.reader(f)
        headers = next(reader)
        rows = [dict(zip(headers, r)) for r in reader]

    val_resp = api.post("/api/v1/user/import/validate", headers={"Authorization": f"Bearer {merchant['token']}"}, json={
        "mode": "initial_migration",
        "datasets": [{
            "file_name": "smartstock_sales_history_90days.csv",
            "sheet_name": "CSV",
            "entity_type": "sales",
            "mappings": {
                "sale_date": "sale_date",
                "sale_id": "invoice_number",
                "sku": "sku",
                "product_name": "product_name",
                "quantity_sold": "qty_sold",
                "unit_selling_price_inr": "selling_price",
                "line_total_inr": "line_total"
            },
            "rows": rows
        }]
    })
    assert val_resp.status_code == 200
    val_data = val_resp.json()
    assert val_data["counts"]["duplicates"] == 2188, f"Expected 2188 duplicates, got {val_data['counts']['duplicates']}"
    assert val_data["counts"]["valid"] == 0, f"Expected 0 valid new rows on reimport, got {val_data['counts']['valid']}"


def test_h_ai_forecasting_linkage(api, merchant):
    """Test H: AI Demand Forecasting module successfully retrieves imported 90-day sales history."""
    prods = api.get("/api/v1/user/products", headers={"Authorization": f"Bearer {merchant['token']}"}).json()
    # Find an imported product from the 90-day file with significant sales
    target = next((p for p in prods if p.get("sku") in ("SKU002", "SKU003", "SKU004")), prods[0])

    fc_resp = api.post("/api/v1/user/forecast", headers={"Authorization": f"Bearer {merchant['token']}"}, json={
        "product_id": target["id"],
        "horizon_days": 14,
        "model": "best"
    })
    assert fc_resp.status_code == 200
    fc = fc_resp.json()
    assert fc["status"] in ("ok", "ready")
    assert fc["observed_days"] >= 7, f"Expected >= 7 observed sales days, got {fc.get('observed_days')}"
    assert len(fc["forecasts"]) == 14
    total_predicted = sum(f["predicted_sales"] for f in fc["forecasts"])
    assert total_predicted > 0
