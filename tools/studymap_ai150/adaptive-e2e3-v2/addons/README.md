# Phân tích bổ sung (addons) cho v2

Tách khỏi bộ chạy đã duyệt: các tệp ở đây không thuộc khóa chạy (`code_sha256` của `adaptive_run_v2.py` chỉ
tính thư mục cha), nên thêm hay sửa addon không làm lượt chạy thật đang dở bị từ chối khi tiếp tục.

| Tệp | Việc |
|---|---|
| `rule_subgroups.py` | Tách các câu đủ điều kiện mà Adaptive chuyển sang E3 theo **lý do của bộ định tuyến**: `uncertain_intent` (kỳ vọng 48) và luật đã nhận diện (kỳ vọng 51), cộng từng lý do. Đây là phép tách mô tả theo hành vi của luật, không phải theo mục đích thật của câu hỏi. Với nDCG@6, MRR@6, Recall@6, Top-1, Hit@6, Precision@6: trung bình E2/E3, mức tăng theo cặp, số câu tăng/giảm/giữ, tỷ phần trong tổng mức tăng của nhóm E3, Top-1 cả số đếm lẫn tỷ lệ kèm mẫu số, KTC 95% bootstrap theo query_id, chênh lệch giữa hai nhóm con (bootstrap phân tầng, hoán vị nhãn), và bảng bỏ từng tài liệu. Trước khi chạy, script đòi lượt chất lượng đầy đủ và gắn đúng dữ liệu: 450 hàng không trùng, 150 câu đúng danh sách Test, 123 câu đủ điều kiện, chỉ số hữu hạn, cùng `run_id` suy từ `run_lock.json`, SHA-256 đầu vào trên từng hàng và `verification.json` đạt cho cùng lượt chạy. Không đổi tuyến; nếu số câu khác 99/48/51 thì ghi rõ chênh lệch. |
| `inspect_input_fields.py` | Liệt kê trường của hàng Test và phân bố giá trị của trường ít giá trị. Không in văn bản tự do. `primary` là mã tài liệu, các trường như `reviewer_id` là nguồn gốc nhãn; cả hai không phải nhãn mục đích. Trường ít giá trị chỉ là *ứng viên*: script không bao giờ kết luận có nhãn mục đích độc lập (`independent_intent_label_verified` luôn `false`). |
| `make_intent_sheet.py` | Bảng gán nhãn mục đích mù cho 150 câu: chỉ có mã ngẫu nhiên và câu hỏi, không có tuyến, luật, điểm, trạng thái hay tài liệu. Tệp ánh xạ để riêng và mang SHA-256 của đầu vào và của danh sách Test. Giữ riêng tư, chưa điền, không commit. |
| `rule_subgroups.py --human-labels` | Khi bảng đã điền: bảng phải dùng đúng bộ nhãn, mã nhãn không trùng và đều có trong ánh xạ, ánh xạ khớp đầu vào và danh sách; phải khai rõ ai gán (`--annotator-kind human|ai`), bao nhiêu người, có mù không. Báo độ phủ (đã gán, còn thiếu), bảng chéo nhãn router với nhãn gán, độ đồng thuận và Cohen's kappa (không xác định khi đồng thuận kỳ vọng bằng 1), và 48 câu `uncertain_intent` rơi vào nhãn nào. Nhãn mục đích không phải nhãn liên quan hay chất lượng câu trả lời. |
| `check_release.py` | Đòi đúng tập tệp theo chế độ (không có tệp nhãn người cũ trong chế độ không nhãn), đúng cột, tóm tắt gắn cùng đầu vào, cùng `quality.jsonl` và cùng lượt chạy, quét câu hỏi, đoạn tài liệu và trường riêng tư; đạt thì ghi `addons_receipt.json` sau cùng với SHA-256 từng tệp. |
| `run_addons.sh` | Một lệnh chạy cả bốn bước sau lượt chất lượng, mỗi lần vào một thư mục kết quả mới. |

Tất cả là phân tích thăm dò, chỉ mô tả: nhãn liên quan do AI tạo, chưa người duyệt; 5 tài liệu; nhóm đặt ra sau;
bootstrap và hoán vị theo câu giả định các câu hoán đổi được dù chúng gom theo tài liệu.
