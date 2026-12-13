# 00 — Tóm tắt điều hành · Modular RAG Round 1

- **SHA audit:** `dd3427e120c80552851236fbe23e99a039761371` (= `origin/main` ngày 2026-12-11, cũng là bản đang chạy production)
- **Người thực hiện:**
  - Claude: điều phối, runtime EC2 read-only, các báo cáo 02, 04, 07–17;
  - Codex: 03, 05, 06;
  - agy: 01, REFERENCES.
- **Review chéo:** Codex review phần của Claude; Claude review phần của Codex. Không ai tự chấm bài mình.
- **Phạm vi:** chỉ audit và thiết kế. Không sửa mã production, không deploy, không đổi cờ, không SQL ghi, không gọi API trả phí.

## 1. StudyMap đang dùng loại RAG gì

**Advanced Hybrid RAG, partially modular**, gồm:
- một đường **hierarchical summary retrieval (Memory Tree)**, đang là đường trả lời mặc định;
- các thành phần **Corrective-RAG-inspired** (CRAG, NLI) và HITL đã cài đặt nhưng **tắt trên production**.

**Không phải** GraphRAG. Memory Tree là cây tóm tắt document → section, tìm bằng vector phẳng, không duyệt cạnh quan hệ. Cũng **không phải** Agentic RAG. Chi tiết và rubric 20 tiêu chí: [09](09-MODULAR-RAG-GAP-ANALYSIS.md).

## 2. Kiến trúc thực tế (production)

```
/query → auth + owner scope (fail-closed) → quota → [LLM viết lại câu follow-up]
→ CheckSources → Cache L1 (RAM) → Memory Tree trả lời trực tiếp (thử đầu tiên)
   └ miss/“ở đâu”/timeout 15 s → Hybrid BM25+FAISS (FPT embedding, k=20)
      → FPT rerank (top 6) → Context → gpt-oss-120b (Gemini chỉ khi dựng model hỏng) → Finalize
```
Sơ đồ đầy đủ: [02](02-CURRENT-RAG-INVENTORY.md) §2, [11](11-PROPOSED-MODULAR-ARCHITECTURE.md) §1.

## 3. Thành phần có trong mã và đang bật trên production

| Bật trên production | Có trong mã nhưng TẮT | Có nhưng KHÔNG chạy được |
|---|---|---|
| Owner scoping, cache theo user, usage/quota | CRAG (`CRAG_ENABLED=0`) | Semantic cache L2 (Redis vắng) |
| Viết lại câu hội thoại (`CONVERSATION_CONTEXT_ENABLED=true`) | NLI (`NLI_ENABLED=0`) | Retrieval cache (Redis vắng) |
| Memory Tree (FE không gửi cờ, nên mặc định bật) | HITL (`HITL_ENABLED=0`) | Single-flight Redis (fail-open) |
| BM25 + FAISS qua LangChain Ensemble | Supervisor (mặc định 0) | |
| FPT rerank bge-reranker-v2-m3 | Late Chunking (`LATE_CHUNKING=0`) | |
| L1 exact answer cache (RAM, 30 phút) | Evaluate/FeedbackLoop (node nối, logic no-op) | |
| LangChain vector store/QA chain/ingest (`USE_LC_*=1`, do env loader đặt) | | |

Nguồn: [08](08-PRODUCTION-RUNTIME-MATRIX.md), đọc read-only từ container ngày 2026-12-11.

## 4. Chưa được kiểm chứng

**Không thành phần nào đạt PRODUCTION VERIFIED.** Bảng `node_logs` (giữ 7 ngày) trên production có 0 dòng, nên không chứng minh được node nào thực sự chạy trên request thật. Cần một truy vấn thử của owner (08 §6).

## 5. Điểm yếu chính (đã đối chiếu mã)

