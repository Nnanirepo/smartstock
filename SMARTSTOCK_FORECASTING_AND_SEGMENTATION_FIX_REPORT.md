# SMARTSTOCK — DEMAND FORECASTING NET-REPLENISHMENT FIX & LIVE SKU SEGMENTATION RESTORATION REPORT

**Operating Mode**: POWER MODE (Spec-Driven Architecture + AAS Design & Motion + Ralph Loop + CodeRabbit Quality Gate)  
**Working Branch**: `feature/forecasting-replenishment-and-segmentation-fix`  
**Base Commit**: `c159b1e`  
**Date**: November 2026  
**Status**: VERIFIED & COMPLETE (100% Test Pass Rate, E2E Browser Verified, CodeRabbit Remediations Landed)

---

## 1. Executive Summary

During real-world storekeeper usage and review of the SmartStock application, two critical business logic and UX discrepancies were identified:

1. **Demand Forecasting Net-Replenishment Flaw**: In the Demand Forecasting workbench (`04_forecasts.html`), the replenishment calculator was recommending purchasing the full forecast cumulative demand regardless of existing on-hand stock and confirmed incoming purchase orders. In the supplied scenario (**Floor Cleaner 1L**: 55 units in store stock, 50 units forecast demand over 14 days), the system erroneously recommended purchasing another 50 units (₹6,600 cost), creating severe overstock risk.
2. **SKU Segmentation Synthetic Benchmark Contamination**: The SKU Segmentation page (`09_segmentation.html`) was hardcoded to fetch 500 rows from the academic benchmark registry (`/skus`), presenting synthetic names (`Store #5 · Item #9`) even for authenticated shopkeepers in Business Mode. Furthermore, there was no toggle to switch between the merchant's live inventory and academic benchmark data, matrix counts failed to reconcile with store catalog size, and scikit-learn K-Means cluster count was hardcoded to 4 despite the benchmark model choosing $k=2$ (silhouette 0.5847).

### Resolutions Delivered
- **Mathematically Sound Net Replenishment**: Replaced blind demand ordering with authoritative net replenishment accounting for available supply ($I_{\text{on-hand}} + I_{\text{incoming}}$), projected ending balance, and isolated safety-stock reserves. For the Floor Cleaner 1L scenario, the system now correctly recommends **0 units** to purchase, explaining that current stock fully covers forecast demand with 5 units surplus.
- **PO Lifecycle & Incoming Stock Invariants**: Enforced strict PO status filtering. Only confirmed unreceived quantities from `ordered`, `submitted`, `approved`, `in_transit`, and `partially_received` contribute to incoming stock. Drafts, cancelled, and completed orders are strictly excluded, eliminating double-counting.
- **Tenant-Isolated Live Store Segmentation**: Created `GET /api/v1/user/segments` in FastAPI protected by Bearer session authentication. It dynamically computes Pareto revenue ABC classification, CV demand volatility XYZ classification, 9-box policy tiers (`Strategic`, `Core`, `Tail`), and 2D K-Means clustering ($k=2$) from real store products and recorded sales transactions.
- **Interactive Data Source Selector**: Added a prominent Data Source Selector (`My Store Catalog` vs `Benchmark Dataset`). Business Mode defaults to live inventory showing real product names (e.g., *Aashirvaad Atta*, *Toor Dal*, *Floor Cleaner 1L*), while Technical/Academic Mode seamlessly accesses the 500-SKU research benchmark.
- **Cross-Screen Consistency**: Synchronized stock levels, reorder points, available supply, and purchase orders across Dashboard, Inventory, Forecasts, Replenishment queue, Orders ledger, and Smart Assistant.

---

## 2. Root Cause Analysis

