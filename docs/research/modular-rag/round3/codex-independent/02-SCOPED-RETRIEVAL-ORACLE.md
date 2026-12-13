# Scoped retrieval oracle

Code: `BE/evaluation/independent_qa/scoped_oracle.py`. Test: `BE/tests/test_codex_scoped_oracle.py`.

Oracle chỉ xét row có metadata source hợp lệ, chưa deleted và canonical stem thuộc tập được phép. Empty authorized scope luôn deny-all. L2 là tổng bình phương sai khác (khớp IndexFlatL2); inner product xếp giảm dần; cosine chuẩn hóa độ dài, từ chối zero vector. Tie được xử lý bằng chunk ID tăng dần. Các vector/snapshot là tuple bất biến. Query trả snapshot version cùng IDs, không trộn hai phiên bản.

12 tình huống: distractors 40, 1.000; nhiều nguồn; một chunk; deleted source; metadata thiếu; vector trùng; distance bằng nhau; empty scope; alias không chuẩn; snapshot thay đồng thời; 10.000 distractor với authorized fraction rất nhỏ. Case snapshot dùng Event trong test, không nằm trong timing loop.

## Số đo fixture

| Case | Global post-filter recall@1 | Adaptive cap 256 recall@1 | Allowed subset | Exact oracle |
|---|---:|---:|---:|---:|
| 40 distractor | 0 | 1 | 1 | 1 |
| 1.000 distractor | 0 | 0 | 1 | 1 |
| 10.000 distractor | 0 | 0 | 1 | 1 |

Adaptive estimate `ceil(k * corpus_size / allowed_count)` không bảo đảm exact recall ngay cả khi chưa chạm cap: test tạo 40 distractor gần query và 100 allowed row xa; estimate chỉ lấy 2 candidates và bỏ hết allowed. Muốn exact recall phải search subset, hoặc mở rộng đến hết corpus / có một stopping proof theo metric. Không suy recall từ việc đã lấy đủ K kết quả bất kỳ.

Benchmark có recall so với oracle, precision@K với mẫu số K, scope violations, duplicate results, exact order, snapshot match, returned candidate count, scored_count, p50/p95 của 11 lần, peak Python allocations từ tracemalloc. Gold rỗng: recall là null; precision giữ mẫu số K. Không gọi precision ở đây là relevance annotation semantic.

Tất cả phương án reference dùng exhaustive Python scorer; subset là exact scorer dùng chung. FAISS thật được đối chiếu độc lập trên seeded random vectors cho L2, IP, cosine. Do đó latency không phải so sánh backend FAISS/ANN, và peak allocations không phải RSS. Output raw: `evidence/scoped-benchmark.json`.

```bash
PYTHONPATH=BE python -m evaluation.independent_qa.scoped_oracle --repeats 11
```

Round 4 có thể truyền callable vào `compare` trả `Result(ids, candidate_count, scored_count, version)`. Candidate count từ adapter phải là số thực đo, không suy từ độ dài final IDs. Hai strict-xfail gọi `HybridRetriever.retrieve_faiss_only` với IndexFlatL2 thật tái hiện RET-01; bỏ xfail khi implementation mới được đưa vào và test thực sự qua, không mặc định xem nó đã sửa.
