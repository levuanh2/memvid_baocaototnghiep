# 02 — Kiểm kê RAG hiện tại

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371` · **Ngày:** 2026-12-11 · **Tác giả:** Claude
- Trạng thái runtime lấy từ [08](08-PRODUCTION-RUNTIME-MATRIX.md). Chi tiết indexing/retrieval/post-retrieval ở [03](03-INDEXING-AUDIT.md), [05](05-RETRIEVAL-AUDIT.md), [06](06-POST-RETRIEVAL-AUDIT.md) (Codex).

## 1. Entrypoint RAG

| Entrypoint | File:dòng | Vai trò |
|---|---|---|
| `POST /query` | `BE/app/main.py:4707` | Tạo job, chạy graph trong `threading.Thread` daemon, trả 202 + `job_id` |
| `GET /query-status/<job_id>` | `BE/app/main.py:5082` | FE poll kết quả; owner guard theo `user_id` của job |
| `GET /query-stream/<job_id>` | `BE/app/main.py:5206` | SSE token stream (`append_token` ở `query_graph.py:663-683`); giới hạn bởi `_sse_slots` (`main.py:331`) |
| `POST /query-resume/<job_id>` | `BE/app/main.py:5117` | Resume HITL bằng `Command(resume=...)`; chỉ có tác dụng khi `HITL_ENABLED` |
| Composition root | `BE/app/main.py:1925`, `BE/app/wiring.py:82` | Inject `retriever`, `query_with_memory_tree`, cache helpers vào `build_query_graph` |
| Ingest | `BE/app/graphs/ingest_graph.py` | Xem [03](03-INDEXING-AUDIT.md) |
| Evaluation | `BE/evaluation/runner.py:25`, `adapters.py:124` | **Pipeline riêng**, không gọi LangGraph — xem §4 |

Không có hàng đợi riêng cho query: job chạy trong thread của chính worker Gunicorn (`main.py:5071-5076`), chặn bởi `_query_semaphore` (`QUERY_MAX_CONCURRENT=4`, `main.py:335`). Trạng thái job song song ở RAM (`query_jobs`) và SQLite (`jobs_store`).

## 2. Call graph từ HTTP tới câu trả lời

```
POST /query  main.py:4707
├─ _require_app_user()                        main.py:1264   (fail-closed khi cờ bật)
├─ _resolve_owned_query_sources()             main.py:1588   (rỗng → mọi nguồn của user; lạ → 403)
├─ _rate_limit_check / _query_semaphore       main.py:4746-4753
├─ _reserve_usage_context()                   main.py:4778   (quota, idempotency key)
└─ thread process_query_job                   main.py:4820
   ├─ _single_flight_try()                    main.py:4853   (Redis; prod: no-op fail-open)
   ├─ sessions_store.get_history(user)        main.py:4907
   ├─ build_recent_conversation_context()     main.py:4923   (lọc theo phạm vi nguồn)
   ├─ rewrite_followup_question()  [LLM]      main.py:4943, conversation/rewrite.py:101
   ├─ _langgraph_invoke(QUERY_GRAPH, thread_id=jid)  main.py:5003
   │   └─ build_query_graph()                 query_graph.py:76
   │      CheckSources → CacheLookup → RetrieveMemory → RetrieveFAISS
   │      → [RerankDocuments] → [VerifyContext] → [GradeDocuments ⇄ RewriteQuery | CRAGFallback]
   │      → ContextBuilder → GenerateAnswer → Evaluate → FeedbackLoop → [ReviewGate] → Finalize
   ├─ _detect_query_interrupt()               main.py:5004   (HITL pause)
   ├─ commit/finish usage                     main.py:5008-5023
   └─ _finalize_query_job()                   main.py:2089
      ├─ _attach_evidence()                   main.py:1996   (sources + chunks cho khung "Bằng chứng")
      └─ lưu sessions_store + conversation store
