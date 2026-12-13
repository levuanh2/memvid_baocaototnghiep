# 08 — Ma trận runtime production

- **SHA audit:** `dd3427e120c80552851236fbe23e99a039761371` (= `origin/main`, cũng là bản đang chạy: `deployments.log` ghi `dd3427e1` lúc 2026-12-10T20:07Z)
- **Ngày:** 2026-12-11 · **Tác giả:** Claude (đọc read-only trên EC2, container `memvid_backend`)
- **Cách đọc:**
  - `docker exec printenv <TÊN>` cho từng cờ có tên cụ thể.
  - Đọc thêm **giá trị hiệu lực**: chạy chính `shared.env_loader.load_project_env()` trong một tiến trình Python riêng bên trong container, rồi so trước/sau. Lý do (review Codex): loader `setdefault` 4 cờ `USE_LC_*` trong tiến trình app, nên `printenv` không thấy. Kết quả: loader chỉ đổi đúng 4 cờ đó; trong container không có tệp `.env` nào.
  - Không dump `.env`, không in giá trị bí mật (chỉ in *tên* của biến chứa khoá). Không restart, không đổi cờ.

## 1. Thang trạng thái

| Trạng thái | Nghĩa trong tài liệu này |
|---|---|
| IMPLEMENTED | Có mã nguồn ở SHA trên |
| CONFIGURED | Có cờ/biến cấu hình điều khiển nó |
| ENABLED | Giá trị cờ *trên production* (đặt tường minh hoặc mặc định trong mã) làm nó được nối vào đường chạy |
| EXECUTED | Có bằng chứng nó *đã chạy* trên một request thật |
| TESTED | Có test trong `BE/tests/` gọi tới nó |
| PRODUCTION VERIFIED | ENABLED + EXECUTED trên production, có bằng chứng |
| UNKNOWN | Không đủ bằng chứng |

**Phát hiện then chốt về EXECUTED:** bảng `node_logs` (`LOG_DB_PATH=/app/memory/logs.sqlite`, giữ 7 ngày — `BE/app/graphs/logger.py` hàm `cleanup_old_node_logs`) có **0 dòng**. Nghĩa là không có truy vấn chat nào trong 7 ngày qua, hoặc node log không được ghi. Vì vậy **không thành phần nào đạt PRODUCTION VERIFIED** ở vòng này. Cột EXECUTED bên dưới là UNKNOWN cho mọi node của query graph. Cách kiểm chứng ở §5.

## 2. Cờ đọc được trên production

