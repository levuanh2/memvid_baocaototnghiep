# ADP-PD-003 · Đính chính cách đọc số thời gian (v1)

Áp dụng riêng cho số ADP-03 ở commit `f58af23e5ca6e10191238450a29c89df755bc587`. Giữ nguyên byte và SHA-256 của CSV, JSON, manifest và runner. Không chạy lại model, không đổi bất kỳ trị số nào.

- Trường `latency` trong [manifest](./benchmark_manifest.json) kế thừa “sum of measured stage ms” từ runner #349 cũ. Với ADP-03, [`measure`](./adaptive_run.py) dùng **một khoảng thời gian thực trôi qua** (`perf_counter_ns`) trên máy CPU cho mỗi cặp truy vấn/cấu hình, không cộng đồng hồ riêng từng công đoạn và không phải CPU process time. Khoảng đó gồm chọn profile nếu có, tìm kiếm, xếp hạng lại nếu có. Khởi tạo model/tokenizer và tạo chỉ mục đứng ngoài vòng đo; **không có lượt làm nóng reranker riêng** trước vòng đo.
- p50 là trung vị và p95 là phân vị hạng gần nhất của 150 khoảng đo **riêng trong mỗi cấu hình**. Các trường p50/p95 dưới `paired_deltas_adaptive_minus_fixed` là **phân vị Adaptive trừ phân vị cấu hình cố định tương ứng**, không phải phân vị của 150 chênh lệch từng câu. Các delta chất lượng vẫn là trung bình chênh lệch trên 123 cặp có điểm.
- 120 và 150 đếm **số truy vấn đi qua bước rerank**, không đếm lần gọi mạng hay số batch forward của model. Các chỉ số truy xuất dùng 123/150 câu, nhãn AI, không chấm mù và không có người duyệt. Không phải độ trễ sản phẩm, chất lượng câu trả lời hay benchmark R7 chính thức.

Chú thích Hình 07: “Thời gian trôi qua của mỗi cấu hình trên CPU, 150 truy vấn; p50/p95 tính riêng cho từng cấu hình. Không gồm nạp model/tạo index; không phải độ trễ đầu cuối.” Chú thích Hình 08: “Số truy vấn theo chế độ xếp hạng lại; 120/150 truy vấn Adaptive qua rerank, so với 150/150 của Fixed E3.”
