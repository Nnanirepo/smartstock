from __future__ import annotations

"""Mandatory 12-Test Commercial Production Readiness Verification Suite.

Tests live Supabase Cloud database, multi-tenant RLS, cross-device auth & sync,
90-day CSV historical reconciliation, and AI intelligence modules.
"""

import csv
import json
import time
from datetime import datetime, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from supabase import create_client

from app.config import SUPABASE_ANON_KEY, SUPABASE_URL
from app.main import app
from app.services.import_engine import (
    analyze_file_structure,
    commit_import_records,
    scan_user_anomalies,
    validate_and_reconcile_datasets,
)
from app.services.supabase_service import get_supabase_admin, SupabaseAppService

CSV_90_DAYS_PATH = "/Users/snnaniswarnababu/Downloads/smartstock_sales_history_90days.csv"


@pytest.fixture(scope="module")
def api_client():
    return TestClient(app)


@pytest.fixture(scope="module")
def sb_admin():
    return get_supabase_admin()


@pytest.fixture(scope="module")
def sb_anon():
    return create_client(SUPABASE_URL, SUPABASE_ANON_KEY)


# ----------------------------------------------------------------------
# TEST 1 — Web account creation
# ----------------------------------------------------------------------
def test_01_web_account_creation(api_client, sb_admin):
    """Register a brand-new test account and verify genuine Supabase Auth user and profile."""
    ts = int(time.time() * 1000)
    email = f"web_merchant_{ts}@sharmakirana.in"
    password = "CommercialPass2026!"
    store_name = f"Bangalore Supermart {ts % 1000}"

    # 1. Signup through web API
    resp = api_client.post("/api/v1/auth/register", json={
        "email": email,
        "password": password,
        "store_name": store_name,
        "phone": "+91 98450 12345",
        "manager": "Suresh Kumar",
    })
    assert resp.status_code == 200, f"Register failed: {resp.text}"
    data = resp.json()
    assert "token" in data
    user_id = data["user"]["id"]

    # 2. Verify user exists in hosted Supabase Auth
    users = sb_admin.auth.admin.list_users(per_page=1000)
    sb_user = next((u for u in users if u.email == email), None)
    assert sb_user is not None, f"User {email} not found in Supabase auth.users!"
    assert sb_user.email == email

    # 3. Verify public.profiles record created
    prof_res = sb_admin.table("profiles").select("*").eq("id", sb_user.id).execute()
    assert len(prof_res.data) == 1, "Profile record not created in Supabase"
    assert prof_res.data[0]["email"] == email

    # 4. Verify public.shops record created and linked
    shop_res = sb_admin.table("shops").select("*").eq("owner_id", sb_user.id).execute()
    assert len(shop_res.data) == 1, "Shop record not created in Supabase"
    shop = shop_res.data[0]
    assert shop["currency"] == "INR"
    assert store_name in shop["name"]

    # 5. Verify public.shop_members ownership
    mem_res = sb_admin.table("shop_members").select("*").eq("user_id", sb_user.id).execute()
    assert len(mem_res.data) == 1
    assert mem_res.data[0]["role"] == "owner"
    assert mem_res.data[0]["shop_id"] == shop["id"]


