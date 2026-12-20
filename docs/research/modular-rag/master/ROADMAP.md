# Lộ trình kỹ thuật: cuối Round 3 → Round 8

## Điều chỉnh sau sprint · 20/12/2026

Deadline cũ đã qua; chưa có mốc mới. Claude Duet điều phối các nhánh; xem [queue hiện hành](TASK-QUEUE.md) và [hồ sơ M5](M5-RELEASE-PACKET.md). Tách các trạng thái: đã viết, đã test, đã tích hợp, đã bật, đã xác nhận production.

- M1: #350 chỉ là ứng viên CI, #351 chưa chốt drain; chưa có exact release image, readiness trước nhận traffic và bằng chứng phục hồi được chấp nhận. **NO-GO**.
- M2–M3: #313 offline; #336 chỉ kiểm thử fixture, renderer và adaptive serving chưa bật.
- M4: #347 là nhánh chuẩn bị công cụ theo dõi lượt chấm một người. Gói 228 câu được lead nêu là một luồng riêng, chưa có biên bản hoàn tất human review. [#349](https://github.com/levuanh2/memvid_baocaototnghiep/pull/349#issuecomment-7884410706) đã chốt pilot 1.5B dùng nhãn AI, không phải kết quả R7; 7B ngoài phạm vi.
- M5: hồ sơ quyết định giữ trống mọi SHA/digest/thử nghiệm chưa được xác nhận; owner chỉ quyết định trên exact candidate sau nghiệm thu.

### Hồ sơ lịch sử: kế hoạch sprint gốc bên dưới

## Final Delivery Sprint · 15–19/12/2026 ICT

Deadline **19/12/2026 23:59 ICT**. Đây là lịch thực thi và kiểm chứng, không cấp quyền release. [TASK-QUEUE](TASK-QUEUE.md) quy định owner hiện hành. M2, M3, M4 không chờ M1; tất cả nhánh thiếu gate được giữ riêng.

| Mốc | Kết quả cần giao | Điều không được ghi DONE |
|---|---|---|
| M1 | Exact authenticated-only candidate, cả hai role & closed ingress trước admission, restore/rollback evidence, verified scope/exclusions | Fixture recovery, liveness, hoặc image digest đơn lẻ không phải production rollback |
| M2 | Adaptive runtime trong môi trường cô lập dùng fake providers, adapter + tests, independent review; parity legacy riêng | Prototype offline hoặc legacy polling/SSE kết quả cuối không phải adaptive serving/benchmark |
| M3 | Typed citation contract + hiển thị math an toàn với browser evidence, kiểm tra locator/claim scope tách rõ | Không bật renderer chưa review; bảy strict xfails giữ đến khi có bằng chứng |
| M4 | Annotation readiness do người thật, validated manifest và reproducible evaluation setup | Không ghi human-validated hoặc benchmark DONE nếu chưa thực hiện đúng protocol |
| M5 | Final engineering acceptance đúng SHA và release decision packet cho owner | Không deploy/main; phiếu duyệt đúng candidate và gates vẫn bắt buộc |

| Ngày (ICT) | Trọng tâm |
|---|---|
| 15/12 | Chốt ownership, đường găng, queue PR và phạm vi candidate thu hẹp |
| 16/12 | Đóng PR đủ gate; COR-04, preflight và runtime adapter contracts; cố định blocker đang chờ |
| 17/12 | Runtime cô lập, integration tests, security parity, structured citation contracts |
| 18/12 | Rehearsal integration, regression, restore/rollback evidence và benchmark preparation |
| 19/12 | Independent review, exact-SHA CI, manifest và bàn giao owner trước 23:59; ghi BLOCKED nếu chưa đạt |

DONE = implementation thực tế + tests + independent review + integration evidence phù hợp. Tách **implemented / tested / integrated / enabled / production verified**.

