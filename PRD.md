# PRD: Demand Forecasting Net Replenishment Fix & Live SKU Segmentation Restoration

## 1. Problem Statement
1. **Demand Forecasting Net Replenishment Bug**: The order calculator in `04_forecasts.html` recommends purchasing the entire forecast horizon demand regardless of available sellable stock on hand and incoming purchase orders. For instance, when on-hand stock is 55 units and 14-day demand is 50 units, it erroneously suggests ordering 50 units (₹6,600) instead of recognizing that demand is fully covered.
2. **SKU Segmentation Benchmark Bleed**: `09_segmentation.html` loads 500 rows from the synthetic benchmark `/skus` endpoint in Business Mode with synthetic names (`Store #5 · Item #9`) instead of analyzing the authenticated merchant's live product catalog and sales history.
3. **Cross-Screen Consistency**: Stock and replenishment recommendations must remain synchronized across Dashboard, Inventory, Forecasting, Replenishment, POs, and Smart Assistant without double-counting received purchase orders.

## 2. Personas & Use Cases
- **Retail Store Owner (Business Mode)**:
  - Wants accurate, cash-flow-protective purchase recommendations: only order what is actually needed after subtracting on-hand stock and confirmed incoming POs.
  - Wants to segment their actual store inventory (e.g., Aashirvaad Atta, Fortune Oil) into ABC-XYZ matrix and clusters based on real sales.
- **Academic Reviewer / Auditor (Academic Mode)**:
  - Can inspect the research benchmark dataset (`/skus`), view mathematical feature spaces, and review reproducible K-Means clustering and silhouette scores.

## 3. Functional Requirements
### A. Demand Forecasting Net Replenishment
1. `available_supply = current_sellable_stock + eligible_confirmed_incoming_stock`.
2. `projected_ending_stock = available_supply - forecast_horizon_demand`.
3. `net_recommended_order_qty = max(0, forecast_horizon_demand + safety_stock_target - available_supply)`.
4. Handle sufficient stock gracefully: show 0 recommended order quantity, ₹0 estimated cost, "Stock sufficient — no order recommended" badge, and disable auto-drafting unnecessary POs.
5. Account for PO lifecycle: Draft POs do not count as incoming; Approved/Ordered POs count as incoming; Received POs update physical inventory exactly once and drop from incoming; Cancelled/Closed POs are excluded.
6. Display clear arithmetic explanation to the user.

### B. Live SKU Segmentation Restoration
1. Provide an explicit Data Source Selector:
   - **My Store Catalog** (default in Business Mode)
   - **Benchmark Dataset** (default in Academic Mode)
2. In My Store Catalog mode:
   - Fetch authenticated store products and sales history.
   - Calculate live ABC (by revenue contribution) and XYZ (by coefficient of variation of daily demand).
   - Display real product names (Floor Cleaner 1L, etc.) and real categories.
   - Run K-Means clustering on live store features (demand volume, CV / variability).
   - Reconcile matrix counts and table rows exactly.
3. In Benchmark Dataset mode:
   - Preserve existing academic `/skus` benchmark data and evaluation metrics.
   - Clearly label provenance as "Benchmark Dataset".

### C. Cross-Screen Synchronization & Tenant Isolation
1. Centralize replenishment and inventory availability logic in `smartstock-bridge.js`.
2. Derive all store queries strictly from authenticated session token.
3. Invalidate caches on inventory transactions (sales, PO receipts).
