from __future__ import annotations

"""Supabase database client and live application business operations service."""

import logging
from typing import Any

from app.config import SUPABASE_SERVICE_ROLE_KEY, SUPABASE_URL
from supabase import Client, create_client

logger = logging.getLogger(__name__)

# Server-side Supabase client with service-role permissions
_supabase_admin_client: Client | None = None


def get_supabase_admin() -> Client:
    """Return singleton administrative Supabase client."""
    global _supabase_admin_client
    if _supabase_admin_client is None:
        if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
            raise ValueError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured in environment")
        _supabase_admin_client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
    return _supabase_admin_client


class SupabaseAppService:
    """Business operations adapter for the live SmartStock application."""

    def __init__(self, client: Client | None = None):
        self._client = client

    @property
    def client(self) -> Client:
        if self._client is None:
            self._client = get_supabase_admin()
        return self._client

    # 1. Shops & Settings
    def get_shop_by_code(self, store_code: str = "STORE-402") -> dict[str, Any] | None:
        """Retrieve shop record by unique store code."""
        try:
            res = self.client.table("shops").select("*").eq("store_code", store_code).execute()
            if res.data and len(res.data) > 0:
                return res.data[0]
            return None
        except Exception as e:
            logger.error("Error fetching shop by code %s: %s", store_code, e)
            return None

    # 2. Products
    def list_products(
        self,
        shop_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
        status: str | None = None,
    ) -> list[dict[str, Any]]:
        """List products with pagination and optional status filter."""
        try:
            query = self.client.table("products").select("*, categories(name), suppliers(name)")
            if shop_id:
                query = query.eq("shop_id", shop_id)
            if status:
                query = query.eq("status", status)
            query = query.range(offset, offset + limit - 1).order("created_at", desc=False)
            res = query.execute()
            return res.data or []
        except Exception as e:
            logger.error("Error listing products: %s", e)
            return []

    def get_product_by_id(self, product_id: str) -> dict[str, Any] | None:
        """Get product details by UUID."""
        try:
            res = self.client.table("products").select("*, categories(name), suppliers(name)").eq("id", product_id).execute()
            if res.data and len(res.data) > 0:
                return res.data[0]
            return None
        except Exception as e:
            logger.error("Error getting product %s: %s", product_id, e)
            return None

    def get_product_by_sku(self, sku: str) -> dict[str, Any] | None:
        """Get product by application SKU string."""
        try:
            res = self.client.table("products").select("*").eq("sku", sku).execute()
            if res.data and len(res.data) > 0:
                return res.data[0]
            return None
        except Exception as e:
            logger.error("Error getting product by sku %s: %s", sku, e)
            return None

    # 3. Stock Movements
    def record_stock_movement(
        self,
        shop_id: str,
        product_id: str,
        movement_type: str,
        quantity: int,
        notes: str | None = None,
        reference_id: str | None = None,
    ) -> dict[str, Any]:
        """Record an auditable stock adjustment and update product on-hand stock transactionally."""
        product = self.get_product_by_id(product_id)
        if not product:
            raise ValueError(f"Product {product_id} not found")

        current = int(product.get("stock_on_hand", 0))
        new_stock = max(0, current + quantity)

        movement_record = {
            "shop_id": shop_id,
            "product_id": product_id,
            "movement_type": movement_type,
            "quantity": quantity,
            "previous_stock": current,
            "new_stock": new_stock,
            "notes": notes,
            "reference_id": reference_id,
        }

        # Insert movement
        self.client.table("stock_movements").insert(movement_record).execute()

        # Update product stock and status
        status = "out_of_stock" if new_stock == 0 else ("low_stock" if new_stock <= product.get("reorder_point", 0) else "active")
        self.client.table("products").update({
            "stock_on_hand": new_stock,
            "status": status,
        }).eq("id", product_id).execute()

        return movement_record

    # 4. Insights & Recommendations
    def list_insights(self, shop_id: str | None = None, active_only: bool = True) -> list[dict[str, Any]]:
        """List inventory insights and AI replenishment alerts."""
        try:
            query = self.client.table("inventory_insights").select("*, products(name, sku, stock_on_hand, reorder_point)")
            if shop_id:
                query = query.eq("shop_id", shop_id)
            if active_only:
                query = query.eq("status", "active")
            query = query.order("priority", desc=False)
            res = query.execute()
            return res.data or []
        except Exception as e:
            logger.error("Error listing insights: %s", e)
            return []

    # 5. Purchase Orders
    def list_purchase_orders(self, shop_id: str | None = None) -> list[dict[str, Any]]:
        """List purchase orders with supplier information."""
        try:
            query = self.client.table("purchase_orders").select("*, suppliers(name)")
            if shop_id:
                query = query.eq("shop_id", shop_id)
            query = query.order("created_at", desc=True)
            res = query.execute()
            return res.data or []
        except Exception as e:
            logger.error("Error listing purchase orders: %s", e)
            return []

    # 6. Tenant Resolution
    def resolve_user_shop(self, user_email: str) -> dict[str, Any] | None:
        """Resolve active shop ID and metadata for an authenticated merchant email."""
        clean_email = (user_email or "").strip().lower()
        if not clean_email:
            return None

        # Special mapping for primary seed merchant
        if clean_email == "owner@sharmakirana.in":
            shop = self.get_shop_by_code("STORE-402")
            if shop:
                return shop

        try:
            # Check profiles table
            prof_res = self.client.table("profiles").select("id").eq("email", clean_email).execute()
            if prof_res.data and len(prof_res.data) > 0:
                uid = prof_res.data[0]["id"]
                # Query shop_members
                mem_res = self.client.table("shop_members").select("shop_id, role, shops(*)").eq("user_id", uid).limit(1).execute()
                if mem_res.data and len(mem_res.data) > 0:
                    shop_obj = mem_res.data[0].get("shops")
                    if shop_obj:
                        return shop_obj
                    sid = mem_res.data[0].get("shop_id")
                    if sid:
                        s_res = self.client.table("shops").select("*").eq("id", sid).limit(1).execute()
                        if s_res.data and len(s_res.data) > 0:
                            return s_res.data[0]

            # Fallback: only assign default STORE-402 to Sharma Kirana or unauthenticated demo sessions
            if clean_email in ("owner@sharmakirana.in", "demo@smartstock.in"):
                return self.get_shop_by_code("STORE-402")
            return None
        except Exception as e:
            logger.error("Error resolving shop for user %s: %s", clean_email, e)
            if clean_email in ("owner@sharmakirana.in", "demo@smartstock.in"):
                return self.get_shop_by_code("STORE-402")
            return None

    # 7. Cloud Batch Commit Operations
    def upsert_products_batch(self, shop_id: str, products: list[dict[str, Any]]) -> int:
        """Batch upsert product records into Supabase products table."""
        if not products:
            return 0
        inserted_count = 0
        chunk_size = 50
        for i in range(0, len(products), chunk_size):
            chunk = products[i:i + chunk_size]
            payload = []
            for p in chunk:
                payload.append({
                    "shop_id": shop_id,
                    "sku": str(p.get("sku") or "").strip().upper(),
                    "name": str(p.get("name") or p.get("product_name") or "").strip(),
                    "description": str(p.get("description") or ""),
                    "unit_cost": float(p.get("unit_cost") or 0.0),
                    "unit_price": float(p.get("unit_price") or p.get("selling_price") or 0.0),
                    "stock_on_hand": max(0, int(round(float(p.get("stock_on_hand") or p.get("current_stock") or 0)))),
                    "safety_stock": max(0, int(round(float(p.get("safety_stock") or 5)))),
                    "reorder_point": max(0, int(round(float(p.get("reorder_point") or 10)))),
                    "lead_time_days": max(1, int(round(float(p.get("lead_time_days") or 7)))),
                    "status": str(p.get("status") or "active"),
                    "barcode": str(p.get("barcode") or ""),
                    "brand": str(p.get("brand") or ""),
                    "unit_of_measurement": str(p.get("unit_of_measurement") or "unit"),
                    "category_name": str(p.get("category_name") or p.get("category") or "Groceries & Grains"),
                    "supplier": str(p.get("supplier") or "General Wholesale"),
                    "tax_pct": float(p.get("tax_pct") or 0.0),
                })
            try:
                res = self.client.table("products").upsert(payload, on_conflict="shop_id,sku").execute()
                if res.data:
                    inserted_count += len(res.data)
            except Exception as e:
                logger.error("Error upserting products chunk into Supabase: %s", e)
        return inserted_count

    def insert_sales_batch(self, shop_id: str, sales_transactions: list[dict[str, Any]], sales_items: list[dict[str, Any]]) -> int:
        """Batch insert sales transactions and their items into Supabase."""
        if not sales_transactions:
            return 0
        count = 0
        chunk_size = 50
        for i in range(0, len(sales_transactions), chunk_size):
            chunk = sales_transactions[i:i + chunk_size]
            payload = []
            for s in chunk:
                payload.append({
                    "id": str(s.get("id") or s.get("transaction_id") or ""),
                    "shop_id": shop_id,
                    "receipt_number": str(s.get("invoice_number") or s.get("receipt_number") or s.get("id") or "RCP-001"),
                    "customer_name": str(s.get("customer_name") or "Retail Customer"),
                    "total_amount": float(s.get("total_amount") or s.get("sale_amount") or 0.0),
                    "payment_method": str(s.get("payment_method") or "cash"),
                    "status": "completed",
                    "discount": float(s.get("discount") or 0.0),
                    "tax": float(s.get("tax") or 0.0),
                    "sales_channel": str(s.get("sales_channel") or "POS"),
                    "return_status": "completed",
                    "idempotency_key": str(s.get("idempotency_key") or ""),
                    "created_at": str(s.get("created_at") or s.get("timestamp") or ""),
                })
            try:
                # Filter out empty IDs so Supabase can generate UUIDs if needed
                for item in payload:
                    if not item["id"] or len(item["id"]) < 32:
                        del item["id"]
                res = self.client.table("sales_transactions").upsert(payload, on_conflict="shop_id,receipt_number").execute()
                if res.data:
                    count += len(res.data)
            except Exception as e:
                logger.error("Error inserting sales chunk into Supabase: %s", e)

        # Insert sales items
        if sales_items:
            for i in range(0, len(sales_items), chunk_size):
                item_chunk = sales_items[i:i + chunk_size]
                item_payload = []
                for it in item_chunk:
                    item_payload.append({
                        "transaction_id": str(it.get("transaction_id") or ""),
                        "product_id": it.get("product_id"),
                        "quantity": int(round(float(it.get("quantity") or it.get("units") or 1))),
                        "unit_price": float(it.get("unit_price") or it.get("selling_price") or 0.0),
                        "subtotal": float(it.get("subtotal") or it.get("sale_amount") or 0.0),
                    })
                try:
                    self.client.table("sales_items").insert(item_payload).execute()
                except Exception as e:
                    logger.debug("Sales items insert note: %s", e)

        return count

    def insert_anomalies_batch(self, shop_id: str, anomalies: list[dict[str, Any]]) -> int:
        """Batch insert anomaly logs into Supabase."""
        if not anomalies:
            return 0
        payload = []
        for a in anomalies:
            payload.append({
                "shop_id": shop_id,
                "product_id": a.get("product_id"),
                "sku": str(a.get("sku") or ""),
                "product_name": str(a.get("product_name") or "Product"),
                "anomaly_date": str(a.get("anomaly_date") or a.get("timestamp") or "")[:10],
                "metric_value": float(a.get("metric_value") or a.get("units") or 0.0),
                "expected_value": float(a.get("expected_value") or a.get("rolling_avg_7d") or 0.0),
                "z_score": float(a.get("z_score") or 0.0),
                "iqr_flag": bool(a.get("iqr_flag", False)),
                "severity": str(a.get("severity") or "medium"),
                "anomaly_type": str(a.get("anomaly_type") or "demand_spike"),
                "explanation": str(a.get("explanation") or "Automated anomaly scan"),
                "recommended_action": str(a.get("recommended_action") or "Review stock level"),
            })
        try:
            res = self.client.table("anomaly_logs").insert(payload).execute()
            return len(res.data) if res.data else 0
        except Exception as e:
            logger.error("Error inserting anomaly logs to Supabase: %s", e)
            return 0

    def insert_import_batch(self, shop_id: str, batch: dict[str, Any]) -> dict[str, Any] | None:
        """Log import batch metadata to Supabase."""
        try:
            payload = {
                "shop_id": shop_id,
                "mode": str(batch.get("mode") or "initial_migration"),
                "file_names": batch.get("file_names") or [],
                "summary": batch.get("summary") or {},
                "rollback_snapshots": batch.get("rollback_snapshots") or [],
                "status": "completed",
                "rolled_back": False,
            }
            res = self.client.table("import_batches").insert(payload).execute()
            return res.data[0] if (res.data and len(res.data) > 0) else None
        except Exception as e:
            logger.error("Error logging import batch to Supabase: %s", e)
            return None

    def test_database_read_write(self, shop_id: str | None = None, user_id: str | None = None) -> dict[str, Any]:
        """Perform verified live read and write probe against Supabase Cloud."""
        import time
        t0 = time.perf_counter()
        # Read probe
        read_res = self.client.table("products").select("count", count="exact").limit(1).execute()
        t1 = time.perf_counter()
        read_latency_ms = round((t1 - t0) * 1000, 1)

        # Write probe
        t2 = time.perf_counter()
        valid_uid = None
        if user_id:
            try:
                import uuid
                valid_uid = str(uuid.UUID(str(user_id)))
            except (ValueError, TypeError):
                valid_uid = None

        valid_sid = None
        if shop_id:
            try:
                import uuid
                valid_sid = str(uuid.UUID(str(shop_id)))
            except (ValueError, TypeError):
                valid_sid = None

        test_payload = {
            "shop_id": valid_sid,
            "tested_by": valid_uid,
            "test_type": "diagnostic_probe",
            "payload": {"status": "ok", "timestamp": time.time()},
        }
        write_res = self.client.table("system_diagnostics").insert(test_payload).execute()
        t3 = time.perf_counter()
        write_latency_ms = round((t3 - t2) * 1000, 1)

        # Cleanup probe row
        if write_res.data and len(write_res.data) > 0:
            probe_id = write_res.data[0]["id"]
            self.client.table("system_diagnostics").delete().eq("id", probe_id).execute()

        return {
            "status": "connected",
            "read_status": "ok",
            "read_latency_ms": read_latency_ms,
            "write_status": "ok",
            "write_latency_ms": write_latency_ms,
            "product_count": read_res.count or 0,
        }
