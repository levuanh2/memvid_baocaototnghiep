## V7 landing header overflowed the 320px viewport (fixed 2026-12-08)

**Symptom:** `landing-v6.spec.js` reported horizontal viewport overflow (`DIV.lp-head__actions`, `A.btn-seal lp-head__cta`) at `320px` for both signed-out (`"Đăng nhập"` + `"Bắt đầu"`) and signed-in (`"Vào không gian học"`) headers, and when Google Fonts fell back to system fonts.

**Root cause:** `@media (max-width: 420px)` in `FE/src/pages/landing.css` narrowed gaps and paddings slightly while keeping `.lp-head__inner` single-row (`nowrap` default) and `.lp-head__actions { flex-shrink: 0; }`, which exceeded the 288px inner header budget at 320px.

**Fix and prevention:** Allow `.lp-head__inner` and `.lp-head__actions` to wrap (`flex-wrap: wrap`, `margin-left: auto`, `max-width: 100%`) at `<= 420px` while keeping every header control `>= 44x44px` and unclipped; verified by `FE/e2e-fixture/landing-v6.spec.js` across `320px` light/dark, signed-in/signed-out, and blocked-webfont runs.
