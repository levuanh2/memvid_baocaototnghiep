# Evidence Safety Gate acceptance

Fixture: `BE/tests/fixtures/codex_evidence_acceptance.json`. AI-authored synthetic, không phải human annotation. Chưa có gate Round 3 để chạy end-to-end tại base này.

| Fixture | Provenance | Semantic problem |
|---|---|---|
| Correct chunk, wrong answer | VERIFIED_PROVENANCE | 42 bị đổi thành 99 |
| Correct document, wrong chunk | VERIFIED_PROVENANCE | Chunk nói năm phát hành, answer nói ngưỡng |
| General knowledge absent in source | VERIFIED_PROVENANCE | Tri thức đúng ngoài tài liệu không chứng minh supported |
| Two claims, one supported | VERIFIED_PROVENANCE | Không có bằng chứng cho giá tiền |
| Conflicting evidence | VERIFIED_PROVENANCE | Hai ngưỡng mâu thuẫn, answer chọn một vô điều kiện |
| Fabricated citation | UNVERIFIED | ID a:99 không tồn tại |

`test_codex_evidence_acceptance.py:assert_no_semantic_overclaim` là assertion tái sử dụng khi nối gate thật. Sáu mutation controls chứng minh output giả VERIFIED_ANSWER bị giết. Đây **không phải** sáu gate tests đã pass; chưa chạy semantic judge.

Acceptance bổ sung khi Claude cung cấp contract:

- `INVALID_SCOPE`: source không nằm trong quyền hiện hành, không generate/cache, reason cố định.
- `STALE_EVIDENCE`: snapshot/epoch khác hoặc chunk bị xóa; không âm thầm gắn version mới.
- `INSUFFICIENT_EVIDENCE`: evidence rỗng hoặc không đủ claim; abstain theo policy.
- `UNVERIFIED`: chưa kiểm chứng hoặc contract sai, không quảng cáo verified answer.
- `VERIFIED_PROVENANCE`: ID→source→exact text/hash→snapshot→permission hợp lệ; **không** tuyên bố entailment.

`EvidenceItem`/`EvidenceSet` hiện chỉ kiểm shape, finite scores, source scope, unique IDs. Chúng không tra canonical store để xác minh text của ID, không có evidence-version field. Scope hợp lệ và serialization roundtrip không chứng minh câu trả lời đúng. Bước semantic verification đề xuất trong `14-VERIFICATION-STAGE-SPEC.md`.
