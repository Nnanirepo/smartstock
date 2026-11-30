# SmartStock — Complete Project & Presentation Reference Guide

**SmartStock** is an AI-powered Supply Chain Demand Forecasting & Retail Inventory Optimization Engine built for Indian Kirana stores and SMB retailers (₹ INR accounting), pairing a production multi-tenant store terminal with a quantitative ML evaluation lab.

---

## 1. System Architecture Overview

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ FRONTEND (HTML5 + Tailwind CSS + Vanilla JS + PWA + SwiftUI iOS App)    │
│ • 13 Editorial Screens (stitch/screens/01_signin.html .. 12_suppliers)  │
│ • Unified Shell & Safe-Area Mobile Nav (editorial-shell.js / theme.css) │
│ • Client State & API Bridge (smartstock-bridge.js)                      │
│ • iPhone Native Wrapper (SmartStock.xcodeproj / WKWebView)              │
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ REST JSON + Bearer Token Auth
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ BACKEND (Python 3.9 + FastAPI + Uvicorn + Scikit-Learn + Statsmodels)   │
│ • Auth & Multi-Tenant Isolation (PBKDF2-HMAC-SHA256, Rate Limiter)      │
│ • Forecasting Engine (Holt-Winters, Random Forest, Seasonal Naive)      │
│ • Replenishment & Safety Stock ((s, S) Policy, Net Demand Calculator)   │
│ • SKU Segmentation (ABC-XYZ Matrix + K-Means Clustering)                │
│ • Anomaly Detection (Rolling Z-Score + IQR Fence)                       │
│ • AI Store Advisor (Gemini Multi-Model Router + Grounded Local Fallback)│
└───────────────────────────────────┬─────────────────────────────────────┘
                                    │ SQLite WAL + ACID Transactions
                                    ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ DATABASE (SQLite: data/supply_chain.db + Optional Supabase PostgreSQL)  │
│ • Analytical Tables: sales (913,000 rows), sku_master (500 SKUs)        │
│ • Merchant Tables: app_users, app_sessions, app_products, app_sales,    │
│   app_purchase_orders, app_suppliers                                    │
└─────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Frontend Details (`stitch/` & `SmartStock/`)

- **Core Stack:** HTML5, Tailwind CSS (CDN), Custom Editorial Design System (`stitch/editorial-theme.css`), Vanilla ES6+ JavaScript (`stitch/smartstock-bridge.js`, `stitch/editorial-shell.js`), Inline SVG Charts.
- **PWA & Native Mobile:**
  - Progressive Web App (`stitch/manifest.webmanifest`, `stitch/manifest.json`, Network-First `stitch/sw.js` v2.3) with `viewport-fit=cover` and iOS `env(safe-area-inset-*)` clearance for Dynamic Island and Home Indicator.
  - Native iOS App wrapper (`SmartStock/SmartStockApp.swift`, `SmartStock/ContentView.swift` using `WKWebView`).
- **Dual-Mode Intelligence Switcher:**
  - **Shopkeeper Business Mode:** Plain-language retail advice, Indian currency formatting (`₹1,25,000`), and actionable reorder prompts.
  - **Academic / Technical Mode:** Exposes RMSE/MAE, Z-scores, CV, silhouette scores, `(s, S)` equations, and benchmark datasets.
- **All 13 Application Screens (`stitch/screens/`):**
  1. `01_signin.html` — Merchant Login & Store Registration
  2. `02_overview.html` — Morning Register Briefing, KPIs, Demand Velocity & Store Advisor Digest
  3. `03_inventory.html` — Retail Inventory Ledger, Search/Filter, Bulk Stock & CSV Import/Export
  4. `04_forecasts.html` — Demand Forecasting Workbench & Net Replenishment Order Calculator
  5. `05_purchase_orders.html` — Purchase Order Lifecycle (`draft` → `ordered` → `in_transit` → `completed`)
  6. `05_replenishment.html` — AI `(s, S)` Replenishment Queue & Batch PO Creation
  7. `06_settings.html` — Store Profile, Theme (Light/Dark), Mode Switcher & Catalog Backups
  8. `07_sales.html` — Speed POS Register, Tender Modes (Cash/UPI/Card) & Sales History Ledger
  9. `08_anomalies.html` — Sales Spike & Exception Surveillance (Z-Score & IQR)
  10. `09_segmentation.html` — Interactive 3×3 ABC–XYZ Matrix & K-Means Cluster Scatter
  11. `10_assistant.html` — Conversational AI Store Advisor (Gemini + Offline Heuristic Fallback)
  12. `11_analytics.html` — Live Store Financials vs. 500-SKU Policy Simulation Reports
  13. `12_suppliers.html` — Wholesale Suppliers Directory & Lead-Time Management