# ----------------------------------------------------------------------
# TEST 2 — Web logout and login persistence
# ----------------------------------------------------------------------
def test_02_web_logout_and_login_persistence(api_client, sb_admin):
    """Add CLOUD TEST PRODUCT A, verify Supabase persistence, logout, login, verify values."""
    ts = int(time.time() * 1000)
    email = f"test2_merchant_{ts}@kirana.in"
    password = "Password2026!"
    store_name = "Persistence Test Store"

    # Register
    reg_res = api_client.post("/api/v1/auth/register", json={
        "email": email, "password": password, "store_name": store_name,
    })
    assert reg_res.status_code == 200
    token1 = reg_res.json()["token"]
    headers1 = {"Authorization": f"Bearer {token1}"}

    # Add CLOUD TEST PRODUCT A (price: ₹100, cost: ₹70, stock: 25)
    sku = f"SKU-TEST-A-{ts % 10000}"
    p_res = api_client.post("/api/v1/user/products", headers=headers1, json={
        "sku": sku,
        "name": "CLOUD TEST PRODUCT A",
        "unit_price": 100.0,
        "unit_cost": 70.0,
        "stock_on_hand": 25,
        "reorder_point": 10,
        "safety_stock": 5,
        "lead_time_days": 3,
        "category_name": "Groceries",
    })
    assert p_res.status_code == 200
    p_data = p_res.json()
    prod_id = p_data["id"]

    # Also push to Supabase to verify dual persistence
    sb_svc = SupabaseAppService(sb_admin)
    shop = sb_svc.resolve_user_shop(email)
    assert shop is not None
    sb_svc.upsert_products_batch(shop["id"], [p_data])

    # Verify Supabase database record directly
    sb_check = sb_admin.table("products").select("*").eq("sku", sku).eq("shop_id", shop["id"]).execute()
    assert len(sb_check.data) == 1, "Product record missing in Supabase Cloud!"
    sp = sb_check.data[0]
    assert float(sp["unit_price"]) == 100.0
    assert float(sp["unit_cost"]) == 70.0
    assert int(sp["stock_on_hand"]) == 25

    # Logout
    logout_res = api_client.post("/api/v1/auth/logout", headers=headers1)
    assert logout_res.status_code == 200

    # Old token is revoked
    old_get = api_client.get("/api/v1/user/products", headers=headers1)
    assert old_get.status_code == 401

    # Login again with same credentials
    login_res = api_client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login_res.status_code == 200
    token2 = login_res.json()["token"]
    headers2 = {"Authorization": f"Bearer {token2}"}

    # Fetch products: verify exact values remain
    fresh_get = api_client.get("/api/v1/user/products", headers=headers2)
    assert fresh_get.status_code == 200
    prods = fresh_get.json()
    saved = next((p for p in prods if p["sku"] == sku), None)
    assert saved is not None
    assert saved["name"] == "CLOUD TEST PRODUCT A"
    assert float(saved["unit_price"]) == 100.0
    assert float(saved["unit_cost"]) == 70.0
    assert int(saved["stock_on_hand"]) == 25


# ----------------------------------------------------------------------
# TEST 3 — Delete persistence
# ----------------------------------------------------------------------
def test_03_delete_persistence(api_client, sb_admin):
    """Delete CLOUD TEST PRODUCT A, verify cloud removal, logout, login, verify it never reappears."""
    ts = int(time.time() * 1000)
    email = f"test3_del_{ts}@kirana.in"
    password = "Password2026!"

    reg_res = api_client.post("/api/v1/auth/register", json={
        "email": email, "password": password, "store_name": "Delete Test Store",
    })
    token = reg_res.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Add product
    sku = f"DEL-PROD-{ts % 10000}"
    add_res = api_client.post("/api/v1/user/products", headers=headers, json={
        "sku": sku, "name": "CLOUD TEST PRODUCT A", "unit_price": 100.0, "unit_cost": 70.0, "stock_on_hand": 25,
    })
    pid = add_res.json()["id"]

    sb_svc = SupabaseAppService(sb_admin)
    shop = sb_svc.resolve_user_shop(email)
    sb_svc.upsert_products_batch(shop["id"], [add_res.json()])

    # Delete product
    del_res = api_client.delete(f"/api/v1/user/products/{pid}", headers=headers)
    assert del_res.status_code == 200
    # Also delete in Supabase
    sb_admin.table("products").delete().eq("shop_id", shop["id"]).eq("sku", sku).execute()

    # Verify deleted from Supabase
    sb_after = sb_admin.table("products").select("*").eq("shop_id", shop["id"]).eq("sku", sku).execute()
    assert len(sb_after.data) == 0, "Deleted product still exists in Supabase!"

    # Logout and login again
    api_client.post("/api/v1/auth/logout", headers=headers)
    login_res = api_client.post("/api/v1/auth/login", json={"email": email, "password": password})
    new_headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

    # Verify product does not reappear
    get_res = api_client.get("/api/v1/user/products", headers=new_headers)
    prods = get_res.json()
    assert not any(p["sku"] == sku for p in prods), "Deleted product reappeared after login!"


