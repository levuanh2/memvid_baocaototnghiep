# StudyMap Adaptive Modular RAG (SM-MRAG) — Master SPEC

## Accelerated execution V2 · 14/12/2026

Nguồn quản trị duy nhất vẫn là PR #320: đặc tả ở đây, trạng thái và critical path ở [TASK-QUEUE](TASK-QUEUE.md), gate phát hành ở [RELEASE-GATES](RELEASE-GATES.md). V2 cập nhật ownership và thứ tự thực hiện; không thay OD-R4-01…05, không tự tạo waiver hay cho phép production.

- **M1 — Round 3 authenticated-only candidate:** chọn phạm vi tối thiểu và khóa code SHA/tree trước kiểm thử. Không gồm adaptive/public serving. Không dùng toàn bộ integration mặc định.
- **M2 — Runtime Adaptive RAG:** [serving contract](ADAPTIVE-SERVING-CONTRACT.md) và kiểm thử parity trên graph thật cô lập trước mọi serving changes. #313 vẫn Draft offline; không gộp vào M1.
- **M3 — Structured citations, safe rendering, grounded generation:** typed blocks và citation provenance qua live/history; 7 strict xfail còn mở; không bật raw Markdown/HTML.
- **M4 — Human annotation, benchmark và ablation:** hợp đồng preflight metadata-only, chấm độc lập trước reveal, khóa exact run và giữ báo cáo lịch sử nguyên vẹn. BENCHMARK NOT RUN.
- **M5 — Final production readiness:** chỉ khi các gate tương ứng và owner duyệt exact release; chưa GO.

Critical path: khóa ownership/schema → đóng các PR sẵn sàng theo branch policy → M1 candidate/rollback + M2 contract/parity + M4 tooling chạy song song → independent exact review/CI → owner release decision. Một primary task và một backup task độc lập cho mỗi implementation agent; một reviewer phù hợp, trừ gate security-critical yêu cầu nhiều hơn. Không approve/merge PR mình viết, không skip CI, không main/deploy/paid API/production access.

Mốc kiểm tra: integration `3d8e1b7ea7d2422350ac218ca1142865387badd6`, main `dd3427e120c80552851236fbe23e99a039761371`; đây là baseline, không phải release candidate hoặc ledgered known-good.

**Status: Proposed for independent review**, 2026-12-13 ICT. Delivery lead: Dot Business. Use [current state](CURRENT-STATE.md) for exact refs and [task queue](TASK-QUEUE.md) for execution. No release or production change is approved here.

## Goals and boundaries

Evolve the current Flask/LangGraph Hybrid RAG incrementally. Preserve one authoritative scope and one publication boundary, keep Legacy A compatible, and make only proven seams replaceable. Start with deterministic, explainable Vietnamese routing, no-effect shadow and fake-provider verification. Research asks whether adaptation reduces unsupported answers, improves grounded citations or lowers latency/calls; a green build, proxy route agreement and answer quality are different evidence.

The [Round 1 inventory](../02-CURRENT-RAG-INVENTORY.md), [security invariants](../14-SECURITY-INVARIANTS.md), and [Round 2 contracts](../round2/MODULE-CONTRACTS.md) remain baselines. AuthorizedScope, EvidenceItem, EvidenceSet, graph DI, isolation, scoped retrieval and cache/version checks are integrated building blocks. EvidenceSet parity is not the publication gate. #311 reached the accepted Round 3 integration baseline; #313 remains a distinct offline Draft. See [AS-IS and TO-BE](ARCHITECTURE.md).

Out of scope: backend rewrite, generalized plugin platform, unconditional second LLM, paid services, production enablement/deploy/data changes, production index rebuild/relabel, broad UI redesign, or an unsupported GraphRAG/Agentic RAG/Self-RAG label.

## Requirements and acceptance

| ID | Requirement / testable acceptance |
|---|---|
| F-01 Trusted authorization | Compute server-owned scope before graph, rewrite, routing, retrieval, cache or HITL. Unknown, empty, mismatched or revoked grants never become global search. Each retrieval and subquery inherits the same grant. Test allowed and denied through the actual serving surfaces. |
| F-01b Anonymous public access | Auth off does not grant authorization. Only explicitly public docs in a segregated, server-owned scope; unknown/empty does not widen access. Evaluation uses separate corpus and scope. Release blocked on SEC-04. |
| F-02 Vietnamese understanding | Distinguish definition, fact, chapter summary, whole-document overview, explanation, numeric, formula, comparison, follow-up, multi-intent and ambiguity; keep source selection independent from answer/gold. Rewrites may improve interpretation but never establish a grant. Freeze development-only fixtures for accent-free input, abbreviations, chapter vs overview, follow-up, multiple intents and ambiguity; report per-intent counts/confusion. Unknown input clarifies or stays on compatible A, never opens source scope. |
| F-03 Router | RoutingDecision carries pipeline ID, router version, typed intent, complexity, reason, evidence requirements, remaining deadline and fallback. Use deterministic decisions first; uncertain routes remain with compatible A or deliberate clarification. Router may not bypass quota, verification, HITL or scope. |
| F-04 Composition | A legacy, B factual Hybrid, D hierarchical summary. G is a terminal insufficient-evidence outcome after successful authorized retrieval/admission, never an initial dispatch and never an authorization error; no generator. A scope denial remains typed INVALID_SCOPE/403. Inject retriever, reranker, context builder, generator and verifier with stable ownership and types. Swap B or D components independently and preserve the other routes and terminal contracts. C/E need later independent evidence of need. |
| F-05 Budgets | Enforce query deadline, retrieval/time/count, retry/provider-call/token limits, cancellation, timeout, fallback and stage timing. All routes/fallbacks share one envelope; cancel admits no later stage and discards late results. Prototype synchronous cancellation is cooperative, not remote preemption. Provisional pure deterministic-router CPU guardrail: p95 ≤ 5 ms, single-thread, warmed, 100 repeats per frozen development case; report hardware, sample counts and exclusions. Excludes retrieval, logging, I/O and provider calls; revisit only before test registration. |
| F-06 Shadow | Compute and record would_route, actual_route, route_reason, router_version, routing_overhead and fallback_reason, and cache_hit when observable. Execute Legacy A once. No extra retrieval or generation. Never infer causal effects on answer quality from agreement. |
| F-07 Verification | Independently report authorization, provenance, sufficiency, citation validity, semantic claim support, contradiction, and abstention. Provenance is not semantic truth. Strict output uses only checked evidence-linked citations in a versioned response. Unknown and insufficient evidence do not become verified output. |
| F-08 Publication boundary | Preserve authoritative INVALID_SCOPE/403 through HTTP, job result, SSE/poll and HITL. After headers are sent, report rejection in the terminal result without exposing text; do not mislabel its transport status. Check Hybrid, Memory Tree, cache/single-flight and both history writes. Pre-generation authorization remains mandatory. |
| F-09 Evaluation honesty | Drive the real graph via DI with isolated stores and explicit auth policy. Invalid/failed/not-run jobs cannot promote aggregates. Treat historic metric v1 separately from reviewed v2. Preserve archival numbers and local-research qualification. |
| F-10 Checkpoint and composition boundary | [Adaptive serving contract](ADAPTIVE-SERVING-CONTRACT.md) requires pinned decision and budget ledger before interruption, reauthorization without re-routing/re-charging on resume, legacy checkpoint-safe handling, one executor, one authoritative evidence carrier per pipeline and closed fallback. Validate on isolated fixtures before serving. |