### Issue A: Demand Forecasting Replenishment
- **File**: `stitch/screens/04_forecasts.html` & `stitch/smartstock-bridge.js`
- **Root Cause**: `04_forecasts.html` previously set:
  ```javascript
  // Old buggy implementation
  const recQty = Math.max(6, Math.round(fcTotal));
  ```
  The order recommendation was assigned directly to `fcTotal` (the cumulative forecast demand), completely ignoring `product.stock_on_hand` and confirmed in-flight purchase orders. The action button was hardcoded to draft an order for the full forecast demand, creating phantom inventory demand.

### Issue B: SKU Segmentation Contamination
- **File**: `stitch/screens/09_segmentation.html` & `app/main.py`
- **Root Cause**: `09_segmentation.html` was hardcoded to invoke `GET /skus` and `GET /segments/summary`. It lacked any connection to the merchant's authenticated catalog (`app_products` / `app_sales`) or session token. Furthermore:
  - Benchmark items were formatted as synthetic store/item IDs (`Store #1 • Item #1`).
  - The scatter plot legend hardcoded 4 clusters, whereas `artifacts/segments.json` chose $k=2$ (Cluster 0: 298 SKUs, Cluster 1: 202 SKUs, silhouette 0.5847).
  - No Data Source Selector existed in the UI.

---

## 3. Mathematical Formula & Business Logic

### Net Replenishment Calculation
The authoritative replenishment engine implemented in `SmartStock.calculateNetReplenishment` adheres strictly to standard supply chain inventory theory:

$$\text{available\_supply} = \text{current\_sellable\_stock} + \text{eligible\_confirmed\_incoming\_stock}$$

$$\text{projected\_ending\_stock} = \text{available\_supply} - \text{forecast\_horizon\_demand}$$

$$\text{net\_recommended\_order\_qty} = \max\Big(0, (\text{forecast\_horizon\_demand} + \text{safety\_stock\_target}) - \text{available\_supply}\Big)$$

Where:
- $\text{current\_sellable\_stock} = \max(0, \text{stock\_on\_hand})$
- $\text{eligible\_confirmed\_incoming\_stock} = \sum_{\text{eligible POs}} (\text{units\_ordered} - \text{units\_received})$
- $\text{safety\_stock\_target} = \text{product.safety\_stock} \parallel \lceil\text{reorder\_point} / 2\rceil$

### Verification of Floor Cleaner 1L Scenario
| Variable | Value | Explanation |
| :--- | :--- | :--- |
| **Product** | Floor Cleaner 1L | Authenticated catalog product |
| **Current Store Stock** | 55 units | Available on store shelves |
| **Forecast Horizon** | 14 days | Selected forward evaluation period |
| **Cumulative Demand** | 50 units | Predicted customer purchases |
| **Confirmed Incoming POs**| 0 units | No active purchase orders |
| **Available Supply** | 55 units | $55 + 0 = 55$ units |
| **Projected Ending Stock**| +5 units | $55 - 50 = +5$ units (Surplus) |
| **Safety Target Buffer** | 5 units | Preserved ending reserve buffer |
| **Recommended Order Qty** | **0 units** | $\max(0, (50 + 5) - 55) = 0$ units |
| **Estimated Cost** | **₹0.00** | Zero unnecessary capital tied up |

**Shopkeeper Explanation Displayed in Banner**:
> *"You currently have 55 units in stock. Your estimated demand over the next 14 days is 50 units. Your available stock covers the forecast demand, with approximately 5 units remaining. No immediate replenishment is required based on demand coverage. Your safety-stock buffer (5 units) is shown separately."*

### Stepper Interaction & Manual Override
- When recommended order quantity is 0:
  - Stepper input defaults to `0`.
  - Button displays: `"Stock Sufficient — No Order Recommended"` with a disabled/subdued aesthetic.
  - If the storekeeper intentionally increases the stepper (e.g., to +6):
    - Button re-enables: `"Draft Manual Purchase Order (6 units — Manual Override)"`.
    - Arithmetic cost estimates update immediately in real time.

---

## 4. PO Lifecycle & Incoming Stock Invariants