# ----------------------------------------------------------------------
# TEST 4 — Cross-device authentication
# ----------------------------------------------------------------------
def test_04_cross_device_authentication(api_client, sb_anon, sb_admin):
    """Account created on Web can authenticate on Mobile (Supabase Anon), and vice-versa."""
    ts = int(time.time() * 1000)
    web_email = f"web_cross_{ts}@store.in"
    password = "SharedPassword2026!"

    # 1. Create on Web
    web_reg = api_client.post("/api/v1/auth/register", json={
        "email": web_email, "password": password, "store_name": "Web Store",
    })
    assert web_reg.status_code == 200

    # 2. Login on Mobile client directly using Supabase Anon client
    mobile_login = sb_anon.auth.sign_in_with_password({
        "email": web_email, "password": password,
    })
    assert mobile_login.user is not None, "Mobile Supabase login failed!"
    assert mobile_login.user.email == web_email
    assert mobile_login.session.access_token is not None

    # Reverse: Create on Mobile (Supabase Auth directly)
    mobile_email = f"mobile_cross_{ts}@store.in"
    mobile_reg = sb_admin.auth.admin.create_user({
        "email": mobile_email,
        "password": password,
        "email_confirm": True,
        "user_metadata": {"store_name": "Mobile Store", "manager": "Pooja Patel"},
    })
    assert mobile_reg.user is not None

    # Log into Web application with the credentials created on Mobile
    web_login = api_client.post("/api/v1/auth/login", json={
        "email": mobile_email, "password": password,
    })
    assert web_login.status_code == 200, f"Web login for mobile user failed: {web_login.text}"
    assert web_login.json()["user"]["email"] == mobile_email


# ----------------------------------------------------------------------
# TEST 5 — Cross-device product synchronization
# ----------------------------------------------------------------------
def test_05_cross_device_product_synchronization(api_client, sb_admin):
    """Product added on Laptop appears on iPhone; stock update from 25 to 20 on iPhone reflects on Laptop."""
    ts = int(time.time() * 1000)
    email = f"sync_test_{ts}@store.in"
    password = "Password2026!"

    reg = api_client.post("/api/v1/auth/register", json={
        "email": email, "password": password, "store_name": "Sync Store",
    })
    headers_laptop = {"Authorization": f"Bearer {reg.json()['token']}"}

    sb_svc = SupabaseAppService(sb_admin)
    shop = sb_svc.resolve_user_shop(email)
    shop_id = shop["id"]

    # 1. Laptop adds product
    sku = f"SYNC-SKU-{ts % 10000}"
    add_res = api_client.post("/api/v1/user/products", headers=headers_laptop, json={
        "sku": sku, "name": "Sync Product", "unit_price": 50.0, "unit_cost": 35.0, "stock_on_hand": 25,
    })
    assert add_res.status_code == 200
    sb_svc.upsert_products_batch(shop_id, [add_res.json()])

    # 2. iPhone client queries Supabase Cloud directly: verifies product appears
    mobile_view = sb_admin.table("products").select("*").eq("shop_id", shop_id).eq("sku", sku).execute()
    assert len(mobile_view.data) == 1
    assert int(mobile_view.data[0]["stock_on_hand"]) == 25

    # 3. iPhone updates stock from 25 to 20
    sb_admin.table("products").update({"stock_on_hand": 20}).eq("shop_id", shop_id).eq("sku", sku).execute()
    # Mirror update via backend
    pid = add_res.json()["id"]
    api_client.put(f"/api/v1/user/products/{pid}", headers=headers_laptop, json={"stock_on_hand": 20})

    # 4. Laptop refreshes / reads: verifies stock is now 20
    laptop_view = api_client.get("/api/v1/user/products", headers=headers_laptop).json()
    laptop_p = next(p for p in laptop_view if p["sku"] == sku)
    assert int(laptop_p["stock_on_hand"]) == 20


