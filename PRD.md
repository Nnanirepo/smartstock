# Ralph Loop Task State - SmartStock Commercial Production Readiness

## High-Level Objective
Transform SmartStock into a commercial cloud-based retail management platform:
- Supabase hosted project (`txpvoqdecsjpmklelxdb`) as the authoritative Single Source of Truth.
- Genuine Supabase Auth shared across Web and iPhone.
- Full multi-tenant data isolation (`shop_id` / RLS).
- Zero localStorage data leakage or stale record resurrection on logout/login.
- Real cross-device synchronization (Web <-> iPhone) via Supabase Realtime & cloud persistence.
- Complete repair of the 90-day CSV import pipeline (2,188 sales transactions, 30 products, ₹3,12,339 revenue).
- All AI modules (forecasting, anomalies, replenishment, segmentation) reading live cloud sales.
- Full business export engine (CSV/XLSX).
- Developer diagnostic dashboard for live cloud telemetry.
- 12 mandatory end-to-end tests passing with verified evidence.

## Work Breakdown Structure & Milestones
- [x] Phase 1: Codebase & Architecture Audit
  - Identified hardcoded LAN IP `192.168.1.5:8000` in iOS WKWebView.
  - Identified SQLite-only auth in `app/auth.py` bypassing Supabase Auth (`auth.users` count = 0).
  - Traced 90-day CSV import bug (2,158 duplicates skipped due to treating sales transactions as product catalog deduplicated on SKU).
  - Traced localStorage persistence leakage reviving deleted items.
- [ ] Phase 2: Supabase Cloud Schema & RLS Audit
  - Verify all 17 tables and foreign keys in `txpvoqdecsjpmklelxdb`.
  - Ensure RLS policies allow authenticated users to read/write their own shop records.
  - Ensure `public.profiles` and `public.shops` triggers/mappings are created on Supabase Auth signup.
- [ ] Phase 3: Supabase Auth & Session Management (Web & Mobile)
  - Implement genuine Supabase Auth integration (`signUp`, `signInWithPassword`, `signOut`, `getSession`, `onAuthStateChange`).
  - Wire FastAPI `/api/v1/auth/*` to also synchronize with Supabase Auth, creating genuine `auth.users`.
  - Fix iOS `ContentView.swift` to use dynamic reachability, Supabase direct auth, and correct LAN IP (`10.123.219.74`).
  - Strict session purging on logout and fresh fetch on login.
- [ ] Phase 4: CRUD Persistence & Storage Leakage Repair
  - Make all product, sale, PO, and stock mutations write to Supabase first.
  - Enforce deletion persistence: deleted records never resurrect from local caches.
- [ ] Phase 5: 90-Day CSV Import & Historical Sales Reconciliation
  - Update `import_engine.py` and `migration-center.js`:
    - Add `sale_id` -> `invoice_number`, `line_total_inr` -> `line_total`, `unit_selling_price_inr` -> `selling_price`.
    - Auto-detect sales transaction files.
    - Extract & auto-create product records for new SKUs found in historical sales.
    - Preserve all 2,188 transactions (₹3,12,339 revenue, 3,825 units, 90 days).
    - Commit directly to Supabase (`products`, `sales_transactions`, `sales_items`).
- [ ] Phase 6: AI Intelligence Modules Live Cloud Wiring
  - Wire demand forecasting, anomaly detection, replenishment, and ABC/XYZ segmentation to live Supabase sales.
- [ ] Phase 7: Complete Business Data Export (CSV/XLSX)
  - Full catalog, inventory, sales, purchases, suppliers, anomalies, and full backup exports.
- [ ] Phase 8: Developer Diagnostic Dashboard & Realtime Sync
  - Add developer diagnostic modal/screen for telemetry and DB read/write verification.
  - Implement Supabase Realtime channel subscriptions for live cross-device updates.
- [ ] Phase 9: Mandatory 12 E2E Tests & Evidence
  - Execute Tests 1 through 12 using Playwright and Python API verification.
- [ ] Phase 10: Final Engineering Report
