# So sánh Fixed E2, Fixed E3 và Adaptive E2/E3

[Bảng CSV](./adaptive_benchmark.csv) · [JSON](./adaptive_benchmark.json) · [Manifest](./benchmark_manifest.json) · [Đính chính về độ trễ](./LATENCY-ERRATUM-v1.md). Nguồn dữ liệu: commit `f58af23e5ca6e10191238450a29c89df755bc587`.

Ba cấu hình được đo trong cùng phiên CPU trên 150 truy vấn độc lập, cùng tập ứng viên và K=6. Các chỉ số chất lượng truy xuất dùng 123 câu đủ điều kiện trong 150 câu đã xử lý, nhãn AI, không chấm mù, không người duyệt. Không dùng bộ nhớ đệm câu trả lời hoặc viết lại truy vấn. Mỗi truy vấn trong từng cấu hình được đo bằng một khoảng thời gian trôi qua trên máy CPU, gồm chọn chế độ, truy xuất và xếp hạng lại nếu có. p50 và p95 (giây) tính riêng trên 150 khoảng đo của mỗi cấu hình. Không tính khởi tạo mô hình và tạo chỉ mục; không có lượt làm nóng reranker riêng. Đây không phải độ trễ ứng dụng đầu cuối.

| Cấu hình | Recall@6 | Precision@6 | MRR@6 | nDCG@6 | Hit@6 | p50 (s) | p95 (s) | Truy vấn qua rerank |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Fixed E2 | 88,67% | 24,93% | 0,8740 | 0,8401 | 95,93% | 0,099 | 0,342 | 0 |
| Fixed E3 | 90,19% | 26,42% | 0,9289 | 0,8892 | 98,37% | 5,850 | 20,442 | 150 |
| Adaptive | 90,19% | 26,42% | 0,9289 | 0,8867 | 98,37% | 5,583 | 19,692 | 120 |

Fixed E2 không rerank; Fixed E3 rerank cả 150 truy vấn. Adaptive chọn FAST cho 30 và QUALITY cho 120, giảm 20% số truy vấn qua bước rerank so với E3 (120/150 so với 150/150). Đây không phải số lần gọi mạng hay số lần model xử lý một batch. Chênh lệch phân vị giữa hai cấu hình là −267,22 ms ở p50 (−4,57%) và −750,34 ms ở p95 (−3,67%); đây không phải phân vị của các chênh lệch theo từng truy vấn. Recall@6 và MRR@6 bằng nhau ở mức tổng hợp trong lượt này; nDCG@6 giảm 0,002520. So với Fixed E2, Adaptive tăng Recall@6 khoảng 1,51 điểm phần trăm nhưng mất nhiều thời gian hơn.

Cả ba cấu hình xử lý thành công 150/150 câu trong lượt này. Báo cáo kiểm tra 150/150 tập ứng viên trước rerank khớp và 150/150 thứ hạng Adaptive khớp cấu hình đối chiếu theo profile được chọn. Các phép đo không chứng minh tương đương trên từng câu, chất lượng câu trả lời, hay độ sẵn sàng phát hành. Không trộn độ trễ với lượt E0–E7; đây không phải benchmark R7 chính thức.

- [Hình 06: Recall@6](./06_recall.svg)
- [Hình 07: p50/p95](./07_latency.svg)
- [Hình 08: Phân bố profile](./08_routing.svg)
