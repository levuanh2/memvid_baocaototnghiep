# Decision log

Theo dõi lý do, bằng chứng và thẩm quyền ra quyết định. `ACCEPTED` chỉ dùng cho quyết định owner đã ghi hoặc ràng buộc trực tiếp trong brief. `PROPOSED` không phải kiến trúc đã duyệt hay quyền hành động. `OPEN` cần quyết định. Bằng chứng chỉ có giá trị với SHA, dữ liệu và môi trường đã ghi.

## Quyết định owner đã có

Nguồn gốc: [Round 2 OWNER-DECISIONS, D1–D8](../round2/OWNER-DECISIONS.md#applied-decisions-d1d8), ghi ngày 2026‑12‑11. [Snapshot permalink](https://github.com/levuanh2/memvid_baocaototnghiep/blob/5eae795607ee0c4b841f2a98002d19f55b21fe3b/docs/research/modular-rag/round2/OWNER-DECISIONS.md#L9-L16) để tránh lệch dòng. Cột trạng thái dưới đây nói về **quyết định**, không tuyên bố implementation hay production đã nghiệm thu.

| ID | Trạng thái | Quyết định đã ghi | Suy ra cho master SPEC |
|---|---|---|---|
| D1 | ACCEPTED | Chuẩn bị ba production test cases và ước tính call/cost. Không gọi paid production nếu chưa duyệt, không gắn `PRODUCTION VERIFIED` từ flags. | Smoke plan được chuẩn bị, không được thực hiện chỉ vì D1 đã có. Trần 10 câu trong source là đề nghị mở, chưa được duyệt tại đó. |
| D2 | ACCEPTED | Cho phép stack eval local (langchain-classic, bge-m3, bge-reranker-v2-m3) trong môi trường riêng; không đổi dependencies production. | Ghi revision, cấu hình và capability thật; fixture không thay chứng cứ chạy model thật. |
| D3 | ACCEPTED | Không có budget paid API cho evaluation. | Dùng local/fake/synthetic; không bật paid provider vì CLI có opt-in. |
| D4 | ACCEPTED | Benchmark 300 câu tiếng Việt, tài liệu công khai, tự soạn hoặc synthetic; ít nhất 150 mẫu `PENDING HUMAN REVIEW`. | Giữ nguồn, split, evidence và provenance của annotation; không gắn nhãn human-validated cho review bằng máy. |
| D5 | ACCEPTED | Không hoãn INV-01 và GEN-01; mitigation tối thiểu, không dùng full router cho Round 2. | Không mở rộng mục tiêu fix an toàn thành đổi serving routing. Round 4 có thiết kế riêng, không thừa hưởng quyền rollout. |
| D6 | ACCEPTED | Không xóa `checkpoints.sqlite` production; cho phép metadata audit read-only, retention policy và dry-run trong phạm vi đã nêu. | Không dùng migration/restore để xóa, chỉnh, hoặc sao chép nội dung production ngoài phạm vi. |
| D7 | ACCEPTED | Diễn giải kết quả luận văn là research configuration; giữ số cũ. | Kết quả mới có cohort/version và phạm vi rõ; thay statement, không sửa số lịch sử để gộp metric khác phiên bản. |
| D8 | ACCEPTED | Tách PR sửa lỗi khỏi refactor; không merge main hoặc deploy nếu chưa duyệt. | CI không thay owner approval. Không dùng quyền integration để tác động main, flags hoặc production workflow. |

### Còn mở từ owner record

- **O1** [owner record](../round2/OWNER-DECISIONS.md#o1--memory-tree-index-label-raised-by-the-side-agent): identity legacy của Memory Tree. Giữ trạng thái chưa xác minh; không relabel từ dimensionality, rebuild hoặc gọi paid embedding nếu chưa duyệt.
- **O2** [owner record](../round2/OWNER-DECISIONS.md#o2--memory-tree-routing-changes-at-release-pr-1c): hành vi routing khi release. Cần owner duyệt cho release cụ thể, kèm chi phí và rollback; một flag rollback có sẵn không cho phép tự đổi production.
- **O3** [owner record](../round2/OWNER-DECISIONS.md#o3--production-verification-of-d1): thực hiện D1 sau khi có release với các sửa chữa phù hợp. Chuẩn bị khác với chạy; review latest explicit owner decision trước khi mở gate.

## Quyết định owner Round 4 · 2026-12-14 ICT

Các ID OD-R4 dưới đây phân biệt với D1–D8 lịch sử. Áp dụng từ engineering baseline `9918580a12f42c095ad89358e33b65ac34862681`, [exact push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018) 14/14. **Production NO-GO; real-model benchmark NOT RUN.** Đây là quyết định về policy/scope, không phải sign-off merge, reviewer approval hay chứng nhận thực thi. Đối chiếu [Personal Dot](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#pullrequestreview-6321143525) cho các finding mở.

| ID | Quyết định | Giới hạn và bằng chứng phải có |
|---|---|---|
| OD-R4-01 | **KEEP** commit `4e1f8bc2`: ký hiệu Markdown trơ và toán học trong checked plain text. | Hiện tại render literal, citation chips đi từ metadata riêng. R6: typed blocks cho toán, code, bảng, heading, list và structured citations; allowlist, giới hạn tài nguyên, không I/O hay ngầm nâng markdown thô thành nội dung đáng tin; verify live, polling, HITL và history. Không bật Markdown/HTML renderer chưa kiểm chứng. |
| OD-R4-02 | Citation detector chỉ được chấp nhận tạm thời cho development/local. | **0,7%** là synthetic false-positive rate, không phải production rate. Bảy forms chưa phát hiện vẫn là finding; giữ **7 strict xfails**. Ưu tiên typed answer blocks/structured citations thay vì mở rộng regex vô hạn. Không chấp nhận rủi ro release. |
| OD-R4-03 | **REJECT** unchecked public scope khi auth off. Authentication tách khỏi authorization. | Chỉ anonymous vào tài liệu explicitly public, do server xác lập; unknown scope fail-closed, không tự mở toàn corpus. Store/index/cache public tách private; enforce độc lập với provenance/router flags. Evaluation cô lập với scope độc lập. P0 trước mọi release đường truy xuất công khai. |
| OD-R4-04 | Chuẩn bị 156 human reviews: **78 development / 78 candidate-test**. Owner dự kiến Annotator A; annotator B chưa xác nhận. | Dot Business chuẩn bị tooling; Personal Dot review methodology/integrity. Tách ratings thô, agreement trước adjudication, provenance source-first/AI-assisted, nhãn AI không thành human-validated. Không tune candidate test; corpus v2 đã commit công khai, không gọi blinded. Cần bộ mới custody độc lập cho confirmatory blind. |
| OD-R4-05 | **0 đồng** paid APIs; chỉ free local/cloud hiện có và model miễn phí từ nguồn chính thức, pin revision. | Preflight RAM/GPU/disk/cache, revision, checksum và loader safety, corpus/index freeze, isolation. Thiếu tài nguyên thì chuẩn bị lệnh tái lập trên máy owner; không mua GPU, không dùng FPT/Gemini trả phí hay production EC2. |

Hai contract #319 chỉ được chấp nhận trong phạm vi review độc lập xác nhận mạnh hơn và bảo toàn invariants; không suy ra atomicity hay readiness cho enablement. Memory Tree embedding identity **UNKNOWN**: không relabel, không rebuild production index. Không xóa/VACUUM production checkpoint; giữ nguyên mọi production flags.

## ADRs

### ADR-01 · Authority and exact-SHA gates — ACCEPTED constraints; interim procedure PROPOSED

- **Context / evidence:** brief §§3, 6, 11, 14–15; D8; CI/required và deploy gate ở [RELEASE-GATES.md](RELEASE-GATES.md). Dot Business điều phối và triển khai; Dot cá nhân review độc lập, Claude review kỹ thuật quan trọng và vẫn giữ task đã phân công cho đến bàn giao rõ.
- **Chosen / alternatives:** dùng exact PR head/base verdict và exact integration push CI; xa hơn phải có owner release approval. Không dùng self-review, COMMENT hoặc run khác làm approval. Interim record là đề xuất riêng; hiện không có waiver.
- **Trade-off / reversibility:** review lại tốn thời gian khi SHA đổi, nhưng không chuyển giả định từ revision cũ sang mới. Dừng bước phụ thuộc, tiếp tục hạng mục độc lập. Chỉ owner có thể đổi phạm vi quyền, không bỏ branch/workflow protections.
- **Reviewer feedback:** đề nghị review ranh giới verdict, delta review và checklist interim; chưa ghi verdict cho master ADR.

### ADR-02 · Cache freshness versus publication — PROPOSED

- **Context / evidence:** #316 kiểm chứng recheck tại cache API handoff; #319 QA closure cần đọc cùng [handoff](../round3/codex-independent/HANDOFF-UPDATE.md) và exact results. Chưa có chứng minh general linearizability, atomic compare-and-write hoặc commit chung với SQL/publication.
- **Recommendation / alternatives:** tiếp tục contract generation-qualified + fail-closed khi token không xác minh được; duy trì scope/versions tại path dùng cache. Chỉ chọn Redis atomicity/fencing hoặc coordination rộng hơn nếu behavior mong muốn, transaction boundary, recovery và cost được đặt rõ.
- **Trade-off / reversibility:** kiểm lại mất một phần latency/hit-rate; guard rộng hơn tăng coupling và nhu cầu đo failure modes. Release không được tắt điều kiện an toàn để đạt performance. Giữ flags production nguyên; thử nghiệm thay đổi chỉ ở isolated branches.
- **Reviewer feedback:** yêu cầu phân biệt cache admission, persistence và publication; chưa có verdict master.

### ADR-03 · Authorization, evidence, and independent claim verification — ACCEPTED safety constraints; prototype design PROPOSED

- **Context / evidence:** brief §§6–7 giữ `INVALID_SCOPE`/403, không sinh/phát/lưu nội dung ngoài scope, tách verification dimensions. #311 là luồng evidence/publication riêng do Claude phụ trách; xong CI không tự đóng gate.
- **Recommendation / alternatives:** enforce authorization độc lập với router/verifier, chỉ pass nguồn trong authorized scope; provenance và citation validity là kiểm chứng riêng với semantic support. So sánh deterministic checks, model verifier chọn lọc và abstention theo quality/latency; không tự thêm một LLM call cho mọi request.
- **Trade-off / reversibility:** fail-closed có thể giảm coverage; không nới authorization để lấy coverage. Đo latency/cost trên fixture và evaluation hợp lệ, shadow mode giữ legacy phục vụ. Rollback experimental routing không được vô hiệu hóa security invariant.
- **Reviewer feedback:** kiểm scope, citation mapping, behavior trước release, uncertainty của claim support; chưa có verdict master.

### ADR-04 · Diagnostics and retention — PROPOSED standard, D6 constraint ACCEPTED

- **Context / evidence:** #317 dùng fixed diagnostics ở query/evaluation surfaces, không purge historical data. Remaining ingest/storage and adjacent diagnostics là backlog; không ký xác nhận toàn repo. D6 giữ production checkpoint nguyên vẹn.
- **Recommendation / alternatives:** allowlist event/enum/counters và error category cố định; thông báo public cố định và vừa đủ. Không dựa trên regex redaction làm lớp bảo vệ duy nhất; giữ synthetic validation và existing retention isolation.
- **Trade-off / reversibility:** ít raw detail hơn làm triage khó, bù bằng correlation ID và reason codes; không đưa raw detail trở lại mặc định. Thay đổi retention, bật trace production và truy cập historical logs cần scope riêng.
- **Reviewer feedback:** ghi follow-up coverages và trade-off observability, không suy thêm approval toàn repo từ review #317.

### ADR-05 · Backup, smoke, and rollback — ACCEPTED release constraints; manifest format PROPOSED

- **Context / evidence:** brief §11 yêu cầu exact SHA, verified release-specific backup/signed manifest, expiry và rollback plan. Workflow deploy safeguards không tự chứng minh coverage của kho dữ liệu production.
- **Recommendation / alternatives:** dùng signed manifest pin release/environment/store, checksum và cửa sổ hợp lệ, cộng restore rehearsal độc lập. Không dùng checksum đơn thuần như chữ ký; không dùng stale backup hay release owner approval để tự đổi flags hoặc thực hiện smoke ngoài scope.
- **Trade-off / reversibility:** chuẩn bị restore rehearsal tốn thời gian; giảm nguy cơ rollback không thể thực hiện. Trust roots, expiry, migration ordering và stop criteria chốt trong release approval, không dùng giá trị mặc định chưa duyệt.
- **Reviewer feedback:** review coverage từng store, signature verification và rollback compatibility trước khi đưa gate này vào workflow; chưa có verdict master.
