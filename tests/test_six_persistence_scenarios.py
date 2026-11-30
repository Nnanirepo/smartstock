import uuid
import pytest
import httpx
from app.services.supabase_service import SupabaseAppService

API_URL = "http://localhost:8000"
TEST_EMAIL = "owner@sharmakirana.in"
TEST_PASSWORD = "terminal123"

@pytest.fixture(scope="module")
def auth_context():
    """Authenticate seed merchant and obtain live bearer token and shop context."""
    with httpx.Client(base_url=API_URL, timeout=15.0) as client:
        login_resp = client.post("/api/v1/auth/login", json={
            "email": TEST_EMAIL,
            "password": TEST_PASSWORD
        })
        assert login_resp.status_code == 200, f"Login failed: {login_resp.text}"
        token_data = login_resp.json()
        token = token_data.get("token") or token_data.get("access_token")
        headers = {
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }

        # Connect to hosted Supabase
        sb_svc = SupabaseAppService()
        shop = sb_svc.resolve_user_shop(TEST_EMAIL)
        assert shop is not None, "Failed to resolve merchant shop in Supabase"
        shop_id = shop["id"]

        yield {
            "client": client,
            "headers": headers,
            "token": token,
            "shop_id": shop_id,
            "sb_svc": sb_svc
        }

def test_1_manual_product_creation(auth_context):
    """
    Test 1: Manual Product Creation
    Create a new product with unique SKU, verify in DB (both SQLite & Supabase)
    and ensure correct name, price, stock, category.
    """
    client = auth_context["client"]
    headers = auth_context["headers"]
    shop_id = auth_context["shop_id"]
    sb = auth_context["sb_svc"].client

    unique_suffix = str(uuid.uuid4())[:6].upper()
    test_sku = f"TEST-MANUAL-{unique_suffix}"
    prod_payload = {
        "sku": test_sku,
        "name": f"Premium Basmati Rice {unique_suffix}",
        "unit_price": 185.50,
        "unit_cost": 150.00,
        "stock_on_hand": 35,
        "reorder_point": 10,
        "safety_stock": 5,
        "lead_time_days": 4,
        "category_name": "Groceries & Grains",
        "supplier": "India Gate Mills"
    }

    # 1. Create product via backend API
    res = client.post("/api/v1/user/products", json=prod_payload, headers=headers)
    assert res.status_code == 200, f"Create product failed: {res.text}"
    created = res.json()
    assert created["sku"] == test_sku
    assert created["name"] == prod_payload["name"]
    assert float(created["unit_price"]) == 185.50
    assert int(created["stock_on_hand"]) == 35

    # 2. Verify backend inventory catalogue reflects product
    list_res = client.get("/api/v1/user/products", headers=headers)
    assert list_res.status_code == 200
    all_prods = list_res.json()
    found = [p for p in all_prods if p["sku"] == test_sku]
    assert len(found) == 1, f"Product {test_sku} not found in inventory list"
    assert found[0]["category_name"] == "Groceries & Grains"
    assert found[0]["supplier"] == "India Gate Mills"

    # 3. Verify in hosted Supabase database
    sb_res = sb.table("products").select("*").eq("shop_id", shop_id).eq("sku", test_sku).execute()
    assert len(sb_res.data) == 1, f"Product {test_sku} not synchronized to Supabase"
    sb_prod = sb_res.data[0]
    assert sb_prod["name"] == prod_payload["name"]
    assert float(sb_prod["unit_price"]) == 185.50
    assert int(sb_prod["stock_on_hand"]) == 35
    assert sb_prod["category_name"] == "Groceries & Grains"

