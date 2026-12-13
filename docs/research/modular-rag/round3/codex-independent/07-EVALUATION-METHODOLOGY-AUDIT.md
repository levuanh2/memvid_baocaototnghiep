# Evaluation methodology audit

Đã chạy `test_evaluation_integrity.py` trên base; dependency/provider preflight, adapter exception, no-gold queries và aggregation exclusion nằm trong 128 targeted passes. Không có corpus/model/run artifact local của Claude trong workspace này, không tải model weights thay thế.

| Hạng mục | Bằng chứng hiện tại | Quy tắc chấp nhận |
|---|---|---|
| Dataset / corpus / split / annotation hashes | Preflight code và fixture tests | Run phải mang đúng digest đóng băng; thiếu dữ liệu → NOT RUN |
| Model / revision / embedding identity | Code identity triple đã kiểm thử | Pin revision + bytes weights, không suy danh tính từ dimension |
| Provider | Tests dùng stubs/local fixtures | Fake QA không thành benchmark LLM; local bge-m3 không thành FPT production |
| Failures | PR1b tests | Adapter exception → INVALID, nonzero, không official aggregate |
| Run completeness | SUCCESS/PARTIAL/INVALID/FAILED/NOT_RUN | Không bỏ câu khó/errors rồi aggregate phần còn lại như full SUCCESS |
| Seeds / uncertainty | Independent bootstrap seed/pair control | Query là sampling unit; không nhân n do repeat run cùng query |
| HITL | PR4 awaiting review | Không tự approve evaluation |

## Independent numerical controls

`test_codex_checkpoint_metrics.py` kiểm precision, recall, MRR, binary nDCG bằng phép tính tay; macro F1 khác harmonic of mean P/R; bootstrap seed tái lập và paired input cùng độ dài.

**P2 EVAL-DUP-01:** `evaluation/metrics.py:retrieval_metrics` đếm mỗi occurrence của ranked ID. `[7,7,7]` với gold `{7}` tạo recall@3=3 và nDCG vượt 1. Strict-xfail buộc recall<=1 để ghi nhận gap. Không chứng minh retriever thực tế luôn phát duplicate; đây là robustness ở ranh giới evaluator. Đề nghị reject duplicates hoặc unique-rank policy được version hóa, không âm thầm đổi historical metrics.

Micro F1, faithfulness, correctness, citation completeness và false abstention chưa có measurement mới. Khi chạy benchmark thật: báo per-category, số câu có/không gold, số error, số abstain; precision denominator K phải ghi rõ khi trả ít hơn K. Bootstrap paired theo query cho so sánh pipeline; CI không tự chứng minh ý nghĩa thống kê hoặc chất lượng thực tiễn.

## PR299 regression

Auth policy từ môi trường production lọt vào GraphEvaluationAdapter. Public evaluation scope bị graph mới từ chối trước retrieval; trace vẫn không mang một explicit INVALID_SCOPE failure. Test độc lập tại `f961f59a…` trả [] thay vì [1]. Cần fix isolation và đưa graph-level terminal error vào evaluation failure semantics trước benchmark. Review chi tiết: `review/PR299-f961f59a.md`.

Full suite chưa hoàn tất kiểm chứng và bị auto-review chặn vì external Supabase risk; không dùng làm kết quả SUCCESS. Không có quality baseline nghiên cứu thật trong vòng này.
