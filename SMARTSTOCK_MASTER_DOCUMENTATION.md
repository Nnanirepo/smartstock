# SmartStock — Complete System Documentation

**SmartStock** is a multi-platform, AI-powered retail inventory, demand forecasting, POS/sales, and supply-chain management platform built for Kirana and retail stores. It runs across **Web / PWA**, **iOS**, and **Android**, backed by **FastAPI**, **Python ML/AI services**, **Google Gemini**, and **Supabase** as the cloud database and authentication provider.

---

## 1. System Architecture

```text
┌─────────────────────────────────────────────────────────────────────────┐
│                          CLIENT PLATFORMS                               │
├──────────────────────┬──────────────────────┬───────────────────────────┤
│   Web & Mobile PWA   │     Native iOS       │      Native Android       │
│  (stitch/ + sw.js)   │ (SmartStock/ v2.11)  │ (SmartStockAndroid/ v2.11)│
│  Vercel-ready / LAN  │ SwiftUI + WKWebView  │ Jetpack Compose + WebView │
│                      │ + KeychainStore      │ + Android Keystore        │
└──────────┬───────────┴──────────┬───────────┴─────────────┬─────────────┘
           │                      │                         │
           ▼                      ▼                         ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                    SHARED FRONTEND BRIDGE & UI                          │
│         stitch/smartstock-bridge.js + stitch/migration-center.js        │
│         stitch/editorial-shell.js   + stitch/editorial-theme.css        │
└──────────┬────────────────────────────────────────────────┬─────────────┘
           │ REST API (Auth, AI, Import, Forecasting)       │ Direct Cloud Sync & Auth
           ▼                                                ▼
┌──────────────────────────────┐               ┌──────────────────────────┐
│     FastAPI Backend (app/)   │               │    Supabase Cloud        │
│  Python 3 + ML + Gemini AI   │◄─────────────►│  (txpvoqdecsjpmklelxdb)  │
│  SQLite fallback / Sync      │               │  Auth + Postgres + RLS   │
└──────────────────────────────┘               └──────────────────────────┘
```

---

## 2. Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Backend API** | Python, FastAPI (`>=0.110.0`), Uvicorn, Pydantic (`>=2.6.0`), HTTPX |
| **Data & ML / AI** | Pandas, NumPy, SciPy, scikit-learn, Statsmodels, Joblib, Google Gemini (`gemini_router.py`) |
| **Database & Auth** | Supabase (`supabase>=2.3.0`, `pg8000>=1.31.0`), PostgreSQL with Row-Level Security (RLS), SQLite (`app/db.py` local fallback) |
| **Web / PWA Frontend** | HTML5, Vanilla JS (`smartstock-bridge.js`, `migration-center.js`, `editorial-shell.js`), CSS (`editorial-theme.css`), Service Worker (`sw.js`), Web Manifest |
| **iOS App** | Swift / SwiftUI, `WKWebView`, `NWPathMonitor`, `KeychainStore.swift`, Xcode (`SmartStock.xcodeproj`), Version `2.11.0` |
| **Android App** | Kotlin, Jetpack Compose, Android `WebView`, Android Keystore AES-GCM encrypted token storage, Gradle 9.1.0 / AGP 9.0.1, `compileSdk 36`, `minSdk 24`, Version `2.11.0` (`versionCode 11`) |
| **Testing & Quality** | `pytest`, `pytest-cov`, `ruff`, Node.js test runner (`node --test`), Playwright (`@playwright/test ^1.50.0`) |

---

## 3. Repository Structure

### Backend (`app/`)
- `app/main.py` — Main FastAPI application, REST API endpoints, auth routes, inventory, sales, forecasting, purchase orders, AI assistant, import/export, and diagnostics.
- `app/auth.py` — Authentication, session management, and Supabase Auth synchronization.
- `app/config.py` — Environment configuration (`.env`, API keys, Supabase project config).
- `app/db.py` — Local database layer and schema management.
- `app/schemas.py` — Pydantic request/response schemas.

