# Kiểm tra ngoại tuyến E0–E7

Từ tools/studymap228 chạy python launch_plan.py --dry-run. Mã thoát 1
nghĩa là đã in báo cáo và vẫn chặn chạy. Không có tham số hoặc tham số
khác trả về 2 và không in báo cáo. Không có lệnh thực thi benchmark.
Báo cáo không đọc JSON chấm, câu hỏi, index, khóa, máy chủ hoặc model.

Nguồn YAML là reports/evaluation/configs tại b18c795de598c748683dce4a3e43f8c8cde50ab0.
Đây là cấu hình Test lịch sử, không dùng làm cấu hình Dev. Bảng trong
launch_plan.py được đối chiếu với cả tám file. Muốn kiểm lại, truyền
byte YAML công khai đúng tên vào check_historical_config(arm, raw).
Hàm này dùng PyYAML sau khi kiểm SHA-256 với CRLF chuyển sang LF và
một LF cuối. Lệnh mặc định không tải lại cấu hình.

Mốc mã BE/evaluation là 4d4ac5e54f3dd8f0fdf4f936c3b6165be12b5675.

- runner.py dòng 186–195 và 226 chọn pipeline và cutoff chấm. K=6 là
  giới hạn metric, không bảo đảm trả đủ sáu đoạn. metrics.py dòng 20
  dùng unique-credit-original-ranks-v2. Chỉ kiểm hàm này bằng ID giả.
- adapters.py dòng 174 dùng retrieval.top_k cho fusion. E2 lấy 6, E3
  lấy 20 rồi rerank còn 6. Cùng candidate_k=20 chưa chứng minh cùng
  pool. Muốn tách hiệu ứng rerank phải khóa cùng danh sách fusion có
  thứ tự, đo thêm E2 cắt 6 từ chính pool E3 và giữ E2 lịch sử riêng.
- graph_adapter.py dòng 65–70 từ chối E0/E1 và cần memory_answer cho
  E6/E7. CLI chưa truyền callback này. Legacy chưa được xác minh.
  Dòng 176 và adapters.py dòng 166, 215 chỉ mô tả chờ duyệt. E7 là
  PRE_REVIEW, không suy hiệu quả HITL. A0–A4 là thí nghiệm khác.
- preflight.py dòng 116, 136 và 206 kiểm tra dữ liệu, index và điều kiện
  chạy. Adapter assisted không tạo khóa R7. Chưa có cầu nối runner.
  Chỉ báo kết quả khi kiểm được SUCCESS và phiên bản metric thực tế.

plan(bindings=..., verifier=...) chỉ kiểm metadata. bindings ánh xạ các
tên required sang digest SHA-256 chữ thường của biên nhận độc lập.
verifier nhận bytes JSON UTF-8 sắp khóa, dấu phân cách phẩy và hai chấm,
escape ASCII, gồm operation audit_plan, plan và bindings. Phải đối chiếu
từng digest với hồ sơ gốc cùng phiên, split, manifest, scope độc lập,
index, qrels, phiên bản adapter, model, cấu hình Dev, seed, cache và pool.
Chỉ True xác nhận các mục đã cấp. Thiếu hoặc lỗi thì giữ chặn. Ngay cả
khi đủ biên nhận, đây vẫn là bản kiểm kê lịch sử, không cấp phép chạy.
Không có bộ xác thực thực tế đi kèm.

Kiểm thử từ tools/studymap228 với PYTHONPATH=../../BE python -B -m unittest test_launch_plan

### Hai chế độ kiểm kê

Mặc định --dry-run giữ HISTORICAL_FULL_PIPELINE E0–E7 và Qwen lịch sử.
Dùng --dry-run --retrieval-only cho đề xuất RETRIEVAL_ONLY_E0_E3.
Chỉ so truy xuất, không sinh câu trả lời hoặc QA. Khóa cùng roster, nguồn,
scope, index và qrels. E2 lấy 6 đầu từ cùng pool fusion có thứ tự 20 mà
E3 rerank còn 6. Chưa xác minh entrypoint chỉ truy xuất. Cả hai đều chặn
thực thi và không in ID, khóa cá nhân hay kết quả.

Trong bộ nhớ riêng, review trả cohort.ids sắp theo chuỗi ID và cohort_digest
ràng buộc split, digest manifest đã xác thực và toàn bộ ID. Đối chiếu từng
ID với waterfall và đối chiếu counts với denominator trước khi ghép arm.
Mẫu số kiểm kê luôn là toàn split. Báo riêng số đủ điều kiện tính metric.
retrieval_scope chỉ cấp nguồn cho nhóm accepted. rejected và unresolved
vẫn thuộc roster. Lỗi xác thực, timeout, thiếu hoặc lệch dòng phải dừng,
không đổi thành điểm 0 hay loại khỏi roster.