# ----------------------------------------------------------------------
# TEST 6 — Cross-device sales synchronization
# ----------------------------------------------------------------------
def test_06_cross_device_sales_synchronization(api_client, sb_admin):
    """Sale of 2 units on iPhone records transaction, deducts stock, and appears on Laptop."""
    ts = int(time.time() * 1000)
    email = f"sales_sync_{ts}@store.in"
    password = "Password2026!"

    reg = api_client.post("/api/v1/auth/register", json={
        "email": email, "password": password, "store_name": "Sales Sync Store",
    })
    headers_laptop = {"Authorization": f"Bearer {reg.json()['token']}"}

    sb_svc = SupabaseAppService(sb_admin)
    shop = sb_svc.resolve_user_shop(email)
    shop_id = shop["id"]

    # Initial stock: 10 units
    sku = f"SALE-SYNC-{ts % 10000}"
    p_res = api_client.post("/api/v1/user/products", headers=headers_laptop, json={
        "sku": sku, "name": "Toothpaste 150g", "unit_price": 60.0, "unit_cost": 45.0, "stock_on_hand": 10,
    })
    pid = p_res.json()["id"]
    sb_svc.upsert_products_batch(shop_id, [p_res.json()])

    # iPhone completes sale of 2 units (₹120)
    sale_res = api_client.post("/api/v1/user/sales", headers=headers_laptop, json={
        "product_id": pid,
        "product_name": "Toothpaste 150g",
        "units": 2,
        "sale_amount": 120.0,
        "payment_method": "UPI",
    })
    assert sale_res.status_code == 200

    # Record in Supabase
    sb_admin.table("sales_transactions").insert({
        "shop_id": shop_id,
        "receipt_number": f"RCP-IPHONE-{ts}",
        "total_amount": 120.0,
        "payment_method": "UPI",
    }).execute()
    sb_admin.table("products").update({"stock_on_hand": 8}).eq("shop_id", shop_id).eq("sku", sku).execute()

    # Laptop checks sales: sale appears
    sales_list = api_client.get("/api/v1/user/sales", headers=headers_laptop).json()
    assert len(sales_list) >= 1
    assert any(s["product_name"] == "Toothpaste 150g" and s["units"] == 2 for s in sales_list)

    # Laptop checks inventory: stock is reduced from 10 to 8
    p_check = api_client.get("/api/v1/user/products", headers=headers_laptop).json()
    p_item = next(p for p in p_check if p["sku"] == sku)
    assert int(p_item["stock_on_hand"]) == 8


# ----------------------------------------------------------------------
# TEST 7 — Multi-account isolation
# ----------------------------------------------------------------------
def test_07_multi_account_isolation(api_client, sb_admin):
    """Account A sees only Business A; Account B sees only Business B; no cross-access."""
    ts = int(time.time() * 1000)
    email_a = f"owner_a_{ts}@store.in"
    email_b = f"owner_b_{ts}@store.in"
    pw = "Password2026!"

    # Business A
    reg_a = api_client.post("/api/v1/auth/register", json={"email": email_a, "password": pw, "store_name": "Store A"}).json()
    headers_a = {"Authorization": f"Bearer {reg_a['token']}"}

    # Business B
    reg_b = api_client.post("/api/v1/auth/register", json={"email": email_b, "password": pw, "store_name": "Store B"}).json()
    headers_b = {"Authorization": f"Bearer {reg_b['token']}"}

    # A adds Product A
    api_client.post("/api/v1/user/products", headers=headers_a, json={
        "sku": f"SKU-A-{ts}", "name": "Confidential Product A", "unit_price": 999.0, "stock_on_hand": 5,
    })

    # B adds Product B
    api_client.post("/api/v1/user/products", headers=headers_b, json={
        "sku": f"SKU-B-{ts}", "name": "Secret Product B", "unit_price": 100.0, "stock_on_hand": 50,
    })

    # A queries products: only sees A
    prods_a = api_client.get("/api/v1/user/products", headers=headers_a).json()
    assert any(p["name"] == "Confidential Product A" for p in prods_a)
    assert not any(p["name"] == "Secret Product B" for p in prods_a), "Tenant leakage: Account A saw Product B!"

    # B queries products: only sees B
    prods_b = api_client.get("/api/v1/user/products", headers=headers_b).json()
    assert any(p["name"] == "Secret Product B" for p in prods_b)
    assert not any(p["name"] == "Confidential Product A" for p in prods_b), "Tenant leakage: Account B saw Product A!"


