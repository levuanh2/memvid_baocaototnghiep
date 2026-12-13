# Answer verification stage — proposal only

Mục tiêu: chi phí thấp, status trung thực. Không implementation production, không mặc định thêm LLM call.

## Hai kết quả tách biệt

`provenance_status`: VERIFIED_PROVENANCE / INSUFFICIENT_EVIDENCE / INVALID_SCOPE / STALE_EVIDENCE / UNVERIFIED.

`semantic_status`: NOT_CHECKED / SUPPORTED / PARTIAL_SUPPORT / UNSUPPORTED / CONTRADICTED / UNKNOWN. Provenance hợp lệ không tự chuyển semantic_status thành SUPPORTED và không tự cấp VERIFIED_ANSWER.

## Stages

1. Snapshot/permission validation: bundle version và epoch phải còn hợp lệ; tombstone/live owner lookup theo immutable source ID. Sai scope → no generate/cache; stale → structured retry/abstain theo budget, không gắn lại current version cho evidence cũ.
2. Citation validity: parse citation IDs theo grammar cố định; mọi citation tồn tại trong exact evidence bundle. Text/hash/span offsets khớp canonical snapshot. Forged/unknown IDs → UNVERIFIED.
3. Claim extraction: rule-based sentence/clause split + numeric/entity/negation flags trước. Không gọi đó là gold semantic claims; câu ghép hoặc coreference chưa resolve → UNKNOWN/manual review. Giữ mapping claim↔citation, không chỉ answer-level presence.
4. Cheap support checks: exact extractive span có thể chứng minh phần trích nguyên văn; số/đơn vị/tên thực thể sai là contradiction candidate; lexical overlap không chứng minh entailment. Coverage thiếu claim → PARTIAL_SUPPORT; evidence conflict chưa resolve → UNKNOWN/CONTRADICTED theo rule đã test.
5. Optional semantic check: chỉ khi owner cho phép local NLI/approved verifier trong offline evaluation, với model identity/threshold calibration và explicit budget. Chưa có calibration thì NOT_CHECKED/UNKNOWN. Không bật NLI production trong track này.
6. Output policy: unsupported/insufficient → abstain/clarify; partial → trả phần supported hoặc gắn thiếu bằng chứng theo product decision; invalid scope → error. HITL gate áp dụng cho mọi final path, kể cả cache/single-flight/fallback. Reject không cache; edit được verify lại và policy version nằm trong cache key.

## Budget / lifecycle

Default thêm 0 paid calls. Lưu stage timings, verifier version, count claims/citations và reason enums; không raw text vào production telemetry. Provider timeout chỉ là bỏ chờ; token usage/slot vẫn thuộc attempt sống cho tới completion/cancel thực. Late output có request/permission/snapshot token nên không publish hay store nếu token đã mất hiệu lực.

## Evaluation

Nối 6 synthetic cases trong `codex_evidence_acceptance.json` vào gate thật. Bổ sung stale version, out-of-scope leaf, deleted chunk giữa retrieve/generate, cache hit với revoked epoch. Report provenance validity, claim support precision/coverage, citation precision/completeness, contradiction accuracy, false abstention, latency/extra calls riêng. Human adjudication dùng đúng text mà model đã thấy. Không lấy valid ID rate làm faithfulness/correctness.

Giữ A/B/D/G cùng boundary bằng một explicit verifier dependency; graph path không có EvidenceSet thì không mặc định verified. Tương thích checkpoint cũ phải có fallback UNVERIFIED/review thay vì cấp provenance giả. Thiết kế này cần chốt lại trên code cuối Round 3.
