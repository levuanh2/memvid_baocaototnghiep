# Lessons Learned

## Nested keyboard widgets must contain parent-owned key events (2026-11-04)

- ARIA roles alone do not make a popup keyboard-operable: opening must move focus
  into it, arrow keys must move between items, and Escape must restore the trigger.
- When a popup sits inside a parent with its own keyboard contract, contain its key
  events at the popup/trigger boundary so one key cannot perform both actions.
- Protect both layers with a focused unit test and a real-browser keyboard fixture.

## Programmatic focus needs a visible style independent of input modality (2026-10-28)

`:focus-visible` is ideal for ordinary keyboard navigation, but a menu that
calls `.focus()` on open cannot assume the browser will classify that focus as
keyboard-originated. Assert computed focus styling in a real browser and give
programmatically focused menu items an explicit `:focus` treatment; otherwise a
correct focus handoff can remain visually invisible.

## A focus trap does not make the background inert (2026-10-28)

Portal placement, a scrim, `aria-modal`, and cycling Tab focus each cover a
different part of modal behavior. None prevents background scripts, assistive
technology, or scrolling from reaching the application tree. A bottom-sheet
adapter must explicitly isolate the app root and restore its prior state when
the sheet closes, including Escape and unmount paths.

## Touch-target audits must include inherited modal chrome (2026-10-28)

Measuring only a feature's own action list can miss the shared close button,
back button, or other frame control that remains part of the same mobile task.
For portalled sheets, measure every interactive descendant of the dialog at the
smallest supported viewport, including controls owned by the shared shell.

## Restored navigation state is a consumable event, not a standing effect input (2026-10-28)

A persisted scroll offset describes one return-navigation handoff. If an effect
keeps treating that value as live configuration, unrelated projection changes
can replay the restoration and move the user after they have resumed working.
Guard the handoff with mount-scoped consumption state, and regress both halves:
the first eligible render restores once, while subsequent search/filter/task
changes do not restore again.

## A "compact at narrow width" rule for one toolbar must enumerate every interactive control it hides, not just the ones the current fix cares about (2026-10-25)

`:not(.a):not(.b):not(.c) { display: none }` silently hides everything else in
that row, including controls the original fix's own test suite never exercised
(here, the map-selector/library button). A new CSS rule that hides elements by
exclusion-list needs its exclusion list audited against *every* interactive
descendant of the row, not just the ones the PR's own new test asserts on — a
pre-existing, unrelated test elsewhere in the suite (`critical-flows.spec.js`,
not this round's own spec) was what actually caught it, 45 seconds into a CI
run, as a hang rather than a clear assertion failure. When adding a responsive
list-of-exemptions pattern, grep the row's JSX for every `<button>`/interactive
child first and decide each one's fate explicitly.

Also: a toolbar test's own `VIEWPORTS` list should include whatever viewport
the rest of the suite actually runs at by default (Playwright's
`devices["Desktop Chrome"]` default is 1280x720), not just the breakpoints the
feature's own spec cares about — a bug that only reproduces at the *default*
viewport will ship clean if every one of a new spec's explicit viewports
happens to avoid it.

Correction to an earlier version of this note: an apparent "measurement
feedback loop" was initially blamed for an intermittent pass/fail on this same
fix. It wasn't one — `.artifact-toolbar`'s width is `width: 100%` of its flex
parent, not intrinsic/content-driven, so toggling a child's `display` cannot
change the container query's own measured size. The real cause, found by
reading the spec's own `after-element-from-point.json` hit-test dump instead
of re-guessing from screenshots: a genuine space-budget shortfall. When a
fixed-width overlay (the Inspector, 340px) and a row of compacted fixed-width
targets both have to fit in what's left after a narrow rail eats part of the
viewport, add up the real numbers (target width × count + gap × (count-1) vs.
container width − reserved overlay footprint) before trying another CSS
tweak — a few more failed attempts at resizing/hiding individual targets will
not fix a hard arithmetic shortfall, only freeing room elsewhere will. The
`qa-artifacts/*/after-element-from-point.json` a spec writes on every run
(rect + hit + `interceptedByInspector`/`ownsCenter` per control, every
viewport) is more diagnostic than its screenshots or error message alone —
read it first on a layout-looking failure, and reproduce the suspect state
directly in a browser (register + seed via `fetch()` against the real test
backend, then read `getBoundingClientRect()`/computed styles live) rather than
only round-tripping through the full ~20s build+E2E cycle per hypothesis.

Also: a failure that looks identical 2–4 times in a row but names a
*different* sibling element each time (here: Appearance, then Export, then
Overflow) is a signal the elements themselves aren't colliding with each
other — something else is intercepting all of them, and the "random" one that
fails is just whichever one the layout happens to push furthest into it.
Don't chase the varying element; chase what's actually catching the hit
(`interceptedByInspector` in this case, visible in the same JSON dump).

## Floating contextual panels must participate in adjacent chrome geometry (2026-10-25)

A fixed overlay can leave controls visually present while making them physically
unusable. Visibility assertions and screenshots alone do not prove clickability:
probe each action's centre with `document.elementFromPoint()` and require the hit
to be the control or its descendant. When an overlay intentionally begins on the
same horizontal band as persistent chrome, reserve the overlay's complete
anchored footprint in that chrome while it is open. Match the responsive model:
desktop/tablet side overlays need horizontal reservation, while mobile bottom
sheets do not. However, a mobile sheet's separate full-screen backdrop is also
a hit-test layer: model it in fixtures and either make persistent chrome
intentionally modal or place the non-overlapping controls above that backdrop.
Responsive tests must assert the presentation class on each side of the exact
breakpoint; waiting only for a desktop class after resizing can misdiagnose a
correct overlay-to-sheet transition as an unmount or timing race.
Viewport width is not the same as workspace width: at a breakpoint where side
rails remain docked, reserve-space math must include those rails. If persistent
actions are the priority, compact ancillary toolbar content using a container
query on the toolbar's actual inline size; another viewport breakpoint will
miss resizable-rail cases.

## A CSS opacity rule can silently undo a correctly-set custom color (2026-10-24)

- Setting `stroke: <color> !important` on an element does not guarantee that color is what gets rendered — a separate `opacity` rule on the same element (or an ancestor) still alpha-composites that exact color against whatever is behind it, producing a different final pixel. "The attribute is correct" and "the rendered pixel is correct" are not the same claim; verify both with real pixel sampling, not just a DOM/CSSOM read of the stroke value.
- A depth-signaling or decorative opacity rule written for the *default* palette can quietly break contrast guarantees once a user sets an explicit custom color — audit every unconditional `opacity`/`filter` rule near a user-configurable color path and gate it behind the same "has the user overridden this?" condition the color logic already uses.
- When a verifier flags "composite color detected" as a failure signal, also check the *exact-color* hit count on that same element before trusting it: normal anti-aliased edge pixels can coincidentally fall within tolerance of an old/wrong composite color even when the underlying bug is fixed, producing a false positive distinguishable from a real regression by the exact-hit count alone (near-zero for a real bug, in the thousands once fixed).

## SVG embedded webfonts in Chromium require cache warmup before first raster draw (2026-10-24)

- Chromium's HTMLImageElement SVG renderer decodes embedded base64 `@font-face` definitions asynchronously. When drawing an SVG with embedded webfonts to a Canvas via `ctx.drawImage(img, 0, 0)`, the first draw on a cold cache can execute before the SVG font cache finishes decoding, causing text to render in fallback system fonts (e.g. Georgia instead of Spectral) which changes line wrap points.
- SnapDOM's internal warmup (`safariWarmupAttempts`) was mistakenly guarded to only run on WebKit/Safari (`H()`), leaving Chromium vulnerable to cold-first font decode lag.
- Always prime the font cache using `document.fonts.load(..., sampleText)` and a single warm-up raster pass before cold capture, and ensure layout measures against settled fonts.

## Export SVG/raster captures must embed fonts and wait for font resources before layout (2026-10-23)

- Web browsers restrict SVG images inside `<img>` (used for rasterization onto Canvas) from loading external stylesheets or network fonts. If font embedding is not enabled (`embedFonts: true`), raster output falls back to system fonts, which have different character widths and cause unexpected text wrapping and clipping inside fixed-size boxes.
- Always await `document.fonts.ready` BEFORE initializing Mind-Elixir or triggering layout, otherwise the first export pass computes topic positions and content bounds against fallback font metrics before the webfont settles.
- Mind-Elixir's `layout()` clears and regenerates inner DOM topics; any custom DOM attributes stamped onto nodes (like `data-export-source-role`) must be applied after `layout()`, not before.

## Author stylesheet specificity and inline priority must align between canvas and export (2026-10-23)

- An !important rule on .me-container me-root me-tpc will silently prevent applyLiveCanvasAppearance from applying custom presets to the canvas root if inline styles lack !important.
- If an offscreen export container lacks the same container classes (.me-container) as the live canvas, stylesheet rules will apply to the canvas but not to the export container, causing visual divergence in font-size, weight, padding, and color.
- Always scope structural root overrides with :not([data-export-source-role="branch"]):not([data-export-source-role="leaf"]) when nodes can be promoted to root during partial/branch exports.

## Artifact gates must drive the engine state and carry the same captured bytes across boundaries

A rounded zoom label or a CSS transform is not proof of Mind Elixir's actual
zoom. A browser regression for marker hit-testing should call the real
`mind.scale()` API and assert `scaleVal`, then use real pointer hit-testing at
the marker edge while another host overlaps it. Likewise, PDF validation must
not replace the browser capture with a synthetic image after checking the FE
payload: save the exact PNG and geometry manifest sent by Export Studio, pass
those bytes to the serializer, render the resulting PDF pages, and compare the
embedded raster pixels. Text extraction remains useful for the outline, but it
cannot prove what appeared on raster map pages.

## Hitbox ownership, explicit selection, and render membership are three different contracts (2026-10-18)

- A nearest-centre heuristic may repair overlapping hit targets, but it must not
  override the browser's target unless the pointer is inside the competing
  visible affordance. Otherwise geometric proximity silently changes a child
  click into a parent selection and downstream subtree logic looks guilty even
  when it is correct.
- Keep the raw user-picked Set as the explicit-selection source of truth. Context
  ancestors and auto-included descendants belong only to render membership.
  The branch badge counts explicit picks; artifact/preview/job `node_count`
  counts the render set.
- Preview geometry must resolve the same node set as artifact generation. A box
  around explicit subtrees alone is not an honest estimate when the artifact
  intentionally retains an ancestor connector path.
- When an artifact leaks siblings, test the ids entering the resolver before
  changing the resolver. Here the resolver and canonical PNG/SVG/PDF pruning
  were already exact; the parent id had been injected earlier by pointer hit
  resolution.

## A repair budget must count only time the output can be repaired (2026-10-06)

- Verify a timeout against the code path that consumes it. Here the poll's deadline
  came from mount, but the output could only be repaired once the pane was visible.
  Reading the code before reproducing made the threshold (about 10 s) predictable.
- Measure a boundary before you call it root cause. Dwell 9950 ms was ready, and
  10000 ms was persistent. The poll checks fitIfReady() before the deadline, so a
  tick that sees a visible pane succeeds even past the deadline.
- Compare with the base build before asserting an invariant. Tab activation
  re-creates the mind-elixir root on the base build too, so "same element before
  and after the switch" was the wrong assertion. Check it against the base first.
- Back up uncommitted work before running a comparison that restores files. A
  git checkout of one file during a base comparison reverted the uncommitted fix,
  and it had to be reapplied. Save a copy first, or commit a WIP before comparing.

## Root collapse is a renderer contract, not an `expanded` flag (2026-10-04)

- Verify third-party tree behavior against its real DOM. In Mind Elixir 5.13,
  the root renderer ignores `root.expanded`; a method named "collapse all" is
  therefore not evidence that only the root remains.
- A presentation-only adapter can preserve data and branch-local state by
  changing the render input only during one synchronous refresh. Tests must
  assert topics and connectors together, plus viewport transform and instance
  identity—not just internal flags.
- Cross-map selection is briefly stale by design because React effects run
  after render. Any imperative lookup used while deriving JSX must tolerate an
  id from the previous record, especially when the library throws on a miss.
- Ownership should follow context: global mode tabs switch modes; artifact
  selection/create/status/export belong to the artifact toolbar. Count badges
  and dropdown arrows on global tabs silently turn navigation into a second
  state owner.

## Publish terminal job state after accounting (2026-10-02)

- A correct ledger can still vanish from the UI when a poller sees `done`
  before `usage_summary` is written. Treat terminal publication as the final
  step: provider event -> reservation finalize -> aggregate -> job `done`.
- Streaming providers may emit cumulative usage more than once. Keep the last
  evidenced chunk and write one event after normal exhaustion; on an exception
  or disconnect, persist only the latest evidenced counters as `partial`.
- Failure before a durable worker exists must release the whole reservation.
  Returning 202 when an ingest graph/queue is unavailable leaves quota held by
  a job that can never run.

## Usage ledger must be database-owned (2026-10-01)

Quota accounting is shared mutable state. A request-path `CREATE TABLE`, SQLite
WAL, or `threading.RLock` can make a single-process test pass while concurrent
web/worker instances oversubscribe the quota. Keep schema in Alembic, lock the
entitlement row inside the same PostgreSQL transaction as reservation/commit,
and make the local adapter opt-in. A provider can consume more than its reserve,
so commit must always write actual usage and close the reservation with an
explicit `overage` terminal state instead of raising before the event is stored.

## 2026-10-01 - Meter provider usage at the execution boundary

- A ledger/API alone cannot make token counts truthful. The reservation context
  must travel with the authenticated request/job into the provider execution
  boundary, including retries, streams, cache hits, failures, and worker restarts.
- Provider metadata should be preserved on response objects first; only official
  provider counts may be marked `provider`. Local or inferred counts need an
  explicit `estimated` source and must not drive a hard production quota until
  audited.

## 2026-10-01 - Compact workspace: simplify ownership before changing state

- The map library and inspector were already correct state owners. The useful
  redesign was a presentation pass: reduce header/overlay offsets, constrain
  library width for readable scanning, and remove duplicate collapse controls.
- Preserve mounted panes and callbacks when changing layout. This keeps ChatArea
  history and MindElixir viewport/lifecycle state intact while panels open or
  close.

## 2026-09-28 - jsdom không mô phỏng pointer-capture click-redirect: chỉ trình duyệt thật mới bắt được nút "câm"

- **Một nút bấm không lỗi, không cảnh báo, chỉ đơn giản không làm gì — và jsdom nói nó
  hoạt động hoàn hảo.** Export Studio's multi-branch selection bar (`.mm-selection-bar`)
  có ba nút "Tiếp tục"/"Xóa chọn"/"Hủy" nằm bên trong canvas wrapper mà một pan-handler
  khác đang lắng nghe `pointerdown` để gọi `setPointerCapture()`. Handler đó có danh sách
  loại trừ target (`me-tpc, me-epd, .mm-floating-toolbar, ...`) nhưng thiếu
  `.mm-selection-bar`. Kết quả thật trên Chromium: `pointerdown` trúng đúng nút, nhưng
  `click` theo sau bị trình duyệt định tuyến lại về phần tử đã `setPointerCapture` — nút
  không bao giờ nhận `onClick`. Không exception, không console warning.

- **jsdom KHÔNG mô phỏng hành vi định tuyến lại click do pointer capture** — mọi test cũ
  của các nút này (`MindElixirView.exportStudio.test.jsx`, chạy trên jsdom) đều xanh, vì
  jsdom luôn để click trúng đúng phần tử bất kể `setPointerCapture` đã gọi hay chưa. Bug
  hoàn toàn vô hình cho tới khi chạy Playwright + Chromium thật (`FE/e2e-fixture/`).

- **Quy tắc rút ra**: mọi overlay/toolbar/thanh nổi mới thêm vào bên trong một vùng có
  pan/drag handler riêng (kiểm bằng grep `setPointerCapture`/`pointerdown` trong cùng
  component) PHẢI được thêm vào đúng danh sách loại trừ của handler đó, và việc xác nhận
  "nút này thật sự gọi tay cầm của nó" cho những khu vực như vậy cần ít nhất một test chạy
  trên trình duyệt thật, không chỉ jsdom — xem `[[known-issues]]` mục "MindElixirView's
  background-pan pointer capture hijacked clicks..." (2026-09-28) để biết chi tiết root
  cause và bản vá.

## 2026-09-09 - Trạng thái AI phải phân biệt kho BỀN VỮNG với kho PHÙ DU

- **Đọc chỗ trống thành "đang tạo" là một lời nói dối có lịch chạy.** Thư viện học tập
  cần trạng thái tóm tắt / sơ đồ tư duy, nhưng hai kho ấy là SQLite dưới `DATA_DIR`, và
  trên Render Free `DATA_DIR` bị xoá mỗi lần deploy lẫn mỗi lần dịch vụ ngủ (~15 phút).
  Thiết kế đầu tiên định hiện "Đang tạo tóm tắt…" khi không tìm thấy bản ghi — nghĩa là
  màn hình sẽ nói dối PHẦN LỚN thời gian, và người dùng ngồi chờ một việc chưa từng bắt
  đầu. Quy tắc rút ra: `GENERATING` chỉ được sinh từ **bằng chứng dương** (một job đang
  chạy có thật), không bao giờ từ sự vắng mặt.

- **Bằng chứng dương đó thường đã nằm sẵn ở đâu đó — tìm trước khi thêm cột.** Bảng
  `jobs` không lưu nguồn của job nên máy chủ không gắn được job tóm tắt với tài liệu.
  Nhưng `utils/activeJob.js` đã lưu `{jobId, sources, startedAt}` từ lâu, và `sources`
  chính là stem. Trạng thái "đang tạo" giải được HOÀN TOÀN ở client, không thêm cột, không
  sửa dispatch của summary/mindmap. Chi phí duy nhất là nó theo từng máy — và như thế thì
  sai lệch luôn nghiêng về phía an toàn (hiện "chưa có" thay vì "đang tạo" giả).

## 2026-09-09 - Trước khi thêm cột, hỏi dữ liệu đã có suy ra được không

- **Sáu cột bị loại vì suy ra được.** `reading_time` ← `char_count`; `language` ← metadata
  chunk (ingest đã chạy langdetect từ trước); `ai_overview` ← `sections[].key_points` của
  bản ghi tóm tắt; `summary_preview` ← `overview`; `mindmap_layout` ← `knowledge_nodes`
  (`parent_node_id`, `level`, `order_index`) + `knowledge_edges.relation_type` đã đủ cho
  9/10 layout; `last_workspace_ref` ← quiz/attempt mới nhất tra được bằng `array_agg(...
  ORDER BY ...)[1]` trong chính truy vấn đếm. Một giá trị vừa lưu vừa suy ra được là hai
  nguồn sự thật, và bản lưu sẽ lệch ngay lần tạo lại đầu tiên.

- **Ngược lại, `last_opened_at` KHÔNG suy ra được, và lý do đáng ghi.** Mọi mốc thời gian
  đang có (`quiz_attempts.started_at`, `review_plans.created_at`,
  `knowledge_maps.created_at`, `created_at` của bản ghi tóm tắt) ghi lúc TẠO artifact,
  không ghi lúc người dùng MỞ nó. Mở một bản tóm tắt ba lần không sinh dòng nào ở đâu cả.
  Đó là bài kiểm tra thật: "có bảng nào ghi lại đúng sự kiện này chưa?", không phải "có
  bảng nào chứa thông tin gần giống không?".

## 2026-09-09 - Cột trạng thái mới không được mượn cột `status` đang có

- **`archived_at` là cột riêng, không phải một giá trị của `documents.status`.** Nhét
  "đã lưu trữ" vào `status` thì `all_rows()` (lọc `status != 'deleted'`) và `owned_stems()`
  loại nó ra, và tài liệu đã lưu trữ âm thầm biến mất khỏi RAG — người dùng chỉ muốn dọn
  giao diện, không muốn tài liệu ngừng trả lời câu hỏi. Ba khẳng định khoá điều này nằm ở
  `test_study_library_api.py::test_db_luu_tru_khong_lam_tai_lieu_bien_mat_khoi_rag`: sau
  khi lưu trữ, tài liệu vẫn `completed`, vẫn trong `all_rows()`, vẫn trong `owned_stems()`.

## 2026-09-09 - Ký tự tổ hợp Unicode viết trần trong mã nguồn là bom hẹn giờ

- Regex bỏ dấu tiếng Việt viết là `/[<dấu tổ hợp trần>]/g` thì bản thân dấu dính vào ký tự
  liền trước khi hiển thị, và một lần đổi encoding là nó im lặng biến mất — lúc đó bỏ dấu
  hết chạy mà không test nào lộ ra ngay. Viết `/[̀-ͯ]/g`.

- **`đ` KHÔNG phải `d` + dấu.** NFD tách được `ế` nhưng không tách `đ` — nó là một chữ cái
  riêng trong Unicode. Thiếu bước `.replace(/đ/g, "d")` thì gõ "dinh thoi" không bao giờ
  ra "định thời", đúng cái người dùng gõ nhiều nhất.

## 2026-09-01 - Nút bấm không gọi gì cả vẫn có thể trông như đang hoạt động

- **Nút "Huỷ" của chat chưa bao giờ huỷ gì trên máy chủ.** Nó `abort()` request phía
  trình duyệt rồi ghi "Đã huỷ truy vấn." — trong khi BE không có route huỷ cho job
  `query` và `query_graph` không đọc cờ huỷ ở đâu cả. Job chạy tới xong, giữ nguyên slot
  LLM duy nhất, và người dùng hỏi câu tiếp theo rồi không hiểu vì sao chờ lâu. Khi review
  một nút "Huỷ/Dừng/Xoá", câu hỏi đầu tiên là **nó gọi đường nào ở máy chủ**; không gọi
  gì thì lời thông báo phải nói đúng phạm vi của nó.

- **`catch {}` rồi vẫn báo thành công là hình thức nói dối rẻ nhất và hay gặp nhất.** Ba
  chỗ trong một file: xoá ngữ cảnh, xoá lịch sử, và xoá lịch sử còn dọn sạch khung chat
  trước khi biết máy chủ có làm được không. Người dùng tin đã xoá; lượt sau model vẫn
  nhớ.

- **`Promise.all` biến mọi endpoint phụ thành endpoint bắt buộc.** Trang danh sách tài
  liệu gọi 4 endpoint và mất sạch nội dung khi `/api/progress/overview` trả 500 — thứ
  người dùng đến để xem bị xoá bởi một khối thống kê trang trí. Có một thứ chính và vài
  thứ phụ thì `allSettled`, và chỉ ném khi thứ chính hỏng.

- **Một `catch` bọc hai lời gọi sẽ nói dối về một trong hai.** "Nộp bài luyện tập thất
  bại" hiện ngay trên điểm số vừa chấm xong, vì `getPracticeComparison` mới là cái hỏng.
  Cùng khuôn: upload thành công rồi `load()` hỏng thì thông báo mang tên "Tải tài liệu
  lên thất bại". Bọc riêng từng hành động có tên riêng.

- **"Hỏng" và "rỗng" phải là hai màn hình khác nhau.** `setMindMaps([])` trong `catch`
  làm người có đủ sơ đồ đọc "Chưa có sơ đồ nào được lưu" rồi dựng lại từ đầu. Và trạng
  thái rỗng không có cờ tải sẽ nói dối ngay trong lúc đang tải lần đầu. Ba trạng thái
  tối thiểu cho mọi danh sách: đang tải, hỏng (kèm Thử lại), rỗng thật.

- **Trần đếm-lỗi không cứu được vòng lặp mà mọi lần gọi đều thành công.** Job chấm chết ở
  BE thì attempt kẹt `submitted` vĩnh viễn: poll trả 200 mãi mãi, `failStreak` luôn bằng
  0. Vòng chờ một trạng thái thay đổi cần thêm **trần thời gian**, không chỉ trần số lần
  hỏng.

- **Trạng thái sống chỉ nằm trong bộ nhớ của một component là trạng thái sẽ mất.**
  `SidebarLeft` unmount thật khi thu cột trái, và `/list-indexed` chỉ biết những tài liệu
  đã xong — nên thẻ "đang xử lý" bốc hơi và trông như upload hỏng. Cùng bài học với job
  mindmap: lưu id ngay khi nhận được, khôi phục lúc mount, xoá khi tới trạng thái cuối,
  kèm hạn để máy tắt giữa chừng không để lại thẻ ma.

## 2026-09-01 - Cột chỉ có đường ghi mà không có đường đọc thì tính năng đó chưa tồn tại

- **`deleted_at` là ca mẫu.** Ghi ở đúng một chỗ, đọc ở không chỗ nào. Cột có, migration
  có, hàm `soft_delete` có, nút trên giao diện có — và bấm nút xong thì model vẫn nhớ
  nguyên những gì vừa được yêu cầu xoá. Với mọi cột trạng thái (`deleted_at`,
  `archived_at`, `disabled_at`, `revoked_at`), grep **cả hai chiều**: một chiều thiếu
  nghĩa là nút bấm đang nói dối.

- **Sửa ở đường ĐỌC trước, đường ghi sau.** Cám dỗ là chữa `ensure_conversation` cho hàng
  sống lại rồi coi như xong. Nhưng hàng bị xoá mà không ai đụng tới nữa thì vẫn phải
  sạch — đường đọc không được phụ thuộc vào việc một đường ghi khác đã chạy hay chưa.
  Làm cả hai, và đường đọc là đường bắt buộc.

- **Mã chết trộn hai thang đo là bẫy, không phải rác.** `vector_score` là khoảng cách L2
  (nhỏ = tốt) chảy vào một hàm gộp bằng `max` (lớn = tốt), kèm `min(1.0, …)` biến mọi
  khoảng cách > 1 thành "liên quan tuyệt đối". Hôm nay 0 caller nên vô hại; ngày ai đó
  nối lại thì mọi chunk đều `correct` và không có gì kêu. "Không ai gọi" chỉ đúng tới lần
  refactor sau — gỡ hẳn, hoặc sửa cho đúng, đừng để lại.

- **Giữ mã 0 caller thì phải viết ra LÝ DO, không viết ra thì nó thành nợ.**
  `require_auth` được giữ vì `_require_app_user` trả `(uid, error_response)` nên route
  chọn được 404 thay vì 403 ở chỗ không được lộ sự tồn tại của tài nguyên — decorator
  không làm được. Đó là lý do kỹ thuật. Không ghi lại thì lần audit sau nó lại xuất hiện
  trong danh sách "trừu tượng dựng xong rồi bỏ".

- **Docstring đầu file là thứ người sửa đọc đầu tiên, nên nó sai là sai đắt nhất.**
  "the app APIs stay open" đúng ở giai đoạn viết ra và sai từ lâu. Khi đổi mô hình gác
  quyền, sửa câu mô tả cùng lúc với sửa route — nếu không, người sau đọc nó rồi kết luận
  sai về toàn bộ mô hình bảo mật.

- **Test khẳng định-cấu-trúc: bắt tham số, đừng đọc mã nguồn.** Ca "đường đọc phải chặn
  từ mốc xoá" viết bằng `inspect.getsource` là đỏ giả mỗi khi file dịch dòng. Monkeypatch
  hàm bị gọi rồi bắt `after_ts` vừa đúng ý hơn (đo hành vi, không đo cách viết) vừa không
  dính bẫy `linecache`.

## 2026-09-01 - Biến dựng ra rồi không ai đọc là một lỗi, không phải rác vô hại

- **`filtered_indices` là ca mẫu.** Nó được tính đúng — kể cả nhánh nới lỏng khi không có
  node đúng type — rồi bị bỏ, và `idx.search` vẫn quét toàn index với một hằng số
  `top_k*3`. Thứ cần để chặn lỗi đã nằm sẵn trong hàm. Comment "Build mask" còn làm người
  đọc sau tin rằng mask đã được dùng. Khi review, grep biến vừa dựng: không có chỗ đọc
  thì hoặc là mã chết, hoặc là một bước bị quên — và bước bị quên thường im lặng.

- **Lọc sau khi xếp hạng thì bề rộng phải tính theo tỉ lệ, không phải hằng số.** FAISS xếp
  trên toàn index, quyền sở hữu lọc sau: cần `k` node của người sở hữu `p/n` thì trung
  bình phải quét `k*n/p`. Giữ hằng số cũ làm sàn, chặn trên bằng `n`. Nguyên tắc chung:
  mọi chỗ "lấy top-N rồi lọc" đều hỏng dần khi tỉ lệ được-phép giảm, và hỏng theo kiểu
  trả về rỗng chứ không theo kiểu báo lỗi.

- **`return None` im lặng là cách một lỗi sống qua nhiều vòng audit.** Tụt về đường dự
  phòng là fail-open hợp lệ; không để lại một dòng log nào thì không ai truy được. Mỗi
  nhánh "không tìm thấy gì nên đi đường khác" cần in ra đủ số để đọc ngược: bao nhiêu ứng
  viên được phép, tổng bao nhiêu, đã quét bao nhiêu.

- **Hai nơi giữ trạng thái thì cần một đường ĐỒNG BỘ, không chỉ đường ghi.** `jobs_store`
  (SQLite, runtime) và `jobs` (Postgres, kiểm toán) tách nhau có lý do và có ghi trong
  docstring. Nhưng chỉ đường "chạy xong bình thường" nhớ ghi cả hai; bốn đường kết thúc
  khác (sweep, mark_interrupted, reconcile, cancel) chỉ ghi một nơi. Đếm số đường KẾT
  THÚC, đừng đếm số chỗ gọi hàm đóng.

- **Số đo ở lại vĩnh viễn thì lý do của nó cũng phải ở lại vĩnh viễn.**
  `QuizAttempt.percentage` sống mãi và chảy vào thống kê tiến bộ; `ungraded_count` giải
  thích cho nó thì chết sau 7 ngày cùng job. Hai thứ giải thích cho nhau mà tuổi thọ khác
  nhau thì phần giải thích luôn là phần mất trước — và cái còn lại thành một con số không
  ai cãi được.

- **Hai dòng cạnh nhau, một dòng cẩn thận một dòng không.** `s.get(QuizAttempt, ...)` có
  guard `None`, `s.get(Quiz, ...)` ngay dưới thì lấy thuộc tính thẳng. Khi đã viết một
  guard cho một lần `get`, quét nốt các lần `get` còn lại trong cùng hàm — chúng có cùng
  lý do để trả `None`.

## 2026-09-01 - Đừng chấm điểm trên chuỗi mình vừa thêm chữ vào

- **Thước đo tự cộng điểm cho chính nó.** `RetrieveFAISS` dán `[Nguồn: …, đoạn …]` lên
  đầu mỗi chunk cho prompt; `grade_documents` nhận đúng chuỗi đó và tokenize cả nhãn.
  Chunk lạc đề đạt 0.25 — vừa đúng `CRAG_RELEVANCE_THRESHOLD` — chỉ nhờ hai từ "nguồn"
  và "đoạn" mà chính hệ thống vừa thêm vào. Cả tầng CRAG thành trang trí trong im lặng:
  không lỗi, không log, chỉ là nhánh sửa sai không bao giờ chạy.

- **Câu hỏi phải hỏi mỗi khi một tầng làm đẹp dữ liệu cho tầng sau:** còn ai khác đọc
  chuỗi này để ĐO cái gì không? Nhãn trích dẫn, tiền tố vai trò, header markdown, dấu
  phân đoạn — tất cả đều vô hại cho tầng đọc, và đều là nhiễu cho tầng đo. Tầng đo phải
  nhận bản gốc.

- **Dán và gỡ phải nằm cùng một chỗ.** Trước khi sửa, chiều dán ở `query_graph` còn chiều
  gỡ **không tồn tại** — nên không ai nhìn thấy sự bất đối xứng. Đặt cả hai vào một module
  (`retrieval/citation.py`) làm cho việc thiếu một chiều trở nên hiển nhiên, và đổi hình
  dạng nhãn chỉ còn một chỗ để đổi.

- **Test dùng chuỗi trần trong khi production luôn có tiền tố = bộ test đang đo một hệ
  thống khác.** `tests/test_grading.py` phủ khá kỹ ngưỡng, sàn, rerank — và mọi ca đều
  truyền chuỗi sạch. Lưới giăng ở chỗ không ai đi qua. Khi viết test cho một hàm chấm
  điểm, lấy đúng thứ mà caller thật sự truyền vào, đừng lấy thứ dễ gõ.

- **Sửa cái đo, đừng tắt cái bị đo.** Phản xạ nhanh là tắt `INCLUDE_CHUNK_SOURCE_TAGS`.
  Nhưng nhãn có ích thật: nó là thứ cho model trích nguồn. Vấn đề chưa bao giờ là cái
  nhãn.

## 2026-09-01 - Nuốt lỗi không phải là fail-open, đó là nói dối có chủ đích

- **Fail-open là chạy tiếp; nuốt lỗi là chạy tiếp RỒI khẳng định mọi thứ ổn.** Bảy lỗi
  frontend vòng 8 đều nằm ở khoảng cách đó: `catch` xong vẫn hiện "N/M đã trả lời", vẫn
  điều hướng sang trang kết quả, vẫn báo "Chưa có tài liệu nào". Doctrine `.playbook`
  cho phép fail-open, nhưng phần "báo cáo phải nói thật" là phần hay bị bỏ.

- **Ba câu hỏi trước khi viết một `catch`:** (1) người dùng có mất dữ liệu gì không — nếu
  có thì phải trả lại chứ không được nuốt; (2) màn hình sau `catch` có đang khẳng định
  điều gì không còn đúng không; (3) vòng lặp hay timer nào vừa chết theo, và ai bật lại.

- **`res.json()` sau `fetch` không đảm bảo request thành công.** `fetch` chỉ ném khi mạng
  hỏng; 4xx/5xx là "thành công" với body lỗi, và body lỗi cũng là JSON hợp lệ. Thiếu
  `res.ok` là cách phổ biến nhất để một lỗi máy chủ hoá trang thành "không có dữ liệu" —
  đúng họ với `None` khác `0` ở backend.

- **Dọn buffer trước `await` là mất dữ liệu, không phải "tránh gửi trùng".** Mẫu
  `const b = ref.current; ref.current = {}; await gui(b)` đọc rất gọn và ăn trắng lô dữ
  liệu mỗi lần request hỏng. Cần cả hai chiều: lấy ra để gửi, và **trả lại** khi hỏng —
  trả lại mà không đè lên thứ người dùng vừa đổi trong lúc request còn bay.

- **Một thao tác ghi hỏng thì đừng cho thao tác kế tiếp đi tiếp.** Lưu nháp hỏng rồi vẫn
  cho nộp bài là biến một lỗi mạng thành một điểm số sai — thứ ở lại trong DB và chảy vào
  mọi thống kê tiến bộ về sau.

- **Effect poll phụ thuộc vào dữ liệu thì lần hỏi hỏng sẽ giết luôn vòng hỏi.** Lỗi không
  đổi `result`, `result` không đổi thì effect không chạy lại, và trang đứng im mãi. Vòng
  lặp cần một nhịp riêng để tự lên lịch, cộng một trần số lần trượt để không nện mãi.

- **Cờ khoá nút phải là cờ đặt TRƯỚC `await`, không phải cờ suy ra từ kết quả `await`.**
  `disabled={job.running}` trông đúng nhưng `job.jobId` chỉ có sau khi 202 về — cửa sổ ở
  giữa là chỗ người dùng bấm thêm ba lần. Đây là lần thứ hai cùng một lỗi ở hai trang
  khác nhau (Q1 vòng 7 ở `QuizSetup`, FE#4 ở `ReviewGuide`): vá một chỗ thì grep các chỗ
  còn lại ngay, đừng đợi vòng audit sau.

- **Khoá thì phải có đường mở.** `practiceFor` khoá nút, `onDone` điều hướng đi nên không
  ai nghĩ tới việc mở lại — job hỏng thì `onDone` không chạy, trang khoá vĩnh viễn tới
  khi F5. Mỗi cờ khoá cần một câu trả lời cho "ai gỡ nó khi đường thành công không xảy
  ra".

## 2026-09-01 - Comment hứa một cơ chế thì phải grep xem cơ chế đó có thật không

- **Ba nguồn trong cùng một kho, hai nói thật, một nói dối — và nguồn nói dối là nguồn
  người sửa sau đọc.** Comment vòng 7 ghi *"enqueue hỏng thì job nằm 'pending' và
  `sweep_stuck_jobs` dọn"*. Docstring của chính `sweep_stuck_jobs` ghi *"Pending KHÔNG bị
  đụng"*, và `test_fresh_running_and_old_pending_untouched` khoá đúng hành vi ngược đó.
  Comment ấy không mô tả mã, nó mô tả **mong muốn** của người viết. Khi một comment hứa
  "chỗ khác lo rồi", grep chỗ khác trước khi tin.

- **Bước dài không có tiến trình để báo vẫn phải báo là mình còn sống.** Phép đếm rất
  ngắn: thời lượng tối đa của bước × số lần thử, so với `JOB_STUCK_AFTER_SECONDS`. Quiz
  ra 900×2 = 1800 so với 900 — job đang chạy tử tế tự bị quét thành `interrupted`, và
  chính cú poll của người dùng là thứ quét nó (`_run_jobs_maintenance` nằm trong route
  poll). Study map có `progress_cb` từng item nên thoát; quiz là ngoại lệ duy nhất, và
  ngoại lệ duy nhất là chỗ đáng soi nhất.

- **Nhịp tim đừng giả làm tiến trình.** Cách dễ nhất để giữ job sống là
  `update_job(job_id, progress=...)`, và nó sai: báo một con số không có thật đúng chỗ
  người dùng đang nhìn. `touch_job()` chỉ chạm `updated_at` — làm đúng một việc, không
  nói thêm gì.

- **Huỷ chỉ tới được nơi có người đọc nó.** `quiz_generation` nằm trong
  `_CANCELLABLE_JOB_TYPES`, executor có gọi `is_cancel_requested` — nhưng chỉ ở hai điểm
  kẹp NGOÀI lời gọi model. Đăng ký "huỷ được" không làm cho nó huỷ được. Và trần thật thì
  phải nói ra: một request HTTP đang chạy tới Ollama thì Python không cắt ngang được, nên
  worst case đi từ hai lượt xuống một, không xuống không.

- **"Đã huỷ" mà đi vào nhánh lỗi thì thành "Thất bại".** `generate_questions` báo huỷ qua
  kênh `err`, còn job đọc `err` trước khi đọc cờ huỷ — kết quả là màn hình đổ lỗi cho hệ
  thống về hành động chính người dùng vừa bấm. Khi một hàm dùng chung một kênh trả về cho
  hai ý nghĩa khác nhau, thứ tự đọc ở caller trở thành một phần của hợp đồng; hoặc đọc
  đúng thứ tự, hoặc tách kênh.

- **Nhả tài nguyên đã giữ phải kiểm còn là của mình không.** `_quiz_job_nha_cho` xoá chỗ
  chỉ khi chỗ vẫn mang job_id của mình. Xoá vô điều kiện thì mở lại đúng cửa sổ đua mà
  dedupe sinh ra để đóng — sửa một lỗi kẹt bằng cách trả lại một lỗi trùng lặp.


## 2026-09-01 - Chốt bảo mật nằm sau một cờ tính năng thì không phải chốt

- **Cờ tắt là đường mặc định, và đường mặc định phải là đường an toàn.** Kiểm chủ sở hữu
  phiên chat có thật trong `main.py`, viết đúng, nhưng nằm trong khối
  `if _conversation_enabled()`. Cờ đó mặc định `False` và `BE/.env` không khai — tức
  **cấu hình đang chạy là cấu hình rò**. Một chốt chỉ hoạt động khi bật cờ không phải
  chốt, nó là hiệu ứng phụ của một tính năng khác.

- **Bật cờ lên cũng không phải là an toàn, nếu cái chặn không phải luật quyền sở hữu.**
  Bật `CONVERSATION_CONTEXT_ENABLED` thì rò bị chặn — nhưng bởi chốt chống
  cache-poisoning (`if hist and cache_key`), hoàn toàn tình cờ. Rò mở lại mỗi khi
  `cache_key` rơi về `None` (nguồn còn `processing`, hoặc Redis chết). Khi truy nguyên vì
  sao một lỗ "không tái hiện được", phải hỏi *cái gì đang chặn nó* — nếu câu trả lời
  không phải luật đang nói về quyền, thì lỗ vẫn còn, chỉ là chưa gặp điều kiện.

- **Tầng dưới không được ghi đè quyết định của tầng đang giữ phạm vi.**
  `RetrieveFAISS` đọc lại store rồi ghi đè `conversation_history`, kể cả khi route vừa
  quyết định để rỗng. State của graph không mang `user_id` nên node đó **không thể** tự
  giới hạn phạm vi — nó không có dữ liệu để quyết. Mang không đủ ngữ cảnh để tự quyết thì
  đừng ghi đè quyết định của người có đủ.

- **Một guard trong hàm dùng chung nhỏ hơn năm guard ở năm caller.** `sessions_store` có
  đúng hai hàm và năm điểm gọi. Thêm cột `user_id` + kiểm ở hai hàm đó phủ cả chiều đọc
  lẫn chiều ghi, gồm cả những đường chưa ai nghĩ tới. Vá ở từng route thì diff to hơn mà
  vẫn sót.

- **`CREATE TABLE IF NOT EXISTS` bỏ qua cả cột mới.** Thêm cột vào câu CREATE trông như đã
  xong, nhưng với mọi máy đã có DB thì nó là no-op. Phải `PRAGMA table_info` rồi `ALTER
  TABLE` kèm theo — và test phải dựng sẵn một DB kiểu cũ để chứng minh đường migration
  chạy, chứ không chỉ test trên thư mục rỗng.

- **Hàng cũ không có chủ: đừng coi là "của mọi người".** Cột `user_id` thêm sau thì hàng
  cũ là `NULL`. Cho `NULL` khớp mọi người dùng nghe có vẻ tương thích ngược, nhưng nó giữ
  nguyên lỗ với đúng những hàng đang tồn tại — tức đúng những hàng có dữ liệu thật.
  `NULL` chỉ khớp lời gọi cũng không có chủ (chế độ mở). TTL 24h dọn nốt phần còn lại.

- **`inspect.getsource` đọc đĩa, `inspect.signature` đọc RAM.** Test khẳng định-cấu-trúc
  bằng `getsource` đỏ giả khi file bị sửa giữa lúc suite chạy: `co_firstlineno` lấy từ
  module đã nạp, còn nội dung lấy từ `linecache` đọc dòng hiện tại. Suite 22 phút thì cửa
  sổ đó rất rộng. Khoá "thiếu tham số chủ sở hữu" bằng `signature` vừa đúng ý hơn vừa
  không dính bẫy.


## 2026-09-01 - Audit vòng 8: prompt và luật kiểm phải sinh từ cùng một danh sách

- **Hằng số prompt tả nhiều hơn cấu hình cho phép thì tầng luật phía sau chỉ còn việc đếm
  xác.** `_SYSTEM` là hằng số, luôn dạy đủ ba dạng câu hỏi kèm định dạng riêng cho
  `short_answer`; cấu hình thật của người dùng chỉ nằm một dòng trong prompt người dùng.
  Model 2B nghe system prompt: 7/10 câu trả về là dạng đã bị tắt, `validate_questions` loại
  đúng cả 7, người dùng xin 10 nhận 2. Tầng luật **không sai một chỗ nào** — nó chỉ đang
  dọn hậu quả của một chỉ dẫn tự mâu thuẫn. Sau này: bất cứ giá trị nào người dùng chọn
  được thì prompt và luật phải **cùng đọc từ nó**, đừng để một bên là hằng số.

- **Tầng luật sinh ra để đỡ cho model yếu, nên chỗ nó không soi mới là chỗ hổng.**
  `validate_questions` kiểm rất kỹ `correct_answer`, `chunk_refs`, `explanation`,
  `concept_tags` — và **không có một dòng nào** về việc các lựa chọn trắc nghiệm có khác
  nhau không. `['A','B','C','C']` đi thẳng vào DB. Đọc một tầng kiểm tra thì đừng chỉ đọc
  những luật nó *có*; liệt kê những trường nó *chạm* rồi hỏi trường nào bị bỏ qua hoàn
  toàn.

- **Cắt xuống không phải là tôn trọng con số người dùng chọn.** `accepted[:count]` trông
  như đang giữ đúng cấu hình, thật ra nó chỉ chặn trên. Xin 10 nhận 5 vẫn qua được dòng
  đó mà không kêu một tiếng. Con số người dùng chọn là **mục tiêu**, không phải trần: đạt
  thì thôi, không đạt thì bù một lượt, bù vẫn không đạt thì **nói ra phần chênh**
  (`asked_count` trong result), đừng để họ tự đếm.

- **Hàm tử tế viết xong mà không ai gọi thì bằng không.** `getUserFriendlyApiError` nằm
  trong `utils/api.js` từ lâu, xử lý đúng ca `TypeError` của `fetch`, có cả câu tiếng Việt
  sẵn. Grep ra 0 caller trong `pages/study/`, còn 14 chỗ vẫn hiện thẳng `e?.message` —
  người học đọc được nguyên văn `Failed to fetch`. Lần thứ n của họ "trừu tượng dựng xong
  rồi bị bỏ qua" (xem cả `require_auth` 0 caller, `_numeric_score` 0 caller). Viết helper
  xong thì việc chưa xong: phải grep lại xem còn chỗ nào đang làm bằng tay.

- **Và đừng dùng thẳng helper cũ chỉ vì nó tồn tại.** `getUserFriendlyApiError` đổi **mọi**
  lỗi lạ thành "Đã có lỗi xảy ra" — nối nó vào sẽ nuốt luôn những câu tiếng Việt BE đã viết
  sẵn cho người dùng ("Phạm vi đã chọn không có chunk nào đã index"), tức là sửa một lỗi
  hiển thị bằng cách tạo ra một lỗi hiển thị nặng hơn. Bản mới chỉ thay ba nhóm nói bằng
  ngôn ngữ máy: lỗi mạng, lỗi quyền, và `HTTP nnn` trần.

- **Bằng chứng nằm trong bảng log, không nằm trong phỏng đoán.** Ba giả thuyết ban đầu cho
  "xin 10 nhận 5" (model sinh ít, JSON bị cắt vì `num_predict`, luật loại) đều hợp lý.
  `ai_validation_logs` trả lời trong một truy vấn: `count_by_rule` cho từng job nói rõ
  7 câu chết vì FR-13.1 và 5 câu chết vì FR-13.3. FR-13.11 (log giữ **nguyên văn item bị
  loại**) là thứ biến một buổi đoán thành một buổi đọc.


## 2026-08-30 - Audit vòng 7: trace một HÀNH ĐỘNG, và đọc số lần lặp trong log

- **Cùng một thông báo lỗi, ba lần là ba nguyên nhân khác nhau.** "Tạo quiz thất bại" lần
  một là timeout CPU, lần hai là gemini 401, lần ba là tranh slot vì 5 job trùng. Nếu vòng
  ba mà vẫn sửa theo phản xạ của vòng một (nâng timeout) thì hỏng thêm một vòng nữa.
  **Đọc lại log từ đầu mỗi lần**, đừng tin rằng triệu chứng giống nghĩa là nguyên nhân giống.

- **Đếm số dòng lặp trong log trước khi phân tích nội dung dòng.** Năm `POST` trong hai
  giây nói toàn bộ câu chuyện, và nó nằm ở CHỖ KHÁC với dòng lỗi. Dòng lỗi nói "hết slot";
  chỉ có số lần lặp mới nói "vì có năm job cho một lần muốn".

- **Một job XONG mà giao diện vẫn báo thất bại là lỗi nặng hơn cả job hỏng.** `quiz_job_done
  kept=3` nằm ngay giữa ba dòng `quiz_job_failed`. Người dùng mất niềm tin vào thứ thực ra
  đã chạy đúng. Khi một hành động sinh nhiều job, phải hỏi: **giao diện bám vào job nào?**

- **Cờ chặn ở client không bao giờ đủ.** F5, hai tab, app khác, người dùng dùng curl — tất
  cả đi vòng qua nó. Cờ FE sửa TRẢI NGHIỆM (nút hết bấm được), dedupe BE sửa LỖI (không
  còn job trùng). Làm cả hai, và đừng nhầm cái nào là bản vá thật.

- **"Kiểm rồi làm" là cùng một bẫy với `_safe_save_path` của vòng 6, ở một tầng khác.** Ở
  đó là `os.path.exists()` rồi `save()`; ở đây là "tra dict" rồi "ghi dict". Cả hai đều
  phải nằm trong MỘT thao tác nguyên tử. Cùng một test dựng bằng `threading.Barrier(2)`
  bắt được cả hai. **Thấy hai bước kiểm-rồi-làm trên tài nguyên dùng chung: dừng lại.**

- **Khi ba tham số phải khớp nhau, hãy test QUAN HỆ giữa chúng, đừng test từng cái.**
  `QUIZ_CONTEXT_CHARS`, `num_ctx`, `num_predict`: không con số nào tự nó sai, cái sai là
  chúng rời nhau. Test khoá bất đẳng thức `ngữ_liệu + chỉ_dẫn + sinh_ra < cửa_sổ` cho phép
  chỉnh cả ba mà vẫn xanh, và đỏ đúng lúc ai đó chỉ chỉnh một. Khoá từng số thì test cản
  người sửa đúng và vẫn để lọt người sửa sai.

- **Đặt hằng ở module KHÔNG có nghĩa là nó tới được nơi cần.** `QUIZ_NUM_CTX` nằm trong
  `generator.py` là vô nghĩa nếu không truyền vào `options` của lời gọi — Ollama vẫn dùng
  `LLM_CTX_SIZE=4096` toàn cục. Cùng họ với cờ `structured_query` bị LangGraph loại giữa
  hai node ở vòng 6: **đi theo giá trị tới tận nơi tiêu thụ, đừng dừng ở chỗ khai báo.**

- **Sửa ở bộ định dạng DÙNG CHUNG rẻ hơn sửa ở từng feature.** Phân loại lỗi AI đặt trong
  `_job_error_text` (mọi job đi qua) nên mindmap/summary/study-map được luôn, diff nhỏ hơn
  hẳn so với vá ở mỗi chỗ bắt lỗi. Đúng phản xạ "một guard ở hàm chung, không phải một
  guard ở mỗi caller".

- **`get_job` trả `None` phải mở khoá, không được khoá.** Job bị dọn khỏi store mà dedupe
  vẫn coi là "đang chạy" thì người dùng không bao giờ tạo được quiz nữa cho tới khi restart.
  Cùng họ với `None` vs `0`: **thiếu dữ liệu không được mặc định thành "cấm".**

## 2026-08-29 - Quiz chết vì hai lý do rời nhau, và cả hai đều ở NGOÀI mã

- **Đo tốc độ trước khi bàn về timeout.** "180s không đủ" là phỏng đoán cho tới khi có
  `eval_count 260 / eval_duration 71.1s` = 3.66 token/giây. Có con số đó thì mọi thứ khác
  suy ra được: 10 câu ≈ 2000 token ≈ 9 phút, hụt 4 lần, và 900s là con số có lý do chứ
  không phải "cho to lên cho chắc". Một lời gọi `/api/generate` mất 80 giây trả lời được
  câu hỏi mà đọc mã cả buổi không trả lời được.

- **Biến môi trường của MÁY có thể phá cấu hình của DỰ ÁN, và `.env` không cứu được.**
  `GEMINI_API_KEY` rỗng trong `BE/.env` nhưng Windows User environment có một OAuth token
  do tool khác đặt. `override=False` nghĩa là os.environ thắng. Khi cấu hình "rõ ràng là
  đúng" mà hành vi vẫn sai, **in giá trị thật ra khỏi tiến trình** (`os.getenv`, độ dài,
  vài ký tự đầu) trước khi nghi mã — chỗ này `len=53` và tiền tố `AQ.` nói ngay nó không
  phải API key (`AIza`, 39 ký tự).

- **Docstring sai còn tốn thời gian hơn không có docstring.** `load_project_env` ghi
  "BE/.env > ../.env > os.environ" trong khi `override=False` cho kết quả ngược hẳn. Câu
  đó khiến giả thuyết đúng bị loại sớm. Cùng họ với "route v2 hứa xoá Storage" của vòng 6.
  **Docstring nói về THỨ TỰ ƯU TIÊN phải đối chiếu với tham số quyết định thứ tự đó.**

- **Retry cho lỗi 401 là 62 giây ném đi.** langchain_google_genai retry 5 lần
  (2+4+8+16+32) trên `Unauthenticated`. Xác thực sai không bao giờ tự đúng lại. Ghi lại để
  lần sau chạm tới tầng provider thì phân loại lỗi retry được / không retry được.

- **Khoá trùng trong file `.env` là lỗi im lặng nhất trong họ "file cấu hình nói dối".**
  `AI_TIMEOUT_SEC` hai dòng, dòng sau thắng, dòng trước không báo gì. Test không quét được
  `.env` thật (gitignore) nhưng quét được `.env.example` — chặn tại **nguồn sao chép**,
  vì mọi `.env` trên máy dev đều copy từ đó.

## 2026-08-29 - Audit vòng 6 (phần sau): "chưa tái hiện được" thường là chưa dựng đúng chỗ

- **"Cửa sổ đua rất hẹp" là một giả định, không phải một phép đo.** Vòng trước hoãn P4 vì
  không dựng nổi ca đua. Đọc lại thì `_safe_save_path` **không tạo file nào** — chỉ trả
  chuỗi. Nên khe không phải vài micro giây giữa `exists()` và `save()`, mà là TOÀN BỘ
  quãng giữa hai lời gọi đó. `threading.Barrier(2)` hỏng ngay lần chạy đầu, không cần
  sleep giả. Trước khi ghi "chưa tái hiện được", hỏi **cái gì tạo ra tài nguyên tranh
  chấp** — nếu câu trả lời là "không có gì", đua chắc chắn xảy ra chứ không phải hiếm.

- **Hoãn vá vì chưa chứng minh được là ĐÚNG; nhưng phải quay lại chứng minh.** Vòng 6 hoãn
  P4 là quyết định đúng theo thông tin lúc đó. Cái sai duy nhất là để nguyên chữ "chưa tái
  hiện" mà không ai thử lại. Ghi "chưa tái hiện" kèm **cách tái hiện định thử**, để lần sau
  chạy được ngay.

- **Bản vá plan đề xuất không nhất thiết là bản vá đúng.** Plan ghi `tempfile.mkstemp`.
  Nó atomic thật, nhưng phá hình dạng tên file (`bao_cao_2.pdf` -> `tmp8f2x.pdf`) mà
  `_unique_display_filename` và FE đang dựa vào. `os.open(..., O_CREAT|O_EXCL)` cũng
  atomic, cùng stdlib, giữ nguyên tên, ít dòng hơn. **Đọc plan như đề xuất, không như lệnh.**

- **Sửa hành vi thì test cũ PHẢI đỏ — đó là bằng chứng, không phải phiền toái.**
  `test_source_ownership.py` khẳng định `flag off + [] -> []`. Bản vá P3 làm nó đỏ, đúng
  chỗ nó phải đỏ. Test cũ xanh sau khi đổi hành vi mới là điều đáng lo: nghĩa là nó không
  đo cái nó tưởng đang đo.

- **Từ vựng pipeline và từ vựng DB lệch nhau, và chỗ lệch nằm ngay trong plan.** Plan viết
  "đếm tài liệu `status=error`". Cột `documents.status` không nhận giá trị đó —
  `ck_documents_status` chỉ cho `uploaded|processing|completed|failed|deleted`, và
  `_STATUS_TO_DB` dịch `error -> failed`. Viết đúng chữ trong plan thì query trả 0 hàng và
  kết luận "sạch". **Cùng họ lỗi với `None` vs `0`: một câu trả lời rỗng trông giống hệt
  một câu trả lời tốt.** Đọc ràng buộc CHECK trước khi viết bất cứ `WHERE status = ...` nào.

- **Đo trước, cơ chế sau.** P6 chỉ cần một script đọc để biết quy mô: 1 dòng, 8.7 MB. Với
  con số đó thì mọi bàn luận về cron dọn dẹp, chính sách giữ N ngày, thông báo cho người
  dùng đều là xây cho một vấn đề chưa tồn tại. Script đọc rẻ hơn nhiều so với cái quyết
  định mà nó chặn lại.

## 2026-08-29 - Audit vòng 6: trace một đường đi đầy đủ tìm ra thứ mà quét theo lớp lỗi bỏ sót

- **Hai đường làm cùng một việc thì đường MỚI hay thiếu bước, không phải đường cũ.**
  `POST /delete-source` (legacy) xoá object trên Storage; `DELETE /sources/<id>` (v2, FE
  dùng mặc định) thì không, dù docstring của nó hứa có. Phản xạ "cái cũ chắc tệ hơn" sai ở
  đây. Khi có hai đường, **so danh sách việc chúng làm**, đừng giả định cái mới đầy đủ hơn.

- **Docstring hứa mà mã không làm là lỗi, không phải tài liệu lỗi thời.** Route v2 ghi
  "Xóa: 1. File gốc trong input_docs/ VÀ object trên Supabase Storage" — câu đó là ý định
  ban đầu, bước thứ hai không bao giờ được viết. Đọc docstring rồi ĐỐI CHIẾU từng gạch đầu
  dòng với thân hàm; ở đây nó chỉ ra ngay chỗ thiếu.

- **Fail-open đúng vẫn có thể sai ở phần BÁO CÁO.** Ghi `document_chunks` hỏng mà không
  chặn pipeline là quyết định đúng (chat vẫn chạy). Cái sai là trạng thái vẫn nói `ready`
  và `capabilities` vẫn báo đủ. Khi chấp nhận chạy-một-phần, phải có chỗ nói ra là phần
  nào — mindmap/summary có `degraded_missing`, ingest thì không có gì. **Sửa phần báo cáo,
  đừng bỏ phần chịu lỗi.**

- **`None` và `0` không được lẫn.** `chunk_count` để `None` khi ghi hỏng nghĩa là "chưa
  đo"; đặt `0` mới là "đã đo, rỗng". Cùng bài học với `emb_dim` giữ 0 lúc probe hỏng
  (vòng 2) và `delta=None` vs `0` ở `compare_masteries`.

- **Hàm cập nhật THAY hay GỘP là chi tiết quyết định bản vá.** `update_status` ghi
  `meta["capabilities"] = capabilities` — thay. Node sau ghi capabilities là xoá mất cờ vừa
  đặt. Không sửa thành gộp (gộp thì không caller nào tắt được một capability nữa) mà truyền
  cờ qua state. Đọc hàm ghi trước khi tin rằng đặt một khoá là xong.

- **Comment cứu được một lần.** `state.py` có sẵn dòng *"LangGraph merge state chỉ giữ field
  có trong TypedDict"*. Thêm field vào state mà không khai báo thì nó bị loại giữa hai node,
  im lặng. Đây là loại comment đáng viết: nó nói một luật KHÔNG suy ra được từ mã xung quanh.

- **Bẫy khi viết test cho graph có seam inject.** `update_source_status` được gọi với
  `status` ở **vị trí** (`update_source_status(sid, "processing", progress=...)`) chứ không
  phải kwarg. Lambda giả `lambda sid, **kw` chết ngay node đầu, và triệu chứng hiện ra là
  "không có lần ghi capabilities nào" — trông như bản vá không chạy, thật ra là fixture
  sai. Khi test graph báo "không thấy gì xảy ra", **in `out["error"]` trước khi nghi mã**.

- **Trace một đường đi đầy đủ bắt được thứ mà quét theo lớp lỗi bỏ sót.** Năm vòng trước
  quét theo lớp (song song LLM, `str(None)`, file trùng, mã chết, cờ cấu hình) và không
  vòng nào chạm tới "xoá xong file vẫn còn". Hai cách quét bổ sung nhau, không thay nhau.

## 2026-08-29 - Audit vòng 5: phép quét phủ định phải có ca kiểm chứng, và test xanh phải chứng minh nó đo được gì

- **LẦN THỨ TƯ đo sai câu hỏi trong bốn vòng.** Vòng 1 kết luận "9 cờ chưa test nhánh
  không mặc định". Quét lại thì **4 trong 9 đã có test** — regex cũ chỉ khớp
  `monkeypatch.setenv("K", "v")` và mù hoàn toàn với `base_env(monkeypatch, HITL_ENABLED="0")`,
  đúng dạng bộ test dùng nhiều nhất. Chuỗi bốn lần:
  1. `BASE_URL` khớp bên trong `DATABASE_URL` (thiếu ranh giới từ).
  2. `cmp` báo 7 file y hệt là "khác toàn bộ" (line-ending).
  3. Đếm 9/128 khoá rồi gọi `ENV_SETUP.md` là bản sao rỗng (nó là tài liệu thao tác).
  4. Regex một dạng gán, bỏ sót dạng kwarg.

  **Luật từ đây:** trước khi tin một phép quét PHỦ ĐỊNH ("không có X", "0 người dùng",
  "chưa test"), tự tìm một **ví dụ dương tính đã biết** rồi kiểm phép quét có bắt được nó
  không. Không có ca kiểm chứng thì con số 0 là vô nghĩa. Phép quét dương tính (grep ra
  một danh sách) tự kiểm được bằng mắt; phép quét phủ định thì không.

- **Test xanh chưa chắc đo được gì.** Test `ENRICH_METADATA` của chính đợt này XANH ngay
  lần đầu, nhưng nó đọc `out["chunk_metadatas"]` — khoá KHÔNG tồn tại (khoá thật là
  `doc_meta`). Cả hai phía ra `{}`, và vế `or not m_bat` trong khẳng định nuốt trọn.
  Hai mùi cần nhớ:
  - `assert A != B or not A` — vế `or` biến test thành hằng đúng khi cả hai phía rỗng.
  - Khoá state đoán theo tên. Đối chiếu với mã (`grep` khoá đó trong graph) trước khi tin.

  Cách kiểm rẻ: làm test ĐỎ một lần có chủ ý (đổi giá trị mong đợi) xem nó có đỏ thật không.

- **`assert f(x) == f(x)` là hằng đúng, không phải test.** Bản đầu của
  `test_lc_flag_mot_nguon.py` có đúng dòng đó. Nếu không dựng được điều kiện thật thì viết
  **khẳng định CẤU TRÚC** trên mã nguồn (`inspect.getsource`) và nói rõ trong docstring vì
  sao chọn cấu trúc thay vì hành vi — thà thế còn hơn một dòng trông như test.

- **"Không có dòng import" KHÔNG kết luận được gói thừa.** `gunicorn`, `grpcio-tools`,
  `psycopg`, `psutil` đều sống mà không có import nào. `pip show` -> `Required-by` trả lời
  dứt điểm trong một lệnh, và nó cũng bác bỏ luôn kế hoạch "gỡ thử rồi chạy suite" mà
  chính tao viết ở vòng 3 — chọn phép đo nặng khi có phép đo nhẹ và chính xác hơn.

- **Trừu tượng dựng rồi bị bỏ qua: lần thứ BA.** `shared/config` có 4 trường `use_lc_*`
  với 0 người đọc, trong khi mã thật `os.getenv()` rải rác — đúng thứ docstring của file
  đó tuyên bố đã dẹp, và ví dụ trong docstring còn dùng chính trường không ai đọc. Trước
  đó: `paths.default_data_dir()` (0 caller) và `__meta__["embedding_dim"]` (ghi 6, đọc 0).
  **Luật:** thêm trường vào `config` thì CÙNG COMMIT phải có ít nhất một chỗ đọc nó.

- **Sửa cái lệch trên giấy, đừng tạo cái lệch thật.** `store._use_lc_vector_store()` default
  `"0"` khác `config` default `True` — cám dỗ là đổi `"0"` thành `"1"` cho "nhất quán".
  Nhưng `"0"` chính là đường LEGACY mà toàn bộ test retrieval đang chạy và là nơi guard dim
  của vòng 3 nằm. Cách đúng: **xoá bên không ai đọc**, giữ nguyên bên đang chạy.

- **Điều kiện tiên quyết của phép đo phải được KIỂM, không phải giả định.** Plan vòng 5 ghi
  "máy phải rảnh" mới đo được cổng LLM. Kiểm lúc chạy: `nvidia-smi` báo 5331/6141 MiB đã
  dùng còn `/api/ps` báo Ollama giữ **0** — tức tiến trình khác chiếm. Gần y hệt lần Study
  Map 487 giây (5378/6141 MiB). Không đo, không đoán, ghi lại điều kiện để đo sau. Một phép
  đo chạy sai điều kiện tệ hơn không đo: nó tạo ra một con số mà lần sau có người tin.

## 2026-08-28 - Audit vòng 4: tài liệu cũng là bề mặt tấn công, và "đo sai câu hỏi" là họ lỗi của tao

- **Tài liệu hướng dẫn thao tác phá huỷ phải bị soát như mã.** `BE/ENV_SETUP.md` chứa
  `Remove-Item -Recurse -Force` với `$base` hard-code trỏ sang **dự án KHÁC có thật trên
  máy**. Không test nào bắt được, không lint nào bắt được, và làm theo là mất dữ liệu ở
  chỗ khác. Luật: **không đường dẫn tuyệt đối trong tài liệu**, đặc biệt quanh `rm -rf` /
  `Remove-Item`; neo vào thư mục hiện tại.

- **Cùng một đường dẫn nhầm xuất hiện ở hai file khác nhau.** `MemVid_New/BE` vừa là
  `$base` trong ENV_SETUP vừa là `DATA_DIR` cũ trong `.env` (đã sửa 2026-08-24). Sửa một
  chỗ không diệt được nó. Khi tìm thấy một đường dẫn sai, grep TOÀN KHO đúng chuỗi đó.

- **"Đo sai câu hỏi" — lần thứ BA trong ba vòng, cùng một họ.**
  1. Vòng 1: `BASE_URL` khớp bên trong `DATABASE_URL` (thiếu ranh giới từ).
  2. Vòng 3: `cmp` báo 7 file y hệt là "khác toàn bộ" (line-ending, không phải nội dung).
  3. Vòng 4: đếm 9/128 khoá env rồi kết luận `ENV_SETUP.md` là bản sao rỗng — nhưng nó
     không định làm danh sách khoá, nó là tài liệu THAO TÁC.

  Cả ba lần công cụ đều trả lời đúng câu tao hỏi. Sai ở chỗ câu hỏi không đo thứ cần đo.
  **Trước khi đo, hỏi: thứ này định làm gì?** Rồi mới chọn phép đo.

- **May mà chưa rút gọn.** Nếu làm theo plan (rút `ENV_SETUP.md` thành một con trỏ) thì
  cái lệnh xoá nhầm dự án bị xoá đi cùng — không ai biết nó từng tồn tại, và bản sao của
  nó trong đầu người dùng vẫn còn. Đọc kỹ trước khi rút gọn: file "thừa" có thể đang giấu
  thứ duy nhất đáng tìm.

- **Tài liệu lệch thì SINH lại, đừng vá.** README có 54/72 đường dẫn sai và thiếu 56 route.
  Vá từng dòng tốn hơn viết lại, và bản vá tay sẽ lệch tiếp. Cây thư mục dừng ở **2 tầng**
  sinh từ `git ls-files`, bảng API sinh từ `grep @app.route` — và dán luôn lệnh sinh vào
  README để lần sau dựng lại trong một dòng. Cây 4 tầng gõ tay chính là thứ vừa lệch.

- **Tự kiểm bằng ĐÚNG phép đếm đã phát hiện lỗi.** Viết xong chạy lại script đếm:
  `cây 29 mục | sai 0`, `api: 80 endpoint | ma 0 | thiếu 0`. Không có con số này thì
  "đã cập nhật README" chỉ là lời hứa.

- **Luật `.gitignore` phải khớp tên THẬT trên đĩa.** `index_backup_*/` nhìn rất hợp lý và
  không khớp `_backup-20260824-173248/`. Viết luật xong thì `git check-ignore -v <đường dẫn
  thật>` để xác nhận.

- **Cấu trúc thư mục hoá ra không sai.** Câu hỏi ban đầu là "dọn cấu trúc thư mục chưa".
  Quét xong: `app/domains/` 20 package là kiến trúc thật, test đặt cạnh mã ở FE là quy ước
  hợp lệ. Sai là **rác lẫn trong đó** và **tài liệu mô tả nó**. Đừng tái cấu trúc thứ chỉ
  cần dọn.

## 2026-08-28 - Audit vòng 3: chọn MỘT chỗ để sửa, và tin công cụ đúng mức

- **"Không có guard" thường là "guard chỉ có ở một nửa".** Tao viết vào plan là index tài
  liệu không kiểm dim. Thực tế đường GHI có kiểm (`store._load_index` xoá index khi lệch);
  chỉ đường ĐỌC là hở. Phạm vi sai làm bản vá sai chỗ. Trước khi kết luận "thiếu X", hỏi
  riêng từng chiều: ghi có không, đọc có không.

- **Lỗi im lặng tệ nhất là lỗi có `except` bắt được nhưng message rỗng.** faiss ném
  `AssertionError` KHÔNG có nội dung khi dim lệch. Hai chỗ trong `hybrid.py` bắt rồi log
  `"legacy FAISS search failed: %s"` — ra một dòng cụt, rồi truy hồi âm thầm tụt về
  BM25-only. Có try/except + có log mà vẫn vô hình. Kiểm tra `str(exc)` có nội dung không,
  đừng cho rằng cứ bắt được là quan sát được.

- **Metadata ghi mà không ai đọc là mã chết trá hình.** `__meta__["embedding_dim"]` được
  ghi 6 chỗ trong `store.py`, đọc 0 chỗ. Nhìn vào thì tưởng hệ thống đang theo dõi dim.
  Grep CẢ HAI chiều (ghi và đọc) trước khi tin một khoá metadata đang làm việc gì đó.

- **Guard phải đặt ở chỗ có sẵn cache, không phải chỗ gần lỗi nhất.** Đặt trong
  `_load_faiss_index()` thì cả hai đường search dùng chung, và vì hàm đó cache theo
  `(mtime_ns, size)` nên guard chạy một lần mỗi khi index đổi. Đặt ở caller thì hai bản
  sao và chạy mỗi query — biến bản vá đúng thành hồi quy hot path. Đã viết hẳn một test
  đếm số lần `read_index` để khoá điều đó lại.

- **Bốn chỗ cùng một triệu chứng thì sửa một, không sửa bốn.** Thanh tiến trình đứng im ở
  4 job. Chọn `short_answer_grading` vì người học đang NGỒI CHỜ (khác `ingest` chạy nền) và
  vòng lặp đã có sẵn. `study_map` Relations là MỘT lời gọi LLM đơn — chỉ đổi được nhãn.
  Chia nhỏ một lời gọi LLM để thanh chạy mượt là làm đẹp bằng cách làm chậm.

- **Mẫu số của thanh tiến trình phải là thứ TỐN THỜI GIAN.** Đếm cả câu trắc nghiệm (chấm
  bằng so chuỗi, xong tức thì) vào mẫu số thì thanh nhảy vọt rồi đứng im — vẫn nói dối, chỉ
  là nói dối kiểu khác.

- **Tên hàm test giữ ASCII.** Dấu tiếng Việt trong tên test làm `tmp_path` của pytest chứa
  ký tự non-ASCII và `faiss.write_index` không mở được file:
  `could not open ... for writing: No such file or directory`. Docstring thì thoải mái.

- **Sửa nguồn gây hiểu sai, không chỉ sửa hiểu sai.** Kết luận sai về 7 file `.mdc` đến từ
  việc kho trộn CRLF/LF. Đính chính tài liệu là chưa đủ — thêm `.gitattributes` để lần sau
  công cụ không nói dối nữa. Nhưng KHÔNG renormalize toàn kho cùng lúc: diff ~470 file che
  mất mọi thay đổi mã khác.

## 2026-08-28 - Audit vòng 2: dọn mã. Bài học nằm ở chỗ "trùng nhau" chứ không ở chỗ "thừa"

- **Hai file trùng tên khác giá trị KHÔNG mặc nhiên là lỗi.** Tao đếm 12 khoá lệch giữa
  `.env.example` gốc và `BE/.env.example` rồi viết vào plan là "12 chỗ nói dối". Sai:
  11/12 là hai HỒ SƠ khác nhau (docker/prod vs dev), lệch là đúng. Chỉ 1 khoá là lỗi thật.
  Phân loại theo HỒ SƠ trước khi gọi cái gì là drift — nếu không thì bản vá "cho hai file
  giống nhau" sẽ phá cấu hình docker.

- **Lỗi thật thường nhỏ hơn và nằm sâu hơn con số thống kê.** Cái duy nhất sai
  (`SLM_MODEL`) truy ra được nguyên nhân gốc: `BE/.env.example` **lặp key hai lần**, dòng
  thứ hai chú thích "alias" nhưng gõ lại đúng tên cũ thay vì `SLM_MODEL_CHAT`. Vì vậy
  `SLM_MODEL_CHAT` chưa bao giờ tồn tại ở file THẮNG. Đây là toàn bộ cơ chế của triệu
  chứng "giá trị an toàn nằm ở file thua" mà vòng 1 chỉ mô tả được chứ chưa giải thích.

- **Comment không chặn được tái phát, test thì có.** `main.py:1255` đã có sẵn comment "một
  nguồn sự thật `_model_map` — hết stale default kiểu qwen3.5:9b hardcode". Comment đó viết
  xong, default vẫn quay lại, và lần quét này đếm được **12 chỗ** viết cứng. Muốn một luật
  sống thì phải có test quét mã, không phải một dòng chú thích.

- **Xoá mã chết làm lộ ra lời nói dối trong tài liệu.** `accept_attribute()` có docstring
  khẳng định một test đang khoá nó — test đó tồn tại và vẫn xanh, nhưng nó so trực tiếp
  `DocumentList.jsx` với `SUPPORTED_EXTENSIONS`, không gọi hàm đó lần nào. Đọc docstring mà
  không kiểm là cách hiểu sai ai đang bảo vệ cái gì.

- **Trừu tượng dựng rồi bỏ còn tệ hơn không dựng.** `shared/paths.default_data_dir()` sinh
  ra để gom đường dẫn về một chỗ; 0 caller, trong khi ba module tự viết lại đúng biểu thức
  đó tại chỗ. Người sau đọc `paths.py` sẽ tưởng đường dẫn đã được gom.

- **Sửa chỗ NÓI DỐI rẻ hơn dựng chức năng còn thiếu.** `ingest`/`query`/`grading` không ack
  cờ huỷ. Lựa chọn A: thêm điểm kiểm huỷ vào ingest graph (thêm node, đổi hình graph, rủi
  ro đụng test ingest) cho một nút bấm FE **chưa nối**. Lựa chọn B: route trả 409 và không
  bật cờ. B đúng vì lỗi thật là "API hứa thứ nó không làm được", không phải "thiếu tính
  năng huỷ". Dựng A là làm việc suy đoán rồi vẫn phải sửa B.

- **Đừng sửa gộp một lớp lỗi chỉ vì đếm được nhiều.** 81 chỗ `except Exception: pass`, sửa
  hết là hấp dẫn. Phân loại theo nội dung khối `try` cho thấy 24 chỗ là import dự phòng,
  5 chỗ là log/cache, và chỉ **3 chỗ** thật sự giấu mất dữ liệu. Cùng bài học loại C ở
  `progress` hôm nay: một triệu chứng, nhiều cách sửa khác nhau.

- **`git mv` là công cụ dọn thư mục, không phải viết lại.** 11 file `.md` ở
  `01_/03_/04_` chuyển vào `docs/` giữ nguyên nội dung; kiểm trước bằng grep toàn kho thấy
  0 chỗ viện dẫn đường dẫn cũ nên di chuyển an toàn.

## 2026-08-28 - Audit toàn dự án: quét theo LỚP LỖI, và đừng tin chính cái grep của mình

- **Quét theo lớp lỗi bắt được bản sao thứ ba; quét theo thư mục thì không.** Ba đợt sửa
  (mindmap 26/8, summary 27/8, studymap+quiz+progress 28/8) đều là CÙNG một khiếm khuyết
  nhân bản sang module anh em. Lấy đúng lớp lỗi đó đi quét cả repo thì tìm ra ngay bản sao
  thứ ba ở `memory/tree.py` — chỗ chưa ai báo lỗi vì nó chỉ nổ khi tài liệu đủ nhiều mục.

- **Test xanh không thấy lớp lỗi này.** Cả ba lần đều xanh 100% suốt thời gian lỗi tồn tại:
  test giả LLM (nên cổng LLM không bao giờ nghẽn) và chỉ chạy MỘT nhánh cấu hình. Coverage
  đếm theo SỐ CA, không theo NHÁNH CẤU HÌNH.

- **Regex `os.getenv("X")` bỏ sót biến đọc gián tiếp.** Quét biến chết bằng mẫu literal báo
  nhầm `AUTH_REQUIRE_SECRET` là chết — nó sống, đọc qua `_truthy(name)` ở
  `auth/tokens.py:33` và ném `RuntimeError` khi thiếu `AUTH_SECRET`. Suýt gỡ một control
  bảo mật đang chạy. Trước khi kết luận "biến chết", grep TÊN TRẦN chứ không grep lời gọi.

- **Khớp chuỗi con tạo báo động giả.** `BASE_URL` khớp bên trong `DATABASE_URL`. Dùng ranh
  giới từ (`\bX\b`) cho mọi so khớp tên biến.

- **Đừng in giá trị env ra terminal khi so sánh drift.** Một lệnh chẩn đoán đã echo cả
  `DATABASE_URL` kèm mật khẩu DB. So sánh bằng hash/`diff <(cut -d= -f1)` là đủ để biết
  khoá nào trôi — không cần thấy giá trị.

## 2026-08-28 - Sửa lan cùng một bẫy: quét bằng cách GỌI, không bằng cách đọc

- **Cùng một triệu chứng không có nghĩa là cùng một cách sửa.** Sáu chỗ vỡ đều ném
  `invalid input syntax for type uuid: "None"`, nhưng sửa giống nhau cả sáu là sai. Chỗ
  lọc ĐÃ có phạm vi tài liệu thì bỏ lọc chủ sở hữu là đúng; chỗ lọc theo TÀI KHOẢN mà bỏ
  lọc là trả số liệu của mọi user cho người gọi ẩn danh. Phân loại theo NGỮ CẢNH TRUY VẤN
  trước khi viết dòng sửa đầu tiên.

- **Quét bằng cách gọi thật, đừng quét bằng mắt.** `grep str(user_id)` ra 21 chỗ; gọi từng
  hàm với `None` cho biết đúng 6 chỗ vỡ và 15 chỗ đã có guard. Đọc mã 21 chỗ vừa lâu vừa
  dễ bỏ sót một `if user_id is not None` nằm cách đó vài dòng.

- **Thay chuỗi hàng loạt cắn cả vào chính hàm helper.** Sau khi thêm
  `_chu_so_huu(user_id)`, lệnh `s.replace("str(user_id)", "uid")` biến luôn
  `return str(user_id)` BÊN TRONG helper thành `return uid` — biến chưa tồn tại. Cú pháp
  vẫn hợp lệ nên không có lỗi lúc import; chỉ `NameError` khi chạy. Thay hàng loạt xong
  phải đọc lại đúng hàm vừa thêm.

- **Khẳng định số tuyệt đối trên tài nguyên DÙNG CHUNG là test nhấp nháy.** User ẩn danh
  dùng chung giữa mọi test chế độ mở, và `pytest-randomly` đổi thứ tự mỗi lần chạy. Mọi
  khẳng định về số lượng phải là ĐỘ LỆCH so với mốc đo ngay trước đó.

- **Test rò dữ liệu phải dựng dữ liệu của người khác thật.** Khẳng định "ẩn danh thấy 0
  tài liệu" trên DB rỗng thì luôn xanh kể cả khi bỏ lọc. Test đúng là: đo mốc ở chế độ mở
  → dựng nguyên một bộ tài liệu/quiz/attempt cho user CÓ đăng nhập → đo lại và bắt buộc
  bằng mốc cũ.

## 2026-08-27 - Audit Study Map: nhánh chưa test là nhánh vỡ

- **`str(None)` không phải NULL — nó là chuỗi bốn ký tự `"None"`.** Với cột
  `NOT NULL uuid`, Postgres không báo "thiếu giá trị" mà báo
  `invalid input syntax for type uuid: "None"`, nên thông báo lỗi chỉ về phía "dữ liệu
  hỏng" chứ không về phía "chưa xử lý người dùng ẩn danh". Chỗ nào nhận uid từ
  `_require_app_user()` cũng phải xử lý None TƯỜNG MINH: trả None là hành vi đúng theo
  tài liệu của hàm đó (chế độ mở), không phải trường hợp bất thường.

- **Test hết 8 ca của MỘT nhánh không nói gì về nhánh kia.** Cả 8 test Study Map đều mở
  đầu bằng `_protect(be, monkeypatch, owner)`. Coverage nhìn đẹp, mà toàn bộ chế độ mở
  chưa từng chạy một lần — và nó vỡ 100%. Khi một hàm có nhánh theo cờ cấu hình, đếm test
  theo NHÁNH CẤU HÌNH, đừng đếm theo số ca.

- **Chỗ vỡ đầu tiên không phải chỗ dễ thấy nhất.** `create_map` là chỗ trực giác nghĩ tới,
  nhưng `latest_completed` chạy TRƯỚC nó, ngay trong route khi tra cache — nên thực tế
  route trả 500 trước khi job kịp sinh ra. Đi lần theo thứ tự THỰC THI, đừng dừng ở lỗi
  đầu tiên tìm thấy trong mã.

- **Đo trước khi tin rằng tính năng hỏng.** Giả thuyết vào việc là "Study Map không sinh
  được". Chạy thật với uid hợp lệ thì nó XONG: 19 node, 7 cạnh, 37 chunk link. Bản vá
  mindmap hôm 26 (`7b` vừa VRAM, kẹp song song theo cổng LLM, progress kêu ngay) đã theo
  sang đây miễn phí vì `run_study_map_job` gọi chung `_get_mindmap_pipeline()`. Cái thật
  sự hỏng là một nhánh cấu hình khác hẳn với cái mình đoán.

- **Kiểm tra máy trước khi đổ cho mã.** 487 giây trông như hồi quy hiệu năng. Thật ra
  `ollama /api/ps` báo model 7b chỉ được cấp 0,19 GB VRAM, và `nvidia-smi` cho thấy một
  game Steam đang giữ 5,4/6,1 GiB ở 100%. Hai lệnh đó nên là bước ĐẦU của mọi lần điều
  tra "sao dạo này chậm", không phải bước cuối.

- **Sửa đúng phạm vi được hỏi, nhưng nói rõ chỗ còn lại.** `quiz/repository.py:25` và
  `attempts/repository.py:33,45` mắc y hệt lỗi `str(user_id)`. Chúng nằm ngay sau Study
  Map trong cùng luồng người dùng, nhưng là domain khác và người dùng không hỏi tới —
  ghi lại kèm file:dòng và cách sửa, không tự lặng lẽ mở rộng phạm vi.

## 2026-08-27 - Audit chức năng tóm tắt: pipeline anh em clone luôn cả lỗi

- **File nào ghi "clone shape của X" thì đi kiểm X trước.** `summarize.py` mở đầu bằng
  "Clone shape services/mindmap/pipeline/enrich.py — cùng các bài học". Nó clone thật:
  cùng cách kẹp `max_workers` từ env không qua cổng LLM, cùng chỗ đặt `progress_cb` sau
  submit, cùng model 14b lệch trong `BE/.env`. Sửa xong mindmap hôm 26 mà không grep sang
  summary là để nguyên ba lỗi y hệt sống thêm một ngày. Lần sau: vừa sửa một pipeline thì
  `grep -rn` ngay cái tên hàm/biến vừa sửa ra toàn repo, trước khi commit.

- **Đừng bắt hai biến env phải khớp tay nhau.** `SUMMARY_PARALLEL=2` và
  `MAX_CONCURRENT_LLM_CALLS=1` là một cấu hình TỰ MÂU THUẪN mà không chỗ nào phát hiện —
  hệ quả là mục thứ hai xếp hàng rồi chết vì timeout hàng đợi. Cách chặn không phải là
  viết tài liệu bảo người ta chỉnh cả hai, mà là **lấy trần từ chính cái cổng**:
  `min(muốn, inproc_slots())`. Một chỗ chỉnh, không cấu hình nào tự mâu thuẫn được nữa.

- **Song song danh nghĩa còn nói dối cả ngân sách timeout.**
  `budget = timeout_sec * ceil(n/max_workers)` tính theo số worker KHAI BÁO. Khi cổng ép
  chạy tuần tự, ngân sách nhỏ hơn thời gian thật cần → mục cuối bị đánh degraded dù chưa
  hề vượt timeout riêng của nó. Sửa đúng chỗ (`max_workers` phản ánh thực tế) thì ngân
  sách tự đúng theo. Nếu chỉ vá triệu chứng bằng cách nới `budget` thì lỗi gốc vẫn còn.

- **Test xanh hết mà tính năng vẫn hỏng — vì test giả LLM.** 132 test summary pass cả
  trước lẫn sau khi phát hiện lỗi. Cả ba lỗi đều nằm ở cấu hình runtime và ở tương tác với
  cổng LLM thật, thứ mà `monkeypatch ask_ai` không chạm tới. Bộ test đơn vị KHÔNG phải
  bằng chứng tính năng chạy được; phải có một lần chạy thật, có bấm giờ.

- **Đo trước khi kết luận "tính năng này hỏng".** Giả thuyết ban đầu của tao là
  `SUMMARY_PARALLEL=2` đang làm chết mục thứ hai như bên mindmap. Chạy thật thì nó KHÔNG
  chết: mục đầu chỉ mất 82s, dưới ngưỡng 180s. Lỗi có thật nhưng là bom hẹn giờ theo kích
  thước tài liệu, không phải lỗi đang nổ. Báo cáo phải nói đúng như vậy — nói nó "đang làm
  hỏng tóm tắt" là bịa cho khớp giả thuyết.

- **Bật một cờ tính năng lên phải ĐO, không suy luận.** `SUMMARY_FACTS` để tắt trông như
  di sản của một đợt rollout theo phase đã đi hết tới Phase 5, và study mode thiếu 4/7 mục
  vì nó. Suy luận hợp lý là "bật lên thì đầy đủ". Đo thật thì ngược: qwen2.5:7b chỉ trả
  được facts cho 1/3 mục, study block ra NGHÈO HƠN đường fallback, mà chậm hơn 45%. Sửa
  cái làm cho việc bật/tắt AN TOÀN (đưa cờ vào khoá cache), rồi để cờ nguyên trạng.

- **Model mặc định hard-code trong code là mìn.** `qwen2.5:14b` xuất hiện làm giá trị mặc
  định ở `llm_factory._model_map` (2 chỗ) và `summary_graph.assemble_node`. Hôm nay chúng
  không nổ vì cả 4 file env đều đặt biến. Nhưng một lần clone repo thiếu env là chạy thẳng
  vào model 9,95 GB trên card 6 GiB — đúng cái đã tốn của dự án này hai buổi. CHƯA sửa
  (đổi mặc định đụng cả chat/quiz), chỉ ghi lại ở đây.

## 2026-08-21 - Trang sơ đồ kiến thức (/app/study/map) + chạy app thật lần đầu

### Về việc dựng graph viewer

- **Cây thì dùng thư viện vẽ cây.** 43/44 quan hệ là cha-con thật → `react-d3-tree`,
  không phải `mind-elixir`. mind-elixir tự sở hữu canvas lẫn model node và không giữ
  field lạ (bài học 2026-07-16), trong khi trang này cần `node_id` ổn định để tra ngược
  chunk nguồn. Chọn thư viện theo HÌNH DẠNG dữ liệu, không theo "cái nào đã có sẵn".
- **`react-d3-tree` tô đen đặc mọi `<path>` mặc định.** Không đặt `fill: none` cho link
  thì nhánh gấp khúc thành mảng đen che hết chữ. Đây là mặc định của thư viện, không
  phải lỗi CSS của mình.
- **Nhãn đặt ngang tâm node sẽ bị chính đường nối gạch xuyên qua** khi
  `pathFunc="step"` + `orientation="horizontal"`: link chạy ngang đúng tầm tâm node. Đặt
  nhãn TRÊN node, cộng quầng `paintOrder: stroke` màu nền cho nhánh vẫn cắt qua.
- **Mở sẵn một tầng thì cú bấm phải làm HAI việc.** `initialDepth={1}` mà node chỉ
  `setSelected` là không nhánh nào bung ra được — phải gọi cả `toggleNode`. Đổi chế độ
  hiển thị mặc định luôn kéo theo đổi hợp đồng tương tác.
- **Lá và nhánh đã thu phải nhìn khác nhau**, nếu không người đọc tưởng cây chỉ có 7 node.

### Về chống vòng lặp trong cấu trúc cây

- **`seen` chặn lượt duyệt KHÔNG chặn dữ liệu.** Bản `buildMapTree` đầu dùng set `seen`
  khi walk, nên hàm không treo — nhưng cấu trúc TRẢ VỀ vẫn có vòng (b.children=[c],
  c.children=[b]) và react-d3-tree sẽ treo trình duyệt. Muốn cây không vòng thì phải gắn
  mỗi node ĐÚNG MỘT LẦN lúc dựng, kiểm `attached` ngay tại thời điểm gắn — không lọc
  trước rồi map (lọc chạy hết mảng trước khi nhánh đầu kịp hút node vào).
- Test bắt được đúng lỗi này trước khi lên trang. Logic mồ côi/vòng lặp là chỗ RẤT đáng
  viết test: hỏng thì ra trang trắng hoặc treo tab, không ra exception.

### Về chạy app thật

- **Chạy thật bắt được thứ test không bắt.** 696 test BE + 168 test FE đều xanh trong khi
  `/query` chết hoàn toàn vì môi trường, và FR-04 không có đường nào vào từ UI. Không test
  nào phát hiện được cả hai.
- **Script kiểm thử sai còn tốn thời gian hơn không có.** Hai vòng seed ra 0/10 điểm đều
  là lỗi script tao (đọc `correct_answer` từ API vốn cố tình không trả nó; gửi `answer_text`
  trong khi route đọc `user_answer`), không phải lỗi app. Đọc hợp đồng route TRƯỚC khi
  viết client, đừng suy tên trường.
- **Đừng đọc số liệu từ ảnh thu nhỏ.** Đọc "38" trong ảnh downscale 0.53x, thật ra là
  "80" — suýt báo một bug không tồn tại. Số liệu thì hỏi API, ảnh chỉ để xem bố cục.
- **Job chưa xong không phải job hỏng.** Poll study map 300s rồi kết luận "treo"; nó xong
  ở 335s. Chọn hạn chờ theo thời gian chạy thật đã đo, không theo cảm giác.


## 2026-08-21 - Phase 8 StudyMap: Frontend (6 trang /app/study)

### Bài học

- **Sản phẩm đã có bản sắc thị giác thì ĐỪNG dựng bản sắc thứ hai.** "Phòng đọc"
  (giấy dó + mực + con dấu son, Spectral/Inter/IBM Plex Mono) đã hoàn chỉnh. StudyMap là
  một GIAN khác của cùng toà nhà, không phải sản phẩm thứ hai - dùng nguyên token, chỉ
  thêm 2 lớp component thật sự thiếu.
- **Chữ ký mới phải mang thông tin, không phải trang trí.** `SealMeter`: mực đỏ dâng lên
  đúng bằng mastery score - hình vẽ CHÍNH LÀ con số. Con dấu son vốn đã là ngôn ngữ
  "provenance" của dự án, nên nó nối tiếp `cite-chip` chứ không cạnh tranh.
- **Số thứ tự chỉ được đánh khi thứ tự có nghĩa.** Review item đánh "Ưu tiên 1/2/3" vì
  đó là thứ tự ôn thật (mastery thấp trước); danh sách tài liệu thì không đánh số.
- **Màu không bao giờ là kênh thông tin duy nhất.** Đúng/sai/partial luôn kèm CHỮ; ô đáp
  án đổi cả viền lẫn nền; `StatusTag` là chữ có màu, không phải chấm màu.
- **`Number(null)` là 0 - và test bắt được.** `formatDuration(null)` trả "0 giây", tức
  bịa số liệu cho bài chưa nộp. Mọi hàm format nhận giá trị có thể null phải chặn null
  TRƯỚC khi ép kiểu.
- **Lưu nháp phải gộp lô, không bắn mỗi lần bấm.** Bấm nhanh 10 câu là 10 request chồng
  nhau và request về trễ ghi đè lựa chọn mới hơn. Debounce 600ms + FLUSH nốt lô đang treo
  ngay trước khi nộp, nếu không câu vừa chọn biến mất.
- **Dùng lại `createJobPoller`, đừng viết poller thứ hai.** Nó đã xử lý `interrupted`,
  404 job bị dọn, mất mạng kéo dài - ba thứ từng làm chip kẹt "đang tạo" vĩnh viễn
  (known-issues 2026-07-17). API mới trả `current_step` còn poller đọc `current_node` →
  ánh xạ MỘT dòng trong `studyApi` thay vì sửa poller hoặc chép bản mới.
- **Trang kết quả phải tự chờ chấm nền.** Bài có câu tự luận dừng ở `submitted` một lúc;
  không hỏi lại theo nhịp thì người học phải tự F5 mới thấy điểm.
- **404 không phải lúc nào cũng là lỗi.** Chưa có review plan thì `GET` trả 404 - trang
  hiển thị nút "Lập kế hoạch" chứ không phải thông báo lỗi đỏ.
- **"Chưa đo" khác "0 điểm" - kể cả trên UI.** Ô so sánh thiếu số liệu ghi chữ "chưa đo",
  không vẽ con dấu 0%. Vẽ 0% là nói người học đã làm và được 0.


## 2026-08-21 - Phase 7 StudyMap: Practice + Progress

Practice quiz sinh từ review item, so mastery trước/sau, ba endpoint tiến độ.

### Bài học

- **Thêm tham số vào job có sẵn, đừng chép job thứ hai.** Practice và quiz chẩn đoán khác
  đúng MỘT thứ: nguồn ngữ liệu (chunk từ review item so với chunk theo section). Chép
  `run_quiz_generation_job` ra bản thứ hai thì hai đường sinh quiz sẽ lệch nhau ngay lần
  sửa prompt kế tiếp. Thêm `chunk_ids` / `quiz_type` / `source_*` vào config là đủ.
- **"Chưa có số liệu" KHÁC "0 điểm".** Concept chỉ xuất hiện ở một phía của so sánh thì
  `delta` phải là `None`, không phải 0 - và không được đếm vào improved/declined. Gộp hai
  thứ đó lại là báo cáo sai tiến bộ, đúng thứ FR-12.7 dùng để đánh giá sản phẩm.
- **So sánh phải hẹp về đúng chủ đề đã luyện.** Practice quiz chỉ luyện một topic; so cả
  bài là so hai thứ khác nhau, và mọi concept không luyện sẽ hiện `delta=None` làm loãng
  kết quả. `compare_masteries(topics=[...])`.
- **Mastery tổng hợp lấy snapshot MỚI NHẤT, không cộng dồn.** `concept_masteries` là
  snapshot theo attempt (đặc tả 8.15). Cộng dồn earned/total qua nhiều attempt thì một bài
  tệ hồi đầu kéo điểm xuống mãi mãi dù người học đã nắm được - trái hẳn mục đích FR-12.4.
  Giữ thêm `first_mastery_score` + `improvement` để thấy tiến bộ.
- **Practice gộp mở-nháp-nộp làm một call, quiz chẩn đoán thì không.** Bài chẩn đoán dài,
  người học cần lưu nháp và đổi đáp án; bài luyện ngắn nên `POST /submit` làm hết. Nhưng
  vẫn đi qua đúng `attempts.repository` để lịch sử và thống kê thống nhất - khác API, không
  khác dữ liệu.
- **Quiz chẩn đoán vào route practice phải 404.** Hai luồng có ràng buộc khác nhau
  (`source_review_item_id` bắt buộc cho practice); để lọt là mời gọi trạng thái lai.
- **Một job route dùng chung tiết kiệm cả FE.** `/api/jobs/{id}` tra được mọi loại job nên
  FE chỉ cần một poller thay vì một cái cho mỗi tính năng - và theo bài học known-issues
  2026-07-17, càng ít poller thì càng ít chỗ quên cập nhật tập trạng thái terminal.
- **Lọc lại `document_id` khi nhận id chunk từ tầng trên.** `chunks_by_ids` vẫn ràng buộc
  theo tài liệu dù id đến từ review item của chính người dùng: một id lạc sang tài liệu
  khác thì không thể lọt vào ngữ liệu ra đề.


## 2026-08-20 - Phase 6 StudyMap: Gap Analysis + Review Plan

Tính mastery theo concept sau khi chấm, sinh review plan rule-based với LLM chỉ viết lời.

### Bài học

- **Rule quyết định NGUỒN, LLM chỉ viết lời** (PRD 17.2). `section_id` và `chunk_ids` của
  review item lấy từ chính câu người học làm sai; model chỉ viết `reason` +
  `review_tasks`. Cho model chọn mục tài liệu là cách chắc chắn nhất để sinh ra "gợi ý ôn
  phần không liên quan" — thứ FR-10 cấm.
- **Section của câu SAI, không phải của cả concept.** Concept có thể trải nhiều mục;
  người học chỉ cần đọc lại đúng chỗ mình hụt, không phải cả chương.
- **Câu chưa chấm được phải bị LOẠI khỏi mastery, không tính 0.** LLM bó tay không phải
  lỗi người học. Concept mà mọi câu đều chưa chấm thì không sinh bản ghi — `total_count > 0`
  là CHECK ở DB, tính 0/0 sẽ nổ.
- **`correct_count` và `earned_score` là hai thứ khác nhau.** `correct_count` đếm câu ĐÚNG
  HOÀN TOÀN để báo cáo; `earned_score` (partial = 0.5) mới là cơ sở tính mastery. Gộp lại
  thành một là mất thông tin, và sai công thức FR-09.9.
- **Snapshot theo attempt thì chạy lại phải GHI ĐÈ.** `concept_masteries` có UNIQUE
  `(attempt_id, concept_name)`; `analyze_attempt` xoá bản cũ của attempt rồi ghi lại. Chấm
  lại mà cộng dồn thì snapshot không còn là snapshot.
- **Phân tích chạy ngay sau khi chấm, và fail-open.** Bắt người dùng bấm thêm một nút để
  hệ thống tự tính là vô nghĩa. Nhưng điểm đã ghi xong rồi, nên lỗi phân tích chỉ được log
  chứ không được biến bài đã chấm thành hỏng. Route đọc mastery tính bù nếu thiếu.
- **LLM hỏng vẫn phải ra review plan.** `fallback_text` sinh `reason` + `review_tasks` từ
  số câu sai. Người học vừa làm bài xong mà nhận được trang trắng là hỏng sản phẩm, không
  phải hỏng model.
- **Patch chồng patch lại dính lần hai.** Test gọi `_fake_guide` hai lần trong một test:
  lần thứ hai đọc `review_mod.generate` thì bắt phải chính bản đã patch lần đầu, nên
  payload mới không bao giờ có tác dụng và test "force tạo lại" xanh giả. Giữ hàm gốc ở
  cấp module. Cùng lớp lỗi với `grade_short_answer` ở Phase 5 - dấu hiệu là test dựng lại
  cùng một helper nhiều lần trong một test.


## 2026-08-20 - Phase 5 StudyMap: Quiz Taking + Grading

Vòng đời attempt (mở → nháp → nộp → chấm), chấm khách quan đồng bộ, tự luận chấm nền.

### Bài học

- **Console Windows cp1252 giết tiến trình vì một dòng log tiếng Việt.** `print` có dấu
  ném `UnicodeEncodeError` và làm chết luôn luồng đang chạy. Docker/pytest dùng UTF-8 nên
  bẫy chỉ lộ khi chạy script trực tiếp - đúng lúc đang gỡ lỗi. Sửa MỘT chỗ:
  `shared/__init__.py` reconfigure stdout/stderr sang UTF-8 với `errors="replace"`, vì mọi
  module đều đi qua `shared.*`. Log xấu còn hơn tiến trình chết.
- **Mở quiz lần hai phải trả lại attempt đang dở.** Tạo attempt mới mỗi lần mở (đúng chữ
  FR-07.10) thì mỗi lần F5 đẻ một bài dở, và thống kê tiến bộ ở Phase 7 đếm toàn rác.
  `open_attempt` tìm `in_progress` trước, có thì trả lại.
- **Chấm hai đợt là mở lại race done-trước-result.** Bài có tự luận: cám dỗ là chấm trắc
  nghiệm ngay lúc nộp rồi vá phần tự luận sau. Làm thế thì có cửa sổ FE đọc trúng bảng
  điểm mới một nửa. Chấm CẢ attempt một lần, ghi một lần, trong một transaction.
- **Model không chấm được thì để trống, đừng cho 0.** `grade_short_answer` trả `None` khi
  JSON hỏng hoặc verdict lạ; câu đó giữ `verdict=NULL` và attempt vẫn `graded` để người
  học xem phần còn lại. Cho 0 oan tệ hơn nhiều so với chờ chấm lại.
- **`max_score` tính trên TỔNG số câu, không phải số câu đã chấm.** Bỏ trống 3 câu mà hiện
  100% thì con số vô nghĩa. Câu chưa chấm được cũng vẫn nằm ở mẫu số.
- **Chuẩn hoá đáp án phải dùng CHUNG với chỗ bắt câu trùng.** Người học bấm "Đúng" còn DB
  lưu "true" thì vẫn phải tính đúng. Tách `shared/text_norm.py` để AI Validation (bắt
  trùng) và Grading (so đáp án) dùng một hàm - hai bản riêng chắc chắn lệch nhau.
- **Kết quả chỉ lộ đáp án SAU khi nộp.** `/api/quizzes/results/{id}` trả 409 khi attempt
  còn `in_progress` - trả đáp án lúc đó là đưa bài giải cho người đang làm. Đây là chỗ
  duy nhất `include_answers=True`.
- **Sửa đáp án sau khi nộp phải 409, không phải 200 im lặng.** PATCH khi attempt không còn
  `in_progress` bị từ chối; nộp lần hai cũng 409 để không ghi đè `submitted_at` (làm sai
  `duration_seconds`).
- **Monkeypatch hàm có tham số inject thì phải pop tham số đó.** Test thay
  `grade_short_answer` bằng wrapper truyền `ask=...`, nhưng service đã truyền `ask=None`
  → "got multiple values for keyword". `kw.pop("ask", None)` trước khi gọi hàm gốc.
- **Kế hoạch bảo mở rộng `test_grading.py` - sai file.** File đó là CRAG retrieval
  grading (chấm độ liên quan của chunk), không liên quan chấm quiz. Trùng tên khái niệm
  không có nghĩa là trùng module; đọc file trước khi "mở rộng".


## 2026-08-20 - Phase 4 StudyMap: Quiz Generation + AI Validation

Sinh quiz chẩn đoán bằng LLM, 8 luật kiểm chất lượng FR-13, sổ cái job trong Postgres.

### Bài học

- **`đ` KHÔNG phân rã qua NFKD.** Chuẩn hoá tiếng Việt kiểu "NFKD rồi bỏ ký tự combining"
  biến "đúng" thành "ung" (U+0111 là chữ cái riêng, không phải d + dấu), nên đáp án
  true_false "Đúng" bị loại oan. Phải `replace("đ", "d")` TRƯỚC khi normalize. Bẫy này
  áp cho mọi chỗ so trùng không dấu, không riêng quiz.
- **Đừng loại câu hỏi vì trường trang trí.** Độ khó ghi "sieu kho", `section_id` lạ - đó
  là lỗi hình thức, chuẩn hoá được. Loại cả câu thì người dùng mất câu hỏi vốn dùng được.
  Chỉ loại khi câu **vô dụng cho người học** (thiếu đáp án/giải thích) hoặc **không kiểm
  chứng được từ tài liệu** (không có chunk nguồn).
- **Đưa nhãn ngắn cho model, đừng đưa UUID.** Chunk vào prompt là `c0`, `c1`; model trích
  lại nhãn nên nhãn lạ = bịa nguồn, thấy ngay. UUID vừa tốn token vừa dễ bị model chép
  sai một ký tự rồi trông y như thật.
- **Mặc định của cờ phải là bản an toàn.** `get_quiz(include_answers=False)` mặc định ẩn
  đáp án. Quên truyền cờ thì lộ đáp án (FR-06.12), nên cờ phải là thứ người gọi BẬT LÊN
  chứ không phải thứ họ tắt đi.
- **Validate config ở route, đừng để CHECK của DB bắt.** `difficulty`, `question_types`,
  `section_ids` kiểm ngay khi nhận request. Để DB bắt thì job đã tốn một lượt gọi LLM
  (hàng chục giây) rồi mới hỏng, mà lỗi trả ra là thông báo constraint không ai đọc được.
- **Sổ cái Postgres KHÔNG thay `jobs_store` SQLite.** `ai_validation_logs.job_id` là FK
  sang `jobs` nên phải có hàng thật trong Postgres. Nhưng `jobs_store` giữ progress từng %
  và **token buffer của chat** (ghi mỗi token) - đẩy thứ đó sang pooler ap-northeast-2 là
  tự sát về độ trễ. Giải: Postgres chỉ ghi 2 lần mỗi job (mở + đóng), `progress` để 0 và
  ghi rõ nó không phải nguồn sự thật.
- **Sổ kiểm toán hỏng không được làm hỏng job.** `ledger.open_job/close_job` nuốt lỗi và
  trả cờ; mở thất bại thì log validation vẫn ghi với `job_id=None` - FR-13.10 đòi bản ghi
  cho MỌI item bị loại, không kèm điều kiện.
- **Monkeypatch một hàm rồi gọi lại nó qua module là đệ quy vô hạn.** Test thay
  `gen.generate_questions` bằng lambda gọi `gen.generate_questions` - sau khi patch thì
  tên đó trỏ chính lambda. Phải giữ tham chiếu hàm gốc TRƯỚC khi patch.
- **Không dùng LangGraph cho luồng thẳng.** Kế hoạch ghi `quiz/graph.py` với LangGraph,
  nhưng luồng LoadContext-Generate-Validate-Persist là một mạch thẳng; graph tự ghi
  `status=done` lại dựng đúng race done-trước-result trong known-issues. Hàm thường,
  ~90 dòng, tự quản status - giống `run_study_map_job`.


## 2026-08-20 - Phase 3 StudyMap: Study Map + API tìm kiếm ngữ nghĩa

Adapter mindmap sang `knowledge_maps/nodes/edges/node_chunks`, 6 endpoint Study Map,
2 endpoint search dùng lại `HybridRetriever`.

### Bài học

- **Không chạy Study Map qua `MINDMAP_GRAPH` dù nó làm đúng các bước đó.** Graph tự ghi
  `status=done` kèm result là artifact mindmap; job Study Map phải trả `map_id`, nên đi
  qua graph là dựng lại đúng race "done trước result" trong known-issues 2026-07-06. Gọi
  thẳng `pipeline.skeleton/enrich/relations` (~40 dòng) và tự quản lý status: job chỉ
  `done` SAU khi map đã nằm trong DB.
- **Validate ràng buộc CHECK ở tầng app, đừng để DB bắt.** `ck_knowledge_nodes_not_self_parent`
  và `ck_knowledge_edges_no_self_loop` nếu để Postgres bắt thì cả transaction hỏng và
  người dùng chỉ thấy 500. `generator.build_graph` lọc sẵn: node không title bị bỏ
  (FR-04.6), node mồ côi / tự trỏ về root, edge self-loop và edge trỏ tới node lạ bị bỏ.
- **Map enum khác tập thì PHẢI có giá trị mặc định.** mindmap có 6 `REL_TYPES`, đặc tả chỉ
  cho 5 `relation_type`. Không map hết thì một `type` lạ làm vỡ CHECK giữa chừng. Bảng ánh
  xạ + `DEFAULT_RELATION_TYPE = "related"`; tương tự `kind` sang `node_type` mặc định
  `concept`.
- **Score bị vứt ở `_rrf_merge` — FR-05 cần nó.** `retrieve()` trả `list[RetrievedChunk]`,
  điểm RRF bị bỏ giữa chừng. Sửa bằng cách tách `retrieve_scored()` trả
  `list[(chunk, score)]` và `retrieve()` thành wrapper một dòng: chỉ 1 call site
  (`query_graph`) nên không phá gì, và không phải chép lại 60 dòng logic hybrid sang
  module search.
- **Score trả ra API phải gọi đúng tên nó là gì.** Điểm RRF (~0.03) không phải similarity
  0..1 như ví dụ trong đặc tả. Không chuẩn hoá giả thành 0..1 cho đẹp — trả raw và ghi rõ
  trong docstring là "chỉ so sánh được trong cùng một lần gọi".
- **Chunk có trong FAISS mà không có trong Postgres thì BỎ, không bịa.** Index dựng từ
  trước Phase 2 còn chunk chưa có hàng DB; trả `chunk_id` bịa còn tệ hơn trả thiếu.
- **Lọc quyền sở hữu bằng SQL, không lọc sau ở Python.** `lookup_by_embedding_ids` join
  `documents` và lọc `user_id` + `status != 'deleted'` ngay trong query (FR-05.5). Index
  FAISS dùng chung giữa các user, nên đây là chỗ duy nhất chặn được.
- **Xoá mềm là `status='deleted'`, KHÔNG có cột `deleted_at`.** Viết nhầm
  `Document.deleted_at.is_(None)` theo quán tính; bảng `documents` không có cột đó. Đọc
  lại model trước khi viết điều kiện lọc.
- **Mỗi lần tạo là một map mới, không ghi đè.** `questions.knowledge_node_id` và
  `review_plan_items.knowledge_node_id` trỏ vào node; ghi đè map cũ là mất dấu vết bài đã
  làm. `force=true` tạo map mới, không `force` thì trả map `completed` gần nhất.
- **Test viết theo trực giác về thứ tự thì sai.** Tôi kỳ vọng node ra theo `order` phẳng,
  thực tế `build_graph` duyệt DFS (con đứng ngay sau cha) — và đó mới là thứ tự đúng để
  insert FK. Tương tự, `validate_relations` bỏ cạnh chéo TRÙNG cạnh cây (cả chiều ngược),
  nên pipeline giả trong test phải nối hai node ANH EM, không phải cha-con.


## 2026-08-20 - Phase 2 StudyMap: documents/sections/chunks + Supabase Storage

Bỏ hẳn `index/source_registry.json`, chuyển nguồn sự thật về bảng `documents`;
ingest ghi `sections` + `document_chunks`; file gốc lên Supabase Storage; thêm 7
endpoint `/api/documents/*`.

### Bài học

- **Đổi tầng lưu trữ thì GIỮ chữ ký hàm, đừng sửa 20 call site.** `_load_source_registry`,
  `_update_source_status`, `_get_source_status*` được viết lại để đọc Postgres nhưng
  giữ nguyên tên + shape dict trả về. Diff gọn, và mọi test đang `monkeypatch`
  `_load_source_registry` vẫn chạy nguyên. Đổi tên hàm thì phải sửa cả chục file test.
- **Test dùng chung DB từ xa thì mất tính cô lập của tmp dir.** Registry cũ nằm trong
  `DATA_DIR` tạm nên mỗi phiên test bắt đầu sạch. Bảng `documents` dùng chung và tích
  luỹ, nên `_unique_display_filename` thấy "own.md" đã tồn tại từ lần chạy trước rồi đổi
  thành "own (4).md", làm test canonical stem sai. Fixture phải purge TRƯỚC và SAU phiên.
- **FK làm lộ id giả trong test.** `documents.user_id` có FK tới `users`; test cũ
  monkeypatch `_current_user_id` trả `"userA"` - id bịa - nên upload 500. Test phải tạo
  user thật. Đây là FK làm đúng việc của nó, không phải phiền toái.
- **Đừng để hai trường cùng mô tả một sự thật.** Bản đầu tôi lưu owner ở CẢ
  `documents.user_id` (FK, NOT NULL) lẫn `metadata_json.owner_user_id` (cho phép None ẩn
  danh) - hai nguồn sẽ drift. Sửa: một cột `user_id`, upload ẩn danh trỏ vào user hệ thống
  `anonymous@studymap.local`, tầng đọc quy đổi ngược thành None.
- **Supabase Storage từ chối key có khoảng trắng/ngoặc/dấu tiếng Việt** (`InvalidKey`).
  "Báo cáo tài chính 2025 (2).pdf" phải fold về ASCII an toàn. Tên hiển thị giữ nguyên ở
  `documents.title`; sanitize CHỈ áp cho khoá lưu trữ. Tiện thể chặn luôn path traversal.
- **Khoá API mới của Supabase (`sb_secret_...`) không phải JWT** - Storage trả
  `Invalid Compact JWS` nếu key sai. Bẫy thật lại là `BE/.env` vẫn giữ `CHANGE_ME_...`
  trong khi `.env` root đã có key thật: `load_project_env` ưu tiên `BE/.env`. Lần thứ hai
  trong một ngày dính cùng cái bẫy - mọi khoá Supabase giờ đồng bộ cả hai file.
- **Hot path đọc DB xa cần cache rất ngắn.** `owned_stems()` chạy mỗi request, trước đây
  đọc file local. Postgres ở ap-northeast-2 (~50-100ms) nên thêm cache 2s + xoá tường minh
  ở MỌI đường ghi. Không cache thì mỗi query cõng thêm một round trip.
- **Từ chối tái dùng `memory.tree._simple_section_group` cho bảng `sections`**: nó chia
  theo KÍCH THƯỚC với tiêu đề vị trí ("Section 1"). Review guide phải nói được "ôn lại mục
  2.3 Quy tắc hàm hợp" - tiêu đề vị trí làm gợi ý ôn tập vô nghĩa. Dùng heading thật; tài
  liệu không có heading thì MỘT section mặc định (đặc tả 3.3.7) trung thực hơn sáu tên rỗng.
- **Ghi DB trong ingest phải fail-open.** `_persist_sections_and_chunks` bọc try/except:
  FAISS đã ghi xong, chat vẫn chạy được; lỗi DB không được biến tài liệu đã index thành
  `failed`. Nhưng vẫn log `PersistDocument error` để không im lặng.


## 2026-08-20 — Phase 1 StudyMap: nền PostgreSQL trên Supabase

Dựng 19 bảng đặc tả bằng SQLAlchemy + Alembic, bật RLS deny-all, chuyển
`users_store` từ `users.sqlite` sang Postgres, thêm `POST /auth/refresh`.

### Bài học

- **Percent-encode mật khẩu trong DATABASE_URL, và encode ĐÚNG MỘT LẦN.** Mật khẩu
  có `#` để nguyên trong URL thì mọi thứ sau nó bị coi là fragment → URL cụt.
  Nhưng chạy script encode hai lần thì `%23` thành `%2523`, decode ra `%23` — DB
  báo `password authentication failed for user "postgres"` (Supabase pooler nuốt
  luôn phần tenant sau dấu chấm trong thông báo lỗi, càng dễ chẩn đoán nhầm là sai
  username). Script encode PHẢI idempotent: `unquote` tới khi ổn định rồi mới
  `quote` một lần. Bẫy nhân đôi: `.env` và `BE/.env` có thể lệch nhau, mà
  `load_project_env` ưu tiên `BE/.env` — sửa một file rồi test file kia là chẩn
  đoán mù.
- **`FORCE ROW LEVEL SECURITY` tự khoá chính mình.** BE kết nối bằng role `postgres`
  (owner bảng). `ENABLE` RLS + không policy = deny-all cho anon/publishable key,
  owner vẫn đọc được — đúng ý đồ. Thêm `FORCE` thì RLS áp cả owner → BE mất quyền
  đọc mọi bảng. Chỉ `ENABLE`, không `FORCE`, khi FE không gọi thẳng DB.
- **Vòng FK cần `use_alter=True`.** `quizzes → review_plan_items → review_plans →
  quiz_attempts → quizzes` là chu trình; không đánh dấu thì DDL không có thứ tự tạo
  bảng hợp lệ. Đặt `use_alter` trên hai FK của `quizzes` (`source_review_item_id`,
  `source_attempt_id`) để constraint tạo sau bằng ALTER.
- **Test schema phải chạy trên DB THẬT, không phải trên model.** CHECK khai trong
  model mà migration quên sinh thì test model-only vẫn xanh. `test_db_schema.py`
  insert dữ liệu sai và assert `IntegrityError` — bắt được cả trường hợp DB lệch model.
- **`pytest.mark.skipif` ở module level đọc env QUÁ SỚM.** Lúc pytest collect thì
  `app.main` chưa import nên `load_project_env()` chưa chạy → `DATABASE_URL` vắng →
  skip toàn bộ dù .env có. Đưa việc nạp env + `pytest.skip` vào fixture autouse.
- **Test ghi vào DB thật thì phải tự dọn.** Auth test tạo user mỗi lần chạy; không
  có fixture xoá `%@example.com` thì DB phình dần và test sau nhiễu test trước.
- `s.refresh()` sau `s.flush()` mới lấy được `created_at` do `server_default` sinh —
  không refresh thì cột đó là None trong dict trả về.


## 2026-08-20 — Phase 0 StudyMap: gỡ lớp lưu trữ QR/video

Bối cảnh: chuyển sang StudyMap AI (xem `00_Active_Plans/StudyMap AI - Migration Plan.md`).
Video QR không có trong đặc tả và đã là lưu trữ PHỤ từ trước (chunk_processor tự nuốt lỗi
ghi video, text chunk nằm ở FAISS + chunks.sqlite). Gỡ sạch: `video_utils.py`,
`chunk_processor.py`, 2 script rebuild-from-video, route `/videos/<name>`, `/rebuild-index`,
`/rebuild-status`, `/process-doc`, dep `qrcode[pil]` + `opencv-python-headless`.

### Bài học

- **Gỡ một lớp lưu trữ thì gỡ luôn cái nó đẻ ra.** QR giới hạn 2953 byte/frame là lý do DUY
  NHẤT của sub-chunk (`parent_id`/`sub_order`/`total_parts`/`is_subchunk`). Bỏ QR mà giữ
  sub-chunk là giữ 4 field chết + logic merge ở `input_collector` + mapping `chunk_index`
  vòng vèo ở `EmbedAndIndex`. Gỡ cả cụm thì node `ProcessChunks` không còn việc → xoá node,
  entry == chunk, heading và late-vector map thẳng theo index. Diff to hơn nhưng hệ thống nhỏ đi.
- **Định danh nghiệp vụ không được ký sinh vào tên file lưu trữ.** `meta["video"]` vừa là
  đường dẫn mp4 vừa là khoá nhận diện source: `delete_source_from_index`, `hybrid._norm_stem`,
  `memory/tree`, `input_collector`, `/list-indexed`, `/stats` đều fallback về nó. Đổi hết sang
  `source_stem` (canonical, ingest ghi sẵn) là fix đúng chỗ — nếu chỉ xoá file mp4 mà giữ khoá
  `video` thì mọi consumer vẫn phụ thuộc tên file của một lớp đã chết.
- **Giữ contract API dù đổi tầng lưu trữ.** `/list-indexed` vẫn trả key `video` (FE đọc
  `s.video_stem || s.video`) — chỉ đổi nguồn suy ra nó. Đổi tên field response chỉ vì tên
  xấu là tự tạo việc ở FE mà không được gì.
- **Bug ẩn lộ ra khi gỡ:** `chunk_index` được `chunk_processor` gắn vào entry nhưng
  `EmbedAndIndex` KHÔNG copy vào metadata index.json → `summary/pointers.py` đọc `chunk_index`
  luôn nhận None từ trước tới nay. Viết lại metadata thì thêm luôn `chunk_index: i`.
- **Nhánh `has_video` bỏ inline text để tiết kiệm chỗ là bẫy dữ liệu.** Chunk chỉ có
  `(video, frame_index)` mà không có `text` thì gỡ decode = mất text vĩnh viễn. Chốt xoá sạch
  dữ liệu cũ nên không cần backfill; nếu phải giữ dữ liệu thì PHẢI backfill decode trước khi gỡ.
- **Đo regression bằng baseline, không bằng cảm giác.** Suite này có 29 fail + 6 collection
  error pre-existing (`langchain_core.pydantic_v1` thiếu ở env local; auth env leak giữa test).
  Cách làm đúng: `git stash` → chạy suite → lưu danh sách fail → pop → chạy lại → `comm` hai
  danh sách. Kết quả Phase 0: 0 fail mới, 588 passed. Không có bước này thì 60 dòng FAILED
  trông như thảm hoạ do mình gây ra.
- **Test isolation đánh lừa:** `test_queue.py::test_stats_has_queue_block` fail 401 khi chạy
  RIÊNG file (env `AUTH_PROTECT_APP_APIS=true` từ `.env`), pass khi chạy cả suite. Xác nhận
  pre-existing bằng cách stash rồi chạy đúng file đó — đừng kết luận từ một lần chạy.


## 2026-07-18 — Optimization wave PR#1–PR#8/#9 lessons

Đợt tối ưu 8 PR (observability → SQLite reliability → FE delivery → LLM lanes →
warmup → ingest/index → retrieval hot-path → UX recovery). Toàn bộ merged,
smoke-verified trên stack `memvid_auth_smoke` rebuild từ code mới.

### Observability trước, tối ưu sau

- PR#1 đi đầu có chủ đích: timeline per-job, đếm LLM call, cache hit/miss metrics
  và smoke số đo thật PHẢI có trước khi tối ưu — không đo thì "tối ưu" là đoán.
- Metric per-process đánh lừa dưới nhiều gunicorn worker — phải mirror/aggregate
  (Redis INCRBY, `/stats["aggregate"]`); `llm_calls_local=0` trên worker này trong
  khi worker kia đếm là hành vi bình thường, đọc aggregate.
- Mọi instrumentation fail-open tuyệt đối: Redis chết thì đếm local vẫn chạy,
  đường sản phẩm không bao giờ hỏng vì đo đạc.

### SQLite/job reliability

- Retention + stuck-job sweep chỉ đụng status TERMINAL và phải idempotent;
  pending không bao giờ bị sweep (queue backlog chờ lâu là hợp lệ).
- `token_buffer` chỉ được xoá TRONG CÙNG UPDATE với terminal status + result
  (atomic — không bao giờ mất buffer trước khi result an toàn).
- `interrupted` là ngoại lệ: HITL/query-resume còn cần buffer → không xoá,
  để retention dọn record cũ.

### FE delivery

- `import * as Lucide` + lookup động giết tree-shaking → cả ~600 icon (~550KB)
  vào bundle chính. Registry tường minh + guard-test quét source là fix đúng.
- Lazy modal + manualChunks cắt 60% initial payload (374→148KB gzip) mà không
  đụng backend — quick win rẻ nhất của cả đợt.
- Streaming markdown re-parse TOÀN BỘ text mỗi token = O(n²); throttle flush
  (150ms) giữ preview mượt mà chi phí phẳng.

### LLM throughput

- Gateway lanes chặn batch chiếm hết slot; lane suy được từ `AskRequest.feature`
  CÓ SẴN — không cần proto change, mindmap-service ngoài process hưởng free.
- **Phát hiện kiến trúc quan trọng:** đường answer chính của `/query` (LC qa_chain
  → `get_llm` → ChatOllama trực tiếp) KHÔNG đi qua gateway — lanes chỉ bảo vệ
  gián tiếp qua hàng đợi Ollama. Đưa qa_chain qua gateway = PR tương lai.
- Single-flight follower ngủ chờ leader không được giữ admission slot; kế toán
  release phải qua MỘT cờ (`holds_admission`) — `threading.Semaphore` thường
  double-release là phình capacity VĨNH VIỄN, không có exception nào báo.

### Warmup + môi trường Docker

- Warmup phải lấy model từ chính `_model_map` runtime — default hardcode riêng
  ở warmup ("qwen3.5:9b") trôi khỏi config thật mà không test nào bắt.
- Bake SAI model vào image tệ hơn không bake: MiniLM ~90MB nằm chết trong image
  trong khi bge-m3 vẫn tải lúc boot. Model to (bge-m3 ~2.3GB) → HF cache volume,
  không nhét image.
- Trong container, `OLLAMA_HOST=http://localhost:11434` trỏ vào CHÍNH container
  → connection refused; compose stack phải dùng `http://host.docker.internal:11434`.
  Warmup fail-open che lỗi này khỏi health — phải đọc log `[warmup]` khi smoke.

### Ingest/index

- Full-dir backup mỗi append là chi phí lớn nhất của ingest mà KHÔNG có đường
  restore tự động — backup chỉ giữ cho thao tác phá huỷ (delete/rebuild),
  append dựa vào atomic write (tmp+replace) là đủ.
- Prefix-embedding legacy (embed lần 2 mỗi chunk vào index.json) không consumer
  thật nào đọc → gate flag OFF; kiểm consumer bằng grep TRƯỚC khi tin comment.

### Retrieval hot path

- Cache state đã load theo freshness key `(mtime_ns, size)` — mọi write path đều
  ghi lại file nên staleness window = 0, per-process là đủ.
- Writer PHẢI load fresh (mặc định), chỉ read-only path opt-in cache — writer
  mutate instance trước save, mutate bản cache query đang search là race.
- `chunk_id -> chunk` dict build một lần thay next()-scan O(n) mỗi hit —
  cùng kết quả, đo được bằng test equivalence.

### UX recovery + release readiness

- Regenerate phá huỷ phải confirm khi dirty; dirty state phải THREAD lên parent
  (`onDirtyChange`) — parent không tự biết viewer đang sửa dở.
- Retry phải dùng params ĐÃ CHỤP của lần chạy hỏng (ref), không phải selection
  hiện tại của UI — user đã đổi selection thì retry sai tài liệu.
- Stall UX: chỉ cảnh báo + Chờ tiếp/Huỷ, KHÔNG BAO GIỜ auto-cancel hay
  hard-timeout phía client (bài học cũ FE 180s bỏ cuộc giữa chừng vẫn đúng).
- Smoke checklist phải có bước "chứng minh container chạy code MỚI" (grep chuỗi
  đặc trưng commit trong container) — smoke này bắt được stack 11h stale thật;
  và cấm `down -v` mặc định để không mất hf_cache/data user.

## Summary v3 Phase 5 (2026-07-16): coverage judge — JUDGE-ONLY, flag-gated, cache key gồm chế độ coverage

- **Root cause / bối cảnh:** bản tóm tắt không có chẩn đoán chất lượng có cấu trúc cho nội dung
  thiếu (missing) / không được nguồn hậu thuẫn (unsupported) / mơ hồ (vague). Cần một tầng CHẤM
  điểm mà KHÔNG viết lại, KHÔNG auto-repair.
- **Thiết kế (đã làm):** cờ `SUMMARY_COVERAGE` (mặc định OFF). Module thuần
  `services/summary/pipeline/coverage.py`: `build_coverage_payload` (trích artifact source-backed:
  overview + section title/summary/key_points/facts + study.key_concepts — KHÔNG gửi raw chunk,
  KHÔNG gửi pointer/id để model không bịa trang/nguồn), `build_coverage_prompt` (luật JSON keys +
  "do not rewrite"), `sanitize_coverage` (list ép str + cap, vague ép bool, chỉ giữ COVERAGE_KEYS,
  non-dict→None), `judge_coverage(record, *, ask_fn, enabled)` (inject ask_fn → test được bằng fake
  LLM; nuốt MỌI lỗi/JSON hỏng → None). Adapter `LocalSummaryPipeline.coverage` resolve cờ + bọc
  ask_ai (threadpool+timeout, temp 0). Graph `assemble_node` gọi `getattr(pipeline,"coverage",None)`
  SAU dedupe_record, TRƯỚC persist — pipeline không có method thì bỏ qua (back-compat stub cũ).
- **Prevention / bài học:**
  1. Coverage đổi output khi bật → **PHẢI vào content_hash** (thêm param `coverage`), KHÔNG chỉ bump
     PIPELINE_VERSION. Bump v5→v6 vô hiệu cache cũ chung; nhưng cùng version, coverage ON vs OFF là
     HAI output khác nhau → nếu không hash cờ coverage, bản cache lúc OFF bị trả về khi bật ON
     (stale no-coverage). Cả route (`_summary_input_and_hash`) LẪN `collect_node` phải mirror cờ.
  2. Judge phải là JUDGE-ONLY tuyệt đối: 2 lớp guard (judge tự nuốt lỗi + graph bọc try) để judge
     lỗi KHÔNG BAO GIỜ chặn job tóm tắt. Test chứng minh: fake LLM raise / JSON hỏng → record vẫn
     done, chỉ thiếu key `coverage`.
  3. Inject `ask_fn` (không gọi thẳng ask_ai trong hàm judge) → test pure với fake LLM, không cần
     model/monkeypatch. Adapter mới lo model/timeout/threadpool.
  4. Coverage ADDITIVE: OFF → record omit key `coverage` byte-for-byte như cũ. Không đụng
     overview/sections/study — test chứng minh text không đổi sau judge.
- **Regression:** `test_summary_coverage.py` (17: sanitize valid/coerce/cap/vague/non-dict/unknown-
  keys/item-len, payload source-backed + no pointer leak, prompt JSON keys + no-rewrite, judge
  disabled/valid/malformed/raises/no-mutate), `test_summary_schema.py` (v6, content_hash gồm coverage,
  build_record omit/include coverage), `test_summary_graph.py` (skip khi None, include khi judge trả
  diag + overview/sections/study không đổi + persist atomic, judge failure không fail job). 107 non-route
  summary pass. KHÔNG đụng FE.

## Summary v3 Phase 4 (2026-07-16): dedup THUẦN sau assembly — khớp CHÍNH XÁC chuẩn hoá, không gộp mờ

- **Root cause / bối cảnh:** tóm tắt nhiều mục có thể lặp cùng fact/key_point (mục con nhắc lại mục
  cha; study gom facts các section). Cần tỉa lặp mà KHÔNG viết lại, KHÔNG bịa, KHÔNG mất fact duy nhất.
- **Thiết kế (đã làm):** module thuần `services/summary/pipeline/dedup.py` — `normalize_text` (lower +
  strip + gộp khoảng trắng + bỏ dấu câu nhẹ, GIỮ diacritics), `dedupe_strings` (khớp CHÍNH XÁC theo
  normalize; trùng → giữ bản DÀI hơn, bằng → giữ bản đầu; giữ thứ tự), `dedupe_facts/sections/study/
  record`. Gọi 1 chỗ: `summary_graph.assemble_node` SAU `build_record`, TRƯỚC persist (không node mới,
  không đổi cancel/error/done-atomic). Dedup: section.key_points + facts.*; study.* lists; self_check
  theo câu hỏi chuẩn hoá; recommended_review theo key `(chunk_id, section_title, reason)`. KHÔNG đụng
  summary/overview/chunk_refs/pointers.
- **Prevention / bài học:**
  1. Dedup văn bản người dùng thấy → CHỈ khớp CHÍNH XÁC bản chuẩn hoá (case/space/dấu câu). KHÔNG
     containment/fuzzy: "Đệ quy" là substring của "Đệ quy tuyến tính" nhưng KHÁC nghĩa — gộp = mất
     fact/gộp ý không liên quan. Bảo thủ thắng thông minh ở đây.
  2. GIỮ diacritics khi chuẩn hoá (đừng NFKD bỏ dấu): "bàn" ≠ "bán". Bỏ dấu = gộp nhầm homograph.
  3. Tie-break "giữ bản dài hơn" CHỈ kích hoạt khi normalize BẰNG nhau (khác dấu câu/hoa-thường);
     biến thể thêm TỪ mới normalize KHÁC → giữ cả hai (đúng: không mất chi tiết). (Test ban đầu sai kỳ
     vọng — tưởng "Đệ quy" gộp vào "Đệ quy: hàm gọi..." nhưng chúng normalize khác nên đều giữ.)
  4. Đổi NỘI DUNG output (dù thuần, deterministic) → bump PIPELINE_VERSION v4→v5, cache cũ chưa-dedup
     miss + tái sinh. schema_version GIỮ 2 (shape không đổi).
- **Regression:** `test_summary_dedup.py` (13: normalize, exact-dup, keep-longest, giữ thứ tự,
  conservative-không-gộp-na-ná, giữ-fact-thêm-từ, facts/sections/study/self_check/review dedup, pointer
  không mất, record null-safe), `test_summary_graph.py::test_dedup_removes_repeated_keypoints_and_facts`,
  `test_summary_schema.py` version v5. 85 non-route summary pass. KHÔNG đụng FE.

## Summary v3 Phase 3 (2026-07-16): study là trục `mode` (mục đích), KHÔNG phải length_mode (độ dài)

- **Root cause / bối cảnh:** "study/ôn tập" từng dễ bị mô hình hoá như một giá trị length_mode thứ 4.
  Sai: độ dài (short/medium/detailed) và mục đích (standard/study) là HAI trục độc lập — gộp thì mất
  tổ hợp short+study, medium+study...
- **Thiết kế (đã làm):** thêm trục `mode = standard|study` TRỰC GIAO length_mode. Thread qua route
  `/generate-summary` (thiếu→standard; sai→400 rõ ràng, KHÁC length_mode âm thầm rơi về medium) →
  content_hash (mode trong hash, standard/study khác cache) → job state → graph → record `mode` +
  block `study`. Block `study` DETERMINISTIC (0 LLM) `services/summary/pipeline/study.py::build_study`:
  gom facts (Phase 1) + pointers (Phase 2) các section → key_concepts/definitions/formulas/examples/
  common_mistakes + self_check (suy từ open_questions/important_terms, fallback key_points) +
  recommended_review (CHỈ từ pointer thật). FE: picker standard/study + render block study null-safe.
- **Prevention / bài học:**
  1. Phân biệt "độ dài" vs "mục đích/định dạng" = trục riêng. Đừng nhồi option mới vào enum sẵn có
     chỉ vì rẻ — mất tính tổ hợp + ngữ nghĩa lẫn lộn.
  2. mode SAI → 400 (người dùng gửi rác cần biết); length_mode sai → rơi default (độ dài chỉ là gợi ý).
     Hai policy validate khác nhau CÓ CHỦ ĐÍCH — ghi rõ.
  3. study block THUẦN từ facts/pointers đã có → 0 LLM, 0 bịa, test được. self_check suy từ facts
     (không hỏi model sinh câu ngoài tài liệu). recommended_review chỉ từ pointer thật (không bịa trang).
  4. mode ĐỘC LẬP cờ SUMMARY_FACTS: facts vắng (flag OFF) → study degrade an toàn (key_concepts/
     self_check fallback key_points, block facts rỗng, review vẫn có từ pointers). Không ép facts.
  5. Đổi shape output (thêm mode/study) → bump PIPELINE_VERSION v3→v4. schema_version GIỮ 2 (additive);
     record cũ thiếu mode → FE default standard, thiếu study → không render.
- **Regression:** `test_summary_study.py` (7: aggregate+dedupe, self_check open_q→terms→fallback,
  không bịa quá facts, review chỉ từ pointer thật, degrade rỗng), `test_summary_schema.py` (mode trong
  hash, build_record default/invalid/study/none, version v4), `test_summary_graph.py` (standard→no study,
  study→block từ facts+pointers). FE `summaryJob.test.js` (SUMMARY_MODES, normalize mode/study),
  `api.test.js` (generateSummary gửi mode). BE 72 non-route pass; FE 129 pass + build.
- **Lưu ý env:** `test_summary_routes.py` giờ 11 fail — TẤT CẢ là `401 UNAUTHORIZED` (test client không
  auth; AUTH_PROTECT bật). Pre-existing (baseline cũng 401), gồm cả test invalid-mode-400 (401 chặn
  trước khi tới handler). Không sửa auth env (ngoài phạm vi). Mock route đã cập nhật đúng chữ ký mới
  (`_summary_input_and_hash(sources, length_mode, mode)`, `_start_summary_job(..., length_mode, mode)`).

## Summary v3 Phase 2 (2026-07-16): source pointer suy DETERMINISTIC từ metadata chunk, KHÔNG từ LLM

- **Root cause / bối cảnh:** summary section chỉ có `chunk_refs` (id) — không đủ metadata để FE
  "quay lại đúng trang/mục" review. page/source/heading ĐÃ có ở ingest nhưng
  `collect_mindmap_input` DROP (chỉ giữ key/text/heading_path/chunk_keys).
- **Thiết kế (đã làm):** (1) `input_collector` propagate ADDITIVE `source_stem/source_id/page/
  chunk_index` per chunk (chỉ khi có; mindmap bỏ qua field lạ — guard test). (2) module thuần
  `services/summary/pipeline/pointers.py::build_pointers(mm_input, chunk_ids)` map id→pointer
  {chunk_id, source_id, source_stem, page, section_title, heading_path, chunk_index} — theo thứ tự
  chunk_ids, dedupe, BỎ id lạ (không bịa). (3) `attach_pointers` gắn `section["pointers"]` từ
  chunk_refs, gọi trong `summary_graph.assemble_node` TRƯỚC `sanitize_sections`. (4) schema
  `sanitize_pointers` chuẩn hoá (giữ POINTER_KEYS, cần chunk_id, dedupe, field lạ bỏ).
- **Prevention / bài học:**
  1. Metadata điều hướng nguồn (page/section) phải suy DETERMINISTIC từ chunk metadata, TUYỆT ĐỐI
     không nhờ LLM sinh (LLM bịa số trang/tên mục). Pointer 0 LLM, thuần, test được.
  2. `heading_path` trong mm_input là CHUỖI (' > ' join) — mindmap skeleton còn `.split(' > ')`.
     KHÔNG đổi sang list ở mm_input (vỡ mindmap); pointer tách list Ở TẦNG POINTER, giữ chuỗi ở mm.
  3. Field đi qua collector DÙNG CHUNG (mindmap+summary) → ADDITIVE, guard test "mindmap fields
     intact + build được" (bài học input_collector chung).
  4. Output shape đổi (thêm `pointers`) → vẫn **bump PIPELINE_VERSION** (v2→v3) dù pointers là suy
     diễn deterministic: cache cũ thiếu pointers phải miss + tái sinh. schema_version GIỮ 2 (additive).
  5. Pointer ĐỘC LẬP cờ SUMMARY_FACTS — suy từ chunk_refs, chạy cả summary chuẩn (facts OFF).
- **Regression:** `test_summary_pointers.py` (9: map metadata, section_title=mục cuối heading, sub-key→
  parent meta, missing→None, unknown id bỏ, dedupe giữ thứ tự, no-heading→None, attach per-section);
  `test_summary_schema.py` (sanitize_pointers keep/dedupe/drop-no-id, missing safe, non-list, sanitize_sections
  giữ pointers + chunk_refs không đổi, omit khi rỗng, version=v3); `test_mindmap_input_collector.py`
  (metadata additive + mindmap fields intact). 58 non-route summary + 14 mindmap pass.

## Summary v3 Phase 1 (2026-07-16): facts ledger là IR chuẩn, flag-gated, cache vô hiệu qua PIPELINE_VERSION

- **Root cause / bối cảnh:** tóm tắt v2 sinh `summary` thẳng từ chunk, KHÔNG có tầng trung gian có
  cấu trúc → khó suy ra study-mode/pointer/coverage sau này, và summary dễ trôi khỏi nội dung nguồn.
- **Thiết kế (đã làm):** thêm `facts` ledger per-section (7 key: key_points/definitions/formulas/
  examples/important_terms/common_mistakes/open_questions) sau cờ `SUMMARY_FACTS` (mặc định OFF).
  MỘT LLM call/section trả cả facts LẪN summary; prompt bắt "trích facts trước, viết summary CHỈ từ
  facts". `_summarize_one(..., with_facts=False, two_pass=False)` — `two_pass=True` raise
  NotImplementedError (seam tương lai, KHÔNG cài). `summarize_sections(with_facts=None)` resolve từ
  `get_settings().summary_facts`. Nguồn sự thật FACTS_KEYS + `sanitize_facts` ở `schema.py`, import
  vào summarize (DRY, một hành vi coerce/cap). `sanitize_sections` giữ facts khi có, BỎ key nếu rỗng.
- **Prevention / bài học:**
  1. Thêm field output ảnh hưởng cache → **bump `PIPELINE_VERSION`** (`summary_sections_v1`→`v2`);
     content_hash tự vô hiệu cache cũ, không migrate.
  2. Cờ tính năng OFF phải bảo toàn shape cũ BYTE-FOR-BYTE (trừ version): section không facts → KHÔNG
     có key `facts` (không sinh key rỗng). Test `test_with_facts_false_omits_facts_and_keeps_old_shape`.
  3. facts là free-text → chỉ coerce str + strip + drop-empty + cap (MAX_FACT_ITEMS), KHÔNG lọc theo
     allowed_set như `chunk_keys` (id). `chunk_keys` vẫn lọc id thật (chống bịa, bài học enrich).
  4. Lỗi LLM/degraded → KHÔNG bịa facts (section giữ skeleton, không key facts). Trung thực degraded.
- **Regression:** `test_summary_schema.py` (version bump, sanitize_facts coerce/drop/cap, sanitize_sections
  giữ/bỏ facts, build_record pass-through), `test_summary_summarize.py` (parse 7 key, coerce, hallucinated
  chunk_keys lọc, retry-once, degraded không bịa, two_pass raise, prompt chứa 7 key + length rule).
  44 passed (schema/summarize/sections/synthesize/graph-THẬT/store).
- **Lưu ý env:** `test_summary_routes.py` có 8 fail TỪ TRƯỚC (xác nhận bằng stash: fail y hệt trên
  origin/main sạch) — do redis/ollama warmup trong route test, KHÔNG liên quan facts.

## Container mind-elixir (2026-07-16): `absolute inset-0` bị chính thư viện ghi đè → canvas sụp chiều cao

- **Bối cảnh:** phần tử truyền vào `new MindElixir({ el })` trong `MindElixirView.jsx` mang class
  Tailwind `absolute inset-0`. mind-elixir constructor set `el.style.position = "relative"` INLINE
  (verified dist: `C.style.position = "relative"` với `C = this.el`). Inline THẮNG class → `absolute`
  vô hiệu, `inset-0` không còn tác dụng (inset chỉ áp cho positioned-absolute/fixed). `el` rơi về
  normal-flow không chiều cao rõ ràng.
- **Root cause (đo trực tiếp qua Playwright A/B trên bundle thật):** `.map-container{height:100%}`
  (CSS của mind-elixir) resolve theo chiều cao của `el`; `el` sụp về chiều cao NỘI DUNG → cả canvas
  sụp. Đo: `el`/`.map-container`/`me-nodes` = **363px** trong slot **800px** (khớp triệu chứng báo
  cáo ~307/747). Hệ quả: vùng dưới là dead space (kéo/click không ăn), `scaleFit()` tính theo container
  nhỏ nên "Vừa khung" căn sai khung nhìn.
- **Cách xử lý:** `el` sang normal-flow lấp đầy cha đã-định-cỡ: wrapper giữ `relative flex-1 min-h-0
  overflow-hidden`, ref target đổi `absolute inset-0` → `h-full w-full min-h-0`; thêm backstop CSS
  `.me-container{ width:100%; height:100%; min-height:0 }` (không phụ thuộc Tailwind class sống sót
  qua purge). Sau fix đo lại: `el`/`.map-container` = **800px** = slot, `elementFromPoint` ở đáy =
  `.map-container` (live canvas, hết dead space). Không đụng pan/zoom (unchanged PR #8).
- **Prevention:**
  1. Phần tử giao cho thư viện render (mind-elixir, và mọi lib tự set inline style) → ĐỪNG dựa vào
     positioning class (`absolute inset-0`) mà lib có thể ghi đè bằng inline `position`. Cho nó
     normal-flow `w/h-full` dưới một cha đã định-cỡ, hoặc set width/height 100% trực tiếp.
  2. Verify layout bằng SỐ ĐO thật (Playwright đo `getBoundingClientRect` A/B before/after trên
     CHÍNH bundle đã build + lib thật), đừng tin "build xanh" — cùng họ bài học mind-elixir/style.
  3. `elementFromPoint(x, đáy)` là cách rẻ + trung thực để chứng minh "hết dead space" mà không phải
     tổng hợp sự kiện pointer (pan của mind-elixir bám pointer-capture, khó tái tạo bằng synthetic
     event ngoài app thật → dùng làm tín hiệu phụ, đừng gate).

## Viewport sơ đồ (2026-07-15): pan/zoom ĐÃ CÓ SẴN — thiếu là chrome, không phải tính năng

- **Bối cảnh:** user báo "sơ đồ lớn khó di chuyển". Đọc `node_modules/mind-elixir/dist/MindElixir.js`
  TRƯỚC khi viết code: thư viện đã tự lo TOÀN BỘ pan/zoom — wheel = pan, shift+wheel = pan ngang,
  ctrl/cmd+wheel = zoom bám con trỏ, kéo-trái nền = pan (nhờ `mouseSelectionButton: 2` viewer đã set),
  touch/pointer pan, Space+kéo, và cả keymap `Ctrl/Cmd + =/-/0`. Không thiếu một gesture nào.
  Thiếu là **khả năng khám phá**: không có readout, không fit, không reset, nền không có con trỏ grab
  (thư viện chỉ đặt grab khi `.space-pressed`), dòng gợi ý "kéo nền" lại bị `display:none` dưới 640px —
  tức là ẩn đúng chỗ cảm ứng cần nhất. Viết pan/zoom custom sẽ là đập đi làm lại thứ đã chạy tốt,
  và còn phải đánh nhau với chính transform thư viện ghi lên `.map-canvas`.
- **Bug thật tìm ra khi đọc dist (không phải từ report):** `zoomBy` cũ kẹp `Math.min(2, Math.max(0.4, …))`
  trong khi mặc định thư viện là `scaleMin = 0.2` / `scaleMax = 1.4`, VÀ guard trong `scale()` là
  **REJECT chứ không phải clamp**: `if (e < this.scaleMin && e < this.scaleVal || e > this.scaleMax && e > this.scaleVal) return`.
  ⇒ Nút "Phóng to" **chết im lặng ở 1.4** (bấm tiếp không làm gì, không lỗi, không log). Sửa: đọc
  `mind.scaleMin`/`mind.scaleMax` từ CHÍNH instance rồi kẹp trước khi gọi — scale() luôn nhận.
- **Prevention:**
  1. Trước khi xây tính năng viewport/tương tác trên một thư viện render: **grep dist của nó** tìm
     `wheel`/`scale`/`move`/keymap handler. Ở đây `scaleFit()`, bus event `scale`, `scaleMin/Max` đều
     có sẵn và không hề dùng — build custom là thêm nợ, không thêm giá trị.
  2. Hằng số giới hạn của thư viện phải ĐỌC TỪ INSTANCE, đừng hardcode ở FE. Hardcode lệch với thật =
     control chết im lặng (loại lỗi không có exception, không test nào bắt, chỉ user thấy).
  3. Đọc kỹ guard là *reject* hay *clamp*. Reject + giá trị ngoài range = no-op câm; clamp thì tự sửa.
  4. `scaleFit()` gọi `Ce(this, !0)` — tham số `true` ÉP nhánh căn-theo-nodes **bất kể** option
     `alignment`. Nên KHÔNG cần truyền `alignment: "nodes"` (doc thư viện gợi ý "better with") →
     tránh được rủi ro đổi `transformOrigin` của `toCenter()` mặc định. Đọc code thắng đọc doc.
  5. `toCenter()` GIỮ NGUYÊN `scaleVal` (`pn` vẽ lại transform với `scale(${this.scaleVal})`) → "đặt lại
     khung nhìn" phải gọi CẢ `scale(1)` LẪN `toCenter()`; chỉ một cái là nửa vời.
- **Regression:** `FE/src/utils/mindmapViewport.test.js` (17 test, THUẦN — không import React/mind-elixir,
  chạy được ở env `node` mặc định vì repo chưa có jsdom). Cover: clamp min/max, `nextScale` kẹp trần/sàn,
  `formatZoom` làm tròn, keymap `+ = - _ 0 f/F`, null khi đang gõ, null khi có ctrl/meta/alt
  (nhường keymap `Ctrl/Cmd +/-/0` sẵn có của thư viện — kiểm tra bảng keymap trong dist trước khi
  bind phím mới, đừng đoán). Suite FE: 104 passed (19 file).
- **Guard non-finite (không phải phòng xa vu vơ):** `scaleFit()` tính
  `this.nodes.offsetHeight / this.container.offsetHeight` — container ẩn/chưa layout cho `0/0 = NaN` →
  `scaleVal = NaN` → `transform: scale(NaN)` vỡ map + readout in "NaN%". `clampScale`/`formatZoom` chặn
  tại tầng thuần.
- **CSS:** đặc tả cố ý — `.me-container{cursor:grab}` = (0,1,0) THUA `.map-container me-parent{cursor:pointer}`
  = (0,1,1) của thư viện nên node giữ pointer, chỉ nền grab; thêm `me-parent:active` (0,2,1) để bấm node
  không nháy grabbing. Verify rule vào bundle bằng `grep` `dist/assets/*.css` (đúng bài học
  "đừng tin build xanh" của mind-elixir/style) — lưu ý grep class arbitrary Tailwind phải tính ký tự
  escape (`min-w-\[46px\]`), grep thô sẽ tưởng nhầm là bị rớt.

## Summary v2 (2026-07-06): thay pipeline 6-technique bằng section-first mirror mindmap

- **Bối cảnh:** tóm tắt cũ (`summarize_advanced.py` FROST/CoD/DANCER/extract/fact-check)
  sync (block request doc dài), không cache, không citation, lưu JSON, không dùng heading
  từ ingest. Thay HẲN (đã xóa file + endpoint `/summarize-documents`, `/summarize-file`,
  `POST /summaries`) bằng pipeline section-first — spec `docs/SUMMARY_V2_SPEC.md`.
- **Thiết kế:** copy nguyên pattern mindmap đã trưởng thành thay vì phát minh mới:
  `services/summary/pipeline/` (schema/sections/summarize/synthesize) import trực tiếp
  `skeleton.py`/`outline.py` của mindmap (plain Python, monolith); `summary_graph.py`
  5 node clone mindmap_graph (guard/cancel/done-atomic-với-result); store sqlite +
  `content_hash` (CÓ length_mode trong hash — đổi độ dài = record khác);
  FE generalize `createMindmapPoller` → `jobPoller.js` + `makeActiveJobStore` —
  wrapper mindmap giữ nguyên API, test cũ pass không sửa.
- **Bài học:** feature mới cùng shape (job nền dài + LLM + cache + poll) → generalize
  hạ tầng CŨ thành module chung với wrapper backward-compatible, đừng copy-paste body.
  Toàn bộ ràng buộc playbook (done atomic, degraded honest, no FE hard-timeout,
  cache-hit không job_id, chunk_refs lọc id thật) được thừa hưởng miễn phí từ template.
- **Regression:** `test_summary_{schema,sections,summarize,synthesize,graph,store,routes}.py`
  (38 test, graph THẬT + route contract cache-hit-no-job_id + old endpoint 404);
  FE `summaryJob.test.js`/`activeJob.test.js`. Suite: BE 289 passed, FE 43 passed.
- **Lưu ý vận hành:** đổi prompt/logic summary → bump `PIPELINE_VERSION`
  (`services/summary/pipeline/schema.py`). `summaries.json` cũ migrate 1 lần khi startup
  → `.migrated`; record legacy render qua `summary_md` fallback trong SummaryModal.

## Cache 3 tầng (Redis): bucket-key encode mọi điều kiện match = chống poisoning theo cấu trúc

- **Bối cảnh (2026-07-06):** thêm semantic response cache + retrieval cache (Redis, fail-open)
  cho pipeline query — spec đầy đủ `docs/SEMANTIC_CACHE_SPEC.md`, module
  `app/domains/cache/llm_cache.py` + `app/clients/redis_client.py`. Điểm cắm: L2 trong
  `main._get_cached_query`/`_set_cached_query` (graph không đổi cho Tier 2, thừa hưởng guard
  history/processing/empty-answer sẵn có) + wrap `_do_hybrid_retrieve` cho Tier 3.
- **Bài học thiết kế:**
  1. Semantic cache KHÔNG so cosine tự do — bucket key sha256(namespace|env|PROMPT_VERSION|
     embedding model|LATE_CHUNKING|index_version|sources|language|category|use_memory_tree);
     chỉ so cosine TRONG bucket. Khác điều kiện = khác bucket = không thể false-hit chéo.
     Đây là dạng tổng quát của bài học "cache key phải hash MỌI input ảnh hưởng output"
     (mindmap content_hash).
  2. index_version = `os.stat(index.json).st_mtime_ns-size` — KHÔNG import store (kéo
     faiss/langchain), KHÔNG đọc nội dung file (nặng). `_save_meta` atomic-replace đảm bảo
     mtime đổi mỗi ingest/delete → mọi cache liên quan tài liệu tự vô hiệu, không cần event bus.
  3. Fail-open phải có "cửa sổ unavailable" (60s) — không thì Redis chết = mỗi request ăn
     0.5s timeout. `mark_unavailable()` khi op lỗi giữa chừng, không chỉ lúc connect.
  4. Risk-classifier deny-regex (personal/realtime) chạy TRƯỚC khi ghi cache. Regex bảo thủ
     có false-positive chấp nhận được (deny nhầm = chỉ mất 1 cơ hội cache) — test semantic
     phải dùng câu hỏi trung tính, đừng dùng câu chứa "password"/"giá"/"hôm nay".
  5. Threshold có sàn cứng 0.80 (clamp + warning; override phải bật cờ riêng) — hạ threshold
     để tăng hit-rate là công thức cache poisoning.
- **Regression:** `tests/test_llm_cache.py` (14 case: exact/semantic hit, bucket miss,
  index_version miss, expired+SREM, fail-open window, floor clamp, risk deny, retrieval
  round-trip, real-graph history bypass). Đổi system prompt qa_chain → bump
  `llm_cache.PROMPT_VERSION`; đổi format `_make_query_cache_key` → sửa
  `llm_cache._parse_cache_key` (lệch = miss im lặng, hướng fail-safe).

## Thư viện render bằng CSS riêng (mind-elixir): import style là PHẦN CỦA API, không phải trang trí

- **Root cause (2026-07-05):** mind-elixir v5 layout hoàn toàn bằng `dist/MindElixir.css`
  (custom elements `me-nodes`/`me-tpc` mặc định inline). Viewer mới (thay ReactFlow) chỉ
  import JS, không import CSS → sơ đồ vỡ hoàn toàn ở CẢ viewer lẫn PNG export, mà build/test
  vẫn xanh (không lớp nào kiểm "CSS có vào bundle"). Kèm 2 bẫy cùng họ: theme override chỉ
  set 4/22 cssVar (var thiếu = declaration invalid vì CSS không có fallback), và snapdom chụp
  `mind.nodes` tách khỏi `.map-canvas` làm descendant selector không match trong clone.
- **Prevention:**
  1. Thêm thư viện render mới → đọc package.json exports tìm `"./style"`; smoke DOM thật
     (mở viewer nhìn bằng mắt/screenshot) chứ đừng tin build xanh.
  2. Override theme → set đủ TOÀN BỘ bộ var thư viện tiêu thụ; guard bằng test liệt kê
     (`FE/src/components/mindmap/theme.test.js`) để version sau thêm var là test đỏ.
  3. snapdom/html2canvas: target chụp phải CHỨA mọi tổ tiên mà CSS selector cần
     (`.map-canvas me-nodes{...}` → chụp `.map-canvas`, không chụp `me-nodes`). Thêm `scale: 2`.
- **Chẩn đoán nhanh loại lỗi này:** mọi text dồn 1 dòng + element không có kích thước
  = layout CSS không được nạp, đừng đi tìm bug data/adapter.

## Text hiển thị cho user phải đi qua MỘT đường render, không phải `<p>{raw}</p>`

- **Root cause (2026-07-05):** chunk text lưu sqlite là markdown mammoth thô (`__bold__`,
  `\(escape\)`). ChatArea render qua react-markdown nên đẹp; 2 surface bằng chứng
  (EvidenceDrawer, lề bằng chứng SidebarRight) lại `<p>{text}</p>` raw → user thấy
  `__Triển khai...\(IDS/IPS\)__`. Cùng một loại data, hai số phận — vì mỗi chỗ tự quyết
  cách hiển thị.
- **Prevention:**
  1. Data có thể chứa markup → dùng chung MỘT component render (`ui/Markdown.jsx::MdSnippet`
     cho trích đoạn; ChatArea giữ map riêng vì có citation-chip). Chỗ mới hiển thị chunk/note
     → dùng lại MdSnippet, đừng tự `<p>`.
  2. Escape-cleanup 2 phía phải MIRROR nhau và ghi chú chéo: BE `clean.py::unescape_mammoth`
     (data mới, tận gốc) ↔ FE `evidence.js::unescapeMd` (data cũ đã lưu). Đổi set ký tự một
     bên phải đổi bên kia.
  3. Set unescape phải BẢO THỦ (chỉ punctuation `. ( ) ! ? , : ; … " '`) — unescape `\# \* \- \[`
     là tự tạo heading/list/link markdown giả từ text vốn được escape có chủ đích.

## Cấu trúc mindmap đến từ INGEST, không phải từ pipeline mindmap

- **Root cause (2026-07-05):** map nông không phải lỗi skeleton/enrich — tài liệu docx không
  mang heading nào tới pipeline (mammoth cần Word Heading styles; sinh viên dùng bold/số tay).
  Sửa prompt/pipeline bao nhiêu cũng không thêm được chiều sâu mà nguồn không mang theo.
  Fix đúng tầng: promote heading heuristic ở `clean.py` (ingest) + map heading qua
  `chunk_index` sống sót sub-split + LLM outline fallback CHỈ khi deterministic bó tay.
- **Prevention:**
  1. Chẩn đoán "output nghèo" → truy NGƯỢC pipeline tới tận nguồn dữ liệu (chunk metadata
     thật trong index.json) trước khi sửa prompt/LLM.
  2. Metadata dẫn xuất đi kèm chunk (heading, span, page) phải map qua ID/index bám theo
     entry (như `chunk_index`), KHÔNG qua alignment `len(a)==len(b)` — mọi bước sub-split/
    lọc sẽ phá alignment và rớt metadata im lặng.
  3. Cache key phải hash MỌI input ảnh hưởng output (cả metadata), không chỉ text — không thì
     fix ingest xong cache vẫn trả kết quả cũ và tưởng fix hỏng. `generator.skeleton_method`
     được persist để chẩn đoán nhanh record đã lưu sinh từ đường nào.
  4. Degraded phải TRUNG THỰC: mọi nhánh no-op (SKIP_MODEL_LOAD, LLM lỗi, outline fail) phải
     khai `degraded/missing`, đừng trả kết quả thiếu như bản hoàn chỉnh.

## Xoá source trên FAISS: LangChain dùng docstore id, legacy raw-FAISS dùng `chunk_id`

- **Root cause:** Hai backend lưu id khác nhau. LangChain FAISS giữ vector theo `docstore_id`
  nội bộ (uuid trong `docstore._dict`), nên `FAISS.delete(ids=...)` KHÔNG nhận trực tiếp
  `chunk_id`. Legacy raw-FAISS (`IndexIDMap`) thì id trong index chính là `chunk_id`.
- **Prevention:**
  1. Nhánh LangChain phải map `chunk_id -> docstore_id` từ metadata trước khi delete; không
     được giả định `chunk_id` là key xoá dùng chung cho cả hai backend.
  2. Mọi lỗi delete-by-id phải rơi về `rebuild_chunk_index(...)` để ưu tiên toàn vẹn
     index/meta. Sai một bước xoá có thể để meta và vector lệch nhau; rebuild là đường lui an toàn.
  3. Regression cần có ở cả hai backend: LC chứng minh map đúng sang `docstore_id`, raw-FAISS
     chứng minh vẫn xoá theo `chunk_id` như cũ.

## Late Chunking (bge-m3): embed toàn văn → mean-pool theo span (mặc định ON)

- **Bối cảnh / root cause:** naive chunking (cắt chunk rồi embed từng chunk độc lập, pooling
  CLS của bge-m3) khiến mỗi vector "mù" ngữ cảnh xung quanh → mất thông tin ở tài liệu dài,
  nhiều tham chiếu ngược ("như đã trình bày ở trên", đại từ "thành phố này"). Late chunking
  embed token TOÀN VĂN trước (`AutoModel.last_hidden_state`) rồi mean-pool theo ranh giới chunk
  → mỗi vector "thấm" ngữ cảnh toàn cục.
- **Thiết kế (đã làm):** module `app/domains/ingest/late_chunk.py::LateChunkEncoder` (lazy singleton,
  cache theo model-name, `warmup()`, sliding-window token cho doc > context, mean-pool + L2-norm).
  `chunk_markdown_spans()` trả `(doc_text, pieces)` với `doc_text[start:end]==text` (hệ toạ độ char).
  Vector tính ở **chunk_node** rồi carry `late_embeddings` xuống `embed_index_node` →
  `append_to_index(embeddings=...)` (store ghi precomputed, `__meta__.pooling="mean_late"`).
- **2 bẫy then chốt (đã xử lý):**
  1. **Pooling phải NHẤT QUÁN query↔chunk.** bge-m3 mặc định CLS, late chunking mean → cosine chỉ
     có nghĩa khi cả hai cùng mean. ⇒ `llm_factory.get_embeddings/get_embedding_model` đổi sang
     `LateChunkEncoder`/`LateChunkEmbeddings` (mean-pool) cho MỌI single-text embedding (query,
     memory-tree, mindmap). Late chunking **bypass gateway Embed** (model/pooling gateway khác → sai).
  2. **Span vỡ ở embed_index_node.** Tại đó text đã enrich + sub-split (QR) → KHÔNG khớp char-span.
     Phải tính vector ở chunk_node (còn `doc_text`+spans); `chunk_processor` gắn `chunk_index` lên mọi
     entry để sub-chunk dùng chung vector chunk cha. (Smoke thật: best-match đúng đoạn dùng đại từ;
     cosine(in-context, standalone)≈0.80<1 ⇒ đã thấm ngữ cảnh.)
- **Prevention / regression:**
  1. Đổi scheme (LATE_CHUNKING bật/tắt) hay đổi model → **PHẢI rebuild FAISS index** (pooling/dim
     đổi). Giữ cờ `LATE_CHUNKING=0` (đường CLS cũ) cho tình huống khẩn — mặc định ON.
  2. EMBEDDING_MODEL_NAME PHẢI là long-context encoder (bge-m3/jina-v3/nomic). KHÔNG all-MiniLM
     (max 512 → vỡ window 8192). Đã bỏ fallback all-MiniLM ở đường late; default encoder = bge-m3.
  3. Tests: `test_late_chunk*` (pure fns + fake model, KHÔNG tải bge-m3), `test_chunking` (span),
     `test_chunk_processor_index` (chunk_index), `test_store_precomputed`, `test_late_chunk_ingest`
     (e2e graph với fake encoder), `test_embedding_late_chunk` (wiring). Smoke THẬT (bge-m3) chỉ chạy
     thủ công (cần model) — đúng bài học "real-engine smoke test bắt lỗi mà unit-với-fake bỏ sót".

## Per-feature temperature: factual→0, chat→0.3 (chống ảo giác đúng tầng)

- **Bối cảnh:** temperature thấp giảm bịa đặt ở tác vụ factual, NHƯNG không phải "viên đạn bạc"
  (vẫn cần prompt ràng buộc "thiếu thì nói thiếu" + RAG/CRAG/NLI — đã có sẵn). Trước đây cả
  chat/summary/sinh-đáp-án dùng CHUNG một `LLM_TEMPERATURE=0.3`.
- **Thiết kế (đã làm):** `_resolve_temperature(feature, options)` trong `llm_factory.py`, ưu tiên
  `options['temperature']` (override per-call, vd mindmap 0.15) > factual (`_FACTUAL_FEATURES`:
  answer/summary/mindmap/grade/classify/extract → `LLM_TEMPERATURE_FACTUAL=0`) > chat (`LLM_TEMPERATURE=0.3`).
  Sinh đáp án RAG dùng `feature="answer"` (cùng model chat, temp 0): `summarize_results`,
  LC QA chain (`answer_with_document_context*` qua query_graph), VÀ memory-tree answer (`tree.py`).
  LLMReranker scoring → `feature="grade"`. (Quét đủ path nhờ codex: GenerateAnswer + memory-tree.)
- **Bẫy gateway (proto3) — codex review bắt được:** `common_pb2.LlmOptions.temperature` là `double`
  proto3 → KHÔNG phân biệt "0.0 đặt rõ" vs "mặc định"; `server._options_to_dict` lại dùng truthy
  `if options.temperature:` → rớt 0.0. ⇒ KHÔNG inject temp client-side. Để **server tự resolve theo
  `feature`** (đồng nhất cả ollama/gemini/groq). Phải truyền `feature, options` vào CẢ
  `_gemini_chat_llm`/`_groq_chat_llm` (trước chỉ ollama nhận) — `local_providers.ProviderPool.ask`.
- **Prevention:** thêm feature factual mới → bỏ vào `_FACTUAL_FEATURES`. Tác vụ scoring/classify/extract
  PHẢI factual (tất định). Còn chừa: query_rewrite + structured_extraction/fact_check (domain summary)
  vẫn `feature="chat"` — chấp nhận (sinh ngôn ngữ), siết sau nếu cần policy khép kín.

## Định danh file phải có MỘT nguồn sự thật (đừng suy stem rải rác mỗi nơi mỗi kiểu)

- **Root cause:** stem của source được tính lại ở nhiều tầng (upload/ingest/retrieval/memory-tree/
  list-indexed) với quy tắc lệch nhau (giữ vs sanitize khoảng trắng, NFC vs NFKD, có/không bỏ timestamp).
  Tên file có space → query-theo-file trượt khớp, trả rỗng.
- **Prevention:**
  1. MỘT hàm canonical duy nhất (`shared/source_id.py`), MIRROR đúng cách tạo artifact đích (ở đây là
     video_path); mọi nơi so khớp PHẢI gọi nó. Khi thêm tầng mới đụng tên file → dùng lại, đừng tự chế.
  2. Ghi định danh canonical (`source_stem`/`source_id`) THẲNG vào metadata để hạ nguồn khớp chính xác,
     thay vì tái dựng từ tên đã biến đổi (sanitize/timestamp).
  3. NFKD KHÔNG bỏ dấu kết hợp — đừng tưởng `normalize("NFKD")` biến "Hướng" → "Huong". Muốn ổn định
     thì ép NFC + sanitize, đừng so khớp chuỗi thô.
- **Bài học test:** bug này KHÔNG bị bắt vì `conftest` mock `_trigger_background_ingest` + `QUERY_GRAPH`,
  và `hybrid.retrieve` return [] khi `SKIP_MODEL_LOAD=1`. Lớp bắt được là UNIT trực tiếp `_filter_by_sources`
  với metadata giả (video_path đã sanitize) — không cần model. Luôn có test ở tầng logic thuần khi tầng
  tích hợp bị mock (đúng tinh thần "conftest mock che mất lỗi" bên dưới).

## Mindmap: timeout TEMP, normalize nguồn lệch, mode bị bỏ qua

> **(Lịch sử — pipeline mô tả dưới đây đã bị THAY THẾ hoàn toàn ngày 2026-07-04 bởi skeleton-first;
> xem mục "Mindmap: skeleton-first thay pipeline 3-mode/7-strategy" phía trên. `worker.py`
> mode/strategy/`generation_mode`/`multilevel_fast` không còn tồn tại trong code. Giữ mục này làm
> lịch sử vì các bài học chung (đừng để giá trị debug lọt vào nhánh chính, JSON repair phải
> string-aware, conftest mock che gap test) vẫn còn giá trị.)**

- **Timeout "TEMP TESTING":** `worker.py` từng để `LLM_TIMEOUT_BALANCED=30`, `JOB_TIMEOUT_BALANCED=60`
  (comment "was 90/180") → balanced hay timeout → rơi deterministic nghèo. Đã khôi phục 90/180 và cho
  override qua env `MINDMAP_LLM_TIMEOUT_*`/`MINDMAP_JOB_TIMEOUT_*`. **Bài học:** đừng để giá trị debug
  "TEMP" lọt vào nhánh chính; nếu cần thử nghiệm → dùng env, đừng sửa hằng số.
- **Normalize nguồn lệch chuẩn:** worker dùng `normalize_video_name` riêng (NFKD, khớp `m['video']`) thay
  vì `canonical_source_stem`. Đã hợp nhất: helper module-level `collect_chunks_for_sources` ưu tiên
  `m['source_stem']` (ingest ghi) → fallback `video`, canonical hoá. Khớp file giống retrieval (space/dấu).
- **Mode bị bỏ qua (bug ẩn):** `run_mindmap_job` nhét `generation_mode` vào field `strategy` và KHÔNG set
  `generation_mode` → `generate_node` luôn đọc mode = "balanced" (fast/quality bị mất). Đã thêm
  `generation_mode` + `strategy_requested` vào `MindmapState` và set đúng; endpoint propagate strategy.
  Test `test_mindmap_graph::test_mode_and_strategy_propagated_to_worker` chốt.
- **JSON repair phải string-aware:** bỏ dấu phẩy thừa bằng regex mù làm hỏng comma trong chuỗi
  (codex bắt). `_repair_json_text` quét ký tự, chỉ bỏ `,` trước `}`/`]` khi NGOÀI chuỗi.
- **Gap test mindmap:** conftest mock `MINDMAP_GRAPH` → graph thật không được dựng. Đã thêm
  `test_mindmap_graph.py` dựng `build_mindmap_graph` THẬT (callable stub) — bắt lỗi pydantic/langgraph.
- **Giới hạn đã biết — Huỷ mindmap (FE):** nút Huỷ chỉ dừng polling FE; job BE vẫn chạy xong và
  `append_mindmap` đã lưu map trong lúc sinh → map có thể hiện ở lần fetch sau. Huỷ thật cần
  cooperative-abort (cờ cancel + worker/TimeoutTracker kiểm) — chưa làm (codex review). Chấp nhận.
  **[ĐÃ GIẢI QUYẾT 2026-07-04]** `POST /mindmap-cancel/<job_id>` set cờ thật trong `jobs.sqlite`
  (`request_cancel`); mọi node của graph mới (`_guard()` trong `app/graphs/mindmap_graph.py`) và cả
  vòng lặp theo batch trong `enrich_branches`/trước lời gọi LLM trong `extract_relations` đều kiểm
  tra cờ này — huỷ giữa chừng dừng đúng lúc và KHÔNG persist record.
- **FE `record` sau generate rebuild field-by-field → rớt field v2 (schema_version/relations/generator):**
  `SidebarRight.jsx::handleGenerateMindMap` (nay là `runMindmapGeneration`) dựng lại `record` từ `data`
  (kết quả job) bằng cách liệt kê từng field (`id/title/nodes/diagram/sources/createdAt/strategy/...`)
  thay vì giữ nguyên `data` — mọi field KHÔNG có trong danh sách bị rớt âm thầm. V2 record có thêm
  `schema_version`/`relations`/`generator` (BE `services/mindmap/pipeline/schema.py::build_record`)
  mà danh sách cũ không liệt kê → sơ đồ vừa tạo xong (chưa reload) không hiện quan hệ/banner degraded,
  dù `normalizeMindmapRecord` (Task 13) đã hỗ trợ đủ. Chỉ lộ ra khi F5 lại (list `/mindmaps` trả full
  record đã lưu, không đi qua đường rebuild field-by-field này).
  **Sửa (Task 14):** `record = { ...data, id: ..., title: ..., ... }` — spread `data` TRƯỚC, các field
  tường minh sau chỉ để backfill default (key sau đè key trước trong object literal, không mất field
  nào của `data`). **Prevention:** khi FE "đóng gói lại" một response BE thành state cục bộ, ưu tiên
  `{ ...response, ...overrides }` thay vì liệt kê thủ công từng field — liệt kê thủ công là nợ kỹ thuật
  âm thầm mỗi khi BE thêm field mới (không lỗi build/test nào bắt được, chỉ lộ qua so sánh dữ liệu thực).

## Mindmap: skeleton-first thay pipeline 3-mode/7-strategy (2026-07-04)

- **Bối cảnh / root cause:** pipeline mindmap cũ ~2113 dòng: 3 mode (fast/balanced/quality) × 7
  strategy (`single_call_schema`/`mindmap_v2`/`cmgn_light`/`cmgn`/`multilevel_fast`/`iterative`/
  deterministic) × fallback chain × LLM call budget × một LLM-call riêng để build "visual diagram"
  (2 artifact trùng nhau: `nodes` + `diagram` cho cùng nội dung). "Cache mechanism §5" trong tài
  liệu cũ mô tả cache theo content hash + strategy + model NHƯNG code không hề có bước lookup —
  progress chỉ IN ra "Đang lưu cache" rồi ghi thẳng, không đọc lại (cache ma, chưa từng tồn tại
  trong code dù tài liệu khẳng định có). Ngoài ra: FE không có đường gửi `mode` xuống nên server
  luôn chạy nhánh mặc định; `worker.py` tự đọc `index.json`/`chunks.sqlite` trực tiếp xuyên ranh
  giới service (vi phạm tách monolith/service); nút Huỷ ở FE chỉ dừng polling, job BE vẫn chạy xong
  và lưu map (huỷ giả — xem known-issues cũ).
- **Thiết kế đã làm:** thay bằng skeleton-first — cấu trúc mục lục tài liệu (`heading_path`, fallback
  Memory Tree section, fallback TF-IDF cluster) làm KHUNG XƯƠNG tất định (0 LLM, deterministic,
  không bao giờ là rác) trước; LLM chỉ được gọi ở 2 chỗ hẹp: Enrich (mỗi nhánh 1 call, song song,
  `chunk_refs` do LLM trả về bị lọc lại theo tập id hợp lệ để chặn bịa) và Relations (1 call tìm
  quan hệ chéo, validate lại id/trùng cạnh/tự-trỏ, cap 20). Một LangGraph 5 node
  (`app/graphs/mindmap_graph.py`: CollectInput → Skeleton → Enrich → Relations → AssemblePersist)
  thay toàn bộ cây quyết định mode/strategy cũ — không còn rẽ nhánh theo kích thước dữ liệu. Cache
  THẬT: `content_hash` (sha256 của `PIPELINE_VERSION` + sources + chunk text) lookup trong
  `memory/mindmaps.sqlite` (`app/domains/mindmap/store.py::get_by_hash`) TRƯỚC khi tạo job — cache
  hit trả thẳng record, không tốn LLM call nào. LLM lỗi ở nhánh/relations nào → giữ nguyên khung
  xương phần đó, đánh dấu `generator.degraded=true` + `generator.missing=[...]` thay vì fallback
  im lặng hoặc bịa dữ liệu. Cancel THẬT: cờ trong `jobs.sqlite`, mọi node (`_guard()`) và cả vòng
  lặp batch trong enrich/relations đều kiểm tra trước khi tiếp tục — huỷ giữa chừng không persist.
- **Prevention / regression:**
  1. Đổi prompt hoặc logic bất kỳ node nào (skeleton/enrich/relations/schema) → PHẢI bump
     `PIPELINE_VERSION` trong `services/mindmap/pipeline/schema.py` để tự vô hiệu cache cũ (nếu
     không, kết quả sinh từ logic cũ tiếp tục được trả về do trùng `content_hash`).
  2. Mọi thay đổi `MindmapState` phải có test dựng graph THẬT (`build_mindmap_graph(...)` với
     pipeline/callback stub) — đúng bài học "conftest mock che mất lỗi build graph thật" ở mục
     dưới; không được chỉ test qua mock.
  3. Đặt timeout mặc định (`MINDMAP_LLM_TIMEOUT_SEC`) dựa trên số đo THẬT trên phần cứng đích, không
     đoán — xem số đo 2026-07-04 (Ollama CPU local): enrich 3 nhánh ≈ 86s, relations ≈ 14s, tổng
     ≈ 100s cho 4 chunk có heading; 57 chunk không heading (fallback cluster) ≈ 58s.
  4. Service (nếu bật `MINDMAP_SERVICE_ADDR`) KHÔNG được tự đọc `index.json`/`chunks.sqlite` — input
     phải được monolith gom sẵn (`input_collector.py`) rồi truyền qua wire (gRPC per-stage:
     Skeleton/EnrichBranches-stream/Relations), giữ đúng ranh giới service đã học ở lần trước.

## Đừng nâng langgraph/langchain lên 1.x trên máy dev này

- **Root cause:** Nâng env lên langgraph 1.x kéo `ormsgpack` — binary bị Windows Application Control chặn → app vỡ hoàn toàn ở import-time. Code lại vốn viết cho langchain 0.3.x / langgraph 0.2.x (API `langchain.retrievers.EnsembleRetriever`, `SqliteSaver(conn)`), nên việc nâng lên 1.x còn kéo theo cả migrate API (`langchain.retrievers` → `langchain_classic.retrievers`).
- **Prevention:**
  1. Pin chặt langgraph/langchain trong `requirements.txt` (đã làm). Đặc biệt pin `langgraph-checkpoint==2.0.23` để không nhảy sang bản ormsgpack.
  2. Sau mọi `pip install`/đổi dependency, chạy `python -c "import app.graphs.query_graph"` để bắt lỗi import-time ngay.
  3. Khi tra phiên bản tương thích, dùng PyPI JSON (`requires_dist`) để xác định cutover dependency thay vì đoán.
- **Test env:** dùng global `python` để chạy pytest; cả global lẫn `.venv` đều resolve về `.venv\Lib\site-packages` trên máy này.

## conftest mock che mất lỗi build graph thật

- **Root cause:** `tests/conftest.py` gán `be_main.QUERY_GRAPH = _MockQueryGraph()` → `StateGraph(QueryState)` thật KHÔNG bao giờ được dựng trong test. Suite xanh 100% nhưng app thật vỡ ở startup (pydantic 2.12 + NotRequired).
- **Prevention:** Có test dựng graph THẬT bằng `build_query_graph(...)` với callable stub (xem `tests/_qg_build.py` + `test_crag_graph.py`/`test_hitl_graph.py`). Mọi thay đổi schema `QueryState` hay dependency phải chạy nhóm test này.

## Rerank (Two-Stage Retrieval) cần candidate pool RỘNG ở Stage 1 mới có tác dụng

- **Root cause:** Rerank chỉ sắp xếp lại tài liệu mà Retriever đưa cho nó, KHÔNG tìm tài liệu mới. Nếu Stage 1 (RetrieveFAISS) chỉ lấy đúng `HYBRID_TOP_K` (=4) thì cross-encoder không có gì để lọc → vô dụng. Phải để Stage 1 lấy rộng (`RERANK_CANDIDATE_K`, mặc định 20) rồi Stage 2 lọc xuống `RERANK_TOP_N`.
- **Thiết kế (đã làm):** module `app/domains/retrieval/rerank.py` (backend cắm-rút: cross_encoder/cohere/llm/none), lazy-load + cache model, guard `SKIP_MODEL_LOAD`, MỌI lỗi → fallback `IdentityReranker` (giữ nguyên thứ tự). Node `RerankDocuments` chèn giữa `RetrieveFAISS` → `ContextBuilder`, **chỉ wire khi `RERANK_ENABLED=1`** (tắt → topology graph y hệt cũ). Có timeout riêng `RERANK_TIMEOUT_SEC` (quá hạn → giữ nguyên thứ tự).
- **Prevention:**
  1. Default OFF. Bật rerank PHẢI kèm `RERANK_CANDIDATE_K > RERANK_TOP_N` mới có lợi.
  2. `cross_encoder` dùng `sentence-transformers` (đã có dep) — KHÔNG thêm dependency mới (tránh bẫy pin ở known-issues). `cohere` là optional, phá tính offline.
  3. Sau khi đổi env rerank trong test: `cfg.reload()` + `rerank.reset_cache()` (model cache theo backend|model|batch).
  4. Verify: `python -c "import app.graphs.query_graph"` + build graph THẬT với `RERANK_ENABLED=1` (xem `tests/test_rerank_graph.py`) — bắt lỗi pydantic/langgraph khi thêm node, đúng bài học conftest-mock bên dưới.

## Tầng NLI (contradiction-check) — mirror rerank, KHÔNG bump dependency

- **Bối cảnh:** embedding (bi-encoder) có điểm mù — cosine cao nhưng nghĩa ngược (phủ định/đổi thực thể/thời gian/con số). Thêm node `VerifyContext` quét cặp chunk top-K bằng mDeBERTa NLI, loại chunk hạng thấp khi mâu thuẫn với chunk hạng cao.
- **Thiết kế (đã làm):** module `app/domains/retrieval/nli.py` mirror `rerank.py`: engine cắm-rút (`MDebertaNli`/`NullNli`), lazy-load + cache theo model-name, guard `SKIP_MODEL_LOAD`, **MỌI lỗi/timeout → passthrough (không loại chunk nào)**. Node `VerifyContext` chèn `RetrieveFAISS → [Rerank] → [VerifyContext] → ContextBuilder`, **chỉ wire khi `NLI_ENABLED=1`** (tắt → topology y hệt cũ). Dùng `transformers`/`torch` đã có — chỉ thêm leaf-dep `sentencepiece` (tokenizer DebertaV2, KHÔNG chạm langgraph).
- **Prevention:**
  1. Default OFF. Thêm `nli.reset_cache()` + `cfg.reload()` sau khi đổi env NLI trong test.
  2. Sau khi thêm dep (`sentencepiece`): verify `python -c "import app.graphs.query_graph"` vẫn OK (đừng để pip kéo theo bản transformers/torch mới làm vỡ pin).
  3. Phải có test build graph THẬT với `NLI_ENABLED=1` (xem `tests/test_nli_graph.py` qua `_qg_build.py`) — bắt lỗi pydantic/NotRequired khi thêm field `context_conflicts`/`rerank_scores` vào `QueryState` (đúng bài học conftest-mock).
  4. Khi nhiều node cùng sửa `retrieved_chunks` (Rerank đổi thành str + lưu `rerank_scores`; VerifyContext loại chunk), node sau PHẢI realign mọi list song song (`rerank_scores`, `retrieved_stems`) theo index giữ lại — lệch độ dài thì downstream (CRAG grade) phải tự bỏ qua an toàn.

## Timeout bọc lời gọi engine PHẢI loại trừ thời gian load/JIT (warm trước, ngoài timeout)

- **Root cause:** `RerankDocuments`/`VerifyContext` bọc engine trong `result(timeout=...)` 10s,
  nhưng engine lazy-load model NGAY trong block đó. Load weights mDeBERTa ~12.7s > 10s → query
  đầu âm thầm fallback identity/[] (rerank vô tác dụng, NLI không khử mâu thuẫn). Phát hiện CHỈ
  qua smoke-test engine THẬT — unit test monkeypatch engine fn nên không bao giờ load model thật.
- **Prevention:**
  1. Mọi node bọc model-call trong timeout PHẢI warm model (load + 1 forward mồi) NGOÀI vùng
     timeout trước. Đã thêm `rerank.warmup()`/`nli.warmup()` (timeout riêng 120s, mọi lỗi → no-op).
  2. Timeout của node chỉ nên bao **inference thực**, không bao chi phí một-lần (load/JIT/trace).
  3. Phải có smoke-test chạy ENGINE THẬT (không monkeypatch) với cờ bật + timeout mặc định —
     đây là lớp duy nhất bắt được loại lỗi "timeout nuốt lần load đầu" (mirror bài học conftest-mock).
  4. Khi đặt giá trị timeout mặc định: ĐO inference thực trên phần cứng đích trước
     (mDeBERTa CPU ~7s/cặp ⇒ 10s là phi thực tế cho NLI; xem known-issues). Đừng đoán.
- **Test env:** `base_env` (`tests/_qg_build.py`) set `SKIP_MODEL_LOAD=1` để `warmup()` không
  kéo model thật trong unit test; test cần engine thật tự bật lại `"0"` + monkeypatch `get_*`.
- **3 bẫy khi viết warmup (codex review bắt được — đã sửa):**
  1. **`with ThreadPoolExecutor` vô hiệu hoá timeout:** `__exit__` gọi `shutdown(wait=True)` →
     vẫn chặn tới khi load xong, dù `result(timeout=...)` đã ném. Phải tạo executor thủ công +
     `finally: ex.shutdown(wait=False)` mới TRẢ NGAY khi quá hạn (load tiếp ở nền). (Lưu ý: node
     `RerankDocuments`/`VerifyContext` cũng dùng `with ...` y hệt → timeout của node cũng KHÔNG
     bỏ được call treo; đây là pattern toàn codebase, residual chưa sửa.)
  2. **Double-load race:** warmup (wait=False) + node có thể cùng gọi `_ensure_model` → thêm
     `threading.Lock` + double-checked locking, gán `self._model` là bước CUỐI.
  3. **Forward mồi mỗi query:** `_load` chạy 1 forward để warm JIT — nếu không gắn cờ sẽ chạy
     LẠI mỗi query (NLI ~11s/query thừa). Gắn `engine._warmed=True` sau lần đầu → các lần sau no-op.
     Cold-path bọc thêm `_warmup_lock` (module) + double-check `_warmed` → warm đúng 1 lần cho mọi
     case thực tế (tuần tự + đồng thời thường). **Residual benign (chấp nhận):** nếu load > timeout
     (warmup nhả lock khi `_warmed` chưa set) + có query đồng thời → forward mồi có thể chạy 2 lần
     (double-LOAD vẫn bị instance `_lock` chặn). Trên CPU này load ~13s ≪ 90–120s nên gần như bất
     khả thi; cố đóng kín sẽ thêm máy móc concurrency không đáng. (codex review 2 vòng)

## langgraph 0.2.x: interrupt() KHÔNG đặt key `__interrupt__` trong kết quả invoke

- **Root cause:** Convention `out["__interrupt__"]` là của langgraph 1.x. Ở 0.2.x, `graph.invoke` khi gặp `interrupt()` trả về state đã commit (không có key đó) và graph tạm dừng. Phát hiện đúng: `graph.get_state(config).next` khác rỗng + đọc `state.tasks[].interrupts[0].value`.
- **Prevention:** Dùng helper `_detect_query_interrupt(graph, thread_id)` trong `main.py` (qua get_state) thay vì kiểm tra key `__interrupt__`. Resume bằng `graph.invoke(Command(resume=decision), config={thread_id})`.
- **Lưu ý review_gate:** logic áp dụng quyết định (edit/reject) phải nằm SAU khi lấy decision (từ `interrupt()` trả về khi resume), KHÔNG tách thành nhánh `if review_decision` riêng — vì khi resume node re-run và decision đến từ giá trị trả về của `interrupt()`.

## Provenance trong query payload cho "lề bằng chứng" (FE) — additive, KHÔNG suy lại stem

- **Bối cảnh:** redesign UI (Phòng đọc) cần hiện nguồn/chunk đã grounding câu trả lời ở
  cột phải. Dữ liệu ĐÃ có trong state graph (`retrieved_sources`/`retrieved_stems`/
  `retrieved_chunks`) nhưng `_finalize_query_job` chỉ copy `answer`/`error` vào payload → FE
  không thấy.
- **Thiết kế (đã làm):** thêm `_attach_evidence(payload, out)` (gọi trong `_finalize_query_job`
  CHỈ khi `has_ans`), set `payload["sources"]` (list stem) + `payload["chunks"]`
  (`[{stem, chunk_id, snippet}]`, cắt 12 chunk × 600 ký tự). Stem/chunk_id ưu tiên PARSE từ
  prefix `"[Nguồn: <stem>, đoạn <id>]"` mà node RetrieveFAISS đã gắn, fallback `retrieved_stems[i]`.
- **Prevention / regression:**
  1. ADDITIVE thuần — bọc `try/except`, không bao giờ làm hỏng đường answer/error. Không đổi
     `status_code`, không đổi history-persist.
  2. KHÔNG suy lại định danh source ở đây (đúng bài học "một nguồn sự thật cho source_stem"):
     chỉ tái dùng stem có sẵn trong state / prefix; FE so khớp bằng `normStem` (mirror `stemBaseLoose`).
  3. Prefix citation là hợp đồng ngầm giữa `query_graph` (RetrieveFAISS) và FE
      (`utils/evidence.js::processCitations`, regex `[Nguồn: …, đoạn N]`). Đổi format ở một phía
     PHẢI đổi phía kia.
  4. Verify: `python -m pytest BE/tests/test_query.py` (global python) — payload có `sources`/`chunks`
     khi có answer, vắng khi lỗi.

## Chunk Text Store: `chunks.sqlite` là nguồn văn bản DUY NHẤT

> **Sửa 2026-09-01.** Mục này trước đây mô tả một kiến trúc ba tầng
> "video QR = canonical, index.json slim, sqlite dẫn xuất". Lớp lưu trữ QR/video thuộc
> một dự án khác và **đã được gỡ khỏi kho này** — không còn `video_utils.py`,
> `chunk_processor.py`, hay bất kỳ tham chiếu `decode_video_qr`/`qrcode` nào. Giữ nguyên
> mô tả cũ là để lại một bản đồ dẫn tới nơi không tồn tại, và tệ hơn: nó hứa một đường
> recovery không có thật.

- **Vì sao tách text ra khỏi `index.json`:** sau khi thêm late chunking, `index.json` lưu
  cả `text` lẫn vector/metadata cho mỗi chunk (~13MB cho 245 chunk). BM25 nạp corpus hàng
  loạt lúc khởi động và nhiều nơi khác đọc text rất nhiều lần, nên text phải nằm ở một
  store đọc nhanh và tách khỏi metadata.
- **Hiện trạng (đã kiểm 2026-09-01):**
  1. `index/chunks.sqlite` giữ text thô — **nguồn duy nhất**.
  2. `chunk_text_store.py` là module truy cập duy nhất. `get_text` có **đúng hai** tầng:
     sqlite, rồi inline `text` trong `index.json` (chỉ index cũ mới còn).
  3. Ingest ghi text qua `chunk_text_store.put_many`.
  4. Mọi nơi đọc text (BM25, memory tree, mindmap input collector, endpoint trong
     `main.py`) đều đi qua module này — 23 điểm gọi trong `app/`.
- **Hệ quả phải nhớ:** **không có đường recovery nào sau `chunks.sqlite`.** Mất nó, và
  `index.json` không còn inline text, thì cách duy nhất là ingest lại tài liệu gốc. Xem
  known-issues "chunks.sqlite bị mất hoặc hỏng dữ liệu".
- **Regression:** `test_chunk_text_store.py`, `test_store_precomputed.py`,
  `test_late_chunk_ingest.py`.
- **Bài học chung:** khi gỡ một lớp lưu trữ, grep cả **tài liệu** chứ không chỉ mã. Mã đã
  sạch từ lâu (các comment còn lại đều ghi "QR đã gỡ"), nhưng `ARCHITECTURE.md`,
  `FLOW_UPLOAD.md`, `QUY_TRINH_TAO_SO_DO_TU_DUY.md`, `README.md` và RQ Worker Playbook vẫn
  vẽ nó như đang chạy — trong đó có một câu khẳng định sai về khả năng khôi phục dữ liệu.

## Job chạy nền dài (mindmap): KHÔNG đặt hard-timeout FE dựa trên thời lượng trung bình

- **Root cause:** `SidebarRight.jsx::startPolling` (bản round-1) tự đặt `maxElapsedMs =
  jobTimeout(180s) + 10s` rồi chủ động bắn `onError` khi vượt — một con số ĐOÁN theo thời lượng
  TRUNG BÌNH của pipeline lúc đo (enrich 3 nhánh ≈86s), không phải giới hạn thật của hệ thống. Tài
  liệu lớn hơn/nhiều nhánh hơn thì thời gian sinh tăng tuyến tính và vượt mốc đoán đó dễ dàng, dù BE
  vẫn đang chạy đúng và sẽ xong. Kết quả: FE tự báo lỗi "quá thời gian chờ" giữa chừng, job BE vẫn
  hoàn tất và lưu record, user phải F5 rồi mở lại từ danh sách mới thấy — tưởng nhầm là lỗi thật.
  Chi tiết triệu chứng/fix xem `.playbook/known-issues.md` (mục đã resolved 2026-07-04).
- **Prevention:**
  1. KHÔNG gắn hard-timeout ở tầng client cho bất kỳ job nào có thời lượng chạy PHỤ THUỘC vào kích
     thước dữ liệu đầu vào (mindmap, ingest lớn, mọi job tương lai tương tự) — thời lượng "đo được"
     hôm nay không phải giới hạn trên thật.
  2. Nếu cần phát hiện "job có vẻ kẹt" để cảnh báo UI, dùng **stall-detection theo fingerprint tiến
     độ** (progress/current_node/kích thước partial-result không đổi trong N phút) thay vì đếm tổng
     thời gian trôi qua — cảnh báo là ĐỦ, đừng tự ý huỷ/báo lỗi thay người dùng.
  3. Mọi job chạy nền đủ dài để user có thể rời trang (F5, đóng tab, chuyển tab) nên lưu định danh
     job (`job_id` + ngữ cảnh tối thiểu) vào `localStorage` NGAY khi nhận được, để lần mount sau có
     thể resume polling thay vì bắt user tưởng đã mất tiến trình. Poller không tự guard double-start
     — caller phải dừng instance cũ trước khi gán instance mới vào ref khi user bấm tạo/tạo lại liên
     tiếp, nếu không sẽ rò rỉ vòng lặp polling.

## mind-elixir (và mọi editor bên thứ ba khác): đừng tin nó bảo toàn field lạ — giữ provenance ở sidecar

- **Root cause:** Adapter 2 chiều record↔mind-elixir cần giữ field nghiệp vụ (`note`, `chunk_refs`,
  `kind`) qua các thao tác kéo/xoá/gõ/thêm node của thư viện. `mind-elixir` không có hợp đồng nào
  cam kết bảo toàn field ngoài shape riêng của nó (`id`, `topic`, `children`, ...) — `getData()` chỉ
  trả về đúng những gì thư viện tự quản lý. Nếu adapter đọc field nghiệp vụ trực tiếp từ dữ liệu
  mind-elixir trả về, một vòng edit bất kỳ có thể âm thầm làm rớt `chunk_refs`/`note` của node đó.
  Một lỗi liên quan đã bị **reviewer bắt trong quá trình implement** (không phải test tự động): node
  mồ côi (parent trỏ tới id không còn tồn tại) hoặc root thừa (nhiều node cùng tự nhận `kind: "root"`)
  bị cây `toTree()` bỏ rơi hoàn toàn — một vòng load→save sẽ xoá câm lặng cả nhánh con của node đó.
- **Prevention:**
  1. Giữ field nghiệp vụ trong **sidecar map riêng** ở tầng gọi (không phải trong instance của thư
     viện), key theo `id` node — `FE/src/utils/mindElixirAdapter.js` dùng `Map<id, {note, chunkRefs,
     kind}>`, sống trong `useRef` ở component, merge lại theo `id` khi save
     (`mindElixirToRecord(mindData, sidecar, baseRecord)`).
  2. Khi load dữ liệu vào editor bên thứ ba: RÀ SOÁT và **rescue** mọi node mồ côi/root-thừa trước
     khi build cây cho nó — gắn lại dưới root (giữ nguyên nhánh con) thay vì loại bỏ. Không giả định
     dữ liệu đầu vào luôn "sạch" (một cây đúng nghĩa, đúng 1 root).
  3. Node mới do user tạo trong editor sẽ không có trong sidecar — adapter phải có default hợp lý
     (`chunk_refs: []`, `kind` suy theo độ sâu trong cây) thay vì crash hoặc để `undefined` rò vào
     record đã lưu.
  4. Test round-trip PURE (không import thư viện thật) phải cover: giữ nguyên note/chunk_refs/kind
     của node sống qua vòng record→adapter→record; node mới → default đúng; node xoá không rò lại;
     node mồ côi/root-thừa được rescue chứ không mất tích.

## 2026-08-24 - Gỡ `reports/` khỏi git: tài sản của dự án khác đừng nằm trong repo mã nguồn

- **Bối cảnh:** `reports/` (112 file tracked, 1.6MB) chứa báo cáo NCKH — 5 chương luận văn, khảo sát
  paper, config thí nghiệm E0–E7/R0–R2, dataset `corpus_v1`, baseline benchmark. Đó là deliverable
  của một dự án báo cáo riêng, không phải mã nguồn StudyMap. Gỡ bằng `git rm -r --cached` + thêm
  `reports/` vào `.gitignore` (file giữ nguyên trên đĩa để bê sang repo báo cáo).
- **Root cause của cái bẫy:** trước khi gỡ phải hỏi "code có đọc nó không". Lần đầu tao `grep -rn
  "reports/"` chỉ trong `BE/app BE/scripts BE/tests scripts` — tự chọn tay danh sách thư mục vì
  `grep -rn` từ gốc treo quá 120s (`node_modules` + `.venv`). Cách đó **sót `BE/evaluation/`**: 4 file
  nữa (`aggregate.py`, `runner.py`, `review_app.py`, `candidate_package.py`) cũng nhắc `reports/`.
  Chỉ khi lệnh grep toàn cây chạy nền xong mới lòi ra. Tổng thật là 10 chỗ, không phải 6:
  2 script perf + 1 script playwright GHI ra `reports/` và đã tự `mkdir(parents=True, exist_ok=True)`;
  3 test ĐỌC `reports/evaluation/datasets/corpus_v1`; 4 file `BE/evaluation/` chỉ dùng đường dẫn làm
  **default của argparse / default parameter sau `if __name__ == "__main__"`** — không chạy lúc import,
  đè được bằng cờ `--dataset` / `--reports-root`, nên không phải ràng buộc. Chỉ nhóm ĐỌC-lúc-chạy mới
  là ràng buộc thật. May là lần sót này vô hại; lần sau có thể không.
- **Điều bất ngờ:** 3 test đọc đó vốn đã fail sẵn 17 ca vì đường dẫn tương đối sai gốc CWD (chi tiết
  ở `known-issues.md`). Nghĩa là ràng buộc tưởng chặn việc gỡ hoá ra là một lỗi có sẵn — gỡ file
  không làm gãy gì mới, mà còn ép phải sửa cái lỗi đã ẩn từ lâu.
- **Prevention:**
  1. Trước khi gỡ/xoá thư mục dữ liệu, quét **CẢ CÂY** — đừng tự chọn tay danh sách thư mục, đó là
     cách bỏ sót. Muốn nhanh thì loại thư mục rác chứ đừng thu hẹp phạm vi:
     `grep -rn "reports/" . --exclude-dir=node_modules --exclude-dir=.venv --exclude-dir=.git`
     (hoặc `git grep -n "reports/"` — chỉ quét file đã track, nhanh nhất và không cần cờ loại trừ).
     Rồi tách kết quả làm ba: "ghi ra" (an toàn nếu có `mkdir(parents=True, exist_ok=True)`),
     "default của CLI" (an toàn, đè được bằng cờ), và "đọc lúc chạy/lúc import" — chỉ nhóm cuối mới
     chặn được việc gỡ.
  2. `git rm --cached` (giữ file trên đĩa) là mặc định đúng khi gỡ tài sản còn dùng ở nơi khác. Chỉ
     `git rm -r` khi chắc chắn không cần bản làm việc. Cả hai đều lấy lại được từ lịch sử git.
  3. Dữ liệu bị gitignore mà test cần → guard `pytest.skip(..., allow_module_level=True)` ngay tại
     module, không để `FileNotFoundError` giữa fixture.

## 2026-08-24 - Ba danh sách định dạng lệch nhau: "hỗ trợ" là khả năng đọc được, không phải một dòng `if`

- **Bối cảnh:** thêm `.pptx .xlsx .rtf .odt .odp .epub .mobi .fb2 .xps` vào luồng upload, sửa `.html`,
  và mở `.csv/.json` (vốn đã chạy được) ra cho người dùng.
- **Root cause của mớ lộn xộn:** cùng một câu hỏi "đọc được đuôi nào" được trả lời ở BA nơi và không
  nơi nào biết nơi kia: `FE/.../DocumentList.jsx` (`accept`, 4 đuôi), `document_loader.
  SUPPORTED_LC_EXTENSIONS` (8 đuôi), `markdown_convert.to_markdown` (9 đuôi, tập khác). Hậu quả đo
  được: `.csv`/`.json` đọc tốt nhưng người dùng không chọn được; `.html` có nhánh `if` đàng hoàng
  nhưng gọi `unstructured` — gói chưa từng nằm trong `requirements.txt` — nên rỗng 100%. Một dòng
  `if ext == ".html"` trông y hệt như hỗ trợ thật.
- **Cách chữa:** `app/domains/ingest/formats.py` là nguồn sự thật duy nhất, chia nhóm theo BỘ ĐỌC
  (`TEXT`, `PYMUPDF`, `WORD`, `PPTX`, `XLSX`, `OPENDOCUMENT`, `WEB`, `DATA`, `RICH_TEXT`, `IMAGE`)
  chứ không phải một tập phẳng — thêm đuôi mới thì bỏ vào đúng nhóm, dispatch có sẵn. Module cố ý
  không import gì nặng để `main.py` nạp được. Test khoá cả ba mặt: chuỗi `accept` của FE phải bằng
  đúng `SUPPORTED_EXTENSIONS`, mỗi đuôi chỉ thuộc một nhóm, và mỗi bộ đọc phải đọc ra chữ từ file
  sinh tại chỗ.
- **Điều học được về việc mở rộng định dạng:** leo thang từ rẻ tới đắt trước khi thêm dependency.
  PyMuPDF đã cài **mở native cả EPUB/MOBI/FB2/XPS** — bốn định dạng miễn phí, chung một vòng lặp
  theo trang với PDF. `markdownify` đã cài, đủ cho HTML. Chỉ `.pptx/.xlsx/.rtf` mới đáng thêm gói
  (`python-pptx`, `openpyxl`, `striprtf` — đều thuần Python, phụ thuộc lxml/Pillow đã có).
  `.odt/.odp` nhờ `soffice` đổi sang OOXML rồi dùng lại loader có sẵn, 0 dep.
- **Prevention:**
  1. Một ràng buộc đầu vào chỉ được định nghĩa MỘT nơi. Nếu FE cần biết, hoặc gọi API lấy, hoặc
     hardcode kèm **test khoá hai bên bằng nhau** — đừng để hai danh sách tự sống.
  2. `accept` của `<input type="file">` không phải kiểm tra bảo mật. Cổng chặn thật đặt trong hàm
     dùng chung ở backend, TRƯỚC khi ghi đĩa/Storage/DB.
  3. Mỗi định dạng khai là "hỗ trợ" phải có test đọc file thật sinh tại chỗ. Không có test thì
     `except Exception: pass` sẽ giấu một dependency thiếu suốt nhiều tháng.
  4. Định dạng cần nhị phân ngoài (`soffice` cho `.doc/.odt/.odp`, `tesseract` cho ảnh) chỉ chạy
     khi máy có nó. Máy dev hiện tại KHÔNG có cả hai — chấp nhận rơi về `extract_text` chứ đừng
     tưởng là đã chạy.

## 2026-08-24 - Dán ảnh vào chat: để ảnh thành CHỮ trước cổng pipeline, đừng luồn ảnh qua graph

- **Bối cảnh:** cho phép dán ảnh đề bài vào khung chat để hỏi. Ba kiến trúc khả dĩ:
  (1) mô hình thị giác đọc ảnh ra chữ, chữ ghép vào câu hỏi, `/query` chạy y như cũ;
  (2) mô hình thị giác trả lời trực tiếp với chunk đã truy hồi, ảnh đi cùng state;
  (3) lai — đọc chữ để truy hồi, đưa ảnh lại ở node sinh câu trả lời.
  Chọn (1).
- **Vì sao (1) thắng:** ranh giới nằm TRƯỚC cổng QUERY_GRAPH. Retrieval, RRF, rerank, NLI,
  HITL, trích dẫn, cache, streaming đều không cần biết ảnh tồn tại — không một node nào đổi
  chữ ký. Cách (2) bắt `q` mang theo blob qua khoá cache, qua checkpoint của HITL, qua SSE:
  mọi chỗ đó đều giả định state tuần tự hoá được và nhỏ. Nâng lên (3) sau vẫn dễ vì chỉ chạm
  node cuối, còn đi (2) trước rồi lùi thì phải gỡ ngược khắp graph.
- **Ba cái bẫy đo được ở tầng model:**
  1. Model chỉ biết chữ KHÔNG luôn báo lỗi khi nhận `images`. `qwen2.5:7b-instruct` trả HTTP
     400 (tốt), nhưng `gemma4:e4b` khai `capabilities: [..., "vision", ...]` mà vẫn đáp "hãy
     gửi ảnh cho tôi" — nhận tham số, phớt lờ nội dung. Nghĩa là cờ capabilities chỉ đủ để ẨN
     nút trên giao diện, không đủ để tin. Chỉ gọi thật mới biết.
  2. Model có `thinking` mà không đặt `think: False` thì toàn bộ ngân sách token rơi vào
     trường `thinking` và `content` về RỖNG. Lúc dò đầu tiên tao tưởng model mù, hoá ra chỉ là
     đọc nhầm trường.
  3. `/api/generate` với `images` cho kết quả rỗng ở model mới; `/api/chat` với
     `messages[].images` thì chạy. Đường API cũng là một biến, không chỉ model.
- **Prevention:**
  1. Khả năng phụ thuộc mô hình phải có endpoint trạng thái riêng (`GET /api/vision/status`)
     để FE ẩn lối vào, VÀ mã lỗi phân biệt được: 503 cho "máy chưa có mô hình" khác hẳn 500
     cho "code hỏng". Trộn hai cái thì không ai biết nên pull model hay đọc traceback.
  2. Chữ mô hình đọc từ ảnh phải HIỆN cho người dùng xem lại được (khối gập trong bong bóng
     tin). Đọc sai là kiểu hỏng số một; giấu nó đi thì câu trả lời lệch trông như model dốt
     chứ không phải như ảnh mờ.
  3. Ảnh hỏi-một-lần và ảnh làm-tài-liệu là hai đường khác nhau. Đường chat KHÔNG tạo dòng
     `documents`, không ingest — có test khoá đúng điều đó (`test_khong_tao_tai_lieu`).

## 2026-08-24 - Bố cục ba cột: gáy sách thay cho nút nổi, và chụp màn hình bắt được thứ đọc code không thấy

- **Bối cảnh:** hai cột bên chỉ đóng mở được dưới breakpoint `md`. Từ 768px trở lên chúng đứng cứng
  ở 252px và 326px — trên laptop 1366px khung đọc chỉ còn ~700px và không nới được. Thêm: thu gọn
  trên màn rộng, kéo đổi bề rộng, và gập khối "Tạo từ tài liệu" trong cột phải.
- **Quyết định hình thức:** cột thu gọn KHÔNG biến mất sau một nút nổi mà trở thành **gáy sách** —
  dải dọc 34px mang tên panel đặt bằng `writing-mode: vertical-rl`. Lý do: đây là "phòng đọc", thứ
  bị đẩy sang bên của một bàn đọc vẫn phải nhìn thấy và đọc được, không phải đoán bằng biểu tượng.
  Tên đặt dọc nên dải hẹp mà vẫn mang chữ thật.
- **Ba thứ chỉ CHỤP MÀN HÌNH mới thấy, đọc code không thấy:**
  1. Thanh kéo tự vẽ vạch, cộng với `border-r` sẵn có của `<aside>` thành **đường đôi 2px**. Sửa:
     ở chế độ màn rộng bỏ border của aside, thanh chia CHÍNH LÀ đường kẻ.
  2. Chữ gợi ý trong ô nhập tao viết dài thêm ("…dán ảnh đề bài vào đây…") xuống dòng trong ô cao
     46px rồi **bị xén mất nửa dòng dưới** ở 390px và 320px. CSS không đổi được nội dung
     `placeholder`, nên phải nghe `matchMedia("(min-width: 640px)")` và đổi câu theo bề rộng.
  3. Hai gáy sách đọc ngược chiều nhau vì tao xoay 180° cái bên phải cho "giống gáy sách thật".
     Nhìn vào thì lệch chứ không tinh tế. Bỏ xoay.
- **Prevention:**
  1. Việc thiết kế phải NHÌN, không suy luận. Cài playwright rồi chụp ở 320/390/1024/1366/1920 tốn
     vài phút, rẻ hơn nhiều so với đẩy một bố cục xén chữ. Chụp riêng vùng cần soi (`clip=`) thay
     vì cả trang — ảnh nhỏ, nhìn rõ chi tiết hơn.
  2. Tương tác phải kiểm bằng kịch bản, không bằng mắt: kéo, kéo quá tay để thử kẹp biên, mũi tên
     bàn phím, Enter đặt lại, thu gọn, TẢI LẠI, bung ra. Chính bước "tải lại" mới lòi ra bug mất
     trạng thái (xem `known-issues.md`) — nếu chỉ chụp ảnh tĩnh thì không bao giờ thấy.
  3. Thanh chia kéo được phải là `role="separator"` + `aria-orientation="vertical"` +
     `aria-valuenow/min/max`, và phải dùng được bằng bàn phím. Kéo chuột là lối tắt, không phải lối
     duy nhất.
  4. Kéo phải gắn listener trên `window`, không phải trên tay cầm: con trỏ chạy nhanh hơn re-render
     nên nó rời khỏi tay cầm giữa chừng và thao tác "tuột".

## 2026-08-24 - Cấu hình trỏ sai không bao giờ nổ: nó chỉ làm mọi phép đo sai thầm lặng

- **Chuỗi sự việc:** đi tìm 198 giây "im lặng" trên đường RAG → mở `BE/logs.sqlite` → thấy bản ghi
  mới nhất là 2026-08-11 → kết luận hụt rằng "không có instrumentation, phải tự thêm". Đọc kỹ
  `logger.log_db_path()` mới thấy nó neo theo `DATA_DIR`, và `DATA_DIR` đang trỏ sang
  `MemVid_New/BE` — thư mục của dự án khác. File log thật nằm ở đó, đầy đủ, và trả lời câu hỏi
  trong một truy vấn SQL: `VerifyContext` chạy **197 691 ms**, chiếm 88% toàn bộ truy vấn.
- **Root cause của việc suýt làm sai:** hai lần liên tiếp tao định KẾT LUẬN từ chỗ vắng dữ liệu.
  Lần một: "log trống nghĩa là không có logging". Lần hai (trước đó): "job `interrupted` nghĩa là
  pipeline chết". Cả hai đều sai, và cả hai đều là suy diễn từ sự vắng mặt thay vì truy tới nguồn.
- **Prevention:**
  1. Dữ liệu vắng mặt KHÔNG phải bằng chứng. Trước khi kết luận "tính năng này không tồn tại", truy
     xem đường dẫn/khoá/cờ nào quyết định nơi nó xuất hiện. Ở đây chỉ cần đọc thêm 5 dòng
     `log_db_path()` là ra.
  2. Mọi biến cấu hình trỏ đường dẫn (`DATA_DIR`, `LOG_DB_PATH`, `MD_DIR`, `USERS_DB_PATH`) phải
     được IN RA lúc khởi động. Trỏ sai không gây exception — app vẫn upload được, hỏi được, trả lời
     đúng — nên không có tín hiệu nào khác ngoài việc tự in ra. Đã thêm cảnh báo khi `DATA_DIR` nằm
     ngoài `BE_ROOT`.
  3. Chép trạng thái SQLite phải kèm `-wal` và `-shm`. Chỉ chép `.sqlite` là mất phần ghi chưa
     checkpoint, và mất im lặng.
  4. Trước khi ghi đè thư mục dữ liệu: sao lưu bên đích, và KHÔNG xoá bên nguồn. Bên nguồn còn
     nguyên là bản lui thật sự, thư mục `_backup-*` chỉ là lớp đệm.
- **Số đo thu được nhờ tìm ra chỗ đúng (truy vấn RAG 225s):**
  | Node | ms | % |
  |---|---|---|
  | VerifyContext (NLI mDeBERTa) | 197 691 | 88% |
  | RerankDocuments (bge-reranker) | 18 327 | 8% |
  | GenerateAnswer (LLM sinh chữ) | 7 427 | 3% |
  | RetrieveFAISS | 727 | 0.3% |
  | CheckSources + CacheLookup + GradeDocuments + ContextBuilder | < 30 | ~0% |
  Khâu sinh câu trả lời chỉ chiếm 3%. `NLI_TIMEOUT_SEC=90` nhưng node chạy 197s — hạn đó rõ ràng
  không phải hạn cho cả node. Đây là chỗ mổ tiếp.

## 2026-08-25 - Chấp nhận trôi extraction: bốn tầng provenance đóng băng, mỗi tầng một hàng rào

- **Việc:** PyMuPDF phiên bản hiện tại đặt dấu tổ hợp `U+0338` lệch một vị trí so với lúc đóng băng
  dataset (`Eval ̸= optional` thành `Eval̸ = optional` — cùng hiển thị "Eval ≠ optional", khác biệt
  rỗng về ngữ nghĩa). Người dùng quyết định CHẤP NHẬN và cập nhật dữ liệu cho khớp.
- **Bốn hàng rào chặn lần lượt, mỗi cái ở một tầng khác nhau:**
  1. `index_builder`: `canonical extraction changed after coordinate bridge`
  2. `bridge_imported_spans`: `evidence source unit does not exist` — vì tao đưa span ở dạng ĐÃ
     bridge; nó cần dạng TRƯỚC bridge (dựng lại từ các trường `source_*` mà span vẫn giữ).
  3. `canonical/source-unit text mismatch` — `source_units.jsonl` cũng đóng băng text trang 71.
  4. `reviewed evidence does not match source-unit boundary` — `source_evidence_text` của span là
     text người duyệt đã đọc, cũng phải khớp.
- **Cách làm tối thiểu (KHÔNG dựng lại cả candidate package — làm thế sẽ phá
  `candidate_package_hash` mà `review.py` đang kiểm):**
  - vá đúng MỘT ký tự trong `source_units.jsonl` (unit trang 71) + hash lại;
  - vá `source_evidence_text` + hash của ĐÚNG span `R17_s01`;
  - rồi để `bridge_imported_spans` của chính dự án sinh lại `canonical_documents.jsonl` và toàn bộ
    89 span. Không tự tay sửa canonical hay `coordinate_bridge`.
  - Kết quả: bridge OK 89 span / 3 record, `validate_canonical_span` 89/89 đạt.
- **Prevention:**
  1. Sửa dữ liệu nghiên cứu thì SAO LƯU TRƯỚC (`_backup-<timestamp>/` trong chính thư mục dataset)
     và vá ở tầng NGUỒN nhất, rồi để công cụ của dự án sinh lại các tầng dẫn xuất. Tự tay sửa tầng
     dẫn xuất sẽ để lại hash không nhất quán mà không hàng rào nào bắt được.
  2. `coordinate_bridge.canonical_text_sha256` là hash CẤP TÀI LIỆU (chung cho mọi span của tài
     liệu đó), không phải cấp đơn vị — kiểm trước khi đoán phạm vi ảnh hưởng.
  3. Chuỗi hàng rào này là TÍNH NĂNG, không phải phiền hà. Nó ép mọi bản ghi text mà con người từng
     đọc phải khớp với text máy đang dùng. Đừng lách bằng cách sửa `status` thành `frozen`.

## 2026-08-25 - GPU nằm ngay đó mà torch không chạm được: hai lớp chặn, cả hai đều cố ý

- **Phát hiện:** máy có **RTX 4050 Laptop 6GB**, nhưng `torch 2.5.1+cpu` — bản CPU-only, `CUDA build
  None`. Toàn bộ ablation chạy CPU: NLI 298 giây/truy vấn, cả thang E4–E7 ước 12–15 giờ.
- **Hai lớp chặn, cả hai đều là quyết định ĐÚNG cho môi trường của nó:**
  1. `requirements.txt:54` ghim `torch==2.5.1+cpu` với comment "tránh kéo CUDA toolkit trong
     Docker". Đúng cho ảnh Docker và máy chủ không GPU.
  2. Thiết bị ghim cứng `"cpu"` ở `llm_factory.get_embeddings` và `late_chunk`; còn `nli.py` KHÔNG
     đặt gì — mà `transformers` không tự chuyển model sang GPU, nên nó luôn ở CPU dù có card.
- **Bài học chính:** một lựa chọn đúng cho triển khai có thể là cái giá đắt ở máy phát triển, và
  vì nó KHÔNG gây lỗi nào nên không ai để ý. Giống hệt `DATA_DIR` trỏ sai và `content_hash` nghẹn
  thư mục: hệ thống chạy đúng, chỉ là chậm gấp 30 lần hoặc đo nhầm chỗ.
- **Cách làm đã chọn:** `shared/device.py::torch_device()` là nguồn sự thật duy nhất, mặc định
  `cpu` (KHÔNG đổi hành vi ở đâu cả), đổi bằng `TORCH_DEVICE`. Bốn chỗ trước đây tự quyết nay đều
  hỏi hàm đó. `requirements.txt` GIỮ NGUYÊN `+cpu` — torch CUDA cài riêng vào venv của máy dev.
- **Prevention:**
  1. Xin `cuda` mà torch không thấy CUDA thì **kêu MỘT lần rồi lùi về CPU**, không ném. Im lặng
     lùi về CPU là cách nhanh nhất để một lần chạy chậm gấp 30 lần mà không ai biết vì sao — đúng
     cái bẫy đã mất nhiều giờ ở `DATA_DIR`.
  2. `transformers` KHÔNG tự `.to(device)`. Đặt biến môi trường mà quên dòng đó thì model vẫn nằm
     CPU và tưởng là GPU không giúp gì. Tensor đầu vào cũng phải cùng thiết bị với model.
  3. `sentence_transformers.CrossEncoder` thì NGƯỢC LẠI — nó TỰ dò CUDA. Không nói rõ `device=` thì
     nó có thể lên GPU trong khi các model khác ở CPU: tốn VRAM ngoài dự tính và số đo không tái
     lập được. Phải đặt tường minh cả khi muốn CPU.
  4. In thiết bị lúc khởi động (`TORCH_DEVICE: cpu (torch 2.5.1+cpu, CUDA build cpu-only, ...)`).
     Cùng lý do với `DATA_DIR`: cấu hình trỏ sai không bao giờ tự báo.
- **Ràng buộc VRAM đã tính trước:** bge-m3 ~2.3GB + bge-reranker ~2.2GB + mDeBERTa ~1.1GB ≈ 5.6GB
  trên card 6GB. Ollama (qwen 4.7GB) KHÔNG ở chung được — cách chia hợp lý là model HF lên GPU,
  Ollama giữ CPU, vì sinh chữ chỉ chiếm 3% thời gian còn NLI+rerank chiếm 96%.

## 2026-08-26 - Trung bình phải mang theo mẫu số: câu không có nhãn vàng KHÔNG phải câu trả lời sai

Bộ truy vấn có 30 câu nhưng chỉ 25 câu gán được chunk vàng. Năm câu còn lại (V11–V15)
là **bẫy cố ý**: `gold_status` của chúng là `insufficient_evidence` (4 câu) hoặc
`ambiguous` (1 câu) — tài liệu KHÔNG chứa câu trả lời, và hành vi đúng của hệ thống là
từ chối. Không có chunk vàng để gán, nên `retrieval_metrics` trả recall 0 và tầng gộp
cộng cả năm số 0 vào trung bình.

Kết quả: mọi chỉ số truy hồi trong `aggregate_metrics.json` thấp hơn sự thật ~14 điểm
phần trăm (`E0_bm25_R1` 0.6976 thay vì 0.8371). Không có exception, không có cảnh báo.
Đây là dạng sai nguy hiểm nhất trong đo đạc: **con số vẫn hợp lý**, chỉ là sai.

Ba điều rút ra:

1. **Không có gì để truy hồi thì không thể trượt.** Câu không trả lời được phải đo
   bằng thước khác — tỷ lệ TỪ CHỐI — chứ không phải recall. Nhét chúng vào mẫu số
   recall là chấm hệ thống điểm liệt cho đúng cái việc mình muốn nó làm. Loại khỏi
   mẫu số, và nói rõ đã loại câu nào.
2. **`mean` trần trụi là số nửa vời.** Ghi kèm `n_queries` / `n_scored` / `n_no_gold` /
   `no_gold_query_ids` để việc loại trừ nhìn thấy được từ chính file kết quả, không phải
   một quy ước ngầm nằm trong đầu người chạy. Người đọc luận văn sáu tháng sau (kể cả
   chính mình) không đọc được quy ước ngầm.
3. **Đừng chạy lại nhiều giờ chỉ để đổi phép trung bình.** Dữ liệu từng truy vấn đã nằm
   trong `retrieval.jsonl`; thứ sai là bước gộp. `BE/scripts/tinh_lai_aggregate.py` bù
   cột `n_relevant` rồi tính lại — 14 run trong vài giây, khớp từng chữ số với bảng đã
   công bố. Tách "đo" khỏi "gộp" để sửa được gộp mà không đụng đo.

Liên quan: [[chay-thang-E-tren-GPU]] — bảng số E0–E3 trong `docs/KET_QUA_THUC_NGHIEM.md`
vốn đã tính tay theo n=25, nên bảng KHÔNG đổi; thứ đổi là harness giờ tự làm đúng.

## 2026-08-26 - GPU 6 GiB không đủ cho cả torch lẫn Ollama: chọn bên nào được lợi 600 lần

RTX 4050 Laptop có 6.0 GiB. Ba model torch nạp cùng lúc đã ăn **5.21 GiB** đỉnh
(bge-m3 2.3 + reranker 2.1 + mDeBERTa 0.55, fp32). qwen2.5:7b-instruct cần 4.68 GiB.
Không thể cùng ở trên GPU — phải chọn.

Đo trước khi chọn, cả hai chiều:

| | CPU | GPU | lợi |
|---|---|---|---|
| NLI mDeBERTa | ~298 s/truy vấn | 0.50 s / 3 cặp | ~600× |
| rerank 20 cặp | 9.52 s | 1.49 s | 6.4× |
| sinh qwen2.5:7b | 9.1 tok/s | 27.3 tok/s | 3× |

Đưa torch lên GPU và đẩy Ollama xuống CPU: mất ~22 s mỗi truy vấn ở khâu sinh, đổi lại
bỏ được ~298 s mỗi truy vấn ở khâu NLI. Cho E4–E7 × 30 câu: **~10 giờ xuống ~1 giờ**.
Chiều ngược lại (giữ Ollama trên GPU) tiết kiệm 45 phút và trả giá 10 giờ.

Bài học không phải "GPU nhanh hơn" mà là: **tăng tốc thứ đang chiếm phần lớn thời gian,
không phải thứ dễ thấy nhất.** Sinh câu trả lời là thứ người dùng nhìn thấy chạy chậm,
nên bản năng là tăng tốc nó. NLI chạy im lặng trong nền và ăn 92% thời gian.

Thứ tự nạp tự lo phần còn lại: pipeline chạm rerank/NLI TRƯỚC khi chạm bộ sinh, nên
torch giành VRAM trước và bộ lập lịch của Ollama tự thấy hết chỗ rồi tự đẩy layer xuống
CPU. Không cần ép `num_gpu: 0`. Chỉ cần `ollama stop <model>` trước khi chạy để nó
không giữ chỗ sẵn từ phiên trước.

Giữ fp32 dù fp16 tiết kiệm ~1.4 GiB: E0–E3 trên R1 đã chạy fp32 (trên CPU), đổi dtype
giữa chừng là thêm một biến không kiểm soát vào đúng cái thang đang so sánh.

## 2026-08-26 - Đọc 170 ký tự đầu rồi gán nhãn: lời cải chính nằm ở câu CUỐI

Chấm tay 40 câu trả lời cho 5 truy vấn bẫy (không trả lời được). In 170 ký tự đầu mỗi
câu, đọc, gán nhãn "có từ chối / không từ chối". Kết luận rút ra: "V11, V12, V13 không
nấc nào từ chối".

Sai. Bộ chấm LLM đọc TOÀN VĂN cho ra số khác, và tao đã kết luận vội là **nó** hỏng —
"đếm nhầm câu rào giữa bài là từ chối". Đọc lại nguyên văn thì hoá ra ngược lại: câu
trả lời của E4/E5 dài 1000–1250 ký tự, trả lời đầy đủ, rồi **câu cuối cùng** mới viết
"Tuy nhiên, trong tài liệu cung cấp, không có thông tin cụ thể về...". Lời cải chính
nằm ngoài cửa sổ 170 ký tự. Bộ chấm đúng, tao sai — hai lần: sai nhãn, rồi sai cả khi
đổ lỗi cho bộ chấm.

Ba điều rút ra:

1. **Cắt ngắn để đọc là một phép đo, và phép đo đó có sai số.** Cắt ở đầu bài giả định
   thông tin quyết định nằm ở đầu bài. Với văn bản do LLM sinh, giả định đó SAI theo
   một hướng có hệ thống: model được huấn luyện để trả lời trước, dè dặt sau. Muốn xem
   nhanh thì in **cả đầu lẫn đuôi**, đừng chỉ đầu.
2. **Khi cách đo tự động lệch với cách đo tay, đừng mặc định cách tay đúng.** Trước đó
   trong cùng phiên, một regex đã chấm sai thật (bắt "không nhất quán" thành từ chối),
   nên khi bộ chấm LLM lệch tiếp, phản xạ là quy cho nó. Cách duy nhất phân xử: mở
   nguyên văn ra đọc. Mất 2 phút, đảo ngược một kết luận đã viết vào tài liệu.
3. **Nhị phân là sai khung.** Không phải "từ chối / không từ chối" mà ba nhóm: từ chối
   sạch · trả lời rồi rút lại · trả lời hẳn. Nhóm giữa mới là phát hiện đáng giá: các
   tầng trên E3 không dạy hệ thống im lặng, chúng dạy nó **nói xong rồi cải chính** —
   vô dụng với người đọc dừng ở đoạn đầu. Ép hai nhóm vào một nhãn là xoá mất kết quả.
   Số của hai cách chấm khớp tuyệt đối khi hiểu đúng: `tự động = sạch + rút lại`.

Liên quan: [[trung-binh-phai-mang-theo-mau-so]] — cùng một dạng lỗi, dùng sai thước rồi
đọc ra kết luận về hệ thống.

## 2026-08-26 - Hai mức song song phải hỏi nhau, đừng để hai biến env "tự khớp"

Mindmap enrich chạy 2 nhánh song song (`MINDMAP_ENRICH_PARALLEL=2`). Cổng LLM
in-process cho 1 lời gọi một lúc (`MAX_CONCURRENT_LLM_CALLS=1`). Hai con số này nằm ở
hai file khác nhau, do hai người khác nhau đặt, vì hai lý do khác nhau — và không ai
sai riêng lẻ. Ghép lại thì nhánh thứ hai xếp hàng, chờ quá 180 giây rồi ném
`LLM busy (in-process)`.

Ba điều rút ra:

1. **Song song nhiều hơn tầng dưới cho phép không nhanh hơn — nó HỎNG.** Không phải
   chậm hơn, không phải xếp hàng êm: bên thua chờ đủ timeout rồi ném lỗi, và lỗi đó
   bị nuốt thành cờ `degraded`. Kết quả là một sơ đồ rỗng kèm trạng thái `done`.
2. **Cách sửa đúng là DẪN XUẤT, không phải đồng bộ.** Đặt `MINDMAP_ENRICH_PARALLEL=1`
   cho khớp là sửa triệu chứng: ai đó chỉnh cổng LLM lên 4 tháng sau là lệch lại.
   `llm_factory.inproc_slots()` phơi số slot ra, `_enrich_parallel()` kẹp theo nó.
   Một nguồn sự thật, không cấu hình nào tự mâu thuẫn được nữa.
3. **Lỗi sát mép là loại tệ nhất.** Chạy enrich riêng lẻ, nhánh 2 chờ **179 giây**
   rồi lọt — thiếu đúng 1 giây là hỏng. Nên nó "lúc được lúc không" tuỳ máy bận, và
   người dùng báo "khi thì ra khi thì không" thay vì một lỗi tái hiện được. Thấy một
   con số đo được nằm trong vòng 5% của một ngưỡng timeout thì coi như đã hỏng, đừng
   coi là đã qua.

## 2026-08-26 - Config chết trông y hệt config sống

`.env` có 14 biến `MINDMAP_*` mà không dòng code nào đọc: `MINDMAP_TIMEOUT_SEC`,
`MINDMAP_MODEL_QUALITY`, `MINDMAP_MAX_NODES`, `MINDMAP_JOB_TIMEOUT_*`... Tên đúng
quy ước, giá trị hợp lý, có chú thích tiếng Việt tử tế phía trên. Không cách nào
phân biệt với 4 biến thật nếu không grep.

Tác hại không phải là thừa vài dòng. Là **hướng người sửa lỗi đi sai đường**: gặp
mindmap chậm, mở `.env`, thấy `MINDMAP_TIMEOUT_SEC=240`, chỉnh lên 600, chạy lại,
vẫn chậm — và giờ tin rằng "đã thử tăng timeout rồi, không phải do timeout".

Quy tắc từ nay: biến env chỉ được nằm trong `.env.example` khi có **một file mã
nguồn đọc nó**. Khi gỡ, để lại một khối chú thích nói rõ biến nào sống và file nào
đọc — người sau đọc `.env` sẽ tự định hướng được thay vì phải grep lại từ đầu.

Liên quan: [[cau-hinh-tro-sai-khong-bao-gio-no]] — cùng họ, cấu hình sai không gây
lỗi, chỉ làm mọi thứ lệch âm thầm.

## 2026-08-26 - `submit()` là "chạy ngay": báo tiến trình phải đặt TRƯỚC nó

Vá chỗ enrich im lặng 166 giây bằng một dòng `progress_cb(30, "nhánh 1/3...")`. Đặt
nó ngay **sau** `futs = {ctx_submit(ex, _run, b): b for b in branches}` — nhìn thì
hợp lý: "submit xong rồi báo là đang chạy".

Sai. `submit()` không xếp hàng chờ ai gọi; worker thread bắt đầu chạy **ngay trong
lúc** dict comprehension còn đang dựng. Với `max_workers=1` thì thread đó có thể vào
tới lời gọi LLM trước khi luồng chính kịp chạy dòng `progress_cb`. Kết quả: vẫn im
lặng, nhưng bây giờ im lặng **không tất định**.

Test bắt được, và cách nó bắt mới là điều đáng nhớ: chạy riêng thì XANH, chạy chung
với `llm_factory` thì ĐỎ, tỷ lệ 2/3. Phản xạ đầu tiên là đổ cho ô nhiễm giữa các test
(và có ô nhiễm thật — fixture ghi thẳng `os.environ`, đã sửa riêng). Nhưng dọn ô
nhiễm xong vẫn đỏ. Thứ `pytest-randomly` làm không phải là gây lỗi mà là **đổi thứ
tự chạy đủ nhiều để một cuộc đua lộ ra**.

Hai điều rút ra:

1. **Mốc thời gian phải đặt trước hành động, không phải sau.** "Bắt đầu X" báo trước
   khi khởi động X. Đặt sau là mở một cửa sổ đua đúng bằng thời gian giữa hai dòng.
2. **Test nhấp nháy không phải phiền toái — nó là kết quả đo.** Ở đây nó chỉ thẳng
   vào một lỗi thật trong chính bản vá vừa viết. Đánh dấu `flaky` rồi bỏ qua là vứt
   đi phát hiện duy nhất mình có.
## 2026-09-02 - Bản đồ nhúng nuốt con lăn: trang cuộn được mà người dùng không chạm tới được

- **Triệu chứng người dùng mô tả là "trang chết cứng", nhưng trang KHÔNG hỏng.**
  `StudyShell` có `overflow-y-auto`, DOM cuộn được bình thường. Thứ hỏng là **đường đi
  của sự kiện**: `react-d3-tree` gắn d3-zoom lên `<svg>`, d3-zoom nghe `wheel` rồi
  `preventDefault`, và canvas cao `min(70vh, 640px)` nên con trỏ gần như luôn nằm trên
  nó. Mọi cú lăn bị lấy mất để phóng cây.

- **Đừng tìm lỗi cuộn ở thuộc tính CSS trước.** Phản xạ đầu tiên là grep
  `overflow-hidden` / `h-screen` — và ở đây phản xạ đó dẫn sai đường: `MainLayout` có
  `h-screen overflow-hidden` trông rất đáng ngờ, nhưng trang StudyMap **không nằm trong**
  MainLayout (route độc lập trong `App.jsx`). Kiểm cây route trước khi kết tội bố cục.

- **Ba tầng phải phân biệt khi gỡ lỗi cuộn:** (1) DOM có vùng cuộn không; (2) vùng cuộn
  có cao hơn cha không; (3) **có ai nuốt sự kiện không**. Tầng ba là tầng hay bị bỏ qua
  nhất, và là tầng duy nhất mà DevTools "Elements" không cho thấy.

- **Cuộn thuộc về TRANG; phóng bản đồ phải là chủ ý.** Luật này có ở mọi bản đồ nhúng
  (Google Maps, Figma) vì nó giải đúng xung đột: một vùng tương tác lớn nằm giữa một
  trang dài. Cách chặn: nghe `wheel` ở **pha capture** của thẻ bọc — capture chạy TRƯỚC
  listener trên phần tử con, nên `stopPropagation()` là đủ. **Không** gọi
  `preventDefault`: đó chính là thứ phải trả lại cho trình duyệt.

- **Đổi luật tương tác thì phải nói ra.** "Ctrl + lăn để phóng" không ai đoán được. Một
  dòng nhãn cạnh bản đồ là phần bắt buộc của bản sửa, không phải phần thêm cho đẹp. Và
  chỉ hiện ở khổ rộng — máy cảm ứng không có con lăn, câu đó vô nghĩa ở đó. (Lần đầu tôi
  viết nhầm thành `lg:hidden`, tức ẩn đúng chỗ cần hiện.)

- **Kho đã có bản sắc thì việc của mình là nắn, không phải thay.** `--brand-rgb: 178 58 46`
  là màu con dấu son, chữ đọc là `Spectral`, và comment trong mã gọi các vùng là "phòng
  đọc" / "kệ trái" / "gáy sách". Khi được yêu cầu "học theo app khác cho đẹp", lấy
  **pattern tương tác** (bản đồ nhúng, thanh hành động dính đáy, dấu hiệu còn nội dung)
  chứ đừng lấy **phong cách** — thay palette/font bằng thứ vay mượn là cách nhanh nhất
  biến một sản phẩm có giọng riêng thành một sản phẩm giống mọi sản phẩm khác.

## 2026-09-02 - Giả thuyết hợp lý + có số hậu thuẫn vẫn có thể sai; ba dòng đo đổi cả hướng sửa

- **Ca mẫu:** quiz ra 2/10, JSON của model bị cắt. Giả thuyết "output vượt trần
  `num_predict=3000`" giải thích được MỌI triệu chứng, và còn có sẵn một khối comment
  ngân sách token trong `generator.py` để hậu thuẫn. Đo ba mức (3/5/8 câu) mất ba phút:
  một câu tốn ~230 token nên 10 câu ≈ 2400 — **trong** trần; và ca hỏng lại là ca **ngắn
  nhất** (920 token). Giả thuyết sai. Nếu tin nó, tôi đã nâng `num_predict` hoặc cắt ngữ
  liệu — đánh đổi ngân sách để chữa một thứ không hỏng, rồi vẫn ra 2/10.

- **Dấu hiệu nhận ra giả thuyết sai loại này:** nó dự đoán quan hệ ĐƠN ĐIỆU (càng dài
  càng dễ hỏng) mà dữ liệu lại không đơn điệu (3 OK, 5 hỏng, 8 OK). Khi ba điểm đo không
  xếp thành một đường, nguyên nhân không phải cái thang mình đang đo.

- **Tầng parse thất bại: hỏi "còn cứu được gì không" trước khi vứt.** `repair_json_text`
  đòi một khối `{...}` cân bằng cho CẢ tài liệu, nên 2485 ký tự output — trong đó có
  những câu hỏi đã viết xong đàng hoàng — bị ném đi sạch. Một lượt gọi LLM là một phút
  CPU và một lần chờ của người dùng; `json.loads` hỏng không có nghĩa là mọi thứ trong
  chuỗi đó đều hỏng.

- **Quét cấu trúc lồng nhau thì dùng NGĂN XẾP, đừng dùng bộ đếm mức ngoài cùng.** Bản
  đầu của tôi chỉ gom object ở mức 0 — và khi output bị cắt thì object ngoài cùng KHÔNG
  BAO GIỜ đóng, nên kết quả luôn rỗng. Đúng thứ cần cứu nằm lồng bên trong cái không đóng
  được đó.

- **Test xanh không chứng minh module chạy được.** `cat >>` đẩy hai hàm mới xuống dưới
  khối `if __name__ == "__main__": demo()`; pytest xanh (nó import module) còn
  `python -m ...` thì `NameError`. Kho này có lệ `demo()` self-check đúng để bắt lớp lỗi
  đó — phải chạy nó, không chỉ chạy pytest.

- **Bảo model "đừng lặp" thì phải cho nó thấy TẤT CẢ những gì nó đã viết.** Lượt bù chỉ
  liệt kê câu được nhận (2), giấu 12 câu vừa bị loại — rồi ngạc nhiên vì model viết lại
  đúng 12 câu đó. Đây là thông tin thiếu ở phía mình, không phải model bướng.

## Tài liệu của nhà cung cấp không phải là hợp đồng — đo cái endpoint thật (2026-09-03)

**Ca mẫu:** thêm provider FPT AI. Spec tôi nhận ghi rõ, kèm nhãn "ĐÃ XÁC MINH", rằng
FPT bọc kết quả trong `data`: `body["data"]["choices"][0]["message"]["content"]`. Viết
parser đúng theo đó. Lần gọi thật đầu tiên `gpt-oss-120b` trả **hình dạng OpenAI phẳng**,
không có `data`.

**Root cause của lỗi khó thấy:** parser ném `RuntimeError`, vòng fallback bắt được rồi
chuyển sang Ollama. Tôi nhận một câu trả lời dài 389 ký tự và suýt ghi "FPT PASS" —
câu đó là của Ollama. Vòng fallback biến một lỗi tích hợp thành **thành công giả**:
người dùng vẫn thấy câu trả lời, log vẫn sạch, không ai biết FPT chưa từng chạy.

**Cách bắt:** ép danh sách provider xuống đúng một phần tử trước khi tin kết quả smoke
test — `OLLAMA_HOST=''` + `GEMINI_API_KEY=''` cho `PROVIDERS == ['fpt']`. Không còn
đường lui thì kết quả nói thật.

**Phòng ngừa:**
- Mọi smoke test một provider MỚI phải chạy với fallback bị cắt. Xanh khi còn fallback
  không chứng minh gì.
- Parser đọc CẢ HAI hình dạng (`data.choices` lẫn `choices`), có test cho từng cái —
  vì bên cung cấp có thể đổi lại bất cứ lúc nào và không ai báo.
- Thông báo lỗi ghi rõ đã thử những đường nào (`"đã thử cả data.choices lẫn choices"`),
  để lần sau đọc log là biết ngay chứ không phải đọc mã.

## Một cổng không đủ: `RERANK_BACKEND=fpt` mà `RERANK_ENABLED=0` thì vẫn là Identity (2026-09-04)

Đặt xong `RERANK_BACKEND=fpt` + `FPT_AI_RERANK_MODEL` trên production, kiểm lại bằng
cách chạy `get_reranker()` với "đúng env production" trên máy — ra `FptReranker`, xanh.
Nhưng bản sao env đó **thiếu một biến**: production có `RERANK_ENABLED=0`, còn mặc
định trên máy là `1`. `get_reranker()` kiểm `rerank_enabled` TRƯỚC khi nhìn tới
backend, nên production vẫn là `IdentityReranker`.

- **Bài học:** "sao y env production" phải lấy TỪ production, không phải liệt kê những
  biến mình nhớ là có liên quan. Biến làm hỏng là biến không nghĩ tới.
- **Cách bắt rẻ nhất:** đọc cả bảng env của service rồi so, thay vì set từng biến theo
  trí nhớ. Một lệnh gọi API thay cho một giả định.
- **Đo hai chiều mới là đo:** `RERANK_ENABLED=0 -> IdentityReranker`,
  `RERANK_ENABLED=1 -> FptReranker`. Chỉ chạy chiều mong đợi thì không phân biệt được
  "cấu hình đúng" với "may mà mặc định đúng".

## Số chiều không phải danh tính của một không gian vector (2026-09-04)

`BAAI/bge-m3` và `Vietnamese_Embedding` (bản fine-tune từ chính nó trên FPT
Marketplace) **đều 1024 chiều**. Hàng rào duy nhất trong `store._load_index` là
`idx.d != dim`. Nghĩa là đổi sang model kia thì index cũ nạp trót lọt, truy vấn chạy
bình thường, và kết quả là rác — không một dòng log nào.

Cùng lý do, chiến lược pool cũng nằm trong danh tính: cùng bge-m3 nhưng `mean_late` và
`encode` cho hai không gian khác nhau (đã có một buổi debug về đúng chuyện đó,
2026-09-01).

- **Hàng rào phải so BỘ BA** provider + model + strategy, ghi vào `__meta__` v1.2.
- **Thiếu metadata KHÔNG được mặc nhiên là tương thích.** Index 1.0 không ghi gì để
  so, nhưng vẫn kết luận được: provider `fpt` chưa tồn tại trong mã cho tới hôm nay,
  nên index ấy không thể do nó dựng. Đây là suy luận, không phải phỏng đoán — khác hẳn
  với "không biết thì cho qua".
- **Khoá cache phải mang danh tính.** `_vs_cache_key()` chỉ gồm mtime/size của file
  nên một vectorstore đã cache sống sót qua việc đổi cấu hình embedding: cache trả lời
  trước, hàng rào không bao giờ chạy. Hàng rào đặt sau cache là hàng rào không tồn tại.
- **Lệch thì TỪ CHỐI, không xoá.** Truy hồi rỗng là kết quả trung thực; truy hồi bằng
  vector của model khác thì không. Index là dữ liệu, dựng lại là quyết định của người
  vận hành.

## `text/event-stream` không khai charset → requests giải mã UTF-8 bằng latin-1 (2026-09-04)

Stream của FPT trả `content-type: text/event-stream` KHÔNG kèm charset. Theo mặc định
của HTTP, `requests` đặt `r.encoding = "ISO-8859-1"`, và `iter_lines(decode_unicode=True)`
dùng đúng giá trị đó: "Quang hợp" thành "Quang há»£p".

- **Chỉ đường stream dính.** Đường non-stream dùng `r.json()`, tự lo UTF-8 — nên test
  và smoke test của bản đồng bộ đều xanh trong khi bản stream hỏng.
- **Hỏng theo kiểu tệ nhất:** chữ vẫn ra, độ dài vẫn đúng, chỉ mất sạch dấu. Trên một
  ứng dụng tiếng Việt. Không exception nào để bắt.
- **Sửa:** ép `r.encoding = "utf-8"` trước khi `iter_lines`. Test regression phải mô
  phỏng CẢ luật giải mã của `requests` (đối tượng giả khởi tạo `encoding` là
  ISO-8859-1 rồi tự decode), nếu không nó xanh cả khi chưa sửa — đã kiểm bằng cách gỡ
  dòng sửa và thấy test đỏ.

## Hai đường gọi LLM song song thì sửa một đường không sửa được đường kia (2026-09-04)

Thêm provider FPT vào `ask_ai` xong, tưởng đã xong. `get_llm()` là một hàm KHÁC, và nó
hardcode `_ollama_chat_llm` với docstring ghi thẳng "luôn dùng Ollama local". Năm đường
production đi qua nó — trong đó có bộ sinh câu trả lời RAG của `/query`.

Hậu quả nhìn từ ngoài: quiz chạy được ở production, `/query` thì không. Cùng một ứng
dụng, hai kết cục, và không có gì ở tầng cấu hình để nhìn ra vì `Active providers:
['fpt']` vẫn in ra đúng.

- **Đếm số nơi trả lời cùng một câu hỏi.** Ở đây là ba: `llm_factory.PROVIDERS`,
  `shared.config._compute_providers`, `local_providers.ProviderPool`. Chỉ cái đầu được
  cập nhật; hai cái sau là mã chết nên không hỏng — hôm nay.
- **Test ràng chúng với nhau** rẻ hơn nhiều so với việc phát hiện lệch qua triệu chứng.

## Thẩm định phải chạy ĐÚNG loader của production, không phải một loader gần giống (2026-09-04)

Hàm thẩm định artifact index bản đầu mở `index.faiss` bằng `faiss.read_index`, so số
chiều, so số vector, so danh tính — nghe đủ. Nó bỏ sót `index.pkl` hoàn toàn, vì
`read_index` không cần file ấy.

Nhưng production nạp index bằng `FAISS.load_local`, và pickle hỏng chỉ lộ ra lúc hàm
đó giải mã. Nên một `index.pkl` hỏng đi lọt qua thẩm định, được **thăng cấp**, đè lên
index đang phục vụ, rồi mới hỏng: `load_vectorstore()` trả None, truy hồi tụt xuống
nhánh dự phòng, và lần ingest kế tiếp đè mất luôn index.

- **Bài học:** "đã kiểm" chỉ có nghĩa nếu kiểm bằng chính đường mà production đi. Một
  kiểm tra gần giống cho cảm giác an toàn ở đúng chỗ nguy hiểm nhất — ngay trước bước
  không lùi được.
- **Cách bắt:** test phải phá đúng file mà kiểm tra kia không đọc, rồi khẳng định vẫn
  bị từ chối. Test "artifact hợp lệ thì nạp được" xanh trong cả hai bản.
- **Nạp thử ở STAGING**, trước khi thăng cấp — hỏng thì index đang phục vụ chưa bị
  đụng tới.

## Cùng một cờ, ba lần chặn nhầm (2026-09-04)

`SKIP_MODEL_LOAD=1` nghĩa là "đừng nạp weight vào tiến trình này" — nó tồn tại vì
Render free có 512MB. Ba chỗ đã dùng nó như công tắc TẮT HẲN năng lực:

    rerank.get_reranker          -> Identity, kể cả khi backend là API từ xa
    llm_factory.get_embeddings   -> FakeEmbeddings, kể cả khi provider là FPT
    hybrid.retrieve_faiss_only   -> trả [] ngay dòng đầu

Cái thứ ba tệ nhất vì nó nằm thẳng trong đường truy hồi: bật FPT embedding, có index
hợp lệ, mà nửa FAISS của truy hồi lai vẫn im lặng biến mất — chỉ còn BM25, không lỗi
nào, không log nào. Chất lượng kết quả tụt mà không có triệu chứng nào để lần ra.

- **Dấu hiệu chung:** một cờ nói về TÀI NGUYÊN (RAM, đĩa, thời gian nạp) bị đọc như
  một cờ nói về TÍNH NĂNG. Mỗi lần thêm một provider từ xa, mọi chỗ đọc cờ ấy lại sai
  thêm một lần.
- **Cách tìm hết:** `grep SKIP_MODEL_LOAD` rồi hỏi từng chỗ "cái này chặn việc nạp,
  hay chặn việc dùng?". Hai lần đầu tôi sửa từng chỗ khi gặp; lần thứ ba mới nhận ra
  phải quét cả kho.

## Hai URL khác nhau không có nghĩa là hai database khác nhau (2026-09-04)

`BE/.env` có `DATABASE_URL` cổng 6543; production có cổng 5432. Nhìn qua là hai thứ
khác nhau, nên suốt nhiều tuần không ai hỏi lại. Supabase mở **cùng một database** ở
cả hai cổng — 6543 là transaction pooler, 5432 là session pooler. Bộ test đã tạo và
**xoá cứng** dữ liệu production suốt thời gian đó.

- **So sánh phải chuẩn hoá về thứ định danh, không phải chuỗi.** Đích của một kết nối
  DB là (host, tên database). Cổng là cách vào; user/mật khẩu là ai vào. Hai cái sau
  không được nằm trong danh tính — bản đầu của tôi đưa user vào và test bắt ngay: hai
  tài khoản khác nhau trỏ cùng một database sẽ lọt qua hàng rào.
- **Dấu hiệu để nghi ngờ:** một cấu hình "test" và một cấu hình "production" khác nhau
  ở đúng MỘT trường. Trùng hợp thì hiếm; hai bản sao của cùng một thứ thì thường.
- **Chỗ đáng tìm:** conftest KHÔNG ghi đè biến kết nối. Nếu bộ test không tự nói nó
  nối vào đâu, nó đang nối vào bất cứ đâu môi trường bảo.

## Sửa một hàng rào thì phải hỏi nó chặn được đường vòng nào (2026-09-04)

Thêm hàng rào "TEST_DATABASE_URL không được trùng DATABASE_URL" xong, tôi đặt CI cấp
cả hai biến trỏ vào cùng container ephemeral — và hàng rào sẽ chặn chính CI.

Cách sửa đúng không phải nới hàng rào, mà là **bỏ hẳn thứ để rơi về**: CI không đặt
`DATABASE_URL` ở mức job nữa, chỉ đặt cho hai bước không phải pytest. Không có gì để
rơi về thì không cần hàng rào nào bắt được đường rơi.

Nới hàng rào bằng một cờ "cho phép trùng" cũng chạy, nhưng nó tạo ra đúng cái công tắc
mà một ngày nào đó ai đó bật ở máy mình cho tiện.

## Nguồn gốc dữ liệu nằm ở trường server tự ghi, không ở trường người dùng đặt (2026-09-04)

Ba vòng trước tôi phân loại 11 tài liệu production bằng email chủ sở hữu, tên file và hình
dạng hành vi — rồi tự ghi vào bằng chứng rằng những thứ đó "không phải bằng chứng". Đúng,
và vì thế 5/11 kẹt ở AMBIGUOUS.

Thứ gỡ được nút không phải suy luận kỹ hơn mà là tìm ra một trường **client không chạm
được**: `metadata_json->>'input_path'` do handler upload ghi từ filesystem của chính tiến
trình đang chạy. Một dòng SQL trả lời xong câu hỏi mà ba vòng suy luận không trả lời nổi.

Cách nhận ra trường như vậy: hỏi "ai ghi giá trị này". Email, tên file, nội dung — người
dùng ghi. `input_path`, `created_at`, `file_size` — server ghi. Chỉ nhóm sau mới dùng để
truy nguồn gốc được.

Bài học phụ, đắt hơn: kết quả là **không hàng nào do production nạp**. Suốt mấy phase tôi
gọi nó là "DB production" và đi tìm xem tài liệu nào trong đó là thật. Câu hỏi đúng lẽ ra
phải hỏi từ đầu là "database này đã bao giờ nhận một lượt upload từ production chưa".

## "Database production" là một cái tên, không phải một phép đo (2026-09-04)

Suốt sáu phase tôi gọi một database là production vì `BE/.env` gọi nó thế. Hai phép đo
lật ngược cả hai nửa của cái tên đó:

- `metadata_json.input_path` cho thấy **không tài liệu nào** trong đó do service
  production nạp — nó là kho dev.
- Log đăng ký của Render cho thấy production **không còn ghi vào nó** từ 2026-09-03
  17:17 UTC — nên nó cũng không còn là database của production.

Cái tên sai theo cả hai chiều cùng lúc, và không phép suy luận nào từ trong kho mã phát
hiện được: cả hai câu trả lời đều nằm ở dấu vết vận hành (một cột do server ghi, một dòng
log HTTP), không nằm trong mã.

Bài học thao tác: khi một môi trường được xác định bằng một biến bí mật mà công cụ không
đọc được, đừng suy luận nó — hãy tìm một **sự kiện có mặt ở cả hai bên** rồi khớp dấu thời
gian. Hai lượt `register` khớp đến 0,27 giây chứng minh được nhiều hơn mọi lập luận về tên
host. Và khi cùng phương pháp ấy cho kết quả ngược ở một mốc thời gian khác, câu trả lời
đúng là "đã đổi", không phải chọn nửa nào mình thích.

## Vắng mặt chỉ là bằng chứng khi kho dữ liệu không xoá (2026-09-04)

Tôi kết luận "production đã đổi database" vì sáu lượt `register` trả 201 mà không thấy
hàng `users` nào. Kết luận đó sai, và cái sai không nằm ở phép đo — phép đo đúng: không
có hàng nào thật.

Nó nằm ở giả định ngầm rằng thứ gì được tạo thì còn đó. Database này đã xoá cứng khoảng
1.397 tài liệu trong vòng đời của nó, vì bộ pytest chạy thẳng vào đó nhiều tuần. Trong một
kho như thế, "không tìm thấy" là trạng thái mặc định của mọi hàng tạm.

Cách kiểm giả định đó rẻ hơn cả suy luận ban đầu: đếm số `document_id` từng xuất hiện
trong `jobs` (1401) so với số tài liệu còn sống (11). Một truy vấn, và nó lật ngược kết
luận.

Đối xứng đáng nhớ: cùng một phiên, bằng chứng KHẲNG ĐỊNH của tôi (hai lượt đăng ký khớp
đến 0,27 giây) đúng, còn bằng chứng PHỦ ĐỊNH sai. Trong hệ thống có xoá, hai loại bằng
chứng đó không cùng độ tin cậy.

## Cái quyết định quyền thì đừng để nó là tham số của hàm (2026-09-04)

`ingest_origin` là nhãn quyết định một tài liệu có được vào index production hay không.
Cách viết hiển nhiên là cho `repository.create(..., ingest_origin=...)` rồi để route
truyền vào. Nó chạy, nó test được, và nó sai.

Sai vì tham số là một cái ống: hôm nay route tự tính giá trị, ngày mai ai đó thêm
`request.form.get("ingest_origin")` cho tiện, và nhãn quyết định quyền trở thành thứ
client đặt được. Không cần ai cố tình — chỉ cần một người thấy cái tham số ở đó và nghĩ
nó để dùng.

Cách viết đúng: hàm tự hỏi tiến trình của chính nó, và KHÔNG có tham số nào cho việc đó.
Test khoá lại bằng `inspect.signature` — không phải grep chuỗi, mà là khẳng định cấu trúc:
không tham số nào tên chứa "origin".

Quy tắc rút ra: giá trị nào quyết định quyền thì phải sinh ra ở nơi nó được tin, và đường
từ request tới nơi đó phải KHÔNG TỒN TẠI — chứ không phải tồn tại mà hiện chưa ai đi.

## Xem trước phải xem trước cái SẼ xảy ra, không phải cái vừa đọc được (2026-09-04)

`--dry-run` của rebuild in "Chunk đọc từ Postgres: 192". Con số đúng, câu hỏi sai. Thứ
người ta chạy dry-run để biết là "tôi sắp embed bao nhiêu, tốn bao nhiêu" — mà hàng rào
allowlist nằm sau đó, bên trong hàm rebuild, nên đáp án thật là 3.

Một xem trước lệch 64 lần theo hướng phóng đại thì vô hại về tiền nhưng độc về niềm tin:
lần sau người đọc thấy 192 rồi thấy hoá đơn 3, họ sẽ ngừng tin cả hai con số.

Quy tắc: nếu một bước lọc nằm giữa "đọc" và "làm", thì bản xem trước phải chạy qua đúng
bước lọc đó. Xem trước dùng chung đường với việc thật, hoặc nó không phải xem trước.

## Khoá chỉ có ở production nghĩa là mắt xích đó chỉ chứng minh được ở production (2026-09-04)

Kế hoạch của tôi là dựng index FPT từ máy dev, đọc ngữ liệu qua DB dùng chung. Đọc DB thì
được — khoá thì không: `FPT_AI_API_KEY` cố ý chỉ nằm trong Render.

Đáng lẽ phải phát hiện điều này ở bước lập kế hoạch chứ không phải sau khi đã upload xong
tài liệu production. Cách kiểm rẻ: trước khi dựng kế hoạch có bước gọi API trả tiền, liệt
kê từng bí mật mà bước ấy cần và hỏi "bí mật này có ở nơi tôi định chạy không".

Không có khoá thì lựa chọn đúng là DỪNG, không phải dựng một index `bge-m3` rồi gọi nó là
index production. Hàng rào đã nói thẳng ("index sẽ mang danh tính model cục bộ") — và cả
chuỗi phase vừa rồi tồn tại chính là để câu cảnh báo đó không bị bỏ qua.

## Nhãn phải hỏi vật, đừng hỏi cấu hình (2026-09-04)

`document_chunks.embedding_model` ghi tên model lấy từ `EMBEDDING_MODEL_NAME`. Hợp lý
khi viết: biến đó "là" model đang dùng. Nhưng nó chỉ là ý định, còn `get_embeddings()`
mới là thực tế — và khi FPT được bật, thực tế rẽ sang một nhánh không đọc biến đó.

Cùng một lớp lỗi với `ingest_origin`: thứ quyết định phải sinh ra ở nơi nó được tin.
Khác một chỗ: `ingest_origin` sai thì hàng rào chặn nhầm và ai đó sẽ kêu; nhãn model sai
thì không có ai kêu cả — nó chỉ nằm đó cho tới ngày có người dựa vào nó để quyết định
một index có tương thích hay không.

Cách nhận ra sớm: với mỗi cột "mô tả cách dữ liệu được tạo ra", hỏi "ai trả lời câu hỏi
này — hằng số cấu hình hay đối tượng đã làm việc đó". Chỉ nhóm sau mới đúng khi có nhiều
nhánh provider.

## Đọc kỹ tên trường trước khi sửa nó (2026-09-04)

Kế hoạch phase nói sửa `embedding_id`. Tra ra thì `embedding_id` là id hàng FAISS, khoá
tra ngược của cả đường truy hồi, có index Postgres riêng. Nhồi danh tính vào đó là phá
truy hồi và mồ côi 192 hàng.

Thứ hỏng là `embedding_model` — cột bên cạnh, tên gần giống, vai trò khác hẳn. Nếu tôi
làm theo đúng câu chữ thay vì tra `grep embedding_id` trước, thiệt hại sẽ lớn hơn nhiều
lần cái lỗi đang đi sửa.

Quy tắc rẻ: trước khi đổi format một trường bền vững, liệt kê ĐỦ nơi ghi và nơi ĐỌC nó.
Nếu có người đọc dùng nó làm khoá join, format đó không còn là chuyện nội bộ nữa.

## Khoá thật trong `.env` của một người làm đỏ 17 test của mọi người (2026-09-04)

Thêm `FPT_AI_API_KEY` + `FPT_AI_EMBEDDING_MODEL` vào `BE/.env` để dựng index production.
Index dựng xong; 17 test đỏ ngay lập tức. Không test nào liên quan tới index — chúng
khẳng định `get_embeddings()` trả `LateChunkEmbeddings`, mà giờ nó trả `FptEmbeddings`.

CI vẫn xanh, vì CI không có khoá. Đó là kiểu hỏng khó lần nhất: đỏ ở máy người này, xanh
ở máy người kia, xanh trên CI, và nguyên nhân không nằm trong diff nào cả.

Cùng lớp với lỗi `DATABASE_URL` hồi 3058272: **cấu hình trong `.env` của một người không
được quyết định kết quả test của mọi người.** Lần đó là database, lần này là provider.

Một chi tiết đắt hơn dự tính: `os.environ.pop(...)` trong conftest KHÔNG đủ. `load_dotenv`
chạy sau và nó chỉ bỏ qua biến đã CÓ trong môi trường — pop xong thì nó nạp lại giá trị
thật từ file. Phải đặt chuỗi RỖNG. Mọi chỗ đọc đều là `(os.getenv(x) or "").strip()` nên
rỗng đúng bằng tắt.

Quy tắc: khi dọn env cho test, hỏi "sau mình còn ai ghi vào env nữa không". Nếu có
dotenv, xoá không phải là dọn — ghi đè mới là.

## Dò chuỗi để phân loại lỗi là bịa ra nguyên nhân (2026-09-05)

`if "embedding" in err_str.lower()` đọc rất hợp lý lúc viết: lỗi về embedding thì báo là
lỗi index không tương thích. Nhưng chuỗi lỗi không phải hợp đồng. `"FPT embeddings HTTP
401"` cũng có chữ đó, và mọi lỗi của tầng embedding cũng vậy — nên nhánh ấy nuốt trọn
một lớp lỗi mà nó không hề định nói tới.

Thứ làm nó đắt là **thông điệp có kèm chỉ dẫn hành động**: "hãy rebuild index". Phân loại
sai + chỉ dẫn cụ thể = đẩy người đọc đi làm một việc tốn tiền, mất thời gian, và không
chữa gì cả. Một thông điệp mơ hồ ("lỗi khi truy hồi") mà đúng còn rẻ hơn nhiều.

Quy tắc: lỗi tự khai mã của nó (`MA_LOI` trên chính lớp ngoại lệ), người phân loại chỉ
đọc thuộc tính. Còn phải đọc chuỗi thì thu hẹp tới mức không thể trùm lên lớp khác được
nữa — ở đây là `ValueError` về số chiều, và chỉ sau khi mọi lỗi tự khai đã bị bắt trước.

Kèm theo: đọc thuộc tính thay vì so kiểu giữ được hướng import. `shared/interfaces` là
tầng port, không được import lên `app/`; nhờ đọc `MA_LOI` mà lớp lỗi phía chỉ mục vẫn nằm
ở nơi sở hữu khái niệm index, port vẫn nhận ra nó.

## Một lần hỏng chưa phải là hỏng (2026-09-05)

Poll trạng thái ingest dừng ngay ở lần fetch hỏng đầu tiên và báo "Mất liên lạc". Trên
Render, 502/503/504 lẻ tẻ là chuyện thường — cùng lúc đó log Gunicorn ghi `200` cho đúng
request ấy. Người dùng đọc thấy tài liệu chết, còn backend đang chạy bình thường.

Hai câu hỏi tách bạch cho mọi vòng poll:

1. **Lỗi này tự khỏi không?** 408/429/502/503/504 và fetch ném thì có; 401/403/404/500 thì
   không. Riêng 500 đáng nhắc: nó trông như "lỗi server, chắc thử lại được", nhưng đó là
   ứng dụng tự ném — thử lại chỉ tốn request cho một câu trả lời không đổi.
2. **Bao nhiêu lần thì mới NÓI RA?** Không phải một. Ngưỡng nói ra và ngưỡng bỏ cuộc là
   hai con số khác nhau: hỏng 1–2 lần thì im, ≥3 thì báo "đang thử lại" nhưng giữ nguyên
   trạng thái xử lý, vượt ngân sách chung mới nói là đã ngừng theo dõi.

Và câu chữ phải phân biệt "tôi không theo dõi được nữa" với "việc của bạn hỏng rồi" —
ingest vẫn có thể đang chạy ở server sau khi trình duyệt bỏ cuộc.

Ngưỡng bỏ cuộc lấy lại `MAX_CONSECUTIVE_FETCH_FAILURES` của `jobPoller` thay vì đặt số
mới: hai con số cùng nghĩa nằm hai chỗ thì sớm muộn cũng trôi khỏi nhau.

## `setInterval` với thân async là hai request cùng bay (2026-09-05)

`setInterval(poll, 1500)` với `poll` là async không phải "hỏi mỗi 1.5s" — nó là "bắn mỗi
1.5s bất kể lượt trước xong chưa". Một lượt chậm là hai request chồng nhau, và phản hồi
về trễ ghi đè phản hồi mới hơn: thanh tiến trình nhảy lùi, hoặc trạng thái `ready` bị một
phản hồi cũ đè thành `processing`.

Tự hẹn `setTimeout` SAU khi lượt trước kết thúc thì bất biến "chỉ một request đang bay"
đúng theo cấu trúc, không cần cờ nào canh. Đổi lại phải guard `start()` gọi hai lần —
chỉ giữ được một handle, dựng vòng thứ hai là mất cách dừng vòng thứ nhất.

## 502 không có log request là câu trả lời, không phải chỗ thiếu dữ liệu (2026-09-05)

Trình duyệt thấy 502 hàng loạt. Phản xạ đầu là đi tìm nhánh nào trong Flask trả 502.
Không có nhánh nào — và đó chính là dữ kiện.

Cách đọc rẻ nhất, dùng được cho mọi sự cố sau này:

| trình duyệt | log gunicorn | kết luận |
|---|---|---|
| 502 | **không có dòng nào** | proxy/hạ tầng — request chưa từng tới ứng dụng |
| 502 | có, ghi 502 | đường ứng dụng |
| 502 | có, ghi 200 | proxy/upstream/thời gian phản hồi |

Ở đây log im 61 giây, kể cả `/health` — thứ Render tự gọi mỗi 5 giây. Một endpoint mà
CHÍNH hạ tầng gọi cũng im nghĩa là không còn tiến trình nào sống. Chọn một đường mà bạn
biết chắc phải có nhịp đều (health check) làm mốc đối chiếu: chỗ nó biến mất là chỗ chết.

Và chết KHÔNG có traceback, không `SIGTERM`, không dòng shutdown nào là chữ ký riêng của
`SIGKILL` từ ngoài. Ứng dụng tự chết thì để lại vết; bị giết thì không kịp.

## Việc nặng chạy chung tiến trình với HTTP thì hạn mức bộ nhớ là hạn mức CHUNG (2026-09-05)

`threading.Thread(daemon=True)` trông như "chạy nền", nhưng nền ở đây vẫn là cùng một
tiến trình, cùng một cgroup, cùng một trần 512 MiB. Ingest phình lên không làm chậm web —
nó **giết** web. Hai thứ chẳng liên quan gì nhau về nghiệp vụ lại chết cùng nhau.

Cách nhận ra sớm mà không cần sự cố: lấy bộ nhớ NHÀN RỖI chia cho trần. Ở đây là
332/512 = 65% trước khi làm bất cứ việc gì. Còn 35% cho mọi việc nặng nhất — con số đó tự
nó đã là câu trả lời, không cần chờ OOM mới biết.

Bài học phụ về ưu tiên: khi đã biết trần bị chạm, đừng đi tối ưu bản sao trong pipeline
trước. Đo xem cái gì chiếm phần lớn. Ở đây phần lớn là import (torch/faiss/transformers)
chứ không phải dữ liệu tài liệu — tối ưu chỗ sau cho ra vài MB trên một vấn đề cỡ trăm MB.

## Fail-open đúng chỗ này là fail-open sai chỗ kia (2026-09-05)

`enqueue_job` có một fallback: đẩy vào hàng đợi hỏng thì chạy tại chỗ bằng thread. Viết
ra là hợp lý — "Redis chết thì upload vẫn phải chạy được".

Nhưng cùng một dòng mã ấy mang hai hậu quả khác hẳn nhau tuỳ việc nó chạy:

- summary/mindmap hỏng → mất một tính năng phụ, người dùng bấm lại
- ingest chạy tại chỗ → **tiến trình web bị OOM giết**, cả dịch vụ ngừng 61 giây

Nên cái sửa không phải bỏ fallback, mà là để NƠI GỌI nói ra nó chịu được gì:
`fail_closed=True` ở đường ingest, mặc định giữ nguyên cho phần còn lại. Chính sách thuộc
về chỗ biết hậu quả, không thuộc về hàm tiện ích ở giữa.

## Tách tiến trình không miễn phí: thứ gì đang ngầm dùng chung đĩa? (2026-09-05)

Đưa ingest sang worker riêng là sửa đúng gốc. Nhưng trước khi bật, phải hỏi: hai tiến
trình ấy đang ngầm dựa vào cái gì chung?

Ở đây là FAISS. `_VS_CACHE` khoá theo `mtime+size` của `index.faiss` trên đĩa **cục bộ**,
và `restore` chỉ chạy lúc khởi động. Worker ghi trên đĩa của nó, đĩa của web không đổi,
nên web sẽ phục vụ index cũ mà không có một lỗi nào — tài liệu vừa ingest xong đơn giản
là không tìm thấy.

Và `threading.Lock` bảo vệ index chỉ có nghĩa trong một tiến trình. Hai worker là hai
tiến trình: khoá còn đó, tác dụng thì không. Hiện tại an toàn vì cấu hình chỉ có một
worker — an toàn *do cấu hình*, không phải *do thiết kế*. Ghi rõ sự khác biệt đó ra, vì
người nâng lên 2 worker sẽ không đọc lại đoạn mã có khoá.

Quy tắc: trước khi tách tiến trình, liệt kê mọi trạng thái đang nằm trên đĩa cục bộ hoặc
trong bộ nhớ tiến trình. Cái nào có người ĐỌC ở tiến trình khác thì tách là phá, trừ khi
có đường đồng bộ.

## Cache khoá theo đĩa cục bộ trở thành cache VĨNH VIỄN khi người ghi ở tiến trình khác (2026-09-05)

`_VS_CACHE` khoá theo `mtime+size` của `index.faiss`. Đó là một khoá tốt — miễn là người
GHI và người ĐỌC dùng chung cái đĩa ấy. Tách ingest sang worker riêng làm giả định đó sai
mà không có dòng mã nào thay đổi: đĩa của web không ai chạm nữa, nên khoá không bao giờ
đổi, nên cache không bao giờ hết hạn.

Điều làm nó nguy hiểm là **im lặng**: không lỗi, không log, truy hồi vẫn trả kết quả —
chỉ là thiếu tài liệu vừa ingest. Một cache hết hạn sai thì ai cũng thấy; một cache không
bao giờ hết hạn thì phải đi tìm mới thấy.

Quy tắc: mỗi cache có một khoá, và mỗi khoá có một giả định về việc "ai làm thay đổi thứ
này". Viết giả định đó ra cạnh khoá. Khi thay đổi kiến trúc tiến trình, đọc lại đúng những
dòng ấy — chúng là danh sách những thứ vừa âm thầm sai.

## Đường ĐỌC và đường GHI chịu lỗi khác nhau, và phải viết thành hai hàm (2026-09-05)

Cùng một việc "kéo bản index mới nhất về", nhưng:

- đường đọc hỏng → phục vụ bản cũ. Mất tính mới. Chấp nhận được, và tốt hơn nhiều so với
  làm chết `/query` vì Supabase chập chờn.
- đường ghi hỏng mà vẫn đi tiếp → append lên bản cũ rồi publish đè → **xoá vector của
  lượt ingest khác**. Mất dữ liệu.

Một hàm với cờ `nghiem_ngat=True` cũng chạy đúng, nhưng hai tên hàm thì người đọc chỗ gọi
biết ngay mình đang ở phía nào của sự đánh đổi. `dong_bo` cho người đọc, `dong_bo_truoc_khi_ghi`
cho người ghi — và cái thứ hai NÉM.

Kèm một chi tiết đắt: "kho chưa có bản nào" phải khác "không hỏi được kho". Cái đầu là cài
mới và phải cho ingest chạy; cái sau phải chặn. Phân biệt bằng `exists()` chứ đừng đoán mã
lỗi của `download()` — 404 và timeout đi chung một `except` là cách biến một lần đứt mạng
thành một lần ghi đè.

## Khoá phải bao đúng thứ tạo ra xung đột, không phải thứ trông nguy hiểm nhất (2026-09-05)

Phản xạ là khoá quanh `append_to_index` — chỗ "ghi". Nhưng kịch bản mất dữ liệu là:

```
A: đọc V1 → append → publish V2
B: đọc V1 → append → publish V3      ← V3 không có A
```

Không lần append nào chạy cùng lúc với lần kia. Xung đột nằm ở khoảng ĐỌC→PUBLISH, nên
đoạn tới hạn phải bắt đầu từ lúc lấy bản mới nhất và kết thúc sau khi xuất bản xong. Khoá
hẹp hơn chạy nhanh hơn và bảo vệ đúng con số không.

Cách kiểm rẻ: viết ra dãy thao tác của hai bên xen kẽ nhau và tìm cặp cho ra kết quả sai.
Đoạn tới hạn là đoạn ngắn nhất bao trọn cặp đó — không phải đoạn quanh lời gọi trông đáng
sợ nhất.

## Khoá phân tán mà không có hạn là đổi một lỗi lấy một lỗi tệ hơn (2026-09-05)

Worker giữ khoá rồi bị OOM giết — đúng thứ vừa xảy ra trên production. Khoá không có hạn
thì mọi lượt ingest sau đó đứng vĩnh viễn, và triệu chứng ("upload không bao giờ xong")
giống hệt cái bug vừa đi dọn.

`timeout` là bắt buộc, không phải tuỳ chọn. Và `blocking_timeout` cũng vậy: chờ vô hạn để
lấy khoá thì một worker kẹt kéo theo cả hàng đợi.

Chi tiết cài đặt dễ trượt: redis-py chỉ mở kết nối ở lệnh ĐẦU TIÊN thật sự nói chuyện với
server. `from_url()` và `.lock()` không chạm mạng; `.acquire()` mới chạm. Bọc `try` quanh
hai cái đầu mà để `acquire` ra ngoài thì lỗi mạng thoát ra dạng thô và mất hết ngữ nghĩa
"thử lại được" mà mình vừa dựng.

## Bảng "Output" trong tài liệu NKS sai ở CẢ BA endpoint ghi (2026-09-07)

`docs/NKS API.md` ghi Output của `updateInfo` / `updateAvatar` / `updateCccd` đều là
"User Info". Ảnh chụp Postman trong CHÍNH tài liệu đó cho thấy thứ khác:

```json
{"success": true, "option": null, "data": true, "message": "User retrieved successfully."}
```

`data` là một boolean trần. Ai viết client theo bảng Output sẽ đọc `data.avatar` sau khi
đổi ảnh và nhận `undefined` — mỗi lần ghi phải gọi lại `/nks/user` mới thấy kết quả.

Lặp lại đúng bài học "Tài liệu của nhà cung cấp không phải là hợp đồng" (2026-09-03), với
một biến thể: **phần đáng tin nhất của tài liệu là ảnh chụp phản hồi thật, không phải bảng
mô tả bên cạnh nó.** Bảng do người viết gõ tay, ảnh do máy chủ trả. Khi hai thứ lệch nhau
thì tin ảnh.

Cùng tài liệu, hai thứ nữa cần nhớ:

- Endpoint đăng nhập ghi là `https://account.nks.vn/api/user/login`, nhưng đường sống là
  `/api/nks/user/login` — đã đo được từ trước, tài liệu vẫn chưa sửa.
- Token là **JWT** (`eyJ0eXA…`), và danh sách endpoint của tài liệu là ĐẦY ĐỦ: không có
  refresh, không có client-credentials, không có tài khoản máy. Nghĩa là mọi lần đọc hồ sơ
  đều cần token của chính người dùng, lấy từ một lần đăng nhập bằng mật khẩu. "Không lưu
  token" + "không sao chép dữ liệu" + "vẫn thấy hồ sơ sau khi tải lại trang" là ba điều
  KHÔNG cùng đúng được — phải bỏ một.

Còn một cạm bẫy về bí mật: tài liệu này chứa mật khẩu của 8 tài khoản NKS thật và một
bearer token của API `sdata.io.vn`. Nó đang nằm trong repo. Trước khi commit phải quyết
định: xoá phần credential, hay để tài liệu ngoài git.

## Lọc kiểu ngay tại chỗ gọi biến "đọc sai trường" thành "im lặng về quyền thấp nhất" (2026-09-07)

`mapper.to_identity` đọc nhóm NKS bằng `_lay(d, UNG_VIEN_NHOM)` rồi truyền đi qua:

```python
role=map_role(nhom if isinstance(nhom, (str, int)) else None),
```

`/nks/user` trả `role` là OBJECT `{"id": 11, "name": "Manager"}`. `_lay` lấy đúng
khoá và trả về dict; `isinstance` loại dict; `map_role(None)` trả `learner`. **Mọi
người dùng NKS trên production đều là `learner`, kể cả Manager** — và đã như thế từ
ngày tính năng lên.

Ba điều đáng nhớ:

- **Fail-closed che mất lỗi lâu hơn fail-open.** Rơi về quyền THẤP NHẤT là đúng
  hướng nên không có gì kêu: không exception, không log, không người dùng phàn nàn
  (bị thiếu quyền thì người ta tưởng mình vốn không có quyền). Một mặc định an toàn
  vẫn phải kèm cách biết là nó vừa được dùng. `metadata["nks_group"]` lẽ ra làm được
  việc đó, nhưng nó ghi `str(dict)` nên nhìn vào không ai thấy bất thường.
- **Lọc kiểu đặt ở chỗ GỌI thì nó không phải phép kiểm, nó là chỗ nuốt lỗi.**
  `x if isinstance(x, T) else None` ngay trên dòng gọi biến "giá trị sai hình dạng"
  thành "không có giá trị" mà không ai đọc lại. Việc rút một trường ra khỏi phản hồi
  ngoài phải là một HÀM CÓ TÊN, để chỗ đó có tài liệu, có test, và hình dạng lạ thì
  hiện ra chứ không biến mất.
- **Bảng ánh xạ khoá theo NHÃN TRONG TÀI LIỆU, không theo giá trị API.** Tài liệu ghi
  "Faculty"/"Student"/"Driver"; API trả `"teacher"`/`"user"`/`"user"`. Ngoài
  `"manager"` thì không khoá nào từng khớp. Nghĩa là kể cả khi sửa xong đường đọc,
  bảng cũ vẫn sai — hai lỗi độc lập chồng lên nhau, cùng cho ra một triệu chứng.

Phòng lần sau: với mọi trường lấy từ hệ thống ngoài mà QUYẾT ĐỊNH QUYỀN, viết một
test dùng đúng thân phản hồi thật đã đo, khẳng định giá trị cao nhất (`admin`) tới
được đích. Test "unknown → learner" luôn xanh kể cả khi đường đọc gãy hoàn toàn, nên
một mình nó không chứng minh được gì.

Hồi quy: `test_regression_manager_khong_con_thanh_learner` trong
`BE/tests/test_auth_nks.py` — thân `/nks/user` thật, tài khoản Manager, khẳng định
`admin`. Trước bản sửa: `learner`.

## Cột chỉ được ghi lúc INSERT là cột đóng băng ở lần đầu (2026-09-07)

`77ba7fa` sửa xong chỗ TÍNH vai trò NKS, nhưng người dùng quay lại vẫn giữ vai trò cũ.
`_gan_danh_tinh_ngoai` chỉ đọc `identity.role` ở nhánh TẠO MỚI:

```python
lien_ket = store.find(...)
if lien_ket is not None:
    user = users_store.get_by_id(lien_ket["user_id"])
    store.touch_last_login(...)
    return user            # identity.role bị bỏ đi ở đây
...
return store.link_new_user(..., role=identity.role or "learner")   # chỗ DUY NHẤT dùng
```

`grep` cả `BE/app` cho phép gán `role`: đúng ba chỗ, **cả ba đều là INSERT**, không có
một UPDATE nào. `users_store` không hề có `set_role`.

- **"Nguồn sự thật ở hệ thống ngoài" chỉ đúng nếu có đường ĐỌC LẠI.** Chép một lần lúc
  tạo tài khoản rồi thôi thì hệ thống ngoài là nguồn sự thật của đúng một khoảnh khắc
  trong quá khứ. Cùng họ với bài học `deleted_at`: một chiều thì tính năng đó chưa tồn
  tại.
- **Sửa chỗ TÍNH không tự động sửa chỗ DÙNG.** Bản sửa trước xanh hết test, đúng hoàn
  toàn, và không thay đổi gì cho người đã có tài khoản. Sau khi sửa một phép biến đổi,
  phải hỏi tiếp: giá trị mới này đi tới đâu, và có ai đang giữ một bản cũ không?
- **Hạ quyền mới là hướng nguy hiểm.** "Manager kẹt ở learner" chỉ phiền; "người bị hạ
  chức vẫn còn admin" mới là lỗ hổng. Một hàng rào chỉ đồng bộ theo chiều tăng sẽ trông
  như đang hoạt động rất lâu trước khi ai đó phát hiện.

Hai hàng rào của bản sửa: chỉ UPDATE khi KHÁC (đăng nhập thường ngày không sinh lệnh
ghi), và chỉ UPDATE khi giá trị NẰM TRONG `VAI_TRO_HOP_LE` — vai trò rỗng/lạ nghĩa là
mapper hỏng, ghi đè lúc đó biến một lỗi đọc thành một lần đổi quyền âm thầm.

Không bump `token_version`: token chỉ mang `{uid, tv}` và `current_user_from_request`
đọc lại hàng `users` ở MỖI request, nên vai trò mới có hiệu lực ngay ở request kế tiếp.

Còn một bẫy riêng đáng nhớ: `test_role_nks_map_dung_khi_luu` khẳng định
`("Faculty", "teacher")` — sai từ lúc `77ba7fa` đổi bảng ánh xạ, nhưng **xanh ở máy dev
vì thiếu `TEST_DATABASE_URL` nên nó SKIP**, trong khi CI có Postgres và sẽ chạy nó thật.
Test bị skip không phải test đang xanh. Sửa một bảng ánh xạ thì phải grep xem test nào
khoá theo giá trị cũ, đừng chỉ nhìn kết quả chạy ở máy mình.
## MindElixir render readiness is a state machine, not a timeout (2026-10-01)

`clientWidth > 0` and a successful `changeTheme()` call are only proxies. A
Mind Elixir instance can have nodes in the DOM while connector geometry is
still NaN or stale, especially when its pane was mounted under `display:none`.
The safe contract is to run layout/linking, validate every connector path and
visible-tree relationship, and expose a bounded retry/error state. Theme
changes must use the same relink/validate path and must never recenter the
viewport. For expand-to-depth, use the library's public expansion API so the
DOM subtree and connector groups are rebuilt together; mutating `nodeData`
alone is not a sufficient render contract.
## 2026-10-02 — Backend availability does not identify job ownership

When legacy and durable Guided jobs share one execution function, the fact that
the PostgreSQL Guided store is enabled does not mean the current job belongs to
that store. Resolve the job row once, retain that ownership decision, and use it
for every success, cancellation, and exception update. Re-probing or branching
only on `use_postgres()` can write a legacy job's terminal state to the wrong
ledger.

# Idempotency losers must prove reservation ownership before cleanup (2026-10-03)

Quota reservation and durable-job insertion are separate transactions in the
Guided route. Merely observing `existing` or `conflict` is not enough reason to
release the reservation returned to the request: under concurrency, that row
may have been created by a peer and attached to the winning job. Safe cleanup
requires two independent facts: the reservation's stored `job_id` equals this
request's newly generated job ID, and the durable winner does not reference the
reservation. Historical jobs with no usage context then release immediately;
legitimate in-flight reservations remain untouched.

Audit every return after reservation creation, including returns inside worker
closures. Cache hits, admission rejection, idempotency conflicts, and existing
job responses are terminal lifecycle branches even when they do not look like
provider failures. A reservation must be committed, released, or deliberately
retained for resume before each branch returns; lease expiry is recovery, not
normal control flow.

## A visibility flag is not the selection (2026-10-04)

A panel's open flag and the selection that drives its content are two separate
states. Closing the panel must clear the selection, or any effect keyed on that
selection will reopen the panel on the next render. The same applies to the
canvas: a hidden but still-mounted instance keeps its own selection, so clear it
through the public API (`clearSelection`) as well. Verify with a real instance
and a round trip through every mode, not just the close click.

## An open popover is a hit-test layer, not just a visual state (2026-10-04)

A menu that stays rendered after its dismiss gesture still owns pointer hits over
whatever it covers. When a first tap on the canvas misses, check
`document.elementsFromPoint` at the target before blaming timing: a stale layer
looks like a flaky first click. Dismissal belongs in the component, and the test
must perform the dismiss gesture and then the canvas tap.

## Guard checks must not match the canvas itself (2026-10-04)

A keyboard guard that looks for a generic container class (here `.me-container`)
silently disables the shortcut in the mode where that container is always present.
Guards should check for the real competing surface, such as `[aria-modal="true"]`,
and each close shortcut needs a test under the layout where it is used.

## Squeezed scroll containers hide their own targets (2026-10-05)

A flex child with `overflow: auto` can shrink to near zero, and its children are
then clipped while still looking present. Fixed-size controls in a header need
`flex: 0 0 auto` and no scroll container. Check `elementFromPoint` at each target's
centre in every mode, because the header's width changes with mode content.

## Check a Tailwind class is generated before trusting it (2026-10-05)

A class name in JSX is not evidence that a utility exists. If the theme does not
define the colour, the class silently produces nothing, and a unit test that only
checks the class name passes. Assert the computed style in a real browser for any
state colour, and use the defined CSS variables when a token is missing.

## Mutable library state needs an explicit consumer snapshot boundary (2026-10-16)

A stable wrapper object is not a freshness signal when a third-party library
mutates its tree in place. Keying React memoization on the wrapper — or only on
the record id — can preserve derived UI after both cross-record refreshes and
same-record edits. For modal previews, use two separate signals: a producer
readiness marker that proves the live instance belongs to the active record,
and a consumer snapshot boundary (here, each closed → open edge). Revalidate
the snapshot at the irreversible action; if it changed, update the preview and
require confirmation instead of silently exporting different content.

## Source-image compression does not imply PDF-stream compression (2026-10-17)

A small PNG and a single reused PDF image XREF can still produce a huge PDF.
Image insertion may decode the PNG into raw RGB plus a raw alpha soft mask;
XREF reuse only prevents additional copies of those streams. Inspect the XRef
dictionaries and raw stream lengths before changing capture resolution or
encoding. In this case the safe boundary was final PDF serialization:
`tobytes(deflate=True)` preserved pixels, geometry, pagination, and XREF reuse
while eliminating the raw-stream expansion.

Benchmark format changes with rendered-page hashes as well as file size. A
lossless claim is strongest when every page rasterizes identically and
extractable text, page count, blank-page count, and XREF cardinality also match.
Measure peak RSS in fresh subprocesses; in-process before/after readings hide
native allocator peaks and cache effects.

## Keep user intent separate from tree connectivity (2026-10-19)

A checkbox is an explicit membership decision, not a request for the node's
subtree. Preserve checked IDs before any normalization. Compute connectivity as
a separate derived set: find the real LCA, add only the ancestor paths needed to
reach it, and never count those context nodes as checked.

Rooting and membership are also separate decisions. A stored map may require a
global root, while a scoped export can safely project one connected tree rooted
at a lower real node. Pass that presentation root through preview, raster/vector
capture, geometry, backend resolution, serializers, outline generation, and job
accounting. Validate each boundary independently from authoritative IDs; do not
use hidden CSS nodes or client-supplied content to make disconnected selections
look connected.

Backward compatibility needs an explicit discriminator. Here,
`include_descendants:false` is the exact checkbox contract while explicit true
continues to mean historical subtree roots. Defaults can preserve stored jobs,
but every new checkbox caller must opt into exact selection deliberately.

## Fail closed at defaults and confirmation boundaries (2026-10-20)

Exact-selection safety cannot depend on every caller remembering a boolean.
For a scope whose product meaning is exact membership, an omitted descendant
policy must choose exact behavior; only an explicit `true` may request the
legacy subtree contract. Apply the same rule at both the frontend API boundary
and backend request normalization.

Treat pressing “Tiếp tục” as a transaction boundary. Copy identity-bearing
IDs into an immutable snapshot and use that same snapshot for preview, review,
offscreen rendering, geometry and document requests. Finally compare the
offscreen tree/DOM identities with the canonical pruned record and abort rather
than returning a wider artifact when they differ.

# 2026-10-21 — Presence and identity are separate boundary contracts

- For optional JSON booleans, value lookup alone is insufficient when omitted
  and explicit `null` have different meanings. Assert both presence and type.
- A zero-size set is not proof of DOM correctness. When the renderer promises
  identity, validate every rendered element and the cardinality before set
  equality; otherwise missing identities can hide extra rendered content.
- Verify third-party DOM contracts in the real browser, not only with jsdom
  fakes. Chromium confirmed Mind Elixir sets `nodeObj.id` and `data-nodeid` on
  every offscreen `me-tpc` topic.

## 2026-10-21 — Page purpose must be explicit before optimizing whitespace

A correct contain-fit on a fixed print sheet can still have low occupancy;
that is a geometry limit, not a centering bug. Keep print page contracts fixed
and offer content-shaped MediaBoxes only as an explicit screen-viewing mode.
Do not stretch the raster or silently replace the user's requested paper size.

Measure the placed image rectangle separately from the non-white pixel bounds.
Overlays and sparse node drawings make pixel occupancy misleading, while the
placement rectangle directly captures whitespace introduced by page geometry.
Bound custom pages, preserve at least the default A4 scale, and keep existing
standard-page detail/outline pagination as the fallback for maps that remain
unreadable at the maximum edge.

## 2026-10-21 — Compatibility fallback is not sufficient UX communication

A serializer may safely accept an option outside its useful mode and fall back
for old jobs, while the current UI must still prevent that impossible
combination from looking effective. Keep the tolerant backend boundary, but
normalize the live control state and explain why the option is unavailable.
Test both the visible browser state and the final payload; either alone can
miss a misleading selection.

## 2026-10-21 — Cancellation must start before the first expensive await

An export attempt begins when the user confirms, not when a backend job ID is
returned. Create its cancellation token and stable attempt identity before any
client-side capture. Recheck both after every await, including a create request
whose response can race with abort, and guard final state cleanup so an older
attempt cannot clear the in-flight state of a newer one.

Selection-mode accessibility follows the same handoff rule: when a modal closes
to reveal an imperative canvas UI, move focus to the first real checkbox after
the renderer has synchronized its markers. Keep the interactive toolbar out of
a live-region container; announce only the changing selection count.

## 2026-10-22 — Attempt identity must guard every async state publication

Guarding only `finally` prevents an old attempt from clearing a new attempt's
in-flight flag, but it does not protect error, terminal-status, or success state.
Treat every mutation after an `await` as a publication boundary: compare the
captured attempt identity with the current identity immediately before publishing.

Cancellation has two different responsibilities. Local UI cancellation is
deterministic and must happen synchronously after invalidating the attempt;
remote job cancellation is best-effort cleanup and may finish much later. Capture
the job ID before invalidation, start the remote request only for cleanup, and do
not mutate UI in its completion tail. Apply the same ownership rule to purely
client-side image exports, which can also outlive a map switch.

## 2026-10-22 — Validate Actions contexts before relying on trigger coverage

A workflow file can parse as YAML yet fail before runner allocation when an
expression uses a context unavailable at that key. For step-level `if`, do not
reference `secrets` directly. Select the step with `github`/`inputs`, scope the
secret to that step through `env`, and evaluate presence inside the shell.

Zero-job failed runs are validation evidence, not provider connectivity
results. Preserve separate statuses for disabled, missing configuration,
unimplemented probes, successful probes and non-blocking failures so a green
workflow conclusion cannot be mistaken for a provider PASS.
## Visible navigation needs its own regression, not a comment or shortcut (2026-10-25)

A code comment and `Alt+S` both claimed the Study library had a header owner,
but the actual link had been removed. Navigation ownership is user-observable:
assert the rendered link, keyboard order, destination, browser-Back behavior,
and narrow-width reachability in a real browser.

Cross-route links and contextual tool menus serve different jobs. Keep the
library destination separate from Tutor/Timeline/Knowledge, and preserve the
Workspace's simultaneous-mount mode architecture. If returning from a route
must restore a client-side pane, store only a remount seed in the current
history entry; do not turn the panes themselves into routes.

## Task views must filter membership, not only rename actions (2026-10-26)

A task-oriented tab is a projection contract: eligibility, rendered membership,
badge count, primary label, and destination must come from the same explicit
record state. Relabelling every row as “Create Summary” or “Create Quiz” can make
a queue look correct while completed work remains in it. Model ready, missing,
and unknown states explicitly; never infer eligibility from presentation copy.

Apply search, collection, task predicate, and stable sort through one projection
pipeline. At that same boundary, synchronously intersect bulk-selected UUIDs
with visible UUIDs before any destructive action can read the selection. A
hidden checkbox is not a safe deletion target. Regression coverage must assert
known ready and missing record identities—not counts or labels alone—plus active
badge equality, empty results, composed filters, and roving focus after the
result set changes.

## A zoom engine minimum is not a mobile reading minimum (2026-10-26)

An interaction scale extent answers how far a user may deliberately zoom out;
it does not guarantee readable first paint. Compute the narrow-screen initial
zoom separately and clamp it to the product's legibility floor. Test the actual
320px arithmetic, the initial expansion depth, and effective smallest-tier text
together; any one of those assertions alone can leave the map unreadable.

## A `useEffect` reading a ref can look correct and still never run with the ref populated (2026-10-26)

Correct arithmetic inside an effect body is not the same claim as "this effect
runs with the data it needs." An effect that reads `someRef.current` and bails
out when it's `null` will silently never recover if the element behind that
ref is conditionally unmounted by a PARENT component (a loading-gated shell,
a collapsed panel, a closed modal) during the exact render where the effect's
OTHER dependencies (the data it's reacting to) first change — by the time the
element mounts on a later render, those other dependencies are already
stable, the dependency array looks unchanged, and React never re-fires it.
Static review of the effect's own code cannot catch this: the bug lives in
the TIMING relationship between a sibling/parent's conditional rendering and
this effect's dependency list, not in the effect's logic. It only surfaces by
watching the actual DOM/state live across a real load sequence (or by
instrumenting the effect with a log and checking `hasEl`/`hasData` on every
fire) — a static arithmetic check or a jsdom-only unit test (where
`getBoundingClientRect` is typically stubbed and loading states are often
driven synchronously) can both pass while the feature is completely inert in
production. When an effect depends on a ref and a flag that gates whether
that ref's element is mounted, that flag belongs in the dependency array even
if nothing inside the effect body reads it directly.

## Widening a shared data attribute's value domain can break a second, unrelated consumer you never meant to touch (2026-10-27)

Before adding a new value to an existing field (a role string, a status enum,
anything read by more than one place), grep every consumer first — not just
the one whose bug you're fixing. `mindmapImageExport.js`'s `sourceRoles`
(root/branch/leaf) looked like a single-purpose CSS hook for the export
override rules, but `mindMapAppearanceLiveApply.js` independently read the
exact same `node.exportSourceRole` field to key into a DIFFERENT, pre-
existing, deliberately-3-role appearance-preset object
(`resolved.node[role]`). Widening the field's value domain to 4 roles to fix
the CSS problem would have silently broken that unrelated consumer —
`resolved.node["concept"]` is `undefined`, not a slot that preset has. The
fix was to add a SEPARATE, additive map (`visualTiers`) for the new
consumer, computed from the same underlying depth data, and leave the
original field completely untouched for its existing consumer. A one-line
`grep -rn fieldName src/` before widening a shared value domain is cheaper
than finding out in review, or worse, in production, that a second feature
silently depended on the old enum being exactly 3 values.

## jsdom unit tests cannot catch a library's own base-CSS-cascade leaking through a new override rule (2026-10-27)

A CSS override rule that sets every property you THINK matters (font-size,
padding, border, radius) can still render wrong if it omits a property a
DIFFERENT, more specific or differently-scoped rule from the same library
sets unconditionally — and that gap is invisible to any test harness that
fakes DOM elements without loading the real stylesheet cascade (this
project's own `FakeOffscreenMind` jsdom test pattern, used across several
export test files, constructs plain `<me-tpc>` elements with no CSS applied
at all). Here: a promoted-root CSS override set font/padding/border/radius
correctly but not `background` — which happened to look right everywhere
the node WASN'T sitting at the DOM root (the library's own non-root default
already resolved to the right color), and was silently wrong the one place
it WAS promoted to root (the library's own root-specific default, a totally
different rule, filled in a color nothing in the new override contested).
Real-browser verification — loading the actual stylesheet, constructing a
real offscreen scene, and reading `getComputedStyle` on the real DOM —
caught this in minutes; the jsdom unit test suite, passing 100%, never
would have. When a fix touches CSS that interacts with a third-party
library's own base stylesheet, budget time for at least one real-browser
capture of the specific scenario the fix changes, not just a jsdom
attribute-presence check.
# Trạng thái nghiệp vụ phải khóa cả dữ liệu trình bày, không chỉ thêm banner (2026-10-27)

Một banner "đang chấm" không đủ nếu cùng màn hình vẫn render điểm tạm từ payload. Với
quiz, `submitted` và `graded` là ranh giới nghiệp vụ: mọi số liệu mang nghĩa kết quả cuối
phải được gate bằng `graded`, kể cả khi backend tình cờ trả trường score sớm. Test trạng
thái chờ nên dùng payload có score giả để chứng minh UI không rò dữ liệu tạm.

# Route unmount is a resource-release path, not a close-button alias (2026-10-27)

When a modal controller is reused as a full page, Browser Back and route
replacement can unmount it without invoking its close callback. Cleanup for
object URLs and similar browser resources must therefore live at the component
lifecycle boundary as well as explicit cancel/save flows. Test the unmount
directly with an unsaved resource still active.

# Pending-state tests need hostile payloads at every presentation boundary (2026-10-27)

Hiding one score widget is not enough when the same response can carry final-like
data through other sections. Build pending fixtures with every premature field
populated and assert the whole final-result surface stays absent until the
authoritative business state changes to graded.

# A page-level overflow pass does not prove a responsive sub-grid fits (2026-10-27)

Overflow can remain clipped inside a card or rail while
`document.scrollWidth === clientWidth`. For narrow fixed panels, measure each
interactive child's left/right edges against the parent's padding-adjusted
content rectangle. Pair that with computed hitbox dimensions and composed
foreground/background contrast; screenshots and token names alone cannot prove
containment, touch size, or WCAG contrast.

# Queue state is not durability state (2026-10-29)

Removing work from a local queue before its request resolves creates a false
empty state. Any action whose correctness depends on persisted writes needs a
promise tail (or equivalent acknowledgement ledger), must wait for the current
request, then drain versions created while waiting. Preserve rejected work for
retry and bind the barrier to the owning attempt so unmounts or identity changes
cannot commit into a different session.

# Irreversible browser effects need an explicit commit boundary (2026-10-29)

A caller cannot cancel a stale download after a lower-level capture helper has
already clicked the download link. Split preparation from commitment: prepare a
blob/artifact, validate the current session at the orchestration layer, commit
exactly once, and dispose invalidated artifacts. Testing only the success toast
does not prove the browser side effect was prevented.

# Responsive breakpoints must follow measured composition width (2026-10-29)

Framework breakpoints describe screen classes, not the width of a particular
set of controls. Header labels that fit at 1280px may still overflow immediately
above 1024px. Measure every required control, keep touch floors intact, and move
secondary actions into an existing contextual menu until the full composition
actually fits. Pin the boundary with `elementFromPoint` as well as rectangles.

## 2026-11-02 — A missing grade is neither zero nor a completed result

When a scorer omits an item because infrastructure failed, every aggregate must
derive numerator and denominator from the same trusted item set. Keeping the
full quiz size as denominator silently converts absence into an incorrect
learner answer.

Operational status and grading completeness are separate contracts. A legacy
`graded` status may remain for compatibility and access to the valid subset,
but presentation, averages and comparisons need a durable completeness signal.
Test the zero-trusted-item case separately: it must produce a null percentage
and “not graded”, never 0%.

# 2026-11-02 — A green workflow identifies a commit, not a moving branch

Deployment authorization must carry the CI-verified immutable SHA through
every boundary. Re-reading `main` at workflow or server time creates a TOCTOU
window even when the trigger itself was green. Validate event/repository/path
provenance, skip superseded runs before expensive work, re-check immediately
before activation, and make the revision observable in runtime health.

The server entry point must verify the CI evidence independently; a SHA supplied
by a caller is not an attestation. Reserve skip statuses so child failures
cannot collide with them, re-fetch main before migration and activation, lock
deploy/rollback together, reject untracked build inputs, and keep a successful
deployment ledger for rollback authorization.

Environment-labelled test passes need an observable assertion for the label.
An authenticated-only suite can pass identically with auth protection on or
off; pair it with an unauthenticated request whose status changes across modes.

# Persistent settings surfaces should have one navigation authority (2026-11-04)

When all configuration sections stay mounted and a semantic rail already moves
between them, a second footer-forward action creates competing navigation
models rather than additional capability. Keep navigation in the rail and
commit/cancel actions in the footer; verify every rail destination with both
pointer and native keyboard activation before removing the duplicate control.

A footer simplification must not quietly change lifecycle contracts: cancel,
retry and completed states are behaviour, not decoration, and need their own
owner approval. UI-only export work still needs real
artifact gates: a clean screenshot or mocked call does not prove output bytes,
scope identity, or connector geometry stayed unchanged.


## 2026-11-09 — Name a percentage by what its formula divides, and re-run the PR's own tests after a merge

A unit word is a claim about the formula. Read the formula (`score / max_score`,
partial = 0.5) before choosing "câu đúng"; a fixture where partial credit makes the
two readings disagree (1 correct + 1 partial = 75%) is the test that tells them
apart. When a merge from main conflicts in a file the branch just changed, re-run the
branch's new tests before pushing: a conflict resolved "to main" can revert the change
while its test survives. A missing value is not zero in an accessible name either:
mirror the visible "no score" state instead of `?? 0`.

## 2026-11-09 — A count derived on the client must prove it matches the server's count

When the UI re-derives a number the backend also reports (here: correct / partial /
incorrect from per-question verdicts vs `correct_count` / `incorrect_count`), use the
derived value only if it reproduces the server totals, and fall back to a label that is
true for the server's number ("Chưa đúng") instead of the familiar but wrong one ("Sai").
A silent skip of an unknown value can still "match" the totals, so reject unknown values
explicitly and test that case on its own.
`Number(x || 0)` is not validation: it turns "unknown" into a real 0 that can match.
Compare raw values with `===`. And `key in obj` / `obj[key]` on a plain object is true
for `"toString"` / `"__proto__"`; use a whitelist array (or `Object.hasOwn`) for any
value that comes from the server (PR #148: `__proto__` as a verdict crashed the page).

## 2026-11-10 — "Nothing failed" is not "everything required ran"

A green aggregate check that only rejects failure/cancelled turns any skip, outage
(`abandoned`) or missing job into a pass. Model which jobs must run for this event and
these paths, require `success` for exactly those, and keep the model drift-tested against
the workflow. Before trusting a green `CI / required`, read its "Pipeline job results" line.

## 2026-11-10 — A flaky layout test can be hiding a permanent layout bug

The 768px Library flake was not timing alone: the label was clipped on every run, and the
test's `scrollWidth` measure only noticed it when font metrics pushed the overflow past the
padding. Before "stabilising" a flaky geometry test (waits, retries), measure the real content
box once with the font loaded and once with the fallback; fix the layout if either overflows.
A geometry test that only checks containment can pass on a layout that has collapsed: an invalid
`grid-template-columns` (e.g. `fit-content()` inside `minmax()`) is dropped silently and every
cell stacks. Assert the computed structure too (column count, row height), and validate new CSS
grammar in a browser, not by eye.

## 2026-11-10 — Unifying a label can break tests and expose bugs far away

Giving two controls the same accessible name (one upload label) silently changed what every
`getByRole(name).first()` resolves to, and made a spec cover a control it had never touched (the
tablet rail "+"), exposing a real focus loss. After a terminology change, grep all e2e and fixture
specs, and run the full Fixture Audit, not just Fixture Smoke.

A focus-handoff test must also use a library that is NOT empty: an empty-state CTA is an easy target
that hides "no target at all". And when a handoff lands on a control that vanishes a frame later,
look for state that a remount resets (here a child reporting its initial `[]` upward) before adding
more frames of delay.

## 2026-11-11 — "The old brand is still showing" was artwork, not text or cache

Production served the current build (no stale cache, no service worker) and no page printed the
old name. What users still saw was artwork: the favicon ("M" + "X" badge) and the "M" seal beside
the wordmark; below `lg` the app shell shows only that mark. Text sweeps (`branding.test.js`)
cannot see artwork. V5-A replaced both with the StudyMap mark (`BrandMark`, `studymap-mark.svg`).
Rules: check icons and logos when a rename is reported incomplete; serve a changed favicon from a
new URL (browsers cache favicons per URL); a static SVG cannot read CSS variables, so pin its
colour to the token value and test that they stay equal; comments quoting the retired name trip
the branding test, so describe it without naming it.

## 2026-11-11 — "Empty" is a result, not a default

An empty array is what a list looks like before it loads, after it fails, and when it is truly empty. Any screen that draws an empty state from `list.length === 0` alone is making a claim about the user's data that it cannot back. Keep the load state next to the list ("loading" / "ready" / "error") and let only "ready and empty" say "you have nothing".

Also check who fetches. If the only component that loads a list can be unmounted by a layout choice (a collapsed panel, a breakpoint), every consumer of that list silently sees "empty" in that layout. Test the collapsed and narrow layouts with a non-empty backend.
## 2026-11-11 — `disabled={busy}` is not a lock

A disabled attribute driven by state protects against the second click only after React has committed. Two activations in one tick (a double click, Enter held, a duplicated event) both run the handler. Any handler that starts a job, submits a graded attempt, writes, or downloads needs a synchronous lock: a ref checked and set before the first `await`, cleared in `finally`. Test it by firing two clicks inside one `act`.
## 2026-11-13 — Removing the container does not clean up a portal

A test that only detaches its container leaves every portal (dialogs, toasts, menus) mounted in
`document.body`, and a later test's `document.body.querySelector` finds the leftover. It hides
while tests run in file order and shows up only under `--sequence.shuffle`. Always unmount the
React root in `afterEach`; to check a file for order dependence, run it with a few shuffle seeds.

## 2026-11-16 — One isolation rule, applied at every door

The migration guard had the strong rule (loopback or CI host, `_test` name, not the
production target, live check); pytest, the guided job store and the E2E server each had
a weaker one or none. Put the rule in one function and call it from every entry point
that opens a connection in a test or dev run. And `os.environ.pop` does not keep a value
out: `load_dotenv` fills every absent variable from `.env`; set it to `""` instead.

## 2026-11-17 — `fut.result(timeout)` inside `with ThreadPoolExecutor` is not a timeout

The context manager's exit waits for the worker, so the caller blocks until the call ends
anyway. If a timeout matters, shut the executor down without waiting, give every client
library its own transport timeout (check the field really exists in the installed
version: an unknown keyword may be silently ignored), share one deadline across retries
and fallbacks, and never claim the provider stopped working: Python cannot cancel it.
## 2026-11-12 — A param change is not a remount: tie every async load to the id it was started for

Root cause of V6 bug hunt #4 and #14: a route component stays mounted when only `:id` changes,
so a `load()` keyed by that id can have an older run still in flight. Prevention: in any page
whose effect loads by a route param, capture the id at the start and compare it with a ref of
the current id after every `await`, including in `catch` and `finally`; a "mounted" flag alone
does not catch this. Test it by resolving the old request after the new one.

## 2026-11-12 — A cancel flag that the next attempt resets is not a cancel

One boolean cannot represent "attempt A is cancelled" once attempt B exists: B must clear the flag to run, and that un-cancels A. Give each attempt its own identity (a counter captured in the closure) and compare identities after every `await`. The same applies to "replace the last message": after an `await`, "last" may belong to someone else, so address the item you created.

## 2026-11-13 — React state is not a same-turn submission lock

Disabling a button from state protects later renders, not two event calls that run before the
render commits. For an async action that must be single-flight, acquire a ref synchronously
before the first `await`, hold it for the whole operation (including polling), and release it
in `finally`. If cancellation can permit a replacement attempt while the old promise settles,
combine the lock with attempt identity so the old `finally` cannot unlock the replacement.
Regression tests must invoke the handler twice synchronously in one `act()`.

## 2026-11-14 — A frontend double-submit lock is not idempotency

A ref lock stops one tab from sending twice. It does nothing for a second tab, a retried
request or a proxy replay, and the server then graded twice because its status check was a
plain read followed by a write. Guard the transition where the data lives (row lock or
conditional update), and prove it with a test that parks both threads between the read and
the write; without that barrier the race test passes on the broken code.


## 2026-11-15 — Store the idempotency key on the row it created

A separate idempotency table needs its own expiry, and an expired record turns the next
retry into a fresh operation. Putting the key on the attempt itself ties its lifetime to the
result and lets one partial unique index do the deduplication. Send it in the body when web
and API are on different origins: a new header needs the CORS allowlist deployed first.


## 2026-11-16 — `IF NOT EXISTS` is not "exists and works" for a CONCURRENTLY index

A concurrent index build that fails leaves an INVALID index behind under the right name.
Any idempotent guard that checks the name only (`IF NOT EXISTS`, `to_regclass`) then treats
a useless index as done. Check the definition in `pg_index` (valid, ready, unique, columns,
predicate), fail the migration if it is wrong, and check again at deploy time: once
`alembic_version` is at head the revision never runs again. Repairing an index on production
(DROP/REINDEX) is a manual, approved step, not something a migration does on its own.


## 2026-11-16 — A test teardown must undo what a failed test can leave behind

Teardown code runs after a failed test, but only works if it does not depend on the test
having reached its end. A fixture that rebuilds a unique index must first remove the
duplicates a half-finished test may have left, or one failure turns into errors in other
files. And any `subprocess.run(text=True)` that reads Vietnamese output needs
`encoding="utf-8"`: the Windows default is cp1252.


## 2026-11-17 — A claim that only fences the final write still pays twice

`save_grades(once=True)` stopped a second grader from writing, but only after it had
called the model for every answer. Fence the expensive part: decide who the grader is
before the work starts (register the job under the claim, refuse a stale or duplicated
job at start), and give back what a failure did not use (claim, retry count) so a retry
is neither blocked by a ghost job nor charged for work that never ran.

## 2026-11-17 — An E2E that needs a stub must prove the stub is there

Writing `FE/e2e/quiz-grading-recovery.spec.js` (QuizResult 202/200/409 against the real
backend) hit three wrong assumptions, and Codex task33 found five weaknesses:

- **A failing model call does not stall an attempt.** `grade_short_answer` turns a
  provider error into "ungraded", and the attempt is graded. Only a grading *job* that
  dies leaves it `submitted` with no live claim ("stalled"). The E2E stub got a separate
  crash marker that raises outside the model call.
- **The fake ingest writes FAISS only.** Quizzes read `document_chunks` (PostgreSQL), and
  the public `status` stays `processing` (`ingest_status` is the pipeline state). The
  diagnostic stub seeds one chunk with `ON CONFLICT DO NOTHING`; a check-then-insert lost
  a race on `uq_document_chunks_doc_index` under concurrent jobs.
- **`reuseExistingServer` ignores `webServer.env`.** Locally, Playwright reuses any healthy
  process on the port, so a dev backend with provider keys would get the spec's quiz and
  grading calls. The spec now requires `GET /__e2e__/stubs` (only `run_e2e_server.py`
  serves it) in `beforeAll`; stub env is set after `...process.env` so the shell cannot
  turn it off.
- "200 = nothing regraded" needs a counter, not equal fields (the stub is
  deterministic); a cumulative response listener can credit a duplicate request to the
  next click — wait per click and count at the end; a 1 s transient UI state is a race.

Regression: the spec itself (2 tests, both auth modes); the guard was checked with an
unrelated healthy server on :8080 (spec refused before any quiz call).

## 2026-11-17 — Vitest "all tests passed" is not a pass: read the exit code

PR #190 CI failed with `Test Files 233 passed` and six `##[error] No "regradeAttempt"
export is defined on the "../../utils/studyApi" mock`. `QuizResult.thuChamLai` compared
`gui === regradeAttempt`, which reads the export even on the old "Thử chấm lại" path;
the older QuizResult test files mock `studyApi` without it. Vitest reports such an access
as an unhandled error after the tests and exits 1. The local check grepped only the
"Tests" line, so it looked green. Fix: an explicit `{ focusBanner }` option instead of
comparing functions. Prevention: judge a run by its exit code (`echo $?`), not by
grepping the summary line; and do not read a module export on a path that does not use it.

# A claim needs its heartbeat wherever the grader runs (2026-11-18, task39)

The job path renewed its claim before each model call; the in-request path that reused
the same primitives did not, so the lease silently became the limit of a regrade.
Reusing a fenced primitive means reusing its heartbeat too. And a page that rebuilds
its state after a reload must read the same states it shows live (here: provisional),
not a summary endpoint that filters them out.

# A mounted flag must be set on every effect setup (2026-11-19, Codex task44)

`useEffect(() => () => { ref.current = false }, [])` with `useRef(true)` works in tests
and production but breaks under StrictMode, which runs setup, cleanup, setup: the flag is
never set back. Set it in the setup body. And a component reused across route params
needs an identity check (the param it started for) after every await, not only "still
mounted".
# New code cannot patch old code: guard the data where old code also writes (2026-11-19)

An expand-only migration is "safe to roll back" only if the old code is harmless on the
new data. Here the old code's regeneration became destructive once rows were archived,
so the guard had to live in the database (triggers) and in the rollback tool, not in the
new application. When a guard refuses a delete, first map every legitimate cascade into
the table (document, account, attempt deletes) and distinguish them, or the guard breaks
ordinary product actions.

# A race test must drive the real code path, not a hand-written copy of it (2026-11-19)

The first race test issued the SQL in the order the migration's comment assumed (plan
first), while production locked the plan last; the test passed and the real race stayed
open (Codex task50). Drive the real use case and pause it inside its transaction (an
engine `after_cursor_execute` hook), and add a test that pins the SQL order the code
actually sends. Same for gates: a keyword or a name is not proof of behaviour.

# Row-lock reads: put the condition after the lock, not in the WHERE (2026-11-19)

`SELECT ... WHERE id = $1 AND archived_at IS NOT NULL FOR SHARE` judges `archived_at` on
the statement snapshot. A row a concurrent transaction is archiving does not match, so it
is neither locked nor re-read, and the check passes. Lock by key only
(`WHERE id = $1 FOR SHARE`), then test the value PostgreSQL re-fetched after the wait.

## 2026-11-19 — "Delete document" is two different operations here

The Library's "Xoá" is a soft delete (status `deleted`, history kept); the sources
sidebar's "Xóa" is a hard delete that cascades through review history. Earlier reports
said "deleting a document removes the history" without naming the route, and an owner
decision was taken on that wording. Name the exact route and whether it is soft or hard
before writing a warning or asking for a decision.

## 2026-11-19 — A non-owner role under RLS without policies reads 0 rows, silently

Splitting the runtime role from the table owner is the right fix for "the app can
disable its own triggers", but every table here has RLS enabled and no policies. The
new role gets empty results, not errors. Grant `BYPASSRLS` or write policies, and
rehearse on a test database first.

## 2026-11-21 — Least-privilege roles: what the disposable-database run showed

- A non-owner role under RLS with no policy reads 0 rows silently; with per-role
  policies it sees everything, and **`pg_dump` as that role then stops** ("query would
  be affected by row-level security policy") unless given `--enable-row-security`.
- Foreign-key cascades run as the table owner: the app role needs no `DELETE` on child
  tables to hard-delete a document. That is what lets history tables be insert-only.
- A `GRANT` by a non-owner is not an error (PostgreSQL only warns "no privileges were
  granted"). Test the effect (`has_table_privilege`), not the SQLSTATE.
- Auditing DML by tagging statements with the calling frame misattributes ORM flushes:
  a test's `s.delete(row)` executes inside `app.db.session_scope` at commit, so it looks
  like app code. Confirm "the app deletes X" by reading the code, not by the tag alone.
- Running the suite as the app role turns every test clean-up of rows the app may not
  delete into an error, and one failed clean-up leaves rows that break later tests
  (counts, downgrade refusals). Use `tests/_owner_db` for set-up/clean-up, and rerun on
  a fresh database before judging the next failure list.

## 2026-11-21 — On Supabase, the database is reachable by more than one road

Least-privilege on `DATABASE_URL` does not cover the Data API: `SUPABASE_SECRET_KEY`
logs in as `service_role` (BYPASSRLS) and Supabase grants API roles on `public` tables by
default. When the app never uses the Data API for its tables, revoke the API roles there
in the same contract step that runs after every migration, and verify it.

## 2026-11-22 — A name in a URL is not a login, and a pooler hides the project

Parsing `DATABASE_URL` proves nothing about whether it authenticates or where it lands;
`/health` that never queries the database proves nothing either. Before replacing a
running backend, connect with the exact runtime credential and compare a server identity
with the connection the migration verified. On Supabase's shared pooler the host and
database are the same for every project; only the user's `.<project_ref>` differs.
Version-gated privileges (`MAINTAIN` on PostgreSQL 17) must be tested on that version: a
skip on an older CI server is a silent green.
## 2026-11-22 — Remapping token values breaks consumers that bypassed the paired token

PR #197 (V9.3 P1a) changed `--accent`/`--accent-cta`/`--seal` from blue/red to gold-brown and
gold. The token values were accessible in isolation, but six consumers had hard-coded a light
foreground (`#fff`, `#FFFFFF`, `#F5F1E8`) on a token fill: in dark mode they became white on
gold at 1.31–1.63:1 (Codex and agy review, both BLOCK). The same remap made `--warn` equal to
`--accent`, so warning and action read the same, and left V5 blue hard-coded in the mind map
and Export Studio. Root cause: a token remap changes the background under every consumer, but
a literal foreground does not follow. Fix: every solid token fill takes `var(--on-primary)`;
warning got its own value; blue and retired fonts replaced by tokens. Regression:
`FE/src/styles.v93Contract.test.js` checks WCAG pairs in both themes, role distinctness, and
scans CSS and inline styles for light literals on token fills, legacy blue, retired fonts,
2px accent rings and 44px buttons squeezed into `h-8/9/10`. Prevention: before remapping a
token, grep every consumer of it and of literal foregrounds near it, and keep the scan test.

## A mobile nav mounted in one shell vanishes on the page it links to (V9.3 P1b, 2026-11-22)

The first P1b bottom nav lived only in `StudyShell`, so tapping "Học tập" opened the
Workspace (`MainLayout`, its own shell) and the nav disappeared. Every destination a
global nav links to must render that nav too: `MainLayout` now mounts `AppNavBar`
in its flex column (`--inflow`, not fixed, so it never covers the chat composer),
and `MainLayout.v93Shell.test.jsx` pins it with "Học tập" as `aria-current`.
Screenshots measure the composer bottom against the nav top at 390/640px.

## A new fixed bar must re-check every other fixed layer at that edge (PR #200, Codex P2, 2026-11-22)

The P1b bottom nav was in-flow and covered nothing, but the existing toast stack is
fixed at `bottom: 1rem` with a far higher z-index, so at <=700px a toast sat on top
of the nav for five seconds. Root cause: the nav was checked against the composer
only, not against other fixed layers anchored to the same edge. Fix: `.toast-stack`
offsets by `64px + 16px + safe-area` at <=700px; the screenshot metrics now include
`toastOverNav`. Same review: `useLocation().pathname` keeps a trailing slash that
React Router still matches, so nav matchers normalise it before comparing.

## A helper inside a <label> renames the field (V9.3 P2b, 2026-11-23)

The first P2 register form put "Ít nhất 8 ký tự." inside the password `<label>`. The
field's accessible name became "Mật khẩu Ít nhất 8 ký tự.", so `getByLabel("Mật khẩu",
{ exact: true })` in `e2e/fixtures.js` (every critical flow registers through it) would
no longer find the field. Helpers and errors go next to the label, linked with
`aria-describedby`; `Auth.v93.test.jsx` pins `input.labels[0].textContent === "Mật khẩu"`.

## Ink surfaces re-declare the dark tokens instead of hard-coding colours (V9.3 P2, 2026-11-23)

The landing hero/header/final band and the auth intro must stay dark in both themes. A
`.lp-ink` scope re-declares the dark token set, so buttons, cite chips, cards and the focus
ring inside use their contract-tested dark pairs with no per-component overrides. Any
probe that reads colours from `:root` must read them from the element's own scope instead
(`landing-wordmark-contrast.spec.js` now reads the header's custom properties).

## 2026-11-23 — A design spec written against a prototype is not the product's contract

V9.3 spec 05 caps uploads at 25 MiB, PDF/DOCX/TXT only, collection names at 50 characters. Those
are the prototype's numbers. The backend accepts 23 formats, a request-wide 100 MiB
(`MAX_UPLOAD_MB`), and 100-character collection names. Copying the spec would have refused files
learners upload today. Before turning a spec limit into a check, grep the backend for the real
one and keep a single source (here the `accept` string that BE/tests/test_upload_formats.py pins).
A size check on the client mirrors a request-wide server cap only approximately: keep the
server's 413 visible on the file's own row.

Also: a comment that quotes a retired label trips `toolsUploadLabels.test.js` like live copy does.

Regression (Codex review of #202, fixed red-first): a per-file queue that is rebuilt on every
pick silently drops failed rows and their File objects, so "retry" has nothing to send; carry
failed rows across picks. A status card keyed on "the last upload" must be cleared when a new
batch starts, or it names the wrong document. And a refresh that flips the page's `loading`
flag unmounts the list, the queue and the focused button with it: refresh quietly after an
action the user is still looking at. Tests: DocumentList.v93Upload.test.jsx (fail A, pick B,
retry A; two batches with an all-failed second; focus after retry and close).

## 2026-11-23 — Moving a block to a new page: check the numbers it already shows

V9.3 P3b moved the learning home from the Library to a new dashboard that also has its own
"Kết quả luyện tập". The reused block already printed the quiz average, so the page showed it
twice; only a screenshot caught it. And `count ?? 0` turned a field the API did not send into
"0 đã nắm", presenting missing data as a measured zero. When composing a page from existing
blocks, list every number each block renders; render "missing" as absent or as a sentence,
never as 0. Tests: Dashboard.test.jsx ("shows the quiz average once", "leaves out the concept
line when the API does not report concepts").

Regression (Codex review of #203, fixed red-first): a new page that lists attempts must reuse
the existing routing/label contract (`baiLam` in utils/tienDoHoc.js), not a second table:
practice and submitted attempts went to the wrong flow. A failed source (`null`) and an empty
one (`[]`) need different output. Per-account page state must be keyed by the account: an
effect that resets state runs AFTER the new account's first commit, which shows the previous
account's data; a `useLayoutEffect` probe sees that frame where `act()` hides it. A retry that
swaps the button for a loading line must move focus to a persistent node first.

## 2026-11-23 — A new header control on the workspace: run mobile-header.spec.js, not just your own spec

V9.3 P4 added a 40px "Tập trung" toggle next to the mode switch. Its own specs passed; the
compact-header contract (mobile-header.spec.js: one 56px row, no overflow, every control >= 40px
hitting its own centre) failed at 375/390px: the header overflowed by 16px. The 320px case had
already moved items into the tools menu, so 320 passed and hid the problem. Fix: phones enter
Focus Mode from the "Công cụ học" menu; the exit toggle shows only once focus is on (the other
header actions are hidden then, so it fits). Also: a full fixture run in parallel with another
Playwright run produced load-only failures; re-run suspects alone and compare with the baseline
before calling anything a regression.

Regression (CI Fixture Smoke on #205/#206): mobile-header.spec.js "popover ... closes on outside
click" clicked a fixed (160, 690) at 320x720. Since V9.3 P1b that point is the bottom nav, so the
"outside click" followed a link and the next step raced the lazy route (2 of 3 local runs failed;
#204 passed only because its 5-item nav puts "Học tập" = the current /app there). An "outside
click" must target a measured blank spot, never a viewport coordinate that new chrome can occupy.

Regression (Codex review of #206, fixed red-first): Focus Mode collapsed the evidence column
through usePanelLayout's setter, which persists every change; reloading or leaving while focused
overwrote the learner's saved layout. A temporary view state must never go through a persisting
setter: derive the visible state (`rightCollapsed = focusMode ? !focusRightShown : saved`) and
route every write through one helper that knows which one to change. Test: remount while
focused and assert the saved layout and the visible panel.

## Fixture specs pinned retired theme colours as literals (V9.3, 2026-11-24)

brand-mark, marker-keyboard and export-root-color-artifacts asserted #F1333A/#D86A53/#126CF2
after V9.3 P1a moved --brand, --focus and --accent-cta. They are outside CI Fixture Smoke, so
15 failures sat unnoticed for several PRs. The export spec called the theme default root a
"saved" colour although the fixture saves no appearance. Root cause: tests copied token values
instead of reading the token or the source element. Prevention: resolve the token in the page
(probe element with `color: var(--token)`) or compare an export with the source node's computed
colour, and pin the literal only once, next to the comment naming the contract it comes from.
## Header controls under a drawer backdrop; a select clipped by its native arrow (V9.3 P4b, 2026-11-24)

1. The new "Nguồn"/"Dẫn chứng" header buttons could not be clicked while a drawer or the tablet
shelf was open: the backdrop is `fixed inset-0 z-30` and the header had no z-index, so the
backdrop covered it (workspace-panel-controls.spec.js, 700/768/1024px). Root cause: a control
that toggles a panel must sit above that panel's backdrop. Fix: header `relative z-[45]`, above
backdrops (30) and drawers (40), below modals (50). Prevention: e2e toggles a panel open and
closed from the same control, and switches panels while one is open.
2. The <=700px "Chế độ học" select clipped "Trò chuyện" at 375px: a fixed width with the
native arrow drawn inside the content box. Found only in the screenshot; size and overflow
checks passed. Fix: `appearance: none` + drawn chevron in the right padding; regression: the
e2e measures the longest option against the select's text box.
3. Two Playwright runs in the same worktree wipe each other's `test-results` (trace ENOENT on
close). Run one suite per worktree at a time, or give each run its own --output.

## Codex #208: a tool opener used the overlay flag on a desktop column; a menu without its keys (2026-11-24)

1. P1: "Công cụ học" tools (Gia sư AI, Dòng thời gian, Kiến thức) called only openRight(), which
sets the transient overlay flag. A desktop column is shown by rightCollapsed, so a collapsed
column stayed closed. It was hidden while the wide default had the column open; P4b's
"evidence closed by default" exposed it on every first run. Root cause: two flags for one
surface and an opener that only knew one. Fix: overlays (drawer, Mind Map) use openRight, a
column goes through setRightCollapsed(false) (focus-aware). Prevention: when a default changes,
re-run every opener of that surface from the new default state; tests at 1440 first-run and
1024 saved-collapsed assert the column is visible.
2. P2: StudyToolsMenu said role="menu" but had no arrow/Home/End keys or initial focus. Once
the phone panel controls lived only in that menu, it mattered. Fix: focus the first item on
open; ArrowDown/ArrowUp wrap, Home/End jump; Escape returns focus to the trigger. Declaring an
ARIA pattern means implementing its keyboard contract.

## P4b CI: a header that fit on Windows overflowed on Linux; a second e2e folder missed (2026-11-24)

1. mobile-header.spec 1280px passed locally and overflowed by 24px in CI (Linux rendering differs;
the exact cause, font metrics vs. a font not loaded in CI, was never established).
A header row with less than ~30px slack locally is not safe. Fix: the Tập trung label also waits
for 1440px. Prevention: when adding to the header, measure slack at the tightest desktop width
and keep a margin for font metrics.
2. The <=700px select hid the tab row; e2e-fixture/ specs were updated but e2e/ (real-backend
Critical Flows) still waited for the tab row at 390px. Prevention: grep every Playwright folder
(e2e/ and e2e-fixture/) for a selector before changing what it points at.

## Independent request counters for independent Reader resources (V9.3 P5a, 2026-11-24)

The first Reader draft shared one stale-response counter between the caller-owned document-list
request and the selected document's sections/chunks request. On the initial commit, the content
effect correctly observed that no document had resolved yet, but incremented the shared counter;
that made the still-valid `/api/documents` response look stale and left the Reader loading forever.
Root cause: the counter represented a component render sequence instead of one request lifecycle.
Fix: the owned-list request and document-content request have separate counters, and only a new
request or cleanup in the same resource family invalidates its response. Regression:
`ReaderPane.test.jsx` loads the owned list, paginates 501 chunks, changes documents while an old
sections response is pending, and retries a failed sections request. Prevention: a stale-response
token must be scoped to the resource/effect it guards; never reuse it across independent fetches.

The same review found that chat evidence snippets longer than 600 characters end with a server-added
ellipsis. Comparing that punctuation literally makes a valid `embedding_id` look stale because the
stored chunk never contains the added ellipsis. The verifier now removes only a trailing truncation
marker before its normalized contains check; a mismatched truncated snippet still fails. Regression:
`readerModel.test.js` covers both the valid truncated prefix and a foreign truncated prefix.

## P5a review: mind-map citations are FAISS ids; five tabs must not cost the desktop labels (2026-11-24)

1. KnowledgeInspector sent mind-map citations to the Reader as kind "studymap" (matched on the
DocumentChunk UUID), but BE mindmap/context.py resolves node chunk_refs through index.json: their
chunk_id is the global FAISS id (= embedding_id). Every "Đọc đoạn này trong nguồn" would have
shown the stale message. Root cause: three citation sources, two id spaces, one assumed. Fix:
kind "index" matches embedding_id like chat. Prevention: name the id space at the producer
(trace the BE builder) before choosing the match field. Regression: readerModel.test.js,
KnowledgeInspector.readerCitation.test.jsx.
2. Fitting five mode tabs, the first P5a version hid the tab labels below 1800px and flipped the
1280/1440 "labels visible" assertion. Labels that name the main navigation give way last: tab
labels from 1440px, library label from 1600px, Nguồn/Dẫn chứng/Tập trung labels from 1800px;
the five-mode slack test (>=40px at 1280/1440/1600/1920) stays.
3. CI #211 (protected-auth Critical Flows): the Reader pane, mounted hidden in every workspace,
fetched the document list, the sections and EVERY chunk page of the active source on each load.
Same class as the P5b Notes miss: a hidden pane must not load or render until first opened.
Regression: ReaderPane.test.jsx 'requests nothing while hidden'.
4. P2 review finding: a manually picked document in ReaderPane must not block new citation navigation.
When the learner manually selected document B, `manualDocumentId` remained sticky across all subsequent
prop changes, causing any newly clicked chat or mind-map citation for document A to fail verification
on document B and falsely emit `CITATION_STALE_MESSAGE`. Root cause: manual selection was treated as
permanently overriding automatic resolution, even for discrete citation navigation events. Fix: track the citation's
`nonce` (attached by `onOpenReaderCitation`); when a citation arrives with a new `nonce`, clear
`manualDocumentId` so the citation's own unique mapping resolves document A. Workspace source changes
(`selectedSources` changes without a new citation) leave `manualDocumentId` intact.
Regression: `ReaderPane.test.jsx` 'switches from a manually picked document to a citation document when a citation arrives with a new nonce'.

## P5a: reading position kept exactly; a test that compared with the value it set (2026-11-24)

reader.spec 'mode switches keep reading position' failed intermittently on the a8d3d3a baseline too
(416/424 vs 420): the Reader relied on the browser keeping scrollTop through display:none, and the
test compared with the 420 it had just set although scroll anchoring had already moved the real
position. The pane now saves scrollTop on scroll while visible and restores it on activation
(unit: 'restores the exact scroll position after being hidden'); the e2e compares the settled
position before the round trip with the one after (exact), and checks it is near 420.

## A stem is a name, not an identity: cross-tenant reads/deletes on a shared stem (V9.3 security, 2026-11-24)

Found by the P5a Reader audit (agy) and verified by Codex. Every stem-scoped path authorized
through `owned_stems` / `_source_owner_ok`: query/RAG source resolution, `/list-indexed`,
summary/mind-map gates, `/chunk-text`, `/delete-source`, memory tree. With two owners on one
canonical stem (legacy/imported rows, concurrent same-name uploads, per-process registry caches;
a soft-deleted document keeps its chunks in the index under its stem):
- `/list-indexed` grouped the whole index by stem and returned both owners' chunk text;
- `_source_owner_ok` returned on the FIRST registry row with the stem, so registry order decided;
- `/delete-source` and `DELETE /sources/<id>` purged index chunks, memory tree and mind maps BY
  STEM after checking one row's owner, destroying the other owner's data.
Root cause: authorization keyed on a display-derived name. Normal sequential uploads de-duplicate
stems globally, which hid it; nothing in the schema guarantees it.
Fix (no API/migration): in protected mode a stem is usable by U only when EVERY document row
carrying it, soft-deleted included (`repository.stem_owners`), is U's; ownerless rows count as
another owner; an unreadable owner view refuses. `/chunk-text` trusts the chunk's own row
(`document_chunks.embedding_id` -> `documents.user_id`, deleted or mixed -> refuse) and falls back
to the stem rule only for legacy entries. Purge-by-stem deletes on a shared stem answer 409
`shared_source_stem` instead of purging or orphaning chunks.
Trade-off: both owners of a shared stem lose stem-scoped access (chat/list/summary/mind map) to
it until it is resolved; document-id routes still work. A per-document identity in the index
(or a unique stem constraint) is the schema follow-up, owner approval needed.
Regression: `BE/tests/test_stem_tenant_isolation.py` (11 tests, red log sec-red.log).
Prevention: never authorize by a value derived from a filename; when two rows can share a key,
test the two-owner case and assert nothing is chosen by order.
Follow-up (side review, same PR): upload de-duplication (`_unique_display_filename`) only saw
live rows, so a new upload could take the stem of someone else's soft-deleted document and be
locked out by the new rule without a message. It now skips every stem any document row carries.
When a rule widens what counts as "taken", every place that hands out the same key must widen too.

Independent review of #209 (GPT-6, BLOCK) found two more, fixed red-first (sec2-red.log):
- P1 stale per-process caches: `all_rows()`/`stem_owners()` cache per process and
  `invalidate_cache()` only clears the writer, so another worker could authorize a stem that had
  just become shared. Ownership now reads a fresh, SQL-filtered owner view for only the stems being
  decided (`repository.owners_for_stems`). A first attempt bypassed the cache by re-reading the
  whole documents table on every protected check (135 ms at 3,000 rows); the filtered query is
  2.7 ms (sec2-bench.log). Stem-wide deletes take a PostgreSQL advisory lock for the stem for the
  rest of the request and re-check under it.
- P2 racing/blind upload naming: two owners uploading one name at once both got the same stem
  (reproduced). Naming and the row create now run under the stem-family advisory lock
  (`acquire_stem_lock`, pg_try_advisory_lock with a timeout), and an unreadable owner view or a
  lock timeout answers 503 ownership_unavailable instead of naming blind.
Prevention: a per-process cache is never an authorization source when more than one process can
write; cost a security fix with real row counts before calling it cheap.

## P5b Notes: native controls on white in dark mode; a mode helper that raced a reload (2026-11-24)

1. The Notes select and textarea had class names but no CSS, so they kept the browser's white
default while their text took the light dark-theme token: unreadable. Unit tests and every e2e
assertion passed; only the dark screenshot showed it. Fix: token surface for native controls.
Regression: notes-preview.spec.js compares the controls' background with the resolved --bg-card.
Prevention: every new native control gets a dark-mode surface check, not only a screenshot.
2. e2e helper chooseMode() called isVisible() right after a reload, before the <=700px select
rendered, and fell through to clicking a hidden tab. isVisible() does not wait: wait for the
visible control first (waitForModeControl).
3. A 4th mode tab overflowed the 1280/1440 desktop header (38px / 21px). Text labels of
Nguồn/Dẫn chứng/Tập trung now start at 1600px and the library label at 1440px. Measured slack
(natural header width): +102px at 1440, +65px at 1600 with labels. A 5th tab needs its own budget.
4. CI #210 again caught e2e/study-library-navigation (real backend) still expecting 3 tabs: the
same miss as P4b, despite the lesson above. A written lesson is not a check. Before pushing a
change to the mode tabs or header, run: `grep -rn 'getByRole("tab")\|Chế độ Workspace' FE/e2e FE/e2e-fixture`.
5. The hidden Notes pane rendered "Đang tải danh sách tài liệu…" in <main> before it was opened,
doubling the sidebar/chat loading text that source-loading-state.spec counts. A pane mounted
hidden must render nothing until first opened, and must not reuse another surface's status text.
6. Independent review of #210 (BLOCK), fixed red-first (p5b-review-red.log):
- P1: the mounted pane kept one document list for every account and keyed edits by props while
  the shown text still belonged to the previous identity. The list now reloads per account
  (late responses dropped), the textarea renders only when the loaded {user, document} equals
  the props, and edits/deletes are keyed by the loaded identity.
- P2: forced session ends (401, bfcache user mismatch, logout after a password change) dropped
  pending drafts silently. Every session end now writes pending drafts first; a refused write
  is never reported as saved and the login screen says once that a draft was lost.
- P3: the delete confirmation took focus nowhere. Focus goes to "Huỷ", Escape cancels, focus
  returns to the trigger.
Prevention: a component that outlives an identity change binds its state to that identity, not
to whatever props it last saw; every exit path of a session goes through one cleanup.

## Reader scroll round-trip flake: measured before the layout settled (2026-11-24, #211 merge review)

Symptom: `reader.spec.js` "keyboard reaches the Reader tab..." failed intermittently after the
#211/integ merge (420 vs 425, 424 vs 420; 2/5 then 6/10 isolated runs). Root cause (instrumented
with ResizeObserver + scroll log): `.reader-scroll` scrollHeight was still changing when the test
set `scrollTop = 420` (1589 or 1544, settling at 1571: web fonts / late layout), so scroll anchoring
moved the position a few px AFTER `before` was read. ReaderPane's restore was correct (it saved the
anchored value from the scroll event). A first attempt that captured scrollTop at hide time did not
help and was reverted: never fix a flake before logging what actually moves.
Fix: wait for `document.fonts.ready` and a stable scrollHeight before setting and reading the
position; poll the restored value for stability across frames, then require exact equality.
Regression: 10/10 isolated, 20/20 with --repeat-each=20 --workers=4, review group 164/164.
Prevention: any e2e that asserts an exact scroll offset must first wait for a stable scrollHeight.

## Laptop header (V9.3, owner option 2): select below 1600px, labels from measured budget (2026-11-25)

Problem: at 1366px (and 701-1439px) the five mode tabs were icon-only and Nguồn/Dẫn chứng/Tập
trung/Thư viện were icon-only too: nothing in the header named the current mode in text.
Root cause of the old breakpoints: five labelled tabs need ~565px (default font, which was Be Vietnam
Pro loaded from Google Fonts) / ~582px (Verdana);
with them visible nothing else could carry a label below ~1800px.
CORRECTED 2026-11-25: an earlier version of this entry said "Be Vietnam Pro is never loaded" and
blamed that for "fits locally, overflows on CI". Both were wrong / unverified: index.css line 1
imported it from Google Fonts (the search missed the URL spelling "Be+Vietnam"; font-loading.spec.js
showed the WOFF2 coming from fonts.gstatic.com). Why the P4b header overflowed by 24px only on Linux
CI is NOT established (font hinting/metrics on Linux, or Google Fonts unreachable in CI, are both
possible); the Verdana budget stays as a conservative margin. The fonts are now bundled with
@fontsource (see "Fonts bundled with @fontsource" below) and the header was re-measured.
Fix: one labelled "Chế độ học" select below 1600px (CSS swaps it with the tablist; same state, no
requests). Labels where the measured slack allows it with a wide font (Verdana, >= DejaVu width):
panel labels 1280-1599px and from 1800px; library label from 1366px; five labelled tabs from
1600px (40px tall). The first version put the tabs at 1440px (the brief's starting point); that
left 1440-1599px laptops with icon-only Nguồn/Dẫn chứng/Tập trung while 1366px had labels, so the
owner moved the tabs to 1600px (slack with every label, Verdana: +194 at 1440, +290 at 1536). Select text box 8px/24px padding so "Sơ đồ tư duy" (92px in
Verdana) fits the 128px select without widening the 375px phone header. Theme, usage and account
triggers were 36px on desktop: now 40px.
Regression: e2e-fixture/laptop-header.spec.js (64 tests: 13 widths x light/dark x normal/wide font,
labels per width, resize keeps mode/Focus/chat draft/Notes draft and sends nothing, Reader loads
nothing, keyboard select/tabs, zoom 200% as 683/768px). Red on 27fec57: 55/64 failed.
Prevention: before changing header breakpoints, run the measurement in laptop-header.spec.js with
the wide font; slack < 16px with Verdana or < 40px with the default font is not safe. Specs must
choose modes with chooseMode()/waitForModeControl() (e2e-fixture/workspaceMode.js), never by
clicking or waiting for a visible tab: the default Playwright viewport (1280) now shows the select,
and getByRole("tab") skips hidden tabs, so assert aria-selected through a CSS locator.
Pre-existing flake seen (not this change): exact-node-export-v3.spec.js:240 node width 74.9 vs 76.1
(2/3 failed on integ 27fec57 too).
CI follow-up (E2E Critical Flows on 3678955, red): two `e2e/` specs (real backend, not runnable in
the local fixture run) still assumed the tab row. (1) `critical-flows` read
`page.getByRole("option", { selected: true }).first()` for the map library: with the select now
visible at 1280px, its native `<option>` "Sơ đồ tư duy" matched first and had no inner span, so the
test hung. All option queries are now scoped to the listbox "Chọn sơ đồ". (2)
`study-library-navigation` clicked a visible tab at 1440px (select band). Prevention: when the
mode control changes, also grep `getByRole("option"` and `getByRole("tab"` in BOTH `FE/e2e` and
`FE/e2e-fixture`, and remember `FE/e2e` only runs in CI (Critical Flows).

## One-time "Chế độ học" note below 1600px (V9.3 follow-up to #212, 2026-11-25)

Why: after #212 the five modes sit inside the "Chế độ học" select below 1600px (1280/1366/1440/1536
laptops), so the new Đọc nguồn and Ghi chú modes are only visible after opening the list (side-agent
finding; owner chose a one-time note in its own PR, no analytics/API).
What: a `role="note"` under the select (absolute, so the 56px header does not grow), named by the
select's `aria-describedby`; "Đã hiểu" (40px) closes it and moves focus to the select; the first mode
change through the select also counts as seen. Stored in localStorage `studymap.hint.modes.v1`
(try/catch: blocked storage only means it may come back next visit). Hidden in Focus Mode and from
1600px (it lives inside `.workspace-mode-select`, which is hidden there). No request, no focus steal.
Regression: e2e-fixture/mode-hint.spec.js 15 tests (390/1024/1366/1536 light+dark fit + no focus +
describedby; dismiss by keyboard persists and sends nothing; select change counts; 1600px none;
resize; Focus Mode; returning learner; blocked storage). Red 13/15 before the change.
Gotcha 1: the first version blocked clicks under it (51 specs failed in the first full run). Pre-seeding
"seen" in the Playwright configs made the suite green but HID the real first-visit problem (side-agent
finding). Fix: the note body is `pointer-events: none` (only "Đã hiểu" takes the pointer), the first
press anywhere else sets it aside for this visit only (not saved), and it hides while the tools menu,
a drawer or the tablet shelf is open. No pre-seed: the whole fixture suite runs as a first visit.
Gotcha 2: its accessible name "Các chế độ học" contained the select's label, so
`getByLabel("Chế độ học")` matched two elements (41 strict-mode failures) and a screen reader got two
"chế độ học" names. The note has no name of its own; the select announces it via aria-describedby.
Prevention: never fix a first-run overlay by seeding it away in test config; prove it with the
suite running first-visit. Give helper text no accessible name that repeats a control's label.
Gotcha 3 (agy review of #213, P2): centring the note on the select cut it 22px off the left edge at
320px (the <=340px header hides the library link, so the select sits left of centre; the shell's
overflow-hidden clipped it silently, no page scroll). The note is now `position: fixed`, centred on
the viewport. The spec covers 320/375px too (red -22 before). `aria-describedby` points at the text
`<p>` only, so "Đã hiểu" is not read as part of the select's description.
Owner decision (2026-11-25, after a side-agent note that a visit-only step-aside could show the note
on every visit to a learner who never presses "Đã hiểu"): the note shows on at most 3 visits where it
is actually on screen (`studymap.hint.modes.v1.visits`, counted once per page load and only below
1600px via matchMedia), then stops by itself; "Đã hiểu" or a mode change through the select end it at
once. Regression: mode-hint.spec "three visits at most" (red before) and "from 1600px do not count".
Gotcha 4 (independent review of #213, P3): a first visit opened straight into Mind Map
(`/app?tab=mindmap`) painted the note over the map's contextual toolbar row under the header. The
note is not shown in Mind Map mode, and such a visit is not counted. Regression: mode-hint.spec
"opening straight into Mind Map" (red before).

## Mode note storage hardening (V9.3 Task 6B, agy review of #213 P3, 2026-11-25)

Root cause: the visit counter was read with `Number(raw || 0)`. A corrupted value kept the note
forever or wrote junk back: "abc"/"NaN"/"1.5" -> NaN (never >= 3, NaN + 1 stored as "NaN"), "-2" ->
five visits, "Infinity" -> hidden but left stored. Both keys were read in one try, so a blocked
counter key could hide a valid "seen" flag.
Fix: the counter is trusted only as /^\d+$/, capped at 3 (anything else counts as 0 and is rewritten
as a valid number on the next shown visit); no write once it reaches 3; the seen flag and the counter
are read in separate try blocks.
Regression: mode-hint.spec.js (red 5/35 before): corrupted counts "abc", "-2", "NaN", "1.5", " ",
"Infinity" end within 3 visits and leave 0-3 stored; the counter never passes 3 and stops being
written; "Đã hiểu" stops further writes; a blocked counter key alone keeps the note dismissible.
Prevention: parse stored numbers strictly and clamp; read independent keys independently.

## Three "flaky" fixture tests, investigated to root cause (V9.3 Task 6C, 2026-11-25)

1. mindmap-branch-marker.spec.js "20px circle ... outer side" (right markers 6-8px off, full suite
   and CI only; passed in isolation). ROOT CAUSE, product bug: selection markers are placed from
   the topic widths (offsetLeft/offsetWidth) when selection opens; a web font that finishes later
   re-flows every topic without a DOM mutation, so the MutationObserver never re-placed them. On a
   cold cache / slow network the markers sit off their topics. Deterministic repro: hold the font
   files until selection is open -> off by exactly 8px (the CI number). Ruled out: CPU load (6x
   throttle), fonts arriving before selection. Fix: attachBranchSelectionMode re-scans on
   `document.fonts` "loadingdone" and removes the listener on detach. Regression: new e2e
   "right-side markers follow their topics when web fonts arrive after selection opens" (red before)
   and a unit test (red on the old code).
2. exact-node-export-v3.spec.js:240 "saved appearance and an export-only leaf override ..." (node A
   74.9 vs 76.1px). ROOT CAUSE, test timing: the "canvas not mutated" baseline was read before the
   web fonts swapped in; the font, not the export override, re-flowed node A. Deterministic repro:
   release held fonts right after the baseline read -> exactly 74.897 vs 76.051 (the CI numbers).
   Fix: openSelection waits for `document.fonts.ready` AFTER setting the zoom (waiting before it let
   the map's own initial fit reset the zoom to 1). Assertion unchanged. Verified with fonts delayed
   1500ms (3/3) and the spec x2 (18/18).
3. library-one-list.spec.js:155 "scroll position survives" (CI: scrollY 0 after Back, run
   45416413978). NOT root-caused yet. Ruled out locally: late fonts (2.5s), the save race (state is
   saved as 900 before a same-frame full navigation), bfcache (navigation type back_forward,
   persisted false), slow /auth/me on the way back (1.2s), Chromium's own scroll restoration
   (switched to manual). Not changed: no skip, no loosened assertion. Next: capture a CI trace with
   the stored sessionStorage value, `loading`, and document height at the restore frame.
Prevention: before calling a test "flaky", log what moved and try to make it deterministic (hold a
resource, throttle, reorder); a fixed wait (400ms) or a single pre-read is never a settled state.

## Notes: a direct account switch rendered the previous account's document titles for one commit (V9.3 Task 6A, 2026-11-25)

Root cause: NotesPane kept `docs`, `pickedId` and `loadError` without the account they belonged to.
When a mounted pane received a different `userId`, the first commit still built the document picker
from the previous account's list; the reload effect (passive) cleared it only afterwards. The note
text was already gated by the loaded identity (#210), the titles were not (#210 review P3).
Fix: every per-account value is stored with its owner (`{ userId, list }`, `{ userId, id }`,
`errorFor`) and used only while that owner is the signed-in account; otherwise the pane shows its
loading state until the new account's list arrives.
Regression: NotesPane.test.jsx "never shows the previous account's titles or note, even in the first
commit after a switch": a useLayoutEffect probe snapshots the DOM of every commit; red before
(commit 0 contained "Bí mật của u1.pdf").
Prevention: per-account UI state carries its owner; a test of "after the switch" must look at the
first commit, not at the settled DOM.

## Fonts bundled with @fontsource instead of Google Fonts; a wrong "never loaded" claim (V9.3, 2026-11-25)

Owner decision: Be Vietnam Pro (400/500/600/700/800) and IBM Plex Mono (400/500/600), both OFL-1.1,
installed with npm (`@fontsource/*@5.3.0`) and `@import`ed at the top of `src/index.css`, so every
entry that loads index.css (app, fixture harness, QA pages) gets them; Vite emits hashed WOFF2 assets
(30 files: latin / latin-ext / vietnamese faces split by unicode-range, font-display: swap). The
runtime `@import url('https://fonts.googleapis.com/...')` is gone (third-party request on every load,
offline/CI-dependent).
Correction: during #212 I reported "Be Vietnam Pro is never loaded". Wrong: index.css line 1 imported
it from Google Fonts; my grep searched "Be Vietnam" and missed the URL spelling "Be+Vietnam". The
red run of font-loading.spec.js on d51cbe0 showed the WOFF2 coming from fonts.gstatic.com.
Prevention: search for the URL form too (`Be+Vietnam`, `googleapis`) and prove font claims with
FontFaceSet / network, never with getComputedStyle().fontFamily (it echoes the stack).
Also: three specs simulated "fallback font" by blocking only fonts.(googleapis|gstatic).com; with
bundled fonts that blocked nothing, so they now also block `.woff2` (chat-start, landing-v6,
round6-library-action-matrix).
Regression: e2e-fixture/font-loading.spec.js (FontFaceSet loaded incl. the Vietnamese subset,
same-origin WOFF2 200, no Google request, rendered-width proof, body/header/select/textarea/Reader/
Notes, blocked-font fallback at 390/1366/1600). Header re-measured at 14 widths x bundled/blocked/
Verdana: no overflow, 56px, min target 40 (QA evidence fonts/header-measurement-report.md).
Reader mode icon BookOpen -> FileText (library keeps BookOpen, summary ScrollText).
Follow-up on #214 (full fixture run): mindmap-toolbar-root-collapse "root-only collapse ... without
moving the viewport" failed 3/48 with the bundled fonts (0/48 on d51cbe0 with Google Fonts): the
canvas transform went -19.5px -> -19.5001px. Root cause: after a depth preset, MindElixirView
re-anchors the root centre with `mind.move(dx, dy)` even when the offset is a floating-point residue;
the @fontsource build of Be Vietnam Pro gives the root topic slightly different fractional metrics,
which produced dx/dy of ~0.0001px. Fix: move only when |dx| or |dy| >= 0.01px (real drift is still
corrected). The test was not changed. Verified: root-collapse + depth-preset specs x4 = 132/132.
Review follow-ups on #214 (2026-11-25):
- Independent review P2 / owner decision: Export Studio offered "Sans (Inter)" and "Serif
  (Spectral)" and the "Tài liệu học tập" preset defaulted to Spectral, but neither font was ever
  loaded (the Google import only had Be Vietnam Pro + IBM Plex Mono), so image exports fell back to
  the machine's fonts. Owner chose Be Vietnam Pro only: FONT_STACKS sans (and the legacy "serif" key
  older saved appearances may hold) -> bundled Be Vietnam Pro; study preset -> sans; font warm-up and
  the legend overlay use it; the image font choice is "Giống canvas" / "Be Vietnam Pro". Documents
  (PDF/DOCX) are built by the backend with its own fonts (DejaVu, Calibri/Times), so they keep a
  generic "Sans" / "Serif" choice (labels no longer claim Inter/Spectral). Red-first unit tests.
- agy P2: round6-library-action-matrix's "webfont" half checked the retired Inter and skipped at all
  7 widths. It now requires a loaded Be Vietnam Pro 600 (bundled, no third-party outage to excuse a
  skip): 59/59 run, 0 skipped.

## Library scroll restoration flake: root cause found in a CI trace (V9.3 Task 5, 2026-11-26)

Symptom: library-one-list.spec.js "scroll position survives" failed only in CI (run 45416413978:
scrollY 0 after Back for 10 s). Five local hypotheses had been ruled out (see "Three flaky fixture
tests" above), and 60 runs under load passed locally.
Evidence: the CI trace (artifact playwright-fixture-report) shows goto("/app") 10 ms after
scrollTo(900). Root cause, product bug: DocumentList saved the position only from "scroll" events,
which fire on the next rendering frame, and in the effect cleanup, which a full-page navigation never
runs. Leaving before that frame (a fast click/keyboard navigation, a loaded CI runner) kept the stale
0, and Chromium's own restoration did not cover it either. Locally the old page always rendered one
more frame before the navigation committed, so the scroll event fired in time.
Fix: both Library save effects also save on `pagehide`, which always runs before the page is left.
Regression: "the Library keeps its position when the page is left before the scroll event fires"
(scroll listeners delayed past the navigation, native restoration off): red (scrollY 0, the CI
number) before, green after; library-one-list x3 = 57/57.
Prevention: state that must survive leaving a page is saved on pagehide too, never only from
frame-driven events or React cleanup. When a flake only reproduces in CI, read its trace first.

## Dependency security: react-router-dom 7.7.1 -> 7.18.5, postcss 8.5.6 -> 8.5.32 (V9.3 Task 6, 2026-11-26)

`npm audit --omit=dev` at 365130f: 15 (7 moderate, 8 high). The browser-runtime ones were
react-router <7.18.0 (open redirect via backslash in <Link>/useNavigate GHSA-wrjc-x8rr-h8h6, plus
SSR/framework-mode advisories that do not apply to this SPA) and postcss (build-time CSS stringify /
source-map advisories). Upgraded to versions published more than two weeks earlier; audit now 10
(7 moderate, 3 high), all transitive build tooling (picomatch, minimatch, brace-expansion, glob,
nanoid, source-map-js, yaml, uuid via react-d3-tree): tracked in v93-open-issues.md, not runtime.
Checks: Vitest 2325/2325, build, lint 63 (baseline); CI Fixture Smoke and Critical Flows.

## A router echo is not a navigation (XB-5, 2026-11-29)

React Router's BrowserRouter changes window.history synchronously and commits the location to
React in a transition. Any "URL -> state" effect therefore sees the app's own writes late, possibly
after a newer user action. Tell echoes from external navigations explicitly (record what you wrote,
key the effect on `location.key`), and test it by holding the commit back in a unit test: real
browsers only show the race by timing (WebKit ~50%, Chromium 0/6), which makes E2E alone a poor
red test.

## A build plugin in dependencies pulls its peers into production (V93-DEP-4, 2026-12-02)

`@tailwindcss/typography` sat in `dependencies`; its peer `tailwindcss` and the whole Tailwind tree
were then counted as production, so `npm audit --omit=dev` reported a critical (`cross-spawn`) that
never ships to users. Moving the plugin to `devDependencies` cut production advisories 11 -> 2 with
0 version changes and a byte-identical bundle. Prevention: build-time plugins (Tailwind, PostCSS,
Vite plugins) go in devDependencies; check `npm audit --omit=dev` when adding one; edit
package.json by hand and run `npm install --package-lock-only` (`npm install --save-dev <pkg>` on an
existing dependency bumps its range instead of moving it).

## A scenario that needs a timer not to have fired must own the clock (V93-NOTES-TIMING, 2026-12-03)

`notes-conflict.spec.js` needed "B has unsaved typing" when A saves, while B's autosave runs 600 ms
after typing. On a fast machine three Playwright actions fit inside 600 ms; on WebKit under load
they took 790 ms and the app (correctly) produced the mirror-image conflict in the other tab. The
assertion was right; the precondition was a race. Pause `context.clock` for the window instead of
hoping the browser is fast, and prove it with a probe that adds the delay on purpose (red before,
green after) rather than with repeat runs on one machine.

## A drag that ends off-viewport can lose its pointerup; never let a pan outlive the button (V9.3 TIMING-1, 2026-12-03)

`marker-click-resolution @390px` failed 3/3 on Firefox only: six dot clicks "changed nothing".
Event logs showed the click's pointerdown landing on `.map-container`, and that click moving the
canvas by hundreds of pixels. Root cause: at 390 px the spec's horizontal `pan()` drags from
x=195 to x=-55. Playwright-Firefox drops the out-of-viewport `pointerup`, so the background-pan
handler in `MindElixirView` stayed armed; the next plain hover (no button) panned the canvas
away from the dot just measured. Chromium delivers the captured pointerup, so it passed. Fix: a
mouse `pointermove` with `buttons === 0` ends the pan (the same state a real user hits after
releasing outside the window). Regression: `MindElixirView.backgroundPan.test.jsx` (red before).

Same PR: fixed `waitForTimeout` pauses in the marker spec replaced by observable waits (canvas
transform + marker positions identical on two animation frames; marker states changed / restored),
and the six post-pr77 pairs split into one test each (one 45 s test took 43-44 s on WebKit).
Coverage unchanged (dots clicked 48/48/42 per viewport). Evidence:
`studymap-qa-execution/v9.3/remediation/timing1/` (before/after x3 + traces, 3 engines).
Prevention: diagnose cross-browser misses with an event-target log before touching waits; a
fixed pause hides a lost event instead of exposing it.

## 2026-11-22 — A project guard by substring is not a guard; exit 2 from argparse is not a refusal

Task63 (Codex BLOCK on the Supabase test-project plan):
- The first probe accepted any URL that merely contained the test project ref. An empty ref
  matched everything. `--local` checked nothing. Every failure still exited 0.
- Root cause: each check tested text, not structure. Results were written to JSON and never
  turned into an exit code.
- Fix: `BE/scripts/supabase_test_probe.py` parses each URL. It requires a pooler host, a
  port per mode, user exactly `<role>.<ref>`, database `postgres` and no query. It requires
  20-letter refs and refuses the production ref anywhere. `--local` accepts loopback
  `*_test` only. Every case has a verdict, and any failure exits 1.
- Related fixes on the same branch:
  - `verify_supabase_storage --strict-env` refuses before `.env` can refill a missing
    variable.
  - `E2E_FAKE_LLM=1` is a fake at the `llm_factory` seam that refuses to start beside a
    real key.
  - `run_e2e_server E2E_REAL_GRAPHS=1` keeps the real graphs and ingest.
- Regression: the red runs of `tests/test_supabase_test_probe.py`,
  `test_storage_strict_env.py` and `test_fake_llm.py`.
- While writing the red tests, the strict-env cases first passed: argparse rejecting the
  unknown `--strict-env` flag also exits 2. The test now requires the refusal text and
  forbids "unrecognized arguments".
- Prevention: a subprocess exit-code test must assert WHY it exited, not only the code.

## An offline fake model must reach each flow's success path, not just "parse" (V9.3 Task 4, 2026-12-03)

#199's E2E_FAKE_LLM answered every JSON prompt with `{}`. That parses, but quiz generation then
failed ("no `questions` array"), and mind-map outline/enrich/relations and summary
summarize/synthesize never called the model at all: they return a degraded skeleton whenever
`SKIP_MODEL_LOAD=1`, which the E2E server always sets. A GATE-1 hosted run would have
"passed" without ever writing a quiz or an enriched map. Now `llm_factory.llm_disabled()`
(SKIP_MODEL_LOAD=1 and not E2E_FAKE_LLM) gates those LLM calls, and `fake_reply` returns, per
flow, JSON that cites only the ids/labels the prompt offers, so the app's own validators accept
it. Tests run the real parsers and validators (`tests/test_fake_llm.py`, red on b3e1f4c).
Prevention: a fake provider's test asserts the flow's success outcome (accepted questions,
non-degraded map, non-empty summary), never only that the output is JSON.
## Green Chromium CI said nothing about Safari or Firefox (V93-PROC-2, 2026-12-03)

CI installed only Chromium, so 12/12 green PRs (#236-#240) shipped with WebKit/Firefox state known
only from manual full runs, and a WebKit-only test race (notes-conflict) surfaced overnight instead
of on the PR. Now `fixture-smoke-firefox` and `fixture-smoke-webkit` run the same smoke specs per
engine, are required by `CI / required` (`scripts/ci_required_gate.py`), and fail on any failed or
flaky test not listed by exact browser + file + title in `FE/e2e-fixture/xb-known-failures.json`.
That list holds OPEN defects with bug ids, printed on every run, never "accepted"; an entry whose
test passes is flagged for removal. The full Firefox/WebKit suite is a manual dispatch of Fixture
Audit (`cross_browser=true`), never scheduled.
CI also runs for PRs into `integ/v6-trial` and on `edited`, so retargeting a PR re-runs CI against
the new base instead of leaving checks from a run against the old base as the latest evidence.
Prevention: a dependency or UI change is not verified until all three engines ran on that SHA.

## Local test runs: one run, real node_modules, stop the whole process tree (V93 Task 8, 2026-12-03)

- A worktree whose `FE/node_modules` is a junction to another checkout makes Vite refuse the
  @fontsource files ("outside of Vite serving allow list"): fonts fall back and layout and timing
  results are not comparable. Run `npm ci` in the worktree for any browser measurement.
- On Windows, stopping a backgrounded `sh script.sh` ended only the outer shell; the script and its
  Playwright/Vite children kept running and a second run wrote into the same output directory.
  Before a rerun: check no fixture port (99xx) is listening and no old script process remains, kill
  the whole tree (`taskkill /T`), use a lock directory and unique ports/output dirs per run.
- Validate a generated PR body before `gh pr edit --body-file` (an encode error once produced an
  empty file that wiped #239's body), and re-read the head SHA after retargeting a PR.

## A verdict script that overrides the runner's exit code must re-check everything the exit code meant (V9.3 PROC-2 review, 2026-12-03)

The Firefox/WebKit smoke jobs keep Playwright's exit code (known open defects make it 1) and let
`xb-smoke-verdict.mjs` decide. The first version only looked for unlisted failed/flaky tests, so
an all-skipped report, a report with runner-level `errors` (spec import failure, globalSetup /
teardown error) or a run that never reached one smoke spec would have been green (Codex P1, agy P2).
Engine output dirs `FE/test-results-<engine>/` were also not gitignored, so `guardTrackedFiles()`
would have thrown in teardown on any failure. Now the verdict fails on report `errors`, on tests
that did not run (skipped without an explicit `test.skip`) or have an unknown status, on zero
executed tests, and on any given smoke spec with no test for the engine; outputs are ignored.
Prevention: when a script replaces an exit code, list every way the runner signals failure and
add a regression test for each (`scripts/xb-smoke-verdict.test.js`).

## A new scenario inserted mid-way through another one empties its log (V9.5 Phase D)

Adding the backup-gate scenarios to `test_deploy_pinning.sh` right after scenario A's first
`pass` put a `reset_controls` before A's owner-URL assertions; they then grepped an empty-ish
log and passed vacuously. `test_deploy_guard_mutations.sh` caught it (`owner-url-not-passed
escaped the harness`). Rule: new scenarios go after the last assertion of the previous one, and
every new guard gets its own mutation (`backup-gate-ignored`).

## Storage restore: trust the backup's own identity, encode every key segment (V9.5, #254)

Codex review of #254 found three real gaps, all fixed with tests:
- **Deny ref from the caller:** `--deny-ref` was only checked against `--expect-ref`. A mistyped deny ref with URL and expect-ref both on production allowed an upload into an empty production bucket. Now the denied project is the backup's own `summary.json` `project_ref`, and the target must differ from it.
- **Key traversal:** `quote(key)` keeps `/`, so `../otherbucket/x` was normalised by `requests` into another bucket. Now `object_url()` refuses empty, `.`, `..`, control and backslash segments and encodes each segment with `safe=""`. Unsafe keys in a listing are counted as failed and never fetched.
- **Verify read only the manifest rows:** a `.partial` run or a manifest with a dropped row verified clean, and restore uploaded the subset. Now verify also requires a final name, `status: complete`, 0 failed, and listed = stored = rows with matching bytes.

**Prevention:** a safety check that compares two caller-supplied values protects against typos of one, not of both. Bind to identity recorded by the tool itself.

## A backup gate must check content, not labels (V9.5, #255)

The first gate (6ead15c) passed its own fixture, which was made of `PGDMP fake dump bytes`, an
empty Storage manifest and `tar bytes`. In other words it only checked JSON fields and checksums
the operator supplied. Codex found three gaps:
- **Fabricated content:** passed.
- **Wrong project:** a real dump of another project passed. The report's `source` was never compared with the deploy's ref.
- **Age window:** artifacts were dated against `created_utc - 24 h`, so they could be ~48 h old.

**Fix:**
- PGDMP magic, size and table count; dump `source` bound to `db.<ref>` or `postgres.<ref>`.
- Full `storage_backup.verify` and at least one object.
- gzip decompressed to the end, because `tarfile` alone accepted a truncated file whose sidecar matched. The tests caught this.
- Every artifact must be younger than 24 h from now.
- 27 tests.

**Prevention:** build the test fixture from realistic artifacts. A fixture of placeholders proves the gate accepts placeholders. Residual risk: an operator with root fabricating a consistent set needs signed provenance (owner decision).


## `pg_dump --schema=public` restores only into a database without `public` (V9.4 GATE-1 drill, 2026-12-03)

PG15+ `pg_dump -n public` emits `CREATE SCHEMA public`; every new database already has it, so a
plain `pg_restore` into a fresh database fails ("schema public already exists"). Thanks to
`--single-transaction --exit-on-error` the target stayed empty. `scripts/pg_restore_drill.py`
restores with `--use-list` minus the `SCHEMA - public` entry (and its COMMENT). Prevention: a
restore drill runs end to end on a real server before it is documented; take the dump's row counts
from the SAME snapshot (`pg_export_snapshot` + `pg_dump --snapshot`), or a live source makes the
comparison meaningless.
Codex #250 follow-up: a production URL's query string (e.g. `sslpassword=`, `options=`) passed the
production guard and reached `--dbname` in argv; host/db string equality missed `localhost` vs
`127.0.0.1`; a loopback tunnel to a hosted database passed the loopback check; a dump failing its
TOC check was still restored. Now: only `sslmode`/`connect_timeout`/`application_name` query keys;
loopback aliases compared as one host; target refused when its cluster has Supabase roles or the
same `pg_control_system()` identifier + database as the source; TOC failure skips the restore.
Execution-path tests drive `restore()`/`main()` with a fake connection and assert no write.

## Restore drill: loopback is not proof of a local target (V9.4, Codex #250 re-review 2)

A port forward to another (non-Supabase) cluster looks like 127.0.0.1, and a hand-kept list of
catalogs (class/proc/type/collation/...) missed schema-owned objects such as text-search
dictionaries and operator families. Now the operator names the disposable cluster by
`--target-cluster-id` (its `system_identifier`), and emptiness sweeps every pg_catalog table with
an oid `*namespace` column. Real evidence: v9.4/evidence/pg-drill/drill-run6 (wrong id, refused),
drill-run7 (only a ts dictionary in public, refused), drill-run8 (PASS). Prevention: identify a
write target by something the server proves about itself and the operator states up front, never
by the address used to reach it; derive object lists from the catalog, not from memory.

## A check on one connection does not protect a write on another (V9.5, 2026-12-05)

`pg_restore_drill.py` verified the target (cluster id, name, emptiness) on a psycopg connection,
closed it, and let `pg_restore --dbname` open a new one; a port forward or listener swapped in
between would have received the restore. Root cause: identity was checked by address, and the
address is not the server. Fix: render the dump to SQL offline and apply it with ONE `psql
--single-transaction -v ON_ERROR_STOP=1` session whose first statement re-checks every target
property server-side (`binding_guard_sql`). Same review: dump/report names gained a random suffix
with `O_EXCL` reservation, and a run that raised renames its dump to `.dump.incomplete` with a
`.FAILED.json`. Regression: `test_restore_is_one_transaction...`, `test_binding_guard_...`,
`test_same_second_runs_never_share_artifacts`, `test_failed_run_marks_its_dump_incomplete`, plus
the live probes in V9.5 `evidence/pg-drill-session-bound.txt`. Prevention: whenever a guard and a
write are separate processes, move the guard into the writer's session or transaction.

## A dump rendered offline does not know the server it will run on (V9.5, #250)

**Symptom:** the first live CI run of the session-bound restore failed on PostgreSQL 16:
`psql ... restore.sql:13: ERROR: unrecognized configuration parameter "transaction_timeout"`.

**Root cause:** #250 moved the restore from `pg_restore --dbname` to `pg_restore --file` + one
`psql` session (so the guard and the write share a connection). Connected, pg_restore 17 emits
`SET transaction_timeout` only to servers that have it; rendering to a file it cannot know, so
it always emits it. The client tools (17) were newer than the target server (16). Unit tests
stubbed `_run`, so only the live test could see it.

**Fix:** `version_portable()` replaces exactly that line with a plain-SQL `DO` block that runs
the SET only when the writing session's own `server_version_num` is >= 170000. No pre-check, so
no new check/use gap. A first attempt used psql `\if`; pg_restore 17.6+ opens the script with
`\restrict`, which forbids meta-commands (CI f746c12), so the fix must stay plain SQL.

**Prevention / regression:** `test_transaction_timeout_runs_only_on_servers_that_know_it`
(unit) and `test_pg_restore_drill_live.py` on the CI PG16 service. Any further move from a
connected tool to rendered SQL must be run live against an older server, not only stubbed.

## Firefox makes scroll containers Tab stops (V9.4, A11Y-3)

A page-level `overflow-y: auto` wrapper became the first Tab stop on Firefox only; Chromium skips a
scroller that has focusable children, WebKit skips it entirely. Keyboard-order tests must run on
Firefox to see it. When a known-failure allowlist entry is fixed, remove the entry and make the
verdict tests derive their example from the list instead of naming one bug.

## A destructive restore validates everything before its first destructive step (V9.4, 2026-12-03)

`restore.sh` stopped services and moved the data dir aside, then let `tar -x` be the first check of
the archive; a bad archive meant downtime plus a half-written data dir. Order for any restore:
verify (checksum, listing, paths, required files), stage the full extraction next to the target,
check the staged content (SQLite `integrity_check`), and only then stop, swap with `mv`, start.
Never `tar` a live SQLite file (WAL rows may sit in `-wal`); use the online backup API. Test the
refusal paths by asserting the stack was never called and the data dir is byte-identical.

## Never trust a timestamp to make a name unique; never `mv` a directory onto a name (V9.5, 2026-12-05)

Two runs in one second share a `%Y%m%d-%H%M%S` name, and `mv` silently replaces a file or nests a
directory inside an existing one. Reserve names with exclusive creation (`mktemp`, `O_EXCL`,
`open(..., "x")`), publish the checksum before the artifact it vouches for, refuse an existing
destination before any destructive step, and use `mv -T` for directories. Test with a frozen clock.

## Two tools that share a file format need one test that uses both (V9.5, #255 round 2)

The gate parsed the drill report's `source` as a URL with a user name. The drill actually writes
`sanitize(url)`, which is `host:port/db` with no scheme and no user. So the gate would refuse
every genuine production backup: fail-closed, but a deploy outage (Codex round 2 P1).

The gate's tests passed because their fixture was hand-written in the format the gate expected.
On a pooler URL the sanitized `source` cannot name the project anyway: every project in a region
shares the pooler host.

**Fix:**
- The drill writes `source_ref`, from host `db.<ref>` or pooler user `postgres.<ref>` on
  `*.pooler.supabase.com`. It never includes a secret.
- The gate compares `source_ref` with the deploy's ref.
- The gate tests build the report with the drill's own `sanitize()` and `source_ref()`.

**Prevention:** when one tool reads what another writes, the reader's test fixture comes from the
writer's code, never from a copy of the format typed by hand.

## A restore target needs identity from outside the request (V9.5, #254 round 2)

Binding `--deny-ref` to the backup's own `summary.json` closed one mislabel: production restored
onto itself. It left another open. Take a backup of test project A, set `--deny-ref A`, and
point the target at production B: every label check passed (Codex round 2 P1). Every value
checked came from the caller or from a file the caller controls.

**Fix:** `APPROVED_TEST_REFS` in `storage_backup.py`, changed only through a reviewed PR and
empty as shipped. Every restore is refused until the owner adds a free test project. Tests set
it with monkeypatch, and one test asserts the shipped set is empty.

**Prevention:** a destructive tool's target check must compare against something the caller
cannot supply on the same command line.

## A cancelled smoke job is not a hang until its progress says so (V9.6)

Firefox and WebKit fixture smoke run 347 tests on one worker. On 2026-12-06 several runs were
cancelled at the 30-minute limit after 300-342 tests, with no stuck test. `CI / required` turns a
cancelled job into a failure, so the PRs looked red. Read the last `✓`/`✘` count in the job log
before calling it a hang. The budget was raised to 45 minutes; no test, retry or allowance
changed.