| Cờ | Prod | Mặc định trong mã | Nguồn mặc định |
|---|---|---|---|
| `CRAG_ENABLED` | **0** | 1 | `BE/shared/config.py:205` |
| `NLI_ENABLED` | **0** | 1 | `BE/shared/config.py:219` |
| `HITL_ENABLED` | **0** | 1 | `BE/shared/config.py:210` |
| `RERANK_ENABLED` | **1** | 1 | `BE/shared/config.py:212` |
| `RERANK_BACKEND` | **fpt** | cross_encoder | `BE/shared/config.py:213` |
| `FPT_AI_RERANK_MODEL` | bge-reranker-v2-m3 | — | env |
| `RERANK_CANDIDATE_K` | (không đặt) → 20 | 20 | `BE/shared/config.py:216` |
| `RERANK_TOP_N` | (không đặt) → 0 → dùng `HYBRID_TOP_K` | 0 | `BE/shared/config.py:217`, `query_graph.py:153` |
| `RERANK_TIMEOUT_SEC` | (không đặt) → 10 | 10 | `BE/shared/config.py:218` |
| `HYBRID_TOP_K` | **6** | 4 | `query_graph.py:126` |
| `SUPERVISOR_ENABLED` | (không đặt) → **0** | 0 | `BE/shared/config.py:209` |
| `USE_LC_ENSEMBLE` | không có trong env container; **loader đặt = 1** trong tiến trình app | 1 | `BE/shared/env_loader.py:52-61`, `query_graph.py:132` |
| `USE_LC_QA_CHAIN` | như trên, **= 1** | 1 | `env_loader.py:52-61`, `query_graph.py:133` |
| `USE_LC_INGEST` | như trên, **= 1** | 1 | `env_loader.py:52-61`, `ingest_graph.py:59` |
| `USE_LC_VECTOR_STORE` | như trên, **= 1** (không phải 0: fallback `0` ở `store.py:79` chỉ áp dụng khi loader không chạy) | 1 | `env_loader.py:52-61`, `BE/app/domains/vectorstore/store.py:79` |
| `LATE_CHUNKING` | **0** | 1 | `BE/shared/config.py:195` |
| `EVAL_ENABLED` | (không đặt) → false | false | `query_graph.py:124` |
| `SEMANTIC_CACHE_ENABLED` / `RETRIEVAL_CACHE_ENABLED` | (không đặt) → 1 | 1 | `BE/app/domains/cache/llm_cache.py:60-61` |
| `REDIS_URL` | **khai báo nhưng rỗng**; không có container Redis | — | `BE/app/clients/redis_client.py:37` |
| `CACHE_ENABLED` | (không đặt) → 1 | 1 | `BE/app/clients/redis_client.py:35` |
| `SKIP_MODEL_LOAD` | không đặt | — | `BE/shared/config.py:194` |
| `EMBEDDING_MODEL_NAME` | không đặt → nhãn `all-MiniLM-L6-v2` | — | `BE/shared/config.py:30` |
| `FPT_AI_EMBEDDING_MODEL` | Vietnamese_Embedding (1024 chiều) | — | env; chọn ở `BE/app/clients/llm_factory.py:1079-1083` |
| `FPT_AI_CHAT_MODEL` | gpt-oss-120b | — | env |
| `GEMINI_CHAT_MODEL` | gemini-2.5-flash | — | env. **Dự phòng có giới hạn** (review Codex): `get_llm()` dùng cho GenerateAnswer và viết lại hội thoại chỉ chuyển provider khi *dựng* model hỏng; lỗi lúc `.invoke()/.stream()` **không** chuyển sang Gemini (`llm_factory.py:818-873`). `ask_ai()` dùng cho Memory Tree thì có thử provider kế tiếp lúc gọi (`llm_factory.py:1388-1438`) |
| Provider đang hoạt động | `['fpt', 'gemini']` | — | log khởi động, `llm_factory.py:79` |
| `AI_TIMEOUT_SEC` | 110 | 180 | `query_graph.py:123` |
| `MEMORY_TREE_TIMEOUT_SEC` | (không đặt) → **15** | 15 | `query_graph.py:139` |
| `CTX_MAX_CHUNKS` / `MAX_CONTEXT_CHARS` | (không đặt) → 18 / 5000 | — | `query_graph.py:582-583` |
| `INCLUDE_CHUNK_SOURCE_TAGS` | (không đặt) → 0 | 0 | `query_graph.py:135` |
| `QUERY_MAX_CONCURRENT` | (không đặt) → 4 | 4 | `BE/app/main.py:334` |
| `QUERY_JOB_TIMEOUT_SEC` | (không đặt) → 300 (chỉ log, không cắt) | 300 | `BE/app/main.py:333`, `main.py:5063-5064` |
| `AUTH_PROTECT_APP_APIS` | **true** | false | `BE/app/main.py:1250` |
| `CONVERSATION_CONTEXT_ENABLED` | **true** | 0 | `BE/shared/config.py:211` |
| `LLM_MAX_TOKENS` | 8192 | 8192 | `BE/shared/config.py:196` |
| Gunicorn | `-w 1 -k gthread --threads 4`, `GUNICORN_TIMEOUT=120` | — | `docker inspect` |
| `CHUNK_SIZE` / `CHUNK_OVERLAP` / `CHUNK_STRATEGY` | không đặt → 1200 / 180 / markdown_header (settings); `document_loader.py:296-297` có mặc định riêng 500/50 | — | xem 03 |

## 3. Dữ liệu index trên đĩa (chỉ đếm, không đọc nội dung)

| Tệp | Hình dạng |
|---|---|
| `/app/index/index.faiss` | `IndexFlatL2`, d=1024, **ntotal=459** |
| `/app/index/index.json` | **460** entry; trường mỗi entry: `source_stem`, `text`, `timestamp` (không có heading, trang, document_id); 118 nguồn khác nhau |
| `/app/memory/memory_index.faiss` | `IndexFlatL2`, d=1024, ntotal=232 (104 node `document` + 128 node `section`) |
| `/app/memory/memory_index.json` | `embedding_model_name="sentence-transformers/all-MiniLM-L6-v2"` nhưng `dim=1024` → **nhãn sai**, vector thật là FPT |
| `/app/memory/memory_trees.json` | 104 cây, tất cả `completed` |
| Ngày sửa cuối của index | 2026-11-02 |

