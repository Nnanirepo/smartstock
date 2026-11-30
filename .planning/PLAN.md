# Implementation Plan: Database Audit, Intelligent Import Center & AI Initialization

## Wave 1: Database Schema & Connectivity Hardening
- `app/db.py`: Add additive tables (`app_customers`, `app_inventory_movements`, `app_anomalies`, `app_import_batches`), additive columns on `app_products` (`barcode`, `brand`, `unit_of_measurement`, `tax_pct`, `import_batch_id`) and `app_sales` (`invoice_number`, `discount`, `tax`, `payment_method`, `sales_channel`, `return_status`, `import_batch_id`), and performance indexes.
- `supabase/migrations/20261130_smartstock_migration_center.sql`: Matching PostgreSQL + RLS migration.
- `app/main.py`: Graceful 503 JSON response on legacy `/api/*` Supabase routes when `SUPABASE_SERVICE_ROLE_KEY` is unconfigured.

## Wave 2: Backend Import, Reconciliation, Anomaly & Export Services
- `app/services/import_engine.py`:
  - Token-aware deterministic column mapper (fixes `sale_date` -> `price` bug!) + optional Gemini schema interpretation.
  - Multi-entity validation & SKU-based reconciliation across products, sales, purchases, inventory snapshots, suppliers, customers.
  - Idempotent batched commit (`initial_migration`, `add_new`, `update_existing`) + movement ledger logging + batch rollback.
  - Anomaly scanner (`scan_user_anomalies`) persisting to `app_anomalies`.
  - Full-dataset export builder (`products`, `inventory`, `sales`, `purchases`, `suppliers`, `customers`, `movements`, `anomalies`, `forecasts`, `backup`).

## Wave 3: Frontend Intelligent Import & Export Center
- Multi-step Migration Center modal triggered by **Import CSV / Data** button (CSV/XLSX/XLS upload, template downloads, interactive mapping editor, validation/reconciliation report, commit, summary, rollback).
- Data Export Center modal (CSV/XLSX, filters, full backup).
- Connect `08_anomalies.html` to `GET/POST /api/v1/user/anomalies` for live store anomaly detection.

## Wave 4-5: Sync, E2E Tests A–H, CodeRabbit Review & Report
- Run automated tests A–H and CodeRabbit review pass.
