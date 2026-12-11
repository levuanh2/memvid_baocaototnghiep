# 17 — Đặc tả triển khai Round 2 (bản sau review chéo)

- **SHA gốc:** `dd3427e120c80552851236fbe23e99a039761371`
- **Ngày:** 2026-12-11
- **Tác giả:** Claude
- **Review:** [review/codex-review-of-claude-11-17.md](review/codex-review-of-claude-11-17.md), [review/agy-review.md](review/agy-review.md). Bảng phân xử: [review/claude-adjudication.md](review/claude-adjudication.md).

## Thay đổi so với bản nháp (theo review)

- Bản nháp gộp 9 kiểu dữ liệu, 4 adapter, state kép và harness mới vào một round. Codex chỉ ra phạm vi quá rộng để còn gọi là "không đổi hành vi".
- Bản này tách hai nhóm:
  - **sửa lỗi** (PR-1a, PR-1b): *cố ý* đổi hành vi, ghi rõ từng thay đổi;
  - **nền tảng** (PR-2 → PR-4): không đổi hành vi, phạm vi nhỏ hơn.
- Bỏ khỏi Round 2: `PipelineRegistry`, `ModuleRegistry`, `QueryPlan`, `ContextBundle`, `GenerationResult`, `VerificationResult`. Thêm vào khi có pipeline thứ hai thực sự cần.

## PR-1a · Sửa lỗi đúng đắn và cache (cố ý đổi hành vi)

| Mục | Thay đổi | File | Test mới | Hành vi đổi |
|---|---|---|---|---|
| POST-01 | Rerank thành công thì sắp lại `retrieved_stems` theo `idxs` | `query_graph.py:445-457` | Rerank đảo thứ tự 2 nguồn, tag tắt: `payload.chunks[i].stem` khớp chunk | Tên tài liệu trong "Bằng chứng" đúng |
| Rerank lỗi (agy) | `rerank_texts` trả kèm trạng thái `applied/fallback`. Fallback thì graph ghi `rerank_status="failed"` và **không** đưa điểm 0.0 vào `rerank_scores` | `rerank.py:326-336`, `query_graph.py:437-457` | Reranker ném lỗi: status `failed`, `rerank_scores` rỗng | Chỉ trace |
| GEN-05 | Retrieval rỗng thì `cache_write_allowed=False` | `query_graph.py:356-359` | Retrieval rỗng: `set_cached` không được gọi | "Không tìm thấy" không bị cache |
| GEN-06 / RET-04 | Key L1 thêm phiên bản **của cả hai index**: `index.json` và `memory_index.json` (mtime_ns + size). Phải giữ tương thích `_parse_cache_key` (`main.py:362-364`) | `main.py:359-417`, `llm_cache.py:186-193` | Đổi mtime từng index → miss | Cache hit giảm sau reindex |
| Delete invalidation (agy) | `delete_source_v2` (`main.py:6785`), `POST /delete-source` (`:5642-5647`) và soft-delete xoá L1 `_query_cache` và gọi `llm_cache.invalidate_all()` | `main.py` | Xoá nguồn → truy vấn lại không trả câu cũ | Không còn trả lời từ tài liệu đã xoá |
| Lịch sử fail-open (agy, SEC-06) | `build_recent_conversation_context` lỗi thì `history = []`, **không** giữ lịch sử phiên chưa lọc theo tài liệu | `main.py:4905-4932` | Builder ném lỗi: `history == []` | Câu follow-up mất ngữ cảnh khi lỗi (an toàn hơn) |
| Probe embedding mỗi query (agy, IDX-07) | Cache `_load_memory_index()` theo `(mtime_ns, size)`; lấy dim từ `embedding_identity()` thay vì gọi `encode(["dimension_check"])` | `memory/tree.py:724-775, 1037` | Hai truy vấn liên tiếp: `encode` gọi 0 lần cho probe | Bớt 1 lời gọi embedding trả phí mỗi truy vấn Memory Tree |

## PR-1b · Harness đánh giá không nói dối

| Mục | Thay đổi | Test |
|---|---|---|
| EVAL-01 | Có câu lỗi thì ghi `error_summary.json` (có `n_errors`, danh sách lỗi), **không** ghi `aggregate.json`, và exit ≠ 0 | Adapter ném lỗi: không có aggregate, exit code ≠ 0 |
| EVAL-02 | Preflight kiểm dependency và model cache trước khi chạy | Thiếu module: preflight dừng trước câu đầu tiên |

- PR-1a và PR-1b độc lập, deploy được riêng.
- Playbook: mỗi lỗi một file mới trong `.playbook/known-issues.d/` (root cause, prevention, regression note), theo `AGENTS.md`.

