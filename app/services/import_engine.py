from __future__ import annotations

"""Intelligent Business Data Import, Reconciliation, Anomaly Scan & Export Engine."""

import hashlib
import json
import logging
import re
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any

import numpy as np

logger = logging.getLogger(__name__)

# Canonical SmartStock fields per entity
CANONICAL_FIELDS: dict[str, list[str]] = {
    "products": [
        "sku", "product_name", "barcode", "brand", "category", "unit_of_measurement",
        "selling_price", "purchase_cost", "tax_pct", "current_stock", "reorder_point",
        "safety_stock", "lead_time_days", "supplier", "status",
    ],
    "sales": [
        "invoice_number", "sale_date", "sku", "product_name", "qty_sold",
        "selling_price", "purchase_cost", "discount", "tax", "line_total",
        "sales_channel", "payment_method", "return_status",
    ],
    "purchases": [
        "po_number", "purchase_date", "supplier", "sku", "product_name",
        "qty_purchased", "purchase_cost", "total_cost", "received_qty", "payment_status",
    ],
    "suppliers": [
        "supplier_name", "category", "phone", "email", "hub", "lead_time_days",
    ],
    "customers": [
        "customer_name", "phone", "email", "address", "total_spend",
    ],
    "movements": [
        "movement_date", "sku", "product_name", "movement_type", "qty_delta",
        "unit_cost", "reference_id", "notes",
    ],
}

# Token-priority mapping rules (prevents substring collisions like "sale_date" -> "selling_price")
EXACT_SYNONYMS: dict[str, str] = {
    "sku": "sku",
    "product_id": "sku",
    "item_code": "sku",
    "product_code": "sku",
    "sku_code": "sku",
    "sku_id": "sku",
    "code": "sku",
    "barcode": "barcode",
    "ean": "barcode",
    "upc": "barcode",
    "product_name": "product_name",
    "item_name": "product_name",
    "item": "product_name",
    "name": "product_name",
    "product": "product_name",
    "description": "product_name",
    "title": "product_name",
    "brand": "brand",
    "category": "category",
    "category_name": "category",
    "dept": "category",
    "department": "category",
    "uom": "unit_of_measurement",
    "unit": "unit_of_measurement",
    "unit_of_measurement": "unit_of_measurement",
    "unit_selling_price_inr": "selling_price",
    "unit_selling_price": "selling_price",
    "selling_price_inr": "selling_price",
    "cost_price_inr": "purchase_cost",
    "cost_price": "purchase_cost",
    "purchase_price": "purchase_cost",
    "purchase_rate": "purchase_cost",
    "current_stock_qty": "current_stock",
    "reorder_level_qty": "reorder_point",
    "line_total_inr": "line_total",
    "total_inr": "line_total",
    "sale_id": "invoice_number",
    "sale_no": "invoice_number",
    "bill_id": "invoice_number",
    "selling_price": "selling_price",
    "sale_price": "selling_price",
    "retail_price": "selling_price",
    "unit_price": "selling_price",
    "price": "selling_price",
    "mrp": "selling_price",
    "rate": "selling_price",
    "purchase_cost": "purchase_cost",
    "unit_cost": "purchase_cost",
    "cost": "purchase_cost",
    "buy_price": "purchase_cost",
    "tax_pct": "tax_pct",
    "gst_pct": "tax_pct",
    "gst": "tax_pct",
    "tax": "tax",
    "discount": "discount",
    "current_stock": "current_stock",
    "stock_on_hand": "current_stock",
    "available_qty": "current_stock",
    "available_stock": "current_stock",
    "inventory": "current_stock",
    "stock": "current_stock",
    "opening_stock": "current_stock",
    "closing_stock": "current_stock",
    "on_hand": "current_stock",
    "reorder_point": "reorder_point",
    "rop": "reorder_point",
    "min_stock": "reorder_point",
    "minimum_stock": "reorder_point",
    "alert_level": "reorder_point",
    "reorder_level": "reorder_point",
    "safety_stock": "safety_stock",
    "lead_time": "lead_time_days",
    "lead_time_days": "lead_time_days",
    "supplier": "supplier",
    "supplier_name": "supplier",
    "vendor": "supplier",
    "vendor_name": "supplier",
    "distributor": "supplier",
    "sale_date": "sale_date",
    "transaction_date": "sale_date",
    "bill_date": "sale_date",
    "order_date": "sale_date",
    "date": "sale_date",
    "timestamp": "sale_date",
    "invoice_number": "invoice_number",
    "invoice_no": "invoice_number",
    "invoice_id": "invoice_number",
    "bill_no": "invoice_number",
    "receipt_no": "invoice_number",
    "qty_sold": "qty_sold",
    "quantity_sold": "qty_sold",
    "units_sold": "qty_sold",
    "sales_quantity": "qty_sold",
    "sale_quantity": "qty_sold",
    "sold_qty": "qty_sold",
    "units": "qty_sold",
    "qty": "qty_sold",
    "quantity": "qty_sold",
    "line_total": "line_total",
    "total_amount": "line_total",
    "sale_amount": "line_total",
    "bill_amount": "line_total",
    "net_amount": "line_total",
    "amount": "line_total",
    "total": "line_total",
    "revenue": "line_total",
    "payment_method": "payment_method",
    "payment_mode": "payment_method",
    "tender": "payment_method",
    "sales_channel": "sales_channel",
    "channel": "sales_channel",
    "return_status": "return_status",
    "po_number": "po_number",
    "po_id": "po_number",
    "purchase_date": "purchase_date",
    "qty_purchased": "qty_purchased",
    "purchased_qty": "qty_purchased",
    "received_qty": "received_qty",
    "total_cost": "total_cost",
    "payment_status": "payment_status",
    "customer_name": "customer_name",
    "customer": "customer_name",
    "phone": "phone",
    "mobile": "phone",
    "email": "email",
    "address": "address",
    "hub": "hub",
    "total_spend": "total_spend",
    "movement_type": "movement_type",
    "movement_date": "movement_date",
    "qty_delta": "qty_delta",
    "reference_id": "reference_id",
    "notes": "notes",
    "status": "status",
}


def normalize_header(col: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "_", (col or "").strip().lower()).strip("_")
    return clean


def parse_number(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        if np.isnan(val) or np.isinf(val):
            return None
        return float(val)
    s = str(val).strip()
    if not s or s.lower() in {"nan", "null", "none", "n/a", "-", "--"}:
        return None
    # Strip currency symbols, commas, spaces
    s = re.sub(r"[₹$€£,\s]", "", s)
    # Reject strings that look like ISO dates (e.g. 2026-01-15)
    if re.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}", s):
        return None
    try:
        return float(Decimal(s))
    except (InvalidOperation, ValueError):
        return None


