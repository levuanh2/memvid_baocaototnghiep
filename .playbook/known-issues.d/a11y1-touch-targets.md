## A11Y-1: Library and Workspace controls below the spec 02 target floor (fixed V9.6)

**Symptom:** V9.3 audit: 24-38 px controls outside the global header (collection create/edit,
collection rows, view chips, card menu, sort select, "Lọc", "Xem gọn", "Tổng quan"/"Mở một tài
liệu", column collapse, source filter, source "Tuỳ chọn", conversation rename). All met WCAG
2.5.8 (24 px) but not spec 02 (40 px; 44 px on phones).

**Root cause:** each control was sized ad hoc (`w-6 h-6`, `w-7 h-7`, `min-height: 36px`, 32 px
boxes); only the header and some primitives had the floor.

**Fix:** `.tap-target` in `index.css` (40 px; 44 px at <=430 px or coarse pointer) on each named
control; view chips, card menu and source filter raised where declared (a later stylesheet won
over an index.css override: `studyCard.css` loads after it). Glyphs keep their size.
`e2e-fixture/a11y1-touch-targets.spec.js` measures every control by role and name at 1440, 1024,
390, 320, plus no sideways scroll; in the smoke set for Firefox and WebKit too.

**Prevention:** a new control outside the header takes `.tap-target` (or a declared size >= 40 px)
and a line in that spec.

**V9.6 round 2 (Codex #263 P2/P3):** the coarse-pointer 44 px floor reached only `.tap-target`.
The view chips, card menu and source filter are sized in their own rules (`studyCard.css` loads
after `index.css`), so a touch screen wider than 767 px still got 40 px. Each now has a
`(pointer: coarse)` rule where it is declared. The spec adds coarse-pointer cases at 1440 and
1024 (`hasTouch` makes `pointer: coarse` match in all three engines; the test asserts it), the
collection edit button, and the narrow card menu. It compares raw sizes with a 0.01 px float
tolerance instead of `Math.round`. Before the fix the coarse cases failed 2/2; after, 3 engines
×2 repeats all pass.
