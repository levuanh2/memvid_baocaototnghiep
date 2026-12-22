# Adaptive E2/E3 · FAST/QUALITY theo từng request (ADP-01)

Trạng thái: **Draft, cờ mặc định tắt**. Không bật production, không deploy, không merge `main`.
Điều phối: [#320 comment 7887958029](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#issuecomment-7887958029).
Nhánh dựa trên #313 `ab05bc89` (Dot Business) và dùng lại `extract_features` của #313 mà không sửa file nào của #313.

## 1. Hai profile

| Profile | Nguyên lý | Pipeline thật trong `query_graph` |
|---|---|---|
| FAST | E2 | BM25 + dense + RRF lấy pool `RERANK_CANDIDATE_K`, giữ thứ tự RRF, cắt `RERANK_TOP_N`. **Không gọi reranker** (không warmup, không provider call). `rerank_status=skipped` |
| QUALITY | E3 | Cùng pool đó, gọi reranker đang cấu hình (`RERANK_BACKEND`), cắt `RERANK_TOP_N`. Bằng đúng pipeline hiện tại khi `RERANK_ENABLED=1` |

Hai profile dùng **cùng** candidate pool, cùng top-k cuối, cùng retrieval cache (pool chưa rerank là như nhau), cùng scope, auth, quota, deadline, citation, provenance, evidence gate và fallback. Profile chỉ quyết định node `RerankDocuments` có gọi reranker hay không.

Đây là *retrieval profile* bên trong đường A hiện có, tách khỏi router A/B/D/G của #313 (vẫn offline/shadow). Quiz, mindmap, summary dùng graph riêng nên không đi qua đây.

## 2. Chính sách `adaptive-e2e3-v1`

File: `BE/app/domains/retrieval/adaptive_profile.py`, chỉ dùng stdlib và `evaluation.round4_shadow`.

Đầu vào duy nhất là **văn bản câu hỏi** (và câu viết lại sẵn có cho follow-up). Không dùng gold label, đáp án benchmark, kết quả truy xuất hay điểm reranker. Cùng câu hỏi luôn ra cùng quyết định. Số tài liệu trong scope chỉ được ghi vào trace, không đổi quyết định: phần lớn người dùng hỏi trên toàn bộ tài liệu của mình, và câu tra cứu trên năm tài liệu vẫn là câu tra cứu.

Luật theo thứ tự, luật đầu tiên khớp là lý do ghi vào trace:

| # | Điều kiện (từ `extract_features`) | Profile | `decision_reason` |
|---|---|---|---|
| 1 | mơ hồ hoặc phủ định | QUALITY | `ambiguous` |
| 2 | follow-up chưa giải được | QUALITY | `follow_up` |
| 3 | intent so sánh | QUALITY | `comparison` |
| 4 | nhiều ý trong một câu | QUALITY | `multi_intent` |
| 5 | câu hỏi tự nhắc nhiều tài liệu | QUALITY | `multi_document` |
| 6 | nhiều thực thể | QUALITY | `multi_entity` |
| 7 | giải thích (vì sao, cơ chế…) | QUALITY | `explanation` |
| 8 | tóm tắt | QUALITY | `summary` |
| 9 | định nghĩa, factoid, số liệu, công thức | **FAST** | `single_source_lookup` |
| 10 | còn lại | QUALITY | `uncertain_intent` |
| — | bộ phân loại lỗi | QUALITY | `classifier_error` |

Mặc định khi không chắc là QUALITY, tức đúng hành vi hiện tại. FAST chỉ dành cho câu tra cứu rõ ràng.

## 3. Nối vào LangGraph

Bật bằng `ADAPTIVE_RETRIEVAL_ENABLED=1` **và** `RERANK_ENABLED=1` (thiếu reranker thì không có QUALITY, cờ tự tắt và ghi cảnh báo).

```
CheckSources → SelectRetrievalProfile → CacheLookup → RetrieveMemory → RetrieveFAISS → RerankDocuments → …
```

- `SelectRetrievalProfile` chạy **sau** kiểm tra scope và **trước** mọi cache, retrieval hay provider call, đúng thứ tự trong ADAPTIVE-SERVING-CONTRACT. Node chỉ đọc scope để đếm, không tạo hay đổi scope. Scope sai vẫn dừng ở CheckSources với 403 như cũ.
- Quyết định nằm trong state của request (`retrieval_profile`), không đổi biến môi trường toàn cục. Hai request song song không ảnh hưởng nhau. CRAG retry giữ nguyên profile.
- **Answer cache:** entry cũ do pipeline có rerank sinh ra (tương đương QUALITY). FAST **không đọc, không ghi** answer cache; QUALITY giữ cache như cũ. Không thêm hậu tố profile vào `cache_scope` vì như vậy sẽ thoát khỏi epoch invalidation theo scope. Với `RAG_EVIDENCE_GATE=1` (RG-11) answer cache vốn đã tắt.
- Cờ tắt: không có node mới, không wrapper thời gian, không key state mới, payload và cache y như cũ (`test_flag_off_is_the_legacy_graph`).

## 4. Trace an toàn từng request

Ghi qua `log_sink` (sự kiện `AdaptiveRoute`) và `state["retrieval_trace"]`. Chỉ khi thêm `ADAPTIVE_TRACE_PAYLOAD=1` (dùng cho demo local) trace mới được chép vào payload trả về. Trace được thêm **sau** lúc ghi cache nên không bao giờ nằm trong answer cache.

Trường cố định: `request_id`, `selected_route`, `decision_reason`, `policy_version`, `intent`, `source_count`, `outcome`, `rerank_requested`, `rerank_applied`, `rerank_status`, `fallback_reason`, `candidate_count`, `final_top_k`, `cache_hit`, `retrieval_latency_ms`, `rerank_latency_ms`, `total_latency_ms`, `rerank_backend`, `embedding_backend`, `executed`. Không có câu hỏi, nội dung chunk hay dữ liệu người dùng.

`outcome` ghi điều thực sự xảy ra với request, tách khỏi route đã chọn (ADP-PD-001). Có thời gian đo không có nghĩa là đã chạy: chỉ `retrieved` (pool đi qua `RerankDocuments`) mới là một lượt E2/E3 hoàn chỉnh, và chỉ khi đó `executed=true`.

| `outcome` | Ý nghĩa |
|---|---|
| `retrieved` | Pool được dựng và đi qua stage rerank (FAST bỏ qua reranker, QUALITY gọi reranker) |
| `retrieval_empty` | Retrieval chạy nhưng không khớp gì; kết quả "không tìm thấy" hợp lệ, vẫn tính trong mẫu số |
| `answer_cache` | Trả từ answer cache, không retrieval |
| `memory_tree` | Memory Tree trả lời trước, không dùng pool hybrid |
| `not_run` | Dừng trước retrieval (lỗi, huỷ, scope) |

`fallback_reason` tách quyết định khỏi điều thực sự xảy ra, để cache hit, pool rỗng hay lỗi reranker không bao giờ bị đếm là FAST:

| Tình huống | `selected_route` | `fallback_reason` |
|---|---|---|
| FAST chạy đúng | FAST | `null` |
| QUALITY rerank thành công | QUALITY | `null` |
| Reranker timeout / trả fallback | QUALITY | `reranker_error_or_timeout` |
| Reranker ném lỗi | QUALITY | `reranker_exception` |
| Reranker là identity / không tải được | QUALITY | `reranker_unavailable` |
| Trả từ answer cache | giữ quyết định | `answer_cache_hit` |
| Pool rỗng (không khớp) | giữ quyết định | `retrieval_empty` |
| Memory Tree trả lời trước | giữ quyết định | `memory_tree_short_circuit` |
| Dừng trước retrieval | giữ quyết định | `retrieval_not_run` |

`/api/config/status` có thêm `adaptive_retrieval.enabled` và `policy_version` (chỉ cờ và tên, không bí mật).

## 5. Kiểm thử trong PR này

- `BE/tests/test_adaptive_profile_policy.py`: luật FAST/QUALITY, quyết định không phụ thuộc kích thước scope, lỗi phân loại → QUALITY, tất định, bảng `fallback_reason`, trace không chứa văn bản.
- `BE/tests/test_adaptive_retrieval_graph.py` (graph thật, provider giả): cờ tắt = graph cũ; thiếu rerank thì không bật; FAST không gọi reranker trên cùng pool; QUALITY rerank; reranker lỗi/timeout là QUALITY + fallback; FAST bỏ qua answer cache; cache hit QUALITY không tính là FAST; trace không vào cache; cache tách theo người dùng; gate bật vẫn định tuyến đúng.

Phần còn thiếu thuộc ADP-02 (DOT Anh): concurrent thật, auth bật với nhiều người dùng và tài liệu, rollback cờ, regression toàn bộ.

## 6. Hợp đồng benchmark cho ADP-03

- Arm A = Fixed E2, arm B = Fixed E3, arm C = Adaptive, cùng input khóa, runner, scorer `unique-credit-original-ranks-v2`, K=6, CPU và phiên chạy của #349.
- Arm C gọi `choose_profile(question, source_count=None)` từ đúng file ở commit của PR này; ghi SHA-256 file đó vào `benchmark_manifest.json`. QUALITY → rerank pool E2 bằng reranker E3; FAST → giữ thứ tự E2. Chạy C như một arm riêng để đo latency thật; ghép từ dòng E2/E3 từng câu chỉ dùng để đối chiếu.
- Chỉ xem 78 câu dev khi chỉnh luật. Nếu đổi luật thì tăng `POLICY_VERSION`, commit, rồi khóa SHA trước khi chạy 150 câu test.
- Giữ đủ mọi câu trong mẫu số của cả ba arm, kể cả câu không khớp, lỗi hay fallback; ghi số câu theo từng `outcome` thay vì bỏ câu. Không câu nào bị loại âm thầm.
- So latency giữa ba arm với **cùng chính sách cache**: chạy benchmark không có answer cache (runner #349 không dùng answer cache). Ảnh hưởng của answer cache trong production (QUALITY đọc cache khi gate tắt, FAST không) báo riêng, không trộn vào so sánh E2/E3/Adaptive.
- 150 câu test đã được dùng ở #349 nên kết quả là **exploratory, AI-labelled, không blind, 0 người duyệt**, không phải R7 chính thức.
- Số liệu offline BGE của #349 không so với cấu hình production (FPT `Vietnamese_Embedding`, rerank FPT).
