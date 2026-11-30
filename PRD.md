# PRD: Data Persistence, Sales History & New Product Forecasting Fix

## 1. Root Causes Identified
1. **Sales History Disappearing After Logout/Login**:
   - `SmartStock.getSales()` and `SmartStock.getRevenue()` in `stitch/smartstock-bridge.js` read exclusively from `localStorage`, which is wiped by `purgeAllTenantData()` on `signOut()` and `signIn()`.
   - The frontend never called `GET /api/v1/user/sales` to hydrate persisted sales from SQLite (`app_sales`) after login or page load.
   - `SmartStock.updateStock()` fired `POST /api/v1/user/sales` without `await`, without checking `!resp.ok`, and without generating a default `idempotency_key`; positive stock adjustments (`delta > 0`) were not synced to `PUT /api/v1/user/products/{id}`.
2. **Fake Demand Forecasts for New Shops & New Products**:
   - `stitch/screens/04_forecasts.html` (`loadForecastData`) had no backend user-catalog forecasting endpoint; in `catalog` mode it fell through to `buildLocalDeterministicSeries()` which fabricated 14 days of synthetic history and predictions using `Math.sin()` and `reorder_point / 4`.
   - `SmartStock.renderDemandVelocity()` in `stitch/smartstock-bridge.js` fabricated predicted demand bars (`5% of stock_on_hand`) even when `allSales.length === 0`.

## 2. Solution Architecture
### A. Backend (`app/main.py`)
- Add `POST /api/v1/user/forecast` authenticated endpoint strictly scoped to `current_user["email"]`:
  - Queries `app_products WHERE id = ? AND user_email = ?` and `app_sales WHERE user_email = ? AND (product_id = ? OR LOWER(product_name) = LOWER(?)) ORDER BY timestamp ASC`.
  - Aggregates genuine daily unit sales from first sale date to today (zero-filling only days between first sale and today).
  - If 0 sales or `< 7` days of observation span / `< 3` active sale days: returns `status: "insufficient_history"`, `has_sufficient_data: false`, `forecast: []`, and message `"Not enough sales history yet. Start recording sales to build your demand forecast."`.
  - If `7 <= observed_days < 14` (and >= 3 active sale days): returns `status: "preliminary"`, `is_preliminary: true`, using `forecast_seasonal_naive` / damped average from `app/services/forecasting.py`, clearly labeled with limitations.
  - If `observed_days >= 14`: runs `fit_predict_holt_winters` or `RandomForestRegressor` (via `app/services/forecasting.py` / `features.py`) on genuine store history, returning `status: "ready"`, `is_preliminary: false`.
  - If data is irregular or all-zero in recent window, explains the limitation instead of inventing demand.

### B. Frontend Persistence & Sync (`stitch/smartstock-bridge.js`)
- Add `syncSales()` calling `GET /api/v1/user/sales` (scoped by bearer token), normalizing records, caching in user-scoped `localStorage`, and reconciling `smartstock_revenue` strictly from persisted sales.
- Call `await this.syncSales()` during `signIn()`, `bindLivePageData()` (initial hydration per page load), and after POS/stock mutations.
- Make `getRevenue()` compute from `getSales()` if `smartstock_revenue` is unhydrated, guaranteeing ledger reconciliation.
- Make `updateStock()` `await` `POST /api/v1/user/sales` (with auto-generated `idempotency_key`) BEFORE mutating local state when authenticated; abort/rollback if server rejects; sync `delta > 0` via `PUT /api/v1/user/products/{id}`.
- In `renderDemandVelocity()`, if `allSales.length === 0`, show empty-state message instead of synthetic 5% stock fallback.

### C. Forecasting UI (`stitch/screens/04_forecasts.html`)
- In `catalog` mode, call `POST /api/v1/user/forecast` for the selected product.
- Never call `buildLocalDeterministicSeries()` for real store catalog products.
- Render clear insufficient-history state (`"Not enough sales history yet. Start recording sales to build your demand forecast."`), zero out horizon demand in the Order Calculator when insufficient, and show clear Preliminary Forecast badge & limitations when `is_preliminary === true`.

## 3. Database Safety
- Verified online SQLite backup created at `data/supply_chain_backup_20261130_persistence_fix.db` (`PRAGMA integrity_check;` = `ok`).
- Zero schema drops, zero truncations, zero account resets.