def parse_date_iso(val: Any) -> str | None:
    if val is None:
        return None
    if isinstance(val, (int, float)) and 20000 <= float(val) <= 70000:
        # Excel serial date (days since 1899-12-30)
        base = datetime(1899, 12, 30, tzinfo=timezone.utc)
        dt = base + timedelta(days=float(val))
        return dt.replace(tzinfo=None).isoformat()
    s = str(val).strip()
    if not s:
        return None
    # Try ISO first
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is not None:
            dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
        return dt.isoformat()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y"):
        try:
            dt = datetime.strptime(s[:19], fmt)
            return dt.isoformat()
        except ValueError:
            continue
    return None


def detect_entity_type(mapped_fields: set[str], file_name: str = "") -> str:
    fn = (file_name or "").lower()
    if "movement" in fn or "adjustment" in fn or "movement_type" in mapped_fields:
        return "movements"
    if "po_number" in mapped_fields or "qty_purchased" in mapped_fields or "purchase" in fn:
        return "purchases"
    if "sale_date" in mapped_fields or "qty_sold" in mapped_fields or "invoice_number" in mapped_fields or "line_total" in mapped_fields or "sales" in fn or "transaction" in fn:
        return "sales"
    if "customer_name" in mapped_fields and "sku" not in mapped_fields:
        return "customers"
    if "supplier_name" in mapped_fields and "sku" not in mapped_fields and "selling_price" not in mapped_fields:
        return "suppliers"
    if "current_stock" in mapped_fields and "selling_price" not in mapped_fields and "product_name" not in mapped_fields:
        return "inventory_snapshot"
    if "supplier" in fn and "sku" not in mapped_fields:
        return "suppliers"
    if "customer" in fn and "sku" not in mapped_fields:
        return "customers"
    return "products"


def analyze_file_structure(
    headers: list[str],
    sample_rows: list[dict[str, Any]] | list[list[Any]],
    file_name: str = "",
) -> dict[str, Any]:
    """Analyze columns deterministically and return mapping suggestions + confidence."""
    suggestions: list[dict[str, Any]] = []
    used_fields: set[str] = set()

    for idx, raw_col in enumerate(headers):
        norm = normalize_header(raw_col)
        tokens = set(norm.split("_")) if norm else set()
        suggested = ""
        confidence = 0.0

        # 1. Exact synonym match
        if norm in EXACT_SYNONYMS:
            suggested = EXACT_SYNONYMS[norm]
            confidence = 0.96
        # 2. Token-aware rules (date always wins over price/sale)
        elif "date" in tokens or "time" in tokens or "timestamp" in tokens:
            if "purchase" in tokens or "po" in tokens:
                suggested = "purchase_date"
            elif "movement" in tokens:
                suggested = "movement_date"
            else:
                suggested = "sale_date"
            confidence = 0.90
        elif "sku" in tokens or "barcode" in tokens or ("item" in tokens and "code" in tokens):
            suggested = "barcode" if "barcode" in tokens else "sku"
            confidence = 0.92
        elif "invoice" in tokens or ("bill" in tokens and "no" in tokens):
            suggested = "invoice_number"
            confidence = 0.90
        elif "po" in tokens and ("no" in tokens or "number" in tokens or "id" in tokens):
            suggested = "po_number"
            confidence = 0.90
        elif "price" in tokens or "mrp" in tokens:
            suggested = "purchase_cost" if ("purchase" in tokens or "cost" in tokens or "buy" in tokens) else "selling_price"
            confidence = 0.88
        elif "cost" in tokens:
            suggested = "total_cost" if "total" in tokens else "purchase_cost"
            confidence = 0.88
        elif "stock" in tokens or "hand" in tokens or "inventory" in tokens:
            suggested = "current_stock"
            confidence = 0.88
        elif "reorder" in tokens or "rop" in tokens:
            suggested = "reorder_point"
            confidence = 0.90
        elif "qty" in tokens or "quantity" in tokens or "units" in tokens:
            if "purchase" in tokens or "order" in tokens:
                suggested = "qty_purchased"
            elif "receive" in tokens or "received" in tokens:
                suggested = "received_qty"
            elif "sold" in tokens or "sale" in tokens or "sales" in tokens:
                suggested = "qty_sold"
            else:
                suggested = "qty_sold"
            confidence = 0.82
        elif "name" in tokens or "product" in tokens or "item" in tokens or "title" in tokens:
            if "supplier" in tokens or "vendor" in tokens:
                suggested = "supplier"
            elif "customer" in tokens or "buyer" in tokens:
                suggested = "customer_name"
            elif "category" in tokens:
                suggested = "category"
            else:
                suggested = "product_name"
            confidence = 0.84
        elif "category" in tokens or "cat" in tokens:
            suggested = "category"
            confidence = 0.85
        elif "supplier" in tokens or "vendor" in tokens:
            suggested = "supplier"
            confidence = 0.88
        elif "total" in tokens or "amount" in tokens or "revenue" in tokens:
            suggested = "line_total"
            confidence = 0.80

        if suggested and suggested in used_fields:
            # Avoid silently double-mapping two columns to the same target
            suggested = ""
            confidence = 0.0
        elif suggested:
            used_fields.add(suggested)

        samples: list[str] = []
        for row in sample_rows[:3]:
            if isinstance(row, dict):
                v = row.get(raw_col, "")
            elif isinstance(row, list) and idx < len(row):
                v = row[idx]
            else:
                v = ""
            if v is not None and str(v).strip() != "":
                samples.append(str(v).strip()[:40])

        suggestions.append({
            "original_column": raw_col,
            "suggested_field": suggested,
            "confidence": round(confidence, 2),
            "sample_values": samples,
            "status": "mapped" if suggested else "unmapped",
        })

    entity_type = detect_entity_type(used_fields, file_name)
    # Disambiguate qty_sold vs current_stock when file is a product catalog
    if entity_type == "products" and "qty_sold" in used_fields and "current_stock" not in used_fields and "sale_date" not in used_fields:
        for s in suggestions:
            if s["suggested_field"] == "qty_sold":
                s["suggested_field"] = "current_stock"
                s["confidence"] = 0.80
                used_fields.discard("qty_sold")
                used_fields.add("current_stock")

    return {
        "file_name": file_name,
        "detected_entity_type": entity_type,
        "columns": suggestions,
        "row_count_sample": len(sample_rows),
    }


def _classify_stock_status(stock: int, rop: int) -> str:
    if stock <= 0:
        return "out_of_stock"
    if stock <= rop:
        return "low_stock"
    return "active"


