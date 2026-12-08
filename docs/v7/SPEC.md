# StudyMap V7 — SPEC giao diện theo bản mẫu

Cập nhật 2026-12-08. Bản gốc để góp ý: https://claude.ai/artifact/2ArgHwR6ano1WwUKyWjdWD (Claude Docs).
File này là bản sao trong repo cho Codex, agy và các phiên sau. Khi hai bản khác nhau, bản mới hơn thắng.

## Mục đích và phạm vi

Tài liệu này mô tả giao diện StudyMap V7 theo bản mẫu [studymap-v7-deep-flows](https://studymap-v7-deep-flows.tidyporpoise2.chatgpt.site/). Bản mẫu là chuẩn cho bố cục, màu, chữ và luồng; StudyMap giữ dữ liệu thật và các quy tắc đã chốt trước đó.

- **Phạm vi:** 13 màn hình của bản mẫu, cả bản sáng và tối, từ 320px đến 1920px.
- **Ngoài phạm vi:** nội dung minh họa của bản mẫu (tài khoản "Minh Anh", tài liệu "Giáo trình Hệ điều hành"). StudyMap hiển thị dữ liệu thật của người dùng.
- **Code:** PR nháp #270, nhánh `feat/v7-redesign`.
- **Bằng chứng đối chiếu:** ảnh chụp bản mẫu ở `studymap-qa-execution/v7-redesign/ref/` (13 màn hình: html, json token, ảnh fold/full ở 1440px) và ảnh chụp StudyMap ở `v7-redesign/agy/`, `v7-redesign/claude/`.

Cách đọc: mục "Bản đồ màn hình" cho biết mỗi màn hình bản mẫu ứng với route nào; mục "Đặc tả từng màn hình" mô tả từng màn hình; mục cuối liệt kê phần còn thiếu và chỗ StudyMap cố ý khác bản mẫu.

## Ngôn ngữ thiết kế chung

Mọi trang đã đăng nhập dùng chung một khung: thanh bên trái 234px, thanh trên có đường dẫn và ô tìm kiếm, rồi phần đầu trang có nhãn nhỏ, tiêu đề và một nút chính.

| Token | Bản mẫu | Dùng cho |
| --- | --- | --- |
| Mực | `#20211d` | chữ chính, tiêu đề |
| Chữ phụ | `#74766c` | mô tả, nhãn, nút phụ |
| Nền trang | `#f7f7f2` | nền ngoài các thẻ |
| Bề mặt | `#ffffff` | thẻ, thanh bên, thanh trên |
| Đường kẻ | `#f0f0ea` | viền thẻ, vạch chia |
| Bo góc | 16px | thẻ lớn; nút và ô nhập nhỏ hơn |
| Bóng | `0 18px 65px rgba(25,25,23,.07)` | thẻ nổi |
| Phông | Be Vietnam Pro | toàn bộ giao diện; StudyMap thêm IBM Plex Mono cho số liệu kỹ thuật |

**Thanh bên** (từ trên xuống):

1. Logo StudyMap.
2. Thẻ không gian: "Góc học của bạn · Không gian cá nhân".
3. Nhóm HỌC TẬP: Tổng quan, Thư viện, Không gian học, Luyện tập, Ôn tập (kèm số thẻ đến hạn), Tiến độ.
4. Nhóm CÁ NHÂN: Thông báo, Cài đặt.
5. Thẻ "Làm quen với StudyMap" có nút Xem hướng dẫn.
6. Thẻ tài khoản: chữ viết tắt, tên, mô tả.

Mục đang mở có nền nhạt và vạch 3px bên trái.

**Thanh trên:** đường dẫn "Không gian cá nhân / <trang>", ô "Tìm trong không gian học..." có phím tắt ⌘K / Ctrl K, nút thông báo, nút đổi sáng/tối, nút tài khoản.

**Đầu trang:** nhãn nhỏ viết hoa (ví dụ "MỌI NGUỒN HỌC, MỘT NƠI"), tiêu đề H1, một câu mô tả, nút chính ở bên phải (ví dụ "Thêm tài liệu").

**Chế độ tối:** StudyMap có bản tối cho mọi màn hình, cùng bố cục, đổi sang bảng màu tối của dự án.

## Bản đồ màn hình

Cả 13 màn hình của bản mẫu đều có route tương ứng trong StudyMap. Bản mẫu dùng route dạng `#/...`; StudyMap dùng route thật.

| Màn hình | Route bản mẫu | Route StudyMap | Khung |
| --- | --- | --- | --- |
| Giới thiệu | `#/home` | `/` | công khai |
| Đăng nhập | `#/login` | `/login` | công khai |
| Đăng ký | `#/register` | `/register` | công khai |
| Quên mật khẩu | `#/forgot` | `/reset-password` | công khai |
| Tổng quan | `#/dashboard` | `/app/study/dashboard` | AppFrame |
| Thư viện | `#/library` | `/app/study` | AppFrame |
| Không gian học — hỏi tài liệu | `#/workspace/<tài liệu>/chat` | `/app/study/map/:documentId` | AppFrame, cố định chiều cao |
| Không gian học — sơ đồ | `#/workspace/<tài liệu>/map` | cùng route, chế độ Sơ đồ | AppFrame, cố định chiều cao |
| Luyện tập | `#/quiz` | `/app/study/quiz/new`, `/app/study/quiz/:id`, `/app/study/result/:attemptId` | AppFrame |
| Ôn tập | `#/review` | `/app/study/review` | AppFrame |
| Tiến độ | `#/progress` | `/app/study/progress` | AppFrame |
| Thông báo | `#/notifications` | `/app/notifications` | AppFrame |
| Cài đặt | `#/settings` | `/app/profile` | AppFrame |

Không gian học có 5 chế độ: Hỏi tài liệu, Đọc nguồn, Tóm tắt, Sơ đồ, Ghi chú. Route `#/workspace/.../chat` và `.../map` của bản mẫu là hai trong 5 chế độ đó.

## Đặc tả từng màn hình

Mỗi màn hình: bản mẫu có gì, rồi StudyMap đang ở đâu. Chữ minh họa của bản mẫu ("Minh Anh", "Bản trải nghiệm tương tác", "Dùng tài khoản mẫu") không đưa vào StudyMap.

### Giới thiệu `/`

- **Bản mẫu:** thanh trên có logo, Cách học mới, Khám phá sản phẩm, Giải đáp, Đăng nhập, nút "Trải nghiệm StudyMap". Hero "Không gian học từ chính tài liệu của bạn" kèm khung minh họa không gian học có sơ đồ "Quản lý tiến trình". Sau đó là 4 thẻ tính năng (sơ đồ, hỏi có dẫn chứng, luyện tập, ôn tập) và mạch "Từ đã đọc đến thật sự hiểu".
- **StudyMap:** có, theo bố cục bản mẫu.

### Đăng nhập, Đăng ký, Quên mật khẩu

- **Bản mẫu:** hai cột. Cột trái là khẩu hiệu "Kiến thức không còn là những trang rời rạc" kèm sơ đồ minh họa; cột phải là biểu mẫu. Đăng nhập có email, mật khẩu, "Quên mật khẩu?", "Tạo không gian học". Đăng ký có tên hiển thị, email, mật khẩu, nhập lại mật khẩu. Quên mật khẩu có ô email.
- **StudyMap:** đăng nhập và đăng ký thật. Trang đăng nhập chưa có liên kết "Quên mật khẩu?"; `/reset-password` chỉ mở từ link trong email.

### Tổng quan

- **Bản mẫu:** ngày hôm nay, lời chào "Chào <tên>, hôm nay học gì?", nút "Thêm tài liệu". Thẻ lớn "Tiếp tục hành trình của bạn" kèm nút "Tiếp tục phiên học"; thẻ "Nhịp học hôm nay" gợi ý 3 việc (ôn thẻ, đọc tiếp, tự kiểm tra).
- **Bản mẫu (tiếp):** hàng 4 số liệu (tài liệu, thời gian học, thẻ cần ôn, độ vững); "Tiếp tục từ nơi bạn dừng lại" (mỗi tài liệu một lần, có % đã học); "Hoạt động gần đây"; biểu đồ "Thời gian học trong tuần".
- **StudyMap:** có các khối tiếp tục học, nhịp học hôm nay, hoạt động gần đây, thời gian học trong tuần, kết quả luyện tập và khái niệm cần củng cố. Chưa có hàng 4 số liệu như bản mẫu.

### Thư viện

- **Bản mẫu:** cột trái "Bộ sưu tập" (Tất cả, từng bộ, Đã lưu trữ, kèm số đếm) và "Tạo bộ sưu tập". Thanh lọc gồm sắp xếp (Gần đây nhất, Tên A–Z, Tiến độ cao nhất) và trạng thái (Tất cả, Đang học, Chưa bắt đầu). Lưới thẻ: loại file, mã môn, trạng thái, tên, số trang, % tiến độ, lần mở cuối, nút "Tiếp tục học" hoặc "Mở tài liệu".
- **StudyMap:** có bộ sưu tập, đã lưu trữ, sắp xếp, lọc và lưới thẻ với dữ liệu thật. Tên các lựa chọn sắp xếp chưa khớp đúng chữ bản mẫu.

### Không gian học

- **Bản mẫu:** đầu trang có tên tài liệu, chương, số trang, nút Tùy chọn và Luyện tập. Có 5 tab chế độ (Hỏi tài liệu, Đọc nguồn, Tóm tắt, Sơ đồ, Ghi chú) và 3 nút Nguồn, Dẫn chứng, Tập trung (Esc để thoát).
- **Bản mẫu (tiếp):** cột trái "Nguồn tài liệu" để chọn nhiều nguồn; giữa là hội thoại có ký hiệu [1], [2]; cột phải "Dẫn chứng từ tài liệu" với số trang và nút "Mở đoạn nguồn".
- **StudyMap:** có đủ 5 chế độ, 3 cột, chọn nguồn, dẫn chứng và chế độ tập trung, chạy với AI thật. Tab hiện từ 1366px; dưới mốc đó là ô chọn "Chế độ học" (mục Responsive).

### Luyện tập

- **Bản mẫu:** giới thiệu phiên luyện, thẻ "Nguồn học", khung "Thiết lập phiên luyện" (tài liệu, số câu, cách xem giải thích), nút "Bắt đầu luyện tập".
- **StudyMap:** có thiết lập phiên luyện, làm bài, chấm điểm, kết quả và giải thích. Câu hỏi do AI sinh từ tài liệu thật.

### Ôn tập

- **Bản mẫu:** thẻ "Phiên ôn" (số phút, số khái niệm, "Bắt đầu phiên ôn" theo kiểu lật thẻ), "Hàng đợi ôn tập" (tên, lý do, thời lượng, nhãn Ưu tiên/Đến hạn), "Lịch ôn tháng này", nút "Điều chỉnh lịch".
- **StudyMap:** có phiên ôn hôm nay, hàng đợi, lịch tháng và "Đã ôn" (dời lịch theo khoảng 1, 3, 7, 14, 30 ngày). Chưa có kiểu lật thẻ và "Điều chỉnh lịch".

### Tiến độ

- **Bản mẫu:** hàng 4 số liệu; biểu đồ "Độ vững qua các phiên học"; "Các chủ đề đang học" (thanh % từng chủ đề, nút "Ôn các khái niệm"); bảng "Lịch sử luyện tập" (thời điểm, nội dung, kết quả).
- **StudyMap:** có mức nắm từng khái niệm (lọc Cần ôn, Đã nắm tốt) và danh sách bài đã làm. Chưa có biểu đồ độ vững theo thời gian và hàng 4 số liệu.

### Thông báo

- **Bản mẫu:** đếm số chưa đọc, nút "Tùy chọn thông báo", lọc Tất cả, Học tập, Hệ thống, nút "Đánh dấu tất cả đã đọc". Mỗi mục có thời điểm, tiêu đề, mô tả, nút hành động ("Mở lịch ôn", "Xem tóm tắt") và "Đã đọc".
- **StudyMap:** có danh sách thật, lọc Tất cả và Chưa đọc, đánh dấu từng mục và tất cả đã đọc, mỗi mục có liên kết. Chưa có lọc Học tập/Hệ thống và tùy chọn nhận thông báo.

### Cài đặt

- **Bản mẫu:** 5 tab: Hồ sơ cá nhân, Giao diện, Thông báo, Mức dùng AI, Dữ liệu và bảo mật. Tab Hồ sơ có ảnh chữ tắt, tên hiển thị, ngành học, mục tiêu hiện tại, nút "Lưu thay đổi".
- **StudyMap:** chỉ có trang hồ sơ tài khoản: tên hiển thị và nút "Chỉnh sửa" chuyển sang trang tài khoản NKS. Mức dùng AI nằm ở nút đo mức dùng trên thanh đầu. Chưa có 5 tab như bản mẫu.

## Responsive

Mốc chính là 1024px: từ đó trở lên có thanh bên cố định, dưới đó thanh bên thành ngăn kéo mở bằng nút menu.

| Bề rộng | Khung chung | Không gian học |
| --- | --- | --- |
| 320–767px | thanh bên là ngăn kéo; thẻ xếp 1 cột | thanh đầu cũ; ô chọn chế độ; nguồn và dẫn chứng mở dạng ngăn kéo |
| 768–1023px | như trên; lưới 2 cột khi đủ chỗ | thanh đầu cũ; ô chọn chế độ |
| 1024–1365px | thanh bên 234px cố định; thanh trên đầy đủ | đầu trang V7; ô chọn chế độ; 1024–1279px nguồn là cột hẹp mở rộng được |
| 1366–1599px | như trên | 5 tab chế độ; nút Nguồn / Dẫn chứng / Tập trung chỉ có biểu tượng |
| từ 1600px | như trên | 5 tab và 3 nút có chữ |

Quy tắc chung cho mọi mốc:

- Không tràn ngang từ 320px trở lên.
- Vùng bấm tối thiểu 44px trên điện thoại.
- Nút đổi sáng/tối: từ 1024px nằm trên thanh trên; dưới 1024px nằm trong menu "Công cụ học". Luôn chỉ có một nút.
- Bàn phím ảo trên điện thoại không được che ô nhập câu hỏi.
- Ngăn kéo và lớp phủ cố định bắt đầu dưới thanh đầu của không gian học và bên phải thanh bên, không đè lên chúng.

## Dữ liệu và API

Mọi số liệu trên giao diện lấy từ API thật của người dùng đang đăng nhập; không có dữ liệu giả. Khi chưa có dữ liệu, trang hiện trạng thái rỗng kèm việc nên làm tiếp; khi API lỗi, trang nói rõ phần nào không tải được và có nút Thử lại.

| Màn hình | API |
| --- | --- |
| Tổng quan | `/api/library`, `/api/activity/recent`, `/api/progress/weekly`, `/api/progress/overview`, `/api/review/queue` |
| Thư viện | `/api/library`, `/api/documents/*`, `/api/collections/*` |
| Không gian học | `/api/documents/*`, `/api/study-maps/*`, `/api/jobs/*` |
| Luyện tập | `/api/quizzes/*`, `/api/attempts/*`, `/api/practice/*` |
| Ôn tập | `/api/review/queue`, `/api/review/calendar`, `POST /api/review/items/<id>/reviewed`, `/api/review-plans/*` |
| Tiến độ | `/api/progress/overview`, `/api/progress/concepts`, `/api/progress/attempts` |
| Thông báo | `/api/notifications`, `/api/notifications/unread-count`, `POST /api/notifications/<id>/read`, `POST /api/notifications/read-all` |

9 API mới của V7 (hàng đợi và lịch ôn, đánh dấu đã ôn, thời gian học tuần, hoạt động gần đây, 4 API thông báo) được mô tả trong `studymap-qa-execution/v7-redesign/api-contract.md`. Quy tắc dữ liệu chính:

- **Lịch ôn:** mục có lỗ hổng lớn (`critical_gap`) đến hạn ngay, mục cần ôn (`review_needed`) sau 1 ngày, mục ôn nhẹ (`light_review`) sau 3 ngày. Mỗi lần "Đã ôn" dời hạn theo thứ tự 1, 3, 7, 14, 30 ngày.
- **Chống trùng:** "Đã ôn" gửi kèm header `Idempotency-Key` (16–128 ký tự). Gửi lại cùng khóa chỉ dời lịch một lần.
- **Thông báo:** sinh từ sự kiện thật (mục ôn đến hạn; tài liệu xử lý xong hoặc lỗi; sơ đồ, tóm tắt xong hoặc lỗi). Chỉ tính sự kiện trong 7 ngày gần nhất; thời điểm hiển thị là lúc sự kiện xảy ra.
- **Thời gian học tuần:** tính từ thời lượng các bài luyện đã nộp, theo múi giờ của trình duyệt.
- **Riêng tư:** mọi API chỉ trả dữ liệu của chính người dùng; chưa đăng nhập thì trả 401.

Các quy tắc trên đã chạy thử trên bản sao cơ sở dữ liệu production ngày 07/12/2026 (159 người dùng, 156 tài liệu): migration, hạ cấp rồi nâng cấp lại, và cả 9 API đều đạt.

Chạy lại ngày 08/12/2026 trên cùng bản sao, đến migration `20261208_v7_preferences`: nâng từ
`20261001_job_usage_ctx` lên mới nhất, hạ một bước rồi nâng lại, `verify_db_schema` đạt, dữ liệu
còn nguyên (159 người dùng, 156 tài liệu). API đạt cả 9 API cũ lẫn phần mới: hàng đợi có
`reason`/`review_tasks`; dời lịch (200 trong khoảng, 400 ngoài khoảng, 404 mục lạ, đúng nửa đêm
giờ địa phương); tùy chọn lưu và đọc lại, 400 khi quá 120 ký tự hoặc có NUL; thông báo có
`category`; người dùng khác không thấy dữ liệu; tài khoản không còn trong `users` ghi tùy chọn
thì nhận 401 (khóa ngoại Postgres thật).

## Trạng thái và chỗ lệch bản mẫu

Khung, thanh bên, thanh trên và cả 13 route đã theo bản mẫu trong PR nháp #270 (CI xanh, chưa merge, chưa deploy). Còn 8 phần nội dung của bản mẫu chưa có trong StudyMap.

### Phần còn thiếu

| Màn hình | Bản mẫu có, StudyMap chưa có | Cần backend mới |
| --- | --- | --- |
| Cài đặt | 5 tab: Hồ sơ (ngành học, mục tiêu), Giao diện, Thông báo, Mức dùng AI, Dữ liệu và bảo mật | có: lưu hồ sơ và tùy chọn |
| Thông báo | lọc Học tập / Hệ thống; tùy chọn nhận thông báo | có: lưu tùy chọn |
| Tiến độ | biểu đồ độ vững qua các phiên; hàng 4 số liệu | có thể cần: độ vững theo ngày |
| Tổng quan | hàng 4 số liệu (tài liệu, thời gian học, thẻ cần ôn, độ vững) | không: đã có API |
| Ôn tập | phiên ôn kiểu lật thẻ; nút "Điều chỉnh lịch" | có thể cần: đổi lịch |
| Đăng nhập | liên kết "Quên mật khẩu?" và trang nhập email | cần kiểm luồng NKS |
| Thanh bên | thẻ "Làm quen với StudyMap" và trang hướng dẫn | không |
| Thư viện | tên lựa chọn sắp xếp (Gần đây nhất, Tên A–Z, Tiến độ cao nhất) | không |

### Chỗ cố ý khác bản mẫu

| Chỗ khác | Lý do | Trạng thái |
| --- | --- | --- |
| Tab chế độ hiện từ 1366px, bản mẫu từ 1280px | ở 1280px thanh đầu quá chật, 1440px tràn với phông dự phòng | đã chốt 08/12 |
| 1366–1599px: nút Nguồn / Dẫn chứng / Tập trung chỉ có biểu tượng | cùng lý do | đã chốt 08/12 |
| Nút ghi "Tải tài liệu lên", "Sơ đồ tư duy" thay vì "Thêm tài liệu", "Sơ đồ" | quy tắc chữ V4.1 | chờ chủ dự án |
| Không gian học dưới 1024px dùng thanh đầu cũ | giữ các test điện thoại đã đạt | chờ chủ dự án |
| Ô "độ vững" và biểu đồ "Độ vững qua các phiên học" đổi thành "Điểm trung bình bài đã chấm" và "Điểm qua các bài đã chấm" | số liệu là điểm bài kiểm tra (`average_percentage`, `percentage`), không phải mức nắm khái niệm; gọi "độ vững" sẽ gây hiểu nhầm | đổi 08/12, chủ dự án có thể chọn lại |
| Có chế độ tối | StudyMap đã có từ trước | giữ |

Danh sách đầy đủ các quy tắc test bị giữ, sửa hay nới nằm trong `studymap-qa-execution/v7-redesign/e2e-rule-ledger.md`.

### Việc tiếp theo

- [ ] Chủ dự án chốt 2 chỗ "chờ chủ dự án" ở bảng trên.
- [ ] Chủ dự án chọn làm 8 phần còn thiếu trong PR #270 hay để đợt sau.
- [ ] Merge PR #270 và deploy khi chủ dự án đồng ý.