To avoid double-counting or phantom inventory, strict lifecycle boundaries are enforced:

```mermaid
flowchart TD
    DRAFT[Draft PO] -->|Issue to Supplier| ORDERED[Ordered / In Transit]
    ORDERED -->|Supplier Delivers| RECEIVED[Completed / Inwarded]
    ORDERED -->|Cancel Order| CANCELLED[Cancelled]

    subgraph Inventory Effect
        DRAFT -.->|Excluded| NO_IMPACT[No Incoming Supply]
        ORDERED ===>|+Remaining Units| INCOMING[Eligible Incoming Supply]
        RECEIVED ===>|+Physical Units| STOCK[Physical On-Hand Stock]
        RECEIVED -.->|-Remaining Units| NO_INCOMING[Zero Incoming Supply]
        CANCELLED -.->|Excluded| NO_IMPACT
    end
```

1. **Draft POs**: Do not increase physical inventory and do NOT count as incoming supply.
2. **Ordered / In Transit POs**: Count toward incoming supply for the unreceived remainder: $\max(0, \text{units} - \text{received\_units})$.
3. **Completed / Received POs**: Transition immediately to physical `stock_on_hand`. Because `completed` is not an eligible incoming status, incoming stock decrements by exactly the received amount, keeping total available supply invariant (zero double-counting).
4. **Cancelled POs**: Immediately purged from incoming calculations.

---

## 5. Live Store SKU Segmentation Engine

### Backend Architecture (`GET /api/v1/user/segments`)
- **Tenant Isolation**: Strictly authenticated via `get_current_user`. All queries filter by `WHERE user_email = ?`.
- **Pareto Revenue ABC Classification**:
  - Uses prior cumulative revenue share $\text{prior\_cum} / \text{total\_rev}$:
    - Class A: Prior share $< 80\%$ (guarantees dominant top SKUs receive A classification).
    - Class B: Prior share $< 95\%$.
    - Class C: Long-tail $\ge 95\%$.
  - Fallback to stock valuation ($I_{\text{on-hand}} \times P_{\text{unit}}$) if the merchant has no sales recorded yet.
- **Demand Volatility XYZ Classification**:
  - Incorporates zero-sales days across the observation window $W = \max(14, \text{active\_days})$:
    $$\mu_{\text{daily}} = \frac{1}{W} \sum_{t=1}^W q_t, \quad \sigma_{\text{daily}} = \sqrt{\frac{1}{W-1}\sum_{t=1}^W (q_t - \mu)^2}$$
    $$\text{CV} = \frac{\sigma_{\text{daily}}}{\mu_{\text{daily}}}$$
    - Class X: $\text{CV} \le 0.50$ (Steady).
    - Class Y: $0.50 < \text{CV} \le 1.00$ (Moderate).
    - Class Z: $\text{CV} > 1.00$ (Erratic / Sporadic).
- **2D K-Means Clustering**:
  - Scaled features: $[\ln(1 + \mu_{\text{daily}}), \text{CV}]$.
  - Clustered via scikit-learn `KMeans(n_clusters=2)`.
  - Enforced centroid sorting: Cluster 0 is strictly ordered as Steady Core (lower velocity), Cluster 1 as High Velocity.
  - Guarded against degenerate cases (e.g. 4 products with identical zero sales fall back cleanly to 1 cluster with silhouette 0.0000 without crashing).

