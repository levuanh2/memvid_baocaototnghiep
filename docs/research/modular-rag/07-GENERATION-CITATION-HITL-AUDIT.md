# 07 — Audit Generation, Citation và HITL

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371` · **Ngày:** 2026-12-11 · **Tác giả:** Claude
- Nghiên cứu tham chiếu: Self-RAG [5] (tự phê bình và đánh giá hỗ trợ), RAGChecker [6] (claim-level faithfulness), RAGAs [7], ALCE và các công trình kiểm chứng trích dẫn trong [01](01-LITERATURE-REVIEW.md).

## 1. Các đường trả lời và việc kiểm tra mà mỗi đường đi qua

| Đường | Kết thúc ở | Rerank | NLI | CRAG | Evaluate | HITL (nếu bật) | Ghi cache | Khung bằng chứng | Bằng chứng mã |
|---|---|---|---|---|---|---|---|---|---|
| Cache hit (L1) | CacheLookup → Finalize | — | — | — | **bỏ qua** | ✓ (`_route_pre_retrieval` → Review) | không ghi lại | chỉ khi payload lưu sẵn `sources/chunks` (được lưu từ lần đầu) | `query_graph.py:232-238`, `:1001-1009` |
| Memory Tree hit | RetrieveMemory → Finalize | **bỏ qua** | **bỏ qua** | **bỏ qua** | **bỏ qua** | ✓ | ✓ | **không có** (INV-03) | `query_graph.py:283-289` |
| Full retrieval | … → GenerateAnswer → Evaluate → FeedbackLoop → Finalize | ✓ | cờ | cờ | ✓ (no-op ở prod) | ✓ | ✓ | `sources` + `chunks` (≤ 12) | `query_graph.py:1154-1170`, `main.py:1996` |
| CRAG fallback | CRAGFallback → Finalize | ✓ | cờ | ✓ | bỏ qua | ✓ | **không** (`crag_fallback`) | không | `query_graph.py:920-936`, `:778` |
| Retrieval rỗng | RetrieveFAISS → Finalize | — | — | — | bỏ qua | ✓ | không (câu "Không tìm thấy…" vẫn có answer → **có ghi**, xem GEN-05) | không | `query_graph.py:356-359` |
| Lỗi | ErrorHandler → END | — | — | — | — | không duyệt | không | không | `query_graph.py:800-822` |
| Huỷ | `_boc_huy` → done | — | — | — | — | — | không (answer None) | — | `query_graph.py:1047-1059`, `main.py:2100-2116` |
| Human review | ReviewGate → Finalize | — | — | — | — | ✓ | không khi reject | như đường gốc | `query_graph.py:956-987` |

**Kết luận:** các nhánh kết thúc sớm (cache, Memory Tree, retrieval rỗng) **bỏ qua mọi bước kiểm tra chất lượng** trừ HITL. Đúng như brief nghi ngờ. Trên production, nơi HITL tắt, đường Memory Tree, vốn là đường chính, không có rerank, không có kiểm tra mâu thuẫn, không có bằng chứng hiển thị.

Thiết kế HITL thì đúng: mọi nhánh có answer đều đi qua ReviewGate khi bật (`query_graph.py:1006-1007`, `:1164-1170`), còn nhánh lỗi thì không bao giờ được đánh dấu là đã duyệt.

## 2. Sinh câu trả lời

- **Prompt full-retrieval** (`domains/summary/qa_chain.py:36-41`) chỉ yêu cầu "chỉ dùng Context; nếu không đủ, nói rõ — không bịa". Prompt **không** yêu cầu trích nguồn theo đoạn. `INCLUDE_CHUNK_SOURCE_TAGS=0` trên prod (`query_graph.py:135`), nên context không có nhãn nguồn và model không thể trích đúng.
- **Prompt Memory Tree** (`memory/tree.py:861-942`) được tối ưu cho văn phong ("như người thật nói chuyện"). Nó có các ràng buộc mâu thuẫn với kiểm chứng:
  - "Không copy nguyên văn";
  - "Không nhắc chunk, node";
  - chỉ một dòng cuối nói "nếu tài liệu không đủ thông tin, nói ngắn gọn".

  Mục 3c của `docs/KET_QUA_THUC_NGHIEM.md` đã đo được hành vi "trả lời rồi mới rút lại ở câu cuối". Prompt này khuyến khích đúng hành vi đó.
- **Model routing:** gpt-oss-120b qua FPT, Gemini dự phòng (08). `feature="answer"` dùng nhiệt độ factual 0 (`llm_factory.py:252`).
- **Stream:** token được đẩy ra trước khi có bất kỳ kiểm tra nào (`query_graph.py:661-686`). HITL tự tắt stream (`:164-165`), đúng. Nếu sau này thêm bước kiểm chứng sau sinh, stream phải được hoãn hoặc đánh dấu "bản nháp".

## 3. Citation

| Khía cạnh | Hiện trạng | Bằng chứng |
|---|---|---|
| Đơn vị bằng chứng | Chunk *đã truy hồi* (sau rerank), tối đa 12 | `main.py:1996-2037` |
| Liên kết câu trả lời ↔ bằng chứng | **ABSENT**: không biết câu nào trong answer dựa vào chunk nào | — |
| `cited_chunk_ids` lưu hội thoại | Thực chất là *retrieved* ids, không phải *cited* | `main.py:2163` |
| Định danh | `chunk_id` vị trí trong FAISS + `source_stem`; prefix `[Nguồn: …, đoạn N]` chỉ khi bật tag | `query_graph.py:367-377`, `retrieval/citation.py` |
| Kiểm chứng trích dẫn | **ABSENT** | — |
| Điều hướng trích dẫn ở FE | Khung "Bằng chứng" dùng `citeKey(stem, chunk_id)` | `FE/src/components/Layout/SidebarRight.jsx:879-1210` |
| Độ bền định danh qua reindex | Xem [03](03-INDEXING-AUDIT.md): `chunk_id` là vị trí, có thể lệch sau xoá/reindex | — |

Theo phân loại của RAGChecker [6] và ALCE, hệ thống hiện hiển thị **context provenance** (đã lấy gì), chưa có **answer attribution** (câu trả lời dựa vào đâu). Không được gọi khung hiện tại là "citation" trong báo cáo học thuật nếu không nói rõ điều này.

## 4. HITL, checkpoint, resume, huỷ

| Khía cạnh | Hiện trạng | Bằng chứng |
|---|---|---|
| HITL bật được không | Có; build **từ chối** nếu HITL bật mà không có checkpointer | `query_graph.py:1026-1031` |
| Đọc trạng thái chờ duyệt | Fail-closed: không xác định được thì `ReviewStateUnknown`, không công bố answer | `graphs/hitl.py:17-62` |
| Thread id | `job_id`, nên không rò interrupt giữa các lượt | `main.py:4997-5003` |
| Resume | Owner guard trả 404 cho người khác | `main.py:5117-5140` |
| Checkpoint khi HITL tắt | Vẫn dựng SqliteSaver; `/app/memory/checkpoints.sqlite` **309 MB**, sửa lần cuối 2026-11-01 | `query_graph.py:1024-1031`; 08 §3 |
| Huỷ | Chỉ ở ranh giới node; worst case bằng một node | `query_graph.py:1036-1061` |
| Usage | Reserve trước, commit 0 token khi cache hit, release/failed khi lỗi | `main.py:4770-4792`, `:5008-5052` |

## 5. Findings

| ID | Phát hiện | Ưu tiên | Bằng chứng | Đề xuất | Kiểm chứng | Acceptance |
|---|---|---|---|---|---|---|
| GEN-01 | Nhánh Memory Tree (đường thử đầu tiên; tỷ lệ trúng trên prod chưa đo) bỏ qua rerank/NLI/CRAG/Evaluate; có `evidence_chunk_ids` nhưng không có bằng chứng hiển thị | P0 | §1 | Round 6: mọi nhánh có answer đi qua cùng một `VerificationStage` (rẻ, xác định) trước Finalize; Memory Tree xuất `chunks` | Test graph cho từng đường: assert payload có `chunks` hoặc `evidence_status="none"` | Mọi đường trả lời có trạng thái bằng chứng tường minh |
| GEN-02 | Không có answer attribution; "citation" thực chất là danh sách context | P1 | §3 | Bật nhãn nguồn trong context + yêu cầu trích `[n]` trong prompt; hậu kiểm: mỗi `[n]` phải thuộc tập context (xác định), NLI tuỳ chọn theo câu | Bộ 77 `citation_annotations` có sẵn trong `corpus_v1`; `evaluation/quality_metrics.citation_metrics` | Citation precision đo được; 0 trích dẫn trỏ ngoài context |
| GEN-03 | **Giả thuyết** (review Codex hạ mức): prompt Memory Tree ưu tiên văn phong, cấm trích nguyên văn, có thể gây "trả lời rồi rút lại". Benchmark cũ có 0/30 lượt trúng Memory Tree (`KET_QUA_THUC_NGHIEM.md:120`), nên quan sát ở đó **không** chứng minh nhân quả với prompt này | P2 | `memory/tree.py:861-942`; KET_QUA 3c | Hợp nhất về một prompt grounded có quy tắc từ chối đặt **đầu** câu trả lời; giữ văn phong ở phần diễn giải | Bộ 5 câu không trả lời được + 3 nhóm hành vi (sạch / rút lại / trả lời hẳn) | Số câu "từ chối sạch" không giảm; "trả lời hẳn" giảm |
| GEN-04 | Checkpointer vẫn ghi khi HITL tắt; tệp 309 MB, không có dọn dẹp | P2 | `query_graph.py:1024-1033`; 08 §3 | Chỉ compile với checkpointer khi HITL bật, hoặc thêm dọn dẹp theo tuổi cho thread đã kết thúc. **Không** xoá checkpoint đang chờ duyệt | Đếm thread có `next` không rỗng trước khi dọn; test giữ thread pending | Tệp không tăng khi HITL tắt; 0 pending bị mất |
| GEN-05 | Câu "Không tìm thấy dữ liệu phù hợp…" có `answer` nên **được ghi cache** (comment ở Finalize nói không cache fallback, nhưng chỉ chặn `crag_fallback`/`gen_fallback`) | P2 | `query_graph.py:356-359`, `:773-779` | Đặt `cache_write_allowed=False` ở nhánh retrieval rỗng | Unit test: retrieval rỗng → không gọi `set_cached` | Test xanh |
| GEN-06 | Xoá tài liệu chỉ invalidate cache Redis (no-op ở prod), **không** xoá L1 RAM. Khi tải lại tài liệu cùng stem, câu trả lời cũ còn tới 30 phút | P2 | `main.py:5642-5647`; key L1 không có `index_version` (`main.py:359-384`) so với L2 có (`llm_cache.py:234`) | Đưa `index_version()` vào key L1 hoặc xoá L1 trong `invalidate_all` | Test: ghi cache → đổi index → lookup miss | Test xanh |
| GEN-07 | Stream token phát ra trước mọi kiểm chứng | P3 (hiện chưa có kiểm chứng sau sinh) | `query_graph.py:661-686` | Khi thêm VerificationStage: gắn cờ "đang kiểm" ở FE hoặc hoãn stream | E2E | Không hiển thị answer bị chặn như answer cuối |

## 6. Verified / Inferences / Unknowns
- **Verified:** các nhánh và điều kiện từ mã; HITL OFF, Redis vắng, checkpoint 309 MB trên prod.
- **Inferences:** mức độ ảnh hưởng của GEN-01/GEN-03 lên chất lượng thực tế (chưa có trace và nhãn trên dữ liệu hiện tại).
- **Unknowns:** checkpoints.sqlite có chứa thread pending nào không (chưa đọc nội dung; chỉ đọc được kích thước).
