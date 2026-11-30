import csv
import io
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import app


def _cleanup_users(*emails: str) -> None:
    conn = sqlite3.connect("data/supply_chain.db")
    cur = conn.cursor()
    for em in emails:
        for tbl in ("app_anomalies", "app_inventory_movements", "app_import_batches", "app_customers", "app_sales", "app_purchase_orders", "app_suppliers", "app_products", "app_sessions"):
            cur.execute(f"DELETE FROM {tbl} WHERE user_email = ?", (em,))
        cur.execute("DELETE FROM app_users WHERE email = ?", (em,))
    conn.commit()
    conn.close()


def test_full_import_reconciliation_ai_export_and_isolation():
    client = TestClient(app)
    ts = int(time.time() * 1000)
    email_a = f"mig_a_{ts}@smartstock.in"
    email_b = f"mig_b_{ts}@smartstock.in"
    pw = "MigPass123!"

    try:
        # Register Business A & Business B
        ra = client.post("/api/v1/auth/register", json={"email": email_a, "password": pw, "store_name": "Migration Store A"})
        rb = client.post("/api/v1/auth/register", json={"email": email_b, "password": pw, "store_name": "Migration Store B"})
        assert ra.status_code == 200 and rb.status_code == 200
        tok_a = ra.json()["token"]
        tok_b = rb.json()["token"]
        ha = {"Authorization": f"Bearer {tok_a}"}
        hb = {"Authorization": f"Bearer {tok_b}"}

        # ------------------------------------------------------------------
        # Test A: 100 Unique Products Import
        # ------------------------------------------------------------------
        prod_rows = []
        for i in range(1, 101):
            prod_rows.append({
                "SKU": f"MIG-{i:03d}",
                "Product Name": f"Kirana Item {i}",
                "Category": "Groceries & Grains" if i % 2 == 0 else "Oils & Spices",
                "Selling Price": str(100 + i),
                "Purchase Cost": str(80 + i),
                "Current Stock": str(15 + (i % 10)),
                "Reorder Point": "10",
            })

        an_p = client.post("/api/v1/user/import/analyze", headers=ha, json={
            "file_name": "catalog_100.csv",
            "headers": list(prod_rows[0].keys()),
            "sample_rows": prod_rows[:3],
        })
        assert an_p.status_code == 200
        an_p_data = an_p.json()
        assert an_p_data["detected_entity_type"] == "products"
        p_mappings = {c["original_column"]: c["suggested_field"] for c in an_p_data["columns"] if c["suggested_field"]}

        val_p = client.post("/api/v1/user/import/validate", headers=ha, json={
            "mode": "initial_migration",
            "datasets": [{"file_name": "catalog_100.csv", "entity_type": "products", "mappings": p_mappings, "rows": prod_rows}],
        })
        assert val_p.status_code == 200
        vp = val_p.json()
        assert vp["counts"]["valid"] == 100 and vp["counts"]["invalid"] == 0

        com_p = client.post("/api/v1/user/import/commit", headers=ha, json={
            "mode": "initial_migration",
            "file_names": ["catalog_100.csv"],
            "validation_counts": vp["counts"],
            "records": vp["valid_records"],
        })
        assert com_p.status_code == 200
        assert com_p.json()["summary"]["products_imported"] == 100

        prods_a = client.get("/api/v1/user/products", headers=ha).json()
        assert len(prods_a) == 100

        # ------------------------------------------------------------------
        # Test B & C: 90-Day Sales + Purchases + Inventory Snapshot (No sale_date->price bug!)
        # ------------------------------------------------------------------
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        sales_rows = []
        for d in range(90, 0, -1):
            dt_str = (now - timedelta(days=d)).strftime("%Y-%m-%d")
            # Inject an anomaly spike on day 15 for MIG-001
            qty1 = 45 if d == 15 else (3 + (d % 3))
            sales_rows.append({
                "invoice_no": f"INV-{d}-1",
                "sale_date": dt_str,
                "sku": "MIG-001",
                "product_name": "Kirana Item 1",
                "qty_sold": str(qty1),
                "selling_price": "101",
                "purchase_cost": "81",
            })
            sales_rows.append({
                "invoice_no": f"INV-{d}-2",
                "sale_date": dt_str,
                "sku": "MIG-002",
                "product_name": "Kirana Item 2",
                "qty_sold": str(2 + (d % 2)),
                "selling_price": "102",
                "purchase_cost": "82",
            })

        an_s = client.post("/api/v1/user/import/analyze", headers=ha, json={
            "file_name": "sales_90d.csv",
            "headers": list(sales_rows[0].keys()),
            "sample_rows": sales_rows[:3],
        })
        assert an_s.status_code == 200
        an_s_data = an_s.json()
        assert an_s_data["detected_entity_type"] == "sales"
        s_mappings = {c["original_column"]: c["suggested_field"] for c in an_s_data["columns"] if c["suggested_field"]}
        # Critical regression check: sale_date MUST map to sale_date, NEVER selling_price
        assert s_mappings["sale_date"] == "sale_date"
        assert s_mappings["selling_price"] == "selling_price"
        assert s_mappings["qty_sold"] == "qty_sold"

        purchase_rows = [{
            "po_number": "PO-HIST-1",
            "purchase_date": (now - timedelta(days=30)).strftime("%Y-%m-%d"),
            "supplier": "Metro Wholesale",
            "sku": "MIG-001",
            "product_name": "Kirana Item 1",
            "qty_purchased": "50",
            "purchase_cost": "81",
            "total_cost": "4050",
        }]
        an_po = client.post("/api/v1/user/import/analyze", headers=ha, json={
            "file_name": "purchases.csv",
            "headers": list(purchase_rows[0].keys()),
            "sample_rows": purchase_rows,
        }).json()
        po_mappings = {c["original_column"]: c["suggested_field"] for c in an_po["columns"] if c["suggested_field"]}

        val_comb = client.post("/api/v1/user/import/validate", headers=ha, json={
            "mode": "initial_migration",
            "datasets": [
                {"file_name": "sales_90d.csv", "entity_type": "sales", "mappings": s_mappings, "rows": sales_rows},
                {"file_name": "purchases.csv", "entity_type": "purchases", "mappings": po_mappings, "rows": purchase_rows},
            ],
        }).json()
        assert val_comb["counts"]["valid"] == 181  # 180 sales + 1 purchase
        assert val_comb["counts"]["invalid"] == 0

        com_comb = client.post("/api/v1/user/import/commit", headers=ha, json={
            "mode": "initial_migration",
            "file_names": ["sales_90d.csv", "purchases.csv"],
            "validation_counts": val_comb["counts"],
            "records": val_comb["valid_records"],
        }).json()
        assert com_comb["summary"]["sales_imported"] == 180
        assert com_comb["summary"]["purchases_imported"] == 1
        assert com_comb["post_migration"]["forecast_ready_skus"] >= 2
        assert com_comb["post_migration"]["anomalies_detected"] >= 1

        # Unique products must remain 100 (NOT 100 + 180!) and stock must NOT be subtracted by historical sales
        prods_after_sales = client.get("/api/v1/user/products", headers=ha).json()
        assert len(prods_after_sales) == 100
        mig1 = next(p for p in prods_after_sales if p["sku"] == "MIG-001")
        assert mig1["stock_on_hand"] == 16 and mig1["unit_price"] == 101.0

        # ------------------------------------------------------------------
        # Test F: Duplicate Import Idempotency
        # ------------------------------------------------------------------
        val_dup = client.post("/api/v1/user/import/validate", headers=ha, json={
            "mode": "add_new",
            "datasets": [{"file_name": "sales_90d.csv", "entity_type": "sales", "mappings": s_mappings, "rows": sales_rows}],
        }).json()
        assert val_dup["counts"]["valid"] == 0
        assert val_dup["counts"]["duplicates"] == 180

        # ------------------------------------------------------------------
        # Test D: Logout & Login Persistence
        # ------------------------------------------------------------------
        client.post("/api/v1/auth/logout", headers=ha)
        la = client.post("/api/v1/auth/login", json={"email": email_a, "password": pw}).json()
        ha2 = {"Authorization": f"Bearer {la['token']}"}
        assert len(client.get("/api/v1/user/products", headers=ha2).json()) == 100
        assert len(client.get("/api/v1/user/sales", headers=ha2).json()) == 180

        # ------------------------------------------------------------------
        # Test E: AI Functionality Connected to Imported History
        # ------------------------------------------------------------------
        fc_res = client.post("/api/v1/user/forecast", headers=ha2, json={"product_id": mig1["id"], "horizon_days": 14, "model": "holt_winters"})
        assert fc_res.status_code == 200 and fc_res.json()["has_sufficient_data"] is True
        anom_res = client.get("/api/v1/user/anomalies", headers=ha2)
        assert anom_res.status_code == 200 and anom_res.json()["count"] >= 1
        seg_res = client.get("/api/v1/user/segments", headers=ha2)
        assert seg_res.status_code == 200 and seg_res.json()["total_skus"] == 100

        # ------------------------------------------------------------------
        # Test G: Export Complete Inventory & Sales and Re-Import into Business B
        # ------------------------------------------------------------------
        exp_prod = client.get("/api/v1/user/export/products?format=csv", headers=ha2)
        exp_sale = client.get("/api/v1/user/export/sales?format=csv", headers=ha2)
        assert exp_prod.status_code == 200 and exp_sale.status_code == 200

        parsed_prods = list(csv.DictReader(io.StringIO(exp_prod.text)))
        assert len(parsed_prods) == 100
        parsed_sales = list(csv.DictReader(io.StringIO(exp_sale.text)))
        assert len(parsed_sales) == 180

        # Re-import exported products into Business B
        an_b = client.post("/api/v1/user/import/analyze", headers=hb, json={
            "file_name": "reimport_products.csv",
            "headers": list(parsed_prods[0].keys()),
            "sample_rows": parsed_prods[:2],
        }).json()
        b_map = {c["original_column"]: c["suggested_field"] for c in an_b["columns"] if c["suggested_field"]}
        val_b = client.post("/api/v1/user/import/validate", headers=hb, json={
            "mode": "initial_migration",
            "datasets": [{"file_name": "reimport_products.csv", "entity_type": "products", "mappings": b_map, "rows": parsed_prods}],
        }).json()
        com_b = client.post("/api/v1/user/import/commit", headers=hb, json={
            "mode": "initial_migration",
            "file_names": ["reimport_products.csv"],
            "validation_counts": val_b["counts"],
            "records": val_b["valid_records"],
        }).json()
        assert com_b["summary"]["products_imported"] == 100

        # ------------------------------------------------------------------
        # Test H: Business Isolation
        # ------------------------------------------------------------------
        assert len(client.get("/api/v1/user/sales", headers=hb).json()) == 0
        assert client.get("/api/v1/user/anomalies", headers=hb).json()["count"] == 0
        rb_cross = client.post(f"/api/v1/user/import/{com_comb['batch_id']}/rollback", headers=hb)
        assert rb_cross.status_code == 404
    finally:
        _cleanup_users(email_a, email_b)