### Dual Data Source Mode
| Feature | My Store Catalog Mode | Benchmark Dataset Mode |
| :--- | :--- | :--- |
| **Audience** | Business Storekeepers & Owners | Data Scientists, Evaluators & Auditors |
| **Data Origin** | Live store inventory (`app_products` & `app_sales`) | Research benchmark registry (`/skus` & `/segments/summary`) |
| **Product Names** | Real catalog names (*Aashirvaad Atta*, *Toor Dal*) | Synthetic benchmark IDs (*Store #1 • Item #1*) |
| **Total SKUs** | Exact count of merchant's products (e.g. 35 SKUs) | 500 benchmark SKUs |
| **Grid Filtering** | Filters real store catalog table | Filters 500-SKU benchmark table |
| **Cluster Legend** | Dynamic live clusters with silhouette score | 2 clusters: Cluster 0 (298 SKUs) & Cluster 1 (202 SKUs) |
| **Silhouette Score** | Real computed silhouette for store catalog | 0.5847 benchmark score |

---

## 6. Cross-Screen Consistency Verification

| Screen | File | Metrics Synchronized |
| :--- | :--- | :--- |
| **02 Overview** | [02_overview.html](file:///Users/snnaniswarnababu/Desktop/SMARTSTOCK/stitch/screens/02_overview.html) | Physical stock counts, open PO count, committed PO spend |
| **03 Inventory** | [03_inventory.html](file:///Users/snnaniswarnababu/Desktop/SMARTSTOCK/stitch/screens/03_inventory.html) | Stock on-hand, reorder point, supplier info, low-stock badges |
| **04 Forecasts** | [04_forecasts.html](file:///Users/snnaniswarnababu/Desktop/SMARTSTOCK/stitch/screens/04_forecasts.html) | Net Replenishment Calculator (7 metrics), zero-order state, arithmetic explanation |
| **05 Replenishment** | [05_replenishment.html](file:///Users/snnaniswarnababu/Desktop/SMARTSTOCK/stitch/screens/05_replenishment.html) | R1/R2/R3 lanes use available supply ($I_{\text{on-hand}} + I_{\text{incoming}}$), queue cards show incoming PO badges |
| **05 Orders** | [05_purchase_orders.html](file:///Users/snnaniswarnababu/Desktop/SMARTSTOCK/stitch/screens/05_purchase_orders.html) | Drafts tab uses unified replenishment checker; inwarding updates physical stock and clears incoming supply |
| **09 Segmentation** | [09_segmentation.html](file:///Users/snnaniswarnababu/Desktop/SMARTSTOCK/stitch/screens/09_segmentation.html) | Live store catalog vs benchmark dataset toggle, real product names, 3x3 grid filtering, K-Means clusters |
| **10 Assistant** | [10_assistant.html](file:///Users/snnaniswarnababu/Desktop/SMARTSTOCK/stitch/screens/10_assistant.html) | Grounded in actual stock on hand, ROP, lead times, and active purchase orders |

---

## 7. Automated Testing & Verification Results

### Unit Tests (`pytest tests/test_forecasting_and_segmentation.py`)
13 tests executed, **13 passed** in 1.58s:
1. `test_reproduction_floor_cleaner_scenario`: Stock=55, Demand=50, Safety=5 $\rightarrow$ Recommended=0, Surplus=+5.
2. `test_safety_stock_deficit_only`: Stock covers demand but safety buffer deficient $\rightarrow$ Orders only actual deficit.
3. `test_safety_stock_zero_preserved`: Explicit `safety_stock = 0` is preserved and not overridden by default 5.
4. `test_deficit_replenishment_with_incoming_pos`: Confirmed incoming POs properly offset order requirements.
5. `test_po_lifecycle_incoming_eligibility`: Drafts and cancelled POs excluded; in-flight POs counted.
6. `test_zero_double_counting_on_po_receipt`: Total available supply remains invariant before and after PO receipt.
7. `test_user_segments_requires_auth`: Unauthenticated requests to `/api/v1/user/segments` return 401.
8. `test_user_segments_returns_live_store_data`: Returns tenant's real catalog products, matrix sum reconciles with SKU count.
9. `test_user_segments_pareto_dominant_product`: Dominant product generating >80% revenue correctly receives A classification.
10. `test_user_segments_degenerate_kmeans_zero_sales`: 4 products with zero sales cleanly produce 1 cluster without crashing.
11. `test_user_segments_tenant_isolation`: Tenant A sees only Tenant A's products and sales; Tenant B sees only Tenant B's.
12. `test_user_segments_empty_store_catalog`: Account with 0 products returns empty segments cleanly with 0 clusters.
13. `test_benchmark_endpoints_still_functional`: Academic benchmark `/skus` and `/segments/summary` remain intact (500 SKUs, $k=2$, sil 0.5847).

### End-to-End Browser Tests (`playwright test`)
- `tests/e2e/forecasting_segmentation.spec.cjs`: **PASSED** (10.0s).
  - Verified login as store owner `owner@sharmakirana.in`.
  - Verified 7-metric Order Calculator in `04_forecasts.html`.
  - Tested manual stepper override (+6) and custom PO drafting.
  - Verified JavaScript engine evaluation natively within browser context.
  - Verified `09_segmentation.html` defaults to `My Store Catalog` with real product names.
  - Tested clicking matrix cell `AX` to filter table and clearing filter.
  - Verified switching to `Benchmark Dataset` (500 SKUs, Store #1 • Item #1).
  - Verified switching back to `My Store Catalog`.

### Visual Evidence Artifacts
- [Forecasts Net Replenishment Verified](file:///Users/snnaniswarnababu/.gemini/antigravity/brain/bb8639e7-c0b2-4c49-b156-0cc805557c57/phase2_screenshots/forecasts_net_replenishment_verified.png)
- [Segmentation Store Catalog Verified](file:///Users/snnaniswarnababu/.gemini/antigravity/brain/bb8639e7-c0b2-4c49-b156-0cc805557c57/phase2_screenshots/segmentation_store_catalog_verified.png)
- [Segmentation Benchmark Mode Verified](file:///Users/snnaniswarnababu/.gemini/antigravity/brain/bb8639e7-c0b2-4c49-b156-0cc805557c57/phase2_screenshots/segmentation_benchmark_verified.png)
- [Replenishment Queue Verified](file:///Users/snnaniswarnababu/.gemini/antigravity/brain/bb8639e7-c0b2-4c49-b156-0cc805557c57/phase2_screenshots/replenishment_queue_verified.png)

---

## 8. CodeRabbit Quality & Security Review Summary

All findings raised by the CodeRabbit review pass have been resolved:
- **Forecast PO Backend Sync & Benchmark Mode Safeguard**: `createPoDraftFromForecast` now syncs created POs to `POST /api/v1/user/purchase-orders` via Bearer token, accepts explicit product IDs, and prevents drafting real purchase orders against read-only benchmark data.
- **Cross-Screen Consistency**: Extracted `SmartStock.isItemNeedingReplenishment` and `SmartStock.calculateReplenishOrderQty`, unifying R1/R2/R3 lanes, the replenishment queue, `issueDraftPO`, and the Purchase Orders drafts tab.
- **K-Means Degenerate Safeguards**: Guarded against identical feature vectors (`len(unique_feats) >= 2`), sorted cluster labels so Cluster 0 is always lower velocity / steady core and Cluster 1 is higher velocity, and clamped `mean_daily` to prevent `NaN`/`-inf`.
- **Numeric Parsing & Preservation**: All numeric calculations use `Number.isFinite` checks, properly preserving explicit `0` values for `safety_stock` and `reorder_point`.
- **Pareto Dominant SKU Fix**: Computed Pareto classification using prior cumulative revenue share (`cum / total < 0.80`), ensuring dominant single SKUs receive Class A.
- **Selector Alignment**: Aligned all Playwright test selectors with the HTML IDs, ensuring 100% of matrix filtering and clear assertions run and pass.

---

## 9. Conclusion

The Demand Forecasting net-replenishment calculation and Live Store SKU Segmentation are completely fixed, mathematically verified, and hardened. All existing application features, authentication, database integrity, Gemini AI routing, and tenant isolation remain intact.
