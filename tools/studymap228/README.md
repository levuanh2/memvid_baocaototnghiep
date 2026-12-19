# StudyMap 228 · Bàn giao cho Dot Le Le

**TASK** Nối bản duyệt có AI hỗ trợ với runner trong BE/evaluation trên nhánh integ/modular-rag. Giữ luồng tự chấm độc lập hiện có.

**OWNER** Dot Le Le được đề nghị tiếp nhận. Hãy xác nhận trên PR trước khi làm tiếp.

**FILES** Công cụ prepare.py tách giao diện và dữ liệu tại máy người chấm. Bản HTML đầu vào chỉ có giao diện và bộ câu hỏi nhúng. Kết quả người dùng nằm trong bộ nhớ trình duyệt và bản “Sao lưu JSON”. Không thể lấy tiến độ chấm từ HTML.

Từ thư mục này, chạy Python 3.11 với file StudyMap_228_import.html gốc và đường dẫn mới ngoài Git.

```sh
python prepare.py /private/StudyMap_228_import.html /private/SM228-new
```

Đầu ra gồm mẫu StudyMap_228_import.html.in đã bỏ dữ liệu nhúng và packet.json cho gói StudyMap_R7_E0_E7. File packet vẫn chứa câu hỏi riêng. Giữ nguyên trình duyệt và đường dẫn đang chấm, sao lưu JSON trước khi chuyển bản. Mẫu .in không mở trực tiếp.

**DO NOT TOUCH** Không đẩy dữ liệu, nhãn, trace hoặc khóa cá nhân lên Git. Không sửa điều kiện freeze_dataset, tạo khóa lùi ngày, gán nhãn AI thành nhãn người hoặc đưa dữ liệu vào production.

**ACCEPTANCE CRITERIA**

1. Hỗ trợ riêng StudyMap-228-assisted-v1 với blind=false. origin là đề xuất AI. Chỉ nhận final có done=true, skip=false, đúng reviewer_id và review_mode=human_review_of_ai. Không dùng origin làm lượt tự chấm. Kiểm tra ID, nguồn, split, digest, trích dẫn UTF-16, quyết định, lý do và khóa từng tập. Giữ reject trong kiểm toán.
2. Giao diện gốc cho mở Test khi có origin. Chặn đường này cho phiên mới, kể cả khôi phục. Với phiên đã xem Test trước khi khóa, ghi nhận nghiên cứu thăm dò và không tuyên bố mù. Tách chế độ này khỏi profile hai lượt.
3. Kiểm tra dữ liệu giả trước, sau đó smoke test với mô hình cục bộ. Chỉ chạy Dev khi có JSON hợp lệ và thống nhất phạm vi truy xuất độc lập với bằng chứng. Không dùng nhãn để chọn tài liệu. Ghi rõ điều kiện còn thiếu của R7 chính thức.
4. Khi đủ điều kiện, chốt cấu hình sau 78 Dev và trước 150 Test. Báo mẫu số, Recall@6, MRR, nDCG@6, độ trễ, số lần NLI loại đoạn, CRAG viết lại và Memory Tree fallback. Chỉ dùng run SUCCESS đã kiểm tra phiên bản metric. E7 trước người duyệt phải ghi PRE_REVIEW. Không suy ra hiệu quả riêng LangChain hay LangGraph từ E0–E7.
5. Phản hồi tại PR với commit, kiểm thử, trạng thái và điểm còn vướng. Không công bố số liệu giả lập.
