# Phân tích bổ sung (addons) cho v2

Tách khỏi bộ chạy đã duyệt: các tệp ở đây không thuộc khóa chạy (`code_sha256` của `adaptive_run_v2.py` chỉ
tính thư mục cha), nên thêm hay sửa addon không làm lượt chạy thật đang dở bị từ chối khi tiếp tục.

| Tệp | Việc |
|---|---|
| `rule_subgroups.py` | Tách 99 câu E3 đủ điều kiện thành `uncertain_intent` (kỳ vọng 48) và luật đã nhận diện (kỳ vọng 51), cộng từng lý do và nhóm phức tạp. Với nDCG@6, MRR@6, Recall@6, Top-1, Hit@6, Precision@6: trung bình E2/E3, mức tăng theo cặp, số câu tăng/giảm/giữ, tỷ phần trong tổng mức tăng của nhóm E3, KTC 95% bootstrap theo query_id, và chênh lệch giữa hai nhóm con (bootstrap phân tầng, hoán vị nhãn). |
| `inspect_input_fields.py` | Liệt kê trường của hàng Test và phân bố giá trị của trường ít giá trị, để biết dữ liệu có nhãn mục đích độc lập không. Không in văn bản tự do. `primary` được ghi là mã tài liệu, không phải nhãn mục đích. |
| `make_intent_sheet.py` | Bảng gán nhãn mục đích mù cho 150 câu: chỉ có mã ngẫu nhiên và câu hỏi, không có tuyến, luật, điểm, trạng thái hay tài liệu. Bảng ánh xạ để riêng. Giữ riêng tư, không commit. |
| `rule_subgroups.py --human-labels` | Khi bảng đã điền: lặp lại phân tích theo nhãn người, bảng chéo nhãn router với nhãn người, độ đồng thuận và Cohen's kappa trên các câu router đã nhận diện, và 48 câu `uncertain_intent` rơi vào nhãn nào. Nhãn router chỉ để đối chiếu, không làm chuẩn. |
| `check_release.py` | Chỉ cho các tệp tổng hợp trong danh sách, quét câu hỏi, đoạn tài liệu và trường riêng tư. |
| `run_addons.sh` | Một lệnh chạy cả bốn bước sau lượt chất lượng. |

Tất cả là phân tích thăm dò: nhãn liên quan do AI tạo, 5 tài liệu, tập Test đã xem ở v1.