---

## 3. Backend Details (`app/`)

- **Framework & Runtime:** Python 3.9, FastAPI, Uvicorn (`0.0.0.0:8000`), Pydantic v2 (`app/schemas.py`).
- **Security & Multi-Tenancy (`app/auth.py`, `app/main.py`):**
  - Salted PBKDF2-HMAC-SHA256 password hashing, Bearer token sessions (`app_sessions`), per-IP rate limiting on auth and AI endpoints, strict `user_email` scoping across all tenant queries, and idempotency keys (`idempotency_key`) on POS sales to prevent duplicate deductions.
- **Core Services (`app/services/`):**
  - `forecasting.py` & `features.py`: Naive, Seasonal Naive, Holt-Winters Exponential Smoothing (`statsmodels`), and Random Forest Regressor (`scikit-learn`) with lag/rolling/calendar features. New products with `< 7` days or `< 3` active sale days are gated (`insufficient_history`), `7–13` days produce a labeled `preliminary` forecast, and `14+` days unlock full statistical/ML models.
  - `safety_stock.py` & `decision.py`: Dynamic `(s, S)` policy, Z-value service-level safety stock, and net replenishment (`max(0, forecast_horizon_demand + safety_stock_target - available_supply)`).
  - `segmentation.py`: ABC (revenue Pareto), XYZ (demand CV), and K-Means clustering (`k = 2` to `6`, silhouette-selected).
  - `anomaly.py`: Rolling Z-score and Interquartile Range (IQR) spike/drop detection.
  - `simulation.py`: Day-by-day inventory policy backtesting comparing static vs. dynamic `(s, S)` policies.
  - `gemini_router.py` & `assistant_intelligence.py`: Server-side Gemini proxy with grounded SQLite store context and deterministic offline fallback.

---

## 4. Database Details (`data/supply_chain.db`)

- **Engine:** SQLite in WAL (Write-Ahead Logging) mode with `BEGIN IMMEDIATE` atomic write transactions (`app/db.py`). Optional cloud sync via `app/services/supabase_service.py`.
- **Tables (8 Total):**
  - **Analytical / Benchmark Tables (2):**
    - `sales` (`913,000` rows): `date`, `store` (1–10), `item` (1–50), `sales`, `sales_clean`, `z_score`, `z_flag`, `iqr_flag`
    - `sku_master` (`500` rows): `sku_id`, `store`, `item`, `lead_time_mean`, `lead_time_std`, `mean_daily`, `cv`, `seasonality_amp`, `cluster`, `abc`, `xyz`, `tier`
  - **Multi-Tenant Merchant Tables (6):**
    - `app_users`: `id`, `email`, `password_hash`, `store_name`, `phone`, `manager`, `created_at`
    - `app_sessions`: `token`, `user_id`, `user_email`, `expires_at`, `revoked`, `created_at`
    - `app_products`: `id`, `user_email`, `sku`, `name`, `description`, `unit_price`, `unit_cost`, `stock_on_hand`, `safety_stock`, `reorder_point`, `lead_time_days`, `supplier`, `category_name`, `status`, `created_at`
    - `app_sales`: `id`, `user_email`, `product_id`, `product_name`, `sale_amount`, `units`, `unit_cost`, `timestamp`, `idempotency_key`
    - `app_purchase_orders`: `id`, `user_email`, `po_number`, `supplier`, `status`, `total_amount`, `items_json`, `created_at`
    - `app_suppliers`: `id`, `user_email`, `name`, `category`, `phone`, `email`, `hub`, `lead_time_days`, `is_verified`, `created_at`

---

## 5. Datasets Used & Kaggle Links

1. **Primary Benchmark Dataset — Store Item Demand Forecasting Challenge (Kaggle):**
   - **Kaggle Link:** https://www.kaggle.com/competitions/demand-forecasting-kernels-only
   - **Dataset Page / Data Tab:** https://www.kaggle.com/competitions/demand-forecasting-kernels-only/data
   - **CLI Download:** `kaggle competitions download -c demand-forecasting-kernels-only`
   - **Size & Scope:** `913,000` daily sales records (`train.csv`) across **10 stores** and **50 items** (`500` unique store-item SKUs) spanning **5 years** (`2013-01-01` to `2017-12-31`).
   - **Lead-Time Augmentation:** Deterministic vendor lead times simulated with `numpy.random.default_rng(42)` (mean `2–10` days, std `0.5–2.0` days) because Kaggle `train.csv` contains customer sales without supplier delivery times.
   - **Chronological ML Split (`app/config.py`):**
     - Training window: `2013-01-01` to `2017-10-01`
     - Out-of-sample test window: `2017-10-02` to `2017-12-31` (`91` days)