| Mức | ID | Điểm yếu |
|---|---|---|
| P0 | INV-01 | Memory Tree là đường **được thử đầu tiên**, trả lời mọi câu tìm được node, **không có ngưỡng liên quan**; quyết định liên đường không có điểm/trace (QU-03, P1). Tỷ lệ trúng trên prod **chưa đo** |
| P0 | GEN-01 | Đường Memory Tree bỏ qua rerank/kiểm chứng; có `evidence_chunk_ids` nhưng **không có bằng chứng hiển thị** |
| P0 (review chéo nâng mức) | POST-01 | Sau rerank, tên tài liệu trong khung "Bằng chứng" có thể **gắn sai** khi chunk đến từ ≥ 2 nguồn (`retrieved_stems` không được sắp lại; tag nguồn tắt trên prod) |
| P1 | INV-04 | Timeout 15 s của Memory Tree bọc cả lời gọi LLM; quá hạn thì LLM vẫn chạy nền rồi đường B gọi LLM lần nữa (tính token muộn vào usage: chưa chứng minh) |
| P1 | QU-01, QU-02 | Memory Tree bỏ qua câu đã viết lại; lời gọi viết lại chạy cho mọi câu có lịch sử, không có timeout riêng |
| P1 | RET-01 / RET-02 | FAISS lọc nguồn sau top-K toàn cục; retriever không tự thực thi phạm vi (an toàn dựa vào route) |
| P1 | IDX-02 / IDX-06 / IDX-07 | Reindex có thể để lại vector mồ côi; production index 460 metadata so với 459 vector; nhãn embedding của Memory Tree sai |
| P1 | GEN-02 | "Citation" thực chất là danh sách context, chưa có answer attribution |
| P1 | EVAL-01, EVAL-03, EVAL-05 | Harness nuốt lỗi và vẫn ra toàn 0 với exit 0; harness không chạy graph thật; hash dataset công bố lệch manifest run đã lưu |
| P1 | IDX-07 (agy nâng) | Mỗi truy vấn Memory Tree gọi thêm một lần embedding `"dimension_check"` qua FPT (`memory/tree.py:727,753,1037`), không cache. Tốn tiền và thêm độ trễ |
| P2 | SEC-06 (agy) | Dựng ngữ cảnh hội thoại lỗi thì quay về lịch sử phiên **không lọc theo tài liệu** (`main.py:4905-4932`). Cùng user, không lộ chéo user |
| P2 | SEC-04 (agy bổ sung) | `DELETE /sources/<id>` (route FE dùng) không xoá L1 lẫn L2; L1 còn sống 30 phút |
| P2 (tiềm ẩn) | SEC-07 (agy) | Single-flight trả kết quả cache **trước** ReviewGate, bỏ qua HITL. Chỉ xảy ra khi Redis và HITL cùng bật; prod hiện không có cả hai |
| P1 | (review Codex) | GenerateAnswer chỉ chuyển sang Gemini khi *dựng* model FPT hỏng; lỗi lúc gọi FPT không có dự phòng |

> **Correction (2026-12-12): IDX-06 is WITHDRAWN.** Owner decision in the Round 3 brief: do not rebuild the index. Round 2 (`round2/INDEX-INTEGRITY.md`) found that "460 metadata vs 459 vectors" was a counting error: `index.json` has 459 numeric chunk ids plus the `__meta__` key, and FAISS has 459 vectors. The proposed repair of production index entries/vectors is not to be done. RET-01 scoped retrieval was fixed without a rebuild: see `round3/SCOPED-RETRIEVAL-BENCHMARK.md`. IDX-02 and IDX-07 in the same row are not affected. The original text is kept unchanged above as history.

## 6. So với Modular RAG trong nghiên cứu

Đạt:
- functional decomposition;
- reranker thay được;
- backward compatibility.

Một phần (PARTIAL): failure isolation (thread bị bỏ khi timeout vẫn chạy) và security invariants (đúng nhưng nằm rải ở route, retriever không tự thực thi phạm vi).

[2] coi Advanced RAG là một trường hợp đặc biệt của Modular RAG. Các mục dưới đây là **mục tiêu thiết kế của dự án**, không phải điều kiện định nghĩa của bài báo.

Thiếu:
- module registry;
- pipeline-as-data;
- chọn chiến lược theo truy vấn (Adaptive-RAG [3]);
- song song trong query;
- iterative retrieval theo bằng chứng thiếu.

Các tiêu chí còn lại ở mức PARTIAL ([09](09-MODULAR-RAG-GAP-ANALYSIS.md) §2).

## 7. Kết quả baseline

- **Số đã có (tháng 8/2026, stack khác production):** E3 hybrid + rerank đạt recall@6 0.903, MRR 0.920, nDCG@6 0.892, F1@6 0.319 (F1 tính mới hôm nay), n = 25. Không nấc nào trên E3 tách được khỏi nhiễu (paired bootstrap).
- **Không đại diện cho production:**
  - production dùng FPT embedding/rerank và gpt-oss-120b;
  - production thử Memory Tree trước, mà benchmark đã công bố có **0/30** lượt trúng Memory Tree, tức chưa đo đường này.
- **Rủi ro cho luận văn (chương 4):** nếu bảng trong `docs/KET_QUA_THUC_NGHIEM.md` được trình bày như hiệu năng của hệ thống đang chạy trên studymap.space, đó là trình bày sai. Bảng đo:
  - model local (bge-m3, qwen 7B);
  - có NLI, CRAG và HITL, cả ba đang **tắt** trên production;
  - 0/30 lượt trúng Memory Tree, trong khi production thử Memory Tree trước.

  Phải ghi rõ đó là **cấu hình nghiên cứu**, hoặc đo lại đường production (quyết định 2–3 bên dưới).
