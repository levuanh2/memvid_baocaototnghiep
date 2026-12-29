# M5 · Hồ sơ quyết định phát hành StudyMap

**Trạng thái: NOT ELIGIBLE / Production NO-GO.** Đây là khung nghiệm thu, không phải yêu cầu deploy. Candidate CI #350 không tự động trở thành release image.

| Bằng chứng | Giá trị đã chốt hoặc cần điền |
|---|---|
| Exact source SHA và integration baseline | Candidate release: **PENDING**. Ghi commit, tree, và danh sách thành phần được review. |
| Backend, worker, frontend digest | **PENDING**. Ghi artifact thực đã dùng và role tương ứng; không suy ra từ source SHA. |
| Exact CI và review độc lập | **PENDING**. Ghi link checkout, named checks, skips, verdict và giới hạn. |
| RG-01/02: admission trước traffic, cả web/worker | **NOT VERIFIED trên release image**. |
| RG-05/06/12: đúng artifact, kích hoạt không rebuild, phục hồi/rollback | **NOT VERIFIED**. Ghi digest, log kích hoạt, kết quả đọc index và ledger trước/sau. |
| RG-07/11: tương thích lưu/đọc kết quả | **OPEN**. Ghi evidence cho mỗi đường được hỗ trợ, nhánh bị loại trừ, downtime/drain và quyết định forward-only nếu tồn tại. |
| Drain / Redis / upload | **OPEN trên release image**. Phân biệt từ chối trước enqueue với mất xác nhận sau khi gửi; ghi disposition đã đối soát. |
| Backup & restore | **PENDING**. Ghi ranh giới nhất quán, backup được kiểm chứng, diễn tập restore cô lập, kết quả đọc index cũ trước upload mới. |
| Biện pháp khi forward activation lỗi | **PENDING**. Ghi điều kiện ngắt traffic, không tiếp tục ghi, phục hồi an toàn và tiêu chí resume; nếu chưa có phương án tương thích thì giữ NO-GO. |
| Owner quyết định trên exact candidate | **CHƯA DUYỆT**. Tên/ngày/nguồn phê duyệt: chưa có. |

Giới hạn hiện tại: dự kiến authenticated-only, HITL và adaptive serving tắt; anonymous không mở. Pilot AI-labelled không chứng minh chất lượng câu trả lời hoặc đủ điều kiện release. Không đưa giá trị giả, thông tin nhận dạng, dữ liệu nội bộ, credential hoặc vị trí bản sao riêng vào hồ sơ công khai.
