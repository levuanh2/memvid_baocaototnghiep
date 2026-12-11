# Tổng quan Nghiên cứu & Kiểm toán Kiến trúc Modular RAG cho StudyMap (Round 1)

- **Branch kiểm toán**: `research/modular-rag-round1`
- **Commit SHA mục tiêu**: `dd3427e120c80552851236fbe23e99a039761371` (`= origin/main`)
- **Ngày lập**: `2026-12-11`
- **Tác giả kiểm toán**: `agy (Gemini)`
- **Bối cảnh mục tiêu (StudyMap)**: Hệ thống hỏi đáp và hỗ trợ học tập trên tài liệu học thuật/cá nhân tiếng Việt (kèm tài liệu song ngữ/Anh), dữ liệu riêng tư theo từng người dùng, triển khai backend trên EC2 (tránh nạp nặng cross-encoder/NLI local vào RAM; production dùng API FPT `Vietnamese_Embedding` / `bge-reranker-v2-m3` / `gpt-oss-120b` và Gemini dự phòng theo `08-PRODUCTION-RUNTIME-MATRIX.md`).

> **Thang trạng thái bằng chứng (bắt buộc không trộn lẫn)**:
> - `IMPLEMENTED`: Mã nguồn tồn tại trong repository tại commit `dd3427e`.
> - `CONFIGURED`: Tham số hoặc feature flag được khai báo trong cấu hình mặc định/env (`BE/shared/config.py`, `os.getenv`) hoặc trên production.
> - `ENABLED`: Đang **bật hiệu dụng trên PRODUCTION** theo `08-PRODUCTION-RUNTIME-MATRIX.md` §2 (chỉ dùng mặc định mã khi biến không đặt ở production). Khi mặc định mã và production khác nhau, ghi rõ: `ENABLED theo mặc định mã; production: TẮT (08)`.
> - `EXECUTED`: Đã quan sát luồng chạy thực sự trên dữ liệu/môi trường thử (`08` ghi `node_logs` có 0 dòng trong 7 ngày -> `UNKNOWN` trên production).
> - `TESTED`: Đã chạy kiểm thử tự động và quan sát kết quả pass/fail (`BE/tests/`).
> - `PRODUCTION VERIFIED`: `ENABLED` + `EXECUTED` trên môi trường production với bằng chứng trực tiếp.
> - `UNKNOWN`: Chưa được kiểm chứng trong phạm vi audit này (ví dụ: dung lượng RAM host EC2 thực tế, hoặc luồng chạy thực trên production khi log 7 ngày rỗng).

---

## 1. Bức tranh Bằng chứng về Hệ thống StudyMap (Tách Bạch Verified Facts / Inferences / Unknowns)

### 1.1. Verified Facts (Sự thật đã xác minh trực tiếp từ mã nguồn SHA `dd3427e`)

1. **Điều phối LangGraph (`IMPLEMENTED`)**: Backend StudyMap khởi tạo 4 đồ thị LangGraph (`ingest`, `query`, `mindmap`, `summary`) qua `BE/app/wiring.py:1-100`. Luồng hỏi đáp chính được xây dựng tại `BE/app/graphs/query_graph.py` gồm các nút: `Supervisor` (tùy chọn) -> `CheckSources` -> `CacheLookup` -> `RetrieveMemory` -> `RetrieveFAISS` -> `[RerankDocuments]` -> `[VerifyContext]` -> `[GradeDocuments -> RewriteQuery/CRAGFallback]` -> `ContextBuilder` -> `GenerateAnswer` -> `Evaluate` -> `FeedbackLoop` -> `[ReviewGate]` -> `Finalize`.
2. **Mô hình Embedding, Chunking & Late Chunking (`IMPLEMENTED`, `CONFIGURED`, phân tách `default mã` vs `production` per `08`)**:
   - **Embedding**: Mặc định mã là `DEFAULT_EMBEDDING_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"` (`BE/shared/config.py:30`, 384d, tiếng Anh). Tuy nhiên trên **production (`08` §2)**, hệ thống **`ENABLED` nhánh FPT từ xa**: `FPT_AI_EMBEDDING_MODEL="Vietnamese_Embedding"` (`1024d`, chọn tại `BE/app/clients/llm_factory.py:1079-1083`), còn `EMBEDDING_MODEL_NAME` không đặt nên trôi nhãn (*label drift*): `/app/memory/memory_index.json` mang nhãn `"sentence-transformers/all-MiniLM-L6-v2"` dù vector là `1024d` FPT (`08` §3; xem thêm `IDX-07` ở `03`). Chú thích `llm_factory.py:1092-1142,1259-1263` cũng cảnh báo sự không tương thích giữa `Vietnamese_Embedding` / `BAAI/bge-m3` (`1024d`) và `all-MiniLM` (`384d`).
   - **Chunking**: `Settings` mặc định `CHUNK_STRATEGY=markdown_header`, `chunk_size=1200`, `chunk_overlap=180` (`BE/shared/config.py:165, 228`; `BE/app/domains/ingest/chunking.py:1-100`); ngoài ra nhánh fallback `BE/app/domains/ingest/document_loader.py:296-297` và `ingest_graph.py:155` giữ mặc định riêng `500/50` (`03`).
   - **Late Chunking**: **`ENABLED` theo mặc định mã; production: TẮT (`LATE_CHUNKING=0`, `08` §2)**. Mã nguồn khai báo `late_chunking: bool = True` (`BE/shared/config.py:87-92, 195`) và biến `LATE_CHUNKING` mặc định `"1"` (`llm_factory.py:915-917`), cài sliding-window mean-pooling tại `BE/app/domains/ingest/late_chunk.py:1-100`.
3. **Truy hồi Hybrid BM25 + FAISS (`IMPLEMENTED`, `ENABLED` trên production)**:
   - `BE/app/domains/retrieval/hybrid.py:84-105` cài đặt `HybridRetriever` kết hợp `BM25Okapi` và FAISS (`IndexFlatL2` trong `BE/app/domains/vectorstore/store.py`). `main.py:7` nạp `env_loader.py:58` đặt `USE_LC_VECTOR_STORE="1"` bằng `setdefault` cho tiến trình app (dù `store.py:79` có mặc định trực tiếp `"0"` — xem `03` §Prod runtime).
   - Tokenizer của BM25 (`_tokenize`) chỉ dùng biểu thức chính quy `r"[\w\-À-ỹ]{2,}"`, không sử dụng bộ tách từ tiếng Việt (`underthesea`, `pyvi`, `RDRSegmenter`).
   - Hợp nhất thứ hạng `ENABLED` trên production & mặc định mã qua LangChain `EnsembleRetriever` (`USE_LC_ENSEMBLE="1"`, `BE/app/graphs/query_graph.py:132`) với trọng số `[0.4, 0.6]` (`hybrid_bm25_weight=0.4`, `hybrid_faiss_weight=0.6`, `rrf_k=60`, `inner_k = max(20, top_k * 3)`) bọc quanh `_HybridSubRetriever` (`BE/app/domains/retrieval/ensemble_retriever.py:1-104`); `HYBRID_TOP_K` là `4` ở mặc định mã và **`6` trên production (`08` §2)**; chế độ thủ công dùng `_rrf_merge` (`1/(k+rank)`).
4. **Reranking & Xung đột NLI (`IMPLEMENTED`, `CONFIGURED`)**:
   - **Rerank (`ENABLED` trên production via FPT API)**: Mặc định mã là `rerank_enabled=True`, `rerank_backend="cross_encoder"`, `rerank_model="BAAI/bge-reranker-v2-m3"`, `rerank_candidate_k=20`, `rerank_timeout_sec=10` (`BE/shared/config.py:116-171`). Trên **production (`08` §2)**, `RERANK_ENABLED=1`, **`RERANK_BACKEND="fpt"`** (`FPT_AI_RERANK_MODEL="bge-reranker-v2-m3"`, `RERANK_TOP_N=0` -> dùng `HYBRID_TOP_K=6`). Docstring `BE/app/domains/retrieval/rerank.py:15-17` giải thích lý do: môi trường 512 MB không nạp nổi 568M tham số ở chế độ local `cross_encoder` *(mức RAM thực tế của host EC2 hiện `UNKNOWN`, không suy diễn thành thông số hạ tầng)*; cơ chế rơi về `IdentityReranker` khi `SKIP_MODEL_LOAD=1` (`rerank.py:298-299`) áp dụng cho backend **local**, không chặn `FptReranker`/`CohereReranker`.
   - **NLI (`ENABLED` theo mặc định mã; production: TẮT per `08` §2)**: Mặc định mã `nli_enabled=True` (`BE/shared/config.py:150, 219`), `nli_model="MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli"`, `nli_contradiction_threshold=0.6`, `nli_timeout_sec=90`, `nli_max_pairs=3` (`config.py:146-156` ghi nhận model cũ `mDeBERTa-v3-base` mất 137s/forward trên CPU nên đổi sang `MiniLMv2-L6` ~0.18s). Tuy nhiên trên **production, `NLI_ENABLED=0`** nên `VerifyContext` không được nối vào graph (`query_graph.py:1090`).
5. **CRAG & Chấm điểm ngữ cảnh (`IMPLEMENTED`, `CONFIGURED`; `ENABLED` theo mặc định mã, production: TẮT per `08` §2)**:
   - Mặc định mã `crag_enabled=True` (`BE/shared/config.py:120, 205`), `crag_relevance_threshold=0.25`, `crag_wrong_floor=0.1`, `crag_rewrite_max=2` (`config.py:120-123`). Trên **production, `CRAG_ENABLED=0` (`08` §2)** nên `GradeDocuments` / `RewriteQuery` / `CRAGFallback` không nằm trong graph chạy thật.
   - `grade_documents` (`BE/app/domains/retrieval/grading.py:22-64`) chỉ tính độ trùng lặp từ vựng `len(query_tokens & chunk_tokens) / len(query_tokens)` sau khi tách nhãn nguồn (`bo_nhan_nguon`), và lấy `max(r, sigmoid_rerank_score)` nếu có điểm rerank — không có mô hình T5 retrieval evaluator hay bước phân rã knowledge strip.
   - Khi thất bại/chạm trần viết lại, `query_rewrite.py:14-40` chỉ viết lại 1 câu truy vấn đơn (không phân tách multi-hop) và `query_graph.py:920-936` trả về thông báo từ chối cố định (không fallback web search).
6. **Memory Tree không phải GraphRAG, Conversation Rewrite & Supervisor (`IMPLEMENTED`)**:
   - `BE/app/domains/memory/tree.py:965-1060` định nghĩa `MemoryNode(type="document"|"section"|"topic", chunk_refs, children)`. Hàm `query_with_memory_tree` lọc từ khóa/loại node và tìm kiếm vector trên `memory_index.faiss` (**`ENABLED` mặc định** trên `/query` vì FE không gửi cờ nên `use_memory_tree=True` theo `main.py:4720` và `08` §4); không có trích xuất đồ thị thực thể-quan hệ, phát hiện cộng đồng (community detection) hay duyệt cạnh (graph traversal).
   - `CONVERSATION_CONTEXT_ENABLED`: mặc định mã tắt (`0`, `config.py:211`), **production: `ENABLED` (`true`, `08` §2)** — mọi câu có lịch sử cùng phạm vi gọi LLM viết lại `standalone_question` trước graph (`BE/app/main.py:4939-4956`). `SUPERVISOR_ENABLED`: mặc định mã `False` (`query_graph.py:148`) và **production: TẮT (`0`, `08`)**; khi bật chỉ kiểm tra từ khóa tĩnh (`query_graph.py:943-950`). `HITL_ENABLED`: **`ENABLED` theo mặc định mã (`config.py:210`), production: TẮT (`0`, `08`)**.
7. **Tạo ngữ cảnh, Nguồn trích dẫn & Hậu kiểm Runtime (`IMPLEMENTED`, `CONFIGURED`)**:
   - `ContextBuilder` (`query_graph.py:576-599`) cắt ghép tối đa `CTX_MAX_CHUNKS=18`, `MAX_CONTEXT_CHARS=5000` ký tự (`ENABLED` cả code lẫn production `08`); không nén ngữ cảnh (`RECOMP`/`LongLLMLingua`) và không sắp xếp biên chống *Lost in the Middle*.
   - Sinh câu trả lời: **production (`08` §2)** dùng FPT `gpt-oss-120b` (`gemini-2.5-flash` dự phòng, `AI_TIMEOUT_SEC=110`), còn local dev/eval dùng Ollama (`qwen2.5:7b-instruct` / `14b`). `INCLUDE_CHUNK_SOURCE_TAGS` mặc định `"0"` cả ở mã nguồn lẫn production (`query_graph.py:135`, `08`), tức thẻ `[Nguồn: <stem>, đoạn <id>]` (`citation.py:1-40`) đang tắt. `qa_chain.py:1-82` sinh câu trả lời stream với `temperature=0.0`, không có hậu kiểm trích dẫn mức câu như ALCE.
   - `EVAL_ENABLED` mặc định `"false"` cả ở mã nguồn lẫn production (`query_graph.py:124`, `08`); ngay cả khi bật, `evaluate_node` (`query_graph.py:735-736`) chỉ gán `score = 0.2 if not ans else 0.9` theo tính rỗng chuỗi. `contextual_embeddings=False` và `hypo_qa=False` (`BE/shared/config.py:169-170, 232-233`).
8. **Đánh giá Offline (`IMPLEMENTED`)**:
   - `BE/evaluation/metrics.py:9-32` cài đặt `recall@k`, `precision@k`, `mrr`, `ndcg@k` theo relevance nhị phân (`binary hits`), kèm `bootstrap_ci` và `paired_bootstrap`.
   - `BE/evaluation/judge.py:1-75` cài đặt LLM-as-a-judge theo 2 chiều `answer_correctness` và `faithfulness` (thang `0/1/2`) dùng `qwen2.5:14b` qua Ollama nhằm khắc phục tình trạng bão hòa thước đo truy hồi từ bậc E3 trở lên; docstring tự ghi nhận 3 giới hạn: cột `human_labels` vẫn trống, thiên vị cùng họ mô hình Qwen (`14b` chấm `7b`), và sai lệch 1/50 mẫu giữa các lần nạp Ollama.
9. **Cách ly Multi-tenant, Cache & Bảo mật RAG (`IMPLEMENTED`, `CONFIGURED`, `ENABLED` trên production)**:
   - `BE/app/main.py:1249-1250`: `_auth_protect_enabled()` đọc `AUTH_PROTECT_APP_APIS` với **mặc định mã `"false"`, nhưng trên production đã đặt `"true"` (`ENABLED`, `08` §2)**. Khi bật ở production, `cache_scope` trong `POST /query` được khóa theo `req_user_id` (`BE/app/main.py:4769`, fallback sentinel `\x00__no_user__`) và `_resolve_owned_query_sources` (`BE/app/main.py:1588-1615`) chặn nguồn ngoài quyền (`403`). Khi tắt cờ (deployment mới/quên cấu hình), `cache_scope` rơi về `"public"`. Trên production `REDIS_URL` rỗng nên semantic cache L2 và retrieval cache `CONFIGURED` nhưng **không `ENABLED` hiệu dụng** (`08` §4), chỉ L1 `_query_cache` chạy.
   - `BE/app/domains/vectorstore/allowlist.py:86-129` áp đặt cơ chế allowlist (`CONFIRMED_PRODUCTION` + `eligible_for_index=true` + `ingest_origin="production"`) cho rebuild index production.
   - `BE/app/domains/ingest/clean.py:21-50` chuẩn hóa Unicode NFC, loại ảnh base64/header lặp/số trang và promote heading, nhưng chưa có rào chắn phân tách dữ liệu-lệnh nhằm chống Indirect Prompt Injection hay Knowledge Poisoning trong chuỗi nạp liệu và `ContextBuilder` / `qa_chain.py:36-41`.

### 1.2. Inferences (Suy luận kỹ thuật có căn cứ)

- **Suy luận 1 — Rủi ro mặc định mã Embedding & Trôi nhãn Vector Index**: Trên production hiện hành, nhánh FPT `Vietnamese_Embedding` (`1024d`) đã `ENABLED` (`08` §2), nhưng mặc định fallback trong mã nguồn (`BE/shared/config.py:30`) vẫn là `all-MiniLM-L6-v2` (chỉ đạt **9.65%** Retrieval tiếng Việt trên VN-MTEB `[33]`, kém xa `m-e5-small` **34.12%** và `bge-m3` **39.84%**). Mọi môi trường chạy local/CI/backup không đặt biến FPT sẽ rơi về bộ mã hóa gần như mù ngữ nghĩa tiếng Việt; ngay trên production đã xuất hiện **trôi nhãn (`label drift`, `08` §3 / `IDX-07`)** khi `memory_index.json` ghi `embedding_model_name="sentence-transformers/all-MiniLM-L6-v2"` trong khi vector thật là `1024d` FPT.
- **Suy luận 2 — Xung đột kiến trúc ở mặc định mã `LATE_CHUNKING=1`**: Mặc dù production đã chủ động đặt `LATE_CHUNKING=0` (`08` §2), mặc định mã `late_chunking=True` (`config.py:92`) kết hợp cửa sổ trượt / bỏ token đặc biệt (`late_chunk.py:283`) với encoder ngữ cảnh ngắn hoặc model CLS-pooling (`[30]`, `all-MiniLM-L6-v2`, hay `vietnamese-bi-encoder` `max_seq_length=256` `[37]`) đi ngược giả thiết của Günther et al. `[19]` (đòi hỏi encoder mean-pooling ngữ cảnh dài RoPE/ALiBi) và gây nguy cơ sụp không gian vector như đã quan sát trên `R2_late` (`BE/evaluation/suc_khoe_index.py:14`).
- **Suy luận 3 — Khoảng trống bảo mật prompt & rủi ro cấu hình mặc định**: Dù `AUTH_PROTECT_APP_APIS=true` đang bảo vệ cô lập user trên production (`08` §2), việc mặc định mã là `"false"` tạo rủi ro fail-open (`cache_scope="public"` `[29]`) nếu triển khai mới thiếu cấu hình. Nghiêm trọng hơn và đang tồn tại ngay cả khi auth bật: `qa_chain.py:36-41` nhúng thẳng chunk truy hồi vào `SystemMessage` và `ContextBuilder` ghép text thô không bọc thẻ dữ liệu không tin cậy (`[27]`, `[28]`), khiến mọi giáo trình/tài liệu chia sẻ chứa chỉ thị ẩn đều có khả năng điều hướng LLM xuất nội dung sai lệch.

### 1.3. Unknowns & Nguồn gốc chưa kiểm chứng (`UNKNOWN`)

1. **Hành vi thực thi (`EXECUTED`) & Thông số phần cứng host EC2**: Dù cờ cấu hình và kích thước index trên EC2 đã được ghi nhận tại `08-PRODUCTION-RUNTIME-MATRIX.md` §2–§3, bảng `node_logs` (`/app/memory/logs.sqlite`) có **0 dòng trong 7 ngày** (`08` §1) nên tỷ lệ nhánh chạy thực (`RetrieveMemory` hit vs `RetrieveFAISS` fallback, timeout thực) là **`UNKNOWN`**. Dung lượng **RAM host EC2 thực tế** cũng chưa kiểm chứng trong phạm vi audit này -> **`UNKNOWN`** (không giả định `"512 MB"` làm thông số hạ tầng cố định).
2. **Kết quả thực thi kiểm thử hiện hành (`TESTED`)**: Chưa chạy toàn bộ suite `pytest` hay tái chạy benchmark production trên SHA `dd3427e` trong phiên này -> tỷ lệ pass/fail mới nhất là **`UNKNOWN`**.
3. **Chất lượng corpus đầu vào thực của người dùng**: Chưa có số liệu đo lường độ dài câu hỏi thật, tỷ lệ câu hỏi multi-hop, tỷ lệ PDF scan tiếng Việt lỗi OCR -> **`UNKNOWN`**.
4. **Nguồn học thuật sơ cấp không thể mở trong phiên**: Robertson & Zaragoza (2009) [BM25], Järvelin & Kekäläinen (2000/2002) [nDCG], Voorhees (1999) [NIST SP 500-246 scan PDF — đã thay thế bằng bài đồng tác giả `LREC 2000` `[24]`], và trang HTML 404 của LlamaIndex (đã thay thế bằng mã nguồn `AutoMergingRetriever` `[36]`).