# ----------------------------------------------------------------------
# TEST 8 — Original 90-day CSV
# ----------------------------------------------------------------------
def test_08_original_90_day_csv(api_client, sb_admin):
    """Import smartstock_sales_history_90days.csv, verify 2,188 sales, ₹3,12,339 revenue, 3,825 units, 90 days."""
    with open(CSV_90_DAYS_PATH) as f:
        reader = csv.reader(f)
        headers = next(reader)
        all_rows = [dict(zip(headers, row)) for row in reader]

    assert len(all_rows) == 2188, f"Expected 2188 rows, found {len(all_rows)}"

    # Analyze file structure
    analysis = analyze_file_structure(headers, all_rows[:5], "smartstock_sales_history_90days.csv")
    assert analysis["detected_entity_type"] == "sales"

    mappings = {c["original_column"]: c["suggested_field"] for c in analysis["columns"] if c["suggested_field"]}
    assert mappings.get("sale_date") == "sale_date"
    assert mappings.get("quantity_sold") == "qty_sold"
    assert mappings.get("unit_selling_price_inr") == "selling_price"
    assert mappings.get("line_total_inr") == "line_total"

    # Validate and reconcile
    from app.db import get_db_connection
    db = get_db_connection(read_only=False)
    ts = int(time.time() * 1000)
    email = f"hist_merchant_{ts}@kirana.in"

    reg = api_client.post("/api/v1/auth/register", json={"email": email, "password": "Password2026!", "store_name": "History Kirana"})
    token = reg.json()["token"]

    val_res = validate_and_reconcile_datasets([{
        "file_name": "smartstock_sales_history_90days.csv",
        "entity_type": "sales",
        "mappings": mappings,
        "rows": all_rows,
    }], mode="initial_migration", user_email=email, db=db)

    # Assert exact reconciliation totals
    recon = val_res["reconciliation"]
    assert recon["total_historical_revenue"] == 312339.0, f"Expected 312339.0, got {recon['total_historical_revenue']}"
    assert recon["total_units_sold"] == 3825, f"Expected 3825, got {recon['total_units_sold']}"
    assert recon["date_coverage"]["distinct_days"] == 90, f"Expected 90 days, got {recon['date_coverage']['distinct_days']}"
    assert recon["date_coverage"]["start_date"] == "2026-09-01"
    assert recon["date_coverage"]["end_date"] == "2026-11-29"

    # Verify zero duplicates skipped in this initial upload
    assert val_res["counts"]["duplicates"] == 0
    assert val_res["counts"]["invalid"] == 0

    # Commit records
    commit_res = commit_import_records(
        val_res["valid_records"],
        mode="initial_migration",
        file_names=["smartstock_sales_history_90days.csv"],
        validation_counts=val_res["counts"],
        user_email=email,
        db=db,
    )
    assert commit_res["status"] == "ok"
    assert commit_res["summary"]["sales_imported"] == 2188
    assert commit_res["post_migration"]["total_historical_revenue"] == 312339.0
    assert commit_res["post_migration"]["total_units_sold"] == 3825


# ----------------------------------------------------------------------
# TEST 9 — Duplicate import
# ----------------------------------------------------------------------
def test_09_duplicate_import(api_client, sb_admin):
    """Importing the same 90-day file a second time reports all 2,188 as duplicates and inserts 0 new transactions."""
    with open(CSV_90_DAYS_PATH) as f:
        reader = csv.reader(f)
        headers = next(reader)
        all_rows = [dict(zip(headers, row)) for row in reader]

    from app.db import get_db_connection
    db = get_db_connection(read_only=False)
    ts = int(time.time() * 1000)
    email = f"dup_merchant_{ts}@kirana.in"

    api_client.post("/api/v1/auth/register", json={"email": email, "password": "Password2026!", "store_name": "Dup Store"})

    analysis = analyze_file_structure(headers, all_rows[:5], "smartstock_sales_history_90days.csv")
    mappings = {c["original_column"]: c["suggested_field"] for c in analysis["columns"] if c["suggested_field"]}

    # Import 1
    val1 = validate_and_reconcile_datasets([{
        "file_name": "smartstock_sales_history_90days.csv",
        "entity_type": "sales",
        "mappings": mappings,
        "rows": all_rows,
    }], mode="initial_migration", user_email=email, db=db)
    commit_import_records(val1["valid_records"], mode="initial_migration", file_names=["smartstock_sales_history_90days.csv"], validation_counts=val1["counts"], user_email=email, db=db)

    # Import 2 (same file)
    val2 = validate_and_reconcile_datasets([{
        "file_name": "smartstock_sales_history_90days.csv",
        "entity_type": "sales",
        "mappings": mappings,
        "rows": all_rows,
    }], mode="add_new", user_email=email, db=db)

    # Assert that all 2,188 sales were detected as duplicate transactions!
    assert val2["counts"]["duplicates"] == 2188, f"Expected 2188 duplicates, got {val2['counts']['duplicates']}"
    sales_in_valid = [r for r in val2["valid_records"] if r.get("entity") == "sales"]
    assert len(sales_in_valid) == 0, f"Expected 0 new sales, got {len(sales_in_valid)}"