2. **Own Tested Store Data (Live Merchant & Kirana Datasets):**
   - Custom Indian Kirana catalogs (`smartstock_sample_28_products.csv` — 28 realistic retail SKUs across Grains, Oils & Spices, Dairy & Packaged Foods, Beverages, and Home/Personal Care).
   - Live merchant test accounts (`owner@sharmakirana.in` with 35 products & 21 persisted sales totaling `₹11,950`; `trial12@gmail.com` with 18 products & 17 persisted sales totaling `₹6,004`) plus multi-day POS checkout and stockout trials.

---

## 6. Project Effort & Validation Split (80% / 10% / 10%)

For presentation purposes, the project lifecycle and validation breakdown follows an **80% / 10% / 10%** allocation:

| Allocation | Share | Scope & Concrete Deliverables |
| :--- | :---: | :--- |
| **Implementation** | **80%** | FastAPI backend (`app/main.py`, auth, 6 merchant tables, ML pipelines), 13-screen Editorial UI (`stitch/`), PWA + iPhone native wrapper (`SmartStock.xcodeproj`), Holt-Winters & Random Forest forecasting, `(s, S)` net replenishment engine, ABC-XYZ + K-Means segmentation, and Gemini Store Advisor. |
| **Automated & Benchmark Testing** | **10%** | Pytest integration & security suites (`tests/test_persistence_and_forecasting.py`, security/tenant isolation tests), Playwright browser UI checks (desktop 1280px & mobile 390px/430px), CodeRabbit automated code reviews, and 91-day out-of-sample Kaggle benchmark evaluation. |
| **Own Tested Data (Real-World Trials)** | **10%** | Live Kirana store accounts (`owner@sharmakirana.in`, `trial12@gmail.com`), custom 28-product CSV catalog import, multi-day genuine POS checkout & stockout persistence tests, logout/login/restart reconciliation, and physical testing on iPhone 16 Pro Max. |

---

## 7. Key Evaluated Results (`artifacts/metrics.json`)

- **Demand Forecasting (Kaggle 500-SKU Holdout):**
  - **Holt-Winters:** Daily RMSE **`4.635`** (MAE `3.682`), Weekly RMSE **`12.450`** (MAE `10.099`) — **`28.18%` RMSE improvement** over Naive (`6.454`) and **`27.48%`** over Seasonal Naive (`6.391`).
  - **Random Forest:** Daily RMSE **`4.696`** (MAE `3.736`), Weekly RMSE **`13.653`** (MAE `11.168`).
- **Inventory Policy Simulation (`(s, S)` Optimization):**
  - Static Policy: `1,351` stockout days, `98.08%` fill rate.
  - Dynamic `(s, S)` Policy: `621` stockout days, **`99.18%` fill rate** — **`54.03%` reduction in stockout days**.
- **SKU Segmentation:** K-Means `k = 2` with Silhouette Score **`0.5847`** (`298` Cluster 0, `202` Cluster 1; `332` Strategic, `33` Core, `135` Tail SKUs).
- **Anomaly Detection:** Rolling Z-Score + IQR achieved **`99.80%` recall** (`9,111 / 9,129` injected anomalies, `0.73%` false-positive rate).

---

## 8. Suggested 10-Slide Presentation Structure

1. **Title Slide:** SmartStock — AI Demand Forecasting & Kirana Inventory OS
2. **Problem Statement:** Stockouts, overstocking, and spreadsheet guesswork in Indian retail
3. **Solution Overview:** Dual-Mode Platform (Shopkeeper Business Mode + Academic ML Lab)
4. **Datasets Used:** Kaggle *Store Item Demand Forecasting* (`913,000` rows, link included) + Own Tested Kirana Store Data
5. **Project Breakdown (80 / 10 / 10):** 80% Implementation, 10% Automated Testing, 10% Own Tested Store Data
6. **System Architecture:** Frontend (13 Screens + iOS PWA/App) → FastAPI Backend → SQLite WAL & Gemini AI
7. **Database & Multi-Tenant Security:** 8 tables, PBKDF2 auth, atomic POS transactions, strict `user_email` isolation
8. **ML & Optimization Engines:** Holt-Winters, Random Forest, `(s, S)` Net Replenishment, ABC-XYZ + K-Means, Anomaly Detection
9. **Results & Accuracy Metrics:** `28.18%` RMSE improvement, `54.03%` stockout reduction, `99.18%` fill rate, `99.80%` anomaly recall
10. **Live Demo & Future Scope:** Localhost/iPhone live demo, multi-branch sync, and supplier WhatsApp/GST automation
