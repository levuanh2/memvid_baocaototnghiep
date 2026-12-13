# Deterministic router specification v0.1 — proposal only

Input lấy từ trusted route: original/standalone query, verified scope, selected source count, conversation resolution status, index/tree identity, availability và owner flags. Query/document không có quyền đổi flags hoặc grant scope.

## Feature extraction

Unicode NFC, casefold và compact whitespace; giữ số, phủ định và entity strings. Tạo accent-folded form phụ cho keyword matching, không dùng nó làm document identity/cache equality. Features: clear document-summary reference, factual/detail/how/why/locate signals, compare/multi-hop compound, unresolved follow-up, source count, empty scope, tree identity/calibration, configured modules. Không gọi LLM để tạo features. Follow-up dùng standalone question chỉ khi context builder đã xác minh scope; builder lỗi thì không dùng lịch sử unscoped.

| Priority | Điều kiện | Route/reason |
|---:|---|---|
| 0 | Scope invalid / revoked / empty | G / invalid_scope hoặc empty_authorized_scope; invalid scope là error, không semantic abstention |
| 1 | Legacy mode được owner cấu hình | A / compatibility_policy |
| 2 | Follow-up “nó”, “còn phần đó” chưa resolve an toàn | G / clarification_required |
| 3 | Compare/multi-hop/compound chưa hỗ trợ | A / unsupported_complex_intent |
| 4 | Fact/detail/how/why/locate signals | B / factual_intent |
| 5 | Clear scoped summary + exactly one source + calibrated verified tree | D / scoped_summary_calibrated |
| 6 | Summary nhưng calibration/identity thiếu hoặc nhiều source | B / summary_tree_unavailable hoặc summary_multisource_fallback |
| 7 | Không rõ intent | A / unknown_intent |

Tie-breaking: first matching priority; trong factual signals reason chọn detail > why > how > locate > fact, không đổi route. Compare/compound thắng summary keywords. Ví dụ “So sánh A nói về gì và B nói về gì” không vào D. “Tóm tắt thủ đô của Pháp” không được xem là selected-document summary chỉ vì có từ “tóm tắt”. “Tóm tắt PDF này ngắn gọn” có deictic reference nhưng vẫn cần calibration. Không tự invent similarity threshold khi chưa có dev labels.

Router ghi `router_version=deterministic-v0.1`, route, stable reason, feature booleans, source_count; không raw text. Các rule chưa được benchmark trên tiếng Việt thật, do đó chỉ là draft; phải human-label dev routing examples và freeze version trước test.

## Fallback / evidence requirements

D có candidates nhưng leaf evidence không đủ → B trước generation. B/D provenance stale/invalid → G hoặc structured error; không silent cross-scope search. B không có evidence → G; answer knowledge-only không coi supported. Cache lookup chỉ sau trusted scope và key chứa route/prompt/snapshot/permission versions; cache hit vẫn qua verification/review policy. A không được bypass security boundary chung để “giữ compatibility”.

Deadline check trước mỗi stage; không auto retry/generate kép vì future timeout. Budget exhausted → G với reason, không gọi provider dự phòng có phí. Paid API budget trong track này là 0.

## Shadow mode

Record would_route, route_reason, router_version; A vẫn thực thi một lần. Không second retrieval/embedding/LLM để đo hypothetical pipeline trên production. Counterfactual tests offline cần frozen common queries, same corpus/model/flags, paired comparisons và labels route quality; phân bố shadow không phải route accuracy. Rollout/toggling chưa được thực hiện.

Acceptance fixture cần có: accented/unaccented Vietnamese, compound comparisons, unrelated topic summaries, deictic followups, empty/two-source scopes, ambiguous prompts, missing calibration, revoked permissions và routing ties. Test set không được dùng để chỉnh keyword rule.

## Continuation acceptance contract

A router-selected evaluation path must expose authorization failures as INVALID/FAILED with no quality aggregate. HTTP403 payloads cannot be treated as empty evidence. Auth policy is request-local, never a global environment toggle. Every cache/single-flight return must retain HITL and evidence checks; warm cache and waiting followers need the same review policy as fresh generation. Freeze snapshot identity before feature extraction/retrieval and refuse evidence with a changed identity. Offline counterfactual benchmarks must tag metric version; mixed occurrence-v1/unique-v2 results cannot share an aggregate. Current Round3 blockers in18-CONTINUATION-FINDINGS.md prevent production rollout; this remains a proposal, not a flag change.
