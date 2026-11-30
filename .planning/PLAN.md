# Implementation Plan: Data Persistence, Sales History & New Product Forecasting Fix

## Wave 1: Backend User-Catalog Forecasting (`app/main.py` + `app/schemas.py`)
- Define `UserForecastRequest` schema (`product_id: str`, `horizon: int = 14`, `model: str = "best"`).
- Implement `POST /api/v1/user/forecast`:
  - Strictly scoped to `current_user["email"]`.
  - Queries `app_products` and `app_sales` for the specific product.
  - Builds genuine daily series from `first_sale_date` to `today` (only genuine recorded sales).
  - Applies data-sufficiency rules:
    - `< 7` days span or `< 3` active sale days or `0` units -> `status: "insufficient_history"`, `forecast: []`, message `"Not enough sales history yet. Start recording sales to build your demand forecast."`.
    - `7 <= span < 14` days (and `>= 3` active days) -> `status: "preliminary"`, `is_preliminary: true`, uses seasonal naive / damped moving average (`forecast_seasonal_naive`), clearly labeled.
    - `span >= 14` days -> uses Holt-Winters (`fit_predict_holt_winters`) or Random Forest (`RandomForestRegressor` with lag/calendar features) depending on `model` and data length, returning `status: "ready"`, `is_preliminary: false`.
    - Handles irregular / zero-variance / sparse series transparently.

## Wave 2: Frontend Persistence & Atomic Sync (`stitch/smartstock-bridge.js`)
- Add `syncSales()` to fetch `GET /api/v1/user/sales`, normalize records, update `smartstock_sales_<email>` and `smartstock_revenue_<email>`.
- Ensure `signIn()` and `bindLivePageData()` hydrate sales from backend.
- Ensure `getRevenue()` reconciles with `getSales()` if cached revenue is missing.
- Make `updateStock()` await `POST /api/v1/user/sales` (with `idempotency_key`) before updating local state, and sync `delta > 0` via `PUT /api/v1/user/products/{id}`.
- Fix `renderDemandVelocity()` to show empty state when `allSales.length === 0`.

## Wave 3: Forecasting UI (`stitch/screens/04_forecasts.html`)
- Route `catalog` mode to `POST /api/v1/user/forecast`.
- Remove `buildLocalDeterministicSeries()` fallback for real catalog SKUs.
- Display exact insufficient-history message and zeroed Order Calculator when insufficient data; display preliminary badge and limitation note when preliminary.

## Wave 4-7: Sync, E2E Acceptance Scenarios (A-F), CodeRabbit Gate, Report
- Sync `stitch/` to `SmartStock/stitch/`.
- Restart backend cleanly and run automated E2E tests covering Scenarios A, B, C, D, E, F.
- Run CodeRabbit review subagent and remediate any findings.
