> Continuation supersedes historical status below: see 10-PR-REVIEW-LEDGER.md and reports 16–18. PR301 stays Draft; PR302 is a separate versioned metric fix.

# test(round3): independent scoped retrieval oracle and adversarial QA

Target: `integ/modular-rag`. Head branch: `codex/mr-r3-independent-qa`. Base: `62673b2d1c5c4196e164e45b7d53291328bc8e33`.

Round 2 đã có contracts và projection nhưng thiếu independent scoped-recall oracle và coverage cho race/HITL/evaluation adversaries. PR QA này thêm công cụ offline, tests, fixture và evidence, không thay runtime implementation.

- Exact scoped oracle với metric/tie/snapshot rules, so sánh global filtering, adaptive cap và allowed subset; seeded FAISS cross-check.
- Dataset governance validator; HITL 5 paths × 3 actions; deterministic cache races; scope/prompt control-plane; SQLite backup/restore; numerical/mutation controls.
- Exact-SHA reviews #298/#299 và Round 4 specifications provisional.

Validation: 128 targeted Round 2 tests passed; 88 independent offline tests passed, 6 strict xfails. Known failures gồm RET-01 (2), Redis stale writes (2), evidence consumer (1), duplicate-ranked-ID metrics (1); không coi chúng là PASS. Socket-denial fixture áp dụng cho mọi new test file. `--runxfail` tái hiện các failure để reviewer inspect.

Full backend bị auto-review chặn vì risk external Supabase chưa xác định; không final full PASS, chưa PostgreSQL/integrated CI acceptance. Dataset v2/model baseline thật NOT RUN. Không production changes hoặc paid calls.

P1 ngoài phạm vi implementation: #299 ở `f961f59a…` kế thừa host auth=true làm graph evaluation trả rỗng. Có test độc lập và reproduction; cần Claude fix/delta review.

PR cần Claude hoặc reviewer độc lập. Codex không approve/merge PR này. Quyền ghi GitHub đã hoạt động sau khi người dùng cập nhật kết nối; review COMMENT #6314644052 đã được đăng vào #299, ghi advisory REQUEST_CHANGES vì GitHub không cho tài khoản tác giả gửi blocking review lên PR của chính mình.
