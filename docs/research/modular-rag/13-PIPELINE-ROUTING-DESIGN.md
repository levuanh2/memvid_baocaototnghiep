# 13 — Thiết kế pipeline và router

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371` · **Ngày:** 2026-12-11 · **Tác giả:** Claude
- Cơ sở: Adaptive-RAG [3] (phân loại độ phức tạp → không truy hồi / một bước / nhiều bước), CRAG [4], Self-RAG [5], hierarchical retrieval (RAPTOR, xem [01](01-LITERATURE-REVIEW.md)).

## 1. Bảy pipeline

| ID | Pipeline | Operator | Khi nào chọn | Có bằng chứng cần không | Round |
|---|---|---|---|---|---|
| A | `legacy` | Đúng graph hiện tại (Memory Tree → hybrid → rerank → generate) | Mặc định cho tới khi router được chứng minh; cũng là đường rollback | — | 2–3 |
| B | `fast_factual` | hybrid → rerank → context → generate → verify | Câu sự kiện/định nghĩa/số liệu, một thực thể | Có: E3 tốt nhất ở recall/MRR (KET_QUA §3); đường A hiện gửi câu sự kiện vào Memory Tree | 4 |
| C | `comparative` | hybrid **cân bằng theo nguồn/thực thể** → rerank → generate với khung so sánh | `compare` + ≥ 2 thực thể hoặc ≥ 2 tài liệu | Chưa: cần nhóm "so sánh" và "cross-document" của benchmark | 5 |
| D | `hierarchical_summary` | Memory Tree node (document/section) **làm evidence** → chunk_refs → generate → verify | Tổng quan / ý chính / "file này là gì" | Có: đó là chỗ Memory Tree có lý do tồn tại; giữ được hành vi mà người dùng đã quen | 4 |
| E | `multi_hop` | phân rã → retrieve từng ý → hợp nhất evidence → generate | Multi-hop được đánh dấu bởi đặc trưng | Chưa: corpus hiện không có câu multi-hop có nhãn | 5 |
| F | `corrective` | B + grade theo **từng vế** + viết lại ≤ 1 | Khi verify của B trả `partial`/`none` và còn ngân sách | Chưa: E5 không đổi bằng chứng trên 25 câu (KET_QUA §3b) | 6 |
| G | `abstain` | không generate; trả thông điệp "tài liệu không có thông tin" + gợi ý | Retrieval rỗng, hoặc verify `none` sau B/F | Có: KET_QUA §3c (không nấc nào từ chối V11) | 4 (mức xác định), 6 (mức có điểm) |

A luôn tồn tại. Router chọn A khi có lỗi hoặc khi cờ `ROUTER_ENABLED=0`.

## 2. Router

### 2.1 Đầu vào (đều có sẵn, không gọi LLM mới)
- Đặc trưng xác định từ `QueryAnalyzer` ([04](04-QUERY-UNDERSTANDING-AUDIT.md) §4):
  - `is_summary`, `is_compare`, `is_locate`, `has_number`, `n_entities`, `n_selected_sources`, `is_followup`, `len_tokens`.
- `query_kind` từ JSON của lời gọi viết lại hội thoại, khi lời gọi đó đã chạy.
- `scope.source_stems` (chỉ đếm, không mở rộng).

### 2.2 Luật v1 (thứ tự cố định, ghi `route_reason`)
```
if not ROUTER_ENABLED or error           -> A  ("router_off" | "router_error")
if is_summary                            -> D  ("summary_keyword")
if is_compare and (n_entities>=2 or n_selected_sources>=2) -> C if enabled else B ("compare")
if multi_hop_signal and E enabled        -> E
else                                     -> B  ("default_factual")
after B: verify.none -> G ; verify.partial and budget ok and F enabled -> F
```

### 2.3 Router có thêm độ trễ không
- Luật v1 chạy trong cùng tiến trình, chỉ là thao tác chuỗi, cỡ dưới 1 ms. Không có I/O.
- So với hiện tại, router **giảm** độ trễ ở hai chỗ:
  - câu sự kiện không còn đi qua Memory Tree trước (bỏ một lần tìm node, và trong trường hợp timeout là bỏ cả một lời gọi LLM bị vứt đi, INV-04);
  - D không còn phải "thử rồi rơi".
- Cấm router dùng LLM ở Round 4. Chỉ thêm bộ phân loại học máy nhỏ nếu benchmark chứng minh luật sai ≥ X% (ngưỡng owner chốt) và lời gọi đó < 50 ms trên CPU.

## 3. Ràng buộc chung cho mọi pipeline

Mọi pipeline nhận `QueryRequest` đã có `AuthorizedScope` và **không có quyền tạo scope mới**. Chi tiết ở [14](14-SECURITY-INVARIANTS.md). Mọi pipeline:
- kết thúc bằng `VerificationStage`;
- đi qua HITL gate khi policy bật;
- ghi trace `pipeline_id@version`;
- tôn trọng huỷ ở ranh giới node;
- dùng chung usage reservation.

## 4. Rollout
1. Shadow mode: router chạy, ghi `would_route`, vẫn thực thi A. So phân bố route với kết quả A trên benchmark.
2. Bật cho nhóm câu `summary` → D và `default_factual` → B sau khi benchmark ([16](16-EXPERIMENTAL-DESIGN.md)) cho thấy không kém A ở correctness và faithfulness (paired bootstrap, CI dưới ≥ −0.05).
3. C/E/F chỉ bật sau khi có dữ liệu benchmark tương ứng.

## 5. Findings / Acceptance

| ID | Nội dung | Ưu tiên | Kiểm chứng | Acceptance |
|---|---|---|---|---|
| RT-01 | Router v1 xác định có trace | P0 | Unit test bảng luật; trace có `route_reason` | 100% job có route; shadow mode 1 tuần không lỗi |
| RT-02 | D thay "Memory Tree mặc định" | P0 | Benchmark nhóm tóm tắt | D ≥ A ở correctness trên nhóm tóm tắt |
| RT-03 | G cho retrieval rỗng/verify none | P1 | Bộ không-có-bằng-chứng, 3 nhóm hành vi | "Trả lời hẳn" giảm; câu có đáp án không bị từ chối nhầm (false abstain ≤ 5%) |
| RT-04 | Không tăng p50 độ trễ | P1 | Đo p50/p95 trên benchmark, cùng provider | p50 không tăng; p95 không tăng quá 10% |

## §R. Điều chỉnh sau review chéo (thay thế các phần mâu thuẫn ở trên)

Nguồn: [review/claude-adjudication.md](review/claude-adjudication.md).

- **Độ trễ là giả thuyết.** Chưa đo con số "< 1 ms" lẫn câu "giảm độ trễ". Bỏ qua Memory Tree có thể *chậm hơn* khi Memory Tree trúng nhanh. Bước viết lại hội thoại vẫn chạy trước router (`main.py:4939-4956`). Đo theo từng route: cache nóng/lạnh, Memory Tree trúng/trượt, p50/p95, token.

- **Đặc trưng phải định nghĩa trước RT-01.** Cần thuật toán xác định cho `n_entities` và `multi_hop_signal`, thứ tự ưu tiên, cách phá hoà, nguồn của `budget ok` (BudgetManager đang hoãn), và ví dụ trace. Chưa có các thứ này thì RT-01 chưa triển khai được.

- **Thứ tự luật.** `compare` và nhiều thực thể được xét **trước** `is_summary`. Ví dụ: "Tóm tắt điểm khác nhau giữa chương 1 và 2" vào C/B, không vào D.

- **F không chạy sau sinh.** Chấm điểm và tinh lọc bằng chứng chạy **trước** GenerateAnswer, theo [4] §4.4. `verify.partial` chỉ gắn caveat hoặc từ chối, không sinh lại toàn bộ, trừ khi còn ngân sách thời gian. Lý do: `AI_TIMEOUT_SEC=110` và gunicorn timeout 120 s.

- **Đường D trượt** rơi về B, có ghi `route_reason=memory_miss`.

- **VerificationStage cho mọi đường** là yêu cầu của **Round 4**. Ở Round 2–3 giữ parity với legacy. Định nghĩa verification riêng cho cache hit, Memory Tree, G và retrieval rỗng.

- **Non-inferiority (RT-02/04).** Benchmark cũ 25 câu không đủ. Đăng ký trước thang điểm (judge 0–2), biên, và cỡ mẫu paired.

- **Trích dẫn.** [2] cho routing modular; [3] được *chuyển thể*, bỏ nhánh không-truy-hồi vì StudyMap luôn hỏi trên tài liệu riêng của user và [3] dùng bộ phân loại T5 học được, còn ở đây là luật; [4] cho chấm trước sinh; [21]/[6] cho kiểm chứng sau sinh. Memory Tree được *đối chiếu* với [16], không đồng nhất.

- **Phạm vi.** Round 4 chỉ làm A (legacy), B, D, G. C, E, F hoãn tới khi 16 chứng minh nhu cầu có đủ power.