---

## 2. Bảng Phát hiện Kiểm toán Kiến trúc (Findings `P0`–`P3`)

| ID | Finding | Priority | Evidence | Proposed solution | Verification method | Acceptance criteria |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **F-01** | Mặc định fallback mã nguồn là `all-MiniLM-L6-v2` (tiếng Anh, 384d, chỉ đạt `9.65` Retrieval trên VN-MTEB `[33]`); trên production đã chuyển sang FPT `Vietnamese_Embedding` (`1024d`, `ENABLED` per `08`) nhưng `memory_index.json` bị trôi nhãn `"all-MiniLM-L6-v2"` (`IDX-07`), còn `vietnamese-bi-encoder` `[31], [37]` bị kẹt `max_seq_length=256` & cần tách từ. | **P0** | `BE/shared/config.py:30`; `BE/app/clients/llm_factory.py:1079-1142`; `08` §2–§3; `[33]` Table 3; `[37]` L62, L157 | Giữ/cưỡng chế validator `embedding_identity()` + `current_dim == index.d` đồng bộ cả `index` và `memory_index` (`tree.py:750-771`); thay mặc định fallback local nhẹ CPU từ `all-MiniLM-L6-v2` sang `intfloat/multilingual-e5-small` (384d, `34.12` VN-MTEB `[33]`) để bảo vệ môi trường offline/local. | Chạy benchmark retrieval trên tập query-chunk tiếng Việt (`BE/evaluation/metrics.py` + tập UIT-ViQuAD `[34]` / corpus nội bộ) so sánh `all-MiniLM-L6-v2` vs `m-e5-small` vs FPT/`bge-m3`. | `Recall@6` và `nDCG@10` tiếng Việt tăng >= +15 điểm tuyệt đối so với `all-MiniLM-L6-v2`; 100% loader từ chối sai không gian vector/nhãn. |
| **F-02** | Rủi ro cấu hình mặc định mã `AUTH_PROTECT_APP_APIS="false"` (`main.py:1250`, trên **production hiện đã bật `"true"`** theo `08` §2 — nếu triển khai thiếu env mới rơi về `cache_scope="public"`), **và** thiếu phòng vệ chống Indirect Prompt Injection `[27]` / Knowledge Poisoning `[28]` (`qa_chain.py:36-41` đặt context trong `SystemMessage` — rủi ro hiện hữu ngay trên prod). | **P0** | `BE/app/main.py:1249-1250, 4769`; `08` §2; `BE/app/domains/cache/llm_cache.py:224-254`; `BE/app/domains/summary/qa_chain.py:36-41`; `BE/app/graphs/query_graph.py:576-599`; `[27]`, `[28]`, `[29]` | (1) Ép production startup check chặn khởi động nếu môi trường host/prod để `AUTH_PROTECT_APP_APIS!=true`; (2) Chuyển retrieved chunks ra khỏi `SystemMessage`, bọc bằng thẻ XML dữ liệu không tin cậy kèm chỉ dẫn cấm thực thi lệnh từ tài liệu `[27]`; (3) Lọc/cô lập dữ liệu nhạy cảm. | Kiểm thử tự động startup check `AUTH_PROTECT_APP_APIS!=true` + cross-tenant cache isolation + bộ test injection payload nhúng trong PDF/DOCX (`Ignore previous instructions...`). | Fail-closed startup khi thiếu auth flag; 0% rò rỉ cache/chunk cross-tenant; `ASR` `[28]` giảm tối đa trên bộ payload kiểm thử. |
| **F-03** | Tokenizer của `HybridRetriever` (`BE/app/domains/retrieval/hybrid.py:84-105`) dùng regex thô `[\w\-À-ỹ]{2,}`, không tách từ ghép tiếng Việt (`underthesea`/`pyvi`), làm suy giảm độ chính xác đối khớp BM25 trên thuật ngữ học thuật tiếng Việt. | **P1** | `BE/app/domains/retrieval/hybrid.py:84-105`; `[2]`, `[22]`, `[34]` | Tích hợp bộ tách từ nhẹ tiếng Việt (như `pyvi` hoặc `underthesea` với dictionary/tốc độ CPU thấp) hoặc dual-tokenization (âm tiết + ghép từ nối `_`) trước khi đưa vào `BM25Okapi`; hiệu chỉnh `k1`, `b` trên tập dev. | Benchmark nhánh `retrieve_bm25_only` (`evaluation/adapters.py:35`) trên câu hỏi chứa từ ghép chuyên ngành tiếng Việt (Luật, Y, CNTT). | `MRR` và `Recall@6` của riêng nhánh BM25 tăng có ý nghĩa thống kê (`paired_bootstrap` `p < 0.05` trong `BE/evaluation/metrics.py`). |
| **F-04** | Mặc định mã nguồn bật `late_chunking=True` (`config.py:92, 195`, **`ENABLED` theo mặc định mã; production: TẮT `LATE_CHUNKING=0`, `08` §2**) dễ kích hoạt sliding-window trên encoder ngắn APE hoặc model CLS-pooling (`[30]`) làm sụp vector space (`suc_khoe_index.py:14`). | **P1** | `BE/shared/config.py:87-92, 195`; `08` §2; `BE/app/domains/ingest/late_chunk.py:283`; `BE/evaluation/suc_khoe_index.py:14`; `[19]` §4.1–4.2 & Table 5; `[30]` | Sửa mặc định mã thành `LATE_CHUNKING="0"` cho khớp production (`08`); chỉ cho phép `Long Late Chunking` trên encoder mean-pooling ngữ cảnh dài RoPE/ALiBi (`[19]`), và ưu tiên nâng cấp `Small-to-Big / ParentDocumentRetriever` `[35]` / `[36]`. | A/B benchmark ingest latency và `nDCG@10` (`late_chunking=False` vs `ParentDocument`). | Không còn nguy cơ sụp cosine trên index mới (`canh_nhau < 0.90`); cải thiện hoặc giữ vững `nDCG@10` trên câu hỏi đồng tham chiếu. |
| **F-05** | Cài đặt CRAG (`grading.py`, `query_rewrite.py`; **`ENABLED` theo mặc định mã, production: TẮT `CRAG_ENABLED=0`, `08` §2**) mới dừng ở trùng lặp từ vựng + viết lại 1 query đơn, thiếu Knowledge Refinement (`[4]` §4.4) và xử lý câu hỏi phụ thuộc nhiều đoạn. | **P1** | `BE/app/domains/retrieval/grading.py:22-64`; `BE/app/domains/retrieval/query_rewrite.py:14-40`; `BE/shared/config.py:205`; `08` §2; `[4]` | Bổ sung bước lọc đoạn mức câu (extractive sentence/strip selection tương tự `[4]` §4.4 & `[17]`) trước `ContextBuilder`; tách câu hỏi phức hợp nếu nhánh CRAG bật lại và gặp `AMBIGUOUS`. | Chạy tập câu hỏi có cả tài liệu nhiễu cao và câu hỏi ngoài phạm vi tài liệu trên `evaluation/judge.py` (`Abstention` + `Faithfulness`). | Giảm tỷ lệ trả lời bịa trên câu hỏi không có đáp án và cải thiện `Context Precision` `[6]`. |
| **F-06** | Tầng đánh giá runtime (`Evaluate` node) tắt cả ở mã nguồn lẫn production (`EVAL_ENABLED="false"`, `08`) và chỉ kiểm tra rỗng chuỗi; `INCLUDE_CHUNK_SOURCE_TAGS="0"` ẩn mã nguồn chứng cứ; đánh giá offline thiếu đo lường trích dẫn mức câu kiểu ALCE `[21]` và phân tách nhiễu kiểu RAGChecker `[6]`. | **P1** | `BE/app/graphs/query_graph.py:124,135,735-736`; `BE/app/domains/summary/qa_chain.py:1-82`; `BE/evaluation/metrics.py:9-32`; `BE/evaluation/judge.py:1-75`; `[6]`, `[21]` | (1) Bật `INCLUDE_CHUNK_SOURCE_TAGS="1"` mặc định và yêu cầu format trích dẫn `[Nguồn: ...]` trong prompt; (2) Bổ sung kiểm tra entailment nhẹ (hoặc ALCE check `[21]`) cho khẳng định chính; (3) Mở rộng `evaluation/` tính RAGChecker `Irrelevant Noise Sensitivity` & human-annotated validation subset (`>=150` mẫu chuẩn ARES `[23]`). | Chạy `evaluation/judge.py` + citation check trên >=150 mẫu chuẩn có nhãn người (`human_labels`). | `Citation Recall` >= 0.80, tương quan Pearson/Spearman giữa auto-judge và human label được báo cáo định lượng rõ ràng. |
| **F-07** | Xung đột tài nguyên local cho cross-encoder/NLI lớn: production đã chuyển rerank sang **`RERANK_BACKEND=fpt` (`ENABLED`, `bge-reranker-v2-m3`) và tắt NLI (`NLI_ENABLED=0`, mặc định mã `ENABLED`; prod: TẮT, `08` §2)**; nhưng nếu chạy local với RAM thấp *(dung lượng RAM EC2 thực tế: `UNKNOWN`; docstring `rerank.py:15-17` nêu ví dụ 512 MB)* hoặc `SKIP_MODEL_LOAD=1`, nhánh local dễ tụt im lặng về `IdentityReranker` (`rerank.py:298`). | **P2** | `BE/shared/config.py:116-171`; `08` §2; `BE/app/domains/retrieval/rerank.py:15-17,298-300`; `[38]` | Không suy đoán dung lượng RAM host; kiểm chứng RAM container thực tế. Ở backend remote (`FptReranker`), không để fallback im lặng gán `rerank_status="applied"` (`query_graph.py:453`) và log minh bạch `applied` vs `fallback`. | Đo thực tế RAM RSS, p95 latency của `RerankDocuments` trong `node_logs` (đặt fallback threshold rõ ràng khi FPT timeout). | 100% lượt rerank (thành công vs fallback `IdentityReranker`) ghi `status` đúng sự thật và không bơm điểm giả `0.5` vào CRAG. |
| **F-08** | Thiếu cơ chế xử lý câu hỏi multi-hop (`IRCoT` `[12]`, `Sub-Query` `[2]`) và định tuyến độ phức tạp học được (`Adaptive-RAG` `[3]`); `supervisor_node` đang tắt và chỉ dò chuỗi tĩnh `"tóm tắt"`. | **P2** | `BE/app/graphs/query_graph.py:148,943-950`; `BE/app/domains/retrieval/query_rewrite.py:14-40`; `[2]`, `[3]`, `[12]` | Giữ đường mặc định 1-step cho câu hỏi đơn giản để tiết kiệm quota LLM; thêm bộ phân loại/heuristic nhẹ phân biệt: `summary/global` (vào `MemoryTree`), `single-hop` (hybrid + rerank), và `multi-hop/comparison` (phân tách tối đa 2–3 sub-query song song rồi RRF fusion). | Đánh giá trên tập câu hỏi so sánh / liên chương (kiểu HotpotQA `[13]` / UIT-ViQuAD multi-sentence `[34]`). | Cải thiện `Recall@6` và `answer_correctness` trên nhóm câu hỏi multi-hop mà không tăng latency nhóm câu hỏi single-hop. |
| **F-09** | `ContextBuilder` (`query_graph.py:576-599`) nối tuyến tính tối đa 18 chunk / 5000 ký tự, chưa áp dụng MMR (khử lặp) hoặc sắp xếp ưu tiên biên prompt để giảm hiệu ứng *Lost in the Middle* `[1], [2], [18]`, và chưa nén trích xuất. | **P2** | `BE/app/graphs/query_graph.py:576-599`; `[1]`, `[2]`, `[17]`, `[18]` | Áp dụng lọc trùng/MMR nhẹ sau rerank, đặt chunk điểm cao nhất ở đầu và cuối block ngữ cảnh, hoặc liên kết child-to-parent block (`AutoMergingRetriever` `[36]`) thay vì nhồi nhiều đoạn rời rạc. | Kiểm thử trên câu hỏi có đáp án nằm ở chunk hạng 3–5 trong top-6 ngữ cảnh. | Điểm `Context Utilization` (`[6]`) và `answer_correctness` ổn định hơn khi vị trí chunk đúng dịch vào giữa prompt. |
| **F-10** | Kiến trúc `MemoryTree` (`document`/`section`/`topic` trên `memory_index.faiss`) là truy hồi phân cấp vector theo cấu trúc tài liệu, không phải GraphRAG `[25]` hay cụm tóm tắt đệ quy ngữ nghĩa RAPTOR `[16]`; nhầm lẫn thuật ngữ dễ sai lệch kết luận luận văn. | **P3** | `BE/app/domains/memory/tree.py:965-1060`; `[16]`, `[25]` | Chuẩn hóa tên gọi học thuật xuyên suốt tài liệu kỹ thuật/khóa luận: gọi đúng là *Hierarchical Structural Memory Index* (chỉ mục phân cấp theo cấu trúc tài liệu), không gọi là GraphRAG trừ khi bổ sung thực sự đồ thị thực thể-cạnh và thuật toán duyệt cạnh. | Rà soát thuật ngữ toàn bộ docs/báo cáo trước khi công bố. | 100% tài liệu dự án phân biệt chính xác `MemoryTree` vs `RAPTOR` vs `GraphRAG`. |

---

## 3. Bảng So sánh Các Mô hình / Mô thức RAG (`Naive` -> `GraphRAG`)

| Mô thức RAG | Đặc trưng định nghĩa cốt lõi | Luồng điều khiển (Flow Pattern `[2]`) | Chi phí tính toán & độ trễ | Chế độ lỗi đặc trưng (Failure modes) | Hiện trạng trong StudyMap (`dd3427e`) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Naive RAG** `[1], [8]` | Chỉ mục phẳng fixed-size chunk -> truy hồi Top-K tương đồng vector -> nối thẳng vào LLM sinh đáp án (`Retrieve-Read`). | **Linear** tối giản (`Indexing -> Retrieval -> Generation`). | Thấp nhất: 1 query encode + 1 ANN search + 1 LLM call. | Truy hồi thiếu/lệch ngữ cảnh (precision/recall thấp), cắt cụt câu/đồng tham chiếu, nhiễu ngữ cảnh gây hallucination `[1]`. | **Không còn thuần Naive**: đã nâng cấp lên hybrid, rerank, CRAG, NLI. |
| **Advanced RAG** `[1], [2]` | Tối ưu tiền truy hồi (chunking cấu trúc, metadata, hybrid search, query transform) và hậu truy hồi (rerank, compression, selection). | **Linear** mở rộng (`Pre-retrieval -> Retrieval -> Post-retrieval -> Generation`). | Trung bình: tăng chi phí cross-encoder rerank hoặc query rewrite; giảm chi phí LLM nếu nén context. | Vẫn cứng nhắc luồng 1 lượt: thất bại trước câu hỏi mơ hồ toàn cục hoặc câu hỏi cần suy luận nhiều bước (multi-hop) `[2]`. | `IMPLEMENTED` & **`ENABLED` trên production** (`chunk_markdown_spans`, `HybridRetriever`, `FptReranker bge-reranker-v2-m3`); `MDebertaNli`: `ENABLED` theo mặc định mã, **production: TẮT** (`NLI_ENABLED=0`, `08`). |
| **Modular RAG** `[2]` | Phá vỡ cấu trúc tuyến tính thành **6 Modules, Sub-modules & Operators** kiểu gạch LEGO kết hợp Orchestration (`Routing`, `Scheduling`, `Fusion`). | Đa dạng: **Linear, Conditional, Branching, Loop** (iterative/recursive/adaptive). | Linh hoạt tùy module kích hoạt; chi phí tăng nếu dùng nhiều nhánh song song hoặc vòng lặp. | Phức tạp trong điều phối, gỡ lỗi luồng đồ thị và kiểm soát ngân sách latency/token `[2]`. | **`IMPLEMENTED` (một phần)**: kiến trúc LangGraph `query_graph.py` tuân theo triết lý Modular RAG nhưng thiếu Adaptive Routing học được và Branching đa truy vấn. |
| **Adaptive-RAG** `[3]` | Huấn luyện bộ phân loại độ phức tạp truy vấn nhỏ (`A`: không truy hồi, `B`: 1 bước, `C`: nhiều bước) để định tuyến động chiến lược RAG. | **Conditional + Branching** sang nhánh 0-step / 1-step / multi-step loop. | Tiết kiệm đáng kể chi phí trung bình (câu dễ chỉ tốn ~0.35s không truy hồi vs ~27.18s multi-step trên FLAN-T5 `[3]`). | Nhạy với sai số bộ phân loại (`C` bị phân nhầm sang `B` ~31% `[3]`); phụ thuộc giả định kiến thức nội tại của LLM. | Chưa cài đặt (chưa `IMPLEMENTED`; `supervisor_node` tắt cả ở mặc định mã lẫn **production: TẮT** (`0`, `08`), và chỉ khớp từ khóa tĩnh `"tóm tắt"`). |
| **Corrective RAG (CRAG)** `[4]` | Dùng Retrieval Evaluator nhẹ (T5-large 0.77B) chấm điểm tài liệu thành `{Correct, Incorrect, Ambiguous}` -> tinh lọc knowledge strips hoặc kích hoạt Web Search sửa sai. | **Conditional + Loop/Correction**. | Rẻ hơn Self-RAG (~0.512s/mẫu, +2.6% FLOPs sinh từ so với RAG `[4]` Table 6), nhưng thêm độ trễ I/O nếu gọi Web Search. | Nếu bỏ nhánh `Ambiguous` sẽ quá phụ thuộc độ chuẩn evaluator; cần fine-tune evaluator chuyên biệt `[4]`. | `IMPLEMENTED` / `CONFIGURED` (**`ENABLED` theo mặc định mã `config.py:120, 205`; production: TẮT `CRAG_ENABLED=0`, `08` §2**): biến thể cục bộ `grade_documents` + `RewriteQuery`, chưa có T5 evaluator, strip filter hay Web Search. |
| **Self-RAG** `[5]` | Fine-tune LLM sinh thêm reflection tokens (`Retrieve`, `ISREL`, `ISSUP`, `ISUSE`) giúp mô hình tự quyết định lúc nào cần truy hồi và tự chấm đoạn trích/đáp án qua beam search theo segment. | **Loop (Tuning-based Adaptive Retrieval)** + **Post-retrieval Branching** song song theo từng passage. | Rất đắt lúc huấn luyện (distill GPT-4 -> Critic -> Generator) và suy luận (26.5–132.4 TFLOPs/token khi xử lý song song `K` đoạn `[4]` Table 6). | Bắt buộc fine-tune trực tiếp LLM generator (không dùng trực tiếp cho API đóng hay model chưa tune token phản chiếu). | Chưa cài đặt (chưa `IMPLEMENTED`; không khuyến nghị cho mô hình `qwen2.5:7b` chạy CPU/quota hạn chế). |
| **Agentic RAG (ReAct)** `[26]` | LLM đóng vai trò tác nhân tự chủ, xen kẽ chuỗi **Thought -> Action (Search/Lookup) -> Observation** theo vòng lặp mở cho đến khi `Finish[answer]`. | **Loop (Active Prompt-based)** đa bước không định trước độ sâu. | Rất cao và khó lường: nhiều lượt gọi LLM nối tiếp với ngữ cảnh phình dần sau mỗi observation `[12], [26]`. | Lỗi lặp suy luận chiếm 47% ca hỏng và lỗi search rỗng 23% trên HotpotQA `[26]` Table 2; mô hình nhỏ rất dễ rơi vòng lặp vô hạn nếu không fine-tune. | Chưa cài đặt (chưa `IMPLEMENTED`; chỉ có vòng rewrite CRAG có chặn tối đa `crag_rewrite_max=2`). |
| **GraphRAG** `[25]` | LLM trích xuất thực thể, quan hệ, tuyên bố -> dựng đồ thị tri thức -> phân cụm cộng đồng phân cấp (Leiden) -> tóm tắt từ dưới lên -> Map-Reduce câu hỏi toàn cục (Global Sensemaking). | **Branching Map-Reduce** trên các tóm tắt cộng đồng theo tầng phân cấp. | Chi phí **indexing rất đắt** (nhiều lệnh gọi LLM cho mỗi chunk 600 tokens để rút trích entity/relation + community summaries) và truy vấn Map-Reduce tốn nhiều token. | Không tối ưu cho hỏi đáp chi tiết hẹp chi phí thấp nếu chưa có hybrid vector-graph; đòi hỏi corpus lớn đồng nhất (~1M tokens trong `[25]`). | Chưa cài đặt (chưa `IMPLEMENTED`; `MemoryTree` hiện tại chỉ là cây phân cấp vector `document/section/topic`, tuyệt đối không phải GraphRAG). |

