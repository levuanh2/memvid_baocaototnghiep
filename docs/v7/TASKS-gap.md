# V7 — giao việc làm nốt phần còn thiếu so với bản mẫu

Ngày 2026-12-08. Chủ dự án quyết định làm cả 8 phần còn thiếu ngay trong PR #270.
Đọc trước: `docs/v7/SPEC.md` (mục "Đặc tả từng màn hình" và "Phần còn thiếu").
Ảnh bản mẫu cho từng màn hình: `E:\memvid_NCKH\studymap-qa-execution\v7-redesign\ref\<màn hình>-full.png`
(và `.html` cùng tên để đọc chữ, `.json` để lấy token màu).

## Luật chung (bắt buộc cho mọi agent)

1. Đọc `.playbook/known-issues.md`, `.playbook/lessons-learned.md` và mọi file trong hai thư mục
   `.d/` trước khi sửa code. Ghi chú mới chỉ thêm thành file mới trong `.d/`.
2. Chỉ làm trong worktree của mình (bảng dưới). Không sửa file của agent khác.
   Không đụng checkout chính `E:\memvid_NCKH\MemVid_BaoCaoTotNghiep`.
3. **Không commit, không push, không stash, không gọi `gh`.** Để thay đổi ở trạng thái chưa commit;
   Claude đọc diff, chạy test, rồi commit và gộp vào `feat/v7-redesign`.
4. Không dữ liệu giả: mọi số liệu lấy từ API thật; chưa có dữ liệu thì hiện trạng thái rỗng kèm việc
   nên làm; API lỗi thì nói rõ phần nào lỗi và có nút Thử lại.
5. Chữ tiếng Việt, câu ngắn, viết hoa đầu câu. Giữ token màu và khung AppFrame hiện có;
   không thêm thư viện mới.
6. Giữ nguyên test id và accessible name mà test đang dùng (grep `FE/e2e`, `FE/e2e-fixture`,
   `FE/src/**/*.test.jsx` trước khi đổi tên).
7. Xong thì chạy phần kiểm tra ghi ở mỗi việc, chạy `git diff --check`, rồi trả lời trong pane
   Herdr của mình: danh sách file đã sửa, lệnh đã chạy, kết quả (số test đạt/lỗi). Không tự báo
   "xong" khi test chưa chạy.

| Agent | Worktree | Nhánh | Việc |
| --- | --- | --- | --- |
| Codex | `.worktrees/v7-gap-be` | `feat/v7-gap-be` | B1, B2 (backend) |
| agy | `.worktrees/v7-gap-fe` | `feat/v7-gap-fe` | F1–F5 (giao diện) |
| Claude | `.worktrees/v7-redesign` | `feat/v7-redesign` | C1, C2 (giao diện) + review, commit, gộp |

FE trong worktree mới chưa có `node_modules`: chạy `npm ci` trong `FE/` trước.

## Hợp đồng API mới (Codex làm, agy và Claude dùng)

agy và Claude viết giao diện theo đúng hợp đồng này, không chờ backend xong.

### `GET /api/me/preferences`

Trả về (mặc định khi người dùng chưa lưu gì):

```json
{"major": null, "goal": null,
 "notify": {"review_due": true, "ingest": true, "jobs": true}}
```

### `PUT /api/me/preferences`

- Thân là một phần của cấu trúc trên, ví dụ `{"goal": "Qua môn Hệ điều hành"}` hoặc
  `{"notify": {"ingest": false}}`. Trả về toàn bộ cấu trúc sau khi lưu.
- `major`, `goal`: chuỗi, cắt khoảng trắng hai đầu, tối đa 120 ký tự; chuỗi rỗng lưu thành `null`.
- `notify.*`: chỉ nhận `true`/`false`.
- Khóa lạ, sai kiểu, quá dài: 400 `{"error": "<lý do tiếng Việt>"}`. Chưa đăng nhập: 401.

### Thông báo có thêm `category`

Mỗi mục trong `GET /api/notifications` có thêm `"category"`:
`"study"` cho `review_due`, `mindmap_*`, `summary_*`; `"system"` cho `ingest_*`.

### `GET /api/review/queue` thêm 2 trường (bổ sung 2026-12-08)

Mỗi item thêm `"reason"` (chuỗi, từ `item.reason`) và `"review_tasks"` (danh sách chuỗi, tối đa 5,
từ `review_tasks_json`). Các trường cũ giữ nguyên. Đây là mặt sau của thẻ lật ở trang Ôn tập.

