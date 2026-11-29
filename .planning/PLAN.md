# Implementation Plan: Mobile UI & PWA Responsiveness Repair

## Overview
Repair the mobile experience and installed PWA display on iOS / iPhone while preserving the existing desktop website with zero regressions.

## Proposed Waves

### Wave 1: Core Mobile Theme & Safe-Area Inset Engine (`stitch/editorial-theme.css`)
- Define CSS variables for safe area insets: `env(safe-area-inset-top)`, `env(safe-area-inset-bottom)`, `env(safe-area-inset-left)`, `env(safe-area-inset-right)`.
- Scoped mobile overrides (`@media (max-width: 1023px)`):
  - `#ed-masthead`: `position: fixed`, `top: 0`, `padding-top: env(safe-area-inset-top, 0px)`, `height: calc(56px + env(safe-area-inset-top, 0px))`, GPU compositor layer.
  - `#ed-mobile-bottom-nav`: `position: fixed !important; bottom: 0 !important; left: 0 !important; right: 0 !important;`, `height: calc(56px + env(safe-area-inset-bottom, 0px)) !important; padding-bottom: env(safe-area-inset-bottom, 0px) !important;`, GPU layer (`translate3d(0, 0, 0)`).
  - `.ed-main-shell`: `padding-top: calc(56px + env(safe-area-inset-top, 0px)) !important;`, `padding-bottom: calc(72px + env(safe-area-inset-bottom, 0px)) !important;`.
  - `.ed-sidebar`: `padding-top: env(safe-area-inset-top, 0px)`, `padding-bottom: env(safe-area-inset-bottom, 0px)`.
  - Input auto-zoom suppression: `font-size: 16px !important` for inputs on mobile.
  - Kinetic table scrolling: `-webkit-overflow-scrolling: touch`.

### Wave 2: Upgrade Shell Infrastructure (`stitch/editorial-shell.js`)
- Ensure `#ed-masthead` renders touch targets >= 44x44px.
- Make hamburger button 44x44px with clear icon and touch feedback.
- Add Quick Profile / Sign Out dropdown or modal accessible directly from header avatar on mobile.
- Ensure bottom navigation renders all 5 options (Home, Stock, POS, AI, Advisor) with min 48px touch area and active highlight.
- Ensure drawer close button and bottom links (Settings, Sign Out) respect safe areas.

### Wave 3: Screen-Level Responsive Audit (`01_signin.html` to `12_suppliers.html`)
- `01_signin.html`: Add `padding-top: max(1.25rem, env(safe-area-inset-top, 0px));` to top bar and safe area bottom.
- `05_replenishment.html`: Adjust `#replenish-bottom-bar` to `bottom: calc(56px + env(safe-area-inset-bottom, 0px))` on mobile.
- Verify modals and tables across all screens don't cause horizontal page overflow.

### Wave 4: Asset Sync & iOS Xcode Rebuild
- Rsync `stitch/` to `SmartStock/stitch/`.
- Rebuild Xcode project with `xcodebuild`.

### Wave 5: Verification & Automated Testing
- Test desktop layout (1280px) to verify zero regressions.
- Test mobile layout (390x844 and 430x932) to verify header, drawer, bottom nav, scrolling, and safe areas.

### Wave 6: CodeRabbit Review & Remediation
- Run `code-reviewer` to audit changes.
- Remediate any findings.

### Wave 7: Final Documentation
- Author detailed verification report.