def test_2_product_csv_import(auth_context):
    """
    Test 2: Product CSV Import
    Import at least 5 products via the import engine.
    Verify valid products are created in SQLite & Supabase, and stock counts match.
    """
    client = auth_context["client"]
    headers = auth_context["headers"]
    shop_id = auth_context["shop_id"]
    sb = auth_context["sb_svc"].client

    batch_tag = str(uuid.uuid4())[:4].upper()
    csv_rows = [
        {"name": f"Chana Dal 1kg {batch_tag}", "sku": f"DAL-CHANA-{batch_tag}", "price": "120.00", "cost": "95.00", "stock": "45", "reorder": "10", "category": "Groceries & Grains", "supplier": "Wholesale Hub"},
        {"name": f"Moong Dal 1kg {batch_tag}", "sku": f"DAL-MOONG-{batch_tag}", "price": "140.00", "cost": "110.00", "stock": "30", "reorder": "8", "category": "Groceries & Grains", "supplier": "Wholesale Hub"},
        {"name": f"Sunflower Oil 1L {batch_tag}", "sku": f"OIL-SUN-{batch_tag}", "price": "165.00", "cost": "135.00", "stock": "50", "reorder": "15", "category": "Oils & Spices", "supplier": "Fortune Direct"},
        {"name": f"Mustard Oil 1L {batch_tag}", "sku": f"OIL-MUST-{batch_tag}", "price": "175.00", "cost": "145.00", "stock": "25", "reorder": "10", "category": "Oils & Spices", "supplier": "Fortune Direct"},
        {"name": f"Washing Powder 1kg {batch_tag}", "sku": f"DET-WASH-{batch_tag}", "price": "90.00", "cost": "72.00", "stock": "60", "reorder": "20", "category": "Personal & Home Care", "supplier": "HUL Depot"},
    ]

    # Validate datasets
    val_payload = {
        "mode": "update_existing",
        "datasets": [{
            "file_name": f"catalog_{batch_tag}.csv",
            "sheet_name": "CSV",
            "entity_type": "products",
            "mappings": {
                "name": "product_name",
                "sku": "sku",
                "price": "selling_price",
                "cost": "purchase_cost",
                "stock": "current_stock",
                "reorder": "reorder_point",
                "category": "category",
                "supplier": "supplier"
            },
            "rows": csv_rows
        }]
    }
    val_res = client.post("/api/v1/user/import/validate", json=val_payload, headers=headers)
    assert val_res.status_code == 200, f"Validation failed: {val_res.text}"
    val_data = val_res.json()
    assert val_data["counts"]["valid"] == 5

    # Commit import
    commit_payload = {
        "mode": "update_existing",
        "file_names": [f"catalog_{batch_tag}.csv"],
        "validation_counts": val_data["counts"],
        "records": val_data["valid_records"]
    }
    commit_res = client.post("/api/v1/user/import/commit", json=commit_payload, headers=headers)
    assert commit_res.status_code == 200, f"Commit failed: {commit_res.text}"
    summary = commit_res.json()["summary"]
    assert summary["products_imported"] >= 5 or summary["products_updated"] >= 5

    # Verify all 5 products exist in Supabase and inventory
    for r in csv_rows:
        sb_chk = sb.table("products").select("*").eq("shop_id", shop_id).eq("sku", r["sku"]).execute()
        assert len(sb_chk.data) == 1, f"Imported product {r['sku']} not found in Supabase"
        assert int(sb_chk.data[0]["stock_on_hand"]) == int(r["stock"])

