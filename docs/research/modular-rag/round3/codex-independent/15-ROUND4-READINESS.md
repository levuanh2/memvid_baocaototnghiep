# Round 4 readiness

> Cập nhật quyền: kết nối đã đăng được review COMMENT #6314644052 trên PR #299. Các ghi nhận 403 dưới đây mô tả lần bàn giao trước; xem HANDOFF-UPDATE.md cho trạng thái mới.

Verdict: **BLOCKED cho implementation/release claims; draft specification và QA harness đã có.**

| Điều kiện | Trạng thái / owner tiếp theo |
|---|---|
| Exact integrated Round 2 targeted regression | 128 passed / Codex |
| Oracle và reusable comparison harness | Có, fixtures; cần chạy implementation scoped FAISS Claude |
| Round 3 AuthorizedScope | #299 review REQUEST_CHANGES cho eval regression; cần delta review |
| Integrated full CI | #298 code reviewed; cần merge và exact push run thật |
| Evidence Safety Gate consumers | Chưa có ở base; acceptance fixtures chuẩn bị |
| Redis epoch / multiworker consistency | Known strict-xfail; tiếp tục giữ OFF production |
| HITL full bypass matrix | 15 graph cases + OFF control; single-flight/revocation/restart còn thiếu |
| Dataset v2 | NOT RUN: dataset thật chưa có; chưa có 150 mẫu human review |
| Local model benchmark / calibration | NOT RUN trong phiên này; không model weights/cache của Claude |
| Full backend / PostgreSQL | BLOCKED bởi auto-review external Supabase risk / thiếu local services; không full PASS |
| Reviewer độc lập cho QA do Codex viết | Chưa có, không tự nghiệm thu |
| GitHub handoff / QA PR | BLOCKED: write/comment/review 403, git không có credential |

Thứ tự tiếp theo: gửi patch/review cho Claude hoặc mở quyền write phù hợp; fix #299 và review delta; merge #298 bởi owner/reviewer có quyền; chạy QA vào scoped retrieval/gate implementations khi xuất hiện; cung cấp dataset/model manifest thật; chạy full CI trên exact integration SHA trong môi trường test cô lập đã xác minh. Chỉ cập nhật readiness khi có evidence mới.

Không deploy, không merge main, không D1 production, không rebuild/relabel production index, không đụng production checkpoints, không bật Redis/HITL/NLI/CRAG, không tạo Supabase project. Shadow routing và verifier vẫn chỉ là specification, không runtime-enabled.
