## XB-8 root cause: a bitmap-pixel tolerance on a DPR-2 device (V9.5)

**Symptom:** `multi-branch-export-raster-connectors.spec.js:164` failed deterministically on
WebKit only: `No distinct plausible parent connector` for `b0-d2`, nearest connector 24 px from
the child, tolerance 18. Listed as XB-8 ("possible visual gap in a PNG export on Safari").

**Root cause (measured 2026-12-05, Windows WebKit, Chromium, Firefox):** the geometry manifest is
in bitmap pixels, and the bitmap scale is export scale x `devicePixelRatio`
(`extractGeometryManifest` says so). Playwright's "Desktop Safari" device has DPR 2; Chromium
and Firefox run at 1. WebKit bitmap 7988x1504 vs 3994x752, and every node and connector box
exactly doubles. `b0-d2` to its connector: 12 px on Chromium, 24 px on WebKit, i.e. 6 CSS px on
both. There is no extra gap on Safari; the test's 18 px threshold silently assumed DPR 1.

Arithmetic (V9.6 review asked: "24 / DPR 2 is 12, not 6"): the bitmap factor is the export
`scale: 2` option TIMES DPR, not DPR alone. Chromium 2 x 1 = 2, so 12 / 2 = 6 CSS px; WebKit
2 x 2 = 4, so 24 / 4 = 6 CSS px. Measured, not assumed: bitmap width 3994 vs 7988 for the same
1997 CSS px map, root node width 451 vs 903, font 32 vs 64 (16 CSS px x 2 and x 4). The
tolerance is 18 x DPR because the spec's 18 was tuned at scale 2 / DPR 1; scale is constant in
the spec, so only DPR varies.

**Fix:** tolerance = 18 x DPR (`CONNECTOR_TOLERANCE_PX_AT_DPR1`), so it is the same distance on
every device; the XB-8 allowance is removed. WebKit, Firefox and Chromium pass locally.

**Prevention:** any threshold on a geometry manifest or raster must be expressed in CSS px
times the measured scale, never in raw bitmap px. Real Safari on a Mac: NOT TESTED (no Mac).

**Regression (V9.6, CI run 47549619375):** removing the XB-8 entry broke
`scripts/xb-smoke-verdict.test.js` ("Cannot read properties of undefined (reading 'test')"): the
"another engine's entry" case looked up the real XB-8 row. It now uses a synthetic WebKit entry,
as #252 did for Firefox. Verdict tests must never depend on a real bug staying listed.
