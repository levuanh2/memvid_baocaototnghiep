# Adaptive E2/E3 · đợt tái lập v2

Đợt chạy bổ sung cho bài báo: chạy thật lại ba cấu hình Fixed E2, Fixed E3 và Adaptive trên
150 truy vấn Test, lưu kết quả từng truy vấn, so với định tuyến ngẫu nhiên cùng ngân sách,
tính khoảng tin cậy và đo lặp độ trễ trên CPU. Kết quả v1 trong `../adaptive-e2e3-v1/` giữ nguyên.

Hồ sơ: AI-labelled exploratory, `human_reviewer_count=0`, `blind=false`. Tập Test đã được xem ở v1,
nhãn do AI tạo, chỉ có 5 tài liệu. Không phải R7 chính thức, không phải độ trễ sản phẩm.

## Cấu hình giữ nguyên như v1

| Thành phần | Thiết lập |
|---|---|
| BM25 | k1 = 1,5; b = 0,75; tối đa 20 đoạn |
| Dense | BAAI/bge-m3 @5617a9f6 (ONNX), 1024 chiều, chuẩn hóa L2, FAISS IndexFlatIP, tối đa 20 đoạn |
| Hợp nhất | RRF hằng số 60, pool tối đa 20 |
| Xếp hạng lại | BAAI/bge-reranker-v2-m3 @953dc6f6, lô 5 cặp, độ dài tối đa 512 |
| Trả về | Top-6 |
| Chunk | 90 từ theo khoảng trắng, không chồng lấn |
| Tắt | answer cache, viết lại truy vấn, sinh câu trả lời |
| Định tuyến | `adaptive-e2e3-v1` (`adaptive_profile.py` SHA-256 `aaceb87d…`), chỉ dùng văn bản câu hỏi |

`adaptive_run_v2.py` dùng lại `benchmark.prepare`, `benchmark.chunks` và mô hình của `neural.py`.
Các bước được đo riêng (BM25, embedding, FAISS, RRF, rerank) được kiểm từng câu là cho đúng
cùng thứ hạng với hàm v1 trước khi đo lặp.

## Tệp

| Tệp | Vai trò |
|---|---|
| `adaptive_run_v2.py` | Chạy thật: lượt chất lượng (1 lượt) và lượt độ trễ (5 lần lặp), checkpoint JSONL riêng tư, tiếp tục được |
| `analyze_paired_results.py` | Tổng hợp, chênh lệch E3 − E2 theo từng câu, theo nhóm, phân tích lỗi định tuyến, đối chiếu v1 |
| `simulate_random_routing.py` | Định tuyến ngẫu nhiên 30 E2 / 120 E3 (và 24/123 + 6/27), 100.000 lần, seed cố định |
| `bootstrap_analysis.py` | Bootstrap ghép cặp theo query_id, hoán vị dấu, McNemar chính xác, Holm |
| `analyze_latency.py` | Thống kê độ trễ theo lần chạy và gộp, phân rã thành phần, bootstrap cụm theo query_id |
| `make_outputs.py` | Biểu đồ SVG/PNG 300 DPI, bảng Excel cho bài báo |
| `export_manifest.py` | `benchmark_manifest.json`, `environment.json` |
| `verify_results.py` | Kiểm tra độc lập: tính lại chỉ số, tái lập mô phỏng, quét rò rỉ dữ liệu |
| `run_all.sh` | Một lệnh cho máy có dữ liệu và mô hình |
| `test_v2.py`, `make_synthetic_input.py` | Kiểm thử bằng dữ liệu bịa, chỉ để kiểm mã |

Chỉ thư mục `results/`, `figures/` và các tệp metadata được đưa lên Git. Câu hỏi, văn bản tài liệu,
ID đoạn, nhãn chi tiết và tệp JSONL từng hàng nằm trong thư mục riêng tư.