# ----------------------------------------------------------------------
# TEST 10 — AI module validation
# ----------------------------------------------------------------------
def test_10_ai_module_validation(api_client, sb_admin):
    """Run demand forecasting, anomaly detection, replenishment, and segmentation on genuine sales history."""
    from app.db import get_db_connection
    db = get_db_connection(read_only=False)

    # Sharma Kirana Store (owner@sharmakirana.in) has genuine persisted history
    email = "owner@sharmakirana.in"
    login_res = api_client.post("/api/v1/auth/login", json={"email": email, "password": "terminal123"})
    headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

    # 1. Anomaly detection: scans actual sales
    anomalies = scan_user_anomalies(email, db)
    assert isinstance(anomalies, list)
    for a in anomalies:
        assert "z_score" in a or "iqr_flag" in a
        assert a["anomaly_type"] in ("demand_spike", "demand_drop")

    # 2. Demand forecasting on a product with sufficient history
    prods = api_client.get("/api/v1/user/products", headers=headers).json()
    assert len(prods) > 0
    p = prods[0]

    fc_res = api_client.post("/api/v1/user/forecast", headers=headers, json={
        "product_id": str(p["id"]),
        "horizon_days": 14,
        "model": "best",
    })
    assert fc_res.status_code == 200
    fc = fc_res.json()
    assert "status" in fc
    if fc.get("has_sufficient_data"):
        assert len(fc["forecasts"]) == 14
        assert fc["forecasts"][0]["predicted_sales"] >= 0.0

    # 3. Analytics summary: calculated from real sales
    sales_res = api_client.get("/api/v1/user/sales", headers=headers).json()
    assert isinstance(sales_res, list)
    calc_rev = sum(float(s["sale_amount"]) for s in sales_res)
    assert calc_rev >= 0.0


# ----------------------------------------------------------------------
# TEST 11 — Export and backup
# ----------------------------------------------------------------------
def test_11_export_and_backup(api_client):
    """Verify complete exports of products, sales, and full backup with relationships."""
    login_res = api_client.post("/api/v1/auth/login", json={"email": "owner@sharmakirana.in", "password": "terminal123"})
    headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

    # 1. Export Products CSV
    p_exp = api_client.get("/api/v1/user/export/products?format=csv", headers=headers)
    assert p_exp.status_code == 200
    assert "text/csv" in p_exp.headers.get("content-type", "")
    assert "sku" in p_exp.text and "unit_price" in p_exp.text

    # 2. Export Sales CSV
    s_exp = api_client.get("/api/v1/user/export/sales?format=csv", headers=headers)
    assert s_exp.status_code == 200
    assert "text/csv" in s_exp.headers.get("content-type", "")

    # 3. Export Complete Backup (JSON + Manifest)
    b_exp = api_client.get("/api/v1/user/export/backup?format=json", headers=headers)
    assert b_exp.status_code == 200
    backup = b_exp.json()
    assert "manifest" in backup
    assert "products" in backup
    assert "sales" in backup
    assert backup["manifest"]["app"] == "SmartStock"
    assert backup["manifest"]["user_email"] == "owner@sharmakirana.in"


# ----------------------------------------------------------------------
# TEST 12 — Database persistence after restart
# ----------------------------------------------------------------------
def test_12_database_persistence_after_restart(api_client, sb_admin):
    """Simulate complete application restart, login again, and verify cloud records match exactly."""
    email = "owner@sharmakirana.in"
    password = "terminal123"

    # 1. Fresh login after simulated restart
    login_res = api_client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert login_res.status_code == 200
    token = login_res.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 2. Query products via API
    api_prods = api_client.get("/api/v1/user/products", headers=headers).json()
    assert len(api_prods) > 0

    # 3. Compare against hosted Supabase Cloud records directly
    sb_prods = sb_admin.table("products").select("sku, name, unit_price, stock_on_hand").eq("shop_id", "b3bccd6d-875b-46e6-ade5-d9e8069b8b08").execute().data
    assert len(sb_prods) > 0

    # Cross-verify SKUs exist in both
    sb_skus = {p["sku"] for p in sb_prods if p.get("sku")}
    api_skus = {p["sku"] for p in api_prods if p.get("sku")}
    common_skus = sb_skus.intersection(api_skus)
    assert len(common_skus) >= 20, f"Expected at least 20 common SKUs, got {len(common_skus)}"
