# 11 — Kiến trúc AS-IS và TO-BE (Adaptive Modular RAG)

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371` · **Ngày:** 2026-12-11 · **Tác giả:** Claude
- Cơ sở: Modular RAG [2] (operator và flow pattern), Adaptive-RAG [3] (chọn chiến lược theo độ phức tạp), CRAG [4], Self-RAG [5]. Khoảng cách cần lấp ở [09](09-MODULAR-RAG-GAP-ANALYSIS.md) §4.

## 1. AS-IS (đúng theo mã và cờ production)

```
                 ┌──────────── route /query (main.py:4707) ────────────┐
                 │ auth → owner scope → quota → thread                 │
                 │ conversation rewrite (LLM) → standalone_question    │
                 └───────────────────────┬─────────────────────────────┘
                                         ▼
 LangGraph (query_graph.py:1035)  CheckSources → CacheLookup(L1 RAM; L2 Redis = no-op)
                                         │ hit ───────────────────────────────► Finalize
                                         ▼
                                  RetrieveMemory  (use_memory_tree=True mặc định)
                                         │ hit: LLM trả lời từ node tóm tắt ──► Finalize   [đường A]
                                         ▼ miss / locate / timeout 15 s
                                  RetrieveFAISS (Ensemble BM25+FAISS FPT, k=20)
                                         │ rỗng ──────────────────────────────► Finalize
                                         ▼
                                  RerankDocuments (FPT, top 6)
                                  [VerifyContext NLI — OFF] [Grade/Rewrite CRAG — OFF]
                                         ▼
                                  ContextBuilder → GenerateAnswer → Evaluate(no-op)
                                  → FeedbackLoop(no-op) → [ReviewGate — OFF] → Finalize  [đường B]
                                         ▼
                 _finalize_query_job: _attach_evidence (chỉ đường B có chunks), lưu hội thoại
```

Đặc điểm cần giữ:
- an ninh fail-closed ở route;
- mỗi node lỗi thì fallback chất lượng;
- topology bất biến khi cờ tắt;
- payload chỉ thêm khoá.

Đặc điểm cần sửa:
- quyết định đường chạy ngầm định;
- đường A không có kiểm chứng và bằng chứng;
- evidence là ba list song song có thể lệch nhau (POST-01);
- harness chạy pipeline riêng.

## 2. Nguyên tắc thiết kế TO-BE

1. **Một đối tượng bằng chứng, không phải ba list song song.** `EvidenceItem` gói `text`, `chunk_id`, `document_id`, `source_stem`, điểm và cờ trạng thái. POST-01 tồn tại vì có ba list song song.
2. **Router quyết định *chiến lược*, không bao giờ quyết định *phạm vi*.** Phạm vi nguồn, owner và tenant được chốt ở route **trước** router và được truyền vào dưới dạng `AuthorizedScope` bất biến ([14](14-SECURITY-INVARIANTS.md)).
3. **Router mặc định xác định (deterministic) và rẻ.** Bậc 0 của [04](04-QUERY-UNDERSTANDING-AUDIT.md) §4. Không thêm lời gọi LLM cho định tuyến. Lời gọi LLM duy nhất được phép tái dùng là lời gọi viết lại hội thoại đã có.
4. **Mọi pipeline kết thúc bằng cùng một `VerificationStage`** trước Finalize. Bước này xác định, rẻ, và kiểm: có bằng chứng không, trích dẫn có thuộc context không. Phần đắt (NLI, LLM judge) là tuỳ chọn theo ngân sách.
5. **LangGraph vẫn là engine.** Không viết orchestrator mới. Mỗi pipeline là một subgraph hoặc một chuỗi node được dựng từ registry. Modular RAG [2] mô tả flow pattern; LangGraph đã biểu diễn được cả bốn (tuyến tính, điều kiện, rẽ nhánh, vòng lặp).
6. **Legacy adapter trước, thay thế sau.** Round 2–3 chỉ bọc mã hiện có vào hợp đồng mới. Hành vi phải giống hệt, được chứng minh bằng parity test.

## 3. TO-BE

```
route /query
 └─ build QueryRequest + AuthorizedScope (auth, owner, tenant, nguồn đã chọn)  ← NGOÀI router
     └─ QueryAnalyzer (deterministic; + tái dùng JSON của rewrite hội thoại)
         └─ Router(QueryRequest, features, budget) → QueryPlan{pipeline_id, params, reason}
             └─ PipelineRegistry[pipeline_id] → subgraph LangGraph gồm các operator:
                 Retrieve*(RetrievalRequest) → EvidenceSet
                 Rerank / Filter / Compress (EvidenceSet → EvidenceSet)
                 ContextBuilder (EvidenceSet → ContextBundle, theo token budget)
                 Generate (ContextBundle → GenerationResult)
             └─ VerificationStage (GenerationResult, EvidenceSet) → VerificationResult
             └─ HITL gate (nếu policy) → Finalize (cache theo scope + index_version, usage, trace)
