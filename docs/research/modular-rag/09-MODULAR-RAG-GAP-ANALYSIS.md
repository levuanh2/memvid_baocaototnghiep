# 09 — Gap analysis so với Modular RAG

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371` · **Ngày:** 2026-12-11 · **Tác giả:** Claude
- Khung đối chiếu: Modular RAG [2] (module → sub-module → operator; flow pattern tuyến tính / điều kiện / rẽ nhánh / vòng lặp), survey [1], Adaptive-RAG [3], CRAG [4], Self-RAG [5].

## 1. Rubric

Không chấm phần trăm. Mỗi tiêu chí nhận một mức:

| Mức | Định nghĩa dùng ở đây |
|---|---|
| ABSENT | Không có mã |
| PARTIAL | Có mã nhưng thiếu một điều kiện cốt lõi của định nghĩa (ghi rõ điều kiện nào) |
| IMPLEMENTED | Có mã đáp ứng định nghĩa và có test |
| VERIFIED | IMPLEMENTED và chạy trên production có bằng chứng (vòng này: không tiêu chí nào đạt, xem 08 §1) |

## 2. Đánh giá 20 tiêu chí

| # | Tiêu chí | Mức | Bằng chứng | Điều còn thiếu |
|---|---|---|---|---|
| 1 | Functional decomposition | IMPLEMENTED | 17 tên node khả dĩ (`query_graph.py:1063-1137`); với cờ production chỉ 11 node được nối (10 node nền + RerankDocuments) | — |
| 2 | Independent operators | PARTIAL | Node là closure trong `build_query_graph` (`query_graph.py:175-987`), dùng chung biến cục bộ (cờ, `_s`, `retriever`) | Không gọi riêng một operator ngoài graph; không test operator độc lập ngoài vài node |
| 3 | Stable module interfaces | PARTIAL | `shared/interfaces/retriever.py`, `llm.py`, `vectorstore.py` | Hợp đồng retriever hẹp hơn thực tế (INV-06); state là `dict` tự do (`graphs/state.py`) |
| 4 | Replaceable retrievers | PARTIAL | Inject `retriever` (`query_graph.py:93`); Ensemble so với RRF thủ công qua cờ | Ensemble gọi phương thức ngoài Protocol; Memory Tree inject dạng callable khác hình dạng |
| 5 | Replaceable rerankers | IMPLEMENTED | `RERANK_BACKEND` cross_encoder/fpt (`shared/config.py:213`), `tests/test_fpt_rerank.py`, `test_rerank.py` | Chọn qua env toàn cục, không theo pipeline |
| 6 | Replaceable generators | PARTIAL | Chuỗi provider fpt→gemini→… (`llm_factory.py`), `USE_LC_QA_CHAIN` | Hai prompt sinh khác nhau (QA chain và Memory Tree), không cùng hợp đồng |
| 7 | Module registry | ABSENT | — | Không có registry; nối bằng `if` trên cờ |
| 8 | Pipeline composition | PARTIAL | Topology dựng theo cờ lúc build (`query_graph.py:1084-1152`) | Một pipeline duy nhất mỗi tiến trình; không khai báo pipeline như dữ liệu |
| 9 | Conditional routing | PARTIAL | Cạnh điều kiện LangGraph; Memory Tree hit/miss; CRAG grade | Không có router chọn chiến lược theo câu hỏi; Supervisor OFF và chỉ keyword |
| 10 | Parallel execution | ABSENT (trong query) | BM25 và FAISS chạy tuần tự trong Ensemble; rerank một lần | Có song song ở build Memory Tree (`test_memory_tree_parallel.py`), không ở query |
| 11 | Iterative retrieval | PARTIAL | CRAG rewrite ≤ 2 vòng (`query_graph.py:989-998`) | OFF trên prod; viết lại cả câu, không lặp theo bằng chứng thiếu |
| 12 | Per-query strategy selection | PARTIAL | `_classify_query_type` đổi top_k/loại node trong Memory Tree (`memory/tree.py:1005-1035`) | Chỉ trong một nhánh; không chọn giữa các pipeline |
| 13 | Budget-aware scheduling | PARTIAL | Usage reservation/quota (`main.py:4770-4792`), timeout từng node, `QUERY_MAX_CONCURRENT` | Không có ngân sách token/độ trễ theo truy vấn để quyết định bỏ bước |
| 14 | Module-level tracing | PARTIAL | `log_node_event` mỗi node với thời gian và trạng thái (`graphs/logger.py:131`); `rerank_status`, `nli_status`, `crag_status` | Trace production rỗng; không có id phiên bản module; evaluation có trace riêng (`evaluation/trace.py`) khác schema |
| 15 | Module-level evaluation | IMPLEMENTED (ngoài production) | Harness E0–E7 có CI bootstrap và paired bootstrap (`evaluation/metrics.py`); `docs/KET_QUA_THUC_NGHIEM.md` | Harness không dùng graph thật (INV-05); harness nuốt lỗi từng câu (EVAL-01, [10](10-BASELINE-EVALUATION.md)) |
| 16 | Dependency inversion | PARTIAL | Composition root ở `main.py`/`wiring.py` inject phụ thuộc | Node vẫn import trực tiếp `rerank`, `nli`, `grading`, `llm_cache`, `query_rewrite` |
| 17 | Failure isolation | PARTIAL (hạ từ IMPLEMENTED theo review Codex) | Rerank/NLI/grader/cache/Memory Tree lỗi thì fallback chất lượng, không làm hỏng job (`query_graph.py:246-252,293-296,489-502,571-574,845-858`) | Thread bị bỏ lại khi timeout vẫn tiêu tài nguyên (INV-04) |
| 18 | Security invariants | PARTIAL (hạ từ IMPLEMENTED theo review Codex) | Owner scoping fail-closed (`main.py:1588-1614`), cache scope (`main.py:4769`), HITL fail-closed (`hitl.py`), owner guard resume | Nằm rải trong route, chưa là một invariant tập trung mà mọi pipeline mới bắt buộc qua (xem [14](14-SECURITY-INVARIANTS.md)) |
| 19 | Backward compatibility | IMPLEMENTED | "Tắt hết cờ thì topology y hệt cũ" (`query_graph.py:1084-1086`); payload chỉ thêm khoá (`query_graph.py:818-820`) | — |
| 20 | Reproducible experimentation | PARTIAL | Dataset/index đóng băng có hash, seed, manifest (`evaluation/reproducibility.py`) | Dữ liệu và kết quả không nằm trong git; môi trường không tái lập được trên máy này (EVAL-02) |

## 3. Phân loại StudyMap

| Loại | Thuộc? | Lý do |
|---|---|---|
| Naive RAG | Không | Có hybrid, rerank, cache, viết lại |
| **Advanced RAG** | **Có** | Pre-retrieval (viết lại hội thoại), hybrid retrieval, post-retrieval (rerank), cache [1] |
| **Hybrid RAG** (theo nghĩa sparse + dense) | **Có** | BM25 + FAISS hợp nhất bằng weighted RRF |
| **Corrective RAG-inspired** | **Có trong mã, không có trên production** | CRAG grade/rewrite/fallback cài đặt nhưng `CRAG_ENABLED=0`. Grader là lexical/rerank-score, không phải evaluator được huấn luyện như [4]; không có web search |
| **Partially Modular RAG** | **Có** | Tiêu chí 1, 5, 19 IMPLEMENTED; 7 (registry) và 10 (song song) ABSENT; phần còn lại PARTIAL |
| Modular RAG (đầy đủ) | Không, theo rubric 20 tiêu chí của dự án | Lưu ý (review Codex): [2] coi Advanced RAG là *trường hợp đặc biệt* của Modular RAG, và **không** đặt registry, pipeline-as-data hay song song làm điều kiện phân loại bắt buộc. Ba điều đó là **mục tiêu thiết kế của dự án** (khả năng thay module, điều phối động), không phải tiêu chí định nghĩa của bài báo |
| Agentic RAG | Không | Không có agent tự lập kế hoạch/gọi tool; Supervisor là keyword và OFF |
| GraphRAG | **Không** | Memory Tree là **cây tóm tắt phân cấp** (document → section → chunk_refs), truy hồi bằng tìm vector phẳng trên node (`memory/tree.py:1087`), không đi theo cạnh quan hệ. Mind Map có quan hệ nhưng không được dùng cho truy hồi QA. Gần với hierarchical/summary-tree retrieval kiểu RAPTOR hơn là GraphRAG |

**Kết luận phân loại:** StudyMap ở SHA này là **Advanced Hybrid RAG, partially modular, có thành phần Corrective-RAG-inspired (đang tắt trên production), và một đường hierarchical summary retrieval (Memory Tree) đang là đường trả lời mặc định**. Nhận định ban đầu của ChatGPT đúng về danh mục thành phần. Nó thiếu ba điều:
- (a) NLI, CRAG, HITL và Supervisor **không chạy trên production**;
- (b) semantic cache và retrieval cache **không chạy** vì Redis vắng;
- (c) đường chính trên production là Memory Tree, không phải hybrid + rerank.

## 4. Khoảng cách ưu tiên (đầu vào cho 11–17)

| Gap | Tiêu chí | Ưu tiên | Lý do ưu tiên |
|---|---|---|---|
| Router tường minh, có trace và ngưỡng, thay cho "Memory Tree mặc định" | 9, 12, 14 | P0 | Quyết định đường chạy hiện ngầm định và ảnh hưởng mọi câu trả lời |
| Mọi đường trả lời qua cùng một bước kiểm chứng và bằng chứng | 17, 18 | P0 | GEN-01 |
| Hợp đồng module có kiểu (QueryPlan, EvidenceSet…) + adapter legacy | 2, 3, 4, 6, 16 | P1 | Điều kiện để thay module mà không sửa graph |
| Harness gọi graph thật, fail khi có lỗi | 15, 20 | P1 | Không có số đo đáng tin thì mọi bước sau không chứng minh được |
| Registry + pipeline-as-data | 7, 8 | P2 | Chỉ cần khi có ≥ 2 pipeline thật; làm sau router |
| Song song BM25/FAISS | 10 | P3 | Corpus mỗi người dùng nhỏ; lợi ích độ trễ nhỏ so với LLM |
