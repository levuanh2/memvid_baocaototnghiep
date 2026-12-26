# THESIS-D1 TC-D13 — minh chứng thành phần (PARTIAL)
**Phiên bản demo đã khóa:** `96817c0f0498d1498642b08c95440bf780068878` (integration). Bản thử nghiệm riêng, dữ liệu hoàn toàn giả lập. Không có thay đổi mã runtime, lời gọi mô hình bên ngoài hay triển khai.

**TFR05 / D13:** kiểm tra câu hỏi đúng chủ đề và đáp án đúng nguồn. Đánh giá độc lập năm trục: câu hỏi rõ/rút được đáp án từ tài liệu, khóa đáp án, giải thích được chứng minh, phạm vi chủ đề/section, đoạn nguồn đúng. Trục nguồn ở đây chỉ đo **ánh xạ locator**; thao tác mở/cuộn/tô sáng link UI chưa chạy.

## Kết quả ngày 27/12/2026 01:08 ICT
Trên Python 3.12.16, run thực tế mã `app.application.quiz_generation.run_quiz_generation_job` gọi generator, parser JSON, validator, resolver và ghi trạng thái job SQLite thực tế. Chỉ dùng provider có phản hồi cố định, repository quiz giả (lấy A theo scope; lưu vào test sink), log/ledger PostgreSQL giả. Không có API HTTP/PostgreSQL/browser, không chạy mô hình thật. Không suy ra chất lượng sinh quiz, tỷ lệ lỗi thực tế hoặc điểm học tập.
- 6/6 calibration đối chiếu oracle dựa trên hai đoạn văn giả; **không cộng** vào số sinh câu hỏi. Oracle có phạm vi từ vựng cố định theo fixture, không phải bộ đánh giá ngữ nghĩa tổng quát hay chấm bởi người độc lập.
- 7/7 execution characterization đúng dự kiến trước chạy; **không có nghĩa 7/7 ca sản phẩm PASS**. 6 job done (2 nội dung đạt các trục đo, 4 chứa lỗi ngữ nghĩa/section), 1 job error.
- 3 module self-checks thực thi thành công: validation rules, quiz generator, text normalization (khác với 24 ca báo cáo).
- Cả 7 lượt chỉ có A trong prompt; B không xuất hiện. Đây là phạm vi qua repository giả, không chứng minh truy vấn DB thật.

| Fixture | Job thực tế | Câu hỏi | Khóa | Giải thích (toàn bộ nguồn giả) | Chủ đề/section | Mapping đoạn nguồn |
|---|---|---|---|---|---|---|
| C-NULL | done | PASS | PASS | PASS | PASS | PASS |
| C-COMPOSITE | done | PASS | PASS | PASS | PASS | PASS |
| C-KEY | done | PASS | FAIL | PASS | PASS | PASS |
| C-EXPL | done | PASS | PASS | FAIL | PASS | PASS |
| C-TOPIC | done | PASS | PASS | PASS | FAIL | FAIL |
| C-REF | error, FR-13.6 | PASS | PASS | PASS | PASS | FAIL |
| C-SECTION | done | PASS | PASS | PASS | FAIL | PASS |

C-KEY: khóa đúng định dạng nhưng đảo sự thật; C-EXPL: giới hạn tối đa hai cột không có trong A; C-TOPIC: nội dung hợp lệ nếu đọc B nhưng ngoài phạm vi A, dẫn chứng c0/A không hỗ trợ. C-SECTION: trả section_id=B dù c0 ánh xạ chunk-A; validator được truyền section IDs cả tài liệu nên giữ B trong test sink. C-REF: c1 ngoài phạm vi A, bị loại FR-13.6, lần bù trả rỗng, không ghi câu hỏi. Các ca âm mô phỏng phản hồi provider để tái hiện ranh giới kiểm tra cấu trúc; không đánh giá tần suất thực tế. Khóa sai/giải thích sai không bị chặn chỉ bởi kiểm tra hình thức. Không gọi các lỗi này là đã tái hiện trên production hoặc kiểm chứng lưu PG.

**D13 / PARTIAL (component):** đã đánh giá nội dung fixture và mapping source, có lỗ hổng ngữ nghĩa được đặc tả qua kiểm thử kiểm soát. Không có kết quả sinh từ mô hình thật, người chấm độc lập hay click link UI, nên không đánh dấu PASS đầy đủ. Actual UI/PG/API và quality model thật NOT_RUN. DOT Anh phụ trách lane D19/D12; không lặp công việc. Nêu trong báo cáo đúng mức trên.

## Tái lập
- Clone code **đúng SHA trên** vào thư mục `repo` dùng một lần. Đặt bản sao `fixture_v1.json` và `run_d13.py` ở thư mục `evidence` cùng cấp với `repo` (không chạy trên branch lưu minh chứng). Kiểm `git -C repo status --porcelain` rỗng; script xác nhận SHA trước chạy.
- `env -i PATH="$PATH" HOME=/tmp LANG=C.UTF-8 PYTHONDONTWRITEBYTECODE=1 python evidence/run_d13.py` (chỉ stdlib; SQLite tạm). `receipt.json` là output; `execution.log` là stdout thật. Hash fixtures có trước thử nghiệm trong `fixture_pre_run.sha256`. `preflight.log` ghi blob IDs, self-checks và kiểm hash.
- Source, payload và ID đều tạo giả; không có dữ liệu người dùng hoặc credentials. Receipt file có thời gian UTC; hai lần chạy self-check tách biệt. Không sửa hoặc deploy mã dự án.
