# PRD: Mobile UI & PWA Responsiveness Repair

## 1. Problem Statement
When SmartStock is opened on a mobile device or installed as a Progressive Web App (PWA) / native iOS app on iPhone:
1. **Top Header & Dynamic Island Collision**: The top header is positioned at `top: 0` without iOS safe-area top padding, causing the header, title, hamburger menu, and action buttons to overlap with the iPhone's Dynamic Island and status bar.
2. **Bottom Navigation Scroll Drift**: The bottom navigation moves up with page scrolling instead of remaining firmly pinned to the bottom of the viewport, and lacks safe-area bottom padding to avoid the iPhone home indicator.
3. **Mobile Layout & Viewport Clipping**: On mobile screens (< 768px / 390px-430px), nested scrolling, table widths, and input focus triggers automatic zoom in iOS Safari due to font-size < 16px.
4. **Desktop Preservation Invariant**: Desktop website functionality and aesthetics are already working properly and must remain 100% intact with zero visual or behavioral regressions.

## 2. Requirements & Acceptance Criteria
### A. Top Header & Safe Area
- Header uses `padding-top: env(safe-area-inset-top, 0px)` and height `calc(56px + env(safe-area-inset-top, 0px))` on mobile (< 1024px).
- Dynamic Island and status bar never obscure any header buttons, title, or menu.
- Hamburger menu button has minimum 44x44px touch area and is instantly clickable.
- Profile, settings, and logout options are easily accessible.
- Mobile drawer (`#side-drawer`) applies safe-area insets at top and bottom so close button and sign-out button are accessible.

### B. Fixed Bottom Navigation
- Pinned to bottom: `position: fixed !important; bottom: 0 !important; left: 0 !important; right: 0 !important;`.
- Hardware compositor layer via `-webkit-transform: translate3d(0, 0, 0); transform: translate3d(0, 0, 0);` to eliminate scrolling drift during kinetic/rubber-band scrolling.
- Height accounts for iPhone home indicator: `height: calc(56px + env(safe-area-inset-bottom, 0px)) !important; padding-bottom: env(safe-area-inset-bottom, 0px) !important;`.
- Page content has bottom padding `calc(72px + env(safe-area-inset-bottom, 0px))` to prevent content hiding.
- All 5 buttons (Home, Stock, POS, AI, Advisor) have min 48px touch targets and route correctly.

### C. Mobile Scrolling & Form UX
- Prevent horizontal scroll: `overflow-x: hidden` on viewport.
- Inputs, selects, and textareas have `font-size: 16px` on mobile to prevent iOS Safari auto-zoom.
- Horizontally scrollable tables and tab lists use `-webkit-overflow-scrolling: touch;`.
- `01_signin.html` respects `env(safe-area-inset-top, 0px)` so the logo and theme button sit below the status bar.
- `05_replenishment.html` sticky dispatch bar respects `env(safe-area-inset-bottom, 0px)` and rests safely above the bottom navigation.

### D. Desktop Website Preservation
- All mobile modifications are strictly scoped to `@media (max-width: 1023px)`.
- Desktop viewports (>= 1024px) remain identical to the existing production baseline.