def _make_sale_idempotency_key(
    user_email: str,
    sku: str,
    ts_iso: str,
    units: int,
    amount: float,
    invoice_no: str,
) -> str:
    raw = f"{user_email}|{sku.upper()}|{ts_iso[:19]}|{units}|{amount:.2f}|{invoice_no}"
    return "imp_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def validate_and_reconcile_datasets(
    datasets: list[dict[str, Any]],
    mode: str,
    user_email: str,
    db: sqlite3.Connection,
) -> dict[str, Any]:
    """Validate rows across uploaded files/sheets and reconcile SKUs, sales, purchases & stock."""
    cursor = db.cursor()
    cursor.execute("SELECT id, sku, name, barcode, unit_price, unit_cost, stock_on_hand, reorder_point FROM app_products WHERE user_email = ?", (user_email,))
    existing_prods = [dict(r) for r in cursor.fetchall()]
    sku_index: dict[str, dict[str, Any]] = {}
    barcode_index: dict[str, dict[str, Any]] = {}
    name_index: dict[str, dict[str, Any]] = {}
    for p in existing_prods:
        if p.get("sku"):
            sku_index[str(p["sku"]).strip().upper()] = p
        if p.get("barcode"):
            barcode_index[str(p["barcode"]).strip().upper()] = p
        if p.get("name"):
            name_index[str(p["name"]).strip().lower()] = p

    cursor.execute("SELECT idempotency_key FROM app_sales WHERE user_email = ? AND idempotency_key IS NOT NULL", (user_email,))
    existing_sale_keys = {r["idempotency_key"] for r in cursor.fetchall()}

    valid_records: list[dict[str, Any]] = []
    review_records: list[dict[str, Any]] = []
    invalid_records: list[dict[str, Any]] = []
    duplicate_records: list[dict[str, Any]] = []

    seen_skus_in_upload: set[str] = set()
    seen_sale_keys_in_upload: set[str] = set()

    uploaded_skus: set[str] = set()
    unmatched_sales_skus: set[str] = set()
    conflicting_stock_snapshots: list[dict[str, Any]] = []
    sale_dates: list[str] = []
    total_hist_revenue = Decimal("0.00")
    total_hist_units = 0

    for ds in datasets:
        entity = ds.get("entity_type", "products")
        mappings: dict[str, str] = ds.get("mappings") or {}
        rows: list[dict[str, Any]] = ds.get("rows") or []
        file_name = ds.get("file_name") or "upload"

        # Invert mappings: canonical_field -> original_column
        field_to_col = {v: k for k, v in mappings.items() if v}

        for idx, raw_row in enumerate(rows):
            row_num = idx + 2
            mapped: dict[str, Any] = {}
            for canon, orig in field_to_col.items():
                mapped[canon] = raw_row.get(orig)

            if entity in ("products", "inventory_snapshot"):
                name = str(mapped.get("product_name") or "").strip()
                sku = str(mapped.get("sku") or "").strip().upper()
                barcode = str(mapped.get("barcode") or "").strip().upper()
                if not sku and name:
                    sku = "SKU-" + hashlib.md5(name.lower().encode("utf-8")).hexdigest()[:8].upper()
                if not name and entity == "products":
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "reason": "Missing product name", "raw": raw_row})
                    continue
                if not sku:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "reason": "Missing SKU and product name", "raw": raw_row})
                    continue

                price = parse_number(mapped.get("selling_price"))
                cost = parse_number(mapped.get("purchase_cost"))
                stock = parse_number(mapped.get("current_stock"))
                rop = parse_number(mapped.get("reorder_point"))
                ss = parse_number(mapped.get("safety_stock"))
                lead = parse_number(mapped.get("lead_time_days"))
                tax_pct = parse_number(mapped.get("tax_pct"))

                issues: list[str] = []
                if stock is not None and stock < 0:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "sku": sku, "reason": f"Negative stock quantity ({stock})", "raw": raw_row})
                    continue
                if price is not None and price < 0:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "sku": sku, "reason": f"Negative selling price ({price})", "raw": raw_row})
                    continue
                if cost is not None and cost < 0:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "sku": sku, "reason": f"Negative purchase cost ({cost})", "raw": raw_row})
                    continue

                if sku in seen_skus_in_upload:
                    duplicate_records.append({"file": file_name, "row": row_num, "entity": entity, "sku": sku, "reason": "Duplicate SKU in uploaded catalog"})
                    continue
                seen_skus_in_upload.add(sku)
                uploaded_skus.add(sku)

                if entity == "products":
                    if price is None:
                        issues.append("Missing selling price")
                    if cost is None:
                        issues.append("Missing purchase cost")
                    if stock is None:
                        issues.append("Missing current stock")

                if sku in sku_index and entity == "inventory_snapshot" and stock is not None:
                    old_st = int(sku_index[sku]["stock_on_hand"] or 0)
                    if old_st != int(stock):
                        conflicting_stock_snapshots.append({
                            "sku": sku,
                            "name": sku_index[sku]["name"],
                            "existing_stock": old_st,
                            "uploaded_stock": int(stock),
                        })

                clean_stock = int(round(stock)) if stock is not None else (int(sku_index[sku]["stock_on_hand"]) if sku in sku_index else 0)
                clean_rop = int(round(rop)) if (rop is not None and rop >= 0) else (int(sku_index[sku]["reorder_point"]) if sku in sku_index else 5)
                clean_ss = int(round(ss)) if (ss is not None and ss >= 0) else max(1, clean_rop // 2)
                clean_price = round(price, 2) if price is not None else (float(sku_index[sku]["unit_price"]) if sku in sku_index else 0.0)
                clean_cost = round(cost, 2) if cost is not None else (float(sku_index[sku]["unit_cost"]) if sku in sku_index else None)

                rec = {
                    "entity": entity,
                    "sku": sku,
                    "barcode": barcode,
                    "name": name or (sku_index[sku]["name"] if sku in sku_index else sku),
                    "brand": str(mapped.get("brand") or "").strip(),
                    "category_name": str(mapped.get("category") or "Groceries & Household").strip() or "Groceries & Household",
                    "unit_of_measurement": str(mapped.get("unit_of_measurement") or "unit").strip() or "unit",
                    "unit_price": clean_price,
                    "unit_cost": clean_cost,
                    "tax_pct": round(tax_pct, 2) if tax_pct is not None else 0.0,
                    "stock_on_hand": clean_stock,
                    "reorder_point": clean_rop,
                    "safety_stock": clean_ss,
                    "lead_time_days": int(round(lead)) if (lead is not None and lead > 0) else 3,
                    "supplier": str(mapped.get("supplier") or "General Wholesale").strip() or "General Wholesale",
                    "status": _classify_stock_status(clean_stock, clean_rop),
                }
                sku_index[sku] = {
                    "id": sku_index[sku]["id"] if sku in sku_index else None,
                    "sku": sku,
                    "name": rec["name"],
                    "unit_price": clean_price,
                    "unit_cost": clean_cost,
                    "stock_on_hand": clean_stock,
                    "reorder_point": clean_rop,
                }
                if issues:
                    rec["warnings"] = issues
                    review_records.append(rec)
                else:
                    valid_records.append(rec)

            elif entity == "sales":
                sku = str(mapped.get("sku") or "").strip().upper()
                pname = str(mapped.get("product_name") or "").strip()
                qty = parse_number(mapped.get("qty_sold"))
                sale_iso = parse_date_iso(mapped.get("sale_date"))
                unit_price = parse_number(mapped.get("selling_price"))
                unit_cost = parse_number(mapped.get("purchase_cost"))
                line_total = parse_number(mapped.get("line_total"))
                discount = parse_number(mapped.get("discount")) or 0.0
                tax = parse_number(mapped.get("tax")) or 0.0
                invoice_no = str(mapped.get("invoice_number") or "").strip()

                if not sale_iso:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "sku": sku, "reason": "Missing or invalid sale_date", "raw": raw_row})
                    continue
                if qty is None or qty <= 0:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "sku": sku, "reason": f"Invalid qty_sold ({mapped.get('qty_sold')})", "raw": raw_row})
                    continue
                if not sku and not pname:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "reason": "Missing SKU and product name", "raw": raw_row})
                    continue

                matched_prod = sku_index.get(sku) if sku else None
                match_method = "sku"
                if not matched_prod and pname:
                    matched_prod = name_index.get(pname.lower())
                    match_method = "name" if matched_prod else "unmatched"
                if not matched_prod:
                    auto_sku = sku or ("SKU-" + hashlib.md5(pname.lower().encode("utf-8")).hexdigest()[:8].upper())
                    auto_price = unit_price if (unit_price is not None and unit_price > 0) else 50.0
                    auto_cost = unit_cost if (unit_cost is not None and unit_cost > 0) else round(auto_price * 0.8, 2)
                    auto_stock = int(round(parse_number(mapped.get("current_stock")) or 50))
                    auto_rop = int(round(parse_number(mapped.get("reorder_point")) or 10))

                    auto_prod_rec = {
                        "entity": "products",
                        "sku": auto_sku,
                        "name": pname or auto_sku,
                        "barcode": str(mapped.get("barcode") or "").strip().upper(),
                        "brand": str(mapped.get("brand") or "").strip(),
                        "category_name": str(mapped.get("category") or "Groceries & Household").strip() or "Groceries & Household",
                        "unit_of_measurement": str(mapped.get("unit_of_measurement") or "unit").strip() or "unit",
                        "unit_price": auto_price,
                        "unit_cost": auto_cost,
                        "tax_pct": 0.0,
                        "stock_on_hand": auto_stock,
                        "reorder_point": auto_rop,
                        "safety_stock": 5,
                        "lead_time_days": 3,
                        "supplier": str(mapped.get("supplier") or "General Wholesale").strip() or "General Wholesale",
                        "status": "active",
                        "auto_extracted": True,
                    }
                    valid_records.append(auto_prod_rec)
                    sku_index[auto_sku] = {
                        "id": None,
                        "sku": auto_sku,
                        "name": auto_prod_rec["name"],
                        "unit_price": auto_price,
                        "unit_cost": auto_cost,
                        "stock_on_hand": auto_stock,
                        "reorder_point": auto_rop,
                    }
                    if pname:
                        name_index[pname.lower()] = sku_index[auto_sku]
                    matched_prod = sku_index[auto_sku]
                    match_method = "auto_linked"
                    uploaded_skus.add(auto_sku)

                qty_int = int(round(qty))
                if line_total is not None and line_total >= 0:
                    final_total = round(line_total, 2)
                elif unit_price is not None and unit_price >= 0:
                    final_total = round(max(0.0, unit_price * qty_int - discount + tax), 2)
                elif matched_prod and matched_prod.get("unit_price"):
                    final_total = round(float(matched_prod["unit_price"]) * qty_int, 2)
                else:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "sku": sku, "reason": "Missing selling_price and line_total", "raw": raw_row})
                    continue

                final_cost = round(unit_cost, 2) if (unit_cost is not None and unit_cost >= 0) else (float(matched_prod["unit_cost"]) if matched_prod and matched_prod.get("unit_cost") is not None else None)
                effective_sku = sku or (matched_prod.get("sku") if matched_prod else "") or auto_sku or pname
                idem_key = _make_sale_idempotency_key(user_email, effective_sku, sale_iso, qty_int, final_total, invoice_no)

                if idem_key in existing_sale_keys or idem_key in seen_sale_keys_in_upload:
                    duplicate_records.append({"file": file_name, "row": row_num, "entity": entity, "sku": sku, "invoice": invoice_no, "reason": "Duplicate transaction (already imported or repeated in file)"})
                    continue
                seen_sale_keys_in_upload.add(idem_key)

                sale_dates.append(sale_iso[:10])
                total_hist_revenue += Decimal(str(final_total))
                total_hist_units += qty_int

                rec = {
                    "entity": "sales",
                    "sku": sku,
                    "product_name": pname or (matched_prod["name"] if matched_prod else sku),
                    "units": qty_int,
                    "sale_amount": final_total,
                    "unit_cost": final_cost,
                    "discount": round(discount, 2),
                    "tax": round(tax, 2),
                    "invoice_number": invoice_no,
                    "payment_method": str(mapped.get("payment_method") or "Cash").strip() or "Cash",
                    "sales_channel": str(mapped.get("sales_channel") or "POS").strip() or "POS",
                    "return_status": str(mapped.get("return_status") or "completed").strip() or "completed",
                    "timestamp": sale_iso,
                    "idempotency_key": idem_key,
                    "match_method": match_method,
                }
                if match_method == "unmatched":
                    rec["warnings"] = [f"No matching product in catalog for '{sku or pname}'; will auto-create catalog SKU if committed"]
                    review_records.append(rec)
                else:
                    valid_records.append(rec)

            elif entity == "purchases":
                supplier = str(mapped.get("supplier") or "General Wholesale").strip()
                po_num = str(mapped.get("po_number") or f"PO-IMP-{row_num}").strip()
                p_date = parse_date_iso(mapped.get("purchase_date")) or datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
                sku = str(mapped.get("sku") or "").strip().upper()
                pname = str(mapped.get("product_name") or "").strip()
                qty_p = parse_number(mapped.get("qty_purchased"))
                cost_p = parse_number(mapped.get("purchase_cost"))
                tot_p = parse_number(mapped.get("total_cost"))
                if not sku and not pname:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "reason": "Missing SKU/product name on purchase row"})
                    continue
                if qty_p is None or qty_p <= 0:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "reason": "Invalid qty_purchased"})
                    continue
                amt = round(tot_p, 2) if tot_p is not None else round((cost_p or 0.0) * qty_p, 2)
                valid_records.append({
                    "entity": "purchases",
                    "po_number": po_num,
                    "supplier": supplier,
                    "sku": sku,
                    "product_name": pname or sku,
                    "units": int(round(qty_p)),
                    "unit_cost": round(cost_p, 2) if cost_p is not None else 0.0,
                    "total_amount": amt,
                    "timestamp": p_date,
                    "status": str(mapped.get("payment_status") or "completed").strip().lower(),
                })

            elif entity == "suppliers":
                sname = str(mapped.get("supplier") or mapped.get("supplier_name") or "").strip()
                if not sname:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "reason": "Missing supplier name"})
                    continue
                lead = parse_number(mapped.get("lead_time_days"))
                valid_records.append({
                    "entity": "suppliers",
                    "name": sname,
                    "category": str(mapped.get("category") or "General Wholesale").strip(),
                    "phone": str(mapped.get("phone") or "+91 98000 00000").strip(),
                    "email": str(mapped.get("email") or "orders@distributor.in").strip(),
                    "hub": str(mapped.get("hub") or "Regional Hub").strip(),
                    "lead_time_days": int(round(lead)) if (lead and lead > 0) else 3,
                })

            elif entity == "customers":
                cname = str(mapped.get("customer_name") or "").strip()
                if not cname:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "reason": "Missing customer name"})
                    continue
                spend = parse_number(mapped.get("total_spend")) or 0.0
                valid_records.append({
                    "entity": "customers",
                    "name": cname,
                    "phone": str(mapped.get("phone") or "").strip(),
                    "email": str(mapped.get("email") or "").strip(),
                    "address": str(mapped.get("address") or "").strip(),
                    "total_spend": round(max(0.0, spend), 2),
                })

            elif entity == "movements":
                sku = str(mapped.get("sku") or "").strip().upper()
                m_type = str(mapped.get("movement_type") or "adjustment").strip().lower()
                delta = parse_number(mapped.get("qty_delta"))
                m_date = parse_date_iso(mapped.get("movement_date")) or datetime.now(timezone.utc).replace(tzinfo=None).isoformat()
                if not sku or delta is None:
                    invalid_records.append({"file": file_name, "row": row_num, "entity": entity, "reason": "Missing SKU or qty_delta"})
                    continue
                valid_records.append({
                    "entity": "movements",
                    "sku": sku,
                    "movement_type": m_type,
                    "qty_delta": int(round(delta)),
                    "unit_cost": parse_number(mapped.get("unit_cost")),
                    "reference_id": str(mapped.get("reference_id") or "").strip(),
                    "notes": str(mapped.get("notes") or "").strip(),
                    "timestamp": m_date,
                })

    date_coverage = {
        "start_date": min(sale_dates) if sale_dates else None,
        "end_date": max(sale_dates) if sale_dates else None,
        "distinct_days": len(set(sale_dates)),
    }

    return {
        "mode": mode,
        "counts": {
            "valid": len(valid_records),
            "needs_review": len(review_records),
            "invalid": len(invalid_records),
            "duplicates": len(duplicate_records),
        },
        "reconciliation": {
            "matched_skus": len(uploaded_skus),
            "unmatched_sales_skus": sorted(list(unmatched_sales_skus))[:50],
            "conflicting_stock_snapshots": conflicting_stock_snapshots[:30],
            "date_coverage": date_coverage,
            "total_historical_revenue": float(total_hist_revenue.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)),
            "total_units_sold": total_hist_units,
        },
        "valid_records": valid_records,
        "review_records": review_records,
        "invalid_records": invalid_records[:200],
        "duplicate_records": duplicate_records[:200],
    }


