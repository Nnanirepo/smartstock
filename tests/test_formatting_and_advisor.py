"""Unit and integration tests for Professional Data Formatting & AI Store Advisor.

Validates:
1. Centralized Indian currency (Lakhs/Crores) and quantity formatting.
2. Accurate inventory health triage (stockouts vs covered in-transit vs approaching ROP).
3. Grounded retail calendar & seasonal demand windows.
4. Compact 4-part Store Advisor briefing structure.
5. Absence of artificial AI presentation (no emojis, no repetitive 'Namaste Sharma-ji', no jargon).
"""

from datetime import date
import sqlite3
import pytest
from starlette.testclient import TestClient

from app.main import app
from app.services.assistant_intelligence import (
    build_grounded_store_context,
    classify_user_intent,
    format_inr,
    format_qty,
    generate_local_heuristic_response,
    generate_store_summary_digest,
    get_upcoming_retail_calendar,
)


def test_indian_currency_formatting():
    """Verify Indian numbering format without spurious .00 on whole amounts."""
    assert format_inr(114) == "₹114"
    assert format_inr(1200) == "₹1,200"
    assert format_inr(125000) == "₹1,25,000"
    assert format_inr(12345678) == "₹1,23,45,678"
    assert format_inr(0) == "₹0"
    assert format_inr(None) == "₹0"
    assert format_inr(-500) == "-₹500"
    assert format_inr(-125000) == "-₹1,25,000"


def test_indian_currency_fractional_paise():
    """Verify that decimal paise are preserved only when non-zero."""
    assert format_inr(114.50) == "₹114.50"
    assert format_inr(114.25) == "₹114.25"
    assert format_inr(1200.75) == "₹1,200.75"
    assert format_inr(1200.00) == "₹1,200"


def test_quantity_formatting():
    """Verify clean quantity formatting for integers and decimals."""
    assert format_qty(55) == "55 units"
    assert format_qty(1) == "1 unit"
    assert format_qty(0) == "0 units"
    assert format_qty(3.5, "units/day") == "3.5 units/day"
    assert format_qty(1.0, "units/day") == "1 unit/day"


def test_upcoming_retail_calendar():
    """Verify detection of genuine upcoming Indian retail windows."""
    ref_late_nov = date(2026, 11, 29)
    events = get_upcoming_retail_calendar(ref_late_nov)
    event_names = [e["name"] for e in events]
    assert "Winter Wedding & Festive Season" in event_names
    assert "Christmas & Year-End Holidays" in event_names

    wedding_ev = next(e for e in events if "Wedding" in e["name"])
    assert wedding_ev["is_ongoing"] is True
    assert "oil" in wedding_ev["keywords"]
    assert "atta" in wedding_ev["keywords"]


def test_inventory_health_triage_distinction():
    """Verify that items covered by in-transit orders are distinguished from uncovered deficits."""
    products = [
        {
            "id": "p1",
            "name": "Floor Cleaner 1L",
            "sku": "SKU-FC1",
            "stock_on_hand": 5,
            "reorder_point": 12,
            "safety_stock": 6,
            "unit_price": 185,
            "unit_cost": 132,
            "supplier": "Metro Wholesale",
            "lead_time_days": 3,
        },
        {
            "id": "p2",
            "name": "Stapler Medium",
            "sku": "SKU-ST2",
            "stock_on_hand": 4,
            "reorder_point": 10,
            "safety_stock": 4,
            "unit_price": 80,
            "unit_cost": 50,
            "supplier": "Metro Wholesale",
            "lead_time_days": 3,
        },
        {
            "id": "p3",
            "name": "Basmati Rice 5kg",
            "sku": "SKU-BR3",
            "stock_on_hand": 40,
            "reorder_point": 15,
            "safety_stock": 8,
            "unit_price": 520,
            "unit_cost": 440,
            "supplier": "Metro Wholesale",
            "lead_time_days": 3,
        },
    ]

    # Floor Cleaner has 16 units in-transit on open PO
    orders = [
        {
            "id": "po1",
            "po_number": "PO-101",
            "supplier": "Metro Wholesale",
            "status": "ordered",
            "items_json": '[{"name": "Floor Cleaner 1L", "units": 16}]',
        }
    ]

    ctx = build_grounded_store_context(products, [], orders, [], "Test Kirana", "test@store.in")

    # Floor Cleaner: stock 5 <= ROP 12, but incoming 16 > 0 -> covered
    assert len(ctx["covered_by_incoming"]) == 1
    assert ctx["covered_by_incoming"][0]["name"] == "Floor Cleaner 1L"

    # Stapler: stock 4 <= ROP 10, incoming 0 -> uncovered immediate order
    assert len(ctx["immediate_replenishment"]) == 1
    assert ctx["immediate_replenishment"][0]["name"] == "Stapler Medium"

    # Basmati Rice: stock 40 > ROP 15 * 1.3 -> healthy
    assert len(ctx["healthy_stock"]) == 1
    assert ctx["healthy_stock"][0]["name"] == "Basmati Rice 5kg"


