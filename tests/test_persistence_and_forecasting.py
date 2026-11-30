import time
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app.main import app


def test_new_product_forecast_gates_and_progression(tmp_path, monkeypatch):
    client = TestClient(app)
    ts = int(time.time() * 1000)
    email_a = f"pytest_a_{ts}@smartstock.in"
    email_b = f"pytest_b_{ts}@smartstock.in"
    pw = "TestPass123!"

    # Register Shop A
    reg_a = client.post("/api/v1/auth/register", json={
        "email": email_a,
        "password": pw,
        "store_name": "Pytest Shop A",
    })
    assert reg_a.status_code == 200
    tok_a = reg_a.json()["token"]
    headers_a = {"Authorization": f"Bearer {tok_a}"}

    # Add new product with zero sales
    prod_res = client.post("/api/v1/user/products", headers=headers_a, json={
        "name": "Pytest Soap 100g",
        "unit_price": 40.0,
        "unit_cost": 30.0,
        "stock_on_hand": 25,
        "safety_stock": 3,
        "reorder_point": 5,
    })
    assert prod_res.status_code == 200
    pid = prod_res.json()["id"]

    # 0 sales -> insufficient_history, zero fake forecasts
    fc_zero = client.post("/api/v1/user/forecast", headers=headers_a, json={
        "product_id": pid,
        "horizon_days": 14,
        "model": "best",
    })
    assert fc_zero.status_code == 200
    d0 = fc_zero.json()
    assert d0["has_sufficient_data"] is False
    assert d0["status"] == "insufficient_history"
    assert d0["forecasts"] == []
    assert "Not enough sales history yet" in d0["message"]

    # Record 8 days of sales (day -8..-1) -> preliminary forecast
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    for d_ago in range(8, 0, -1):
        client.put(f"/api/v1/user/products/{pid}", headers=headers_a, json={"stock_on_hand": 25})
        s_res = client.post("/api/v1/user/sales", headers=headers_a, json={
            "product_id": pid,
            "units": 2,
            "timestamp": (now - timedelta(days=d_ago)).isoformat(),
            "idempotency_key": f"pt-pre-{ts}-{d_ago}",
        })
        assert s_res.status_code == 200

    fc_prelim = client.post("/api/v1/user/forecast", headers=headers_a, json={
        "product_id": pid,
        "horizon_days": 14,
        "model": "best",
    })
    assert fc_prelim.status_code == 200
    d_pre = fc_prelim.json()
    assert d_pre["has_sufficient_data"] is True
    assert d_pre["is_preliminary"] is True
    assert d_pre["model_used"] == "preliminary_seasonal_naive"
    assert len(d_pre["forecasts"]) == 14

    # Add days -15..-9 -> 15+ days span -> full Holt-Winters
    for d_ago in range(15, 8, -1):
        client.put(f"/api/v1/user/products/{pid}", headers=headers_a, json={"stock_on_hand": 25})
        s_res = client.post("/api/v1/user/sales", headers=headers_a, json={
            "product_id": pid,
            "units": 3 + (d_ago % 2),
            "timestamp": (now - timedelta(days=d_ago)).isoformat(),
            "idempotency_key": f"pt-full-{ts}-{d_ago}",
        })
        assert s_res.status_code == 200

    fc_full = client.post("/api/v1/user/forecast", headers=headers_a, json={
        "product_id": pid,
        "horizon_days": 14,
        "model": "holt_winters",
    })
    assert fc_full.status_code == 200
    d_full = fc_full.json()
    assert d_full["has_sufficient_data"] is True
    assert d_full["is_preliminary"] is False
    assert len(d_full["forecasts"]) == 14

    # Register Shop B -> cross-tenant forecast must return 404
    reg_b = client.post("/api/v1/auth/register", json={
        "email": email_b,
        "password": pw,
        "store_name": "Pytest Shop B",
    })
    assert reg_b.status_code == 200
    tok_b = reg_b.json()["token"]
    fc_cross = client.post("/api/v1/user/forecast", headers={"Authorization": f"Bearer {tok_b}"}, json={
        "product_id": pid,
        "horizon_days": 14,
    })
    assert fc_cross.status_code == 404

    # Cleanup test users
    import sqlite3
    conn = sqlite3.connect("data/supply_chain.db")
    cur = conn.cursor()
    for em in (email_a, email_b):
        cur.execute("DELETE FROM app_sales WHERE user_email = ?", (em,))
        cur.execute("DELETE FROM app_products WHERE user_email = ?", (em,))
        cur.execute("DELETE FROM app_sessions WHERE user_email = ?", (em,))
        cur.execute("DELETE FROM app_users WHERE email = ?", (em,))
    conn.commit()
    conn.close()