### `POST /api/review/items/<item_id>/reschedule`

- Thân: `{"due_date": "YYYY-MM-DD"}`. Múi giờ lấy từ query `?tz=` qua `_v7_tz()` trong `BE/app/main.py`,
  giống `/api/review/queue`; FE truyền `tz` y như `v7Api.js` đang làm.
- Đặt `due_at` = 00:00 ngày đó theo giờ địa phương của người dùng. Ngày phải từ hôm nay đến
  hôm nay + 365 ngày; ngoài khoảng: 400.
- Trả về mục đã đổi (cùng dạng với `/reviewed`). Không phải mục của người dùng, mục đã lưu trữ,
  hoặc tài liệu đã xóa: 404.

## Codex — backend (`.worktrees/v7-gap-be`)

### B1. Tùy chọn người dùng

- Bảng mới `user_preferences`: `user_id` (khóa chính, khóa ngoại `users.id`, xóa theo user),
  `major` varchar(120) null, `goal` varchar(120) null, `notify_review_due`, `notify_ingest`,
  `notify_jobs` (boolean, not null, mặc định true), `updated_at`.
- Migration mới nối sau `20261207_v7_notify`, viết theo kiểu chạy lại được như migration V7
  (`IF NOT EXISTS`); downgrade xóa bảng.
- Hai route ở hợp đồng trên. Dùng `_require_usage_user()` như các route V7.
- `notifications.materialize()`: không tạo thông báo mới cho loại người dùng đã tắt
  (`review_due` theo `notify_review_due`; `ingest_*` theo `notify_ingest`; `mindmap_*`,
  `summary_*` theo `notify_jobs`). Thông báo đã có giữ nguyên. Thêm `category` vào `as_dict`.
- Cập nhật cùng lúc: hằng `HEAD` trong các test migration, `BE/tests/snapshots/url_map.json`
  (+2 route), `BE/shared/db_roles.py` (quyền cho bảng mới, theo mẫu bảng `notifications`).

### B2. Đổi lịch ôn

- Route ở hợp đồng trên, đặt trong `app/domains/review/schedule.py` cạnh `reviewed()`.
- Cập nhật url_map snapshot (+1 route).

### Kiểm tra cho Codex

- Test mới trong `BE/tests/test_v7_api.py` hoặc file mới `BE/tests/test_v7_preferences.py`:
  401 khi chưa đăng nhập; mặc định; lưu một phần; 400 cho khóa lạ, sai kiểu, quá 120 ký tự;
  thông báo bị tắt thì không sinh; `category` đúng; reschedule 400 ngoài khoảng, 404 mục người khác.
- Test migration lên/xuống trên Postgres (theo mẫu `test_v7_downgrade_and_upgrade_preserve_the_guard`).
  Máy này không có Postgres: ghi rõ test nào bị bỏ qua, CI sẽ chạy.
- Chạy: `cd BE && python -m pytest tests/test_v7_api.py tests/test_url_map_snapshot.py <file mới> -q`.

## agy — giao diện (`.worktrees/v7-gap-fe`)

### F1. Cài đặt có 5 tab

- Trang `/app/profile` (`FE/src/pages/ProfilePage.jsx`, `FE/src/components/Layout/ProfileView.jsx`,
  `ProfileSections.jsx`). Các khối Mức dùng AI, Bảo mật, Giao diện **đã có**: xếp lại thành 5 tab theo
  bản mẫu `settings-full.png`: Hồ sơ cá nhân, Giao diện, Thông báo, Mức dùng AI, Dữ liệu và bảo mật.
- Tab đang mở ghi trên URL (`?tab=thong-bao`) để link từ trang Thông báo mở thẳng đúng tab.
- Tab Hồ sơ: giữ tên hiển thị và nút "Chỉnh sửa" sang NKS như hiện tại; thêm 2 ô "Ngành / lĩnh vực học"
  và "Mục tiêu hiện tại" (tối đa 120 ký tự) và nút "Lưu thay đổi", gọi `PUT /api/me/preferences`.
  Báo "Đã lưu" khi thành công; lỗi 400 thì hiện lý do server trả về.
- Tab Thông báo: 3 công tắc "Nhắc lịch ôn", "Tài liệu xử lý xong hoặc lỗi",
  "Sơ đồ và tóm tắt xong hoặc lỗi", lưu ngay khi bấm (`PUT` với `notify`).