def test_store_summary_digest_structure():
    """Verify that Store Advisor digest outputs the compact 4-part structure without fluff."""
    products = [
        {
            "id": "p1",
            "name": "Floor Cleaner 1L",
            "sku": "SKU-FC1",
            "stock_on_hand": 5,
            "reorder_point": 12,
            "safety_stock": 6,
            "unit_price": 185,
            "unit_cost": 132,
            "supplier": "Metro Wholesale",
            "lead_time_days": 3,
        },
        {
            "id": "p2",
            "name": "Sunflower Oil 1L",
            "sku": "SKU-SO2",
            "stock_on_hand": 24,
            "reorder_point": 12,
            "safety_stock": 6,
            "unit_price": 145,
            "unit_cost": 118,
            "supplier": "Metro Wholesale",
            "lead_time_days": 3,
        },
    ]

    orders = [
        {
            "id": "po1",
            "po_number": "PO-101",
            "supplier": "Metro Wholesale",
            "status": "ordered",
            "items_json": '[{"name": "Floor Cleaner 1L", "units": 16}]',
        }
    ]

    ctx = build_grounded_store_context(products, [], orders, [], "Sharma Kirana", "owner@sharmakirana.in")
    digest = generate_store_summary_digest(ctx)

    # 1. Meaningful title
    assert "Stock Readiness & Reorder Briefing" in digest or "Inventory Replenishment Notice" in digest

    # 2. Honest health triage: recognizes covered in-transit delivery
    assert "covered by confirmed in-transit deliveries" in digest
    assert "minimum stock level at which you should reorder" in digest or "reorder threshold" in digest

    # 3. Priority items with real data
    assert "Floor Cleaner 1L" in digest
    assert "16 incoming" in digest or "16 units incoming" in digest

    # 4. Actionable next step
    assert "Recommended Next Step:" in digest

    # 5. Zero emojis and no repetitive AI greetings
    assert "Namaste" not in digest
    assert "🚀" not in digest
    assert "✨" not in digest
    assert "🌟" not in digest


def test_sales_ledger_grounding_and_revenue_note():
    """Verify that revenue displays the total transaction ledger and reporting dates."""
    products = [{"id": "p1", "name": "Item A", "stock_on_hand": 10, "reorder_point": 5}]
    sales = [
        {"product_name": "Item A", "units": 2, "sale_amount": 200, "timestamp": "2026-11-20T10:00:00"},
        {"product_name": "Item B", "units": 5, "sale_amount": 500, "timestamp": "2026-11-28T15:00:00"},
    ]

    ctx = build_grounded_store_context(products, sales, [], [], "My Store", "user@store.in")
    res = generate_local_heuristic_response("What are my top selling products?", ctx)

    assert "Top-selling products" in res["analysis"]
    assert "₹500" in res["analysis"]
    assert "2026-11-20 and 2026-11-28" in res["analysis"]
    assert "₹700" in res["analysis"]
