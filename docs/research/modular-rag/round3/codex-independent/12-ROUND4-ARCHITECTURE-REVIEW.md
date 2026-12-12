# Round 4 architecture review — provisional

Đây là specification dựa trên code đã đọc tại `62673b2d…` và diff #299 `f961f59a…`. Round 3 chưa hoàn tất; phải rebase spec lên exact integration SHA sau các fix scoped retrieval, evidence gate, Redis, dependency isolation. Không gọi đây là kiến trúc đã triển khai sau Round 3.

## Nguồn gốc và giới hạn áp dụng

Đã mở nguồn gốc và phần phương pháp liên quan ngày 2026-12-13; không chỉ dùng bibliography Round 1. Những quyết định StudyMap dưới đây là đề xuất kỹ thuật, không phải kết quả thực nghiệm của các bài báo.

| Nguồn chính | Phần đã đối chiếu | Áp dụng cho StudyMap |
|---|---|---|
| [Modular RAG, 2407.21059v1](https://arxiv.org/html/2407.21059v1) | Modules/operators, orchestration, metadata routing | Composition rõ; registry chỉ khi có nhu cầu thay module thật |
| [Adaptive-RAG, NAACL 2024](https://aclanthology.org/2024.naacl-long.389/) | Abstract/method overview: classifier LM học query complexity | Router deterministic của StudyMap là một thiết kế khác, chưa thể nhận kết quả paper |
| [CRAG, 2401.15884v3](https://arxiv.org/html/2401.15884v3) | §4.2–4.5 evaluator, Correct/Incorrect/Ambiguous, refinement/search | Chỉ học nguyên tắc uncertainty; chưa thêm web retrieval/corrective loop |
| [RAGChecker, 2408.08067v2](https://arxiv.org/html/2408.08067v2) | §3.2 claim extraction và entailment checker | Tách provenance khỏi claim support, đo generator và retriever riêng |
| [Self-RAG, 2310.11511v1](https://arxiv.org/html/2310.11511v1) | Training/inference với reflection tokens | Không gọi heuristic verifier là Self-RAG; không thêm fine-tuning |
| [RAPTOR, 2401.18059v1](https://arxiv.org/html/2401.18059v1) | Recursive summaries, tree traversal/collapsed retrieval | Cần calibration + leaf provenance; Memory Tree không tự trở thành RAPTOR |
| [ALCE, EMNLP 2023](https://aclanthology.org/2023.emnlp-main.398/) | Abstract: correctness và citation quality là trục đo riêng | Citation hợp lệ không thay answer correctness; chưa tái hiện benchmark ALCE |

Không re-verify toàn bộ 38 citations của Round 1 hay venue/publication history ngoài các trang đã mở. Không dùng số cải thiện từ paper để dự báo StudyMap.

## Bốn pipeline

| Route | Composition đề xuất | Điều kiện |
|---|---|---|
| A legacy | Legacy graph adapter → common provenance/policy boundary → review/finalize | Compatibility mặc định; giữ cache/source/auth invariants |
| B factual | scoped hybrid → rerank khi cấu hình cho phép → exact evidence context → generate → verification → review | Fact/detail/how/why/locate; không summary-first |
| D hierarchical | scoped summary candidates → calibrated relevance gate → leaf evidence expansion → generate một lần → verification → review | Summary request rõ, nguồn phù hợp, identity/threshold hợp lệ |
| G abstention | reason-coded insufficient evidence / clarification → review theo HITL policy | Không claim supported answer, không cache empty evidence |

Không thêm comparison/multi-hop/corrective pipeline mới. Những intent đó vào A với reason compatibility hoặc G để làm rõ, không giả vờ B có multi-hop support. D fail calibration/candidates → B trước khi generation; nếu generator D đã bắt đầu thì không auto generate lần hai vì timeout caller.

## Composition / dependency seams

Ưu tiên một Pipeline Registry tĩnh ánh xạ A/B/D/G tới factories và typed input/output contract. Validate scope, index identity, budget và required dependency lúc build. Không dynamic import theo request hoặc registry tên từ document. A/B cần retriever, B/D cần verifier/review/finalize nhưng chưa đủ lý do tạo một general Module Registry: trước hết truyền dependency cụ thể. Chỉ tạo registry module nếu >=2 pipeline thực sự cần đổi implementation cùng module và có parity tests cho từng implementation.

Contract tối thiểu: RequestContext có verified scope, snapshot token, permission epoch, request ID, deadline, cancellation handle; EvidenceBundle có IDs, source identity, text hash/span offsets, snapshot; RouteDecision có route/reason/router version/features; VerificationResult tách provenance và semantic verdict. Schema phải được review cùng checkpoint backwards compatibility, không chỉ thêm fields rồi suy chúng đã enforced.

## Runtime constraints

Evidence snapshot phải consistent từ retrieval đến generation; permission recheck tại response publication/cache commit. Không dùng module-global path swapping cho concurrent production/evaluation; GraphEvaluationAdapter hiện chỉ phù hợp sequential isolated process. Model dependencies injected; stores/checkpointer/token sinks riêng. Budget là hard limit số provider attempts/tokens/deadline; concurrency slot thuộc provider lifetime, không nhả chỉ vì caller timeout. Cancel signal truyền downstream khi backend hỗ trợ; late result có request generation token và không được publish/cache sau cancel.

Mỗi route có counters/timing/reason và version; không raw question/document/secrets trong production traces. Shadow router chỉ dự đoán, legacy vẫn chạy; không chạy pipeline thứ hai, không phát sinh model call. Shadow frequency/drift chỉ đo phân bố route, không chứng minh route quality nếu không có counterfactual evaluation.

Acceptance trước Round 4 implementation: oracle exact recall, new gate consumer tests, no auth leakage evaluation, per-path HITL bypass tests, scoped snapshot races, frozen dataset/model identities, baseline thật và cost/latency budget đã đo. Production changes vẫn cần release approval riêng.