```

Topology được dựng có điều kiện tại thời điểm build (`query_graph.py:1084-1152`): node chỉ được nối khi cờ bật. Mọi node được bọc bởi `_boc_huy` để đọc cờ huỷ ở ranh giới node (`query_graph.py:1036-1061`).

## 3. Bảng thành phần

| Thành phần | File:dòng | Input → Output | Cờ (prod) | Model/provider | Timeout | Retry | Cache | Fallback / lỗi | Test |
|---|---|---|---|---|---|---|---|---|---|
| CheckSources | `query_graph.py:175` | nguồn đã chọn → lỗi 400 nếu nguồn `error`, cờ `processing_message` | luôn | — | — | — | — | lỗi → ErrorHandler | `tests/test_query.py` |
| CacheLookup | `query_graph.py:202` | `q`, nguồn, `use_memory_tree`, filter, `cache_scope` → payload hit | luôn | L2 judge LLM (khi Redis có) | judge 15 s | — | L1 RAM + L2 Redis | lỗi → coi như miss (`:246-252`) | `tests/test_llm_cache.py`, `test_cache_ownership.py` |
| Conversation rewrite | `conversation/rewrite.py:101` | câu hỏi + lượt gần → `standalone_question`, `confidence` | ON | LLM `feature=extract` | **không có timeout riêng** | — | — | lỗi/parse → giữ câu gốc | `tests/test_conversation_*.py` |
| RetrieveMemory | `query_graph.py:254` → `memory/tree.py:965` | **`state["q"]` (câu gốc, không phải standalone)** → câu trả lời hoàn chỉnh | ON (mặc định request) | FPT embedding + LLM trả lời | 15 s **bọc cả lời gọi LLM** | — | — | timeout/lỗi → đi tiếp RetrieveFAISS | `test_memory_tree_parallel.py`, `test_memory_rebuild_ownership.py` |
| RetrieveFAISS | `query_graph.py:298` | standalone/rewritten q → `RetrievedChunk[]` (top 20) | ON | Ensemble BM25 + FAISS FPT | — | — | retrieval cache Redis (prod no-op) | rỗng → "Không tìm thấy…" kết thúc; lỗi → ErrorHandler có mã | `test_retrieval_*.py` |
| RerankDocuments | `query_graph.py:399` | 20 chunk → 6 chunk + `rerank_scores` | ON, fpt | FPT bge-reranker-v2-m3 | 10 s | — | — | timeout/lỗi → giữ thứ tự cắt top 6, `rerank_status=fallback` | `test_rerank*.py` |
| VerifyContext (NLI) | `query_graph.py:504` | chunk → loại chunk mâu thuẫn hạng thấp | **OFF** | mDeBERTa/MiniLM local | 90 s | — | — | giữ nguyên | `test_nli*.py` |
| GradeDocuments/RewriteQuery/CRAGFallback | `query_graph.py:825-936` | chunk → `correct/ambiguous/wrong`, viết lại ≤ 2 lần | **OFF** | lexical/rerank score; LLM rewrite | `AI_TIMEOUT` | ≤ 2 vòng | — | grader lỗi → `correct` nếu có chunk | `BE/tests/test_crag_graph.py`, `test_crag_config.py` |
| ContextBuilder | `query_graph.py:576` | chunk → chuỗi ≤ 18 chunk/5000 ký tự | luôn | — | — | — | — | lỗi → ErrorHandler | `test_query.py` |
| GenerateAnswer | `query_graph.py:605` | câu gốc + context (+ history nếu không cache) → answer | luôn | gpt-oss-120b (FPT); Gemini chỉ khi *dựng* model FPT hỏng, lỗi lúc gọi không chuyển provider (`llm_factory.py:818-873`) | `AI_TIMEOUT_SEC=110` | stream lỗi → invoke; rỗng → invoke lại | — | rỗng → thông điệp chẩn đoán, `gen_fallback` chặn ghi cache | `test_query*.py` |
| Evaluate/FeedbackLoop | `query_graph.py:728-762` | answer → điểm 0.2/0.9 (rỗng/không rỗng) | **OFF** | — | — | ≤ 2 | — | — | `test_query.py` |
| ReviewGate | `query_graph.py:956` | answer → interrupt chờ người duyệt | **OFF** | — | — | — | không ghi cache khi reject | resume qua `/query-resume` | `test_query_resume_endpoint.py`, `test_hitl*.py` |
| Finalize | `query_graph.py:764` | payload → ghi cache (trừ rỗng / `gen_fallback` / CRAG fallback / reject). **Lưu ý:** câu "Không tìm thấy" khi retrieval rỗng (`:356-359`) *không rỗng*, nên **vẫn bị cache** (GEN-05) | luôn | — | — | — | ghi L1 (+L2) | lỗi ghi → nuốt, đếm metric | `test_llm_cache.py` |
| ErrorHandler | `query_graph.py:800` | lỗi → thông điệp theo mã | luôn | — | — | — | — | — | `test_query.py` |
| Supervisor | `query_graph.py:939` | keyword → `route`, tắt memory tree nếu "retrieval" | **OFF** | — | — | — | — | — | `test_supervisor_graph.py` |
| Source authorization (route) | `main.py:1264-1276`, `:1588-1614` | token + nguồn yêu cầu → stem sở hữu / 401 / 403 / sentinel | `AUTH_PROTECT_APP_APIS=true` | — | — | — | — | fail-closed | `test_query_ownership.py`, `test_retrieval_filter.py` |
| Usage accounting | `main.py:4770-4792`, `:5008-5052` | user + idempotency key → reservation → commit/release | luôn khi có user | — | lease | idempotent | cache hit commit 0 token | quota → lỗi có cấu trúc; lỗi → release/failed | `test_usage_metering.py` |
| Retrieval cache (Redis) | `llm_cache.py:652-715` | query, nguồn, K, filter, scope, index_version → `RetrievedChunk[]` | **không hoạt động (Redis vắng)** | — | — | — | TTL 3600 s | lỗi → miss | `test_retrieval_hotpath_cache.py` |
| Single-flight | `main.py:4852-4870` | job tương đương cùng scope → follower đọc kết quả leader | Redis vắng → fail-open | — | — | — | dùng cache answer | lỗi → chạy như thường | `test_single_flight.py`, `test_cache_ownership.py` |

## 4. Phát hiện cấp kiểm kê

| ID | Phát hiện | Ưu tiên | Bằng chứng | Đề xuất | Kiểm chứng | Acceptance |
|---|---|---|---|---|---|---|
| INV-01 | Đường **được thử đầu tiên** trên production là **Memory Tree trả lời trực tiếp**. Đây là cấu hình; tỷ lệ trúng thực tế chưa đo (review Codex: không gọi là "đường chính" khi chưa đo). FE không gửi `use_memory_tree`, backend mặc định `True`. Memory Tree trả lời bất cứ khi nào tìm được node của nguồn được phép, **không có ngưỡng liên quan**. Hybrid + rerank chạy khi một trong các điều kiện sau xảy ra: Memory Tree trả `None` (không node, không evidence), câu hỏi loại `locate`, có filter `category`/`language`, lỗi, quá 15 s, hoặc tắt tường minh | P0 (đúng đắn của mô tả hệ thống và chất lượng) | `main.py:4720`; FE không có chuỗi `use_memory_tree` trong `FE/src`; `query_graph.py:283-289`; `memory/tree.py:1105-1116` (không so ngưỡng) | Round 2: thêm ngưỡng điểm và đưa quyết định "Memory Tree hay retrieval" thành một router có trace; trước mắt ghi rõ trong báo cáo luận văn | Truy vấn thử trên prod (08 §6), đếm `runtime_path` | Tỷ lệ đường A/B đo được; mọi bảng kết quả ghi đường chạy |
| INV-02 | Memory Tree tìm bằng `state["q"]` (câu gốc), bỏ qua `standalone_question` mà lớp hội thoại vừa tốn một lời gọi LLM để tạo | P1 | `query_graph.py:268-269` so với `:308-312` | Truyền câu standalone cho Memory Tree; giữ câu gốc cho sinh câu trả lời | Unit test với câu follow-up "nó là gì" | Memory Tree nhận câu đã viết lại |
| INV-03 | Câu trả lời từ Memory Tree **không có khung bằng chứng hiển thị**. Payload có `evidence_chunk_ids` nhưng không có `sources`/`chunks`, state không có `retrieved_chunks`, nên `_attach_evidence` không thêm gì | P1 | `memory/tree.py:1195-1200`; `query_graph.py:287-289`; `main.py:2005-2037`; FE đọc `evidence.chunks/sources` ở `SidebarRight.jsx:879,887` | Xuất `chunks` từ `evidence_chunk_ids` (đã có `export_answer_path` trong `evaluation/provenance.py`) | Test graph: memory hit → payload có `chunks` | Mọi đường trả lời có bằng chứng hoặc ghi rõ "không có bằng chứng" |
| INV-04 | Timeout 15 s của Memory Tree bọc **cả lời gọi LLM sinh câu trả lời**. Khi quá hạn, thread vẫn chạy (lãng phí đã xác nhận), rồi đường B gọi LLM lần nữa. Token muộn có bị tính vào usage của người dùng hay không: **chưa chứng minh** | P1 (chi phí, độ trễ) | `query_graph.py:266-281`; `run_with_timeout` không giết được thread (`query_graph.py:52-74`); `memory/tree.py:1187-1193` | Tách "chọn node" (có timeout ngắn) khỏi "sinh câu trả lời" (dùng `AI_TIMEOUT`) | Đếm `RetrieveMemory status=timeout` trên prod; test giả lập LLM chậm | Không có hai lời gọi sinh câu trả lời cho một truy vấn |
| INV-05 | Pipeline đánh giá (`EvaluationPipeline`) là **bản viết lại** của graph, không chạy `build_query_graph`. Số đo của harness không tự động phản ánh topology production | P1 | `evaluation/adapters.py:124-212` so với `query_graph.py:1035-1183` | Round 2: harness gọi graph thật qua adapter, hoặc test parity giữa hai đường | Test parity: cùng input, cùng `final_evidence_ids` | Có test parity xanh trong CI |
| INV-06 | `Retriever` Protocol hẹp hơn thứ graph thực sự gọi (`category`, `language`, `retrieve_bm25_only`, `retrieve_faiss_only`) | P2 | `shared/interfaces/retriever.py:25-33`; `query_graph.py:91-93,324-339`; `ensemble_retriever.py:29-31` | Xem [12](12-MODULE-CONTRACTS.md) | `isinstance` + mypy Protocol check | Protocol phủ đủ lời gọi thật |

## 5. Verified / Inferences / Unknowns

- **Verified (mã + EC2):** cờ và topology ở 08 §2–§5; mặc định `use_memory_tree=True`; Redis vắng.
- **Inferences:** INV-01 đến INV-04 suy ra từ mã ở đúng SHA đang chạy; chưa có trace production vì `node_logs` rỗng.
- **Unknowns:** tỷ lệ đường A/B thực tế; độ trễ thật của Memory Tree với gpt-oss-120b.