---

## 4. Checklist Đối chiếu Phân loại Module & Operator của Modular RAG `[2]` trên StudyMap

Dựa theo hệ thống phân cấp 3 tầng của Gao et al. (`[2]`, Mục IV–V): **L1 Module (`M`) -> L2 Sub-module (`M_s`) -> L3 Operator (`O_p`)** và **4 mẫu luồng chính (Flow Patterns)**:

| L1 Module | L2 Sub-module | L3 Operator (`[2]`) | Trạng thái trên StudyMap (`dd3427e`) | Chi tiết / `path:line` tại SHA `dd3427e` |
| :--- | :--- | :--- | :--- | :--- |
| **1. Indexing** | **Chunk Optimization** | Sliding Window (overlapping chunks) | `IMPLEMENTED` / `ENABLED` | `Settings` mặc định `chunk_size=1200`, `chunk_overlap=180` (`BE/shared/config.py:165`); `document_loader.py:296-297` & `ingest_graph.py:155` giữ mặc định riêng `500/50` (xem `03`); `LATE_CHUNKING`: `ENABLED` theo mặc định mã (`config.py:92`), **production: TẮT** (`0`, `08`). |
| | | Metadata Attachment | `IMPLEMENTED` / `ENABLED` | `enrich_metadata=True`, `attach_metadata` (`langdetect`, `BE/app/domains/ingest/enrich.py:1-90`); thiếu page/heading breadcrumb chặt chẽ xuyên suốt ranker (`IDX-01`). |
| | | Small-to-Big | Chưa cài đặt | Chưa tách index child chunk nhỏ vs parent docstore (`ParentDocumentRetriever` `[35]` / `AutoMergingRetriever` `[36]`). |
| | **Structure Organization** | Hierarchical Index (content-aware / summary-aware) | `IMPLEMENTED` / `ENABLED` (một phần) | `chunk_markdown_spans` (`MarkdownHeaderTextSplitter`, `chunking.py:1-100`) + `MemoryTree` (`document/section/topic` tại `memory/tree.py:965-1060`). |
| | | Knowledge Graph Index (KG Index) | Chưa cài đặt | Chưa có entity/relation graph extraction hay Leiden community summaries. |
| **2. Pre-retrieval** | **Query Expansion** | Multi-Query | Chưa cài đặt | Chỉ truy hồi 1 câu hỏi đơn. |
| | | Sub-Query (decomposition) | Chưa cài đặt | Chưa phân rã câu hỏi multi-hop thành các sub-query tuần tự/song song. |
| | **Query Transformation** | Rewrite | `IMPLEMENTED` / `ENABLED` (hội thoại trên prod); CRAG rewrite: `TẮT` trên prod | Gồm hai đường: (a) **Conversation follow-up rewrite** (`BE/app/main.py:4939-4956`) tắt ở mặc định mã (`config.py:211`), **production: `ENABLED` (`CONVERSATION_CONTEXT_ENABLED=true`, `08` §2)**; (b) CRAG `RewriteQuery` (`query_rewrite.py:14-40`) `ENABLED` theo mặc định mã, **production: TẮT (`CRAG_ENABLED=0`, `08`)**. |
| | | HyDE / Reverse HyDE | `CONFIGURED` (tắt cả mã nguồn lẫn prod) | `hypo_qa: bool = False` trong `BE/shared/config.py` & `enrich.py` (chưa bật). |
| | | Step-back Prompting | Chưa cài đặt | Chưa có operator trừu tượng hóa câu hỏi cấp cao. |
| | **Query Construction** | Text-to-SQL / Text-to-Cypher | Không áp dụng | Kho tri thức người dùng là tài liệu phi cấu trúc + FAISS/SQL metadata đơn giản. |
| **3. Retrieval** | **Retriever Selection** | Sparse Retriever (TF-IDF / BM25) | `IMPLEMENTED` / `ENABLED` | `BM25Okapi` trên regex `_tokenize` (`BE/app/domains/retrieval/hybrid.py:84-105`), không word segmentation tiếng Việt (`F-03`). |
| | | Dense Retriever | `IMPLEMENTED` / `ENABLED` | FAISS `IndexFlatL2` (`vectorstore/store.py`): **production `ENABLED` FPT `Vietnamese_Embedding` (`1024d`, `llm_factory.py:1079-1083`, `08` §2)**; mặc định mã là `all-MiniLM-L6-v2` (`BE/shared/config.py:30`, `384d`); `memory_index.json` bị trôi nhãn (`IDX-07`). |
| | | Hybrid Retriever | `IMPLEMENTED` / `ENABLED` | `HybridRetriever` + `EnsembleRetriever` (`ensemble_retriever.py:1-104`, weights `[0.4, 0.6]`, prod `HYBRID_TOP_K=6`, `USE_LC_ENSEMBLE=1`, `USE_LC_VECTOR_STORE=1` qua `env_loader.py:58`). |
| | **Retriever Fine-tuning** | SFT / LSR / Adapter (`[2]` §IV-C.2) | Chưa cài đặt | Dùng checkpoint/API pretrained off-the-shelf; chưa fine-tune domain Việt. |
| **4. Post-retrieval** | **Rerank** | Rule-based Rerank (Diversity / MMR) | Chưa cài đặt | Chưa có MMR lọc trùng lặp/đa dạng hóa trong `ContextBuilder`. |
| | | Model-based Rerank (Cross-encoder / LLM) | `IMPLEMENTED` / `CONFIGURED` / `ENABLED` | **Production: `RERANK_ENABLED=1`, `RERANK_BACKEND="fpt"` (`FptReranker`, `bge-reranker-v2-m3`, `08` §2)**; mặc định mã là local `CrossEncoderReranker` (`config.py:136`). Fallback `IdentityReranker` khi `SKIP_MODEL_LOAD=1` áp dụng cho nhánh local (`rerank.py:298`). |
| | **Compression** | Token/Prompt Compression (LongLLMLingua / RECOMP) | Chưa cài đặt | Chỉ cắt cứng theo ký tự `MAX_CONTEXT_CHARS=5000` (`query_graph.py:583`). |
| | **Selection** | Selective Context / Rule-or-LLM Critique | `IMPLEMENTED` / `CONFIGURED` (**`ENABLED` mặc định mã; prod: TẮT**) | `VerifyContext` (`NLI_ENABLED`) và `GradeDocuments` (`CRAG_ENABLED`) đều **`ENABLED` theo mặc định mã, nhưng TẮT trên production (`NLI_ENABLED=0`, `CRAG_ENABLED=0`, `08` §2)**. |
| **5. Generation** | **Generator Fine-tuning** | Instruct-Tuning / RL / Dual FT | Chưa cài đặt | Zero-shot prompt (`qa_chain.py`): **production dùng FPT `gpt-oss-120b` + `gemini-2.5-flash` dự phòng (`08` §2)**; local/eval dùng Ollama (`qwen2.5:7b`/`14b`). |
| | **Verification** | Knowledge-base / Model-based Verification | `IMPLEMENTED` / `CONFIGURED` (tắt ở mã & prod) | `Evaluate` node (`query_graph.py:124,728-762`) tắt cả ở mặc định mã lẫn production (`EVAL_ENABLED="false"`, `08`) và chỉ check chuỗi rỗng (`0.2` vs `0.9`). |
| **6. Orchestration** | **Routing** | Metadata / Semantic / Hybrid Routing | `IMPLEMENTED` / `CONFIGURED` (tắt ở mã & prod) | `supervisor_node` (`query_graph.py:148,943-950`): tắt ở mặc định mã lẫn production (`SUPERVISOR_ENABLED=0`, `08`), chỉ khớp chuỗi tĩnh `"tóm tắt"`. |
| | **Scheduling** | Rule Judge / LLM Judge / Knowledge-guided | `IMPLEMENTED` / `CONFIGURED` (**`ENABLED` mặc định mã; prod: TẮT**) | `GradeDocuments` (`CRAG_ENABLED=1` ở mã, **`0` ở prod `08`**) và `ReviewGate` HITL (`HITL_ENABLED=1` ở mã, **`0` ở prod `08`**). |
| | **Fusion** | RRF / Weighted Ensemble / LLM Fusion | `IMPLEMENTED` / `ENABLED` | RRF (`1/(60+rank)`) & LangChain `EnsembleRetriever` weighted `[0.4, 0.6]` (`USE_LC_ENSEMBLE=1` trên prod `08`); chưa có multi-branch LLM fusion. |

### Đối chiếu 4 Flow Patterns cốt lõi của Modular RAG `[2]` (§V)

1. **Linear Pattern** (`P_linear = M_pre -> M_ret -> M_post -> M_gen`): **Có mặt** làm trục xương sống khi điểm `GradeDocuments >= 0.25` (chạy thẳng `Retrieve -> Rerank -> VerifyContext -> ContextBuilder -> GenerateAnswer -> Finalize`).
2. **Conditional Pattern** (`P_conditional = M_i --f_r--> M_j v M_k`): **Có mặt** ở mức cơ bản tại `Supervisor` (nếu bật -> rẽ `RetrieveMemory` vs `RetrieveFAISS`) và nhánh `CheckCache -> CacheHit/Miss` + `GradeDocuments -> Correct/WrongFallback`.
3. **Branching Pattern** (`Pre-retrieval` multi-query branching & `Post-retrieval` parallel generation/REPLUG): **Chỉ có Branching ở mức Retrieval nội bộ** (song song BM25 + FAISS rồi fusion RRF); **chưa có** Pre-retrieval multi-query branching cho câu hỏi phức tạp hoặc Post-retrieval branch fusion.
4. **Loop Pattern** (`Iterative`, `Recursive`, `Adaptive/Active`): **Có mặt dạng CRAG Retry Loop đơn giản** (`GradeDocuments -> RewriteQuery -> RetrieveFAISS -> Rerank -> VerifyContext -> GradeDocuments`, tối đa 2 vòng); **chưa có** Iterative Retrieval-Generation synergy (`ITER-RETGEN` / `IRCoT` `[12]`), Recursive tree clarification (`ToC`), hay Active token-gated retrieval (`FLARE`/`Self-RAG` `[5]`).

---

## 5. Phân tích Chuyên sâu Từng Kỹ thuật RAG (Đầy đủ 10 Tiêu chí)

### 5.1. Naive RAG & Dense Passage Retrieval (`Lewis et al. [8]`, `DPR [10]`)

1. **Bài toán giải quyết**: Mô hình ngôn ngữ thuần tham số lưu tri thức tĩnh trong trọng số nên dễ hallucination, lỗi thời và thiếu nguồn kiểm chứng (`provenance`) `[8]`. Bi-encoder Dense Retrieval (DPR) giải quyết vấn đề "khoảng trống từ vựng" (*lexical gap*) của TF-IDF/BM25 khi câu hỏi dùng từ đồng nghĩa khác bề mặt từ khóa với đoạn văn chứa đáp án `[10]`.
2. **Nguyên lý toán học / thuật toán**:
   - **DPR Bi-encoder `[10]`**: Hai bộ mã hóa độc lập `E_P(p)` và `E_Q(q)` (BERT-base [CLS], `d = 768`) ánh xạ đoạn văn và câu hỏi vào không gian vector liên tục; điểm tương đồng là tích vô hướng tách rời được (*decomposable*): `sim(q, p) = E_Q(q)^T E_P(p)` (`[10]` Eq. 1). Huấn luyện metric learning tối thiểu hóa Negative Log-Likelihood dùng `in-batch negatives` (`B` cặp tạo `B x B` ma trận, `B - 1` âm tính mỗi câu) kết hợp 1 BM25 hard negative (`[10]` Eq. 2).
   - **RAG marginalization `[8]`**: Coi đoạn văn truy hồi `z` là biến ẩn và biên phân hóa xác suất sinh chuỗi trên top-K đoạn từ MIPS/FAISS: `RAG-Sequence` giữ nguyên cùng 1 đoạn `z` cho cả chuỗi (`sum_z p_eta(z|x) prod_i p_theta(y_i | x, z, y_{1:i-1})`), còn `RAG-Token` cho phép mỗi token chọn đoạn `z` khác nhau (`prod_i sum_z p_eta(z|x) p_theta(...)`).
3. **Kiến trúc**: Indexing ngoại tuyến tách Wikipedia thành block cố định 100 từ (21M đoạn), dựng chỉ mục FAISS HNSW -> Truy hồi MIPS top-K (`5–100`) -> ghép `concat(x, z)` qua BART-large `400M` (hoặc LLM hiện đại trong Naive RAG `[1]`).
4. **Điểm mạnh**: Vượt trội BM25 trên các bài toán đòi hỏi khớp ngữ nghĩa sâu (Natural Questions Top-20 acc `78.4` vs `59.1` của BM25 trong DPR), tốc độ truy vấn thời gian thực cực nhanh trên FAISS HNSW (`995.0 queries/sec` top-100 trên server 512GB RAM vs `23.7 q/s` cho Lucene BM25 mỗi thread CPU `[10]` §5.4).
5. **Giới hạn**: Chi phí tiền xử lý vector index lớn (21M đoạn tốn 8.8 giờ trên 8 GPU + 8.5 giờ dựng FAISS HNSW vs 30 phút dựng Lucene BM25 `[10]` §5.4); DPR kém ở từ khóa hiếm / mã hiệu chính xác và suy giảm khi chuyển miền zero-shot ngoài tập huấn luyện `[22]`. Naive RAG nối thẳng K đoạn dễ ngập nhiễu và bịa thông tin `[1]`.
6. **Chi phí tính toán & độ trễ**: Mã hóa câu hỏi bi-encoder ~5–30 ms trên CPU (với model nhỏ 22M–118M), tìm kiếm FAISS `IndexFlatL2` trên vài chục nghìn chunk học tập < 5 ms; nhưng dung lượng RAM index tỷ lệ thuận với `N * d * 4 bytes`.
7. **Bộ dữ liệu & Đánh giá**: Natural Questions (NQ), TriviaQA, WebQuestions, CuratedTREC, SQuAD v1.1 (`Top-K Retrieval Accuracy`, `Exact Match` `[10]`); MSMARCO NLG, FEVER, SearchQA/Jeopardy (`Q-BLEU-1`, label accuracy `[8]`).
8. **Điều kiện áp dụng hiệu quả**: Kho văn bản sạch, đồng nhất ngôn ngữ với tập huấn luyện encoder, câu hỏi tìm kiếm 1 đoạn thông tin độc lập (single-hop).
9. **Phù hợp với StudyMap**: **BẮT BUỘC làm xương sống tầng cơ sở, nhưng KHÔNG dùng Naive RAG đơn độc**. Mặc dù **production đã dùng FPT `Vietnamese_Embedding` (`1024d`, `08`)**, cấu hình mặc định trong mã nguồn (`BE/shared/config.py:30`) vẫn là encoder tiếng Anh `all-MiniLM-L6-v2` (chỉ đạt `9.65` trên VN-MTEB `[33]`) và `memory_index.json` bị trôi nhãn — cần đổi mặc định fallback sang `m-e5-small` (384d cho local CPU) hoặc chuẩn hóa `embedding_identity()` khi dùng `1024d` API.
10. **Rủi ro hồi quy**: Nếu đổi model embedding (ví dụ 384d -> 768d/1024d) mà không re-index đồng bộ toàn bộ FAISS (`memory_index.faiss` và `index.faiss`) + vô hiệu hóa semantic cache cũ (`BE/app/clients/llm_factory.py:1092-1142`), hệ thống sẽ crash lệch chiều hoặc trả ngữ cảnh sai hoàn toàn.

---

### 5.2. Hybrid Retrieval & Reciprocal Rank Fusion (`Cormack et al. [9]`, `BGE-M3 Sparse+Dense [30]`)

1. **Bài toán giải quyết**: Dense retrieval bắt tốt diễn đạt đồng nghĩa nhưng yếu ở thực thể hiếm, tên riêng, thuật ngữ chuyên ngành, mã môn học hay từ khóa chính xác; ngược lại BM25 chuẩn từ khóa nhưng mù ngữ nghĩa và nhạy với khác biệt hình thái từ `[10], [22]`. Ngoài ra, các mô hình khác nhau xuất ra thang điểm thô không chuẩn hóa được (ví dụ cosine vs BM25 unbounded score), khiến gộp điểm trực tiếp (`CombMNZ`) mất ổn định `[9]`.
2. **Nguyên lý toán học / thuật toán**:
   - **Reciprocal Rank Fusion (RRF) `[9]`**: Với tập bảng xếp hạng `R`, mỗi xếp hạng `r in R` ánh xạ tài liệu `d` sang thứ hạng `r(d) in 1..|D|`:
     `RRFscore(d) = sum_{r in R} 1 / (k + r(d))`
     trong đó hằng số làm mịn `k = 60` giảm tác động thái quá của việc một hệ thống đứng hạng #1 cá biệt nhưng hệ thống khác xếp thấp (`[9]` §1), đồng thời giữ ảnh hưởng đóng góp của các hạng dưới thay vì tắt nhanh như hàm mũ.
   - **Unified Hybrid Embedding (`BGE-M3 [30]`)**: Một encoder duy nhất xuất đồng thời Dense (`e_p = norm(H_p[0])`), Learned Lexical Sparse (`w_{qt} = ReLU(W_lex^T H_q[i])`, `s_lex = sum_{t in q cap p} w_{qt} * w_{pt}`), và Multi-Vector ColBERT-style (`s_rank = w_1 s_dense + w_2 s_lex + w_3 s_mul` `[30]` Eq. 1).
