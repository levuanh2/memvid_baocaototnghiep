# Known Issues

## Library action rows overflowed their real content column (fixed 2026-11-04)

**Symptom:** with the Action Matrix flag enabled, the 1440px Library page put
the “Thêm” control beyond the document-row border, while the primary action’s
arrow and label wrapped onto separate lines.

**Root cause:** the row grid reserved an 800px minimum footprint, but the real
StudyShell composition leaves 706px after the 210px collection sidebar and
24px gap. The fixture previously gave the matrix the full 1180px harness width,
so its horizontal-overflow check never exercised the production composition.

**Fix and prevention:** the desktop/tablet grid now lets identity and progress
tracks shrink, budgets explicit widths for primary/quick/tools controls, and
keeps the primary action in a single inline-flex row. Chromium tests reproduce
the real 706px desktop column and the 320/390/768/1024/1440 viewport widths;
they assert every control remains inside its row, the primary action stays at
one-line height, and its longest real label does not overflow its content box.

## Successful CI workflow could deploy a different, newer main commit (fixed 2026-11-02)

**Symptom:** the `workflow_run` deploy job checked out/pulled current `main` on
the server, so an older successful CI run could deploy a newer commit whose CI
was still running. Render Blueprint services also deployed every main push
without waiting for checks.

**Root cause:** the deploy boundary used branch position instead of
`workflow_run.head_sha`; both the SSH wrapper and `deploy.sh` independently
re-resolved `origin/main`. Render used the deprecated unconditional
`autoDeploy: true` setting.

**Fix and prevention:** a pure provenance gate validates the run identity and
requires its SHA to equal remote main; the server receives and re-verifies that
exact SHA before build and activation, with exit 75 for superseded runs. Shell
tests cover ordering, rollback and fail-closed inputs. Render now waits for
linked checks through `autoDeployTrigger: checksPass`.

## Protected-auth browser pass could silently run with open auth (fixed 2026-11-02)

**Symptom:** CI ran the Playwright suite with `AUTH_PROTECT_APP_APIS=true`, but
no browser test asserted an unauthenticated protected route returned 401, so an
environment propagation regression could leave the supposedly protected pass
running in open mode while still green.

**Root cause:** existing flows registered before all app API calls; successful
authenticated behavior cannot distinguish protected and open server posture.

**Fix and prevention:** a critical browser guard asserts `/api/documents` is
401 without a token in protected mode and 200 with a freshly registered real
token, while separately pinning the documented open-mode 200 contract.

## Library matrix controls lost visible focus in dark mode (fixed 2026-10-28)

**Symptom:** Agy's browser audit measured the task tabs, row quick actions, and
More trigger using only Chromium's 1px dark user-agent outline against a navy
surface. The first desktop menu item was focused programmatically but had no
visible outline or background state.

**Root cause:** new matrix controls did not inherit the established button
classes that own the tokenized focus ring, and the menu styled only
`:focus-visible` although its first item is reached through `.focus()`.

**Fix and prevention:** the matrix controls now declare the shared 2px accent
focus ring; menu items style `:focus` with an inset accent outline and hover
surface. Chromium asserts both keyboard task-tab focus and programmatic menu
focus in dark mode. Long titles also permit emergency wrapping at tablet width.

## Library mobile tools sheet trapped focus but did not inert its page root (fixed 2026-10-28)

**Symptom:** keyboard Tab stayed inside the portalled sheet, but background
controls remained programmatically interactive and the page could still scroll
behind the scrim.

**Root cause:** the shared modal supplied a portal, scrim, Escape handling, and
focus trap, while the Library adapter assumed those behaviors also isolated the
application root. It never applied `inert` or a scroll lock.

**Fix and prevention:** the Library sheet now marks `#root` inert and locks body
scroll only for its open lifetime, restoring both previous states on cleanup.
The component regression asserts isolation and restoration together with focus
return, without changing the shared `Modal` contract.

## Library mobile tools-sheet close control was only 32px (fixed 2026-10-28)

**Symptom:** Chromium geometry QA at 320×568 measured one tools-sheet control
below the 44×44px touch-target floor even though every learning and management
action met it.

**Root cause:** the sheet reused `Modal`'s shared 32×32px close button. The
Round 6 styles enlarged only buttons inside the tool groups and omitted the
header close control.

**Fix and prevention:** a sheet-scoped rule enlarges the inherited close button
to 44×44px without changing the shared `Modal` contract. The 320px browser gate
measures every button in the portalled dialog and fails on the smallest target.

## Library scroll restoration replayed after changing a task view (fixed 2026-10-28)

**Symptom:** after Browser Back restored the saved Library scroll offset, changing
the active task view could scroll the page back to that old offset instead of
leaving the user's current position intact.

**Root cause:** the restoration effect depended on the projected row count, so a
task-view membership change scheduled the same saved `scrollY` again. The saved
value was correct, but the effect had no one-shot lifecycle guard.

**Fix and prevention:** a mount-scoped ref now consumes scroll restoration only
once, after rows first render. The mounted integration regression restores a
saved offset, changes task view, and asserts that `window.scrollTo` was called
exactly once.

## Toolbar compact-at-rail-edge fix hid the map-selector entirely, breaking a pre-existing test (fixed 2026-10-25)

**Symptom:** CI's `E2E Critical Flows (Playwright)` required check failed on
`critical-flows.spec.js:208` ("C1 node detail: Guided close restores the open
node detail") — unrelated to this round's own `mindmap-toolbar-occlusion.spec.js`,
which passed every run. The failure was a 45s `Test timeout exceeded` inside
`openGuidedDialogFromHeader` waiting on `getByRole("button", { name: "Tạo sơ đồ
tư duy" })`, eventually surfacing as "Target page, context or browser has been
closed" — a side effect of the timeout teardown, not the real cause.

**Root cause:** The toolbar compact-at-rail-edge fix (previous entry below) added
`@container (max-width: 700px) { ... > :not(.mm-appearance-trigger):not(.mm-export-trigger):not(.mm-toolbar-menu-wrap) { display: none; } }`.
That selector also matched `.mm-map-selector` — the "Mở thư viện sơ đồ" button
that owns `openGuidedDialogFromHeader`'s only way to reach the map library. At
1280x720 (Playwright's "Desktop Chrome" default — `critical-flows.spec.js` never
calls `setViewportSize`, so it runs here for its whole duration) the toolbar's
own measured inline-size falls under the 700px container threshold once a node
is selected, so the rule fired and the button vanished. The CI run's own
captured accessibility-tree snapshot proved it: only Giao diện / Xuất sơ đồ /
Thêm tùy chọn remained, `.mm-map-selector` was gone. `openGuidedDialogFromHeader`'s
5s visibility wait on that button then failed, it fell through to the
empty-state `Tạo sơ đồ tư duy` click path, but a map already existed (seeded
earlier in the same `describe.serial` block), so that button never existed
either — hence the 45s hang.

**Fix (final):** Exempted `.mm-map-selector` from the `display: none` rule and
compacted it to a 40px icon-only button (hide its label, drop the trailing
chevron) unconditionally whenever the Inspector is open at `>= 768px` — not
only past the narrower `@container (max-width: 700px)` threshold. Two earlier,
narrower attempts were tried and reverted first:
1. Letting `.mm-map-selector` shrink only via its existing `flex-shrink` +
   text-ellipsis, un-compacted. This re-broke the *original* Round 0 occlusion
   fix: at exactly 768px with the 252px left rail present, keeping the button
   at its full/shrinking flex-basis (rather than a fixed 40px) ate enough of
   the row's ~134px of real remaining room that `.mm-overflow-trigger`'s
   hit-test center landed inside `.mindmap-tools-overlay` itself —
   `interceptedByInspector: true` in the spec's own measurement dump
   (`FE/qa-artifacts/mindmap-toolbar-occlusion/after-element-from-point.json`).
   Confirmed in real CI (run 40181802505 / 40187758572), not just locally.
2. Compacting it only inside the `@container` block (gating its own
   `display:none` toggle on the same container it was shrinking). Measurement
   showed this didn't actually fix the above overlap either — the real
   constraint is a hard room shortfall, not which rule toggles what.

Root math (measured, not estimated): at 768px, left rail 252px + divider, row
content box after the Inspector's `padding-right: 364px` reservation ≈ 134px.
Four compacted 40px targets (map selector, Appearance, Export, Overflow) plus
three 10px gaps need ≈ 190px — a genuine ≈56px shortfall, not a sizing/gap
rounding bug.

First attempt freed the whole ≈56px from the Inspector alone (340px → 280px).
A side-agent review correctly flagged that this was never visually checked
against real Inspector content, and it turned out there was a concrete reason
to worry: `ContextInspector` (the same component that renders inside this
overlay) has an established `min: 320px` elsewhere in the app
(`PANELS.right` in `hooks/panelLayout.js`) — 280px is 40px below its own
designed floor. Final split: Inspector only goes to 320px (that floor, +20px
freed) and the rest comes from tightening the row's own `gap` (10px → 4px,
+18px across 3 gaps) instead of the Inspector or any individual target's
size — measured directly against the real toolbar DOM at 777px width: the
rightmost target's right edge (436px) clears the Inspector's left edge
(445px) with ~9px to spare. Confirmed both by a manual DOM/hit-test probe
(register + seed via `fetch()` against a real backend, then read
`getBoundingClientRect()`/`elementFromPoint()` live in-browser — no Playwright
round-trip needed per hypothesis) and by the existing
`e2e-fixture/mindmap-toolbar-occlusion.spec.js` (no backend required, runs
against `FixtureHarnessApp` directly), both green. This all applies **only**
in a `(min-width: 768px) and (max-width: 800px)` band — outside it the
Inspector keeps its full 340px and the row keeps its full 10px gap.

Also added `.mm-map-selector__trigger` to `mindmap-toolbar-occlusion.spec.js`'s
`CONTROLS` hit-test list, a real click-opens-the-listbox assertion, and a
`ci-default` (1280x720) entry to its `VIEWPORTS` — none of the 4 named
viewports it already had matched the width `critical-flows.spec.js` actually
runs at (Playwright's "Desktop Chrome" default, which that spec never resizes
away from), which is how the original regression shipped without this round's
own new spec ever catching it.

**Verification:** 2/2 clean local runs against the real local backend after
this final fix (a 3rd confirmatory run and a fresh stash-based RED re-proof
were interrupted when the shared local test Postgres container was torn down
externally mid-session) — real CI on push is the authoritative final gate.

## Selected-node Knowledge Inspector occluded Mind Map toolbar actions (fixed 2026-10-25)

**Symptom:** At desktop and tablet widths, selecting a Mind Map node opened the
fixed 340px Knowledge Inspector over the right end of the 48px context toolbar.
Appearance, Export, and Overflow remained visible underneath but their centre
points resolved to `.study-surface-header` in `document.elementFromPoint()`, so
pointer clicks were intercepted. At 1440x900 the Export centre was measured at
`(1340.95, 79.5)`, matching the independent UX audit reproduction.

**Root cause:** The toolbar occupied the full viewport width at `z-index: 12`,
while the selected-node Inspector was independently fixed at `top: 56px`,
`right: 12px`, width `340px`, and `z-index: 40`. Opening the contextual overlay
did not reserve its horizontal footprint in the toolbar layout. Below 768px the
Inspector legitimately changes to `.context-inspector-shell`, but MainLayout's
z-30 drawer backdrop still sat above the visible z-12 toolbar and intercepted it.
At exactly 768px drawer mode is still false, so the 252px left rail plus the
364px reservation left only about 140px for toolbar content; identity/status
items overflowed that space and pushed Appearance back under SidebarRight.

**Fix:** `MindElixirView` adds a presentation-only state attribute to its toolbar
while the existing controller has a selected node. At widths where the
Inspector is right-anchored (>=768px), CSS reserves its exact 340px width,
12px right inset, and 12px gutter. On mobile the bottom sheet remains unchanged,
while the selected toolbar's non-overlapping top strip moves to z-41 so it stays
above the drawer backdrop. At narrow desktop workspace widths, a container query
compacts the selected toolbar to its three 40px action targets; it keys off the
toolbar's real width so a resized left rail is handled too. No node data,
selection handling, Inspector lifecycle, or export code changed.

**Regression:** `e2e-fixture/mindmap-toolbar-occlusion.spec.js` reproduces the
real shell/overlay geometry and asserts with `elementFromPoint()` that the
Appearance, Export, and Overflow centres belong to their controls at desktop,
tablet, and mobile widths, then performs real clicks on all three at every tested
viewport. It also asserts the desktop overlay at widths >=768px and the mobile
bottom sheet below 768px. The real-stack
counterpart in `e2e/mindmap-toolbar-occlusion.spec.js` covers the same contract
against the production app shell and backend-generated map.

## Custom connector color lost configured contrast on sub-branch connectors (fixed 2026-10-24)

**Symptom:** With a custom connector color set via appearance (e.g. a saved preset or Export Studio override), the ROOT→first-branch connector rendered the exact configured color/contrast, but every deeper connector (branch→child and below) rendered visibly faded/low-contrast — on a screenshot this reads as the connector line being missing, even though node boxes and geometry were correct. Confirmed on `current_branch` export scope via a real Flask/Postgres/UI test with a fixed `#2563EB` connector color on `#FFF7ED` canvas (configured contrast 4.87): the three deeper connectors measured actual rendered contrast 2.49, with zero exact-color pixels and thousands of diluted composite-color pixels.

**Root cause:** `mindmap.css` applies `.me-container .subLines path { opacity: 0.6; }` unconditionally — an intentional depth-signaling feature (Sprint F) that fades every connector below the first root→branch tier for the *default* palette. `mindMapAppearanceLiveApply.js` correctly set the exact custom `stroke` color on both `.lines` and `.subLines` paths via an injected `!important` rule, but did not clear that opacity dimming. The browser then alpha-composited the correctly-set stroke color at 60% opacity against the canvas background at render time, producing a diluted rendered pixel that no longer matched the configured color/contrast — a pure color/opacity bug, not a geometry or connector-presence bug. `mindMapAppearanceLiveApply.js` is the single shared appearance-application function for both the live canvas and every export path (full map, current_branch, multi-branch), so the defect reproduced identically everywhere a custom connector color was combined with nested connectors.

**Fix:** Inside the existing `if (resolved.connector.colorMode !== "keep")` block in `mindMapAppearanceLiveApply.js`, added `rules.push(\`.subLines path[stroke] { opacity: 1 !important; }\`);` right after the stroke-color rule. This lifts the depth-signal dimming only when the user has explicitly chosen a connector color — the default/no-custom-color case (`colorMode === "keep"`) keeps the original Sprint F fade completely untouched.

**Regression:** `FE/e2e/real-backend-current-branch-appearance.spec.js` (real Flask/Postgres/UI, PyMuPDF-verified PNG+PDF) asserts every connector renders within the configured contrast and exact stroke color, not just the first tier. `FE/src/utils/testHelpers/assertEveryNodeHasConnector.js` plus its unit tests pin connector geometry/membership across multi-branch, current-branch, and raster scenarios as a complementary regression gate.

## Cold-first export in Chromium clipped node text due to lazy SVG embedded font decoding (fixed 2026-10-24)

**Symptom:** On a cold first PDF export (e.g. `map-a4`), parent node P clipped text (126 text-colored pixels escaped 7px below the measured topic box). Subsequent/warm exports (`map-content-fit`, `map-and-outline-content-fit`) passed cleanly with 0 escaped pixels.

**Root cause:**
1. In Chromium, drawing an SVG containing `@font-face` data URLs to `<canvas>` via `<img src="svgDataUrl">` does not wait for embedded `@font-face` data URIs to finish decoding in the SVG renderer's font cache on the first paint. SnapDOM's authors added a 3-attempt warmup `Zi(t, e)` only for Safari under `if (H() ...)`, inadvertently skipping warmup on Chromium.
2. In `exportCanonicalFullMap`, `await waitForRenderResources(offscreen)` ran while `offscreen` was still empty, meaning `document.fonts.ready` returned immediately without triggering or awaiting `Spectral` font-subsets (such as Vietnamese diacritics).
3. As a result, the first cold canvas draw rendered with fallback Georgia glyph metrics, wrapping the last word ("cắt") to line 2 and escaping the 78px box by 7px. Subsequent warm captures rendered cleanly because the font was already cached in memory.

**Fix:**
1. Added `warmUpExportFonts(snapdom)` to preload all required font weights/subsets via `document.fonts.load()` with sample Vietnamese text, and prime SnapDOM's embedded font decode cache once per session before cold capture.
2. Ensured `await waitForRenderResources(instance.map)` runs after nodes are initialized, settling resources before `instance.layout()` and `instance.linkDiv()` compute geometry and connector paths.

**Regression:** Cold first export in Playwright with `captureMapImageWithGeometry` maintains <= 2 escaped pixels on parent node P across real browser rasterization.

## Export node text could overflow visible bounding box in SVG/PNG downloads (fixed 2026-10-23)

**Symptom:** In exported SVG and raster images (PNG, JPEG, WebP), node text (particularly on the ROOT node and promoted parent P) could wrap to additional lines and overflow out of the bottom of the visible colored box (e.g. 18px on ROOT, 9px on P).

**Root cause:**
1. SnapDOM snapshots computed styles directly onto DOM elements, generating fixed height and block-size properties for each topic box based on live metrics.
2. SVG images in browsers (used by snapdom when rendering SVG to <canvas> via new Image() for rasterization, and by external SVG viewers) run in a sandboxed context where external @import webfonts (Google Fonts "Spectral") cannot be loaded over the network. Text fell back to wider system fonts (e.g. Georgia), causing lines to wrap and exceed the hardcoded box height.
3. In exportCanonicalFullMap, waitForRenderResources ran after Mind-Elixir had already run initial layout, meaning cold-cache runs could layout against fallback font metrics before Google Fonts finished loading.

**Fix:**
1. Enabled `embedFonts: true` in snapdom export options, inlining webfonts directly into the SVG as self-contained base64 @font-face data URIs so rasterizers and downloaded SVGs render identical typography and line wrapping everywhere.
2. Moved `await waitForRenderResources(offscreen)` before Mind-Elixir initialization and layout so all initial geometry layout measures against settled fonts.
3. Ensured `markSourceVisualRoles(instance)` is invoked after Mind-Elixir DOM generation so role attributes are preserved.

**Regression:** `e2e-fixture/export-root-color-artifacts.spec.js` verifies that text bounding box content rect remains completely within the visible node box (<= 1px overflow) across SVG and real raster downloads (PNG, JPEG, WebP).

## Export root node could lose appearance styling or differ from live canvas (fixed 2026-10-23)

**Symptom:** on export (SVG/PNG/PDF), the ROOT node could take an unstyled or divergent appearance (e.g. low-contrast purple in pastel preset, or default MindElixir 25px font/8px radius) while the live canvas rendered a blue #126CF2 20px card. Additionally, promoted branch nodes could collide with root styling.

**Root cause:** mindmap.css used .me-container me-root me-tpc with !important to define the default root card. On the live canvas, this !important rule blocked non-default presets (e.g. study or pastel) from applying to the root, keeping the canvas root locked to blue/white. Meanwhile, the export container mountEl only had mm-export-offscreen without me-container, so the author CSS did not apply there, leaving export root subject to preset inline styles without !important or library defaults.

**Fix:** Added me-container to the export mountEl so typography and styles match the live canvas. Scoped default root styling in mindmap.css using :not([data-export-source-role="branch"]):not([data-export-source-role="leaf"]) to prevent leaking onto promoted branch/leaf nodes. Set priority = "important" in applyLiveCanvasAppearance so non-default presets and overrides cleanly take effect over base root styles on both canvas and export.

**Regression:** e2e-fixture/export-root-color-fidelity.spec.js covers live vs exported root colors in light and dark themes (Tests A/E), promoted parent section styling (Test B), saved appearance fidelity for custom presets (Test C), and export-only appearance overrides (Test D).

## Export attempts could publish stale error, cancellation, or image-completion state into a newer session (fixed 2026-10-22)

**Symptom:** after cancelling a PDF export and starting another attempt, a late
capture rejection from the cancelled attempt could replace the newer attempt's
running state with an error. A delayed server-cancellation response could mark a
different map/session as cancelled. A client-side image export completing after
a map switch could show the old filename as successfully exported on the new map.

**Root cause:** H5 initially guarded `finally` and document poll updates with the
attempt key, but the shared `catch`, the post-`await` portion of `cancel()`, and
the image-export `setDone()` path still mutated React state without proving that
their attempt remained current.

**Fix:** gate the shared asynchronous catch and image completion on the current
attempt key. Cancellation now snapshots the attempt key and job ID, invalidates
the attempt, aborts it, and publishes the current session's cancelled UI before
starting best-effort server cancellation; the server response performs no UI
mutation.

**Regression:** component tests cover a rejected old capture after a new attempt
reaches running, a delayed cancel response after a map switch, cancel-then-retry,
cancel-close-reopen, and stale image completion after a map switch.

**Prevention:** every state mutation reached from an async completion must prove
attempt ownership, not only cleanup in `finally`. Put current-session UI cleanup
before best-effort remote cleanup, and keep its completion tail state-free.

## PDF outline could retain a misleading content-fit selection while the serializer used A4 (fixed 2026-10-21)

**Symptom:** Export Studio allowed “Vừa nội dung — Xem trên màn hình” while
PDF mode was “Chỉ dàn ý”. The request carried `pageSize=content_fit`, but the
serializer intentionally treated the unknown outline sheet as A4. The output
was correct and compatible, yet the UI promised a content-shaped page that an
outline-only document cannot have.

**Root cause:** page-size choices were rendered independently of PDF mode.
H4 constrained content-fit inside the map-page writer, while the frontend had
no matching applicability rule or explanatory copy for standalone outlines.

**Fix:** disable content-fit for outline mode, explain that it applies only to
map pages, and atomically normalize an already-selected content-fit value to A4
when the user switches from map to outline. The backend A4 fallback remains for
stored/API compatibility.

**Regression:** a real Chromium test covers outline default, map/content-fit,
and the map-to-outline transition; component tests assert the final request is
`mode=outline, pageSize=A4`; a PyMuPDF test measures the fallback MediaBox.

**Prevention:** when an option applies only to one output surface, encode that
applicability in both the serializer and the control state. A compatibility
fallback must not be the only place where the user-visible choice is resolved.

## Selected-branch marker proximity could promote a child click to its parent, and export counts/framing omitted context (fixed 2026-10-18)

**Symptom:** at low zoom, clicking the 40px marker hitbox for a child could add
its parent id to the explicit selection. Once the parent was present, the
existing (correct) subtree resolver exported the parent's whole subtree, so an
unselected sibling appeared in PDF/PNG/SVG. Separately, Export Studio and the
worker reported only selected roots + descendants as `node_count`, although the
artifact also rendered minimal context ancestors. The image-size estimate
measured only selected subtree wrappers, omitting the context path shown in the
artifact.

**Root causes:** `mindmapBranchSelectionMode.js` globally chose whichever
marker dot centre was nearest to the pointer, even when the pointer was not
inside that dot; proximity could therefore rewrite the browser-targeted child
host to a parent. `ExportStudioDialog.jsx` called `countIncluded()` and
`mindmap_export.py` used `len(included_ids)`, both excluding `context_ids`.
`estimateExportDimensions()` unioned only explicit subtree boxes rather than
the resolver's exact render set.

**Fix:** marker ownership now changes only when the pointer is actually inside
a non-zero visible dot; otherwise the browser-targeted host id wins. Preview,
review, and worker result counts use `included_ids | context_ids`, while the
explicit branch badge remains the raw user-picked Set size. Dimension estimates
resolve the same render set and union its live node boxes. The already-shipped
canonical record pruning/crop path remains the artifact source: real root and
minimal context survive, unrelated siblings do not.

**Regression:** `mindmapBranchSelectionMode.test.js` covers both empty-hitbox
and truly-overlapping-dot cases; `mindmapExportScope.v3.test.js` and
`ExportStudioDialog.scopeFreshness.test.jsx` separate rendered-node count from
explicit-branch count; `mindmapImageExportEstimate.test.js` covers context-aware
framing; `test_mindmap_export_worker_integration.py` verifies exact PDF text and
status count; the fixture Playwright flow downloads real SVG/PNG artifacts for
two siblings under one parent and checks sibling exclusion and crop.

**Final artifact gate (2026-10-18):** `exact-branch-artifact-gates.spec.js`
drives the real Mind Elixir instance to `scaleVal=0.69`, clicks the visible A/B
markers, forces their 40px hosts to overlap, and repeats an edge toggle before
asserting P/C remain unchecked and the document payload contains only A/B as
explicit roots. It downloads real SVG/PNG files and captures the exact PNG plus
geometry manifest used by both PDF map modes. `qa/verify_pr76_pdf_artifacts.py`
then feeds those Chromium bytes through the real PDF serializer, renders every
map page with PyMuPDF, checks pixel-level source reuse, context flags, outline
agreement, node count, H3B page order, and H3C single-image embedding. The
fixture exposes its Mind Elixir instance only through a dev-entry inspection
hook; no production runtime global was added.

## Appearance V2 — cold-load race: a saved appearance could silently fail to render, and two real-browser-only races could wipe it after it did (fixed 2026-10-09)

**Symptom (live production QA, real EC2 backend, real QA account, found while
closing out the Cancel-rollback anomaly from PR #63's own QA):** a map with a
saved, server-confirmed non-default `appearance` sometimes loaded showing the
plain default look instead — 1 failure in 4 cold loads of the SAME map in the
SAME fresh tab, no PATCH ever fired, server record correct throughout.
Reloading again (no other state change) then showed it correctly every time
— the signature of a timing race, not a data-loss bug. A side-agent note
independently reproduced the same symptom while this was mid-investigation.

**Root cause 1 (the actual miss):** `MindElixirView`'s mount effect — the one
that creates/refreshes the mind-elixir instance — keys on
`[data?.id, startFitPoll]` only, deliberately: a local "Áp dụng" PATCH
success must never re-trigger `recordToMindElixir`/`refresh()`. The old code
applied `data?.appearance` directly inside that SAME effect, inheriting its
blind spot: if the `data` object for the current id was first seen with
`appearance` still absent/stale, the canvas stayed on default forever —
nothing ever gave a later-updated `appearance` for that same id a second
chance to apply.

**Root cause 2 (found via Playwright against the fixture harness, narrow
viewport — ≤ `MOBILE_FIT_MAX_WIDTH`):** `applyReadableFloor`'s
`mind.scale()` (the mobile "floor the zoom at a readable minimum" call,
already an established part of the render lifecycle) rewrites every topic
element's inline style as part of recomputing the scaled layout. An
appearance applied before that pass runs gets silently overwritten — node
elements never remount, no React effect ever reruns or cleans up (confirmed
with an instrumented trace: the apply effect fires exactly once, no cleanup
log, yet the style is gone once the scale pass lands). jsdom never catches
this because it never lays anything out for real.

**Root cause 3 (same family, found the same way):** the dark-mode
`MutationObserver` effect's `mind.changeTheme?.(THEME)` call (added for an
earlier, unrelated bug — see the "Final QA fix" comment at its definition)
re-merges mind-elixir's own light/dark node-color palette, directly
overwriting the SAME inline `background`/`color` properties the appearance
engine sets. A theme toggle landing after an appearance apply silently reverts
it to the native theme colors.

**Fix:**
1. Split appearance application into its own effect, keyed on
   `[data?.id, data?.appearance, canvasReadyId, renderState]` —
   `canvasReadyId` is set by the mount effect only once `init()`/`refresh()`
   has actually run for the current id, so a late-arriving/updated
   `appearance` for the SAME id now gets a real second chance instead of
   being stranded.
2. The same effect also gates on `renderState === "ready"` — the exact
   settled signal `fitIfReady` itself already defines for "mind-elixir
   hasn't finished its own internal layout yet" — so the apply always runs
   strictly after every mind-elixir-internal pass for this mount, narrow
   viewport included, closing root cause 2.
3. `appearanceAppliedRef` makes the apply idempotent per
   (mapId, resolved-signature, mind instance) and restore-before-reapply:
   every run undoes exactly what the previous run applied (via the cleanup
   React always runs before the next effect body) before applying the new
   one — the mechanism that stops a connector `<style
   data-mm-appearance-connector>` tag (appended once per
   `applyLiveCanvasAppearance` call, never deduped by that function itself)
   from accumulating across a map switch, a same-map re-render, or a React
   StrictMode dev double-invoke (mount → cleanup → mount).
4. The dark-mode `changeTheme()` observer now reapplies the SAME resolved
   appearance (tracked in the same `appearanceAppliedRef`, including the
   resolved value itself so it can be reapplied without recomputation) right
   after its own `changeTheme()`/`layout()`/`linkDiv()` sequence, restoring
   its own previous connector `<style>` tag first — closing root cause 3
   without touching the unrelated bug that `MutationObserver` was originally
   added to fix.

**Regression:** `MindElixirView.appearanceColdLoad.test.jsx` — every race
shape requested: appearance arriving before/with/after the instance, A→B→A
(including the connector `<style>`-tag-leak check), a React StrictMode
double mount/cleanup/mount, unmount cleanup, and idempotent re-render.
Reaching `renderState === "ready"` in jsdom needs the same two fixtures
`MindElixirView.lifecycle.test.jsx` already established: real
`clientWidth`/`clientHeight` on `.me-container`, and a `linkDiv()` spy that
writes valid (non-`NaN`) `d` attributes, since jsdom never lays anything out
for real. `e2e-fixture/appearance-coldload.spec.js` — real-browser cold-load
visual QA at 1440×1024 and 390×844, light/dark, plus the A→B→A leak check;
needed a `?initialAppearance=<preset>` hook added to the dev-only fixture
harness (`FixtureHarnessApp.jsx`) since the harness builds `data`
synchronously and has no backend to carry a persisted appearance across a
reload otherwise. Checked via the node's own INLINE style
(`el.style.borderRadius`/`cssText`), never `getComputedStyle` — the root
role in this theme carries its own pre-existing `!important` accent-color
CSS, unrelated to Appearance V2, that wins the cascade visually regardless
of inline style (this is also the explanation for why the live QA session's
`men1` background stayed the map's own blue accent color despite Study
preset being genuinely, correctly applied underneath — a loose end from that
session, resolved here).

**Prevention:** an effect that applies something derived from a prop must
depend on every piece of that prop its own logic reads, not just whichever
field happens to key its sibling effect — "local save must never retrigger
the heavy mount effect" and "appearance must react to its own data" are two
different constraints and need two different effects. Any code that writes
inline styles to mind-elixir topic elements directly (not through
`applyLiveCanvasAppearance`) is a write hazard for Appearance V2 specifically
because they share the same DOM properties — `mind.scale()`,
`mind.changeTheme()`, and anything else discovered later in this family must
either run before the appearance effect's readiness gate or explicitly
reapply through the same `appearanceAppliedRef`-tracked path afterward.

## Appearance V2 — typography/padding/density must never touch the live canvas; a "default" preset must be a true no-op; `findEle` throws for collapsed nodes (fixed 2026-10-08)

**Symptom (closure-pass measurement, caught before any implementation commit):**
Mind Elixir's live `me-root` moves 14–420px purely from the container's CSS
flex-reflow centering whenever node padding, font metrics, or title wrap
change — independent of whether `linkDiv()`/`layout()` runs. A property
earlier assumed "LINKDIV_SAFE" (safe as long as a `linkDiv()` follows it) was
never actually safe on the real canvas: the reflow happens from the raw CSS
change alone, before any JS call. This ruled out ANY typography/padding/
density control on the live canvas, at any debounce.

**Symptom (self-review before first commit, flagged by a side-agent note and
verified independently):** the initial "default" appearance preset gave every
role `radius: 6, shape: "roundedRect"`. Since every map with no saved
`appearance` resolves through "default", shipping this would have restyled
every existing map on deploy — not just ones a user customizes.

**Symptom (found only via real-browser Playwright, never by jsdom unit
tests):** `mind.findEle(id)` **throws** (`FindEle: Node <id> not found, maybe
it's collapsed.`) for any node inside a currently-collapsed branch — it never
returns `null`. An early draft used `mind.findEle?.(node.id)`; optional
chaining only guards a *missing* method, not one that throws, so opening the
Appearance Editor against FIXTURE_MAP_A's own pre-collapsed node crashed the
whole React tree ("An error occurred in the `<AppearanceEditorDrawer>`
component"). Only surfaced because a Playwright smoke test timed out waiting
on a locator that had vanished from the DOM — no jsdom test exercises a real
collapsed node.

**Root cause:** (1) typography/padding/density are geometry-affecting by
nature of browser CSS flex layout, not by any mind-elixir API choice — no
amount of debouncing or batching linkDiv avoids the reflow. (2) the preset
author defaulted every role field to a visible value instead of a no-op
sentinel, so "default" was indistinguishable from "study"/"pastel" in kind,
just different numbers. (3) `findEle?.()` only null-guards; it does not
catch.

**Fix:** (1) typography/padding/density were downgraded contract-wide to
REFLOW_REQUIRED and excluded from the live canvas entirely — they exist only
inside Export Studio's own disposable offscreen scene
(`exportCanonicalFullMap`), never persisted via the appearance PATCH. (2)
`roleBase()` in both `mindMapAppearanceV2.js` and the BE mirror
`appearance.py` now defaults every field to `null`/`0`/`false`; "default"
preset uses bare `roleBase()` for every role; added `roleIsNoop(role)`, used
by the live-apply engine to skip touching an element/the container entirely
(not just write an equivalent no-op value) — proven by a jsdom test asserting
`el.style.cssText`/`container.style.cssText` stay byte-identical before/after
applying "default". (3) added `findEleSafely(mind, id)` (try/catch, mirroring
the pre-existing `findTopicSafely` pattern already used elsewhere in
`MindElixirView.jsx` for this exact mind-elixir behavior) in
`mindMapAppearanceLiveApply.js`; added a jsdom regression test with a fake
`findEle` that throws for one id, asserting the engine doesn't throw and
unaffected siblings still get styled.

**Regression:** `mindMapAppearanceV2.test.js` (`roleIsNoop` on every role,
default preset's canvas/connector all-default — "default preset is a true
no-op" section), `mindMapAppearanceLiveApply.test.js` ("default preset
applies zero DOM changes", "a collapsed/not-rendered node never crashes"),
`test_mindmap_appearance_v2.py::TestDefaultPresetIsATrueNoop` (BE mirror),
`e2e-fixture/appearance-editor.spec.js` (6-viewport/theme smoke matrix +
apply/undo/reset/PATCH-failure/map-isolation/export-override cases, all
against the real browser/DOM, not jsdom).

**Prevention:** never trust a "safe because X runs after it" argument for a
geometry-adjacent CSS property without measuring the live DOM directly —
reflow can happen from the style write alone. A preset meant to be the
no-change baseline must use the same no-op sentinel as "untouched", not a
visible default value re-used across presets. Any `mind.findEle`-style
lookup against mind-elixir must be try/catch, never optional-chained — it
throws for an ordinary, common state (a collapsed branch), not just a missing
method.

## Mind Map export had two triggers and a square checkbox marker (fixed 2026-10-06)

**Symptom:** the Export Studio opened from two places: the toolbar "Xuất" and an
overflow menu item "Mở Export Studio". The branch selection marker was an 18px
square, which covered node text, and its dialog subtitle showed "Export Studio".

**Root cause:** the overflow item was a duplicate of the toolbar trigger
(both call `setExportOpen(true)`). The marker was a single square box at the
parent's top-left, with no side awareness and no separate hit target.

**Fix:** remove the overflow export item and its group. Subtitle copy changes to
"Chọn phạm vi, định dạng và cách trình bày". The marker becomes a 20px circle
inside a 40x40 hitbox, anchored from the topic's own offsets on the outer top
corner (root: top-right), using mind-elixir's `me-main` lhs/rhs class for side.
The selection bar becomes a floating pill above the legend; on narrow screens it
is a bottom bar with safe-area padding, and the legend hides only in selection mode.

**Regression:** `MindElixirView.exportEntry.test.jsx` (fails on origin/main at the
overflow item and the subtitle), `mindmapBranchSelectionMarker.test.js` (side
attribute), `e2e-fixture/mindmap-branch-marker.spec.js` (20px/40px, placement,
click, keyboard, transform), `e2e-fixture/branch-export-visual.spec.js` (visual
states and measurements).

**Prevention:** one trigger per action. A new entry point must replace an old one,
not sit beside it. Measure overlays from the element they anchor to, not from a
wrapper that mind-elixir pads.

## Mind Map repair banner stayed after a long hidden Chat dwell (fixed 2026-10-06)

**Symptom:** a map that initialised while the Chat tab was active showed the
"Không thể dựng connector" error banner once the user switched to Mind Map,
and the map never became ready. Production reproduction: 7/7 at a hidden dwell
of 10000 ms or more; 3/3 ready at 9950 ms or less (QA account, 1440x1024).

**Root cause:** two parts.
- The NaN precursor is vendor-level. mind-elixir `linkDiv` writes
  `M NaN 0 Q NaN` connector paths when the container is 0x0. The sanitizer
  then neutralises them to `d=""`. Confirmed by stack trace.
- The banner is app lifecycle. `startFitPoll` used an absolute 10 s deadline
  counted from mount. The deadline expired while the pane was still hidden, and
  `setRenderState("error")` ran. Nothing restarted the poll when the pane became
  visible, so the error stayed until the user pressed Thử lại.
- The code comment said the ceiling was "2 minutes", but the code used 10 s.

**Fix:** the repair budget (`VISIBLE_REPAIR_TIMEOUT_MS`, still 10 s) counts only
time the container has real size. The budget starts on the first sized tick and
resets when the container drops back to 0x0. The poll stays at 16 ms while hidden.
Rejected: raising the deadline to 120 s only postpones the failure.

**Regression:** `MindElixirView.visibleRepairDeadline.test.jsx` (cases A and C
fail on `origin/main`, pass after the fix). `MindElixirView.renderLifecycle.test.jsx`
now asserts the visible-but-invalid error case, and a separate test asserts that a
never-sized container stays in `waiting_for_size` with no error.
`FE/e2e-fixture/mindmap-visible-repair-deadline.spec.js` holds Chat for 11 s
at three widths in light and dark (base fails at 1440 light, state `error`).

**Prevention:** a repair budget must count only time the output can actually be
repaired. Do not hide a timeout behind an absolute clock that starts before the
output is visible.

## Guided "Tạo sơ đồ mới" could take the legacy path before capability loaded (fixed 2026-10-05)

**Symptom:** on production, clicking "Tạo sơ đồ mới" sometimes did not open the
Guided dialog at widths 1023, 1024, and 1025 alike. The same width gave both
outcomes across repeat runs, so it was never a breakpoint issue.

**Root cause:** `SidebarRight` initialised `guidedCapability` to `false`. That
value means "guided is off", but it is also the value before
`GET /mindmaps/capability` resolves. A click in that window took
`runMindmapGeneration` (the legacy path) instead of waiting for the server
answer. With no source selected it only showed the toast "Vui lòng chọn ít nhất
một tài liệu", but with sources selected it would POST `/generate-mindmap`.

**Interim fix (superseded):** starting the state as `null` and opening Guided
unless capability was a confirmed `false`. That opened Guided before the server
confirmed it, which broke the server-authoritative rollout: non-QA and global-OFF
users could briefly receive Guided UI. Replaced by the state machine below.

**Fix:** capability is one of `loading | enabled | disabled | error` (the
request starts on mount, so there is no separate "unknown" state). A click
decides from the settled value only:
- `enabled`: open Guided once.
- `disabled` or `error`: run the legacy path once (error keeps the fail-closed
  policy, and the source validation still applies).
- `loading`: park ONE create intent, show "Đang kiểm tra tính năng…" with
  `aria-busy`, open nothing, POST nothing. Repeated clicks reuse the same
  intent. The request resolves once and runs the parked intent once.

The request runs once per mount, guarded by a ref. React StrictMode runs
effects twice in dev, and without the guard that issued a duplicate
`/mindmaps/capability` request. The settle path checks `mountedRef`, so an
unmount while loading never opens a dialog.

**Regression:** `SidebarRight.guidedCapabilityPending.test.jsx` (11 cases:
pending/true/false/error, rapid click, already enabled/disabled, non-QA mount
observer, unmount, validation toast) and `e2e-fixture/guided-capability-delay.spec.js`
(held capability response at 390, 1023, 1024, 1025, 1440).

**Prevention:** a tri-state gate needs a distinct value for "not known yet".
Do not reuse the `false` default as "off". Any action that depends on a server
flag must wait for the server answer and must not render the gated UI in the
meantime. Use the StrictMode-safe request guard for effects that fire requests.

## MindMap duplicate ownership, root-only collapse, and stale A↔B selection (fixed 2026-10-04)

The global workspace tabs had accumulated map/summary counts, dropdown state,
selection, and create actions even though MindMap already owned the same map
library in its contextual row. This produced two owners and a duplicate `+`
create trigger. Global tabs now switch modes only; the single 48px MindMap
artifact toolbar owns map identity, library/select/create, status, export, and
grouped overflow actions.

Mind Elixir 5.13 renders root children unconditionally: `expandNodeAll(root,
false)` collapses descendants but deliberately leaves level-one topics. The
application adapter now renders a root-only presentation by temporarily
withholding `root.children` for one synchronous `refresh()`, restoring the
same array immediately. It never recreates the instance, changes persisted
data, calls `scaleFit()`/`toCenter()`, or overwrites per-node `expanded` flags.
Real-package and Chromium tests assert one topic, zero tree connectors, exact
restore, and byte-identical viewport transform.

A real A→B fixture switch also exposed a separate render crash: the controller
selection still referred to an A node for one render, while Mind Elixir's
`findEle()` throws for missing/collapsed ids instead of returning null. Derived
toolbar state now uses a safe lookup and treats that transition as no
selection until the controller's id-keyed reset completes.

## PR #47 Guided idempotency could orphan a new usage reservation (fixed 2026-10-03)

`POST /generate-mindmap` reserved quota before the PostgreSQL Guided store
resolved `(user_id, idempotency_key)`. An `existing` or `conflict` outcome then
returned immediately. Historical jobs created before usage metering have no
`usage_reservation_id`, so their first retry created a fresh 8,000-token
reservation that remained `reserved` until lease expiry even though no worker
ran. The same audit found a query single-flight follower could return after a
failed admission retry without closing its reservation.

The route now releases only a reservation whose persisted `job_id` proves it
was created by the current losing submission and which the winning durable row
did not attach. This double check prevents releasing a concurrent winner's or
an existing in-flight job's legitimate reservation. Query readmission rejection
releases immediately because that path never reaches a provider. PostgreSQL
route tests cover historical completed/queued/running jobs, conflicts, exact
retries, two-process identical submissions, cache hits, and reservation/event
totals.

## PR #47 terminal usage publication and inactive gateway limit (2026-10-02)

Job pollers stop as soon as they observe `done`. Publishing that state before
the reservation aggregate was stored caused Chat/Summary/MindMap inline usage
to disappear nondeterministically. Usage-aware jobs now hold at
`UsageFinalize`, persist the safe aggregate, and publish their terminal state
last. Pure cache hits remain zero-charge; a semantic cache judge that actually
calls a provider is reported as provider usage instead of being disguised as a
free hit. The optional gRPC LLM gateway still has no usage fields in its
protobuf and must remain outside hard quota enforcement until that contract is
extended.

## PR #47 usage metering quota (2026-10-01)

The first implementation stored the usage ledger in `usage.sqlite`, created its
tables from request code, and protected quota with a process-local `RLock`.
That is not safe for multiple web/worker processes. The replacement uses the
existing SQLAlchemy/PostgreSQL infrastructure and an Alembic-owned ledger;
SQLite remains only as an explicit local unit-test adapter. The implementation
also records `period_start`/`period_end`, lease expiry, terminal reservation
statuses, and provider actual overage events. End-to-end reservation propagation
through every provider/worker execution path still needs separate verification.

## (2026-10-01) Usage metering rollout boundary

The durable usage ledger and quota API are additive and fail closed for usage
requests, but existing LangChain graph workers do not yet carry a user-scoped
reservation context through every streaming/retry path. Do not enable hard
quota enforcement globally until those call sites emit provider usage and
commit/release the reservation exactly once. Local/Ollama and embedding paths
must remain `estimated` or unmetered unless the provider returns official token
usage; never present an estimate as actual.

## (2026-10-01) Compact StudyMap workspace ownership

The workspace already keeps Chat/MindElixir/Summary mounted and uses overlay
surfaces for the inspector and map library. During the compact redesign, two
secondary collapse buttons were found on both source and inspector surfaces;
they duplicated the header owner and made the canvas chrome feel denser than
the available laptop viewport. Keep one close/collapse affordance per surface,
keep the inspector mounted, and change only presentation/offsets around the
existing state owners. Regression coverage lives in
`FE/src/components/Layout/compactWorkspace.test.js`.

## (2026-09-29) Export Studio document-export storage readiness — full audit

Consolidates and supersedes the Section 7 audit entry below for anything
specific to the NEW `mindmap_export` job type this round added. Read that
entry first for the general jobs-infrastructure findings (render.yaml is a
decoy, real production is AWS EC2 + docker-compose.prod.yml, no queue/Redis
anywhere); this entry is the export-file-specific follow-up.

**Where generated files are written**: `BE/app/domains/jobs/export_jobs.py`'s
`export_output_dir()` resolves `MEMORY_DIR` env var, falling back to
`BE_ROOT/memory` — the EXACT same resolution `app/domains/mindmap/store.py`'s
`db_path()` already uses for `mindmaps.sqlite`. Files land at
`<that>/exports/<job_id>.<ext>`, keyed by a server-generated UUID only.

**Do web and worker share this path?** There is no separate "worker"
process for this job type — `QUEUE_ENABLED=false` everywhere (Render and
AWS both), so export jobs run as an in-process daemon thread inside the
SAME Gunicorn worker that received the HTTP request (via the existing
`app.jobs.queue.enqueue_job` single switch point). No cross-process file
sharing is needed for this job type today. (The separate `mindmap-worker`
container in `docker-compose.prod.yml` is Guided Mind Map V3-only, a
different job type entirely, and does NOT run export jobs.)

**Does the production path survive a container restart?** Yes, on the
real AWS deployment — confirmed by reading `docker-compose.prod.yml`:
`backend`'s `JOBS_DB_PATH=/app/memory/jobs.sqlite` sits under the
`/opt/memvid/data/memory:/app/memory` HOST bind mount, and
`export_output_dir()`'s fallback (`BE_ROOT/memory` = `/app/memory` inside
the container, since `DATA_DIR=/app` and `BE_ROOT` resolves relative to
the app's own working directory) lands on that exact same durable volume.
**On Render Free** (the decoy backend, not real production — see the
Section 7 entry below), `DATA_DIR=/tmp/studymap` is explicitly ephemeral,
so export files there do NOT survive a deploy/restart/spin-down. This
distinction matters and is not hidden behind passing serializer tests.

**Token-signing mechanism**: `itsdangerous.URLSafeTimedSerializer`, reusing
`app.domains.auth.tokens._get_secret()` (same `AUTH_SECRET` resolution,
including its fail-closed behavior under `AUTH_REQUIRE_SECRET=true`) with
a dedicated salt (`mv-export-download-v1`) so the download-token namespace
can never collide with the bearer-token namespace.

**Token TTL**: 300 seconds (`DOWNLOAD_TOKEN_TTL_SEC`), re-minted fresh on
every `GET /mindmaps/exports/<job_id>` poll once status is `done` — a
client that keeps polling always has a valid token; one that stops polling
has ~5 minutes before it needs a fresh poll to download.

**File TTL / cleanup trigger**: no dedicated TTL on the file itself — it is
deleted the same moment its job ROW is pruned by the existing
`jobs_store.cleanup_terminal_jobs()` (default `JOB_RETENTION_DAYS=7`,
piggybacked onto the same rate-limited (`JOB_SWEEP_INTERVAL_SECONDS=300`)
maintenance sweep every job type already uses — see
`export_jobs.cleanup_terminal_export_files()`, wired into
`_run_jobs_maintenance()` in `app/main.py`). Verified with a real test
(`test_cleanup_removes_orphaned_export_file_once_its_job_row_is_pruned`).

**Maximum artifact size**: not explicitly capped beyond Flask's existing
global `MAX_CONTENT_LENGTH` (100 MB, `MAX_UPLOAD_MB` env-configurable) on
the REQUEST (map_image_base64 upload) — there is no separate cap on the
GENERATED output file size. A pathological map (very deep, very many
nodes) could in principle produce a very large PDF/DOCX/XLSX; nothing here
bounds that today. Flagged as a real gap, not fixed this round (would need
either a node-count ceiling on the request or a post-generation size check
before writing to disk).

**Maximum node count**: none enforced by the export path itself. The
mindmap GENERATION pipeline already caps map size (`MAX_NODES` in
`services/mindmap/pipeline/schema.py`'s `sanitize_nodes`), so in practice
every map reaching export already went through that ceiling — but the
export code path has no INDEPENDENT limit of its own if that upstream cap
were ever bypassed (e.g. a manually-edited record via `PUT /mindmaps/<id>`,
which does call `sanitize_nodes` too, so this is currently covered
transitively, not directly).

**Behavior when storage is unavailable**: if `export_output_dir()` can't be
created/written (disk full, permissions), the exception propagates up
through `run_export_job`'s own `except Exception` catch-all and lands the
job in `status="error"` with a generic message — never a silently "done"
job with no file, and never an unhandled thread crash that leaves the job
stuck at `running` forever (that class of failure is instead caught by
`sweep_stuck_jobs()`, see below). Not explicitly tested this round (would
need a real disk-full simulation); the code path is the same generic
exception handler already covering every other export failure mode.

**Lease recovery / worker restart** — the one real limitation: this job
type has NO dedicated lease-recovery/auto-resume path (unlike Guided Mind
Map V3, which has `recover_expired_jobs()` + re-enqueue logic in
`app/main.py`'s `_recover_guided_jobs`). If the process hosting an export
job's daemon thread crashes or restarts mid-export, the job row is left at
`status="running"` with a stale `updated_at`. The ONLY thing that catches
this is the generic `jobs_store.sweep_stuck_jobs()` (`JOB_STUCK_AFTER_
SECONDS=900` default — confirmed to have no `job_type` filter, so export
jobs ARE caught, verified by
`test_stuck_export_job_is_swept_like_any_other_job_type`), which marks it
`interrupted` — but nothing then automatically retries or resumes it. A
user whose export job died mid-flight sees `running` for up to 15 minutes,
then `interrupted`, and must manually resubmit. **This is an honest,
documented gap, not something to hide behind passing tests.**

**Verdict: PRODUCTION STORAGE GATE — PASS for durability of the file
itself (real bind mount, confirmed path resolution, real cleanup), but
WITH the lease-recovery gap above as a known, undocumented-until-now
limitation.** Given the durability question specifically (does the file
survive a restart) is answered yes on real production, and the recovery
gap is a availability/UX limitation rather than a data-loss risk (the
underlying mindmap data is never touched — only the export job's own
transient state), this does not block the release candidate on its own,
but should be read alongside the rest of this round's report before any
release decision.

## (ĐÃ SỬA 2026-09-28) MindElixirView's background-pan pointer capture hijacked clicks on the Export Studio selection bar

`MindElixirView.jsx`'s background-pan `pointerdown` handler (added to make left-click-drag
pan the canvas, working around a mind-elixir 5.13.0 internal bug — see that handler's own
long comment) calls `wrap.setPointerCapture(e.pointerId)` for any pointerdown whose target
doesn't match an exclusion list (`me-tpc, me-epd, .mm-floating-toolbar, .mm-legend,
.mm-fullscreen-corner`). The Export Studio multi-branch selection bar (`.mm-selection-bar`,
rendered as a descendant of the same pan-listening wrapper) was **not** in that list.

Effect verified with real Chromium (Playwright against `FE/fixture-harness.html`, NOT
jsdom): a `pointerdown` on the bar's "Tiếp tục"/"Xóa chọn"/"Hủy" buttons correctly hits the
button, but Chromium then redirects the synthesized `click` that follows to the
pointer-captured element (`wrap`) instead of the button — so the button's own `onClick`
never fires. No error, no console warning; the UI just silently does nothing. Confirmed by
instrumenting capture-phase `pointerdown`/`click` listeners on `document`: `pointerdown`
logged the `<BUTTON>` as target, `click` logged the `.mm-canvas-wrap` `<DIV>` as target.

**Root cause**: exclusion list incompleteness — a floating overlay added later
(`.mm-selection-bar`, part of this round's multi-branch export work) was never added to the
pan handler's target-exclusion selector.

**Why no existing test caught it**: every prior test of the selection bar's buttons ran in
jsdom (`MindElixirView.exportStudio.test.jsx`), and jsdom does not implement
pointer-capture-based click-target redirection — clicks there always land on the literal
button regardless of `setPointerCapture` calls. The behavior is Chromium-(and likely other
real-browser-)specific, invisible without driving an actual browser.

**Fix**: added `.mm-selection-bar` to the pan handler's exclusion selector
(`MindElixirView.jsx`'s `onDown`).

**Prevention**: any new floating/overlay UI rendered inside `canvasWrapRef` (toolbars,
selection bars, context menus, drawers) MUST be added to that same pointerdown exclusion
list, or its buttons will silently stop responding to clicks in a real browser while still
appearing to work in every jsdom-based test. This class of bug is exactly why the round's
own Section 10 mandate ("real files, real browser") exists — added a Playwright regression
test (`FE/e2e-fixture/export-studio.spec.js`, "regression: selection-bar buttons are not
hijacked by the canvas's background-pan pointer capture") against the real fixture harness
to guard it going forward.

## Guided durable worker integration: annotations must be available at module import (2026-09-21)

The first integration placed a typed dispatch helper above the `typing.Any` import
in `BE/app/main.py`. Python evaluates that annotation during module import, so the
application failed with `NameError: Any is not defined` before the existing release
hardening tests could load it. The fix imports `Any` before the helper. Prevention:
when adding module-level helpers during a split/import refactor, run an import smoke
test (or the narrowest existing pytest file) before running broader checks.

## (MỘT PHẦN ĐÃ SỬA 2026-09-03) Ba món nợ lộ ra khi wire retriever (Phase 2A)

**Mục 2 và 3 đã dọn** trong commit cleanup 2026-09-03: bỏ hẳn hai tham số chết khỏi
`build_query_graph` và chuỗi truyền `main.py -> wiring.py`. Lưu ý phân biệt: hàm
`store.search_index` VẪN SỐNG (có `test_store_precomputed` gọi thẳng) — thứ đã chết
chỉ là đường truyền tham số. `wiring.build_graphs` cũng VẪN giữ `index_meta_path`
vì mindmap/summary graph thật sự đọc nó.

**Mục 1 vẫn chưa sửa.**

Phase 2A gỡ đoạn `query_graph` tự dựng `HybridRetriever` và bắt buộc tiêm từ
`main.py`. Trong lúc làm, ba thứ lộ ra. Cả ba **cố ý chưa sửa**, vì sửa là ra
ngoài phạm vi "wire cái đã có".

### 1. `Retriever` Protocol hẹp hơn hợp đồng thật

`shared/interfaces/retriever.py` khai đúng một phương thức:

```python
def retrieve(self, query, *, selected_sources=None, top_k=6) -> List[RetrievedChunk]
```

Nhưng khi `USE_LC_ENSEMBLE=1`, node truy hồi đi qua
`ensemble_retriever.hybrid_retrieve_with_ensemble`, và hàm đó gọi tiếp
`retrieve_bm25_only` / `retrieve_faiss_only` — hai phương thức **không có trong
Protocol**. Nghĩa là một object khớp `Retriever` vẫn chết ở nhánh ensemble.

Nợ này **có từ trước** Phase 2A: injection đã được hỗ trợ từ lâu, chỉ chưa ai
dùng nên chưa ai va phải. Test hiện tại không bắt được vì `_qg_build.base_env`
đặt `USE_LC_ENSEMBLE=0`.

Sửa đúng cách là mở rộng Protocol cho đủ ba phương thức, hoặc để ensemble nhận
một Protocol riêng. Cả hai đều đụng `shared/interfaces` — việc của phase sau.

### 2. `search_index` đi qua bốn file để không làm gì

```text
main.py:29 (import) -> main.py:1423 -> wiring.py:42,83 -> query_graph.py:62
```

Trong thân `query_graph.py`, `search_index` xuất hiện **đúng một lần**: chính
dòng khai báo tham số. `grep -c search_index app/graphs/query_graph.py` = 1.

Chưa xoá: dọn tham số chết là task riêng, và trộn nó vào một commit refactor
kiến trúc làm diff khó đọc.

### 3. `index_meta_path` vừa trở thành tham số chết thứ hai — do chính Phase 2A

Trong `build_query_graph`, `index_meta_path` **chỉ** được dùng để dựng
`HybridRetriever`. Gỡ đoạn dựng đó đi thì nó còn đúng một lần xuất hiện: dòng khai
báo tham số. Đây là nợ MỚI, không phải nợ có sẵn — ghi rõ để lần sau không ai
tưởng nó vốn thế.

Chưa xoá vì cùng lý do với `search_index`, và vì xoá là đổi chữ ký, kéo theo
`wiring.py` + `tests/_qg_build.py`. Ba tham số chết (`search_index`,
`index_meta_path`, và bất kỳ cái nào lộ ra sau đó) nên dọn CÙNG một commit riêng.


## (CHƯA SỬA — ghi nhận 2026-09-02) `test_queue.py` có test phụ thuộc THỨ TỰ chạy

Trong lúc rút 6 job runner khỏi `main.py` (Phase 1), sau khi sửa 5 test stale thì chạy
riêng `pytest tests/test_queue.py` vẫn thấy 2 test đỏ:

- `test_stats_has_queue_block` — nhận 401 trong khi chờ 200
- `test_query_path_still_returns_job_id_not_queued`

Chạy cả bộ (`pytest -q`) thì cả hai xanh. Đây **không phải hồi quy của Phase 1**. Kiểm
chứng bằng cách lấy đúng file ở commit trước rồi chạy cô lập:

```bash
git show HEAD:BE/tests/test_queue.py > /tmp/test_queue_HEAD.py
# chạy riêng file này -> 3 test đỏ, gồm cả 2 test trên
```

Nguyên nhân: hai test đó dựa vào trạng thái mà test khác trong bộ dựng sẵn (phiên đăng
nhập / cờ hàng đợi), không tự dựng lấy. Chạy một mình thì trạng thái đó chưa có.

**Quy tắc cho các phase sau:** thấy test đỏ lúc chạy cô lập thì **đối chiếu với `HEAD`
trước khi đổ cho refactor** — `git show HEAD:<file>` rồi chạy đúng file đó. Đỏ ở cả hai
nghĩa là nợ có sẵn, không phải do thay đổi vừa làm.

Cố ý **chưa sửa** trong Phase 1: sửa fixture của 2 test này là đụng vào phần ngoài phạm
vi "chỉ di chuyển mã", và sẽ trộn lẫn thay đổi hành vi test vào một commit refactor
thuần. Để lại cho một commit riêng.


## (ĐÃ SỬA 2026-09-02) "Kết quả bài thi sai" — hoá ra một câu hỏng, một câu trả lời sai thật

Người dùng gửi link trang kết quả và nói kết quả sai. Tra thẳng DB attempt
`01597551-7868-481a-8eff-1c1dd01b1689`: `graded · 0.0/2.0 = 0% · đúng 0 / sai 2`.

**Trước khi kết luận, tôi đã đoán sai HAI lần. Ghi lại cả hai vì cách sai giống nhau:
kết luận từ một phép đo tóm tắt thay vì nhìn dữ liệu thật.**

1. *"Cả bốn lựa chọn gần như y hệt nhau, câu hỏi không trả lời được"* — dựa trên 34 ký
   tự đầu bị cắt khi in ra. In đủ thì thấy phần phân biệt nằm ở ĐUÔI và khác nhau thật.
2. *"Giao diện cắt mất phần đuôi nên không đọc được"* — grep `truncate`/`line-clamp`
   trong `QuizTaking.jsx` và `.answer-option`: **không có**. Chữ xuống dòng đầy đủ.

### Sự thật sau khi in đủ hai câu

**Câu 2 KHÔNG hỏng.** Bốn lựa chọn khác nhau rõ (kiến thức chung / dữ liệu nội bộ /
creative writing / citation). Người dùng chọn *"kiến thức chung, không cần citation"* —
sai thật với RAG. Chấm đúng.

**Câu 1 hỏng, nhưng không phải vì "nhìn giống nhau":**

```
[ĐÚNG] Retrieval-Augmented Generation là kỹ thuật kết hợp truy xuất thông tin từ kho dữ liệu…
[    ] RAG là kỹ thuật dùng LLM trả lời câu hỏi dựa trên dữ liệu nội bộ.
[    ] RAG là kỹ thuật dùng LLM trả lời câu hỏi dựa trên dữ liệu từ internet.
[    ] RAG là kỹ thuật dùng LLM trả lời câu hỏi dựa trên dữ liệu từ kho dữ liệu.  ← người dùng chọn
```

Ba "đáp án nhiễu" **đều là mô tả đúng về RAG**. Người học chọn một câu đúng nhưng không
phải chuỗi model chỉ định → bị chấm sai. Điểm 0% ở đây là **nửa do đề hỏng, nửa do trả
lời sai** — không phải "kết quả sai".

### Ngưỡng: đo, thấy không có khoảng trống, đo tiếp, rồi mới chọn

Lần đo đầu (max Jaccard giữa các cặp lựa chọn, 8 câu MC trong DB) cho một dải **liên
tục** 0.467 → 1.000, không có chỗ cắt. Đo thêm "tỉ lệ từ đầu giống nhau" cũng không tách
được (câu lành nhất lại có tiền tố chung 0.667).

Chỉ khi **đọc tận mắt** các ca ở ranh giới mới thấy đường phân chia thật:

```
dùng được : 0.467 · 0.700 · 0.722
hỏng      : 0.864 · 0.900 · 0.905 · 1.000 · 1.000
```

Khoảng trống nằm giữa **0.722 và 0.864** → `NGUONG_LUA_CHON_GIONG = 0.80`.

Con số 0.72 trong plan ban đầu **sẽ loại nhầm** câu 2 — câu hoàn toàn dùng được.

### Trần đã biết, viết thẳng vào mã

Đây là phép đo **CHỮ**, không phải nghĩa. Ca hỏng thật bị bắt vì ba nhiễu **tình cờ**
cũng giống nhau về chữ. Một bộ nhiễu diễn đạt khác hẳn nhưng cùng đúng về nghĩa thì luật
này **không bắt được** — muốn bắt phải kiểm bằng nghĩa (NLI/embedding), đắt hơn nhiều,
chưa làm.

### Regression

`test_quiz_lua_chon_trung.py` +3: ca hỏng thật (0.905) phải bị loại, ca dùng được (0.722)
phải được giữ, và một ca khoá **ngưỡng nằm trong khoảng trống đo được** —
`0.722 < NGUONG < 0.864`. Đổi ngưỡng ra ngoài khoảng đó là đỏ. `demo()` của
`rules.py` có cả hai ca biên.

### Phòng ngừa

**In đủ trước khi kết luận.** Hai lần đoán sai đều đến từ việc đọc bản in bị cắt 34 ký
tự. Khi so sánh chuỗi, in đủ chuỗi — hoặc in phần KHÁC NHAU, đừng in phần đầu.

**Không có khoảng trống trong dữ liệu = chưa được phép chọn ngưỡng.** Dải liên tục nghĩa
là chỉ số đang dùng chưa tách được hai nhóm. Hoặc tìm chỉ số khác, hoặc đọc tận mắt vài
ca ranh giới để biết nhóm thật nằm đâu — đừng cắt giữa cho có.

## (ĐÃ SỬA 2026-09-02) Quiz ra 2/10: ba nguyên nhân, và giả thuyết ban đầu của tôi sai

Người dùng báo *"Ra được 2 câu trên 10 câu đã chọn"*. Job `e31ace34`:

```
quiz_bu_cau job_id=e31ace34 co=2 thieu=8
quiz_bu_cau_xong tong=2                  <- vòng bù thêm được 0 câu
FR-13.7  Trùng câu hỏi đã nhận   12 câu
FR-13.2  Đáp án không khớp        2 câu
```

### Nguyên nhân 1 — lượt bù bị giấu mất 12/14 thứ model vừa viết

Prompt lượt bù chỉ liệt kê câu **được nhận**:

```
Đã có sẵn 2 câu dưới đây. Ra thêm 8 câu KHÁC HẲN, không lặp ý:
- Cau A?
- Cau B?
```

12 câu bị loại không có trong danh sách, nên model không biết mình vừa viết chúng và
viết lại y hệt → lại bị loại vì trùng. Bảo model "đừng lặp" trong khi giấu phần lớn thứ
nó vừa viết là **thông tin thiếu**, không phải model bướng.

**Fix:** `gom_da_co(accepted, tho)` — gộp câu được nhận + câu thô lượt trước, khử trùng,
câu được nhận đứng trước (vừa là thứ cần tránh, vừa là ví dụ tốt về hình dạng đạt yêu cầu).

### Nguyên nhân 2 — JSON hỏng thì VỨT CẢ LƯỢT

Đây là cái đắt nhất, và **phép đo đã bác bỏ giả thuyết đầu tiên của tôi**.

Tôi nghi "output vượt trần `num_predict=3000`". Đo thật trên gemma2:2b, cùng ngữ liệu
3801 ký tự:

```
 xin  ký tự ra   ~token  câu JSON  kết quả
   3      2019      747         3  OK
   5      2485      920         0  HỎNG      <- ca hỏng là ca NGẮN NHẤT
   8      5029     1862         7  OK
```

Một câu tốn ~230 token → 10 câu ≈ 2300–2500, **nằm trong** trần 3000. Hỏng **không theo
độ dài**. Nếu tin giả thuyết mà nâng `num_predict` hoặc cắt ngữ liệu thì đã đánh đổi ngân
sách để chữa một thứ không hỏng.

Sự thật: model nhỏ thỉnh thoảng trả JSON không hợp lệ, ngẫu nhiên. Và hậu quả mới là chỗ
đắt — `repair_json_text` đòi một khối `{...}` **cân bằng cho cả tài liệu**, nên 2485 ký tự
output bị ném đi **toàn bộ** dù bên trong có những object câu hỏi đã viết xong đàng hoàng.
Người dùng nhận 0 câu sau một phút CPU.

**Fix:** `vot_cau_hoan_chinh(raw)` — quét có nhận biết chuỗi, dùng **NGĂN XẾP** chứ không
phải bộ đếm mức ngoài cùng. Khi output bị cắt thì object ngoài cùng (`{"questions": […`)
không bao giờ đóng, nên gom ở mức 0 sẽ ra rỗng — đúng thứ cần cứu nằm **lồng bên trong**.
Parse riêng từng object cân bằng, chỉ giữ object có `question_text` (object `meta` lồng
bên trong cũng parse được nhưng không phải câu hỏi). Gọi TRƯỚC khi báo lỗi.

### Nguyên nhân 3 — `chunk_refs` bị bỏ (75% ở lần chạy trước đó)

Job `e4bfd2dd`: 9/12 câu mất vì FR-13.5. Đã siết prompt: `chunk_refs` ghi **BẮT BUỘC ở
MỌI câu** kèm hậu quả và một dòng nói thẳng "đây là lỗi bị loại NHIỀU NHẤT" — cùng khuôn
đã dùng cho `explanation`.

### Hai chỗ tự làm hỏng rồi tự sửa, ghi lại vì dễ lặp

1. **`cat >>` đẩy hàm mới xuống DƯỚI `if __name__ == "__main__": demo()`.** Test xanh
   (test import module, không chạy `__main__`) còn `python -m app.domains.quiz.generator`
   thì `NameError`. **Test xanh không chứng minh module chạy được.** Kho này có lệ
   `demo()` self-check đúng để bắt loại lỗi đó — phải chạy nó, không chỉ chạy pytest.
2. Lỡ commit `BE/_do_ngan_sach_tam.py` (script đo tạm) ở `e6b591a`; gỡ ở `e2fca45`.

### Phòng ngừa

**Đo trước khi sửa — kể cả khi giả thuyết nghe rất hợp lý.** "Output vượt num_predict"
giải thích được mọi triệu chứng, có con số ngân sách sẵn trong comment để hậu thuẫn, và
sai. Ba dòng đo (3/5/8 câu) tốn ba phút và đổi hướng toàn bộ bản sửa.

**Khi tầng phân tích cú pháp thất bại, hỏi "còn cứu được gì không" trước khi vứt.** Một
lượt gọi LLM là một phút CPU và một lần chờ của người dùng. `json.loads` hỏng không có
nghĩa là *mọi thứ* trong chuỗi đó đều hỏng.

## (ĐÃ SỬA 2026-09-01) CORS thiếu PATCH/PUT — mọi lần chọn đáp án đều hỏng, và log BE trông vẫn bình thường

Người dùng báo: chọn đáp án trong quiz thì hiện "Không kết nối được máy chủ. Kiểm tra
mạng rồi thử lại." Máy chủ vẫn chạy, `/health` 200.

**Bằng chứng quyết định — đếm trong log BE:**

```
OPTIONS /api/attempts/<id>/answers  200   x4
PATCH   /api/attempts/<id>/answers        x0
```

Bốn lần preflight, **không lần nào** request thật tới nơi.

```python
# main.py:130 — trước khi sửa
CORS(app, resources={...}, methods=["GET", "POST", "DELETE", "OPTIONS"], ...)
```

Thiếu `PATCH` và `PUT`. Trình duyệt đọc `Access-Control-Allow-Methods`, không thấy method
mình cần, và **chặn request thật trước khi gửi**. `fetch` ném `TypeError`; `moTaLoi` dịch
đúng theo thứ nó thấy thành "Không kết nối được máy chủ".

**Vì sao khó thấy:** preflight trả **200**. Nhìn log BE chỉ thấy `OPTIONS ... 200` nối
nhau, trông như mọi thứ bình thường. Không có dòng lỗi nào, không có 4xx/5xx. Thứ duy
nhất tố cáo là **cái không có mặt**: không có dòng `PATCH` nào.

**Hai tính năng chết hoàn toàn qua trình duyệt:**

| route | tính năng |
|---|---|
| `PATCH /api/attempts/<id>/answers` | lưu nháp đáp án — mọi lần chọn đáp án |
| `PUT /mindmaps/<id>` | lưu mindmap đã sửa |

**Đáng ghi:** cùng ngày, khi rà plan `mindmap-ux-v3`, Task 8 ("Edit → nút Lưu → PUT") được
đánh dấu ĐÃ LÀM vì route tồn tại ở `main.py:4616` và `updateMindmap` tồn tại ở
`utils/api.js`. Cả hai đều có thật — và trình duyệt **chưa bao giờ gọi được**. Kiểm sự
tồn tại của file/route không phải là kiểm hành vi.

### Regression

`BE/tests/test_cors_methods.py` — 4 test. Ca chính khoá hợp đồng bằng **hành vi**, không
bằng đọc mã nguồn: duyệt `app.url_map` (nguồn sự thật lúc chạy) lấy mọi method đang dùng,
rồi tự hỏi preflight và so. Thêm route `PATCH`/`PUT` mới mà quên CORS sẽ đỏ ngay. Kèm một
ca chặn hướng ngược lại: không được nới `Allow-Methods` thành `*`.

### Bẫy gặp lúc xác minh — ghi lại vì suýt kết luận sai

Sửa xong, test xanh, nhưng `curl` vào server thật **vẫn không có** header
`Access-Control-Allow-Methods`. Suýt kết luận "flask_cors không hoạt động như test".

Sự thật: tiến trình BE cũ **chưa bị dừng**, nó vẫn giữ cổng 8080, còn tiến trình mới in
"Running on http://127.0.0.1:8080" rồi ngồi im (Werkzeug không báo lỗi bind rõ ràng ở
đây). Đo được: test client trên app import trực tiếp trả đủ header, còn cổng 8080 thì
không — hai kết quả khác nhau cho cùng một mã là dấu hiệu **hai tiến trình khác nhau**.

Sau khi dừng tiến trình cũ, server thật trả:
`Access-Control-Allow-Methods: DELETE, GET, OPTIONS, PATCH, POST, PUT`.

### Phòng ngừa

**Preflight 200 không có nghĩa là request qua được.** Khi FE báo lỗi mạng mà BE vẫn sống,
hãy đếm **cặp** OPTIONS/method-thật trong log. Thiếu vế thứ hai là CORS chặn, không phải
mạng.

**Khởi động lại server thì phải DỪNG cái cũ trước.** Hai tiến trình cùng cổng cho ra một
hệ thống mà bản vá "không có tác dụng" một cách bí ẩn — và cách phân biệt rẻ nhất là so
kết quả qua cổng với kết quả qua test client trên cùng mã.

## (ĐÃ SỬA 2026-09-01) Giao diện tự bịa nguyên nhân câu hỏi bị loại — và chính tôi viết câu đó

Người dùng chạy thật, giao diện hiện:

> Ra được 7 câu trên 10 câu đã chọn. 12 câu bị loại vì không đạt kiểm chất lượng —
> **thường là do đoạn tài liệu tương ứng quá ngắn để ra đề.**

Vế sau là một **phỏng đoán trình bày như sự thật**, do tôi viết ở vòng 7 khi thêm dòng
thông báo này. Không có gì đo nó cả.

Lý do THẬT, tra từ `ai_validation_logs` của đúng job đó (e4bfd2dd):

```
FR-13.5  Thiếu chunk_refs                            9 câu  (75%)
FR-13.7  Trùng câu hỏi đã nhận                       2 câu
FR-13.1  multiple_choice cần ≥2 lựa chọn phân biệt   1 câu
```

**Không câu nào vì đoạn tài liệu ngắn.** Ba phần tư mất vì model không trích nhãn nguồn.

Nghịch lý đáng ghi: dữ liệu để nói đúng đã nằm sẵn trong DB từ FR-13.11 (log giữ nguyên
văn item bị loại + `rule_code`), và `count_by_rule` cũng có sẵn. Giao diện đoán trong khi
câu trả lời thật cách đó một truy vấn.

### Đã sửa

- `rules.ly_do_loai(rejections)` — đếm theo `rule_code`, trả câu mô tả nguyên nhân
  **chiếm đa số**. Mã lạ (luật mới thêm mà quên cập nhật bảng) vẫn trả một câu có nghĩa
  kèm mã, không im lặng — im lặng ở đây là quay lại đúng chỗ vừa sửa.
- `result` của job thêm `rejected_reason` + `rejected_by_rule`; `QuizSetup` chuyển sang
  router state; `QuizTaking` hiện "phần lớn do <nguyên nhân>" và **bỏ hẳn** câu đoán.
  Không có nguyên nhân thì kết thúc câu bằng dấu chấm, không bịa thêm.

### Và một số liệu nữa từ cùng lần chạy

```
quiz_bu_cau job_id=e4bfd2dd co=0 thieu=10
quiz_bu_cau_xong tong=7
quiz_job_done kept=7 rejected=12
```

**Lượt đầu ra 0 câu dùng được.** Cả 7 câu đều đến từ vòng bù (V8-3). Không có vòng bù thì
job này đã chết với "Không câu hỏi nào qua kiểm chất lượng" — người dùng thấy thất bại
hoàn toàn thay vì 7 câu.

Cũng trong lần này, luật gộp lựa chọn trùng (V8-1) bắt được **1 ca thật** ngoài đời, đúng
thứ người dùng báo lúc đầu.

Vì FR-13.5 chiếm 75%, đã siết prompt: `chunk_refs` giờ ghi **BẮT BUỘC ở MỌI câu** kèm hậu
quả và một dòng nói thẳng "đây là lỗi bị loại NHIỀU NHẤT" — cùng khuôn đã dùng cho
`explanation` ở V8-2.

### Phòng ngừa

**Đừng viết nguyên nhân vào giao diện nếu không đo nó.** Một câu "thường là do X" nghe
rất tự nhiên và không ai chất vấn — nhưng nó dạy người dùng một mô hình sai về hệ thống,
và khi họ làm theo (rút ngắn/kéo dài tài liệu) thì không có gì khá hơn.

**Có log rồi thì đọc log.** FR-13.11 sinh ra đúng để trả lời câu này. Khoảng cách giữa
"dữ liệu có sẵn" và "giao diện dùng nó" là chỗ phỏng đoán chui vào.

## (ĐÃ SỬA 2026-09-01) Nút "Huỷ" trong chat giờ huỷ thật — và nhả được slot LLM

Đóng phần trần còn lại của FE#12. Bản vòng 8 mới chỉ sửa LỜI (không hứa việc không làm);
lần này sửa VIỆC.

### Trước

Bấm Huỷ chỉ `abort()` request phía trình duyệt. BE không có đường huỷ cho job `query`:
`_CANCELLABLE_JOB_TYPES` không có `"query"`, và `query_graph` không gọi
`is_cancel_requested` ở bất kỳ đâu. Job chạy tới xong và **vẫn giữ slot LLM duy nhất** —
câu hỏi tiếp theo phải xếp hàng sau một truy vấn người dùng đã bỏ.

### Thứ tự bắt buộc, và vì sao

`main.py` có một comment cấm rất rõ: *"Thêm job_type vào đây CHỈ SAU KHI executor của nó
thật sự gọi `is_cancel_requested`"* — vì route trả `cancel_requested=True` cho một loại
job không ai đọc cờ sẽ làm FE hiện "Đang huỷ…" rồi treo tới hết TTL (known-issues
2026-07-17). Nên làm theo đúng thứ tự: graph đọc cờ **trước**, mở cổng **sau**, nối FE
**sau cùng**.

### Đã làm

1. `build_query_graph(da_huy=...)` — `_boc_huy(ten, fn)` bọc **cả 18 node**, đọc cờ TRƯỚC
   khi chạy node. State trả về trùng hình dạng nhánh dừng sớm sẵn có ở
   `retrieve_faiss_node` (`done=True` + `payload` + `status_code`), nhờ vậy mọi cạnh điều
   kiện xử lý nó y như một kết thúc bình thường — không phải sửa routing.
2. `QueryState.cancelled: NotRequired[bool]`. **Không có dòng này thì cờ rơi ngay ở cạnh
   kế tiếp** — LangGraph chỉ giữ field có trong schema. Bẫy đã ghi cho `IngestState`,
   lặp lại nguyên vẹn: `payload` sống sót vì có khai, `cancelled` biến mất vì không.
   Test đầu tiên đỏ đúng vì lý do này chứ không phải vì logic sai.
3. `_finalize_query_job` đọc `cancelled` **TRƯỚC** mọi nhánh lỗi. Lượt bị huỷ không có
   `answer` và cũng không có `error`, nên rơi xuống dưới là khối
   `not has_ans and not has_err` gán `"Unknown error"` → màn hình đổ lỗi cho hệ thống về
   việc người dùng vừa bấm dừng. Đúng bẫy đã gặp ở quiz vòng 8, ở một file khác.
   Và **không ghi lịch sử hội thoại** cho lượt bị huỷ: nó không có câu trả lời, ghi vào
   là bịa ra một lượt chưa từng hoàn thành rồi mang sang ngữ cảnh lượt sau.
4. `"query"` vào `_CANCELLABLE_JOB_TYPES`; `_query_da_huy` nối qua `wiring.py` vào graph
   production. **Mở cổng mà không nối dây thì đúng là thứ comment kia cấm** — cổng mở,
   route trả 200, và không có gì dừng cả.
5. FE `handleCancel` gọi `cancelJob(jobIdRef.current)`, lời báo theo đúng kết quả thật.

### Trần còn lại — nói ra, đừng giấu

Huỷ tới được ở **ranh giới node**, không cắt được node đang chạy: node là một request
HTTP tới Ollama, Python không cắt ngang được. Worst case = thời lượng node đó
(`AI_TIMEOUT_SEC=180` với `GenerateAnswer`). Muốn xuống nữa thì phải huỷ ở tầng HTTP
client, không phải ở đây. Lời trong giao diện viết đúng phạm vi này: *"Đã yêu cầu dừng
truy vấn. Bước đang chạy sẽ kết thúc rồi job dừng hẳn."*

### Regression

`BE/tests/test_query_cancel.py` — 11 test: dừng ngay khi cờ bật từ đầu; dừng ở ranh giới
node kế tiếp khi huỷ giữa chừng; không huỷ thì chạy bình thường; không truyền `da_huy`
thì hành vi y như cũ; **`da_huy` ném lỗi KHÔNG được biến thành huỷ** (sqlite khoá không
được giết job đang chạy tốt); không có `job_id` thì không tra cờ; finalize ghi
`cancelled` chứ không `error`; lượt bình thường vẫn `done`; không lưu lịch sử cho lượt bị
huỷ; `"query"` có trong danh sách huỷ được; và `ingest`/`short_answer_grading` **vẫn bị
từ chối** — đừng mở cổng cho loại job không ai đọc cờ.

### Phòng ngừa

**Đăng ký "huỷ được" và thật sự huỷ được là hai việc khác nhau.** Thứ tự đúng: executor
đọc cờ → mở cổng → nối FE. Làm ngược lại cho ra một nút bấm trả 200 và không dừng gì,
tệ hơn không có nút.

**Field không khai trong TypedDict của LangGraph thì biến mất giữa hai node.** Lần thứ
hai trong cùng kho (lần đầu: `IngestState`). Khi thêm một khoá state mới, khai schema là
bước một, không phải bước dọn dẹp sau.

## (ĐÃ ĐÓNG 2026-09-01) Ablation E0–E7: số hợp lệ ĐÃ CÓ SẴN trên R1, và "BM25 thắng dense" là kết luận sai

Đóng hai mục CHẶN. Hoá ra phần lớn công việc đã làm xong từ trước và không ai đọc lại.

### Đính chính hai chỗ playbook nói sai

1. Mục "(CHẶN — CẦN NGƯỜI QUYẾT) Ablation E0–E7 không chạy được" ghi *"`reports/
   evaluation/runs/` KHÔNG TỒN TẠI. Bộ ablation chưa chạy lần nào."* — **sai**. Thư mục
   có **20 run**, trong đó **thang E0–E7 đầy đủ trên `R1_structure`, mỗi thí nghiệm đủ
   30/30 truy vấn**.
2. Hàng rào `canonical extraction changed` nằm ở `index_builder.py:71` — nó chặn **dựng
   index**, không chặn **chạy thang**. Index `R1_structure` đã dựng sẵn nên nó không
   chặn gì cả. Mục cũ mô tả nó như cửa cuối cùng chặn mọi thứ.

### Số hợp lệ (25 truy vấn CÓ nhãn vàng — câu không nhãn không vào mẫu số)

| thí nghiệm | recall@6 | MRR | nDCG@6 |
|---|---|---|---|
| E0_bm25 · R2 | 0.8371 | 0.7467 | 0.7331 |
| **E0_bm25 · R1** | **0.8371** | 0.7467 | 0.7331 |
| E1_faiss · R2 | 0.2286 | 0.1213 | 0.1460 |
| **E1_faiss · R1** | **0.6971** | 0.6727 | 0.6379 |
| E2_hybrid · R2 | 0.4686 | 0.3313 | 0.3638 |
| **E2_hybrid · R1** | **0.7829** | 0.8213 | 0.7654 |
| E3_rerank · R2 | 0.6229 | 0.6080 | 0.5963 |
| **E3_rerank · R1** | **0.9029** | 0.9200 | 0.8917 |
| E4_nli · R1 | 0.9029 | 0.9200 | 0.8930 |
| E5_crag · R1 | 0.9029 | 0.9200 | 0.8930 |
| E6_full · R2 | 0.1114 | 0.0533 | 0.0657 |
| **E6_full · R1** | **0.9029** | 0.9200 | 0.8930 |
| E7_full_hitl · R1 | 0.9029 | 0.9200 | 0.8930 |

**Ba phép tự kiểm cho thấy bảng R1 đáng tin:**
- `E0_bm25` **giống hệt nhau ở cả hai index** (0.8371). Đúng như phải thế — BM25 thuần từ
  vựng, không đụng vector. Đây là biến chứng nội tại.
- `E1 < E2 < E3` đơn điệu tăng trên R1: hybrid hơn từng thành phần, rerank hơn hybrid.
  Đó là hình dạng của một hệ thống chạy đúng.
- Trên R2, `E6_full` = 0.1114, **tệ hơn cả E1**. Thang mà càng thêm thành phần càng tệ là
  dấu hiệu nền hỏng, không phải dấu hiệu thành phần vô dụng.

**Kết luận "BM25 thắng dense retrieval" là SAI.** Trên nền lành: dense 0.6971, hybrid
0.7829, rerank 0.9029. BM25 (0.8371) chỉ thắng dense đơn lẻ và thua hẳn khi có rerank.

E4/E5/E6/E7 trùng khít E3 ở chỉ số **truy hồi** là đúng: NLI/CRAG/HITL tác động ở tầng
sinh câu trả lời, không đổi thứ hạng truy hồi trong các cấu hình này. Đừng đọc đó là
"không đóng góp gì" — phải nhìn chỉ số QA.

**Cảnh báo khi viết báo cáo:** `n=50` ở E0–E3_R1 là **25 truy vấn × 2 lần chạy trùng**,
không phải 50 truy vấn. Trung bình không đổi (hai lần ra số y hệt) nhưng đừng viết 50.

### Sụp không gian: đo lại đủ bốn index, và phát biểu cũ chưa chính xác

```
index           n     cosine TB   canh nhau
production     188      0.6622      0.7820
R0_recursive   171      0.5091      0.5970
R1_structure   142      0.5117      0.6246
R2_late        142      0.9262      0.9950   <- sup
```

Production **cũng dùng late chunking** (`ingest_graph.py:165` gọi `embed_document`, y hệt
`index_builder.py:108`) mà **không sụp** — nhưng cạnh-nhau 0.7820 cao hơn R0/R1 (~0.60)
rõ rệt, tức một phiên bản NHẸ của cùng hiện tượng.

Nên phát biểu đúng không phải *"late chunking làm sụp không gian vector"* mà: **late
chunking làm span cạnh nhau giống nhau, mức độ tăng theo độ dài tài liệu, tới ngưỡng nào
đó thì sụp hẳn.** Corpus nghiên cứu có tài liệu 14550 token (vượt cửa sổ 8192); tài liệu
production ngắn hơn nhiều.

Phần "mean-pool vs CLS" trong mục cũ vẫn đúng cho **đường đánh giá** (truy vấn nhúng qua
sentence-transformers = CLS, tài liệu mean-pool), nhưng nó KHÔNG giải thích được vế
doc-side: production cùng mean-pool cả hai đầu mà vẫn có hiện tượng nhẹ.

### Hàng rào đã thêm

`BE/evaluation/suc_khoe_index.py` + gọi từ `evaluation/runner.py` trước `validate_dataset`.
Đo cosine trung bình và cosine chunk-cạnh-nhau của index sắp dùng; vượt 0.90 thì in cảnh
báo nêu rõ mọi số liệu rút ra sẽ vô nghĩa. Ngưỡng 0.90 nằm giữa khoảng trống đo được
(production 0.7820 ↔ R2 0.9950) nên không cần tinh chỉnh.

Đây **không phải** bản sửa late chunking. Nó không làm index hết sụp; nó làm việc sụp
**kêu lên** trước khi ai đó tiêu 15 giờ máy vào nó. Fail-open: hàng rào hỏng không được
chặn thang đo.

Regression: `BE/tests/test_suc_khoe_index.py` — 5 test, dựng IndexFlatL2 thật chứ không
mock faiss, gồm ca "không đo được KHÔNG phải là sụp" và ca khoá ngưỡng nằm giữa hai số
thật đã đo.

### Phòng ngừa

**Trước khi lên kế hoạch chạy lại, kiểm xem đã chạy chưa.** Hai mục CHẶN đứng một tuần
trong khi kết quả hợp lệ nằm sẵn trên đĩa. `ls reports/evaluation/runs/` là một lệnh.

**Một chỉ số hỏng thì im, một THANG hỏng thì lộ.** Bảng R2 tự tố cáo ở chỗ E6_full tệ hơn
E1 — thêm thành phần mà tệ đi là điều không hệ thống đúng nào làm được. Khi đọc kết quả
ablation, kiểm tính đơn điệu trước khi kiểm từng con số.

**Chỉ số không đổi giữa hai cấu hình không có nghĩa là thành phần vô dụng** — có thể nó
tác động ở tầng khác. E4/E5/E6/E7 trùng E3 ở truy hồi vì NLI/CRAG/HITL làm việc ở tầng
sinh câu trả lời.

## (ĐÃ ĐO + SỬA 2026-09-01) NLI nhanh hơn 764 lần sau khi đổi model — và phép đo đầu của chính tôi đã sai

Đóng mục "(CHƯA SỬA) NLI mDeBERTa chậm gấp ~250 lần dự toán FLOP".

**Đính chính trước:** mục cũ ghi "(CHƯA SỬA)" nhưng `BE/.env` **đã có** `NLI_ENABLED=0`
kèm đủ chú thích từ trước — đường (a) đã làm rồi. Phần thật sự còn treo là đường (b):
đổi sang model nhẹ hơn để **bật lại được**, vì ablation E4_nli của luận văn cần NLI bật.

### Số đo (`scripts/do_model_nli.py`, CPU, batch 2)

```
mDeBERTa-v3-base (279M, 12 lớp) : 128t  39.61s · 256t  69.39s · 512t 137.51s
MiniLMv2-L6      (107M,  6 lớp) : 128t   0.05s · 256t   0.09s · 512t   0.18s
```

**Nhanh hơn 764 lần trong khi chỉ ít hơn 2.6 lần tham số.** Đây là bằng chứng thẳng cho
chẩn đoán cũ: nút thắt không phải khối lượng tính toán mà là các phép gather/index tuần
tự của attention tách rời trong DeBERTa-v3. Kiến trúc attention thường không dính.

Một truy vấn (`NLI_MAX_PAIRS=3` × 512 token): **412.5s → 0.5s**.

(mDeBERTa đo được 137.5s ở đây so với 94s trong mục cũ — máy đang chạy BE và các việc
khác. Không đổi kết luận.)

### Chất lượng — và một phép đo sai của chính tôi

Lần thử đầu dùng tiếng Việt **KHÔNG DẤU**, ra kết quả đáng lo: mâu thuẫn chỉ đạt
0.489/0.529 (dưới ngưỡng 0.6, tức là sẽ không bao giờ kích), còn một cặp hoàn toàn không
liên quan lại được 0.387 và bị gán nhãn `entailment`. Suýt kết luận "model nhẹ hiệu chỉnh
kém, phải hạ ngưỡng".

Chạy lại với tiếng Việt **CÓ DẤU** — 6/6 đúng, tách bạch rất rộng:

```
mâu thuẫn : 0.997  0.992  0.997
kéo theo  : 0.002
trung lập : 0.019  0.178
```

`NLI_CONTRADICTION_THRESHOLD=0.6` nằm gọn trong khoảng trống giữa 0.178 và 0.992 —
**không cần chỉnh**. Lỗi nằm ở phép đo, không ở model: bỏ dấu là bỏ mất phần lớn tín hiệu
cho một model đa ngữ, và nó đẩy mọi phân phối về giữa.

### Đã đổi

- `NLI_MODEL` → `MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli` ở `shared/config.py`
  (cả hằng số lẫn `os.getenv` mặc định), `BE/.env`, hai `.env.example`,
  `docker-compose.yml`. `render.yaml` sửa chú thích cỡ model (~1.1GB → ~0.4GB).
- `NLI_TIMEOUT_SEC` 90 → 15. Hạn 90s là hạn cho model 137s/lượt; giờ 3 cặp mất ~0.5s nên
  90s không còn là hàng rào mà là một con số bỏ quên.
- `NLI_ENABLED` **giữ 0**. Bật hay không là quyết định về hành vi sản phẩm (NLI lọc chunk
  mâu thuẫn — dương tính giả sẽ cắt mất ngữ liệu đúng), và 6 mẫu chưa đủ để tôi tự quyết
  thay. Nhưng lý do cũ để tắt (quá chậm) đã hết.
- **`reports/evaluation/configs/*.yaml` — SÁU file, không chỉ E4.** `runner.py:59` đặt
  `os.environ["NLI_MODEL"]` từ YAML nên **YAML thắng `.env`** (đúng luật đã ghi ở mục
  "Ablation E0–E7 rò `.env`"): đổi model trong `.env` KHÔNG tới được thang đo. Đã đổi
  trong `E4_nli`, `E5_crag`, `E6_full_automatic`, `E7_full_hitl`, `source_tags_off`,
  `source_tags_on` — tất cả đều `nli: {enabled: true, ...}`. Thư mục `reports/` không nằm
  trong git (gỡ 2026-08-24) nên thay đổi này KHÔNG có trong commit; ghi ở đây là dấu vết
  duy nhất.

  Đây chính là mặt trái của luật "YAML là nguồn quyết định duy nhất": nó chặn được rò
  `.env` vào số liệu, và cũng chặn luôn mọi cải thiện đi qua `.env`. Sửa cấu hình
  production thì phải hỏi ngay: thang đo có bản sao riêng không?

### Phòng ngừa

**Phép đo sai trông y hệt phát hiện thật.** "Model nhẹ hiệu chỉnh kém, cần hạ ngưỡng" là
một kết luận hoàn toàn hợp lý, có số kèm theo, và sai — chỉ vì dữ liệu thử bị bỏ dấu.
Trước khi kết luận về một model đa ngữ, kiểm dữ liệu thử có đúng ngôn ngữ đích không, kể
cả dấu.

**Một hạn giờ phải theo model, không theo lịch sử.** `NLI_TIMEOUT_SEC=90` từng đúng và
thành vô nghĩa ngay khi model đổi. Mọi hằng số thời gian nên ghi kèm con số nó được suy
ra từ đâu, để lần sau biết nó còn hiệu lực hay không.

## (ĐÃ ĐO + SỬA 2026-09-01) Hạn rerank: nâng 10s lên 15s, và index production KHÔNG sụp như R2_late

Hai mục treo được đóng bằng hai phép đo. Script đo giữ lại trong `BE/scripts/`, chạy lại
được bất cứ lúc nào.

### Hạn rerank 10s — đo trên chunk THẬT, không phải văn bản tổng hợp

Mục cũ "(CẦN ĐỂ Ý) Hạn rerank 10s sát mép" đo bằng chunk tổng hợp 979 ký tự và kết luận
"chưa quyết". Đo lại bằng chunk thật lấy từ `index/chunks.sqlite`
(`scripts/do_han_rerank.py`) — 40 đoạn, TB **314 ký tự**, p95 496, max 498:

```
   k   p50 (s)   ket luan
   5      1.70   OK
  10      3.58   OK
  15      5.71   OK
  20      7.56   SAT MEP   (76% cua han 10s)
  30     11.51   VUOT HAN
```

Tuyến tính **~0.38s mỗi ứng viên**. Với độ dài này, hạn 10s bị chạm ở **~26 ứng viên**.
Đối chiếu đo cũ (979 ký tự, k=20 = 12.95s): chunk dài gấp ~3 thì chậm gấp ~1.7.

**Quyết: nâng `RERANK_TIMEOUT_SEC` 10 → 15, GIỮ `RERANK_CANDIDATE_K=20`.**

Vì sao nâng hạn chứ không giảm pool:
- Timeout ở đây là thời gian **vứt đi hoàn toàn** — hết giờ thì rơi về thứ tự gốc, đã
  tốn trọn 10 giây mà không đổi gì. Hạn đặt quá sát biến một tính năng thành một khoản
  phạt thời gian.
- Giảm `RERANK_CANDIDATE_K` là làm yếu đúng thứ đang muốn giữ: lessons-learned đã có mục
  "Rerank (Two-Stage Retrieval) cần candidate pool RỘNG ở Stage 1 mới có tác dụng".
- 15s cho k=20 ở độ dài hiện tại = 7.56s, còn **50% biên** — đủ cho tài liệu có đoạn dài
  gấp đôi.

Con số để lần sau chỉnh bằng số học chứ không đoán: `thời gian ≈ 0.38s × k` ở ~314 ký
tự/đoạn; nhân ~1.7 khi độ dài đoạn gấp 3.

### Index production KHÔNG dính lỗi sụp không gian của R2_late

Mục "(CHẶN) Late chunking mean-pool trong khi bge-m3 dùng CLS" để mở một câu hỏi: đó là
lỗi của riêng bộ đánh giá, hay index đang chạy cũng vậy? Đo
(`scripts/do_do_sup_khong_gian_vector.py`, chỉ đọc, không gọi model):

```
index production : 188 vector, dim 1024
cosine TB        : 0.6622   p50 0.6650   p95 0.8681
chunk canh nhau  : TB 0.7820

doi chieu: nhung thuong (R0/R1) 0.53-0.68 | late chunking (R2) 0.967-0.995, canh nhau 0.9999
```

**Không gian còn phân biệt được** — nằm đúng vùng của nhúng thường, không phải vùng sụp.

Thêm một nửa nữa của câu trả lời, đọc từ mã: `LateChunkEncoder.embed_query` cũng
mean-pool (`late_chunk.py`, `_mean_pool_texts`), nên trong production **truy vấn và tài
liệu cùng một không gian**. Lỗi "hai không gian" (tài liệu mean-pool vs truy vấn CLS qua
sentence-transformers) là chuyện của đường đánh giá, không phải của app.

**Nên phạm vi thiệt hại thu hẹp lại rõ ràng:** app truy hồi bình thường; thứ hỏng là
index `R2_late` mà thang E0–E7 dùng, và hậu quả không phải "chạy đánh giá bị lỗi" mà là
**kết luận rút ra từ nó sai** — bảng cũ (BM25 0.8371 vs FAISS 0.2286) dễ viết thành "BM25
thắng dense retrieval", trong khi sự thật là dense đang đo nhiễu trên một index sụp.

Ghi chú nhỏ: `cosine max = 1.0000` nghĩa là có vector trùng khít — nhiều khả năng một tài
liệu upload hai lần hoặc đoạn lặp. Không hại truy hồi, nhưng đáng để ý nếu số chunk phình.

### Phòng ngừa

**"Sát mép" không phải một kết luận, nó là một lời hẹn đo lại.** Mục cũ dừng ở "chưa
quyết" suốt một tuần vì thiếu đúng một bảng số. Khi ghi một mục CẦN ĐỂ Ý, ghi luôn phép
đo cần chạy để đóng nó.

**Đo trên dữ liệu thật, không trên văn bản tổng hợp.** Số cũ (979 ký tự) mô tả một kho
không tồn tại và làm vấn đề trông nặng gấp đôi thực tế.

**Một hạn giờ bọc công việc "được thì tốt" phải rộng hơn trường hợp bình thường khá
nhiều** — vì khi nó cắn, ta trả trọn thời gian chờ và không nhận lại gì.

## (ĐÃ SỬA 2026-09-01) Mười ba chỗ giao diện còn lại: hứa việc không làm, và coi hỏng là rỗng

Audit vòng 8, FE#8–#20 — nốt bảng frontend. Hai họ lỗi, và họ thứ nhất nặng hơn nhiều.

### Họ 1 — nói đã làm một việc chưa hề xảy ra

**FE#12 — nút "Huỷ" trong chat không gọi route nào.** BE **không có** `/query-cancel`:
`_CANCELLABLE_JOB_TYPES = {"mindmap", "summary", "quiz_generation", "study_map_generation"}`,
không có `"query"`, và `query_graph` không gọi `is_cancel_requested` ở bất kỳ đâu. Bấm
Huỷ chỉ `abort()` request phía trình duyệt — job vẫn chạy tới xong và vẫn **giữ slot LLM
duy nhất**. UI thì ghi "Đã huỷ truy vấn.", nên người dùng hỏi câu mới và không hiểu vì
sao phải chờ lâu.

Kèm theo: `setMessages(prev => [...prev.slice(0, -1), …])` xoá luôn **câu hỏi của người
dùng**. Lúc gửi chỉ tin nhắn `role: "user"` được đẩy vào (không có bong bóng AI giữ chỗ),
nên phần tử cuối chính là câu vừa gõ.

**Fix:** bỏ `slice(0, -1)`; đổi lời thành "Đã ngừng chờ câu trả lời. Máy chủ vẫn chạy nốt
truy vấn này, nên câu hỏi tiếp theo có thể phải đợi thêm một lúc."

**Trần còn lại, nói thẳng:** đây là huỷ phía máy người dùng. Huỷ thật cần
`query_graph` gọi `is_cancel_requested` giữa các node rồi mới thêm `"query"` vào
`_CANCELLABLE_JOB_TYPES` — comment ở `main.py:3509` đã ghi đúng thứ tự đó và cố ý chưa
làm.

**FE#13 — "Đã xóa" cho việc BE trả 500.** `try { await clearConversationContext(...) }
catch {}` rồi vẫn `showNotice("Đã xóa ngữ cảnh...")`; `handleDeleteHistory` còn tệ hơn —
`catch {}` rồi vẫn `setMessages([])`, nên người dùng tin đã xoá trong khi máy chủ giữ
nguyên lịch sử và vẫn đưa nó vào ngữ cảnh lượt sau. **Fix:** hỏng thì nói hỏng, và
**không** dọn khung chat.

**FE#9 — nộp bài luyện THÀNH CÔNG mà hiện dòng đỏ "Nộp bài luyện tập thất bại".** Một
`catch` bọc cả `submitPractice` lẫn `getPracticeComparison`; cái thứ hai chỉ là phần so
sánh trước/sau. **Fix:** bọc riêng, hỏng thì `setComparison(null)`.

**FE#10 — upload xong, `load()` hỏng → "Tải tài liệu lên thất bại" và mất cả danh sách**,
trong khi file ĐÃ lên. **Fix:** tách hai `try`; lỗi tải lại có lời riêng ("Đã tải lên
xong, nhưng chưa làm mới được danh sách").

### Họ 2 — coi "hỏng" là "rỗng"

**FE#11** — `Promise.all` bốn endpoint: một cú 500 của `/api/progress/overview` xoá sạch
danh sách tài liệu. **Fix:** `Promise.allSettled`, chỉ lỗi ở `listDocuments()` mới là lỗi
thật; ba khối tiến độ hỏng thì để trống chúng.

**FE#14** — `/mindmaps` hoặc `/summaries` hỏng → `setMindMaps([])` → "Chưa có sơ đồ nào
được lưu" cho người có đủ sơ đồ, và họ dựng lại từ đầu. Tab Tóm tắt còn không có cờ tải
nào nên hiện "Chưa có tóm tắt nào" **trong lúc đang tải lần đầu**. **Fix:** giữ nguyên
danh sách đang có, hiện lỗi kèm "Thử lại"; thêm `dangTaiSummary`.

**FE#15** — `StudyMapView` chỉ nhận map `status === "completed"`. Có job đang dựng ở tab
khác (hoặc vừa F5) thì trang hiện "Chưa dựng sơ đồ cho tài liệu này" **kèm nút mời dựng**
— bấm là job thứ hai tranh slot LLM với job thứ nhất. **Fix:** thấy map `processing`/
`pending` thì hiện trạng thái "Sơ đồ đang được dựng" + nút "Kiểm tra lại".

**FE#16** — poll `/sources/<id>/status` gặp lỗi mạng hoặc `!res.ok` là `stopPolling` im
lặng: thẻ đứng mãi ở "Đang phân tích tài liệu…" với thanh tiến trình đóng băng, không
lỗi, không bao giờ hết. **Fix:** cờ `matDauVet` — nói ra là đã hết theo dõi, kèm nút
"Theo dõi lại".

**FE#17** — tài liệu đang xử lý **biến mất** sau khi thu/mở lại cột trái hoặc F5:
`SidebarLeft` unmount thật, và `/list-indexed` chỉ trả về tài liệu đã index XONG. Người
dùng đọc là upload hỏng. **Fix:** `utils/nguonDangXuLy.js` — nhớ `source_id` + tên file
vào localStorage ngay khi nhận được id, dựng lại thẻ và theo dõi tiếp khi mount, quên khi
`ready`/`error`, tự hết hạn sau 6 giờ. Cùng bài học với `makeActiveJobStore`.

**FE#8** — job chấm tự luận chết ở BE thì attempt kẹt `submitted` **vĩnh viễn**: poll
thành công mọi lần, chỉ là trạng thái không bao giờ đổi, nên trần đếm-lỗi thêm ở commit
trước không cứu được. **Fix:** trần thời gian 5 phút (khớp `STALL_MS` của `jobPoller`),
hết thì nói thật là có thể việc chấm đã dừng, kèm nút "Chờ thêm".

### Nhóm nhẹ

**FE#18** — `if (body?.job_id) job.start(...)` không có nhánh `else` ở `QuizSetup` và
`ReviewGuide`: response thiếu `job_id` thì nút hết quay và tuyệt đối không có gì xảy ra —
người dùng bấm lại, lần này ra job thật, thành hai job cho một ý định.
**FE#19** — "Không xóa được tài liệu, kiểm tra console!" đổi thành lời cho người học.
**FE#20** — nút "Tải tài liệu" trong `EmptyState` thiếu `disabled={uploading}` (nút ở
thanh công cụ thì có), nên chọn file lần hai lúc đang tải tạo upload chồng.

### Regression

`FE/src/utils/nguonDangXuLy.test.js` — 6 test: nhớ được nguồn, quên khi xong, không tạo
bản trùng, quá hạn thì bỏ, localStorage rác trả rỗng không ném, thiếu `sourceId` thì bỏ
qua. Kho không có testing-library nên phần nối dây component dựa vào build + đọc lại
diff; phần logic tách được thì đã tách và test.

FE 230 passed (mốc 224), build OK, lint 70 (mốc 72 — giảm 2, không thêm).

### Phòng ngừa

**`Promise.all` biến mọi endpoint phụ thành endpoint bắt buộc.** Trang có một thứ chính
và vài thứ phụ thì dùng `allSettled` và chỉ ném khi thứ CHÍNH hỏng — nếu không, một cú
500 ở khối thống kê xoá sạch nội dung người dùng đến để xem.

**Một `catch` bọc hai lời gọi là một `catch` nói dối về một trong hai.** Lời báo lỗi mang
tên hành động đầu tiên, còn thứ hỏng là hành động thứ hai — và hành động đầu tiên thì đã
thành công.

## (ĐÃ SỬA 2026-09-01) Một khẩu súng đã lên đạn, một tài liệu nói ngược, một cờ xoá không ai đọc

Audit vòng 8, BE#10 và #11. Không cái nào đang hại ai **hôm nay** — đó chính là lý do
chúng sống lâu.

### BE#10 — nhánh điểm số chết trong `grading.py`, và nó đảo ngược

`_numeric_score` + hai field `vector_score` / `bm25_score`: **0 caller production**
(`query_graph` truyền `list[str]` ở mọi đường), **0 test nào đặt hai field đó**.

Nhưng nếu ai nối lại:

```python
# hybrid.py:428 — dist từ faiss.IndexFlatL2  => KHOẢNG CÁCH, nhỏ = tốt
RetrievedChunk(..., vector_score=dist)

# grading.py — gộp bằng max(), lớn = tốt, và kẹp trần 1.0
return max([lexical, *extras], default=lexical)
```

Hai quy ước ngược nhau gặp nhau: `min(1.0, max(0.0, score))` biến **mọi** khoảng cách
lớn hơn 1 thành `1.0` — "liên quan tuyệt đối". Chunk càng XA càng được chấm cao, và mọi
chunk đều ra `correct`.

Comment cũ còn ghi *"Sau Rerank, chunk là str"* — sai: nó là `str` từ **trước** rerank,
`RetrieveFAISS` đã đổi rồi. Và `tests/test_grading.py` truyền `RetrievedChunk` — một hình
dạng runtime không bao giờ sinh ra.

**Fix:** gỡ hẳn `_numeric_score` và nhánh gộp. `_relevance` giờ thuần lexical, đúng như
production vẫn chạy. `rerank_scores` giữ nguyên — nó là tín hiệu số DUY NHẤT được tin ở
đây, và nó vốn đã là điểm liên quan 0-1 chứ không phải khoảng cách. Comment ghi rõ: muốn
dùng điểm vector thật thì phải **đổi dấu và chuẩn hoá**, không phải kẹp trần.

### BE#11a — docstring `auth/service.py` nói ngược với mã

*"The @require_auth decorator is provided for FUTURE protected endpoints; it is NOT
applied to any existing app route in this phase (the app APIs stay open)."*

Route giờ gác bằng `_require_app_user()`. Câu đó đúng ở giai đoạn viết ra, sai từ khi
route bắt đầu gọi hàm kia — và nó nằm ngay đầu file mà người sửa auth đọc đầu tiên.

`require_auth` vẫn 0 caller. **Giữ lại nhưng nói thật vì sao:** `_require_app_user` trả
`(uid, error_response)` nên route quyết định được mã lỗi (404 thay vì 403 ở những chỗ
không được lộ sự tồn tại của tài nguyên) — decorator không làm được điều đó. Đây là lý do
kỹ thuật, không phải bỏ quên.

### BE#11b — "Xóa lịch sử chat" chỉ là một cái nhãn

`conversations.deleted_at`: ghi ở **đúng một chỗ** (`store.soft_delete`), đọc ở **không
chỗ nào**.

- `get_conversation` trả nó ra nhưng không route nào lọc.
- `ensure_conversation` upsert không xoá nó → hội thoại "đã xoá" vẫn nhận tin nhắn mới.
- `context_builder` chỉ đọc `context_reset_at` → lượt trước khi xoá **vẫn chảy vào
  prompt**.

Nên bấm "Xóa lịch sử chat" xong, gõ tiếp trong cùng phiên, và model vẫn nhớ những gì vừa
được yêu cầu xoá.

**Fix hai đầu:**

1. `context_builder.moc_chan(conv)` — lấy mốc **muộn hơn** giữa `context_reset_at` và
   `deleted_at`. Đường đọc không được phụ thuộc vào việc hàng đã được "sống lại" hay
   chưa: hàng bị xoá rồi để yên vẫn phải sạch.
2. `ensure_conversation` — hàng đã xoá mà có tin nhắn mới nghĩa là người dùng đang gõ
   tiếp: cho hàng sống lại (`deleted_at=NULL`) nhưng **đẩy `context_reset_at` tới thời
   điểm xoá**. Không làm bước này thì hàng mang cờ xoá vĩnh viễn trong khi vẫn tích tin
   nhắn — và bất kỳ đường đọc nào sau này bắt đầu tôn trọng `deleted_at` sẽ âm thầm giấu
   mất dữ liệu đang sống.

### Regression

`BE/tests/test_audit_vong8_hai_muc_cuoi.py` — 7 test: `_numeric_score` phải biến mất,
chunk lạc đề mang `vector_score=42.0` không được thành `correct`, chunk liên quan vẫn
`correct`, docstring auth hết khẳng định app API đang mở, hội thoại xoá rồi nhận tin mới
phải sống lại kèm mốc chặn, `moc_chan` lấy đúng cái muộn hơn, và đường đọc chặn đúng từ
mốc xoá — bắt tham số `after_ts` chứ **không** đọc mã nguồn bằng `inspect.getsource`.

### Phòng ngừa

**Mã chết mang hai quy ước ngược nhau là bẫy, không phải rác.** "Không ai gọi" chỉ đúng
tới lần refactor sau. Khi thấy một nhánh 0 caller mà nó trộn hai thang đo (khoảng cách vs
tương đồng, giây vs mili-giây, 0-1 vs 0-100), gỡ hẳn — hoặc sửa cho đúng — chứ đừng để
lại cho người sau tin rằng nó đã được kiểm.

**Một cột chỉ có đường ghi mà không có đường đọc thì tính năng đó chưa tồn tại.** Grep cả
hai chiều cho mọi cột trạng thái: `deleted_at`, `archived_at`, `disabled_at`. Ghi được mà
không ai đọc nghĩa là nút bấm trên giao diện đang nói dối.

## (ĐÃ SỬA 2026-09-01) Bốn chỗ hệ thống mất dấu: memory tree, sổ cái job, quiz đã xoá, câu chưa chấm

Audit vòng 8, BE#5–#8.

### BE#5 — memory tree im lặng tụt về chunk search khi kho lớn

`query_with_memory_tree` dựng `filtered_indices` (hai lần, có cả nhánh nới lỏng
`preferred_node_type`) rồi **không ai đọc nó**. Khối comment ghi "Build mask" nhưng không
có mask nào được dùng:

```python
search_k = min(strategy_top_k * 3, len(nodes_meta))   # hằng số, không liên quan tới mask
D, I = idx.search(qv, search_k)                        # quét TOÀN BỘ index
... lọc chủ sở hữu SAU khi search ...
if not scored:
    return None                                        # im lặng
```

FAISS xếp hạng trên toàn index. Ai sở hữu 2 trong 200 node thì 15 node gần nhất hầu như
đều của người khác, `scored` rỗng, hàm trả `None`, và chat tụt về chunk search — **không
log, không lỗi**, chỉ là câu trả lời tệ hơn. Overview / "nội dung chính" mất đường đi mà
không ai biết.

**Fix:** `_be_rong_tim(strategy_top_k, tong_node, so_node_duoc_phep)` — bề rộng tính
theo tỉ lệ: cần `k` node của một người sở hữu `p/n` thì trung bình phải quét `k*n/p`.
Giữ `k*3` làm sàn, chặn trên bằng `n`. Quét rộng ở đây rẻ: index memory-tree là node tóm
tắt, không phải chunk.

Và `return None` giờ in ra `memory_tree_khong_co_node_phu_hop duoc_phep=… tong=… quet=…`
— im lặng chính là thứ giúp lỗi này sống lâu.

### BE#6 — sổ cái `jobs` (Postgres) tồn đọng hàng `running` vĩnh viễn

`close_job` chỉ được gọi từ đường job chạy xong bình thường. **Bốn** đường kết thúc còn
lại — `sweep_stuck_jobs`, `mark_interrupted_jobs`, `reconcile_interrupted`,
`request_cancel` — chỉ ghi SQLite. Hàng Postgres tương ứng nằm `running` mãi.

Đó là sổ **kiểm toán**, và `ai_validation_logs.job_id` là FK trỏ vào nó: sổ nói job vẫn
đang chạy trong khi nó chết từ tuần trước.

Thêm: `close_job` map `"interrupted"` không có trong `STATUS_MAP` nên rơi về default
`"failed"` — kết quả đúng, nhưng không ai phân biệt được cố ý với bỏ sót.

**Fix:** `ledger.dong_theo_jobs_store()` gọi từ `_run_jobs_maintenance`, **trước**
`cleanup_terminal_jobs` (prune xoá hàng SQLite là mất thứ để đối chiếu). Hai luật, cả hai
nói được thành lời:

1. SQLite còn hàng và đã ở trạng thái cuối → đóng theo đúng trạng thái đó, mang theo
   `error_text`.
2. SQLite không còn hàng (đã prune) và hàng sổ cái cũ hơn 24h → đóng `failed`, kèm lý do
   ghi rõ **là suy ra chứ không quan sát được**.

Hàng `running` mới mà SQLite chưa có thì để yên: job vừa mở, chưa kịp ghi.

`STATUS_MAP["interrupted"] = "failed"` giờ tường minh (CHECK của Postgres không có
`interrupted`, không thêm status mới).

### BE#7 — xem lại kế hoạch ôn của một bài làm cũ → 500 traceback trống

`review/service._persist`:

```python
attempt = s.get(QuizAttempt, str(attempt_id))
if attempt is None:
    return None                                    # CÓ guard
document_id = s.get(Quiz, str(quiz_id)).document_id   # KHÔNG có guard
```

Quiz bị xoá (hoặc tài liệu gỡ) → `AttributeError` → 500. Hai dòng cạnh nhau, một dòng
cẩn thận một dòng không.

**Fix:** guard `None` → `return None`, đúng như dòng trên nó.

### BE#8 — 66.7% mà không biết vì sao, và sau 7 ngày thì không còn cách nào biết

`ungraded_count` (số câu tự luận LLM chấm hỏng) **chỉ nằm trong `result` của job**. Job
bị prune sau `JOB_RETENTION_DAYS=7`. Còn `QuizAttempt.percentage` thì ở lại DB vĩnh viễn
và chảy vào `progress.overview.avg_percentage`.

`/api/quizzes/results/<id>` không trả khoá này, nên mở lại trang kết quả là mất dấu ngay
cả trong 7 ngày đó.

**Phần TOÁN là cố ý, không đổi:** câu chưa chấm vẫn nằm ở mẫu số —
`tests/test_quiz_attempt.py:311` khoá `max_score == 3.0` với chú thích "câu chưa chấm
vẫn tính vào mẫu số". Docstring `grade_attempt` ghi "không bị cho 0 oan": verdict đúng là
`None`, nhưng **phần trăm thì y hệt như cho 0**. Chỗ hỏng là BÁO CÁO, không phải công
thức.

**Fix:** `save_grades(..., ungraded_count=)` ghi vào `QuizAttempt.metadata_json` — sống
lâu bằng attempt; `_attempt_public` lộ `ungraded_count` ra mọi endpoint đọc attempt.
Không có metadata = 0, không phải "không biết": trước khi có trường này thì mọi bài hoặc
chấm đủ hoặc đã mất dấu.

### Regression

`BE/tests/test_audit_vong8_bon_muc.py` — 10 test: bốn ca cho `_be_rong_tim` (nở ra khi sở
hữu ít, giữ nguyên khi sở hữu hết, không chia cho 0, không vượt kích thước index),
`STATUS_MAP` biết `interrupted`, `dong_theo_jobs_store` tồn tại, `_persist` không lấy
thuộc tính thẳng trên `s.get(Quiz, ...)`, `save_grades` nhận `ungraded_count`, và
`_attempt_public` lộ đúng số — kể cả ca không có metadata thì trả 0 chứ không bịa.

### Phòng ngừa

**Biến dựng ra rồi không ai đọc là một lỗi, không phải rác vô hại.** `filtered_indices`
tính đúng phần được phép — đúng thứ cần để chặn lỗi — rồi bị bỏ. Comment "Build mask"
làm người đọc sau tin rằng mask đã được dùng.

**Hai nơi giữ trạng thái thì phải có một đường đồng bộ, không chỉ một đường ghi.**
`jobs_store` và `jobs` cố ý tách nhau (đã ghi trong docstring của `ledger`), nhưng chỉ có
đường ghi lúc mở và lúc đóng-đẹp. Mọi đường kết thúc khác đều bỏ quên nơi thứ hai.

**Số đo ở lại vĩnh viễn thì lý do của nó cũng phải ở lại vĩnh viễn.** `percentage` sống
mãi trong DB còn `ungraded_count` chết sau 7 ngày — hai thứ giải thích cho nhau mà tuổi
thọ khác nhau thì phần giải thích luôn là phần mất trước.

## (ĐÃ SỬA 2026-09-01) CRAG không bao giờ kích nhánh sửa sai — thước đo tự cộng điểm cho chính nó

Audit vòng 8, BE#4. `INCLUDE_CHUNK_SOURCE_TAGS=1` (`.env:183`, đang bật) khiến
`RetrieveFAISS` dán nhãn lên đầu mọi chunk:

```python
chunks_with_citation.append(f"[Nguồn: {item.video_stem}, đoạn {item.chunk_id}]\n{txt}")
```

`state["retrieved_chunks"]` sau đó đi thẳng vào `grade_documents`, và `_relevance`
tokenize **cả cái nhãn**. "nguồn" và "đoạn" là hai từ cực phổ biến trong câu hỏi tiếng
Việt, nên chunk lạc đề ăn điểm chỉ nhờ thứ **chính hệ thống vừa dán vào nó**.

Đo lại trên máy (`CRAG_RELEVANCE_THRESHOLD=0.25`):

```
câu hỏi : "đoạn nào trong nguồn nói về tích phân"
chunk   : "Công ty ABC thành lập năm 1998 tại Hải Phòng, chuyên vận tải biển."

trước sửa   không nhãn -> 0.0   wrong        có nhãn -> 0.25  correct   (vừa đúng ngưỡng)
sau sửa     không nhãn -> 0.0   wrong        có nhãn -> 0.0   wrong
```

Grade luôn ra `correct` thì `RewriteQuery` và `CRAGFallback` **không bao giờ chạy**. Cả
tầng CRAG thành trang trí, và câu hỏi lạc đề vẫn được trả lời từ ngữ liệu không liên quan
— đúng thứ CRAG sinh ra để chặn.

### Vì sao lỗi này sống lâu

Mọi test trong `tests/test_grading.py` đều truyền **chuỗi trần**. Không test nào đưa vào
một chuỗi có tiền tố `[Nguồn: ...]`, tức là không test nào chạy đúng hình dạng dữ liệu mà
production luôn tạo ra. Lưới có, nhưng giăng ở chỗ không ai đi qua.

### Fix

`app/domains/retrieval/citation.py` — **hai chiều nằm cùng một chỗ**: `nhan_nguon()` dựng
nhãn (query_graph gọi), `bo_nhan_nguon()` gỡ nhãn ở ĐẦU chuỗi (grading gọi trong
`_chunk_text`). Trước đây chiều dán nằm trong `query_graph` còn chiều gỡ **không tồn
tại**; giờ đổi hình dạng nhãn là đổi một chỗ.

Chỉ gỡ nhãn ở **đầu** chunk: nhãn nằm giữa thân bài là nội dung của tài liệu, không phải
thứ ta dán vào.

Không đụng `rerank_scores` — đó là tín hiệu độc lập từ cross-encoder, và nó vẫn phải
thắng được lexical như thiết kế.

**KHÔNG tắt `INCLUDE_CHUNK_SOURCE_TAGS`.** Nhãn có ích thật ở prompt: nó là thứ cho model
trích nguồn. Vấn đề chưa bao giờ là cái nhãn, mà là chấm điểm trên chuỗi đã bị mình thêm
chữ vào.

### Regression

`BE/tests/test_grading_nhan_nguon.py` — 6 test: round-trip dán/gỡ, không có nhãn thì giữ
nguyên, chỉ gỡ ở đầu, **chunk lạc đề có nhãn phải ra `wrong`** (ca chính), chunk thật sự
liên quan vẫn `correct`, và gỡ nhãn không làm mất điểm rerank.

### Phòng ngừa

**Đừng chấm điểm trên chuỗi mình vừa thêm chữ vào.** Bất cứ khi nào một tầng làm đẹp dữ
liệu cho tầng sau (nhãn trích dẫn, tiền tố vai trò, header markdown), hỏi ngay: còn ai
khác đọc chuỗi này để **đo** cái gì không? Nếu có, tầng đo phải nhận bản gốc.

**Và test phải mang đúng hình dạng dữ liệu của production.** Chuỗi trần trong test còn
production luôn có tiền tố thì bộ test đang đo một hệ thống khác.

## (ĐÃ SỬA 2026-09-01) Bảy chỗ giao diện nói sai về việc vừa xảy ra

Audit vòng 8, phần frontend. Bảy lỗi, một họ: **giao diện báo cáo một thứ khác với thứ
thật sự xảy ra.** Nặng nhất là hai cái ăn mất câu trả lời của người học.

### FE#5 + FE#6 — lưu nháp hỏng thì mất lô đáp án, rồi nộp bài thiếu mà vẫn báo xong

`QuizTaking` dọn sổ nháp NGAY TRƯỚC `await`:

```js
const batch = pendingRef.current;
pendingRef.current = {};          // <- mất trắng nếu request hỏng
await saveAnswers(attemptId, batch);
```

Gửi hỏng thì lô ấy biến mất, nhưng ô vẫn tô mực và bộ đếm vẫn ghi "N/M đã trả lời" —
giao diện nói đã lưu, server không có.

Và lỗi thứ hai chồng lên: sau một lần lưu hỏng, bấm "Nộp bài" thì `pendingRef` đã rỗng
nên submit đi **không kèm mấy câu đó**. `submitAttempt` trả 200, điều hướng sang trang
kết quả như một lần nộp bình thường. Câu bị chấm như chưa trả lời, không ai nói gì.

**Fix:** `FE/src/utils/soNhap.js` — sổ nháp có `traLai(lo)`. Gửi hỏng thì lô quay lại sổ;
lần gửi sau, hoặc lúc nộp, mang nó đi lại. `traLai` KHÔNG đè giá trị người dùng vừa đổi
trong lúc request còn bay (`{...lo, ...cho}`) — trả một đáp án cũ đè lên đáp án mới hơn
cũng là mất dữ liệu, chỉ khó thấy hơn.

Lúc nộp, `saveAnswers` hỏng thì **ném tiếp**, không nộp: nộp khi chưa chắc server có đủ
đáp án là biến một lỗi mạng thành một điểm số sai.

Bộ đếm hết nói dối: có câu chưa lên được server thì nó ghi "N câu chưa lưu được" thay vì
"N/M đã trả lời".

### FE#7 — một cú poll trượt mạng xoá sạch trang kết quả đã chấm

`error={error}` không kẹp `!result` (khác `QuizTaking` và `StudyMapView` ngay cạnh), nên
lần hỏi NỀN hỏng là cả trang thành thẻ đỏ "Không tải được kết quả" — kể cả khi kết quả đã
chấm xong và đang hiển thị.

Tệ hơn: effect poll phụ thuộc `[result, load]`. Lần hỏi nền hỏng thì `result` **không
đổi**, effect không chạy lại, vòng hỏi chết lặng — trang đứng mãi ở "đang chấm".

**Fix:** lỗi nền tách khỏi lỗi tải đầu (`loiNen`, hiện thành một dòng kèm nút "Thử lại",
không thay cả trang); `error && !result` cho khung; thêm `nhip` vào dependency để vòng
hỏi tự lên lịch lại; và trần `MAX_CONSECUTIVE_FETCH_FAILURES` mượn từ `jobPoller` để năm
lần trượt liên tiếp thì thôi, đừng nện mãi.

### FE#4 — "Luyện thêm 5 câu" bấm ba lần ra ba job

Đúng lỗi Q1 vòng 7, chưa vá ở trang này: `disabled={job.running}` mà `job.jobId` chỉ có
SAU khi 202 về. Giữa lúc bấm và lúc đó nút vẫn bấm được, và không có spinner (`busy`
cũng phụ thuộc `job.running`). Mỗi lần bấm là một job tranh 1 slot LLM.

**Fix:** nút đọc chính cờ `practiceFor` — đặt TRƯỚC `await` — chứ không đọc `job.running`.
Kèm `useEffect` mở khoá khi `job.error`: job hỏng thì `onDone` không chạy, không có điều
hướng nào, và trang sẽ khoá vĩnh viễn cho tới khi F5.

### FE#1 — thu cột trái lại thì vẫn nã server mỗi 1.5 giây, mãi mãi

`SidebarLeft` unmount thật khi thu cột (MainLayout thay nó bằng `PanelSpine`), nhưng
`pollingIntervalsRef` **không có `useEffect` cleanup nào**. Mỗi tài liệu từng ở trạng
thái đang xử lý để lại một interval sống sót.

**Fix:** effect cleanup dọn hết interval khi unmount.

### FE#2 — `/list-indexed` hỏng thì báo "Chưa có tài liệu nào" và XOÁ LUÔN lựa chọn

`.then((res) => res.json())` không kiểm `res.ok`. Body của 500/401 cũng là JSON hợp lệ,
nên `data.sources || []` biến lỗi thành danh sách rỗng: người có đủ tài liệu đọc được
"Chưa có tài liệu nào. Nhấn Thêm tài liệu để bắt đầu", và dòng
`setSelectedSources(prev => prev.filter(...))` ngay dưới xoá sạch lựa chọn nguồn của họ.

**Mất mạng không phải là "chưa có gì".** Cùng họ với `None` khác `0` ở backend.

**Fix:** `if (!res.ok) throw await _appError(res)`; trạng thái lỗi riêng kèm nút "Thử
lại"; không đụng vào `selectedSources` khi chưa biết server nói gì.

### FE#3 — upload hỏng vì 413/415/500 thì không có gì hiện ra

`alert` chỉ chạy cho 401/403/404; còn lại `continue` trong im lặng. Nút hết quay, danh
sách không thêm gì, không một chữ nào. Người dùng đọc là "bấm không ăn".

**Fix:** mọi mã lỗi đều để lại một dòng `<tên file>: <lời giải thích>` trong cột.

### Regression

`FE/src/utils/soNhap.test.js` — 6 test cho sổ nháp, gồm ca `traLai` không đè giá trị mới
hơn và ca `traLai(undefined)`. Sáu lỗi còn lại là nối dây trong component; kho chưa có
testing-library và **không thêm phụ thuộc chỉ để test chúng** — phần logic có thể tách
thì đã tách ra thành hàm thuần và test rồi.

### Phòng ngừa

Khi bắt lỗi, hỏi ba câu trước khi viết `catch`: (1) người dùng có mất dữ liệu gì không —
nếu có thì phải trả lại, không được nuốt; (2) màn hình sau `catch` có đang khẳng định
điều gì không còn đúng không; (3) vòng lặp hay timer nào vừa chết theo và ai bật lại.

Và: `res.json()` sau `fetch` **không** đảm bảo request thành công. `fetch` chỉ ném khi
mạng hỏng; 4xx/5xx là "thành công" với body lỗi. Thiếu `res.ok` là cách phổ biến nhất để
một lỗi máy chủ hoá trang thành "không có dữ liệu".

## (ĐÃ SỬA 2026-09-01) Ba cách job quiz kẹt: khoá vĩnh viễn, tự bị quét, huỷ không ăn

Audit vòng 8, phần vòng đời job. Ba lỗi khác nhau, cùng một hậu quả với người dùng: bấm
"Tạo quiz" rồi ngồi nhìn một thứ không bao giờ xong.

### BE#2 — giữ chỗ dedupe biến thành cửa khoá vĩnh viễn

Dedupe vòng 7 giữ chỗ TRƯỚC khi xếp hàng, kèm comment tự trấn an:

```python
# Giữ chỗ TRƯỚC khi enqueue: enqueue hỏng thì job nằm 'pending' và `sweep_stuck_jobs`
# dọn, chấp nhận được.
```

Comment nói dối. `sweep_stuck_jobs` docstring ghi rõ *"Pending KHÔNG bị đụng (job queue
có thể chờ lâu hợp lệ)"*, và `tests/test_jobs_retention.py::test_fresh_running_and_old_
pending_untouched` **khoá đúng hành vi ngược đó**. Pending mồ côi chỉ được dọn bởi
`reconcile_interrupted` lúc khởi động.

Nên: job xếp hàng xong mà không worker nào nhận (RQ bật nhưng không có worker, hoặc
`Thread.start()` ném) sẽ nằm `pending` mãi. Dedupe thấy `pending` ∈ `_QUIZ_JOB_SONG` nên
trả lại **đúng job chết đó** cho mọi lần bấm sau. Người dùng vĩnh viễn không tạo lại được
quiz cùng cấu hình; giao diện poll một job không bao giờ nhúc nhích.

**Fix hai lớp:**
- `_job_pending_da_chet()` — `pending` quá `QUIZ_PENDING_TOI_DA_GIAY` (mặc định 120s) thì
  dedupe không coi là đang sống nữa. Chỉ `pending`: `running` cũ là việc của
  `sweep_stuck_jobs`, đừng giẫm chân.
- `_quiz_job_nha_cho()` — route trả chỗ lại nếu `create_job`/`enqueue_job` ném. Chỉ xoá
  khi chỗ VẪN là của mình; request khác có thể đã chiếm, xoá nhầm thì mở lại đúng cửa sổ
  đua mà dedupe sinh ra để đóng.

Comment nói dối đã thay bằng comment nói đúng thứ đang xảy ra.

### BE#3 — job đang chạy tử tế tự bị quét thành `interrupted`

Giữa `progress=30` và `progress=70` là trọn lời gọi model. Không nhịp tim nào.

```
QUIZ_LLM_TIMEOUT_SEC=900  ×  MAX_ATTEMPTS=2   = tối đa 1800s im lặng
JOB_STUCK_AFTER_SECONDS=900                     ngưỡng quét
```

`_run_jobs_maintenance()` nằm ngay trong route poll của chính giao diện, nên chính cú
poll của người dùng quét job của họ. Sau khi bị quét, `interrupted` ∉ `_QUIZ_JOB_SONG`
nên dedupe mở cửa cho job mới — người dùng bấm lại và job thứ hai tranh 1 slot LLM. Đúng
lỗi vòng 7 quay lại bằng cửa khác.

Study map có `progress_cb` từng item; quiz là ngoại lệ duy nhất.

**Fix:** `_nhip_tim_job(job_id, moi_giay=120)` — context manager, thread daemon chạm
`updated_at` đều đặn, `finally` tắt. Bọc cả lượt chính lẫn lượt bù.

Thêm `jobs_store.touch_job()` thay vì `update_job(job_id, progress=...)`: báo một con số
tiến trình không có thật để giữ job sống là nói dối đúng chỗ người dùng đang nhìn.
(`update_job` không kwargs thì return sớm, nên không dùng thẳng được.)

Nhịp tim là việc phụ — hỏng thì im, không ném vào luồng job. Có test cho đúng ca đó.

### BE#9 — bấm Huỷ, "Đang huỷ…" đứng 15-30 phút

`quiz_generation` có trong `_CANCELLABLE_JOB_TYPES` và executor **có** gọi
`is_cancel_requested` — nhưng chỉ ở hai điểm kẹp NGOÀI `generate_questions`. Cùng họ với
known-issues 2026-07-17 ("Đang huỷ… 36% mãi"), đã sửa cho summary, chưa sửa cho quiz.

**Fix:** `generate_questions(..., da_huy=...)` kiểm cờ trước MỖI lượt.

**Trần còn lại, nói thẳng:** huỷ vẫn không cắt được một lời gọi đang chạy — đó là request
HTTP tới Ollama, Python không cắt ngang được. Worst case đi từ **hai** lượt xuống **một**
(`QUIZ_LLM_TIMEOUT_SEC`). Muốn xuống nữa thì phải huỷ ở tầng HTTP client, không phải ở đây.

**Và một lỗi kèm theo, phát hiện lúc nối dây:** job đọc `err` TRƯỚC khi đọc cờ huỷ.
`generate_questions` trả `err="Đã huỷ trước khi gọi model."`, rơi vào nhánh `err` →
`raise ValueError` → job `error` → màn hình hiện **"Tạo quiz thất bại"** cho một việc
chính người dùng bấm dừng. Đã đảo thứ tự: đọc cờ huỷ trước.

### Regression

- `BE/tests/test_quiz_job_ket.py` — 10 test: pending còn mới vẫn dedupe (không phá vòng
  7), pending quá cũ nhường chỗ, running cũ KHÔNG bị đụng, nhả chỗ đúng và không giẫm
  vào chỗ người khác đã chiếm, nhịp tim chạm `updated_at`, dừng hẳn khi ra khỏi khối,
  không làm hỏng job khi `touch_job` ném, và huỷ chặn được lượt gọi model tiếp theo.
- `test_quiz_generation.py::test_huy_giua_luc_goi_model_ra_cancelled_chu_khong_phai_that_bai`
  — khoá thứ tự đọc cờ huỷ trước `err`.

### Phòng ngừa

**Comment hứa một cơ chế thì phải grep xem cơ chế đó có thật không.** Comment vòng 7 hứa
`sweep_stuck_jobs` dọn pending; docstring của chính hàm đó nói ngược, và có hẳn một test
khoá hành vi ngược. Ba nguồn trong cùng một kho, hai nguồn nói thật, một nguồn nói dối —
và nguồn nói dối là nguồn người sửa sau đọc.

**Bước dài không có tiến trình để báo vẫn phải báo là mình còn sống.** Bất cứ chỗ nào có
thể chạy lâu hơn `JOB_STUCK_AFTER_SECONDS` mà không gọi `update_job` đều là ứng viên bị
quét. Đếm: thời lượng tối đa của bước × số lần thử.


## (ĐÃ SỬA 2026-09-01) Biết `session_id` của người khác là đọc được lịch sử chat của họ

Audit vòng 8, phần backend. Bảng `sessions` (`BE/sessions.sqlite`) chỉ có ba cột:

```sql
CREATE TABLE sessions (session_id TEXT PRIMARY KEY, updated_at REAL, history_json TEXT)
```

Không có `user_id`. Chữ ký hàm cũng không có chỗ để truyền:

```
get_history(session_id: str, *, limit_messages: int = 8) -> list[dict[str, str]]
append_messages(session_id: str, messages: list[dict[str, str]]) -> None
```

**Rào cản duy nhất:** `session_id` là `uuid4()` server sinh — không dò được. Nhưng nó
không phải bí mật: đi qua body request, localStorage, log proxy, link chia sẻ. Qua rào
đó thì không còn lớp nào chặn.

### Vì sao chốt kiểm chủ đã có không cứu được

`main.py` **có** kiểm chủ, nhưng nó nằm trong khối `if _conversation_enabled()`:

```python
history = _ss_get(session_id, limit_messages=8)      # đọc KHÔNG phạm vi
if _conversation_enabled() and ...:
    ...
    history = []      # chốt kiểm chủ — CHỈ chạy khi cờ bật
```

`CONVERSATION_CONTEXT_ENABLED` mặc định `False` (`shared/config.py:124`) và `BE/.env`
không khai khoá này → **đang chạy tắt** → chốt không bao giờ chạy. Cấu hình mặc định là
cấu hình rò.

Bật cờ thì rò bị chặn phần lớn, nhưng **do ngẫu nhiên**: `cache_key` được đặt nên chốt
chống cache-poisoning ở `query_graph.py:581` ném lịch sử đi. Không có logic quyền sở hữu
nào tham gia. Rò mở lại mỗi khi `cache_key` rơi về `None` — nguồn của chính người hỏi còn
`status=processing` (`query_graph.py:167`), hoặc Redis chết (`:207`).

### Và một tầng nữa ghi đè lên quyết định đã có phạm vi

`RetrieveFAISS` (`query_graph.py:312`) đọc lại `sessions_store` rồi **ghi đè**
`conversation_history` trong state — kể cả khi tầng route vừa quyết định để rỗng.

State của graph **không mang `user_id`** (kiểm: `grep user_id app/graphs/query_graph.py`
ra rỗng), nên node đó không có cách nào tự giới hạn phạm vi, kể cả nếu muốn. Lần đọc lại
ấy chỉ mua thêm những lượt vừa ghi vài giây trước.

### Chiều GHI cũng hổng

`main.py` (đường leader) và đường single-flight follower đều gọi `_ss_append(session_id,
...)` không kèm chủ. B hỏi trên phiên của A thì câu của B nằm luôn trong lịch sử của A —
lượt sau của A mang theo ngữ cảnh của người lạ.

### Fix

- `sessions_store`: thêm cột `user_id` + `ALTER TABLE` idempotent trong `init_db()` cho DB
  đã tồn tại (`CREATE TABLE IF NOT EXISTS` bỏ qua cả cột mới — dễ tưởng là đã xong).
  `get_history`/`append_messages` nhận `user_id` và kiểm chủ ở **cả hai chiều**.
- Hàng cũ chủ `NULL` chỉ khớp lời gọi cũng không có chủ, tức chế độ mở. Coi `NULL` là "của
  mọi người" thì rò vẫn nguyên với đúng những hàng đang tồn tại. `SESSION_TTL_HOURS=24`
  dọn hết trong một ngày.
- 5 call site trong `main.py` truyền chủ xuống. `get_session_history` gỡ hẳn khỏi
  `build_query_graph`, `wiring.py` và điểm nối ở `main.py`; `hist_patch` chết theo.

**Một guard trong hai hàm của store phủ cả 5 call site.** Vá ở từng route thì diff to hơn
mà vẫn sót đường nào chưa ai nghĩ tới.

### Regression

`BE/tests/test_sessions_store_chu_so_huu.py` — 9 test: chữ ký có chỗ truyền chủ, người
khác không đọc được, chính chủ đọc được, người khác không ghi đè được (chiều ghi), chế độ
mở không tự dựng rào, hàng cũ `NULL` không mở cho người đã đăng nhập, DB cũ chưa có cột
vẫn mở được và không mất dữ liệu, `session_id` rỗng không nổ, và `build_query_graph` không
còn nhận hàm đọc lịch sử.

**Không dùng `inspect.getsource`** trong nhóm test này — xem mục dưới về bẫy dịch dòng.

### Phòng ngừa

Kiểm quyền sở hữu **không được nằm sau một cờ tính năng**. Cờ tắt là đường mặc định, và
đường mặc định phải là đường an toàn. Nếu một chốt bảo mật chỉ chạy khi bật cờ, nó không
phải chốt — nó là hiệu ứng phụ.

Và: tầng dưới không được ghi đè quyết định của tầng đang giữ phạm vi. Muốn ghi đè thì phải
mang theo đủ ngữ cảnh để tự quyết — không mang được thì đừng ghi đè.

## (GHI NHỚ 2026-09-01) Test dùng `inspect.getsource` không chạy được song song với việc sửa chính file đó

Hai ca đỏ giả trong một lần chạy suite:

```
FAILED tests/test_upload_pipeline_holes.py::test_route_v2_co_goi_buoc_xoa_storage
FAILED tests/test_quiz_attempt.py::test_short_answer_quiz_is_graded_in_background
```

Chạy lại riêng: `2 passed`. Mã không sai. `inspect.getsource` lấy `co_firstlineno` từ
module đã nạp trong RAM rồi đọc **dòng hiện tại trên đĩa** qua `linecache`. Sửa
`app/main.py` (+50 dòng) giữa lúc suite chạy → nó trả về thân của hàm khác.

Suite BE mất ~22 phút. Cửa sổ đó đủ rộng để dính thường xuyên.

Hai luật rút ra:
- Đừng chạy suite đầy đủ trong lúc còn đang sửa mã. Số ra không dùng được.
- Đừng chạy **hai** lần pytest chồng nhau: chúng dùng chung Postgres/sqlite, và ca
  `test_progress_concepts_uses_latest_snapshot_not_a_running_sum` đỏ đúng vì lý do đó
  (chạy riêng thì xanh).
- Test khẳng định-cấu-trúc thì ưu tiên `inspect.signature` thay vì `getsource`: nó đọc từ
  object trong RAM, không đụng `linecache`, nên không dính bẫy này.


## (ĐÃ SỬA 2026-09-01) Quiz: đáp án trùng nhau, xin 10 nhận 5, lỗi mạng nói tiếng Anh

Audit vòng 8 — người dùng báo ba thứ trong một lần dùng: *"tạo ra đáp án có trùng A B C D
thì có thêm C hoặc D"*, *"tạo 10 câu như chỉ tạo ra 5 câu"*, *"fetch to failed"*.

Ba triệu chứng, **ba nguyên nhân gốc khác nhau**. Bằng chứng lấy từ log server và bảng
`ai_validation_logs` chứ không đoán:

```
quiz_job_done job_id=7ae6eb87 kept=5 rejected=5   -> 5x FR-13.3 "Thiếu explanation"
quiz_job_done job_id=a16c1454 kept=2 rejected=8   -> 7x FR-13.1 "question_type
                                                    'short_answer' không nằm trong
                                                    dạng đã yêu cầu" + 1x FR-13.2
quiz_job_done job_id=f97dc5d6 kept=3 rejected=2   -> 2x FR-13.1 (short_answer)
```

### V8-1 — tầng luật không soi mảng `options` một dòng nào

`validate_questions` kiểm `correct_answer` có nằm trong `options` không, nhưng **không hề
kiểm các lựa chọn có khác nhau không**. Chứng minh trực tiếp:

```python
q = {..., "options": ["A", "B", "C", "C"], "correct_answer": "C"}
validate_questions([q], allowed_chunk_refs=["c0"])
# -> accepted: 1, options giữ nguyên ['A','B','C','C']
```

Người học thấy C và D y hệt nhau. Nếu đáp án đúng là C thì câu đó không chấm công bằng
được — chọn "D" cũng là chọn đúng nội dung.

Một dòng thật từ `ai_validation_logs` cho thấy hình dạng output của model lỏng đến mức
nào: `type: true_false` mà `opts: ['Không có hạn chế', 'Hạn chế về độ chính xác',
'Hạn chế về hiệu suất']`.

**Fix:** gộp lựa chọn trùng theo `norm_text` (bỏ dấu, bỏ hoa/thường) **trước** khi đếm và
trước khi so đáp án; gộp xong còn dưới 2 lựa chọn phân biệt thì mới loại cả câu. Gộp chứ
không loại — câu 3 lựa chọn phân biệt vẫn dùng được, loại đi là người dùng mất câu hỏi
vốn dùng được (đúng nguyên tắc đã ghi ở đầu `rules.py`).

**Đừng đổ cho model.** gemma2:2b yếu là điều kiện vận hành đã chọn ở vòng 7 để đổi lấy
tốc độ (30 tok/s thay vì 3.66). Tầng luật sinh ra chính là để đỡ cho nó.

### V8-2 — system prompt dạy cả ba dạng, kể cả dạng người dùng đã tắt

`_SYSTEM` là **hằng số**, luôn mô tả đủ ba dạng kèm định dạng riêng cho `short_answer`.
Cấu hình thật (`question_types`) chỉ xuất hiện **một dòng** trong prompt người dùng:
`- Dạng câu hỏi được phép: multiple_choice, true_false`.

Model 2B nghe system prompt. Job a16c1454: người dùng tắt short_answer, model trả 7/10 câu
short_answer, tầng luật loại sạch 7 câu. **Xin 10 nhận 2.**

Tầng luật làm đúng việc của nó. Vấn đề là nó chỉ còn việc đếm xác.

**Fix:** `build_system(allowed_types)` — dạng nào không được phép thì **không xuất hiện**
trong chỉ dẫn, kể cả trong khối JSON mẫu (`"question_type": "{{TYPES}}"`). Prompt và luật
giờ sinh từ cùng một danh sách `question_types`. Nhân tiện siết hai chỗ model hay bỏ:
`explanation` ghi rõ BẮT BUỘC + hậu quả, `multiple_choice` ghi rõ 4 lựa chọn KHÁC HẲN NHAU.

### V8-3 — thiếu câu thì không có gì bù lại

`accepted[:question_count]` chỉ **cắt xuống**, không bao giờ bù lên. Job 7ae6eb87 mất 5/10
câu vì model bỏ `explanation` — V8-2 không chữa ca này, model 2B bỏ trường bắt buộc là
chuyện thường.

**Fix:** **MỘT** lượt bù, không hơn. Sau khi lọc, còn thiếu thì gọi lại đúng phần thiếu,
kèm danh sách câu đã có (`da_co`) để model không ra lại y hệt rồi bị loại vì trùng
(FR-13.7). Câu bù đi qua đúng tầng luật đó, đúng bộ `allowed_types` đó.

**Vì sao chỉ một lượt:** máy có 1 slot LLM (`MAX_CONCURRENT_LLM_CALLS=1`), mỗi lượt là ~1
phút người dùng ngồi chờ. Bù xong vẫn thiếu thì trả đúng số có được — `result` thêm khoá
`asked_count` để chênh lệch nói ra được, không im lặng.

Bù hỏng **không** làm hỏng cả job: quiz 5 câu vẫn dùng được, còn hơn ném đi 5 câu đã qua
kiểm chất lượng. `update_job(progress=80, current_node="BuSoCauThieu")` giữa hai lượt vừa
là báo tiến trình vừa là nhịp tim — không có nó, lượt bù kéo dài tổng thời gian im lặng
vượt `JOB_STUCK_AFTER_SECONDS=900` và job bị quét thành `interrupted`.

### V8-4 — `Failed to fetch` hiện nguyên văn cho người học

Chuỗi đó do **trình duyệt** sinh khi `fetch` không tới được máy chủ (`TypeError`). Tiếng
Anh, và không nói được phải làm gì.

`getUserFriendlyApiError` trong `FE/src/utils/api.js` xử lý đúng ca `TypeError` **từ lâu**.
Grep ra: **0 trang StudyMap nào gọi nó**. 14 chỗ trong `pages/study/*` hiện thẳng
`e?.message`. Không phải thiếu code — code có sẵn không ai nối vào.

**Fix:** `moTaLoi(e, duPhong)` trong `studyApi.js`, thay vào cả 14 chỗ. Không dùng thẳng
`getUserFriendlyApiError`: hàm đó đổi **mọi** lỗi lạ thành "Đã có lỗi xảy ra", nuốt luôn
thông báo tiếng Việt BE đã viết sẵn cho người dùng ("Phạm vi đã chọn không có chunk nào đã
index") — mất chúng thì người dùng hết đường tự sửa. `moTaLoi` chỉ thay ba nhóm: lỗi mạng,
lỗi quyền (401/403/404), và chuỗi `HTTP nnn` trần.

### Regression

- `BE/tests/test_quiz_lua_chon_trung.py` — 5 test: gộp trùng, trùng chỉ khác dấu/hoa
  thường, gộp xong còn 1 lựa chọn thì loại, đáp án đúng phải sống sót sau khi gộp, và
  lựa chọn khác nhau thì giữ nguyên thứ tự.
- `BE/tests/test_quiz_prompt_va_bu_cau.py` — 8 test: system prompt không được chứa dạng đã
  tắt (kể cả ở **lượt retry**), danh sách lạ/rỗng thì quay về đủ ba dạng, prompt bù nói
  đúng số còn thiếu và liệt kê câu đã có.
- `FE/src/utils/studyApiLoi.test.js` — 6 test, gồm ca khoá thẳng: chuỗi trả về **không**
  được khớp `/failed to fetch/i`.

### Phòng ngừa

Prompt và luật kiểm phải sinh từ **cùng một danh sách**. Hằng số prompt tả nhiều hơn cấu
hình cho phép thì tầng luật phía sau chỉ còn việc đếm xác — và người dùng chịu phần chênh.


## (ĐÃ SỬA 2026-08-29) Xoá tài liệu xong, bản gốc vẫn nằm trong bucket private

Audit vòng 6 — trace đường đi của một file từ lúc nhận tới lúc nằm yên.

Có **hai** route xoá, làm khác nhau:

```
POST   /delete-source     main.py:4064  -> CÓ gọi _storage.delete(obj)
DELETE /sources/<id>      main.py:4576  -> 6 bước dọn, KHÔNG bước nào chạm Storage
```

6 bước của route v2: backup -> xoá `input_docs` -> xoá chunk index -> xoá memory tree ->
xoá registry row -> xoá mindmap. Bản gốc trong bucket **không có trong danh sách**.

Tệ hơn: docstring của chính route đó ghi *"Xóa: 1. File gốc trong input_docs/ **và object
trên Supabase Storage**"*. Tài liệu hứa, mã không làm.

FE dùng route nào? `SidebarLeft.jsx:126` gọi `DELETE /sources/<id>` **trước**, chỉ rơi về
`POST /delete-source` khi cái kia hỏng. **Đường mặc định là đường không dọn.**

- **Hậu quả:** người dùng bấm xoá, giao diện sạch, file gốc nằm lại **vĩnh viễn** trong
  bucket private. Không đường nào dọn về sau. Với tài liệu học tập cá nhân thì "đã xoá"
  mà còn lưu là một lời hứa bị phá, không chỉ là tốn dung lượng.
- **Fix:** helper `_delete_storage_object(source_info)` dùng chung, gọi ở bước 2 của route
  v2. Guard `obj != input_path` **giống hệt `_don_file_tam`**: khi Storage chưa cấu hình
  hoặc upload lỗi thì `documents.file_path` chính là đường local, và bước xoá file local đã
  lo — gọi `storage.delete` với một đường dẫn đĩa là vô nghĩa.
- **Không nuốt im:** xoá hỏng thì in cảnh báo (bài học C5 vòng 2 — rác tồn kho có tính tiền).
  Response thêm `deleted_items.storage_object`: `None` = không có gì để xoá, `True/False` =
  đã thử và kết quả.
- **KHÔNG đụng route cũ.** `POST /delete-source` đang làm ĐÚNG HƠN route mới; việc cần làm
  là kéo route mới lên bằng nó.
- **Regression:** `tests/test_upload_pipeline_holes.py` — 5 test cho P1, gồm một khẳng định
  cấu trúc rằng route v2 có gọi bước này.

---

## (ĐÃ SỬA 2026-08-29) Ghi chunk vào Postgres hỏng thì im, tài liệu vẫn báo "xong"

`ingest_graph._persist_sections_and_chunks` bọc toàn bộ trong `try/except` với lý do đúng:

> "Lỗi ở đây KHÔNG chặn pipeline — index đã ghi xong, chat vẫn chạy."

Fail-open đó **đúng cho chat**. Nhưng trạng thái tài liệu không phản ánh gì:

- FAISS đã có chunk -> hỏi đáp chạy ngon.
- `document_chunks` **rỗng** -> quiz (`chunks_for_scope`), study map, review, gap analysis
  đều mất nguồn. Chúng đọc Postgres, không đọc FAISS.
- `set_counts(chunk_count=n)` nằm TRONG `try` -> hỏng thì `chunk_count` giữ `None`.
- Tài liệu vẫn đi tiếp tới `Finalize` -> `status = ready`.

Người dùng thấy "xử lý xong", chat chạy tốt, rồi tạo quiz thì gặp lỗi vô nghĩa. Chỉ có một
dòng `print` ở server. So sánh: mindmap/summary có `degraded_missing` để nói "xong nhưng
thiếu phần nào"; ingest không có gì tương đương.

- **Fix:** `_persist_sections_and_chunks` trả `bool`; kết quả đi vào
  `capabilities.structured_query`. Fail-open **giữ nguyên** — chỉ sửa phần BÁO CÁO.
- `chunk_count = 0` khi hỏng, thay vì để `None`: `None` là "chưa đo", `0` là "đã đo, rỗng".
- **Bẫy đã dính khi sửa:** `update_status` ghi `meta["capabilities"] = capabilities` —
  **THAY, không gộp**. Node `BuildMemoryTree` ghi capabilities sau nên xoá mất cờ. Không
  gộp ở tầng repository (gộp thì không caller nào tắt được một capability nữa) mà truyền cờ
  qua state.
- **Bẫy thứ hai:** `state.py` có sẵn comment *"LangGraph merge state chỉ giữ field có trong
  TypedDict"*. Thiếu dòng khai `structured_query: NotRequired[bool]` là cờ bị loại giữa hai
  node. Comment đó cứu đúng một lần.
- **Regression:** 3 test — hỏng thì `structured_query=False` + `chunk_count=0`, chạy tốt thì
  `True`, và một test khoá rằng field có trong `IngestState`.

---

## (ĐÃ SỬA 2026-08-30) Bấm "Tạo quiz" 5 lần = 5 job, 3 job chết vì tranh 1 slot LLM

Audit vòng 7 — trace một HÀNH ĐỘNG (bấm một nút) thay vì một FILE. Người dùng báo:

```
Tạo quiz thất bại
Gọi model thất bại: LLM busy (in-process): all 1 slots in use, waited 180.0s
```

Log server nói rõ hơn — **5 POST trong 2 giây**:

```
00:24:40 POST /api/quizzes/generate 202  x3
00:24:41 POST /api/quizzes/generate 202  x2
quiz_job_done   f97dc5d6 kept=3 rejected=2
quiz_job_failed 43e873d3 / 8ebf370b / 488b300d  err=... LLM busy: all 1 slots in use
```

**Một quiz ĐÃ RA XONG** (f97dc5d6) nhưng giao diện bám vào một job khác nên báo thất bại.

- **Q1 — FE không chặn bấm lặp.** `QuizSetup.onSubmit` không có cờ đang-gửi, nút submit
  không bao giờ `disabled`. Giữa lúc bấm và lúc 202 về, form **không đổi gì** — bấm thêm
  là phản xạ đúng. `job.jobId` (thứ thay form bằng `JobProgress`) chỉ được đặt SAU `await`.
  **Fix:** cờ `submitting` đặt TRƯỚC `await`, nút `disabled` + đổi nhãn "Đang gửi yêu cầu…".
  Mượn đúng khuôn `submitting` đã có sẵn ở `QuizTaking.jsx`.
- **Q2 — BE nhận job trùng vô điều kiện.** Cờ ở FE **không đủ**: F5, hai tab, app khác đều
  đi vòng qua nó. **Fix:** `_quiz_job_giu_cho()` — dedupe theo `(user_id, document_id,
  config)`; job cũ còn sống (`pending|running|processing`, cùng từ vựng với
  `list_active_jobs`) thì trả lại đúng `job_id` đó + `deduped: true`, không tạo job mới.
  **Kiểm-rồi-giữ nằm TRONG một lần khoá** — tách hai bước thì hai request cùng lúc đều
  thấy trống, đúng lỗi cần chặn. Test dùng `threading.Barrier(2)` khoá luật này.
  Giữ chỗ TRƯỚC khi enqueue (enqueue hỏng thì `sweep_stuck_jobs` dọn); giữ chỗ SAU thì
  cửa sổ đua quay lại.
  **Trần đã biết:** dict trong tiến trình, đúng cho `WEB_CONCURRENCY=1` mà compose đang ép.
- **Q4 — xin 5 câu, nhận 3, không ai nói gì.** `result` của job **có** `rejected_count`
  (`main.py:2590`) nhưng FE chưa bao giờ đọc khoá đó. Cùng họ với P2 vòng 6: chạy một
  phần thì phải nói ra là phần nào. **Fix:** `QuizSetup` gửi `{asked, kept, rejected}` qua
  router state, `QuizTaking` hiện một dòng khi `rejected > 0`.
- **Regression:** `tests/test_quiz_job_dedupe.py` — 6 test, gồm ca đua hai luồng và ca
  `get_job` trả `None` (job bị dọn) không được biến thành cửa khoá vĩnh viễn.

**Không đụng `MAX_CONCURRENT_LLM_CALLS=1`.** Một slot là ĐÚNG cho CPU không GPU: hai lời
gọi song song trên cùng CPU không nhanh hơn, chỉ chia đôi tốc độ và gấp đôi bộ nhớ.

- **Q3 — ba con số của cửa sổ ngữ cảnh không khớp nhau.** `QUIZ_CONTEXT_CHARS=18000`
  (~6500 token tiếng Việt) nhồi vào `num_ctx=4096`, trong khi `num_predict=8192` **lớn hơn
  cả cửa sổ**. Ollama không báo lỗi — nó **cắt bớt prompt trong im lặng**, nên quiz lâu nay
  ra đề từ một phần ngữ liệu mà không ai biết. `build_context` cắt theo KÝ TỰ, không biết
  gì về cửa sổ token của model đang chạy.
  **Fix:** cho ba số khớp nhau — `QUIZ_CONTEXT_CHARS=12000` (~4400 token) +
  chỉ dẫn (~300) + `QUIZ_LLM_MAX_OUT=3000` = ~7700 < `QUIZ_LLM_CTX=8192` (trần của
  gemma2:2b; qwen2.5 chịu 32k). Truyền `num_ctx`/`num_predict` xuống ĐÚNG lời gọi quiz —
  đặt hằng mà quên truyền thì Ollama vẫn dùng `LLM_CTX_SIZE=4096` toàn cục.
  `build_context` in `quiz_context_cat_bot giu=N bo=M` khi bỏ đoạn.
  **Test khoá BẤT ĐẲNG THỨC giữa ba số, không khoá từng số** — đổi một cái mà quên hai cái
  kia thì đỏ, còn chỉnh cả ba cho khớp thì vẫn xanh.
- **Q5 — hàng đợi bận và model không kịp nói cùng một câu.** Cả hai tới người dùng dưới
  dạng `Gọi model thất bại: ...`, trong khi chúng đòi hai hành động ngược nhau: "chờ rồi
  thử lại" và "máy không kham nổi, giảm tải hoặc đổi model".
  **Fix:** bảng `_LOI_AI_DE_HIEU` trong `_job_error_text` — bộ định dạng lỗi **dùng chung**
  của mọi job, nên sửa một chỗ thì mindmap/summary/study-map được luôn. Nguyên văn kỹ thuật
  giữ trong ngoặc `(chi tiết: ...)`, không mất gì cho người sửa lỗi.
- **Regression (Q3+Q5):** `tests/test_quiz_ngan_sach_va_loi.py` — 9 test.

---

## (ĐÃ SỬA 2026-08-29) Tạo quiz chết: CPU 3.66 tok/s không lọt 180s, gemini 401 vì token lạ

Hai nguyên nhân ĐỘC LẬP, không cái nào là lỗi logic:

```
[llm] provider 'ollama' thất bại (feature=quiz): TimeoutError: LLM call timed out after 180s
[llm] provider 'gemini' thất bại (feature=quiz): Unauthenticated: 401 ... ACCESS_TOKEN_TYPE_UNSUPPORTED
```

**1. Ollama trên CPU không thể xong trong 180s.** Đo thật (`/api/generate`, qwen2.5:7b-instruct Q4):

```
eval_count 260  eval_duration 71.1s  load_duration 11.1s   ->  3.66 token/giây
```

Quiz mặc định `question_count=10`; JSON tiếng Việt kèm 4 lựa chọn + giải thích ≈ 1500–2500
token đầu ra ≈ **7–11 phút**. `QUIZ_LLM_TIMEOUT_SEC` mặc định 180s, hụt ~4 lần.
`MAX_ATTEMPTS=2` nên hỏng hai lần rồi mới báo. Máy không GPU (`TORCH_DEVICE: cpu`), model
còn bị ollama unload khi rảnh (`/api/ps` rỗng) nên cộng thêm 11s nạp lại mỗi lần.
**Fix (đã chọn):** `QUIZ_MODEL=gemma2:2b` — đo được **30.28 token/giây**, nhanh hơn 8.3
lần, 10 câu còn ~1 phút. Knob `QUIZ_MODEL` đã có sẵn (`llm_factory._model_map:158`), không
phải viết thêm gì. Kèm `QUIZ_LLM_TIMEOUT_SEC=900` làm đệm. Không đổi mặc định trong mã —
180s và 7b đều đúng cho máy có GPU. Đánh đổi: chất lượng ra đề tiếng Việt của 2b kém hơn.

**Còn treo, CHƯA sửa — `num_ctx` nhỏ hơn ngữ liệu quiz gửi vào:**

| | giá trị | ở đâu |
|---|---|---|
| cửa sổ ngữ cảnh | `num_ctx=4096` | `LLM_CTX_SIZE`, `llm_factory.py:223` |
| số token sinh tối đa | `num_predict=8192` | `LLM_MAX_TOKENS`, `llm_factory.py:46` |
| ngữ liệu quiz nhồi vào | 18000 **ký tự** ≈ 5000–7000 token | `QUIZ_CONTEXT_CHARS`, `generator.py:19` |

`num_predict` **lớn gấp đôi** `num_ctx` là vô nghĩa với Ollama — cửa sổ chứa cả prompt lẫn
phần sinh ra. Và ngữ liệu một mình đã vượt cửa sổ, nên Ollama **cắt bớt prompt trong im
lặng**: quiz lâu nay ra đề từ một phần ngữ liệu chứ không phải toàn bộ, không có cảnh báo
nào. `build_context` có cắt theo `max_chars` nhưng cắt theo KÝ TỰ, không biết gì về cửa sổ
token của model đang dùng. Chưa sửa vì phải chọn: nâng `LLM_CTX_SIZE` (chậm hơn, và
gemma2:2b trần 8192) hay hạ `QUIZ_CONTEXT_CHARS` (ít ngữ liệu hơn, nhưng thật thà).

**2. Gemini 401 vì một biến môi trường KHÔNG PHẢI của dự án.** `BE/.env:10` là
`GEMINI_API_KEY=` **rỗng**, nhưng Windows User environment có
`GEMINI_API_KEY=AQ.Ab8RN...` (53 ký tự). `AQ.` + 53 ký tự là **access token OAuth** của
Google (Gemini CLI / Antigravity đặt lúc đăng nhập), không phải API key AI Studio
(`AIza...`, 39 ký tự) — đúng thứ `ACCESS_TOKEN_TYPE_UNSUPPORTED` đang nói. Token loại đó
sống ~1 giờ.

`load_project_env(override=False)` -> **os.environ thắng `.env`**, nên đặt gì trong
`BE/.env` cũng vô ích. Provider gemini vào `PROVIDERS`, và mỗi lần fallback langchain
retry 401 năm lần (2+4+8+16+32 = **62 giây**) cho một lỗi không bao giờ retry được.
**Fix:** gỡ biến ở tầng User Windows, hoặc chạy BE với biến đó bỏ trống. Không sửa mã.

**3. Nhặt được trên đường: `AI_TIMEOUT_SEC` khai HAI lần** trong `BE/.env.example` (dòng
83 = 600, dòng 349 = 180) và trong `.env` copy từ nó. dotenv lấy dòng SAU -> 600 chưa bao
giờ có hiệu lực. Ai sửa dòng 600 sẽ thấy "sửa xong không có gì đổi".
**Regression:** `tests/test_env_example_khong_trung_khoa.py` — quét trùng khoá cả hai file
mẫu. `.env` thật bị gitignore nên không test được; chặn ở file mẫu là chặn tại nguồn sao chép.

**4. Docstring `load_project_env` ghi NGƯỢC thứ tự ưu tiên**: "BE/.env > ../.env >
os.environ" trong khi `override=False` nghĩa là os.environ thắng. Chính câu đó làm mất
20 phút đi tìm "vì sao `.env` rỗng mà vẫn có key". Sửa docstring, **không** sửa hành vi:
docker-compose truyền cấu hình bằng biến môi trường thật và phải thắng `.env` trong image.

---

## (ĐÃ SỬA 2026-08-29) `_safe_save_path` chỉ KIỂM tên, không giành tên

Audit vòng 6 — P4. Vòng trước ghi "chưa tái hiện được ca đua, chưa vá". Tái hiện được, và
khe không hẹp như tưởng:

```python
while os.path.exists(path):      # chỉ kiểm
    path = f"{root}_{n}{ext}"
return path                      # KHÔNG tạo gì -> file mãi tới file.save() mới ra đời
```

Hai luồng gọi cùng lúc **luôn** nhận cùng một đường dẫn — không phải "cửa sổ rất hẹp", mà
là toàn bộ khoảng từ lúc trả chuỗi tới lúc `file.save()`. Test dùng `threading.Barrier(2)`,
không cần sleep giả, hỏng ngay lần đầu:

```
AssertionError: hai luồng chọn cùng một đường dẫn: ['...ao_cao.pdf', '...ao_cao.pdf']
```

- **Hậu quả:** hai upload trùng tên cùng lúc, bản lưu sau đè bản trước. Người thứ nhất
  thấy tài liệu "xong" nhưng nội dung là file của người thứ hai. Gunicorn nhiều worker
  dùng chung `input_docs/` nên là nhiều **tiến trình**, khoá trong tiến trình vô dụng.
- **Fix:** `os.open(path, O_CREAT|O_EXCL|O_WRONLY)` trong vòng lặp — giành tên atomic ở
  tầng hệ điều hành, đúng ranh giới nhiều tiến trình. `FileExistsError` -> thử `_2`, `_3`.
- **KHÔNG dùng `tempfile.mkstemp`** như plan gốc đề xuất: nó phá hình dạng tên
  (`bao_cao_2.pdf` -> `tmp8f2x.pdf`), mà tên đọc được là thứ `_unique_display_filename` và
  cả FE đang dựa vào. `O_EXCL` giữ nguyên tên, cùng stdlib, ít dòng hơn.
- **Kéo theo:** `os.makedirs(INPUT_DIR)` phải chuyển VÀO trong hàm — hàm giờ ghi đĩa thật,
  gọi nó trước khi thư mục tồn tại sẽ chết.
- **Đánh đổi đã cân:** `save` ném thì còn file 0 byte. Giống hệt hành vi cũ (file ghi dở),
  `_don_file_tam` trong `finally` của job ingest dọn.
- **Regression:** `tests/test_upload_pipeline_holes.py::test_hai_upload_trung_ten_cung_luc_*`

---

## (ĐÃ SỬA 2026-08-29) Chế độ mở: `sources` rỗng = quét toàn kho, gồm cả tài liệu đã xoá

Audit vòng 6 — P3. `soft_delete` chỉ đổi `documents.status`, chunk trong FAISS nằm nguyên
(đúng đặc tả 8.10 "giữ dữ liệu con"). `_resolve_owned_query_sources` với
`AUTH_PROTECT_APP_APIS=false` trả thẳng `[]`, và `[]` xuống tầng truy hồi nghĩa là **tìm
toàn bộ kho** — không tầng nào lọc `deleted`.

Cùng lớp lỗi "nhánh chế độ mở" của vòng 1 (Study Map vỡ 100% ở đúng nhánh này).

- **Fix một dòng:** rỗng -> `sorted(owned_stems(user_id))`. Chế độ mở `owned_stems` bỏ qua
  chủ sở hữu nhưng vẫn lấy từ `all_rows()`, mà `all_rows()` **đã** lọc `status != deleted`.
  Không thêm tầng lọc mới, chỉ dùng cái đã có.
- **Registry rỗng vẫn trả `[]`** (= toàn kho) như cũ: cài mới hoặc kho chưa đăng ký không
  được biến thành "không tìm gì cả".
- **Mặt trái đã cân:** stem có trong index mà KHÔNG có trong registry (index nhập từ
  ngoài, registry mất) sẽ không được tìm ở chế độ mở nữa. Đo được từ mã thì không, nhưng
  cấu hình thật đang bật auth nên bán kính nổ nhỏ.
- **Test cũ phải sửa theo:** `test_source_ownership.py` khẳng định `flag off + [] -> []`.
  Đó chính là hành vi vừa đổi; sửa khẳng định, không phải sửa mã.
- **Regression:** `test_upload_pipeline_holes.py::test_che_do_mo_*` (3 test: liệt kê,
  registry rỗng, có chọn nguồn).

---

## (2026-08-29) ĐÃ ĐO: tài liệu ingest hỏng tồn đọng — 1 dòng, 8.7 MB

Audit vòng 6 — P6. Ingest lỗi thì object trên Storage và dòng `documents` giữ nguyên. Giữ
là **đúng** (ingest lại thì phải còn file), nhưng không có gì đo được đống đó lớn cỡ nào.

`BE/scripts/dem_tai_lieu_loi.py` — chỉ đọc, không xoá. Chạy thật trên DB:

```
1 tài liệu hỏng cũ hơn 0 ngày (8.7 MB, cũ nhất 2026-08-25).
lý do hỏng thường gặp:  1  disk I/O error
```

**Quy mô nhỏ -> chưa cần cơ chế dọn.** Đo trước, quyết sau; đó là toàn bộ mục đích.

**Bẫy chữ `status`, suýt trả lời sai:** `ck_documents_status` chỉ nhận
`uploaded|processing|completed|failed|deleted`. Pipeline gọi trạng thái này là `error`, cột
DB lưu `failed` (`repository._STATUS_TO_DB`). Truy vấn `status = 'error'` trả **0 hàng** và
kết luận "không có gì tồn đọng" — sai theo cách im lặng nhất. Plan vòng 6 viết `status=error`
đúng theo từ vựng pipeline; script phải dịch sang từ vựng DB.

---

## (2026-08-29) Pipeline upload — những chỗ ĐÃ ĐÚNG, đừng "sửa"

Trace đầy đủ rồi mới kết luận. Ghi lại để vòng sau khỏi đụng nhầm:

| | bằng chứng |
|---|---|
| Chặn đuôi file TRƯỚC khi ghi bất cứ gì | `_ingest_uploaded_file` gọi `is_supported()` dòng đầu -> 415 kèm danh sách đuôi hợp lệ |
| Giới hạn dung lượng | `main.py:56` `MAX_UPLOAD_MB=100` -> `MAX_CONTENT_LENGTH`, có handler 413 riêng |
| Chống path traversal | **hai lớp**: `_safe_save_path` (`os.path.basename` + fold `[<>:"/\|?*\x00-\x1f]`) và `storage.object_path` (`PurePosixPath(...).name`) |
| Khoá Storage hợp lệ | `_safe_key_part` NFKD -> ASCII -> fold (Supabase từ chối khoảng trắng/dấu tiếng Việt) |
| KHÔNG lộ storage path | `_doc_public` không có `file_path`; mở file phải qua `/api/documents/<id>/file` -> signed URL, ttl kẹp 60–3600s (NFR-04.3) |
| Xoá bản tạm an toàn | `_don_file_tam` so `file_path` với đường local, **bằng nhau thì không xoá** |
| Gắn chủ sở hữu | `uid = _current_user_id()` lúc `create`; `_owned_document` trả **404** chứ không 403 (không tạo oracle đoán id) |
| Tài liệu xoá mềm | `all_rows()` lọc `status != "deleted"` + `invalidate_cache()` trong `soft_delete` |

**Một nghi ngờ đã RÚT LẠI:** `_load_source_registry()` nghe như đọc file JSON và tao đã
định ghi nó là "nguồn sự thật thứ hai cho quyền sở hữu". Đọc kỹ thì nó là
`_docs.all_rows()` (Postgres); tên cũ giữ cho back-compat. **Không có hai nguồn sự thật.**

**Bảy nơi dữ liệu nằm lại, phân vai đúng:** Storage = bản gốc, Postgres = dữ liệu nghiệp
vụ, FAISS + `chunks.sqlite` = chỉ mục, `memory/` = cây nhớ, `input_docs/` = tạm.

---

## (2026-08-29) CHƯA SỬA, đã xét: 1 điểm còn lại của pipeline upload

(Hai điểm kia — chế độ mở thấy tài liệu đã xoá, và khe TOCTOU của `_safe_save_path` — đã
sửa cùng ngày, xem hai mục ĐÃ SỬA ở trên.)

- **Chỉ kiểm ĐUÔI file, không kiểm nội dung.** Đổi tên `a.exe` -> `a.pdf` là qua cổng.
  Mức độ **thấp**: bucket private, file không bao giờ phục vụ trực tiếp (chỉ signed URL),
  không đường nào thực thi nội dung. Hậu quả thật là thông báo lỗi tệ, không phải lỗ bảo
  mật. Không thêm dep sniff MIME.

## (ĐÃ SỬA 2026-08-29) `USE_LC_VECTOR_STORE`: ba tầng, ba default, một tầng nói ngược

Tìm ra khi soạn plan vòng 5, không phải do ai báo lỗi. Cùng một cờ, ba nơi định nghĩa
mặc định:

```
shared/config.py:98        use_lc_vector_store: bool = True
shared/env_loader.py:45    os.environ.setdefault("USE_LC_VECTOR_STORE", "1")
vectorstore/store.py:65    os.getenv("USE_LC_VECTOR_STORE", "0")      <-- NGƯỢC
```

`tests/conftest.py` đặt `MEMVID_DISABLE_LC_DEFAULTS=1` nên tầng giữa im lặng. Khi đó
`config` trả **True** còn `store` trả **False** cho cùng một câu hỏi.

Ai thắng: `store`, vì `hybrid.py:252,338` và 5 chỗ trong `store.py` gọi
`_use_lc_vector_store()`. Còn trường trong config:

```
settings.use_lc_vector_store -> 0 người đọc
settings.use_lc_ensemble     -> 0 người đọc
settings.use_lc_qa_chain     -> 0 người đọc
settings.use_lc_ingest       -> 0 người đọc
```

**Cả bốn trường `use_lc_*` không ai đọc.** Mã thật vẫn `os.getenv()` rải rác — đúng thứ mà
docstring của chính `shared/config.py` tuyên bố đã dẹp: *"Settings tập trung — nạp env MỘT
lần thay vì os.getenv() rải rác lúc import."* Ví dụ minh hoạ trong docstring đó còn dùng
`s.use_lc_vector_store` — dạy người đọc dùng đúng trường không ai đọc.

- **Root cause:** trường được thêm vào config như một "sẽ chuyển sang dùng sau", nhưng bước
  chuyển không bao giờ xảy ra. Không ai xoá, nên nó thành nguồn sự thật giả.
- **Fix:** gỡ 4 trường + 4 kwarg khỏi `Settings`, đổi ví dụ docstring sang `s.crag_enabled`
  (trường có người đọc thật), và dán khối giải thích tại `store._use_lc_vector_store()` nêu
  rõ nó là ĐIỂM ĐỌC DUY NHẤT + vì sao default "0" là cố ý.
- **KHÔNG đổi default "0" thành "1".** Đó là đường LEGACY mà toàn bộ test retrieval đang
  chạy, và cũng là đường có guard dim của `hybrid._load_faiss_index` (vòng 3). Đổi default
  là đổi đường mà cả bộ test đi qua — sửa một cái lệch trên giấy, tạo một cái lệch thật.
- **Kèm:** hai cờ anh em ở `query_graph.py` đọc theo hai ngữ nghĩa ngược nhau —
  `USE_LC_ENSEMBLE` dùng `not in (falsy)` nên `"maybe"` ra **True**, `USE_LC_QA_CHAIN` dùng
  `in (truthy)` nên `"maybe"` ra **False**. Thống nhất về một hàm `_truthy` dùng chung;
  `"1"/"0"` không đổi kết quả, chỉ giá trị rác đổi và đổi theo hướng an toàn (TẮT).
- **Regression:** `tests/test_lc_flag_mot_nguon.py` (13 test): config không còn trường
  `use_lc_*`, bảng truthy đầy đủ 10 ca, default không-env về legacy, và khẳng định cấu trúc
  rằng hai cờ anh em cùng đi qua `_truthy`.
- **Prevention:** đây là **lần thứ ba** gặp "trừu tượng dựng xong rồi bị bỏ qua", sau
  `shared/paths.default_data_dir()` (0 caller, 3 module tự viết lại) và
  `__meta__["embedding_dim"]` (ghi 6 lần, đọc 0 lần). Luật: thêm một trường vào `config`
  thì **cùng commit đó** phải có ít nhất một chỗ đọc nó; nếu không thì đừng thêm.

---

## (ĐÃ SỬA 2026-08-29) Hai nhánh cấu hình của ingest chưa từng chạy

`USE_LC_INGEST` và `ENRICH_METADATA` đều mặc định BẬT và **không test nào từng đặt về
tắt**. Đúng lớp lỗi đã làm Study Map vỡ 100% ở chế độ mở.

- **Fix:** `tests/test_ingest_flag_branches.py` (5 test) chạy `build_ingest_graph` thật với
  cả hai giá trị của cả hai cờ. Mọi dependency nặng đã là seam inject sẵn
  (`extract_text`, `split_text`, `append_to_index`, `build_memory_tree_for_sources`) nên
  không đụng model, FAISS hay Postgres.
- **Kết quả:** cả bốn nhánh đều chạy được, không nhánh nào hỏng. Khác Study Map — lần đó
  nhánh chưa chạy vỡ 100%.
- **Bẫy khi viết:** graph có checkpointer sqlite nên `invoke()` bắt buộc
  `config={"configurable": {"thread_id": ...}}`, thiếu là
  `ValueError: Checkpointer requires one or more of the following 'configurable' keys`.

**Một test của chính đợt này từng XANH mà không đo gì.** Bản đầu khẳng định
`assert m_bat != m_tat or not m_bat` trên `out["chunk_metadatas"]` — **khoá không tồn tại**
(khoá thật là `doc_meta`, `ingest_graph.py:186`). Cả hai phía ra `{}`, vế `or not m_bat`
nuốt trọn, test xanh. Đã đọc đúng khoá và **bỏ vế thoát**: giờ khẳng định `doc_meta` có nội
dung khi bật và rỗng khi tắt.

**Prevention:** khẳng định dạng `assert A != B or not A` là mùi — vế `or` biến test thành
hằng đúng khi cả hai phía rỗng. Và khoá state phải đối chiếu với mã, đừng đoán theo tên.

---

## (2026-08-29) Dep BE: `pip show Required-by` trả lời, không cần thí nghiệm

Plan vòng 3 (R4.3) đề xuất "gỡ trong venv rồi chạy suite, đỏ thì trả lại" cho 5 gói nghi
thừa. Thừa công — một lệnh là xong:

```
pandas       Required-by: (rỗng)                                  -> GỠ
pdfplumber   Required-by: (rỗng)                                  -> GỠ
scipy        Required-by: scikit-learn, sentence-transformers     -> GIỮ
psutil       Required-by: pymupdf4llm                             -> GIỮ
tqdm         Required-by: huggingface_hub, sentence-transformers  -> GIỮ
```

`pdfplumber` không phải bộ đọc PDF của dự án — `fitz` (PyMuPDF) và `pymupdf4llm` mới là
(`ingest_utils.py:2`, `markdown_convert.py:9`).

- **Fix:** gỡ 2 dòng khỏi `BE/requirements.txt`, kèm comment nêu lý do giữ `psutil` (không
  có dòng import nào nhưng `pymupdf4llm` cần).
- **Prevention:** "không có dòng `import`" KHÔNG đủ để kết luận thừa — `gunicorn`,
  `grpcio-tools`, `psycopg`, `psutil` đều sống mà không có import. Hỏi `pip show`, đừng
  hỏi `grep`.

---

## (2026-08-29) CHƯA ĐO ĐƯỢC: cổng LLM 1 -> 2, vì GPU đang bị chiếm

Plan vòng 5 (E4) đặt điều kiện tiên quyết "máy phải RẢNH". Kiểm lúc chạy:

```
nvidia-smi   5331 MiB / 6141 MiB đã dùng, GPU 40%
/api/ps      {"models":[]}          <- Ollama KHÔNG giữ gì
```

Tức 5.3 GB đang bị tiến trình khác giữ (explorer.exe, msedgewebview2.exe, các
SystemApps), còn trống ~810 MiB — không đủ nạp model 4.68 GB. Đo lúc này chỉ đo tốc độ
CPU offload, không đo được điều cần biết.

**Gần y hệt lần trước:** sự cố Study Map 487 giây truy ra là do GPU bị chiếm
5378/6141 MiB. Cùng ngưỡng, cùng kiểu.

**Chưa đổi gì.** `MAX_CONCURRENT_LLM_CALLS` giữ `1`. Đo lại khi `nvidia-smi` báo dưới
~1 GB đang dùng, theo giao thức trong plan vòng 5.

**Ghi thêm — example lệch thực tế:** `BE/.env.example:295` ghi
`MAX_CONCURRENT_LLM_CALLS=2` trong khi giá trị đang chạy là `1` (từ `.env:40`, vì `BE/.env`
không khai báo khoá này nên rơi xuống root). Cùng họ với `SLM_MODEL` ở vòng 2: file mẫu
mô tả một cấu hình không ai chạy.

## (ĐÃ SỬA 2026-08-28) `BE/ENV_SETUP.md` chứa lệnh xoá NHẦM DỰ ÁN KHÁC

Nặng nhất vòng 4, và không phải lỗi mã — lỗi **tài liệu hướng dẫn thao tác phá huỷ**.

Mục "Rebuild FAISS Index khi đổi Embedding Model" có khối PowerShell mở đầu bằng:

```powershell
$base = "e:/memvid_NCKH/MemVid_New/BE"
Remove-Item -Recurse -Force "$base/index"
Remove-Item -Force "$base/memory/memory_index.faiss"
...
```

`MemVid_New` là **dự án KHÁC và CÓ THẬT trên máy này** (`ls -d /e/memvid_NCKH/MemVid_New`
trả về đường dẫn). Ai làm theo tài liệu là xoá `index/` cùng toàn bộ memory artifact của
dự án đó, còn dự án đang làm thì không đụng tới — vừa mất dữ liệu chỗ khác, vừa tưởng đã
rebuild xong.

Đây đúng là cái bẫy đã cắn một lần rồi: `BE/.env` có comment ghi `DATA_DIR` từng trỏ sang
`MemVid_New/BE` suốt nhiều tháng, toàn bộ trạng thái chạy rơi ra ngoài repo. Cùng một
đường dẫn tuyệt đối, cùng một dự án nhầm, ở hai file khác nhau.

Tên artifact trong khối lệnh cũng đã lỗi thời: `mindmaps.json` -> `mindmaps.sqlite`,
`summaries.json` -> `summaries.sqlite`, `mindmap_content_cache.json` không còn. Nên kể cả
sửa đúng `$base` thì lệnh vẫn không xoá được thứ cần xoá.

- **Fix:** khối lệnh chạy **tương đối theo `BE/`**, không còn đường dẫn tuyệt đối nào để gõ
  nhầm; tên artifact cập nhật theo thực tế; thêm mục "Quên rebuild thì sao?" trỏ tới guard
  dim mới (vòng 3) — giờ có câu báo rõ thay vì `AssertionError` rỗng.
- **Prevention:** **KHÔNG đường dẫn tuyệt đối trong tài liệu**, nhất là tài liệu có
  `Remove-Item -Recurse -Force` / `rm -rf`. Lệnh phá huỷ phải neo vào thư mục hiện tại.
- Sửa kèm: bảng "Biến quan trọng nhất" ghi `SLM_MODEL_CHAT` mặc định `qwen3.5:9b` và
  `SLM_MODEL_SUMMARY` mặc định `qwen2.5:14b` — cả hai đã gom về `DEFAULT_LOCAL_MODEL` ở
  vòng 2; `ollama pull qwen3.5:9b` ở mục troubleshooting đổi thành `qwen2.5:7b-instruct`
  (6.59 GB không vừa card 6.14 GiB); `videos/` bỏ khỏi danh sách "file an toàn".

**Đính chính phương pháp — lần thứ BA cùng một họ sai.** Plan vòng 4 kết luận
`ENV_SETUP.md` là "nguồn sự thật thứ hai, rỗng 93%" vì nó chỉ nhắc 9/128 khoá env, và đề
xuất rút nó thành một con trỏ. SAI. Nó không hề định làm danh sách khoá — nó là tài liệu
**thao tác** (rebuild index, thứ tự nạp env, troubleshooting), và phần nội dung đó không
có ở `.env.example`. Rút thành con trỏ là xoá mất thứ duy nhất có giá trị, và sẽ bỏ luôn
cái lệnh xoá nhầm dự án mà không ai phát hiện.

Đếm khoá là **phép đo sai câu hỏi** — cùng họ với `cmp` báo khác vì line-ending, và với
`BASE_URL` khớp trong `DATABASE_URL`. Trước khi đo, hỏi: file này định làm gì? Đo đúng thứ
nó định làm.

---

## (ĐÃ SỬA 2026-08-28) `README.md` mô tả một dự án khác — 75% đường dẫn sai

Đếm máy, không đếm mắt.

**Mục "Cấu trúc dự án":**

```
72 mục liệt kê | 54 SAI  (41 đã DI CHUYỂN, 13 KHÔNG CÒN)
```

13 mục không còn đều thuộc thời MemVid mã hoá bộ nhớ vào video QR: `core_modules/`,
`video_utils.py`, `chunk_processor.py`, `rebuild_index_from_video.py`, `videos/`,
`mindmap_utils.py`, `vector_store.py`, `memory_tree.py`, `summarize_advanced.py`,
`ai_provider.py`, `ollama_utils.py`, `storage/`, `lc_memory_tree.py`.

41 mục đã di chuyển: `main.py` -> `app/main.py`, `graphs/` -> `app/graphs/`, `retrieval/`
-> `app/domains/retrieval/`, `env_loader.py` -> `shared/env_loader.py`. Cây trong README là
ảnh chụp TRƯỚC đợt tái cấu trúc sang `app/domains/`.

**Mục "API Endpoints":**

```
README 27 endpoint | main.py 78 route
  5 endpoint README nói mà KHÔNG tồn tại
 56 route có thật mà README KHÔNG nhắc
```

5 endpoint ma: `/process-doc`, `/summarize-file`, `/summarize-documents`, `/rebuild-index`,
`/rebuild-status/<job_id>`. 56 route thiếu là toàn bộ bề mặt Phase 6–7 (study map, quiz,
attempt, progress, review, gap analysis, auth).

Thêm: tiêu đề vẫn là "MemVidX - Hệ thống Trí nhớ Thị giác"; cây bắt đầu bằng `MemVid_New/`
— **tên dự án khác**, đúng thư mục mà `.env` từng trỏ nhầm; 18 dòng nói về "video".

- **Fix:** viết lại ĐÚNG HAI MỤC, giữ nguyên phần còn lại (Cài đặt / Tính năng / Kiến trúc
  phần lớn còn đúng — đụng vào là tự tạo việc). Đổi tiêu đề + Tổng quan sang StudyMap AI,
  kèm một ghi chú lịch sử nói rõ hướng video QR đã bỏ.
- **Cách chống lệch lại: SINH, không gõ tay.** Cây dừng ở **2 tầng** sinh từ `git ls-files`;
  bảng API sinh từ `grep @app.route BE/app/main.py`. Cây 4 tầng liệt kê từng file gõ tay
  chính là thứ vừa lệch 54 chỗ. Cả hai lệnh sinh được dán ngay trong README.
- **Tự kiểm sau khi viết** (chạy lại đúng phép đếm đã phát hiện lỗi):
  `cây 29 mục | sai 0` · `api: README 80 | ma 0 | thiếu 0`.

---

## (ĐÃ SỬA 2026-08-28) Rác được git theo dõi + `.gitignore` hụt tiền tố backup

| file | bằng chứng | xử |
|---|---|---|
| `BE/scratch_cut.txt` | **0 dòng**, nội dung `1395 1594` | xoá |
| `BE/package-lock.json` | lockfile npm **rỗng** (`"packages": {}`), KHÔNG có `package.json` cạnh nó, nằm trong backend Python | xoá |
| `FE/db.json` | mock json-server, 3 hội thoại rỗng | xoá |
| `FE/src/db.json` | mock json-server KHÁC (khác md5), hội thoại giả `"Chat với GPT"` | xoá |

Xác minh trước khi xoá: `grep -rn "db.json" FE/src FE/vite.config.js FE/package.json` rỗng;
không có `json-server` trong `package.json`; `grep -rn "scratch_cut"` chỉ trúng plan vòng 4 và một ghi chú cá
nhân KHÔNG được git theo dõi (`06_Resume_States/`) — không mã, build hay tài liệu nào dùng.

**`.gitignore` hụt:** `BE/.gitignore:5` có `index_backup_*/` nhưng thư mục thật tên
`_backup-20260824-173248/` (1.3M sqlite runtime thật). Tiền tố không khớp, nên nó nằm trần
trong cây mã — thoát commit chỉ vì may, trong khi phiên này đã chạy `git add -A` ba lần.
Thêm `_backup-*/`. KHÔNG xoá thư mục: nó chứa sqlite thật, không sinh lại được.

**Prevention:** luật ignore phải khớp tên THẬT đang có trên đĩa. Viết luật xong thì
`git check-ignore -v <đường dẫn thật>` để xác nhận, đừng tin mẫu nhìn có vẻ đúng.

---

## (ĐÃ SỬA 2026-08-28) `docs/` — file kế hoạch nằm ngoài `plans/`

`docs/mindmap_generation_optimization_plan.md` là kế hoạch, trong khi mọi kế hoạch khác ở
`docs/superpowers/plans/`. `git mv` vào đó.

**CỐ Ý không làm:** 8 file spec còn lại để phẳng trong `docs/`. Dựng thêm `docs/specs/` chỉ
để cho gọn là việc tự tạo ra. `docs/memvid_speed_fix.docx` (nhị phân, tên thời MemVid) để
nguyên — xoá tài liệu không đọc được nội dung là quyết định của người dùng.

## (ĐÃ SỬA 2026-08-28) Index FAISS lệch dim: `AssertionError` RỖNG, truy hồi âm thầm tụt về BM25

**Chính xác hoá phạm vi.** Plan vòng 3 viết "index tài liệu không kiểm dim". Không đủ
chính xác — đường **GHI** có guard: `store._load_index(dim)` so `idx.d` với dim model, lệch
thì xoá index và build lại. Đường **ĐỌC** mới là chỗ hở: `hybrid._load_faiss_index()` đọc
file rồi `idx.search(qv, k)` thẳng.

Cửa sổ hở: đổi `EMBEDDING_MODEL_NAME` rồi **truy vấn TRƯỚC khi ingest lại lần nào**. Ingest
lại là index tự rebuild và cửa sổ đóng.

**Tái hiện (chạy được, không cần model thật):**

```python
idx = faiss.IndexFlatIP(384); idx.add(np.random.rand(5, 384).astype('float32'))
faiss.read_index(path).search(np.random.rand(1, 1024).astype('float32'), 3)
# AssertionError :          <- message RỖNG
```

**Vì sao nặng hơn vẻ ngoài:** cả hai chỗ search trong `hybrid.py` đều bắt rồi log
`logger.warning("... legacy FAISS search failed: %s", exc)`. `exc` không có message, nên
dòng log ra cụt ngủn — và chỗ thứ nhất tiếp tục chạy với `faiss_ids` rỗng (truy hồi tụt về
**BM25-only**), chỗ thứ hai `return []`. Người dùng vẫn nhận được câu trả lời, dựng từ nửa
số nguồn, không có dấu hiệu gì. Đúng lớp "hỏng mà không kêu".

- **Bất đối xứng giữa hai anh em** — hình dạng lỗi lặp lại của dự án này. `memory/tree.py`
  làm ĐÚNG: `_tree_matches_current_embedding()` so cả `embedding_model_name` lẫn
  `embedding_dim`, in `Drop legacy tree for <stem>: model=… dim=… != current …`, và
  `_rebuild_memory_index` đếm `skipped_mismatched`. Module anh em không có gì.
- **`__meta__["embedding_dim"]` ghi 6 lần, đọc 0 lần** (`store.py` 410/481/663/882).
  Metadata có sẵn từ lâu, chưa ai dùng.
- **Fix:** guard trong `hybrid._load_faiss_index(expected_dim=...)`, ném `ValueError` nêu
  CẢ HAI số chiều + tên model + cách dựng lại. Đặt ở đó vì cả hai đường search đi qua nó,
  và nó có cache theo `(mtime_ns, size)` nên guard chạy một lần mỗi khi index đổi, KHÔNG
  phải mỗi query. `expected_dim` lấy từ `qv.shape[1]` — không phụ thuộc metadata có đúng
  hay không.
- **Tham số tuỳ chọn, không bắt buộc:** caller cũ không truyền gì thì hành vi y hệt.
- **Regression:** `tests/test_retrieval_dim_guard.py` (5 test). Trong đó có một test khoá
  lại chính LÝ DO guard tồn tại — `AssertionError` của faiss phải rỗng; faiss đổi hành vi
  thì test đỏ và bắt đọc lại lời giải thích.
- **Prevention:** metadata ghi ra mà không ai đọc là mã chết trá hình. `grep` chiều ghi
  và chiều đọc của mọi khoá `__meta__` trước khi thêm khoá mới.

**Bẫy Windows gặp lúc viết test:** đặt tên test có dấu tiếng Việt (`test_lech_dim_thi_ném…`)
làm `tmp_path` của pytest chứa ký tự non-ASCII, và `faiss.write_index` không mở được file
đó: `could not open ... for writing: No such file or directory`. Tên hàm test giữ ASCII;
docstring thì thoải mái.

---

## (ĐÃ SỬA 2026-08-28) Job chấm tự luận đứng im 20% tới khi xong

Vòng 2 đo và kết luận: tiêu chí "khoảng im ĐẦU TIÊN > 5 giây" không job nào vi phạm — mọi
job báo mốc đầu ngay lúc bắt đầu. Còn lại là biến thể nhẹ hơn: **thanh đứng yên giữa
chừng**. Bốn chỗ:

| job | cửa sổ đứng im | trong đó chạy gì | tổng thật |
|---|---|---|---|
| `short_answer_grading` | 20% → 100% | 1 LLM mỗi câu tự luận | — |
| `quiz_generation` | 30% → 70% | `generate_questions` + retry | 43–70s |
| `study_map_generation` | 75% → 85% | `pipeline.relations()` | 106s / job 487–633s |
| `ingest` | trong `BuildMemoryTree` | 1 LLM mỗi section | job tới 410s |

**Chỉ sửa MỘT.** `short_answer_grading` được chọn vì người học đang NGỒI CHỜ màn hình điểm
(khác `ingest` chạy nền), và vòng lặp theo câu hỏi đã có sẵn nên diff nhỏ nhất.

- **Fix:** `grade_attempt(..., progress_cb=...)` kêu **TRƯỚC** mỗi lời gọi LLM. Đặt sau thì
  dòng đầu chỉ xuất hiện khi câu đầu đã chấm xong — đúng lỗi đã mắc ở summary 2026-08-27.
- **Mẫu số chỉ đếm câu TỰ LUẬN.** Trắc nghiệm chấm bằng so chuỗi, xong tức thì; đưa vào
  mẫu số thì thanh nhảy vọt rồi đứng im — mô tả sai chỗ thời gian thật sự trôi.
- **`study_map` Relations chỉ đổi NHÃN**, không chia nhỏ: `pipeline.relations()` là MỘT lời
  gọi LLM đơn. Nhãn giờ là `Đang tìm quan hệ giữa {n} khái niệm...`. Chia nhỏ một lời gọi
  LLM để thanh chạy mượt là làm đẹp bằng cách làm chậm.
- **KHÔNG làm `ingest`:** chạy nền, không ai ngồi nhìn.
- **Regression:** `tests/test_grading_progress.py` (5 test). Test chính đo **số mốc progress
  đã kêu TẠI THỜI ĐIỂM lời gọi LLM đầu tiên bắt đầu**, không đếm tổng lúc xong — tổng vẫn
  đúng ngay cả khi dồn hết về cuối.

---

## (ĐÃ SỬA 2026-08-28) `.gitattributes`: line-ending trộn đã đẻ ra một kết luận sai

Kho không có `.gitattributes`, `core.autocrlf=true`, nên git tự đoán file nào là text.
Kết quả: `.claude/rules/*.mdc` là CRLF còn `.cursor/rules/*.mdc` là LF **dù nội dung y hệt**.

Hậu quả thật, không phải giả định: `cmp` báo cả 7 cặp "khác nội dung", tao viết kết luận đó
vào plan vòng 2 và vào `README.md`. Phải đính chính cả hai. `diff --strip-trailing-cr` ra
0 dòng khác.

- **Fix:** `.gitattributes` với `* text=auto`, đánh dấu `binary` cho docx/faiss/pkl/ảnh, và
  `-diff` cho `FE/package-lock.json`.
- **CỐ Ý không chạy `git add --renormalize .`:** nó đụng ~470 file và tạo một diff che mất
  mọi thay đổi mã khác. Từng file tự chuẩn hoá khi có người sửa nó.
- **Prevention:** khi hai file "giống hệt mà công cụ báo khác", nghi line-ending TRƯỚC khi
  nghi nội dung. `diff --strip-trailing-cr` là câu hỏi đúng.

## (ĐÃ SỬA 2026-08-28) Audit vòng 2 — file cấu hình trùng tên nhưng nói khác nhau

Ba cặp file "trùng" mà mỗi cặp có một bản THẮNG và một bản NÓI DỐI. Không phải rác — là
bẫy, vì người đọc bản thua tin rằng mình đang chỉnh thứ có hiệu lực.

### 1. `requirements.txt` ở gốc vs `BE/requirements.txt`

Gốc 64 dòng KHÔNG pin gì (`langchain`, `langgraph`); BE pin `langchain>=0.3.27,<0.4`,
`langgraph>=0.2.57,<0.3` kèm lý do: langgraph 1.x kéo `ormsgpack`, binary đó bị Windows
Application Control chặn.

- **Hậu quả:** `pip install -r requirements.txt` ở thư mục gốc cài đúng bản đang cấm.
  CI chưa dính vì `.github/workflows/ci.yml:32` ưu tiên `BE/requirements.txt`; người mới
  clone thì dính.
- **Fix:** file gốc còn ĐÚNG MỘT dòng `-r BE/requirements.txt` + comment nêu lý do.

### 2. `.env.example` gốc vs `BE/.env.example`

**Chỉnh lại phán đoán ban đầu:** lúc quét tao đếm "12 khoá khác giá trị" rồi kết luận cả
12 đều là lỗi. Đọc kỹ thì 11/12 là CỐ Ý — hai file là hai HỒ SƠ khác nhau, không phải hai
bản sao: gốc = docker/prod (docker-compose thay thế 102 chỗ `${VAR}` từ đó, nên
`OLLAMA_HOST=host.docker.internal`, `REDIS_URL=redis://redis:6379/0`, `QUEUE_ENABLED=true`
đều đúng), BE = dev trên máy.

Chỉ MỘT khoá là lỗi thật, và nó đúng là khoá đã hành dự án hai lần:

```
SLM_MODEL   gốc: qwen2.5:7b-instruct   BE: qwen3.5:9b   <- BE THẮNG, 6.59 GB / card 6.14 GiB
```

Nguyên nhân gốc tìm ra ở đây: `BE/.env.example` **lặp key `SLM_MODEL` hai lần**, dòng thứ
hai chú thích "Alias backward-compatible" — người viết định đặt `SLM_MODEL_CHAT` nhưng gõ
lại `SLM_MODEL`. Vì vậy `SLM_MODEL_CHAT` KHÔNG BAO GIỜ có trong `BE/.env.example`, kéo
theo không có trong `BE/.env`, nên giá trị an toàn chỉ tồn tại ở `.env` gốc — file ưu tiên
THẤP hơn. Đây là toàn bộ cơ chế của "biến an toàn nằm ở file thua" mà vòng 1 phát hiện.

- **Fix:** `BE/.env` và `BE/.env.example` đặt `SLM_MODEL_CHAT=qwen2.5:7b-instruct` và
  `SLM_MODEL=qwen2.5:7b-instruct` (hết lặp key). Cả hai file example thêm khối đầu nói rõ
  **hai hồ sơ, và BE/.env thắng khi trùng khoá**.
- **Prevention:** khác giá trị giữa hai file KHÔNG mặc nhiên là lỗi. Phân loại theo HỒ SƠ
  trước; chỉ khoá nào cùng hồ sơ mà lệch mới là lỗi.

### 3. `frontend-design/SKILL.md` có hai bản y hệt (cùng md5)

`.claude/rules/frontend-design/` và `.claude/rules/skills/frontend-design/`. Cả hai được
nạp vào context mỗi phiên nên trả gấp đôi token cho cùng một nội dung. `README.md` lại ghi
vị trí chuẩn là `.agents/rules/skills/...` mà thư mục `.agents/` **rỗng**; README cũng
viện dẫn `CLAUDE.md` (không tồn tại) và `.cursor/rules/project-rules.mdc` (file đó nằm ở
`.claude/rules/`). Ba nguồn sự thật, không cái nào đúng.

- **Fix:** giữ bản trong `skills/`, xoá bản kia, viết lại README theo bố cục thật.

**Đính chính 2026-08-28 (kèm):** README cũ ghi 7 file `.mdc` trùng tên giữa `.claude/rules/`
và `.cursor/rules/` là "cả 7 đều khác nội dung". SAI — `cmp` báo khác vì **line-ending**:
`.claude/rules/*.mdc` là CRLF, `.cursor/rules/*.mdc` là LF. So bằng
`diff --strip-trailing-cr` thì cả 7 cặp ra **0 dòng khác**.

Chúng là bản sao y hệt. Bài học giống hệt lần `BASE_URL` khớp trong `DATABASE_URL`: công cụ
trả lời đúng câu hỏi mình HỎI, không phải câu hỏi mình NGHĨ. `cmp` so byte, mà byte khác
không có nghĩa nội dung khác. Chuẩn hoá trước khi so.

Chưa gộp vì mỗi công cụ đọc thư mục riêng của nó — trùng lặp ở đây là do tooling ép, không
phải do ai đó quên. Cần `.gitattributes` để hai bên hết lệch CRLF/LF.

---

## (ĐÃ SỬA 2026-08-28) Mã chết: 1460 dòng, 0 người gọi

Quét bằng một lượt đọc `git ls-files '*.py'` rồi tìm tên module/hàm không xuất hiện ở file
nào khác (bỏ `scripts/` và `alembic/versions/` — dương tính giả: entry point và revision id).

| xoá | dòng | ghi chú |
|---|---|---|
| `services/mindmap/utils.py` | 1414 | pipeline iterative-prompting CŨ, 40 `def`, 0 importer |
| `app/clients/provider_factory.py` | 19 | factory 2 hàm, 0 caller |
| `app/domains/memory/lc_memory_tree.py` | 9 | re-export "cho thống nhất roadmap" |
| `FE/src/components/ui/Button.jsx` | 18 | 0 import |
| 9 hàm chết trong file còn sống | ~70 | xem danh sách trong plan vòng 2 |
| 5 import chết ở `main.py` | 5 | `Callable`, `ask_ai`, `fcntl`, `send_from_directory`, `unicodedata` — đã chết TRƯỚC đợt này |
| 4 dep FE | — | `@heroicons/react`, `axios`, `react-icons`, `uuid` — 0 hit toàn `src/` |

Hai thứ đáng chú ý hơn phần còn lại:

- `accept_attribute()` có docstring nói "test `test_upload_formats.py` khoá chuỗi này khớp
  với FE". Test đó CÓ THẬT và vẫn chạy — nhưng nó đọc thẳng `DocumentList.jsx` rồi so với
  `SUPPORTED_EXTENSIONS`, không hề gọi hàm này. Docstring nói sai về chính người dùng nó.
- `shared/paths.py` sinh ra để gom đường dẫn về một chỗ, nhưng helper `default_data_dir()`
  0 caller: ba module (`cache/llm_cache.py:180`, `conversation/store.py:31`,
  `jobs/jobs_store.py:21`) tự viết lại `Path(os.environ.get("DATA_DIR", str(BE_ROOT)))`
  tại chỗ. Trừu tượng dựng xong rồi không ai dùng.

**Còn hở, CHƯA sửa:** `validate_vector_index_compatibility()` bị xoá vì 0 caller. Nghĩa là
**không có chỗ nào kiểm dim của FAISS index lúc load**, dù `.env` cảnh báo "đổi
EMBEDDING_MODEL_NAME thì PHẢI rebuild index". Đổi model xong query sẽ ném AssertionError
khó hiểu từ faiss thay vì một câu báo rõ ràng. Có 5+ chỗ `faiss.read_index`, nối guard vào
chỗ nào là một quyết định riêng, không phải việc của đợt dọn.

---

## (ĐÃ SỬA 2026-08-28) Default model viết cứng 12 chỗ — gom về một hằng

Vòng 1 đếm 7 chỗ. Quét lại kỹ ra **12**: `qwen2.5:14b` x8, `qwen3.5:9b` x3,
`qwen3.6:35b-a3b` x2 (`memory/tree.py:23` và `main.py:37` — cùng một dòng copy sang nhau,
và tag 35B **chưa bao giờ được pull về máy** nên gọi vào là 404, không phải chậm).

- **Fix:** `shared/config.DEFAULT_LOCAL_MODEL = "qwen2.5:7b-instruct"`, mọi chỗ tham chiếu
  hằng đó. Xác minh: bỏ hết env thì `chat/summary/mindmap/quiz` và memory tree đều ra
  `qwen2.5:7b-instruct`.
- **Regression:** `tests/test_default_model_khong_hardcode.py` — quét mã (bỏ dòng comment)
  tìm ba tên model nặng; `test_mindmap_modelcfg.py` đổi từ so chuỗi cứng sang so hằng.
- **Vì sao cần test chứ không phải comment:** `main.py:1255` ĐÃ có comment "một nguồn sự
  thật `_model_map` — hết stale default kiểu qwen3.5:9b hardcode". Comment không chặn được
  lần tái phát nào.
- **Miễn trừ có chủ ý:** `vision/transcribe.py:27` giữ `DEFAULT_MODEL="qwen3.5:9b"` — tác vụ
  đọc ảnh cần model có khả năng thị giác, không dùng chung `DEFAULT_LOCAL_MODEL` (7b-instruct
  KHÔNG có vision).

  **Đính chính 2026-08-28:** lúc đầu tao kết luận "chức năng ảnh gần như chắc chắn đang
  hỏng vì máy chưa pull model VL nào". SAI. Hỏi `/api/show` cho biết:

  ```
  qwen3.5:9b          ['completion', 'vision', 'tools', 'thinking']
  gemma4:e4b          ['completion', 'vision', 'audio', 'tools', 'thinking']
  qwen2.5:7b-instruct ['completion', 'tools']          <- không có vision
  ```

  Default đang dùng ĐÚNG là model có vision, và `is_available()` còn probe `capabilities`
  rồi fail-closed nên FE ẩn nút ảnh khi không dùng được. Không có lỗi ở đây.

  Bài học: suy ra "không có model VL" từ việc nhìn TÊN model trong `/api/tags` là đoán.
  `/api/show` trả thẳng `capabilities` — hỏi cái đó, đừng đoán theo tên.

  Còn lại đúng một điều: 6.59 GB trên card 6.14 GiB nên lượt đọc ảnh tràn xuống CPU và
  chậm. Chậm, không phải hỏng.

---

## (ĐÃ SỬA 2026-08-28) `/api/jobs/<id>/cancel` hứa suông với 3 loại job

Route nhận MỌI `job_id` và luôn trả `cancel_requested: true`. Nhưng
`grep -rn is_cancel_requested BE/app BE/services` chỉ trúng mindmap, summary, quiz,
study map. `ingest`, `query`, `short_answer_grading` không đọc cờ ở đâu cả.

Đo thật (tạo job running rồi `request_cancel`):

```
ingest                 status=running    cancel_requested=True
short_answer_grading   status=running    cancel_requested=True
query                  status=running    cancel_requested=True
summary                status=running    cancel_requested=True   <- chỉ cái này có ai ack
```

`sweep_stuck_jobs` không cứu được: nó chỉ đụng job ngừng heartbeat quá
`JOB_STUCK_AFTER_SECONDS`, mà job đang chạy vẫn `update_job` đều.

- **Chưa nổ vì:** FE chỉ gọi `cancelJob` từ hook `useStudyJob`, và hook đó chỉ dùng ở
  QuizSetup / ReviewGuide / StudyMapView — cả ba đều là loại CÓ ack. `QuizTaking` nộp bài
  xong không theo dõi job chấm. Nối nút huỷ cho ingest là kẹt "Đang huỷ…" ngay.
- **Fix:** KHÔNG dựng đường huỷ mới cho ingest (chưa ai gọi = việc suy đoán). Sửa chỗ nói
  dối: route trả **409** cho `job_type` không nằm trong `_CANCELLABLE_JOB_TYPES`, và
  **không bật cờ**. Bật cờ rồi bỏ đó chính là cách sinh ra "Đang huỷ…" kẹt.
- **Regression:** `tests/test_job_cancel_contract.py` (8 test, parametrize cả hai phía).
- **Prevention:** thêm `job_type` vào `_CANCELLABLE_JOB_TYPES` CHỈ SAU KHI executor của nó
  thật sự gọi `is_cancel_requested`.

---

## (ĐÃ SỬA 2026-08-28) Nuốt lỗi im lặng: 81 chỗ, chỉ 3 chỗ đáng sửa

`grep -rn -A1 "except Exception" | grep -c "pass$"` ra 81 (40 trong `main.py`). Phân loại
theo NỘI DUNG khối `try` thay vì sửa đồng loạt:

| nhóm | số chỗ | xử lý |
|---|---|---|
| import động (đường dự phòng thật) | 24 | giữ nguyên |
| log / telemetry / cache | 5 | giữ nguyên |
| có ghi DB/file trong khối | 12 | soi từng chỗ |
| còn lại | 36 | giữ nguyên |

Trong 12 chỗ "có ghi", chỉ 3 chỗ là vấn đề:

1. **`mindmap_graph._set_job` và `summary_graph._set_job`** — MỌI trạng thái của hai graph
   đi qua đây, kể cả `status="done"` kèm `result`. Ghi hỏng thì job không bao giờ tới done,
   FE poll tới hết TTL, không log nào giải thích. Đúng lớp lỗi known-issues 2026-07-06.
   **Fix:** in ra `set_job_failed job_id=... keys=... err=...`, KHÔNG ném (ném ở đây làm
   hỏng cả pipeline vì một lần ghi SQLite bị khoá).
2. **`store.py:469`** — `emb_dim` giữ 0 rồi ghi thẳng vào `__meta__`. Đọc lại không phân
   biệt được "chưa đo" với "model 0 chiều". **Fix:** in cảnh báo.

Chỗ thứ ba (`store.py:143`, `_save_meta` lúc migrate `__meta__`) fail-open là **đúng** —
dict trong bộ nhớ đã có `__meta__`, lần load sau thử lại, không mất dữ liệu. Đã thêm
comment `ponytail:` nói rõ để lần sau không ai "sửa" nó.

**Prevention:** đừng sửa gộp cả 81 chỗ. Fail-open quanh log/cache/import là thiết kế đúng;
sửa mù là cách nhanh nhất tạo sự cố tiếp theo.

## (ĐÃ SỬA 2026-08-28) Memory tree — bản sao THỨ BA của lỗi song song không kẹp theo cổng LLM

Tìm ra khi soạn kế hoạch audit toàn dự án, quét theo LỚP LỖI chứ không theo thư mục.
Sau `mindmap_factory._enrich_parallel` (2026-08-26) và `summary_factory._parallel`
(2026-08-27), chỗ thứ ba là `BE/app/domains/memory/tree.py:481`:

```python
max_workers = min(4, int(os.environ.get("MAX_SUMMARIZE_WORKERS", "3")))
with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
    for result in executor.map(_summarize_section, section_raw_data):
```

`_summarize_section` gọi `_llm_summarize_for_memory`, tức 3 lời gọi LLM song song đâm vào
`MAX_CONCURRENT_LLM_CALLS=1`. Hai luồng sau xếp hàng, chờ quá
`LLM_QUEUE_WAIT_TIMEOUT_SECONDS=180` thì ném `LLM busy (in-process): all 1 slots in use`.

- **Root cause:** giống hệt hai lần trước — số worker đoán từ một biến env riêng thay vì
  hỏi tầng đang giới hạn thật sự (cổng LLM in-process).
- **Vì sao NẶNG hơn hai lần trước:** `executor.map` ném lại lỗi lúc duyệt kết quả, không
  bắt riêng từng worker. `ingest_graph.BuildMemoryTree` bắt exception rồi đánh dấu CẢ tài
  liệu `memory_tree_failed` + `memory_query: False`, và để lại cây dở dang
  `status="building"` trong `memory_trees.json`. Summary chỉ mất một mục; đây mất cả cây.
- **Tái hiện rẻ:** hạ `LLM_QUEUE_WAIT_TIMEOUT_SECONDS` xuống 5 — 2/3 worker chết trong 40
  giây thay vì phải chờ 180s. Cùng mẹo đã dùng cho summary.
- **Fix:** hàm public `so_worker_tom_tat()` kẹp `min(4, MAX_SUMMARIZE_WORKERS, inproc_slots())`,
  sàn 1. Public để test gọi thẳng, không phải dựng cả pipeline ingest.
- **Hệ quả chấp nhận:** cổng đang là 1 slot nên cây ký ức giờ dựng TUẦN TỰ — chậm hơn,
  nhưng trước đó không phải nhanh hơn mà là hỏng.
- **Regression:** `BE/tests/test_memory_tree_parallel.py` (4 test: kẹp theo cổng, tôn trọng
  cổng rộng, giữ trần cứng 4, sàn 1).
- **Prevention:** mọi `max_workers=` mới trong `BE/app`, `BE/services`, `BE/shared` mà hàm
  worker có gọi `ask_ai` PHẢI lấy trần từ `llm_factory.inproc_slots()`. Quét bằng
  `grep -rn "max_workers=" BE/app BE/services BE/shared --include=*.py | grep -v test`.

## (ĐÃ SỬA 2026-08-28) Quiz / attempt / progress cũng vỡ ở chế độ mở — cùng bẫy `str(None)`

Phần còn lại của mục Study Map ngay dưới. Quét cả `BE/app` tìm `str(user_id)` rồi GỌI THẬT
từng hàm với `None` (không đọc mã suy đoán) — 6 chỗ vỡ, tất cả cùng một thông báo
`invalid input syntax for type uuid: "None"`:

| file:dòng | kiểu | hàm | hậu quả |
|---|---|---|---|
| `quiz/repository.py:25` | GHI | `create_quiz` | job tạo quiz chết |
| `attempts/repository.py:45` | GHI | `open_attempt` | mở quiz để làm bài chết |
| `attempts/repository.py:33` | LỌC | `open_attempt` | cùng hàm, vỡ trước dòng 45 |
| `progress/service.py:73,76,82,88,93` | LỌC | `overview` | `/api/progress/overview` 500 |
| `progress/service.py:124` | LỌC | `concept_progress` | `/api/progress/concepts` 500 |
| `progress/service.py:170` | LỌC | `attempt_history` | `/api/progress/attempts` 500 |
| `progress/service.py:198` | LỌC | `latest_graded_attempt` | so mastery trước/sau chết |

**Không dính:** `review/service.py:223` và `gap_analysis/service.py:129` lấy user_id từ
hàng DB đã có (`attempt.user_id`, `row.user_id`) nên không bao giờ None.
`documents`, `quiz.list_by_document`, `attempts.list_by_quiz`, `studymap.list_by_document`
đều đã có sẵn `if user_id is not None`.

**Fix — ba loại, KHÔNG sửa đồng loạt.** Codebase có sẵn hai quy ước cho uid None, chọn sai
là rò dữ liệu:

- *Loại A — GHI vào cột NOT NULL uuid:* quy về user ẩn danh (`ensure_anonymous_user()`).
  `quiz.create_quiz`, `attempts.open_attempt`. Riêng `open_attempt` giải MỘT lần rồi dùng
  cho cả truy vấn tra attempt đang mở lẫn hàng ghi — hai chỗ hai giá trị thì mỗi lần F5
  đẻ một attempt mới.
- *Loại B — LỌC đã có phạm vi tài liệu:* bỏ lọc chủ sở hữu (quy ước `list_by_document`).
  Đã dùng cho `studymap.latest_completed`.
- *Loại C — LỌC theo TÀI KHOẢN, không phạm vi nào khác:* quy None về user ẩn danh rồi lọc
  theo đó (`progress._chu_so_huu`). **Bê loại B sang đây là rò dữ liệu** —
  `/api/progress/overview` sẽ trả gộp số liệu của cả 12 user trong DB cho một người gọi
  ẩn danh. Đo trước khi sửa: 12 tài liệu trong DB; sau khi sửa đúng: `document_count: 0`.

**Regression:** `test_practice_and_progress.py::test_che_do_mo_chay_het_chuoi_quiz_attempt_progress`
(chạy nguyên chuỗi upload → quiz → attempt → review plan → 3 endpoint progress với uid None)
và `::test_che_do_mo_khong_thay_du_lieu_cua_user_dang_nhap` (chốt đúng điểm loại C: dựng cả
một bộ dữ liệu cho user CÓ đăng nhập rồi khẳng định overview ẩn danh KHÔNG đổi). 14 passed.

Khẳng định trong hai test đó là **độ lệch so với mốc đo**, không phải số tuyệt đối: user ẩn
danh dùng chung giữa các test và `pytest-randomly` đổi thứ tự chạy mỗi lần.

## (ĐÃ SỬA 2026-08-27) Study Map vỡ HOÀN TOÀN ở chế độ mở — `str(None)` thành chuỗi `"None"`

- **Triệu chứng:** `AUTH_PROTECT_APP_APIS` tắt (chế độ mở, `_require_app_user` trả
  `(None, None)`) thì `/api/study-maps/generate` **500 ngay**, hoặc job chết với nguyên
  văn lỗi psycopg lọt ra tận UI:
  `(psycopg.errors.InvalidTextRepresentation) invalid input syntax for type uuid: "None"`
- **Root cause:** `knowledge_maps.user_id` là `NOT NULL uuid` (`fk()` mặc định
  `nullable=False`). Hai chỗ ép thẳng `str(user_id)`, mà `str(None)` ra CHUỖI `"None"` —
  không phải NULL, nên Postgres không báo "thiếu giá trị" mà báo "uuid sai cú pháp":
  1. `studymap/repository.latest_completed` — chạy TRONG route (`if not force:` tra cache),
     nên đây là chỗ vỡ TRƯỚC, job còn chưa kịp tạo.
  2. `studymap/repository.create_map` — chỗ vỡ thứ hai, job chết sau ~25s.
  `documents/repository.create` đã quy `user_id=None` về user ẩn danh
  (`ensure_anonymous_user()`) từ Phase 2; studymap không làm theo.
- **Fix:** `create_map` quy None về user ẩn danh (cột NOT NULL nên phải có uuid thật);
  `latest_completed` KHÔNG lọc theo chủ sở hữu khi `user_id is None` — đúng quy ước
  `list_by_document` vốn đã có sẵn ngay trong cùng file đó.
- **Vì sao 8 test cũ không bắt được:** cả 8 đều gọi `_protect(be, monkeypatch, owner)`,
  tức chỉ chạy nhánh CÓ đăng nhập. Nhánh `_require_app_user` trả None chưa test bao giờ.
- **Regression:** `test_studymap_generate.py::test_che_do_mo_van_tao_duoc_map` và
  `::test_che_do_mo_van_dung_cache_va_force` (10 passed).
- **Cùng lỗi, CHƯA sửa (ngoài phạm vi lần này, cùng chuỗi màn hình):**
  `quiz/repository.py:25` (`create_quiz`) và `attempts/repository.py:33,45`
  (`open_attempt`) cũng ép `str(user_id)` trên uid có thể None. Chế độ mở đi qua được
  Study Map rồi vẫn chết ở màn tạo quiz. Cách sửa y hệt.
- **Prevention:** cột `NOT NULL uuid` + `str()` là cái bẫy im lặng — `str(None)` KHÔNG
  thành NULL. Chỗ nào nhận uid từ `_require_app_user()` thì phải xử lý None tường minh,
  vì hàm đó trả None là hành vi ĐÚNG theo tài liệu, không phải lỗi.

## (KHÔNG PHẢI LỖI 2026-08-27) Study Map chạy 487 giây — GPU đang bị game chiếm

Đo trên `Day08- RAG Pipeline.docx` (18 chunk): job `done`, 19 node, 7 cạnh, 37 chunk link,
**487,3 giây**. Cùng tài liệu đó chạy mindmap hôm 26 chỉ mất 833s cho 20 node, và tóm tắt
mất 60,9s — nên 487s cho một job 3 nhánh là chậm bất thường.

Nguyên nhân không nằm trong mã. `curl /api/ps` lúc đó:

```
qwen2.5:7b-instruct 5.12 GB, vram 0.19
```

Model 7b (vốn vừa VRAM) chỉ được cấp **0,19 GB VRAM** — phần còn lại chạy CPU.
`nvidia-smi` cho thấy 5378/6141 MiB đã bị chiếm và tiến trình
`TheIsleClient-Win64-Shipping.exe` (game trên Steam) đang giữ GPU ở 100%.

Trước khi kết luận "pipeline chậm", kiểm tra `nvidia-smi --query-compute-apps` và
`curl -s localhost:11434/api/ps`. `size_vram` thấp hơn `size` nhiều = model đang chạy CPU,
và không có bản vá mã nguồn nào chữa được điều đó.

## (ĐÃ SỬA 2026-08-27) Tóm tắt chậm gấp 4 và im lặng 82 giây — cùng bộ lỗi đã sửa cho mindmap

- **Triệu chứng:** tạo tóm tắt tài liệu 18 chunk mất **241,6 giây**; chip tiến trình đứng
  im ở 30% suốt **82,5 giây đầu** rồi mới nhích. Không có lỗi nào, `missing=[]`, bản tóm
  tắt vẫn đúng — nên không ai gọi đây là bug, chỉ thấy "nó chậm".
- **Root cause (3 cái, độc lập):**
  1. `BE/.env` để `SLM_MODEL_SUMMARY=qwen2.5:14b`. Model nặng 9,95 GB, card 6 GiB → Ollama
     chỉ nhét 4,07 GB vào VRAM, phần còn lại chạy CPU, tụt còn ~2,6 tok/s. Root `.env` đã
     là `qwen2.5:7b-instruct`, nhưng `shared/env_loader.load_project_env` nạp `BE/.env`
     TRƯỚC với `override=False` nên BE/.env thắng. **Đúng y hệt lỗi mindmap ngày 2026-08-26.**
  2. `summarize_sections` chỉ gọi `progress_cb` BÊN TRONG vòng `as_completed` — dòng
     progress đầu tiên chỉ đến khi một mục CHẠY XONG.
  3. `summary_factory.summarize` truyền `max_workers=int(os.getenv("SUMMARY_PARALLEL","2"))`
     mà không kẹp theo cổng LLM in-process (`MAX_CONCURRENT_LLM_CALLS=1`). Mục thứ hai
     không chạy song song mà xếp hàng; chờ quá `LLM_QUEUE_WAIT_TIMEOUT_SECONDS` (180s) thì
     ném "LLM busy (in-process)". **Trên tài liệu 18 chunk lỗi này KHÔNG nổ** (mục đầu chỉ
     mất 82s < 180s) — nó là bom hẹn giờ theo kích thước tài liệu.
     Tái hiện được cơ chế mà không cần tài liệu to: hạ `LLM_QUEUE_WAIT_TIMEOUT_SECONDS`
     xuống 5s rồi chạy cùng 3 mục đó —
     `max_workers=2` → 2/3 mục chết (`LLM busy (in-process): all 1 slots in use, waited
     5.0s`), job "xong" sau **14,7s** với bản tóm tắt thiếu 2 mục;
     `max_workers=1` (đã kẹp) → 35,5s, `missing=[]`. Job nhanh hơn ở đây là job HỎNG.
     Hệ quả phụ cùng gốc: `budget = timeout_sec * ceil(n/max_workers) + 15` tính theo số
     worker DANH NGHĨA. Với 3 mục, `max_workers=2` cho budget 615s trong khi thực tế chạy
     tuần tự cần tới 3×300 = 900s → mục cuối có thể degraded dù chưa hề vượt timeout riêng.
- **Fix:** (1) `SLM_MODEL_SUMMARY=qwen2.5:7b-instruct` trong `BE/.env` + `BE/.env.example`,
  kèm comment nói rõ vì sao không phải 14b. (2) `progress_cb` gọi TRƯỚC `ctx_submit`.
  (3) `LocalSummaryPipeline._parallel()` lấy trần từ `llm_factory.inproc_slots()` — cùng
  cách đã dùng cho `mindmap_factory._enrich_parallel`.
- **Đo lại (cùng tài liệu `day08-_rag_pipeline_docx`, 18 chunk, 3 mục):**

  |                   | trước  | sau   |
  |-------------------|--------|-------|
  | tổng              | 241,6s | 60,9s |
  | riêng summarize   | 211,1s | 51,8s |
  | riêng synthesize  | 30,5s  | 9,1s  |
  | progress đầu tiên | 82,5s  | 0,03s |
  | mục degraded      | 0      | 0     |
  | overview          | 335 ký tự | 581 ký tự |

  7b không hề tóm tắt tệ hơn 14b ở đây — chunk_refs mục 3 tăng 7→13, entities 8→10.
- **Regression:** `tests/test_summary_factory.py` (3 test kẹp song song),
  `tests/test_summary_summarize.py::test_bao_progress_TRUOC_khi_muc_dau_chay_xong` (đếm số
  lần progress ĐÃ kêu tại thời điểm lời gọi LLM đầu tiên, không đếm tổng lúc xong).
- **Prevention:** đừng để hai biến env phải khớp tay nhau — lấy trần từ chính cái cổng.
  Và khi sửa một pipeline, grep pipeline anh em ngay: `summarize.py` vốn ghi rõ trong
  docstring là "clone shape enrich.py", nên nó clone luôn cả ba lỗi.

## (2026-08-27) Bật `SUMMARY_FACTS` làm study mode TỆ HƠN trên qwen2.5:7b — đừng bật

Có hai vấn đề tách bạch ở đây.

**(a) Đã sửa — cờ không nằm trong khoá cache.** `content_hash` gồm `PIPELINE_VERSION`,
`length_mode`, `mode`, cờ `coverage`, nhưng KHÔNG gồm cờ `facts`. Phase 5 đã chặn đúng lỗi
này cho `coverage` mà không ai làm cho `facts`. Hậu quả: bật `SUMMARY_FACTS=1` lên thì bản
đã cache lúc cờ tắt vẫn khớp hash và được trả về — `mode=study` âm thầm rơi về fallback
key_points, không có dấu hiệu gì. Đã thêm tham số `facts` vào `content_hash`; cả
`main._summary_input_and_hash` LẪN `summary_graph.collect_node` đều mirror (bài học Phase 5:
thiếu một trong hai là cache lệch).

**(b) CHƯA sửa và không định sửa — cờ vẫn nên để TẮT.** Đo thật trên
`day08-_rag_pipeline_docx` với `qwen2.5:7b-instruct`:

|                        | FACTS=0 | FACTS=1 |
|------------------------|---------|---------|
| thời gian summarize    | 40,7s   | 59,0s   |
| mục trả được facts     | 0/3     | **1/3** |
| study.key_concepts     | 13      | 7       |
| study.self_check       | 10      | 7       |
| definitions/formulas/examples/common_mistakes | 0 | 0 |

7b không kham nổi JSON 7 khoá facts — 2/3 mục trả về không có facts, và study block dựng từ
đó NGHÈO HƠN đường fallback key_points. Chậm hơn 45% để nhận kết quả tệ hơn.

Ghi chú cho người đọc sau: 4 mục `definitions/formulas/examples/common_mistakes` trong
modal tóm tắt hiện đang LUÔN rỗng ở chế độ study. Đó là hệ quả của cờ tắt, không phải lỗi
render. Muốn lấp thì cần model mạnh hơn cho riêng bước này, không phải bật cờ lên.

## (ĐÃ SỬA 2026-08-21) `QUERY_GRAPH chưa khởi tạo` — site-packages global trôi khỏi MỌI pin

- **Triệu chứng:** `/health` trả `query_graph_ready: false` +
  `ModuleNotFoundError("No module named 'langchain_core.pydantic_v1')`. Ingest và toàn bộ
  StudyMap chạy bình thường, riêng `/query` (chat) chết. FE hiện "QUERY_GRAPH chưa khởi tạo".
- **Root cause:** Python global không còn khớp `requirements.txt` ở BẤT KỲ dòng nào —
  langchain 0.2.17 (pin >=0.3.27), langchain-core 1.4.8 (pin <0.4), langchain-community
  0.2.19, langchain-text-splitters 0.2.4, langgraph 1.0.1 (pin <0.3), pydantic 2.12.5
  (pin <2.11). langchain 0.2.x gọi `langchain_core.pydantic_v1`, thứ langchain-core 1.x
  đã bỏ. Đây chính là mục "Global python site-packages trôi khỏi requirements.txt pin"
  bên dưới, lần này đủ nặng để làm chết một pipeline.
- **Fix:** venv riêng `BE/.venv` + `pip install -r requirements.txt`. KHÔNG cài đè lên
  Python global: hạ langgraph 1.x xuống 0.2.x ở phạm vi máy sẽ đụng mọi project khác, và
  langgraph 1.x kéo ormsgpack vốn bị Windows Application Control chặn.
  Chạy BE: `BE/.venv/Scripts/python.exe -m app.main`.
- **Prevention:** `/health` đã phơi `query_graph_error` — nhưng không ai đọc /health trước
  khi kết luận "chat hỏng". Kiểm tra /health TRƯỚC khi đọc log. Và đừng chạy BE bằng Python
  global nữa; global sẽ trôi tiếp.

## (KHÔNG PHẢI LỖI 2026-08-21) `/query-stream/<job_id>` trả 401 khi bật AUTH_PROTECT_APP_APIS

`EventSource` của trình duyệt KHÔNG gửi được header `Authorization` — đây là giới hạn của
Web API, không phải bug. Nên khi bật bảo vệ app API, SSE luôn 401.

FE đã xử lý: `es.onerror` gắn cờ `sseConnectionLost`, `shouldPollFallback` cho qua, rồi
`pollQueryStatus` gọi `/query-status` qua `apiFetch` (có Bearer). Có comment "Phase F.1"
tại `ChatArea.jsx`. Thấy 401 này trong Network tab thì BỎ QUA — chữa nó (nhét token vào
query string) là tự tạo lỗ hổng rò token qua log server.

## (KHÔNG PHẢI LỖI 2026-08-21) Study map 44 node nhưng `knowledge_edges` chỉ có 2 hàng

Đọc `edges: 2` rồi kết luận "bước Relations rớt cạnh" là SAI. Cây cha-con nằm ở cột
`knowledge_nodes.parent_node_id`, KHÔNG nằm ở `knowledge_edges`. Đo thật trên map
686f8481: 43/44 node có `parent_node_id` (chỉ root không có), phân tầng 1 root → 6 section
→ 27 concept → 10 example. `knowledge_edges` chỉ giữ liên kết NGANG (ngoài cây) — 2 cạnh
đó đều là quan hệ thật.

Muốn biết graph có đầy đủ không thì đếm `parent_node_id`, đừng đếm `knowledge_edges`.

## (2026-08-21) `PATCH /api/attempts/<id>/answers` nuốt im lặng khoá lạ

Route nhận `answers` dạng list và đọc `a.get("user_answer")`. Gửi nhầm tên trường (ví dụ
`answer_text`) thì mọi đáp án lưu thành `None`, route vẫn trả **200**, bài chấm ra 0 điểm
và không có lỗi nào ở đâu cả. Mất hai vòng thử ~5 phút mới tìm ra khi viết script seed.

CHƯA SỬA. Hướng sửa: dict item không có khoá `user_answer` thì trả 400 kèm tên khoá lạ,
thay vì mặc định None.


## (ĐÃ SỬA 2026-08-21) Smoke end-to-end với LLM thật — 3 lỗi mà 696 unit test không bắt được

Chạy đúng kịch bản demo PRD mục 19 (upload tài liệu Toán → quiz 10 câu → làm sai phần
"quy tắc hàm hợp" → báo yếu → chỉ về mục 2.3 → luyện 5 câu) trên **Ollama thật + bge-m3
thật + Postgres thật**. Toàn bộ unit test đều dùng LLM giả nên cả ba lỗi dưới đây lọt lưới.

### 1. `/api/documents/*` trả status NGOÀI tập đặc tả

- **Triệu chứng:** ingest xong hoàn toàn (4 chunk, progress 1.0) nhưng
  `GET /api/documents/{id}` trả `status="ready"`. Client chờ `completed` theo đúng tài
  liệu thì chờ vĩnh viễn — smoke treo 600s rồi bỏ cuộc.
- **Root cause:** `repository._row()` trả trạng thái PIPELINE (`processing/index_ready/
  ready/error`) ở khoá `status` để call site cũ (`/list-indexed`, `/sources/<id>/status`)
  không phải sửa. API mới `/api/documents/*` dùng lại nguyên dict đó, nên nó phát ra
  `ready` — giá trị không có trong `uploaded|processing|completed|failed|deleted` (đặc tả
  3.2.4 / 8.3). Cột DB thì vẫn đúng.
- **Fix:** `_row()` thêm khoá `spec_status` (cột `documents.status`); `_doc_public()` trả
  `status = spec_status` và đưa trạng thái pipeline sang `ingest_status`. Route cũ không đổi.
- **Prevention:** API mới KHÔNG được tái dùng nguyên dict của tầng cũ chỉ vì tiện — hai
  API có hai hợp đồng khác nhau. Test `test_documents_api.py` giờ khẳng định `status` luôn
  nằm trong tập đặc tả, không chỉ khẳng định nó "không rỗng".

### 2. Lỗi provider LLM đầu tiên bị nuốt, báo nhầm hoàn toàn

- **Triệu chứng:** tạo quiz hỏng với thông báo `All AI providers failed (tried ['ollama',
  'gemini']): 401 ... ACCESS_TOKEN_TYPE_UNSUPPORTED`. Đọc xong đi kiểm tra key Gemini —
  sai hướng. Nguyên nhân thật là **Ollama timeout** (model 14B sinh 10 câu vượt 180s mặc
  định của `QUIZ_LLM_TIMEOUT_SEC`), rồi mới rơi sang Gemini vốn không có key hợp lệ.
- **Root cause:** vòng fallback trong `ask_ai` chỉ giữ `last_error`, nên lỗi của provider
  ĐẦU biến mất hoàn toàn khỏi thông báo lẫn log.
- **Fix:** log từng provider ngay khi nó hỏng (kèm `feature` + `model`) và gộp TẤT CẢ lỗi
  vào exception cuối.
- **Prevention:** chuỗi fallback nào cũng phải báo cáo mọi mắt xích. "Thông báo lỗi cuối"
  của một chuỗi fallback gần như luôn là mắt xích ÍT liên quan nhất tới nguyên nhân thật.

### 3. So sánh trước/sau luyện tập im lặng không đo được (FR-11.10)

- **Triệu chứng:** làm bài luyện đúng 100% mà màn hình tiến bộ hiện
  `hàm hợp: 0.0 -> None (delta None)` — tức "chưa đo". Tiêu chí MVP #10 và #12 hỏng.
- **Root cause:** `concept_tags` do LLM tự đặt. Bài chẩn đoán ra tag `"hàm hợp"`, bài
  luyện sinh sau đó ra `"quy tắc hàm hợp"`. `compare_masteries` lọc theo topic của review
  item nên hai bên không bao giờ khớp. Không có ngoại lệ nào được ném — chỉ là số liệu rỗng.
- **Fix:** khi sinh practice quiz, **rule ép** tag chủ đề của review item vào mọi câu hỏi
  (`config["practice_topic"]`). Chủ đề đã biết chắc từ review item, không có lý do để model
  quyết định lại — cùng nguyên tắc "rule quyết định liên kết, LLM chỉ viết lời" ở Phase 6.
- **Regression:** `test_practice_and_progress.py::test_practice_tags_are_forced_to_the_
  review_topic` — LLM giả cố tình trả tag `"ten khac hoan toan"`, test khẳng định tag chủ
  đề bị ép vào đầu VÀ comparison có số ở cả hai phía.
- **Prevention:** hai phía của một phép so sánh không được lấy khoá từ hai nguồn tự do
  khác nhau. Và **kiểm tra im lặng là kiểm tra vô dụng**: script smoke ban đầu vẫn in
  "SMOKE PASS" trong khi cột "sau" toàn rỗng — giờ nó fail nếu mọi `delta` đều None.

### Số liệu đo được (Ollama qwen2.5:7b-instruct, máy local)

| Bước | Thời gian | Kết quả |
| --- | --- | --- |
| Ingest (chunk + bge-m3 + FAISS + memory tree) | ~70s | 4 chunk, 6 section đúng cây |
| Tạo quiz 10 câu | ~55s | 10/10 giữ, 0 câu bị FR-13 loại, 1 lần gọi model |
| Chấm 10 câu trắc nghiệm | <1s | đúng 8, sai 2 |
| Review plan | ~11s | chỉ đúng "mục 2.3 Quy tắc hàm hợp" |
| Tạo 5 câu luyện | ~42s | 5/5 giữ, 0 loại |

Phát hiện chất lượng còn để mở: tài liệu 1300 ký tự chỉ chia được **4 chunk**, nên
`/api/search` với truy vấn "quy tắc đạo hàm hàm hợp" trả top-1 là đoạn Chương 1 (không
chứa "hàm hợp"). Chunk quá thô làm truy hồi kém — chưa sửa, cần đo thêm trên tài liệu dài.


## (ĐÃ SỬA 2026-07-17) Huỷ tóm tắt kẹt "Đang huỷ… (36%)" mãi — cancel job không còn executor + FE poller không biết "interrupted"

- **Triệu chứng:** Đang tạo tóm tắt, bấm Huỷ → chip kẹt "Đang huỷ… (36%)" vĩnh viễn, %
  đứng yên, không bao giờ thoát trạng thái huỷ. (Huỷ khi executor còn sống hoạt động đúng —
  đã chứng minh bằng repro graph thật.)
- **Root cause (2 tầng, đo bằng repro trực tiếp):**
  1. BE: `jobs_store.request_cancel` CHỈ set cờ `cancel_requested=1` và trông chờ executor
     đang sống ack giữa các node. Job KHÔNG còn executor — `pending` trong queue, hoặc
     `interrupted` (BE restart → `mark_interrupted_jobs` đánh dấu job mồ côi, GIỮ progress 36)
     — thì không ai ack cờ → status không bao giờ terminal.
  2. FE: `jobPoller.js` chỉ coi done/error/timeout/cancelled là terminal — "interrupted"
     KHÔNG có trong tập (queryPolling.js CÓ, jobPoller quên) → poll vô hạn, label bị khoá
     "Đang huỷ…" (cancelRequestedRef) + progress đóng băng đúng như user thấy.
- **Fix:** (1) `request_cancel` chuyển THẲNG `pending`/`interrupted` → `cancelled` trong cùng
  UPDATE (running/processing giữ cooperative; terminal giữ nguyên → idempotent). Sửa MỘT chỗ
  ở store → summary LẪN mindmap cancel hưởng chung. (2) `/summary-cancel` 404 job lạ (cùng
  contract `/summary-status`), trả `status` sau cancel. (3) `summary_graph.assemble_node`
  thêm 2 cancel checkpoint: trước coverage judge (LLM dài) + trước persist — cancel đến sau
  entry-guard vẫn KHÔNG persist/done (done-with-result vẫn atomic). (4) FE `jobPoller` coi
  "interrupted" là terminal (onError, message riêng qua `messages.interrupted`).
- **Regression:** BE `test_jobs_cancel.py` (running cooperative / pending+interrupted →
  cancelled ngay / terminal idempotent), `test_summary_graph.py::test_cancel_mid_summarize_
  reaches_terminal_cancelled` + `test_cancel_during_coverage_judge_does_not_persist_or_done`,
  `test_summary_routes.py` (cancel 404 job lạ/khác type, interrupted → "cancelled", done →
  safe no-op). FE `summaryJob.test.js` (cancelled → onCancelled dừng hẳn; interrupted →
  onError, không poll vô hạn).
- **Prevention:** Cancel theo cờ cooperative PHẢI có đường terminal cho job không còn
  executor — endpoint cancel không được chỉ "ghi cờ rồi hy vọng". FE poller: tập status
  terminal phải khớp ĐỦ tập status BE có thể ghi (interrupted sinh ra ở startup-reconcile,
  không chỉ trong flow chạy bình thường); thêm status mới phía BE → rà mọi poller.
- **Tái điều tra 2026-07-17 (user báo "vẫn kẹt" SAU commit fix):** code fix ĐÚNG — nguyên nhân
  còn lại là DEPLOYMENT STALE: stack thật user mở (compose project `memvid_auth_smoke`,
  FE :3000 / BE :8080, `QUEUE_ENABLED=true` + rq-worker) build từ image 2026-07-14, TRƯỚC
  commit `0bd4624` 3 ngày. Verify trực tiếp: `docker exec <backend|rq-worker> grep
  "pending','interrupted'" jobs_store.py` → FIX_ABSENT; FE bundle không có message
  "gián đoạn trên server". Sau `docker compose -p memvid_auth_smoke --profile worker up -d
  --build backend rq-worker frontend`: smoke Playwright trên UI thật PASS — cancel lúc
  running (45%, mục 3/8) → `/summary-cancel` 200 `{ok,status:"running"}` → 8s sau
  `/summary-status` trả `cancelled`, chip thoát "Đang huỷ…", notice "Đã huỷ tạo tóm tắt.",
  `summary_active_job` localStorage cleared, không summary nào bị lưu, tạo lại ngay OK.
  RQ path đã rà: queued-rồi-worker-nhặt được entry-guard chặn (không persist), cancel_cb
  check sau MỖI section LLM call → trễ tối đa 1 call. Bẫy phụ khi rebuild: root `.env`
  KHÔNG có `COMPOSE_PROJECT_NAME` → `docker compose` trần build/chạy project `memvid_new`
  KHÁC stack user đang mở và đụng port 8080 — phải `-p memvid_auth_smoke` (hoặc set
  COMPOSE_PROJECT_NAME vào .env như .env.example).
- **Prevention (ops):** "fix rồi mà user vẫn thấy bug" → bước 1 LUÔN so runtime user mở
  với code: `docker ps` xem project/created-time, `docker exec grep <chuỗi đặc trưng fix>`
  trong container + FE bundle. Đừng đọc lại code trước khi chứng minh code đó ĐANG chạy.

## (ĐÃ SỬA 2026-07-06) Cache hit trả "Không có phản hồi." — race job done-trước-result + 4 lỗ contract

- **Triệu chứng:** Câu hỏi bị cache HIT (nhanh <1s) → FE hiện "Không có phản hồi." dù Redis
  có answer đầy đủ; câu MISS (chậm 30s+) trả lời bình thường. User thấy: "noi dung la gi"
  OK nhưng "nội dung là gì"/"nọi dung là gì" rỗng. Reproduce 3/3 bằng smoke script.
- **Root cause (đo trực tiếp, không đoán):** `finalize_node` set `status="done"` vào jobs_store
  NGAY TRONG graph; `result` được `_finalize_query_job` (main.py) gắn SAU khi `graph.invoke`
  trả về — giữa 2 bước còn `_detect_query_interrupt` đọc checkpoint sqlite (chậm, state to).
  Job nhanh → FE poll trúng cửa sổ `status=done, result=None` → answer rỗng. Job chậm không
  bao giờ trúng → asymmetry đánh lừa chẩn đoán về phía diacritics/cache-logic.
- **Fix:** finalize_node KHÔNG set status nữa (chỉ progress); "done" đi CÙNG result trong một
  update duy nhất ở `_finalize_query_job`. + Bịt 4 lỗ contract (codex audit xác nhận):
  1. cache_lookup_node: hit phải có answer non-empty mới `done=True`; lookup exception →
     đi tiếp pipeline (trước đây → ErrorHandler, chặn đường trả lời).
  2. Mọi hit path trong llm_cache (`_answer_ok`): entry answer rỗng = không tồn tại.
  3. Mọi write path (semantic_store, _set_cached_query L1, finalize): answer rỗng/whitespace
     không được ghi (`cache_write_skipped_empty_answer`).
  4. `gen_fallback` flag: message chẩn đoán "Không nhận được phản hồi từ model..." KHÔNG
     được cache (trước đây cache như answer thật → poisoning mọi câu tương đương).
- **Regression:** `test_llm_cache.py` — empty_cached_answer_treated_as_miss_all_paths,
  store_skips_empty_answer, vn_variant_flow_same_document, graph_cache_hit_empty_answer_falls_through,
  graph_cache_lookup_exception_falls_back_to_llm, graph_finalize_skips_store_when_answer_empty
  (31 test). Smoke: `python BE/scripts/smoke_semantic_cache.py` — 6/6 PASS.
- **Prevention:** (1) Trạng thái terminal của job PHẢI được ghi atomically cùng payload kết quả
  — không bao giờ set "done" ở một tầng rồi gắn result ở tầng khác. (2) Bug "lúc có lúc không"
  tương quan với TỐC ĐỘ response = nghĩ ngay đến race polling, đừng chỉ soi logic nghiệp vụ.
  (3) Cache lookup exception không bao giờ được route sang error-terminal — cache là tối ưu.

## (2026-07-06) bge-m3: câu Việt CÓ dấu vs KHÔNG dấu embed rất khác nhau (cosine 0.558) — đừng gác diacritics bằng cosine

- **Triệu chứng:** Nâng cấp semantic cache, thiết kế đầu: alias không-dấu hit phải verify
  cosine ≥ threshold (chống đồng tự "bán"/"bàn"). Smoke Docker thật: "noi dung chinh cua
  tai lieu la gi" KHÔNG hit entry "Nội dung chính của tài liệu là gì?" — đo trực tiếp
  trong container: cosine 2 form = **0.558** (threshold 0.85).
- **Nguyên nhân:** bge-m3 mean-pool tokenize 2 form khác hẳn nhau → cặp CÙNG nghĩa
  có/không dấu sim thấp; ngược lại cặp homograph KHÁC nghĩa (lệch 1 ký tự) sim rất cao
  → cosine verify gác NGƯỢC chiều đe doạ: chặn true-positive, cho qua false-positive.
- **Cách xử lý (đã làm):** bỏ cosine verify ở alias path; gác bằng **LLM judge** (so intent
  2 câu dạng chữ — judge thấy dấu, phân biệt được nghĩa). Judge tắt → alias hit thẳng
  (toàn câu normalized trùng modulo dấu = tín hiệu mạnh, đánh đổi ghi rõ trong DR-2).
  Regression: `test_nodia_variant_hits_via_alias`, `test_nodia_reverse_direction_hits`,
  `test_nodia_alias_homograph_judge_denies`. Smoke live: hit `kind=exact_nodia` 5.1s vs cold 39.7s.
- **Prevention:** guard dựa trên embedding phải CALIBRATE bằng số đo thật trên đúng encoder
  + đúng loại text trước khi tin — trực giác "cùng nghĩa thì sim cao" sai với cross-form
  (có dấu/không dấu, viết tắt, ngôn ngữ trộn). Unit test vector giả không thay được số đo thật.
- **Quan sát phụ (chưa sửa, ghi nhận):** finalize re-store answer vào cache MỖI lần hit
  (3 dòng cache_write cho 3 hit trong smoke) — idempotent, chỉ tốn 1 SETEX + refresh TTL,
  hành vi có từ v1. Muốn tối ưu: skip set_cached khi payload lấy từ cache.

## (ĐÃ SỬA 2026-07-06) 'LateChunkEmbeddings' object is not callable — LC FAISS path chết mỗi query

- **Triệu chứng:** Mỗi query log 2 dòng: langchain warning "`embedding_function` is expected
  to be an Embeddings object, support for passing in a function will soon be removed" +
  `HybridRetriever.retrieve_faiss_only: LC path failed: 'LateChunkEmbeddings' object is not
  callable`. Retrieval VẪN ra kết quả (rơi về legacy FAISS im lặng) nên dễ bỏ qua.
- **Nguyên nhân:** `llm_factory.py::LateChunkEmbeddings` là plain class, KHÔNG kế thừa
  `langchain_core.embeddings.Embeddings`. LangChain FAISS check
  `isinstance(embedding_function, Embeddings)` — fail → coi nó là callable (đường deprecated),
  gọi `obj(text)` → TypeError not callable → LC path fail mọi `similarity_search_with_score`.
  Cả 2 dòng log cùng MỘT gốc. Duck-typing (có đủ embed_query/embed_documents) KHÔNG đủ —
  langchain phân nhánh bằng isinstance.
- **Cách xử lý (đã làm):** 1 dòng — `class LateChunkEmbeddings(_LCEmbeddings)` (import
  `Embeddings` module-level). 2 method abstract đã có sẵn.
- **Regression:** `test_embedding_late_chunk.py::test_late_chunk_embeddings_is_langchain_embeddings`
  (assert isinstance). Đã chạy kèm `test_store_precomputed.py` + `test_llm_cache.py` — xanh.
- **Prevention:** Viết adapter cho interface langchain → PHẢI subclass base class thật
  (`Embeddings`, `BaseRetriever`…), đừng duck-type; langchain rẽ nhánh isinstance ở nhiều chỗ.
  Test wiring assert `isinstance(..., Embeddings)` chứ không chỉ `hasattr`.
- **Lưu ý liên quan (ĐÃ XỬ LÝ cùng ngày):** hiện tượng "hỏi lại y hệt vẫn soạn mới" trong CÙNG
  phiên chat không phải bug này — trước đây `cache_lookup_node` bypass MỌI câu khi có
  `conversation_history`. Đã đổi: chỉ bypass câu FOLLOW-UP; câu STANDALONE
  (`llm_cache.is_standalone_question` — heuristic conservative: câu <4 từ, anaphora
  nó/này/đó/that/it..., mở đầu còn/thế/vậy/what about... → follow-up) vẫn cache.
  Điều kiện an toàn: `generate_answer_node` BỎ history khỏi prompt khi `cache_key` được set
  → answer context-free → store không poisoning (lookup/store nhất quán). Metric mới
  `standalone_with_history`. Regression: `test_llm_cache.py::test_is_standalone_question_heuristic`
  + `test_standalone_question_with_history_uses_cache`. Heuristic nghiêng về bypass —
  sai hướng đó chỉ mất cache, sai hướng ngược lại mới sinh answer thiếu ngữ cảnh.

## (ĐÃ SỬA 2026-07-05) Mindmap viewer + PNG export vỡ hoàn toàn — thiếu import MindElixir.css

- **Triệu chứng:** Mở sơ đồ tư duy: toàn bộ text node dồn thành MỘT dòng góc trên-trái
  ("Tổng quan tài liệuPhát hiện xâm phạm…"), root lơ lửng, 2 đường bezier bay lạc, canvas
  trống khổng lồ. PNG export y hệt (snapdom chụp trung thực DOM đang vỡ).
- **Nguyên nhân (3 lớp):**
  1. `mind-elixir/style` (dist/MindElixir.css) KHÔNG được import ở đâu cả — mind-elixir v5
     layout HOÀN TOÀN bằng CSS (`me-nodes` flex, `me-tpc` block...). Thiếu nó, custom elements
     rơi về `display:inline` → sụp toàn bộ. Bundle build cũng không có (verified grep dist).
  2. THEME custom chỉ set 4/22 cssVar; MindElixir.css dùng `var(--map-padding)`,
     `--main-gap-x/y`, `--node-gap-x/y`, `--root-radius`… KHÔNG có fallback → declaration
     invalid, spacing sụp dù đã import CSS.
  3. Export chụp `mind.nodes` (element `me-nodes`) TÁCH khỏi `.map-canvas` — rule then chốt
     là descendant selector `.map-canvas me-nodes{display:flex}` không match trong clone
     snapdom → PNG vỡ kể cả khi viewer đúng. Không có `scale` → ảnh mờ.
- **Cách xử lý (đã làm):** import `"mind-elixir/style"` trong `MindElixirView.jsx`; THEME
  PhongDoc set đủ 22 var (guard bằng `theme.test.js` — thiếu var nào test đỏ); export chụp
  `mind.map` (`.map-canvas`) + `scale: 2`.
- **Prevention:** dùng thư viện render bằng CSS-file riêng → kiểm tra CSS có vào bundle
  (`grep <rule đặc trưng> dist/assets/*.css`). Chụp DOM bằng snapdom/html2canvas → target
  phải CHỨA đủ tổ tiên mà CSS selector cần. Theme override một thư viện → set đủ TOÀN BỘ
  bộ var nó tiêu thụ, đừng set một phần.

## (ĐÃ SỬA 2026-07-05) Mindmap docx nông: heading_path rỗng → skeleton filler "Tổng quan tài liệu"

- **Triệu chứng:** Tạo sơ đồ cho docx → cây chỉ có root → 1 section "Tổng quan tài liệu"
  → vài idea; không sâu hơn, relations luôn rỗng (skip khi <2 section).
- **Nguyên nhân (chuỗi 4 khâu):**
  1. mammoth chỉ sinh `#`/`##`/`###` cho Word Heading styles thật — docx sinh viên dùng
     bold/đánh số tay → markdown 0 heading → mọi chunk `heading_path=""`.
  2. Chỉ `_from_headings` tạo được chiều sâu; tree_sections/clusters đều FLAT. Fallback
     tree_sections với ≤18 chunk trả đúng 1 section size-based tên "Tổng quan tài liệu".
  3. Kể cả khi có heading: `embed_index_node` cũ yêu cầu `len(headings)==len(entries)` —
     QR sub-split 1 chunk là lệch → rớt TOÀN BỘ heading_path của doc.
  4. `content_hash` không hash heading metadata → re-ingest phục hồi heading (text không đổi)
     vẫn trúng cache cũ, trả mãi map nông.
- **Cách xử lý (đã làm, PIPELINE_VERSION → skeleton_v2):**
  - `clean.py::promote_headings`: promote heuristic (dòng bold đứng một mình ≤90 ký tự không
    kết thúc ".", `Chương/Phần/Bài/Mục`, `1.`→##, `1.1`→###, La Mã→#) — CHỈ khi doc chưa có
    heading nào; item list sát nhau không bị promote (yêu cầu blank 2 phía).
  - `ingest_graph.py`: map heading qua `entry["chunk_index"]` (đã có sẵn cho late chunking)
    thay vì alignment 1:1 — sub-split không rớt heading nữa.
  - `skeleton.py::_from_tree_sections` yêu cầu ≥2 section (1 section = filler, bỏ).
  - MỚI `outline.py::build_outline`: skeleton "single" → 1 LLM call sinh mục lục 2 tầng
    (chunk_keys validate theo id thật); thành công → method "llm_outline", lỗi → root-only
    + degraded_missing "skeleton".
  - `content_hash(..., chunk_headings)` hash cả heading (prefix `\x02`); `generator.skeleton_method`
    được persist để chẩn đoán record đã lưu.
  - SKIP_MODEL_LOAD giờ khai `degraded=True` ở enrich/relations (trước im lặng trả skeleton
    như bản hoàn chỉnh).
- **Regression:** `test_promote_headings.py`, `test_mindmap_outline.py`, `test_mindmap_skeleton.py::
  test_single_tree_section_is_rejected_as_filler`, `test_late_chunk_ingest.py::test_heading_path_
  survives_subsplit`, `test_mindmap_schema_v2.py` (hash headings + skeleton_method).
- **Lưu ý:** dữ liệu đã index TRƯỚC fix vẫn heading_path rỗng — muốn map sâu phải re-upload
  (re-ingest) tài liệu; hash mới sẽ tự bypass cache cũ.
- **Regression cùng ngày (đã vá, skeleton_v3):** bản đầu của `promote_headings` chỉ match
  `**bold**` — mammoth THẬT sinh `__bold__` VÀ escape punctuation (`1\.` chứ không phải `1.`)
  → doc Q&A re-upload vẫn trượt promote. Vá: `_BOLD_LINE_RE` nhận cả `__`/`**` (backreference
  `(\*\*|__)...\1`), thêm `unescape_mammoth` (bỏ `\` trước bộ punctuation AN TOÀN `. ( ) ! ? , : ; … " '`
  — KHÔNG đụng `# * - [ ]` tránh tạo markdown giả) chạy TRƯỚC promote trong `clean_markdown`.
  Bài học: viết heuristic parse markdown phải kiểm bằng OUTPUT THẬT của converter (đọc chunk
  từ sqlite), đừng viết theo markdown "chuẩn" trong đầu. Test: `test_promote_headings.py`
  (case mammoth dialect), FE mirror `evidence.js::unescapeMd` cho data cũ.
- **Regression vòng 2 cùng ngày (đo qua smoke Docker thật, đã vá):**
  1. Cap heading 90 ký tự chặn câu hỏi Q&A tiếng Việt bold (đo thật: 203 ký tự) → tách cap:
     bold đứng một mình (tín hiệu mạnh) = 250, dòng đánh số trần = 90.
  2. `MINDMAP_LLM_TIMEOUT_SEC` mặc định 120s không đủ cho enrich prompt nested-detail trên
     qwen3.5:9b CPU (3/4 nhánh degraded) → compose set 240s (cả backend + mindmap-service;
     lưu ý pipeline chạy trong mindmap-service khi `MINDMAP_SERVICE_ADDR` bật — set env đúng container).
  3. qwen thi thoảng trả JSON hỏng delimiter (~1/4 nhánh) → `enrich._ask_json` retry đúng 1 lần
     trước khi degraded. Regression: `test_enrich_retries_once_on_malformed_json`.

## Late chunking + EMBEDDING_MODEL_NAME chưa set → tách không gian embedding (MiniLM vs bge-m3)

- **Triệu chứng:** Bật late chunking nhưng query/memory/một số path lại embed bằng
  all-MiniLM (384) trong khi chunk index là bge-m3 (1024) → cosine vô nghĩa, retrieve trật.
  Trong Docker: log `model=sentence-transformers/all-MiniLM-L6-v2 dim=384`.
- **Nguyên nhân:** `get_embedding_model(model_name)` tôn trọng tên caller truyền; nhiều nơi
  truyền `store.MODEL_NAME` (đóng băng lúc import = default all-MiniLM khi env chưa set).
  Late chunking là scheme TOÀN CỤC nhưng lại nhận model ngắn-context → vỡ.
- **Cách xử lý (đã làm):** dưới late chunking, `get_embedding_model` BỎ QUA `model_name`
  caller, luôn resolve `get_late_chunk_encoder(os.getenv("EMBEDDING_MODEL_NAME") or None)`
  (env hoặc bge-m3) — đồng nhất với `get_embeddings`. ⇒ memory tree / mindmap /
  `_optional_prefix_embedding_list` / query đều dùng MỘT encoder. Regression:
  `test_embedding_late_chunk::test_get_embedding_model_ignores_caller_minilm_default`.
- **Prevention:** Docker vẫn nên set `EMBEDDING_MODEL_NAME=BAAI/bge-m3` (đã thêm vào compose)
  cho rõ ràng. Đổi model → rebuild index. (Phát hiện qua **codex audit** + Docker log thật.)

## (KHÔNG CÒN ÁP DỤNG 2026-09-01 — lớp QR/video là của dự án khác, đã gỡ khỏi kho)
## Video QR ghi 0 frame trong container headless (opencv-python-headless)

- **Triệu chứng:** `Completed: 0/N frames written successfully` / `Failed to write frame`;
  file .mp4 tạo ra rỗng/hỏng. Local Windows cũng từng in 0/N dù video vẫn tạo.
- **Nguyên nhân:** `writer.isOpened()` chỉ chứng minh writer mở được, KHÔNG chứng minh
  codec↔container encode được; `cv2.VideoWriter.write()` trả None (không tin được làm
  tín hiệu thành công). Code cũ thử XVID/DIVX/MJPG nhưng ghi vào `.mp4` (sai cặp).
- **Cách xử lý (đã làm):** `video_utils.save_qr_frames_to_video` ghép codec↔đuôi (mp4v/avc1→.mp4,
  MJPG/XVID→.avi), ghi xong rồi `_video_is_valid()` (tồn tại + size + `VideoCapture.read()`
  đọc được ≥1 frame) mới chấp nhận; không thì thử codec/đuôi khác. Và video là LƯU TRỮ PHỤ →
  `chunk_processor` nuốt lỗi save (video_path="") để KHÔNG chặn indexing (text đã ở FAISS).
  Regression: `test_video_codec.py`, `test_chunk_processor_index::test_video_failure_is_non_fatal`.

## UnboundLocalError 'get_embeddings' ở append_chunks_to_lc_index (LangChain FAISS path)

- **Triệu chứng:** Khi `USE_LC_VECTOR_STORE=1`, append chunk in `[vector_store] LangChain
  vector store failed, fallback legacy FAISS: cannot access local variable 'get_embeddings'`
  → âm thầm rơi về raw FAISS (vẫn chạy nhưng sai backend dự kiến). Phát hiện qua WORKFLOW
  SMOKE THẬT, không phải unit (unit raw-path không chạm nhánh LC).
- **Nguyên nhân:** Trong `append_chunks_to_lc_index` có `from app.clients.llm_factory import
  get_embeddings` Ở GIỮA hàm (khối __meta__) → Python coi `get_embeddings` là biến CỤC BỘ cho
  CẢ hàm → `emb = get_embeddings()` ở đầu hàm ném UnboundLocalError.
- **Cách xử lý (đã làm):** bỏ import lồng trong hàm; dùng lại `emb` (đã gán từ get_embeddings
  module-level ở đầu hàm) để lấy `emb_dim`. Regression: `test_store_precomputed.py::
  test_lc_path_precomputed_no_get_embeddings_shadow` (ép USE_LC_VECTOR_STORE=1 + embeddings).
- **Prevention:** KHÔNG `from x import y` giữa hàm nếu `y` đã dùng như tên module-level trong
  cùng hàm — sẽ shadow toàn hàm. Có test chạm nhánh LC FAISS (không chỉ raw).

## AutoModel.from_pretrained nạp .bin bị chặn với torch 2.5.x (late chunking) → dùng safetensors

- **Triệu chứng:** `LateChunkEncoder` nạp bge-m3 qua `AutoModel.from_pretrained` ném
  `ValueError: Due to a serious vulnerability issue in torch.load ... require torch >= v2.6`
  (CVE-2025-32434). Late chunking không tạo được vector → ingest rơi về fallback naive.
- **Nguyên nhân:** transformers chặn `torch.load` file `pytorch_model.bin` khi torch < 2.6.
  Repo PIN `torch==2.5.1+cpu` (xem lý do CUDA/Docker) → không nâng. Cache bge-m3 có CẢ
  `model.safetensors` lẫn `pytorch_model.bin`; mặc định transformers thử .bin → bị chặn.
- **Cách xử lý (đã làm):** `AutoModel.from_pretrained(name, use_safetensors=True)` trong
  `late_chunk.py::_ensure_backend` → buộc nạp .safetensors (không dính torch.load guard).
- **Verify:** smoke thật `scratchpad/smoke_late_chunk.py` (hoặc bất kỳ ingest có model) phải
  nạp bge-m3 OK, trả vector (n,1024). Model mới thêm vào hệ PHẢI có .safetensors trên HF.

## ormsgpack DLL bị Windows Application Control chặn (langgraph 1.x không import được)

- **Triệu chứng:** `import langgraph.graph` → `ImportError: DLL load failed while importing ormsgpack: An Application Control policy has blocked this file.` Toàn bộ tầng graph (query/ingest/mindmap) không import được → app không chạy.
- **Nguyên nhân:** langgraph 1.x phụ thuộc cứng `langgraph-checkpoint>=3` → `ormsgpack`. Binary `ormsgpack.cp311-win_amd64.pyd` bị Windows Application Control (Smart App Control/WDAC) chặn trên máy dev này. (pydantic-core Rust load OK → policy chỉ chặn riêng binary ormsgpack.)
- **Cách xử lý (đã chốt):** Pin về stack 0.3.x/0.2.x dùng `msgpack` thuần:
  - `langgraph>=0.2.57,<0.3` (0.2.57+ có `interrupt()` động cho HITL; dùng 0.2.76)
  - `langgraph-checkpoint==2.0.21` — **bản msgpack cuối cùng**. Lưu ý: checkpoint ≤2.0.21 dùng `msgpack`; **≥2.0.22 chuyển sang `ormsgpack`** (đã verify qua PyPI `requires_dist`).
  - `langgraph-checkpoint-sqlite==2.0.10` cần `checkpoint>=2.0.21` → giao điểm duy nhất msgpack-thuần là **đúng 2.0.21**.
  - *(Quan sát:* trên máy này ormsgpack 1.12.1 có lúc lại load được — policy có thể chuyển audit→allow. Nhưng vẫn pin msgpack-thuần để miễn nhiễm nếu bị tái chặn.)
  - `langchain*` về 0.3.x (core>=0.3.66 để thỏa community 0.3.27).
- **Verify sau mọi thay đổi dependency:** `python -c "import app.graphs.query_graph"` phải thành công. `import ormsgpack` vẫn fail là bình thường (msgpack không chạm tới nó).

## Rerank/NLI lazy-load NẰM TRONG timeout → query đầu âm thầm fallback (no-op)

- **Triệu chứng:** Bật `RERANK_ENABLED=1`/`NLI_ENABLED=1`, query ĐẦU TIÊN sau khi
  khởi động process: rerank không đổi thứ tự (như chưa bật), NLI trả
  `context_conflicts=[]` dù có cặp chunk mâu thuẫn rõ ràng. Query #2+ lại đúng.
  Test suite KHÔNG bắt được (graph-test monkeypatch `rerank_texts`/`detect_conflicts`
  → không có model load thật — đúng bài học "conftest mock che lỗi").
- **Nguyên nhân:** `RerankDocuments`/`VerifyContext` bọc lời gọi engine trong
  `ThreadPoolExecutor(...).result(timeout=RERANK_TIMEOUT/NLI_TIMEOUT)` (mặc định 10s).
  Engine load model **lazy** (`_ensure_model`) nên LẦN ĐẦU việc tải model chạy NGAY
  TRONG block timeout. Trên CPU/cache nguội, **chỉ riêng load weights mDeBERTa đã ~12.7s > 10s**
  → `TimeoutError` → nuốt im lặng thành identity/[] ở query đầu. Singleton cache model
  nên query sau (cùng process) mới đúng.
- **Cách xử lý (đã làm):** thêm `warmup()` ở `rerank.py`/`nli.py` — nạp weights **và**
  chạy 1 forward mồi (warm JIT/trace), gọi trong node **TRƯỚC** block timeout. Có timeout
  riêng rộng (120s) để model lỗi không treo vô hạn; `SKIP_MODEL_LOAD`/identity/null/lỗi → no-op.
  Timeout của node giờ chỉ bao inference thực. Regression: `test_*_warmup_loads_model_outside_timeout`
  (mô phỏng load chậm deterministic). `base_env` test set `SKIP_MODEL_LOAD=1` để warmup
  không kéo model thật trong unit test.
- **Verify:** smoke build graph THẬT với cờ bật + timeout MẶC ĐỊNH → rerank đảo thứ tự đúng
  ở query đầu (chunk vô quan bị loại).

## NLI (mDeBERTa) trên CPU ~7s/cặp → `NLI_TIMEOUT_SEC=10` mặc định KHÔNG đủ

- **Triệu chứng:** Sau khi đã fix warmup ở trên, rerank chạy tốt trong 10s nhưng NLI vẫn
  `context_conflicts=[]` ở timeout mặc định. Đo trực tiếp trên CPU máy dev (đã warm):
  `predict 6 cặp ≈ 42.8s` (~7s/cặp). `NLI_MAX_PAIRS=10` (mặc định) → tới 20 forward ≈ ~140s.
- **Nguyên nhân:** Đây là **giới hạn hiệu năng phần cứng**, không phải bug. mDeBERTa-v3-base
  inference rất chậm trên CPU; `detect_conflicts` chấm cả 2 chiều mỗi cặp nên số forward = 2×pairs.
- **Cách xử lý (đã chốt):** đổi default cho CPU chạy được: `NLI_MAX_PAIRS=3` + `NLI_TIMEOUT_SEC=90`.
  Đo THỰC trên CPU máy dev: 3 cặp chunk DÀI (6 forward) ≈ **66s** (câu ngắn ~42s nên ban đầu ước
  lượng thấp) → để 90s có đệm. Có GPU/model nhanh hơn thì hạ cả hai xuống qua env. Passthrough an
  toàn khi quá hạn vẫn giữ nguyên (không vỡ).
- **Lưu ý:** rerank (`bge-reranker-v2-m3`) trên cùng CPU lại kịp trong 10s với pool ~4–10 ứng viên
  → mặc định rerank giữ nguyên; chỉ NLI cần cân nhắc.

## Query-theo-file trả rỗng với tên file có space/dấu/ký tự đặc biệt (stem phân mảnh)

- **Triệu chứng:** chọn file để hỏi → "Không tìm thấy dữ liệu phù hợp", dù file đã index. Đặc biệt
  với tên có KHOẢNG TRẮNG (rất phổ biến), dấu tiếng Việt, hoặc ký tự đặc biệt.
- **Nguyên nhân:** định danh "stem" được suy ra ở ~6 nơi với quy tắc KHÁC NHAU. Mấu chốt: upload
  lưu `source_stem` GIỮ khoảng trắng (`Path(filename.replace('.','_')).stem.lower()` → "my report_pdf"),
  còn chunk `index.json["video"]` = video_path đã SANITIZE (space→'_' → "my_report_pdf") + timestamp.
  Retrieval `hybrid._filter_by_sources` so khớp 2 phía qua `_norm_stem` (NFKD, GIỮ space) → "my report_pdf"
  (selected) ≠ "my_report_pdf" (chunk) → `allowed_idx=[]` → retrieve [] . (NFKD KHÔNG bỏ dấu kết hợp.)
- **Cách xử lý (đã chốt):** MỘT canonicalizer dùng chung `shared/source_id.py::canonical_source_stem`,
  MIRROR đúng cách ingest đặt tên video_path (bỏ '.mp4' container có timestamp → fold '.'→'_' qua
  sanitize → bỏ timestamp → NFC + lower). Áp vào: `hybrid._norm_stem`, `memory/tree._normalize_video_stem`,
  `upload_file`/`ingest_graph` (source_stem), `/list-indexed` (trả `video_stem` canonical + `filename`).
  Ghi thêm `source_stem`/`source_id` canonical vào chunk metadata (ingest_graph) để retrieval khớp CHÍNH
  XÁC (ưu tiên field này, fallback suy từ `video` cho data cũ → không cần re-ingest).
- **Verify:** `python -m pytest tests/test_source_id.py tests/test_retrieval_filter.py tests/test_source_stem_sync.py
  tests/test_upload_query_e2e.py` — test space/dấu/ký-tự-đặc-biệt khớp đúng.
- **Hardening kèm theo:** lưu file vật lý an toàn (`_safe_save_path`: chặn ký tự cấm Windows + path
  traversal); chống trùng tên (`_unique_display_filename` gắn " (n)"); `/delete-source` khớp canonical +
  BỎ glob `{stem}*` nguy hiểm (xóa nhầm), dọn registry + file input; `/upload-multiple` đi cùng luồng
  async với `/upload-file` (source_id + registry + background ingest → FE poll được).

## pydantic 2.11+ làm vỡ StateGraph(QueryState) (langgraph 0.2.x)

- **Triệu chứng:** `build_query_graph` ném `pydantic.errors.PydanticForbiddenQualifier: ... 'NotRequired[Union[str, NoneType]]' contains the 'typing.NotRequired' type qualifier`. (Test cũ KHÔNG bắt được vì `conftest.py` mock `QUERY_GRAPH` → không bao giờ gọi `StateGraph(QueryState)` thật.)
- **Nguyên nhân:** pydantic ≥2.11 kéo `typing_inspection`, raise `ForbiddenQualifier('not_required')` khi `langchain_core.utils.pydantic.create_model_v2` build model từ `QueryState` TypedDict (có nhiều field `NotRequired[Optional[...]]`). langgraph 0.2.x truyền nguyên annotation kèm `NotRequired`.
- **Cách xử lý:** pin `pydantic>=2.7.4,<2.11` (dùng 2.10.6, không có typing_inspection).
- **Verify:** build graph thật (không mock) với cả 3 cờ CRAG/Supervisor/HITL bật phải compile được.

## Global python site-packages trôi khỏi requirements.txt pin (langchain/langgraph/pydantic)

- **Triệu chứng:** `pytest tests/` báo lỗi collection ở các file dùng `ensemble_retriever`
  (`test_crag_graph.py`, `test_hitl_graph.py`, `test_nli_graph.py`, `test_rerank_graph.py`,
  `test_supervisor_graph.py`, và trực tiếp `python -c "import app.graphs.query_graph"`):
  `ModuleNotFoundError: No module named 'langchain_core.pydantic_v1'`.
- **Nguyên nhân:** Global Python (dùng chung cho nhiều project trên máy dev — thấy cả
  `day08-langgraph-agent-lab` trong `pip list`) đã bị một lần `pip install` KHÔNG pin cài đè
  lên site-packages: `langchain==0.2.17` + `langchain-core==1.4.8` (lệch pha nặng — 0.2.x code
  gọi API chỉ có ở core cũ `pydantic_v1` shim, core 1.4.8 đã bỏ) + `langgraph==1.0.1` +
  `pydantic==2.13.4`, đều NGOÀI pin của `requirements.txt`
  (`langchain>=0.3.27,<0.4`, `langgraph>=0.2.57,<0.3`, ngụ ý pydantic<2.11 qua known-issue khác).
  Đã verify bằng `git stash` — lỗi tồn tại TRƯỚC bất kỳ thay đổi nào trong task hiện tại → môi
  trường trôi độc lập với code.
- **Quan sát phụ:** dù `langgraph` đã lên 1.0.1 (khác pin 0.2.x) và `pydantic` lên 2.13.4 (khác
  pin <2.11), `StateGraph(MindmapState)` với nhiều field `NotRequired[...]` VẪN build và chạy
  được (xem `tests/test_mindmap_graph.py`) — có thể lỗi `PydanticForbiddenQualifier` cũ (xem
  known-issue "pydantic 2.11+ làm vỡ StateGraph") đã được vá ở nhánh mới hơn của
  langchain_core/langgraph. KHÔNG coi đây là "đã an toàn để nâng pin" — chỉ là quan sát, chưa
  test đủ rộng (rerank/NLI/ensemble vẫn vỡ vì lý do khác — thiếu `pydantic_v1` shim ở core mới).
- **Cách xử lý:** CHƯA sửa (ngoài phạm vi task mindmap) — sửa bằng cách nào cũng đụng vào global
  site-packages dùng chung, rủi ro phá project khác trên máy. Test suite chạy OK khi loại 5 file
  trên: `pytest tests/ --ignore=tests/test_crag_graph.py --ignore=tests/test_hitl_graph.py
  --ignore=tests/test_nli_graph.py --ignore=tests/test_rerank_graph.py
  --ignore=tests/test_supervisor_graph.py`.
- **Prevention:** Trước khi bắt đầu 1 session dài, `pip show langchain langchain-core langgraph
  pydantic` đối chiếu `requirements.txt`; nếu lệch, cân nhắc venv riêng cho repo này thay vì
  global python (đánh đổi với lesson "dùng global python" cũ — lesson đó giả định global site-
  packages KHỚP pin; giờ không còn đúng). Nếu phải sửa global site-packages: `pip install -r
  BE/requirements.txt` rồi chạy lại toàn bộ suite của MỌI project dùng chung global python đó,
  không chỉ repo này.

## chunks.sqlite bị mất hoặc hỏng dữ liệu

- **Triệu chứng:** Không thể thực hiện tìm kiếm lexical (BM25 trả kết quả kém) hoặc tìm kiếm/tóm tắt thất bại khi đọc text của chunk, mặc dù các vector search qua FAISS vẫn trả về các ID tương ứng.
- **Nguyên nhân:** File cơ sở dữ liệu runtime `chunks.sqlite` (lưu text của các chunk) bị
  xoá nhầm, lỗi quyền ghi, hoặc hỏng. `index.json` chỉ còn pointer + metadata, không lưu
  text inline mặc định nữa.
- **Cách xử lý: INGEST LẠI TÀI LIỆU GỐC. Không có công cụ khôi phục nào.**

  > **Sửa 2026-09-01.** Mục này trước đây chỉ dẫn chạy
  > `python -m app.scripts.rebuild_sqlite_from_videos` để "giải mã lại các frame video QR".
  > **Lệnh đó không tồn tại** (`app/scripts/rebuild_sqlite_from_videos.py` chưa bao giờ
  > được viết), và lớp lưu trữ QR/video mà nó dựa vào là của một dự án khác, đã gỡ khỏi
  > kho này. Ai gặp sự cố mất dữ liệu rồi làm theo hướng dẫn cũ sẽ mất thêm thời gian đi
  > tìm một công cụ không có, trong lúc dữ liệu vẫn đang mất.

- **Phòng ngừa:** `chunks.sqlite` là nguồn văn bản DUY NHẤT (`chunk_text_store.get_text`
  chỉ có hai tầng: sqlite → inline `index.json` của index cũ). Nó phải nằm trong phạm vi
  sao lưu, ngang hàng với `index.faiss`.

## (ĐÃ SỬA 2026-07-04) Xoá nguồn khi index lớn → re-embed toàn bộ bằng bge-m3, block toàn bộ API vài phút

> **Resolved 2026-07-04:** Delete flow giờ ưu tiên remove-by-id trên index hiện có:
> `remove_chunks_from_lc_index` map `chunk_id -> docstore_id` rồi gọi `FAISS.delete(ids=...)`,
> `remove_chunks_from_raw_index` gọi `IndexIDMap.remove_ids(...)`. `rebuild_chunk_index(...)`
> chỉ còn là fallback khi delete-by-id lỗi, để ưu tiên toàn vẹn index/meta hơn hiệu năng.
> Giữ mục này làm lịch sử; phần dưới mô tả trạng thái TRƯỚC khi sửa.

- **Triệu chứng:** Bấm xoá nguồn khi index còn nhiều chunk → mọi endpoint (kể cả `/health`, `/list-indexed`) timeout vài phút; log in `[vector_store] rebuilt LC FAISS vectors=N (model=BAAI/bge-m3)` sau mỗi lần xoá. Quan sát thật ngày 2026-07-04 trên Docker: xoá lần lượt các nguồn khi index còn `245 → 240 → 237` vectors, mỗi lần đều block; xoá khi chỉ còn `2` chunks thì mất `0.35s`.
- **Nguyên nhân:** Flow xoá (`BE/app/domains/vectorstore/store.py::delete_chunks_by_source` / `delete_source_from_index`) gọi `rebuild_chunk_index(meta)`; nhánh LangChain gọi tiếp `rebuild_lc_index_from_meta` (`store.py:385`) = `FAISS.from_documents` trên TOÀN BỘ docs còn lại → re-embed tất cả bằng `BAAI/bge-m3` trên CPU. Cộng thêm gunicorn mặc định chỉ có `1` sync worker (`BE/Dockerfile:65`, `WEB_CONCURRENCY` mặc định `1`) nên 1 request nặng chặn cả app. Đây là nợ thiết kế cũ: trước còn rẻ với MiniLM 384, nay đắt vì late-chunking `bge-m3`.
- **Cách xử lý tạm:** Đặt `WEB_CONCURRENCY=2+` trong compose để app còn thở khi rebuild; xoá nguồn lúc rảnh.
- **Prevention:** Fix thật là bỏ re-embed khi xoá, chuyển sang delete-by-id trên index hiện có và chỉ rebuild ở nhánh fallback an toàn; xem plan `docs/superpowers/plans/2026-07-04-delete-source-no-reembed.md`.

## (ĐÃ SỬA 2026-07-04) `/generate-mindmap` cache-hit không có `job_id` → FE ném lỗi "Server không trả job_id"

> **Resolved 2026-07-04 (Task 16, commit aec6017):** FE `SidebarRight.jsx::runMindmapGeneration`
> giờ nhánh theo `startData.status === "done" && startData.result` TRƯỚC khi kiểm `job_id`
> (SidebarRight.jsx ~dòng 222-226) — cache-hit dùng thẳng `result`, bỏ polling. Phía BE trả
> `{"status":"done","result",...}` không có job_id là THIẾT KẾ của cache thật, không phải bug.
> Giữ mục này làm lịch sử; phần dưới mô tả trạng thái TRƯỚC khi sửa.

- **Triệu chứng:** Bấm "Tạo sơ đồ" (KHÔNG force) cho nguồn đã có mindmap cache theo `content_hash`
  → thay vì hiện lại map cũ ngay, FE alert lỗi "Không tạo được sơ đồ: Server không trả job_id."
- **Nguyên nhân:** `POST /generate-mindmap` khi cache hit (`force=False` + `mindmap_store.get_by_hash`
  trúng) trả THẲNG `{"status":"done","result":cached,"cached":true}` (200, KHÔNG có `job_id`) —
  xem `BE/app/main.py` quanh dòng 1742-1745. FE (`SidebarRight.jsx::runMindmapGeneration`, trước đây
  `handleGenerateMindMap`) luôn giả định response có `job_id` rồi mới poll: `if (!startData.job_id)
  throw new Error("Server không trả job_id.")` — không có nhánh xử lý response cache-hit.
- **Phát hiện:** đọc code khi làm Task 14 (tách MindMapModal.jsx), KHÔNG phải qua test/smoke thật —
  chưa xác nhận tần suất trúng cache trên dữ liệu thật (phụ thuộc `content_hash` có trùng không).
- **Cách xử lý:** CHƯA sửa — ngoài phạm vi Task 14 (tách file + render v2 relations). Hướng sửa gợi ý:
  FE nhánh theo `startData.status === "done"` (dùng `startData.result` thẳng, bỏ qua polling) TRƯỚC khi
  kiểm `job_id`, y hệt cách `onDone` xử lý kết quả job thường.

## (ĐÃ SỬA 2026-07-04) FE mindmap poll có hard-timeout 180s+10s → job thật chạy vài phút bị FE bỏ cuộc giữa chừng

- **Triệu chứng:** Tạo sơ đồ cho tài liệu lớn/nhiều nhánh (enrich+relations thật ~100s–vài phút, xem
  lessons-learned "skeleton-first") → FE tự báo lỗi "Quá thời gian chờ tạo Sơ đồ (frontend timeout)."
  dù job BE vẫn đang chạy và sẽ xong bình thường. User phải F5 rồi mở lại từ danh sách mới thấy map.
- **Nguyên nhân:** `SidebarRight.jsx::startPolling` (cũ) tự đặt `maxElapsedMs = jobTimeoutMs (180s) +
  maxExtraMs (10s)` và chủ động bắn `onError` khi vượt — một giá trị đoán, không theo thời gian chạy
  thật của pipeline (đo thật: enrich 3 nhánh ≈86s, nhưng tài liệu lớn/nhiều nhánh hơn dễ vượt 190s).
  Ngoài ra khi đang chờ, FE mở overlay fullscreen sớm với skeleton `partial` preview — trải nghiệm rối
  (overlay bật tắt nhiều lần) và không có cách nào phục hồi theo dõi job nếu user lỡ F5 (không có gì
  lưu `job_id` để resume).
- **Cách xử lý (đã làm, Task 1-4 nhánh mindmap-ux-v3):** thay `startPolling`/`stopPolling` (poller cũ,
  hard-timeout) bằng `utils/mindmapJob.js::createMindmapPoller` — KHÔNG hard-timeout (chỉ có stall-flag
  hiển thị UI sau `STALL_MS=5 phút` không đổi tiến độ, không tự huỷ). Bỏ overlay fullscreen sớm với
  skeleton preview; thay bằng progress chip nhỏ trong sidebar (`mindmapJobUi` state: running/label/
  progress/stalled). Thêm resume-after-reload: `utils/activeMindmapJob.js` lưu `{jobId, sources,
  startedAt}` vào localStorage khi job bắt đầu, `SidebarRight` mount-effect đọc lại và tự start poller
  mới (cờ `resumed=true` → done chỉ toast, không tự mở overlay, tránh giật user vào fullscreen cho job
  họ có thể không nhớ đã bấm). `clearActiveMindmapJob()` gọi ở mọi nhánh terminal (done/error/cancelled).
- **Prevention:** KHÔNG đặt hard-timeout FE cho job chạy nền dựa trên số đo TRUNG BÌNH — nếu cần phát
  hiện "kẹt", dùng stall-detection (không đổi tiến độ trong N phút, chỉ cảnh báo UI, không tự huỷ) thay
  vì tự ý coi là lỗi. Mọi job chạy nền dài (mindmap và tương lai các job tương tự) nên lưu định danh job
  vào localStorage ngay khi có `job_id` để F5 giữa chừng vẫn resume được, không bắt user "tưởng lỗi".
  `createMindmapPoller` là instance-per-run KHÔNG tự guard double-start — caller (`SidebarRight`) phải
  `pollerRef.current?.stop()` trước khi gán poller mới vào ref, nếu không sẽ rò rỉ vòng lặp polling cũ
  khi user bấm tạo/tạo lại liên tiếp.
- **Verify:** `cd FE && npm run build && npx vitest run` xanh (23 test, unit `mindmapJob.test.js`/
  `activeMindmapJob.test.js` cover poller + localStorage helper thuần, không cần BE thật). Manual smoke
  cần BE chạy thật (F5 giữa chừng lúc đang sinh → chip tự hiện lại) — dời qua đợt smoke thủ công riêng,
  chưa chạy trong phiên sửa này.

## Tạo lại xong ghi đè chỉnh sửa chưa lưu trong viewer

- **Triệu chứng:** Đang mở sơ đồ, sửa tay (đổi tên node, kéo, vẽ arrow — chưa bấm Lưu) rồi bấm "Tạo
  lại" (force=true, banner degraded) cho CÙNG map đang mở → khi job nền xong, bản chỉnh sửa tay biến
  mất, viewer hiện bản mới do LLM sinh lại thay vì hỏi trước.
- **Nguyên nhân:** `SidebarRight.jsx::handleMindmapDone` (được gọi khi poller báo `done`, kể cả với
  `isRegenerate: true`) build lại `record` từ kết quả job rồi gọi `setShowModalMap(record)` — thay
  thẳng object `data` mà `MindElixirView.jsx` đang render. `MindElixirView` re-init mind-elixir mỗi
  khi `data.id` đổi (`useEffect(..., [data?.id])`) — vì record mới có `id` mới (mindmap record UUID
  khác, xem mục 5 pipeline: force luôn tạo bản ghi mới) nên effect này chạy lại, gọi
  `recordToMindElixir(data)` mới và ghi đè toàn bộ instance, kể cả state `dirty`/nội dung chưa lưu
  của phiên sửa trước đó. `dirty` chỉ sống trong state của `MindElixirView`, không được đẩy lên
  `SidebarRight` nên `handleMindmapDone` không có cách nào biết viewer đang có thay đổi chưa lưu để
  chặn lại.
- **Cách xử lý (đã làm, mitigation không phải fix thật):** `MindElixirView.jsx` banner "Đang tạo lại
  sơ đồ…" hiện thêm dòng cảnh báo khi `dirty === true`: "— thay đổi chưa lưu sẽ bị thay thế khi bản
  mới sẵn sàng." (xem comment tại banner generating, ngay trước JSX `{dirty ? "..." : ""}`). Không
  chặn hành vi, chỉ báo trước để user tự bấm Lưu trước khi tạo lại nếu muốn giữ bản sửa.
- **Fix thật (chưa làm):** thread trạng thái `dirty` từ `MindElixirView` lên `SidebarRight` (ví dụ
  qua callback `onDirtyChange` giống `onSaved`/`onCancel` hiện có), rồi trong
  `SidebarRight.jsx::handleMindmapDone` (nhánh `isRegenerate`) kiểm cờ đó TRƯỚC khi
  `setShowModalMap(record)` — nếu đang dirty, hỏi xác nhận (hoặc giữ nguyên bản đang mở + chỉ toast
  "Có bản mới, xem?") thay vì tự động swap.
- **Tham chiếu code:** `FE/src/components/mindmap/MindElixirView.jsx` (banner generating, dòng có
  comment "Honest mitigation"), `FE/src/components/Layout/SidebarRight.jsx::handleMindmapDone`.


## (ĐÃ SỬA 2026-08-24) 17 test evaluation-review fail vì đường dẫn dataset tương đối sai gốc

- **Triệu chứng:** `cd BE && pytest tests/test_evaluation_review.py tests/test_evaluation_review_app.py`
  → 17 failed, đều chết ở `shutil.copytree(SOURCE_DATASET, root)` với `FileNotFoundError`. Nằm im
  trong nhóm "29 test BE fail sẵn" nên không ai truy.
- **Nguyên nhân:** hai file khai báo `Path("reports/evaluation/datasets/corpus_v1")` — đường dẫn
  TƯƠNG ĐỐI theo CWD. Nhưng `evaluation.review_app` chỉ import được khi CWD = `BE/`, còn `reports/`
  lại nằm ở gốc repo (`BE/../reports`). Hai ràng buộc mâu thuẫn: CWD nào cũng hỏng một nửa. Không có
  CWD nào từng chạy được cả hai.
- **Cách xử lý:** thêm guard module-level ngay sau chỗ khai báo hằng — `if not SOURCE.exists():
  pytest.skip(..., allow_module_level=True)`. Cùng lúc `reports/` đã gỡ khỏi git (báo cáo NCKH là dự
  án riêng, xem `.gitignore`), nên bản clone sạch cũng không có dataset và guard này là đường sống
  duy nhất. 17 failed → 17 skipped.
- **Prevention:** đường dẫn dữ liệu trong test KHÔNG dùng chuỗi tương đối trần. Neo theo file test:
  `Path(__file__).resolve().parents[2] / "reports" / ...` — không phụ thuộc CWD. Nếu dữ liệu nằm
  ngoài git (dataset nặng, tài sản dự án khác), test phải skip có thông báo chứ đừng fail: fail giả
  làm loãng danh sách fail thật, đúng như trường hợp này (ẩn 4 tháng trong 29 fail).
- **Verify:** `cd BE && .venv/Scripts/python.exe -m pytest tests/test_evaluation_review.py
  tests/test_evaluation_review_app.py -q` → `2 skipped`.

## (ĐÃ SỬA 2026-08-24) Upload .html luôn hỏng — gọi thư viện không có trong requirements

- **Triệu chứng:** tải file `.html` lên → tài liệu chuyển sang `failed`, log ingest ghi
  `Cannot read file content`. Không có dòng lỗi nào nói vì sao.
- **Nguyên nhân:** `document_loader.load_document` (bản cũ) gọi `UnstructuredHTMLLoader`, mà gói
  `unstructured` **chưa bao giờ có trong `BE/requirements.txt`**. `ModuleNotFoundError` rơi vào
  `except Exception: pass` ở cuối hàm, tụt xuống `ingest_utils.extract_text` — hàm này chỉ biết
  pdf/docx/doc/txt/ảnh nên trả `''`. Rỗng → `extract_text_node` ném `ValueError`. Chua ở chỗ
  `markdown_convert.py` đã dùng `markdownify` (đã cài) cho đúng việc đó, chỉ là hai file không dùng
  chung đường.
- **Cách xử lý:** `_load_html()` dùng `markdownify`, bỏ hẳn `UnstructuredHTMLLoader`.
- **Prevention:** `except Exception: pass` bao quanh một chuỗi loader là chỗ trốn hoàn hảo cho lỗi
  thiếu dependency. Mọi thư viện được gọi trong nhánh loader phải có test đọc file thật của định
  dạng đó (`test_upload_formats.py`), nếu không "hỗ trợ định dạng X" chỉ là một dòng `if` chứ không
  phải khả năng thật.
- **Verify:** `cd BE && .venv/Scripts/python.exe -m pytest tests/test_upload_formats.py -q` → 11 passed.

## (ĐÃ SỬA 2026-08-24) `/upload-file` nhận mọi loại file và không giới hạn dung lượng

- **Triệu chứng:** tải `.exe`/`.zip`/`.mp4` lên vẫn được nhận. File được lưu đĩa, đẩy lên Supabase
  Storage, tạo dòng trong `documents`, rồi vài phút sau ingest mới chết. Người dùng không thấy lỗi
  lúc bấm — chỉ thấy một tài liệu hỏng trong danh sách. Ngoài ra không có `MAX_CONTENT_LENGTH` ở
  bất kỳ đâu nên Flask nhận file lớn tuỳ ý.
- **Nguyên nhân:** ba route upload (`/upload-file`, `/upload-multiple`, `/api/documents/upload`) chỉ
  kiểm `file` có tồn tại và tên khác rỗng. Việc lọc định dạng bị phó mặc cho thuộc tính `accept` của
  FE — thứ chỉ là gợi ý hộp thoại chọn file, gọi thẳng API là qua mặt được.
- **Cách xử lý:** `app/domains/ingest/formats.py` giữ `SUPPORTED_EXTENSIONS` dùng chung.
  `_ingest_uploaded_file` kiểm đuôi **trước khi ghi bất cứ thứ gì** và ném `UnsupportedFileType`;
  ba route trả 415 kèm `supported_extensions`. Thêm `MAX_CONTENT_LENGTH` đọc từ `MAX_UPLOAD_MB`
  (mặc định 100) và handler 413 trả JSON.
- **Prevention:** thuộc tính `accept` của FE KHÔNG phải kiểm tra. Mọi ràng buộc đầu vào phải nằm ở
  backend; FE chỉ là tiện ích chọn file. Đặt cổng chặn trong hàm dùng chung
  (`_ingest_uploaded_file`) chứ không phải ở từng route — ba route cùng đi qua đó nên một guard
  che hết, thêm route thứ tư cũng tự có.
- **Verify:** `test_upload_tu_choi_duoi_la_va_khong_ghi_dia` khẳng định 415 VÀ thư mục lưu vẫn rỗng.

## (ĐÃ SỬA 2026-08-24) Trạng thái bố cục tự xoá chính nó — đọc localStorage trong useEffect + StrictMode

- **Triệu chứng:** thu gọn cột bên, `localStorage` ghi đúng `{"collapsed":{"left":true}}`, tải lại
  trang thì cột mở lại và giá trị đã lưu bị thay bằng mặc định. Đo bằng playwright: đặt sẵn
  `{left:true,right:true}` rồi vào `/app` → `.panel-spine` đếm được **0**, và giá trị trong
  localStorage đổi thành `{left:false,right:false}`.
- **Nguyên nhân:** hook nạp trạng thái trong `useEffect` (đọc) và ghi trong một `useEffect` khác.
  React chạy effect theo thứ tự khai báo trong CÙNG một commit: effect-đọc gọi `setState` (mới xếp
  hàng, chưa có hiệu lực) rồi bật cờ `hydrated`, ngay sau đó effect-ghi thấy cờ đã bật nên ghi
  **giá trị mặc định của lần render đầu** đè lên. Với `StrictMode` (dev gọi effect hai lượt), lượt
  đọc thứ hai đọc đúng cái mặc định vừa bị ghi đè — dữ liệu mất hẳn, không phải chỉ nhấp nháy.
- **Cách xử lý:** đọc `localStorage` NGAY trong initializer của `useState` (qua một `useRef` giữ
  kết quả để không đọc lại mỗi lần render), bỏ hẳn effect-đọc, và bỏ qua lượt ghi đầu tiên bằng
  `firstWrite` ref. Không còn lần render nào tồn tại trước khi trạng thái được nạp, nên không còn
  gì để ghi đè.
- **Prevention:** trong SPA thuần (không render phía máy chủ) thì đọc storage trong initializer của
  `useState` là cách ĐÚNG, không phải cách tắt. Chỉ dùng effect khi thật sự có SSR và phải khớp
  HTML lần đầu. Nếu buộc phải nạp bằng effect thì effect-ghi phải bỏ qua mọi lượt chạy lúc gắn, và
  phải thử với StrictMode bật — bug này vô hình nếu chỉ nhìn một lượt mount.
- **Verify:** kịch bản playwright đặt sẵn trạng thái, vào `/app`, đếm `.panel-spine` = 2 và
  localStorage giữ nguyên; thêm vòng thu gọn → tải lại → vẫn 1 gáy sách.

## (KHÔNG PHẢI LỖI) `status: interrupted` của /query-status là HITL đang chờ duyệt, không phải job chết

- **Nhầm lẫn:** thấy `/query-status/<id>` trả `{"status": "interrupted"}` sau vài giây rồi kết luận
  pipeline truy vấn hỏng. Sai.
- **Sự thật:** `main.py:1421 _mark_query_interrupted()` — "HITL: đánh dấu job chờ người duyệt (SSE
  coi 'interrupted' là terminal)". Với `HITL_ENABLED=1`, graph dừng ở cổng duyệt và job mang đúng
  trạng thái đó, kèm `result.payload.review = {answer, job_id, type: "review"}`. Câu trả lời đã có
  sẵn trong payload, chỉ chờ người bấm duyệt qua `/query-resume/<job_id>`.
- **Cách phân biệt:** job chết thật thì `result` rỗng hoặc `error` khác None. Job chờ duyệt thì
  `result.payload.review` tồn tại. Đừng coi `interrupted` là mã lỗi — nó nằm trong `TERMINAL_STATUSES`
  của `jobs_store` nhưng CỐ Ý không bị xoá `token_buffer` vì còn resume được.
- **Lưu ý khi viết script kiểm thử:** vòng lặp poll mà dừng ở `interrupted` rồi báo "thất bại" sẽ
  báo động giả mỗi lần HITL bật. Phải đọc `result.payload.review` trước khi kết luận.
- **Trạng thái hiện tại:** `HITL_ENABLED=0` trong `BE/.env` và trong `render.yaml` (mặc định của
  `shared/config.py` là `1`, nên phải đặt tường minh). Query đi thẳng `running` → `done`.

## (ĐÃ SỬA 2026-08-24) Không có chữ chảy dần trong chat — EventSource không gửi được Bearer

- **Triệu chứng:** hỏi xong ngồi im vài phút rồi câu trả lời hiện MỘT CỤC. Console báo
  `GET /query-stream/<job_id> 401 UNAUTHORIZED`.
- **Nguyên nhân:** `ChatArea.jsx` dùng `new EventSource(...)`. Đặc tả EventSource KHÔNG cho đặt
  header, nên không có cách nào đính `Authorization: Bearer`. Backend `/query-stream` gọi
  `_require_app_user()` ngay dòng đầu → 401 → `onerror` → cờ `sseConnectionLost` → tụt về
  `pollQueryStatus`. Polling chỉ lấy kết quả cuối nên mất sạch token chảy dần. Đường ống backend
  luôn đúng: `query_graph.py:595` gọi `_append_token` từng mẩu, `/query-stream` đọc `token_buffer`
  mỗi `SSE_POLL_INTERVAL_SEC=0.4` rồi đẩy `{"type":"token"}`.
- **Cách xử lý:** `utils/sseStream.js` — `fetch()` + `ReadableStream`, tự tách khung SSE
  (`parseSseChunk`, hàm thuần, 9 ca test). `fetch` gửi được header và huỷ được bằng
  `AbortController`. Endpoint backend KHÔNG đổi một dòng. Đường polling giữ nguyên làm lưới an toàn.
- **Hai cách đã cân nhắc và bỏ:** nhét token vào query string (`?token=`) làm rò bearer vào log máy
  chủ và referrer; cấp vé dùng-một-lần thì đúng nhưng phải thêm route + bảng + hạn dùng.
- **Cửa gác thứ hai cần biết:** `query_graph.py:89` ép `QUERY_STREAM_TOKENS = False` khi
  `HITL_ENABLED` — "tắt stream token để không lộ bản nháp chưa duyệt". Bật HITL thì dù sửa vận
  chuyển vẫn KHÔNG có token. Hai chỗ chặn độc lập nhau.
- **Verify:** gọi thẳng SSE có Bearer → HTTP 200 `text/event-stream`, nhận 14 sự kiện token / 525
  ký tự; không Bearer → 401. `npx vitest run` 27 file, 212 passed.

## (KHÔNG PHẢI LỖI) Truy vấn mặc định KHÔNG đi đường RAG — `use_memory_tree` mặc định True

- **Nhầm lẫn:** thấy chuỗi node `RetrieveMemory -> Finalize` (13–20s, không có `GenerateAnswer`,
  `sources: 0`) rồi tưởng pipeline bị cắt hoặc streaming hỏng.
- **Sự thật:** `main.py` route `/query` đọc `use_memory_tree = data.get('use_memory_tree', True)`.
  Mặc định BẬT, nên câu hỏi đi đường cây-nhớ và trả lời từ tóm tắt cây, payload có
  `query_type` + `memory_nodes`, KHÔNG có `sources`. Đường RAG đầy đủ
  (`RerankDocuments -> VerifyContext -> GenerateAnswer -> Finalize`) chỉ chạy khi gửi
  `use_memory_tree: false`. `_append_token` nằm trong `GenerateAnswer`, nên đường cây-nhớ
  KHÔNG BAO GIỜ stream token — đúng thiết kế, không phải lỗi.
- **Ba đường đo được cho cùng một câu hỏi:**
  | Đường | Chuỗi node | Thời gian | Token |
  |---|---|---|---|
  | Cache trúng (Redis) | `CheckSources -> RetrieveMemory -> Finalize` | 40s | 0 |
  | Cây nhớ (mặc định) | `RetrieveMemory -> Finalize` | 13–20s | 0 |
  | RAG đầy đủ | `RerankDocuments -> VerifyContext -> GenerateAnswer -> Finalize` | 225s | 14 |
- **Prevention:** khi đo hay so sánh chất lượng truy hồi, PHẢI ghi rõ đường nào — ba đường cho ba
  câu trả lời khác nhau với cùng một câu hỏi. Kịch bản benchmark quên `use_memory_tree: false` sẽ
  đo nhầm cây nhớ mà tưởng đang đo RAG.

## (ĐÃ SỬA 2026-08-24) `DATA_DIR` trỏ sang DỰ ÁN KHÁC — toàn bộ trạng thái chạy nằm ngoài repo

- **Triệu chứng:** đi tìm timeline node của một truy vấn vừa chạy, `BE/logs.sqlite` đứng im từ
  2026-08-11. Tưởng instrumentation không tồn tại, suýt viết lại từ đầu.
- **Nguyên nhân:** `BE/.env` đặt `DATA_DIR=e:/memvid_NCKH/MemVid_New/BE` — thư mục của một dự án
  KHÁC. `logger.log_db_path()`, index FAISS, cây nhớ, `checkpoints.sqlite`, `conversations.sqlite`,
  `jobs.sqlite`, `sessions.sqlite` đều neo theo `DATA_DIR`, nên mọi thứ sinh ra lúc chạy rơi vào
  `MemVid_New/BE`. Kiểm chứng bằng dấu thời gian: các file bên đó mang giờ 17:21 hôm nay trong khi
  bản trong repo dừng ở tháng 7.
- **Vì sao ẩn được lâu:** trỏ sai KHÔNG gây lỗi nào. App chạy bình thường, upload được, hỏi được,
  trả lời đúng — chỉ là đọc và ghi ở một cây thư mục khác. Không có exception, không có log đỏ.
  Chỉ lộ ra khi đi tìm một file cụ thể và thấy nó cũ.
- **Cách xử lý:** dừng BE, sao lưu bản trong repo sang `BE/_backup-<timestamp>/`, chép
  `index/ memory/ input_docs/` và các `*.sqlite` (KÈM `-wal` và `-shm`, nếu không mất phần ghi chưa
  checkpoint) từ thư mục cũ về, rồi đặt
  `DATA_DIR=e:/memvid_NCKH/MemVid_BaoCaoTotNghiep/BE`.
- **Phòng ngừa (đã thêm):** `main.py` in `DATA_DIR` mỗi lần khởi động và kêu to khi nó nằm ngoài
  `BE_ROOT`. Một dòng in rẻ hơn nhiều so với vài tháng đo nhầm chỗ.
- **Verify:** `BE/logs.sqlite` 185 bản ghi, mới nhất trùng giờ truy vấn vừa chạy; log bên
  `MemVid_New` dừng hẳn ở thời điểm chuyển. Truy vấn RAG sau khi chuyển vẫn chạy trọn (index còn
  nguyên, 19 sự kiện token).
- **Còn lại:** `BE/_backup-<timestamp>/` chứa bản CŨ tháng 7 (đã bị thay). Thư mục
  `e:/memvid_NCKH/MemVid_New/BE` vẫn nguyên vẹn làm bản gốc. Xoá được khi đã yên tâm.

## (ĐÃ SỬA 2026-08-24) MỌI timeout trong query_graph đều vô hiệu — `with ThreadPoolExecutor` chặn lúc thoát

- **Triệu chứng:** `NLI_TIMEOUT_SEC=90` nhưng node `VerifyContext` chạy 197 giây. Kiểm log node
  thấy đây là số thật, lặp lại: 5 lần chạy, trung vị 197 691 ms, max 226 979 ms.
- **Nguyên nhân:** khuôn `with ThreadPoolExecutor(max_workers=1) as ex: ex.submit(fn).result(timeout=T)`.
  `result()` ném `TimeoutError` đúng hạn, NHƯNG `__exit__` của executor gọi `shutdown(wait=True)`
  nên nó chặn tới khi worker chạy xong, rồi ngoại lệ mới tới được `except`. Đo tách bạch: việc 8
  giây với `timeout=2` thì khối `with` thoát ở giây **8.0**, không phải 2.0; bỏ `with` và
  `shutdown(wait=False)` thì thoát đúng giây **2.0**.
- **Phạm vi:** 5 chỗ trong `query_graph.py`, tức TOÀN BỘ hạn giờ của pipeline truy vấn —
  `MEMORY_TREE_TIMEOUT`, `RERANK_TIMEOUT`, `NLI_TIMEOUT`, `AI_TIMEOUT` (hạn gọi LLM), và một chỗ
  chạy hai việc song song.
- **Cách xử lý:** thêm `run_with_timeout(fn, timeout, propagate_ctx=)` — tạo executor, submit,
  `result(timeout=)`, rồi `shutdown(wait=False)` trong `finally`. Thay 4 chỗ một-việc. Chỗ thứ 5
  (hai việc song song) để lại kèm comment `ponytail:` nêu rõ trần và đường nâng cấp — thiệt hại nhỏ
  vì truy hồi đo được 727ms so với hạn 60s.
- **Prevention:** `shutdown(wait=False)` KHÔNG giết được thread (Python không cho) — công việc bỏ
  lại vẫn chạy tới hết rồi thread mới tự thu. Đó đúng là ý nghĩa của timeout ở đây: thôi chờ, đi
  tiếp bằng đường dự phòng. Đừng bao giờ đặt `.result(timeout=)` bên trong `with ThreadPoolExecutor`
  và mong hạn giờ có tác dụng.
- **Verify:** `BE/tests/test_query_timeout.py` — ca `test_bo_cho_dung_han_chu_khong_doi_viec_xong`
  khẳng định việc 6 giây với hạn 0.5s phải trả quyền dưới 3 giây (bản cũ trả ở ~6s). 5 passed;
  `test_crag_graph` + `test_hitl_graph` + ca mới: 22 passed.

## (ĐÃ ĐÓNG 2026-09-01 — xem mục đầu file, đã đổi sang MiniLMv2-L6) NLI mDeBERTa chậm gấp ~250 lần dự toán FLOP và chưa từng bắt được mâu thuẫn nào

- **Số đo (máy để yên, lặp 3 lần đều nhau):** một lượt forward `mDeBERTa-v3-base-mnli-xnli`,
  batch 2 × 512 token → **94 giây**. Theo độ dài: 128 token 28.2s, 256 token 47.7s.
  `detect_conflicts` với `max_pairs=1` (đúng 2 chiều) → **91.3s**. Nạp model một lần → 17.9s.
- **Không phải do torch:** matmul thuần trên cùng máy đạt **400 GFLOPS**, MKL 2024.2 + oneDNN đủ,
  8 luồng. Dự toán FLOP cho một forward là ~0.1s. Lệch ~250 lần.
- **Nút thắt là công việc ĐƠN LUỒNG, không phải tính toán** — hai phép đo cùng chỉ một hướng:
  1. Scale theo luồng gần như PHẲNG (512 token, batch 2): 1 luồng 96.5s · 4 luồng 94.8s ·
     8 luồng 86.7s · 16 luồng 88.7s. Gấp 16 lần luồng chỉ nhanh hơn 10%. Việc nghẽn ở matmul
     thì phải scale 6–8 lần (matmul thuần trên chính máy này scale đúng như vậy).
  2. Thời gian TUYẾN TÍNH theo độ dài: 128 token 28.2s · 256 token 47.7s · 512 token 92.8s
     (gấp đôi token = gấp 1.9 lần thời gian). Không phải bậc hai, nên KHÔNG phải ma trận
     attention O(n²).
  Kết luận: thời gian nằm ở các phép gather/index tuần tự của attention tách rời DeBERTa-v3
  trong `transformers`. Hệ quả thực dụng: **thêm luồng hay gom lô đều không cứu được**.
- **Hiệu quả thực tế:** `VerifyContext` chạy 5 lần trong các truy vấn thật, **0 lần** phát hiện mâu
  thuẫn, tiêu tổng 1008 giây.
- **Cảnh báo về dữ liệu lịch sử:** `logs.sqlite` có 46 bản ghi `VerifyContext` cũ với trung vị 1ms
  và 16 lần "bắt được mâu thuẫn" — TOÀN BỘ có `job_id='j1'`, tức là của unit test với engine giả
  (có cả ca `{"error": "nli down"}`). ĐỪNG dùng chúng làm số liệu vận hành.
- **Hệ quả sau khi sửa timeout:** hạn 90s nay cắn thật, nên NLI sẽ hết giờ ở gần như mọi truy vấn
  và trả `[]` — tức là vẫn mất 90 giây mà không đóng góp gì. Trạng thái đó tệ hơn tắt hẳn.
- **Lựa chọn, chưa quyết:** (a) `NLI_ENABLED=0` cho chạy thường, giữ cờ cho ablation E4_nli của
  luận văn; (b) đổi sang model NLI nhỏ hơn nhiều (họ MiniLM đa ngữ) rồi đo lại; (c) giữ nguyên và
  chấp nhận NLI luôn hết giờ.

## (ĐÃ SỬA 2026-08-24) Ablation E0–E7 rò `.env` — E4_nli âm thầm biến thành E3_rerank

- **Triệu chứng (chưa xảy ra, bắt được lúc rà):** chạy `E4_nli` trên máy có `NLI_ENABLED=0` trong
  `BE/.env` sẽ ra kết quả TRÙNG KHÍT `E3_rerank`, và hiệu số "đóng góp của NLI" bằng 0 — vì lý do
  sai. Không có lỗi nào nổ ra.
- **Nguyên nhân:** `evaluation/adapters.py:178` gác đúng bằng `cfg["nli"]["enabled"]` từ YAML, cổng
  mở nên `nli_filter` vẫn chạy. Nhưng bên trong nó gọi `nli.get_nli()`, và hàm đó (nli.py:120)
  đọc `NLI_ENABLED` từ MÔI TRƯỜNG rồi trả `NullNli` khi cờ tắt. `NullNli` chấm mọi cặp là neutral
  → không bao giờ có xung đột → không chunk nào bị loại. Cùng cái bẫy với `rerank.get_reranker()`
  (rerank.py:193 → `_IDENTITY` khi `RERANK_ENABLED=0`).
- **Vì sao nguy hiểm:** đây là số liệu đi thẳng vào chương 4 luận văn. Một biến môi trường trên máy
  chạy thí nghiệm có thể vô hiệu hoá một thành phần mà bảng kết quả vẫn trông hoàn toàn hợp lệ.
- **Cách xử lý:** `evaluation/runner.py` đặt `NLI_ENABLED` / `RERANK_ENABLED` (và `NLI_MODEL` /
  `RERANK_MODEL` nếu cfg có) từ YAML, ngay cạnh `INDEX_DIR`/`MEMORY_DIR` và **trước** dòng import
  production — đặt sau khi import thì vô tác dụng vì settings đã đọc env rồi.
- **Prevention:** trong một bộ chạy ablation, YAML phải là nguồn quyết định DUY NHẤT cho mọi cờ
  thành phần. Cổng ở tầng điều phối (`if cfg[...]["enabled"]`) là CHƯA ĐỦ khi hàm bên dưới còn tự
  đọc env — phải ép env khớp cfg trước khi import. Quy tắc chung: mỗi cờ mà production đọc từ env
  thì runner phải ghi đè tường minh, không dựa vào máy chạy sạch.
- **Verify:** `tests/test_evaluation_env_isolation.py` — khoá cả hành vi bẫy (`NLI_ENABLED=0` →
  `NullNli`, `RERANK_ENABLED=0` → `_IDENTITY`) lẫn việc runner đặt cờ TRƯỚC import production.
  6 passed; harness + timeout + crag-config: 23 passed.

## (ĐÃ SỬA 2026-08-24) Câu hỏi ĐẦU TIÊN trả giá nạp model rerank — 13 giây không ai thấy

- **Triệu chứng:** node `RerankDocuments` chiếm 50% thời gian truy vấn (18–22 giây), trông như
  cross-encoder chậm.
- **Sự thật:** phần lớn là NẠP MODEL, không phải suy luận. Đo trong cùng một tiến trình:
  | | câu 1 (nguội) | câu 2 (ấm) |
  |---|---|---|
  | RerankDocuments | 21 958 ms | 8 844 ms |
  | tổng truy vấn | 62.6s | 26.1s |
  `rerank.warmup()` được gọi trong node và cố ý nằm NGOÀI vùng timeout (đúng — nếu không, lần
  nạp đầu vượt hạn 10s làm rerank âm thầm fallback ở câu đầu). Nhưng thế nghĩa là người dùng đầu
  tiên sau mỗi lần khởi động trả trọn giá nạp.
- **Suy luận thì bình thường:** tuyến tính 0.65–0.69s mỗi ứng viên (5 ứng viên 3.39s · 10 ứng viên
  6.85s · 20 ứng viên 12.95s). Khác hẳn NLI — bge-reranker chạy đúng như dự toán cho một model
  568M tham số trên CPU. Và nó THẬT SỰ đổi thứ hạng: `[0,1,2,3,4,5]` thành `[17,16,13,19,14,7]`.
- **Cách xử lý:** thêm `RETRIEVAL_WARMUP_ENABLED` (mặc định 0, opt-in như `EMBEDDING_WARMUP_ENABLED`
  và cùng lý do RAM: mỗi worker gunicorn giữ một bản ~2.2GB). Bật thì luồng warm nền lúc khởi động
  gọi `rerank.warmup()` và `nli.warmup()`, tôn trọng `RERANK_ENABLED`/`NLI_ENABLED`.
- **Verify:** bật cờ, khởi động lại, câu ĐẦU TIÊN cho `RerankDocuments 9519 ms` (số ấm) thay vì
  21 958 ms; tổng 40.7s thay vì 62.6s. Log có `[warmup] rerank model ready`.
- **Bẫy khi kiểm:** dòng print của luồng warm nằm trong bộ đệm stdout nên `grep` ngay sau đó KHÔNG
  thấy, dù nó đã chạy. Suýt kết luận nhầm là cờ không ăn. Bằng chứng đáng tin là SỐ ĐO của câu đầu,
  không phải dòng log.
- **Còn lại:** log node của `RerankDocuments` trước đây không ghi `rerank_status`, nên nhìn log
  không phân biệt được một lượt rerank thành công với một lượt chạm hạn rồi giữ nguyên thứ tự. Đã
  thêm `status` và `timeout_sec` vào metadata.

## (ĐÃ ĐÓNG 2026-09-01 — xem mục đầu file, đã nâng hạn lên 15s) Hạn rerank 10s sát mép — chunk dài hơn là chạm

- Đo với chunk tổng hợp 979 ký tự: 20 ứng viên mất **12.95s**, vượt `RERANK_TIMEOUT_SEC=10` → rơi
  về thứ tự gốc, tốn trọn 10 giây mà không đổi gì.
- Chunk THẬT hiện tại ngắn hơn (~316 ký tự/đoạn, đo từ `ContextBuilder chars=1896` cho 6 đoạn) nên
  còn lọt: log thật cho `status: "applied"`.
- Nghĩa là biên an toàn mỏng. Tài liệu có đoạn dài hơn, hoặc `RERANK_CANDIDATE_K` tăng, là chạm hạn
  ngay — và trước khi sửa lỗi `with ThreadPoolExecutor` thì hạn này còn không cắn nên chưa ai thấy.
- Ba đường khi cần: giảm `RERANK_CANDIDATE_K` (20 xuống 10 = 6.85s), nâng `RERANK_TIMEOUT_SEC`, hoặc
  cắt ngắn text đưa vào cross-encoder. Chưa quyết.

## (ĐÃ SỬA 2026-08-24) bge-m3 không nạp được qua sentence-transformers — torch.load bị chặn

- **Triệu chứng:** `python -m evaluation.index_builder` chết ngay ở `get_embeddings()`:
  `ValueError: Due to a serious vulnerability issue in torch.load ... require torch >= 2.6
  (CVE-2025-32434). This version restriction does not apply when loading files with safetensors.`
- **Nguyên nhân:** `transformers` bản mới từ chối `torch.load` mọi checkpoint `.bin` khi torch < 2.6
  (ở đây torch 2.5.1+cpu). Kho bge-m3 có CẢ HAI định dạng nhưng sentence-transformers chọn `.bin`.
- **Vì sao app vẫn chạy được mà chỉ bộ dựng index chết:** đường ingest của app dùng LATE_CHUNKING=1,
  đi qua `late_chunk.py` với loader riêng. Chỉ nhánh nào gọi `get_embeddings()` với
  `LATE_CHUNKING=0` mới dính — và đó đúng là cách config R0/R1 chạy. Một lỗi ẩn sau cờ.
- **Cách xử lý:** `llm_factory.get_embeddings()` truyền
  `model_kwargs={"device": "cpu", "model_kwargs": {"use_safetensors": True}}`. Kiểm riêng: nạp
  được, dim 1024, 20.3s.
- **Prevention:** đừng nâng torch để chữa (kéo theo cả stack langchain). Ép safetensors là đúng
  hướng và rẻ. Khi thêm model mới, kiểm nó có `model.safetensors` trước khi ghim vào config.

## (ĐÃ ĐÓNG 2026-09-01 — xem mục đầu file; thang ĐÃ chạy xong trên R1) Ablation E0–E7 không chạy được: canonical extraction đã lệch

- **Trạng thái:** `reports/evaluation/runs/` KHÔNG TỒN TẠI. Bộ ablation chưa chạy lần nào, nên chưa
  có một con số recall/precision nào cho chương 4.
- **Ba cửa đã qua:** (1) lỗi safetensors ở trên — đã sửa; (2) builder giải đường dẫn nguồn theo CWD
  nên phải chạy TỪ GỐC REPO với `PYTHONPATH=BE`, không phải từ `BE/`; (3) `corpus_version:
  REPLACE_BEFORE_BUILD` — thực ra builder tự lấy từ manifest khi dùng `--dataset`.
- **Cửa còn lại:** `ValueError: canonical extraction changed after coordinate bridge:
  cv1_ragas_guardrails`. Dataset ghi bản trích xuất chuẩn kèm hash, người gán nhãn đánh dấu span
  bằng chứng TRÊN ĐÚNG bản đó. Trích lại bây giờ ra text khác nên toạ độ span không còn bảo đảm.
- **Đo mức lệch:** độ dài Y HỆT (41619 = 41619), `SequenceMatcher.ratio()` = **1.0000**, khác biệt
  duy nhất là VỊ TRÍ của dấu tổ hợp `U+0338`. Không bằng nhau kể cả sau NFC lẫn NFD
  (`normalize_evidence_text` vốn đã áp NFC), nên đây là đổi thứ tự ký tự thật, không phải đổi dạng
  chuẩn. Nghi PyMuPDF đổi cách phát dấu tổ hợp giữa các phiên bản. 1/3 tài liệu có canonical bị lệch.
- **KHÔNG được phá hàng rào này.** Nó tồn tại đúng để chặn việc tính số liệu luận văn trên annotation
  không còn khớp text. Độ dài giống hệt nên span "gần như chắc chắn" vẫn đúng — nhưng "gần như" không
  phải tiêu chuẩn cho ground truth.
- **Ba đường, cần người quyết:** (a) chạy lại coordinate bridge cho tài liệu đó theo
  `PHASE_4C_COMMANDS.md` mục 3 rồi phân xử thủ công các span lệch; (b) loại tài liệu đó khỏi corpus;
  (c) ghim đúng phiên bản PyMuPDF đã tạo bản gốc — nhưng không biết là bản nào.
- **ĐÃ XÁC MINH (2026-08-24), tác động NHỎ HƠN NHIỀU so với dự đoán ban đầu:**
  - 3/12 tài liệu là ĐÚNG VÀ ĐỦ: 9 tài liệu còn lại `eligible_for_study=False` (smoke-test
    payload, demo sản phẩm, tài liệu thiết kế nội bộ). Cả 3/3 tài liệu đủ điều kiện đều có
    canonical. Coordinate bridge KHÔNG dở dang.
  - Kiểm từng span bằng `locator.char_start/char_end` (hệ `canonical-document-v1`, 89/89 span
    dùng chung hệ này) và so text đã gộp khoảng trắng:
    | | bản CŨ (đóng băng) | bản MỚI |
    |---|---|---|
    | cv1_ragas_guardrails (canonical ĐỔI) | 44/44 | **43/44** |
    | cv1_social_engineering | 28/28 | 28/28 |
    | cv1_vector_feature_store | 17/17 | 17/17 |
    | **tổng** | **89/89** | **88/89** |
  - Dataset gốc NHẤT QUÁN HOÀN TOÀN (89/89). Toàn bộ thiệt hại là **ĐÚNG MỘT span**: `R17_s01`.
  - Span đó: mong `'Eval ̸= optional. RAGAS 4 metrics + LLM-Judge là baseline.'`, lấy được
    `'Eval̸ = optional. RAGAS 4 metrics + LLM-Judge là baseline.'` — chữ Y HỆT, dấu gạch chéo
    tổ hợp dịch một vị trí. Cả hai đều hiển thị 'Eval ≠ optional'. Khác biệt RỖNG về ngữ nghĩa.
  - Nên việc cần người làm thu về: phân xử ĐÚNG MỘT span, không phải gán nhãn lại.

- **BỐN LẦN ĐO SAI LIÊN TIẾP trước khi ra được bảng trên — ghi lại để lần sau khỏi lặp:**
  1. Kiểm chồng lấn bằng `char_start`/`char_end` ở cấp span → field đó KHÔNG tồn tại ở cấp đó,
     `.get()` trả None nên mọi so sánh ra False. Kết luận '0 span bị chạm' hoàn toàn vô nghĩa.
  2. Hash `canonical_text[start_offset:end_offset]` → `start_offset` là offset TRONG TRANG,
     không phải trong tài liệu. Toạ độ tài liệu nằm ở `locator.char_start/char_end`.
  3. Hash thô đoạn text → `evidence_text` lưu ở dạng ĐÃ GỘP khoảng trắng, còn canonical giữ
     nguyên xuống dòng. Ra '6/17 khớp' và suýt báo dataset hỏng — thực ra 17/17.
  4. Chỉ khi đọc TRỌN một bản ghi span (thay vì đoán tên field) mới thấy đủ `locator`,
     `coordinate_system`, và quan hệ giữa `start_offset` với `locator.char_start`.
  **Bài học:** với dữ liệu nghiên cứu có lược đồ lạ, ĐỌC TRỌN một bản ghi TRƯỚC khi viết phép
  kiểm. Mỗi lần đoán tên field đều cho một con số trông hợp lý mà sai — và con số sai kiểu đó
  nguy hiểm hơn lỗi ném ra, vì nó không kêu.

## (ĐÃ SỬA 2026-08-25) qrel của R1/R2 không sinh được: chunk Markdown không định vị được trong canonical

- **Trạng thái sau khi đã phá 4 hàng rào provenance:** 3 index dựng xong.
  | index | chunk | tb ký tự | trung vị | chunk có toạ độ canonical |
  |---|---|---|---|---|
  | R0_recursive | 171 | 300 | 310 | **167 / 171** |
  | R1_structure | 142 | 388 | 450 | **1 / 142** |
  | R2_late | 142 | 388 | 450 | **1 / 142** |
  R0 sinh được **91 qrel**. R1 và R2 chết ở `span V01_s01 has unresolved chunk alignment`.
- **Nguyên nhân THẬT (không phải span khó phân xử):** `map_span_to_chunks` trả `relevant: None`
  khi CHUNK thiếu `canonical_char_start/end`, chứ không phải khi span không chồng lấn. Mà
  `locate_chunks` dùng TÌM CHUỖI CON CHÍNH XÁC trong canonical text. R0 cắt trên text thô nên chunk
  là chuỗi con thật → khớp. R1/R2 cắt trên bản Markdown do `pymupdf4llm` sinh, ví dụ:
  `'#### <mark>Sau buổi học này, bạn sẽ:</mark>\n**1.** Hiểu vector embeddings...'`
  Có thẻ HTML `<mark>`, đánh số thành `**1.**`, heading `####`. Đó là VIẾT LẠI CẤU TRÚC, không phải
  thêm dấu.
- **Đã thử và KHÔNG đủ:** `locate_chunks` vốn đã bóc dấu heading `^#{1,6}\s+`. Bóc thêm nhấn mạnh
  (`**đậm**`, `_nghiêng_`, `*nghiêng*`) chỉ nâng từ **1/142 lên 6/142**. Bóc dấu không phải hướng đúng.
- **Mức lan: TOÀN BỘ.** Cả 8 config E0–E7 đều `index_dir: reports/evaluation/indexes/R2_late`. Nên
  cả thang ablation chặn ở đúng chỗ này.
- **Ba đường, cần người quyết:**
  - (a) Đổi 8 config E sang `R0_recursive` — chạy được NGAY (qrel đã có). Đổi lại: E0–E7 sẽ đo biểu
    diễn cắt-đệ-quy chứ không phải late chunking. Trục so sánh R0/R1/R2 vốn là trục riêng.
  - (b) Sửa đúng gốc: `chunk_markdown_spans` ĐÃ trả `start`/`end` trong hệ toạ độ Markdown. Thay vì
    tìm chuỗi con từng chunk sau khi cắt, hãy căn Markdown↔canonical MỘT LẦN cho mỗi tài liệu rồi
    quy đổi offset. Đúng hơn nhiều nhưng là việc lớn và đổi `MAPPING_RULE_VERSION`.
  - (c) Phân xử tay 141 chunk — không khả thi.
- **ĐÃ SỬA — chọn đường (b), sửa gốc:** `evaluation/evidence.py` thêm `project_offsets(source,
  target)` (bảng quy đổi offset: vùng giống ánh xạ 1-1, vùng khác nội suy tuyến tính giữa hai
  mốc, đơn điệu không giảm) và `locate_chunks_by_spans(canonical, doc_text, spans)`.
  `index_builder` dùng đường mới khi có span hợp lệ, GIỮ `locate_chunks` cho chế độ đệ quy — ở
  đó chunk LÀ chuỗi con thật của text thô nên tìm chuỗi vẫn đúng.
- **Vì sao hướng này đúng:** `chunk_markdown_spans` đã bảo đảm `doc_text[start:end] == text`,
  nên thông tin luôn có sẵn. Harness cũ vứt nó đi rồi đi tìm lại bằng chuỗi trong MỘT HỆ TOẠ ĐỘ
  KHÁC. Giờ chỉ căn hai văn bản một lần mỗi tài liệu rồi quy đổi.
- **Kết quả đo được:** R1_structure từ **1/142** lên **141/142** chunk có toạ độ canonical
  (`span_projection` 141, `unresolved` 1). qrel R1 sinh ra **91**, bằng R0.
- **Chi phí:** căn văn bản tốn 32.9s cho tài liệu lớn nhất (48k ký tự md ↔ 41.6k canonical,
  5317 opcode, 81.4% giống), dưới 1s cho hai tài liệu còn lại. Một lần lúc dựng index.
- **Đánh dấu provenance:** chunk chiếu bằng span mang `canonical_alignment: "span_projection"`,
  phân biệt được với `exact_normalized` của đường tìm chuỗi. Không trộn hai cách trong dữ liệu.
- **Verify:** `BE/tests/test_evidence_span_projection.py` 12 passed — gồm một ca dựng đúng tình
  huống thật: cùng dữ liệu thì `locate_chunks` trả `unresolved` còn `locate_chunks_by_spans`
  chiếu được, và hai hàm trả CÙNG bộ khoá (builder ghi chung một chỗ).
- **Lưu ý:** R0 cũng có 4/171 chunk `unresolved` (chunk có khối code, ví dụ `RAGAS Code Setup — Quick
  Start\nfrom ragas import evaluate...`). Ít nhưng không phải không có.

## (ĐÃ ĐÓNG 2026-09-01 — xem mục đầu file; đã đo lại đủ 4 index + thêm hàng rào) Late chunking mean-pool trong khi bge-m3 dùng CLS — không gian vector sụp, E1–E7 vô hiệu

- **Triệu chứng:** chạy ablation lần đầu ra kết quả khó tin — BM25 THUẦN thắng mọi thứ:
  | thí nghiệm | recall@6 | MRR | nDCG@6 |
  |---|---|---|---|
  | E0_bm25 | **0.8371** | 0.7467 | 0.7331 |
  | E1_faiss | 0.2286 | 0.1213 | 0.1460 |
  | E2_hybrid | 0.4686 | 0.3313 | 0.3638 |
  | E3_rerank | 0.6229 | 0.6080 | 0.5963 |
  (25 truy vấn có chunk vàng, index R2_late)
- **Nguyên nhân gốc — đo được, không suy đoán:**
  1. Độ tương đồng cosine TRONG cùng một tài liệu, cùng bộ 142 chunk, chỉ khác cách nhúng:
     | index | sim TB trong tài liệu | sim chéo tài liệu |
     |---|---|---|
     | R0_recursive (nhúng thường) | 0.53–0.68 | 0.447 |
     | R1_structure (nhúng thường) | 0.53–0.64 | 0.470 |
     | **R2_late (late chunking)** | **0.967–0.995** | **0.805** |
     Hai chunk CẠNH NHAU trong R2 giống nhau tới **0.9999**. Không gian vector SỤP — FAISS không
     phân biệt nổi chunk nào với chunk nào, kể cả giữa các tài liệu khác nhau.
  2. `~/.cache/huggingface/.../bge-m3/1_Pooling/config.json` ghi rõ:
     `"pooling_mode_cls_token": true`, `"pooling_mode_mean_tokens": false`.
     bge-m3 sinh vector câu từ token **CLS**. Còn `late_chunk.embed_document` **mean-pool
     `last_hidden_state`**. Đó là HAI KHÔNG GIAN KHÁC NHAU.
  3. Hệ quả: vector TÀI LIỆU (mean-pool, dị hướng) và vector TRUY VẤN (CLS, chuẩn hoá qua
     sentence-transformers) không so sánh được. Truy hồi dense đang đo nhiễu.
- **KHÔNG phải do cắt cửa sổ:** có cảnh báo `14550 > 8192` lúc dựng, nhưng
  `accumulate_token_embeddings` có cửa sổ trượt + overlap nên xử lý đúng. Và tài liệu NHỎ NHẤT
  (4722 ký tự ≈ 1500 token, dưới xa 8192) vẫn sụp 0.995.
- **Mức lan: TOÀN BỘ THANG.** Cả 8 config E0–E7 đều `index_dir: R2_late`. Nên E1–E7 đo trên một
  nền hỏng. E0 không dính vì BM25 thuần từ vựng — và đó CHÍNH LÀ lý do nó "thắng".
  **Kết luận "BM25 thắng dense retrieval" là SAI.** Sự thật là dense retrieval đang hỏng.
- **Đã suýt mất 15 giờ:** thang đang chạy tiếp E4–E7 (NLI 298 giây/truy vấn) thì dừng lại kiểm.
  Chạy hết sẽ cho một kết luận luận văn hoàn toàn sai.
- **Ba đường, cần người quyết:**
  - (a) Chạy thang E trên `R1_structure` (nhúng thường, cùng chunk với R2) — số hợp lệ ngay, và
    trục R0/R1/R2 vốn là trục riêng.
  - (b) Sửa late chunking cho khớp không gian: hoặc pool tài liệu bằng CLS theo từng span (khó —
    CLS là một token cho cả chuỗi), hoặc nhúng TRUY VẤN cũng bằng mean-pool (nhất quán nội bộ
    nhưng lệch đường production), hoặc đổi sang model có pooling mặc định là mean (họ e5).
  - (c) Giữ nguyên và báo cáo "late chunking làm sụp không gian vector" như một kết quả âm — nó LÀ
    một phát hiện thật, miễn là nói rõ nguyên nhân là lệch pooling chứ không phải late chunking
    về nguyên lý.

## (ĐÃ SỬA 2026-08-25) `aggregate` chết vì một run dở dang — bảng kết quả THIẾU SỐ mà không báo gì

- **Triệu chứng:** bảng đối chiếu R1/R2 hiện `n=0` cho `E2_hybrid_R1` và `E3_rerank_R1`, dù cả hai
  đã chạy xong và có đủ 30 dòng `per_query.jsonl`. `E1_faiss_R1` chỉ có 23/30 dòng.
- **Nguyên nhân:** `aggregate()` duyệt `runs/*` và gọi thẳng `load_jsonl(run_dir / "retrieval.jsonl")`.
  Một thí nghiệm bị DỪNG TAY (E4 lúc dừng thang) để lại thư mục có `manifest.json` nhưng chưa kịp
  ghi `retrieval.jsonl`/`qa.jsonl`. Hàm ném `FileNotFoundError` và dừng hẳn — kéo theo MỌI run xếp
  sau nó (theo `sorted()`) không được gộp.
- **Vì sao đây là lỗi nguy hiểm nhất trong cả đợt:** nó không làm chương trình chết trước mắt người
  đọc — nó làm **bảng kết quả thiếu số một cách im lặng**. Số cụt trông y hệt số thật. Tao đã đọc
  bảng thiếu và báo cáo nó như bảng đầy đủ. Chỉ tình cờ thấy `n=0` mới lần ra.
- **Cách xử lý:** kiểm `retrieval.jsonl`/`qa.jsonl` có tồn tại trước khi đọc; thiếu thì bỏ qua run
  đó VÀ IN RA: `[aggregate] BỎ QUA 1 run dở dang: 75793f7f94d0 (thiếu retrieval.jsonl, qa.jsonl)`.
- **Prevention:** công cụ gộp số liệu KHÔNG được dừng vì một mục hỏng — nhưng cũng không được bỏ
  qua im lặng. Hai nửa đều bắt buộc: bỏ qua để phần còn lại dùng được, và kêu ra để người đọc biết
  bảng không đầy đủ. Dừng-tay giữa chừng là chuyện bình thường khi chạy thí nghiệm dài.
- **Verify:** `BE/tests/test_aggregate_partial_runs.py` 6 passed — gồm ca run dở dang nằm GIỮA (đúng
  thứ tự `sorted()` gây lỗi thật), ca nằm đầu, ca thiếu một trong hai file, và ca khẳng định có in
  cảnh báo.
- **Số liệu ĐÚNG sau khi sửa (25 truy vấn có chunk vàng):**
  | nấc | R2_late recall/MRR/nDCG | R1_structure recall/MRR/nDCG |
  |---|---|---|
  | E0 bm25 | 0.8371 / 0.7467 / 0.7331 | 0.8371 / 0.7467 / 0.7331 |
  | E1 faiss | 0.2286 / 0.1213 / 0.1460 | 0.6971 / 0.6727 / 0.6379 |
  | E2 hybrid | 0.4686 / 0.3313 / 0.3638 | 0.7829 / 0.8213 / 0.7654 |
  | E3 rerank | 0.6229 / 0.6080 / 0.5963 | **0.9029 / 0.9200 / 0.8917** |
  Trên nền nhúng ĐÚNG, thang tăng đơn điệu như thiết kế và rerank vượt BM25 thuần 6.6 điểm recall.
  Trên nền hỏng, thang đi xuống rồi bò lên và BM25 "thắng" — kết luận ngược hoàn toàn.

## (ĐÃ SỬA 2026-08-25) Pooler transaction 6543 + psycopg3 → `DuplicatePreparedStatement`

- **Triệu chứng:** `sqlalchemy.exc.ProgrammingError: (psycopg.errors.DuplicatePreparedStatement)
  prepared statement "_pg3_0" already exists`. Test đậu khi chạy RIÊNG, rớt khi chạy CHUNG với test
  khác — dấu hiệu kinh điển của trạng thái phía server bị chia sẻ.
- **Nguyên nhân:** Supavisor ở chế độ TRANSACTION (cổng 6543) tái dùng connection backend giữa các
  client. psycopg3 tự chuyển sang prepared statement phía server sau vài lần lặp cùng một câu lệnh,
  và tên `_pg3_N` đụng nhau giữa các client dùng chung backend.
- **Vì sao nguy hiểm:** lỗi chỉ nổ khi CÙNG một câu lệnh chạy đủ nhiều lần, tức là khi tải tăng.
  Smoke test một vài request sẽ qua sạch, rồi chết ở môi trường thật. Và `.env.example` của chính
  dự án khuyến nghị 6543 cho runtime.
- **Cách xử lý:** `app/db/__init__.py` truyền `connect_args={"prepare_threshold": None}` khi DSN có
  `:6543/`. Chỉ cho cổng đó — session pooler (5432) và kết nối trực tiếp giữ một connection riêng
  cho mỗi client nên không đụng, và giữ được lợi ích của prepared statement.
- **Prevention:** dùng pooler transaction-mode với psycopg3 thì PHẢI tắt prepared statement. Đây là
  ràng buộc của Supavisor/PgBouncer, không phải tuỳ chọn hiệu năng.
- **Verify:** `pytest tests/test_ingest_temp_cleanup.py tests/test_documents_api.py` — trước khi sửa
  2 failed, sau khi sửa 19 passed. Bộ rộng hơn (upload + documents + delete + schema): 42 passed.

## (GHI NHỚ) Đường tới Supabase đổi hai lần trong một ngày — pooler rồi trực tiếp rồi lại pooler

- **Sáng:** pooler `aws-0` trả `{:error, :nxdomain}` ở cả 5432 lẫn 6543 → tạm chuyển sang kết nối
  trực tiếp `db.<ref>.supabase.co:5432`, chạy được.
- **Chiều:** kết nối trực tiếp CHẾT — `ping -6` mất 100% gói. Đường trực tiếp của Supabase chỉ có
  **IPv6**, và IPv6 trên máy này mất. Cùng lúc đó pooler đã sống lại.
- **Đã chuyển về pooler** `aws-0-ap-northeast-2.pooler.supabase.com:6543`, kèm bản sửa
  `prepare_threshold` ở trên.
- **Hai điều cần nhớ khi dò lại:**
  1. Pooler cần username dạng `postgres.<project_ref>`; kết nối trực tiếp dùng `postgres` trơn.
     Đưa nhầm dạng nào cũng cho lỗi gây hiểu lầm: `ENOIDENTIFIER: no tenant identifier provided`
     (đưa user trơn cho pooler) hoặc `ENOTFOUND: tenant/user not found` (đưa nhầm vùng).
     Tao đã tưởng Supabase hỏng vì đúng lỗi này, thực ra là probe của mình sai.
  2. Kết nối trực tiếp phụ thuộc IPv6 → **không dùng được trên Render** và không bền ở mạng gia
     đình. Pooler có IPv4, bền hơn cho cả hai.

## (ĐÃ SỬA 2026-08-26) Trung bình gộp cả truy vấn KHÔNG có nhãn vàng — mọi chỉ số truy hồi bị hạ ~14 điểm phần trăm

- **Triệu chứng:** `aggregate_metrics.json` của mọi run báo recall thấp hơn con số tính
  tay. Cụ thể `E0_bm25_R1`: file ghi **0.6976**, tính lại đúng ra **0.8371**. Không có
  lỗi, không có cảnh báo — chỉ là một con số nhỏ hơn sự thật.
- **Root cause:** `retrieval_metrics(ranked, relevant_ids, k)` trả `recall = 0.0` khi
  `relevant_ids` rỗng, và `runner.py` gộp thẳng 30/30 hàng vào trung bình. Bộ dữ liệu
  cố ý cài 5 câu (**V11–V15**) KHÔNG trả lời được: `gold_status` là
  `insufficient_evidence` (V11, V12, V13, V15) hoặc `ambiguous` (V14). Tài liệu không
  chứa đáp án, hành vi đúng là từ chối, nên không có chunk vàng để gán. Năm số 0 đó là
  **đo sai thước** — chấm điểm truy hồi cho câu không có gì để truy hồi.
- **Fix:** `retrieval_metrics` trả thêm `n_relevant`; `runner.py` chỉ trung bình trên
  hàng `n_relevant > 0` và ghi kèm `n_queries` / `n_scored` / `n_no_gold` /
  `no_gold_query_ids` để việc loại trừ **nhìn thấy được**, không phải quy ước ngầm.
  Run cũ không phải chạy lại: `BE/scripts/tinh_lai_aggregate.py` bù cột `n_relevant`
  vào `retrieval.jsonl` rồi tính lại file gộp (14 run, khớp từng chữ số với bảng trong
  `docs/KET_QUA_THUC_NGHIEM.md`).
- **Còn thiếu:** 5 câu này cần thước riêng — **tỷ lệ từ chối** — chứ không phải bị bỏ
  im lặng. Chưa đo (xem `docs/KET_QUA_THUC_NGHIEM.md`).
- **Prevention:** chỉ số truy hồi phải đi kèm **mẫu số**. Một `mean` trần trụi không nói
  được nó trung bình trên bao nhiêu câu và bỏ câu nào — và cái bị bỏ thầm lặng luôn là
  cái làm sai kết luận. Đã có test: `tests/test_evaluation_harness.py` chốt
  `n_relevant == 0` cho truy vấn không nhãn.

## (GHI NHỚ 2026-08-26) `temperature=0` + `seed` KHÔNG đủ để Ollama tất định

Bộ chấm `evaluation/judge.py` đặt `temperature: 0` và `seed` cố định. Chấm lại cùng một
run hai lần liên tiếp ra **giống hệt 50/50 điểm**. Nhưng giữa hai lần chạy cách nhau
(máy đã dùng GPU cho việc khác giữa chừng) thì **1/50 điểm đổi** — `faithfulness` trung
bình 1.720 xuống 1.680.

Nguyên nhân: Ollama quyết định số layer đẩy lên GPU **lúc nạp model**, theo VRAM còn
trống tại thời điểm đó. Phân bổ layer khác nhau thì thứ tự cộng dồn dấu phẩy động trong
llama.cpp khác nhau, và ở một câu sát ngưỡng quyết định thì logit lật.

Hệ quả khi báo cáo số: nói "tái lập được" thì phải nói kèm **cùng một lần nạp model**.
Muốn chặt hơn thì `ollama stop <model>` trước khi chạy và đừng dùng GPU cho việc khác
trong lúc chấm — vẫn không đảm bảo tuyệt đối.

Không sửa được từ phía mình. Ghi lại để đừng mất thời gian đi tìm bug trong code chấm.

## (ĐÃ SỬA 2026-08-26) Sơ đồ tư duy ra 4 node khung xương sau 9 phút — hai lỗi chồng nhau

- **Triệu chứng:** Bấm tạo sơ đồ, đợi 9 phút, job báo **`done`** nhưng sơ đồ chỉ có
  root + 3 section, không ý nào, không quan hệ nào. Không có lỗi đỏ ở đâu cả.

- **Root cause 1 — model không vừa VRAM.** `BE/.env` đặt `MINDMAP_MODEL=qwen2.5:14b`
  (9.95 GB) trong khi GPU chỉ 6 GiB: Ollama giữ được 4.07 GB, phần còn lại rơi xuống
  CPU, tốc độ tụt còn **2.6 tok/s**. Mỗi nhánh enrich xin JSON ~5 ý × 3 chi tiết
  (800–1500 token) nên cần 300–580 giây, chạm `MINDMAP_LLM_TIMEOUT_SEC=300` và rơi về
  skeleton. Đáng chú ý: `.env` ở gốc repo vốn ghi `qwen2.5:7b-instruct` — `BE/.env`
  trôi khỏi nó lúc nào không rõ, và `BE/.env` được nạp ĐÈ lên.

- **Root cause 2 — hai cấu hình song song đá nhau.** `MINDMAP_ENRICH_PARALLEL` mặc
  định **2**, còn cổng LLM in-process `MAX_CONCURRENT_LLM_CALLS` là **1**. Nhánh thứ
  hai không chạy nhanh hơn, nó XẾP HÀNG; chờ quá `LLM_QUEUE_WAIT_TIMEOUT_SECONDS`
  (180s) thì ném `LLM busy (in-process): all 1 slots in use, waited 180.0s`. Đo thật:
  cả 3 nhánh **và** bước quan hệ đều chết đúng kiểu đó.

  Lỗi này **lúc được lúc không**, nên rất khó bắt: chạy enrich riêng lẻ, nhánh 2 chờ
  **179 giây** rồi lọt — sát mép 180 giây đúng 1 giây. Máy bận hơn một chút là hỏng.

- **Vì sao job vẫn báo `done`:** enrich nuốt lỗi từng nhánh và chỉ bật cờ `degraded`;
  graph vẫn ghi bản ghi và đóng job thành công. "Xong" ở đây nghĩa là "chạy hết
  đường", không phải "ra được sơ đồ".

- **Fix:**
  1. `MINDMAP_MODEL=qwen2.5:7b-instruct` (4.68 GB, vừa VRAM, 27 tok/s) ở cả `.env`,
     `BE/.env` và hai file `.env.example`.
  2. `LocalMindmapPipeline._enrich_parallel()` **kẹp** số nhánh song song theo
     `llm_factory.inproc_slots()`. Lấy trần từ chính cổng LLM thay vì bắt hai biến
     env khớp tay — chỉnh một chỗ là đủ, không cấu hình nào tự mâu thuẫn được nữa.
  3. Enrich báo progress NGAY khi nhánh đầu bắt đầu (trước đó im 166 giây, FE hiện
     chip đứng yên và người dùng đọc là treo).

- **Prevention:** cấu hình song song KHÔNG được đoán — phải hỏi tầng đang giới hạn.
  Và khi một `.env` con đè `.env` cha, giá trị thật phải in ra lúc khởi động, nếu
  không thì hai file lệch nhau âm thầm hàng tháng.

## (ĐÃ SỬA 2026-08-26) 14 biến `MINDMAP_*` trong `.env` không có dòng code nào đọc

`MINDMAP_TIMEOUT_SEC`, `MINDMAP_MODEL_FAST/BALANCED/QUALITY/FALLBACK`,
`MINDMAP_SCHEMA_STRICT`, `MINDMAP_MAX_NODES`, `MINDMAP_JOB_TTL_MINUTES`,
`MINDMAP_LLM_TIMEOUT_FAST/BALANCED/QUALITY`, `MINDMAP_JOB_TIMEOUT_FAST/BALANCED/QUALITY`
— grep toàn bộ `app/`, `services/`, `shared/` ra **rỗng**.

Chỉ 4 biến sống: `MINDMAP_MODEL` (`services/mindmap/pipeline/modelcfg.py`),
`MINDMAP_LLM_TIMEOUT_SEC` và `MINDMAP_ENRICH_PARALLEL` (`app/clients/mindmap_factory.py`),
`MINDMAP_SERVICE_ADDR` (`shared/config.py`).

Nguy hiểm ở chỗ chúng trông rất hợp lý. Ai gặp sơ đồ chạy chậm sẽ mở `.env`, thấy
`MINDMAP_TIMEOUT_SEC=240` và `MINDMAP_MODEL_QUALITY`, chỉnh hai cái đó, rồi kết luận
"chỉnh rồi mà vẫn chậm" — trong khi chưa hề chạm vào biến thật.

Đã gỡ hết khỏi `.env` và `.env.example`, thay bằng một khối chú thích liệt kê đúng
4 biến sống kèm file đọc chúng.

## Render free: `SKIP_MODEL_LOAD=1` chặn mọi đường truy vấn có retrieval (2026-09-03)

`SKIP_MODEL_LOAD=1` bật CI mode: ingest ghi log `[vector_store] Skipped append_to_index
(CI mode)` và **không ghi** `/tmp/studymap/index/index.json`. Hệ quả trên production:

- `POST /query` luôn trả `"Không tìm thấy dữ liệu phù hợp trong file đã chọn."` —
  guard chặn TRƯỚC khi gọi LLM, nên đường này không dùng để smoke test provider được.
- `POST /generate-summary` trả 500 `"Không đọc được dữ liệu nguồn: [Errno 2] No such
  file or directory: '/tmp/studymap/index/index.json'"`.
- `POST /api/quizzes/generate` **vẫn chạy**: chunk nằm trong Postgres, không qua FAISS.
  Đây là đường duy nhất chứng minh được LLM production hoạt động khi CI mode đang bật.

Ngoài ra `sources` trong `POST /query` là **stem** (`quang_hop_txt`), không phải
`source_id` UUID — truyền UUID nhận 403 `forbidden_source`, dễ nhầm là lỗi phân quyền.

Instance free 512MB thỉnh thoảng restart giữa chừng khi ingest: request đang bay nhận
502. Script smoke test cần thử lại khi gặp 502, đừng coi là hỏng thật.

## Rerank/embedding trên Render: `SKIP_MODEL_LOAD` chặn nhầm cả provider từ xa (2026-09-04)

`SKIP_MODEL_LOAD=1` có nghĩa "đừng nạp weight vào tiến trình này" — nó tồn tại vì
Render free chỉ có 512MB. Nhưng `rerank.get_reranker()` và `llm_factory.get_embeddings()`
dùng nó như công tắc TẮT HẲN năng lực, nên backend gọi API từ xa (không nạp gì) cũng
bị chặn theo. Kết quả: bật FPT rerank/embedding ở production xong vẫn không có tác dụng.

Đã sửa: cờ chỉ áp cho backend nạp weight cục bộ. `cross_encoder` giữ nguyên hành vi cũ,
có test khoá cả hai chiều.

Còn một cổng NỮA cho rerank: `RERANK_ENABLED`. Production đặt `0` (vì cross-encoder
~2.3GB sẽ OOM giữa request). Backend FPT không nạp gì nên cờ đó đã bật lại thành `1`
kèm giải thích trong `render.yaml`. `NLI_ENABLED` vẫn `0` — NLI vẫn nạp weight thật và
marketplace không có model NLI/zero-shot nào để thay.

## `ask_ai(model=...)` chỉ có tác dụng với Ollama (2026-09-04)

`effective_model = model or _model_map(feature)` chỉ được truyền vào nhánh `ollama`.
Ba provider từ xa (fpt/gemini/groq) dùng biến env model riêng của chúng. Dưới FPT:

    SLM_MODEL_CHAT, SLM_MODEL_SUMMARY, SLM_MODEL_INTENT, MINDMAP_MODEL, QUIZ_MODEL
    -> KHÔNG còn tác dụng, mọi feature dùng chung FPT_AI_CHAT_MODEL

Không phải lỗi, nhưng ai đọc `.env` sẽ tưởng năm biến kia đang điều khiển cái gì đó.
Muốn chọn model theo từng tác vụ trên FPT thì phải thêm `FPT_AI_QUIZ_MODEL`… — chưa làm.

## Index truy hồi trên Render free: ephemeral, và chunk chưa có `embedding_id` (2026-09-04)

Hai chuyện tách biệt, cùng chặn việc bật embedding ở production:

1. `INDEX_DIR` nằm trên đĩa PHÙ DU. Dựng lại index xong thì nó mất sau lần khởi động
   kế tiếp. Đã thấy instance restart nhiều lần trong một phiên làm việc.
2. Mọi chunk ở production có `document_chunks.embedding_id = NULL`, vì `SKIP_MODEL_LOAD=1`
   bỏ qua đường ghi index nên chưa có id FAISS nào được gán. `semantic_search` tra
   ngược kết quả FAISS về chunk QUA cột này. Nên dựng lại index bắt buộc kèm một lượt
   ghi cột đó — nếu không thì index có vector mà không ai tra ngược được.

`app/domains/vectorstore/rebuild.py` xử lý cả hai (ghi `embedding_id` SAU khi thăng cấp
thành công), nhưng KHÔNG có gì tự gọi nó. Chạy tay:
`python -m scripts.dung_lai_index_tu_postgres --dry-run`.

Persistence: `app/domains/documents/storage.py` (Supabase Storage) là cơ chế lưu bền
DUY NHẤT có sẵn trong kho — nhưng production thiếu `SUPABASE_URL`/`SUPABASE_SECRET_KEY`
nên nó chưa dùng được, và nó cũng chưa được nối vào vòng đời index.

## Lưu bền index: có mã, chưa bật, và còn thiếu đúng hai biến (2026-09-04)

`app/domains/vectorstore/persistence.py` dựng xong hai giai đoạn còn thiếu của vòng
đời index — lưu bền sau khi thăng cấp, và khôi phục lúc khởi động. Nhưng nó TẮT ở
production, và bật được cần ba thứ, thiếu bất kỳ cái nào là no-op:

    INDEX_PERSISTENCE_ENABLED=1     (chưa đặt)
    SUPABASE_URL                    (chưa đặt)
    SUPABASE_SECRET_KEY             (chưa đặt)

`SUPABASE_STORAGE_BUCKET=documents` đã có sẵn.

**Kho object KHÔNG có thao tác nguyên tử nhiều object.** Supabase Storage không có
commit nhiều file, cũng không có rename nguyên tử. Nên tính nguyên tử phải dựng bằng
tay và THỨ TỰ là toàn bộ tài sản an toàn:

    file artifact  ->  manifest.json  ->  đọc lại kiểm  ->  current.json

`manifest.json` tồn tại là bằng chứng version ấy đủ file; `current.json` chỉ đổi sau
khi manifest đã đọc lại được. Upload đứt giữa chừng để lại một version MỒ CÔI (vô hại,
không ai trỏ tới) chứ không bao giờ để lại một con trỏ trỏ vào artifact thiếu file.

**Một bẫy đã mắc khi thiết kế:** bản đầu đưa số chiều vào slug từ xa
(`..._d1024__v1.2`). Lúc khôi phục thì chưa biết số chiều — phải tải index về mới biết
— nên hai bên tính ra hai tiền tố khác nhau và không bao giờ gặp nhau. Slug giờ chỉ
gồm provider + model + strategy; số chiều là HỆ QUẢ của bộ ba đó, và vẫn được kiểm
lúc thẩm định (đối chiếu cả metadata lẫn manifest).

**Đường LC cần `index.pkl`.** ĐÃ GIẢI QUYẾT 2026-09-04 — xem mục "Định dạng index
canonical" bên dưới. Ghi lại nguyên trạng vấn đề để hiểu vì sao có mục ấy: `env_loader`
setdefault `USE_LC_VECTOR_STORE=1` nên app thật đi đường LangChain và `FAISS.load_local`
đòi `index.faiss` + `index.pkl`, trong khi `rebuild.py` chỉ sinh `index.faiss` +
`index.json`. Index dựng lại vì thế đọc qua nhánh fallback legacy — chạy được, nên
trông như ổn.


## Định dạng index CANONICAL: LangChain FAISS, ba file (2026-09-04)

Kho từng có HAI định dạng index ghi vào CÙNG tên file `index.faiss`:

| Đường ghi | Sinh ra | Số trong `index.faiss` nghĩa là gì |
|---|---|---|
| `append_chunks_to_lc_index` (ingest thật) | `index.faiss` + `index.pkl` | vị trí trong `IndexFlatL2` |
| `rebuild._ghi_staging` (bản cũ) | `index.faiss` | `chunk_id`, vì là `IndexIDMap` |

Hai nghĩa khác nhau, một tên file, và không chỗ nào đối chiếu. Chúng trùng khớp được
chỉ vì rebuild đánh id 0..N-1 đúng theo thứ tự khoá trong `index.json`.

**Chốt: canonical = LangChain FAISS**, bộ ba `index.faiss` + `index.pkl` +
`index.json`. Lý do chọn nó chứ không chọn legacy: đó đã là thứ đường ingest của ứng
dụng sinh ra, là thứ `USE_LC_VECTOR_STORE=1` (mặc định của `env_loader`) đọc, và
LangChain vốn đã là dependency. Chọn legacy thì phải sửa loader ở nhiều nơi và bỏ
`similarity_search_with_score`.

`rebuild.py` giờ ghi đúng bộ canonical. `chunks.sqlite` là file tuỳ chọn thật
(`index.json` đã có text inline). `index.pkl` KHÔNG tuỳ chọn.

### Ba lỗ mất dữ liệu bịt được cùng lúc

1. **Ingest đè mất index.** `append_chunks_to_lc_index` gọi `load_vectorstore()`,
   nhận `None`, rồi dựng vectorstore MỚI chỉ từ chunk đang thêm và `save_local` đè lên
   `index.faiss`. `load_vectorstore()` trả `None` cho BA lý do khác hẳn nhau: chưa có
   index (bình thường), thiếu `index.pkl`, và lệch danh tính. Hai lý do sau mà đi tiếp
   là mất sạch vector cũ trong khi `index.json` vẫn liệt kê chúng. Giờ: có file index
   trên đĩa mà không nạp được thì ném `IndexIdentityMismatch`.
2. **Hàng rào danh tính bị đường LC lách.** `append_to_index` rẽ sang
   `append_chunks_to_lc_index` TRƯỚC khi tới chỗ kiểm danh tính, nên hàng rào thêm ở
   33d9059 chỉ bảo vệ nhánh legacy. Giờ nhánh LC kiểm trước khi ghi, và
   `IndexIdentityMismatch` KHÔNG bị `except Exception` nuốt để rơi xuống legacy —
   rơi xuống đó thì `_load_index` thấy file không phải `IndexIDMap` và dựng một cái
   rỗng đè lên, đúng cái vừa ngăn theo đường khác.
3. **Thẩm định không chạm pickle.** `faiss.read_index` mở được `index.faiss` KHÔNG
   chứng minh artifact dùng được: pickle hỏng chỉ lộ ra lúc `FAISS.load_local` giải
   mã. Bản đầu dừng ở `read_index` nên một `index.pkl` hỏng đi lọt, được thăng cấp,
   rồi hỏng về sau. Giờ thẩm định NẠP THỬ bằng đúng loader production dùng, ở thư mục
   staging, trước khi thăng cấp.

### `SKIP_MODEL_LOAD` chặn nhầm — lần thứ BA

`hybrid.retrieve_faiss_only` mở đầu bằng `if os.getenv("SKIP_MODEL_LOAD") == "1":
return []`. Production chạy đúng cờ đó, nên kể cả khi bật FPT embedding và có index
hợp lệ, nửa FAISS của truy hồi lai vẫn biến mất — chỉ còn BM25, không một lỗi nào.
Đây là chỗ thứ ba mắc cùng lỗi (trước đó: `get_reranker`, `get_embeddings`). Luật:
cờ ấy nghĩa là "đừng nạp weight vào tiến trình này", KHÔNG phải "đừng dùng năng lực
này"; provider từ xa không nạp gì nên không bị nó áp.

### Tương thích ngược

Index legacy (thiếu `index.pkl`) KHÔNG bị xoá, KHÔNG bị tự chuyển đổi. Nó chỉ bị từ
chối ở hai chỗ cần canonical: `doc_artifact` không cho đẩy lên kho (đẩy một artifact
thiếu `index.pkl` là gài mìn cho mọi instance khôi phục nó), và ingest không cho ghi
đè lên nó. Muốn dùng tiếp thì dựng lại:
`python -m scripts.dung_lai_index_tu_postgres --dry-run`.

## Còn 6 chỗ `SKIP_MODEL_LOAD` chặn nhầm — CHƯA sửa, ngoài phạm vi (2026-09-04)

Quét cả kho sau khi mắc lỗi này lần thứ ba. Đường truy hồi đã sửa xong (`retrieve`,
`retrieve_scored`, `retrieve_faiss_only`, `retrieve_bm25_only`, `get_reranker`,
`get_embeddings`, `_skip_faiss_in_ci`). Sáu chỗ dưới đây **vẫn chặn theo cờ**, và mỗi
chỗ là một tính năng lặng lẽ suy giảm ở production dù chat FPT chạy tốt:

| Chỗ | Hậu quả khi `SKIP_MODEL_LOAD=1` |
|---|---|
| `services/summary/pipeline/summarize.py:125` | trả section rỗng + `missing`, tóm tắt luôn degraded |
| `services/summary/pipeline/synthesize.py:27` | không tổng hợp |
| `services/mindmap/pipeline/outline.py:32` | không dựng mục lục bằng LLM |
| `services/mindmap/pipeline/relations.py:28` | không sinh quan hệ giữa nhánh |
| `services/mindmap/pipeline/enrich.py:111` | không làm giàu nút |
| `domains/cache/llm_cache.py:354` | cache ngữ nghĩa tắt (chỗ này ĐÚNG — nó cần embedding) |

Năm chỗ đầu gọi `ask_ai`, tức chat — **không nạp weight nào**. Cờ ở đó nói về RAM
nhưng đang được đọc như "không có model nào để dùng". Production hiện chưa lộ ra vì
summary/mindmap còn tắc ở chỗ thiếu index; sửa xong index thì chúng vẫn degraded.

KHÔNG sửa trong phase định dạng index: đổi hành vi summary/mindmap là thay đổi ngữ
nghĩa của tính năng khác, cần phase riêng và bộ test riêng.

### Bảng chi tiết 6 chỗ còn lại (audit 2026-09-04, KHÔNG sửa)

| File:dòng | Hàm | Hành vi khi `SKIP_MODEL_LOAD=1` | Vì sao cờ chặn sai | Ảnh hưởng |
|---|---|---|---|---|
| `services/summary/pipeline/summarize.py:125` | `summarize_sections` | trả section rỗng + `missing["section:<title>"]` | gọi `ask_ai` (chat), không nạp weight nào | tóm tắt |
| `services/summary/pipeline/synthesize.py:27` | `synthesize` | trả `fallback, True` (degraded) | như trên | tóm tắt |
| `services/mindmap/pipeline/outline.py:32` | `build_outline` | trả `None`, skeleton giữ nguyên "single" | như trên | mindmap, study map |
| `services/mindmap/pipeline/relations.py:28` | `extract_relations` | trả `[], True` — không có quan hệ giữa nhánh | như trên | mindmap, study map |
| `services/mindmap/pipeline/enrich.py:111` | `enrich_branches` | trả skeleton chưa làm giàu | như trên | mindmap, study map |
| `app/domains/cache/llm_cache.py:354` | `judge_reuse` | trả `False` (không tái dùng cache biên) | **ĐÚNG** — judge cần embedding để so ngữ nghĩa | /query (chỉ giảm tỉ lệ trúng cache) |

Năm hàng đầu đều gọi `ask_ai`, tức CHAT — không nạp weight nào, và chat FPT đang chạy
tốt ở production. Chúng bị chặn bởi một cờ nói về RAM.

KHÔNG ảnh hưởng `/query`: đường sinh đáp án RAG đi qua `summary/qa_chain`, không qua
`services/summary/pipeline`.

Chưa lộ ra ở production vì summary/mindmap còn tắc ở chỗ thiếu index. Sửa xong index
thì chúng vẫn degraded — cần một phase riêng với bộ test riêng, vì đổi hành vi của
chúng là đổi ngữ nghĩa tính năng khác.

## (ĐÃ SỬA 2026-09-04) Bộ test chạy thẳng vào database PRODUCTION

Suốt nhiều tuần, mọi lượt `pytest` **cục bộ** đọc `DATABASE_URL` từ `BE/.env` và nối
vào database Supabase production. Fixture tạo user/tài liệu thật ở đó, và bước dọn dẹp
của conftest chạy `sa_delete(Document)` — **xoá cứng**.

**Vì sao không ai thấy:** `BE/.env` dùng cổng **6543**, production dùng **5432**. Hai
URL trông khác nhau. Chúng là **cùng một database** — Supabase mở nó ở cả hai cổng
(session pooler / transaction pooler). So chuỗi URL thì thấy khác; so host + tên
database thì giống hệt.

**Bằng chứng:** 8 user mới nhất trong database production đều là fixture pytest
(`search_o_*`, `owner_*`, `quiz_o_*`, `att_o_*`, `prac_o_*`, `gap_o_*`, `smap_o_*`),
tạo lúc 03:18–03:38 UTC ngày 2026-09-04 — đúng khoảng một lượt chạy suite đầy đủ. Hai
trong 11 tài liệu production (`cua nguoi khac.md`, `own (2).md`) là fixture của chính
lượt chạy ấy.

CI thì **không** dính: nó vốn đã dùng Postgres service container riêng.

**Cách sửa:** `app/db.database_url()` — điểm DUY NHẤT resolve URL, alembic cũng đi qua
đây — giờ đòi `TEST_DATABASE_URL` khi đang chạy dưới pytest và **KHÔNG rơi về**
`DATABASE_URL`. Thiếu nó thì ném `DatabaseNotConfigured` chứ không nối bừa.

Ba chi tiết đáng giữ:

1. **Nhận diện pytest qua `sys.modules`, không qua một cờ do conftest đặt.** Conftest
   chạy sau khi pytest đã import vài thứ, nên một cờ để lại cửa sổ mà một import sớm
   mở kết nối trước khi cờ kịp có.
2. **Danh tính đích chỉ gồm host + tên database.** Bỏ cổng (đó là cái đã che mắt) và
   bỏ cả user/mật khẩu — chúng nói AI kết nối, không nói kết nối tới ĐÂU. Bản đầu tôi
   đưa user vào và test bắt được ngay: hai tài khoản khác nhau trỏ cùng một database
   sẽ bị coi là hai đích, và hàng rào im lặng không nổ.
3. **CI không đặt `DATABASE_URL` ở mức job nữa** — chỉ đặt cho bước migration và bước
   smoke boot. Trong bước `pytest` không có gì để rơi về thì không có đường nào rơi.

Guard `pytest.skip` của 11 module test đổi sang đọc `TEST_DATABASE_URL`: không có
database test thì các test cần DB **skip**, không phải chạy vào production.

Dựng database test: `python -m scripts.setup_test_db` (script chỉ đọc
`TEST_DATABASE_URL`, không bao giờ lấy đích từ `DATABASE_URL`, và từ chối chạy nếu hai
biến trỏ cùng một database).

## Allowlist tường minh cho ngữ liệu vào index production (2026-09-04)

Luật DUY NHẤT: **không tài liệu nào vào index production trừ khi có bản ghi tường minh
với `classification = CONFIRMED_PRODUCTION` VÀ `eligible_for_index = true`.** Vắng mặt
không bao giờ là cho phép.

Vì sao allowlist chứ không phải blocklist: trong 11 tài liệu production, **5 tài liệu
(184/189 chunk — 97%) không phân loại được** bằng bằng chứng trực tiếp. Với tỉ lệ ấy,
danh sách chặn để lọt mọi thứ chưa nghĩ ra; danh sách cho phép chặn mọi thứ chưa nghĩ
ra. Đó là khác biệt giữa an toàn và may.

Nguồn: `BE/config/production_index_allowlist.json` — file trong kho mã, KHÔNG phải
bảng DB. Quyết định "tài liệu này được index" là quyết định của con người, cần review
như mã (pull request, git blame), và không cần migration chạm schema production.

**Phân loại ≠ được index.** `CONFIRMED_PRODUCTION` + `eligible_for_index=false` là
trạng thái hợp lệ. Mã không được coi "không phải test" là "an toàn để index".

**Chỗ đặt hàng rào:** trong `rebuild_index_tu_postgres`, lọc `ban_ghi` KỂ CẢ khi người
gọi truyền sẵn. Nếu lọc chỉ nằm ở `doc_chunks_tu_db` thì ai truyền danh sách của mình
sẽ lách được — mà lách được nghĩa là hàng rào không tồn tại. Không có sentinel "bỏ qua
kiểm tra": test phải khai allowlist tường minh, y như production.

**Trạng thái hôm nay:** 0 tài liệu eligible, 189 chunk bị chặn, 184 chunk mơ hồ.
`test_allowlist_that_KHONG_cho_phep_tai_lieu_nao` sẽ ĐỎ khi ai đó thêm mục eligible
đầu tiên — cố ý, để việc ấy được nhìn thấy chứ không lặng lẽ.

### Đường ingest KHÔNG đi qua allowlist — cố ý, đã cân nhắc

`store.append_to_index()` (upload → FAISS) vẫn index mọi tài liệu người dùng tải lên.
Đưa nó qua allowlist sẽ làm hỏng sản phẩm: người dùng upload xong không tìm được tài
liệu của chính mình. Allowlist chỉ quản đường **dựng lại hàng loạt từ Postgres** —
nơi một lần chạy quét toàn bộ kho và biến mọi thứ có sẵn thành vector.

### Bằng chứng phân loại (mẫu để lần sau làm theo)

Chỉ hai tài liệu có bằng chứng TRỰC TIẾP TRONG MÃ:
`tests/test_search_api.py:122` sinh `search_o_{uuid4().hex[:8]}@example.com`, và
`tests/test_source_ownership.py:98` sinh `owner_{uuid4().hex[:8]}@example.com` — khớp
đúng hai chủ sở hữu, với dấu thời gian nằm trong lượt chạy suite 03:18–03:38 UTC.

Email chứa chữ "test"/"demo", tên file trông chính đáng, hay nội dung trông như tài
liệu thật đều **không** phải bằng chứng, và không được dùng để phân loại.

---

## Không hàng nào trong "DB production" do production nạp (2026-09-04)

Điều tra nguồn gốc 5 tài liệu AMBIGUOUS, chỉ đọc, không sửa dữ liệu. Trường quyết định
không nằm ở email, tên file hay nội dung mà ở `documents.metadata_json->>'input_path'`:

```
9/11 hàng:  e:\memvid_NCKH\...\BE\input_docs\<tên file>
2/11 hàng:  C:\Users\...\Temp\pytest-of-...\data_dir0\input_docs\<tên file>
```

Ổ `E:` là máy trạm Windows. Render chạy Linux, không có ổ `E:`. Nên **cả 11 hàng đều do
máy dev nạp, không hàng nào do service production nạp** — `CONFIRMED_PRODUCTION` bị loại
bằng bằng chứng ngược, chứ không phải vì thiếu bằng chứng.

Trường này tin được vì **server ghi, không phải client gửi**: `main.py:1880` truyền
`input_path=save_path`, mà `save_path = _safe_save_path(filename)` chạy `os.path.basename`
rồi fold `[<>:"/\|?*]` trước khi `os.path.join(INPUT_DIR, ...)`. Client không có cách nào
chèn `e:\...\` vào đó.

Hai chuỗi nhân quả đầy đủ tìm được:

| tài liệu | lệnh gây ra nó |
|---|---|
| `thu-don-tam-f3633a.html` | commit `56a276f` ghi nguyên văn "Smoke thật: upload .html mới -> input_docs có 1 file -> ingest completed"; hàng này là .html duy nhất tạo 18:37:44 +07, **2 phút trước** commit; tên = chủ đề commit |
| 4 tài liệu `smoke+11ffbb29` | commit `d3d5eb8` "9 định dạng tài liệu mới" (11:49 +07); 4 upload .pptx/.xlsx/.html/.epub lúc 12:22 +07 cùng ngày |

Cùng commit `56a276f` còn ghi `don_input_docs.py` "Đã chạy: **9/9 file** đối chiếu được" —
đúng bằng 9 tài liệu có trong DB lúc đó, tức `input_docs/` của máy dev khớp 1:1 với kho.

**4 hàng vẫn AMBIGUOUS.** Loại được "dữ liệu người dùng thật" KHÔNG đồng nghĩa chứng minh
được "do test/smoke sinh ra". `Day08- RAG Pipeline.docx` là ca sát nhất mà vẫn không đủ:
commit `7683e3b` gọi tên nó với đúng 18 chunk, và `knowledge_maps` có hàng probe
`7bf18385-…` mà plan vòng 3 tự nhận "do tao sinh ra lúc dò lỗi" — nhưng tất cả đều diễn ra
**sau** lượt upload, nên chỉ chứng minh nó ĐƯỢC DÙNG để đo, không chứng minh lượt upload.

---

## CHƯA XÁC ĐỊNH: Render production đang trỏ vào database nào (2026-09-04)

`DATABASE_URL` khai `sync: false` trong `render.yaml`, tức chỉ tồn tại trong dashboard
Render. Không API đọc nào của Render trả về giá trị biến môi trường, nên **không đọc
được từ đây**. Đo gián tiếp cho hai kết quả NGƯỢC NHAU, và cả hai đều chắc:

**Từng là database dev — ít nhất tới 2026-09-03 ~13:33 UTC.** Hai lượt đăng ký khớp
đến từng giây, từ hai thiết bị khác nhau:

| log production | `users.created_at` trong DB dev |
|---|---|
| `09:20:14.546Z POST /auth/register 201` (Chrome/Windows) | `levuanhhihihi@gmail.com` `09:20:14.266Z` |
| `13:33:01.968Z POST /auth/register 201` (Android/Zalo) | `sunny@gmail.com` `13:33:01.696Z` |

Hàng nằm trước dòng log ~0,27 s — đúng thứ tự insert rồi mới trả lời.

**Không còn là database đó từ 2026-09-03 ~17:17 UTC.** Sáu lượt `POST /auth/register`
trả `201` trong khoảng 17:17–17:23 (`fpt-smoke-<hex>@example.com`,
`verify-<hex>@example.com`, do script smoke của chính tôi gọi). `users_store.create_user`
KHÔNG có store dự phòng — `201` nghĩa là một hàng Postgres đã commit. Trong DB dev:
`SELECT count(*) FROM users WHERE email LIKE 'verify-%'` = **0**, và không mã nào trong
kho hay trong script smoke xoá user. Giữa hai mốc có một deploy `trigger: api` lúc
`2026-09-03T17:06:52`.

Alembic CHƯA BAO GIỜ in dòng `Running upgrade` trên bất kỳ build Render nào, kể cả build
đầu tiên — nên database mà production nói chuyện đã ở head trước khi Render kết nối lần
đầu. Điều đó loại giả thuyết "trỏ sang một Supabase project trống mới tạo".

**Không đoán tiếp.** Bước tiếp theo phải do người làm: mở dashboard Render, đọc host và
tên database của `DATABASE_URL`, ghi vào `docs/deployment/database-boundary.md`. Cách duy
nhất để máy tự trả lời là gọi `/auth/register` với một email đã có — trả 409 nếu chung DB,
nhưng trả 201 và TẠO một hàng nếu khác DB. Đó là ghi vào production, nên không làm.

## Hostname pooler của Supabase KHÔNG phân biệt được project (2026-09-04)

Mọi project Supabase cùng vùng dùng chung một hostname pooler
(`aws-0-<region>.pooler.supabase.com`) và cùng tên database `postgres`. Thứ chọn project
nằm trong USERNAME: `postgres.<project_ref>`.

`app/db._danh_tinh_dich()` cố ý bỏ username, nên nó coi **hai project Supabase khác nhau
là cùng một đích**. Hệ quả: dùng một project Supabase riêng làm `TEST_DATABASE_URL` sẽ bị
chặn. Đó là phía an toàn của sai số — chặn nhầm thì mất công, cho qua nhầm thì mất dữ liệu.

**Không được "sửa" bằng cách đưa username vào danh tính.** Làm thế là mở lại đúng cái lỗ
hai tài khoản cùng trỏ một database bị coi là hai đích — chính là lỗ đã để pytest xoá cứng
dữ liệu suốt nhiều tuần. Muốn DB test riêng thì dùng Postgres cục bộ hoặc container CI
(`scripts/setup_test_db.py`).

Regression: `test_db_isolation.py::test_hai_du_an_supabase_khac_nhau_bi_coi_la_MOT_dich`.

---

## (SỬA LẠI KẾT LUẬN 2026-09-04) Render production DÙNG CHUNG database với máy dev

Mục "CHƯA XÁC ĐỊNH: Render production đang trỏ vào database nào" ở trên kết luận sai ở
nửa sau. Người dùng đã mở dashboard Render đọc `DATABASE_URL`: host, cổng, tên database và
project ref của Supabase **trùng khớp hoàn toàn** với `DATABASE_URL` của máy dev.

```
host      aws-0-ap-northeast-2.pooler.supabase.com
port      5432          (BE/.env dùng 6543 — pooler còn lại của CÙNG database)
database  postgres
project   cùng project ref với dev (đối chiếu bằng so sánh, không in ra)
```

**Chỉ có một database.** Render production, app cục bộ, và — cho tới `3058272` — cả bộ
pytest đều ghi vào đó.

### Lập luận sai ở chỗ nào

Tôi suy ra "production không còn ghi vào DB này" từ chỗ sáu lượt `POST /auth/register`
trả `201` lúc 17:17–17:23 UTC ngày 2026-09-03 mà không có hàng `users` nào khớp.

Sai vì **vắng mặt không chứng minh được gì trong database này — hàng ở đây bị xoá cứng
thường xuyên.** Đo lại, chỉ đọc:

```
document_id riêng biệt từng xuất hiện trong jobs   1401
jobs còn trỏ tới một tài liệu còn tồn tại             4
documents hiện có                                    11
document_chunks mồ côi                                0
```

Khoảng 1.397 tài liệu đã được tạo rồi xoá cứng trong vòng đời DB này — bộ pytest chạy
thẳng vào đó suốt nhiều tuần. Một hàng biến mất là trạng thái BÌNH THƯỜNG ở đây, không
phải tín hiệu.

Hai lượt đăng ký khớp đến từng giây (09:20:14 và 13:33:01) vẫn đứng vững — chúng là bằng
chứng KHẲNG ĐỊNH. Chỉ suy luận PHỦ ĐỊNH là sai.

**Quy tắc rút ra:** trong một kho dữ liệu có xoá cứng, chỉ suy luận từ cái CÓ MẶT. Muốn
dùng cái vắng mặt làm bằng chứng thì phải chứng minh trước rằng kho đó không xoá.

### Ngữ liệu production, kiểm kê 2026-09-04

`users 24 · documents 11 · document_chunks 189` (completed 8, processing 2, failed 1;
1 tài liệu 0 chunk). Cả 11 vẫn `eligible_for_index=false`. Không tài liệu nào do service
production nạp — xem mục "Không hàng nào trong 'DB production' do production nạp".
Chi tiết bảng ở `docs/deployment/database-boundary.md`.

---

## `ingest_origin`: điều kiện thứ ba để một tài liệu vào index (2026-09-04)

Bốn manh mối từng dùng để đoán nguồn gốc tài liệu đều hỏng theo một kiểu khác nhau:

| manh mối | hỏng ở đâu |
|---|---|
| tên file, email chủ sở hữu | người dùng đặt — `demo@local.test` có thể là người thật |
| `metadata_json.input_path` | server ghi nên tin được, nhưng trả lời "chạy trên MÁY nào", không phải "với VAI TRÒ gì". Container Linux của CI và của production cho đường dẫn giống hệt |
| dấu thời gian | nói "gần nhau", không nói "vì nhau" |
| hàng còn hay mất | vô nghĩa ở kho này — ~1.397 tài liệu đã bị xoá cứng |

Nên thêm `metadata_json.ingest_origin`, ghi MỘT lần lúc tạo hàng, bởi chính tiến trình
đang chạy: `production` | `test` | `local`.

**Client không chạm được.** `repository.create()` KHÔNG có tham số nhận nguồn — nó tự gọi
`provenance.nguon_ingest()`. Không có tham số thì không route nào chuyền được giá trị từ
request vào. Regression: `test_route_upload_KHONG_chuyen_gi_ve_nguon_xuong_repository`
bắn một request mang nhãn giả ở form field, JSON, header và query string cùng lúc rồi
bắt lấy kwargs thật mà route truyền xuống.

**pytest thắng cấu hình.** Thứ tự kiểm trong `nguon_ingest()` không đổi được: cờ pytest
trước, `INGEST_ORIGIN` sau. Một biến còn sót trong shell hay một `.env` bê nhầm từ
production về sẽ khiến mọi tài liệu do bộ test sinh ra mang nhãn production — mà nhãn đó
là thứ duy nhất cho phép một tài liệu vào index.

**Mặc định đóng.** Thiếu biến, biến rỗng, sai chính tả (`prod`, `producton`) → `local`.
Không đoán hộ lỗi gõ: đoán hộ là cách một tài liệu thử nghiệm lọt vào index production.

`allowlist.duoc_index()` giờ đòi BA điều kiện, là VÀ:

```
classification == CONFIRMED_PRODUCTION   (con người quyết, ghi trong file)
eligible_for_index is True               (con người quyết, ghi trong file)
ingest_origin == "production"            (MÁY ghi lúc tạo hàng)
```

Hai điều kiện đầu nằm trong một file người ta sửa được; điều kiện thứ ba thì không. Người
viết sai file thì hàng rào vẫn đứng.

Nguồn gốc đi cùng chunk từ `doc_chunks_tu_db` xuống tận `loc_ban_ghi`, KHÔNG tra DB lại ở
tầng lọc: tra hai lần là hai lần có thể lệch, mà lệch về phía nào cũng là một tài liệu
vào nhầm index.

**11 tài liệu hiện có đều không mang nhãn** (tạo trước khi có trường này) nên vẫn bị chặn.
KHÔNG được UPDATE chúng để gắn nhãn — đó là ngụy tạo bằng chứng, không phải sửa dữ liệu.
Regression: `test_11_tai_lieu_hien_tai_van_KHONG_the_vao_index`.

## `/api/config/status`: production tự khai cấu hình đang chạy (2026-09-04)

Suốt hai phase kiểm toán, câu hỏi "production ĐANG chạy cấu hình gì" chỉ trả lời được
bằng suy đoán: `render.yaml` khai `sync: false` cho mọi biến nhạy cảm, và không API đọc
nào của Render trả về giá trị biến môi trường. Một lần suy đoán sai đã dẫn tới kết luận
ngược hẳn về việc production dùng database nào (xem mục "SỬA LẠI KẾT LUẬN").

Rẻ hơn nhiều là để chính tiến trình đó tự khai. `GET /api/config/status`, không xác thực,
trả TÊN và CỜ:

```
ingest_origin · llm_providers · embedding{enabled,provider,model,strategy}
rerank{enabled,backend} · vision{available,model} · index_persistence_enabled
skip_model_load · fpt_api_key_present
```

**Không bao giờ giá trị bí mật.** Khoá API chỉ báo có/không — cùng quy ước với
`fpt_api_key()`. Regression `test_config_status_KHONG_lo_gia_tri_khoa` đặt một khoá giả
vào env rồi khẳng định nó không xuất hiện ở bất kỳ đâu trong body.

Không xác thực có chủ đích: nếu phải có token thì phải tạo user để dùng, mà tạo user là
ghi vào production — đúng thứ mà endpoint này sinh ra để khỏi phải làm. Bề mặt lộ ra
tương đương `/api/vision/status` vốn đã không xác thực.

`tests/snapshots/url_map.json` +1 rule (83). Đó là điểm chính của ảnh chụp đó: một route
mới phải hiện ra trong code review.

---

## Tài liệu production ĐẦU TIÊN — và ba thứ chặn ở mắt xích embedding (2026-09-04)

Nạp qua đường thật: `POST /auth/register` → `POST /upload-file` tới
`studymap-api-keq6.onrender.com`. Không pytest, không script ghi thẳng DB, không seed.

```
document_id   7a70a7d0-a678-4fcb-b983-9df66b49cbba
filename      production-embedding-smoke-2026-09-04.txt
ingest_origin production          <- server ghi, client không đặt được
input_path    /tmp/studymap/input_docs/...   <- POSIX của Render, không phải ổ E:
status        completed · 3 chunk (index 0..2) · 2.806 B / 2.220 ký tự
```

Allowlist: `CONFIRMED_PRODUCTION` + `eligible_for_index=true`. Kiểm kê ra đúng
**1 tài liệu / 3 chunk eligible**, 10 tài liệu / 189 chunk vẫn blocked.

### 1. Xem trước của rebuild nói SAI quy mô — đã sửa

`--dry-run` in tổng số chunk đọc từ DB (192) trong khi hàng rào allowlist nằm bên trong
`rebuild_index_tu_postgres`, tức việc thật chỉ embed 3. Sai theo hướng nguy hiểm nhất:
người đọc tưởng sắp trả tiền cho 192 lượt gọi, hoặc tệ hơn, tưởng 189 chunk cũ sắp vào
index. Nay dry-run áp allowlist trước khi in:

```
Qua allowlist : 1 tài liệu / 3 chunk SẼ được embed
Bị chặn       : 10 tài liệu / 189 chunk
  + 7a70a7d0-…  3 chunk
```

Và `--thuc-hien` với danh sách rỗng thì dừng hẳn thay vì đi tiếp vào `rebuild`.

### 2. `document_chunks.embedding_model` ghi NHÃN CẤU HÌNH, không phải model đã dùng

Chunk mới ghi `sentence-transformers/all-MiniLM-L6-v2` trong khi production embed bằng
FPT `Vietnamese_Embedding`. Nguồn: `ingest_graph.py:235` lấy `s_cfg.embedding_model_name`
— tức `EMBEDDING_MODEL_NAME` env hoặc hằng mặc định, **không hỏi** đối tượng embeddings
thật đang dùng. `embedding_dim` để trống.

Không sửa ở phase này (đổi hành vi ingest cần bộ test riêng), nhưng phải biết: cột đó
KHÔNG dùng để nhận diện không gian vector được. Danh tính thật nằm ở `index.json`, do
`embedding_identity()` ghi.

### 3. DỪNG ở mắt xích embedding: máy dev không có khoá FPT

`FPT_AI_API_KEY` chỉ tồn tại trên Render (đặt làm secret env var, cố ý không nằm trong
kho mã và không có trong `.env` nào cục bộ). Nên **không dựng được index FPT từ máy này**:

```
Danh tính embedding: {'embedding_provider': 'local', 'embedding_model_name': 'BAAI/bge-m3',
                      'embedding_strategy': 'mean_late'}
Lưu ý: FPT embedding CHƯA bật — index sẽ mang danh tính model cục bộ.
```

Hàng rào hoạt động đúng: thiếu khoá thì `fpt_embedding_enabled()` False và script nói
thẳng rằng index sẽ mang danh tính sai. Dựng tiếp lúc này là tạo một index `bge-m3` rồi
gọi nó là index production — đúng loại nhầm mà cả chuỗi phase này sinh ra để chặn.

### 4. Retrieval production không kiểm được vì đĩa phù du + phạm vi quyền

Ingest production có dựng FAISS trong `/tmp` (chunk được gán `embedding_id` 0..2,
`can_query=true`). Nhưng instance restart lúc 12:4x (502 rồi lên lại) là `/tmp` sạch.
Thêm nữa `/query` lọc theo quyền sở hữu, nên một tài khoản khác hỏi tài liệu này nhận
`403 forbidden_source` — đúng thiết kế.

Muốn kiểm retrieval trên production thì phải có `INDEX_PERSISTENCE_ENABLED` + khôi phục
lúc khởi động. Chưa bật, và bật nó là quyết định riêng.

---

## Danh tính embedding của chunk lấy từ CẤU HÌNH, không phải provider thật (2026-09-04)

Tài liệu production đầu tiên embed bằng FPT `Vietnamese_Embedding`, còn
`document_chunks.embedding_model` ghi `sentence-transformers/all-MiniLM-L6-v2`.

Không ai nói dối. `ingest_graph._persist_sections_and_chunks` lấy nhãn từ
`shared.config.embedding_model_name` — tức biến `EMBEDDING_MODEL_NAME`, thứ NGƯỜI TA
ĐẶT — thay vì hỏi đối tượng mà `get_embeddings()` thật sự trả về. Biến đó chưa ai đặt
nên rơi về mặc định, và mặc định là một model không hề tham gia.

Một cột nói sai model còn tệ hơn cột trống: cột trống thì người đọc đi tìm, cột sai thì
người đọc tin.

**Sửa:** node hỏi `llm_factory.embedding_identity()` — cùng hàm mà `index.json` dùng.
Ghi `embedding_model` từ đó, và ghi cả bộ ba vào `document_chunks.metadata_json`:

```
metadata_json.embedding_identity = {embedding_provider, embedding_model_name,
                                    embedding_strategy}
```

Ba khoá này ĐÚNG BẰNG `store.INDEX_IDENTITY_KEYS`, để chunk và index so được với nhau.
Không migration: cột `metadata_json` đã có sẵn. Không hard-code provider nào trong
`ingest_graph` — hàm kia tự khai. Không thêm lượt gọi embedding nào chỉ để điền nhãn:
với provider từ xa đó là tiền thật.

`embedding_dim` giữ nguyên cách cũ (chỉ có khi late chunking đã sinh vector). Số chiều
KHÔNG BAO GIỜ đủ để nhận diện không gian vector — bge-m3 và Vietnamese_Embedding đều
1024, đó là cả lý do `check_index_identity` tồn tại.

### KHÔNG đụng `embedding_id` — và vì sao

Kế hoạch ban đầu của phase nói `ingest_graph` lấy `EMBEDDING_MODEL_NAME` để ghi
`embedding_id`. Không phải. `embedding_id` là **id hàng FAISS** dạng chuỗi số:

| | |
|---|---|
| ghi | `ingest_graph` (`faiss_ids` từ lượt append) và `repository.set_chunk_embedding_id` (sau khi rebuild thăng cấp) |
| đọc | `repository.lookup_by_embedding_ids` → `retrieval/search.py:65` |
| vai trò | khoá tra ngược FAISS hit → chunk, có index Postgres `ix_document_chunks_embedding_id` |

Nhồi provider/model/strategy vào đó sẽ phá truy hồi ở mọi lượt hit và làm mồ côi 192
hàng đang có. Danh tính đi vào `metadata_json`; `embedding_id` giữ nguyên vai trò con trỏ.

Không backfill 189 chunk cũ, không sửa 3 chunk production. Nhãn cũ sai vẫn nằm đó — sửa
nó là ngụy tạo dữ liệu; chỗ đúng để sửa là lần ingest sau.

Regression: `tests/test_chunk_embedding_identity.py` (8 test). Đã kiểm ngược: 5/8 đỏ
trên mã cũ.

---

## Ngữ liệu production SẠCH đầu tiên — và vì sao tài liệu production cũ bị thu hồi quyền index (2026-09-04)

`f01ac8c1-830e-45e1-a802-7713c20982c3` · `prod-fpt-embedding-smoke-2026-09-04.txt` ·
3 chunk · nạp qua `POST /upload-file` tới studymap-api-keq6.onrender.com, SAU commit
`373f388`.

Đây là bằng chứng chạy thật của fix danh tính chunk. Cả 3 chunk mang:

```
metadata_json.embedding_identity = {embedding_provider: fpt,
                                    embedding_model_name: Vietnamese_Embedding,
                                    embedding_strategy: api_pooled}
embedding_model = Vietnamese_Embedding      (trước fix: all-MiniLM-L6-v2)
embedding_id    = '0','1','2'               (vẫn là con trỏ hàng FAISS, không đổi vai trò)
ingest_origin   = production
input_path      = /tmp/studymap/input_docs/...   POSIX của Render
```

### Tài liệu production ĐẦU TIÊN (`7a70a7d0-…`) bị THU HỒI quyền index

`eligible_for_index` true → **false**. Phân loại GIỮ NGUYÊN `CONFIRMED_PRODUCTION` —
nguồn gốc là sự thật lịch sử, không thu hồi được; thứ thu hồi được là quyền vào index.

Lý do là kỹ thuật, không phải hành chính: 3 chunk của nó ingest TRƯỚC `373f388` nên
`embedding_identity` NULL và `embedding_model` ghi nhãn sai. Đưa chunk không rõ danh
tính không gian vector vào một index FPT là đúng thứ `check_index_identity` sinh ra để
chặn. Và vì cấm backfill (ngụy tạo dữ liệu), danh tính ấy **không bao giờ xác lập lại
được** cho ba hàng đó — muốn nội dung ấy vào index thì phải upload lại qua production.

Bài học vận hành: một hàng dữ liệu tạo ra trước khi hàng rào tồn tại thì vĩnh viễn
không qua được hàng rào ấy, trừ khi tạo lại. Đó là cái giá của việc không backfill, và
nó rẻ hơn cái giá của việc tin một nhãn do người sau điền hộ.

### Trạng thái allowlist

```
ELIGIBLE_DOCUMENTS 1   ELIGIBLE_CHUNKS 3     (chỉ f01ac8c1-…)
BLOCKED_DOCUMENTS 11   BLOCKED_CHUNKS 192
KHÔNG CÓ BẢN GHI   0
```

Dry-run rebuild in đúng `1 tài liệu / 3 chunk SẼ được embed`, chặn 11 tài liệu / 192 chunk.

### Vẫn DỪNG ở embedding

`FPT_AI_API_KEY` chưa có ở máy dev (`.env`, `BE/.env`, shell: absent) nên không dựng
được index FPT cục bộ. Production thì có khoá và đã embed 3 chunk này lúc ingest, nhưng
index đó nằm trên `/tmp` phù du và không có đường nào lấy ra.

---

## Index FPT production ĐẦU TIÊN — dựng, thẩm định, lưu bền, khôi phục (2026-09-04)

Chuỗi chạy thật, từ ngữ liệu `f01ac8c1-…` (3 chunk, danh tính đúng ngay từ ingest):

```
Kết quả rebuild: promoted True · chunks 3 · dim 1024 · embedding_id_da_ghi 3
                 danh_tinh {fpt, Vietnamese_Embedding, api_pooled}
                 allowlist chặn 192/195 chunk
index.json v1.2  num_chunks 3 · embedding_dim 1024 · vectors_normalized true
FAISS            ntotal 3 · d 1024 · load_local OK · chuẩn L2 = 1.0 · không NaN/Inf
không lẫn        bge-m3 / mean_late / MiniLM / FakeEmbeddings — cả 4 đều vắng
Supabase         index/fpt__Vietnamese_Embedding__api_pooled/
                   current.json  -> version 20260904_215256_8db1b12f8508
                   <version>/{index.faiss,index.pkl,index.json,manifest.json}
                 sha256 remote khớp bytes 3/3 · không credential trong metadata
restore          vào thư mục tạm cô lập: 3 file, identity khớp, ntotal 3, dim 1024
index cũ         BE/index sha256 4/4 KHỚP — không đụng, không append
```

Index mới dựng ở thư mục RIÊNG (`BE/index_production_fpt`), không thăng cấp đè lên
`BE/index` cũ. Đó là cách duy nhất chắc chắn không append vector FPT vào index bge-m3.

### `embedding_id` VA CHẠM khi hai index cùng tồn tại — CHƯA SỬA

`embedding_id` là vị trí hàng FAISS, chỉ duy nhất TRONG MỘT index. Nhưng nó nằm ở một
cột toàn cục và `lookup_by_embedding_ids` tra toàn cục. Sau khi dựng index FPT:

```
emb='0' -> 3 hàng: 2-day24-ragas-guardrails.pdf | prod-fpt-…txt | production-…txt
emb='1' -> 3 hàng   (như trên)
emb='2' -> 3 hàng
tổng embedding_id bị trùng: 3 / 195 hàng có embedding_id
```

`lookup_by_embedding_ids` trả `dict` khoá theo `embedding_id`, nên mỗi khoá chỉ MỘT hàng
sống sót — và truy vấn không có `ORDER BY`, tức hàng nào thắng là **không xác định**.
Văn bản hiển thị lấy từ FAISS (đúng), còn `document_id`/`title`/`chunk_id` lấy từ đây
(có thể sai) → trích dẫn trỏ nhầm tài liệu.

Đo thật hôm nay: cả 3 khoá ra ĐÚNG tài liệu mới. Đó là may, không phải đảm bảo.

Ở production `AUTH_PROTECT_APP_APIS=true` nên `user_id` lọc bớt (ba tài liệu khác chủ),
nhưng chế độ mở truyền `user_id=None` thì không còn gì đỡ.

Kho mã đã biết vấn đề này: `repository.clear_chunk_embedding_ids` có docstring "dùng khi
index bị vứt đi — để `embedding_id` trỏ vào một index không còn tồn tại thì
`lookup_by_embedding_ids` trả về chunk cho những hit không có thật". Nhưng rebuild hiện
chỉ GHI id cho chunk được index, không XOÁ id của chunk bị loại.

KHÔNG sửa ở phase này: xoá `embedding_id` của 192 chunk cũ là ghi vào dữ liệu cũ, mà
phase này cấm. Cần một phase riêng, và lựa chọn đúng có lẽ là dọn trong chính vòng đời
rebuild (thăng cấp xong thì mọi chunk ngoài index mới phải mất `embedding_id`).

## Supabase Storage CHƯA cấu hình ở production — bản gốc người dùng nằm trên đĩa phù du (2026-09-04)

Bật `INDEX_PERSISTENCE_ENABLED=1` xong, log khởi động Render nói:

```
[index_persistence] restore skipped: not configured
                    (Kho object chưa cấu hình (thiếu SUPABASE_URL / SUPABASE_SECRET_KEY).)
```

Đo tiếp trong DB thì lộ ra hậu quả lớn hơn nhiều so với chuyện index:

```
production-embedding-smoke-2026-09-04.txt
  file_path  = /tmp/studymap/input_docs/...
  input_path = /tmp/studymap/input_docs/...      -> BẰNG NHAU
prod-fpt-embedding-smoke-2026-09-04.txt          -> BẰNG NHAU
```

`_ingest_uploaded_file` đẩy bản gốc lên bucket rồi mới ghi `file_path`; đẩy hỏng thì nó
`except` và giữ đường local (`⚠️ [Storage] Không đẩy được file lên bucket, dùng bản local`).
Hai giá trị bằng nhau nghĩa là **mọi lượt upload production đều rơi vào nhánh dự phòng**.

Hệ quả:

1. **Bản gốc người dùng tải lên biến mất sau mỗi lần khởi động lại** — `/tmp` của Render
   free bị xoá sạch. Hàng `documents` còn, file thì không. `/api/documents/<id>/file` sẽ
   trỏ vào đường dẫn chết.
2. Index không khôi phục được lúc boot, nên `/query` trả "Không tìm thấy dữ liệu phù hợp"
   dù index đã nằm sẵn trên Supabase.

`render.yaml` khai `SUPABASE_URL` và `SUPABASE_SECRET_KEY` là `sync: false` — Render hỏi
lúc tạo blueprint. Rõ ràng chúng chưa từng được điền, hoặc đã bị xoá.

Vì sao im lặng lâu thế: fail-open ở nhánh upload là CỐ Ý (mất bucket thì đừng chặn người
dùng), nhưng nó chỉ `print` một dòng cảnh báo rồi đi tiếp. Không có gì ở tầng cấu hình
nhìn ra được. Nay `/api/config/status` khai thẳng `supabase_storage_configured`.

**Sửa: điền hai biến đó trong dashboard Render.** Không phải việc của mã.

---

## Ingest production nay TỪ CHỐI khi kho object chưa sẵn sàng (2026-09-04)

Trước đây `_ingest_uploaded_file` có hai đường im lặng đưa tài liệu production về `/tmp`:

```python
stored_path = save_path
if _storage.is_configured():        # False -> đi thẳng qua, KHÔNG một dòng cảnh báo
    try:
        ...
    except Exception as exc:        # hỏng -> chỉ print, vẫn trả 200
        print("⚠️ [Storage] ... dùng bản local")
```

Nhánh `False` là nhánh đã chạy ở production suốt: cả hai tài liệu đều có
`file_path == input_path == /tmp/studymap/input_docs/...`. Render free xoá sạch `/tmp`
mỗi lần khởi động lại, nên tài liệu `completed` mà bản gốc chỉ nằm đó là tài liệu **sẽ
mất** — chỉ chưa ai biết. Hàng `documents` còn, file thì không, và
`GET /api/documents/<id>/file` trỏ vào đường dẫn chết.

Nay tiến trình mang nhãn `ingest_origin=production` ném `DurableStorageRequired` → HTTP
**503** (hạ tầng chưa sẵn sàng, không phải request sai), kèm gợi ý kiểm
`SUPABASE_URL`/`SUPABASE_SECRET_KEY` và trỏ tới `GET /api/config/status`. Ném TRƯỚC
`_docs.create` nên không để lại hàng `documents` ma, và dọn luôn file tạm.

Dev/test **giữ nguyên** fallback: ở đó bản local chính là kho lưu. Siết cả hai môi
trường là phá mọi lượt chạy không có Supabase. Cùng một hàm `provenance.nguon_ingest()`
quyết định, nên không có cờ thứ hai để lệch nhau.

Regression: `tests/test_storage_durability.py` (14 test). Kiểm ngược: 3/14 đỏ trên mã cũ
— đúng ba ca fail-closed.

### Khoá lưu trữ đã đúng sẵn, không cần đổi

`storage.object_path` lấy `PurePosixPath(name).name` sau khi đổi `\` thành `/`, rồi fold
mọi ký tự ngoài `[A-Za-z0-9._-]`. Nên khoá luôn có dạng `<user>/<doc>/<file>`, không mang
đường tuyệt đối, không mang ổ đĩa Windows, không traversal được. Không đổi schema, không
đổi format khoá.

`file_path` = khoá object (bền); `input_path` = đường tạm để `_don_file_tam` dọn. Hai vai
trò khác nhau, giữ nguyên cả hai.

## CHƯA SỬA — `embedding_id` va chạm (ghi cho phase sau, 2026-09-04)

Đã đo, KHÔNG đụng trong phase này:

```
emb='0' -> 3 hàng ở 3 tài liệu khác nhau
emb='1' -> 3 hàng
emb='2' -> 3 hàng
```

`embedding_id` là vị trí hàng FAISS — chỉ duy nhất TRONG MỘT index. Nhưng nó nằm ở cột
toàn cục và `lookup_by_embedding_ids` tra toàn cục, trả `dict` khoá theo `embedding_id`,
nên mỗi khoá chỉ MỘT hàng sống sót. Truy vấn không có `ORDER BY` → hàng nào thắng là
**không xác định**. Hôm nay ra đúng cả ba; đó là may, không phải đảm bảo.

Kho mã đã biết: `repository.clear_chunk_embedding_ids` có docstring đúng cho việc này,
nhưng rebuild chỉ GHI id cho chunk được index, không XOÁ id của chunk bị loại.

Không xoá, không viết lại hàng cũ, không migration, không đổi format trong phase này.

---

## Bản gốc production đã BỀN — và mắt xích tiếp theo đứt ở khoá FPT (2026-09-04)

Sau khi điền `SUPABASE_URL` + `SUPABASE_SECRET_KEY` trên Render:

```
/api/config/status  supabase_storage_configured true · index_persistence_enabled true
```

**Bản gốc bền — ĐẠT.** Tài liệu production mới `873ea272-7c91-4d25-81b2-c8df95e7362d`:

```
file_path   bb9b3690-…/873ea272-…/prod-storage-durable-2026-09-04.txt   ← khoá object
input_path  /tmp/studymap/input_docs/…                                  ← chỉ là bản tạm
object trong bucket `documents`: tồn tại · 2.809 byte · sha256 khớp bản gốc từng byte
signed_url cấp được
```

Lần đầu một tài liệu production có định danh lưu trữ bền. Trước đó `file_path` luôn bằng
`input_path`, tức bản gốc chết theo `/tmp` ở lần khởi động kế tiếp.

**Khôi phục index lúc khởi động — ĐẠT.** Log Render:

```
[index_persistence] restore started   slug=fpt__Vietnamese_Embedding__api_pooled
[index_persistence] restore completed slug=… version=20260904_215256_8db1b12f8508
                    files=3 elapsed=3.49s
```

Không còn `restore skipped: not configured`. Đáng chú ý: khôi phục KHÔNG cần khoá FPT hợp
lệ — nó chỉ cần tên danh tính để dựng slug, còn artifact thì tải thẳng về.

### Đứt ở mắt xích D: khoá FPT trên Render không hợp lệ

```
ingest tài liệu mới -> status=failed
  FPT embeddings HTTP 401: {"code":401,"description":"Invalid API Key"}
/query trên tài liệu đã có trong index -> cùng lỗi 401
```

Phân lập theo đúng sáu mắt xích:

| | mắt xích | kết quả |
|---|---|---|
| A | bản gốc lên kho object | **ĐẠT** — object tồn tại, sha256 khớp |
| B | khôi phục index | **ĐẠT** — restore completed, 3 file |
| C | phân quyền | **ĐẠT** — login 200, không `403 forbidden_source`, `/query` nhận 202 |
| D | embedding câu hỏi | **HỎNG** — FPT 401 Invalid API Key |
| E | ánh xạ truy hồi | chưa tới |
| F | sinh câu trả lời | chưa tới |

Một nguyên nhân gốc duy nhất, ở tầng cấu hình, không phải mã.

### Thông báo lỗi cho người dùng CHẨN ĐOÁN SAI — chưa sửa

Với lỗi 401, payload trả về người dùng là:

> "Chỉ mục tài liệu đang không tương thích với embedding model hiện tại.
> Vui lòng rebuild index hoặc upload lại tài liệu."

Đó là chẩn đoán sai và tốn kém: nó đẩy người đọc đi dựng lại một index hoàn toàn lành
lặn, trong khi việc cần làm là đổi một biến môi trường. Trường `error` bên ngoài có chứa
nguyên văn 401, nhưng payload thì không. Cần tách "index không tương thích" khỏi "provider
từ chối xác thực" — hai thứ này sửa bằng hai hành động khác hẳn nhau. Phase riêng.

## CHUỖI ĐÃ ĐÓNG: upload production → Storage bền → restart → restore → truy hồi (2026-09-04)

Sau khi khoá FPT trên Render được thay bằng khoá dùng được, cả sáu mắt xích đều đo được:

| | mắt xích | bằng chứng |
|---|---|---|
| A | bản gốc → Supabase Storage | object tồn tại, 2.809 byte, sha256 khớp bản gốc từng byte, signed_url cấp được |
| B | sống qua restart | vẫn tải về được sau ≥2 lượt deploy kể từ lúc upload |
| C | khôi phục index lúc boot | `restore completed slug=fpt__Vietnamese_Embedding__api_pooled files=3 elapsed=3.37s` |
| D | embedding câu hỏi | FPT trả vector, không còn 401 |
| E | ánh xạ truy hồi | 3/3 chunk trả về đều thuộc `prod-fpt-embedding-smoke-2026-09-04_txt`, KHÔNG lẫn 189 chunk cũ |
| F | sinh câu trả lời | trả lời đúng nội dung tài liệu (điện trở suất nicrom, công thức P=I²R) |

Dấu hiệu rẻ nhất để biết khoá FPT có thông không: `/api/config/status` →
`vision.available`. Nó gọi `GET /v1/models` bằng CHÍNH khoá đó, nên `false` nghĩa là khoá
bị từ chối — không cần thử embedding. Đã dùng đúng dấu hiệu này để phân biệt "khoá hỏng"
với "endpoint embedding hỏng" trong lượt chẩn đoán.

### Hai chi tiết ghi lại, chưa sửa

**1. `chunk_id` rỗng trong payload `/query`.** Không phải lỗi ánh xạ `embedding_id`.
`main.py:1505` lấy `chunk_id` từ TIỀN TỐ TRÍCH DẪN nhúng trong văn bản chunk
(`_CITE_PREFIX_RE`), mà chunk dựng lại từ Postgres không mang tiền tố đó. `stem` vẫn đúng
nên câu trả lời vẫn quy được về tài liệu; chỉ là không deep-link tới từng chunk được.
Ảnh hưởng: trích dẫn ở FE kém chi tiết với mọi index dựng lại.

**2. Tài liệu `873ea272-…` có 0 chunk.** Nó được upload đúng lúc khoá FPT đang hỏng, nên
ingest chết ở bước embedding. Bản gốc của nó ĐÃ bền trên Storage (đó là thứ phase này cần
chứng minh); chỉ thiếu chunk. Kho mã KHÔNG có endpoint ingest lại — muốn có chunk thì phải
upload lại thành một tài liệu mới. Để nguyên, `status=failed`, allowlist chặn.

### Một quan sát về dữ liệu cũ

11 tài liệu cũ đều CÓ khoá object trên Storage — vì máy trạm dev có sẵn credential
Supabase. Chỉ 3 tài liệu nạp qua production là rơi về `/tmp`, vì Render thiếu credential.
Nghĩa là lỗ hổng này chỉ tồn tại đúng ở môi trường mà nó nguy hiểm nhất.

---

## Upload production đi hết chuỗi — trừ một mắt xích: index KHÔNG được publish sau ingest (2026-09-05)

Kiểm sau khi khoá FPT trên Render đã dùng được. Tài liệu
`fa460d39-aa1f-46b1-9bc7-55ddcb495040` (`production-ingest-smoke-2026-09-05.txt`, 245 B):

```
upload            HTTP 200 · ingest_origin=production · status completed
bản gốc bền       file_path = bb9b3690-…/fa460d39-…/production-ingest-smoke-2026-09-05.txt
                  object tồn tại · 245 B · sha256 khớp bản gốc từng byte · signed_url cấp được
                  input_path chỉ là /tmp (bản tạm), KHÔNG phải kho lưu
chunk             1 chunk · embedding_id='3' · model=Vietnamese_Embedding
                  metadata_json.embedding_identity = {fpt, Vietnamese_Embedding, api_pooled}
                  không dấu vết MiniLM / bge-m3 / mean_late / FakeEmbeddings
truy hồi          trả đúng 1 chunk của tài liệu này, KHÔNG lẫn 189 chunk cũ,
                  câu trả lời đúng nội dung (điện trở suất lớn, P = I²R)
```

### Mắt xích thiếu: không ai publish index sau khi ingest append

Chỉ `scripts/dung_lai_index_tu_postgres.py` gọi `ps.publish_sau_rebuild()`. Đường
upload/ingest gọi `append_to_index` — ghi vào FAISS cục bộ rồi thôi. Đo được:

```
chunk mới           embedding_id = '3'      (index cục bộ có 4 vector)
Supabase current    version 20260904_215256_8db1b12f8508
manifest num_chunks 3                        (tạo 21:52 hôm trước, chưa có tài liệu này)
```

Nghĩa là vector của tài liệu mới **chỉ tồn tại trên `/tmp` của Render**. Container bị thay
(deploy, spin-down) là mất, còn hàng `document_chunks` vẫn giữ `embedding_id='3'` trỏ vào
một ô không còn.

### Vì sao truy hồi vẫn chạy sau lần khởi động lại vừa rồi

Log ba mốc, đọc theo thứ tự:

```
18:30:30  restore completed  version=20260904_215256  files=3     <- boot, kéo 3 vector về
(sau đó)  upload tài liệu mới -> append -> 4 vector trong /tmp
18:34:33  restore skipped: đã có index cục bộ hợp lệ              <- boot lại, KHÔNG đè
```

`restore()` cố ý không đè một index cục bộ còn hợp lệ — đúng, vì đè là xoá mất phần mới
hơn. Lần khởi động lại đó chỉ thay tiến trình, `/tmp` còn nguyên nên vector mới sống sót.
**Đó là may mắn của một lần restart nhẹ, không phải cơ chế bền.** Deploy thật sẽ thay
container.

### Không sửa trong phase này

Phase này là VERIFY. Cách sửa đúng cần quyết định thiết kế, ít nhất ba lựa chọn:

1. publish sau mỗi lượt ingest — đơn giản nhưng mỗi upload là một lượt tải lên kho
2. publish theo lô / có debounce
3. giữ nguyên và coi index production là thứ dựng lại được từ Postgres + allowlist
   (lúc đó phải chấp nhận: tài liệu mới không tìm được cho tới lần rebuild kế tiếp)

Lựa chọn 3 gần với thiết kế hiện tại nhất, nhưng nó mâu thuẫn với việc `append_to_index`
đang gán `embedding_id` — gán một con trỏ vào index sẽ biến mất.

---

## (ĐÃ SỬA 2026-09-05) Ingest append vào FAISS nhưng không xuất bản — index bền tụt lại phía sau

Đo trên production: `append_to_index` đưa index runtime từ 3 lên 4 vector và gán
`embedding_id='3'` cho chunk mới, nhưng Supabase vẫn giữ version 3 vector. Tài liệu được
báo `completed`. Container bị thay là vector mới mất, còn `document_chunks` vẫn trỏ vào
ô số 3 không tồn tại.

Nguyên nhân: chỉ `scripts/dung_lai_index_tu_postgres.py` gọi `publish_sau_rebuild()`.
Đường ingest gọi `append_to_index` rồi dừng.

### Sửa

`EmbedAndIndex` nay làm BA việc trong MỘT khoá:

```
with _KHOA_INDEX:
    faiss_ids = append_to_index(...)          # gán vị trí trong FAISS
    _persist_sections_and_chunks(...)         # ghi vị trí ấy xuống Postgres
    _ps.cong_bo_sau_ingest()                  # đẩy chính index ấy lên kho bền
```

Tách ba việc này ra là mở cửa cho trạng thái mà chunk trỏ vào một vector không tồn tại
ở đâu cả — đúng bug vừa đo.

### Hai hàm xuất bản, hai ngữ nghĩa, và vì sao KHÔNG gộp

| | `publish_sau_rebuild` | `cong_bo_sau_ingest` (mới) |
|---|---|---|
| gọi từ | script rebuild | node ingest |
| hỏng thì | nuốt, trả `published: False` | **NÉM** `PublishFailed` |

Khác nhau vì hậu quả khác nhau. Sau rebuild, index cục bộ vừa dựng vẫn dùng được nên một
lần đứt mạng không được biến thành lượt rebuild thất bại. Sau ingest thì `embedding_id`
ĐÃ ghi xuống Postgres — nuốt lỗi ở đó là tạo một tài liệu "xong" sẽ hỏng lặng lẽ ở lần
khởi động sau.

Chưa bật persistence → no-op, không ném (máy dev, CI). Bật rồi mà thiếu credential →
NÉM: đó là cấu hình sai, không phải chế độ chạy — im lặng ở đây tạo ra đúng tình trạng
production hôm 2026-09-04.

### Khi xuất bản hỏng thì tài liệu KHÔNG thành `completed`

Node trả `error` → `_route_err_or_continue` → `ErrorHandler` → `status=error` → DB
`failed`, kèm nguyên văn "index đã cập nhật trong tiến trình nhưng CHƯA xuất bản được
lên kho bền: …".

**KHÔNG xoá chunk để "rollback".** Kiến trúc hiện tại không có giao dịch chung giữa FAISS
và Postgres, và xoá dữ liệu thật để che một lỗi mạng thì tệ hơn cái nó che. Chunk ở lại,
trạng thái nói thật.

### Đồng thời

Ingest chạy trong daemon thread (`QUEUE_ENABLED=false`), nên hai lượt upload cùng lúc có
thể cùng đọc index, cùng append, rồi cùng xuất bản — lượt sau đè lượt trước.
`_KHOA_INDEX` (`threading.Lock`) bao trọn đoạn trên.

Phạm vi CỐ Ý là trong-tiến-trình: Render chạy `WEB_CONCURRENCY=1` và index nằm trên đĩa
cục bộ của chính tiến trình đó. Nhiều tiến trình cùng ghi một index là bài toán khác
(khoá phân tán / một worker chuyên trách) và chưa có yêu cầu.

Regression: `tests/test_ingest_publishes_index.py` (8 test). Kiểm ngược: 7/8 đỏ trên mã
cũ. Khẳng định "xuất bản nằm cùng khoá với append" đọc bằng AST, không phải grep chuỗi.

## (ĐÃ SỬA 2026-09-11) `thang_cap()` đổi tên chính `active` — vỡ trên Docker bind mount (EBUSY)

**Triệu chứng production (EC2, `docker-compose.prod.yml`):** `/opt/memvid/data/index`
bind-mount vào `/app/index`. Khôi phục index lúc khởi động (`INDEX_PERSISTENCE_ENABLED=1`)
chết với:

```
OSError: [Errno 16] Device or resource busy: rename('/app/index', '/app/index_backup_xxx')
```

Lỗi không được bọc ở đúng chỗ nó ném (xem dưới), nên tiến trình chạy tiếp với
`/app/index` RỖNG. Request kế tiếp chạm `FileNotFoundError: /app/index/index.json`.
Giao diện báo "indexing failure" dù upload tài liệu (ghi Postgres + Supabase Storage)
đã xong — hai bước khác nhau, lỗi nằm ở bước sau.

**Nguyên nhân:** `app/domains/vectorstore/rebuild.py::thang_cap()` (bước D — thăng cấp
staging thành active) dùng:

```python
active.rename(backup)     # đổi tên CHÍNH active
staging.rename(active)    # rồi đổi tên staging thành active
```

`active` là `/app/index` — MỘT MOUNT POINT trên production. Linux từ chối
`rename()`/`unlink()` trên mount point dù nó rỗng — không phải lỗi tạm thời, không retry
được, luôn xảy ra trên đúng bố cục bind-mount mà `docker-compose.prod.yml` dùng. Đây là
điểm gọi DUY NHẤT trong toàn bộ backend đổi tên nguyên thư mục index —
`store.py::save_index_with_backup` (đường ghi index khi ingest bình thường) đã dùng
`shutil.copytree` từ trước, không đụng lỗi này.

**Cách xử lý:** `thang_cap()` không còn đổi tên `active` nữa — nó LUÔN tồn tại nguyên
vẹn, chỉ NỘI DUNG bên trong đổi:

1. Nếu `active` có nội dung cũ: tạo thư mục backup SIBLING (`active_backup_<ts>`,
   không phải chính `active`), chuyển từng file cũ vào đó bằng `shutil.move`.
2. Chuyển từng file trong `staging` vào `active` (cũng bằng `shutil.move`).
3. Hỏng giữa chừng bước 2: gỡ những file vừa chuyển, đưa backup về lại — index cũ
   không mất.

Dùng `shutil.move` thay vì `Path.rename`/`os.rename` cho MỌI lượt chuyển: `active` và
`staging`/backup thường khác filesystem (bind-mount host khác layer overlay của
container), rename trực tiếp giữa hai thiết bị ném `OSError EXDEV`; `shutil.move` tự
copy-rồi-xoá khi không rename được.

Đổi lại: mất tính nguyên-tử-MỘT-LỆNH của rename thư mục (giờ là nhiều lượt chuyển
file). Đây là cách DUY NHẤT chạy được trên một thư mục bị mount — không có lựa chọn
nào khác giữ được atomicity đó mà vẫn tôn trọng ràng buộc của kernel.

**Prevention:** bất cứ hàm nào thao tác một thư mục có thể là bind-mount điểm gắn
(`INDEX_DIR`, `DATA_DIR`, hay bất kỳ path nào `docker-compose*.yml` liệt trong
`volumes:`) — không được `rename()`/`unlink()` chính thư mục đó. Chỉ được tạo/đọc/xoá
NỘI DUNG bên trong. Grep `\.rename\(` / `shutil.move\(` mỗi khi thêm một thư mục mới
vào danh sách bind-mount.

Regression: `tests/test_index_rebuild.py::test_thang_cap_khong_bao_gio_rename_active_mount_point`
— vá `Path.rename` ném `OSError(16, "Device or resource busy")` bất cứ khi nào gọi
TRÊN CHÍNH `active`; đỏ ngay trên mã cũ, xanh trên mã mới vì `thang_cap` không còn gọi
`.rename()` trên `active` ở đâu cả. `test_thang_cap_hong_thi_TRA_LAI_ban_cu` cập nhật
để vá `shutil.move` (cơ chế mới) thay vì `Path.rename` (cơ chế cũ đã bỏ).

### Cập nhật 2026-09-11 — hai lỗ rollback bị bỏ sót trong bản vá đầu

Audit sau khi vá phát hiện `thang_cap()` bản đầu (thay directory-rename bằng per-file
move) còn HAI khoảng hở rollback, cả hai đều là "khoảng hở KHÔNG có try/except", không
phải lỗi logic:

- **Giai đoạn sao lưu** (`active` → `backup`, chuyển file cũ ra) không có try/except
  nào. Hỏng giữa chừng (ví dụ file thứ hai trong ba) thì `active` bị RÚT RUỘT một
  phần — vài file cũ đã sang `backup`, số còn lại vẫn ở `active` — và không ai đưa
  lại. Đo trực tiếp trên mã trước khi vá: `a_index.faiss` biến mất khỏi `active`
  sau lượt gọi hỏng, không phục hồi.
- **Rollback của thăng cấp** (`backup` → `active`, khi bước staging→active hỏng)
  cũng không có try/except theo từng file. Hỏng thêm MỘT file trong lúc rollback thì
  exception PHỤ đó thay thế luôn exception GỐC đã kích hoạt rollback — người gọi
  thấy nhầm lỗi. Đo trực tiếp: lỗi `"loi phu: rollback a.faiss hong"` che mất lỗi
  gốc `"loi goc: thang cap b.json hong"`.

**Sửa:** cả hai giai đoạn giờ bọc try/except riêng.
- Giai đoạn sao lưu: hỏng giữa chừng thì đưa lại NHỮNG GÌ đã kịp chuyển sang
  `backup`, rồi mới ném lại lỗi gốc.
- Rollback của thăng cấp: mỗi lượt chuyển `backup` → `active` bọc riêng, hỏng một
  file chỉ LOG (`print("[thang_cap] rollback ... không đưa lại được ...")`), không
  ném — cố gắng hết sức đưa lại từng file còn lại, rồi mới `raise` (bare) để lỗi GỐC
  luôn là lỗi người gọi thấy. File nào rollback không đưa lại được thì KHÔNG MẤT —
  vẫn nằm nguyên trong thư mục `backup`, khôi phục tay được.

**Prevention:** một khối "hỏng thì rollback" mà chính lượt CHUYỂN dữ liệu ra chỗ
tạm (backup) không có try/except thì rollback không bảo vệ được đúng bước đó — kiểm
TỪNG bước ghi/chuyển trong một chuỗi rollback, không chỉ bước cuối cùng hay dễ thấy
nhất. Và rollback CHÍNH NÓ có thể hỏng: bọc riêng từng đơn vị phục hồi, log lỗi phụ,
đừng để nó thay thế lỗi gốc — nếu không, log sản xuất sẽ chỉ ra nguyên nhân sai.

Regression: `test_thang_cap_sao_luu_hong_giua_chung_khong_rut_ruot_active` (giai đoạn
sao lưu hỏng ở file thứ hai — `active` phải còn đủ cả ba file cũ) và
`test_thang_cap_rollback_hong_khong_che_loi_goc` (rollback hỏng một file — lỗi GỐC
vẫn phải là lỗi propagate ra, file rollback hỏng vẫn còn trong `backup`, không mất).
Cả hai đo trực tiếp trên mã TRƯỚC bản vá này (chạy cô lập ngoài pytest, không sửa
working tree): cả hai đỏ đúng như dự đoán, xanh trên mã sau vá. Suite đầy đủ: 2191
passed, 234 skipped, 0 failed.

## (ĐÃ SỬA 2026-09-05) Lỗi 401 của nhà cung cấp embedding bị báo thành "chỉ mục không tương thích"

`query_graph` phân loại lỗi bằng cách dò chuỗi trong thông báo:

```python
if any(kw in err_lower for kw in ["dim mismatch", "shape", "embedding", "dimension"]):
    user_msg = "Chỉ mục tài liệu đang không tương thích... Vui lòng rebuild index"
```

`RuntimeError("FPT embeddings HTTP 401: Invalid API Key")` có chữ "embedding", nên nó
rơi đúng vào nhánh đó. Mọi hỏng hóc của tầng embedding — khoá sai, hết hạn, 429, 502,
đứt mạng — đều mang chữ ấy trong thông báo, nên **không có lỗi provider nào thoát được**.

Hậu quả không dừng ở chữ nghĩa. Thông điệp bảo người đọc đi dựng lại một index hoàn toàn
lành lặn: vài nghìn lượt gọi embedding trả tiền, trong khi việc cần làm là sửa một biến
môi trường. Và sau khi dựng lại xong, lỗi vẫn y nguyên.

### Sửa: phân loại bằng KIỂU, không bằng chuỗi

`shared/interfaces/errors.py` (mới) giữ hợp đồng lỗi ở tầng port. Mỗi ngoại lệ tự khai mã
ở `MA_LOI`; hàm phân loại chỉ đọc thuộc tính ấy, không so kiểu — nhờ vậy lớp lỗi phía chỉ
mục nằm lại ở `app/domains/vectorstore` mà `shared` không phải import ngược lên `app`.

| Tình huống | Mã | Chữa bằng |
|---|---|---|
| 401/403 từ nhà cung cấp | `EMBEDDING_PROVIDER_AUTH_FAILED` | sửa khoá/quyền — thử lại vô ích |
| 429, 5xx còn sót sau khi đã thử lại, hết giờ chờ, đứt kết nối/DNS | `EMBEDDING_PROVIDER_UNAVAILABLE` | chờ rồi thử lại |
| 4xx còn lại, thân không phải JSON, số vector trả về không khớp số đầu vào | `EMBEDDING_REQUEST_FAILED` | sửa payload/tên model |
| Danh tính index không khớp cấu hình (`IndexIdentityMismatch`) | `INDEX_INCOMPATIBLE` | **dựng lại index** |
| Không có index để dùng (`IndexMissing`) | `INDEX_MISSING` | dựng hoặc khôi phục |

`INDEX_INCOMPATIBLE` là lớp DUY NHẤT mà thông điệp được phép khuyên rebuild — đúng lớp
duy nhất mà rebuild thật sự chữa được.

### Còn đúng một chỗ đọc chuỗi, và nó hẹp có chủ đích

`_phan_loai_loi` xét `MA_LOI` trước. Chỉ khi không ai khai mới xét tới hình dạng chuỗi,
và CHỈ cho `ValueError` về số chiều/hình dạng do numpy/FAISS ném (`dim mismatch`,
`dimension`, `shape`, `not aligned`) — lỗi chỉ mục thật, không có lớp riêng để bắt. Vì
bước một đã bắt hết lỗi provider trước, bước hai không còn cách nào chạm tới chúng nữa.

### `IndexMissing` hiện CHƯA có nơi nào ném

Lớp và mã đã có, thông điệp đã có, `ma_loi()` nhận ra. Nhưng `grep IndexMissing app/` chỉ
ra đúng dòng khai báo — chưa đường nào ném nó. Ghi rõ để lần sau không ai tưởng thiếu
index đang được phân loại: hiện nó vẫn rơi vào nhánh "không mã" và hiện nguyên văn lỗi
kỹ thuật. Nối dây là việc của phase sau.

### Tương thích ngược

`payload["error"]` giữ nguyên vai trò cũ (thông điệp cho người dùng). `payload["code"]`
là khoá THÊM, và chỉ xuất hiện khi phân loại được — client đang đọc `error` chạy y nguyên.
Không mã thì hiện nguyên văn lỗi kỹ thuật, KHÔNG đoán bừa sang một lớp cụ thể.

Lỗi auth cố ý không kèm `r.text`: thân phản hồi của tầng xác thực là chỗ dễ lọt thông tin
nhạy cảm nhất trong cả nhóm. Mã trạng thái đã đủ để chẩn đoán. Hành vi retry của
`FptEmbeddings` giữ nguyên — chỉ đổi lớp ngoại lệ ném ra ở cuối.

Regression: `tests/test_error_classification.py` (30 test). Khẳng định "không còn dò chuỗi
để phân loại" đọc bằng AST, không phải grep — chính docstring của test có chữ "embedding".

### Không đụng gì tới đường production đang chạy

Chuỗi upload → Storage bền → ingest → publish → truy hồi (đóng ngày 2026-09-04/09-05)
không đổi một bước nào. Đây thuần là đổi cách TRÌNH BÀY lỗi khi có lỗi.

## (ĐÃ SỬA 2026-09-05) Một cú 502 lẻ của gateway làm thẻ tài liệu thành "Mất liên lạc"

`SidebarLeft` poll `/sources/{id}/status` mỗi 1.5s. Lần hỏng ĐẦU TIÊN — bất kể vì sao —
là dừng poll và đổi thẻ sang "Mất liên lạc khi đang theo dõi".

Render/proxy trả 502/503/504 lẻ tẻ trong khi Gunicorn vẫn ghi `200` cho đúng request đó.
Nghĩa là một cú nhiễu đường truyền được trình bày cho người dùng thành tài liệu chết,
trong khi backend đang ingest bình thường và sẽ xong sau vài giây.

Lỗi VẬN CHUYỂN và lỗi XỬ LÝ là hai chuyện khác nhau và phải hiện ra khác nhau.

### Sửa

Logic chịu lỗi tách ra `utils/theoDoiNguon.js` (thuần, test ở env node); component chỉ nối
callback vào state.

| Nhóm | Mã | Xử lý |
|---|---|---|
| tạm thời | 408, 429, 502, 503, 504, và fetch ném (mất mạng/DNS/CORS đứt) | thử lại, backoff có trần 3s → 6s → 10s → 10s |
| không tạm thời | 401, 403, 404, **500** | dừng ngay |

**500 CỐ Ý không nằm nhóm thử lại.** Đó là ứng dụng tự ném lỗi; thử lại 5 lần cũng ra đúng
lỗi ấy, và giấu nó sau banner "đang thử lại" là nói dối. Lỗi xử lý thật của backend vẫn là
ingest hỏng thật, hiện đúng như trước.

Ba mức hiển thị, thay cho hai:

- hỏng 1–2 lần: **không hiện gì**. Cả mục đích đợt sửa là một cú 502 lẻ phải vô hình.
- hỏng ≥ 3 lần liên tiếp (`NGUONG_CANH_BAO`): một dòng màu `--warn` — "Không thể kết nối
  tạm thời. Đang thử theo dõi lại…". Trạng thái ingest và thanh tiến trình GIỮ NGUYÊN.
- vượt `MAX_CONSECUTIVE_FETCH_FAILURES` (= 5, lấy lại từ `jobPoller` để cả ứng dụng chỉ có
  MỘT con số): dừng theo dõi, màu `--err`, kèm nút "Thử lại". Câu chữ nói rõ là đã ngừng
  THEO DÕI chứ không phải tài liệu hỏng — ingest vẫn có thể đang chạy ở server.

Hỏi được một lượt là xoá sạch bộ đếm, banner tạm thời biến mất.

### `setInterval` → tự hẹn `setTimeout`

Thân poll là async. Với `setInterval(poll, 1500)`, một lượt chậm hơn 1.5s thì lượt sau vẫn
bắn: hai request cùng bay, phản hồi về trễ ghi đè phản hồi mới hơn. Tự hẹn giờ SAU khi lượt
trước kết thúc thì không bao giờ có hai lượt cùng lúc — cùng khuôn với `createJobPoller`.

`start()` gọi hai lần được guard: không guard là dựng hai vòng lặp trên cùng một bộ, số
request nhân đôi và chỉ giữ được MỘT `hen` nên không cách nào dừng cái thứ nhất.

Regression: `src/utils/theoDoiNguon.test.js` (19 test). Đường production không đổi: đây là
thay đổi thuần phía trình bày, `/sources/{id}/status` giữ nguyên hợp đồng.

## (ĐÃ SỬA MỘT PHẦN 2026-09-05) Ingest chạy trong tiến trình web làm OOM giết cả dịch vụ — 502 không phải lỗi Flask

Triệu chứng người dùng thấy: `GET /sources/<id>/status` trả **502 Bad Gateway**, lặp lại,
`Server: cloudflare`, `X-Render-Origin-Server: Render`.

### Đo được gì

Render free, 1 instance, trần **536.870.900 byte** (512 MiB), `-w 1`, worker `sync`,
không `--threads`. Ngày 2026-09-05, instance `m7kfd`:

```
03:09:06  ==> Running 'gunicorn ...'          cold start #1 (sau spin-down)
03:10:03  Listening at 0.0.0.0:10000          -> 57 giây
03:10:34  POST /upload 200 ; ingest source=b68beaf3 mode=thread
03:10:35-54  GET /sources/b68beaf3/status 200  x12
03:10:55-03:11:03   ← tiến trình CHẾT, không một dòng log
03:11:04  ==> Running 'gunicorn ...'
03:11:55  Booting worker with pid: 50          -> 51 giây
```

Bộ nhớ cùng lúc: `135 MB → 287 → 333 → **425 MB** → 137 MB`. Các instance trước còn sát
hơn: `9bwvg` chạm 534.839.300 B, `crlht` chạm 533.520.400 B — 99,6% trần.

**Nền nhàn rỗi đã là 332 MB** dù `skip_model_load: true`. Chỉ còn ~180 MB cho toàn bộ
việc ingest.

Cùng một file (`phase2-day01-...-fuller.pdf`, 190.136 byte) giết tiến trình **hai lần**,
hai ngày khác nhau (19:18 và 19:23 ngày 04/09; 03:11 ngày 05/09).

### 502 đến từ đâu

**Không phải từ Flask.** Toàn bộ `app/` có đúng một chỗ trả 502 (`main.py:2308`, link tải).
Endpoint status chỉ có 401/404/200; `_get_source_status` còn bọc `except Exception:
return None`, nên DB chết cũng ra 404.

**Không phải từ gunicorn.** Trong 61 giây đó không có MỘT dòng log request nào — kể cả
`/health`. Không `WORKER TIMEOUT`, không `SIGTERM`, không traceback. Chết đột ngột =
`SIGKILL` từ OOM killer.

502 là do **proxy Render trả khi không có tiến trình nào lắng nghe**. Cây quyết định:
502 ở trình duyệt + KHÔNG có log gunicorn tương ứng ⇒ hạ tầng, không phải mã ứng dụng.

### Vì sao FE polling KHÔNG phải nguyên nhân gốc

Phase trước (`1ed4c0c`) làm FE chịu được 502 lẻ. Đó là đúng việc, nhưng nó chữa CÁCH
TRÌNH BÀY, không chữa cái chết. Hai con số phải đặt cạnh nhau:

```
ngân sách thử lại của poller mới   1,5 + 3 + 6 + 10 + 10  ≈ 29 giây
thời gian ngừng thật đo được                              ≈ 61 giây
```

Nới thêm số lần thử chỉ kéo dài thời gian nói dối. Nguyên nhân nằm ở chỗ khác.

### Vì sao ingest bằng daemon thread là sai cho production

```
gunicorn worker (sync, -w 1)
  └── threading.Thread(daemon=True)
       └── ingest: đọc PDF → chunk → FPT embedding → FAISS → publish
```

Bộ nhớ của ingest tính vào ĐÚNG tiến trình đang phục vụ HTTP. Ingest phình lên là cả
`/health` lẫn `/sources/<id>/status` chết theo. Và tiến trình chết là thread bay theo,
không ai ghi lại trạng thái.

### Đã sửa gì trong phase này

**1. Bật queue thì việc nặng KHÔNG được chạy trong web.** `enqueue_job` có thêm
`fail_closed`; đường ingest truyền `True`. Bật `QUEUE_ENABLED` mà đẩy hỏng thì ném
`EnqueueFailed` → upload trả **503** kèm lý do, thay vì âm thầm chạy ingest trong
gunicorn. Các đường khác (summary/mindmap) GIỮ NGUYÊN fallback — ở đó hỏng chỉ mất một
tính năng, còn ingest hỏng thì sập dịch vụ. `QUEUE_ENABLED=false` không đổi một chút
nào: thread ở đó là chế độ chạy được chọn (máy dev, demo), không phải lượt dự phòng.

**2. Tài liệu gián đoạn không còn kẹt vĩnh viễn.** `reconcile_interrupted` trước đây chỉ
chạm `jobs.sqlite`; hàng `documents` nằm lại `processing` mãi mãi và FE poll không bao
giờ dừng. Nay gọi thêm `repository.reconcile_interrupted_documents()`, hạ
`processing → error` (DB `failed`) với lý do nói rõ tiến trình dừng giữa chừng.

Hai hàng rào để không hạ nhầm:
- chỉ `ingest_status == "processing"`. **`index_ready` KHÔNG bị đụng** — FAISS đã xong,
  tài liệu truy vấn được, chỉ còn cây nhớ dang dở.
- ở queue mode, bỏ qua id có trong registry RQ (`job_id == source_id` cho ingest), nên
  web khởi động lại không hạ tài liệu mà worker đang làm. RQ không đọc được → không đụng gì.

Không thêm trạng thái mới: dùng đúng từ vựng sẵn có (`error` → `_STATUS_TO_DB` → `failed`).

### Hai điều đã cân nhắc và CỐ Ý không làm trong phase này

**Bản gốc ở lại kho object khi enqueue fail-closed.** `DurableStorageRequired` ném
TRƯỚC `_docs.create` nên không để lại gì; `IngestQueueRequired` thì không thể — job phải
được đẩy sau khi có hàng `documents`, nếu không worker có thể chạy trước khi hàng ấy tồn
tại. Nên một lượt upload bị từ chối vì hàng đợi vẫn để lại object trong bucket.

KHÔNG coi đây là rò rỉ: hàng `documents` vẫn còn và vẫn trỏ vào object ấy (`file_path`),
nên đường xoá tài liệu bình thường dọn được nó. Cái sẽ thành rò rỉ là xoá hàng documents
mà giữ object — chính vì thế ở đây chọn hạ trạng thái xuống `failed` chứ không xoá hàng.
Không đổi gì ở `DurableStorageRequired` trong phase này.

**`_don_tai_lieu_ket` ghi N+1 session và không có trần (C2, CHƯA SỬA).** Nó chạy lúc
import `app.main` và trong `_handle_sigterm`: một `SELECT` mọi document `processing`, rồi
`update_status` một session mỗi tài liệu qua pooler Supabase (~50–100 ms/lượt). Hôm nay
2–3 hàng nên không đáng kể. Không có `LIMIT`, không gộp, nên nhiều hàng kẹt sẽ kéo dài
thời gian khởi động — và trong signal handler thì nó tiêu vào quỹ ân hạn trước `SIGKILL`
của Render. Sửa là gộp thành một session hoặc đặt trần cho lượt dọn lúc khởi động. Để
phase riêng: đo được là nhỏ, và trộn nó vào đây làm diff khó đọc.

### CHƯA sửa — vì sao production vẫn để `QUEUE_ENABLED=false`

Bật queue với một Render service worker riêng sẽ tách được bộ nhớ, nhưng **chưa dùng
được**, vì hai lý do đo được chứ không phải phỏng đoán:

1. **Index của web sẽ ôi.** `store._VS_CACHE` khoá theo `mtime+size` của `index.faiss`
   trên đĩa CỤC BỘ. Worker ở service khác ghi index trên đĩa của nó và publish lên
   Supabase; đĩa của web không đổi ⇒ khoá cache không đổi ⇒ **web tiếp tục phục vụ index
   cũ**. `persistence.restore_luc_khoi_dong()` chỉ chạy lúc khởi động, không có đường nạp
   lại. Tài liệu mới ingest xong sẽ không truy vấn được cho tới lần restart kế.
2. **Không có gì đảm bảo chỉ một worker ghi index.** `_KHOA_INDEX` là `threading.Lock` —
   chỉ hiệu lực trong MỘT tiến trình. Một worker RQ xử lý job tuần tự nên hiện tại là an
   toàn *do cấu hình*, không phải *do thiết kế*: nâng lên 2 worker là hai tiến trình cùng
   append rồi cùng publish, lượt sau đè lượt trước. Không thêm khoá phân tán trong phase
   này.

Cả hai là phase riêng. Đến lúc đó mới bật `QUEUE_ENABLED` ở production.

### Bộ nhớ — quan sát, KHÔNG sửa trong phase này

- Đòn bẩy lớn nhất **không** nằm ở pipeline mà ở **nền 332 MB lúc nhàn rỗi**: import
  torch/faiss/transformers vào chính tiến trình web, dù `SKIP_MODEL_LOAD=1`.
- `ingest_graph` compile **có checkpointer SQLite** (`ingest_graph.py:480`). LangGraph
  ghi toàn bộ state ở mỗi ranh giới node, mà `state["text"]` (toàn văn tài liệu) không
  bao giờ được bỏ ra sau khi chunk xong (`ingest_graph.py:148`). Bỏ `text` khỏi state sau
  `ChunkText` là thay đổi nhỏ, rủi ro thấp. Nhưng phải nói thật quy mô: với PDF 190 KB
  thì đây là cỡ MB, không phải cỡ trăm MB — nó KHÔNG phải nguyên nhân OOM.
- Các node trả `{**state, ...}` (12 chỗ) là copy NÔNG, không nhân đôi dữ liệu lớn.

## (ĐÃ SỬA 2026-09-05) Hai lỗ hổng của index khi ingest chạy ở tiến trình khác

Phase trước tách ingest sang worker RQ để bộ nhớ ingest không giết tiến trình web. Việc
tách ấy để lại hai lỗ hổng **chỉ tồn tại khi có từ hai tiến trình** — và cả hai đều hỏng
IM LẶNG, không sinh lỗi nào.

### 1. Index của web ôi đi mà không ai biết

```
worker:  ingest tài liệu A  →  publish V2 lên Supabase
web:     vẫn V1 trên đĩa của nó  →  A không tìm thấy  →  tới khi web restart
```

Cơ chế: `store._VS_CACHE` khoá theo `mtime+size` của `index.faiss` trên đĩa **cục bộ**
(`store.py:365`). Worker ở container khác không chạm đĩa ấy, nên khoá cache không bao giờ
đổi. `persistence.restore_luc_khoi_dong()` chỉ chạy lúc khởi động, không có đường nạp lại.

**Cách phát hiện version mới.** Nguồn sự thật KHÔNG đổi: `index/<slug>/current.json` trên
kho object. Thêm `vectorstore/dong_bo.py`:

- `phien_ban_tu_xa()` tải đúng `current.json` — vài trăm byte, không phải cả index.
- `phien_ban_cuc_bo()` đọc mốc `.phien_ban` nằm TRONG thư mục index. Nằm trong là có lý
  do: `thang_cap` đổi tên cả thư mục, nên thay index là thay luôn mốc — không có cửa sổ
  nào mốc nói một đằng còn file nằm một nẻo. Mốc là **bản ghi nhớ cục bộ**, không phải
  nguồn sự thật thứ hai.
- `dong_bo()` gọi ở đường ĐỌC (`load_vectorstore(use_cache=True)`, tức retrieval), có TTL
  `INDEX_SYNC_TTL_SEC` mặc định 60 giây. Version khác thì mới `restore(ghi_de=True)` rồi
  `xoa_cache()`. Không tải index mỗi query — chỉ hỏi con trỏ, tối đa mỗi phút một lần.
- Đường GHI dùng `dong_bo_truoc_khi_ghi()`: bỏ qua TTL, và **ném khi không xác nhận
  được**. Khác biệt này là bản chất chứ không phải phòng xa: đọc hỏng thì phục vụ bản cũ
  (mất tính mới); ghi hỏng mà đi tiếp thì append lên bản cũ rồi publish đè — **xoá vector
  của lượt ingest khác**.

**Hỏng thì giữ nguyên bản đang chạy.** Kho không hỏi được, tải hỏng, hoặc artifact từ xa
lệch danh tính → log rồi trả về, index cục bộ không bị đụng. `restore` vốn thẩm định
trong thư mục staging rồi mới thăng cấp, nên một bản từ xa hỏng không bao giờ chạm tới
bản đang phục vụ. Supabase chập chờn không được phép làm chết `/query`.

Kho chưa có con trỏ = chưa ai publish (cài mới) → **không chặn** lượt ingest đầu tiên.
Phân biệt bằng `exists()` chứ không đoán mã lỗi của `download()`: 404 và timeout không
được lẫn vào nhau ở chỗ này.

### 2. Hai worker ghi đè nhau

```
worker A: đọc V1 → append A → publish V2
worker B: đọc V1 → append B → publish V3     ← V3 không có A
```

`_KHOA_INDEX` là `threading.Lock` — chỉ có nghĩa trong MỘT tiến trình. Nay `EmbedAndIndex`
giữ HAI khoá, hai phạm vi:

```python
with _KHOA_INDEX, _db_index.khoa_ghi_index():   # thread trong 1 tiến trình + giữa các tiến trình
    _db_index.dong_bo_truoc_khi_ghi()           # PHẢI cầm bản mới nhất TRƯỚC khi append
    append_to_index(...)
    _persist_sections_and_chunks(...)
    cong_bo_sau_ingest()
```

Đoạn tới hạn bao **cả bốn việc**. Khoá riêng `append` hoặc riêng `publish` đều vô dụng:
đúng cái kịch bản mất vector ở trên xảy ra giữa hai lời gọi ấy. Và `dong_bo_truoc_khi_ghi`
phải nằm trong khoá, trước `append` — đồng bộ sau khi append là đã append lên bản cũ mất rồi.

Khoá là `redis.lock.Lock` (redis-py 5 có sẵn, RQ vốn đã cần Redis), tên
`studymap:index:ghi:<slug>` nên hai không gian vector khác nhau không chặn nhau. Có HẠN
(`INDEX_LOCK_TIMEOUT_SEC`, mặc định 900s): worker bị OOM giết giữa lúc giữ khoá mà khoá
không tự hết hạn thì mọi lượt ingest sau đứng vĩnh viễn — đúng kiểu hỏng đang đi dọn, chỉ
đổi chỗ.

### Lấy khoá không được thì sao

Ném `KhongLayDuocKhoa` **trước khi** chạm vào index. Node trả `error` → ErrorHandler →
tài liệu `failed`, thông điệp "Chưa ghi được vào chỉ mục lúc này, hãy thử lại". Không ghi
đè, không giả vờ thành công, không tụt về thread trong web.

Redis chết ở chế độ nhiều tiến trình cũng ném — vì lúc đó **không còn gì bảo vệ index**,
và chạy tiếp là cược vào việc worker kia đang rảnh. Lưu ý cài đặt: `acquire()` phải nằm
trong cùng `try` với `from_url` — redis-py chỉ mở kết nối ở lệnh đầu tiên, nên lỗi mạng
rơi vào `acquire`.

### Nhiều worker RQ giờ đã an toàn chưa

**Rồi, với điều kiện có Redis.** Có test chạy thật hai luồng qua đúng context manager: một
bên vào được, bên kia ném `KhongLayDuocKhoa`, không bên nào lọt vào đoạn tới hạn cùng lúc.
Cộng với `dong_bo_truoc_khi_ghi` trong khoá, lượt sau luôn append lên đúng cái mà lượt
trước vừa xuất bản. 1 worker hay 2 worker đều đúng.

Không có `REDIS_URL`, hoặc `QUEUE_ENABLED=false` → khoá phân tán là **no-op có chủ đích**:
lúc ấy chỉ một tiến trình ingest, `threading.Lock` là bảo vệ đủ và đúng. Dựng một hàng rào
giả chỉ để "trông an toàn" thì tệ hơn không có.

### Còn lại gì trước khi bật `QUEUE_ENABLED=true`

Không còn blocker về tính đúng đắn của index. Còn lại là **bộ nhớ**: worker phải nạp đúng
bộ import đã chiếm 332 MB ở web, cộng phần ingest đã đo tới >425 MB. Gói Render free
512 MiB cho worker gần như chắc chắn vẫn OOM — chỉ khác là OOM ở nơi không kéo `/health`
và `/sources/<id>/status` chết theo. **Tách tiến trình chữa được sự lan của lỗi, không
chữa được bản thân lỗi thiếu bộ nhớ.**

### Lần thứ BA: `.env` của máy dev quyết định kết quả test

`BE/.env` ở máy này có `QUEUE_ENABLED=true` và `REDIS_URL` trỏ localhost. Từ khi ingest có
khoá phân tán, cờ ấy quyết định ingest có đòi Redis hay không — và không có Redis chạy thì
**10 test ingest đỏ** với `Error 10061 connecting to localhost:6379`, trong khi CI xanh.

Cùng lớp với `DATABASE_URL` (3058272) và `FPT_AI_API_KEY` (2026-09-04). `conftest.py` nay
trung hoà `QUEUE_ENABLED` ở mức session; test hàng đợi tự bật cờ bằng monkeypatch.

Và một lỗi thiết kế của chính bản sửa, đã sửa lại: điều kiện bật khoá phân tán ban đầu chỉ
là `REDIS_URL`. Sai — `REDIS_URL` có mặt vì cache ngữ nghĩa, không phải vì có worker. Điều
kiện đúng là `QUEUE_ENABLED` **và** `REDIS_URL`: rủi ro hai tiến trình cùng ghi chỉ tồn
tại khi thật sự có worker RQ.

### MindMap chrome phải có một chủ sở hữu hiển thị

MindMap có Inspector dạng overlay trong canvas nhưng vẫn dùng SidebarRight cho các
luồng tạo map, chọn map và dữ liệu nền. Không được ẩn toàn bộ SidebarRight chỉ vì
`workspaceMode === "mindmap"`: thao tác tạo/chọn map sẽ biến mất và overlay không còn
được mở qua đường dẫn UI bình thường. Quy tắc phòng ngừa: MainLayout luôn giữ một
right-column owner; Inspector contextual phải dùng absolute positioning bên trong
canvas, còn toolbar/context-row là hai vùng chức năng khác nhau và không được nhân
bản menu overflow.

### Vitest tự nhặt luôn file `.spec.js` của Playwright

Thêm `FE/e2e/**/*.spec.js` (Playwright, 2026-09-27) làm `npm test` (Vitest) vỡ ngay:
Vitest mặc định include glob `**/*.spec.js`, không phân biệt runner nào sở hữu file
đó. Playwright's `test()` gọi ngoài runner của nó ném lỗi rối (`_TestTypeImpl` stack),
không phải lỗi cú pháp — dễ đoán nhầm là bug trong spec.

**Fix:** `FE/vite.config.js` thêm `test.exclude` — GIỮ NGUYÊN danh sách exclude mặc
định của Vitest (`node_modules`, `dist`, `.git`, các file `*.config.*`, ...) rồi thêm
`'e2e/**'` vào, không thay hẳn bằng một mảng chỉ có `e2e/**` (làm vậy sẽ vô tình bỏ
loại trừ `vite.config.js`/`vitest.config.js` chính nó ra khỏi bộ lọc).

**Phòng ngừa:** bất cứ bộ test thứ hai nào thêm vào repo (Playwright, Cypress, ...)
đặt trong thư mục riêng (`e2e/`) và phải tự kiểm `npm test` (Vitest) còn xanh trước khi
coi là xong — không chỉ chạy runner mới rồi dừng.

### ESLint: file chạy dưới Node (không phải browser) báo `'process' is not defined`

`FE/eslint.config.js` chỉ có một block `languageOptions.globals: globals.browser` áp
dụng cho MỌI `*.js`/`*.jsx` — đúng cho code app (chạy trong browser), sai cho file cấu
hình/script chạy dưới Node (`playwright.config.js`, `scripts/*.mjs`, `e2e/**`, và
`tailwind.config.js` cũ vốn đã có nợ lint kiểu này với `module`/`require`).

**Fix:** thêm một block `files: ['playwright.config.js', 'e2e/**/*.js',
'scripts/**/*.mjs']` với `languageOptions.globals: globals.node`, KHÔNG sửa rule chung
— giữ browser code lint chặt như cũ, chỉ mở đúng phạm vi file chạy dưới Node.

**Phòng ngừa:** file mới chạy dưới Node (script CLI, config tool) luôn kiểm `npx eslint
<file>` trước khi commit — `no-undef` trên `process`/`__dirname`/`require` là dấu hiệu
file đó cần vào block `globals.node`, không phải dấu hiệu cần disable rule.

### Guided dialog "Yêu cầu riêng" label không gắn với textarea — Playwright `getByLabel` treo tới hết test timeout

`GuidedMindmapDialog.jsx` có `<label>Yêu cầu riêng...</label>` và `<textarea>` là hai
phần tử SIBLING, không có `htmlFor`/`id` nối nhau, textarea cũng không nằm lồng trong
label. Về accessible-name resolution, hai phần tử này KHÔNG liên kết — ảnh hưởng cả
Playwright's `getByLabel` lẫn screen reader thật, không chỉ test.

Hậu quả trong CI (`E2E Critical Flows`, run 36314116607, 2026-09-27): test "A -> B ->
A -> B map switching" gọi `dialog.getByLabel(/Yêu cầu riêng/).fill(...)` — locator
không bao giờ resolve, treo tới khi hết `Test timeout of 45000ms exceeded`, teardown
đóng page giữa lúc đang chờ nên lỗi hiển thị ra là `locator.fill: Target page, context
or browser has been closed` (triệu chứng, không phải nguyên nhân). Vì
`test.describe.serial` có retry, thất bại này kéo theo chạy lại TOÀN BỘ file, và lần
chạy lại lại bắt trúng "happy path" test giữa lúc đang poll job → báo thất bại thứ hai
trông như không liên quan (`aria-selected` vẫn `false` sau 20s).

**Fix:** thêm `htmlFor="guided-instruction"` vào `<label>` và `id="guided-instruction"`
vào `<textarea>` (commit `bc92574`). Không đổi test timeout, không đổi cấu hình retry —
gốc bệnh nằm ở markup, sửa test/CI-config sẽ không giải quyết được.

**Phòng ngừa:** field nào dùng `<label>` + input riêng (không lồng nhau) đều PHẢI có
`htmlFor`/`id` khớp cặp. Một lỗi accessible-name loại này thường lộ ra qua `getByLabel`
treo vô thời hạn (không phải lỗi rõ ràng) — nếu một test Playwright bị "Test timeout
exceeded" ở đúng bước `.fill()`/`.click()` trên `getByLabel(...)`, kiểm tra ngay
markup label/input trước khi nghi ngờ timing hay backend.

### `run_e2e_server.py`'s force-fail mock đọc sai tầng state — `__E2E_FORCE_FAIL__` không bao giờ trúng cho job Guided thật

Sau khi sửa lỗi label ở trên, `E2E Critical Flows` (run 36318766819, 2026-09-27) lộ ra
lỗi thứ hai, KHÁC hẳn: test "Guided create failure surfaces a visible error" chờ 20s
một banner lỗi (`/lỗi|thất bại|failed/i`) không bao giờ xuất hiện.

`MockMindmapGraph.invoke` (`BE/scripts/run_e2e_server.py`) tìm marker bằng
`state.get("instruction")` / `state.get("generation_intent")` ở TẦNG NGOÀI CÙNG của
state. Nhưng state thật do `run_mindmap_job`
(`BE/app/application/mindmap_generation.py` dòng ~62) dựng ra chỉ có
`job_id/source_names/mm_input/content_hash/user_id/progress/current_node/error` — chữ
`instruction` của Guided nằm lồng ở `mm_input["generation_intent"]["instruction"]`.
Kết quả: `text_blob` luôn rỗng cho một job Guided thật, marker không bao giờ khớp, job
luôn chạy xong `"done"` thay vì `"failed"` — banner lỗi phía FE vì vậy không bao giờ có
gì để hiển thị.

**Fix:** đọc thêm `(state.get("mm_input") or {}).get("generation_intent") or
{}).get("instruction")` vào `text_blob` (commit `663e3a2`). Không đổi
`FE/e2e/critical-flows.spec.js`, không đổi timeout — lỗi nằm ở mock đọc sai field, test
đã viết đúng.

**Phòng ngừa:** khi viết/sửa một double/mock đọc field từ một state dict lớn (LangGraph
state, job payload, ...), luôn đối chiếu với NƠI THẬT dựng ra state đó (ở đây là
`run_mindmap_job`'s `_langgraph_invoke(graph, {...})` call), không suy đoán tên field từ
tên tham số phía trên (route, request body). Field trùng tên ở tầng ngoài (`q`) không
có nghĩa field khác cũng ở tầng ngoài.

### `e2e-critical` khai `needs:` vào hai job có `if:` HẸP HƠN chính nó — PR chỉ đổi FE bị cascade-skip cả E2E

PR #39 (chỉ đổi file FE — `SidebarRight.jsx`, `MindElixirView.jsx`,
`WorkspaceEmptyState.jsx`, ...) chạy CI (run 36322729264, 2026-09-27):
`backend-integration-and-smoke` SKIP đúng (không có gì backend đổi — if của nó chỉ xét
`backend`/`shared`). Nhưng `e2e-critical` cũng SKIP theo, dù `if:` của chính nó liệt
`needs.detect-changes.outputs.frontend == 'true'` như một điều kiện ĐỦ để chạy. Kết quả:
gate "e2e-critical = success" người dùng yêu cầu chưa từng thực sự thực thi cho PR này —
`CI / required` vẫn báo success vì aggregator (`ci-success`) chỉ fail khi có
`failure`/`cancelled`, coi `skipped` là ổn.

**Nguyên nhân:** GitHub Actions — một job bị SKIP thì MỌI job có `needs:` trỏ tới nó
cũng tự động SKIP, bất kể `if:` riêng của job phụ thuộc nói gì. `e2e-critical` khai
`needs: [detect-changes, frontend-build, backend-integration-and-smoke]` nhưng đọc hết
các step của nó (checkout riêng, pip install riêng, npm build riêng, migrate riêng —
`BE/scripts/run_e2e_server.py` tự set DATABASE_URL) thì KHÔNG hề dùng artifact nào từ
hai job đó — hai `needs` này thuần túy dư, không có lý do chức năng. `if:` của
`e2e-critical` (chạy khi frontend HOẶC backend HOẶC shared đổi) rộng hơn if của cả hai
job kia (mỗi job chỉ xét đúng một domain của nó), nên bất cứ PR chỉ đổi một phía
(chỉ FE hoặc chỉ BE) đều khiến job còn lại SKIP rồi cascade-skip luôn E2E.

**Fix:** bỏ `frontend-build` và `backend-integration-and-smoke` khỏi `needs:` của
`e2e-critical`, chỉ giữ `detect-changes` (dùng cho `if:` của chính nó). Không đổi logic
test, không đổi `if:`, không đổi job nào khác.

**Phòng ngừa:** một `needs:` chỉ nên tồn tại nếu job hiện tại THẬT SỰ dùng artifact/output
của job kia. Nếu không, kiểm tra `if:` của job được `needs` — nếu nó HẸP HƠN `if:` của
job đang khai `needs`, thêm nó vào chắc chắn tạo cascade-skip sai cho đúng những PR mà
`if:` của job hiện tại nói là NÊN chạy. Việc thêm `needs:` chỉ để "sắp thứ tự chạy" (không
dùng artifact) phải kiểm lại `if:` hai bên trước, không thêm tùy ý.

### `<input type="number" max="…">` hiển thị giá trị CHƯA kẹp — form submit im lặng không chạy

Xây `QuestionCountControl` (Question Builder, tái dùng ở `QuizSetup` và practice
Customize dialog, 2026-09-28): bản đầu `commit(raw)` gọi `onChange(kẹp(n))` đúng, nhưng
`setDraft(raw)` lưu CHUỖI GỐC chưa kẹp làm giá trị hiển thị của input. Test tích hợp
(submit thật qua `<form onSubmit>`, không phải gọi thẳng hàm) bắt được: gõ "500" với
`max={50}` → React state `count` đúng là 50, nhưng DOM `<input>` vẫn hiển thị "500" —
vi phạm `max` của chính nó, trình duyệt (và jsdom) CHẶN native form validation, sự kiện
`submit` không bao giờ bắn, `onSubmit` không chạy, `generateQuiz` 0 lần gọi. Không lỗi,
không thông báo, nút chỉ im lặng không làm gì — đúng kiểu lỗi "bấm mà tuyệt đối không có
gì xảy ra" file này đã ghi nhận ở chỗ khác.

**Fix:** `commit()` kẹp SỐ TRƯỚC, rồi dùng chính số đã kẹp cho CẢ `draft` (hiển thị) lẫn
`onChange` (giá trị thật) — chỉ giữ chuỗi thô khi `parseInt` thất bại (ô đang rỗng/gõ dở),
vì "" không vi phạm constraint validation.

**Phòng ngừa:** input HTML có `min`/`max`/`pattern` riêng (không chỉ dựa vào validate ở
tầng JS) mà tách "giá trị hiển thị" (draft/local state) khỏi "giá trị đã xử lý" (báo lên
qua onChange) — luôn kẹp/chuẩn hoá TRƯỚC khi gán vào state hiển thị, không chỉ trước khi
gọi callback. Test phải submit qua đường THẬT (`<form>` + click nút submit), không gọi
thẳng handler — gọi thẳng bỏ qua đúng bước native constraint validation nơi lỗi này nằm.

### Double-submit guard đọc `state`, không phải `ref` — hai click cùng tick đều lọt qua

`QuizSetup.jsx`'s `onSubmit` gốc: `if (submitting) return; setSubmitting(true);` — cùng
hình dạng bug `GuidedMindmapDialog.jsx` đã vá trước đó trong session này
(`submitStartedRef`), nhưng KHÔNG được áp dụng lại ở đây khi `QuizSetup` được viết. Test
tích hợp bấm nút submit HAI LẦN LIÊN TIẾP trong cùng một `act()` (mô phỏng double-click
thật) bắt được: cả hai lần gọi `onSubmit` đều đọc `submitting === false` (React batch hai
`setSubmitting(true)` lại, chưa commit giữa hai lần đọc) → `generateQuiz` bị gọi 2 lần cho
một lần người dùng có ý định bấm — đúng lỗi máy chỉ có 1 slot LLM mà comment ngay phía
trên dòng code đó đã cảnh báo, nhưng bảo vệ bằng `state` không đủ nhanh để chặn.

**Fix:** thêm `submittingRef` (ref, không phải state) — đọc/ghi TRƯỚC `await`, cùng kỹ
thuật `GuidedMindmapDialog.jsx` đã dùng.

**Phòng ngừa:** bảo vệ "đừng gọi hai lần" cho một hành động async luôn cần một REF đọc/ghi
đồng bộ, không phải `state` — `setState` không commit ngay trong cùng tick, nên hai lệnh
gọi liên tiếp (double-click thật, hoặc test bấm 2 lần) đều thấy giá trị CŨ. Khi thêm một
form submit mới có gọi API, chép lại đúng pattern `submitStartedRef`/`submittingRef` đã có
sẵn trong repo thay vì viết lại bằng `state`. Test double-submit phải bấm 2 LẦN LIÊN TIẾP
TRONG CÙNG MỘT tick (không `await` giữa hai lần bấm) — bấm rồi `await` rồi bấm lại không
bao giờ bắt được lớp bug này.
# (ĐÃ SỬA 2026-10-01) MindElixir render lifecycle could expose stale connectors

## Root cause

`MindElixirView` previously treated `mind.init()`/`refresh()` as sufficient even
when the map container was still 0×0, and the theme observer only called
`changeTheme()`. That left connector paths unvalidated after hidden-canvas load
or light/dark changes. The depth action also mutated `nodeData` directly before
calling layout/linking, which did not guarantee that stale descendant wrappers
were removed in every Mind Elixir render path.

## Fix and regression coverage

The viewer now exposes an explicit idle → mounting → waiting_for_size →
laying_out → linking → validating → ready/error lifecycle. Connector paths are
validated for finite geometry and a plausible count; the bounded retry ends in
an actionable “Thử lại” error instead of an infinite spinner. Theme changes
run `changeTheme()` followed by layout/linking and validation without
`scaleFit()`/`toCenter()`. Depth expansion uses the public `expandNodeAll()` API
to rebuild visible descendant DOM and connectors.

Regression coverage lives in
`FE/src/components/mindmap/MindElixirView.renderLifecycle.test.jsx` and the
real Chromium fixture suite. Prevention: any renderer lifecycle change must
test hidden-canvas load, repeated theme toggles, visible node/connector counts,
map switching, and transform preservation in a real browser.

## Node detail reopens after MindMap -> Chat -> MindMap (2026-10-04)

- Symptom: close the contextual node detail, switch to Chat and back to MindMap,
  and the detail reopens for the old node.
- Root cause: the open-on-selection effect in `MainLayout` runs whenever the
  overlay mode returns. The manual close only set `rightOpen=false`, so the
  controller's `selected` survived and re-opened the detail. Leaving MindMap
  never cleared it either. `MindElixirView` stays mounted while hidden, so the
  canvas selection also survived.
- Regression tests: `FE/src/hooks/useMindMapController.selectionLifecycle.test.jsx`
  and `FE/src/components/Layout/MainLayout.selectionLifecycle.test.jsx`.
- Prevention: any close or mode-exit path that hides a contextual surface must
  clear its source of truth (the controller selection), not just the visibility
  flag. Tests must cover the reopen-on-return path, not only the immediate close.

## Mobile first tap on a topic lands on the overflow menu (2026-10-04)

- Symptom: on a 390px canvas, open the contextual overflow menu (⋮), dismiss it
  with Escape or a tap outside, then tap a topic: the first tap does not select
  it; a second tap does.
- Root cause: the overflow menu had no Escape or outside-pointer dismissal. The
  open menu stayed on top of the canvas, so the first tap reached a menu item.
- Also fixed in this PR: the node-detail close control was named "Thu gọn bộ kiểm
  tra ngữ cảnh" (collapse) at 36px; the mobile initial fit left a 390px map at
  about 27% (unreadable labels); toolbar zoom and "Tạo lại" targets were below 40px.
- Regression tests: `FE/e2e-fixture/mindmap-responsive-interactions.spec.js`
  (real MindElixirView, fixture harness) and
  `FE/src/components/Layout/ContextPanelCloseButton.test.jsx`.
- Prevention: any popover or menu over the canvas must dismiss on Escape and on
  outside pointerdown, and tests must click through the real canvas after dismissal.

## Mobile node-detail close hid the sheet but kept the selection (2026-10-04)

- Symptom: on 390px, closing the node-detail bottom sheet (X, Escape or backdrop)
  hides it, but the node stays selected; tapping the same node does not reopen it.
- Root cause: on mobile `panel.drawer` is true. The close handler took the generic
  drawer branch, which only hid the sheet. Escape was also blocked by a
  `.me-container` guard that is present for the whole MindMap mode.
- Fix: one `closeRightPanel` in MainLayout for X, backdrop and Escape. Closing the
  MindMap node detail clears the controller and canvas selection on desktop and
  mobile. Chat, Summary, the generic drawer and Guided restore are unchanged.
- Regression tests: `FE/src/components/Layout/MainLayout.mobileClose.test.jsx`.
- Prevention: every close path of a contextual surface must clear its source of
  truth, not only its visibility. Test each path under the drawer layout as well as
  the overlay layout.

## Phone mode switch tabs were 32px and clipped in Mind Map mode (2026-10-05)

- Symptom: on 390px, Chat / Mind Map / Summary tabs were 32px wide. In Mind Map
  mode the header row overflowed, the nav collapsed to 11px and its tabs were
  clipped, so taps landed on the StudyMap trigger or the header.
- Root cause: mobile CSS made the nav `flex: 1 1 auto; overflow-x: auto`, so a
  squeezed scroll container clipped its own tabs. Tab padding gave 32px targets.
  The phone header also carried five separate right-side owners.
- Fix: fixed-width nav with 40px icon tabs; one 40px workspace-tools owner whose
  menu holds the source library and inspector actions on phones; compact 40px usage
  control with a status dot (numbers stay in the popover, now pinned to the
  viewport on phones); avatar-only 40px account control; brand mark as a 40px home link.
- Known, outside this change: at 768px the header row is wider than the viewport
  (desktop classes, unchanged here). Tracked separately.
- Regression tests: `FE/e2e-fixture/mobile-header.spec.js` (hit tests in each mode),
  `FE/e2e-fixture/mobile-header-visual.spec.js` (captures and measurements).

## Full header overflowed between 768 and 1023px; usage warning colours never rendered (2026-10-05)

- Full desktop header needs 956px (measured with `header-width-audit.spec.js`). At
  768 to 912 it overflowed the viewport. Fix: compact header below `lg` (1024px),
  full header from 1024px. Breakpoint moved from sm/md to lg for header classes only;
  the mindmap overlay and library-menu mobile rules keep their 767px breakpoint.
- `text-warn`, `text-danger` and `bg-warn`/`bg-danger` were never generated (no such
  colours in tailwind.config.js), so the usage warning and exhausted states had no
  colour in the popover bar or the header. Fixed by using the defined `--warn` and
  `--err` variables directly.
- Regression tests: `FE/e2e-fixture/mobile-header.spec.js` (breakpoints, targets, hit
  tests in each mode, usage states, menu dismissal, lifecycle invariants) and
  `FE/src/components/Layout/UsageChip.test.jsx`.
- Known, not changed: desktop usage button is 36px tall and the account chip about 38px
  (pre-existing desktop sizes, outside the compact target floor).

## Branch markers: Tab skipped, overlapping hitboxes stole clicks, marker size drifted with zoom (fixed 2026-10-06)

**Symptom:** Tab never moved from one branch marker to the next inside the map, and
Shift+Tab did not leave the group. At low zoom a click on a lower dot could toggle the
neighbouring branch because the upper marker's 40px hitbox covered it. Marker on-screen
size varied with canvas zoom (about 10 to 15px at 0.49 to 0.75).

**Root cause:**
- mind-elixir's editable `.me-container` calls `preventDefault()` on every key while focus
  is inside it. Markers live inside that container, so the keydown bubbled up and was
  cancelled. Separately, native sequential focus navigation did not reach the next marker
  from inside the canvas, although it did reach an ordinary injected button.
- Sibling topics sit about 41.5 map units apart. A 40px screen hitbox is larger than that
  gap below zoom about 0.96, so hitboxes overlap, and the marker host (`transform: scale`)
  created a stacking context that trapped the dot's z-index.
- The marker was sized by `transform: scale(1/zoom)`, which tied the on-screen size to a
  value that mind-elixir changes on every pan and zoom.

**Fix:** host and dot are sized in map units by `--mm-marker-inv` (= 1/zoom), not by
transform, so there is no stacking context and the dot can sit above sibling hosts.
Pointer clicks resolve to the nearest dot centre (`resolveClickId`); keyboard never uses
the resolver. Tab and Shift+Tab step to the neighbouring marker in DOM order and stop
propagation so the container does not cancel them; at the first and last marker focus
leaves the map natively. The focus ring is drawn on the dot, not on the 40px host.

**Known limitation (not a bug to re-open):** at low zoom the nominal 40px target can
overlap a neighbour. Pointer resolution goes to the nearest dot; the visible dots stay
separate (measured minimum same-side centre gap 20.4px at 1024, dot diameter 20px). The
effective hit area of each marker is not 40px in every direction.

**Regression:**
- `MindElixirView.selectionInstance.test.jsx`: one mounted instance and root through
  select/tick/cancel/reopen; no scaleFit/toCenter/refresh/layout calls; transform only on pan.
- `mindmapBranchSelectionMarker.test.js`: Space/Enter toggle, side attribute.
- `e2e-fixture/marker-keyboard.spec.js` (1440, 1024, 390): Tab order equals DOM order on
  two walks; Space/Enter toggle the focused marker; focus ring on dot, host outline none.
- `e2e-fixture/marker-click-resolution.spec.js`: real mouse clicks on each dot after pans.
  1440 48/48, 1024 48/48 (18 covered by a neighbour), 390 18/48 reached (see note below).
- `e2e-fixture/marker-screen-size.spec.js`: host 40x40, dot 20x20 on screen at zoom 0.49,
  0.69 and 0.75; dots not overlapping (min gap 20.4 > 20).

**Note:** at 390 only 18 of 48 markers were brought on screen by the pan schedule. The rest
were never inside the viewport in this run, so they are not claimed as clicked.

**Prevention:**
- A keydown handler that matters for focus must be checked in the browser, not only in
  jsdom. Probe `preventDefault` callers with a stack trace before assuming native focus works.
- A fixed screen-pixel hitbox must be checked against the smallest neighbour gap at the lowest
  zoom. Do not size a click target by a CSS transform that the canvas also transforms.
- Pointer-start points for drags must be picked with `elementFromPoint` against the map, not a
  fixed fraction of the container (the selection bar covered the fixed point at 1024).

## Mind Elixir transient NaN during hidden-canvas initialization (baseline, non-gating, 2026-10-06)

**Symptom:** when the Mind Map canvas is initialized while its pane is hidden (Chat is
shown, so the container is 0×0), Mind Elixir 5.13.0 `linkDiv`/init can write two SVG
connector paths of the form `M NaN 0 Q NaN 0 0 0`. The browser logs two console errors:
`<path> attribute d: Expected number, "M NaN 0 Q NaN 0 …"`. When the Mind Map pane becomes
visible, the application repair runs and the connectors become valid again.

**Root cause:** Mind Elixir computes connector geometry from container dimensions. In a
0×0 or `display: none` container those dimensions are NaN. Connector rendering and the
hidden-canvas lifecycle are library behaviour; this application does not change them.

**Classification:** pre-existing baseline, transient, non-gating. It is not a regression of
PR #56 or #55, and it does not block release. It counts as non-gating only if every condition
below holds. If any one fails, stop the release and investigate.

- The error appears during hidden-init and has the same signature as above.
- No NaN or `undefined` path remains after the canvas becomes visible.
- No render-error banner appears.
- The connector count is correct, and the user can see the whole tree.
- No new error comes from interaction, pan, zoom or theme switch.

**Stop and investigate if:** NaN appears when the canvas is already visible; an invalid path
remains at 250 ms or 1000 ms after visibility; an error banner appears; connectors are missing;
the error count or signature changes; or the error returns after selection, pan, zoom or a
theme switch.

**Evidence:**
- Production report for PR #55 on baseline `cc2e834`: the same two errors on every hidden-init,
  fixed within a few milliseconds, with no invalid paths before visibility and none after.
  The repair also succeeded after hidden periods of 11 s and 30 s.
- Library-level reproduction with Mind Elixir 5.13.0: mounting into a `display: none` container
  logs the same signature twice. The repro does not include the application repair, so it
  shows the source of the error, not the repair timing.
- Production after PR #56 (merged as `7ad09b6`): two transient errors at load; after the Mind
  Map became visible, 0 NaN paths and 10 connector paths; no banner.
- Application-level execution of the old `cc2e834` frontend against production was not run.
  Production CORS rejects localhost, and redeploying an old build only for comparison was
  judged unsafe and unnecessary. This is a limitation of the evidence, not a result.

**Known limitation:** Mind Elixir writes two NaN connector paths transiently during init in a
hidden canvas. The DOM recovers before the user sees the map. No persistent NaN, no banner, and
no regression from PR #56. Do not describe connectors as error-free overall.

**Do not:** blanket-ignore console errors; change tests to hide a persistent NaN; patch the
renderer or dependency to silence this signature; or treat the application-level baseline as
verified when it was not run.

**Regression notes:** any future test that tolerates this signature must accept only the exact
transient pattern during hidden-init, and only before the canvas becomes visible. A persistent
NaN, or any NaN after visibility, must still fail.

**Prevention:** when a console error appears in production, record the stage (load, hidden,
visible, interaction), the count, and the source library. Classify it as baseline only with
evidence from the same signature and an explicit stop-condition list, and state what was not run.

## "Lưu sơ đồ" permanently truncated node titles over 100 characters (fixed 2026-10-07)

**Symptom:** a node title longer than 100 characters survived on the canvas and in a
fresh export, but any node titled that way lost everything past 100 characters the
first time anyone clicked "Lưu sơ đồ" on that map — including for an unrelated edit
elsewhere on the same map. No error, no warning; the save reported success.

**Root cause (two layers, same bug, found by tracing canonical record -> adapter ->
PUT payload -> backend -> SQLite -> reload, with a real Flask test client against a
real store, no mocks):**
- `mindElixirAdapter.js`'s `mindElixirToRecord` (what "Lưu sơ đồ" calls) sent
  `node.topic` — the canvas's `compactTopic()`-shortened DISPLAY string — as the
  title for every node the user had not retyped, instead of the original title from
  the record that was loaded. Display compaction leaked into the field meant to hold
  the canonical title.
- Independently, `update_mindmap`'s `sanitize_nodes()` (backend) re-applied
  `compact_topic()` to ANY title over 100 chars a second time. Fixing only the
  frontend was not enough — confirmed by rerunning the fail-before test after the
  frontend-only fix, which still failed for exactly this reason.
- Because the frontend already sent a compacted (≤100-char) string, the backend's own
  existing "fold the original into `note`" safety net (same function, generation
  path) never triggered: that net only fires when the backend itself detects
  compaction, and it never saw anything longer than 100 chars to detect.

**Fix:** `mindElixirToRecord` sends the saved record's original title when the node's
live canvas topic still equals `compactTopic(stripMarkdown(originalTitle))` (untouched
since load); otherwise it sends the live topic, which is already full since live edits
are never auto-compacted — a real rename is saved, never reverted. `sanitize_nodes()`
gained `compact_titles: bool = True`; every generation-pipeline caller is unchanged
(generated titles are still capped on creation, as intended); only the PUT
`/mindmaps/<id>` route now passes `compact_titles=False`, because by the time a
request reaches that route the client has already sent the canonical text.

**Production impact (read-only audit via the real backend container, sanitized
aggregate output only — see session record for the exact method):** 39 maps / 807
nodes checked. 0 nodes showed the truncation signature (title ending in the
compaction's own "…" at ≤100 chars) — no map had actually been damaged yet. 3 nodes
across 2 maps (same user) carried an intact title over 100 characters and had never
been saved since generation (`updated_at` absent) — these were about to be the next
victims and are now safe to edit and save. No migration-on-read was needed or added,
since nothing in production needed migrating.

**Regression:** `BE/tests/test_mindmap_title_roundtrip_v3.py` (real Flask test client
+ real SQLite store, tmp_path, no mocks): full title survives save+reload; canvas
display stays compacted while the saved title is full; a real user note is untouched
and was never a title backup; a real rename is saved, not reverted; a deliberate
shortening is not "restored"; parent/child mapping intact; a historical (pre-fix)
reproduction test kept as documentation; legacy-recoverable vs. legacy-unrecoverable
decoding logic (never guessed from an unrelated real note). `FE/src/utils/mindElixirAdapter.titleRoundtrip.test.js` covers the same cases at the
adapter level. Full generation-pipeline test suite re-run to confirm
`compact_titles=True` default left every other `sanitize_nodes()` caller unchanged.

**Prevention:** a value computed for DISPLAY (anything that calls a function named
like `compact*`/`truncate*`/`format*`) must never be assumed to also be safe to
PERSIST, even when it looks identical to the canonical value in the common case.
When a save/update route re-validates input with a function shared with a generation
or import pipeline, check what that shared function does to each field for the
save/update case specifically — a default meant for one caller (cap AI output) can
silently become data loss for another (persist a user edit) if no one asks whether
every caller actually wants the same transform.

## Export scope had no ancestor context, and three separate scope algorithms disagreed (fixed 2026-10-07)

**Symptom:** exporting "Nhánh hiện tại" (current branch) or "Các nhánh được chọn"
(selected branches) produced a tree with the selected node(s) promoted to a fake
root — no parent/breadcrumb context at all — in the FE preview and BE document
export, while the image (PNG/JPEG/SVG) export for "selected_branches" additionally
read the LIVE canvas's `topic` directly for every node, reproducing the exact
"Lưu sơ đồ" title-truncation bug (see the entry above) on an untouched node whose
title was over 100 characters.

**Root cause:** the scope-resolution contract (`resolveExportScope`/
`resolve_export_scope`) computed `rootIds`/`includedIds` but never an ancestor-
context set, so `buildExportTree`/`build_export_tree` built one tree PER root id
instead of one tree from the map's true root — there was no way to represent "kept
only because it leads to a selected branch" at all. Separately,
`exportMindmapImageMultiBranch`'s `pruneClone` cloned live mind-elixir `nodeObj`s and
read `liveNode.topic` — the canvas-compacted DISPLAY string — never the canonical
record, so it never benefited from the PR #60 title fix at all; `branchRecordFor`
(current_branch's own image-export path) was a second, independent algorithm that
promoted the target to root instead of resolving scope at all.

**Fix:** `_resolveCore` (FE, `mindmapExportScope.js`) and `resolve_export_scope` (BE,
`scope.py`) now also return `contextIds`/`context_ids` — `union(ancestors(root) for
root in rootIds) - includedIds`: only the direct path up to the map's true root,
never a sibling or a sibling's own subtree. `buildExportTree`/`build_export_tree`
build ONE tree starting at the true root, pruned to `includedIds | contextIds`, with
each node carrying `is_context` — the prune step itself is what keeps an ancestor's
unselected sibling branch out, with no separate dedupe logic needed.
`mindmapImageExport.js`'s `exportMindmapImage` now routes `current_branch` AND
`selected_branches` (when a canonical `record` is available) through one
`recordScopedForExport()` helper built on `resolveExportScopeFromRecord` — the same
core the FE preview and BE resolver use — feeding the existing record-based offscreen
renderer (`exportCanonicalFullMap`) instead of either `branchRecordFor` or the
live-DOM clone path. `branchRecordFor` and the live-DOM multi-branch clone are gone
from the `record`-available path; the live-DOM path remains only as a fallback for a
caller with no `record`.

Follow-up caught by review before merge: `is_context` existed on every tree node but
nothing read it, so a context ancestor (e.g. "Root", "A" when only "A1" was selected)
rendered as an ordinary heading/row identical to the actual selection — confusing in a
document with a heading and no content of its own underneath. Fixed in the same PR:
DOCX renders a context heading's run italic; PDF (no italic variant of the bundled
DejaVu fonts exists) renders context lines in muted gray instead
(`pdf_serializer.CONTEXT_TEXT_RGB`); XLSX's Nodes sheet gained an `is_context` column
and italicizes the topic cell for a context row. BE's own `flatten_export_tree` was
missing `is_context` on its row dict entirely (the FE version already had it) — added
there too, since XLSX reads rows through that function.

**Regression:** `FE/src/utils/mindmapExportScope.v3.test.js` and
`BE/tests/test_mindmap_export_scope_v3.py` (exact-set fail-before: ancestor context
for `current_branch` at multiple depths, two-sided `selected_branches` union with a
shared single-occurrence ancestor, connector edges requiring both endpoints in the
render set). `FE/src/utils/mindmapExportRender.v3.test.js`'s "selected_branches
image export preserves full titles" test (fails on origin/main — exported topic was
the compacted form, not the full title). `e2e-fixture/export-studio.spec.js`'s new
"current_branch SVG export keeps the minimal ancestor path as context, never a
sibling" test, against a real downloaded SVG file.
`BE/tests/test_mindmap_export_context_styling_v3.py` (italic DOCX heading, gray PDF
text via real `fitz` span-color extraction, `is_context` XLSX column + italic cell —
each asserted against the actual context ancestor AND the actual selected node, never
just one side). Pre-existing FE/BE tree-shape tests (`mindmapExportScope.test.js`,
`test_mindmap_export_docx.py`, `test_mindmap_export_xlsx.py`) updated to the new
single-root-with-context contract/header they previously encoded as multi-root/no-context.

**Prevention:** when a scope/selection concept has a "this node is only here for
context, not because the user picked it" case, make that a first-class field
(`is_context`) on every consumer's output from the start, not something each
serializer infers later — otherwise each consumer (preview/image/PDF/DOCX/XLSX)
either omits context entirely or invents its own ancestor logic. A pure resolver
shared by every consumer prevents the second failure mode this entry's "pruneClone"
and "branchRecordFor" were: a scope rule fixed in one place (FE preview) silently
never reaching a sibling code path that re-implemented the same concept against a
different data source (the live DOM instead of the canonical record).

## PR C1: new export jobs could still be created as DOCX/XLSX; WebP was unavailable (fixed 2026-10-07)

**Symptom:** the Export Studio "new export" format grid offered DOCX/XLSX (now
out of scope for new jobs per product decision) and had no WebP option, even
though the image-capture pipeline (snapdom) already supports it.

**Root cause:** none — this was a planned capability change, not a defect.
`app/main.py`'s `_EXPORT_FORMATS` tuple was the only place a new export job's
format is gated; it had never been narrowed to match the new product decision.

**Fix:** `_EXPORT_FORMATS = ("pdf",)` — DOCX/XLSX requests to
`POST /mindmaps/<id>/exports` now get a clean 400 `invalid_format`.
`run_export_job`, `jobs_store`, and the status/download routes are untouched,
so a DOCX/XLSX job created before this deployed — or completed by the worker
directly, bypassing the route's gate — still reads and downloads normally.
WebP joins png/jpeg/svg in the FE's `mindmapExportFormatCapabilities.js`
"image" capability set; no BE or `mindmapImageExport.js` change was needed
since image formats never go through a BE job and the format string already
flowed through that pipeline generically (verified via `@zumer/snapdom`'s own
`.d.ts`, not assumed — `BlobType` already includes `"webp"`).

**Regression:** `BE/tests/test_mindmap_export_webp_format_gating_v3.py`
(DOCX/XLSX create rejected; PDF still allowed; a job the WORKER runs directly
still completes/downloads — the shape of one queued before this gate
shipped). `BE/tests/test_mindmap_export_api.py`'s
`test_legacy_docx_xlsx_worker_direct_across_real_scopes` extends that legacy
guard across every scope. FE: `ExportStudioDialog.formatGating.v3.test.jsx`,
`mindmapExportFormatCapabilities.test.js`, `mindmapImageExport.test.js`
(WebP-specific), and a real-browser Playwright test decoding a downloaded
WebP's actual RIFF/WEBP magic bytes. Pre-existing tests that used
docx/xlsx only as an incidental vehicle format were switched to pdf; two that
exercised a DOCX/XLSX-only appearance panel through a live click are removed
(unreachable now) with their capability-level coverage intact elsewhere.

**Prevention:** when a Playwright locator matches button text built from
`format.toUpperCase()` (or similar), the regex must match that exact
rendered case — `WebP` against rendered text `WEBP` doesn't error, it just
never matches, so the test TIMES OUT waiting for a click target instead of
failing on a clear assertion. The bug first showed up as a 45-second
timeout, not a readable diff — worth remembering the next time a Playwright
test times out on a `getByRole`/`getByText` locator: check for a case or
whitespace mismatch against the actual rendered string before assuming a
slower root cause (network, animation, a missing feature).

## Document export (PDF) never supported scope_type "visible" — pre-existing, independent of root-only, still BLOCKED (found 2026-10-12, during PR D's mind-map depth-level rework)

**Symptom:** investigating whether the new "Chỉ chủ đề chính" (root-only)
depth preset needed a backend fix for document export's "Phần đang hiển thị"
(visible) scope. Expected to find a root-only-specific gap; found something
broader and already fully blocking, unrelated to root-only.

**Root cause:** `BE/services/mindmap/export/scope.py`'s `SCOPE_TYPES =
("full", "current_branch", "selected_branches")` has never included
`"visible"` — the module's own docstring says so deliberately ("`visible_only`
from the FE contract has no server-side analogue ... and is not ported": a
document export is a snapshot of the authoritative saved record, never of
a browser tab's live collapse state). `BE/app/main.py`'s
`create_mindmap_export` route double-checks the same invariant with its own
`_EXPORT_SCOPE_TYPES` tuple (same three values) and returns a clean
`400 invalid_scope_type` synchronously, before a job is even created. The
FE (`ExportStudioDialog.jsx`) never gates this: `scopeType "visible"` is one
of the 4 radio options shown regardless of export format, and `canAdvance`
only checks the FE's own `resolveExportScope` (which DOES support
`"visible"`) — so a user can walk the whole wizard, click export, and only
then get a 400. This predates root-only and has nothing to do with
collapse/expand state: it fails the exact same way whether the map is fully
expanded, partially collapsed, or root-only.

**Current scope:** only PDF is a creatable document format at all (PR C1 —
`_EXPORT_FORMATS = ("pdf",)`; DOCX/XLSX create requests already 400
`invalid_format` before scope is even looked at, also unrelated to this).
So in practice this is "PDF + visible scope" that's blocked, synchronously,
with a clear error code — not a silent wrong-content export.

**Not fixed in PR D:** fixing this needs either a BE contract change (new
`scope_type` or an explicit FE-supplied visible-id list accepted by
`resolve_export_scope`) or a FE-side feature cut (hide/disable "Phần đang
hiển thị" for document formats) — both out of scope for PR D, which is
forbidden from touching backend code and is scoped to the depth-level UX
only. The two live image-only consequences of root-only ARE already correct
and needed no fix: PNG/JPEG/SVG/WebP's "visible" scope is a direct
`snapdom` screenshot of the live DOM (`mindmapImageExport.js`'s own header
comment — "whatever's currently rendered IS what's visible"), and so is the
map image PDF's "map"/"map_and_outline" modes embed via
`captureMapImageBase64` — only PDF's server-built TEXT outline is blocked,
by the scope-type check above, before either mode's image step matters.

**Regression (pins today's gap so a later fix has to touch this, not drift
past it silently):** `FE/src/components/mindmap/MindElixirView.exportStudioDocument.test.jsx`'s
"PRE-EXISTING GAP: 'Phần đang hiển thị' scope is still submitted verbatim for
PDF export" — confirms the FE still sends `scope_type: "visible"` as-is with
no client-side prevention. No BE test added (BE is out of scope for this
PR); the BE behavior itself was verified by reading
`BE/app/main.py`'s `create_mindmap_export` and
`BE/services/mindmap/export/scope.py`'s `resolve_export_scope` directly, not
by running the server.

**Prevention / follow-up:** a future PR should either (a) teach
`resolve_export_scope` (both FE's `resolveExportScope`'s `visibleIdsOverride`
path and a new BE param) to accept an explicit FE-supplied visible-id
snapshot for `scope_type: "visible"`, with request validation and a
backward-compatible default when the field is absent, or (b) hide "Phần
đang hiển thị" from `SCOPES` in `ExportStudioDialog.jsx` whenever
`isDocumentFormat(format)` is true. Either needs its own PR — this entry
exists so nobody rediscovers "visible scope + PDF export" as a surprise.

**RESOLVED (PR E, `fix/mindmap-document-visible-export`, 2026-10-13):** took
option (a). Contract:

```json
{
  "scope_type": "visible",
  "visible_node_ids": ["root", "..."],
  "include_descendants": false
}
```

- `services/mindmap/export/scope.py`'s `resolve_export_scope` now accepts
  `visible_node_ids` for `scope_type="visible"` — validated strictly
  against a FRESH server-side node fetch, never trusting client content:
  shape/count/length, per-map membership (`UnknownNodeIdError` — a foreign
  map's real id reads identically to a fabricated one, no existence leak),
  no duplicates (`DuplicateNodeIdError`, rejected not deduped), root
  present (`VisibleRootMissingError`), ancestor-closed
  (`AncestorNotClosedError`). `error_code_for(exc)` is the one place that
  maps an `ExportScopeError` subtype to its `error_code`, shared by the
  route (`app/main.py`) and the worker (`app/application/mindmap_export.py`)
  so the two can't drift on naming between "caught at request time" and
  "caught at run time."
- Stale-snapshot defense: `visible_snapshot_fingerprint(nodes, relations,
  included_ids)` hashes exactly the content a visible export would render
  (id/parent/topic/note/citations per included node + relations touching
  the set). Computed once at request time (route, from the first record
  fetch) and once again at run time (worker, from its own independent
  second fetch); a mismatch fails the job as `error_code=
  "stale_visible_snapshot"` instead of silently pairing a stale text
  outline with the map image the client captured. Deliberately does NOT
  fire for a node added or edited OUTSIDE the visible set — only content
  the snapshot actually renders is fingerprinted. No new schema/migration:
  the fingerprint is a plain function argument passed straight to
  `run_export_job`, same as `scope_params` already was — nothing persisted.
- `FE/src/utils/mindmapDocumentScopePayload.js`'s `buildDocumentScopePayload`
  computes `visible_node_ids` from the LIVE mind-elixir instance at the
  exact moment `ExportStudioDialog.jsx`'s `runDocument` runs (export-button
  click), reusing the same `resolveExportScope`/`isRootOnly` path the
  on-screen preview count already uses — never a stale read from when the
  review step was opened, never any node title/text.
- Image formats (PNG/JPEG/SVG/WebP, and PDF's own "map image" modes) needed
  no change — confirmed unaffected in the original audit above and still
  true: they were never routed through `resolve_export_scope` at all.
- DOCX/XLSX stay disabled (PR C1, untouched by this PR).

## Mobile/tablet had zero reachable Light/Dark control (fixed 2026-10-13)

**Symptom:** `MainLayout.jsx`'s only theme toggle (two buttons, `role="group"
aria-label="Chế độ sáng/tối"`) was `hidden lg:flex` — hidden at every width
below 1024px, not merely squeezed. Below that breakpoint the app only ever
followed `prefers-color-scheme`; a user with an explicit preference already
set (or none at all) had no way to change it on a phone or tablet. Found
during PR #66's production smoke (`fix/mindmap-depth-preset-indicator-intent`),
explicitly deferred out of that PR's scope.

**Root cause:** the toggle was built desktop-first and never given a mobile
counterpart when the header's phone/tablet actions were consolidated into
`StudyToolsMenu`'s overflow menu — `sources`/`inspector` got `extraActions`
entries at that time, theme did not.

**Fix:** reused `useTheme()`'s existing `isDark`/`toggleTheme` — no second
state source, no new storage key, no "System" mode, `useTheme.js` itself
untouched. Added exactly one dynamic item to `StudyToolsMenu`'s existing
`extraActions` array (`MainLayout.jsx`), already wrapped in the same
`lg:hidden` div as `sources`/`inspector` — label/icon computed from `isDark`
("Chuyển sang nền tối" / "Chuyển sang nền sáng", naming the NEXT action, not
the current state). Desktop's `hidden lg:flex` toggle is untouched.

**Second finding, same PR:** `StudyToolsMenu.jsx` never restored focus to its
own trigger (`.study-tools-trigger`) on close — true for every existing
action (tools list, sources, inspector), not specific to theme. Required to
make the new action keyboard/screen-reader usable. Fixed by adding a
`triggerRef` prop and a `close()` helper: Escape and selecting any item
always focus the trigger; an outside click on another focusable element
(matches `button, a[href], input, select, textarea, [tabindex]`) leaves
focus where the browser already put it — closing the menu must never steal
focus back from a control the user just clicked; an outside click on inert
background focuses the trigger.

**Regression coverage:** `src/hooks/useTheme.test.jsx` (OS-fallback contract
unchanged — guard, not red), `src/components/Layout/StudyToolsMenu.test.jsx`
(focus-restoration: Escape/select/outside-click-on-focusable/outside-click-
on-background/no-focus-loop — 4 of 5 red before the fix, 1 trivially green
already), `src/components/Layout/MainLayout.mobileThemeControl.test.jsx`
(the action exists in the overflow menu at narrow widths; stays inside the
`lg:hidden` wrapper at desktop widths; Light<->Dark via a real click, never
`classList` injection; storage key `memvid-theme` written; label always
names the next action; reload persistence; theme state survives a resize
across the 1023/1024 breakpoint; desktop toggle unaffected; no canvas
remount, no `scaleFit`/`toCenter` call). All ten integration assertions were
confirmed red against the unmodified base before the fix.

**Known limitation:** true per-breakpoint visual exclusivity (is the control
*actually* invisible by the real CSS cascade, not just carrying the right
Tailwind class), real hit-target pixels, real horizontal-overflow pixels,
and native-button Enter/Space activation are NOT provable in jsdom —
confirmed empirically (a bare `<button>` with no custom key handler does
not auto-fire `click` on an Enter/Space `keydown` in this repo's jsdom 29).
These need a real Chromium pass (Playwright) against the actual header,
which needs the `e2e/` suite's real backend (`BE/scripts/run_e2e_server.py`,
Postgres on `localhost:5432`) — not available in this environment at
checkpoint time (no local Postgres, Docker daemon not running). Deferred,
flagged to the user rather than silently skipped or faked.

**Prevention:** when consolidating per-breakpoint header actions into one
overflow menu, give every action (not just the ones in scope for the PR at
hand) the same close/focus lifecycle — a trigger-focus gap is easy to miss
because it only shows up under keyboard/screen-reader use, never under a
mouse-only click-through.

## Export Studio silently reverted "current_branch" to "full" after the node-detail panel was closed (H3A, found/fixed 2026-10-14)

**Symptom:** user selects a single branch on the canvas intending to export
just that branch, then opens Export Studio — the resulting PDF/image is the
WHOLE map, with no error and no visible sign anything went wrong except the
review step's own "Phạm vi: Toàn bộ sơ đồ" line (easy to miss). Every scope-
resolution algorithm downstream (`resolveExportScope`/`resolve_export_scope`,
`recordScopedForExport`, `build_export_tree`, the H2 geometry-manifest
re-validation) was already correct for "selected_branches"/"current_branch"
— the 2026-10-07 ancestor-context fix and PR E's "visible" scope fix both
hold. The defect was earlier than any of that: by the time Export Studio
even read a selection, it was already gone.

**Root cause:** `MainLayout.jsx`'s `closeRightPanel()` (the ONE close path
for the node-detail panel — X button, backdrop, Escape) deliberately clears
`controller.selected` on the mindmap surface, including the real mind-elixir
canvas selection (`fakeMind.clearSelection()`), so the same node can be
tapped again later — see `MainLayout.selectionLifecycle.test.jsx`'s "clears
the canvas selection" assertion, a correct and already-tested contract for
the detail panel. `MindElixirView.jsx` rendered `ExportStudioDialog` with
`selectedNodeId={controller?.selected?.id}` straight from that same live
value. A completely ordinary flow — select a branch, glance at its detail
panel, close the panel, THEN open Export Studio — read `controller.selected`
AFTER it had already been cleared by an unrelated UI dismissal.
`deriveOpeningScope({ selectedBranchIds, selectedNodeId })` has no
"selection used to exist" case; an empty `selectedNodeId` falls straight
through to `"full"`, which is a perfectly valid scope on its own (not a bug
in that function), so nothing downstream had any signal that something had
gone wrong.

**Fix:** `MindElixirView.jsx` now keeps a `exportStickySelectedIdRef` —
remembers the last real `controller.selected.id` independently of the
node-detail panel's own lifecycle, reset only when the map identity
(`data?.id`) changes. `ExportStudioDialog` receives
`selectedNodeId={exportSelectedNodeId}` (live selection, falling back to the
sticky one) instead of reading `controller.selected.id` directly. Nothing in
`MainLayout.jsx`/`closeRightPanel`/`MainLayout.selectionLifecycle.test.jsx`
changed — the detail panel still closes and clears canvas highlighting
exactly as before; only Export Studio's OWN notion of "what did the user
pick" got decoupled from that unrelated panel's visibility. If the sticky
node no longer exists on the map (deleted/edited away), `resolveExportScope`
still throws `UnknownNodeIdError` and Export Studio shows "Lựa chọn không
còn hợp lệ trên sơ đồ này" — it never silently falls back to `full` for that
case either.

**Regression:** `MindElixirView.exportStickySelection.test.jsx` — red
against the pre-fix code (confirmed by temporarily reverting the fix: the
opening scope radio read `full` instead of `current_branch`), green after;
asserts the exported scope payload's `scope_type`/`selected_node_id` too.
A second case proves
the sticky value is reset on map switch (A→B leaks nothing). Full
`MindElixirView`/`ExportStudioDialog`/`MainLayout.selectionLifecycle` suites
re-run clean — the fix is additive to one prop source, not a change to the
detail-panel close contract.

**Prevention:** when two independent UI surfaces (a detail/inspector panel
and an export/action dialog) both derive their behavior from the SAME piece
of shared selection state, and one of those surfaces has its own legitimate
reason to clear that state (here: "let the same node be re-tapped"), treat
the state as serving two different consumers with two different lifetimes —
never assume a single live value is still valid by the time an unrelated,
asynchronous user action (open a different dialog) reads it. A frozen
snapshot (or sticky memory) for the consumer that actually needs "what did
the user last pick," decoupled from whatever makes the OTHER consumer want
to clear the live value, avoids this without having to relax the other
consumer's existing (correct, tested) behavior.

## Export Studio's "visible-only" checkbox silently no-op'd for branch scopes while still skewing the preview count (H3A / A6, found/fixed 2026-10-14)

**Symptom:** auditing the brief's explicit A6 item ("the `visibleOnly`
option appears to convert full+visibleOnly into visible, while other
selected scopes may not receive the same filtering — do not silently ignore
a setting the UI says applies"). Checking "Chỉ giữ node đang hiển thị trong
phạm vi đã chọn" while scope was "Nhánh hiện tại"/"Các nhánh được chọn" did
nothing to the real exported artifact, but DID shrink the on-screen preview
count — the opposite of safe: the number the user is told to trust before
exporting was the one thing that lied.

**Root cause:** `ExportStudioDialog.jsx`'s `scopeResult` preview always
called the FE's live-tree resolver (`resolveExportScope` over
`mind.nodeData`) with the raw `visibleOnly` flag, and that resolver's core
(`mindmapExportScope.js`'s `_resolveCore`) applies a visible-only filter
unconditionally for ANY `scopeType`, not just `"full"`. But the REAL export
for `current_branch`/`selected_branches` never goes through that live-tree
resolver — it goes through the record-based
`recordScopedForExport`/`resolveExportScopeFromRecord`, which has no
visible-only parameter at all (by design: `services/mindmap/export/scope.py`
documents that a document export is a snapshot of the saved record, never
of a browser tab's collapse state, except through the separate, explicitly
validated `"visible"` scope type). So the preview's node count and the
actual exported content were computed by two different functions with two
different (and, for this one flag, contradictory) contracts.

**Fix:** `ExportStudioDialog.jsx` now computes one clamped
`effectiveVisibleOnly = scopeType === "full" && visibleOnly` and uses it
everywhere a raw `visibleOnly` used to be read (the preview's
`resolveExportScope` call, `runImage`, `captureMapImageWithGeometry`,
`captureMapImageBase64`, `buildDocumentScopePayload`) — exactly mirroring
the existing `effectiveScope` clamp this file already had for the
full+visibleOnly→"visible" mapping. The checkbox itself is now `disabled`
whenever `scopeType !== "full"`, with its helper text explaining why,
instead of staying clickable and silently doing nothing.

**Regression:** `ExportStudioDialog.visibleOnlyScopeGating.test.jsx` — red
against the pre-fix code (checkbox was enabled for `current_branch`); after
the fix: checkbox disabled for `current_branch`, preview count for
`current_branch`+checked matches the UNFILTERED real export (a collapsed
descendant stays counted), and preview count for `full`+checked IS filtered
(the one scope the contract was always real for). Full
`ExportStudioDialog`/`MindElixirView` export-related suites re-run clean.

**Prevention:** when a UI flag is threaded through to TWO different
resolvers for the SAME stated purpose (here: a live-tree preview resolver
and a record-based real-export resolver), and only one of them actually
implements the flag, compute a single clamped/effective value at the one
place the flag is read for ANY consumer, and feed every consumer from that
same value — never pass the raw flag to one consumer and trust that
mismatched behavior downstream "just won't matter."

## Export Studio's sticky export-selection could go stale within the SAME map (H3A final audit, found/fixed 2026-10-15)

**Symptom:** auditing the first H3A fix's own `exportStickySelectedIdRef`
(a `MindElixirView`-local ref that remembered the last real
`controller.selected.id`, reset only on `data?.id` change) against every
listed scenario. Found one real gap: pick branch A → leave the mindmap
workspace for Chat/Summary → come back → open Export Studio. The map
identity never changed, so the ref never reset, and Export Studio still
silently opened on `current_branch = A` even though the EXISTING, already-
tested contract (`MainLayout.selectionLifecycle.test.jsx`'s "MindMap ->
Chat -> MindMap does not reopen the old node detail") treats leaving the
workspace as a full reset of that session's contextual node. The sticky
memory was right about surviving a detail-panel close, but too persistent
about surviving a workspace-mode round trip.

**Root cause:** both "close the node-detail panel" (`MainLayout`'s
`closeRightPanel`) and "leave the mindmap workspace for Chat/Summary"
(`MainLayout`'s mode-leave effect) called the exact same
`controller.clearSelectedNode()`, with no way for a ref living inside
`MindElixirView` to tell which of the two actually happened — it could
only see that `controller.selected` went back to `null`, the same way for
either cause.

**Fix:** moved the sticky value OUT of `MindElixirView` and INTO
`useMindMapController` itself (the one place that already owns `selected`
and both call sites of `clearSelectedNode`), as a new
`lastSelectedForExport` field. `clearSelectedNode` now takes an optional
`{ preserveExportIntent: true }` — `closeRightPanel` (panel-only dismissal)
passes it; the mode-leave effect and every other caller keep calling it
with no arguments, which clears `lastSelectedForExport` right along with
`selected`. A depth-preset hiding the selected node (a THIRD, unrelated
`clearSelectedNode()` call site, `MindElixirView.jsx`) also now passes
`preserveExportIntent: true` — the node still exists in the data and
export has always been collapse/view-independent by design, so hiding it
behind a preset is not a reason to forget the pick either.
`MindElixirView` now just reads `controller.selected?.id ||
controller.lastSelectedForExport` — no local ref/effects of its own left.

**Regression:** `useMindMapController.selectionLifecycle.test.jsx` gained
4 cases (preserve vs. default clear, reselection updates it, map switch
clears it) — all confirmed red against the pre-fix hook (the field didn't
exist) via a temporary stash, green after.
`MindElixirView.exportStickySelection.test.jsx` gained the workspace-leave
scenario, same red/green confirmation. `MindElixirView.depthLevels.test.jsx`
(asserts `clearSelectedNode` was/wasn't called, not with what arguments)
and the full FE suite (1570/1573, same 3 pre-existing fake-timer flake
tests, unrelated) re-run clean.

**Prevention:** when a piece of state has two DIFFERENT callers invoking
the same clear function for two DIFFERENT reasons (one a cosmetic
dismissal, one a real "start fresh" signal), and a THIRD component only
sees the state's resulting value (not which caller fired), move the
state and the clear function into the one place that already sees both
callers, and give the clear function an explicit parameter for which
reason applies — don't leave a downstream consumer trying to infer intent
from a value that looks identical either way.

## H2's PDF detail tiling wastes budget on inter-branch whitespace — large maps fell back to overview-only (H3B, fixed 2026-10-15)

**Symptom:** a production 57-node map export (PDF, mode="map") produced
only a 1-page overview with `detail_pages_skipped_ceiling_exceeded`
(`best_min_pt_found: 5.66`), ~83.7MB. H2's own design intent (overview +
readable detail tiles) never actually fired for this map — confirmed with
a REAL repro, not assumed: a synthetic 57-node fixture (safe QA
placeholder content, uneven branch spacing matching the real map's
topology) was captured via a real Chromium session through the app's own
`captureMapImageWithGeometry` code path, giving a real geometry manifest
(4650×1908px image, 57 nodes, 9 top-level branches) and a real PDF
(35,492,688 bytes, 1 page, `best_min_pt_found: 5.24` — same failure
shape, same order of magnitude as production).

**Root cause:** `pdf_layout.exact_grid_search` (H2) slices the WHOLE
image into one uniform `rows x cols` grid. For a map whose branches are
spread out with real empty space between them — measured on the real
fixture: the two branch clusters occupied x≈64–1694 and x≈2917–4585,
leaving ~1223px (~26% of the image's own width) of pure inter-branch
gap — a uniform grid must still slice tiles across that gap at the SAME
resolution as the branches themselves, wasting tile budget that could
have gone toward making the branches' own content bigger. Within
`page_ceiling=12`, the best uniform-grid candidate for the real fixture
topped out at `min_pt=5.24` (target is median≥8/min≥6) — not close, by
construction, no uniform grid of ≤12 cells can do much better when a
quarter of the image is blank.

**Fix:** `pdf_layout.branch_aware_grid_search` (new) tiles each top-level
branch against its OWN bounding box instead of the whole image, reusing
100% of H2's existing construction-based coverage math (`build_core_partition`/
`add_overlap`/`node_fully_covered`/`connector_union_covered`/
`exact_grid_search_verbose` — nothing duplicated) via a translate-to-local-
coordinates / search / translate-back-to-whole-image-coordinates wrapper,
so the existing overview-overlay and detail-page-crop code in
`pdf_serializer.py` needed zero changes once fed the resulting tiles. Each
branch independently finds its own smallest tile budget that ALREADY
meets the readability target (`exact_grid_search_verbose` never returns a
non-None result otherwise — an earlier "greedy grow toward target" design
was written, benchmarked, found to be dead code given that contract, and
deleted rather than kept "just in case"). `pdf_serializer._write_image_or_detail_pages`
tries the existing whole-image search FIRST, completely unchanged (byte-
for-byte identical output for every map that already worked); only on
`None` does it attempt branch-aware, via a new `tree` parameter threaded
through from `_serialize_pdf_impl` (already available there — the
worker's own call site, `app/application/mindmap_export.py`, needed zero
changes, since it already passed `tree` positionally). If branch-aware
also can't fit every branch within the SAME `page_ceiling=12`, the
existing overview-only warning fires — same error code/shape as H2,
`best_min_pt_found` reporting whichever attempt (whole-image or
branch-aware) got closer.

On the real fixture: every one of the 9 real branches reached
14.2–31.1pt (well over the 6/8pt target) using only 9 of the 12 tiles —
10 total pages (1 overview + 9 detail), `warning=None`, `36,287,985`
bytes (+2.2% vs the 1-page baseline — extra page/text overhead only, the
map image is still embedded exactly ONCE and reused across all 10 pages,
confirmed via a single real `xref`), peak RSS identical (+0.0%, same
subprocess-isolated measurement methodology as H2's own resource gate),
runtime +0.063s (0.312s → 0.375s). Real PyMuPDF inspection: 10 pages,
region codes A1–A9 correct in the overview legend AND each detail page's
own header, in order, Vietnamese diacritics (`vùng`, `Chi tiết`) correct.

**Regression:** `test_pdf_layout_branch_aware.py` — pins the real
captured 57-node manifest as a module constant (`REAL_57NODE_MANIFEST`)
and asserts: (1) the real failure under whole-image search
(`best_min_pt_found < 6.0`, confirmed red before this fix existed), (2)
branch-aware succeeds within the same ceiling with every branch's
`min_pt >= 10.0`, (3) every tile is translated back into whole-image
coordinates, (4) no node lost across branch plans (every manifest node id
fully covered by exactly its own branch's tiles), (5) clean `None` when a
branch can't fit standalone or the minimum allocation exceeds the
ceiling, (6) `all_meet_target` is always `True` on a non-None result
(pins the dead-code deletion), (7) `_branch_groups_from_tree` unit tests
(one entry per true-root child, empty for a bare root, root's own id
never included). `test_mindmap_export_pdf_branch_aware.py` — integration-
level, through the REAL `build_export_tree` (not a hand-built tree dict):
the real fixture end to end (10 pages, single reused xref, correct region
headers), a bare-root tree falling back to the exact H2 warning shape,
and `geometry_manifest=None` staying byte-for-byte PR #70 (1 page, no
warning). Pre-existing `test_pdf_layout_tiling.py` and every other H2/H3A
PDF-export test (170 total across both old and new files) re-run clean —
zero regression, since the whole-image path is tried first and unchanged.

**Prevention:** when a uniform/exhaustive search over a WHOLE resource
fails to meet a target, check whether the resource's own CONTENT is
naturally clustered (branches, sections, groups) before concluding "no
solution exists" or widening the search's own ceiling — a uniform
partition spends budget proportional to AREA, but readability (or
whatever the target measures) is usually proportional to CONTENT
DENSITY, and those two are only the same thing when content is evenly
spread. Measure the real gap (here: ~26% of the image was blank) before
designing around it, and real-browser-captured fixture data beats a
hand-rolled synthetic manifest whose numbers might not actually reproduce
the reported failure at all.

## H3B review follow-up: root readability and diagnostic accuracy (fixed 2026-10-15)

A pre-merge review of branch-aware tiling (PR #73) raised five content-
coverage questions. Two were real gaps (fixed); three were verified safe
with real evidence (no code change needed, documented + tested instead).

**1. Root readability — real gap, fixed.** Branch-aware tiling deliberately
excludes the true root from every branch group (root is the one node
every branch's own ancestor path already excludes), so unlike H2's
whole-image tiling — where root was covered by SOME uniform tile too,
getting a detail-page-level font like any other node — root's readability
was left entirely to whatever scale the OVERVIEW page happened to give
it, with no check at all. A wide map or a long root label could silently
leave root barely legible while every branch around it was perfectly
readable. **Fix:** `pdf_serializer._write_image_or_detail_pages` now
checks root's own overview-scale effective pt (`_node_effective_pt_by_id`,
new) against `TARGET_MIN_PT` and, when it falls short, prepends root as
its own single-node branch group — through the exact same
`branch_aware_grid_search_verbose` machinery, nothing special-cased.
Discovered along the way: a single-node group's OWN "meets target" bar is
necessarily the stricter `TARGET_MEDIAN_PT` (8pt) — median equals min for
one node — and a lone node can never be rescued by "add a tile" the way a
multi-node branch can (splitting it is never a valid candidate). So when
root's label is so wide that even an isolated full-page crop can't clear
8pt, the WHOLE branch-aware attempt now declines cleanly (same `None`
contract as any other unfittable branch) rather than shipping a plan with
an unreadable root — pdf_serializer falls back to the existing
ceiling-exceeded warning, same as always. Tested at the pdf_layout level
(`test_root_gets_its_own_readable_detail_region_when_overview_is_too_small`,
`test_root_unreadable_even_isolated_declines_cleanly_not_silently`) and
end to end through the real serializer with real PyMuPDF inspection
(root's region lands first, `A1`, when triggered).

**2. Connector coverage — verified correct with real captured geometry,
no code change.** The main 57-node test fixture's connectors were
`connectors: []` for brevity, which never actually exercised
`connector_union_covered` against real geometry. Re-embedded the REAL 56
connectors the original Playwright capture produced. Measured: 47 are
INTRA-branch (parent-child edges with both ends in the same top-level
branch — every one correctly retained in that branch's own local manifest
and covered by its own tiles, verified `len(local.connectors) ==
len(branch_node_ids) - 1` for every one of the 9 branches) and 9 are
ROOT-TO-BRANCH "bridge" stubs (one per branch, one endpoint is root,
which is never inside any branch's own bbox) — deliberately excluded from
every branch's own local manifest, same as before, and still fully
visible on the untouched overview page. Clarified in both code comments
and tests: "relations" (cross-branch logical links) are a TEXT-ONLY
outline concept (`tree.relations`, rendered only via `content.relations`)
— never drawn on the canvas/raster image at all, so they have zero raster-
coverage surface to begin with; this was true before H3B and is
unaffected by it.

**3. Branch isolation (overlapping padded bboxes) — verified safe, no
code change.** Two branches close enough that their own `branch_padding_px`
-padded bboxes overlap still get a fully correct, disjoint NODE
assignment (coverage is governed by each branch's own explicit node-id
set from the tree, never by which pixels fall inside a padded bbox —
confirmed with a dedicated overlap test). The one real, accepted
trade-off: because a branch's detail page crops the ORIGINAL full-image
raster via a plain rectangular window (the same technique H2's own
whole-image tiles already use — never a second, re-encoded per-branch
image), a detail page CAN show a few pixels spilling in from a very close
neighbour at the crop's edge. This is strictly LESS cross-branch bleed
than H2's own uniform grid ever had (a shared uniform tile could contain
MULTIPLE full branches with zero visual distinction at all) — never a
regression, and never affects which nodes are considered a branch's own
CONTENT for coverage/validation, only the raster framing at a crop's
extreme edge. Documented in code comments and the test's own docstring
rather than engineering pixel-level masking for a cosmetic, strictly-
improved-over-H2 edge case.

**4. H3A compatibility — confirmed, no code change.** Scope resolution
(`scope.py`) and `build_export_tree` are completely untouched by H3B;
`_branch_groups_from_tree` only ever reads the ALREADY-scoped/pruned tree
it's handed. Added tests proving this generalizes correctly through the
REAL `resolve_export_scope` → `build_export_tree` pipeline: a
`selected_branches` scope picking two DEEP, disjoint nodes (neither a
direct child of the true root) produces exactly 2 branch groups, each
correctly including its own context ancestor and never an unselected
sibling or the true root itself; selecting a parent AND its own
descendant together dedupes to one group (matching `resolve_export_scope`'s
own existing dedup, never a duplicate/overlapping branch); `mode=
"map_and_outline"` still places every outline page strictly after every
map page (overview + any branch-aware detail pages), unaffected by H3B,
since only the inside of the map-page step changed.

**5. Diagnostics — real gap, fixed.** When `branch_aware_grid_search`
returned `None` (branch-aware couldn't do it either), the caller had NO
measurement of how close branch-aware actually got — `best_min_pt_found`
in the warning fell back to silently reporting only the whole-image
attempt's own number, understating what was actually tried. **Fix:** new
`branch_aware_grid_search_verbose` (the existing `branch_aware_grid_search`
is now a thin wrapper over it) returns `(result, best_min_pt_attempted)` —
a REAL measurement from every budget every branch tried, even ones that
never found a target-meeting candidate, even when the eventual failure
was only the total page COUNT exceeding the ceiling (every branch had
already individually succeeded). `best_min_pt_found` in the warning is
now `max(whole_image_best, branch_best_attempted)` — the best REAL number
from whichever attempt got closer, 0.0 only when truly nothing was ever
measured, never a number implying a search that didn't run.

**Resource/regression:** re-measured H2-vs-H3B peak RSS (subprocess-
isolated, 3 fresh runs after the review fixes): delta ranged -2.2% to
+2.0% — noise-band, no material regression. Combined test count after
this round: 192 passed (26 new/extended H3B tests + 166 pre-existing
H2/H3A). `page_ceiling` stayed 12 throughout — root's own detail region,
when added, counts toward the SAME budget, never a separate allowance.

**Prevention:** when a new tiling/partition strategy deliberately excludes
one entity (here: the root) from every group it creates, that entity's
OWN readability needs an explicit check — "every group meets target" is
not the same claim as "every rendered thing is readable" the moment
something is excluded from every group by design. And when a diagnostic
field can be fed by TWO different attempts (here: whole-image vs
branch-aware), make sure a failure in the SECOND attempt doesn't
silently discard everything the second attempt actually measured just
because the simpler/older attempt's own number is still available as a
fallback.

## Export Studio scope preview survived an in-place Mind Elixir refresh (H3B.1, fixed 2026-10-16)

**Symptom:** in one app session, open Map A (11 nodes), open/close Export
Studio, switch to Map B (57 nodes), then reopen Export Studio. The footer and
review step still reported 11 nodes, while the real PDF job correctly resolved
57. Switching B → A could retain B's count in the same way.

**Root cause:** `MindElixirView.jsx` intentionally creates one Mind Elixir
instance and calls `mind.refresh(mindData)` on map switches. That mutates
`mind.nodeData` without changing the `mind` object identity.
`ExportStudioDialog.jsx` memoized `scopeResult` and `estimated` using `mind`
plus scope/selection inputs; when those inputs were unchanged, React reused the
old preview. `mapId` alone would still be unsafe because the prop can change one
render before `refresh()` commits the new tree. It also would not cover an
updated node structure with the same map id.

**Fix/freshness contract:** `canvasReadyId` gates preview resolution so a map
transition shows a not-ready status until the live instance has actually been
initialized/refreshed for that map. The dialog's closed → open edge is the
explicit preview-snapshot revision: it re-reads the live tree even when both
the Mind Elixir identity and map id are stable, while avoiding traversal on
unrelated renders. The export confirmation click resolves once more and
compares both the included-node signature and a structural/content signature
with the displayed snapshot; if the tree changed while the modal was open,
export is blocked, the preview is refreshed, and the user confirms again. The
existing `effectiveVisibleOnly`, sticky
selection, root-only and branch-scope contracts remain the single inputs to
both resolutions.

**Regression:**
`MindElixirView.exportScopePreviewFreshness.test.jsx` exercises a real mounted
viewer through A(11) → B(57) → A, proves the Mind Elixir instance is reused,
and covers an in-place same-map refresh. `ExportStudioDialog.scopeFreshness.test.jsx`
proves the not-ready state and confirmation-time mismatch guard. Existing
opening-scope, selected-branches, visible-only, root-only and selection-lifecycle
suites protect their prior semantics.

## PyMuPDF embedded RGBA map rasters were stored as raw PDF streams (H3C, fixed 2026-10-17)

**Symptom:** PDF pagination and image-XREF reuse were correct, but a 57-node
production-browser export was 28,162,621 bytes even though its 5066×1350 source
PNG request was only 729,172 bytes. The earlier reported production map
was 84,504,157 bytes for seven pages.

**Root cause:** `Page.insert_image(stream=<RGBA PNG>)` decoded the capture into
one RGB image XObject and one alpha soft mask. Reusing that XREF across overview
and detail pages prevented duplication, but `_serialize_pdf_impl` finished with
plain `doc.tobytes()`. PyMuPDF therefore wrote both decoded streams without a
filter: 20,517,300 raw RGB bytes plus 6,839,100 raw alpha bytes for the measured
fixture. Page count was not the size multiplier; the single uncompressed raster
was.

**Fix:** finalize with `doc.tobytes(deflate=True)`. This losslessly compresses
eligible PDF streams after all pages have reused the same image XREF. It does
not resize/re-encode the frontend PNG, alter decoded dimensions, touch geometry
coordinates, change pagination, or add a dependency. On the exact downloaded
artifact, the result was 886,057 bytes (31.78× smaller) with identical rendered
page hashes, identical extracted text, six unchanged pages, and one unchanged
image XREF. Eleven controlled fixtures measured 9.8×–48.23× reductions, no
material peak-RSS change, and 61–384 ms additional serialization time.

**Prevention:** PDF image deduplication and PDF stream compression are separate
contracts. Tests must inspect the actual image and soft-mask XRef dictionaries,
not infer storage efficiency from source PNG size or XREF count. Keep a
representative RGBA regression fixture that fails when the main image is not
Flate-filtered or the alpha mask is left raw, and compare rendered pages before
and after any future serializer optimization.

## Checkbox export treated checked parents as whole subtrees (fixed 2026-10-19)

**Symptom:** checking nodes on one side could export unchecked children,
siblings, the opposite side, and the global mind-map root. A checked parent also
absorbed an explicitly checked child, so preview counts, image membership, PDF
outline membership, and job `node_count` could no longer describe what the user
actually ticked.

**Root cause:** checkbox export reused the historical branch-root model:
document payloads defaulted `include_descendants` to true, frontend and backend
normalization dropped selected descendants when an ancestor was selected, and
both export-tree builders forced the stored global root as their presentation
root. Image rendering inherited that projection, so pruning still retained an
unnecessary ancestor path and layout space.

**Fix:** `selected_branches` now explicitly sends `include_descendants:false`.
Both resolvers preserve `explicitSelectedIds`, set `includedIds` to exactly that
set, compute the selected nodes' lowest common ancestor as
`presentationRootId`, add only the paths from each selected node to that LCA as
`contextIds`, and render `includedIds ∪ contextIds`. Export-only trees are
re-rooted at the real LCA without mutating stored nodes or inventing a synthetic
visible root. The backend recomputes all membership from authoritative saved
nodes. Explicit legacy `include_descendants:true`, `current_branch`, full, and
visible contracts remain compatible.

**Regression:** paired FE/BE fixtures cover siblings, parent+child, a single
node, deep/collapsed paths, left-only and cross-side selections, filtered
relations, and legacy subtree behavior. Chromium at 69% verifies real SVG/PNG
and both PDF modes; PyMuPDF checks embedded image pixels, geometry membership,
outline identity, node count, pagination, and lossless stream compression.

## Exact checkbox scope could widen when descendant policy was omitted (fixed 2026-10-20)

**Symptom:** a caller that supplied `selected_branches` but omitted the
descendant flag was treated as a historical subtree request. A second state
hazard let an already-open Export Studio session follow later mutations of the
canvas selection Set instead of retaining the IDs confirmed by the user.

**Root cause:** image-export parameters and the HTTP route inherited the old
`include_descendants=true` default, while the dialog repeatedly dereferenced a
live React prop through preview and export confirmation.

**Fix:** omission now fails closed to exact membership only for
`selected_branches`; an explicit `true` still selects legacy subtrees. Export
Studio snapshots checked IDs on each closed-to-open edge and uses that immutable
array for preview, image capture, geometry and document payloads. Offscreen
canonical rendering verifies its node identity set before capture and aborts on
any mismatch.

**Regression:** a deterministic four-child fixture covers all six child pairs
at 69% with mouse and keyboard selection, repeated exports, cache reload, quick
and manual format paths, and parent select/unselect behavior. FE and backend
tests separately cover omitted versus explicitly true descendant semantics.

# PR #79 pre-merge boundary review: omitted versus null and DOM identity

- JSON `null` cannot be distinguished from an omitted field with `dict.get()`.
  For `include_descendants`, test key presence first; omission receives the
  scope-specific default, while an explicitly supplied non-boolean is a 400.
- An offscreen membership assertion must not skip validation when no DOM IDs
  are found. Real Mind Elixir topics expose both `nodeObj.id` and
  `data-nodeid`; require one identity per topic, exact element count, unique
  IDs, and exact membership before capture.

## Fixed print MediaBoxes waste space on ultra-wide shallow maps (H4, fixed 2026-10-21)

**Symptom:** automatic landscape orientation correctly maximized the scale of
a 2436×296 map on A4, but the map could occupy only 17.98% of the usable page
area because its 8.23:1 aspect ratio remained far wider than an A4 landscape
page. The effective median label size was 7.51 pt and large bands of vertical
whitespace were mathematically unavoidable on that print sheet.

**Root cause:** orientation can only swap the two fixed page dimensions; it
cannot make a fixed A4/A3 MediaBox match the content aspect ratio. Centered
contain-fit was already correct, so stretching, cropping, or another
orientation heuristic would trade whitespace for distortion or lost content.

**Fix:** add the opt-in `content_fit` PDF page size for screen viewing. Its map
overview uses a content-shaped MediaBox with the selected padding, targets a
12 pt median label when geometry is available, never scales below automatic
A4, never enlarges beyond source pixels, and caps every page edge at 1440 pt.
Print A4/A3 code paths are unchanged. When the cap prevents a readable
overview, existing H2/H3B detail pages remain standard A4; outline pages also
remain standard A4 portrait. H3C still embeds one raster XREF and serializes
with lossless deflate.

**Measured regression:** the 2436×296 fixture moves from 17.98% to 100% map
placement occupancy, 7.51 pt to 12 pt median labels, and five pages to one.
The 5066×1350 fixture remains bounded at 1440 pt and retains six A4 detail
pages. Deterministic balanced, tall, exact-three-node, and Vietnamese fixtures
verify no distortion, clipping, topology loss, or exact-scope change.

## Cancelling during client-side PDF capture could still create a job (fixed 2026-10-21)

**Symptom:** Export Studio showed “Hủy xuất” while preparing a PDF map image,
but cancelling before the create-job request did not stop the pending capture.
After capture completed, the stale attempt could still create a backend job and
download a file. Switching maps in the same window had the same risk.

**Root cause:** the attempt AbortController was created only after the backend
job existed. Local capture, scope payload creation and the create-job request
therefore had no shared cancellation identity.

**Fix:** create one attempt-scoped AbortController before capture, pass its
signal into the create-job request, and verify both the signal and attempt key
after every asynchronous boundary. Map switches and cancellation invalidate
the attempt before aborting it; a late create response is best-effort cancelled
and can never update UI state or trigger a download.

**Regression:** deferred-capture tests cancel and switch maps before resolving
capture, then assert zero create-job calls and zero downloads. The API-client
test verifies that the create POST receives the attempt signal.

## Live integration workflow failed before creating a job (fixed 2026-10-22)

**Symptom:** every recorded `live-integration.yml` run failed immediately with
zero jobs, zero check runs and no downloadable logs. Neither the weekly schedule
nor manual dispatch had ever reached a runner.

**Root cause:** the EC2 step referenced `secrets.EC2_HOST` directly in its
step-level `if` expression. GitHub rejected the workflow at validation time
with `Unrecognized named-value: 'secrets'` because the `secrets` context is not
available there.

**Fix:** the step condition now uses only `github` and typed `inputs`, while
`EC2_HOST` is scoped to the probe step through `env` and checked inside its
shell. Missing configuration and disabled probes report explicit skip states;
EC2 failures remain non-blocking but are labeled `FAILED_NON_BLOCKING`. The
unused FPT input now reports `SKIPPED_NOT_IMPLEMENTED` instead of implying a
provider check occurred.

**Regression:** actionlint validates the GitHub expression contexts, and the
required backend contract suite asserts that schedule/manual triggers and both
inputs remain present, no `if` references `secrets`, and all honest skip states
remain encoded in the workflow.
## Workspace header claimed a Study library link that did not exist (fixed 2026-10-25)

**Symptom:** Authenticated users had no visible route from the main Workspace to
`/app/study`. The header exposed Chat/Mind Map/Summary and the separate
`StudyToolsMenu` (Tutor/Timeline/Knowledge), while a stale comment claimed the
wordmark cluster already contained a real Study library link. `Alt+S` worked,
but undiscoverable keyboard shortcuts are not visible navigation.

**Root cause:** A previous header relocation removed the actual `<Link>` but
left its explanatory comment and shortcut branch behind. Review/tests verified
the three mode tabs and tool menu ownership, but never asserted that the
cross-route library destination remained rendered at desktop and narrow widths.

**Fix:** Added a distinct, responsive `Thư viện học tập` link in
`MainLayout.jsx`, adjacent to the wordmark and separate from `StudyToolsMenu`.
Desktop shows its text; tablet/mobile retain a named 40×40 BookOpen link. The
active client-side workspace mode is mirrored into the existing `?tab=` remount
seed so browser Back returns to the same pane without routing or unmounting the
three `WorkspaceContainer` panes during normal mode switches.

**Regression:** `FE/e2e/study-library-navigation.spec.js` registers through the
real UI, verifies the desktop label, keyboard order, real click to the library,
browser Back with mode restoration, exactly three mode tabs, and a visible,
in-viewport mobile entry point.

**Prevention:** When comments or shortcuts claim a visible navigation owner
exists, include a browser assertion for the rendered link and its destination.
Keep cross-route destinations separate from contextual tool menus.

## StudyMap proportional mobile zoom fell below its own legibility floor (fixed 2026-10-26)

**Symptom:** At a 320px canvas the existing `(width / 500) * 0.8` rule produced
`0.512` zoom, making the 12px detail tier render near 6px even though the map
opened only to depth one.

**Root cause:** The narrow-canvas calculation was clamped to the engine-wide
interaction minimum (`0.25`) instead of the visual grammar's mobile reading
minimum (`0.65`). Those limits serve different purposes.

**Fix and prevention:** StudyMap now clamps its initial narrow-canvas zoom to a
dedicated `MOBILE_SCALE_MIN = 0.65`. The Round 4 visual-grammar regression pins
that value together with `initialDepth={1}` and the 44px touch target. Keep
interaction limits and readable initial-layout limits as separate constants.

**Follow-up — the clamp above never actually ran (found and fixed same day):**
live-browser verification (`fixture-harness`-style mount of `StudyMapView`
against a mocked `getDocument`/`listStudyMaps`/`getStudyMap`/`listChunks`)
showed the SVG `transform` staying at the hardcoded default
(`translate(120,300) scale(0.8)`) at both 390px and 320px, never reaching
`0.65` — the fix above was correct in isolation but dead code at runtime.
**Root cause:** the narrow-canvas effect (`useEffect` keyed on
`[map, rd3tProps.orientation, trinhChieu]`, pre-existing "Sprint I fix", not
introduced this round) reads `canvasRef.current`, but `StudyShell` unmounts
that canvas while `loading` is `true`. `setMap(body)` (inside `openMap`,
called from `load()`) commits a render where `map` is already populated but
`loading` is still `true` (the chained `listChunks` await, then `load()`'s
own remaining statements, delay `setLoading(false)` to a *later*, separate
commit) — so the effect's first run after `map` changes finds `el === null`
and bails out. By the next commit, when the canvas actually mounts and
`el` exists, `map`/`orientation`/`trinhChieu` haven't changed again, so the
effect's dependency array looks unchanged and React never re-fires it — zoom
and the orientation-based `translate` silently keep their initial defaults
forever, on every load, independent of canvas width. Confirmed via instrumented
console logging in a live browser session, not inferred.
**Fix:** added `loading` to the effect's dependency array so it re-evaluates
once the canvas actually mounts. Verified live: SVG transform now reads
`translate(63.07,315) scale(0.65)` at 390px and clamps identically at 320px.
Re-ran `npx vitest run` (182 files / 1673 tests, unchanged), `npm run build`,
`npm run lint:ratchet` (56 ≤ baseline 67, unchanged) after the fix — no
regressions. This also fixes the orientation-based `translate` centering for
*every* screen size, not just the mobile zoom floor — it was equally dead
code before, just less noticeable since the hardcoded default translate
`{x:120,y:300}` happens to look tolerable on common desktop widths.
**Residual, disclosed, not fixed this round:** even with the zoom clamp now
actually applying, the smallest ("example"/detail) tier's `12px` font-size at
the `0.65` floor renders at an effective `~7.8px` font-size (measured glyph
bounding-box height ≈ 10.2px, using the same font's own box-to-em ratio
measured on the root node). This is a large improvement over the pre-fix
`~6.1px` effective size, but does not clearly clear a strict "never below an
effective rendered size of 11px" reading of the visual-grammar spec,
depending on whether "effective rendered size" means CSS font-size or visual
glyph height. Flagging as a measured, disclosed shortfall rather than
resolving it unilaterally — a further bump to `MOBILE_SCALE_MIN` or a
larger minimum font-size for the deepest tier would close the gap but is a
visual-grammar policy call, not a mechanical fix.

## Round 4 four-tier grammar does not survive branch/selection-scoped exports (fixed in Round 4.1, 2026-10-27)

**Symptom:** found by independent Round 4 technical review (Codex 2), verified
directly against source. In `current_branch` and `selected_branches` export
scopes (the two non-"full" `ExportStudioDialog` scopes that build an
offscreen record projection — see the Round 4.1 scope correction below for
why `visible` was never actually affected), level-2 concept nodes render in
the exported image as 12px, transparent, borderless "leaf" nodes — the old
pre-Round-4 look — instead of the live canvas's 13px bordered card. Depth-1
branch nodes promoted to the export root also keep the old `4px` uniform
`--topic-padding` instead of the new `6px 12px` section padding.

**Root cause:** `FE/src/utils/mindmapImageExport.js:291` computes a
THREE-bucket `sourceRoles` map (`depth === 0 ? "root" : depth === 1 ?
"branch" : "leaf"`) for every non-"full" export scope, to preserve each
node's ORIGINAL semantic role after pruning/re-rooting changes its DOM depth
in the offscreen render (`FE/src/utils/mindElixirAdapter.js:111-115` reads
this into a `data-export-source-role` attribute). `mindmap.css:162`'s
`.mm-export-offscreen me-tpc[data-export-source-role="leaf"]` rule is
*not* scoped to the promoted root (unlike the sibling `branch` rule at
`mindmap.css:149`, which correctly only matches `me-root me-tpc[...]`) — it
matches every leaf-role node anywhere in the exported tree. Its specificity
(`.mm-export-offscreen` class + `[attr]` + `me-tpc` type ≈ (0,2,1)) beats the
new depth-selector four-tier rules at `mindmap.css:109-139` (e.g.
`.me-container me-main me-wrapper me-wrapper > me-parent > me-tpc` ≈
(0,1,5) — more type selectors, but one fewer class/attribute selector wins
first). Before Round 4 this was invisible: the old CSS only had one visual
treatment for "anything past branch depth," so the pre-existing `leaf` role
override and the old depth-based CSS looked identical. Round 4 splits that
single old tier into two visually distinct ones (concept/example), which is
exactly what *exposes* the latent over-broad selector as a real regression —
the underlying bug (the rule's missing `me-root` scope) predates this round.

**Why Round 4 couldn't fix it in scope:** a real fix needs the offscreen DOM
to carry the node's true four-tier role (root/section/concept/detail), not
the existing three-bucket one — that requires editing `sourceRoles` in
`mindmapImageExport.js:291`, which was an explicitly forbidden file for
Round 4 ("all export-pipeline files"). No CSS-only change could recover the
missing distinction: the attribute itself didn't carry it.

**Scope correction:** Round 4's own report over-stated the blast radius as
`current_branch`/`selected_branches`/`visible`. Re-verified while fixing
this: `exportMindmapImage`'s top-level dispatch only routes `"full"`,
`"current_branch"` and `"selected_branches"` through the record-based
`sourceRoles`/`exportSourceRole` projection at all (`scopeType ===
"visible"` is excluded from that condition). `"visible"` scope captures
`mind.map` — the REAL live DOM — directly via `snapdom`, with no offscreen
clone, no projection, and no `data-export-source-role` attribute ever set;
it was never affected by this bug and needed no fix. Confirmed by the "full"
and "visible" tests in `mindmapImageExport.visualRoleFidelity.test.js`.

**Fix (Round 4.1):** added a SEPARATE, additive `visualTiers` map
(root/section/concept/detail) to `sourceProjection()`'s return, computed
from the exact same original-depth data `sourceRoles` already derives from
— `sourceRoles`/`exportSourceRole` are left completely untouched, since a
separate, pre-existing, deliberately-3-tier appearance-preset system
(`mindMapAppearanceLiveApply.js`'s `resolved.node[node.exportSourceRole ||
roleForDepth(depth)]`, keyed only on `{root, branch, leaf}`) reads that
exact field and would break on an unrecognized 4th role value.
`markSourceVisualRoles()` now reads `visualTiers` directly from the scoped
record's own `exportProjection` (by node id), not from
`instance.nodeData`'s adapter-attached `exportSourceRole` — so no change to
`mindElixirAdapter.js` was needed at all. `mindmap.css`'s two role-override
rules became three (section/concept/detail), deliberately NOT scoped to
`me-root` (pruning shifts every descendant's depth under a promoted root,
not only the promoted node itself, so every tier-carrying node needs the
override). The genuine-root rule's `:not(...)` guard was widened to the
same three values, so a promoted section/concept/detail node never gets the
big blue global-root treatment merely by sitting at the DOM root position.

**A second, real defect found via real-browser verification (not caught by
unit tests):** the first implementation of the "section" role override set
font/padding/border/radius correctly but no explicit `background`/`color` —
which happened to look correct off-root (mind-elixir's own non-root
"branch"-level library default already resolves to the right white/ink
look) but was WRONG when a section was genuinely promoted to the `me-root`
DOM slot: mind-elixir's library-level base CSS unconditionally backgrounds
`me-root me-tpc` with `--root-bgcolor` (blue), and nothing in the new rule
countered it. A live capture of `selected_branches` exact mode (`A1`+`A2`
selected, promoting their shared parent section `A` to the structural root)
measured a real `rgb(18,108,242)` background on the promoted section —
confirmed via `getComputedStyle` on the actual offscreen DOM scene, not
simulated. Fixed by adding explicit `background: var(--main-bgcolor)
!important; color: var(--main-color) !important;` to the section-role rule,
mirroring what the concept/detail roles already had. This is exactly why
the fix was verified against a REAL exported PNG/SVG and a REAL offscreen
DOM (jsdom's `FakeOffscreenMind` test harness has no real stylesheet
cascade, so it structurally cannot catch a library-default-leaking-through
bug like this one).

**Status:** FIXED. Verified via: 6 new unit tests in
`mindmapImageExport.visualRoleFidelity.test.js` (including a genuine
root-promotion case and a membership negative case), validated red→green
against the pre-fix code; real-browser captures of `full`/`current_branch`
(concept-rooted and section-rooted)/`selected_branches` (exact mode,
single- and multi-node promotion) scopes, in both PNG and SVG format, light
and dark theme, and with a non-default ("pastel") appearance preset layered
on top — all measured via `getComputedStyle` on the real offscreen export
scene and screenshotted from the real decoded output image. Evidence in
`docs/ui-ux-v4-design/round4-qa-evidence/export-fidelity/`.

## MindElixir cannot structurally distinguish a third connector tier (known limitation, not fixed)

**Symptom:** found by Agy's Round 4 visual-grammar checklist pass. StudyMap's
connectors have three visually distinct tiers (trunk/branch/leaf, 2px/1.5px/
1.2px). MindElixir's connectors only have two (`.lines` at 2px, `.subLines`
at 1.5px).

**Root cause:** verified against `mindmap.css:216-217`'s own documented
rationale and confirmed independently — mind-elixir's renderer groups only
root-level edges into one `.lines` SVG; it flattens *every* deeper edge
(branch→child and everything below) into one per-branch `.subLines` SVG
covering its whole subtree. There is no third DOM/SVG grouping to hang a
third CSS tier off of without patching the library's own rendering internals,
which prior rounds have established as out of scope (no library patches).

**Also checked and ruled out:** Agy also flagged a missing explicit
`fill: none` on MindElixir's connector paths. Verified false — mind-elixir's
own `MindElixir.js` sets `fill="none"` as an inline SVG attribute on every
connector path at construction time (`setAttribute("fill", "none")`), so no
CSS declaration is needed or would add anything; StudyMap needs the explicit
CSS version because its own `react-d3-tree`-rendered paths don't set that
attribute inline.

**Status:** disclosed as a known, pre-existing, structural MindElixir
limitation — not a Round 4 regression and not fixable within this round's
authorized files without patching library internals.
# (ĐÃ SỬA 2026-10-27) Kết quả quiz đang chấm vẫn lộ điểm tạm như đã chấm xong

**Triệu chứng:** Attempt ở trạng thái `submitted` vẫn vẽ `score`, phần trăm và số câu
đúng/sai nếu payload trung gian có các trường đó, khiến điểm tạm trông như kết quả cuối.

**Nguyên nhân:** `QuizResult` có banner "Đang chấm" nhưng `ScoreBoard` vẫn đọc trực tiếp
các trường điểm cho mọi trạng thái. Presentation không khóa dữ liệu theo trạng thái chấm.

**Fix + phòng ngừa:** Khi `status === "submitted"`, chỉ hiện trạng thái đang chấm và dấu
`—`; chỉ attempt `graded` mới có điểm, thống kê, mastery và đường xem câu sai. Regression
`QuizResult.round7.test.jsx` cố ý đưa điểm giả vào payload `submitted` và khẳng định nó
không xuất hiện.

# Full-page Profile route could leak an unsaved avatar preview on route unmount (fixed 2026-10-27)

**Symptom:** selecting an NKS avatar created a blob URL for the local preview.
Cancel, replace, and save paths revoked it, but leaving the new full-page
`/app/profile` route through Browser Back unmounted `ProfileDrawer` without
calling its close handler, leaving the object URL alive for the rest of the tab.

**Root cause:** resource cleanup was coupled to user actions (`boAnhCho` /
`dongHet`) rather than the owning component lifecycle. The older modal-only
surface normally exited through those actions; making Profile a route added an
independent unmount path.

**Fix and prevention:** keep the active preview in a ref and revoke it from an
unmount-only effect. Any browser resource owned by a routable component (blob
URL, observer, timer, subscription) needs teardown coverage that unmounts the
component directly rather than clicking its own close control.

# Pending Quiz Result exposed provisional per-question grading data (fixed 2026-10-27)

**Symptom:** the pending result hero correctly hid numeric score fields, but the
"Từng câu" section still rendered any early `questions` supplied by the server,
including verdict, correct answer, feedback, and explanation.

**Root cause:** the business-state gate (`status === "graded"`) covered summary
metrics and wrong-answer review, but not the ordinary per-question result list.
The prior pending fixture used `questions: []`, so it could not prove the gate.

**Fix and prevention:** render all answer-key/result detail only after grading is
complete. Pending tests must use a hostile payload containing provisional score,
counts, questions, verdicts, answers, and explanations, then assert none of the
final-result data leaks.

# Quiz tablet rail and semantic controls failed local geometry/contrast checks (fixed 2026-10-27)

**Symptom:** at 768–820px the five-column question grid needed 184px inside a
140px rail content box, so its last button escaped the rail even though the page
itself had no horizontal scrollbar. The destructive CTA, several light Quiz
status labels, and multiple mobile actions also missed their 4.5:1 or 44px
acceptance thresholds.

**Root cause:** responsive QA checked only document-level overflow and visual
screenshots. It did not compare every child rectangle to its immediate content
box, composite translucent badge backgrounds, or measure actual hit rectangles.

**Fix and prevention:** the rail now uses three columns and a 176px tablet track,
giving 44.66px contained targets at 768–820px and 56px targets above 1000px.
Scoped Quiz semantic foreground roles and a dedicated destructive CTA role meet
contrast without changing global status tokens. Chromium evidence records local
containment, composed contrast, and hitboxes; future responsive acceptance must
keep those local measurements alongside global overflow checks.

# Round 8 release blockers: async commit boundaries and responsive composition (fixed 2026-10-29)

**Symptoms:** Quiz submission could overtake an in-flight answer PATCH; an image
capture could download after its map/dialog session was invalidated; the global
header overflowed at 320px and 1024px; and Library complete-tools bypassed index
readiness while tablet menu rows measured only 40px.

**Root causes:** queue emptiness was mistaken for server acknowledgement; the
capture utility owned the irreversible browser download; header expansion was
tied to Tailwind's 1024px breakpoint instead of measured content width; and
Library readiness existed only on the primary/quick entry points, not as a
shared destination policy.

**Fix and prevention:** Quiz now serializes saves and awaits the active tail plus
newer local versions before one guarded submit. Image export returns a prepared,
disposable artifact and the dialog commits its download only after attempt
validation. The header stays compact through 1100px without reducing 40px
header controls, with the 320px Library fallback in the StudyMap menu. Library
tools use one artifact-aware readiness policy, keep Details/management and
existing artifacts reachable, and use 44px menu rows with bottom-edge flipping.
Deferred-promise and real-Chromium regression coverage pins each boundary.

# AI grader outage reduced learner score and looked final (fixed 2026-11-02)

**Symptom:** when short-answer AI grading returned no trustworthy verdict, the
answer remained null but still counted in the attempt maximum. One correct
objective answer plus one unavailable AI grade displayed 1/2 = 50%, while an
all-outage quiz displayed 0%.

**Root cause:** the grading service correctly omitted infrastructure failures
from its graded-answer list, but totals independently rebuilt the maximum from
the quiz's full question count. Consumers also treated status `graded` as proof
that every question had been graded despite durable `ungraded_count`.

**Fix and prevention:** totals now derive earned and maximum score from the same
valid-verdict set; zero graded questions have a null percentage. Payloads expose
additive `grading_complete`, provisional attempts are excluded from attempt-level
progress averages/comparisons, and UI explicitly labels incomplete results.
Real Flask/Postgres/browser coverage pins outage, reload, response preservation
and account isolation.

# Export Studio footer duplicated the step rail (fixed 2026-11-04)

**Symptom:** the desktop footer exposed `Tiếp tục`, `Hủy`, and the format action
even though the persistent step rail already navigated every mounted settings
section; the appearance persistence action used the ambiguous label
`Áp dụng cho sơ đồ`.

**Root cause:** the persistent Preview Bench retained the forward button from
its earlier wizard lifecycle. Responsive CSS hid `Tiếp tục` on phones, masking
the duplicate desktop path.

**Fix and prevention:** the idle footer has exactly two actions, `Hủy` and
`Xuất <ĐỊNH DẠNG>`; the rail is the only section navigator (mouse, Enter,
Space). The lifecycle states keep their existing contracts unchanged (owner
decision A4): `Hủy xuất` while a server job runs, `Thử lại` after an error,
`Đóng` + `Xuất lại` + `Tạo bản xuất mới` after completion. Appearance
persistence is `Lưu giao diện cho sơ đồ` with the same PATCH and disabled
rules. Real-download artifact gates verify the UI cleanup does not alter
exported files.


# Percentage units named the wrong quantity, and a merge dropped one (fixed 2026-11-09, PR #137)

**Symptom:** PR #137 (W2-2) labelled every score percentage "câu đúng"
("75% câu đúng"), its own new test `summary coverage insight names 'đã có'` failed
in CI, and Practice's score seal announced "Đạt 0 phần trăm câu đúng" while the
page itself said "Chưa chấm được".

**Root cause:** (1) `percentage` is `score / max_score * 100` with `partial` = 0.5
point (`BE/app/domains/attempts/grading.py`), so one correct + one partial answer
is 75% while `correct_count` is 1: it measures points, not correct answers.
(2) The merge of main into the branch (`dd7ee0d`) resolved the
`LearningDashboard.jsx` conflict back to main's bare `{baoPhuTomTat}%`, silently
dropping the `% đã có` that `3bc27b9` added; the test came through untouched.
(3) The new Practice `label` interpolated `graded.percentage ?? 0`, turning "no
graded question" into a score of 0, unlike QuizResult's three-state guard.

**Fix:** score percentages say "% điểm" (visible and `aria-label`: "Đạt N phần
trăm điểm", provisional "Kết quả tạm thời N phần trăm điểm trên các câu đã chấm");
coverage keeps "đã có", readiness keeps "sẵn sàng". The Library overview
(`DocumentList.jsx` "Điểm trung bình") shows the same `average_percentage`, so it says
"% điểm" too (found by the independent review). The summary-coverage suffix is
restored. Practice's seal says "Chưa có điểm" when nothing could be graded, and a
genuine graded 0% is still announced as "Đạt 0 phần trăm điểm". No API, grading or
calculation change.

**Regression:** `QuizResult.percentUnits.test.jsx`, `Practice.percentUnits.test.jsx`
and `LearningDashboard.percentUnits.test.jsx` pin all-correct, correct + partial =
75% điểm (while "Đúng 1"), genuine 0%, provisional and all-ungraded states, and the
dashboard average; each fails if its bug is reintroduced.

**Open copy decision (owner):** the result page's "Đúng / Sai" counters come from
`correct_count` / `incorrect_count`, and the backend counts a partial answer as
incorrect, so a learner can see "Đúng 1 · Sai 1" next to "75% điểm".

# Quiz Result showed a partial answer as "Sai" next to "% điểm" (fixed 2026-11-09, owner follow-up to PR #137)

**Symptom:** with one correct and one partial answer the result page read
"Đúng 1 · Sai 1 · 75% điểm". The percentage is right; the counter is not.

**Root cause:** `ScoreBoard` displayed the backend's `incorrect_count` as "Sai", and
`grading.py` `totals()` counts `partial` inside `incorrect_count` (only `correct` is
counted separately). The page already received every question's `verdict` but did not
use it for the counters.

**Fix:** `verdictBreakdown(result)` counts `correct` / `partial` / `incorrect` from
`questions[].verdict` and is used only when it reproduces the backend's own totals
(`correct == correct_count`, `partial + incorrect == incorrect_count`), the list covers
every question, no verdict is unknown and the null verdicts equal `ungraded_count`
(review: otherwise a question with a stale ungraded count vanished from every counter).
In the combined fallback the server totals are used only when they form a valid
partition (whole numbers ≥ 0, `correct_count + incorrect_count ≤ total_questions`); then
"Chưa chấm" is the remainder and the visible counters add up to "Số câu" (invariant test).
Null, negative, non-integer or over-counted totals are not repaired: the counters read "—"
and nothing is derived (scope cap after three review rounds).
The board then shows "Đúng", "Đúng một phần"
(only when > 0) and "Sai". Otherwise it shows "Đúng" + a combined "Chưa đúng"
(= `incorrect_count`) instead of a wrong "Sai". Ungraded questions keep "Chưa chấm".
While grading, the labels stay "Đúng" / "Sai" with "—". The review action, which lists
partial and incorrect answers (membership unchanged), is renamed "Xem lại câu chưa đúng"
(owner decision), so it no longer contradicts "Sai 0"; its empty state says "Không có câu
chưa đúng cần xem lại". "Chưa đúng" for the fallback is also an owner decision. No
backend, API, score or percentage change.

**Regression:** `FE/src/pages/study/QuizResult.partialCounter.test.jsx` (14 cases:
all correct, all incorrect / 0%, correct + partial = 75%, partial + incorrect, all
partial, provisional, all ungraded, grading, four missing/inconsistent/unknown-verdict
fallbacks, labels + wrapping row) and `FE/e2e-fixture/quiz-result-partial-counter.spec.js`
(1440 / 390 / 320 px, counters on screen, no horizontal overflow). Behavioural mutations
(double-counting the partial, dropping the partial counter, labelling the fallback "Sai",
skipping the consistency check, ignoring an unknown verdict) each fail at least one test.

**PR #148 hardening (2026-11-10).** Two holes in `verdictBreakdown()` at `272c0d1`:
(1) the totals were compared as `Number(result.correct_count || 0)`, so a **null**
`correct_count` / `incorrect_count` matched a derived 0 and the split was shown
(e.g. one incorrect answer, `correct_count: null` showed "Đúng 0 · Sai 1"); a string
`total_questions` ("2") passed the `Number()` length check the same way.
(2) `verdict in counts` accepted inherited keys, so `"toString"`, `"constructor"`,
`"hasOwnProperty"`, `"__proto__"` were "known" and the question vanished from the split;
and `VERDICT_LABEL["__proto__"]` returned `Object.prototype`, which **crashed the page**
("Objects are not valid as a React child").
Root cause: coercion and `in` on server data. Fix: strict `===` against the raw totals
(only `ungraded_count` may be absent = 0, the backend contract), and an explicit
`VERDICTS` whitelist for both counting and the label lookup (`verdictLabel()`).
Regression: 12 cases in the "PR #148 hardening" block (null correct/incorrect, invalid
total_questions string/null/negative/fractional, zero-count boundary, five bogus
verdicts, bogus verdict + invalid totals, whitelisted verdicts). Mutations M7–M11
(coercion back, `Number()` length, `in`, label lookup without whitelist) each fail.
Prevention: never coerce a server count with `|| 0` before comparing it, and never test
membership of untrusted strings with `in` / bracket lookup on a plain object.
Codex review 5 found the same crash on the topic-mastery list (pre-existing on main):
`MASTERY_LABEL[m.status]` with `status: "__proto__"` rendered `Object.prototype`. Fixed with
`Object.hasOwn(MASTERY_LABEL, m.status)` (unknown statuses still show the raw string);
regression "review 5: a mastery status that is an inherited key does not crash the page"
(`__proto__`, `constructor`, `toString`) plus a known-status label check; mutation M12.

### `CI / required` went green while `detect-changes` was `abandoned` (PR #148, 2026-11-10)

PR #148 run 42673104752 attempt 2, during the GitHub incident "Incident with Actions and
Checks API": `detect-changes` came back `abandoned`, so every test job was skipped, and
`CI / required` (the **only** check branch protection requires) printed "All active CI
checks succeeded" on `abandoned success skipped skipped …`. E2E Critical Flows never ran.
Deploy was not at risk (deploy.yml requires `workflow_run.conclusion == 'success'`, and the
run concluded failure), but a merge would have been allowed.

**Root cause:** the inline gate only rejected `failure` / `cancelled`. Every other result
(`abandoned`, unknown values, a missing job) and every `skipped` counted as a pass, with no
notion of which jobs the path filter made required. Same class as the PR #39 entry above
(a skip counted as a pass).

**Fix:** `scripts/ci_required_gate.py` (stdlib) evaluates `toJSON(needs)` + `github.ref`:
`detect-changes` must be `success` with outputs exactly 'true'/'false`; the always-on jobs
(security, deploy-script-tests) must succeed; each conditional job is required on main or
when one of its path outputs is 'true' (model mirrors each job's `if:`), and then must be
`success`. Optional jobs may be `skipped` or `success`. Missing, unknown, `abandoned`,
`failure` or `cancelled` fail. `ci-success` keeps `if: always()`; a checkout failure fails it.

**Regression:** `scripts/tests/test_ci_required_gate.py`, run inside `ci-success` on every
CI run: 28-scenario matrix (FE-only / BE-only / shared / docs-only PRs, main push, real
attempt-2 and attempt-3 log lines, detect-changes abandoned / skipped / bad outputs,
unexpected skips of FE / BE / E2E / docker jobs, missing, cancelled, failure, abandoned,
unknown, unmodelled job) plus a drift check that ci.yml's `if:`s, `needs:` and the
ci-success wiring match the model. A/B against the old bash gate: old wrong in 16/28,
new 0/28. Drift/model mutations D1–D8 each fail the suite.

Codex review 2: the drift parser first matched job ids as `[a-z0-9-]+`, so a failing
`new_job:` left out of `ci-success.needs` was invisible and the suite still passed (red
confirmed on the first commit). It now uses GitHub's id grammar `[A-Za-z_][A-Za-z0-9_-]*`
and raises on any job-level line it cannot parse (mutation D10: `new_job`, `NewJob`,
quoted id, malformed header).

agy audit + Codex review 4: the drift check compared only the set of path outputs in each
`if:` and blacklisted `&&`/`!`, so an extra operand (`|| true`, `|| github.actor == ...`)
made a job run where the model says optional (red confirmed on 6391c42). It now requires the
exact set of `||` operands (mutations D14-D16). Every expected-failure scenario also asserts
the reported reason, not only `ok is False`.

**Prevention:** an aggregate gate must check that required jobs RAN, not only that nothing
failed. Adding a job or changing an `if:` now fails the drift test until the gate model is
updated.

### Library primary action clipped at every width >= 768px; Fixture Smoke flaky on doc-2 (post-merge #149, 2026-11-10)

Main 9cbd4fe, run 42769235493: `round6-library-action-matrix` "768px ... primary action on
one line" failed (doc-2 `scrollWidth 237 > clientWidth 218`) and passed on retry, so
`--fail-on-flaky-tests` turned Fixture Smoke and `CI / required` red (deploy skipped, as
designed).

**Root cause (real UI overflow, hidden by a weak measure):** `.study-document-row` gave the
primary action a fixed `220px` column at >= 768px. "Tiếp tục · Hướng dẫn ôn tập" (icon + label)
is 213px of content in Inter 600 against 194px available, so the arrow and both ends of the
label were clipped on every run, also locally and also at 1024/1440. The test only compared
`scrollWidth` with `clientWidth`: with `justify-content:center` the left half of the overflow
is not scrollable and the right half hides inside `padding-right`, so it saw 0-1px and passed.
It also measured right after the Google Fonts swap (trace: last Inter subset arrived ~15ms
before the measurement), so the visible part depended on font metrics/timing -> flaky.

**Fix:** primary column `minmax(220px, max-content)` (both the >= 1024 and the 768-1023 grids)
plus `max-width:280px` on the button (an item's max-content contribution is clamped by its
max-width), reset to `none` on mobile. It grows with the label, the identity/progress columns
absorb the difference (at >= 1024px only the "Tiếp tục" row grows 83 -> 101px because its progress
text wraps), and the cap keeps a future longer label from squeezing the title column.

**Regression introduced and caught in review (do not repeat):** a first cap used
`minmax(220px, fit-content(280px))`. `fit-content()` is a whole track size and is not allowed
inside `minmax()`, so the browser dropped the entire `grid-template-columns`: every row stacked
into ONE column (336px tall) at >= 768px while all 33 geometry tests stayed green, because none
checked the grid itself. The spec now asserts the computed column count (6 / 5 / 3) and a row
height <= 120px; it fails 8/14 on that CSS. The spec now awaits `document.fonts.ready`, runs
each width with the webfont AND with Google Fonts blocked (fallback font), and asserts the
icon + label range lies inside the padding box (<= 0.5px) in addition to the old checks. The
webfont run checks that a loaded Inter 600 FontFace exists (`fonts.ready` resolves on failure
too; `fonts.check()` is TRUE for a family with no registered face, i.e. when the Google
stylesheet is blocked; `fonts.load()` rejects when the font files fail; so: bounded 5s
`fonts.load`, rejection caught, a loaded face required) and is SKIPPED with a reason if Google
Fonts is unreachable (simulated outage: 7 skipped, 7 fallback passed). Every wait is bounded so
a request that never settles cannot time the required test out before it skips (Codex review 4):
`goto` waits for `domcontentloaded` (a stalled `@import` stylesheet holds `load`), and
`document.fonts.ready` is raced against 8s (the fallback run, with every Google request aborted,
must settle). Simulated never-settling stylesheet: 7 skipped / 7 passed in 24s; never-settling
font files: 7 / 7 in 1.9 min, so a third-party outage cannot block the
required gate (the fallback-font run needs no network and always runs). The matrix includes the
1023/767 breakpoint edges (agy audit).

**Regression:** red-before 8/14 on the original CSS (1440/1024/1023/768 x both fonts, doc-2 overflow 12.7 / 8.3px) and 8/14 on the invalid-grid CSS,
deterministic, not flaky; green after; sweep 767-1440 both fonts: no overflow anywhere.

**Prevention:** never prove "fits" with `scrollWidth` on a centred or padded flex box; measure
the content range against the padding box (lessons-learned 2026-10-27), and measure text only
after `document.fonts.ready`, with a fallback-font run for anything with a fixed width.

**Found by the PR #150 CI on Linux (run 42782884155), fixed before merge:** with Google Fonts
blocked, Chromium on ubuntu-latest falls back to DejaVu Sans Bold, where the label is ~257px:
the 280px cap clipped it by 1.6px a side and the 320px full-width button (232px content box) by
12.6px. Worse, those numbers were AFTER flex had shrunk the 14px arrow (10px at >= 768px, 0px at
320px), so the content-box measure under-reported. Fix: `max-width:300px`, `flex-shrink:0` on the
arrow, and at <= 359px 14px text + 8px padding. The spec now also asserts the arrow stays 14px.
Local emulation (DejaVu Sans + letter-spacing to the CI width): old CSS arrow 10.3px / 0px,
new CSS 14px everywhere with no overflow. Windows' fallback (Segoe UI) is narrower, so this
only showed on Linux: never treat one OS's fallback font as "the" fallback.

### Fixture Audit red since #121/#126: stale labels, a retargeting locator, and a real focus loss (2026-11-10)

Baseline on main d912419 (Linux run 42849418300): 526 tests, 514 passed, 12 failed. Three causes:

1. **`round7-1-qa` (3 tests): stale label.** #121/#148 renamed the result review action
   "Xem lại N câu cần ôn" -> "Xem lại câu chưa đúng"; the fixture was never updated
   ("Xem lại 2 câu cần ôn" x4, "Xem lại 3 câu cần ôn" in the `tones` view). The old label carried
   the count, so the spec now asserts "Câu cần ôn 1 / 2" (1 / 3 in `tones`) on the position line
   instead, plus the existing Câu 4 / Câu 9 ordinals.
2. **`upload-cta-lifecycle` mobile drawer: stale selector.** #126 (W1-2) renamed the header trigger
   "Mở công cụ StudyMap" -> "Mở công cụ học" and updated mobile-header specs but not this one.
3. **`upload-cta-lifecycle` live resize (8/8): real focus loss + retargeting locator.** #126 also
   renamed the tablet rail "+" from "Thêm tài liệu" to "Tải tài liệu lên", so several buttons share
   that name. (a) The spec's `.first()` re-resolved to a different node after a resize even when focus
   was intact (767->768, 1280->1279 collapsed). (b) Real defect: at 768-1279px the focused control is
   the rail "+", which unmounts at 767px and 1280px, dropping keyboard focus to <body>. Bisect: the spec
   passed 23/23 at 5d56371 (rail still "Thêm tài liệu") and first reached main already failing at
   79f2fb3 (#129, after main with #126 was merged into that branch).

**Fix:** `utils/uploadFocusHandoff.js`: a ref callback on the rail "+" and the panel "Thêm tài liệu"
(React detaches refs before removing the node) moves focus, on the next frame and only if focus fell
to <body>, to the first usable `[data-upload-cta]` (in the viewport, `checkVisibility()`, not inside
`inert` / `aria-hidden`; the closed mobile drawer is only translated off-screen). The spec tracks the
node that had focus: if it survived it must keep focus, otherwise focus must be on an upload control.

**Regression:** red-before with the handoff removed: exactly the 4 unmount cases fail (768->767,
1279->1280, both states); after: upload spec 23/23, round7 6/6.

**Prevention:** when renaming a control, grep every spec (e2e-fixture is not in Fixture Smoke, so CI
does not catch it); never assert focus through a role+name `.first()` when several controls can share
the name; a control that a breakpoint unmounts must hand focus on, not drop it.

**Separate finding (not fixed here):** the closed mobile source drawer is only `-translate-x-full`,
so its controls stay in the Tab order while invisible (keyboard a11y defect; needs `inert` when closed).

**Review follow-up (Codex P2 x2, 2026-11-11):**

- *Non-empty library had no handoff target.* With documents there is no empty-state CTA; at 768->767
  (drawer closed) and 1279->1280 (left collapsed -> `PanelSpine`) no `[data-upload-cta]` is usable.
  Fallback: the first usable `[data-source-entry]` (header `.mobile-context` source button,
  `conversation-source-trigger`, left `PanelSpine`). Red-before with the fallback removed: both new
  non-empty cases fail.
- *Root cause found while testing it: a fresh `SidebarLeft` reported `sources = []`.* Every
  breakpoint crossing remounts `SidebarLeft`; its mount effect called `onSourcesChange([])` before
  `/list-indexed` answered, wiping MainLayout's list, so the chat flashed its "no documents" empty
  state (with its upload CTA) for ~50ms. The handoff focused that transient CTA, which then unmounted
  and dropped focus to <body>. Fix: report only after the fetch succeeded or when in-progress
  uploads exist (`daTaiDanhSach`). A failed fetch now leaves MainLayout's last list instead of [].
- *Shelf backdrop occlusion (1279->1280 with the shelf open): not reproducible.* MainLayout's effect
  on `[tabletSourceRail, workspaceMode]` closes the shelf when leaving the tablet band too (its
  comment said "INTO" only; corrected, after it misled a reviewer). A test covers the case and
  asserts the backdrop is gone; it passes 5/5 even with an `elementFromPoint` occlusion check and a
  double rAF removed, so neither guard was added.

**Re-review follow-up (Codex, 2026-11-11):**

- *Gate forgot it had reported.* `/list-indexed` fails, a restored in-progress upload is reported,
  the user deletes it: `sources = []` with `daTaiDanhSach` false was never reported, so MainLayout
  kept the deleted card. `daBaoDanhSachRef` keeps reporting once this mount has reported.
  Regression: `SidebarLeft.sourcesReport.test.jsx` (pending fetch reports nothing; empty success
  reports []; failed fetch + restored upload + delete reports []). Red-before: the third case fails.
- *Non-empty spec could pass on the transient CTA.* It now waits until the chat's no-documents CTA
  is gone before resizing, requires focus on `[data-source-entry]`, and presses Enter to check the
  drawer/panel opens. Red-before: eager `[]` report fails 768->767 (1279->1280 collapsed unmounts
  SidebarLeft instead of remounting it, so only Vitest guards it there); no fallback fails both.
- *Not fixed, pre-existing:* a remounted SidebarLeft starts with `sourcesRef = []`, so a backend
  rename (same filename, new stem) arriving in its first fetch cannot migrate the selection and
  drops it. This was already true before the gate (the old code also started from []). Fix
  separately by seeding the child from MainLayout's list or lifting the fetch above the breakpoint
  mounts.

**Flaky target size found by repeat-10 (2026-11-11):** `round7-1-qa` "visual metrics" failed 1-2
runs in 10 with `question-builder-pills width` 43.484375 < 44 (20/20 when run alone). Root cause:
`.practice-customize-dialog .pill-tab` had `min-height: 44px` but no `min-width`; the narrowest
pill "Dễ" is 44.39px with Inter and 43.48px with the fallback font, so the target met 44px only
if the webfont had loaded. Fix: `min-width: 44px; justify-content: center`. Regression: "practice
builder pills keep a 44px target with the fallback font" aborts font requests (red-before
43.484375). Prevention: a 44px target needs both min-height and min-width; never let text width
decide whether a short label meets it, and measure targets with the fallback font.

### Hidden side panels stayed in the Tab order; the desktop panel kept the old upload label (2026-11-11)

**Symptoms:** (1) On mobile, Tab moved focus into the closed source drawer (and the closed
inspector sheet): focus disappeared and Enter operated off-screen controls. (2) The desktop source
panel button still said "Thêm tài liệu" after W1-2 unified uploads as "Tải tài liệu lên".

**Root cause:** (1) The closed drawers are only translated off-screen (`-translate-x-full`,
`translate-y-full`); the collapsed desktop inspector is `width: 0` + `pointer-events: none` +
`aria-hidden`. None of these removes descendants from the Tab order. (2) `toolsUploadLabels.test.js`
searched for the quoted string `"Thêm tài liệu"`, so JSX text and typographic quotes passed.

**Fix:** `MainLayout.jsx`: `leftSurfaceHidden` / `rightSurfaceHidden` set `inert` + `aria-hidden` on
the hidden aside. A layout effect hands focus to the header tools trigger (or the column's spine)
when a surface turns inert while holding focus. The panel button and its empty-state hint now say
"Tải tài liệu lên"; the label test rejects the bare old string.

**Regression:** `upload-cta-lifecycle.spec.js` "closed source drawer is out of the Tab order"
(40 Tab presses never enter an aside; closing from the keyboard returns focus to the trigger).
Red-before without `inert`: that test plus two mobile chooser tests fail, because the renamed
off-screen button then matches the same role+name as the visible CTA.

**Prevention:** hiding by transform, width, opacity or pointer-events is visual only; anything
that stays mounted while hidden needs `inert`. Label tests should match the bare text, not one
quoting style.

### The app said "no documents" before it knew, and for as long as the source panel was collapsed (V6, 2026-11-11)

**Seen on the live site:** an account with 4 documents opened `/app` and got "0 tài liệu", "Chưa có tài liệu nào" and the chat's "Tải tài liệu đầu tiên lên" call to action until `/list-indexed` answered (several seconds).

**Root cause:** two states were drawn as one. `sources.length === 0` meant both "the list answered and is empty" and "the list has not answered". Separately, only `SidebarLeft` fetched `/list-indexed`, and a collapsed desktop panel renders `PanelSpine` instead of `SidebarLeft`, so with a collapsed panel nothing fetched at all: the spine had no count and the chat kept offering a first upload.

**Fix:** `MainLayout` keeps `sourcesState` ("loading" / "ready" / "error"), set by `SidebarLeft` through `onSourcesSettled`. The panel shows "Đang tải danh sách tài liệu…" until the first answer; the chat shows the same line (or the load error) and offers the first-upload action only when the state is "ready" and the list is empty. While the panel is collapsed and the list is still unknown, `MainLayout` fetches `/list-indexed` once.

**Regression:** `FE/e2e-fixture/source-loading-state.spec.js` (slow list, empty list, collapsed panel, failed list). Red before the fix: 3 of 4.

**Not changed:** `SidebarLeft` still owns the list after it mounts; a failed load still keeps the previous rows.

### Upload finishing after the source panel was gone started an orphan poller; Escape dropped focus (V6 bug hunt #2, #15, 2026-11-12)

**Symptoms.** (a) Start an upload, then collapse the source panel or cross 768px / 1280px before
`POST /upload` answers: the late answer created a status poller no cleanup owned and called
setters on the dead panel; a finished source's 500 ms list refresh also fired after unmount.
(b) Escape in the advanced-filter popover or in a source's menu removed the focused element
and focus fell to `<body>`.

**Root causes.** (a) The unmount cleanup in `SidebarLeft.jsx` stops pollers that exist at that
moment; `handleAddFiles` created its poller after an await without asking whether the panel
was still mounted, and the refresh `setTimeout` was never stored. (b) The Escape handlers
only closed the surface; neither kept a ref to its trigger.

**Fix.** (a) `conSongRef` (from the W1 fix) is checked after each await in the upload loop; the
poller is never created for an unmounted panel; the refresh timer lives in a ref and is cleared
on unmount. A file the server accepted after unmount is still remembered with `nhoNguon`, and
the rest of a multi-file batch still uploads: the first version of this fix returned early and
lost both. (b) Refs to the filter trigger and to each source's menu trigger; Escape closes and
focuses the trigger. Written by Codex in a shared worktree; the remember/continue part was
added in review.

**Regression tests.** `SidebarLeft.orphanUploadPoller.test.jsx` (2) and
`SidebarLeft.popoverFocus.test.jsx` (2); all four failed before the fix.

**Not covered.** Outside-click and the explicit close button keep their old focus behaviour.
The upload request is not aborted on unmount (on purpose: the file should still arrive).

**Prevention.** "Stop when unmounted" is right for state and pollers, wrong for work the user
asked for. Split the two: drop the UI effects, keep the durable ones.
### Five actions could run twice from one double click (V6 bug hunt #5, #6, #8, #9, #10; fixed 2026-11-11)

**Where:** "Luyện ngay" (`ReviewGuide.jsx`), "Nộp bài luyện tập" (`Practice.jsx`), "Dựng sơ đồ kiến thức" and image export (`StudyMapView.jsx`), "Áp dụng" (`AppearanceEditorDrawer.jsx`).

**Root cause:** each handler was guarded only by React state (`disabled={submitting}`, `if (practiceFor) return`). State commits after the event, so two activations in the same tick both saw the old value and both called the API: two practice jobs for one LLM slot, a practice graded twice, two generation jobs, two downloads, two competing PATCH requests.

**Fix:** a ref set before the first `await` and cleared in `finally`, the pattern `QuizTaking` and `QuizSetup` already use.

**Regression:** double-click tests in `Practice.percentUnits.test.jsx`, `ReviewGuide.practiceCustomize.test.jsx`, `AppearanceEditorDrawer.test.jsx` (each fails without its guard). The two `StudyMapView` guards have no test of their own.

**Also fixed (review):** a practice job that finished without a `quiz_id` left `practiceFor` set, so every practice button stayed disabled until a reload. `onDone` now reports the error and unlocks (`ReviewGuide.practiceJobWithoutQuiz.test.jsx`).

**Not changed:** the backend still accepts duplicate requests; these mutations are not idempotent server-side.
### Guided Mind Map dialog test failed when its two tests ran in reverse order (2026-11-13)

**Symptoms:** `SidebarRight.guidedDialogClose.test.jsx` "stays open while the create request is in
flight (queued path)" failed with `expected <form role="dialog" …> to be falsy` under
`--sequence.shuffle` (full suite seeds 61201 and 61202; the file alone with seed 61201). Unshuffled
order and seeds 1 and 2 passed. CI does not shuffle, so CI never saw it.

**Root cause:** the test created a React root per test but never unmounted it; `afterEach` only
removed `container`. `GuidedMindmapDialog` portals onto `document.body`, so detaching `container`
leaves the dialog mounted. When the failure test runs first, its dialog stays open (by design), and
the queued test's `document.body.querySelector('[role="dialog"]')` then finds that stale dialog.

**Fix:** keep the root in a module variable and `act(() => root.unmount())` in `afterEach`.

**Regression:** the same file with `--sequence.shuffle --sequence.seed=61201` (red before, green
after; seeds 61202, 1, 2 and unshuffled also green).

**Prevention:** a test that mounts a component which portals to `document.body` must unmount its
root; removing the container is not cleanup.
## Dev and test runs could still reach a hosted database or bucket (fixed 2026-11-16)

**Symptom:** none observed; found by a read-only audit after the owner learned that the
local `BE/.env` and root `.env` point the database and Storage at one Supabase project
(whether EC2 production uses the same project is not yet checked).

**Root cause:** four paths kept a way out after the 2026-09-04/05 fixes:
- pytest compared `TEST_DATABASE_URL` with `DATABASE_URL` only by (host, db), so a hosted
  database under another host name (direct `db.<ref>` host vs pooler) or with
  `DATABASE_URL` absent passed. Migrations already required a loopback/CI host and a
  `_test` name; pytest did not.
- `guided_store.dsn()` fell back to `DATABASE_URL` with no pytest check. It is used when
  `AUTH_PROTECT_APP_APIS=true` (set in the root `.env` on the developer machine) or
  `GUIDED_JOB_STORE_BACKEND=postgres`.
- `SUPABASE_URL`/`SUPABASE_SECRET_KEY` from `BE/.env` reached the test process, so an
  upload through the `client` fixture wrote to the real bucket.
- `scripts/run_e2e_server.py` (local Playwright) popped provider keys, which
  `load_dotenv` refills from `BE/.env`, kept the bucket keys, and accepted any
  `DATABASE_URL` from the shell.

**Fix:** `app.db.kiem_dich_test()` applies `migration_guard.kiem_tra_dich` (test mode) to
`TEST_DATABASE_URL` and, under pytest, to `JOBS_DATABASE_URL`; `guided_store.dsn()` never
uses `DATABASE_URL` under pytest. `conftest.py` blanks the bucket keys at session start
(the FPT/QUEUE pattern). `run_e2e_server.py` blanks provider and bucket keys and refuses a
non-disposable `DATABASE_URL` (exit 2) before importing the app.
`scripts/db_target_fingerprint.py` lets the owner compare EC2 with a dev machine by
fingerprint only.

**Regression:** `tests/test_devtest_isolation.py` (10 red on `main` `db005ab` with a fake
dev `.env` using `.invalid` hosts); `test_db_isolation.py` hosted `_test` case now refused.

**Follow-up the same day (Codex review of #187):** the raw-URL check could be bypassed:
libpq/psycopg let query parameters (`host`, `hostaddr`, `dbname`, `service`, ...) replace the
authority and path, so `127.0.0.1/x_test?host=<hosted>&dbname=postgres` passed the guard
and SQLAlchemy connected to the hosted server (reproduced offline with
`PGDialect_psycopg.create_connect_args`, no socket). The fingerprint helper hashed the same
misleading authority. Also left open: `REDIS_URL` (hosted Redis from `BE/.env`), Gemini /
Groq / Cohere keys (`conftest` popped Gemini/Groq, which dotenv refills) and a remote
`OLLAMA_HOST`. **Fix:** test mode allows only `sslmode`, `connect_timeout`,
`application_name` in the query (`ALLOWED_TEST_QUERY_KEYS`); the fingerprint uses the
effective host/db/user; `local_service_or_blank` keeps Redis/Ollama only on loopback or a
CI/compose service name (CI's `redis://localhost` stays); provider keys are set to `""`.
**Regression:** 15 more tests in `test_devtest_isolation.py`, red on `17d5d45`.
Still open by design: a backend started by hand with `BE/.env` (needs a production marker;
owner approval).

**Second follow-up (Codex re-check of 3c7f0e5):** libpq also takes the target from the
process environment: `PGHOSTADDR` (or a `PGSERVICE` entry) picks the socket even when the
URL names `host` and `dbname`, and `run_e2e_server` passed `env={}` to the guard while
psycopg still read the real environment. `LLM_GATEWAY_ADDR` / `MINDMAP_SERVICE_ADDR` (gRPC,
preferred by `llm_factory`) were not filtered. The fingerprint missed failover hosts and
percent-encoded pooler users. **Fix:** test mode refuses while any of `PGHOSTADDR`,
`PGHOST`, `PGPORT`, `PGDATABASE`, `PGSERVICE`, `PGSERVICEFILE` is non-empty (read from
`os.environ`, names only); both harnesses keep the gRPC addresses only when local; the
fingerprint covers every host, decodes the user, and prints UNRELIABLE (exit 3) when a
libpq variable is set. **Regression:** 9 more tests, red on `3c7f0e5`.

**Third follow-up (Codex re-check 2 of 08c4ff1):** the libpq check read only the process
environment, but `BE/.env` is loaded later (the E2E server checks before importing the
app; pytest may build an engine before dotenv runs), so a `PGHOSTADDR` that only lived in
`BE/.env` still moved the target (reproduced: the E2E server started). **Fix:**
`libpq_target_vars_set()` returns what WILL be in effect: process value if present, else
`BE/.env`, then root `.env` (dotenv order); `SKIP_DOTENV` respected. The fingerprint strips
ports from every candidate host and prints UNRELIABLE for a URL with `?service=`.
**Regression:** 4 tests, red on `08c4ff1`; manual E2E run with a fake `BE/.env`: exit 124
(server started) before, exit 2 after.

**Fourth follow-up (Codex re-check 3 of ae9e091):** reading each env file alone with
`dotenv_values` expanded `${X}` against the current process, but `load_dotenv` loads file by
file, so `PGHOSTADDR=${X}` in root `.env` with X set in `BE/.env` expanded to "" in the
guard and to an address at load time. **Fix:** read raw values (`interpolate=False`); a
non-empty raw value counts as set (fail closed). The fingerprint no longer strips a "port"
from a bare IPv6 literal. **Regression:** 2 tests, red on `ae9e091`.

**Hand-started backend (2026-11-17):** `shared/dev_target_guard.py`, called by `app.main`
right after the env files load, refuses to start when `PROCESS_ROLE` is not `web` /
`mindmap-worker`, a `BE/.env` or root `.env` exists on disk (a source checkout;
`BE/.dockerignore` keeps `.env` out of the image) and `DATABASE_URL` / `JOBS_DATABASE_URL`
/ `SUPABASE_URL` points off this machine. Opt out on purpose with
`STUDYMAP_ALLOW_REMOTE_TARGETS=1` after the fingerprint check. No new production variable:
`docker-compose.prod.yml` already sets `PROCESS_ROLE` on both services. Skipped under pytest.
**Regression:** `tests/test_dev_target_guard.py` (13).
## LLM timeouts were not deadlines (fixed 2026-11-17, Draft PR "LLM deadlines")

**Root cause (Codex task28 audit, reproduced with fake providers):**
- `_invoke_chat` wrapped the call in `with ThreadPoolExecutor(...)`. After
  `fut.result(timeout)` raised, `__exit__` waited for the worker, so the caller got control
  back only when the provider finished. A 1 s deadline over four hanging fakes took 12 s.
- Ollama had no HTTP timeout: `ask_ai` and `ProviderPool.ask` never passed one, and the
  builder's `ChatOllama(timeout=...)` is not a field in langchain-ollama 0.3.x: silently
  ignored, the httpx client kept `Timeout(None)`. The code comment claimed otherwise.
- Gemini and Groq got no timeout; their SDK retries (6 attempts with 600 s GAPIC deadlines,
  3 attempts with 60 s reads) ran inside the call.
- Every provider in the fallback chain got a fresh full timeout.

**Fix:** `timeout` keeps its meaning (per provider) but is now a real limit; the opt-in
`total_timeout` is one deadline for the whole `ask_ai` / `ProviderPool.ask` operation
(`_Deadline`): each provider gets min(timeout, what is left), none starts after it is
spent. Only grading uses it (its claim lease must outlast one grading call); applying it
to every caller would let a slow first provider (quiz: 900 s Ollama) leave no time for
the fallback, a behaviour change for unrelated callers (owner's side-agent note).
`_invoke_chat` returns at the deadline (`shutdown(wait=False, cancel_futures=True)`).
Ollama gets `client_kwargs={"timeout": httpx.Timeout(budget, connect<=10)}`; Gemini
`timeout` + `max_retries=1`; Groq `timeout` + `max_retries=0`; FPT `(connect<=10, read)`.
No `timeout` = exactly the old behaviour (no executor, SDK defaults).

**Limit, stated plainly:** a request already sent is not cancelled at the provider. The
worker thread keeps running until the HTTP client's own timeout ends it, and the provider
may still finish and bill the call. Only the gRPC gateway path has a real client deadline,
and even there the server keeps working after the client gives up.

**Follow-up (Codex task30 review):** a timed-out call keeps running in its thread, so
releasing the in-process slot at the deadline let N timeouts become N concurrent model
calls above `MAX_CONCURRENT_LLM_CALLS` (before the PR the executor's blocking exit had
kept the slot held). Now the orphan owns its slot until the call really ends (`_Slot`,
released in a done-callback); a fallback provider takes its own slot, waiting at most
what is left. A late success is still usage-accounted (`late_after_timeout`). The total
deadline is re-read after the client is built (building takes time too).

**Regression:** `tests/test_llm_deadlines.py` (15; red on `main` `db005ab` or on the
previous PR head for the follow-up).
# Local E2E runs shared the checkout's map and summary stores (fixed 2026-11-18)

**Symptom:** a second local Playwright run against `BE/scripts/run_e2e_server.py` failed
`critical-flows` "A1 zero maps": the page showed a map from the previous run (open auth
shares one anonymous owner). CI never saw it (fresh checkout per run). Found while
validating integration trial 11 (#159 item 19).

**Root cause:** the server made a temporary `DATA_DIR` but never set `MEMORY_DIR`; the
mind map and summary SQLite stores (and the export output directory) fall back to
`BE/memory/` in the checkout, which outlives the server. A `DATA_DIR` given by the caller
was reused as is, and a `MEMORY_DIR` or `*_DB_PATH` left in the shell or `.env` could
point the server at real data.

**Fix:** every start creates a new directory (`mkdtemp`, inside the caller's `DATA_DIR`
when given) and sets `MEMORY_DIR`, `INDEX_DIR`, `MD_DIR`, `INPUT_DOCS_DIR` inside it,
overriding the environment; the `*_DB_PATH` file overrides are removed so every store
derives from that directory. No production code changed.

**Regression:** `BE/tests/test_e2e_server_isolation.py` (4 tests, red before the fix):
stores inside the server's directory and never under `BE/memory`; two starts never share
a directory; a given `DATA_DIR` is only a parent; shell paths cannot leak in. Two
consecutive local `critical-flows` runs without any directory set: 20/20 passed both
times, `BE/memory` never created.

**Prevention:** a test harness that writes durable state must own every path that state
can land on, and set them explicitly instead of relying on defaults that point into the
checkout.

**Review fixes (Codex task39, 2026-11-18):**
- *A shell DATABASE_URL won.* `setdefault` kept whatever DATABASE_URL the shell had, and
  Playwright passes the whole environment to the server, so a developer's real database
  could receive E2E writes. The server now stops unless the URL is a local host
  (localhost / 127.0.0.1 / ::1) and the database name ends in `_test`; the password is
  never printed.
- *.env brought popped values back.* Popping `*_DB_PATH` (and provider keys) made them
  "missing", which is exactly when `load_project_env(override=False)` in `app.main` fills
  them from `BE/.env`. The server now sets `SKIP_DOTENV=1`, as CI effectively runs.

**Regression:** `BE/tests/test_e2e_server_isolation.py` +2 (a developer's .env cannot
bring back real store paths or keys; a non-local or non-`_test` database is refused),
both red first.
### Summary screen said "Chưa có tóm tắt" while the list was loading or had failed (V6, 2026-11-12)

**Symptom.** `/app?tab=summary` for an account with saved summaries: until `/summaries` answered,
and for good if it failed, the centre screen showed "Chưa có tóm tắt" and the "Tạo tóm tắt"
button. A learner could pay for a summary they already had.

**Root cause.** `SidebarRight` holds `dangTaiSummary` / `loiTaiSummary` and used them only in its
own list. `onSummaryLibraryChange` published neither, so `WorkspaceContainer` gave the summary
`WorkspaceEmptyState` no `loading` / `error`. The mind-map side got both signals earlier (the
"intermittent no map" fix); the summary side was left out.

**Fix.** The two signals and a `retryLoad` go up through `updateSummaryLibrary` ->
`summaryLibrary` -> `WorkspaceEmptyState` (`loading`, `error`, new `onRetryLoad`: "Tải lại danh
sách"). The error is shown only when there are no summaries to offer.

**Regression test.** `e2e-fixture/summary-loading-state.spec.js` (3 cases; the loading and the
failed-load case fail on the old code). Not in Fixture Smoke.

**Not covered.** The mind-map load error still has no reload button. Before `SidebarRight`
publishes for the first time the empty screen can show for one frame.

**Prevention.** Found by a read-only audit comparing the props the two `WorkspaceEmptyState`
call sites pass: when a state is fixed for one of two sibling screens, check the other.

### A slow load for the previous route id landed on the new one: quiz and study map (V6 bug hunt #4, #14, 2026-11-12)

**Symptom.** `/app/study/quiz/A` -> `/quiz/B` (or study map of document A -> B) without a full
reload, while A's request is slow. If A answers after B, the page shows A's questions/map under
B's URL. For the quiz this is worse than cosmetic: `attempt_id` becomes A's, so autosave and
submit write to A's attempt. A finished A also redirected B to A's result page.

**Root cause.** `load()` in `QuizTaking.jsx` and `load()`/`openMap()` in `StudyMapView.jsx` are
`useCallback`s keyed by the route id, re-run by an effect. React Router keeps the component
mounted when only the param changes, so two loads are in flight and neither checked which id the
page shows when its `await` returned. `finally { setLoading(false) }` also ended B's loading.

**Fix.** A ref holding the id the page shows now (`quizIdRef`, `docIdRef`); each load captures
its own id and stops after every `await`, in `catch` and in `finally` when the two differ.
`docIdRef` is also set inside its effect because StrictMode runs the cleanup without a render.

**Regression tests.** `QuizTaking.staleOpen.test.jsx` (3 cases) and
`StudyMapView.staleDocument.test.jsx`; four of the five cases fail on the old code.

**Not covered.** The requests are not aborted, only ignored. `SidebarLeft` upload poller (#2)
waits for #160, which touches the same lines.

### Knowledge-map nodes could only be used with a pointer (V6 bug hunt #7, 2026-11-12)

**Symptom.** On `/app/study/map/:id` Tab skipped every node; a keyboard user could not select a
node, read its detail or open a branch.

**Root cause.** `renderNode` in `StudyMapView.jsx` returns an SVG `<g onClick>` with no
`tabIndex`, role, name or key handler.

**Fix.** The `<g>` is `role="button"`, `tabIndex=0`, named by the node title, with
`aria-pressed` (selected) and `aria-expanded` (branch), Enter/Space run the click action, and a
`:focus-visible` style on the node's circle and label.

**Regression test.** `e2e-fixture/knowledge-map-keyboard.spec.js` (real react-d3-tree: Enter
selects and opens the branch and focus stays on the node; Tab reaches the root).

**Not covered.** No arrow-key movement between nodes; Tab order is DOM order. Not tried with a
screen reader.

**Prevention.** A custom SVG/canvas element with `onClick` needs the same three things a button
has: focus, a name, and Enter/Space.

### Mind-map/summary start answered after the panel was gone and started an orphan poller (V6 bug hunt #3, 2026-11-12)

**Symptom.** Start a mind map or summary, leave `/app` (or let the right panel unmount) before
`POST` answers. The late 202 started a poller nothing owned: requests and state callbacks on a
dead panel until the job ended. A late cache hit ran the completion handler (list refresh, toast).

**Root cause.** The unmount cleanup in `SidebarRight.jsx` stops pollers that exist at that
moment; `handleGenerateMindMap` / `handleGenerateSummary` created theirs after the await without
asking whether the panel was still mounted.

**Fix.** The existing `mountedRef` is checked after each await in both start handlers, in the
list fetches and in the completion handlers. A job the server queued is still saved with
`saveActive*Job`, so the next visit resumes it; only the poller and state updates are skipped.

**Regression tests.** `SidebarRight.orphanPoller.test.jsx`, four cases (queued and cache hit,
mind map and summary); all four fail without the guards.

**Not covered.** The start request is not aborted. Out-of-order list refreshes (#13) are a
separate problem and are not fixed here.

**Prevention.** Cleanup can only stop what exists when it runs; anything created after an await
needs its own "am I still the owner?" check.

### Two fixes to the same list fetch had to be combined, not chosen between (#164 + #165, 2026-11-12)

**Symptom.** #164 and #165 each passed CI and were each MERGEABLE, but both rewrote
`fetchSummaries` in `SidebarRight.jsx`: #164 so an unmounted panel publishes nothing, #165 so
only the newest request publishes. A trial merge conflicted; taking either side dropped the
other rule.

**Fix.** One predicate, `cu = () => !mountedRef.current || luot !== luotTai...Ref.current`,
checked after every await, in `catch` and in `finally`. The same rule now covers `fetchMindMaps`
(bug hunt #13: a slow mount-time list answered after a refresh and hid the new map).
#165's branch contains #164's branch from here on (merge commit, no force-push).

**Regression tests.** `SidebarRight.summaryListOwnership.test.jsx`, six cases. Removing the
mounted half fails case 2; removing the newest-request half fails cases 1, 3, 4 and the
mind-map case.

**Prevention.** MERGEABLE is per PR against `main`; it says nothing about two open PRs against
each other. Trial-merge open branches pairwise (`git merge-tree --write-tree A B`) before
reporting them as independent.

### Summary and mind-map screens drew "empty" for one commit before "loading" (V6, 2026-11-12)

**Symptom.** Opening `/app?tab=summary` or `?tab=mindmap`: "Chưa có tóm tắt" / "Chưa có sơ đồ
tư duy" with its create button for the first commit, then "Đang tải…".

**Root cause.** `MainLayout`'s `libraries` state started with no loading flags. The right panel
owns both fetches and reports them from an effect, which runs after the first commit, so the
first commit read "not loading" and rendered the empty screen.

**Fix.** The state starts as loading for both lists (the right panel is always mounted, so a
report always follows); the Summary screen reads that flag until `summaryLibrary` exists. No
delay, no CSS hiding.

**Regression tests.** Two cases in `e2e-fixture/summary-loading-state.spec.js` that record every
text the page ever rendered (a settled-DOM assertion cannot see a one-commit flash); both
failed before the fix. Two `MainLayout` unit tests stubbed the right panel with a component
that never reports; the stubs now report once, as the real panel does.

**Prevention.** State that a child reports from an effect needs an initial value that means
"not known yet", never the value that means "known to be empty".

### Wordmark "Map" under 4.5:1 in the landing footer and app header (2026-11-15)

**Symptoms:** after `--brand-text` reached the landing header, the same "Map" text in the
landing footer and the workspace header still used `--seal`: 3.95:1 (light) and 4.20:1 (dark).
The first `--brand-text` values also sat at 4.50-4.54:1 there, no margin.

**Root cause:** the rule lived in `landing.css` scoped to `.lp-wordmark` only; each wordmark
is separate markup.

**Fix:** one unlayered rule in `index.css` for `.lp-wordmark`, `.lp-footer-wordmark`,
`.workspace-wordmark` (unlayered because `.text-seal` is a utility and would win over a
layered rule); `--brand-text` #E00E16 light, #DC7762 dark: 4.88-4.91 / 4.72-4.75:1 measured.
`--seal` and the StudyMap mark unchanged.

**Regression:** `e2e-fixture/landing-wordmark-contrast.spec.js` asserts all three places
>= 4.5:1 in both themes (red before for footer and app header) and that every other
`.text-seal` element still computes to `--seal`.
### One timed-out test made eleven more fail in `DocumentList.round6.behavior.test.jsx` (2026-11-12)

**Symptom.** One full `npx vitest run` had 12 failures, all in this file: the first test
"timed out in 15000ms", then `Cannot read properties of null (reading 'click')`,
`expected [] to deeply equal ['doc-2']` and React's "overlapping act() calls". A rerun was green.

**Root cause (confirmed).** Every test called `vi.resetModules()` and `await import("./DocumentList")`
inside its own body, so a cold import of the whole Library graph ran on the test's 15 s clock.
When that plus the render exceeded 15 s, Vitest failed the test but could not cancel its open
async `act`; `afterEach` then unmounted and nulled the module-level `root` / `host`, the next
test opened another `act`, and every later test queried an empty document. Reproduced exactly
(same 12 failures, same order) by running the file with `--testTimeout=500`.

**Not confirmed.** Why the first test was that slow in that run. CPU contention is the likely
cause (the run reported transform 91 s, import 170 s, environment 823 s) but four loaded full
runs did not reproduce it.

**Fix.** The two flag-specific imports happen once in `beforeAll` with a 60 s budget; tests
render the cached components. First test: about 1.4 s -> 55 ms. With `--testTimeout=500` the
file now passes 13/13 where it used to fail 12/12.

**Not done.** `root` / `host` are still module-level; a different timeout inside a test body
would cascade the same way. A shuffled concurrent run also showed
`SidebarRight.guidedDialogClose.test.jsx` failing; not investigated.

**Prevention.** Do not conclude "flaky" from a green rerun: find what the first failure was
waiting for. Keep cold imports and other one-off setup out of the test body's timeout.

### Library card: keys on inner controls reached the list handler; arrows did not move focus; ids repeated (2026-11-13)

Found by a read-only review of the V6 Library on a local merge of all V6 branches.

**Symptoms.**
1. In the "Tất cả" list, Enter on a tool button ("Tóm tắt") also ran the card's own Enter
   (open the last workspace), and Space on a tool or on the checkbox selected the card.
2. Arrow / Home / End changed which card had `tabindex=0` but left focus on the old card,
   which had just become untabbable. After a filter shortened the list, the remembered index
   could be out of range: no card had `tabindex=0` and Tab skipped the list.
3. The same document is drawn in several sections, so `id="tri-thuc-<document_id>"` (and the
   new tool descriptions) repeated in one page; `aria-controls` / `aria-describedby` no longer
   pointed at one element.

**Root causes.** (1) The card root's `onKeyDown` received every bubbling keydown; only the menu
and the knowledge panel stopped propagation. (2) `xuLyPhim` only called `setChiSoFocus`; no ref
was passed to the cards and the index was never clamped. (3) Ids were built from
`document_id`, which is unique per document, not per rendered card.

**Fix.** The card forwards a keydown to the list only when the card itself is the target.
`DocumentList` keeps refs to the "Tất cả" cards, focuses the target card on arrow keys, and
clamps the index when the list shrinks. Ids use `useId()`.

**Regression tests.** `StudyCard.v6.test.jsx`: keys on inner controls do not reach the list
handler; two cards for one document share no id and every reference resolves inside its card.

**Not covered.** The focus move and the clamp have no test (the page test mocks the card).
The matrix renderer has its own roving code and was not changed.

**Prevention.** A roving-tabindex container must act only on its own keydowns, must move focus
when it moves the tab stop, and must not build ids from a key that can render twice.

### Library sections: `ds.map(veThe)` turned every section card into a roving-list item (2026-11-13)

**Symptom.** With one resume document and five documents, eight cards had `tabindex="0"`
instead of one. Arrow keys on a section card changed the focus index of the "Tất cả" list.

**Root cause.** `veThe(doc, chiSo = null)` treats its second argument as the card's index in
the roving "Tất cả" list. The sections rendered with `ds.map(veThe)`, and `Array.prototype.map`
passes `(item, index)`, so each section card received its index within its own section.

**Fix.** `ds.map((d) => veThe(d))` for the sections and the archived list. Found while adding
the focus-movement test: the first version of that fix stored refs by index and the section
cards overwrote them.

**Regression test.** `e2e-fixture/library-learning-home.spec.js` (on the Library integration
branch): exactly one card is the tab stop, and ArrowDown moves focus to another card.

**Prevention.** Never pass a function with optional positional parameters straight to `map`.


### "Tiếp tục" was offered for an indexed document whose processing later failed (2026-11-14)

**Symptoms:** the Library card and the learning home offered "Tiếp tục" for a document with
`ingest_status: "error"` (or `status: "failed"`) whose index was already `ready`; the Command
Palette's "Tiếp tục học" opened the most recently opened document even when it had failed.

**Root cause:** each place tested only `ai.index === "ready"`. Indexed-then-failed is a real
state (a later pipeline step can fail after the index is written), and the owner decision is
that "Tiếp tục" is never offered for a failed, unindexed or not-ready document.

**Fix:** one predicate, `coTheTiepTuc(d) = daLapChiMuc(d) && !xuLyLoi(d)` in
`utils/thuVienTaiLieu.js`, used by `StudyCard`, `LearningHome`, and (through
`ganNhatCoTheTiepTuc`) the palette, which skips a failed document because it has no place to
say why.

**Regression:** `StudyCard.v6.test.jsx` and `LearningHome.test.jsx` "indexed document whose
processing then failed" (red before), `thuVienTaiLieu.test.js` `ganNhatCoTheTiepTuc`.

**Prevention:** a rule the owner states about one action ("never offer X for Y") gets one
named predicate, and every entry point to that action calls it.
### A cancelled chat question could publish into the next one (V6 bug hunt #1; fixed 2026-11-12)

**Repro:** send question A, press "Huỷ", send question B at once. When A's request, stream or poll finished afterwards, A could append an error bubble or its answer to the conversation and set `loading = false` while B was still running. A's cancel tail also replaced "the last message" (`prev.slice(0, -1)`), which by then was B's question.

**Root cause:** one shared `cancelledRef`. Cancelling A set it to `true`; starting B set it back to `false`; every later check in A then read "not cancelled".

**Fix:** `attemptRef` in `ChatArea.jsx`. Each send takes a number; cancel, unmount and every new send bump it. Every publication after an `await` in `handleSend` (result, error, `finally`, status updates, the stream tick, the fallback poll) checks that its own number is still current. The cancel tail replaces the "Đang dừng truy vấn…" placeholder by identity. If the POST returns a job id after the cancel, that job is cancelled instead of left running.

**Regression:** `ChatArea.attemptIdentity.test.jsx` (both cases fail on the old code).

**Not changed:** the review-resume polling path (bug hunt #11) still has no cancellation.

### Answer-review polling could not be cancelled and outlived the chat (V6 bug hunt #11, 2026-11-12)

**Symptom.** After "Duyệt" / "Sửa" on a held answer, `ChatArea` polled the job with
`isCancelled: () => false`. Leaving the page left the poll running against a dead component; a
second review action started a second poll, and the older one could publish its progress,
result, error notice and `loading = false` after the newer one owned the screen.

**Root cause.** `handleReview` was the one async path in `ChatArea` that did not take part in
the attempt identity introduced for send/cancel (`attemptRef`, `stale()`).

**Fix.** Each review continuation takes a fresh attempt id; `stale` is the poll's
`isCancelled`, and guards the continuation after `resumeQuery`, the progress callback, the
final result, the error notice and `finally`. New chat, clear context and delete history bump
the same id. Written by Codex in a shared worktree, reviewed before commit.

**Regression test.** `ChatArea.reviewResumeCancel.test.jsx`: unmount cancels the poll; a
continuation replaced in the same tick never starts polling. Both failed before the fix.

**Not covered.** Two review clicks in the same tick still send `resumeQuery` twice (only one
continuation proceeds). The poll is stopped by predicate; the in-flight request is not aborted.

**Prevention.** When a component gets an "attempt identity", list every async path in it, not
only the one that was reported.

### Review and send actions accepted two synchronous submissions (V6 task 14, 2026-11-13)

**Symptom.** Two clicks in one React turn called `resumeQuery` twice for approve, edit, or
reject. The same race submitted `/query` twice from the composer. A second review click after
the resume request resolved was also accepted while result polling continued.

**Root cause.** Both handlers treated React state (`reviewSubmitting` / `loading`) as a
synchronous mutex. Event handlers in the same turn retain the previous render's values, so
both calls passed their guards. The backend does not re-run the continuation: the first
request changes `interrupted` to `running` under `query_jobs_lock`, and the second gets 409.

**Fix and regression.** `ChatArea` now acquires ref-backed locks before either handler's first
asynchronous boundary. The review lock covers resume plus polling, releases in `finally`, and
is reset when a new review interrupt is surfaced. The send lock participates in cancellation
and only releases from the current attempt. `ChatArea.reviewResumeCancel.test.jsx` covers all
three decisions and polling; `ChatArea.attemptIdentity.test.jsx` covers same-turn send clicks.

### Chat follow-up suggestions were cut at the composer's right edge (V6, 2026-11-13)

**Symptom.** After an answer, the third suggestion ("Khái niệm nào trong <tên tệp>.pdf khó hiểu
nhất?") ended mid-word at the composer's edge at every width, including 1440px.

**Root cause.** The row was `flex overflow-x-auto scrollbar-none` with `flex-shrink-0` chips: one
line that scrolled sideways with its scrollbar hidden. Nothing showed there was more, and a mouse
user could not scroll it. Every chip also carried the full file name with its extension.

**Fix.** The suggestions are a labelled group that wraps; a chip may take two lines; file
extensions are dropped from the document name. The stop control has the word "Huỷ" next to its
icon so it does not read as the send button.

**Regression test.** `e2e-fixture/chat-composer.spec.js`: every suggestion and the input inside
the composer at 320/390/768/1440, light and dark; 44px chips on phones; keyboard; the stop control.

**Prevention.** Hiding a scrollbar hides the only sign that content continues. Wrap, or show the
overflow.


### The on-screen keyboard covered the chat composer on phones (2026-11-14)

**Symptoms:** on a phone, focusing the chat input left the composer and its send button
behind the keyboard; the workspace shell kept its full height. (Reproduced with a simulated
iOS keyboard in Chromium; no real device was used.)

**Root cause:** the workspace shell was `h-screen` (`100vh`), and the left drawers
`calc(100vh - 56px)`. `100vh` is the largest viewport: it ignores browser toolbars, and iOS
Safari also keeps it when the keyboard opens, shrinking only `window.visualViewport`. The shell
never scrolls itself, so its bottom (the composer) stayed below the visible area. The viewport
meta did not ask Android Chrome to resize content for the keyboard either.

**Fix:** `useAppHeight` (in `MainLayout`) keeps `--app-height` equal to
`visualViewport.height`; the shell uses `.app-shell-height` (`100vh`, then `100dvh`, then
`var(--app-height, 100dvh)`), the drawers `calc(var(--app-height,100dvh) - 56px)`; the
viewport meta adds `interactive-widget=resizes-content`.

**Regression:** `e2e-fixture/mobile-viewport.spec.js` (simulated `visualViewport` at
390x844, 320x640, 768x1024; red before: composer bottom 820 with 508 visible) and
`src/hooks/useAppHeight.test.jsx`.

**Prevention:** a full-screen container that does not scroll itself sizes to the visible
viewport, never `100vh`. Headless tests cannot open a keyboard: drive `visualViewport`
directly and say that it is a simulation.


### iOS pans the visual viewport: header hidden, half the screen blank (2026-11-15, follow-up)

**Symptoms (simulated):** with the keyboard open, Safari pans the visual viewport to the
focused input (`visualViewport.offsetTop` 336 at 390x844). The #184 shell, sized to
`visualViewport.height` but still at the top of the layout, then showed only its lower part:
the header above the visible area, and blank space below the composer.

**Root cause:** `useAppHeight` read `height` only and listened to `resize` only; a pan is a
`scroll` event on `visualViewport` and changes `offsetTop`, not `height`. Pinch zoom also
shrinks `height` (by `scale`) and would have reflowed the shell.

**Fix:** `--app-offset-top` + `html.vv-panned .app-shell-height { transform: translateY(...) }`
(the class only while panned, because a transform makes the shell the containing block of
its fixed drawers), `scroll` and `orientationchange` listeners, `height * scale`, and no
style write when nothing changed.

**Regression:** `useAppHeight.test.jsx` (5 red on the old hook) and
`e2e-fixture/mobile-viewport.spec.js` pan + open-drawer cases (2 red on the old hook).

**Prevention:** on iOS the visible area is `offsetTop .. offsetTop + height`, both of which
change; test both. Still simulation: no iPhone, Safari or WebKit run.


### Phone source drawer: no Escape, focus left behind it (2026-11-15)

**Symptoms:** at phone width, opening "Mở thư mục nguồn" left keyboard focus on the header
behind the drawer, and Escape did nothing (only the X and the backdrop closed it).

**Root cause:** the Escape effect covered the right drawer and the tablet shelf only, and
nothing moved focus into the left drawer when it opened (the reverse hand-off, focus out of a
closing surface, already existed).

**Fix:** Escape also closes the left drawer (still deferring to an open `aria-modal` dialog);
opening it focuses its first control.

**Regression:** `e2e-fixture/workspace-drawer-focus.spec.js` (red before: focus not inside).

### Study page titles shrank to "K…" on phones (2026-11-15)

**Symptoms:** at 390px the quiz result header showed its title as one letter and an
ellipsis next to "Kế hoạch ôn tập (2 chủ đề)"; at 320px the title was 0px wide.

**Root cause:** `StudyShell`'s default header was one non-wrapping flex row with the title
at `min-w-0` and the actions `shrink-0`: the actions kept their width and the title absorbed
the whole shortage.

**Fix:** the default header wraps (`flex-wrap`) and the title keeps
`min-w-[min(100%,13rem)]`, so the actions move to a second row instead.

**Regression:** `e2e-fixture/quiz-review-v6.spec.js` per-width test asserts a readable title
width (red before: 0px at 320, "K…" at 390).

**Prevention:** in a row with fixed-width actions give the text a minimum width and let the
row wrap; `min-w-0` alone lets it collapse to nothing.

### Two submits of one quiz at the same moment were both graded (2026-11-14)

**Symptoms:** two requests that submit the same attempt (diagnostic) or the same practice
quiz at almost the same time both returned 200 and both were graded: two grading runs, two
mastery snapshots, and for practice two graded attempts. Two opens of one quiz created two
`in_progress` attempts. Sending the same practice answers again right after the first
response also created and graded a second attempt.

**Root cause:** every step was read-then-write with no lock. `repository.submit` read
`status == "in_progress"` with a plain `s.get` and then wrote `submitted`; `open_attempt`
looked for an `in_progress` attempt and inserted one if none was found (no unique
constraint); `practice.submit` always opened a fresh attempt, so even a sequential duplicate
was a new attempt. The frontend ref locks (#162) only cover one tab and one click burst.

**Fix:** `repository.submit` reads the attempt `FOR UPDATE`; `open_attempt` locks the quiz
row before its lookup; `practice.submit` calls `repository.submit_practice`, which opens,
fills and submits in one transaction under the quiz row lock and returns None (409, the
existing "no longer in progress" error) when the same answers were submitted for that quiz
by that learner in the last `PRACTICE_REPLAY_WINDOW_S` (30) seconds. No route, payload or
status code changed.

**Regression:** `BE/tests/test_attempt_submit_concurrency.py` (PostgreSQL only). The tests
make two threads meet inside `repository._now()` (after the status read, before the
write), so the race is forced, not hoped for. Red on `main`: all four fail (two 200s, two
attempts, a second graded practice attempt). Green after, five repeated runs.

**Prevention:** a status transition is a conditional write or a locked read, never a plain
read followed by a write. A test for it must force the interleaving (a barrier between the
read and the write); two threads started together usually run one after the other and pass.


### Practice submit: a 30 s guess instead of idempotency, and attempts stuck `submitted` (2026-11-15)

**Symptoms:** (1) #183 recognised a retried practice submit only by "same answers within
30 s": a deliberate retake with identical answers got 409, and a retry after 30 s graded a
second attempt. (2) When grading raised after the submit transaction had committed (LLM
outage, bug, killed process) the attempt stayed `submitted` forever: the retry was a 409
replay and no route graded it again (reproduced on `1d787f8`).

**Root cause:** the server had no identity for "one logical submit", so it guessed from
content and time; and grading ran outside the submit transaction with nothing recording
who was grading or letting anyone take over.

**Fix:** optional `idempotency_key` (body) / `Idempotency-Key` (header) on
`POST /api/practice/<id>/submit`. The attempt row stores `submit_key` +
`submit_fingerprint` (sha256 of quiz + answers) under a partial unique index
`(user_id, submit_key)`, so the record lives exactly as long as the attempt and cannot
expire into a regrade. Same key + same payload: the stored result (200, same body), never a
second grading; same key + other payload: 422; still grading: 409 "Bài nộp này đang được
chấm..." and the FE asks again with the same key. `grading_claimed_at` is the grading claim:
released on an exception, taken over after `GRADING_LEASE_S`; `save_grades(once=True)` keeps
a second grader from writing or re-running gap analysis. Keyless requests keep the #183
window, but a replay of a stuck `submitted` attempt now grades it.

**Regression:** `BE/tests/test_practice_idempotency.py` (PostgreSQL, barriers/events, no
sleeps), `FE/src/pages/study/Practice.idempotency.test.jsx` (5 red on the old page).

**Prevention:** an operation that may be retried needs a client-chosen identity stored
with its result; time windows only guess. Any work done after the commit that marks a
state needs a claim that a retry can see and, after a lease, take over.


### Draft answers could change a graded attempt (2026-11-15)

**Symptoms:** a draft save (`PATCH /api/attempts/<id>/answers`) arriving while the same
attempt was being submitted could overwrite answers after submit and grading had committed;
the score no longer matched the stored answers.

**Root cause:** `attempts.save_answers` checked `status == "in_progress"` in one transaction
and `save_draft_answers` wrote in another, without a lock or re-check.

**Fix:** `save_draft_answers` takes the attempt row lock (`FOR UPDATE`, the one `submit`
takes) and writes only while `in_progress`; otherwise the use case raises `AttemptDaNop`
(409, as for a draft on a submitted attempt).

**Regression:** `test_attempt_submit_concurrency.py::test_a_draft_save_that_loses_the_race_to_submit_changes_nothing`
(red before: the late write landed).

**Prevention:** a status check and the write it guards belong in one transaction under the
row lock (same lesson as 2026-11-14).


### #185 review: keyless dead grader, lost mastery, foreign release, stale FE keys (2026-11-15)

Independent review (`task20-codex-185-review.md`) of the first #185 head. Fixed:
- **Keyless dead grader never recovered:** the keyless retry looked only 30 s back, the claim
  lasts 300 s. Now a `submitted` attempt with the same answers and an expired (or no) claim is
  reclaimed at any age.
- **Mastery lost between the score commit and gap analysis:** a same-key retry said `done`
  forever with no mastery rows. A `done` retry and the practice comparison now repair it
  (fail-open, as the generic concept-mastery route does).
- **An old grader released a newer claim:** release now clears only the claim timestamp this
  request set (`submit_practice` returns it).
- **FE kept a spent key:** a 422 and a graded attempt found on reload now forget the key.
- **Index build blocked writes:** `CREATE UNIQUE INDEX CONCURRENTLY` in an autocommit block.

**Regression:** three PostgreSQL tests in `test_practice_idempotency.py`, two FE tests in
`Practice.idempotency.test.jsx` (red on the previous head).

Not fixed here (reported): diagnostic grading has no claim; anonymous keys are bearer
tokens; generic attempt routes accept a practice quiz.

### #185 migration: an interrupted CONCURRENTLY build passed as done (2026-11-16)

**Root cause:** a `CREATE UNIQUE INDEX CONCURRENTLY` that fails half-way (lost connection,
lock or statement timeout, a duplicate key) leaves the index in the catalog marked INVALID.
It enforces nothing. The migration used `IF NOT EXISTS`, which checks only the name, so a
rerun skipped it and Alembic stamped the revision: "one key per owner" silently not
enforced. The same name check also accepts a hand-made index with the wrong definition, and
nothing looked again once `alembic_version` was at head. A first fix (`2bb0c48`) dropped and
rebuilt an invalid index automatically; that is not allowed on production.

**Fix:** the migration builds the index only when absent, then proves it from `pg_index`
(`shared/db_schema_checks.py`: schema, table, valid, ready, unique, btree, columns
`(user_id, submit_key)`, predicate `submit_key IS NOT NULL`) and raises otherwise, so the
revision is not stamped. It never drops or rebuilds an existing index. `deploy.sh` step 5b
runs the read-only `python -m scripts.verify_db_schema --moi-truong production` after the
migration and before `compose up`; on failure the deploy dies and the old backend keeps
serving. Recovery is manual: `docs/RUNBOOK_SUBMIT_KEY_INDEX.md`.

**Regression:** `tests/test_attempt_submit_key_migration.py` (real faults: lock_timeout
interruption, duplicate key, four wrong definitions, index dropped at head; red on
`2bb0c48`), `scripts/tests/test_deploy_pinning.sh` (order migration, verify, up; a failed
verify never activates or downgrades), two mutations in `test_deploy_guard_mutations.sh`.

**Prevention:** check `indisvalid`/definition from the catalogs after any concurrent index
build, in the migration and again at deploy time.

### #185 test harness: submit-key migration tests broke on a Windows console (2026-11-16)

**Root cause:** `_run` in `BE/tests/test_attempt_submit_key_migration.py` called
`subprocess.run(text=True)` with no encoding. On Windows the parent decodes the child's
output as cp1252; the scripts print Vietnamese, the reader thread dies with
`UnicodeDecodeError` (byte 0x9d), `stdout` is `None` and `result.stdout + result.stderr`
raises `TypeError`. Six tests failed that way. The runbook test then stopped before its
repair steps with duplicate keys still in the table, the `db` fixture teardown could not
rebuild the unique index (`UniqueViolation`), and the INVALID index it left made two tests in
other files fail. Product code was never involved; CI (Linux, UTF-8) passed.

**Fix:** `_run` passes `encoding="utf-8", errors="replace"` (the pattern of
`test_production_migration_contract.py`) and `PYTHONUTF8=1` to the child. The fixture
teardown resets `lock_timeout` and clears duplicate keys (keeps the first per owner, test
database only) before rebuilding the index.

**Regression:** on a cp1252 console, no `PYTHONUTF8`: before 6 failed + 1 error in the file,
after 155 passed across the ten migration/idempotency/concurrency files and
`test_guided_postgres_store.py`. A copy of the runbook test made to fail right after the
duplicate keys: old fixture -> teardown ERROR and the practice idempotency test fails; new
fixture -> no teardown error, the next tests pass, verifier says valid. Logs:
`studymap-qa-execution/v6/results/185-harness/`.

### Diagnostic attempts stuck in `submitted`; two graders on one attempt (2026-11-17)

**Root cause:** `submit_attempt` committed `submitted` before grading. A crash or a grading
error in between left the attempt there for good: a second submit answered 409, nothing
swept attempts, and the result page only said "stuck" after 5 minutes. Both diagnostic
graders used `grade_attempt(once=False)`, so a duplicated or retried job wrote scores
twice (last wins) and ran gap analysis twice. Mastery rows were NOT doubled
(`analyze_attempt` rewrites the per-attempt snapshot). A process dying between the score
commit and gap analysis left a graded attempt with no mastery.

**Fix (owner-approved scope):** the claim of #185 (`grading_claimed_at`, lease) is taken at
submit and returned; a retry reclaims a free/expired claim (`reclaim_for_retry`), answers
202 while a grader holds it or its job is queued, 200 with the STORED result for a graded
attempt (mastery rebuilt if missing, no LLM). Jobs are fenced (`start_grading_job`): only
the registered job grades; a stale or duplicated job ends as a no-op BEFORE any model
call. A failed enqueue forgets the job, releases the claim and refunds the retry. Learner
retries are capped per attempt (`GRADING_MANUAL_RETRY_MAX`, 3) on the diagnostic AND the
practice route. The generic route refuses practice quizzes. A recovery sweep exists but
is OFF (`GRADING_RECOVERY_ENABLED`), dry-run by default, batch/attempts/inflight capped,
one budget across processes (advisory lock), enqueue-only. `grading_state` in results
drives the FE "Thử chấm lại".

**Regression:** `tests/test_diagnostic_grading_recovery.py` (29; 5 red on `5e18271`, 8
more red on the first implementation after Codex's review), FE
`QuizResult.retryGrading.test.jsx` (9; 6 red on the old page).

# A provisional result (AI grader outage) could never be regraded (fixed 2026-11-17)

**Symptom:** when the model failed on a short answer, grading still finished: the
attempt became `graded` with `ungraded_count > 0`, `grading_complete = false`, and the
page said "Kết quả tạm thời". Nothing could ever grade those answers again: a submit of
a graded attempt answers 200 with the stored result, and #188's "Thử chấm lại" exists
only for a `submitted` attempt whose grading job died. The attempt stayed out of
progress and completion for good. #189 makes a slow provider hit its real deadline, so
this state can become more frequent.

**Root cause:** recovery was designed around one failure (a dead grading job) and the
claim/fencing code gated everything on `status == "submitted"`. A second, more common
failure (the model fails, the job succeeds) ends in a different state that no path
handled. Also, `save_grades` left `grading_claimed_at` and `grading_job_running` set
after writing the result, which made any later claim look live for the lease.

**Fix:** `POST /api/attempts/<id>/regrade` (`regrade_provisional`). Under the row lock
`reclaim_for_regrade` takes the claim, counts one `manual_retries` (same cap as #188) and
registers `regrade_job_id` in the same transaction, so a concurrent request answers 202
with that job. Only that job may regrade (`start_grading_job` returns "regrade"; the
job that produced the provisional result, redelivered, returns "done"). The job grades
only answers with `verdict IS NULL` and `save_regrade` writes them, the totals and
`ungraded_count` in one transaction, never touching an answer that has a verdict or any
`user_answer`; gap analysis reruns (snapshot overwrite). The attempt stays `graded`
throughout: the provisional result is visible until a better one replaces it. 200 when
nothing is left, 409 `HetLuotChamLai` when retries are used up (result kept), 404 for
another learner, 409 `KhongCoCauChoChamLai` when the attempt is not graded. `save_grades`
now ends the claim. The result page shows "Chấm lại câu còn thiếu" on
`regrade_state == "available"` and polls while it is "running".

**Review fixes (Codex task34):** (1) a regrade job that ended (model failed again, or
it crashed) kept `regrade_job_id`, so the queue delivering the same job again ran a
second, uncounted regrade: `release_job_claim` now retires the registration with the
job. (2) Scores were published before the gap analysis ran: the job now holds the claim
until its analysis is written and releases it last (`save_grades` / `save_regrade` no
longer end it), `regrade_state` stays "running" through the analysis, and a regrade
cannot start while the first grading still analyses. (3) A review plan built from a
provisional result was cached and outlived the regrade: `review_plans.generate` refuses
a provisional attempt while a regrade can still change it (409), and the result page
offers no plan link then. Owner decision 2026-11-17, revised the same day: the
first rule (a plan only once the retries were used up) made a learner spend up to three
paid regrades, even during an outage, to get a plan, and the page did not say why. Now a
plan is built from the graded answers whenever no regrade is running (409 only while one
is queued or running); plan responses carry `ungraded_count`, the review page says the
plan covers only the graded answers, and a later regrade that changes the result marks it
`outdated`. A plan is written only under the attempt's row lock (the lock a regrade takes to
write its result), and only if `graded_at` is still the one the plan was built from and no
grader holds the claim; otherwise 409 (Codex task34 re-check 3: a regrade starting during
the up-to-120 s model call could otherwise leave a stale plan labelled current). Existing plans are left as they are (deleting
one cascades to practice quizzes).
Practice attempts are out of scope: their route refuses a regrade (open item, #159).

**Re-check fixes (Codex task34 re-check):** a plan built before a regrade changed the
result is returned with `outdated: true` (plan `created_at` < attempt `graded_at`) and
the review page says its topics may not match the new result; synchronous grading
(objective-only, inline) ends its claim in `save_grades` again (only a grading job keeps
it until its analysis). "Tạo lại kế hoạch" already deleted the old plan and, through the
FK cascade, its practice quizzes and their attempts, without asking: it now asks first
(`DestructiveConfirmDialog`, owner decision 2026-11-17), and the outdated note does not
point the learner at it.

**UX fixes (agy task35):** the banner's button sat beside the text with `shrink-0`: at
320px the explanation was a 41px column (measured in Chromium). It now sits below the
text; E2E checks the text is wider than 200px at 320px and nothing scrolls sideways (the
check fails on the old layout). One live region (the text paragraph; the spinner is
`aria-hidden`), the button outside it, focus moves to the text when the button goes
away, the 409 message is not stacked on the used-up message, and an ungraded answer's
badge uses the muted colour instead of the incorrect red. Kept: the name "Chấm lại câu
còn thiếu" (it regrades missing answers; "Thử chấm lại" retries a stuck grading). Not a
deadlock (F8): after the 5-minute stall note, "Chờ thêm" asks the server again, which
reports "available" once the lease of a dead regrade has expired.

**Regression:** `BE/tests/test_provisional_grading_recovery.py` (23, PostgreSQL),
`FE/src/pages/study/QuizResult.provisionalRegrade.test.jsx` (11),
`FE/e2e/quiz-provisional-regrade.spec.js` (4, real backend, fake grader that fails once
then succeeds; both auth modes).

**Prevention:** when a recovery path is added, list every terminal state a failure can
end in, not only the one that was reported. A result write must also end the claim that
fenced it.

**Test isolation note:** the recovery-sweep tests in `test_diagnostic_grading_recovery.py`
take the oldest stuck attempts of the whole database. On a database reused across runs,
stuck attempts left by earlier runs (aged 30 days) fill the batch and three sweep tests
fail (also on #188 alone). They pass on a fresh database (CI). Scope the sweep tests'
candidates if this database reuse becomes common.

# A provisional practice result could never be regraded (fixed 2026-11-18, #159 item 17)

**Symptom:** practice grades inside the submit request. When the model failed on a short
answer the attempt became `graded` with `ungraded_count > 0` ("N câu chưa chấm được"),
the same Idempotency-Key returned that stored provisional result, and #190's regrade
route refuses practice attempts: the answer stayed ungraded for good.

**Root cause:** #190 fixed the diagnostic route only; practice has its own route,
synchronous grading and key rules.

**Fix:** `POST /api/practice/<id>/regrade` (`practice.regrade`), synchronous like the
submit. It reuses #190's primitives with a per-request token: `reclaim_for_regrade`
(claim + `manual_retries` cap + token registration in one transaction),
`start_grading_job` (role "regrade"), `regrade_ungraded` (only `verdict IS NULL`, never
`user_answer` or a graded answer) and `release_job_claim` after the gap analysis. 200
with the stored attempt (also when nothing is left), 409 `NopBaiDangCham` while another
request regrades, 409 `HetLuotChamLai` when retries are used up (no model call), 404 for
another learner or an attempt of another quiz. The submit's Idempotency-Key contract is
unchanged (no attempt opened, no answer written). Practice page: "Chấm lại câu còn
thiếu" under a provisional score. No schema change.

**UX review fixes (agy task38):** the used-up 409 now carries a stable machine field
`ma: "het_luot_cham_lai"` (additive; the message is unchanged, also on the diagnostic
route) and `_appError` keeps the response body, so the page no longer matches wording;
the banner matches #190 (warn border, icon, "Kết quả tạm thời.", the exact count) on its
own row of the flex-wrap score card; a regrade that grades nothing says so; focus moves
to the banner text or the score card when the button goes away.

**Regression:** `BE/tests/test_practice_provisional_regrade.py` (12, red first),
`FE/src/pages/study/Practice.provisionalRegrade.test.jsx` (6, red first).

**Review fixes (task39: owner checks of timeout, lease, aborted request, concurrent
retries, reload after used-up retries, duplicate model calls):**
- *No heartbeat inside the request.* `practice.regrade` called `regrade_ungraded`
  without `progress_cb`, so its claim was never renewed between answers. A regrade
  longer than `grading_lease_s()` (several answers at `GRADE_LLM_TIMEOUT_SEC` + queue
  wait) let a second request reclaim and pay for the same answers again, while the
  first kept calling the model (its write was already fenced off). Now it renews before
  each model call, as the grading job does, and answers 409 `NopBaiDangCham` once its
  claim was taken over, before the next call.
- *Takeover during the last model call* (agy task40): no heartbeat follows it, so the
  takeover shows only when `save_regrade` refuses the write. The request then answered
  200 with the unchanged provisional result and "thử thêm" while the other request was
  still grading. It now answers 409 `NopBaiDangCham` too.
- *Reload lost the provisional result.* The comparison counts complete results only
  (409 while provisional), so a reload showed the empty quiz: no "Kết quả tạm thời", no
  regrade offer, no word that retries were used up. `GET /api/practice/<id>` now adds
  `latest_attempt_id` (latest graded attempt, provisional too; additive) and the page
  reloads that result, its offer, or "Đã hết lượt chấm lại".
- *Result page dead end.* A provisional practice attempt opened from "Bài đã làm gần
  đây" lands on the generic result page, which offered "Chấm lại câu còn thiếu" and
  posted to `/api/attempts/<id>/regrade`; that route refused practice with a developer
  message, every time. It now hands practice attempts to `practice.regrade` (inside the
  request, 200).
- *Not changed, owner risk:* production runs one sync gunicorn worker with
  `GUNICORN_TIMEOUT=120` while one grading call may take `GRADE_LLM_TIMEOUT_SEC` (120) +
  queue wait. An inline grading (practice submit, and now practice regrade) can hold
  the only worker and be aborted; the claim then expires after the lease and the used
  retry is not refunded. Pre-existing for practice submit.

**Regression:** `test_practice_provisional_regrade.py` +3 (lost claim stops before the
next model call; result-page route regrades practice; the page finds a provisional
result again), `Practice.provisionalRegrade.test.jsx` +3 (reload), new E2E
`FE/e2e/practice-provisional-regrade.spec.js` (3, real Flask + PostgreSQL + browser,
fake grader; `run_e2e_server.py` now stubs practice question generation too). All red
first except the E2E, written after the unit reds.

## Practice regrade moved to the background job (task A, 2026-11-18, stacked on #192)

**Problem (Codex task39 192-2/192-3, owner decision):** #192 graded inside the HTTP
request. Production runs one sync gunicorn worker with `GUNICORN_TIMEOUT=120` (compose
`environment:` overrides `.env`), and one model call may take 120 s plus queue wait: one
regrade could hold the only worker and be aborted, and a dead worker kept a counted retry.

**Fix:** `POST /api/practice/<id>/regrade` checks ownership and hands the attempt to
#190's `regrade_provisional`: 202 + `job_id` (the same job while one is queued or
running), 200 with the stored result when nothing is left, 409 when retries are used up.
`/api/attempts/<id>/regrade` takes practice attempts the same way (the inline delegation
of task39 is gone). The page polls the stored result every 3 s for at most 5 min, then
says the regrade is taking long; a reload during the job keeps waiting.

**Retry accounting (shared, so the diagnostic route follows it too):** `start_grading_job`
marks `regrade_started_job` when a regrade job reaches its model work. A later
`reclaim_for_regrade` gives back the previous retry once only when that job never
started: no marker AND its job row still `pending` (lost by the queue, worker died
before taking it). A job that started and died keeps its retry counted, so dead workers
cannot refund paid model calls without end. Both signs are required so a job registered
before the marker existed, which did run, is not refunded at deploy time. No schema
change (`metadata_json`).

**Regression:** `test_practice_provisional_regrade.py` rewritten for the job (22 tests,
including lost job refunded once, started-and-died counted, legacy job not refunded,
failed enqueue refunded, duplicate delivery grades once, diagnostic route refund),
`Practice.provisionalRegrade.test.jsx` +4 (wait, exhausted after the job, 5-minute bound,
reload during the job), E2E `practice-provisional-regrade.spec.js` now expects 202 and
exactly one job.

**Review fixes (Codex task44):** the practice poller was stopped for ever under the app's
`React.StrictMode` (setup, cleanup, setup left `mountedRef` false, so the button stayed
"Đang chấm lại…" after a 202); the flag is now set on every setup. The route reuses the
component when only the quiz id changes, so a wait for quiz A could write A's result into
quiz B; every wait now checks the current quiz id after each await, and loading a quiz
starts from a clean result/comparison/regrade state. Regression: 2 Vitest tests (StrictMode,
quiz change), red first.

**Review fixes (Codex task46):** the quiz-id fence covered only the successful poll. A
regrade request of quiz A that failed after the page moved to quiz B wrote A's error into
B's banner (and A's lock blocked B's button), and A's own late `load()` could replace B's
quiz, comparison or result. Every continuation of the regrade (success, failure,
`finally`) and of `load()` now checks the quiz id it started for; loading a quiz also
frees the regrade lock. Regression: 2 Vitest tests, red first.
## "Tạo lại kế hoạch" archived instead of deleting practice history (issue #18, option B, 2026-11-19)

**Problem:** `review.service._persist` deleted the old plan; the database cascade
(`review_plan_items` -> `quizzes.source_review_item_id` -> attempts -> answers,
`concept_masteries`) deleted every practice quiz made from its topics with its results.
#190 only added a warning dialog.

**Fix (owner option B, migration `20261118_review_item_archive`, disposable PostgreSQL
only; not applied to any hosted database):**
- `review_plan_items.archived_at` (nullable). The whole-table `UNIQUE (review_plan_id,
  priority)` became the partial unique index `uq_review_plan_items_priority_active ...
  WHERE archived_at IS NULL`: archived and current topics of one plan share priorities.
  The index is built CONCURRENTLY and verified before the old constraint is dropped; the
  upgrade is rerun-safe; `verify_db_schema` checks all three facts.
- Regeneration keeps the plan row (same id), archives its current topics, adds the new
  ones, and moves `created_at` (the generation time; otherwise #190 marks the new plan
  outdated). No foreign key changes, nothing deleted.
- Readers: `items` are current topics only; `archived_items` (additive) lists the old ones
  with their practice quizzes; the Library lists current topics; `get_item` still
  resolves archived topics (history, practice pages, comparison).
- `POST /api/practice/generate` refuses an archived topic (409 "Chủ đề này thuộc kế hoạch
  cũ..."); a practice quiz already made from it can still be opened, submitted and
  regraded.
- The page asks with an honest archive confirmation (plain `Modal`, no "xoá vĩnh viễn"
  dialog) and shows "Kế hoạch trước" read-only.
- Downgrade refuses while archived topics exist (owner: roll back code only, keep the
  column). Old code on the new schema behaves as before while nothing is archived.

**Regression:** `test_review_plan_archive.py` (9), `test_review_item_archive_migration.py`
(6: verified head, rerun-safe, partial index, downgrade refusal, downgrade/upgrade on a
fresh database, verifier fails closed), `test_gap_and_review.py` regenerate test updated,
`ReviewGuide.practiceCustomize.test.jsx` (4 new). Red first on the old application code.

**Review fixes (Codex task46):**
- *Code-only rollback is not safe (P1).* The first text said "roll back code only, keep
  the column". Code older than this migration deletes the plan on regeneration, and the
  cascade deletes archived topics with their practice history; `scripts/rollback.sh`
  accepts any ledgered SHA. The migration docstring, its downgrade message and the new
  `docs/RUNBOOK_REVIEW_ITEM_ARCHIVE.md` now state the rollback floor: once a topic is
  archived, roll back only to code containing this revision, or roll forward. A hard
  guard (a trigger refusing to delete a plan with archived topics, or a schema floor in
  `rollback.sh`) is proposed for owner approval, not implemented.
- *Wrong runbook (P3).* `verify_db_schema` printed the submit-key runbook for every
  failure; each check family now prints its own.
- The migration test fixture reruns the revision after every test (stamp previous +
  migrate), so a test that fails half-way cannot leave the index dropped for the next.

## Two guards for archived review history (owner decision 2026-11-19, Codex task46/48 P1)

**Problem:** after #194 archives a topic, code older than #194 (a rollback, a hand delete)
deletes the plan on regeneration and the FK cascade deletes the archived topics with
their practice quizzes, attempts, answers and mastery. Documentation alone did not stop
`scripts/rollback.sh`, which accepts any ledgered SHA.

**Fix:**
1. Migration `20261119_review_item_guard` (PostgreSQL triggers, fail closed, SQLSTATE
   23001, hint names `docs/RUNBOOK_REVIEW_ITEM_ARCHIVE.md`, no row data): refuse DELETE
   of a plan holding archived topics while its attempt, user and document all exist;
   DELETE of an archived topic while its plan exists; UPDATE that un-archives or moves
   one; TRUNCATE of either table while archived topics exist. Deleting a document, an
   account or an attempt still removes everything made from it, as before. Race: the new
   code updates the plan row in its archiving transaction, so an old-code DELETE waits
   for that lock and its row trigger then sees the committed archive. `verify_db_schema`
   fails while a guard trigger or function is missing or disabled. Downgrade refuses
   while archived topics exist. The revision id must fit `alembic_version` (32 chars).
2. `scripts/rollback.sh` runs `scripts.rollback_preflight` (read-only) before any
   checkout or build: with archived topics, the target tree must contain migrations
   20261118 and 20261119 and a review service that knows `archived_at`. A failed or
   unreadable preflight refuses; break glass does not skip it.

**Regression:** `test_review_item_archive_guard.py` (12: old-code ORM delete, SQL delete,
children first, un-archive, truncate, many regenerations, attempt/document deletes
allowed, old-code delete racing the archive, verifier missing/disabled trigger, guard
downgrade refusal), `test_rollback_preflight.py` (2), `scripts/tests/test_deploy_pinning.sh`
section R (6 cases) and 3 new mutations in `test_deploy_guard_mutations.sh`. Red first,
except `test_rollback_preflight.py`, written together with the module it tests.

**Review fixes (Codex task50, BLOCK: four P1, two P2, one P3), all red first:**
- *Lock order.* `_persist` archived the topic rows first and locked the plan row only at
  flush; an old-code DELETE could take the plan lock in between, pass its trigger
  (archive not committed), and deadlock with the archiver. Reproduced on the old service:
  the archiver was the deadlock victim and the delete committed (history lost). The plan
  row is now `SELECT ... FOR UPDATE` before archiving; the race test drives the real use
  case and pauses inside its transaction; a contract test checks the SQL order.
- *Rollback accepted `guard=0`.* Now refused whenever the archive schema exists.
- *Keyword compatibility.* `archived_at` in a comment passed. A target is archive-aware
  only if its tree carries both migrations and `BE/shared/archive_contract.py`
  (`ARCHIVE_CONTRACT_VERSION = 1`), whose behaviour `tests/test_archive_contract.py`
  and the archive tests enforce on every CI-green SHA.
- *Downgrade race.* Both downgrades lock `review_plans` and `review_plan_items` (SHARE
  ROW EXCLUSIVE) before counting archived topics.
- *Verifier checked names only.* It now checks each trigger's `tgtype` and function and
  compares each guard function body with the contract in `shared.db_schema_checks`.
- *Archived rows were writable.* Any UPDATE/upsert of an archived topic is refused except
  its three nullable references going to NULL (FK SET NULL).
- *Preflight protocol.* stdout must be exactly one facts line (stderr kept apart); a
  stale or spoofed extra line is refused.
- *Database down (side note):* with unreadable facts only an archive-aware target may be
  rolled back to, so an outage does not block an emergency rollback to a safe SHA.

**Review fixes (Codex task52, BLOCK: three P1, one P2), red first:**
- *Reverse interleaving.* An old-code delete that took the plan lock before any archive
  existed found no archived topic and the cascade erased the current topics' practice.
  The plan guard now protects any practice history (an archived topic or a practice quiz
  made from a topic); the item guard refuses deleting a topic with practice; TRUNCATE
  checks both.
- *Downgrade 20261118 released its lock.* `DROP INDEX CONCURRENTLY` needed an autocommit
  block, which committed and released the table lock before `DROP COLUMN`. The index is
  now dropped non-concurrently inside the locked transaction.
- *search_path shadow tables.* Unqualified names let a session's `pg_temp` tables answer
  the EXISTS checks. Every guard function pins `search_path = <schema>, pg_temp`; the
  verifier requires it.
- *Overload-ambiguous verifier.* Bodies were read by name; now from the exact
  `pg_trigger.tgfoid` function, which must also be a zero-argument plpgsql trigger.

**Review fixes (Codex task53, BLOCK: two P1, one P2), red first:**
- *History, not archive only.* With the wider plan guard, code before #194 cannot
  regenerate a plan whose topic has practice. The rollback preflight now reports
  `history_topics` (archived or with practice) and `rollback.sh` refuses a non
  archive-aware target while it is > 0, once the archive schema exists (before #194 was
  ever deployed, rollbacks between older SHAs stay allowed). Both downgrades count the
  same history and lock `quizzes` too.
- *Practice from an archived topic, late.* The request checked before enqueueing and
  the worker inserted later. A `BEFORE INSERT OR UPDATE OF source_review_item_id` trigger
  on `quizzes` refuses it in the database. First version judged `archived_at` in the
  WHERE clause: on the old snapshot the row was filtered out without waiting or
  re-reading. The row is now locked unconditionally (`FOR SHARE`) and its latest
  `archived_at` read.

**Review fixes (Codex task54: one deadlock, one TOCTOU, one bypass), red first:**
- *Practice insert vs regeneration deadlock.* The regeneration locks attempt, plan, then
  topic; the practice trigger locked the topic, then the FK check wanted the attempt.
  Reproduced: deadlock, the archive was the victim and the practice row was inserted.
  The trigger now takes the plan's attempt `FOR KEY SHARE` first, then the topic.
- *Rollback TOCTOU.* History counted at preflight could appear while the rollback built.
  Once the archive schema exists every non archive-aware target is refused (the schema
  only changes under the deploy lock rollback.sh holds).
- *Practice quiz delete/detach.* `DELETE FROM quizzes` cascaded practice attempts,
  answers and mastery while their parents existed, and changing `source_review_item_id`
  detached the quiz. Both are refused (and `TRUNCATE quizzes`); document, account and
  attempt deletes still cascade.

**Review fixes (Codex task55: one P1, one P2), red first:**
- *Diagnostic quiz as a delete root.* The quiz DELETE guard looked only at practice
  quizzes; deleting the diagnostic quiz cascaded through its attempt, the plan, every
  topic and every practice quiz while the user and document existed. Any quiz delete is
  now refused while one of its attempts owns a plan with history and that plan's user
  and document exist.
- *Practice provenance.* Only `source_review_item_id` was frozen; `quiz_type` and
  `source_attempt_id` could be rewritten (hiding the quiz, breaking the comparison). All
  three are read-only for a practice quiz.

**Review fixes (Codex task56: two P1 races, one P2), red first:**
- *One serialisation point.* The delete guards judged history on their snapshot, before
  a racing regeneration or practice insert committed; their cascade then waited and took
  the new history. Reproduced both (diagnostic quiz delete vs the first archive, plan
  delete vs a practice insert). Every guard now locks the owning attempt first (`FOR
  UPDATE` in the plan and quiz delete guards; regeneration already holds it `FOR UPDATE`,
  a practice insert `FOR KEY SHARE`), then judges with a fresh snapshot.
- *Active topics with practice* were rewritable, also atomically rewritten and archived.
  They are now read-only like archived ones, except the archive transition itself and
  the FK SET NULL of their references.

### Hard document delete deadlocked with "Tạo lại kế hoạch" (Codex task57, owner item 5, 2026-11-19)

- **Symptom:** deleting a source from the sidebar (`DELETE /sources/<id>`, `hard_delete`)
  while the same learner regenerated a review plan of that document: PostgreSQL aborted
  the regeneration with 40P01 (deadlock detected).
- **Root cause:** opposite lock order between two current-code flows. Regeneration locks
  the attempt `FOR UPDATE`, then the plan. The document cascade reached `review_plans`
  first (row lock, then the plan-delete guard), and the guard then waited for the attempt.
- **Fix:** `documents.repository.hard_delete` locks the document's attempts, then its
  plans (both ordered by id, `FOR UPDATE`) before `s.delete(document)`, in the
  regeneration's order.
- **Regression:** `BE/tests/test_review_history_document_delete.py::test_a_hard_document_delete_racing_a_regeneration_does_not_deadlock`
  (red on the old `hard_delete`: `{'archive': '40P01'}`; green 3/3). Same file: another
  learner gets 404 on both delete routes; the Library delete is soft and keeps history.
- **Prevention:** any new path that deletes or cascades through `review_plans` locks the
  owning attempt first. Only an OLD-code delete may still deadlock (accepted, runbook §3).

### Sidebar "Xóa" is a hard delete and said nothing about history (owner item 4, 2026-11-19)

- **Symptom:** `window.confirm('Xóa "<file>"?')` then the cascade removed every quiz, plan,
  practice quiz and result of the document, archived topics included.
- **Fix:** `SidebarLeft` uses the shared `DestructiveConfirmDialog` (checkbox required,
  names the loss, "Không thể hoàn tác"). The Library's delete is soft and is not touched.
- **Regression:** `FE/src/components/Layout/SidebarLeft.deleteSourceWarning.test.jsx`.

### `validate_env` died silently on a missing variable (found 2026-11-21, role separation)

- **Symptom:** `deploy.sh` printed "step 1/7: validating environment" and exited non-zero
  with no message when a checked variable was absent from the env file.
- **Root cause:** `env_value` ran `grep -E "^KEY=" | tail | cut` under `set -euo pipefail`;
  grep exits 1 on no match, the pipeline fails, and `val="$(env_value KEY)"` aborts the
  script before `validate_env` can list what is missing. Latent since the list existed:
  every required variable had always been present in the tests.
- **Fix:** `scripts/_lib.sh` `env_value`: `{ grep ... || true; } | tail -1 | cut ...`.
- **Regression:** `scripts/tests/test_deploy_pinning.sh` case "role separation on without
  MIGRATION_DATABASE_URL is refused before any migration" (red before the fix: no
  message; green after: names `MIGRATION_DATABASE_URL (DB_ROLE_SEPARATION=1)`).
- **Prevention:** a helper that reads optional input must not fail on absence under
  `pipefail`; test the "missing" branch of every validator, not only the happy path.

### Role separation: owner credential in the runtime env; NOINHERIT membership (Codex task60, 2026-11-21)

- **Owner URL in the runtime environment.** `MIGRATION_DATABASE_URL` was required in
  `/opt/memvid/env/.env`, which `backend` and `mindmap-worker` load through compose
  `env_file`: code execution in either service could connect as the table owner and
  undo the whole role contract. **Fix:** the owner URL lives only in
  `/opt/memvid/env/migration.env` (mode 600); `scripts/_lib.sh` `compose_migration` passes
  it (`-e NAME`, no value on the command line) to the one-shot migration, verification
  and rollback-preflight containers; `validate_env` refuses it in `.env`, refuses a
  missing or non-600 `migration.env`. **Regression:** `test_deploy_pinning.sh` (owner URL
  only in those runs, never in build/`up -d` or a command line; three refusal cases) and
  three mutations in `test_deploy_guard_mutations.sh`, each caught.
- **NOINHERIT membership passed verification.** `role_problems` used
  `pg_has_role(.., 'USAGE')`, which is false for a `NOINHERIT` member that can still
  `SET ROLE` to the owner. **Fix:** the app and read-only roles must be members of no
  role (`pg_auth_members`); this also catches predefined roles such as
  `pg_write_all_data`. **Regression:** `test_db_roles.py::test_any_role_membership_fails_verification_even_without_inherit`
  (red: `role_problems` returned `[]` with the membership and `SET ROLE` worked; green
  after) and `test_the_app_role_cannot_switch_to_the_owner`.
- **Prevention:** a least-privilege design is only as good as where the privileged
  credential is reachable from; check every container's `env_file`, not only the code
  that uses the credential. For role checks, test membership itself, not inherited rights.

### Role separation: unproven runtime login, MAINTAIN, API defaults, read-only sequences (Codex task62, 2026-11-22)

- **Runtime login never proven before cut-over.** Step 5b checked only the user NAME in
  `DATABASE_URL` and `/health` never touches the database; the guard compared host and
  database only, and on Supabase's shared pooler every project is `<host>/postgres`. A
  wrong password, a role without LOGIN, or `studymap_app.<other project>` deployed green.
  **Fix:** `migration_guard` refuses different `.<project_ref>` user suffixes;
  `verify_db_schema` logs in through the runtime URL (`db_roles.runtime_login_problems`:
  must be `studymap_app`, same database oid/name and server start time as the owner's
  connection, read a contract table; prints no URL or server message).
- **MAINTAIN invisible.** PostgreSQL 17's `MAINTAIN` was not among the compared
  privileges. **Fix:** compared on servers >= 17 for app, read-only and API roles; CI's
  role-contract step now runs on a PostgreSQL 17 service and fails if any role test skips.
- **API roles: defaults, sequences, functions.** Only existing tables were revoked.
  **Fix:** `apply` also revokes API sequence/function grants, `CREATE` on `public` and the
  owner's default privileges; `verify` checks them and fails on a non-trigger,
  non-extension `public` function they may `EXECUTE` (also through `PUBLIC`).
- **Read-only backups and sequences.** The contract gave sequences to the app only;
  `pg_dump` as the read-only role failed with "permission denied for sequence". **Fix:**
  read-only gets `SELECT` on every contract sequence, verified.
- **Regression:** `tests/test_db_roles.py` task62 section (8 red at `f2fe344`, green
  after; logs in `studymap-qa-execution/v6/results/db-roles/task62-*`).
- **Prevention:** a deploy gate must exercise the credential it is about to activate, not
  parse it. A privilege verifier must enumerate the server version's full privilege set
  and every object kind the platform grants by default, not only what exists today.

## Workspace mode snapped back after a quick second switch (XB-5, fixed 2026-11-29)

- **Symptom:** In WebKit, about 1 run in 2, picking a mode right after another (reader -> mindmap
  -> summary) showed the *previous* mode again, and `?tab=` was rewritten to it. 25 fixture tests
  failed in `chooseMode` (mobile-header x11, workspace-panel-controls x13, font-loading:105).
  Chromium and Firefox passed by timing only.
- **Root cause:** two effects in `MainLayout.jsx` sync the mode and the URL. state->URL calls
  `navigate(..., { replace: true })`; BrowserRouter updates window.history at once but commits the
  location to React inside `startTransition` (react-router 7.7.1 and 7.18.5). URL->state applied
  every new `requestedWorkspaceMode`. When the commit of the earlier write reached it after the
  user's next pick had been queued, it set the older mode, and state->URL then wrote that back.
- **Fix:** state->URL records the history key each of its writes created
  (`window.history.state.key` right after `navigate`, `ownTabWriteKeysRef`). URL->state runs on every
  committed location (`requestedLocationKey` = `location.key`, passed by `Workspace.jsx`): a key we
  wrote is our echo and is dropped once; every other location is a navigation (Command Palette,
  Continue, Back/Forward) and wins, even when its `?tab=` equals a write still in flight. A first
  version matched echoes by tab value; the independent review (Codex, #221) showed it failed for
  out-of-order echoes and for an external navigation to a pending value. Round 3 (Codex): "dropped
  once" was still wrong when a push made an app-written entry a real previous entry before its echo
  committed; Back to it was taken for the echo. A POP (`requestedNavigationType`, from
  `useNavigationType()` in `Workspace.jsx`) now always applies and drops that key; only a REPLACE/PUSH
  with our key is skipped. No timer, no extra history entry.
- **Regression:** `FE/src/components/Layout/MainLayout.modeUrlRace.test.jsx` holds the router
  commit back (mocked navigate writes window.history, the test chooses when React sees each
  location): 2 of 4 red before the fix, 4/4 after; review round 2 added out-of-order echoes and an
  external navigation whose tab equals a pending write (2 red on the value-based version), 7/7;
  round 3 added Back (POP, window.history aligned) to an app-written entry whose echo never
  committed (1 red), 8/8. `FE/e2e-fixture/workspace-mode-race.spec.js`
  (13 tests: rapid switching over all five modes, Chat->Reader->Mindmap->Notes, citation, Back/
  Forward + reload, generation finishing during a switch, resize tabs<->select) on Chromium,
  Firefox and WebKit.
- **Prevention:** when local state is mirrored into the URL and the URL can also drive the state,
  never apply a URL value without knowing whether the app wrote it. Router commits are not
  synchronous with `navigate`.

## A fresh mind map was sometimes treated as a library restore (MM-AUTO-1, fixed 2026-11-29)

- **Symptom:** a mind map that finished while the user was in another mode opened Mind Map in
  WebKit (most runs) but never in Chromium. MainLayout's one-time switch "to a newly populated
  tab" depended on timing. Summaries always switched.
- **Root cause:** `handleMindmapDone` (SidebarRight.jsx) adds the record to `mindMaps` and only
  calls `setShowModalMap(record)` after `await fetchMindMaps()`. The job was already cleared, so
  the "auto-select the most recent map on load" effect ran first and opened the same record
  tagged `__restoredOnLoad`, which MainLayout deliberately does not switch to; by the time the
  real open came, `hadMindmapRef` was already true.
- **Fix:** a fresh (not resumed) completion marks the auto-select as done before it touches the
  list, so only the completion opens the map.
- **Regression:** `workspace-mode-race.spec.js` "a mind map that finishes during a manual switch
  opens once, and the next choice wins": Chromium 6/6 red before (stayed in Chat), 6/6 green after.
- **Prevention:** two effects that open the same thing need one owner per cause (restore vs fresh
  result); an `await` between "data changed" and "open it" lets the other one win.

## A citation click could be lost on hover (CITE-1, open, own Draft PR)

- **Symptom:** clicking a `.cite-chip` sometimes did nothing (about 1 in 20 in Firefox/WebKit).
- **Root cause:** `onMouseEnter` sets `highlight`; `makeMdComponents` is memoised on `highlight`,
  so ReactMarkdown gets a new `a` component and remounts every chip; a click whose mousedown and
  mouseup straddle that commit never fires.
- **Status:** separate Draft PR; `workspace-mode-race.spec.js` opens its citation by keyboard.
  Fixed by #222: see "A citation click could be lost on hover (CITE-1, fixed 2026-11-29)".

## A citation click could be lost on hover (CITE-1, fixed 2026-11-29)

- **Symptom:** clicking a `.cite-chip` in a chat answer sometimes did nothing: no Reader, no
  highlight (about 1 in 20 in Firefox/WebKit E2E, found by workspace-mode-race.spec.js).
- **Root cause:** `onMouseEnter` sets the shared `highlight`; `ChatArea`'s `mdComponents` was
  memoised on `highlight`, so every hover gave ReactMarkdown a new `a` component type and React
  remounted every chip. A click whose mousedown and mouseup straddled that commit hit two different
  elements and never fired.
- **Fix:** `CiteChip` reads `highlight` from `CiteHighlightContext` (provided by `AnswerProse`);
  `makeMdComponents` no longer depends on it, so hover only re-renders the chips in place.
  Review round 2 (Codex): `handleEvidenceOpen` still depended on `messages`, so every new answer
  remounted all chips again; it now calls through a ref (`evidenceOpenRef`) and never changes.
- **Regression:** `ChatArea.citeHover.test.jsx` (harness owns `highlight` like MainLayout): the chip
  node must survive hover (`isConnected`), turn active, and open the Reader once on click. Red
  before (chip replaced), green after; round 2 adds "an older answer's chip survives a new answer" (red
  before the ref, green after).
- **Prevention:** never derive ReactMarkdown `components` (or any component *type*) from fast-changing
  state; pass that state through context or props of a stable component.

## Closing a dialog lost focus in Safari/WebKit (A11Y-5, fixed 2026-11-29)

- **Symptom:** Playwright WebKit failed 17 focus-return tests (`round7-1-qa.spec.js:158`,
  `responsive.spec.js:258` x8, `upload-cta-lifecycle.spec.js:191` x8): after Escape, or after the
  file chooser closed, focus was on `<body>` instead of the control that opened the dialog.
- **Root cause:** `Modal`, `GuidedMindmapDialog` and the upload chooser remembered
  `document.activeElement` at open. In Safari/WebKit a mouse click does not focus a `<button>`
  (and a mousedown on it blurs whatever had focus), so that was `<body>`. Keyboard users were fine.
- **Fix:** `utils/dialogOpener.js` — `captureOpener()` returns the focused element, or else the
  control under the last `pointerdown` (one capture listener); `restoreFocusTo()` focuses it if it
  is still connected. Used by Modal (so Export Studio and DestructiveConfirmDialog too),
  GuidedMindmapDialog and SidebarLeft's file chooser (restores only if focus is on `<body>`).
  Review round 2 (Codex + agy): the rail upload button bypassed `openFileChooser` (now routed
  through it), and the pointer fallback was never cleared, so a later programmatic dialog could
  return focus to an unrelated control. The pointer target is now one-shot and forgotten when the
  click's task ends (and on keydown); `Modal.openerFocus.test.jsx` case 4 was red before.
  Review round 3 (Codex P2): a gesture that never became a click (touch turned into a scroll, or a
  press released outside the control) left the control set indefinitely, because only `click`
  expired it. Now `pointercancel`, and a `pointerup` outside the control, clear it too; cases 5-6
  were red before. Known ceiling: a touch whose click is suppressed after a `pointerup` on the
  control keeps it until the next pointerdown, keydown or dialog.
  Round 4 (the 17 WebKit E2E run): 7 of the 8 `upload-cta-lifecycle.spec.js:191` cases still failed.
  WebKit does not always leave focus on `<body>`: clicking a centre CTA moves it to the nearest
  focusable ancestor, `<main id="main-content" tabIndex={-1}>`. `captureOpener()` returned `<main>`,
  and the chooser restored focus only from `<body>`. Now the pointer control wins whenever the
  focused element contains it, and the chooser also restores when focus sits on an ancestor of its
  opener. Red first: one case each in `Modal.openerFocus.test.jsx` and
  `SidebarLeft.uploadReady.test.jsx`; then WebKit 17/17.
  Round 5 (Codex P2 on round 3): a press on the control that never clicks it, a right-click or a
  pen barrel button (button 2), or a primary press that opens the context menu, still left it as a
  candidate. Only `button === 0` pointerdowns are recorded now, and `contextmenu` clears it; 3 red
  cases first. Not expired at the pointerup's task boundary: a tap's click arrives in a later task
  on iOS Safari and Android, which would lose the opener where the fallback is needed. Known
  ceiling: a primary touch whose click is suppressed after pointerup on the control (the app has
  no touchend handler that does this).
  Round 6 (Codex P3): a second finger also reports `button === 0`; the pointerdown must also be
  `isPrimary`. 1 red case first.
- **Regression:** `components/ui/Modal.openerFocus.test.jsx` (11 cases: WebKit-style pointer
  click with no focus, focus moved to a focusable ancestor, keyboard opening, stale and abandoned
  pointer gestures, secondary buttons, context menu, non-primary touch) and
  `components/Layout/SidebarLeft.uploadReady.test.jsx` (chooser cancel restores focus from
  `<main>`); each round's new cases were red first. WebKit E2E: the 17 focus-return tests
  (`round7-1-qa.spec.js:158`, `responsive.spec.js:258` x8, `upload-cta-lifecycle.spec.js:191` x8)
  pass, 7 of them failed before round 4.
- **Prevention:** never use "the element that had focus" as a dialog's opener without a pointer
  fallback; Safari does not focus buttons on click.

## Hex colours kept the browser's letter case on two save paths (XB-6, fixed 2026-11-29)

- **Symptom:** Playwright WebKit failed `exact-node-export-v3.spec.js:244` and
  `export-root-color-fidelity.spec.js:131`: after `fill("#A1B2C3")` the colour input reads
  `#A1B2C3`, where Chromium/Firefox read `#a1b2c3`.
- **Root cause:** two parts. (1) Engine: WebKit does not lower-case `<input type="color">.value` as
  the HTML value sanitization requires; Chromium and Firefox do. (2) App: only `ColorField`
  canonicalised (upper case). `sanitizeAppearancePayload` stored saved colours in whatever case
  they arrived (localStorage, PATCH body, older records) and the Export Studio custom background
  kept the browser's case, so equivalent colours could be two different stored strings.
- **Fix:** `normalizeHexColor` in `utils/mindMapAppearanceV2.js` (valid `#rrggbb` -> upper case,
  else null) is used by the sanitizer for every colour field, by `ColorField` and by the Export
  Studio custom background.
  Review round 2 (Codex): the authoritative save boundary is the backend sanitizer
  (`BE/services/mindmap/appearance.py`, used by PATCH /mindmaps/<id>/appearance); it copied colours
  verbatim, so a lower-case record sent back unchanged by the editor, or a direct PATCH, stayed
  lower case. It now stores `_hex()` (upper case) too; `BE/tests/test_mindmap_appearance_colour_case.py`
  (sanitizer + PATCH round trip) was red before, green after.
- **Regression:** `utils/mindMapAppearanceV2.colourCase.test.js` (2 of 3 red before: no
  normaliser, lower/upper payloads sanitized differently). The two WebKit E2E assertions read the
  DOM value, which is the engine's serialization. Owner decision (2026-11-30): only those two
  reads (`exact-node-export-v3.spec.js`, `export-root-color-fidelity.spec.js`) compare
  case-insensitively, `toHaveValue(/^#a1b2c3$/i)` (still a full exact match); every stored/API
  colour assertion stays strict upper case and the exported colour checks (`rgb(161, 178, 195)`)
  are unchanged. Both now pass on Chromium, Firefox and WebKit. Real Safari: NOT RUN.
- **Prevention:** normalise a value at the boundary where it is stored or compared, never rely on
  the browser's serialization of a form control.

## Fixture runs rewrote committed docs evidence (TEST-OUT-1, fixed 2026-12-01)

- **Symptom:** a full Firefox/WebKit fixture run on #225's merge left 58 tracked files modified:
  screenshots and metrics JSON in `docs/ui-ux-v4-1/evidence/` and
  `docs/ui-ux-v4-design/round6-qa-evidence/`, `round7-qa-evidence/`, now with other engines'
  pixels. A `git add -A` would have replaced earlier QA rounds' evidence.
- **Root cause:** five fixture specs (`knowledge-map-header`, `quiz-result-next-step`,
  `right-panel-tabs`, `round6-library-action-matrix`, `round7-1-qa`) and `e2e/usage-visual.spec.js`
  wrote straight into `docs/`. Nothing told a run apart from a deliberate evidence refresh, and
  nothing checked that a run leaves the repo unchanged.
- **Fix:** `FE/playwright.output.js`. Every run writes under one output root: `FE/test-results/`,
  or `QA_EVIDENCE_DIR` when set (Playwright empties `test-results/` at the start of every run, so
  point it outside the repo to keep a run's output). `evidenceDir(rel)` gives
  `<root>/docs-evidence/<rel>`, or `docs/<rel>` only with `UPDATE_DOCS_EVIDENCE=1`;
  `artifactDir(rel)` gives `<root>/qa-artifacts/<rel>` and replaces the 27 specs' own
  `FE/qa-artifacts/` paths (ignored by git, but a second unmanaged output location). Both throw
  if `rel` resolves outside their root. Its default export is a
  `globalSetup` in both Playwright configs: it records the mtime of every `git ls-files` path and
  fails the run if any changed (docs/ exempt only under the opt-in).
- **Regression:** red `0aed2b3` (guard only): `quiz-result-next-step.spec.js` passed its 2 tests
  and the run failed, naming the 4 docs PNGs it wrote. Green: the full Chromium fixture suite under
  the guard wrote 0 tracked files and put the same 58 files under `QA_EVIDENCE_DIR`.
  `FE/playwright.output.test.js` (Vitest, 13 tests) covers defaults, override, opt-in and path
  refusal for both helpers.
  `e2e/usage-visual.spec.js` needs the real backend: changed the same way, NOT RUN.
- **Prevention:** a test writes under its output directory, never into the repo; the guard makes
  that a failing run, not a review comment. Lint before committing a mechanical rename: the first
  fix commit left a local `evidenceDir` shadowing the import in round6 (a parse error that stopped
  the whole run), caught by `eslint` only after a wasted suite run.
- **Hardening after agy review of #227 (P2):** (1) the guard watched only tracked files, so a
  spec writing a *new* file into `docs/` or `FE/src/` passed; it now also records untracked files
  git would pick up (`git ls-files --cached --others --exclude-standard`). (2) `QA_EVIDENCE_DIR`
  pointing inside the repo (`.`, `src`, `../docs/tmp`) wrote output into the repo; it is now
  refused unless under `FE/test-results`, and a relative value resolves from `FE/` in both the JS
  helper and the Python verifiers (before, Python resolved it from its own CWD). (3)
  `qa/verify_exact_node_v2_pdf_artifacts.py` still defaulted to `FE/qa-artifacts/exact-node-v2`
  after its spec moved to `artifactDir("exact-node-v2")`, so it ran on a missing directory; it
  now uses the same location. Red: 6 new Vitest cases failed (`task3-p2-red.log`); green 21/21.
  Prevention: when a writer moves, grep the old path for readers (`git grep qa-artifacts`).

## A fixture spec's zoom was overwritten by the initial fit (ZOOM-1, fixed 2026-12-01)

- **Symptom:** `post-pr77-exact-selection.spec.js:58` on WebKit sometimes failed
  `toContainText("69%")`: the toolbar read 100%. Rare on an idle host (about 0.1% of page loads),
  1-3% while other suites and agents loaded the machine. Seen on integration `a835d13` and on
  #225's merge alike, so it held #225 in an A/B study for most of a day.
- **Root cause:** a test race, not a product defect. `MindElixirView.jsx:516` registers the mind
  instance (the fixture harness exposes it as `window.__STUDYMAP_FIXTURE__.mind`) before the
  initial fit poll starts (`:537-553`); the poll's first validated tick calls `mind.scaleFit()` and
  then sets `data-mindmap-render-state="ready"` (`:355-362`). Four call sites in three specs called
  `mind.scale(0.69)` as soon as `mind` existed; when the fit tick landed after that, it reset the
  zoom.
- **Fix:** `FE/e2e-fixture/mindmapZoom.js` `openMindAndZoom(page, value)` waits for
  `data-mindmap-render-state="ready"` (no fit runs after it), then scales and checks `scaleVal`.
  Used by `post-pr77-exact-selection` (2 sites), `exact-branch-artifact-gates`,
  `exact-node-export-v3`. No timeout, sleep or assertion changed.
- **Regression:** `mindmap-zoom-before-fit.spec.js` keeps `.me-container` at 0x0 (no fit can run)
  until the first `mind.scale()` has completed, so an early zoom is followed by the fit; a timer
  releases the hold 800 ms after exposure for the fixed helper, which never scales while held.
  Limit: an old-style zoom arriving more than 800 ms after exposure would escape (Playwright's
  evaluate takes milliseconds; red 3/3 and 9/9). Red
  `ab8afd2` (helper with the old behaviour): 3/3 fail on Chromium (`scaleVal` 1 / 1 / 0.634).
  Green: 15/15 (`--repeat-each=5`) on Chromium and WebKit; the three caller specs 16/16 Chromium,
  15/16 WebKit, where the one failure is `post-pr77:58` timing out at 45 s waiting for a download:
  TIMING-1 (the test does six export loops near the WebKit budget, same on A and B), still open.
- **Product note:** a user zoom in the ~70 ms between mount and the first fit is also overwritten.
  Not reported, not fixed here.
- **Prevention:** a spec that drives the canvas waits for `data-mindmap-render-state="ready"`, not
  for an instance to exist; an exposed handle is not a settled component. Synthetic CPU load
  (12-32 busy threads) and a parallel Chromium suite did NOT reproduce the 1-3% rate: a race whose
  rate depends on host load needs a deterministic hold like the one above, not a load generator.

## Mind-map caret hit area: missing in Chromium/Firefox, over the node in WebKit (NODE-HIT-1, fixed 2026-11-29)

- **Symptom:** WebKit failed `mindmap-depth-presets.spec.js:262/271/392`: a click on node C was
  intercepted by its own collapse caret `me-epd`, so in Safari a click on a short node collapsed
  its branch instead of selecting it. New probe: in Chromium/Firefox a point 5-10px outside the
  18px caret did not hit the caret at all, so the "40x40 hit target" never existed there.
- **Root cause:** the 40px target was a `::before { inset: -11px }` on the masked caret host.
  Chromium and Firefox clip hit-testing to the host's `mask-image`, so the pseudo-element was dead;
  WebKit does not clip, and the symmetric inset reached over the centre of short nodes. z-index
  cannot fix it: mind-elixir's `z-index: 9` makes the caret its own stacking context.
- **Fix:** `mindmap.css`: the host is no longer masked; padding grows it to 40x40 away from its node
  (down/sideways for bottom carets, outward for main-branch side carets), an equal negative margin
  keeps the 18px box where mind-elixir puts it, and the glyph is a masked `::before` in the content
  box. `mindmapImageExport.js` measures a caret's content box for the export frame, so the padding
  never widens exports.
  Review (agy P3): the keyboard focus `outline` on the host now drew around the padded 40px box,
  off-centre (up to 22px past the glyph). The ring is now drawn by `::before` around the visible
  18px glyph: on `:focus-visible` it grows to 28px (2px offset + 3px ring) with a second mask layer
  (a rounded ring) and the `--focus` colour; an outline on `::before` would be clipped by its mask.
  `::before` takes no hits (`pointer-events: none`); `forced-colors` keeps a system outline.
  Review (agy P2 x2): unmasking the host exposed mind-elixir's expanded-state circle
  (`me-epd.minus { background-image: ... !important }`), painted across the whole padded box on
  every expanded caret (hover, selected, touch), not only on focus; it was visible in the first
  screenshots and missed. `.minus` now clears it with `!important`. A `.minus:focus-visible` rule
  also capped focus opacity at .8; focus is now 1 for both states. Codex P2: the selected-node .8
  rule (`me-parent:has(> me-tpc.selected) ...`, specificity 0,4,3 because `:has()` takes its
  argument's) still beat the focus rule; the focus rule now lists that state explicitly. Its test
  uses `focus({ focusVisible: true })`, since Tab moves the mind-map selection.
- **Regression:** `e2e-fixture/mindmap-node-hit-area.spec.js` (node centre hits the node, glyph and
  the area just outside it hit the caret): red on all three engines before (WebKit: centre; Chromium
  and Firefox: outside), green after; depth-presets green on WebKit. Second test: the focus ring is
  28px and centred on the glyph, host outline none (red first: host outline solid, ring 18px).
  Third test: an expanded caret has no background image, and is opaque when focused (red first:
  the library circle). Screenshots: `remediation/xb7-focusring-shots/` (`*-minus-*` after the fix).
- **Prevention:** never build a hit target from a pseudo-element of a masked or clipped element;
  measure hit targets with `elementFromPoint` in every engine. Enlarging a control's box with
  padding also moves its focus outline; check keyboard focus whenever a hit area changes. Removing a
  mask also un-hides every background the library paints with `!important`: check each state.

## Branch markers not re-placed after web fonts in WebKit (XB-7, fixed 2026-11-29)

- **Symptom:** WebKit failed `mindmap-branch-marker.spec.js:83` (right-side markers 6-8px off after
  late fonts).
- **Root cause:** markers were re-placed on `document.fonts` `loadingdone`; Playwright WebKit on
  Windows never fires it (probe: 0 events; Chromium 1, Firefox 2).
- **Fix:** `mindmapBranchSelectionMode.js` also re-scans from a `ResizeObserver` on every topic, the
  direct signal that a font re-flowed it. Review (Codex P3): every scan re-observed every topic and
  never unobserved topics MindElixir replaced. Re-observing a target restarts its observation and
  fires the callback again, which calls scan, so it could re-scan every frame; replaced topics
  piled up until unmount. Each topic is now observed once (a Set), and disconnected ones are
  unobserved. Delta review (Codex P3): pruning ran only while selection mode was active, and
  `isConnected` kept a topic moved to another container. Now deactivation unobserves every topic
  (re-observed on activation) and pruning uses `containerEl.contains(tpc)`.
- **Regression:** the same spec, green on WebKit after; Chromium/Firefox unchanged.
  `mindmapBranchSelectionMode.test.js` "observes each topic once and unobserves topics that were
  replaced" (red first: 3 observe calls for one topic), and "unobserves a topic replaced while the
  mode is inactive / moved out of this container" (2 red first).
- **Timing note:** `marker-click-resolution.spec.js:113` at 1440px takes ~36s of its 45s budget on
  Playwright WebKit (18 pans x 250ms plus 120ms per click); under machine load it times out. Same
  ~36s with the 7695b4a and the current observer code (`remediation/xb7-r4-timing-*.log`).
- **Prevention:** an observer callback that re-runs the code which calls `observe()` must not
  re-observe targets it already watches.

## font-loading.spec.js:65 measured Plex Mono against a font with the same metrics (XB-7, test fixed)

- **Root cause (test):** `rendersWith` compared "Plex, monospace" with "monospace"; WebKit on Windows
  maps `monospace` to Courier New, whose advance equals Plex Mono's (288.05 vs 288.00px), so a loaded
  Plex looked absent. Plex was loaded (`document.fonts.check` true).
- **Fix:** the fallback is `serif` (proportional, different width in all three engines). Same proof,
  no assertion relaxed.

## Export specs measured the app instead of the downloaded artifact (FLAKY-2, fixed 2026-11-30)

- **Symptom:** `export-root-color-fidelity.spec.js:98` failed on Firefox 2 of 19 runs with
  `backgroundColor` "" for the exported parent; the failure snapshot showed the app, not the SVG.
  `exact-node-export-v3.spec.js:290` (the nine-case export loop) failed on Firefox with
  `page.goto: NS_BINDING_ABORTED` and was filed as "timing" (XB-7).
- **Root cause (test harness):** the specs rendered the downloaded artifact with
  `page.setContent()` in the page that still held the app. That replaces the document but keeps
  the window, so the app's scripts and Vite's dev-server client keep running. On Firefox the trace
  shows "[vite] server connection lost. Polling for restart...", then Playwright "navigated to
  .../fixture-harness.html": the client reloaded the app over the artifact, and a measurement taken
  after the reload read the app's node. The loop test also re-opened the app each case while the
  previous case's stale client could reload it.
- **Fix:** `e2e-fixture/renderArtifact.js` navigates to `about:blank` (discarding the old window
  and every script in it) and then sets the artifact. All 9 call sites in 5 specs use it.
- **Regression:** `e2e-fixture/artifact-render-isolation.spec.js`: after rendering an artifact the
  app's global (`window.__STUDYMAP_FIXTURE__`) must be gone. Red on Chromium, Firefox and WebKit
  before (the old window survived), green after. The Firefox loop failure (`NS_BINDING_ABORTED`)
  is gone (3/3). NOT fixed here: on WebKit the same loop still fails about 1 run in 3 with
  `mind.scaleVal` staying 1 after `mind.scale(0.69|0.86)` (also in the baseline audit); a separate
  cause, tracked as ZOOM-1.
- **Prevention:** never `setContent` test artifacts into a page that ran the app; render them in a
  fresh window (`about:blank` first, or a new page).

## jumpTo did nothing for a node inside a collapsed branch (fixed 2026-12-02, V93-F3)

- **Symptom:** the new concept list (and any other `jumpTo` caller: timeline, Chat to map) could
  name a node whose branch is collapsed; selecting it silently did nothing.
- **Root cause:** `useMindMapController.jumpTo` called `mind.findEle(id)`; a node under a collapsed
  ancestor has no element until the branch is opened (`findEle` throws / returns nothing).
- **Fix:** `utils/revealMindNode.js` opens collapsed ancestors top-down with
  `expandNode(el, true)` (mind-elixir's own reveal sequence), then selects and scrolls. Used by the
  app controller and the fixture harness controller (new `jumpTo` there).
- **Second bug found on the way (panel clicks):** the concept panel sits inside `.mm-canvas-wrap`;
  the background-pan `pointerdown` handler called `setPointerCapture(wrap)`, which retargets the
  following `click` to the wrap, so mouse clicks on list rows never ran (keyboard worked). Red was
  the e2e "collapsed branch" test (selected node stayed ""). Fix: `.mm-concept-panel` joins the
  exclusion list next to `.mm-floating-toolbar`/`.mm-legend` (same hazard as `me-export-check`).
- **Regression:** `useMindMapController.selectionLifecycle.test.jsx` "jumpTo into a collapsed
  branch" (real Mind Elixir, red `b4c39f6`); `ConceptList.test.jsx`; `conceptList.test.js`;
  `e2e-fixture/concept-list.spec.js` (Chromium, Firefox, WebKit).
- **Prevention:** any new interactive overlay inside `.mm-canvas-wrap` must be added to the pan
  handler's exclusion list; select map nodes through `revealMindNode`, never `findEle` directly.
- **Review of #231 (agy P2):** "Chỉ chủ đề trung tâm" (root only) hides branches without collapsing
  them, so `revealMindNode` leaves root-only first and fires `expandNode` on the bus so the depth
  preset indicator re-derives. The error overlay covers the toolbar (z 30 over 6), so its card
  offers "Xem danh sách khái niệm" too. Focus enters the list on open and returns to the toggle
  on close (a combined `querySelector("a, b")` returns the first in DOM order: it picked the
  close button, not the active row, until split).
- **Review of #231 (Codex P2/P3):** the list read the saved record, so an unsaved canvas edit (rename,
  new node) was missing from it; it now reads the live tree through `liveRecordForExport` (the
  export's own source) and re-renders on each canvas `operation`. Orphans go under the root as on
  the canvas; `aria-expanded` dropped (no collapse control).

## Appearance settings: theme instances and a motion choice the OS cannot be overridden by (V93-F4, 2026-12-02)

- **Design (P1/P13):** the account page has "Giao diện": light/dark previews (radiogroup,
  `aria-checked` pressed state) and "Chuyển động" (Theo hệ thống / Giảm chuyển động), saved in this
  browser only (`memvid-theme`, `studymap.motion.v1`) and said so on the page. App marks
  `<html data-motion>`; index.css stops animations and transitions under `reduce`. Owner brief F4
  supersedes the V6 "one theme control, in the header" decision (test changed accordingly; the
  no-second-sign-out assertion kept).
- **Hazard 1 (fixed):** each `useTheme()` call had its own state; a change on the account page left
  the header toggle's icon stale. Instances now announce a change (`studymap:theme`) and re-read
  the stored choice. Red: `useTheme.test.jsx` "instances stay in sync".
- **Hazard 2 (avoided):** a "full motion" option that overrides the OS would be a false promise:
  existing CSS honours the OS through `@media (prefers-reduced-motion: reduce)`, which a page
  cannot undo. Only "system" and "reduce" are offered.
- **Regression:** `motionPreference.test.js`, `ProfileSections.test.jsx` Appearance,
  `useTheme.test.jsx`, `e2e-fixture/appearance-settings.spec.js` (Chromium, Firefox, WebKit).
- **Review of #232 (agy P2):** `data-motion` was set only in App's effect, after the first paint;
  `main.jsx` now applies it before `createRoot` (e2e records it at first render: was `null`). A
  choice the browser refused to store was lost to other readers and the OS change listener; it is
  now kept in memory for the page and announced anyway.

## Unknown routes and other users' items: real 404 and a safe no-access state (V93-F5, 2026-12-02)

- **Before:** `*` redirected to `/` (a mistyped or old link dropped the user on the landing page
  with no explanation); a 403/404 for a document, quiz, attempt or review plan showed the generic
  error with "Thử lại", which cannot succeed.
- **Now (P2):** `*` renders `NotFoundPage` (the address shown, "Về trang chủ", "Mở không gian học"
  when signed in). Study pages set `notFound` from `laKhongTimThay(e)` (403 or 404) on their load
  error; `StudyShell` then shows "Không mở được nội dung này" with a way back and no retry. The
  server already isolates users (#209); nothing about the item is shown. `laKhongTimThay` lives in
  `utils/khongTimThay.js`, not `studyApi.js`: page tests mock the whole API module, and a helper
  added there was `undefined` in them (QuizTaking.staleOpen crashed to an empty page).
- **P14:** `StorageNotice` (one per page load, dismissible) says changes only last for this
  session when local storage is blocked. Every app `setItem` was already in `try`; the only
  uncaught "blocked" error seen came from the test's own init-script order.
- **Regression:** `StudyShell.notFound.test.jsx`, `NotFoundPage.test.jsx`, `StorageNotice.test.jsx`,
  `e2e-fixture/error-states.spec.js`. P15 (state matrix audit) moves to F7 ("full state matrix").
- **Review of #233 (agy P1/P2):** the server answers 404 both for a missing/foreign attempt
  ("Attempt not found") and for an owned attempt with no review plan; ReviewGuide treated every 404 as
  "no plan yet" and offered to build one. Now only "Review plan not found" means that. StorageNotice
  used a render-time module flag inside `<Suspense>`: a lazy route suspending the first render left
  the flag set and the notice never showed (login, register); it is mounted once outside Suspense
  with no flag. Pages reset `khongTimThay` at each load and no longer hide the state behind stale data
  from a previous item; QuizSetup (`?document=`) gets the state too.
- **Review of #233 (Codex P2):** on the no-access state StudyShell also drops the previous item's
  title, subtitle, actions and breadcrumb label (they sat outside the card); ReviewGuide treats a 404
  as "no plan yet" only for the exact "Review plan not found" body.
  The breadcrumb is not rendered at all on that state: with no label it fell back to the study
  context's selected document (Codex delta review).

## Summary "Lưu vào ghi chú" could be overwritten by an open Notes pane (V93-F1 design hazard, prevented 2026-12-02)

- **Hazard:** NotesPane keeps the note it shows in memory (`current.text`) and a pending draft
  in `notesPreview`'s module map, and saves that copy 600 ms after each keystroke. A second
  writer in the same tab (Summary's "Lưu vào ghi chú") that only appended to localStorage would
  have been silently overwritten by the pane's next save, or would itself have dropped text the
  user was still typing.
- **Design:** `appendToNote(userId, documentId, block)` builds on the pending draft when there is
  one (else the stored note), refuses past `NOTE_MAX` without writing, writes, clears the draft,
  then dispatches `NOTE_WRITTEN_EVENT`. NotesPane listens and, for its own user and document,
  cancels its save timer and reloads from storage. Target document: `noteCandidates` (summary
  source stems vs the caller's documents); one match saves, several ask the user, none refuses.
  A save that finishes after the account or summary changed is dropped, and the document picker
  is bound to the summary and account it was opened for (#229 review, Codex P2: before that, a
  picker could outlive a summary switch for one commit and append the new summary to a document
  that matched only the old one). A late copy result is not announced for another summary.
- **Regression:** `notesPreview.test.js` (appendToNote x7, noteCandidates),
  `NotesPane.test.jsx` "a note written elsewhere", `SummaryPane.actions.test.jsx` (12),
  `e2e-fixture/summary-actions.spec.js` (Chromium, Firefox, WebKit).
- **Prevention:** any new writer of a note goes through `appendToNote` (or dispatches
  `NOTE_WRITTEN_EVENT`); never `writeNote` a note another component may hold in memory.

## Reader passage to Notes: staged, never saved on arrival (V93-F2 design, 2026-12-02)

- **Contract (N7):** "Ghi chú đoạn này" in the Reader toolbar sends the selected text (or, with no
  selection, the cited paragraph) with its real source: document label, `Mục <order+1>: <section>`,
  `đoạn <chunk_index+1>` or a range. MainLayout stores it as `noteHandoff` for the signed-in user
  and switches to Notes with `setWorkspaceMode("notes")` (the same path as a Reader citation, so
  the XB-5 `?tab=` echo rules apply). NotesPane picks the passage's own document and shows the
  passage in a staged region; the note is untouched until "Thêm vào ghi chú", which appends the
  quote and source and saves once. "Bỏ đoạn trích" discards. Refused past `NOTE_MAX`; another
  account's hand-off is ignored and cleared on account change; a missing document is reported.
- **Hazards avoided:** the button's `mousedown` is prevented, otherwise some browsers collapse the
  selection before `click` and the hand-off reads nothing. The quote is built from the loaded
  chunk metadata, never from free text, so the source cannot point at another document.
- **Regression:** `readerNote.test.js` (5), `ReaderPane.test.jsx` "note hand-off" (4),
  `NotesPane.test.jsx` "passage from the Reader" (6), `e2e-fixture/reader-to-notes.spec.js`
  (Chromium, Firefox, WebKit).
- **Review of #230 (Codex P2/P3):** a selection from one section into the next was cited with the
  first section only; the source now names both (`Mục 1: A – Mục 2: B`). Both ends of a selection
  must be inside paragraphs: text from a heading or the file notice is refused (hint shown), never
  cited as a paragraph. #229 and #230 both edit NotesPane: when both are integrated, keep the
  `NOTE_WRITTEN_EVENT` listener and the staged region, and test an append while a passage is staged.

## Notes: a second tab could silently overwrite the first (P9, fixed 2026-12-02, V93-F6)

- **Symptom (design gap, scope P9):** two tabs on the same note; each saved its own copy 600 ms
  after typing, so the later save replaced the other tab's text with no notice.
- **Fix:** `writeNoteIfUnchanged(user, doc, text, base)` writes only over the version this tab last
  loaded or saved (`savedAt`); otherwise it returns `conflict` and writes nothing. NotesPane keeps
  `base`, listens to `storage` for its own key only (other accounts and documents ignored): with
  nothing unsaved it shows the other text; with unsaved typing it opens a conflict region showing
  the other tab's text, pauses autosave, and the user picks "Giữ bản của tab này", "Dùng bản của
  tab khác" or "Giữ cả hai" (refused past the note limit). A save that finds a newer version with
  no event seen also becomes a conflict.
- **Review of #234 (agy P1/P2):** `savedAt` (ms) was the version: two saves in the same millisecond
  shared it and a stale tab could overwrite. Each save now stores a unique `rev` (older notes fall
  back to `savedAt`). A pending draft carries the version it was typed over, and the session-end
  flush writes it only over that version; a newer version from another tab is kept and the draft
  counts as not saved (the existing loss notice). Delete is disabled while a conflict is open;
  choosing the other tab's text reports it as saved.
- **Review of #234 (Codex P1/P2):** a conflict arriving while the delete confirmation was open left
  "Xoá" active (it deleted the other tab's version): the confirmation now closes and `remove()` refuses
  during a conflict. "Giữ bản của tab này"/"Giữ cả hai" wrote unconditionally over a third tab's
  newer save; they now write only over the version shown and refresh the conflict otherwise. A draft
  the session-end flush refuses is kept under `studymap.notes.v1.recovered:<user>:<doc>` and offered
  on the next visit ("Thêm bản nháp vào ghi chú" / "Bỏ bản nháp").
- **Delta review of #234 (Codex P1/P2/P3):** a second refused session draft replaced the first
  recovered one; it is now added after it. A refused draft that was kept for recovery is no longer
  reported as lost on the login screen (`flushPendingNotes` returns `recovered`). Returning to a
  document brings its still-pending draft back to the editor with the version it was typed over;
  the next save re-checks it (conflict again if the other tab's version is newer).
- **Integration review (Codex P2, after #229/#230/#234 were merged):** "Dùng bản của tab khác"
  copied the version shown in the conflict without re-reading storage, so a third tab's newer save
  (event not yet delivered) was hidden and the stale text reported as saved. It now re-reads and,
  if the version changed, shows the newer one as the conflict. Merge notes: F1's append listener
  records the new version; F2's staged add keeps the version; `appendToNote` writes a pending draft
  only over its version.
- **Regression:** `notesPreview.test.js` writeNoteIfUnchanged (3), `NotesPane.test.jsx` "another
  tab" (7), `e2e-fixture/notes-conflict.spec.js` (two real pages; Chromium, Firefox, WebKit).

## Quiz focus and touch targets (V93-F7 P11/P3, fixed 2026-12-02)

- **P11 symptom:** moving to another question in QuizTaking left focus on the "Câu sau" button, so a
  screen reader never announced the new question; the result page put focus nowhere.
- **Fix:** the question heading (`tabIndex -1`) takes focus on every question change (not on the
  first open); `StudyShell focusTitle` focuses the page title once content is in (QuizResult).
  Red `be4a1ea` (4/4), `e2e-fixture/quiz-focus.spec.js` at 390 and 1440 px.
- **P3:** at <=1024 px the global-header controls were 40x40 (Tailwind `w-10 h-10`); scope P3 asks
  44x44 on touch widths (desktop 40 px accepted by the owner). One rule in index.css lifts them
  with `min-width/min-height: 44px`. The extra 4 px per control overflowed the header at 360-375 px
  (382 > 375). A first fix (gap 0 and padding 0 at 341-400 px) passed every size/overflow test but
  put the controls against the screen edges and each other (screenshots; flagged by a side-agent
  review, Firefox still overflowed 4 px at 360). Second fix hid the Library link at <=400 px; it
  broke the critical-flow contract `e2e/study-library-navigation.spec.js` (390 px keeps a separate,
  hit-testable Library link in the header), found only by PR CI. Final: at <=389 px (360/375/384
  phones) the Library link moves into the tools menu (was <=340 px); from 390 px it stays (380 px
  overflowed by 2 px). Spacing stays as before (8 px edges). `header-touch-targets.spec.js` measures
  controls at 320-1440 px incl. 389/390/400, overflow, edge/gap spacing (>=4 px above 340 px), the
  menu entry at 360/375/389 and the header link at 390/412.
- **481-559 px overflow (agy P2 on #237):** above 480 px the header also showed Nguồn, Dẫn chứng
  and Tập trung; with 40 px controls the row already overflowed at 481-511 px (pre-existing), with
  44 px it needed ~532 px (481 px overflowed by 51). Those three now hide up to 559 px (was 480);
  the tools menu always offers all three. Spec covers 481/500/536/560/600/640 px.
- **Per-item title focus (Codex P3 on #237):** `StudyShell focusTitle` took a boolean and a
  once-per-mount guard; the router reuses `/app/study/result/:attemptId` when only the id changes,
  so a second result got no focus. It now takes the item id (`QuizResult` passes `attemptId`) and
  focuses once per id; a quiet reload of the same id does not take focus back
  (`StudyShell.focusTitle.test.jsx`, red 1/4 before the fix).
  Codex delta P2: on an A -> B route change the first render still shows A with loading false,
  so the per-id guard focused A's title and recorded B. `QuizResult` now passes `focusTitle`
  only when `result.attempt_id` equals the route's `attemptId` (`QuizResult.titleFocus.test.jsx`,
  real StudyShell, B held then released; red before the fix).
- **Prevention:** a width change to a header control must run the laptop/mobile header specs at
  320, 360, 375 and 390 px on all three engines, and someone must look at a screenshot: a
  size/overflow test passes a layout that only fits by removing all spacing.
  Hiding or moving a header control must also run `e2e/` critical flows (or grep `e2e/` for the
  control's name): the fixture specs do not hold every product contract.
- **Harness note:** two Playwright runs on the same port share one Vite server
  (`reuseExistingServer`); when the first ends, the second gets ERR_CONNECTION_REFUSED. Give
  concurrent runs different `E2E_FIXTURE_PORT`s.

## Failed upload could leave an untracked private storage object (V93-SEC-4, fixed 2026-12-02)

- **Symptom (review of #209, indep-209-r2.md P3):** a private object in the bucket that no
  `documents` row points to, so normal document clean-up never finds it.
- **Root cause:** (1) when the store committed the upload but the client got an error or a timeout,
  `_ingest_uploaded_file_reserved` removed only the local temp file and never deleted the attempted
  key; (2) after a naming/row failure the clean-up called `storage.delete()` and ignored its
  result, but `delete()` never raises and returns False on failure.
- **Fix:** the attempted key is deleted on every upload exception (production 503 and the dev
  fallback); `_xoa_object_upload_hong` reads the delete result and logs
  `STORAGE_ORPHAN document_id=<id>` when it fails (document id only: the key also holds the user
  id and the file name, which can be personal; Codex P2 on #239). The script prints document ids
  only; a key not shaped `{user}/{uuid}/{file}` prints as `sha256:<12 hex>`, never a path
  segment (Codex P2 on the #239 delta: a legacy key's middle segment can be a person's name). `storage.list_keys()` + `storage.orphan_keys()` and the
  read-only `scripts/doi_soat_object_storage.py` list objects that no row (soft-deleted included)
  points to, skipping `index/` and `_index_persistence_probe/`. Nothing is deleted automatically.
  Residual race (accepted): a slow upload can commit after the clean-up delete already saw 404;
  the reconciliation script lists what is really in the bucket and still finds it.
- **Regression:** `BE/tests/test_storage_orphans.py` (in-memory store; 4 handler tests red on the
  old main.py). Needs `TEST_DATABASE_URL` (the upload reserves usage first).
- **Prevention:** any call to a best-effort helper that returns a status (`delete() -> bool`)
  must read it; a compensating action after a remote write must assume the write may have
  succeeded even when the call raised; never log a storage key, which embeds user id and
  file name.

## notes-conflict e2e depended on the browser being faster than the autosave (V93-NOTES-TIMING, fixed 2026-12-03)

- **Symptom (Phase 6 full WebKit run on integ 130c5f7):** `notes-conflict.spec.js:44` failed 3/3 on
  WebKit, also on the F6 PR head that had passed four times: no `[data-notes-conflict]` in tab B.
- **Root cause, test timing (not a product bug):** the test needs B's typing to be unsaved when A
  saves, but B's autosave fires 600 ms after typing. The trace showed 790 ms from B's fill to A's
  blur (WebKit with other load on the machine), so B saved first and the conflict correctly opened in
  tab A (screenshot: "Bản đã lưu ở tab khác: bản của tab B" in A). Deterministic repro: a probe with
  700 ms between B's fill and A's fill fails the old test on Chromium too.
- **Fix (test only):** the test installs the context clock and pauses it for the B-types / A-saves
  window, so no timer in either tab fires until it resumes. No sleep added, no assertion changed.
  The same 700 ms probe passes on Chromium, Firefox and WebKit (probe kept as evidence in
  `remediation/phase6/probe-notes-slow.spec.js`).
- **Prevention:** a test whose scenario depends on a timer NOT having fired yet must control that
  timer (Playwright `clock`), never rely on the browser finishing several actions inside its delay.

## V93-SEC-3: checkpoint load could call any Python callable (CVE-2025-64439 class), fixed by serde hardening (2026-12-03)

- **Symptom (local probe, benign payload):** a checkpoint written in langgraph-checkpoint 2.0.21's
  "json" mode is revived on load by importing and CALLING whatever a constructor-shaped dict names,
  with no allowlist; a benign probe callable was executed through `graph.get_state()`. The
  app-side trigger and route are kept in the private QA record (public repository).
- **Root cause:** GHSA-wwqv-p2pp-99h5 / CVE-2025-64439 in langgraph-checkpoint < 3; the fix
  upstream is a major upgrade (blocked on this dev machine: langgraph 1.x pulls ormsgpack, see the
  ormsgpack entry). Reaching RCE also needs an attacker-shaped dict inside graph state; no such
  path was demonstrated, but it was not ruled out either, so it is treated as reachable.
- **Fix:** `app/graphs/sqlite_checkpointer.py` builds every SqliteSaver with
  `HardenedJsonPlusSerializer`: json-mode constructors are revived only for the stdlib/langgraph
  types the encoder itself writes (datetime family, ZoneInfo, UUID, Decimal, set/frozenset/deque,
  Send) and only with the method it writes; anything else stays a plain dict. msgpack mode is
  unchanged.
- **Regression:** `tests/test_checkpoint_serde_hardening.py` (4 fail on the old saver, 8 pass):
  json-mode precondition, crafted constructor not called, other callables/methods refused, encoder
  types still round-trip, msgpack unchanged, `graph.get_state()` does not revive.
- **Prevention:** never deserialize stored state with a reviver that imports by name; when the
  langgraph major upgrade lands (SEC-3 experimental branch), drop the subclass only after the
  same tests pass against the new serializer.

V93-SEC-3 review follow-up (2026-12-03, agy #243): `lc: 1` dicts bypassed the constructor allowlist
and reached langchain_core's Reviver, which resolves `{"type": "secret"}` ids from `os.environ`
and raises on `not_implemented`. Both now stay plain data. `langgraph.types.Interrupt` was missing
from the allowlist, so a json-mode checkpoint dropped a paused query's review payload; added.
Regression: `tests/test_checkpoint_serde_hardening.py` (4 new cases red on bea01a7).
Codex #243 P2 (same day): msgpack-mode checkpoints bypassed the json allowlist; the stock
`_msgpack_ext_hook` imports and calls any module/name an extension payload names. Only a raw
checkpoint write can plant one (post-compromise), but `HardenedJsonPlusSerializer.loads_typed`
now decodes msgpack with a guarded hook and an EXACT allowlist (stdlib value types the encoder
writes, langgraph Send/Interrupt, langchain_core Document; a module-prefix rule still let any app
class be constructed, Codex re-review); the only method is datetime `fromisoformat`; refused
payloads load as None. 15,250 local checkpoint rows decode identically with the stock and the
guarded hook (only Document and Interrupt occur). Regression: msgpack cases in
`tests/test_checkpoint_serde_hardening.py` (7 red before), plus a msgpack round trip of every
type the app's graph state uses. Prevention: when hardening a deserializer, enumerate every
decode path (json object hook AND msgpack ext hook), not only the one the advisory names.

## A11Y-3 Firefox: extra first Tab stop on the landing page (FIXED V9.4, 2026-12-03)

- **Symptom:** on Firefox the first Tab on `/` focused the page wrapper itself (activeElement text =
  the whole page), not the "StudyMap" brand link; `landing-v6.spec.js:159` failed only on Firefox.
- **Root cause:** `Landing.jsx` is its own scroll container (`h-screen overflow-y-auto`, because
  `body { overflow: hidden }`). Firefox puts every scroll container in the sequential Tab order.
- **Fix:** `tabIndex={-1}` on that wrapper: out of the Tab order, still scrollable through its links.
  Removed the A11Y-3 entry from `FE/e2e-fixture/xb-known-failures.json`.
- **Regression:** `landing-v6.spec.js:159` passes on Firefox (19/19 before: 18/19); the CI Firefox
  smoke no longer excuses it (`xb-smoke-verdict.test.js` "A11Y-3 is fixed" case).
- **Prevention:** any new full-page scroll wrapper gets `tabIndex={-1}`; run the landing keyboard-order
  spec on Firefox when changing page wrappers.

## V94-BACKUP-1: `restore.sh` stopped the stack before validating the archive; `backup.sh` tarred live SQLite (2026-12-03)

- **Symptom:** `scripts/restore.sh <archive> --yes` with a truncated or wrong archive ran
  `compose stop`, moved `data/` aside and then failed in `tar -xzf`: the backend stayed down with a
  partial `data/` until someone restored by hand. `backup.sh` tarred `*.sqlite` files of a running
  stack; WAL-mode files (`logs.sqlite`, and any writer) can be captured mid-write, and no checksum
  was written, so a corrupt archive was only found at restore time.
- **Root cause:** restore did its destructive steps first and its only validation (`tar -x`) last;
  backup treated SQLite as plain files.
- **Fix (`fix/v94-ec2-backup-restore`):** backup snapshots every `*.sqlite` with the SQLite online
  backup API (+ `integrity_check`), appends the snapshots to the tar, verifies the archive and writes
  `.sha256`. Restore checks checksum (when present), tar readability, members only under `data/`,
  no `..`, required `memory/checkpoints.sqlite`, extracts into a staging dir and runs
  `integrity_check` on every SQLite file — all before `compose stop`; then swaps the staged dir in.
- **Regression:** `scripts/tests/test_backup_restore.sh` (CI job "Deploy script tests"): live WAL
  rows survive a backup/restore; truncated archive, checksum mismatch, member outside `data/`,
  missing checkpoints file and corrupt SQLite are refused with no docker call and an unchanged data
  dir. The old `restore.sh` fails it ("stack touched before the archive was validated").
- **Not covered:** Postgres and Supabase Storage. Production is on the Supabase Free plan (owner,
  2026-12-03): no managed backup, no PITR. A logical `pg_dump` + Storage export is a manual owner
  step before a migrating release.
- **Codex #249 follow-up (same day):** symlink/hard-link members are refused (a link could point
  `data/memory/checkpoints.sqlite` outside `data/` and pass the integrity check); any failure after
  `compose stop` moves the new data to `data.failed-restore-<stamp>`, puts the previous data back
  and restarts; backup and restore take the deploy lock, so neither runs during a deploy, rollback
  or the other. Regression: scenarios 7–9 of `scripts/tests/test_backup_restore.sh`.
- **Codex V9.5 phase A (2026-12-05), name collisions:** archive names had one-second
  resolution and `mv` replaced an earlier archive and its `.sha256`; a failed `sha256sum` after the
  `mv` left a final-name archive without a sidecar, which restore accepted. `restore.sh` moved
  `data/` into `data.pre-restore-<stamp>` with plain `mv`, which NESTS into an existing directory
  instead of failing, then reported success. Root cause: names assumed uniqueness from the clock,
  and `mv src existing-dir` does not fail. Fix: the archive name is reserved by `mktemp --suffix`
  (random part); the checksum is computed on the partial and published before the archive; a
  new-format name without a sidecar is refused as an unfinished backup; the aside/failed
  destinations are checked absent before `compose stop`, and every directory move uses `mv -T`.
  Regression: scenarios 10–13 of `scripts/tests/test_backup_restore.sh` (fixed `date` shim); the
  old scripts fail scenario 10.

## test_mindmap_enrich: order-dependent title lookups (FIXED V9.4, 2026-12-03)

- **Symptom:** `test_enrich_nested_children_become_detail_nodes` failed once in CI
  (`assert [] == ['0']`, run 47084631631 on #250 at 9a52655), green on the next runs.
- **Root cause:** `enrich_branches` runs branches in a thread pool and merges them with
  `as_completed`. The fakes gave BOTH skeleton branches the same children, so two nodes shared each
  title; the second branch filters key "0" out (not its key). `next(n for n in nodes if title == ...)`
  picked whichever branch finished first. Same pattern in the "merges" and "numeric keys" tests.
- **Fix:** the fakes answer children only for branch "1. Khái niệm"; a guard test asserts exactly
  one such node exists. Test-only; the product filter was right all along.
- **Regression:** 10 consecutive local runs of the file, all green.
- **Prevention:** a fake for parallel work must give each worker a distinguishable answer, or the
  assertion must not depend on merge order. Note for product: node ids in an enriched map still
  follow completion order (not deterministic across runs).

## Backup gate trusted manifests any host root could write (D16, signed V9.6)

**Symptom (owner decision D16):** the pre-migration gate read a manifest and reports written on
the EC2 host. Root on the host could fabricate a fresh, self-consistent set, and the gate passed
it.

**Fix:** manifest version 2 binds the Storage `manifest.jsonl` and `summary.json` sha256 and the
EC2 archive sha256, next to the dump sha256. `check` verifies `<manifest>.sig` with
`ssh-keygen -Y verify` (principal `studymap-backup`, namespace `studymap-backup-manifest`)
against the committed `scripts/backup_signers`. The file ships with no key, so every deploy is
refused until the owner adds a public key through a reviewed PR. The bytes verified are the bytes
parsed.

**Regression tests (`test_backup_gate.py`, CI only: ssh-keygen is not allowed on the dev
machine):** unsigned, changed after signing, unlisted key, wrong namespace, wrong principal, no
signer configured, signers file missing, ssh-keygen unavailable, a self-consistent replacement
Storage run, a replacement archive with its own sidecar, and a version 1 manifest. Content-tamper
tests re-sign after editing, so they fail on content, not on the signature.

**Prevention:** a gate's trust anchor must be something the party it guards against cannot
write.

## Storage backup: cleartext key, world-readable objects, loose resume (fixed V9.6, Codex #254)

**Symptom (review, not production):** `storage_backup.project` checked only the host and ref, so
`SUPABASE_URL=http://<ref>.supabase.co` sent the service key in cleartext. Run directories and
`objects/<sha256>` files took the default umask (0755/0644 with umask 022): users' documents were
readable by every local account. `--resume` accepted any `.partial` path and skipped any object
whose size matched, even if it had been rewritten or belonged to another project or bucket.

**Root cause:** the trust checks covered the project identity but not the transport, the
on-disk permissions or the resume source.

**Fix:**
- Only the plain `https://<ref>.supabase.co` origin is accepted: no other scheme, port, userinfo,
  path or query.
- Directories are created 0700 and object files 0600. An existing `--out` (or resumed run) with
  group/other bits is refused.
- A resumed run must carry this ref in its name and, if it has a summary, the same ref and bucket.
  An object is skipped only when the listing's `updated_at` and size both match the earlier row.

**Regression tests (`test_storage_backup.py`):** http, other port, path, userinfo; modes under
umask 022 and a 0755 `--out` (POSIX only, so CI Linux); resume of another project, another bucket,
and an object rewritten at the same size. Mutations removing the https, resume-project and
resume-updated checks are killed locally; the private-dir mutation needs the POSIX tests (CI).

**Prevention:** a tool that holds a secret validates the full URL, not just the host. A tool that
writes personal data sets its own modes instead of relying on the umask.

## Backup gate accepted an archive the restore tool refuses (fixed V9.6, Codex #255 P2)

**Symptom (review):** `backup_gate._tar_ok` checked member names only. A fresh, checksummed
tar.gz with a symlink, hard link or FIFO member under a safe name passed the gate, but
`scripts/restore.sh` refuses link and special members, so the backup the deploy relied on could
not be restored.

**Root cause:** two tools read the same archive format with different rules.

**Fix:** the gate accepts plain files and directories only, the same contract as `restore.sh`.
**Regression:** `test_archive_with_a_member_restore_would_refuse_is_refused` (symlink, hard link,
FIFO). **Prevention:** when one tool accepts what another must later consume, the accepting check
is at least as strict as the consumer.

**V9.6 round 2 (Codex #254 P2):** the resume identity check read `summary.json`, which is written
only after the download loop. A run interrupted mid-loop had rows but no summary, and was
accepted for another bucket on its name alone. Each run now writes `run.json` (ref, bucket, 0600)
before the first object. `--resume` refuses a run without it or with a different ref or bucket.
Regression: `test_resume_of_an_interrupted_run_refuses_another_bucket`,
`test_resume_without_run_identity_is_refused`, `test_resume_of_an_interrupted_run_finishes_it`.
Mutations removing either check are killed.

**V9.6 round 2 (Codex #264 P3):** `check` no longer accepts `--signers` or `--signature`. The
committed `scripts/backup_signers` and the adjacent `.sig` are the only trust anchor, so no
invocation can point the gate at another key list. Tests patch `backup_gate.SIGNERS`.
Regression: `test_the_cli_offers_no_signer_or_signature_override`.

## WebKit flake: click right after an Export Studio rail jump can miss (V9.5)

**Symptom:** integ CI 47537529103 (10666f6, after #253 which touched no FE code), WebKit,
`exact-node-export-v3.spec.js:202` timed out waiting for `me-export-check[data-node-id="B"]`;
passed on retry. The fixture gate fails on any new flaky test, so CI / required went red.

**Root cause (from the trace, not reproduced locally: 20/20 pass before and after on Windows
WebKit):** the rail button calls `scrollIntoView({behavior: "smooth"})` on `.export-settings`
(`scroll-behavior: smooth`). The click on `.export-inline-action` logged "element is not stable"
twice, then clicked; afterwards the export dialog was still open, so `onRequestBranchSelection`
never ran. WebKit can hold a frame mid-scroll; the actionability check sees a still box and the
click lands beside the button when the scroll resumes.

**Fix:** the spec waits until `.export-settings` scrollTop is unchanged for 10 animation frames
before clicking. No assertion changed or relaxed.

**Prevention:** after any rail jump (or other smooth scroll) in a spec, wait for the scroller to
settle before clicking inside it. Watch the WebKit fixture job for this test; if it flakes
again, the mechanism above is wrong and must be re-investigated.