## Data and operators

- **Request**: trusted actor and approved source handles; versioned scope; normalized query/history references; deadline/budget envelope; opaque correlation IDs. Do not emit private text or raw diagnostics to logs.
- **EvidenceSet**: stable evidence/document/chunk IDs, source and index/grant version, stage and optional page/section positions. Fusion and reranking reorder/subset authorized candidates rather than expanding them. FAISS row position is not identity. Transition via existing adapters, not parallel competing scope authorities.
- **Generation and verification**: buffered draft and structured citations; evidence proof and separate semantic assessment; authorize once at publication and recheck live grant/freshness at delivery/HITL. Preserve fixed no-content outcomes. Bind cache to data/index/model/epoch/grant. #319 adds version fencing rather than cross-worker Redis/transport linearizability.
- **Experiment manifests**: immutable code, corpus/split/query and index/embedding/model hashes or pinned revisions, annotation and metric version, environment/seed/config, terminal status. Gold evidence and candidate labels are not model features or authorization. Corpus v2 has a previously committed document-disjoint candidate test split, suitable only for qualified evaluation after freeze. Any blinded confirmatory claim needs fresh, independently held material and immutable protocol before opening. Separate a controlled retriever ablation from matched, paired whole-system arms.

## Owner decisions sau nghiệm thu Round 3

Giữ checked plain text và citation metadata tách riêng; ký hiệu Markdown/math trơ không cấp quyền render HTML. R6 kiểm typed blocks, strict allowlist và provenance khi replay. Auth-off không cấp authorization: anonymous chỉ thấy tài liệu explicitly public do server xét, scope không xác minh thì fail-closed. Public-serving release chặn đến khi pass guard độc lập với router/verifier. Corpus v2 dùng 78 development / 78 candidate-test trong 156 human review ưu tiên; chỉ nhãn người thật mới được ghi human-validated. No candidate-test tuning hoặc claim blind. Kinh phí bổ sung 0 đồng; tất cả release production **NO-GO**, model benchmark **NOT RUN**. Xem [Decision Log](DECISION-LOG.md) và [Release Gates](RELEASE-GATES.md).

## Compatibility, quality and release

Preserve existing Reader/Library/Workspace and legacy client wire behavior by default. Use reversible flags with explicit tested compatibility and no weakening of access control. Bounded logging and cleanup must not disclose private source data. Measure p50/p95, first visible content, failures/timeouts/fallback, latency overhead and provider/token budgets with declared workload/hardware; separately pin system latency thresholds before evaluation. Reasonable guardrails are zero extra shadow calls, zero unchecked publication, and no missing required check.

1. **R3:** engineering accepted on exact integration, see [CURRENT-STATE](CURRENT-STATE.md). Closeout docs remain separate from runtime release.
2. **R4:** #313 Draft is synced to final Round 3; continue fake-provider fixtures. Independent routing/composition/verification review including the [serving contract](ADAPTIVE-SERVING-CONTRACT.md) before any serving feature.
3. **R5–6:** implement bounded complex retrieval only when evidence shows need; then stable citation navigation and independently testable claim attribution.
4. **R7:** genuine human labels, independent multi-doc scope, frozen inputs, pinned free models and paired, cluster-aware statistics; Fixed B/D retrieval-only comparator is separate from adaptive whole-system arms; quality NOT RUN until prerequisites exist.
5. **R8:** release candidate, exact SHA, signed backup, migrations, observability and rollback preparation. Explicit owner approval needed for release, changes to production or any spend.

See [ROADMAP](ROADMAP.md), [TEST-STRATEGY](TEST-STRATEGY.md), [RESEARCH-PROTOCOL](RESEARCH-PROTOCOL.md) and [RELEASE-GATES](RELEASE-GATES.md). Separate engineering completion, research completion, and actual production verification. Risks and decisions live in [BLOCKERS](BLOCKERS.md) and [DECISION-LOG](DECISION-LOG.md).