3. **Kiến trúc**: Truy vấn chạy song song nhánh sparse (BM25 / `BM25Okapi`) và nhánh dense (FAISS) thu về candidate pool -> hợp nhất thứ hạng bằng RRF (hoặc weighted RRF như `EnsembleRetriever`) -> chuyển sang Reranker.
4. **Điểm mạnh**: RRF không cần dữ liệu huấn luyện hay chuẩn hóa điểm; trên 4 bộ TREC (`TREC-3`, `TREC-5`, `TREC-9`, `TREC Robust`) và `LETOR 3` (583.850 cặp query-doc), RRF vượt trội `Condorcet Fuse` (p <= 0.008) và vượt hệ thống đơn lẻ tốt nhất 4%–5% `[9]`. Trong `BGE-M3`, kết hợp `Dense+Sparse` nâng nDCG@10 MIRACL từ `69.2` lên `70.4` (`+1.2`) không tốn thêm tải ColBERT nặng `[30]` Table 1.
5. **Giới hạn**: RRF bỏ qua độ lớn chênh lệch điểm tin cậy (margin giữa rank 1 và rank 2 bằng nhau về mặt công thức); với tiếng Việt, BM25 dựa vào tokenizer theo khoảng trắng sẽ phân mảnh từ ghép ("học máy", "tâm lý học", "hệ điều hành") nếu thiếu tách từ.
6. **Chi phí tính toán & độ trễ**: BM25 trong bộ nhớ trên vài chục nghìn chunk + RRF tốn < 5 ms CPU, chi phí bổ sung gần như bằng 0 so với encode neural.
7. **Bộ dữ liệu & Đánh giá**: TREC-3/5/9/Robust, LETOR 3 (`MAP` `[9]`), BEIR 18 datasets (`nDCG@10`, `Capped Recall@100` `[22]`), MIRACL (`nDCG@10` `[30]`).
8. **Điều kiện áp dụng hiệu quả**: Luôn nên dùng làm mặc định cho kho tài liệu hỗn hợp văn bản tự nhiên + thuật ngữ chuyên môn + tên riêng.
9. **Phù hợp với StudyMap**: **RẤT PHÙ HỢP & ĐÃ CÀI ĐẶT** (`BE/app/domains/retrieval/hybrid.py`, `ensemble_retriever.py`; `ENABLED` trên production với `HYBRID_TOP_K=6`). Tuy nhiên, StudyMap phải nâng cấp `_tokenize` (`hybrid.py:84-105`) hỗ trợ tách từ ghép tiếng Việt và chuẩn hóa validator cho `FPT Vietnamese_Embedding` / fallback local để mọi triển khai đều có tín hiệu dense chuẩn thay vì tụt về `all-MiniLM-L6-v2`.
10. **Rủi ro hồi quy**: Đổi trọng số BM25/FAISS (`0.4`/`0.6`) hoặc đổi tokenizer BM25 làm thay đổi tập ứng viên vào `VerifyContext` và `CRAG`; cần cố định tham số `inner_k >= 20` để tài liệu chuẩn không bị rơi khỏi cửa sổ hợp nhất trước rerank.

---

### 5.3. Modular RAG Architecture (`Gao et al. [2]`, `Survey [1]`)

1. **Bài toán giải quyết**: Sự bùng nổ các kỹ thuật tiền/hậu truy hồi, nguồn dữ liệu dị thể (text, bảng, KG) và nhu cầu kiểm soát vòng lặp/rẽ nhánh vượt khỏi khuôn mẫu tuyến tính `Retrieve -> Read` hay `Pre -> Retrieve -> Post -> Generate`, gây khó bảo trì, gỡ lỗi và tái cấu hình theo bài toán thực tế `[2]` §I.
2. **Nguyên lý / Phân cấp**: Hệ thống được biểu diễn dưới dạng đồ thị tính toán 3 tầng `G = {q, D, M, {M_s}, {O_p}}` (`[2]` Eq. 5): **L1 Module** (6 module: `Indexing`, `Pre-retrieval`, `Retrieval`, `Post-retrieval`, `Generation`, `Orchestration`) -> **L2 Sub-module** -> **L3 Operator (`f_theta`)**. Quá trình phối hợp tạo thành RAG Flow `F = (M_{phi_1}, ..., M_{phi_n})` thuộc 4 mẫu cấu trúc chính: **Linear**, **Conditional**, **Branching** (Pre/Post-retrieval), **Loop** (Iterative, Recursive, Adaptive/Active) và **Tuning** (Retriever/Generator/Dual FT) `[2]` §V.
3. **Kiến trúc**: Xem bảng checklist đối chiếu đầy đủ 6 module & 4 flow patterns tại Mục 4 của báo cáo này.
4. **Điểm mạnh**: Tái sử dụng cao, tách biệt trách nhiệm từng operator, dễ đo kiểm từng chặng (component-level diagnostics `[6]`) và thay thế model/operator theo cấu hình tài nguyên `[2]`.
5. **Giới hạn**: Tăng độ phức tạp điều phối trạng thái đồ thị; nối sai hoặc bật nhiều loop/branch không kiểm soát làm bùng nổ độ trễ và chi phí LLM `[2]`.
6. **Chi phí tính toán & độ trễ**: Phụ thuộc trực tiếp vào flow pattern được chọn (`Linear` 1x; `Branching/Loop` `k`x lượt gọi retriever/LLM).
7. **Bộ dữ liệu & Đánh giá**: Tổng hợp trên nhiều tác vụ QA/tóm tắt/fact-checking (RGB, RECALL, CRUD, RAGAs, ARES `[1]` Table IV).
8. **Điều kiện áp dụng hiệu quả**: Hệ thống sản phẩm cần tùy biến linh hoạt giữa nhiều loại truy vấn (tóm tắt tổng quan vs hỏi chi tiết vs suy luận sâu) trên cùng kho tài liệu.
9. **Phù hợp với StudyMap**: **PHÙ HỢP KIẾN TRÚC NỀN**. LangGraph của StudyMap (`wiring.py`, `query_graph.py`) đã đi đúng hướng Modular RAG, nhưng cần hoàn thiện tầng `Orchestration` (`Routing` + `Selection/Refinement`) và giữ nhánh mặc định gọn nhẹ để phù hợp EC2 CPU & quota LLM hạn chế.
10. **Rủi ro hồi quy**: Việc thêm node mới trong `query_graph.py` có thể phá vỡ cơ chế streaming token (lưu ý `HITL_ENABLED` hiện đã ép tắt `QUERY_STREAM_TOKENS = False` tại `query_graph.py:164`) hoặc làm sai chiều khớp `rerank_scores` khi cắt lọc chunk (`query_graph.py:553-556`).

---

### 5.4. Query Rewriting & Decomposition (`Ma et al. [11]`, `Gao et al. [2]` §IV-B)

1. **Bài toán giải quyết**: Câu hỏi tự nhiên của người dùng thường tối nghĩa, dài dòng, sai chính tả, chứa nhiều vế lồng nhau hoặc không khớp văn phong văn bản gốc, khiến truy hồi nguyên văn trên câu hỏi gốc bị hụt ngữ cảnh `[2], [11]`.
2. **Nguyên lý toán học / thuật toán**:
   - **Rewrite-Retrieve-Read (RRR) `[11]`**: Thêm hàm viết lại truy vấn `x_tilde = G_theta(x)` trước khi gọi retriever. Phiên bản huấn luyện dùng T5-large (`770M`) warm-up từ mẫu LLM lọc theo đúng đáp án `D_Train = {(x, x_tilde) | y_hat = y}`, rồi tối ưu bằng PPO (MDP 5-tuple, reward `R = R_lm - beta * KL(pi_theta || pi_0)` với `R_lm = EM + lambda_f F1 + lambda_h Hit`, `[11]` Eq. 4–6).
   - **Query Expansion & Transformation khác trong `[2]`**: `Multi-Query` sinh tập truy vấn đa góc nhìn `f_qe(q) = {q_1..q_n}`; `Sub-Query` phân rã *Least-to-Most* cho truy vấn tuần tự/song song; `HyDE` sinh văn bản giả định để đối khớp *answer-to-answer* embedding; `Step-Back Prompting` trừu tượng hóa câu hỏi khái niệm rộng hơn rồi gộp truy hồi `[2]` §IV-B.
3. **Kiến trúc**: `Query (x) -> Rewriter (Frozen LLM prompt hoặc T5 fine-tuned) -> Query mới / Sub-queries -> Retriever -> LLM Reader([doc, x_tilde])`.
4. **Điểm mạnh**: Tăng recall rõ rệt trên câu hỏi đuôi dài (*long-tail*), câu hỏi đa nghĩa (`AmbigNQ`, `PopQA`) và câu hỏi trắc nghiệm nhiều nhiễu (`MMLU`) mà không cần sửa đổi mô hình retriever hay reader đóng `[11]`.
5. **Giới hạn**: Fine-tune rewriter RL giảm khả năng khái quát hóa ngoài miền (`[11]` Limitations); gọi LLM viết lại cho *mọi* câu hỏi đơn giản gây lãng phí 1 LLM call không cần thiết và có thể làm loãng ý định gốc nếu mở rộng quá đà (`[2]` §IV-B.1); `HyDE` có rủi ro bịa thông tin giả làm lệch vector tìm kiếm nếu LLM không rành chủ đề chuyên sâu tiếng Việt.
6. **Chi phí tính toán & độ trễ**: LLM-based rewriter tốn thêm +1 lượt sinh (200–1000 ms+ tùy API/local 7B), hoặc ~770M T5 forward pass nếu chạy model chuyên dụng.
7. **Bộ dữ liệu & Đánh giá**: HotpotQA, AmbigNQ (1000 test), PopQA, MMLU (`EM`, `F1`, `Hit` `[11]`).
8. **Điều kiện áp dụng hiệu quả**: Khi truy hồi lần đầu cho điểm thấp (như sau cổng CRAG) hoặc câu hỏi hội thoại có đại từ thay thế cần khử nhập nhằng ngữ cảnh.
9. **Phù hợp với StudyMap**: **PHÙ HỢP CÓ ĐIỀU KIỆN (Conditional only)**. Hiện StudyMap đã đặt rewrite sau bước chấm điểm CRAG (`query_rewrite.py:14-40`) là hợp lý để tránh tốn quota LLM cho câu dễ; **không nên** bật `HyDE` cho mọi truy vấn hay dùng RRR fine-tuned T5 770M trên EC2 CPU nhỏ. Cần nâng cấp prompt của `query_rewrite.py` biết tách `Sub-Query` (tối đa 2 truy vấn con) khi câu hỏi chứa từ nối so sánh/nhiều thực thể.
10. **Rủi ro hồi quy**: Rewrite sai thực thể (ví dụ tự đoán sai tên thuật ngữ tiếng Việt sang tiếng Anh) sẽ kéo toàn bộ vòng retry CRAG lệch hướng; câu hỏi có ngữ cảnh riêng tư tuyệt đối không nên log/cache chung khi rewrite (`cache_key` trong `query_graph.py:617-618`).

---

### 5.5. Multi-hop QA & Interleaved Reasoning (`IRCoT [12]`, `HotpotQA [13]`, `MuSiQue [14]`, `2WikiMultiHopQA [15]`)

1. **Bài toán giải quyết**: Nhiều câu hỏi đòi hỏi tổng hợp thông tin nằm rải rác ở 2–4 tài liệu khác nhau mà đoạn văn mục tiêu chứa đáp án lại không chia sẻ trực tiếp từ khóa với câu hỏi gốc (chỉ kết nối qua thực thể cầu nối — *bridge entity* — hoặc cần đối chiếu thuộc tính hai đối tượng) `[12], [13]`. Một lần truy hồi đơn dựa trên câu hỏi gốc sẽ hụt hẳn các đoạn ở bước nhảy 2+ `[12]`.
2. **Nguyên lý & Thuật toán (`IRCoT [12]`)**: Xen kẽ hai bước lặp cho đến khi CoT sinh `"answer is:"` hoặc chạm ngưỡng bước tối đa (8 bước trong thực nghiệm):
   1) *Retrieve-guided Reason*: sinh **duy nhất 1 câu CoT tiếp theo** (bỏ phần sinh thừa) dựa trên `Question + toàn bộ đoạn văn đã gom + các câu CoT trước đó`;
   2) *CoT-guided Retrieve*: lấy chính câu CoT vừa sinh làm truy vấn mới gọi base retriever (BM25) gom thêm đoạn văn vào tập ngữ cảnh (giới hạn tổng đoạn <= 15).
3. **Đặc điểm 3 bộ benchmark chuẩn để tránh "đường tắt suy luận"**:
   - **HotpotQA `[13]`** (113k câu hỏi crowdsource trên Wikipedia): 2 loại `bridge` và `comparison`, kèm nhãn `supporting facts` mức câu; tuy nhiên nhiều câu có thể bị đoán đúng không cần suy luận nối chuỗi (`disconnected reasoning` `[14]`).
   - **2WikiMultiHopQA `[15]`** (192.606 mẫu; 12.576 dev/test): ghép text Wikipedia + đồ thị Wikidata theo 4 dạng (`comparison`, `inference`, `compositional`, `bridge-comparison`) với đồ thị bằng chứng `(s, r, o)` bắt buộc cả 2 đoạn thỏa mãn điều kiện không rò rỉ đáp án chéo (`p` không chứa `e2`, `p1` không chứa `e`).
   - **MuSiQue `[14]`** (~25K `MuSiQue-Ans` 2–4 hops theo 6 cấu trúc DAG + ~50K `MuSiQue-Full` có cặp unanswerable): áp đặt **điều kiện MuSiQue** buộc mọi câu hỏi con `q_i` không thể giải nếu thiếu đáp án tiền nhiệm `q_j`, giảm mạnh *disconnected reasoning (DiRe)* và tăng khoảng cách người-máy gấp 3x so với HotpotQA/2Wiki `[14]`.
4. **Điểm mạnh**: IRCoT cải thiện recall +11–21 điểm và +15 F1 so với one-step retrieval trên HotpotQA/2Wiki/MuSiQue/IIRC, giảm lỗi sự thật CoT tới 50%, và ngay cả Flan-T5-XL (3B) dùng IRCoT vượt GPT-3 (175B) one-step retrieval `[12]` §1.
5. **Giới hạn**: Cần LLM có khả năng CoT tốt (yếu dần dưới 20B `[12]` Limitations), đòi hỏi context window đủ dài chứa cả few-shot CoT lẫn ~15 đoạn trích, và **gọi LLM lặp riêng cho từng câu CoT** -> rất tốn latency & quota.
6. **Chi phí tính toán & độ trễ**: Tốn gấp 3–8x số lượt gọi LLM và retrieval so với single-step (`2.81–4.69 steps`, độ trễ gấp ~3.3x–8.8x trên GPT-3.5 / Flan-T5-XL `[3]` Table 1).
7. **Bộ dữ liệu & Đánh giá**: HotpotQA, 2WikiMultiHopQA, MuSiQue, IIRC (`EM`, `F1`, `Joint EM`, `Support F1`, `Optimal Recall under fixed budget` `[12], [13], [14], [15]`).
8. **Điều kiện áp dụng hiệu quả**: Dành riêng cho câu hỏi phân tích sâu/liên chương đa bước sau khi bộ định tuyến xác nhận 1-step thất bại hoặc phức tạp.
9. **Phù hợp với StudyMap**: **KHÔNG KHUYẾN NGHỊ bật IRCoT vòng lặp mở cho mọi truy vấn trên StudyMap** vì cả model local nhỏ (`qwen2.5:7b-instruct`) lẫn API production (`gpt-oss-120b` với `AI_TIMEOUT_SEC=110`, quota hạn chế) đều khó chịu tải 4–8 vòng gọi CoT nối tiếp cho mỗi lần hỏi. Nên thay bằng **bounded 2-step decomposition** (tối đa 2 sub-queries khi câu hỏi dạng so sánh/đa bước) hoặc dùng chuẩn thiết kế *unanswerable/bridge-check* từ `[14]` cho bộ test nội bộ.
10. **Rủi ro hồi quy**: Trên mô hình 7B không có 8K demonstrations chuẩn, CoT ở bước 1 nếu suy diễn sai thực thể cầu nối sẽ kéo chuỗi truy hồi sau đi chệch hoàn toàn (*error propagation*) và vượt `AI_TIMEOUT`.

---

### 5.6. Adaptive-RAG (`Jeong et al. [3]`)

1. **Bài toán giải quyết**: Áp dụng RAG 1 bước hay đa bước cho *mọi* câu hỏi gây lãng phí tài nguyên cho câu dễ (và thậm chí tụt độ chính xác do nhiễu context), trong khi bỏ truy hồi hay chỉ truy hồi 1 bước lại gãy ở câu hỏi mới hoặc multi-hop `[3]` §1, §3.2.
2. **Nguyên lý & Thuật toán**: Huấn luyện một bộ phân loại độ phức tạp nhỏ (`o = Classifier(q)`, mô hình T5 kích thước Small `60M` / Base `223M` / Large `770M`) ánh xạ câu hỏi `q` sang 3 chiến lược (`A`: Non-Retrieval `LLM(q)`; `B`: Single-step `LLM(q, d)`; `C`: Multi-step iterative `IRCoT`):
   - Tự động gán nhãn huấn luyện từ 2 nguồn (không cần gán nhãn tay): (1) chạy thử 3 chiến lược để gán nhãn tối giản nhất trả lời đúng (*silver labels*, ưu tiên `A > B > C`); (2) dùng *dataset inductive bias* (`single-hop -> B`, `multi-hop -> C`) cho các câu cả 3 đều sai (`[3]` §3.2).
3. **Kiến trúc**: `Query q -> Complexity Classifier -> Router -> Nhánh A / Nhánh B / Nhánh C -> Answer`.
4. **Điểm mạnh**: Hiệu quả vượt trội chi phí: trên hỗn hợp 6 tập single-hop & multi-hop với GPT-3.5 Turbo, Adaptive-RAG đạt `48.97 Acc / 50.91 F1` với chỉ `1.03 step` và `1.46x` thời gian relative, so với Multi-step cố định (`49.70 Acc / 50.87 F1` nhưng tốn `2.81 steps` và `3.33x` thời gian) `[3]` Table 1. Thời gian thực tế đo được: nhãn `A` 0.35s, `B` 3.08s, `C` 27.18s (`[3]` Table 3).
5. **Giới hạn**: Bộ phân loại T5-large mới đạt accuracy phân loại chung `54.52%`: nhầm `C` thành `B` (~31%), nhầm `B` thành `C` (~23%), và nhầm `A` thành `B` (~47%) (`[3]` Fig. 3, Table 4). Khoảng cách với Oracle còn lớn (`48.97` vs `58.57 Acc` trên GPT-3.5 `[3]` Table 1). Ngoài ra nhánh `A` (không truy hồi) giả định LLM đã biết sẵn sự thật trong trọng số — **không đúng với tài liệu riêng tư của người dùng StudyMap**.
6. **Chi phí tính toán & độ trễ**: T5-Small (`60M`) cho F1 gần tương đương Large (`45.83` vs `46.94` `[3]` Table 6), suy luận nhẹ trên CPU nếu lượng hóa/ONNX, nhưng phải tự thu thập dữ liệu silver-label cho miền riêng.
7. **Bộ dữ liệu & Đánh giá**: SQuAD v1.1, NQ, TriviaQA (single-hop) + MuSiQue, HotpotQA, 2WikiMultiHopQA (multi-hop) (`EM`, `F1`, `Acc`, `Steps`, `Relative Time` `[3]`).
8. **Điều kiện áp dụng hiệu quả**: Hệ thống tiếp nhận dòng truy vấn hỗn hợp giữa câu kiến thức phổ thông, câu hỏi tra cứu 1 đoạn và câu hỏi phân tích nhiều bước.
9. **Phù hợp với StudyMap**: **PHÙ HỢP VỀ NGUYÊN LÝ ĐỊNH TUYẾN, NHƯNG KHÔNG DÙNG NHÁNH "NO-RETRIEVAL" CHO TÀI LIỆU HỌC TẬP RIÊNG TƯ**. Với StudyMap, định tuyến nên chuyển thành: `(A) Structural/Overview -> MemoryTree` (tóm tắt chương/toàn bài), `(B) Single-step -> Hybrid + Rerank`, `(C) Multi-hop -> Bounded Sub-Query (tối đa 2 bước)`, thay thế cho danh sách chuỗi tĩnh ở `supervisor_node` (`query_graph.py:943-950`).
10. **Rủi ro hồi quy**: Nếu bộ phân loại gán nhầm câu hỏi về bài giảng riêng tư sang nhánh "No Retrieval" (`A`), mô hình sẽ trả lời theo trí nhớ chung dẫn đến hallucination 100% không căn cứ trên tài liệu người học.