## PR-2 · Hợp đồng tối thiểu

- `shared/interfaces/rag.py` chỉ gồm `AuthorizedScope`, `EvidenceItem`, `EvidenceSet` ([12](12-MODULE-CONTRACTS.md) §2, đã sửa theo review).
- `AuthorizedScope` chỉ dựng qua **một factory đáng tin** `authorized_scope_from_request(...)` ở route:
  - auth bật: `public=True` bị từ chối;
  - auth tắt và không chọn nguồn: scope mang cờ tường minh `all_sources=True`, không dùng `source_stems` rỗng mang nghĩa ngầm.
- `EvidenceItem.chunk_id` đổi tên thành `legacy_embedding_id`: vị trí FAISS, **không bền** qua rebuild. ID bền chờ migration `document_chunks.id`.
- Test hợp đồng:
  - scope rỗng không có `all_sources` thì lỗi;
  - reranker không thêm item;
  - item ngoài scope thì fail;
  - kiểu kiểm bằng mypy trên adapter và call site, không chỉ `isinstance`.

## PR-3 · Adapter + `evidence_set` song song

- **Khai báo trong `QueryState`** (`app/graphs/state.py:38-102`): `evidence_set: NotRequired[Optional[dict]]`, dạng JSON-safe để checkpoint serialize được. LangGraph bỏ khoá không khai báo (`state.py:31, 74-84`).
- Nguồn sự thật ở Round 2–3: **khoá cũ**. `evidence_set` là phép chiếu xác định từ khoá cũ. Đảo chiều chỉ ở Round 4, kèm migration checkpoint.
- Tách thành PR nhỏ, mỗi adapter một PR:
  - 3a: `HybridRetrieverAdapter`;
  - 3b: `LegacyRerankerAdapter`;
  - 3c: `LegacyMemoryAnswer`, interface tạm, **vẫn trả câu trả lời**, không giả là retriever ([12](12-MODULE-CONTRACTS.md) §4).
- Parity test cho mỗi PR: fixture index nhỏ cố định + LLM stub; hai đường cho cùng `retrieved_chunk_ids`, `retrieved_stems`, payload.
- Checkpoint: resume `tests/fixtures/checkpoints_lg0257_cp2021.sqlite` xanh, cả HITL on và off.

## PR-4 · Seam cho harness gọi graph thật

- **4a (seam):** `build_query_graph` nhận thêm hai thứ được tiêm vào:
  - retriever theo chế độ: BM25-only, dense-only, ensemble;
  - provider LLM, để stub được (hiện QA chain tự import provider ở `qa_chain.py:56-63`).
- **4b (harness):** `GraphEvaluationAdapter` dùng seam 4a và **cô lập** từng run:
  - L1 `_query_cache` no-op;
  - L2 no-op;
  - checkpointer tạm;
  - `data_dir` tạm;
  - không ghi quota/log production.

  `EvaluationControls` hiện chỉ tắt L2 (`evaluation/runtime.py:16-23`).
- Parity với `EvaluationPipeline` cũ chỉ cho các chế độ seam hỗ trợ trực tiếp; chế độ nào không hỗ trợ thì ghi rõ.

## PR-5 (tuỳ owner) · Quan sát production
- Đếm `runtime_path` theo ngày (chỉ số đếm, không nội dung) để đóng các mục UNKNOWN ở 08. Không đổi cờ production.

## Thứ tự
PR-1a ∥ PR-1b (độc lập) → PR-2 → PR-3a/b/c → PR-4a → PR-4b.

## Acceptance tổng
- Test BE hiện có xanh, **trừ** các golden output cố ý đổi ở PR-1a. Mỗi thay đổi đó được liệt kê trong mô tả PR, kèm assert mới.
- Mutation check: bỏ từng sửa đổi PR-1a/1b thì test tương ứng đỏ.
- Test an ninh/HITL theo đường, chạy với HITL on và off:
  - cache hit;
  - Memory Tree hit;
  - retrieval rỗng;
  - câu trả lời sinh;
  - reject/edit;
  - resume checkpoint cũ.
- `git diff --check` sạch. Không còn P0/P1 **do Round 2 đưa vào hoặc nhắm tới**.
- Không đổi contract FE (chỉ thêm khoá).

## Ngoài phạm vi Round 2
- Router, pipeline mới, prompt mới, registry.
- Bật/tắt cờ production, rebuild index, migration DB.
- Startup guard `AUTH_PROTECT_APP_APIS` (SEC-02): đề xuất cho Round 3; owner quyết.
- Single-flight + HITL (SEC-07): tiềm ẩn vì prod không có Redis; sửa trước khi bật Redis hoặc HITL.
