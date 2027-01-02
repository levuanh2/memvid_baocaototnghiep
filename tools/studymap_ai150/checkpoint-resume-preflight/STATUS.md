# Trạng thái tiếp quản và xác minh checkpoint v2

**AI-labelled exploratory** · 0 người chấm · `blind=false`. Không phải R7 chính thức, không phải phép đo production. Giữ nguyên [checkpoint E0–E2 trước](../checkpoint-e2/) trên bản bàn giao `83ba825f`. Điểm cũ không được điền vào kết quả chạy v2.

| Nhánh | Lần chạy v2 này |
|---|---|
| E0 | **Đã đo.** Khớp từ theo công thức riêng của bộ chạy thăm dò, không phải BM25 production. Truy xuất 150 câu; 123 câu tính điểm. Recall@6 87,07%, MRR@6 0,8919, nDCG@6 0,8428. |
| E1 | **Chưa chạy.** Nơi chạy chặn tải phần trọng số BGE-M3 còn thiếu; chưa thể xác minh tệp đầy đủ theo SHA-256. |
| E2 | **Chưa tái tạo.** Đang thiếu danh sách dense E1 thật để tái tạo hợp nhất và lưu pool có thứ tự; không suy từ tổng hợp cũ. |
| E3–E4 | **Chưa chạy.** Thiếu pool E2 đã xác minh và tệp safetensors của bộ xếp lại BGE, bộ kiểm mâu thuẫn mDeBERTa. Không dùng bốn dòng E3 dở của phiên cũ. |
| E5–E7 | **Chưa chạy.** Thiếu bước trước và một phần trọng số Qwen. E7 chỉ có thể là PRE_REVIEW, không giả lập người chấm. |

Kiểm thử **15/15** trong môi trường cô lập không egress. Sáu ca mới kiểm
tra chạy sạch trùng chạy tiếp trên dữ liệu giả, từ chối checkpoint cũ
hoặc sai binding, sai thứ tự pool, sai byte tệp trước, điểm/rank không
hợp lệ và đoạn không có trong pool. Trạng thái riêng được ràng buộc với
mã, runtime, pin model, tệp predecessor và pool có thứ tự; không công
bố các receipt riêng hoặc nhận là biên nhận độc lập.

Chỉ có tệp tổng hợp và biểu đồ E0 thực đo trong thư mục này. Bộ tải
đã dừng; phần tải dở không được coi là model hợp lệ. Bước tiếp theo là
nhận từ môi trường được phép bốn tệp pin còn thiếu, đối chiếu SHA-256,
rồi chạy E1–E7 theo thứ tự trên cùng đầu vào. Không API trả phí, không
merge/deploy hoặc thay điều kiện R7.