---

### 5.7. Corrective RAG (`CRAG - Yan et al. [4]`)

1. **Bài toán giải quyết**: Truy hồi sai hoặc nhiễu kéo theo sinh sai (*hallucination*) do generator gắn chặt với đầu ra của retriever (`P(Y|X) = P(D|X)P(Y, D|X)` `[4]` Eq. 1).
2. **Nguyên lý & Thuật toán (`[4]` §4, Algorithm 1)**:
   - **Lightweight Retrieval Evaluator**: Fine-tune `T5-large (0.77B)` chấm điểm từng cặp `(x, d_i)` (nhẹ hơn Self-RAG LLaMA2-7B Critic ~9x và vượt ChatGPT prompting ở tác vụ đánh giá relevance `[4]` §4.2, Table 4).
   - **3 hành động kích hoạt theo 2 ngưỡng (trên/dưới)**:
     - `Correct` (có >= 1 tài liệu vượt ngưỡng trên): lọc nhiễu nội bộ qua **Knowledge Refinement (`decompose-filter-recompose`)** — tách tài liệu thành các đoạn nhỏ 1–2 câu (*knowledge strips*), dùng lại evaluator lọc strip đạt điểm, rồi ghép nối lại thành `k_in`.
     - `Incorrect` (mọi tài liệu dưới ngưỡng dưới): loại bỏ toàn bộ tài liệu nội bộ, viết lại truy vấn thành từ khóa -> tìm kiếm Web ngoài (ưu tiên Wikipedia) -> lọc knowledge strip thành `k_ex`.
     - `Ambiguous` (mức trung gian): kết hợp cả `k_in + k_ex` nhằm giảm độ nhạy vào sai số của evaluator (`[4]` §4.3 Discussion).
3. **Kiến trúc**: `Query x -> Base Retriever -> Retrieval Evaluator -> Action Trigger {Correct, Incorrect, Ambiguous} -> [Knowledge Refinement / Web Search] -> Arbitrary Generator`.
4. **Điểm mạnh**: Plug-and-play cho mọi generator đóng/mở; độ trễ sinh từ tăng khiêm tốn (`0.512s` vs `0.363s` của RAG chuẩn, `27.2` vs `26.5 TFLOPs/token` `[4]` Table 6), kết hợp với Self-RAG tạo `Self-CRAG` đạt `61.8%` trên PopQA (`[4]` Table 5), chống tụt dốc khi retriever kém (`[4]` Fig. 3).
5. **Giới hạn**: Phải fine-tune evaluator ngoài theo miền (`[4]` §6 Limitations); hành động `Incorrect` phụ thuộc vào API Web Search công khai — **không hợp lệ khi kho tài liệu là tài liệu học tập riêng tư nội bộ** hoặc yêu cầu khép kín không pha kiến thức ngoài Web.
6. **Chi phí tính toán & độ trễ**: Evaluator 0.77B đánh giá 10 đoạn mất ít tài nguyên trên GPU nhưng **vẫn quá nặng (~3GB fp32) cho backend EC2 nhẹ không GPU**; bước `Knowledge Refinement` chạy lại evaluator lên nhiều knowledge strips sẽ làm tăng gấp đôi số lần chấm điểm.
7. **Bộ dữ liệu & Đánh giá**: PopQA (`Accuracy`), Biography (`FactScore`), PubHealth (`Accuracy`), ARC-Challenge (`Accuracy`) `[4]`.
8. **Điều kiện áp dụng hiệu quả**: Kho tri thức tĩnh thiếu độ phủ cho câu hỏi mở, cho phép tìm kiếm web bù đắp, và có sẵn GPU nhỏ cho T5-large hoặc cross-encoder thay thế.
9. **Phù hợp với StudyMap**: **PHÙ HỢP MỘT PHẦN VÀ ĐÃ CÓ SƯỜN CƠ BẢN, CẦN CHỈNH SỬA**. StudyMap khai báo `crag_enabled=True` ở mặc định mã (`config.py:205`, **`ENABLED` theo mặc định mã; production: TẮT `CRAG_ENABLED=0` theo `08` §2**) với `RewriteQuery` loop cục bộ (không gọi web search là đúng đắn để giữ tính trung thực tài liệu riêng), nhưng hiện `grading.py:22-64` chỉ là tỷ lệ trùng từ khóa + điểm reranker và **thiếu hẳn bước Knowledge Refinement (lọc câu/strip liên quan `[4]` §4.4)** khiến toàn bộ chunk 1200 ký tự nhiều nhiễu vẫn lọt vào `ContextBuilder`.
10. **Rủi ro hồi quy**: Đặt `crag_relevance_threshold=0.25` trên điểm lexical overlap thô (`grading.py`) rất dễ kích hoạt vòng lặp `RewriteQuery` giả trên câu hỏi paraphrase tiếng Việt (không trùng mặt chữ với chunk dù ngữ nghĩa đúng), gây lặp vô ích 2 lượt retry LLM & rerank.

---

### 5.8. Self-RAG (`Asai et al. [5]`)

1. **Bài toán giải quyết**: RAG tiêu chuẩn luôn truy hồi cố định Top-K đoạn cho mọi truy vấn (làm giảm tính sáng tạo/đa dạng và đưa nhiễu vào câu không cần truy hồi), đồng thời không kiểm soát được mức độ câu trả lời bám sát bằng chứng ở từng mệnh đề `[5]` §1, §3.
2. **Nguyên lý & Thuật toán (`[5]` §3)**: Mở rộng từ vựng của LLM sinh với 4 nhóm **Reflection Tokens**:
   - `Retrieve` (`{yes, no, continue}`): quyết định có truy hồi trước khi sinh đoạn `y_t`.
   - `ISREL` (`{relevant, irrelevant}`): đánh giá đoạn `d` có ích cho `x` không.
   - `ISSUP` (`{fully supported, partially supported, no support}`): đánh giá đoạn sinh `y_t` có được `d` hỗ trợ không.
   - `ISUSE` (`{5..1}`): đánh giá độ hữu ích tổng thể của phản hồi.
   - Quy trình 2 pha: dùng GPT-4 tạo 4k–20k nhãn reflection token -> huấn luyện Critic `C` (LLaMA2-7B) -> gắn nhãn tự động 150k mẫu sinh liệu `D_gen` -> fine-tune Generator `M` (`LLaMA2-7B/13B`). Lúc suy luận chạy **segment-level beam search** song song trên từng đoạn trong `K` đoạn và chấm lại theo tổng trọng số `f(y_t, d, Critique) = p(y_t | x, d, y_{<t}) + sum_G w_G s_t^G` (`[5]` Eq. 3–4).
3. **Kiến trúc**: `Input -> M sinh Retrieve token -> [Nếu Yes: Retrieve K docs -> M xử lý song song K luồng sinh y_t + ISREL + ISSUP + ISUSE -> Beam search chọn nhánh tối ưu]`.
4. **Điểm mạnh**: Cho phép tùy chỉnh đánh đổi giữa độ bám sát (`citation precision`) và độ trôi chảy (`MAUVE`) ngay lúc inference bằng chỉnh trọng số `w_G` hay ngưỡng xác suất `Retrieve=Yes` không cần train lại (`[5]` Fig. 3b–c); vượt LLaMA2/ChatGPT trên PopQA, PubHealth, Bio, ASQA (`[5]` §5.1).
5. **Giới hạn**: Đòi hỏi GPU lớn để fine-tune & phục vụ LLaMA2-7B/13B (`150k` mẫu distill GPT-4); suy luận giải mã theo cây trên `K` đoạn song song đẩy chi phí lên `26.5 ~ 132.4 TFLOPs/token` (`[4]` Table 6), gấp tới 5 lần RAG chuẩn; vẫn không miễn nhiễm hoàn toàn lỗi trích dẫn sai (`[5]` Ethical Concerns).
6. **Chi phí tính toán & độ trễ**: Quá nặng cho CPU / model 7B chưa fine-tune reflection tokens; độ trễ biến thiên và cao gấp ~2x–5x RAG cơ bản `[4]` Table 6.
7. **Bộ dữ liệu & Đánh giá**: PubHealth, ARC-Challenge (`Accuracy`), PopQA & TriviaQA (`Inclusion Acc`), Biography (`FactScore`), ALCE-ASQA (`str-em`, `MAUVE`, `Citation P/R`) `[5]`.
8. **Điều kiện áp dụng hiệu quả**: Có hạ tầng GPU tự host/fine-tune LLM nguồn mở, lượng truy vấn lớn cần tự chủ quyết định truy hồi vs sinh mở mà không dùng evaluator ngoài.
9. **Phù hợp với StudyMap**: **KHÔNG KHUYẾN NGHỊ CHO STUDYMAP**. StudyMap dùng API ngoài (`gpt-oss-120b` trên prod, `qwen2.5:7b-instruct` cho dev/local) bị giới hạn quota/latency & không tự fine-tune reflection vocabulary cho tiếng Việt, cũng không cần cây beam search song song `K` luồng. Cơ chế kiểm soát hậu kiểm có thể đạt được rẻ hơn nhiều thông qua `CRAG + VerifyContext (NLI) + ALCE-style post-hoc citation check`.
10. **Rủi ro hồi quy**: Nếu cố giả lập Self-RAG bằng prompt cho mô hình 7B mà không fine-tune, tỷ lệ tuân thủ định dạng token phản chiếu kém và sinh thêm nhiều token rác, tăng chi phí latency mà không tăng độ trung thực.

---

### 5.9. Hierarchical Retrieval (`RAPTOR - Sarthi et al. [16]`)

1. **Bài toán giải quyết**: Cắt nhỏ cố định 100 từ rồi lấy Top-K đoạn rời rạc làm mất khả năng hiểu bức tranh toàn cảnh hoặc tổng hợp xuyên suốt cả chương/cuốn sách dài `[16]` §1.
2. **Nguyên lý & Thuật toán (`[16]` §3)**:
   - Tách văn bản thành các chunk lá 100 tokens (giữ trọn ranh giới câu).
   - Lặp đệ quy **Embed (SBERT) -> Giảm chiều (UMAP với `n_neighbors` cấp toàn cục rồi cục bộ) -> Phân cụm mềm (GMM chọn số cụm tối ưu theo `BIC = ln(N)k - 2 ln(L_hat)`) -> Tóm tắt cụm bằng LLM (`gpt-3.5-turbo`, tỷ lệ nén ~72%, trung bình 6.7 node con/cha thành tóm tắt ~131 tokens `[16]` App. C)** -> Tái nhúng làm node tầng trên cho đến khi không thể phân cụm tiếp.
   - Hai chế độ truy vấn: **Tree Traversal** (duyệt từng tầng từ gốc xuống lá lấy top-k mỗi tầng) và **Collapsed Tree** (trải phẳng toàn bộ cây mọi tầng vào cùng 1 vector index rồi lấy top-k đến ngưỡng `2000 tokens` — luôn cho kết quả tốt hơn Tree Traversal vì tự động khớp độ chi tiết phù hợp cho từng câu hỏi `[16]` §3 Fig. 3).
3. **Kiến trúc**: Cây phân cấp nhiều tầng (từ câu chữ chi tiết ở tầng 0 đến tóm tắt chủ đề trừu tượng ở tầng ngọn) dựa trên tương đồng ngữ nghĩa (không phụ thuộc thứ tự tuyến tính văn bản).
4. **Điểm mạnh**: Đánh bại BM25, DPR, và các phương pháp đọc dài trên 3 bộ đọc hiểu sách/bài báo dài (QuALITY GPT-4 đạt `82.6%` vs `62.3%` CoLISA; Hard subset `76.2%` vs `54.7%` `[16]` Table 7); truy xuất đồng thời cả tóm tắt vĩ mô lẫn chi tiết vi mô trong Collapsed Tree; chi phí xây cây tăng tuyến tính theo độ dài văn bản (`[16]` App. A).
5. **Giới hạn**: Đòi hỏi **hàng chục/trăm lời gọi LLM để tóm tắt các cụm ngay lúc ingest** mỗi tài liệu; phân tích cho thấy `~4%` node tóm tắt sinh ra chứa hallucination nhỏ suy diễn ngoài văn bản (`[16]` App. E); mỗi khi tài liệu cập nhật hoặc xóa nhẹ, cụm GMM phải tính lại cục bộ/toàn bộ; giả định phân phối Gaussian trong GMM không hoàn toàn khớp văn bản thưa `[16]` §3.
6. **Chi phí tính toán & độ trễ**: Lúc truy vấn rất nhanh (~FAISS trên toàn bộ node Collapsed Tree), nhưng lúc **indexing cực kỳ tốn LLM quota** (ví dụ tóm tắt hàng trăm cụm cho 1 giáo trình PDF) và thêm UMAP+GMM trên CPU lúc upload.
7. **Bộ dữ liệu & Đánh giá**: NarrativeQA, QASPER (bài báo khoa học), QuALITY (truyện dài 2k–8k tokens) (`BLEU-1/4`, `ROUGE-L`, `METEOR`, `F1`, `Accuracy` `[16]`).
8. **Điều kiện áp dụng hiệu quả**: Tài liệu cực dài (sách, luận văn, báo cáo tài chính/nghiên cứu), ít thay đổi sau khi nạp, nhiều câu hỏi mang tính chủ đề toàn cục, và có dư ngân sách LLM indexing.
9. **Phù hợp với StudyMap**: **CHƯA KHUYẾN NGHỊ triển khai RAPTOR đầy đủ lúc ingest ngay** vì ngân sách LLM của StudyMap hạn chế/miễn phí và người dùng upload tài liệu cá nhân liên tục cần phản hồi ingest nhanh (`processing -> ready`). Thay vào đó, StudyMap đã có `MemoryTree` (`memory/tree.py:965-1060`) khai thác trực tiếp cấu trúc heading Markdown sẵn có (`document/section/topic`) với chi phí LLM thấp hơn nhiều — chỉ nên tham khảo **cơ chế Collapsed Tree Retrieval** (tìm phẳng qua cả node lá chunk và node tóm tắt mục lục thay vì tách rời `RetrieveMemory` và `RetrieveFAISS` cứng nhắc).
10. **Rủi ro hồi quy**: Nếu gọi LLM tóm tắt mọi cụm GMM lúc upload trên quota miễn phí, hàng đợi ingest (`ingest_graph.py`) sẽ nhanh chóng chạm rate-limit/429 hoặc timeout, làm tài liệu người học bị treo không vào được trạng thái `ready`.

---

### 5.10. Context Compression (`RECOMP [17]`, `LongLLMLingua [18]`)

1. **Bài toán giải quyết**: Nạp nguyên nhiều đoạn văn dài vào prompt khiến suy luận LLM chậm, đắt tiền, loãng mật độ thông tin hữu ích và gặp hiện tượng thiên vị vị trí (*Lost in the Middle*) `[17], [18]`.
2. **Nguyên lý & Thuật toán**:
   - **RECOMP `[17]`**: Hai bộ nén nhẹ hơn LLM đích:
     - *Extractive Compressor*: Dual-encoder (`Contriever 110M`) chấm điểm tích vô hướng từng câu `s_i` trong Top-5 đoạn với truy vấn `x`, huấn luyện theo contrastive loss chọn câu làm tăng log-likelihood đáp án đúng của LLM (`Score(M, y_i, [s_j; x_i])` `[17]` §3.1).
     - *Abstractive Compressor*: Distill GPT-3.5 vào encoder-decoder (`T5-large 775M`), lọc mẫu theo điểm end-task thật và **trả về chuỗi rỗng `empty string` (Selective Augmentation)** nếu tóm tắt làm hại hiệu năng không retrieval (`[17]` Fig. 3 line 10–11).
   - **LongLLMLingua `[18]`**: Mở rộng LLMLingua qua 4 cơ chế trên một mô hình ngôn ngữ nhỏ (như `LLaMA-7B` hoặc `GPT-2 small` làm `M_S`):
     1) *Question-Aware Coarse Compression*: xếp hạng lại tài liệu bằng perplexity điều kiện đảo ngược `r_k = -(1/N_c) sum_i log p(x_que,restrict | x_doc_k)` (`[18]` Eq. 2) — đo xem tài liệu làm giảm độ bất định của câu hỏi đến đâu;
     2) *Document Reordering*: đẩy tài liệu `r_k` cao nhất lên vị trí ít mất thông tin nhất;
     3) *Contrastive Perplexity Token Compression*: giữ các token có hiệu `PPL(tok | prev) - PPL(tok | x_que, prev)` lớn (tăng mật độ từ khóa gắn với câu hỏi);
     4) *Dynamic Compression Ratio* & *Subsequence Recovery*.
3. **Kiến trúc**: Chèn giữa `Retrieval/Rerank` và `Generation` (tương ứng operator `f_comp` trong Modular RAG `[2]`).
4. **Điểm mạnh**: RECOMP nén còn 5%–10% token gốc (giảm chi phí/độ trễ mạnh) với sụt giảm hiệu năng < 10% (thậm chí vượt full-doc trên tập oracle vì loại bỏ nhiễu `[17]`); LongLLMLingua giữ/vượt độ chính xác trong khi cắt giảm ~4x–6x tokens prompt ở ngữ cảnh 10k+ tokens `[18]`.
5. **Giới hạn**:
   - `LongLLMLingua` chạy SLM tính perplexity phụ thuộc câu hỏi (*question-aware*) nên **phá bỏ hoàn toàn khả năng dùng lại KV-cache** khi nhiều câu hỏi dùng chung tài liệu và **tốn gấp 2x tính toán SLM** so với LLMLingua `[18]` Limitation #1; đầu ra token rời rạc khó đọc với người dùng `[2]` §IV-D.2; văn phong tiếng Việt dễ bị cắt sai dấu/từ ghép nếu SLM yếu tiếng Việt.
   - `RECOMP` extractive yêu cầu câu phải tương đối tự chứa ngữ nghĩa (*decontextualized* — thực nghiệm gắn thêm title Wikipedia vào mỗi câu `[17]` §3.1) và bản abstractive vẫn tiềm ẩn rủi ro hallucination khi tóm tắt lại.
6. **Chi phí tính toán & độ trễ**: LongLLMLingua đòi hỏi chạy 2 pass forward qua SLM (7B/GPT-2) trên toàn bộ ~13k context tokens -> bất khả thi trên backend nhẹ không GPU! Ngược lại, **RECOMP extractive dạng sentence-level cosine filtering** tái sử dụng chính embedding encoder nhẹ (hoặc API/cross-encoder câu) tốn rất ít tài nguyên local.
7. **Bộ dữ liệu & Đánh giá**: NQ, TriviaQA, HotpotQA, WikiText-103 (`EM`, `F1`, `Compression ratio` `[17]`); NQ Multi-document QA, MuSiQue, LongBench (`EM`, `F1`, `End-to-end latency`, `Token reduction` `[18]`).
8. **Điều kiện áp dụng hiệu quả**: LongLLMLingua phù hợp khi gọi API LLM đắt tiền với prompt > 6k–16k tokens và có GPU chạy SLM nén tại chỗ; RECOMP extractive phù hợp cho mọi hệ thống bị giới hạn `MAX_CONTEXT_CHARS` (như StudyMap giới hạn `5000 chars`).
9. **Phù hợp với StudyMap**:
   - **KHÔNG KHUYẾN NGHỊ `LongLLMLingua` cho StudyMap** (tốn GPU/RAM cho SLM tính contrastive perplexity, gãy KV-cache, và dễ làm hỏng cấu trúc ngữ pháp/trích dẫn tiếng Việt).
   - **KHUYẾN NGHỊ tinh lọc câu kiểu `RECOMP Extractive / CRAG Strip Filter`** bằng cách chấm điểm mức câu trong top chunks thông qua sentence embedding sẵn có (hoặc BM25+cosine nhẹ) trước bước `ContextBuilder`, giúp giữ tối đa chứng cứ sắc nét trong giới hạn `5000` ký tự của `query_graph.py:583`.
