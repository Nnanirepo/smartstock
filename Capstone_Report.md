# SmartStock — Capstone Report (0 to 100 Complete Technical Documentation)

**Project Name:** SmartStock — Supply Chain Demand & Inventory Optimization Engine  
**Bundle / Application ID:** `in.sharmakirana.smartstock`  
**Current Mobile Release:** `v2.11.0` (iOS Build `11` / Android `versionCode 11`)  
**Cloud Project:** Supabase (`txpvoqdecsjpmklelxdb`)  

---

## 1. Executive Summary

**SmartStock** is a full-stack, multi-platform retail inventory, point-of-sale (POS), demand forecasting, and supply-chain intelligence platform built for Kirana and small-to-medium retail stores. It unifies:

1. **Web & Progressive Web App (PWA)** (`stitch/`) with offline service worker caching (`sw.js`) and iPhone QR installation (`qr.html`).
2. **Native iOS App** (`SmartStock/`) built with SwiftUI, `WKWebView`, `NWPathMonitor`, and native iOS `KeychainStore`.
3. **Native Android App** (`SmartStockAndroid/`) built with Kotlin, Jetpack Compose, `WebView`, and Android Keystore AES-GCM encrypted token storage.
4. **FastAPI Backend & ML Engine** (`app/`) providing REST APIs, demand forecasting, K-Means SKU clustering, ABC/XYZ segmentation, anomaly detection, safety stock & reorder-point optimization, multi-file CSV/XLSX import/reconciliation, and business exports.
5. **Conversational AI Store Advisor** (`app/services/gemini_router.py` & `assistant_intelligence.py`) powered by Google Gemini (`gemini-3.5-flash-lite` primary, `gemini-3.1-flash-lite` secondary fallback) with Indian numbering formatting and 1-click Purchase Order (PO) dispatch for festival stock-up recommendations.
6. **Multi-Tenant Cloud Backend** (`supabase/`) using Supabase Auth and PostgreSQL with Row-Level Security (`shop_id` tenant isolation) as the authoritative Single Source of Truth, alongside a local SQLite fallback (`data/supply_chain.db`).

---

## 2. End-to-End System Architecture

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│                            CLIENT PLATFORMS                                  │
├───────────────────────┬──────────────────────────┬───────────────────────────┤
│    Web & Mobile PWA   │       Native iOS         │      Native Android       │
│  stitch/index.html    │  SmartStock/             │  SmartStockAndroid/       │
│  Service Worker sw.js │  SwiftUI + WKWebView     │  Jetpack Compose WebView  │
│  qr.html installer    │  KeychainStore.swift     │  Android Keystore AES-GCM │
└───────────┬───────────┴────────────┬─────────────┴─────────────┬─────────────┘
            │                        │                           │
            ▼                        ▼                           ▼
┌──────────────────────────────────────────────────────────────────────────────┐
│                     SHARED FRONTEND APPLICATION LAYER                        │
│  • 14 Screens (stitch/screens/01_signin.html ... 13_diagnostics.html)        │
│  • smartstock-bridge.js (Auth, Supabase Sync, POS, CRUD, Live Binding)       │
│  • migration-center.js  (Multi-file Import, Reconciliation & Export UI)      │
│  • editorial-shell.js & editorial-theme.css (Responsive Shell & Safe Areas)  │
└───────────┬────────────────────────────────────────────────────┬─────────────┘
            │ REST API (JSON / Bearer / API Key)                 │ Direct HTTPS Sync
            ▼                                                    ▼
