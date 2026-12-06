## Library scroll test scrolled before the list existed (V9.5, fixture flake)

`library-one-list.spec.js` "the scroll position survives…" failed on CI run 47542503999 at its
first poll: `scrollY` stayed 0 after `scrollTo(900)`, a different line from the V9.3 flake (that
one was after Back).

**Root cause (test):** `openLibrary` waits only for the heading. On a slow runner `/api/library`
had not rendered the cards, so the page was 500 px tall. `scrollTo(900)` clamped to 0 and nothing
scrolled again.

**Reproduced locally:** delay the library response 1.5 s. Height at scroll time was 500, then 1556
with 4 cards, and `scrollY` stayed 0.

**Fix:** poll `scrollHeight > 1400` before scrolling. Assertions unchanged.

**Regression:**
- Under the 1.5 s delay the old test fails with `Received: 0`, the CI number.
- The fixed test passes.

**Prevention:** a test that scrolls, measures or clicks must first wait for the content it acts
on, not for a heading that renders before the data.

## Learning-progress filter click lost to a web-font swap on Firefox CI (V9.6)

**Symptom:** `learning-progress.spec.js:46` failed once on Firefox (CI run 47549619375, PR #258):
the click on "Đã nắm tốt" succeeded, then `aria-pressed` stayed "false" for 10 s. Passed on retry.

**Root cause:** the trace shows the click at y=260; the failure screenshot has the button centred
at y=226. Measured locally (Firefox, fonts held back 2 s): with the fallback face the thesis
wraps to three lines and the filter's box top is at y=240 (centre 260); after the Be Vietnam Pro
swap it is at 205.6 (centre 226). Playwright's "stable" check passed before the swap, the swap
landed before the mouse event, and the click hit the legend line instead of the button.

**Fix:** `open()` waits for `.lp-page` and then `document.fonts.ready` before any interaction:
a readiness condition, no sleep. 5 x repeat on Chromium, Firefox and WebKit pass.

**Limit:** a fixed font delay cannot force the failure (the swap must land inside the few ms
between the stability check and the click), so there is no deterministic red run; the evidence
is the measured 34 px shift matching the traced click point.

**Prevention:** a fixture test that clicks by role on a page whose text reflows with the web
font must wait for `document.fonts.ready` after the content renders (pattern already used by
`reader.spec.js` and `exact-node-export-v3.spec.js`).

**V9.6 follow-up (Codex #260 P1):** the sibling test "the Library keeps its position when the
page is left before the scroll event fires" had the same `openLibrary` -> 500 px -> `scrollTo(900)`
sequence without the wait. With `/api/library` delayed 1.5 s it failed 3/3 before and passed 3/3
after adding the same `scrollHeight > 1400` poll.