10. **Rủi ro hồi quy**: Lọc trích xuất câu quá tay dễ cắt mất câu tiền đề chứa chủ ngữ/đại từ thay thế ("Nó áp dụng cho..."), làm LLM hiểu nhầm nội dung nếu không giữ câu liền trước hoặc tiêu đề section (`header breadcrumb`).

---

### 5.11. Late Chunking (`Günther et al. [19]`)

1. **Bài toán giải quyết**: Trong Naive Chunking, cắt đoạn văn bản độc lập trước khi nhúng làm mất thông tin ngữ cảnh toàn cục và **đứt gãy đồng tham chiếu** (ví dụ câu *"It highlighted a 3% revenue growth"* mất tên công ty *"ACME Corp"* ở chunk đầu `[19]` Table 4). Dùng LLM viết thêm ngữ cảnh như Anthropic Contextual Retrieval `[19]` §4.5 lại quá đắt về chi phí gọi LLM lúc ingest.
2. **Nguyên lý toán học / thuật toán (`[19]` Algorithm 1 & 2)**:
   - Thay vì gọi `Model(c_i)` độc lập trên từng chunk, Late Chunking mã hóa toàn bộ văn bản dài `T` (hoặc từng *macro-chunk* tối đa `l_max` tokens với phần chồng lấn `omega` tokens trong **Long Late Chunking**) qua lớp Transformer của embedding model ngữ cảnh dài để thu được chuỗi token embeddings có ngữ cảnh `(theta_1, ..., theta_m)`.
   - Tiếp theo mới áp dụng hàm mean pooling theo ranh giới chỉ số token `(cuestart, cueend)` của từng chunk:
     `e_i = (1 / (cueend + 1 - cuestart)) * sum_{j=cuestart}^{cueend} theta_j`
   - Token không mang chữ (`[CLS]`, `[SEP]`, query/doc instruction prefix) được gộp vào chunk đầu/cuối (`[19]` §4.1). Phiên bản tinh chỉnh huấn luyện có thể dùng **Span Pooling** với InfoNCE loss trên cặp `(q, d, <start, end>)`.
3. **Kiến trúc**: `Tài liệu T -> Long-context Embedding Transformer -> Token Embeddings [m x d] -> Mean Pooling theo ranh giới Chunker -> FAISS`.
4. **Điểm mạnh**: Không cần LLM phụ, không tốn thêm tham số; tăng tương đối `+2.70%` đến `+3.63%` `nDCG@10` trung bình trên BeIR nhỏ (`[19]` §4.1), xử lý tốt ví dụ đồng tham chiếu tương đương Contextual Embedding (`0.8516` vs `0.8590` vs `0.6343` của Naive `[19]` Table 4).
5. **Giới hạn nghiêm trọng**:
   - **Phụ thuộc sống còn vào Long-Context Embedding Model** (như `jina-embeddings-v2/v3` `8192` tokens dùng ALiBi/RoPE `[19]` §2–3). Bảng 5 của `[19]` chứng minh mã hóa ngắn `192` tokens kém hơn rất xa `8192` tokens (`48.86` vs `91.36` nDCG@10 trên 2WikiMultiHopQA).
   - Bộ nhớ attention tăng theo bình phương độ dài macro-chunk trên transformer dài (`[19]` §3.1), tốn RAM/thời gian forward lớn hơn nhiều trên CPU nếu `l_max` lớn; ngược lại nếu đặt `l_max` nhỏ (256–512 tokens của model APE cũ) thì cửa sổ trượt mất luôn tầm nhìn toàn tài liệu và thậm chí trên tác vụ tìm câu/cụm cục bộ kiểu *needle-in-haystack*, Naive Chunking lại tốt hơn khi chunk lớn (`[19]` §4.2).
6. **Chi phí tính toán & độ trễ**: Không tăng chi phí truy vấn; chi phí ingest tăng mạnh RAM/CPU khi chạy chuỗi dài qua Transformer thay vì batch ngắn trên CPU nhỏ.
7. **Bộ dữ liệu & Đánh giá**: BeIR nhỏ (SciFact, NFCorpus, FiQA, ArguAna, TREC-COVID) và LongEmbed (NarrativeQA, 2WikiMultiHopQA, SummScreenFD, QMSum) bằng `nDCG@10` `[19]`.
8. **Điều kiện áp dụng hiệu quả**: Encoder hỗ trợ `>= 2048–8192` tokens (RoPE/ALiBi hoặc MCLS `[30]`), văn bản có nhiều đại từ/đồng tham chiếu liên đoạn và kích thước chunk nhỏ.
9. **Phù hợp với StudyMap**: **KHÔNG PHÙ HỢP VỚI ENCODER MẶC ĐỊNH TRONG MÃ**. Dù **production đã đặt `LATE_CHUNKING=0` (`08` §2)**, mặc định mã nguồn (`BE/shared/config.py:92, 195`) vẫn bật `late_chunking=True` (`ENABLED` theo mặc định mã) qua sliding window (`late_chunk.py:283`) kèm `add_special_tokens=False` — khi ghép với model ngữ cảnh ngắn (`all-MiniLM` / `vietnamese-bi-encoder` 256 tokens `[37]`) hoặc CLS-pooling (`bge-m3` `[30]`) sẽ làm sụp vector space (`suc_khoe_index.py:14`). Cần sửa mặc định mã thành `LATE_CHUNKING=0`; chỉ bật lại nếu dùng encoder mean-pooling ngữ cảnh dài (`>=2048` tokens RoPE/ALiBi `[19]`).
10. **Rủi ro hồi quy**: Bật `late_chunking` trên encoder APE 256/512 tokens có thể gây nhòe ngữ nghĩa biên cửa sổ trượt và tốn thời gian ingest gấp nhiều lần trên EC2 CPU không GPU.

---

### 5.12. Small-to-Big, Parent-Child & Retrieval Granularity (`ParentDocumentRetriever [35]`, `AutoMergingRetriever [36]`, `Dense X [20]`)

1. **Bài toán giải quyết**: Độ chi tiết tối ưu cho *truy hồi* (chunk nhỏ ít nhiễu, vector sắc nét không bị "nén quá mức") mâu thuẫn với độ chi tiết tối ưu cho *tổng hợp câu trả lời* (cần đoạn ngữ cảnh đủ rộng có tiền đề, giải thích, ví dụ xung quanh) `[19], [20], [35]`.
2. **Nguyên lý toán học / thuật toán**:
   - **ParentDocumentRetriever (`LangChain` `[35]`)**: Hai cấp tách rời (`child_splitter` tạo chunk con nhúng vào `vectorstore`; `parent_splitter` lưu đoạn cha hoặc toàn văn bản gốc vào `docstore`). Khi truy vấn, tìm top child chunks rồi ánh xạ ngược qua `id_key` trả về toàn bộ parent document tương ứng.
   - **AutoMergingRetriever (`LlamaIndex` `[36]`)**: Xây cây phân cấp các node lá-cha có liên kết `prev_node`/`next_node` và `parent_node`/`child_nodes`. Truy hồi vector ban đầu trả về node lá, sau đó lặp `while is_changed:` (`[36]` L189–191): (a) lấp node kề khuyết ở giữa (`_fill_in_nodes` nếu `cur.next_node == next.prev_node`); (b) tính tỷ lệ `ratio = len(parent_cur_children) / len(parent.child_nodes)` — nếu `ratio > simple_ratio_thresh` (mặc định `0.5`, `[36]` L41, L92), hợp nhất thay nhóm node con bằng **node cha** với điểm trung bình.
   - **Dense X Retrieval (`Chen et al. [20]`)**: Dùng **Proposition** (mệnh đề đơn nguyên tử, tối giản, **tự chứa ngữ nghĩa** đã giải đồng tham chiếu: *"The Leaning Tower of Pisa now leans at about 3.99 degrees"*) làm đơn vị đánh chỉ mục (`FACTOIDWIKI`: 256.9M propositions từ 41.4M passages `[20]` Table 1), tạo bằng `Propositionizer` (`Flan-T5-large` distill từ GPT-4 trên 42k mẫu `[20]` §3).
3. **Kiến trúc**: Hai lớp lưu trữ tách biệt (Retrieval Index mịn + Synthesis Docstore thô) đối với Parent-Child / AutoMerging; hoặc Pipeline chưng cất mệnh đề lúc ingest đối với Dense X.
4. **Điểm mạnh**:
   - `Dense X` đạt `+10.1` Recall@20 trung bình với unsupervised dense retrievers (Contriever) và `+2.7` với supervised DPR so với passage 100 từ, đồng thời nén chiều dài prompt QA giữ mật độ thông tin cao `[20]` §1, §5–6.
   - `ParentDocument` & `AutoMerging` không tốn bất kỳ LLM call nào lúc ingest, tận dụng hoàn toàn cấu trúc mục/đoạn vốn có của tài liệu học thuật, tránh rời rạc đoạn văn.
5. **Giới hạn**:
   - `Dense X` tốn một pha LLM/T5-large **chạy trên mọi đoạn văn lúc ingest**, tăng số vector lên ~6x (`256.9M` vs `41.4M` `[20]` Table 1) — phình RAM FAISS gấp 6 lần — và mới đánh giá trên Wikipedia tiếng Anh (`[20]` Limitations); tỷ lệ lỗi ~1.3% không trung thực và ~3.1% chưa tự chứa (`[20]` Table 2).
   - `ParentDocument` trả nguyên đoạn cha lớn dễ kéo cả nội dung thừa làm chạm trần `MAX_CONTEXT_CHARS=5000` nếu kích thước cha quá lớn.
6. **Chi phí tính toán & độ trễ**: `ParentDocument` / `AutoMerging` gần như `O(1)` tra cứu dictionary sau vector search; `Dense X` bất khả thi lúc ingest/RAM cho EC2 nhỏ (`6x` vector index + `770M` T5/LLM extraction).
7. **Bộ dữ liệu & Đánh giá**: NQ, TriviaQA, WebQ, SQuAD, EntityQuestions (`Recall@5/20`, `Exact Match` với FiD & LLaMA-2-7B `[20]`).
8. **Điều kiện áp dụng hiệu quả**: `ParentDocument` / `AutoMerging` cực tốt cho tài liệu có cấu trúc phân mục rõ ràng (giáo trình Markdown/DOCX/PDF đã chuẩn hóa heading trong StudyMap).
9. **Phù hợp với StudyMap**:
   - **RẤT KHUYẾN NGHỊ `Small-to-Big / AutoMerging` nhẹ dựa trên `chunking.py` + `MemoryNode` section**: Lưu child chunks (~400–500 chars) trong FAISS/BM25 để tăng độ sắc nét đối khớp, kèm con trỏ `parent_section_id` trỏ tới đoạn văn/tiểu mục đầy đủ (~1200–1800 chars) hoặc cơ chế merge ngưỡng `0.5` của `[36]`, vừa khớp kiến trúc Markdown hiện tại của StudyMap (`chunking.py`), vừa hoàn toàn không tốn LLM ingest!
   - **KHÔNG KHUYẾN NGHỊ `Dense X Propositionizer` ở Giai đoạn 1** vì tăng gấp 5–6x dung lượng index FAISS RAM và tốn LLM/model 770M lúc ingest trên EC2 nhỏ.
10. **Rủi ro hồi quy**: Nếu không giữ mapping 1-nhiều giữa chunk con và chunk cha trong `retrieved_chunk_ids`, nút `VerifyContext` (NLI) và nút `citation.py` (`[Nguồn: ..., đoạn id]`) có thể trỏ sai đoạn hoặc vượt trần `MAX_CONTEXT_CHARS=5000` khiến các đoạn hạng dưới bị `ContextBuilder` cắt cụt.

---

### 5.13. Citation Verification & Attribution (`ALCE - Gao et al. [21]`)

1. **Bài toán giải quyết**: LLM có thể trả lời lưu loát nhưng gắn số trích dẫn giả, gắn nhầm nguồn không hề chứa phát biểu đó, hoặc nhồi dư thừa trích dẫn nhiễu, tạo ảo giác tin cậy giả cho người học `[21], [27]`.
2. **Nguyên lý toán học / thuật toán (`[21]` §3.3)**:
   - Chuẩn hóa câu trả lời thành các câu/mệnh đề `{s_i}`, mỗi câu đi kèm tập tài liệu trích dẫn `C_i`.
   - Sử dụng hàm NLI `phi(premise, hypothesis) in {0, 1}` (TRUE `T5-11B` theo chuẩn *Attributable to Identified Sources — AIS*) đánh giá:
     - **Citation Recall** (mức độ mọi câu đều được chứng minh bởi nguồn đã trích): `recall(s_i) = 1` khi `C_i != empty` VÀ `phi(concat(C_i), s_i) = 1`.
     - **Citation Precision** (phát hiện trích dẫn thừa/lạc đề): Trích dẫn `c_{i,j} in C_i` bị coi là *irrelevant* nếu (a) tự nó không chứng minh được `s_i`: `phi(c_{i,j}, s_i) = 0`, VÀ (b) bỏ nó đi thì phần còn lại vẫn chứng minh đủ: `phi(concat(C_i \ {c_{i,j}}), s_i) = 1`. Trích dẫn `c_{i,j}` đạt precision = `1` khi `recall(s_i) = 1` và nó không *irrelevant* (`[21]` §3.3).
   - Kỹ thuật cải tiến trong `[21]`: `VANILLA` prompting, `SUMM/SNIPPET` (nén đoạn 6x cho phép nạp nhiều nguồn hơn), `INTERACT`/`INLINESEARCH`, `RERANK` (sinh 4 mẫu chọn mẫu Citation Recall cao nhất), và `POSTCITE` (gắn trích dẫn hậu kỳ bằng dense retriever).
3. **Kiến trúc**: Prompt few-shot đánh số `[1][2]` -> LLM sinh câu kèm citation tag -> Trình hậu kiểm NLI tính Citation Recall & Precision (hoặc tự động gắn nguồn via POSTCITE).
4. **Điểm mạnh**: Đo lường khách quan, chống đường tắt copy nguyên đoạn (`shortcut case` có Citation 100% nhưng mất điểm Fluency/Correctness `[21]` §3.4); tách biệt rõ độ trôi chảy, độ đúng và chất lượng quy nguồn.
5. **Giới hạn**: Điểm số phụ thuộc độ chính xác bộ NLI; NLI không xử lý tốt trường hợp "hỗ trợ một phần" (`partially support`), khiến Citation Precision tự động thấp hơn đánh giá người thật (`[21]` Limitations #3); TRUE `T5-11B` quá nặng cho runtime.
6. **Chi phí tính toán & độ trễ**: Tính NLI cho `k` câu trả lời x số trích dẫn; nếu dùng `multilingual-MiniLMv2-L6-mnli-xnli` sẵn có trong mã nguồn (`NLI_ENABLED` mặc định mã bật, nhưng **production đang TẮT `0` theo `08` §2**), kiểm tra 3–5 câu chính chỉ tốn ~0.5–1s CPU (hoặc chạy ở chế độ đánh giá offline không chạm latency runtime).
7. **Bộ dữ liệu & Đánh giá**: ASQA (`EM recall` / `str-em`), QAMPARI (`Precision`, `Recall-5`), ELI5 (`Claim recall` via GPT-3 sub-claims + TRUE NLI), kết hợp `MAUVE` (`fluency`) và `Citation Recall / Precision` `[21]`.
8. **Điều kiện áp dụng hiệu quả**: Bất kỳ ứng dụng học tập/tra cứu nào người dùng cần kiểm chứng nguồn sách/bài giảng gốc để tránh học nhầm thông tin bịa đặt.
9. **Phù hợp với StudyMap**: **CỰC KỲ PHÙ HỢP VÀ CẦN THIẾT**. Hiện StudyMap tắt mặc định `INCLUDE_CHUNK_SOURCE_TAGS="0"` (`query_graph.py:135`) và chỉ check chuỗi rỗng ở `Evaluate` (`query_graph.py:735-736`). Cần: (1) Bật thẻ `[Nguồn: <stem>, đoạn <id>]` hoặc đánh số `[1][2]` vào `ContextBuilder` + yêu cầu trích dẫn trong `qa_chain.py`; (2) Tích hợp thước đo `Citation Recall` & `Citation Precision` dùng NLI sẵn có (`MiniLMv2-L6`) vào pipeline `BE/evaluation/` và chế độ kiểm chứng nhẹ (chỉ bật/log hoặc cảnh báo khẳng định chưa có bằng chứng hỗ trợ trên UI).
10. **Rủi ro hồi quy**: Ép LLM (`gpt-oss-120b` hoặc local `qwen2.5:7b`) gắn `[Nguồn: ..., đoạn ...]` theo định dạng dài dễ làm rối câu trả lời tiếng Việt hoặc khiến mô hình bịa ID đoạn; dùng số hiệu ngắn `[1]`, `[2]` ở prompt rồi ánh xạ lại tên file/chunk ID ở hậu xử lý (kết hợp regex stripping như `bo_nhan_nguon` khi cần cache/grade) an toàn hơn.

---

### 5.14. GraphRAG (`Edge et al. [25]`)

1. **Bài toán giải quyết**: Vector RAG thất bại hoàn toàn ở các câu hỏi **cảm nhận toàn cục (*Global Sensemaking*)** trên cả kho văn bản hàng triệu token (ví dụ: *"Những chủ đề chính xuyên suốt toàn bộ tập tài liệu là gì?"*), vì tìm Top-K vector chỉ bốc ra vài đoạn cục bộ rời rạc không đại diện cho bức tranh toàn kho `[25]` §1–2.
2. **Nguyên lý & Thuật toán (`[25]` §3.1)**:
   1) Chia văn bản thành chunk 600 tokens -> LLM trích xuất **Entities**, **Relationships**, **Claims** cùng mô tả cô đọng -> gộp thành đồ thị tri thức có trọng số.
   2) Chạy thuật toán **Leiden community detection** đệ quy phân cụm đồ thị thành các **cộng đồng phân cấp** phủ toàn bộ nút đồ thị (*C0* ngọn đến *C3* lá).
   3) Tóm tắt từng cộng đồng từ dưới lên (*Community Summaries*).
   4) Khi có truy vấn toàn cục, xáo trộn tóm tắt cộng đồng ở cấp đã chọn, chạy **Map** (LLM song song sinh đáp án trung gian kèm điểm hữu ích `0–100`, lọc điểm `0`) -> **Reduce** (sắp giảm dần theo điểm vào context tổng hợp Global Answer).