### Backend Services (`app/services/`)
- `forecasting.py` — Demand forecasting models based on historical store sales.
- `segmentation.py` — ABC/XYZ inventory segmentation.
- `safety_stock.py` — Safety stock and reorder point calculations.
- `decision.py` — Replenishment and stock decision logic.
- `rules.py` — Business rules engine for stock alerts and thresholds.
- `anomaly.py` — Live anomaly detection across inventory and sales.
- `simulation.py` — Inventory & demand scenario simulation.
- `features.py` — Feature engineering for ML forecasting.
- `gemini_router.py` — Google Gemini AI routing and natural-language query handling.
- `assistant_intelligence.py` — Conversational store advisor, Indian numbering formatting, and daily festival stock-up recommendations with 1-click PO dispatch.
- `import_engine.py` — Intelligent multi-file CSV/XLSX import and historical sales reconciliation engine.
- `supabase_service.py` — Supabase cloud integration, multi-tenant data sync, and persistence.

### Frontend (`stitch/`)
- `stitch/index.html` — App entry point / router.
- `stitch/smartstock-bridge.js` — Core client-side data, auth, Supabase sync, and UI binding bridge.
- `stitch/migration-center.js` — Multi-file import/reconciliation center and export center.
- `stitch/editorial-shell.js` & `stitch/editorial-theme.css` — Shared responsive shell, mobile drawer, iOS safe areas, and fixed bottom navigation.
- `stitch/sw.js`, `stitch/manifest.json`, `stitch/manifest.webmanifest` — PWA offline caching and installability.
- `stitch/qr.html` — iPhone PWA installation helper and QR code generator.

#### Frontend Screens (`stitch/screens/`)
1. `01_signin.html` — Sign in / Sign up (Supabase Auth)
2. `02_overview.html` — Executive store dashboard (revenue, gross profit, KPIs, stock health)
3. `03_inventory.html` — Product catalog, stock levels, low-stock alerts, CRUD operations
4. `04_forecasts.html` — Demand forecasting & predictions
5. `05_purchase_orders.html` — Purchase order creation, tracking, and receiving
6. `05_replenishment.html` — Smart replenishment recommendations
7. `06_settings.html` — Shop settings, profile, and preferences
8. `07_sales.html` — POS / Sales recording, dated sales history, and stock deductions
9. `08_anomalies.html` — Live anomaly scan & alerts
10. `09_segmentation.html` — ABC/XYZ product segmentation
11. `10_assistant.html` — AI Store Advisor & Festival Stock-Up Assistant
12. `11_analytics.html` — Business analytics & reporting
13. `12_suppliers.html` — Supplier directory & management
14. `13_diagnostics.html` — Developer diagnostic dashboard & live cloud telemetry

### Mobile Native Wrappers
- **iOS (`SmartStock/` & `SmartStock.xcodeproj`)**
  - `SmartStock/SmartStockApp.swift` — SwiftUI app entry point.
  - `SmartStock/ContentView.swift` — Standalone `WKWebView` container with navigation allowlist, `NWPathMonitor`, `scenePhase` lifecycle, and alert handling.
  - `SmartStock/KeychainStore.swift` — Secure native iOS Keychain storage for auth tokens.
  - `SmartStock/Info.plist` — ATS HTTPS-only configuration and portrait orientation.
  - `SmartStock/stitch/` — Bundled web assets for native iOS execution.
- **Android (`SmartStockAndroid/`)**
  - `applicationId`: `in.sharmakirana.smartstock` (`namespace`: `com.sharmakirana.smartstock`)
  - `MainActivity.kt` — `ComponentActivity` hosting the Compose UI.
  - `ui/SmartStockWebView.kt` — Full-screen Jetpack Compose `WebView` with Android Keystore AES-GCM encrypted token storage, origin-gated config injection, lifecycle guards, and `MIXED_CONTENT_NEVER_ALLOW`.
  - `app/src/main/assets/stitch/` — Bundled web assets for native Android execution.
  - Prebuilt Debug APK: `SmartStock.apk` (also at `SmartStockAndroid/app/build/outputs/apk/debug/app-debug.apk`).

---

## 4. Database Schema (`supabase/complete_setup.sql`)

Hosted Supabase Project ID: `txpvoqdecsjpmklelxdb`

