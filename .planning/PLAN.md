# Mobile Auth, Cloud Sync & Standalone Build Repair Plan

## Scope (Mobile Apps Only — Website & Backend Unmodified)
- **Allowed targets**: `SmartStock/` (iOS Xcode project + bundled `SmartStock/stitch/`), `SmartStock.xcodeproj/`, and `SmartStockAndroid/` (Android project + bundled `SmartStockAndroid/app/src/main/assets/stitch/`).
- **Protected (DO NOT MODIFY)**: `stitch/` (website frontend) and `app/` (Python FastAPI backend).

## Exact Root Causes Identified
1. **iOS laptop dependency**: `SmartStock/ContentView.swift` attempted to load `http://172.20.10.5:8000` (laptop hotspot IP) and `trycloudflare.com` (expired tunnel), injecting dev `API_BASE_URL` instead of running standalone from its own app bundle directly against Supabase (`txpvoqdecsjpmklelxdb.supabase.co`).
2. **Android stale/broken configuration**: `SmartStockAndroid/app/src/main/assets/stitch/smartstock-bridge.js` was stuck on Nov 13 with `SUPABASE_ANON_KEY = ''` (empty) and `API_BASE_URL = 'http://localhost:8000'`.
3. **Duplicate registration loophole**: On `txpvoqdecsjpmklelxdb.supabase.co` (where email confirmation is enabled), `sb.auth.signUp()` for an existing email returns `{ user: { identities: [] }, session: null, error: null }`. `smartstock-bridge.js` failed to check `identities.length === 0` and fell back to writing `smartstock_accounts_registry` in `localStorage`.
4. **Fake local auth fallback & missing session validation**: `signIn()` masked network errors as credential failures and fell back to `localStorage` password hashes; `bindLivePageData()` didn't validate/refresh `sb.auth.getSession()`, and `getActiveShopId()` defaulted to Sharma Kirana's `DEFAULT_SHOP_ID` when `shop_id` was unset.
5. **Incomplete direct Supabase CRUD sync**: `saveEditProduct()` didn't call `sb.from('products').update(...)`; `getProducts()` skipped returning `[]` when empty; `updateStock()` / `deleteProduct()` swallowed Supabase errors; PO & Supplier operations didn't sync directly to `purchase_orders` / `suppliers` tables.
6. **Hardcoded build version `1.0 (1)`**: `SmartStock/Info.plist` hardcoded `1.0` / `1` and `SmartStock.xcodeproj` hadn't incremented version/build numbers.

## Execution Waves
1. Native iOS Keychain storage (`KeychainStore.swift`), standalone `ContentView.swift` + `NWPathMonitor` + `scenePhase` sync, `Info.plist` + `project.pbxproj` (`2.11.0`, build `11`).
2. Mobile `smartstock-bridge.js` & `13_diagnostics.html` repair (strict Supabase Auth, `identities.length === 0` duplicate guard, no local fake login, Keychain token persistence, full Supabase CRUD + Realtime + offline/retry handling, standalone diagnostics).
3. Sync mobile-repaired assets & native bridge into `SmartStockAndroid/` (`2.11.0`, `versionCode = 11`).
4. Clean build (`xcodebuild clean build`), install to physical iPhone, execute real-world cloud & sync verification tests (Tests 1–10), and run CodeRabbit review.
