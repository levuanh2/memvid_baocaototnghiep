# 15 — Lộ trình migration

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371` · **Ngày:** 2026-12-11 · **Tác giả:** Claude
- Lộ trình gốc trong brief có 8 round. Bản dưới **điều chỉnh theo audit**:
  - sửa các lỗi đúng đắn đã xác nhận trước khi tái cấu trúc;
  - đưa đo đạc lên trước router, vì không đo được thì không chứng minh được router tốt hơn.

## 1. Lộ trình

| Round | Nội dung | Điều chỉnh so với brief | Điều kiện vào | Điều kiện ra |
|---|---|---|---|---|
| **2** | (a) Sửa lỗi đúng đắn nhỏ, không đổi kiến trúc: POST-01, GEN-05, GEN-06, EVAL-01. (b) Hợp đồng kiểu + legacy adapter + contract test. (c) Harness gọi graph thật (EVAL-03) | Thêm (a) và (c) | Owner duyệt spec 17 | Parity test xanh; mọi test cũ xanh; CI xanh |
| **3** | Tách operator ra khỏi closure; `ModuleRegistry` dạng dict tĩnh; trace thêm `pipeline_id/module@version`; Memory Tree tách "chọn node" khỏi "sinh câu trả lời" (INV-04) | Giữ | Round 2 merge | Hành vi y hệt (parity), độ trễ không tăng |
| **4** | `QueryAnalyzer` + Router v1 xác định (shadow → bật); pipeline B, D, G; `VerificationStage` mức xác định cho mọi đường (GEN-01) | Router đi cùng D/B/G vì đó là chỗ có bằng chứng | Benchmark 300 câu có ít nhất phần dev | Tiêu chí RT-01..04 ([13](13-PIPELINE-ROUTING-DESIGN.md)) |
| **5** | Pipeline C (so sánh, cân bằng nguồn) và E (multi-hop, phân rã); RET-01 (lọc trước top-K) | Giữ, có điều kiện dữ liệu | Có nhãn multi-hop và cross-document | Paired bootstrap trên nhóm tương ứng, CI không chứa 0 theo hướng tốt |
| **6** | Answer attribution (trích `[n]`), kiểm chứng trích dẫn, grade theo từng vế (POST-02), pipeline F | Giữ | Prompt mới được owner duyệt (đổi văn phong) | Citation precision đo được trên 77 nhãn có sẵn |
| **7** | Ablation đầy đủ, độ trễ/chi phí, tối ưu | Giữ | Round 4–6 có số | Bảng kết quả gắn hash dataset/index/SHA |
| **8** | Tích hợp, security review, regression, production readiness theo quy trình release hiện có (backup gate, manifest ký) | Giữ | — | Quy trình release hiện hành |

## 2. Rủi ro regression và cách chặn

| Rủi ro | Round | Chặn bằng |
|---|---|---|
| Mất checkpoint HITL đang chờ khi đổi graph | 3–4 | Giữ tên node `ReviewGate`, thread id = job id; test với fixture checkpoint cũ (`tests/fixtures/checkpoints_lg0257_cp2021.sqlite` đã có) |
| Đổi payload làm hỏng FE | mọi round | Chỉ thêm khoá; test snapshot payload |
| Cache cũ trả kết quả của pipeline khác | 4 | `pipeline_id@version` trong key; bump `PROMPT_VERSION` khi đổi prompt |
| Router chọn sai làm giảm chất lượng | 4 | Shadow mode; cờ `ROUTER_ENABLED`; A làm rollback |
| Thêm độ trễ | 4–6 | RT-04; ngân sách theo pipeline |
| Rò phạm vi qua operator mới | mọi round | Contract test an ninh ([14](14-SECURITY-INVARIANTS.md) §3) bắt buộc trước khi đăng ký |

## 3. Không làm (và lý do)

| Không làm | Lý do |
|---|---|
| GraphRAG | Không có đồ thị quan hệ phục vụ truy hồi QA; chi phí xây đồ thị bằng LLM cao; chưa có câu hỏi trong benchmark cần duyệt quan hệ |
| Router LLM | Thêm nhiều giây mỗi truy vấn với gpt-oss-120b; Adaptive-RAG [3] dùng bộ phân loại nhỏ |
| Bật lại NLI trên CPU production | Đo được 197–298 s/truy vấn trên CPU (KET_QUA §5); 0 mâu thuẫn phát hiện được trong truy vấn thật |
| Bật lại Late Chunking với model CLS-pooling | Đã đo làm sụp không gian vector (KET_QUA §4) |
| Orchestrator mới thay LangGraph | LangGraph đã đủ flow pattern; đổi engine là rủi ro mất checkpoint |

## §R. Điều chỉnh sau review chéo (thay thế các phần mâu thuẫn ở trên)

Nguồn: [review/claude-adjudication.md](review/claude-adjudication.md).

- **Round 2 bắt đầu bằng sửa lỗi.** PR-1a gồm các lỗi đúng đắn, cache và an ninh đã kiểm lại: POST-01, trạng thái rerank, GEN-05, GEN-06 (cả hai index), xoá cache khi xoá nguồn, SEC-06, probe embedding. PR-1b là harness. Sau đó mới tới hợp đồng tối thiểu (PR-2), adapter tách nhỏ (PR-3a/b/c) và seam harness (PR-4a/b). Chi tiết ở 17.

- **Giả thuyết chất lượng, không phải lỗi.** Embedding tiếng Việt (F-01), tách từ cho BM25 (F-03), small-to-big ([35], [36]) và late chunking với pooling đúng ([19]) đưa vào ladder 16 để đo. Không sửa mù.

- **Trước khi bật Redis hoặc HITL:** sửa SEC-07. Startup guard cho `AUTH_PROTECT_APP_APIS` ở Round 3, do owner quyết.