- Tab Dữ liệu và bảo mật: chuyển khối Bảo mật hiện có vào đây.
- Client API đặt trong file mới `FE/src/utils/preferencesApi.js` (không sửa `v7Api.js`).
- Dưới 768px: tab thành hàng cuộn ngang hoặc ô chọn; vùng bấm ≥ 44px.

### F2. Lọc thông báo

- `FE/src/pages/study/Notifications.jsx`: thêm lọc "Học tập" và "Hệ thống" (lọc theo `category`
  ở phía giao diện; giữ lọc "Tất cả" và "Chưa đọc" hiện có).
- Thêm nút "Tùy chọn thông báo" dẫn tới `/app/profile?tab=thong-bao`.

### F3. Quên mật khẩu

- Thêm liên kết "Quên mật khẩu?" dưới ô mật khẩu ở trang đăng nhập, dẫn tới trang mới `/forgot-password`.
- StudyMap **không gửi email**: link đặt lại mật khẩu do quản trị viên tạo một lần
  (xem `.playbook/known-issues.d/one-time-password-reset.md`). Trang mới dùng bố cục hai cột như
  `forgot-full.png`, nói rõ: liên hệ quản trị viên để nhận link đặt lại mật khẩu dùng một lần,
  link mở trang `/reset-password`. Không có ô nhập email, không gọi API.
- Nút "Quay lại đăng nhập".

### F4. Thẻ "Làm quen với StudyMap" và trang hướng dẫn

- Thanh bên (`FE/src/components/study/AppFrame.jsx`): thẻ "Làm quen với StudyMap" có nút
  "Xem hướng dẫn", đặt trên thẻ tài khoản như bản mẫu `dashboard-full.png`.
- Trang mới `/app/guide` trong AppFrame: các bước của một phiên học (tải tài liệu, hỏi có dẫn chứng,
  sơ đồ, luyện tập, ôn tập), mỗi bước một liên kết tới màn hình thật. Nội dung tĩnh, không gọi API.

### F5. Nhãn sắp xếp ở Thư viện

- `FE/src/pages/study/DocumentList.jsx` `CHE_DO_SAP`: đổi nhãn "A-Z" thành "Tên A–Z",
  "Z-A" thành "Tên Z–A", "Mở gần đây" thành "Gần đây nhất". Giữ nguyên giá trị (`az`, `za`, ...).
- Chỉ thêm "Tiến độ cao nhất" nếu tài liệu trong `/api/library` đã có trường tiến độ; nếu chưa có,
  ghi lại trong báo cáo, không tự thêm backend.

### Kiểm tra cho agy

- Vitest cho file đã sửa: `cd FE && npx vitest run <file test liên quan>`.
- `npm run lint`: số cảnh báo không tăng so với trước khi sửa (chạy một lần trước để lấy mốc).
  `npm run build` đạt.
- e2e-fixture cho phần bị ảnh hưởng: `E2E_FIXTURE_PORT=5202 npx playwright test -c playwright.fixture.config.js
  <spec>`. Thêm spec mới `e2e-fixture/v7-gap-settings.spec.js` kiểm 5 tab, URL `?tab=`, lọc
  thông báo, trang `/forgot-password`, trang `/app/guide`, ở 390px và 1440px, không tràn ngang.

## Claude — giao diện (`.worktrees/v7-redesign`)

- **C1. Hàng 4 số liệu ở Tổng quan và Tiến độ:** tài liệu trong thư viện, thời gian học tuần này,
  mục cần ôn hôm nay, độ vững (điểm trung bình các bài đã chấm). Biểu đồ "Độ vững qua các phiên"
  ở Tiến độ, từ điểm các bài đã chấm theo thời gian (`/api/progress/attempts`).
- **C2. Ôn tập:** phiên ôn kiểu lật thẻ (tự trả lời, lật xem gợi ý, bấm "Đã ôn") và nút
  "Điều chỉnh lịch" cho từng mục (gọi `reschedule`).

## Thứ tự gộp

1. Codex xong B1, B2; Claude review, commit vào `feat/v7-gap-be`, gộp vào `feat/v7-redesign`.
2. agy xong F1–F5; Claude review, commit vào `feat/v7-gap-fe`, gộp.
3. Claude làm C1, C2 trên `feat/v7-redesign`; chạy toàn bộ vitest, lint, build, e2e-fixture; đẩy CI.
4. Codex review phần giao diện, agy review phần backend (chéo nhau), rồi Claude sửa theo review.