Core PostgreSQL tables with multi-tenant `shop_id` isolation and Row-Level Security (RLS):
- `profiles` — User profiles linked to Supabase Auth
- `shops` — Store metadata and settings
- `shop_members` — Multi-user shop membership & roles
- `categories` — Product categories
- `suppliers` — Supplier records
- `products` — SKU catalog, cost/selling price, stock on hand, reorder thresholds
- `stock_movements` — Audit trail of stock additions, deductions, and adjustments
- `sales_transactions` — Dated sales invoices and totals
- `sales_items` — Line items per sale transaction
- `purchase_orders` — Supplier purchase orders
- `purchase_order_items` — Line items per purchase order
- `inventory_insights` — Generated forecasts, alerts, and recommendations
- `notifications` — System and low-stock notifications
- `activity_logs` — Audit logs for user/system actions

---

## 5. Key Features & Capabilities

1. **Multi-Tenant Cloud Sync & Auth**: Shared Supabase Auth across Web, iOS, and Android, with native Keychain (iOS) and Keystore AES-GCM (Android) token storage and zero `localStorage` token leakage.
2. **Inventory & POS Sales**: Real-time stock deductions, overselling protection, dated sales history, daily revenue and gross profit calculations, and persistent deletions.
3. **Intelligent Import & Reconciliation Center**: Multi-file CSV/XLSX import supporting historical sales transactions, automatic SKU creation, and data reconciliation.
4. **AI Store Advisor & Festival Stock-Up**: Gemini-powered conversational assistant with a dedicated daily festival stock-up recommendation section and 1-click Purchase Order dispatch.
5. **Demand Forecasting & Analytics**: Live sales-driven demand forecasting, safety stock computation, ABC/XYZ segmentation, and anomaly detection.
6. **Full Business Export & Diagnostics**: CSV/XLSX exports for catalog, inventory, sales, purchases, suppliers, and anomalies, plus a live diagnostics screen (`13_diagnostics.html`).

---

## 6. Running & Testing

### Backend Server
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### Automated Tests
```bash
# Python unit & integration tests
pytest

# Frontend Node unit tests
npm run test:unit

# Playwright E2E tests
npm run test:e2e
```

### Mobile Builds
- **iOS**:
  ```bash
  xcodebuild -project SmartStock.xcodeproj -scheme SmartStock -destination "generic/platform=iOS" build
  ```
- **Android**:
  ```bash
  cd SmartStockAndroid && ./gradlew assembleDebug
  ```

---

## 7. Existing Detailed Reports in Repository

For deep-dive audits, mathematical proofs, and test logs, see the existing reports in the project root:
- **General & Architecture**: `README.md`, `AUDIT_REPORT.md`, `PRD.md`, `progress.txt`, `RECOVERY.md`
- **Phase 2 Reports**: `PHASE2_DESIGN_SPEC.md`, `PHASE2_IMPLEMENTATION_REPORT.md`, `PHASE2_FEATURE_UI_MATRIX.md`, `PHASE2_SHOPKEEPER_WORKFLOW_REPORT.md`, `PHASE2_FINAL_ACCEPTANCE_REPORT.md`, `PHASE2_FINAL_TECHNICAL_SIGNOFF.md`
- **Phase 3 (ML & Academic) Reports**: `PHASE3_ALGORITHM_DOCUMENTATION.md`, `PHASE3_DATASET_DOCUMENTATION.md`, `PHASE3_MATHEMATICAL_VERIFICATION.md`, `PHASE3_MODEL_VALIDATION_REPORT.md`, `PHASE3_EXPERIMENTAL_RESULTS.md`, `PHASE3_FINAL_PROJECT_REPORT.md`
- **AI, Sync & Feature Audits**: `GEMINI_INTEGRATION_REPORT.md`, `SMARTSTOCK_AI_ASSISTANT_AUDIT.md`, `SMARTSTOCK_AI_TENANT_ISOLATION_AUDIT.md`, `SMARTSTOCK_FORECASTING_AND_SEGMENTATION_FIX_REPORT.md`, `SMARTSTOCK_PRESENTATION_AND_STORE_ADVISOR_REPORT.md`