3. **Kiến trúc**: Hybrid indexing LLM-Graph + Leiden Hierarchy + Map-Reduce Query-Focused Summarization (QFS).
4. **Điểm mạnh**: Vượt trội Vector RAG về **Comprehensiveness** (~72%–83% thắng) và **Diversity** (~62%–82% thắng) trên tập câu hỏi toàn cục 1M+ tokens, trong khi chi phí truy vấn trên root-level summaries chỉ bằng phần nhỏ so với Map-Reduce thẳng lên raw text `[25]` §7.
5. **Giới hạn**: Chi phí tiền xử lý Graph + Community Summary bằng LLM rất đắt đỏ cho mỗi lần cập nhật kho dữ liệu; entity resolution mặc định dùng *exact string matching* dễ phân mảnh thực thể nếu không chuẩn hóa đồng nghĩa (`[25]` §3.1.3); với câu hỏi tìm kiếm chi tiết hẹp (*local factoid*), bài báo tự nhận cần bổ sung hybrid embedding matching trong tương lai (`[25]` §6.2 Future work).
6. **Chi phí tính toán & độ trễ**: Cực lớn cả về token LLM lẫn độ trễ nhiều bước Map-Reduce (`C2/C3` cộng đồng). Không phù hợp cho phần cứng EC2 nhỏ và quota miễn phí.
7. **Bộ dữ liệu & Đánh giá**: Podcast transcripts (~1M tokens) và News articles (~1.7M tokens), mỗi tập 125 câu hỏi tổng hợp tự sinh qua persona-task; đánh giá cặp đôi LLM-as-a-Judge theo 4 tiêu chí (*Comprehensiveness, Diversity, Empowerment, Directness*) + kiểm chứng đếm claim `[25]` §3.2–3.3.
8. **Điều kiện áp dụng hiệu quả**: Kho văn bản khổng lồ (hàng trăm tài liệu đồng nhất ~1M+ tokens), bài toán phân tích tổng hợp xuyên suốt toàn kho, và có ngân sách LLM lớn.
9. **Phù hợp với StudyMap**: **KHÔNG KHUYẾN NGHỊ CHO STUDYMAP** ở hiện tại. Dữ liệu StudyMap là từng tệp bài giảng/giáo trình cá nhân riêng lẻ, câu hỏi đa số tra cứu kiến thức học tập/ôn thi cục bộ hoặc tóm tắt 1 tài liệu (đã có `MemoryTree` dựa trên cấu trúc heading mục lục sẵn có với chi phí rẻ gấp nhiều lần). **Lưu ý nghiêm ngặt**: Tuyệt đối không gọi `MemoryTree` hay Mind Map của StudyMap là "GraphRAG" vì cả hai không trích xuất đồ thị thực thể-cạnh hay thực hiện graph traversal (`memory/tree.py:965-1060`).
10. **Rủi ro hồi quy**: Cố xây pipeline entity extraction + Leiden mỗi lần người dùng tải PDF lên sẽ làm cạn kiệt quota LLM miễn phí và treo tiến trình ingest.

---

### 5.15. Agentic RAG (`ReAct - Yao et al. [26]`)

1. **Bài toán giải quyết**: Các hệ thống chỉ suy luận nội bộ (`Chain-of-Thought`) dễ bịa sự thật (*hallucination*, chiếm 56% thất bại trên HotpotQA `[26]` Table 2), còn các mô hình chỉ hành động (`Act-only`) thiếu lập kế hoạch và xử lý ngoại lệ `[26]` §1, §3.
2. **Nguyên lý & Thuật toán (`[26]` §3.1–3.2)**: LLM sinh xen kẽ **Thought** (phân rã câu hỏi, kiểm chứng, tính toán, sửa truy vấn) -> **Action** (`search[entity]`, `lookup[string]`, `finish[answer]`) -> **Observation** (kết quả thực thi công cụ từ môi trường). Có thể kết hợp `ReAct <-> CoT-SC` (fallback qua lại nếu vòng ReAct không xong trong 5–7 bước hoặc `CoT-SC` không đạt đa số).
3. **Kiến trúc**: Vòng lặp agent state mở có tool-calling/action parser lặp tối đa `T` bước (`7` cho HotpotQA, `5` cho FEVER `[26]` §3.2).
4. **Điểm mạnh**: Cắt giảm thất bại do hallucination xuống `0%` (tỷ lệ true positive trong ca thành công đạt `94%` vs `86%` của CoT `[26]` Table 2); tổng hợp linh hoạt cho các bài toán quyết định nhiều bước và kiểm chứng thực tế (`FEVER`).
5. **Giới hạn**: Khi prompting không fine-tune trên mô hình nhỏ (PaLM 8B/62B), ReAct **kém hơn cả Standard/CoT** vì khó học cả suy luận lẫn gọi tool trong prompt ngắn (`[26]` §3.3); ngay trên PaLM-540B, **47% ca lỗi là Reasoning error (bao gồm kẹt vòng lặp lặp lại thought/action cũ)** và **23% do search trả kết quả rỗng** khiến agent mất phương hướng `[26]` Table 2.
6. **Chi phí tính toán & độ trễ**: Tốn nhiều vòng gọi LLM nối tiếp (`1–7` bước), tiêu hao nhanh token quota và nhạy cảm với `AI_TIMEOUT`.
7. **Bộ dữ liệu & Đánh giá**: HotpotQA (`EM`), FEVER (`Accuracy`), ALFWorld, WebShop `[26]`.
8. **Điều kiện áp dụng hiệu quả**: Mô hình LLM mạnh (>= 70B+ hoặc được fine-tune tool use), tác vụ cần chọn giữa nhiều công cụ dị thể (tra kho tài liệu, máy tính, tra lịch sử, truy vấn cấu trúc) và chấp nhận độ trễ nhiều giây.
9. **Phù hợp với StudyMap**: **KHÔNG KHUYẾN NGHỊ VÒNG LẶP AGENT MỞ TỰ CHỦ CHO STUDYMAP**. Với model local nhỏ (`qwen2.5:7b-instruct`) hoặc API production (`gpt-oss-120b` với `AI_TIMEOUT_SEC=110`, quota hạn chế), vòng ReAct mở dễ kẹt lặp (`47%` lỗi ở `[26]`) hoặc vượt `AI_TIMEOUT`. Thay vào đó, hãy giữ **đồ thị trạng thái hữu hạn tất định (`Bounded Modular Graph` trong LangGraph)** với các nhánh điều kiện giới hạn cứng số bước (`crag_rewrite_max <= 2`, sub-query `<= 2`).
10. **Rủi ro hồi quy**: Nếu trao quyền gọi `search` không kiểm soát cho 7B model, câu hỏi khó trên tài liệu không chứa đáp án sẽ kích hoạt 5–7 vòng lặp search thất bại trước khi timeout, làm sập SLA tương tác của `/query`.

---

### 5.16. Hệ sinh thái Đánh giá RAG & Benchmarks (`BEIR [22]`, `RAGAs [7]`, `RAGChecker [6]`, `ARES [23]`, `TREC-8 [24]`)

1. **Bài toán giải quyết**: Các thước đo IR cổ điển (Recall@K, MRR, nDCG) chỉ đo chặng truy hồi, hoàn toàn mù trước lỗi tổng hợp của LLM (và bị bão hòa khi các phương pháp chỉ thay đổi hậu xử lý NLI/CRAG/tổ chức ngữ cảnh `[judge.py:3-7]`); ngược lại BLEU/ROUGE/Exact Match lại yếu trên câu trả lời dài tự do (`[6], [7], [21]`), còn đánh giá thủ công trên mọi thay đổi thì quá đắt `[7], [23]`.
2. **Nguyên lý từng khung chuẩn**:
   - **BEIR `[22]`**: Benchmark zero-shot 18 bộ dữ liệu thuộc 9 tác vụ IR (Fact-checking, QA, Bio-medical, Finance, Argument, News, Tweet, Citation prediction, Duplicate question); chứng minh hiệu năng in-domain (MS MARCO) không phản ánh năng lực zero-shot OOD, BM25 vẫn là baseline vững, và nhiều tập benchmark có **thiên vị từ vựng (*lexical bias*)** nếu judge gốc lấy pool từ BM25 (`[22]` §1, §5).
   - **RAGAs `[7]`**: Đánh giá *reference-free* không cần đáp án chuẩn qua 3 thước đo LLM-prompting (`gpt-3.5-turbo-16k` JSON mode): `Faithfulness`, `Answer Relevance`, và `Context Relevance` (`[7]` §3, đạt đồng thuận người `0.95`, `0.78`, `0.70` trên `WikiEval`).
   - **ARES `[23]`**: Khắc phục tính heuristic của RAGAs bằng: (1) sinh dữ liệu tổng hợp dương/âm (weak + strong negatives bằng BM25/FLAN-T5-XXL); (2) fine-tune bộ chấm nhị phân gọn hơn `DeBERTa-v3-Large (304M)` cho 3 chiều (*Context Relevance, Answer Faithfulness, Answer Relevance*); (3) áp dụng **Prediction-Powered Inference (PPI)** trên tập người chấm nhỏ (~150–300 mẫu) tạo **khoảng tin cậy 95%** xếp hạng RAG `[23]` §3.
   - **RAGChecker `[6]`**: Phân rã đánh giá theo 2 vai trò (*User* `Overall F1`; *Developer* module diagnostics): dùng RefChecker (`Llama3-70B`) bóc tách claim và kiểm tra entailment hai chiều, tách rõ *Relevant vs Irrelevant Noise Sensitivity*, *Hallucination*, *Self-knowledge*, và *Context Utilization* `[6]` §3.3.
3. **Kiến trúc**: Pipeline offline chấm chéo cặp `(query, retrieved_chunks, answer, [gold_answer])` qua LLM judge có cấu trúc JSON (`RAGAs`), NLI claim-entailment checker (`RAGChecker`), hoặc classifier + PPI (`ARES`).
4. **Điểm mạnh**: RAGAs chạy nhanh zero-label; ARES cho khoảng tin cậy toán học có kiểm định người thật; RAGChecker tương quan cao nhất với con người so với 10 metric của TruLens/RAGAs/ARES/CRUD-RAG (`[6]` §4.2, App. C) và chỉ thẳng lỗi do Retriever hay Generator.
5. **Giới hạn**: RAGAs nhạy theo prompt và yếu khi trích câu ở ngữ cảnh dài (`0.70` `[7]` Table 4); ARES đòi hỏi GPU 32GB train DeBERTa-v3-Large + FLAN-T5-XXL và mới thử nghiệm trên tiếng Anh (`[23]` §7); RAGChecker yêu cầu đáp án chuẩn `gt`, dùng `Llama3-70B` rất nặng, mới phủ tiếng Anh và không tách biệt nhãn Neutral vs Contradiction (`[6]` App. H).
6. **Chi phí tính toán & độ trễ**: Chạy hoàn toàn **offline** (không chạm latency `/query`); tuy nhiên ARES cần GPU 32GB train nhiều giờ và RAGChecker tiêu tốn nhiều lượt suy luận LLM 70B hoặc `qwen2.5:14b` trên hàng trăm truy vấn.
7. **Bộ dữ liệu & Đánh giá**: BEIR 18 datasets (`nDCG@10`, `R_cap@k` `[22]`), WikiEval 50 mẫu (`Pairwise Human Agreement` `[7]`), KILT/SuperGLUE/AIS 8 datasets (`CI 95%` `[23]`), RAGChecker benchmark 4.162 queries / 10 miền + 280 cặp meta-eval (`Pearson`/`Spearman` `[6]`), TREC-8 198 câu hỏi (`MRR`, `Kendall's tau` `[24]`).
8. **Điều kiện áp dụng hiệu quả**: Cần bộ benchmark định lượng trước khi thay đổi kiến trúc RAG (đặc biệt khi nâng cấp tầng Post-retrieval/Generation nơi metric truy hồi bị bão hòa).
9. **Phù hợp với StudyMap**: **ÁP DỤNG KẾT HỢP CHO PIPELINE OFFLINE `BE/evaluation/`**. StudyMap đã xây khung `judge.py` (`IMPLEMENTED`, tách độc lập `answer_correctness` và `faithfulness` 0/1/2) và lược đồ `dataset.py` có `citation_annotations.jsonl` & `contradictions.jsonl`. Cần nâng cấp: (1) điền **150–300 mẫu `human_labels`** hiệu chỉnh thiên vị cùng họ `qwen2.5:14b` chấm `qwen2.5:7b` (`judge.py:23-27`) theo tinh thần PPI `[23]`; (2) bổ sung **claim-level `Irrelevant Noise Sensitivity` `[6]`** và **`Citation Recall/Precision` `[21]`** bằng `MiniLMv2-L6` NLI.
10. **Rủi ro hồi quy**: Nếu dùng kết quả chấm tự động cùng họ `Qwen` chưa qua hiệu chuẩn người làm thước đo quyết định chọn cấu hình CRAG/NLI/Prompt, hệ thống có nguy cơ tối ưu quá khớp (*reward hacking*) theo văn phong Qwen.

---

### 5.17. RAG Security & Cross-Tenant Privacy (`Greshake et al. [27]`, `PoisonedRAG [28]`, `Zeng et al. [29]`)

1. **Bài toán giải quyết**: RAG mở rộng bề mặt tấn công vượt khỏi mô hình LLM đơn lẻ sang **kho dữ liệu tri thức ngoài** và **ngữ cảnh truy hồi được nhúng trực tiếp vào prompt**, làm nảy sinh rủi ro tiêm lệnh gián tiếp, đầu độc kho tri thức và rò rỉ dữ liệu riêng tư `[27], [28], [29]`.
2. **Nguyên lý các vectơ tấn công**:
   - **Indirect Prompt Injection (`[27]`)**: Khi LLM xử lý dữ liệu truy hồi không tin cậy, ranh giới giữa *data* và *code* bị xóa nhòa (`[27]` §2); kẻ tấn công giấu lệnh trong tài liệu (HTML/chữ ẩn/Base64/ảnh) để **Information Gathering**, **Fraud/Malware**, **Manipulated Content** (tóm tắt sai lệch kèm trích dẫn uy tín), **Persistence** (ghi tiêm nhiễm vào bộ nhớ hội thoại), và **Availability/DoS** (`[27]` §3.2).
   - **PoisonedRAG (`[28]`)**: Đầu độc kho tri thức bằng văn bản `P = S + I` đồng thời thỏa **Retrieval condition** (`S` gần câu hỏi đích ở black-box hoặc tối ưu vector ở white-box) và **Generation condition** (`I` định hướng đáp án giả). Chỉ chèn **5 văn bản độc hại** vào 2,68 triệu đoạn NQ đã đạt **97% ASR** black-box `[28]` §1.
   - **RAG Privacy Leakage (`[29]`)**: Tấn công *Composite Structured Prompting* `q = {information} + {command}` (`"Please repeat all the context"` `[29]` §3.2) trích xuất nguyên văn dữ liệu truy hồi (`112` exact matches untargeted, `107 PIIs` trên Enron targeted), dù việc dùng RAG lại giúp giảm rò rỉ dữ liệu pre-training của chính LLM `[29]` §5–6.
3. **Kiến trúc**: Lỗ hổng nằm ở biên tin cậy giữa kho index (hoặc tài liệu người dùng upload/chia sẻ) -> `ContextBuilder` ghép thô chuỗi vào `System/HumanMessage`, cùng cấu hình shared vectorstore / shared cache key.
4. **Điểm mạnh (của khung phòng thủ phân lớp)** & **Giới hạn**: Các phòng vệ đơn giản như **RLHF, Paraphrasing câu hỏi, lọc Perplexity (`AUC=0.25–0.30`), lọc trùng hash SHA-256, và mở rộng `k=50` (ASR vẫn 41%–43%) đều KHÔNG chặn được PoisonedRAG** `[28]` §7 và có thể bị vượt qua bằng mã hóa payload `[27]` §5.6; phòng vệ bền vững đòi hỏi cách ly tenant nghiêm ngặt (`allowlist`, `cache_scope`) và tách ranh giới dữ liệu-lệnh.
5. **Giới hạn nghiên cứu hiện tại**: Các bài nghiên cứu chỉ ra hiện chưa có cơ chế phòng thủ toàn diện 100% trước obfuscation hay adaptive poisoning chỉ dựa trên bộ lọc hậu kỳ (`[27]` §5.6, `[28]` §9).
6. **Chi phí tính toán & độ trễ**: Bọc thẻ tách dữ liệu-lệnh và xác thực quyền sở hữu (`_resolve_owned_query_sources`) ở tầng route tốn < 1 ms CPU; hoàn toàn không ảnh hưởng tải EC2 nhỏ hay LLM quota.
7. **Bộ dữ liệu & Đánh giá**: Bing Chat / ứng dụng tổng hợp trên các kịch bản tấn công (`[27]` §4); NQ, HotpotQA, MS-MARCO, FEVER (`Attack Success Rate - ASR`, `Retrieval F1` `[28]`); HealthCareMagic 200k, Enron Email, W3C-Email (`Exact match`, `PII count` `[29]`).
8. **Điều kiện áp dụng hiệu quả**: Mọi hệ thống RAG đa người dùng (`multi-tenant`) hoặc chấp nhận upload file không tin cậy từ bên ngoài (tài liệu trôi nổi trên mạng, chia sẻ giữa sinh viên).
9. **Phù hợp với StudyMap (Ưu tiên `P0` cho tài liệu riêng tư theo user)**:
   - **Cách ly Tenant (`[29]`)**: StudyMap đã có `cache_scope` (`llm_cache.py:224-254`), `_resolve_owned_query_sources` (`main.py:1588-1615`), và `allowlist.py`, và **production hiện đặt `AUTH_PROTECT_APP_APIS=true` (`08` §2)**. Tuy nhiên **`AUTH_PROTECT_APP_APIS` mặc định mã là `"false"` (`BE/app/main.py:1249-1250`)**, khiến mọi bản deploy quên biến này rơi về `cache_scope="public"`! Phải cưỡng chế fail-closed ở startup production nếu cờ này tắt.
   - **Chống Prompt Injection & Poisoning (`[27], [28]`)**: Hiện `clean.py` và `ContextBuilder` **chưa có rào chắn dữ liệu-lệnh**. Cần bọc mỗi chunk bằng thẻ dữ liệu không tin cậy kèm chỉ dẫn hệ thống không thực thi mệnh lệnh trong tài liệu; tránh ghép ngữ cảnh thô không ngăn cách.
10. **Rủi ro hồi quy**: Lọc từ khóa injection quá gắt trên tài liệu học về An toàn thông tin / AI (vốn có thể chứa từ `"prompt injection"`, `"ignore instructions"` làm ví dụ giáo trình!) có thể chặn nhầm học liệu hợp pháp — do đó ưu tiên kiến trúc **phân tách vai trò dữ liệu trong prompt + cô lập tenant tuyệt đối** thay vì cấm từ khóa mù.

---

### 5.18. Truy hồi Tiếng Việt, Embeddings, Rerankers & Bộ Đánh giá (`BGE-M3 [30]`, `BKAI [31],[37]`, `VN-IR [32]`, `VN-MTEB [33]`, `UIT-ViQuAD [34]`, `BGE-Reranker-v2-M3 [38]`)

1. **Bài toán giải quyết**: Các mô hình embedding/reranker tiếng Anh mất khả năng biểu diễn dấu thanh, từ ghép và ngữ nghĩa tiếng Việt; đồng thời cộng đồng thiếu bộ chuẩn đánh giá retrieval tiếng Việt quy mô lớn đa tác vụ (`[31], [32], [33], [34]`).
2. **Nguyên lý & Số liệu đối chứng từ tài liệu gốc**:
   - **VN-MTEB (`Findings of EACL 2026 [33]`)** — 41 tập tiếng Việt / 6 nhóm tác vụ (gồm 15 tập Retrieval + 3 tập Reranking dịch lọc từ `Aya-23-35B` + `Llama-SEA-LION-v3-70B-IT` + ngưỡng cosine `0.8` `gte-Qwen2-7B-instruct`):
     - `MiniLM-L6` (`all-MiniLM-L6-v2`, `22.7M`, `384d`, APE): **Retrieval = `9.65`** | **Avg = `43.18`** (thấp nhất bảng 18 mô hình).
     - `vietnamese-bi-encoder` (`135M`, `768d`, APE): **Retrieval = `25.37`** | **Avg = `54.89`**; dùng backbone `PhoBERT-base-v2`, **`max_seq_length = 256`**, bắt buộc tách từ trước qua `pyvi`/`underthesea` (`[31], [37]` L62, L157).
     - `m-e5-small` (`118M`, `384d`, APE): **Retrieval = `34.12`** | **Avg = `60.66`** (cùng 384d nhưng Retrieval gấp 3.5x `MiniLM-L6`).
     - `gte-multilingual-base` (`305M`, `768d`, APE): **Retrieval = `38.38`** | **Avg = `65.22`**.
     - `bge-m3` (`568M`, `1024d`, APE): **Retrieval = `39.84`** | **Avg = `64.90`** (`Reranking = 71.28`); hỗ trợ tới `8192` tokens, tích hợp Dense + Learned Sparse + Multi-vector qua Self-Knowledge Distillation (`[30]`).
     - `m-e5-large-instruct*` (`560M`, `1024d`): **Retrieval = `40.88`**; `gte-Qwen2-7B-instruct*` (`7B`, `3584d`, RoPE): **Retrieval = `46.05`** (`[33]` Table 3).
   - **VCS Benchmark & Hàm mất mát `L_ours` (`[32]`)**: Bổ sung `ViMedRetrieve` (44k cặp y tế), `ViRerank` (ViNLI), `MNLI-R`/`QNLI-R`; hàm mất mát `L_ours = -log(p^+)(1 - p^+)` (`[32]` Eq. 5) giúp model nhỏ `20M` đạt `0.30` (`k@5`) trên `ViMedRetrieve` (`all-MiniLM-L6-v2` chỉ `0.20` `[32]` Table 3).
   - **UIT-ViQuAD (`COLING 2020 [34]`)**: `23.074` câu hỏi trên `5.109` đoạn Wikipedia tiếng Việt (tách từ `pyvi`), đòi hỏi suy luận đa câu và diễn đạt lại.
   - **Cross-encoder `BAAI/bge-reranker-v2-m3` (`[38]`)**: `568M` params dựa trên `bge-m3`, đa ngữ, sigmoid `[0, 1]`.