Lệch 460 với 459 và 118 nguồn với 104 cây được giao cho 03 (Codex) điều tra.

> **Correction (2026-12-12): IDX-06 is WITHDRAWN.** Owner decision in the Round 3 brief: do not rebuild the index. Round 2 (`round2/INDEX-INTEGRITY.md`) found that the "**460** entry" count in the `index.json` row above and the "460 vs 459" mismatch in this line were a counting error: `index.json` has 460 top-level keys = 459 numeric chunk ids + `__meta__` (`__meta__.num_chunks = 459`, ids 0–458 contiguous), and FAISS has 459 vectors, so the chunk index is consistent. The proposed repair of production index entries/vectors is not to be done. RET-01 scoped retrieval was fixed without a rebuild: see `round3/SCOPED-RETRIEVAL-BENCHMARK.md`. The 118 sources vs 104 trees difference in this line is not covered by this note. The original text is kept unchanged above as history.

## 4. Ma trận thành phần

Viết tắt: I = IMPLEMENTED, C = CONFIGURED, E = ENABLED, X = EXECUTED, T = TESTED, PV = PRODUCTION VERIFIED. "?" = UNKNOWN.

| Thành phần | I | C | E (prod) | X (prod) | T | PV | Bằng chứng |
|---|---|---|---|---|---|---|---|
| CheckSources | ✓ | — | ✓ luôn nối | ? | ✓ | ? | `query_graph.py:175`, `:1063` |
| L1 exact answer cache (in-process) | ✓ | `QUERY_CACHE_MAX_SIZE`, `CACHE_TTL_SEC` | ✓ | ? | ✓ | ? | `main.py:302-417` |
| L2 semantic cache (Redis) | ✓ | ✓ | **✗ (Redis vắng)** | ✗ | ✓ | — | `llm_cache.py:426`, `redis_client.py:40-50` |
| Retrieval cache (Redis) | ✓ | ✓ | **✗ (Redis vắng)** | ✗ | ✓ | — | `llm_cache.py:652-671` |
| Single-flight (Redis) | ✓ | — | ✗ trên Redis; fail-open | ? | ✓ | — | `main.py:4852-4855` |
| Conversation rewrite (standalone question) | ✓ | `CONVERSATION_CONTEXT_ENABLED` | ✓ | ? | ✓ | ? | `main.py:4939-4956`, `conversation/rewrite.py:101` |
| Supervisor (keyword routing) | ✓ | ✓ | **✗** | ✗ | ✓ | — | `query_graph.py:939-953`, `:1077` |
| Memory Tree retrieval + trả lời trực tiếp | ✓ | `use_memory_tree` (request) | **✓ — FE không gửi cờ nên mặc định True** | ? | ✓ | ? | `main.py:4720`, `query_graph.py:254-296`, `memory/tree.py:965` |
| BM25 | ✓ | — | ✓ (qua ensemble) | ? | ✓ | ? | `retrieval/hybrid.py`, `ensemble_retriever.py:29` |
| FAISS dense (FPT embedding) | ✓ | — | ✓ | ? | ✓ | ? | `ensemble_retriever.py:31`, `llm_factory.py:1079` |
| LangChain EnsembleRetriever (weighted RRF) | ✓ | `USE_LC_ENSEMBLE` | ✓ | ? | ✓ | ? | `ensemble_retriever.py:67`, `query_graph.py:323` |
| RRF thủ công (`retriever.retrieve`) | ✓ | `USE_LC_ENSEMBLE=0` | ✗ | ✗ | ✓ | — | `query_graph.py:333` |
| Rerank FPT (bge-reranker-v2-m3) | ✓ | ✓ | ✓ | ? | ✓ | ? | `query_graph.py:399-502` |
| Rerank cross-encoder local | ✓ | `RERANK_BACKEND` | ✗ | ✗ | ✓ | — | `retrieval/rerank.py` |
| NLI contradiction | ✓ | ✓ | **✗** | ✗ | ✓ | — | `query_graph.py:504-574` |
| CRAG grade/rewrite/fallback | ✓ | ✓ | **✗** | ✗ | ✓ | — | `query_graph.py:825-936` |
| ContextBuilder | ✓ | `CTX_MAX_*` | ✓ | ? | ✓ | ? | `query_graph.py:576-599` |
| GenerateAnswer (LC QA chain, stream) | ✓ | `USE_LC_QA_CHAIN`, `QUERY_STREAM_TOKENS` | ✓ | ? | ✓ | ? | `query_graph.py:605-726` |
| Evaluate / FeedbackLoop | ✓ (heuristic rỗng/không rỗng) | `EVAL_ENABLED` | node **được nối**, logic **tắt** (nhánh no-op) | ? | ✓ | — | `query_graph.py:728-762`, `:1159-1169` |
| HITL ReviewGate + checkpoint | ✓ | ✓ | **✗** | ✗ | ✓ | — | `query_graph.py:956-987`, `hitl.py` |
| Checkpointer SQLite | ✓ | — | ✓ (vẫn dựng khi HITL tắt) | ? | ✓ | ? | `query_graph.py:1024-1031`; `/app/memory/checkpoints.sqlite` 309 MB |
| Evidence/citation đính kèm (`_attach_evidence`) | ✓ | — | ✓ | ? | ✓ | ? | `main.py:1996-2037` |
| Late Chunking | ✓ | ✓ | **✗** | ✗ | ✓ | — | `llm_factory.py:883-886` |
| Owner scoping nguồn (Phase C) | ✓ | `AUTH_PROTECT_APP_APIS` | ✓ | ? | ✓ | ? | `main.py:1588-1614` |
| Cache scope theo user (Phase E) | ✓ | cùng cờ | ✓ | ? | ✓ | ? | `main.py:4769` |
| Usage reservation/accounting | ✓ | — | ✓ | ? | ✓ | ? | `main.py:4770-4792` |
| Huỷ ở ranh giới node | ✓ | — | ✓ | ? | ✓ | ? | `query_graph.py:1036-1061` |

