## A reference design does not override standing owner rules (V7, 2026-12-07)

When the owner says "make it look like this site", copy its layout, hierarchy and tokens, but
keep the app's own decided vocabulary and behaviour. The source-scanning label tests
(`FE/src/utils/toolsUploadLabels.test.js`, `mapNames.test.js`) caught two reference labels that
the owner had retired in V4.1. Demo-only copy on the reference ("Bản trải nghiệm", "Dùng tài
khoản mẫu", "Quên mật khẩu?" with no flow behind it) was not copied either.

Also: wrapping an existing screen in a new frame is cheapest when the old markup stays and
only its row is restyled at the new breakpoint, and the new chrome is added around it. The
workspace kept every role, label and `data-*` hook that 80+ tests and e2e specs rely on.