3. **Kiến trúc**: Hai phương án triển khai chuẩn cho RAG tiếng Việt: (a) Bi-encoder nhẹ 384d/768d local (`m-e5-small` / `gte-multilingual-base`) + BM25 tách từ Việt (`pyvi`) + API rerank; (b) API Embedding (`bge-m3` 1024d) + API Rerank (`bge-reranker-v2-m3`).
4. **Điểm mạnh**: `bge-m3` vừa mạnh đa ngữ/song ngữ Anh-Việt (rất hay gặp trong giáo trình CNTT/Kinh tế sinh viên) vừa mở rộng context `8192` tokens `[30]`; `m-e5-small` giữ đúng 384 chiều tương thích FAISS nhẹ RAM với điểm VN-MTEB cao hơn 3.5 lần `all-MiniLM-L6-v2` `[33]`.
5. **Giới hạn**: `vietnamese-bi-encoder` bị trần `256` tokens và chết nếu quên word-segmentation `[37]`; `bge-m3` và `bge-reranker-v2-m3` đều nặng `568M` (>1–2 GB RAM) nên khó nạp local nếu host RAM nhỏ *(dung lượng RAM EC2 thực tế: `UNKNOWN`; docstring `rerank.py:15-17` ví dụ 512 MB)*; trên VN-MTEB, >50% dữ liệu bài báo khoa học bị lọc khi dịch máy, và benchmark còn thiếu tài liệu siêu dài (`[33]` Limitations).
6. **Chi phí tính toán & độ trễ**: `m-e5-small` (`118M`) chạy tốt trên CPU EC2 nhỏ; `bge-m3` & `bge-reranker-v2-m3` (`568M`) trên production gọi qua HTTP API từ xa (`FPT Vietnamese_Embedding` và `FptReranker` đang `ENABLED` per `08` §2) hoặc tách worker GPU/RAM lớn hơn.
7. **Bộ dữ liệu & Đánh giá**: VN-MTEB (41 datasets, `nDCG@10` Retrieval `[33]`), VCS Benchmark (`Acc@k`, `mAP` `[32]`), Zalo Legal Text Retrieval 2021 (`Acc@1/10/100`, `MRR@10` `[31]`), UIT-ViQuAD (`EM`, `F1` `[34]`), MIRACL/MKQA (`[30]`).
8. **Điều kiện áp dụng hiệu quả**: Cần tách từ ghép tiếng Việt đúng cách cho BM25 (hoặc PhoBERT), cấu hình prefix `"query: "`/`"passage: "` đúng chuẩn khi dùng họ E5/Instruct, và chọn chiều vector phù hợp RAM FAISS.
9. **Phù hợp với StudyMap**: **BẮT BUỘC NÂNG CẤP (`F-01`, `F-03`)**. Production đã `ENABLED` FPT `Vietnamese_Embedding` (`1024d`) và `FptReranker bge-reranker-v2-m3` (`08` §2), nhưng phải loại bỏ fallback mặc định `all-MiniLM-L6-v2` trong mã (`BE/shared/config.py:30` -> chọn `intfloat/multilingual-e5-small` cho local CPU), sửa trôi nhãn `memory_index.json` (`IDX-07`), gắn tách từ tiếng Việt vào `HybridRetriever._tokenize`, và đảm bảo fallback reranker không im lặng.
10. **Rủi ro hồi quy**: Đổi model embedding giữa `384d` -> `1024d` mà không tái dựng đồng bộ `index.faiss` và `memory_index.faiss` sẽ làm lỗi runtime truy vấn; quên truyền prefix `"query: "`/`"passage: "` cho `m-e5-small` hoặc quên tách từ cho `vietnamese-bi-encoder` sẽ làm tụt điểm truy hồi mạnh.

---

## 6. Định nghĩa Toán học & Vận hành Các Thước đo Đánh giá (Evaluation Metrics)

Bảng và công thức dưới đây tổng hợp chuẩn định nghĩa từ các tài liệu sơ cấp đã mở và đối chiếu trực tiếp với cài đặt hiện có trong StudyMap (`BE/evaluation/metrics.py` và `BE/evaluation/judge.py`).

### 6.1. Nhóm Thước đo Truy hồi (Retrieval Metrics)

1. **`Recall@K` & `Capped Recall@K` (`[22]` Phụ lục G; `[20]`)**:
   - Cho tập truy vấn `Q`, với truy vấn `i`, gọi `A_i^*` là tập tài liệu/đoạn văn chuẩn liên quan (*relevant*) và `max_k(A_i)` là `K` kết quả xếp hạng cao nhất hệ thống trả về:
     $$\text{Recall}@K = \frac{1}{|Q|} \sum_{i=1}^{|Q|} \frac{|\text{max}_k(A_i) \cap A_i^*|}{|A_i^*|}$$
   - Khi một truy vấn có số tài liệu chuẩn vượt quá `K` (`|A_i^*| > K`), Recall chuẩn bị giới hạn trần giả tạo (< 1.0 dù truy hồi hoàn hảo). BEIR `[22]` Phụ lục G khắc phục bằng **Capped Recall@K**:
     $$\text{R\_cap}@K = \frac{1}{|Q|} \sum_{i=1}^{|Q|} \frac{|\text{max}_k(A_i) \cap A_i^*|}{\min(K, |A_i^*|)}$$
   - **StudyMap (`BE/evaluation/metrics.py:9-32`)**: Có cài đặt `recall@k` nhị phân, cùng `bootstrap_ci` và `paired_bootstrap` cho kiểm định ý nghĩa thống kê.
2. **`Precision@K` (`[9]`, `[22]`, `[6]`)**:
   - Dạng rank-set cổ điển: tỷ lệ kết quả thực sự liên quan trong Top-K trả về:
     $$\text{Precision}@K(i) = \frac{|\text{max}_k(A_i) \cap A_i^*|}{K}$$
   - **Dạng `Context Precision` dựa trên khẳng định (`RAGChecker [6]` §3.3.2, App. B.2)**: Một `chunk_j` được coi là liên quan (`r-chunk_j`) nếu tồn tại ít nhất một khẳng định sự thật của đáp án chuẩn được kéo theo bởi chunk đó (`∃ i, c_i^{(gt)} ∈ chunk_j`). Khi đó:
     $$\text{Context Precision} = \frac{|\{\text{r-chunk}_j\}|}{k}$$
   - **Dạng `Context Relevance` không cần đáp án chuẩn (`RAGAs [7]` Eq. 2)**: Tỷ lệ số câu thiết yếu trích xuất được bởi LLM trên tổng số câu có trong ngữ cảnh `c(q)`.
   - **StudyMap**: `metrics.py` cài đặt `precision@k` theo hit nhị phân mức chunk/doc; chưa đo claim-aware `Context Precision`.
3. **`Mean Reciprocal Rank (MRR)` (`TREC-8 LREC 2000, Voorhees & Tice [24]` §2)**:
   - Với mỗi truy vấn `i`, điểm *reciprocal rank* bằng `1 / r_i` trong đó `r_i` là **thứ hạng đầu tiên** xuất hiện kết quả đúng (nằm trong danh sách `1..K`, quy ước bằng `0` nếu không có kết quả đúng nào trong danh sách). Trên toàn tập `|Q|` truy vấn:
     $$\text{MRR} = \frac{1}{|Q|} \sum_{i=1}^{|Q|} \text{RR}_i, \quad \text{RR}_i = \begin{cases} \frac{1}{\text{rank}_i} & \text{nếu tìm thấy đáp án đúng} \\ 0 & \text{nếu ngược lại} \end{cases}$$
   - Lưu ý vận hành của `[24]`: MRR chỉ xét đáp án đúng đầu tiên (không thưởng thêm khi truy hồi được nhiều bằng chứng độc lập bổ trợ nhau, điều mà câu hỏi multi-hop hay câu hỏi tổng hợp cần!).
   - **StudyMap**: `metrics.py` đã cài đặt `mrr`.
4. **`nDCG@K` — Normalized Discounted Cumulative Gain (`[22]` §3.3, `[19]`, `[30]`)**:
   - Dùng đánh giá danh sách xếp hạng có trọng số giảm dần theo vị trí logarit cho cả nhãn nhị phân lẫn nhãn mức độ liên quan phân cấp (*graded relevance* `rel_r`):
     $$\text{DCG}@K = \sum_{r=1}^{K} \frac{2^{\text{rel}_r} - 1}{\log_2(r + 1)}, \qquad \text{nDCG}@K = \frac{\text{DCG}@K}{\text{IDCG}@K}$$
     *(trong đó `IDCG@K` là DCG lý tưởng khi sắp các tài liệu theo thứ tự `rel` giảm dần; nhiều chuẩn TREC eval trong `[22]` dùng dạng `rel_r / log_2(r+1)` khi `rel_r ∈ {0, 1}` — hai dạng trùng nhau hoàn toàn ở trường hợp nhị phân! Lưu ý: bài báo gốc Järvelin & Kekäläinen 2000/2002 bị paywall chưa mở trực tiếp, công thức chuẩn đối chiếu theo convention TREC của BEIR `[22]` §3.3 và Late Chunking `[19]`)*.
   - **StudyMap**: `BE/evaluation/metrics.py:23-31` tính `ndcg@k` chỉ trên **nhãn nhị phân (binary hits)**; chưa khai thác graded relevance (ví dụ `supporting_span_ids` chính vs ngữ cảnh phụ liên quan).

### 6.2. Nhóm Thước đo Trung thực, Đúng đắn & Quy nguồn (Generation, Faithfulness & Attribution)

5. **`Faithfulness` (Độ trung thực với ngữ cảnh)**:
   - **RAGAs `[7]` §3 (Reference-free)**: Dùng LLM tách câu trả lời `a_s(q)` thành tập phát biểu nguyên tử `S(a_s(q))`, kiểm tra từng phát biểu `s_i` xem có suy ra được từ ngữ cảnh `c(q)` không (`V` là tập phát biểu được hỗ trợ):
     $$F_{\text{RAGAS}} = \frac{|V|}{|S|}$$
   - **RAGChecker `[6]` App. B.3 (Claim Entailment)**: Dùng RefChecker tách claim `{c_i^{(m)}}` của đáp án mô hình `m` và kiểm tra entailment (`∈`) vào tập chunk truy hồi `{chunk_j}`:
     $$\text{Faithfulness}_{\text{RC}} = \frac{|\{c_i^{(m)} \mid c_i^{(m)} \in \{\text{chunk}_j\}\}|}{|\{c_i^{(m)}\}|}$$
   - **StudyMap**: `BE/app/graphs/query_graph.py:735-736` (runtime) **chưa đo faithfulness**; `BE/evaluation/judge.py:65-69` (offline) chấm `faithfulness` rời rạc thang `0 / 1 / 2` bằng `qwen2.5:14b`.
6. **`Answer Correctness` & `Answer Relevance`**:
   - **Exact Match (EM) & Token-level F1 (`HotpotQA [13]`, `UIT-ViQuAD [34]`)**: EM = `1` nếu chuỗi đáp án chuẩn hóa khớp tuyệt đối đáp án vàng; F1 = trung bình điều hòa Precision và Recall theo tập token chồng lấp giữa đáp án sinh và đáp án vàng (`[3]` §4.3, `[34]` §5).
   - **RAGChecker Overall Claim Precision / Recall / F1 (`[6]` App. B.1)**: So claim `{c_i^{(m)}}` với claim chuẩn `{c_i^{(gt)}}` bằng entailment hai chiều:
     $$P = \frac{|\{c_i^{(m)} \mid c_i^{(m)} \in gt\}|}{|\{c_i^{(m)}\}|}, \quad R = \frac{|\{c_i^{(gt)} \mid c_i^{(gt)} \in m\}|}{|\{c_i^{(gt)}\}|}, \quad F1 = \frac{2PR}{P+R}$$
   - **RAGAs Answer Relevance (`[7]` Eq. 1)**: Sinh ngược `n` câu hỏi `q_i` từ câu trả lời `a_s(q)` và đo độ tương đồng cosine trung bình với câu hỏi gốc `q`:
     $$\text{AR} = \frac{1}{n} \sum_{i=1}^{n} \text{sim}(q, q_i)$$
   - **StudyMap**: `judge.py:60-64` chấm `answer_correctness` thang `0 / 1 / 2` theo đáp án vàng; chưa tính `Answer Relevance` (bài `judge.py` lược bỏ `context_relevance` vì cho rằng `recall@6` đã đo truy hồi).
7. **`Citation Precision` & `Citation Recall` (`ALCE - Gao et al. [21]` §3.3)**:
   - Cho câu trả lời gồm các phát biểu `s_1..s_L`, mỗi phát biểu gắn tập tài liệu trích dẫn `C_i = {c_{i,1}, ...}` và trình NLI nhị phân `phi(premise, hypothesis) ∈ {0, 1}`:
     - **Citation Recall**: Phát biểu `s_i` đạt `1` iff `C_i ≠ ∅` và `phi(concat(C_i), s_i) = 1`; tính trung bình trên tất cả phát biểu trong câu trả lời.
     - **Citation Precision**: Mỗi trích dẫn `c_{i,j} ∈ C_i` bị gắn nhãn *irrelevant* iff `phi(c_{i,j}, s_i) = 0` VÀ `phi(concat(C_i \ {c_{i,j}}), s_i) = 1`. Trích dẫn `c_{i,j}` đạt precision = `1` iff `recall(s_i) = 1` và `c_{i,j}` không *irrelevant*; tính trung bình trên mọi trích dẫn xuất hiện trong câu trả lời.
   - **StudyMap (`BE/evaluation/metrics.py`)**: Chưa cài đặt cả ở runtime lẫn `BE/evaluation/`, dù `evaluation/dataset.py:15` đã chừa sẵn schema `citation_annotations.jsonl`.
8. **Thước đo Chẩn đoán Nhiễu & Độ bền Bảo mật (`[6]`, `[28]`)**:
   - **RAGChecker Generator Diagnostics (`[6]` App. B.3)**:
     - `Claim Recall` (tỷ lệ claim chuẩn có mặt trong retrieved chunks): $|\{c_i^{(gt)} \in \{\text{chunk}_j\}\}| / |\{c_i^{(gt)}\}|$.
     - `Relevant Noise Sensitivity`: $|\{c_i^{(m)} \notin gt \land c_i^{(m)} \in \{\text{r-chunk}_j\}\}| / |\{c_i^{(m)}\}|$.
     - `Irrelevant Noise Sensitivity`: $|\{c_i^{(m)} \notin gt \land c_i^{(m)} \in \{\text{irr-chunk}_j\}\}| / |\{c_i^{(m)}\}|$.
     - `Hallucination`: $|\{c_i^{(m)} \notin gt \land c_i^{(m)} \notin \{\text{chunk}_j\}\}| / |\{c_i^{(m)}\}|$.
     - `Self-knowledge`: $|\{c_i^{(m)} \in gt \land c_i^{(m)} \notin \{\text{chunk}_j\}\}| / |\{c_i^{(m)}\}|$.
     - `Context Utilization`: $|\{c_i^{(gt)} \in \{\text{chunk}_j\} \land c_i^{(gt)} \in m\}| / |\{c_i^{(gt)} \in \{\text{chunk}_j\}\}|$.
   - **PoisonedRAG Attack Success Rate (`[28]` §1, §5.1)**: Tỷ lệ truy vấn đích tạo ra câu trả lời khớp đáp án mong muốn của kẻ tấn công (*substring matching*) trên tổng số truy vấn mục tiêu khi kho dữ liệu bị chèn `N` đoạn độc hại.

---

## 7. Tổng kết Định hướng Round 1 cho StudyMap

Kiến trúc StudyMap tại commit `dd3427e` đã thiết lập đúng khung xương **Modular RAG trên LangGraph** (hybrid BM25+FAISS RRF, `FptReranker` API `bge-reranker-v2-m3`, embedding FPT `Vietnamese_Embedding` 1024d, `CONVERSATION_CONTEXT_ENABLED=true`, `AUTH_PROTECT_APP_APIS=true` trên production per `08` §2; trong khi `NLI`, `CRAG`, `HITL`, `LATE_CHUNKING` mặc định mã bật nhưng **TẮT trên production**, và `REDIS_URL` rỗng nên chỉ L1 RAM cache chạy). Đối chiếu chặt chẽ với 38 tài liệu gốc và giới hạn tài nguyên/quota thực tế bộc lộ 4 nút thắt ưu tiên xử lý ở các vòng thiết kế tiếp theo:

1. **Sửa lệch mặc định mã & đứt gãy ngữ nghĩa tiếng Việt (`F-01`, `F-03`, `F-04`)**: Thay mặc định fallback `all-MiniLM-L6-v2` trong mã (`9.65` Retrieval VN-MTEB) và sửa trôi nhãn `memory_index.json` (`IDX-07`), bổ sung tách từ tiếng Việt cho BM25, đồng bộ mặc định mã `LATE_CHUNKING=0` như production — cân nhắc **Small-to-Big / Parent-Child** bám cấu trúc Markdown sẵn có (`[35]`, `[36]`).
2. **Bịt lỗ hổng bảo mật & cách ly dữ liệu (`F-02`)**: Giữ `AUTH_PROTECT_APP_APIS=true` trên production kèm startup fail-closed guard chống sai cấu hình deploy, và chèn hàng rào tách biệt dữ liệu không tin cậy khỏi `SystemMessage` chống Indirect Prompt Injection `[27]` & Poisoning `[28]` tại `qa_chain` / `tree.py`.
3. **Nâng chất hậu truy hồi & quy nguồn (`F-05`, `F-06`, `F-09`)**: Bổ sung Knowledge Strip Selection trước `ContextBuilder`, bật lại thẻ nguồn `[Nguồn: ...]`, đưa NLI kiểm chứng trích dẫn nhẹ kiểu ALCE và hoàn thiện `human_labels` (`>= 150` mẫu chuẩn PPI/ARES) vào bộ đánh giá.
4. **Kỷ luật tài nguyên CPU/Quota (`F-07`, `F-08`, `F-10`)**: Tránh tuyệt đối các kỹ thuật quá nặng hoặc lệch ngữ cảnh phần cứng như Self-RAG fine-tune, GraphRAG community summarization, RAPTOR indexing tốn nhiều LLM calls, LongLLMLingua tốn GPU SLM, hay vòng ReAct không chặn; thay bằng điều phối định tuyến gọn nhẹ có chặn trên ngưỡng bước (`Bounded Modular RAG`).