```

| Thành phần | Trách nhiệm | Thay cho / tái dùng |
|---|---|---|
| `QueryRequest` | Câu gốc, câu standalone, lịch sử đã lọc phạm vi, `AuthorizedScope`, ngân sách, `job_id` | init_state dict (`main.py:4958-4996`) |
| `QueryAnalyzer` | Đặc trưng xác định (NFC, không dấu, so sánh, số, multi-entity, follow-up) | `_classify_query_type` + Supervisor keyword |
| `Router` | Chọn `pipeline_id` + `route_reason`; luật trước, model nhỏ sau (nếu đo được lợi) | Ngầm định "Memory Tree trước" |
| `PipelineRegistry` | Ánh xạ `pipeline_id` → cách dựng subgraph; phiên bản pipeline | Khối `if` cờ ở `query_graph.py:1084-1152` |
| `ModuleRegistry` | Ánh xạ tên → implementation cho retriever/reranker/generator/verifier | Import trực tiếp trong node |
| `BudgetManager` | Ngân sách độ trễ/token theo truy vấn; quyết định bỏ bước đắt khi sắp vượt | Timeout rời rạc từng node |
| Operator tracing | `trace_id`, `pipeline_id@version`, `module@version`, thời gian, trạng thái (`applied/fallback/skipped`) | `log_node_event` (giữ bảng, thêm cột) |
| Legacy adapter | Bọc `HybridRetriever`, `query_with_memory_tree`, `rerank`, `qa_chain` vào hợp đồng mới | — |

## 4. Có over-engineering không? (tự phản biện)

| Rủi ro | Đánh giá | Quyết định |
|---|---|---|
| Registry cho 1–2 implementation | Registry chỉ đáng khi có ≥ 2 pipeline thật | Round 3 dùng **dict tĩnh** trong một file, không plugin/discovery |
| Router thêm độ trễ | Router xác định tốn khoảng 1 ms. Router LLM sẽ thêm cả một lời gọi, tức nhiều giây với gpt-oss-120b | Cấm router LLM ở Round 4 |
| 7 pipeline cùng lúc | Chỉ A (legacy), B (fast factual), D (hierarchical) và G (abstention) có dữ liệu chứng minh nhu cầu ngay. C/E/F cần benchmark trước | Triển khai theo bằng chứng ([15](15-MIGRATION-ROADMAP.md)) |
| BudgetManager | Đã có timeout + quota; ngân sách chung chỉ cần khi pipeline có vòng lặp (E, F) | Hoãn tới Round 5 |
| Song song BM25/FAISS | Corpus mỗi user vài trăm chunk; lợi ích nhỏ so với LLM | Không làm |

## 5. Verified / Inferences / Unknowns
- **Verified:** AS-IS khớp mã và cờ production (08).
- **Inferences:** lợi ích của TO-BE chỉ là giả thuyết cho tới khi có benchmark ([16](16-EXPERIMENTAL-DESIGN.md)).
- **Unknowns:** phân bố loại câu hỏi thật, quyết định tỷ lệ pipeline nào được dùng.

## §R. Điều chỉnh sau review chéo (thay thế các phần mâu thuẫn ở trên)

Nguồn: [review/claude-adjudication.md](review/claude-adjudication.md).

- **AS-IS (§1).** Không phải node nào lỗi cũng fallback chất lượng. CheckSources, RetrieveFAISS, ContextBuilder và GenerateAnswer có thể đi tới ErrorHandler, tức kết thúc lỗi (`query_graph.py:1094-1169`). Chỉ rerank, NLI, grader và Memory Tree fallback chất lượng.

- **Quy mô.** Round 2 chỉ dùng `AuthorizedScope`, `EvidenceItem`, `EvidenceSet`. `PipelineRegistry`, `ModuleRegistry`, `QueryPlan`, `ContextBundle`, `GenerationResult`, `VerificationResult` chỉ thêm khi có pipeline thứ hai thực sự chạy. Thiết kế đầy đủ ở §2–4 giữ làm *phương án*, không phải cam kết.

- **Trích dẫn.** Kiểm chứng sau sinh dựa trên ALCE [21] và RAGChecker [6], không dựa trên Self-RAG [5]. StudyMap không fine-tune mô hình sinh token phản tỉnh; xem 01 §5.8. Memory Tree là cây tóm tắt theo cấu trúc tài liệu, **khác** RAPTOR [16], vốn phân cụm ngữ nghĩa (UMAP + GMM) và có collapsed-tree retrieval.

- **Ghi nhận thêm (agy).** `node_context` được tiêm vào `init_state` (`main.py:4985-4989`) nhưng không có trong `QueryState`, nên LangGraph bỏ. Cần khai báo kèm kiểm owner, hoặc xoá phần tiêm chết.
