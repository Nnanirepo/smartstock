# Plan: Demand Forecasting Net Replenishment Fix & Live SKU Segmentation Restoration

## 1. Goal
Fix the two real-world issues:
1. Demand Forecasting order quantity recommendation ignoring on-hand stock and incoming POs.
2. SKU Segmentation displaying synthetic benchmark dataset (`Store #5 · Item #9`) in Business Mode instead of the authenticated merchant's live catalog.
Ensure end-to-end data consistency across all screens while preserving tenant isolation, Gemini routing, and all Phase 1-3 deliverables.

## 2. Work Breakdown Waves

- [ ] **Wave 1: Demand Forecasting Net Replenishment Engine**
  - Trace `04_forecasts.html`, `smartstock-bridge.js`, and backend `/skus/{store}/{item}` / replenishment calculations.
  - Fix arithmetic:
    - `available_supply = current_sellable_stock + eligible_confirmed_incoming_stock`
    - `projected_ending_stock = available_supply - forecast_horizon_demand`
    - `net_recommended_order_qty = max(0, forecast_horizon_demand + safety_stock_target - available_supply)`
  - Integrate PO incoming quantity filtering:
    - Count only `approved`, `submitted`, `ordered` POs.
    - Exclude `draft`, `cancelled`, `closed`.
    - Handle partially received orders (`ordered_units - received_units`).
    - Disallow double-counting on received items.

- [ ] **Wave 2: Forecasting Order Calculator UI Polish**
  - In `04_forecasts.html`:
    - Display all 7 distinct metrics clearly: On-hand, Forecast demand, Incoming POs, Projected ending stock, Safety stock target, Net recommended order qty, Estimated cost.
    - When stock covers demand: show "Stock sufficient — no order recommended", set recommended qty to 0, cost to ₹0, and display clear explanation badge.
    - Prevent negative order quantities or invalid costs.

- [ ] **Wave 3: SKU Segmentation Live Store Catalog Engine**
  - In `09_segmentation.html`:
    - Implement Data Source Selector: `My Store Catalog` (default in Business view) vs `Benchmark Dataset` (default in Academic view).
    - In My Store Catalog mode:
      - Fetch live store products and sales transactions.
      - Calculate ABC classification based on sales revenue contribution.
      - Calculate XYZ classification based on daily sales volatility (CV = std / mean).
      - Compute K-Means clustering dynamically on live store features or clean fallback classification.
      - Render real product names (Floor Cleaner 1L, etc.) and categories.
      - Reconcile 3x3 matrix counts with table row count.
    - In Benchmark Dataset mode:
      - Preserve benchmark `/skus` dataset and academic evaluation graphs.

- [ ] **Wave 4: Cross-Screen Consistency & Synchronization**
  - Verify consistent stock on-hand, incoming quantities, and replenishment advice across:
    - `02_overview.html`
    - `03_inventory.html`
    - `04_forecasts.html`
    - `05_replenishment.html`
    - `05_purchase_orders.html`
    - `07_sales.html`
    - `09_segmentation.html`
    - `10_assistant.html`
  - Centralize inventory calculations in `smartstock-bridge.js`.

- [ ] **Wave 5: Verification & Automated Tests**
  - Python tests for net replenishment formula and live store segmentation.
  - End-to-end browser verification via Playwright for both scenarios.

- [ ] **Wave 6: CodeRabbit Quality & Security Review**
  - Invoke `code-reviewer` subagent and resolve any findings.

- [ ] **Wave 7: Documentation & Final Delivery**
  - Produce comprehensive `SMARTSTOCK_FORECASTING_AND_SEGMENTATION_FIX_REPORT.md`.