def test_3_historical_sales_import(auth_context):
    """
    Test 3: Historical Sales Import
    Import historical sales records containing multiple sales for the same product SKU.
    Verify product is NOT duplicated in catalogue, sales are logged, and current stock is NOT decremented.
    """
    client = auth_context["client"]
    headers = auth_context["headers"]
    shop_id = auth_context["shop_id"]
    sb = auth_context["sb_svc"].client

    batch_tag = str(uuid.uuid4())[:4].upper()
    sku = f"HIST-ITEM-{batch_tag}"

    # First ensure a product exists with known stock = 50
    p_res = client.post("/api/v1/user/products", json={
        "sku": sku,
        "name": f"Roasted Cashews 500g {batch_tag}",
        "unit_price": 450.00,
        "unit_cost": 360.00,
        "stock_on_hand": 50,
        "reorder_point": 10,
        "category_name": "Groceries & Grains",
        "supplier": "Nuts Wholesale"
    }, headers=headers)
    assert p_res.status_code == 200

    # Sales rows with multiple historical transactions for the same SKU
    sales_rows = [
        {"invoice_number": f"INV-{batch_tag}-01", "sale_date": "2026-11-01T10:00:00", "sku": sku, "product_name": f"Roasted Cashews 500g {batch_tag}", "qty_sold": "2", "sale_amount": "900.00", "payment_method": "UPI"},
        {"invoice_number": f"INV-{batch_tag}-02", "sale_date": "2026-11-02T14:30:00", "sku": sku, "product_name": f"Roasted Cashews 500g {batch_tag}", "qty_sold": "3", "sale_amount": "1350.00", "payment_method": "Cash"},
        {"invoice_number": f"INV-{batch_tag}-03", "sale_date": "2026-11-03T18:15:00", "sku": sku, "product_name": f"Roasted Cashews 500g {batch_tag}", "qty_sold": "1", "sale_amount": "450.00", "payment_method": "Card"},
    ]

    val_payload = {
        "mode": "initial_migration",
        "datasets": [{
            "file_name": f"sales_history_{batch_tag}.csv",
            "sheet_name": "CSV",
            "entity_type": "sales",
            "mappings": {
                "invoice_number": "invoice_number",
                "sale_date": "sale_date",
                "sku": "sku",
                "product_name": "product_name",
                "qty_sold": "qty_sold",
                "sale_amount": "line_total",
                "payment_method": "payment_method"
            },
            "rows": sales_rows
        }]
    }
    v_res = client.post("/api/v1/user/import/validate", json=val_payload, headers=headers)
    assert v_res.status_code == 200
    val_data = v_res.json()
    assert val_data["counts"]["valid"] == 3

    c_res = client.post("/api/v1/user/import/commit", json={
        "mode": "initial_migration",
        "file_names": [f"sales_history_{batch_tag}.csv"],
        "validation_counts": val_data["counts"],
        "records": val_data["valid_records"]
    }, headers=headers)
    assert c_res.status_code == 200
    summary = c_res.json()["summary"]
    assert summary["sales_imported"] == 3

    # CRITICAL: Verify product is NOT duplicated in catalogue
    list_res = client.get("/api/v1/user/products", headers=headers)
    matching = [p for p in list_res.json() if p["sku"] == sku]
    assert len(matching) == 1, f"Expected exactly 1 catalogue record for {sku}, found {len(matching)}"

    # CRITICAL: Verify current stock on hand was NOT accidentally decremented by historical sales
    assert matching[0]["stock_on_hand"] == 50, f"Historical sales incorrectly modified stock! Got {matching[0]['stock_on_hand']}, expected 50"

def test_4_duplicate_csv_import_idempotency(auth_context):
    """
    Test 4: Duplicate Import
    Import the exact same sales records again.
    Verify idempotent behavior: duplicates skipped, no duplicate entries created.
    """
    client = auth_context["client"]
    headers = auth_context["headers"]

    batch_tag = str(uuid.uuid4())[:4].upper()
    sku = f"DUP-ITEM-{batch_tag}"

    # Create base product
    client.post("/api/v1/user/products", json={
        "sku": sku,
        "name": f"Almonds 500g {batch_tag}",
        "unit_price": 500.00,
        "unit_cost": 400.00,
        "stock_on_hand": 30,
        "reorder_point": 5,
        "category_name": "Groceries & Grains",
        "supplier": "Nuts Wholesale"
    }, headers=headers)

    single_sale = [{
        "invoice_number": f"INV-DUP-{batch_tag}",
        "sale_date": "2026-11-10T12:00:00",
        "sku": sku,
        "product_name": f"Almonds 500g {batch_tag}",
        "qty_sold": "2",
        "sale_amount": "1000.00",
        "payment_method": "Cash"
    }]

    val_payload = {
        "mode": "initial_migration",
        "datasets": [{
            "file_name": f"sales_{batch_tag}.csv",
            "sheet_name": "CSV",
            "entity_type": "sales",
            "mappings": {
                "invoice_number": "invoice_number",
                "sale_date": "sale_date",
                "sku": "sku",
                "product_name": "product_name",
                "qty_sold": "qty_sold",
                "sale_amount": "line_total",
                "payment_method": "payment_method"
            },
            "rows": single_sale
        }]
    }

    # Pass 1: Commit once
    v1 = client.post("/api/v1/user/import/validate", json=val_payload, headers=headers).json()
    c1 = client.post("/api/v1/user/import/commit", json={
        "mode": "initial_migration",
        "file_names": [f"sales_{batch_tag}.csv"],
        "validation_counts": v1["counts"],
        "records": v1["valid_records"]
    }, headers=headers).json()
    assert c1["summary"]["sales_imported"] == 1

    # Pass 2: Commit identical file again
    v2 = client.post("/api/v1/user/import/validate", json=val_payload, headers=headers).json()
    c2 = client.post("/api/v1/user/import/commit", json={
        "mode": "initial_migration",
        "file_names": [f"sales_{batch_tag}.csv"],
        "validation_counts": v2["counts"],
        "records": v2["valid_records"]
    }, headers=headers).json()

    # Pass 2 must report duplicate skipped and 0 newly imported
    assert c2["summary"]["sales_imported"] == 0
    assert c2["summary"]["duplicates_skipped"] >= 1