def scan_user_anomalies(user_email: str, db: sqlite3.Connection) -> list[dict[str, Any]]:
    """Detect demand spikes/drops from genuine app_sales and persist into app_anomalies."""
    cursor = db.cursor()
    cursor.execute(
        "SELECT id, sku, name FROM app_products WHERE user_email = ?",
        (user_email,),
    )
    products = {str(r["id"]): dict(r) for r in cursor.fetchall()}
    sku_to_prod = {str(p["sku"]).upper(): p for p in products.values() if p.get("sku")}

    cursor.execute(
        "SELECT product_id, product_name, units, sale_amount, timestamp FROM app_sales WHERE user_email = ? ORDER BY timestamp ASC",
        (user_email,),
    )
    sales = [dict(r) for r in cursor.fetchall()]
    if not sales:
        return []

    # Group daily units by product key
    series_map: dict[str, dict[str, Any]] = {}
    for s in sales:
        pid = str(s.get("product_id") or "")
        pname = str(s.get("product_name") or "Item")
        key = pid or pname.lower()
        day = str(s.get("timestamp") or "")[:10]
        if len(day) != 10:
            continue
        if key not in series_map:
            prod_meta = products.get(pid) or sku_to_prod.get(pname.upper()) or {}
            series_map[key] = {
                "product_id": prod_meta.get("id") or pid,
                "sku": prod_meta.get("sku") or "",
                "product_name": prod_meta.get("name") or pname,
                "daily": {},
            }
        series_map[key]["daily"][day] = series_map[key]["daily"].get(day, 0.0) + float(s.get("units") or 0)

    detected: list[dict[str, Any]] = []
    now_iso = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()

    for entry in series_map.values():
        daily = entry["daily"]
        if len(daily) < 5:
            continue
        dates = sorted(daily.keys())
        vals = np.array([daily[d] for d in dates], dtype=np.float64)
        mean_v = float(np.mean(vals))
        std_v = float(np.std(vals, ddof=1)) if len(vals) > 1 else 0.0
        q1, q3 = float(np.percentile(vals, 25)), float(np.percentile(vals, 75))
        iqr = q3 - q1
        upper_fence = q3 + 1.5 * iqr
        lower_fence = max(0.0, q1 - 1.5 * iqr)

        for d, val in zip(dates, vals):
            z = ((val - mean_v) / std_v) if std_v > 1e-6 else 0.0
            iqr_hit = 1 if (iqr > 0 and (val > upper_fence or val < lower_fence)) else 0
            if abs(z) >= 2.2 or iqr_hit:
                is_spike = val >= mean_v
                sev = "critical" if abs(z) >= 3.0 else ("high" if abs(z) >= 2.4 or iqr_hit else "medium")
                atype = "demand_spike" if is_spike else "demand_drop"
                expl = (
                    f"{entry['product_name']} recorded {int(round(val))} units on {d} vs avg {mean_v:.1f} units/day (Z={z:.2f})."
                )
                action = (
                    "Verify bulk order or festival surge and check safety stock cover."
                    if is_spike
                    else "Check for shelf stockout, pricing mismatch, or data entry error."
                )
                detected.append({
                    "id": str(uuid.uuid4()),
                    "user_email": user_email,
                    "product_id": entry["product_id"],
                    "sku": entry["sku"],
                    "product_name": entry["product_name"],
                    "date": d,
                    "metric_value": round(float(val), 2),
                    "expected_value": round(mean_v, 2),
                    "z_score": round(z, 3),
                    "iqr_flag": iqr_hit,
                    "severity": sev,
                    "anomaly_type": atype,
                    "explanation": expl,
                    "recommended_action": action,
                    "created_at": now_iso,
                })

    try:
        cursor.execute("BEGIN IMMEDIATE")
        cursor.execute("DELETE FROM app_anomalies WHERE user_email = ?", (user_email,))
        for a in detected:
            cursor.execute(
                """INSERT INTO app_anomalies
                   (id, user_email, product_id, sku, product_name, date, metric_value, expected_value, z_score, iqr_flag, severity, anomaly_type, explanation, recommended_action, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    a["id"], a["user_email"], a["product_id"], a["sku"], a["product_name"],
                    a["date"], a["metric_value"], a["expected_value"], a["z_score"],
                    a["iqr_flag"], a["severity"], a["anomaly_type"], a["explanation"],
                    a["recommended_action"], a["created_at"],
                ),
            )
        db.commit()
    except Exception:
        db.rollback()
        raise
    return detected


def commit_import_records(
    records: list[dict[str, Any]],
    mode: str,
    file_names: list[str],
    validation_counts: dict[str, int],
    user_email: str,
    db: sqlite3.Connection,
) -> dict[str, Any]:
    """Atomically commit validated products, sales, purchases, suppliers, customers & movements."""
    cursor = db.cursor()
    batch_id = "imp_" + str(uuid.uuid4())[:12]
    now_iso = datetime.now(timezone.utc).replace(tzinfo=None).isoformat()

    counts = {
        "products_imported": 0,
        "products_updated": 0,
        "sales_imported": 0,
        "purchases_imported": 0,
        "suppliers_imported": 0,
        "customers_imported": 0,
        "movements_logged": 0,
        "duplicates_skipped": int(validation_counts.get("duplicates", 0)),
        "needs_review": int(validation_counts.get("needs_review", 0)),
        "invalid": int(validation_counts.get("invalid", 0)),
    }

    rollback_snapshots: list[dict[str, Any]] = []

    try:
        cursor.execute("BEGIN IMMEDIATE")

        cursor.execute("SELECT id, sku, name, barcode, brand, category_name, unit_of_measurement, unit_price, unit_cost, tax_pct, stock_on_hand, reorder_point, safety_stock, lead_time_days, supplier, status FROM app_products WHERE user_email = ?", (user_email,))
        sku_map: dict[str, dict[str, Any]] = {}
        name_map: dict[str, dict[str, Any]] = {}
        for r in cursor.fetchall():
            d = dict(r)
            if d.get("sku"):
                sku_map[str(d["sku"]).upper()] = d
            if d.get("name"):
                name_map[str(d["name"]).lower()] = d

        # 1. Process products & inventory_snapshot first so sales/movements link to product_id
        for rec in records:
            if rec.get("entity") not in ("products", "inventory_snapshot"):
                continue
            sku = str(rec.get("sku") or "").strip().upper()
            pname = str(rec.get("name") or "").strip()
            if not sku or not pname:
                counts["invalid"] += 1
                continue
            unit_p = parse_number(rec.get("unit_price")) or 0.0
            unit_c = parse_number(rec.get("unit_cost"))
            stock_val = parse_number(rec.get("stock_on_hand"))
            rop_val = parse_number(rec.get("reorder_point"))
            if unit_p < 0 or (unit_c is not None and unit_c < 0) or (stock_val is not None and stock_val < 0) or (rop_val is not None and rop_val < 0):
                counts["invalid"] += 1
                continue

            existing = sku_map.get(sku) or name_map.get(pname.lower())
            if existing:
                if mode == "add_new":
                    counts["duplicates_skipped"] += 1
                    continue
                rollback_snapshots.append(dict(existing))
                pid = existing["id"]
                new_stock = int(round(stock_val)) if stock_val is not None else int(existing["stock_on_hand"] or 0)
                new_rop = int(round(rop_val)) if rop_val is not None else int(existing["reorder_point"] or 5)
                new_status = _classify_stock_status(new_stock, new_rop)
                cursor.execute(
                    """UPDATE app_products
                       SET name = ?, barcode = COALESCE(NULLIF(?, ''), barcode),
                           brand = COALESCE(NULLIF(?, ''), brand),
                           category_name = ?, unit_of_measurement = ?,
                           unit_price = ?, unit_cost = COALESCE(?, unit_cost),
                           tax_pct = ?, stock_on_hand = ?, reorder_point = ?,
                           safety_stock = ?, lead_time_days = ?, supplier = ?,
                           status = ?
                       WHERE id = ? AND user_email = ?""",
                    (
                        rec["name"], rec.get("barcode", ""), rec.get("brand", ""),
                        rec.get("category_name", "Groceries & Household"), rec.get("unit_of_measurement", "unit"),
                        float(rec.get("unit_price", 0.0)), rec.get("unit_cost"),
                        float(rec.get("tax_pct", 0.0)), new_stock, new_rop,
                        int(rec.get("safety_stock", 2)), int(rec.get("lead_time_days", 3)),
                        rec.get("supplier", "General Wholesale"), new_status,
                        pid, user_email,
                    ),
                )
                counts["products_updated"] += 1
                delta = new_stock - int(existing["stock_on_hand"] or 0)
                if delta != 0:
                    cursor.execute(
                        """INSERT INTO app_inventory_movements (id, user_email, product_id, sku, movement_type, qty_delta, balance_after, unit_cost, reference_id, notes, import_batch_id, timestamp)
                           VALUES (?, ?, ?, ?, 'snapshot_reconcile', ?, ?, ?, ?, 'Inventory snapshot update', ?, ?)""",
                        (str(uuid.uuid4()), user_email, pid, sku, delta, new_stock, rec.get("unit_cost"), batch_id, batch_id, now_iso),
                    )
                    counts["movements_logged"] += 1
            else:
                pid = str(uuid.uuid4())
                stock = int(rec.get("stock_on_hand", 0))
                rop = int(rec.get("reorder_point", 5))
                status_str = _classify_stock_status(stock, rop)
                cursor.execute(
                    """INSERT INTO app_products
                       (id, user_email, sku, name, description, unit_price, unit_cost, stock_on_hand, safety_stock, reorder_point, lead_time_days, supplier, category_name, barcode, brand, unit_of_measurement, tax_pct, import_batch_id, status, created_at)
                       VALUES (?, ?, ?, ?, '', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        pid, user_email, sku, rec["name"],
                        float(rec.get("unit_price", 0.0)), rec.get("unit_cost"),
                        stock, int(rec.get("safety_stock", 2)), rop,
                        int(rec.get("lead_time_days", 3)), rec.get("supplier", "General Wholesale"),
                        rec.get("category_name", "Groceries & Household"), rec.get("barcode", ""),
                        rec.get("brand", ""), rec.get("unit_of_measurement", "unit"),
                        float(rec.get("tax_pct", 0.0)), batch_id, status_str, now_iso,
                    ),
                )
                sku_map[sku] = {
                    "id": pid, "sku": sku, "name": rec["name"],
                    "stock_on_hand": stock, "reorder_point": rop,
                    "unit_price": rec.get("unit_price", 0.0), "unit_cost": rec.get("unit_cost"),
                }
                name_map[rec["name"].lower()] = sku_map[sku]
                counts["products_imported"] += 1
                if stock > 0:
                    cursor.execute(
                        """INSERT INTO app_inventory_movements (id, user_email, product_id, sku, movement_type, qty_delta, balance_after, unit_cost, reference_id, notes, import_batch_id, timestamp)
                           VALUES (?, ?, ?, ?, 'opening_stock', ?, ?, ?, ?, 'Initial migration opening stock', ?, ?)""",
                        (str(uuid.uuid4()), user_email, pid, sku, stock, stock, rec.get("unit_cost"), batch_id, batch_id, now_iso),
                    )
                    counts["movements_logged"] += 1

        # 2. Process historical sales (do NOT subtract from current_stock snapshot)
        for rec in records:
            if rec.get("entity") != "sales":
                continue
            sku = str(rec.get("sku") or "").strip().upper()
            pname = str(rec.get("product_name") or sku).strip()
            units_val = parse_number(rec.get("units"))
            sale_amt_val = parse_number(rec.get("sale_amount"))
            ts_iso = parse_date_iso(rec.get("timestamp"))
            if not sku or not ts_iso or units_val is None or units_val <= 0 or sale_amt_val is None or sale_amt_val < 0:
                counts["invalid"] += 1
                continue
            units_int = int(round(units_val))
            sale_amt_clean = round(float(sale_amt_val), 2)
            inv_no = str(rec.get("invoice_number") or "").strip()
            server_idem_key = _make_sale_idempotency_key(user_email, sku, ts_iso, units_int, sale_amt_clean, inv_no)

            prod = sku_map.get(sku) or name_map.get(pname.lower())
            if not prod:
                pid = str(uuid.uuid4())
                unit_p = round(sale_amt_clean / max(1, units_int), 2)
                cursor.execute(
                    """INSERT INTO app_products
                       (id, user_email, sku, name, description, unit_price, unit_cost, stock_on_hand, safety_stock, reorder_point, lead_time_days, supplier, category_name, import_batch_id, status, created_at)
                       VALUES (?, ?, ?, ?, 'Auto-created from historical sales import', ?, ?, 0, 2, 5, 3, 'General Wholesale', 'Groceries & Household', ?, 'out_of_stock', ?)""",
                    (pid, user_email, sku, pname, unit_p, rec.get("unit_cost"), batch_id, now_iso),
                )
                prod = {"id": pid, "sku": sku, "name": pname}
                sku_map[sku] = prod
                counts["products_imported"] += 1

            cursor.execute(
                """INSERT OR IGNORE INTO app_sales
                   (id, user_email, product_id, product_name, sale_amount, units, unit_cost, timestamp, idempotency_key, invoice_number, discount, tax, payment_method, sales_channel, return_status, import_batch_id)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    str(uuid.uuid4()), user_email, prod["id"], prod["name"],
                    sale_amt_clean, units_int, rec.get("unit_cost"),
                    ts_iso, server_idem_key,
                    inv_no, float(rec.get("discount") or 0.0),
                    float(rec.get("tax") or 0.0), str(rec.get("payment_method") or "Cash"),
                    str(rec.get("sales_channel") or "POS"), str(rec.get("return_status") or "completed"), batch_id,
                ),
            )
            if cursor.rowcount == 1:
                counts["sales_imported"] += 1
            else:
                counts["duplicates_skipped"] += 1

        # 3. Process suppliers (dedup by lowercase name)
        cursor.execute("SELECT LOWER(name) as lname FROM app_suppliers WHERE user_email = ?", (user_email,))
        existing_sups = {r["lname"] for r in cursor.fetchall()}
        for rec in records:
            if rec.get("entity") != "suppliers":
                continue
            if rec["name"].lower() in existing_sups:
                counts["duplicates_skipped"] += 1
                continue
            cursor.execute(
                """INSERT INTO app_suppliers (id, user_email, name, category, phone, email, hub, lead_time_days, is_verified, import_batch_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                (str(uuid.uuid4()), user_email, rec["name"], rec["category"], rec["phone"], rec["email"], rec["hub"], rec["lead_time_days"], batch_id, now_iso),
            )
            existing_sups.add(rec["name"].lower())
            counts["suppliers_imported"] += 1

        # 4. Process customers (dedup by lowercase name + phone)
        cursor.execute("SELECT LOWER(name) as lname, phone FROM app_customers WHERE user_email = ?", (user_email,))
        existing_custs = {(r["lname"], r["phone"]) for r in cursor.fetchall()}
        for rec in records:
            if rec.get("entity") != "customers":
                continue
            key = (rec["name"].lower(), rec.get("phone", ""))
            if key in existing_custs:
                counts["duplicates_skipped"] += 1
                continue
            cursor.execute(
                """INSERT INTO app_customers (id, user_email, name, phone, email, address, total_spend, import_batch_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (str(uuid.uuid4()), user_email, rec["name"], rec.get("phone", ""), rec.get("email", ""), rec.get("address", ""), float(rec.get("total_spend", 0.0)), batch_id, now_iso),
            )
            existing_custs.add(key)
            counts["customers_imported"] += 1

        # 5. Process purchases
        for rec in records:
            if rec.get("entity") != "purchases":
                continue
            po_id = str(uuid.uuid4())
            items_json = json.dumps([{"sku": rec["sku"], "name": rec["product_name"], "qty": rec["units"], "unit_cost": rec["unit_cost"]}])
            cursor.execute(
                """INSERT INTO app_purchase_orders (id, user_email, po_number, supplier, status, total_amount, items_json, import_batch_id, created_at, inwarded_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (po_id, user_email, rec["po_number"], rec["supplier"], rec["status"], float(rec["total_amount"]), items_json, batch_id, rec["timestamp"], rec["timestamp"] if rec["status"] == "completed" else None),
            )
            counts["purchases_imported"] += 1

        # 6. Process explicit inventory movements
        for rec in records:
            if rec.get("entity") != "movements":
                continue
            prod = sku_map.get(str(rec["sku"]).upper())
            if not prod:
                continue
            cursor.execute(
                """INSERT INTO app_inventory_movements (id, user_email, product_id, sku, movement_type, qty_delta, balance_after, unit_cost, reference_id, notes, import_batch_id, timestamp)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (str(uuid.uuid4()), user_email, prod["id"], rec["sku"], rec["movement_type"], rec["qty_delta"], int(prod.get("stock_on_hand", 0)), rec.get("unit_cost"), rec.get("reference_id", ""), rec.get("notes", ""), batch_id, rec["timestamp"]),
            )
            counts["movements_logged"] += 1

        # Save import audit batch with pre-update snapshots for clean rollback
        cursor.execute(
            """INSERT INTO app_import_batches (id, user_email, mode, file_names_json, summary_json, rollback_snapshots_json, status, rolled_back, created_at)
               VALUES (?, ?, ?, ?, ?, ?, 'completed', 0, ?)""",
            (batch_id, user_email, mode, json.dumps(file_names), json.dumps(counts), json.dumps(rollback_snapshots), now_iso),
        )
        db.commit()
    except Exception as exc:
        db.rollback()
        logger.error("Import commit failed and rolled back: %s", exc)
        raise

    # Post-commit: initialize AI anomaly surveillance safely (non-fatal)
    anomalies_detected: list[dict[str, Any]] = []
    try:
        anomalies_detected = scan_user_anomalies(user_email, db)
    except Exception as exc:
        logger.warning("Post-commit anomaly scan warning for %s: %s", user_email, exc)

    cursor.execute("SELECT COUNT(*), COALESCE(SUM(stock_on_hand * COALESCE(unit_cost, unit_price)), 0) FROM app_products WHERE user_email = ?", (user_email,))
    total_skus, inv_valuation = cursor.fetchone()
    cursor.execute("SELECT COUNT(*), COALESCE(SUM(sale_amount), 0), COALESCE(SUM(units), 0), MIN(timestamp), MAX(timestamp) FROM app_sales WHERE user_email = ?", (user_email,))
    total_sales_cnt, total_rev, total_units, min_ts, max_ts = cursor.fetchone()

    # Count SKUs with >= 7 active days for forecasting readiness
    cursor.execute(
        """SELECT product_id, COUNT(DISTINCT substr(timestamp, 1, 10)) as days
           FROM app_sales WHERE user_email = ? AND product_id IS NOT NULL
           GROUP BY product_id HAVING days >= 7""",
        (user_email,),
    )
    forecast_ready_skus = len(cursor.fetchall())

    # 7. Synchronize committed dataset to hosted Supabase Cloud
    try:
        from app.services.supabase_service import SupabaseAppService
        sb_svc = SupabaseAppService()
        shop = sb_svc.resolve_user_shop(user_email)
        if shop and shop.get("id"):
            shop_id = shop["id"]
            # Fetch all current products for this user to ensure complete synchronization with cloud
            cursor.execute(
                """SELECT id, sku, name, description, unit_price, unit_cost, stock_on_hand, safety_stock,
                          reorder_point, lead_time_days, supplier, category_name, barcode, brand,
                          unit_of_measurement, tax_pct, status
                   FROM app_products WHERE user_email = ?""",
                (user_email,),
            )
            all_current_prods = [dict(r) for r in cursor.fetchall()]
            if all_current_prods:
                sb_svc.upsert_products_batch(shop_id, all_current_prods)

            # Map sku to product_id
            sku_to_pid = {p["sku"].upper(): p["id"] for p in all_current_prods if p.get("sku")}

            sales_to_push = [r for r in records if r.get("entity") == "sales"]
            if sales_to_push:
                tx_payload = []
                item_payload = []
                for s in sales_to_push:
                    tx_id = str(uuid.uuid4())
                    inv_no = s.get("invoice_number") or f"RCP-{s.get('idempotency_key', '')[:10]}"
                    sku = str(s.get("sku") or "").strip().upper()
                    matched_pid = sku_to_pid.get(sku)
                    tx_payload.append({
                        "id": tx_id,
                        "shop_id": shop_id,
                        "receipt_number": inv_no,
                        "total_amount": float(s.get("sale_amount") or 0.0),
                        "payment_method": s.get("payment_method") or "Cash",
                        "sales_channel": s.get("sales_channel") or "POS",
                        "idempotency_key": s.get("idempotency_key"),
                        "created_at": s.get("timestamp"),
                    })
                    item_payload.append({
                        "transaction_id": tx_id,
                        "product_id": matched_pid if (matched_pid and len(str(matched_pid)) == 36) else None,
                        "quantity": int(s.get("units") or 1),
                        "unit_price": float(s.get("unit_price") or (float(s.get("sale_amount", 0)) / max(1, int(s.get("units") or 1)))),
                        "subtotal": float(s.get("sale_amount") or 0.0),
                    })
                sb_svc.insert_sales_batch(shop_id, tx_payload, item_payload)

            if anomalies_detected:
                sb_svc.insert_anomalies_batch(shop_id, anomalies_detected)

            sb_svc.insert_import_batch(shop_id, {
                "mode": mode,
                "file_names": file_names,
                "summary": counts,
                "rollback_snapshots": rollback_snapshots,
            })
    except Exception as sb_sync_err:
        logger.warning("Supabase cloud sync notice during import commit: %s", sb_sync_err)

    return {
        "status": "ok",
        "batch_id": batch_id,
        "summary": counts,
        "post_migration": {
            "total_catalog_skus": int(total_skus or 0),
            "inventory_valuation": round(float(inv_valuation or 0.0), 2),
            "total_sales_transactions": int(total_sales_cnt or 0),
            "total_historical_revenue": round(float(total_rev or 0.0), 2),
            "total_units_sold": int(total_units or 0),
            "historical_coverage": {"start": min_ts[:10] if min_ts else None, "end": max_ts[:10] if max_ts else None},
            "forecast_ready_skus": forecast_ready_skus,
            "anomalies_detected": len(anomalies_detected),
            "ai_initialized": True,
        },
    }


def rollback_import_batch(batch_id: str, user_email: str, db: sqlite3.Connection) -> dict[str, Any]:
    """Safely roll back records created or updated by a specific import batch for the authenticated user."""
    cursor = db.cursor()
    cursor.execute("SELECT id, rolled_back, rollback_snapshots_json FROM app_import_batches WHERE id = ? AND user_email = ?", (batch_id, user_email))
    row = cursor.fetchone()
    if not row:
        raise ValueError("Import batch not found")
    if row["rolled_back"]:
        return {"status": "ok", "already_rolled_back": True, "batch_id": batch_id}

    try:
        snapshots = json.loads(row["rollback_snapshots_json"] or "[]")
    except Exception:
        snapshots = []

    try:
        cursor.execute("BEGIN IMMEDIATE")
        for table in ("app_sales", "app_inventory_movements", "app_purchase_orders", "app_suppliers", "app_customers", "app_products"):
            cursor.execute(f"DELETE FROM {table} WHERE import_batch_id = ? AND user_email = ?", (batch_id, user_email))
        # Restore any pre-existing products that were updated in-place by this batch
        for snap in snapshots:
            cursor.execute(
                """UPDATE app_products
                   SET name = ?, barcode = ?, brand = ?, category_name = ?, unit_of_measurement = ?,
                       unit_price = ?, unit_cost = ?, tax_pct = ?, stock_on_hand = ?, reorder_point = ?,
                       safety_stock = ?, lead_time_days = ?, supplier = ?, status = ?
                   WHERE id = ? AND user_email = ?""",
                (
                    snap.get("name"), snap.get("barcode", ""), snap.get("brand", ""),
                    snap.get("category_name", "Groceries & Household"), snap.get("unit_of_measurement", "unit"),
                    snap.get("unit_price", 0.0), snap.get("unit_cost"), snap.get("tax_pct", 0.0),
                    snap.get("stock_on_hand", 0), snap.get("reorder_point", 5),
                    snap.get("safety_stock", 2), snap.get("lead_time_days", 3),
                    snap.get("supplier", "General Wholesale"), snap.get("status", "active"),
                    snap.get("id"), user_email,
                ),
            )
        cursor.execute("UPDATE app_import_batches SET rolled_back = 1, status = 'rolled_back' WHERE id = ? AND user_email = ?", (batch_id, user_email))
        db.commit()
    except Exception:
        db.rollback()
        raise

    try:
        scan_user_anomalies(user_email, db)
    except Exception as exc:
        logger.warning("Post-rollback anomaly scan warning: %s", exc)
    return {"status": "ok", "batch_id": batch_id, "rolled_back": True}
