# Round 2 — independent verification

Exact base: `62673b2d1c5c4196e164e45b7d53291328bc8e33`. PR metadata #285–#297 và merge/head/base SHA nằm trong `evidence/github-observations.json`. Metadata và review lịch sử được dùng làm hồ sơ; không tái sử dụng approval lịch sử làm approval mới.

## Lệnh và kết quả

Từ `BE/`, Python 3.12.16, requirements trong venv riêng:

```bash
python -m pytest -q tests/test_rag_contracts.py tests/test_mr_pr1a_correctness.py tests/test_mr_pr1c_memory_tree_safety.py tests/test_mr_pr3_adapters.py tests/test_mr_pr4_graph_eval.py tests/test_evaluation_integrity.py tests/test_checkpoint_lifecycle_report.py
```

**128 passed.** Lượt đầu thiếu pytesseract: 122 passed, 1 failed, 5 errors; đã bổ sung dependency và chạy lại cùng selection, không bỏ test để làm xanh. Đây là lỗi setup, không quy thành product finding.

| Invariant | Bằng chứng đã chạy |
|---|---|
| Stems / IDs / text sau rerank | PR1a alignment; mutation độc lập đảo stems giết assertion |
| Không cache retrieval rỗng | PR1a empty retrieval / memory empty evidence |
| Cache invalidation / stale write L1 | PR1a + event-scheduled `test_l1_invalidation_fences_worker_write` + generation mutant |
| Conversation fail-closed | `test_builder_failure_fails_closed` |
| Memory relevance / displayed snippets / single generation | PR1c safety suite, gồm candidate timeout |
| Không probe embedding mỗi query | PR1a index loading / identity tests |
| Evaluation failures không thành retrieval misses | `test_evaluation_integrity.py`, adapter exception / preflight / no aggregate |
| AuthorizedScope / projection | `test_rag_contracts.py`, PR3 parity; out-of-scope projection chỉ redacts/logs ở baseline |
| Graph adapter isolation | PR4 forbidden sinks và negative control bỏ injected log sink |
| Checkpoint read safety | lifecycle suite, gồm WAL thiếu SHM, không đổi nguồn |

## Phân biệt trạng thái

Implemented: code có trên exact base. Tested: selection trên đã qua. Integrated: #285–#297 merged vào integration theo GitHub metadata. Runtime enabled: không đo runtime của triển khai hiện tại. Production verified: **không**.

Full backend đã được thử sau generate protobuf. Không có final result được xác minh; thao tác thu kết quả bị bộ kiểm duyệt tự động chặn vì nguy cơ truy cập external Supabase chưa xác định. Không lấy progress dots, kết quả 128 test hoặc hồ sơ “0 unique failures” cũ để gọi full PASS. Không có PostgreSQL/container local đã chuẩn bị cho vòng này.

Coverage yếu vẫn còn: `test_delete_routes_call_invalidation` chỉ dùng `inspect.getsource`, không chứng minh transaction ordering của delete và invalidation. Parity tests chủ yếu dùng StubRetriever; không chứng minh scoped FAISS recall. Scope serialization không tái xác minh quyền hiện hành. Các phần này phải có acceptance trên implementation Round 3.