def test_5_pos_sale_and_stock_deduction(auth_context):
    """
    Test 5: POS Sale Functionality
    Perform a POS checkout transaction on a product.
    Verify stock is atomically decremented in database and synchronized to Supabase.
    """
    client = auth_context["client"]
    headers = auth_context["headers"]
    shop_id = auth_context["shop_id"]
    sb = auth_context["sb_svc"].client

    batch_tag = str(uuid.uuid4())[:4].upper()
    sku = f"POS-TEST-{batch_tag}"

    # 1. Create product with initial stock = 20
    p_res = client.post("/api/v1/user/products", json={
        "sku": sku,
        "name": f"Tata Tea Gold 500g {batch_tag}",
        "unit_price": 270.00,
        "unit_cost": 220.00,
        "stock_on_hand": 20,
        "reorder_point": 5,
        "category_name": "Packaged Foods & Dairy",
        "supplier": "Tata Consumer"
    }, headers=headers)
    assert p_res.status_code == 200
    prod = p_res.json()
    prod_id = prod["id"]

    # 2. Record sale of 3 units
    sale_payload = {
        "product_id": prod_id,
        "product_name": prod["name"],
        "units": 3,
        "sale_amount": 810.00,
        "unit_price": 270.00,
        "unit_cost": 220.00,
        "timestamp": "2026-11-30T12:00:00",
        "idempotency_key": f"sale-pos-{batch_tag}"
    }
    s_res = client.post("/api/v1/user/sales", json=sale_payload, headers=headers)
    assert s_res.status_code == 200, f"Sale recording failed: {s_res.text}"
    s_data = s_res.json()
    assert s_data["remaining_stock"] == 17

    # 3. Verify stock in inventory list
    inv_res = client.get("/api/v1/user/products", headers=headers)
    p_updated = [p for p in inv_res.json() if p["sku"] == sku][0]
    assert p_updated["stock_on_hand"] == 17

    # 4. Verify in Supabase
    sb_p = sb.table("products").select("*").eq("shop_id", shop_id).eq("sku", sku).execute()
    assert len(sb_p.data) == 1
    assert sb_p.data[0]["stock_on_hand"] == 17

def test_6_persistence_across_sessions(auth_context):
    """
    Test 6: Persistence
    Log in with a fresh session, verify all catalog items, stock updates,
    and sales transactions persist accurately.
    """
    client = auth_context["client"]

    # Authenticate freshly
    fresh_login = client.post("/api/v1/auth/login", json={
        "email": TEST_EMAIL,
        "password": TEST_PASSWORD
    })
    assert fresh_login.status_code == 200
    fresh_data = fresh_login.json()
    fresh_token = fresh_data.get("token") or fresh_data.get("access_token")
    fresh_headers = {
        "Authorization": f"Bearer {fresh_token}",
        "Content-Type": "application/json"
    }

    # Fetch products and sales
    prods_resp = client.get("/api/v1/user/products", headers=fresh_headers)
    assert prods_resp.status_code == 200
    products = prods_resp.json()
    assert len(products) > 0, "Products catalog is empty on session restoration"

    sales_resp = client.get("/api/v1/user/sales", headers=fresh_headers)
    assert sales_resp.status_code == 200
    sales = sales_resp.json()
    assert len(sales) > 0, "Sales history is empty on session restoration"