┌─────────────────────────────────────┐        ┌───────────────────────────────┐
│        FastAPI Backend (app/)       │        │       Supabase Cloud          │
│  • app/main.py (40+ Endpoints)      │◄──────►│  Project: txpvoqdecsjpmklelxdb│
│  • app/auth.py & app/db.py          │        │  • Supabase Auth (auth.users) │
│  • ML Pipeline (RF, HW, K-Means)    │        │  • 14 PostgreSQL Tables       │
│  • Gemini Router & AI Advisor       │        │  • Row-Level Security (RLS)   │
│  • Import Engine & Anomaly Scanner  │        │  • Realtime Channels          │
└─────────────────────────────────────┘        └───────────────────────────────┘
```

### Dual-Mode Connectivity
- **Web / LAN Mode:** Frontend communicates with the FastAPI backend (`app/main.py`) and Supabase Cloud.
- **Standalone Mobile Mode (`IS_MOBILE_STANDALONE = true`):** iOS and Android apps bundle the entire `stitch/` web application locally (`SmartStock/stitch/` and `SmartStockAndroid/app/src/main/assets/stitch/`), inject platform configuration (`window.__SMARTSTOCK_CONFIG__`), store auth tokens exclusively in native Keychain / Android Keystore (zero `sb-*` keys in `localStorage`), and synchronize directly with Supabase Cloud over HTTPS.

---

## 3. Complete Technology Stack

| Layer | Technology / Library | Purpose / Configuration |
| :--- | :--- | :--- |
| **Language (Backend)** | Python 3 | Core backend, ML training, data engineering, tests |
| **Web Framework** | `fastapi>=0.110.0`, `uvicorn[standard]>=0.28.0` | Asynchronous REST API & static file serving |
| **Validation** | `pydantic>=2.6.0`, `eval-type-backport>=0.2.0` | Request/response schema validation (`app/schemas.py`) |
| **Data Processing** | `pandas>=2.1.0`, `numpy>=1.26.0` | Time-series prep, lag/rolling features, CSV/XLSX parsing |
| **ML & Statistics** | `scikit-learn>=1.4.0`, `statsmodels>=0.14.0`, `scipy>=1.11.0`, `joblib>=1.3.0` | Random Forest, Holt-Winters, K-Means, Silhouette, Z-score/IQR, Normal PPF |
| **HTTP Client** | `httpx>=0.27.0` | Async calls to Supabase & Gemini APIs |
| **Cloud & DB Drivers** | `supabase>=2.3.0`, `pg8000>=1.31.0`, `sqlite3` | Supabase Cloud sync + local SQLite (`data/supply_chain.db`) |
| **AI / LLM** | Google Gemini API (`gemini_router.py`) | Primary `gemini-3.5-flash-lite`, Secondary `gemini-3.1-flash-lite` |
| **Frontend** | HTML5, Vanilla JS, CSS3 | 14 Stitch screens, bridge, migration center, PWA (`sw.js`) |
| **iOS Native** | Swift, SwiftUI, `WebKit` (`WKWebView`), `Network` (`NWPathMonitor`), `Security` (`KeychainStore`) | Native iOS wrapper (`SmartStock.xcodeproj`), ATS HTTPS-only |
| **Android Native** | Kotlin, Jetpack Compose, `android.webkit.WebView`, `java.security.KeyStore` (AES-GCM), Gradle 9.1.0, AGP 9.0.1 | Native Android wrapper (`SmartStockAndroid/`), `compileSdk 36`, `targetSdk 36`, `minSdk 24` |
| **Testing & Linting** | `pytest>=8.0.0`, `pytest-cov>=4.1.0`, `ruff>=0.3.0`, `@playwright/test ^1.50.0`, `node --test` | Python unit/integration, JS unit tests, Playwright E2E |
| **Containerization** | `Dockerfile`, `Makefile` | Reproducible containerized deployment |

---

## 4. Dataset, Feature Engineering & Data Clustering

### 4.1 Historical Benchmark Dataset (`data/raw/train.csv` → `data/supply_chain.db`)
- **Total Rows:** `913,000` daily sales records (`TOTAL_EXPECTED_ROWS = 913_000`)
- **Date Range:** `2013-01-01` to `2017-12-31` (5 full years; `LAST_DATA_DATE = "2017-12-31"`)
- **Entity Dimensions:** `10` stores (`store` 1–10) × `50` items (`item` 1–50) = **`500` unique SKUs** (`S01-I01` through `S10-I50`)
- **Chronological Train/Test Split:**
  - **Training Window:** `2013-01-01` to `2017-10-01` (`TRAIN_END = "2017-10-01"`)
  - **Testing Window:** `2017-10-02` to `2017-12-31` (`TEST_START = "2017-10-02"`, `TEST_END = "2017-12-31"`, 91 days)
- **Local Store Sample / Import Benchmark:** 90-day Kirana CSV dataset (`2,188` sales transactions, `30` products, `3,825` units, `₹3,12,339` revenue) plus sample datasets in the repo root (`smartstock_sample_28_products.csv`, `smartstock_inventory_20skus.csv`, `smartstock_sales_history_5000.csv`).

### 4.2 Feature Engineering (`app/services/features.py`)
19 strict lookahead-safe features (`FEATURE_COLUMNS`) computed per `(store, item)` series using `.shift(1)` on `sales_clean`:
- **Identifiers:** `store`, `item`
- **Calendar Features (5):** `dow` (day of week), `month`, `day_of_month`, `week_of_year` (ISO week), `is_weekend` (`dow in [5, 6]`)
- **Lag Features (7):** `lag_1`, `lag_2`, `lag_3`, `lag_7`, `lag_14`, `lag_21`, `lag_28`
- **Rolling Statistics (5):** `roll_mean_7`, `roll_mean_14`, `roll_mean_28`, `roll_std_7`, `roll_std_28`

### 4.3 Data Clustering & SKU Segmentation (`app/services/segmentation.py`)
SmartStock segments SKUs using a 3-part pipeline: **ABC Classification**, **XYZ Classification**, and **K-Means Clustering** (stored in `artifacts/segments.json`).

#### A. Per-SKU Features (`compute_sku_features`)
- `mean_daily`: Mean daily `sales_clean`
- `log_mean_daily`: `log1p(mean_daily)`
- `cv`: Coefficient of variation = `std(ddof=1) / mean_daily`
- `seasonality_amp`: `(max weekday mean - min weekday mean) / mean_daily`

#### B. K-Means Data Clustering (`run_segmentation`)
- **Search Range:** `k ∈ {2, 3, 4, 5, 6}` (`KMEANS_K_RANGE = range(2, 7)`), `n_init = 20`, `random_state = 42`, standardized via `StandardScaler`, evaluated with Euclidean Silhouette Score (`SILHOUETTE_TARGET = 0.50`).
- **Primary Feature Set:** `["log_mean_daily", "cv", "seasonality_amp"]`
  - Silhouette scores: `k=2: 0.4325`, `k=3: 0.3394`, `k=4: 0.3539`, `k=5: 0.3191`, `k=6: 0.3254` (below `0.50` target).
- **Fallback Feature Set (triggered automatically when primary < 0.50):** `["log_mean_daily", "cv"]`
  - Silhouette scores: `k=2: 0.5847`, `k=3: 0.5349`, `k=4: 0.5123`, `k=5: 0.4994`, `k=6: 0.4945`.
- **Selected Clustering Result:**
  - **Chosen `k`:** `2` (`feature_set = "fallback"`)
  - **Best Silhouette Score:** **`0.5847`** (exceeds `0.50` target, `passed = true`)
  - **Cluster Sizes (500 SKUs total):**
    - **Cluster 0:** `298` SKUs
    - **Cluster 1:** `202` SKUs

#### C. ABC / XYZ & Business Tier Matrix
- **ABC Volume Share:** `A` (cumulative share ≤ `80%`), `B` (≤ `95%`), `C` (remainder).
  - *Observed Counts:* `A = 364`, `B = 96`, `C = 40`.
- **XYZ Volatility (`classify_xyz`):** Fixed thresholds (`X: cv ≤ 0.50`, `Y: 0.50 < cv ≤ 1.00`, `Z: cv > 1.00`) with automatic **Tertile Fallback** if `> 90%` of SKUs fall into a single class (`XYZ_TERTILE_IMBALANCE_THRESHOLD = 0.90`).
  - *Observed Method:* `tertile` → `X = 167`, `Y = 166`, `Z = 167`.
- **3×3 Strategic Tier Mapping (`TIER_MAPPING`):**
  - **Strategic (`332` SKUs):** `AX`, `AY`, `BX`
  - **Core (`33` SKUs):** `AZ`, `BY`, `CX`
  - **Tail (`135` SKUs):** `BZ`, `CY`, `CZ`

---

## 5. ML Models, Anomaly Detection & Inventory Optimization

All verified metrics below are recorded in `artifacts/metrics.json`.

### 5.1 Demand Forecasting (`app/services/forecasting.py`)
Models evaluated across **Daily** and **Weekly** horizons (`horizon_days` 1–28):
- **Baselines:** `naive`, `seasonal_naive`
- **Holt-Winters Exponential Smoothing (`holt_winters`)** — Selected as `best_model`
- **Random Forest Regressor (`random_forest`)** — `n_estimators=100`, `max_depth=12`, `min_samples_leaf=20`, `max_features=0.5`, `random_state=42`, persisted at `artifacts/rf_model.joblib` (size cap `MAX_MODEL_SIZE_MB = 60`, fallback `60` estimators).

| Granularity | Model | RMSE | MAE |
| :--- | :--- | :---: | :---: |
| **Daily** | Naive | `6.454` | `5.127` |
| **Daily** | Seasonal Naive | `6.391` | `5.074` |
| **Daily** | **Holt-Winters (Best)** | **`4.635`** | **`3.682`** |
| **Daily** | Random Forest | `4.696` | `3.736` |
| **Weekly** | Naive | `33.892` | `27.295` |
| **Weekly** | Seasonal Naive | `17.474` | `13.875` |
| **Weekly** | **Holt-Winters (Best)** | **`12.450`** | **`10.099`** |
| **Weekly** | Random Forest | `13.653` | `11.168` |

- **Holt-Winters Improvement vs. Naive:** `28.18%` RMSE improvement, `28.18%` MAE improvement.
- **Holt-Winters Improvement vs. Seasonal Naive:** `27.48%` RMSE improvement, `27.43%` MAE improvement.

### 5.2 Anomaly Detection (`app/services/anomaly.py`)
- **Thresholds:** Z-Score (`ANOMALY_Z_THRESHOLD = 3.0`) and Interquartile Range (`ANOMALY_IQR_MULTIPLIER = 1.5`).
- **Synthetic Spike Injection Validation (`INJECTION_RATE = 0.01`, multiplier `2.5x–5.0x`):**
  - `injected_count`: `9,129`
  - `true_positives`: `9,111`, `false_positives`: `6,633`, `false_negatives`: `18`
  - **Recall:** **`0.998` (99.8%)**, **Precision:** `0.5787`, **False Positive Rate:** `0.0073` (`passed = true`).

### 5.3 Safety Stock & Replenishment Decision Engine (`safety_stock.py`, `rules.py`, `decision.py`)
- **Service Levels by ABC Class (`DEFAULT_SERVICE_LEVELS`):**
  - `A`: `98%` (`0.98`) | `B`: `95%` (`0.95`) | `C`: `90%` (`0.90`)
- **Formulas:**
  - Inverse Normal Z-value: $Z = \Phi^{-1}(\text{service\_level})$ via `scipy.stats.norm.ppf`
  - Standard Safety Stock: $SS = \lceil Z \cdot \sigma_d \cdot \sqrt{L} \rceil$
  - Extended Safety Stock (with lead-time variability $\sigma_L$): $SS_{\text{ext}} = \lceil Z \cdot \sqrt{L \cdot \sigma_d^2 + \bar{d}^2 \cdot \sigma_L^2} \rceil$
  - Reorder Point: $ROP = \text{Lead-Time Demand} + SS$
- **Priority-Ordered Business Rules (`app/services/rules.py`):**
  1. **`R1_EXPEDITE` (`EXPEDITE_SHIPMENT`):** `inventory_position <= ROP` AND `on_order > 0` AND `days_of_cover < lead_time_days`
  2. **`R2_REORDER` (`REORDER_NOW`):** `inventory_position <= ROP`
  3. **`R3_HOLD` (`HOLD_STOCK`):** Otherwise
- **Policy Simulation Results (`app/services/simulation.py`, `artifacts/metrics.json`):**
  - **Static Policy:** `1,351` stockout days, `98.08%` fill rate, `242.63` mean on-hand
  - **Dynamic Policy:** `621` stockout days, `99.18%` fill rate, `262.08` mean on-hand
  - **Impact:** **`54.03%` reduction in stockout days** (`stockout_days_reduction = 0.5403`) across `1,386,097` total demand units.

---

## 6. Generative AI Store Advisor (`gemini_router.py` & `assistant_intelligence.py`)

- **Model Routing (`app/services/gemini_router.py` & `data/gemini_model_status.json`):**
  - Primary model: `gemini-3.5-flash-lite`
  - Secondary fallback model: `gemini-3.1-flash-lite`
  - Tracks per-model availability, daily disable flags, cooldown windows, failure counts, and `retry_delay_seconds = 15.0`.
- **Store Advisor Capabilities (`app/services/assistant_intelligence.py`):**
  - Tenant-isolated natural language Q&A grounded in live shop inventory, sales, and forecasts.
  - **Indian Numbering Formatting:** Currency and metrics formatted in `₹` with Lakh/Crore grouping.
  - **Festival Stock-Up Recommendations:** Dedicated daily festival stock-up recommendation section with **1-click Purchase Order (PO) dispatch**.

---

## 7. Backend Architecture & Complete REST API (`app/main.py`)

### Core Modules
- `app/config.py`: Paths, ML hyperparameters, Gemini keys/models, Supabase URL/keys, rate limits (`RATE_LIMIT_AUTH_PER_MIN = 30`, `RATE_LIMIT_AI_PER_MIN = 20`), CORS allowlist.
- `app/auth.py`: User registration, login, logout, session tokens, and Supabase Auth synchronization.
- `app/db.py`: SQLite schema initialization & persistence (12 tables: `sales`, `sku_master`, `app_users`, `app_products`, `app_purchase_orders`, `app_sales`, `app_sessions`, `app_suppliers`, `app_customers`, `app_inventory_movements`, `app_anomalies`, `app_import_batches`).
- `app/services/import_engine.py`: Multi-file CSV/XLSX analyzer, validator, transactional committer (with auto-SKU creation from historical sales), and batch rollback.
- `app/services/supabase_service.py`: Supabase REST/client synchronization and multi-tenant CRUD.

### Complete API Endpoint Map (`app/main.py`)
| Category | Method & Path | Purpose |
| :--- | :--- | :--- |
| **System & ML** | `GET /health` | Health status, `last_data_date`, `models_loaded` |
| | `GET /skus`, `GET /skus/{store}/{item}` | Benchmark SKU master records (API-key protected) |
| | `POST /forecast` | Benchmark SKU demand forecast (`holt_winters`, `random_forest`, `best`) |
| | `GET /anomalies` | Benchmark anomaly records |
| | `POST /decision`, `POST /decision/batch` | Single or batch (up to 100) replenishment decisions |
| | `GET /segments/summary`, `GET /metrics` | Segmentation summary & model evaluation metrics |
| **Public / Shop** | `GET /api/v1/products`, `/insights`, `/purchase-orders`, `/shop` | Legacy/shop-level read endpoints |
| **Auth** | `POST /api/v1/auth/register`, `/login`, `/logout`, `GET /me` | Rate-limited authentication & session inspection |
| **Products** | `GET/POST /api/v1/user/products`, `PUT/DELETE .../products/{product_id}` | Tenant-isolated product CRUD |
| | `POST /api/v1/user/products/bulk-stock`, `/bulk-delete`, `/bulk-import` | Bulk inventory operations |
| | `POST /api/v1/user/inventory/reset` | Tenant inventory reset |
| **Purchase Orders** | `GET/POST /api/v1/user/purchase-orders` | List & create POs |
| | `PATCH .../purchase-orders/{po_id}/status`, `POST .../receive` | Update PO status & receive stock into inventory |
| **Suppliers** | `GET/POST /api/v1/user/suppliers`, `PUT/DELETE .../suppliers/{supplier_id}` | Supplier directory CRUD |
| **POS & Sales** | `POST/GET /api/v1/user/sales`, `GET /api/v1/user/sales/summary` | Record sales (with oversell guard & stock deduction), dated history, revenue & gross profit |
| **User ML & AI** | `GET /api/v1/user/segments`, `POST /api/v1/user/forecast` | Live store-specific segmentation & demand forecasting |
| | `POST /api/v1/ai/assistant` | Rate-limited Gemini Store Advisor |
| **Import & Export** | `POST /api/v1/user/import/analyze`, `/validate`, `/commit`, `/{batch_id}/rollback`, `GET /batches` | Multi-file Import & Reconciliation Center |
| | `GET /api/v1/user/anomalies`, `POST /api/v1/user/anomalies/scan` | Live store anomaly list & on-demand scan |
| | `GET /api/v1/user/export/{dataset}` | Business data export (CSV/XLSX) |

---

## 8. Frontend & PWA Architecture (`stitch/`)

### Core Scripts & Assets
- `stitch/index.html` — Entry shell & routing
- `stitch/smartstock-bridge.js` — Central client engine: Supabase Auth integration, Keychain/Keystore token bridge, serialized mutations, idempotency, direct Supabase CRUD/POS/PO/supplier sync, coalesced `bindLivePageData()`, and offline-vs-auth separation.
- `stitch/migration-center.js` — Intelligent multi-file CSV/XLSX import, column mapping, reconciliation, and export UI.
- `stitch/editorial-shell.js` & `stitch/editorial-theme.css` — Responsive navigation drawer, iOS safe-area insets, 44px+ mobile touch targets, and fixed bottom navigation.
- `stitch/sw.js` (`v2.10`+), `stitch/manifest.json`, `stitch/manifest.webmanifest` — PWA offline caching and installability.
- `stitch/qr.html` — QR code generator & iPhone "Add to Home Screen" installation guide.
- `stitch/assets/smartstock-logo.svg` — Vector brand logo.

### All 14 Frontend Screens (`stitch/screens/`)
1. `01_signin.html` — Sign In / Sign Up & Shop Onboarding
2. `02_overview.html` — Executive Dashboard (Daily Revenue, Gross Profit, Low-Stock Alerts, KPIs)
3. `03_inventory.html` — Inventory Catalog, Stock Adjustments, Bulk Actions & Import/Export
4. `04_forecasts.html` — Demand Forecasting Charts & SKU Predictions
5. `05_purchase_orders.html` — Purchase Order Management & Receiving
6. `05_replenishment.html` — Automated Replenishment Recommendations
7. `06_settings.html` — Store Profile, Preferences & Account Settings
8. `07_sales.html` — POS Billing, Dated Sales Recording & History
9. `08_anomalies.html` — Live Anomaly Scan & Spike/Drop Alerts
10. `09_segmentation.html` — ABC/XYZ Matrix & K-Means Cluster Explorer
11. `10_assistant.html` — AI Store Advisor & Daily Festival Stock-Up Recommendations
12. `11_analytics.html` — Revenue, Margin & Category Analytics
13. `12_suppliers.html` — Supplier Directory & Lead-Time Tracking
14. `13_diagnostics.html` — Developer Diagnostics, Cloud Telemetry & Sync Health

---

## 9. Database & Multi-Tenant Cloud Sync (`supabase/`)

### Supabase Cloud (`complete_setup.sql` & `migrations/`)
- `20261021_init_smartstock.sql` — Initial schema setup
- `20261130_smartstock_migration_center.sql` — Import batch tracking & reconciliation support
- `20261130_fix_auth_triggers_and_rls_isolation.sql` — Auth triggers & strict `shop_id` RLS isolation

**14 PostgreSQL Tables:**
1. `profiles`
2. `shops`
3. `shop_members`
4. `categories`
5. `suppliers`
6. `products`
7. `stock_movements`
8. `sales_transactions`
9. `sales_items`
10. `purchase_orders`
11. `purchase_order_items`
12. `inventory_insights`
13. `notifications`
14. `activity_logs`

---

## 10. Native Mobile Applications (iOS & Android)

### 10.1 iOS (`SmartStock/` & `SmartStock.xcodeproj`)
- **Version:** `2.11.0` (Build `11`) | **Bundle ID:** `in.sharmakirana.smartstock`
- `SmartStockApp.swift`: SwiftUI `@main` entry point.
- `ContentView.swift`: Hosts `WKWebView` loading bundled `stitch/` assets, injects `window.__SMARTSTOCK_CONFIG__` (`PLATFORM = 'ios'`, `IS_MOBILE_STANDALONE = true`), monitors connectivity via `NWPathMonitor`, handles `scenePhase` lifecycle, enforces navigation allowlist, and presents native JS alert/confirm dialogs.
- `KeychainStore.swift`: Persists Supabase session tokens in the iOS Keychain and exposes `window.SmartStockNativeKeychain`.
- `Info.plist`: Enforces App Transport Security (HTTPS-only) and portrait orientation.

### 10.2 Android (`SmartStockAndroid/`)
- **Version:** `2.11.0` (`versionCode = 11`) | **Application ID:** `in.sharmakirana.smartstock` | **Kotlin Namespace:** `com.sharmakirana.smartstock`
- **SDK:** `minSdk = 24`, `compileSdk = 36`, `targetSdk = 36`, Java 17 toolchain.
- `MainActivity.kt`: `ComponentActivity` mounting `SmartStockWebView()`.
- `ui/SmartStockWebView.kt`: Full-screen Jetpack Compose `AndroidView` wrapping `WebView` with:
  - Origin-gated config injection (`PLATFORM = 'android'`, `IS_MOBILE_STANDALONE = true`)
  - **Android Keystore AES-GCM** encrypted token storage (`KeyGenParameterSpec`, `KeyProperties.KEY_ALGORITHM_AES`)
  - `ConnectivityManager` network state monitoring & `BackHandler` web history navigation
  - `MIXED_CONTENT_NEVER_ALLOW` security policy
- **Deliverable APK:** `SmartStock.apk` (`SmartStockAndroid/app/build/outputs/apk/debug/app-debug.apk`).

---

## 11. Security & Data Isolation

1. **Tenant Isolation:** Every shop's data is scoped by `shop_id` in Supabase RLS policies and FastAPI user-scoped queries (`/api/v1/user/*`).
2. **Duplicate Signup Guard:** Handles Supabase's `identities = []` response to prevent duplicate account hijacking.
3. **Zero `localStorage` Token Leakage:** Native mobile builds store auth tokens solely in iOS Keychain / Android Keystore (verified: `0` `sb-*` keys in `localStorage`).
4. **Rate Limiting & Auth:** Sliding-window rate limiters on auth (`30/min`) and AI (`20/min`) endpoints; optional `API_KEY` header guard on benchmark ML endpoints; restricted `ALLOWED_ORIGINS` CORS policy.
5. **Strict Transport Security:** iOS ATS HTTPS-only and Android `MIXED_CONTENT_NEVER_ALLOW` for cloud endpoints.

---

## 12. Testing & Verification

### Automated Test Suites (`tests/`)
- **Python (`pytest`):**
  - Core ML & Rules: `test_anomaly.py`, `test_forecasting.py`, `test_rules.py`, `test_safety_stock.py`, `test_segmentation.py`, `test_simulation.py`
  - API & Security: `test_api.py`, `test_security_phase1.py`, `test_phase2_backend.py`, `test_closure_audit.py`, `test_tenant_isolation_ai.py`
  - Business Logic & AI: `test_gemini_integration.py`, `test_forecasting_and_segmentation.py`, `test_formatting_and_advisor.py`, `test_import_center_and_audit.py`, `test_persistence_and_forecasting.py`, `test_six_persistence_scenarios.py`, `test_mandatory_suite.py`, `test_priority_8_battery.py`, `test_retail_server.py`
- **Node.js Unit Tests:** `tests/retail_frontend.test.cjs` (`npm run test:unit`)
- **Playwright E2E (`tests/e2e/`):**
  - `smartstock.spec.js`, `forecasting_segmentation.spec.cjs`, `formatting_and_advisor.spec.cjs`, `tenant_isolation_browser.spec.cjs`, `capture_screenshots.spec.cjs`

### Build & Run Commands
```bash
# 1. Start FastAPI Backend
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# 2. Run Python Tests & Linter
pytest
ruff check .

# 3. Run Frontend Unit & Playwright E2E Tests
npm run test:unit
npm run test:e2e

# 4. Build iOS App
xcodebuild -project SmartStock.xcodeproj -scheme SmartStock -destination "generic/platform=iOS" build

# 5. Build Android Debug APK
cd SmartStockAndroid && ./gradlew assembleDebug
```

---

## 13. Index of Supporting Project Reports

For granular phase-by-phase audit logs and academic proofs, refer to:
- **Audits & Specs:** `AUDIT_REPORT.md`, `PRD.md`, `progress.txt`, `RECOVERY.md`
- **Phase 2:** `PHASE2_DESIGN_SPEC.md`, `PHASE2_IMPLEMENTATION_REPORT.md`, `PHASE2_FEATURE_UI_MATRIX.md`, `PHASE2_SHOPKEEPER_WORKFLOW_REPORT.md`, `PHASE2_FINAL_ACCEPTANCE_REPORT.md`, `PHASE2_FINAL_TECHNICAL_SIGNOFF.md`
- **Phase 3 (ML & Validation):** `PHASE3_DATASET_DOCUMENTATION.md`, `PHASE3_ALGORITHM_DOCUMENTATION.md`, `PHASE3_MATHEMATICAL_VERIFICATION.md`, `PHASE3_MODEL_VALIDATION_REPORT.md`, `PHASE3_EXPERIMENTAL_RESULTS.md`, `PHASE3_FINAL_PROJECT_REPORT.md`
- **AI & Feature Reports:** `GEMINI_INTEGRATION_REPORT.md`, `SMARTSTOCK_AI_ASSISTANT_AUDIT.md`, `SMARTSTOCK_AI_TENANT_ISOLATION_AUDIT.md`, `SMARTSTOCK_FORECASTING_AND_SEGMENTATION_FIX_REPORT.md`, `SMARTSTOCK_PRESENTATION_AND_STORE_ADVISOR_REPORT.md`
