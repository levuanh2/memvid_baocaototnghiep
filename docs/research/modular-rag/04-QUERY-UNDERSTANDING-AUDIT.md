# 04 — Audit Query Understanding

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371` · **Ngày:** 2026-12-11 · **Tác giả:** Claude
- Nghiên cứu tham chiếu: Adaptive-RAG [3], CRAG [4], Modular RAG [2], survey [1] (khoá trong [REFERENCES.md](REFERENCES.md)).

## 1. Các biến thể câu hỏi trong state

| Trường | Tạo ở | Dùng ở | Ghi chú |
|---|---|---|---|
| `q` / `original_question` | `main.py:4718`, `:4964-4968` | CacheLookup (`query_graph.py:221`), **RetrieveMemory** (`:269`), GenerateAnswer (`:611`), Supervisor (`:943`) | Câu người dùng gõ |
| `standalone_question` | `main.py:4936-4956` (LLM rewrite) | RetrieveFAISS (`:308-312`), Rerank (`:416-420`), CRAG (`:830-834`) | Chỉ khi `CONVERSATION_CONTEXT_ENABLED` (prod: ON) và có lượt cùng phạm vi |
| `rewritten_query` | `query_graph.py:860-900` (CRAG) | RetrieveFAISS, Rerank, Grade | Prod: CRAG OFF → không bao giờ có |
| `query_type` | `memory/tree.py:781-840` (regex) | Chỉ trong Memory Tree (chọn loại node, top_k, độ dài context) | 8 nhãn: overview/main_points/detail/locate/how/compare/why/fact |
| `route` | `query_graph.py:939-953` (keyword) | `use_memory_tree=False` khi route=retrieval | Prod: Supervisor OFF |
| `intent_type` của node | `memory/tree.py:106` (LLM lúc build cây) | Gợi ý prompt trả lời (`:899-908`) | Gắn với node, không với câu hỏi |

## 2. Quan sát

### 2.1 Đa lượt (multi-turn)
- Lịch sử được lọc theo phạm vi nguồn và mốc "xoá ngữ cảnh" (`conversation/context_builder.py:66-90`), sau đó `history=[]` nếu không có lượt cùng phạm vi (`main.py:4927-4930`). Đây là thiết kế đúng về cô lập.
- Mỗi câu hỏi có lịch sử cùng phạm vi đều tốn **một lời gọi LLM viết lại** (`main.py:4943`), kể cả câu đã độc lập. Heuristic rẻ `llm_cache.is_standalone_question` (`llm_cache.py:163-170`) đã có nhưng **chỉ dùng cho cache**, không dùng để bỏ qua lời gọi viết lại.
- Lời gọi viết lại **không có timeout riêng** (`conversation/rewrite.py:124-131`, `llm.invoke(...)` trực tiếp), nên bị chặn bởi timeout của provider/`AI_TIMEOUT_SEC=110`. Nó chạy *trước* CacheLookup, nên một cache hit vẫn có thể phải chờ lời gọi này.
- Câu standalone chỉ phục vụ retrieval chunk; **Memory Tree (đường chính) vẫn tìm bằng câu gốc** (INV-02 ở [02](02-CURRENT-RAG-INVENTORY.md)). Một câu "nó dùng để làm gì?" đi vào Memory Tree với chữ "nó".

### 2.2 Phân loại ý định và định tuyến
- Có **hai bộ phân loại keyword độc lập** cho cùng một quyết định:
  - Supervisor (`query_graph.py:944`) có 8 từ khoá tóm tắt;
  - `_classify_query_type` của Memory Tree (`memory/tree.py:808-837`) có 7 nhóm từ khoá và regex.

  Hai bộ không chia sẻ từ điển, nên có thể mâu thuẫn. Ví dụ "giới thiệu" là `overview` với Memory Tree nhưng không phải `memory` với Supervisor.
- Supervisor **xác nhận chỉ là keyword routing** đúng như nhận định ban đầu (`query_graph.py:939-953`), và đang OFF trên production.
- Quyết định thực sự "trả lời bằng Memory Tree hay bằng retrieval chunk" hiện **không phải một router**. Nó là hệ quả phụ của:
  - cờ request `use_memory_tree` (mặc định True);
  - `query_type == "locate"`;
  - việc tìm được node;
  - timeout 15 s.

  Không có điểm tin cậy, không trace quyết định, không ngưỡng.

### 2.3 Hạn chế của keyword routing tiếng Việt (bằng chứng từ mã)
- So khớp chuỗi con trên `lower()` không chuẩn hoá Unicode. Câu gõ tổ hợp dấu (NFD) như "tóm tắt" dạng NFD sẽ không khớp từ khoá NFC; danh sách có bản không dấu cho Supervisor ("tom tat") nhưng `_classify_query_type` chỉ có bản có dấu (`memory/tree.py:808-814`).
- Thứ tự ưu tiên `if/elif` làm câu nhiều ý bị gán một nhãn. Ví dụ "So sánh chi tiết A và B" thành `detail`, vì `detail_kw` được xét trước `compare_kw` (`:816-827`).
- `"cách "` (có dấu cách) khớp cả "khoảng cách", "cách mạng" và gán thành `how`.
- `locate` là nhãn duy nhất làm Memory Tree nhường đường. Câu sự kiện ngắn ("X ra đời năm nào") thành `fact`, vẫn đi Memory Tree, nơi context chủ yếu là tóm tắt section, dù câu trả lời cần chunk chính xác.
- `_FOLLOWUP_BODY_RE` coi "này" là dấu hiệu follow-up (`llm_cache.py:155-159`), nên "File này là gì?", câu mẫu phổ biến nhất của UI (`memory/tree.py:795`), luôn bị bỏ qua cache khi có lịch sử.

### 2.4 Phân rã truy vấn và đa tài liệu
- **ABSENT:** không có query decomposition, không có multi-hop iteration (CRAG rewrite là viết lại toàn câu, không tách ý). So sánh hai tài liệu chỉ dựa vào việc top-k tình cờ chứa cả hai nguồn. Không có cân bằng theo nguồn trong retrieval (xem [05](05-RETRIEVAL-AUDIT.md)).
- Chọn tài liệu: do người dùng chọn hoặc toàn bộ tài liệu sở hữu (`main.py:1609-1610`). Không có bước chọn tài liệu tự động theo câu hỏi.

## 3. Findings

| ID | Phát hiện | Ưu tiên | Bằng chứng | Đề xuất | Kiểm chứng | Acceptance |
|---|---|---|---|---|---|---|
| QU-01 | Memory Tree dùng câu gốc, bỏ qua standalone | P1 | `query_graph.py:268-269` | Truyền `standalone_question or q` | Unit test follow-up trên graph với Memory Tree stub, assert câu được truyền | Test xanh |
| QU-02 | Lời gọi viết lại chạy cho mọi câu có lịch sử *render ra context không rỗng* (`rewrite.py:118-121` thoát sớm khi rỗng); `.invoke()` ở `:133` không có timeout riêng cho bước viết lại (chỉ còn timeout của provider) | P1 | `main.py:4939-4956`; `rewrite.py:118-133` | Gate bằng `is_standalone_question` (đảo: chỉ viết lại khi heuristic nói follow-up), thêm `run_with_timeout` ngắn (≈8 s), fail-open về câu gốc | Đếm lời gọi LLM trên bộ 50 câu đa lượt; đo p95 trước/sau | Giảm lời gọi viết lại ở câu độc lập ≥ 80% mà recall follow-up không giảm |
| QU-03 | Đã có định tuyến *trong* Memory Tree theo loại câu hỏi (`memory/tree.py:996-1035`) và Supervisor keyword (tắt). Thiếu: quyết định **liên đường** Memory Tree ↔ retrieval có điểm, ngưỡng và trace | P1 (hạ từ P0 theo review Codex: tác động chưa đo; rủi ro thiết kế đã tính trong INV-01) | §2.2; `memory/tree.py:996-1035`; `query_graph.py:939-953` | Router xác định (deterministic) ở Round 4, có `route_reason` trong trace; ngưỡng điểm node | Trace có `route`, `route_reason`, điểm | Mọi job có route ghi được |
| QU-04 | Hai bộ phân loại keyword trùng lặp, không chuẩn hoá Unicode, thứ tự ưu tiên làm mất ý | P2 | `query_graph.py:944`; `memory/tree.py:808-837` | Một module `QueryAnalyzer` duy nhất: NFC + bản không dấu, trả *tập* đặc trưng (compare, summary, locate, numeric, multi-entity) thay vì một nhãn | Bộ 100 câu gán nhãn tay; đo accuracy hai bộ hiện tại so với bộ mới | Accuracy ≥ bộ hiện tại trên mọi nhãn; không thêm lời gọi LLM |
| QU-05 | Không có phân rã truy vấn và multi-hop | P2 | Không có mã | Round 5, chỉ bật cho câu `compare`/multi-entity mà router đánh dấu | Bộ multi-hop trong benchmark 300 câu ([16](16-EXPERIMENTAL-DESIGN.md)) | Recall bằng chứng cho câu multi-hop tăng có ý nghĩa (paired bootstrap CI không chứa 0) |
| QU-06 | "File này là gì?" bị `is_standalone_question` coi là follow-up; **khi hội thoại có lịch sử** thì bỏ qua cache (`query_graph.py:214-217`) | P3 | `llm_cache.py:155-159` | Danh sách câu mẫu UI được coi là standalone | Unit test | Test xanh |

## 4. Mở rộng không thêm nhiều lời gọi LLM

Theo Adaptive-RAG [3], lợi ích đến từ việc **phân loại độ phức tạp trước** để chọn chiến lược. Bộ phân loại ở đó là model nhỏ được huấn luyện, không phải LLM lớn. Với StudyMap (CPU, quota LLM hạn chế), đề xuất theo bậc:

1. **Bậc 0 (không tốn LLM):** đặc trưng xác định (deterministic). Gồm từ khoá đã chuẩn hoá NFC và không dấu, số thực thể/tên tài liệu nhắc tới, có số/đơn vị, độ dài, dấu hiệu so sánh, đại từ follow-up.
2. **Bậc 1 (tái dùng lời gọi đã có):** gộp phân loại vào lời gọi viết lại hội thoại vốn đã tồn tại. Thêm trường `query_kind` vào JSON của `rewrite.py`, tức 0 lời gọi mới cho câu có lịch sử.
3. **Bậc 2 (chỉ khi đo được lợi):** bộ phân loại nhỏ (logistic regression trên embedding FPT đã có của câu hỏi) huấn luyện trên tập dev của benchmark. Không dùng LLM.

## 5. Verified / Inferences / Unknowns
- **Verified:** mọi dòng mã ở trên; Supervisor OFF và Conversation ON trên prod (08).
- **Inferences:** ảnh hưởng chất lượng của QU-01/QU-04 chưa đo.
- **Unknowns:** phân bố loại câu hỏi thật của người dùng (không có log 7 ngày; không được đọc nội dung câu hỏi của người dùng).
