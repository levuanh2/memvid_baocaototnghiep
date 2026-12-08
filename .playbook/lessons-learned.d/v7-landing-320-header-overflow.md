## Landing header budgets must cover 320px signed-in and blocked-font states (2026-12-08)

- At `320px`, counting only signed-out header button labels underestimates width: the signed-in `"Vào không gian học"` CTA and wider fallback `system-ui` glyphs when webfonts fail to load both exceed one row next to the brand mark.
- Letting `.lp-head__inner` and `.lp-head__actions` wrap below `420px` preserves single-row layout at `390px+` while keeping all `>= 44x44px` header actions inside `320px`.
- When updating V7 layout/chrome (`AppFrame` moving `.app-sidebar__wordmark` into `aside.app-sidebar`, interactive `.lp-cite-btn` specimen, skip link first in DOM, and tabbed sample figures), preserve each fixture spec's original invariant (contrast ratio >= 4.5, accessible sample labelling, real anchors, and tab order) rather than weakening assertions.