## 5. Đường chạy hiệu lực trên production (suy ra từ cờ + mã)

```
POST /query (main.py:4707)
  auth (AUTH_PROTECT_APP_APIS=true) -> owner-scope nguồn -> quota reservation -> thread
  [nếu có lịch sử cùng phạm vi] LLM rewrite câu follow-up -> standalone_question
  LangGraph:
  CheckSources -> CacheLookup (L1 exact; L2 Redis no-op)
    -> RetrieveMemory (use_memory_tree=True mặc định)
         hit  -> trả lời luôn bằng LLM từ node tóm tắt -> Finalize      (đường A)
         miss/timeout 15 s/locate -> tiếp
    -> RetrieveFAISS (Ensemble BM25 + FAISS FPT, top_k=20)
    -> RerankDocuments (FPT, top_n=6, timeout 10 s)
    -> ContextBuilder (<=18 chunk, <=5000 ký tự)
    -> GenerateAnswer (gpt-oss-120b qua FPT; Gemini chỉ khi dựng model FPT hỏng; stream token)
    -> Evaluate (no-op) -> FeedbackLoop (no-op) -> Finalize          (đường B)
```

NLI, CRAG, Supervisor và HITL **không có trong graph production**: các node này chỉ được nối vào khi cờ bật (`query_graph.py:1087-1152`). Bảng ablation E4–E7 trong `docs/KET_QUA_THUC_NGHIEM.md` vì vậy mô tả một cấu hình **khác** với production.

## 6. Unknowns và cách đóng

| Unknown | Cách kiểm chứng (không ghi dữ liệu người dùng) | Ai |
|---|---|---|
| Node nào thực sự chạy, tỷ lệ đường A so với B | Owner đăng nhập tài khoản thử, hỏi 3 câu (tổng quan / sự kiện / "ở đâu") trên tài liệu của chính mình; sau đó Claude đếm `node_logs` theo `node, status` (chỉ đếm) | Owner + Claude |
| Memory Tree có hay timeout 15 s không (LLM gpt-oss-120b thường > 15 s) | Cùng phép trên; đếm `RetrieveMemory status=timeout` | Owner + Claude |
| `node_logs` rỗng do không có traffic hay do ghi hỏng | Một truy vấn thử như trên rồi đếm dòng | Owner + Claude |

**Acceptance criteria để đổi một dòng thành PV:** có ít nhất một dòng `node_logs` của node đó với `status=ok` trên production, sinh ra từ một job của tài khoản thử, sau ngày deploy `dd3427e1`.
