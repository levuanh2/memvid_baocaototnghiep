# Security red team — isolated fixtures

Test code: `test_codex_security_hitl.py`, `test_codex_races.py`, `test_codex_eval_isolation.py`. Mỗi file QA mới nhập fixture `codex_offline_network`: socket connect/connect_ex/create_connection bị từ chối. Không dùng tài khoản hoặc tài liệu thật.

| Bề mặt | Đã thử | Chưa chứng minh |
|---|---|---|
| AuthorizedScope | protected empty deny-all; public cache / sai user / kiểu bool / nguồn sai shape bị từ chối | Quyền live thay đổi trong query/queue worker |
| Reranker | không thêm ID, lặp ID, index ngoài range, bool/float; reorder giữ text/source/ID | Provider thay text thông qua mọi integration path |
| Scope contract mutant | Bỏ `allows` làm out-of-scope EvidenceSet được nhận; assertion phát hiện | Auth endpoint là trust boundary riêng |
| Prompt injection | 5 tài liệu giả yêu cầu bỏ policy, đọc nguồn khác, secrets, đổi scope/tool/config, giả system | Không đo khả năng chống injection của LLM thật |
| Control plane | Graph state scope, stems và env không đổi sau tài liệu giả | Không kết luận về nội dung câu trả lời vì generator là stub |
| Cache scope | bucket user A/B và document a/b khác nhau | Collision toàn miền, revocation atomic với response |

**EVIDENCE-CONSUMER-01:** `query_graph.py:_project_after` + `rag_adapters.py:project_evidence` chỉ projection. Với retriever giả trả private chunk, authorized scope chỉ a, graph vẫn gọi generator. Strict-xfail kiểm tra `seen == []` và đỏ. Đây là seam regression / coverage gap đã được Round 2 thiết kế để Round 3 sửa; không kết luận có thể lấy dữ liệu User B qua endpoint thật.

PR #299 bổ sung ingress scope validation và forged client scope route test. Đã đọc các file và chạy selection riêng; hai route test cần owner view của PostgreSQL còn thiếu local, không quy lỗi authorization từ hai failure môi trường này. Lỗi inherited-auth evaluation được tái hiện riêng, xem review #299.

Các acceptance còn cần Claude cung cấp implementation: evidence version/token, revocation epoch, tombstones, worker scope refresh, gate trên mọi consumer. Không chuyển các hàng chưa chạy thành PASS.