- **Chạy lại hôm nay:** E0 không hợp lệ vì môi trường local thiếu `langchain_classic`, và harness vẫn báo toàn 0. E1–E3 không chạy vì model không còn trong cache. Chi tiết: [10](10-BASELINE-EVALUATION.md).

## 8. Kiến trúc đề xuất

Adaptive Modular RAG trên **chính LangGraph hiện có**:
- `AuthorizedScope` do route tạo, router không đụng;
- `QueryAnalyzer` và router **xác định** (không LLM);
- registry dạng dict;
- `EvidenceItem` thống nhất, xoá lớp lỗi "ba list lệch nhau";
- mọi đường kết thúc bằng một `VerificationStage`.

Bảy pipeline A–G, nhưng chỉ A, B, D, G có bằng chứng để làm ngay ([11](11-PROPOSED-MODULAR-ARCHITECTURE.md), [12](12-MODULE-CONTRACTS.md), [13](13-PIPELINE-ROUTING-DESIGN.md), [14](14-SECURITY-INVARIANTS.md)).

## 9. Lộ trình

| Round | Nội dung |
|---|---|
| 2 | Sửa lỗi đúng đắn nhỏ + hợp đồng kiểu + adapter + harness chạy graph thật |
| 3 | Operator và registry, parity |
| 4 | Router + B/D/G + VerificationStage |
| 5 | So sánh / multi-hop |
| 6 | Attribution và kiểm chứng trích dẫn |
| 7 | Ablation |
| 8 | Release |

Chi tiết: [15](15-MIGRATION-ROADMAP.md).

## 10. PR cho Round 2

| PR | Nội dung | Thay đổi hành vi |
|---|---|---|
| PR-1a | POST-01 (stem sau rerank), trạng thái rerank lỗi, GEN-05 (không cache "không tìm thấy"), GEN-06 (phiên bản cả hai index trong key L1), xoá cache khi xoá nguồn, lịch sử fail-closed, bỏ probe embedding mỗi query | **Có, cố ý** (liệt kê trong PR) |
| PR-1b | Harness: lỗi thì không ghi aggregate, exit ≠ 0; preflight | Chỉ evaluation |
| PR-2 | Hợp đồng tối thiểu: `AuthorizedScope` (factory đáng tin), `EvidenceItem`, `EvidenceSet` + contract test | Không |
| PR-3a/b/c | Mỗi adapter một PR; `evidence_set` khai báo trong `QueryState`, chiếu từ khoá cũ; parity test | Không |
| PR-4a/b | Seam tiêm retriever theo chế độ + provider; harness gọi graph thật, cô lập cache/checkpoint | Không (chỉ evaluation) |
| PR-5 (tuỳ chọn) | Đếm `runtime_path` theo ngày | Không |

Đặc tả: [17](17-ROUND2-IMPLEMENTATION-SPEC.md).

## 11. Quyết định owner cần đưa ra

1. **Truy vấn thử trên production** bằng tài khoản thử của owner (3 câu), để Claude đếm `node_logs` và chuyển UNKNOWN sang VERIFIED. Owner tự đăng nhập; Claude không nhập mật khẩu.
2. **Môi trường đánh giá local:** cho phép cài `langchain-classic` và tải lại `BAAI/bge-m3` + `bge-reranker-v2-m3` (khoảng 3 GB) để chạy lại E0–E3 trên SHA hiện tại?
3. **Đo stack production** (FPT + gpt-oss-120b) trên phần test của benchmark: có chấp nhận chi phí API không, và hạn mức bao nhiêu?
4. **Nguồn tài liệu cho benchmark 300 câu:** đồng ý chỉ dùng tài liệu công khai/tổng hợp? Ai gán nhãn người (citation, 10% đối chiếu judge)?
5. **Hành vi mặc định Memory Tree:** giữ nguyên tới Round 4 (router), hay thêm ngưỡng điểm sớm hơn như một sửa lỗi?
6. **Checkpoint 309 MB khi HITL tắt:** cho phép dọn thread đã kết thúc (giữ thread đang chờ duyệt) ở Round 2/3?
7. **Cách trình bày chương 4:** gắn nhãn bảng hiện có là "cấu hình nghiên cứu (local, tháng 8/2026)", hay chờ đo lại đường production rồi mới chốt chương?
8. **Phạm vi PR-1:** PR-1a (7 sửa lỗi đúng đắn/cache/an ninh, cố ý đổi hành vi) và PR-1b (harness) deploy riêng trước, hay chờ cùng hợp đồng Round 2?

## Verified / Inferences / Unknowns
- **Verified:** cờ và dữ liệu index trên production; mọi `path:line` được dẫn; số baseline cũ và F1@6.
- **Inferences:** tác động chất lượng của INV-01, GEN-01, POST-01 trên người dùng thật.
- **Unknowns:** đường chạy thực tế trên request thật (cần câu hỏi 1); chất lượng đường Memory Tree (chưa đo).