**Baseline đối chiếu:** `integ/modular-rag@9918580a12f42c095ad89358e33b65ac34862681`; Round 4 [Draft #313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313) ở `399124e4d720b545cffae11b6f7161bde1ae5382`. Đây là roadmap có cổng nghiệm thu, không phải trạng thái CI hoặc lịch triển khai. Khi bắt đầu mỗi việc, fetch lại GitHub và dùng exact base/head hiện hành. Xem [CURRENT-STATE](CURRENT-STATE.md), [TASK-QUEUE](TASK-QUEUE.md), [RELEASE-GATES](RELEASE-GATES.md) và [PROGRESS](PROGRESS.md).

## Trình tự và việc có thể chạy độc lập

```mermaid
flowchart LR
    SPEC["Publish master spec draft for independent critique"] --> R3["R3: integrate verified publication contract"]
    SPEC --> R4P["R4: previously approved offline prototype work"]
    R3 --> R4I["R4: prove parity and safe seams on final R3 base"]
    R4P --> R4I
    R4I --> R5["R5 optional: comparison / decomposition with evidence"]
    R4I --> R6["R6: stable citations and claim grounding"]
    R5 -. "only if validated and adopted" .-> R7["R7: frozen comparative research"]
    R6 --> R7
    R4I --> R7
    R3 --> R8["R8: release candidate engineering gates"]
    R7 --> D["Document experimental results or NOT RUN"]
    D --> R8
    R8 --> OWN["Owner authorizes a specific release; never automatic from spec"]
```

Tận dụng audit [Round 1](../00-EXECUTIVE-SUMMARY.md), [Round 2 spec](../17-ROUND2-IMPLEMENTATION-SPEC.md), [seam/security contracts](../14-SECURITY-INVARIANTS.md), và [lộ trình trước](../15-MIGRATION-ROADMAP.md). Dùng kết quả lịch sử theo điều kiện đã ghi, không đánh đồng phiên bản model, index, flag hoặc traffic. Giữ nguyên quyết định không rebuild production index, không lặp audit đã có bằng chứng còn hiệu lực. Sau khi **đưa master spec lên draft branch/PR**, công việc prototype đã được chấp thuận, có test nội bộ và không phụ thuộc ADR mới có thể tiếp tục song song; không cần giả định independent approval đã có. Không chuyển prototype sang serving cho tới khi hợp đồng và dependency gates đạt.

## Round 3 — nghiệm thu kỹ thuật đã chốt

Engineering **ACCEPTED** tại `9918580a12f42c095ad89358e33b65ac34862681`, [exact push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018) 14/14 và không deploy. Không chạy lại các việc đã hoàn tất. [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322) là closeout docs riêng; provenance review/test, 103 skips, 7 strict xfails, XB-4 và local-vs-CI collection vẫn phải được ghi. Các giới hạn này không biến thành production acceptance. NEXT: #313 chỉ thực hiện task offline có dependency hợp lệ. Cổng release auth-off/public docs, citations, logging và freshness xem [TASK-QUEUE](TASK-QUEUE.md).

## Round 4 — Adaptive Modular RAG, không bật production

| Mục | Nội dung |
| --- | --- |
| Mục tiêu | Nâng tiếp #313: hiểu câu hỏi tiếng Việt, routing xác định, pipelines A/B/D thay thế module được, G chỉ là kết quả kết thúc khi thiếu bằng chứng hợp lệ, deadline/cancellation và verification có phân tầng. |
| Điều kiện vào | Spec đã đưa lên draft. Có thể tiếp tục offline trên #313 trước khi Round 3 kết thúc cho task đã duyệt. Chỉ rebase/sync theo quy trình có review; parity tích hợp phụ thuộc final Round 3 SHA và hợp đồng publication đã chốt. |
| Việc và deliverables | R4.1 kiểu intent/structure và rewrite không mở scope; R4.2 hoàn thiện decision typed/complexity, lý do, evidence requirements, deadline và fallback; R4.3 registry nhỏ tái sử dụng LangGraph và cùng `AuthorizedScope`/`EvidenceSet`; R4.4 fake-provider tests cho timer, token/retrieval/provider/retry budget và cancel; R4.5 shadow chạy A một lần, phân biệt would/actual/fallback metadata; R4.6 kiểm scope/provenance/sufficiency/citation/claim/contradiction theo lớp, không tự gọi semantic provider. |
| Rủi ro | Scope suy từ gold evidence, luật từ khóa quá rộng, context/evidence hai nguồn sự thật, shadow vô tình chạy candidate, timeout giả preemption, “fixture correctness” được diễn giải thành RAG quality. |
| Verify / cổng ra | Module thay thế độc lập, no-op serving parity, known-scope tests và fresh negative controls, stable metadata/fixture tests, budget/cancel không tạo công việc bên ngoài, không citation giả, review độc lập trên exact SHA. Giữ #313 draft đến review phù hợp và **không bật production routing**. |

**Việc READY có giá trị ngay sau khi spec được đẩy:** hoàn tất metadata contract *offline* của router/shadow cho complexity, deadline do budget fixture cấp và fallback reason riêng. B1–B6 đã có prototype thay module, lý do route và legacy-only execution; khoảng trống này nối với R4.2/R4.5 đã duyệt, không đổi dispatch hay lựa chọn policy. Test default/unknown và cancellation, xác nhận A gọi đúng một lần, route recommendations và existing scope không đổi, không tạo counterfactual. Chỉ đề xuất sửa tiếp production adapter khi Round 3 gate và review đạt.

Dùng [handoff B1–B6 và scope correction](https://github.com/levuanh2/memvid_baocaototnghiep/blob/8331959b4370ed3a8a8a4868594e6a5a35ccb975/docs/research/modular-rag/round4/DEVELOPMENT-SCOPE-CORRECTION.md): 80/135 so với v0 69/135 cùng simulated primary scope; 15 cross-doc bị quarantine, 95/150 chỉ là all-row forced fallback. Nhãn provisional và agreement in-development không suy ra causal benefit hay rollout. 85 bài test offline trên checkpoint không thay thế integrated CI cho SHA khác.

## Round 5 — comparison và multi-hop, chỉ nếu có bằng chứng

| Mục | Nội dung |
| --- | --- |
| Mục tiêu | Xác định câu so sánh/multi-hop nào thất bại với pipeline đơn giản. Chỉ giữ C/E nếu có lợi ích và hợp đồng rõ ràng. |
| Điều kiện vào | R4 xác định và kiểm được simple pipeline baseline; đủ ví dụ được gán nhãn độc lập, có task scope từ request/annotation riêng, không suy scope từ gold. Có plan đo đã review. |
| Việc và deliverables | Nghiên cứu, test offline single retrieval so với parallel decomposition và bounded iterative retrieval. C cân bằng evidence qua nguồn được phép; E giữ provenance cho từng subquestion, merge evidence, kiểm dedup và conflict. Định nghĩa cứng giới hạn subquestions, retrieval rounds, calls, deadline, token; mỗi subquery kế thừa original scope. Tạo prototype/research note hoặc DEFERRED có tiêu chí mở lại. |
| Rủi ro | Diễn giải nhu cầu không có dữ liệu; truy vấn con mở scope/nhân chi phí; nhãn bị lẫn giữa multi-document, multi-hop và comparison. |
| Verify / cổng ra | Scoped retrieval contract, cancellation/fallback và câu khó khó phân rã; paired comparisons trên cohort đã định trước, evidence coverage/quality so với cost/latency, báo uncertainty. Không đưa C/E vào serving khi thiếu dữ liệu, lợi ích không rõ hoặc không qua review. |

## Round 6 — citation, claim grounding và Safe Markdown/Math

| Mục | Nội dung |
| --- | --- |
| Mục tiêu | Câu trả lời dựa trên tài liệu cho phép người dùng kiểm tra evidence thật; phân biệt tồn tại, đúng, đầy đủ, support và faithfulness. |
| Điều kiện vào | Stable scope/evidence và publication gate của R3/R4. R5 không phải blocker cho B/D; bổ sung C/E chỉ nếu đã nhận vào pipeline. |
| Việc và deliverables | Định danh document/chunk/locator versioned, claim-to-evidence map và citation validation; UI Reader/Library/Workspace chỉ additive: nguồn, trích đoạn, trang/section nếu có, notice thiếu evidence và nhãn summary. Không đổi bố cục toàn hệ thống; không dùng row FAISS như identity qua rebuild. OD-R4-01/02: typed blocks cho toán, code, bảng, headings, lists; structured citations tách riêng; renderer allowlist, bounded/no-I/O, verify live/poll/HITL/history. Không bật raw Markdown/HTML; giữ 7 strict xfails cho đến khi có chứng cứ và review phù hợp. |
| Rủi ro | Cùng tên khác tài liệu, stale version/cache/navigation, liên kết sai hoặc quote không support, mất compatibility với các payload cũ và replay. |
| Verify / cổng ra | Contract cho thiếu metadata/unknown support, index revision/restore, title fallback không giả, browser E2E mở đúng đoạn và không lộ out-of-scope. Đo riêng existence/correctness/completeness/claim support; mất certainty thì không gắn citation/verified label. Review security + FE/API compatibility. |

## Round 7 — thực nghiệm có thể tái lập

| Mục | Nội dung |
| --- | --- |
| Mục tiêu | Kiểm định, không presuppose lợi ích về correctness, faithfulness, coverage/citations, unsupported answers, latency/calls và module replaceability. |
| Điều kiện vào | Freeze code, configs, annotation, independent scope, corpus/split/index/protocol hashes; ghép đúng model/môi trường và không tune trên previously committed document-disjoint candidate test split. Nếu claim blinded confirmatory, cần test mới được giữ độc lập và khóa trước unseal. R5 nếu deferred không chặn các arms R4/R6 đã chốt. |
| Việc và deliverables | Đăng ký trước chính sách so sánh Naive Dense RAG, BM25, FAISS, Hybrid, Hybrid+Reranker, Legacy, Modular Fixed, Adaptive và Adaptive+Verification; các arms không cùng điều kiện phải được phân biệt. RQ3 có đối chứng retrieval-only Fixed B ↔ Fixed D trên cùng stratum tổng quan độc lập, mẫu số gồm miss; so sánh whole-system Fixed B là riêng. Corpus v2 300 câu/150 development/150 previously committed document-disjoint candidate test, không xác minh mù; ưu tiên 156 human reviews, phân biệt AI-drafted với human-validated. Lưu SHA, hashes, annotation/metric versions, model/embedding pins, index identity, environment/seed/config và run status. |
| Rủi ro | Âm thầm suy scope từ evidence, lấy chính corpus đã tune làm test, đổi metric giữa lần chạy, số ít document clusters, kết quả thiếu model hoặc dùng private data/paid API trái phép. |
| Verify / cổng ra | Precision/Recall/F1@K, MRR, nDCG; answer correctness/faithfulness, support/citations/abstention, p50/p95 và first visible content, calls/tokens/timeouts/failures/cache, per-intent routing/fallback and overhead. Paired CI/protocol phù hợp với cụm tài liệu và sample; ghi limitations, không tuyên bố significance khi chưa đủ evidence. Metric v1 historical replay, v2 cho runs mới theo reviewed contract. Local model pins/provenance/checksum/loader safety trước chạy; thiếu điều kiện thì **NOT RUN**, không report giả/paid FPT/Gemini. |

Chi tiết thống kê và research permissions thuộc [RESEARCH-PROTOCOL](RESEARCH-PROTOCOL.md), kế thừa [experimental ladder](../16-EXPERIMENTAL-DESIGN.md). Runtime deployment không phải một experimental arm; shadow chỉ nói về lựa chọn, không nói quan hệ nhân quả.

## Round 8 — chuẩn bị release candidate, không tự deploy

| Mục | Nội dung |
| --- | --- |
| Mục tiêu | Tạo owner-ready exact release candidate có migration/backup/rollback/observability; không thay production từ roadmap. |
| Điều kiện vào | R3 và những module đưa vào candidate đã đạt engineering gates và independent review; research flags chưa qua gate vẫn OFF. Các research runs thiếu điều kiện ghi rõ NOT RUN và tác động tới rollout; không thay thế approval. |
| Việc và deliverables | Full BE/FE, PostgreSQL/Redis local, auth/tenant checks, concurrency/cache/HITL, checkpoint compatibility, backup/restore rehearsal, staged deployment order, browser E2E/accessibility/export/performance. Chuẩn bị exact SHA, release notes, signed manifest requirements, migration/rollback ordering, flag rollout và post-release smoke plan. |
| Rủi ro | Release ref lệch CI/manifest/backup, migration không tương thích rollback, platform tự deploy sớm, đụng live infra hoặc test tạo traffic/chi phí. |
| Verify / cổng ra | Required CI trên exact candidate; restore rehearsal với backup còn hiệu lực và khớp manifest; người review và owner xác nhận rủi ro/release cụ thể. Tuân thủ backend trước, frontend cùng SHA, post-release smoke chỉ khi được cấp phép. Không tự merge main/deploy hay đổi Cloudflare, Render, EC2, Supabase. |

[Kiến trúc](ARCHITECTURE.md) mô tả ranh giới hệ thống, [TEST-STRATEGY](TEST-STRATEGY.md) định nghĩa evidence kiểm thử, [REVIEW-PROTOCOL](REVIEW-PROTOCOL.md) định nghĩa điều kiện review, và [RELEASE-GATES](RELEASE-GATES.md) giữ gate chuẩn. Không copy trạng thái task sang đây: cập nhật queue, blocker và handoff tương ứng sau mỗi exact-SHA check.
