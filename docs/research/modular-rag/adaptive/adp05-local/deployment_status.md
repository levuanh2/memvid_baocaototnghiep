# ADP-05 · Bằng chứng chạy graph cục bộ (fixture)
 
**Phạm vi:** graph truy xuất thật trên #357 `65aae4cb` + #358 `484d01124ae2af205befc3001aa7393fe49d622b`, tree `4aa2fe042ed1a2af9e882c4ac1296c921e2dc04f`; dữ liệu và callable retrieval/rerank/answer là fixture, không phải BGE/LLM thật, không phải giao diện sản phẩm, benchmark hay release. Không có ảnh chụp giao diện sản phẩm trong bản này. Không upload, merge hoặc deploy.

| Request | Route | Kết quả | Cache | Fallback | Rerank | Số lượt gọi fixture |
|---|---|---|---|---|---|---:|
| adp05-local-1 | FAST | retrieved | false | không | skipped | 0 |
| adp05-local-2 | QUALITY | retrieved | false | không | applied | 1 |

Cả hai có nguồn **Thư viện Sao Mai** (tài liệu giả), hai đoạn được graph trả về. Câu trả lời của fixture trích các đoạn đó, không đo chất lượng sinh đáp án. Đối chiếu toàn bộ dữ liệu tại [evidence.json](evidence.json). **52/52** test mục tiêu chạy local bằng Python 3.12, chặn mạng IPv4/IPv6. Đây không phải hosted CI #358.

## GET /api/config/status (local test client, 200)

- Lượt đối chứng tắt: `adaptive_retrieval.enabled=false`; policy `adaptive-e2e3-v1`.
- Lượt demo bật: `adaptive_retrieval.enabled=true`; cùng policy.
- `rerank.enabled=true` lúc thí nghiệm; `skip_model_load=true`, reranker được thay bằng callable fixture cục bộ. Đây là đọc cấu hình, **không** xác minh cấu hình production, không kiểm `/ready`.

## Tái lập local

Trong môi trường cô lập, đủ `BE/requirements.txt`; tạo checkout tại exact base ở trên, đặt bản `run_adp05.py` từ nhánh evidence vào checkout. Không cấp credential/endpoint thật. Từ `BE`:
 
```sh
unshare -Urn env SKIP_MODEL_LOAD=1 MEMVID_DISABLE_LC_DEFAULTS=1 PYTHONPATH=. \
  python -m pytest -q tests/test_adaptive_profile_policy.py tests/test_adaptive_retrieval_graph.py tests/test_adp02_adaptive_regression.py
unshare -Urn env SKIP_MODEL_LOAD=1 MEMVID_DISABLE_LC_DEFAULTS=1 PYTHONPATH=. \
  python /path/to/run_adp05.py /tmp/adp05-evidence
```

Script tạo evidence.json và bốn trang xem kết quả/trace (01 FAST_QUERY, 02 FAST_TRACE, 03 QUALITY_QUERY, 04 QUALITY_TRACE) từ chính kết quả chạy. Có thể mở các trang đó trên máy chạy để xem; chúng là trình xem bằng chứng fixture, không phải tính năng UI của StudyMap. Thời gian từng mẫu bị ảnh hưởng bởi fixture, không dùng làm số benchmark. Ảnh giao diện StudyMap thực tế và chạy với backend/model không giả lập: **NOT RUN**.
