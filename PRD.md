# PRD: Complete Database Audit, Intelligent Data Import Center & AI Initialization

## 1. Phase 1 Audit Findings
1. **Database & Supabase Connectivity**:
   - `.env` defines `SUPABASE_URL` only; `SUPABASE_ANON_KEY` and `SUPABASE_SERVICE_ROLE_KEY` are unset.
   - Frontend `supabase` client in `stitch/smartstock-bridge.js` resolves to `null`; backend `get_supabase_service()` raises `ValueError` on the 4 legacy `/api/*` routes.
   - Active production persistence runs on SQLite WAL (`data/supply_chain.db`) with 8 tables (`sales`, `sku_master`, `app_users`, `app_sessions`, `app_products`, `app_sales`, `app_purchase_orders`, `app_suppliers`).
2. **Root Cause of the 968-Product / Low-Stock CSV Bug (`trial@gmail.com`)**:
   - Inspected `app_products` for `trial@gmail.com`: `980` rows (`965` marked `low_stock`), `unit_price = 2026.0`, `unit_cost = 1722.0`, `stock_on_hand = 1..4`, `reorder_point = 1..4`.
   - Caused by `importCSV()` in `stitch/smartstock-bridge.js`:
     - `col.includes('sale')` matched `sale_date` (`2026-...`) as `unit_price`, yielding `2026.0` and `unit_cost = 2026 * 0.85 = 1722.0`.
     - `col.includes('qty')` matched transaction `qty_sold` (`1..4`) as `stock_on_hand`.
     - Positional fallback (`reorderIdx = 4`) / matching mapped `1..4` to `reorder_point`, making `stock <= reorder_point` (`low_stock`) for 965 rows.
     - Every historical transaction row was inserted as a brand-new product instead of grouping by SKU and routing transactions to `app_sales`.

## 2. Requirements
- Safe, additive schema upgrades (`app_customers`, `app_inventory_movements`, `app_anomalies`, `app_import_batches`, plus missing business fields on `app_products` and `app_sales`) + matching Supabase SQL migration.
- Fix CSV/XLSX import parsing, token-aware column mapping, and SKU-based deduplication.
- Multi-step **Business Data Import & Migration Center** (CSV/XLSX/XLS, AI + deterministic column mapping, interactive mapping preview, validation, 3 import modes, idempotent batching, reconciliation report, migration summary, rollback).
- Connect AI modules (Forecasting, Anomaly Detection, Replenishment, Segmentation, Analytics) to imported history.
- Comprehensive Data Export Center (CSV + XLSX, filtered, full dataset, backup with manifest).
- Full E2E verification (Tests A–H).
