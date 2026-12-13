> Continuation supersedes historical status below: see 10-PR-REVIEW-LEDGER.md and reports 16–18. PR301 stays Draft; PR302 is a separate versioned metric fix.

# Independent QA — StudyMap Round 3

> Cập nhật quyền: kết nối đã đăng được review COMMENT #6314644052 trên PR #299. Các ghi nhận 403 dưới đây mô tả lần bàn giao trước; xem HANDOFF-UPDATE.md cho trạng thái mới.

Ngày: 2026-12-13 (Asia/Saigon). Trạng thái bàn giao: **PARTIAL / BLOCKED**, không phải nghiệm thu Modular RAG.

Base đã checkout và kiểm chứng: `62673b2d1c5c4196e164e45b7d53291328bc8e33`, nhánh `integ/modular-rag`. Worktree riêng, branch `codex/mr-r3-independent-qa`. Chỉ thêm công cụ evaluation, fixture, test và tài liệu; không sửa production implementation của Claude.

## Kết quả có bằng chứng

| Phần | Kết quả | Giới hạn |
|---|---|---|
| Round 2 targeted suite trên exact base | 128 passed | Không phải full backend / PostgreSQL / production |
| QA độc lập | 88 passed, 6 xfailed (strict) | Xfail là lỗi tái hiện, không phải PASS |
| Scoped retrieval oracle | 11 case tĩnh + race thay snapshot; L2/IP/cosine đối chiếu FAISS thật | Benchmark Python tổng hợp, không phải latency FAISS production |
| Mutation / negative controls | Scope bỏ kiểm tra, stems không hoán vị, cache generation bị vô hiệu hóa, adapter isolation, provenance giả VERIFIED_ANSWER | Không phải mutation score toàn dự án |
| PR #298 @ `5a30d596…` | Code-review APPROVE; 10 gate tests và deploy guard mutations qua | Chưa xác nhận merged SHA / full CI hoàn tất |
| PR #299 @ `f961f59a…` | REQUEST_CHANGES: lỗi evaluation kế thừa auth policy | Review chưa đăng được: GitHub 403 |
| Dataset v2 thực tế | NOT RUN: không có package ở checkout | Không có 300 câu / 150 human review thực tế để audit |
| Full backend | BLOCKED, không có kết quả cuối được xác minh | Bộ kiểm duyệt tự động chặn vì nguy cơ truy cập Supabase chưa xác định |

Tệp `evidence/` lưu benchmark, quan sát GitHub và kết quả testcase đã rút gọn. Chạy lại các lệnh trong `PROGRESS.md`; môi trường độc lập không phải máy Windows / model cache của Claude.

## Finding cần chuyển giao

1. **P1 PR299-EVAL-AUTH:** `AUTH_PROTECT_APP_APIS=true` làm offline GraphEvaluationAdapter bị `scope_not_protected`, trả evidence rỗng. Test `test_codex_eval_isolation.py` qua trên base, đỏ trên PR #299. Không sửa cạnh tranh implementation.
2. **P1 RET-01 (đã biết):** global FAISS top-K rồi lọc scope mất chunk hợp lệ ở sau 40/1.000 distractor. Hai strict-xfail dùng retriever thật.
3. **P1 CACHE-RACE-01/02 (đã biết):** invalidation trong embedding không chặn semantic_store ghi muộn; old index key được đưa vào bucket hiện hành. Redis phải tiếp tục OFF production.
4. **P1 EVIDENCE-CONSUMER-01 (giới hạn đã biết):** projection thất bại không chặn legacy generator. Đây là gap của graph seam khi retriever vi phạm hợp đồng; không chứng minh một leak qua authenticated endpoint production.
5. **P2 EVAL-DUP-01:** `retrieval_metrics([7,7,7], {7}, 3)` cho recall=3. Pipeline phải từ chối hoặc deduplicate output trước tính metric; chưa khẳng định dataset thật đã gặp lỗi này.

Không có trả phí, benchmark LLM thật, deploy, merge main, rebuild index, đổi nhãn embedding, thay production checkpoint hay bật Redis/HITL/NLI/CRAG. Chưa liên lạc thành công với Claude: comment/review/contents write đều bị GitHub trả 403. Không xem việc soạn bàn giao là Claude đã nhận.
