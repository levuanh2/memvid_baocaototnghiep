# Release gates

**Hiện tại: production NO-GO; real-model benchmark NOT RUN.** Bản đặc tả để review. Gate hiện hành và quyết định owner được ghi riêng với đề xuất; tài liệu này không cho phép merge, deploy, chạy production smoke hoặc đổi feature flag.

## 1. Tách bốn mức nghiệm thu

| Mức | Bằng chứng bắt buộc | Ai quyết định |
|---|---|---|
| Review PR | URL, exact head/base SHA, SPEC, scope, test commands và kết quả, known limits, status từng required job, verdict độc lập theo phạm vi | Reviewer độc lập; tác giả không tự approve |
| Integration | Merge hợp lệ theo branch protection; CI của **push trên đúng integration SHA**; các job bắt buộc thật sự chạy và đạt; link run và trạng thái | Người được quyền theo quy trình hiện hành |
| Kết thúc round | Full regression trên exact final integration SHA; không còn blocker; số skip/xfail và lý do; chốt engineering và research riêng | Chủ round và reviewer độc lập; quyết định ngoài thẩm quyền chuyển owner |
| Production | Release candidate đúng SHA, release-specific owner approval, workflow/main gate, backup và rollback checklist, kế hoạch smoke và flag rollout | Owner duyệt release cụ thể; executor có quyền theo quy trình |

### Exact-SHA review và interim gate

- Request review nêu exact head, exact base và ứng xử được phép. Chỉ dùng verdict cho phạm vi và phiên bản đã review; thay đổi head/base hoặc các dependency liên quan cần delta review và exact checks mới. Một COMMENT ghi technical verdict không phải GitHub approval. Không tự biến self-review, fresh-context của tác giả hoặc xanh CI thành independent approval.
- **Interim authorization hiện không được cấp.** Nếu owner muốn có ngoại lệ, đề xuất hồ sơ một lần ghi người duyệt, lý do, PR, SHA, bước được phép, expiry và review còn thiếu. Khi chưa có chấp thuận trực tiếp, chỉ tiếp tục phần không phụ thuộc blocker: local/isolated validation, feature-branch preparation trong quyền đã cấp, chuẩn bị handoff. Không vượt required checks, branch protection hoặc reviewer bắt buộc; không dùng ngoại lệ để thay thế thẩm định an toàn hay production approval. Review bị chặn thì ghi `BLOCKED`, giữ lại bằng chứng và chuyển task độc lập.
- Đọc cấu hình branch protection/rulesets hiện hành trước khi hành động. GitHub reporting khác nhau theo quyền truy cập; không thấy rule không có nghĩa được bỏ qua. Nếu source of truth thiếu, dừng merge chứ không suy diễn.

### CI đang có và giới hạn của nó

- Đối chiếu tại integration `5eae795607ee0c4b841f2a98002d19f55b21fe3b`: [CI workflow](../../../../.github/workflows/ci.yml) chạy full lane cho push vào integration, bên cạnh PR CI. Nhìn từng job và `CI / required`; không lấy màu xanh của một run khác SHA, job bị skip hoặc run cũ làm bằng chứng. Mốc kiểm chứng #319: [integration push run 49120194233](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49120194233) đạt 14/14, không có Deploy. Đây là mốc integration, không phải production verification hoặc bằng chứng #311 đã đóng.
- [Deploy workflow](../../../../.github/workflows/deploy.yml) và [deploy gate](../../../../scripts/deploy_gate.sh) chỉ chấp nhận CI push thành công của repository/workflow đúng trên `main`, cho SHA vẫn là HEAD của main. Nếu main tiến tiếp thì skip theo gate. Không nới trigger/ruleset, giả mạo trạng thái check, hoặc tác động main khi chưa được owner duyệt release cụ thể; merge main có thể kích hoạt deploy.
- Refresh workflow, required checks, refs và approvals ngay trước quyết định. Không dùng tài liệu này để sửa, kích hoạt hoặc bỏ qua workflow.

## 2. Acceptance theo phạm vi StudyMap

### Round 3: Engineering baseline đã nghiệm thu

- `9918580a12f42c095ad89358e33b65ac34862681`, [exact push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018) **14/14**; backend **4.574 pass / 103 skip / 7 strict xfail**, frontend **2.473 pass**. Không cộng test invocations, số role/restore hay số local với CI; không coi same-author fresh-context là independent approval. [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322) ghi closeout riêng; advisory doc review không tự cho phép merge.
- Giữ scope rejection `INVALID_SCOPE`/403 độc lập với provenance, mọi đường phát/lưu phải fail-closed nếu mất scope. Giữ CACHE-RACE-01 và EVIDENCE-CONSUMER-01 theo scoped evidence của #319; không suy ra fixed Redis atomicity. [CURRENT-STATE](CURRENT-STATE.md) và [TASK-QUEUE](TASK-QUEUE.md) ghi limits và XB-4.

### Các hard gate mới từ owner

- **Public retrieval:** auth off không cấp quyền toàn corpus. Anonymous chỉ truy xuất docs explicitly public do server xác định; store/index/cache tách private, unknown scope fail-closed, authorization không phụ thuộc router/verifier/provenance flags. Chặn release đường public đến khi SEC-04 có exact independent acceptance.
- **Checked rendering và citations:** tiếp tục plain text kể cả inert Markdown/math. Chưa bật rich renderer; R6 cần typed allowlist không I/O, bounded expansion, citation metadata/version/lineage qua live/poll/HITL/reload, hỗ trợ math/code/table/heading/list. Bảy strict xfails vẫn open; synthetic false positives **0,7%** không dự đoán production. Không dùng acceptance dev/local làm risk sign-off.
- **Affected systems:** Redis/queue rollout chờ diagnostic findings; cache publication cần freshness evidence; XB-4 cần touch verification trước khi nhận định mobile. Không relabel Memory Tree từ kích thước embeddings, rebuild production index, xóa/VACUUM production checkpoint hoặc đổi flags.
- **Research:** 156 priority reviews chia 78/78, raw ratings độc lập bị khóa trước adjudication, no AI-as-human. Không tune candidate test, không gọi nó blind. Cần custody mới nếu claim confirmatory; nêu giả định/freeze/parity theo [RESEARCH-PROTOCOL](RESEARCH-PROTOCOL.md). 0 đồng paid API, chỉ free environment pinned safe loader; thiếu điều kiện thì NOT RUN.

### Round 4 trở đi

- Composition phải hỗ trợ thay module với contract và regression tests. Shadow mode chỉ ghi dự đoán; legacy vẫn thực thi, không chạy thêm LLM trả phí hoặc đổi serving behavior. Absent evidence không được tự biến thành route chính xác, và shadow agreement không phải causal evidence.
- Tách authorization, provenance, sufficiency, citation validity, semantic support, contradiction và abstention. Chỉ nói verifier đã chứng minh lớp nào; trích dẫn hợp lệ chưa chứng minh claim đúng. Test budget và cancellation; đo latency và coverage trước khi đề xuất rollout. Không bật production routing.
- Research acceptance yêu cầu versioned corpus/dataset/index/model/config và metric, tách candidate test đã commit khỏi tuning và không coi đó là blind; dùng nó chỉ cho đánh giá có nêu giới hạn. Blinded confirmatory cần nguồn/câu hỏi mới, custody độc lập, split digest và khóa scope/model/index/metric trước unseal. Nhãn người thật phải phân biệt nhãn máy, công bố số cụm và phạm vi suy luận. Local fixture pass, acceptance kỹ thuật hoặc chưa có budget đánh giá không cho phép tuyên bố production hoặc chất lượng mô hình.

## 3. Production readiness và rollback

**Bắt buộc theo brief:** không tự deploy hoặc đổi production flags/infra/dữ liệu. Owner phải duyệt release cụ thể; release manifest pin exact release SHA. Không dùng backup hết hạn hoặc manifest lệch SHA. Gate phải ghi rõ phần nào workflow hiện có thực thi và phần nào còn cần review/thêm work trước release; không tuyên bố đã có tự động hóa chưa được xác minh.

1. **Release candidate:** exact SHA, CI/test links, dependency changes, migrations, flags *before/after* và giới hạn quyền thay đổi; evidence backend/frontend, PostgreSQL/Redis, auth/tenant isolation, cache/HITL, checkpoint compatibility, browser E2E, performance/accessibility/export và observability. Stage theo thứ tự đã duyệt; xét liệu schema tương thích ngược khi app rollback. Không có owner approval đúng candidate thì không đụng main, production workflow hoặc rollout.
2. **Backup + signed manifest:** trước điểm triển khai không thể đảo ngược, xác minh chữ ký với người ký được tin cậy và checksum artifact. Hồ sơ nêu release SHA, môi trường, snapshot thời gian UTC, phạm vi dữ liệu và store, thời hạn/hard stop, restore test evidence, signer/reference và rollback owner. Điều kiện thiếu, artifact không nhất quán, chữ ký sai, quá hạn hoặc lệch SHA đều `BLOCKED`. Tuổi tối đa, trust roots và người giữ khóa phải được xác nhận trong release plan, không đặt ngầm ở đây.
3. **Coverage thực:** [backup script](../../../../scripts/backup.sh) sinh archive và SHA-256 cho dữ liệu local; checksum không thay chữ ký, và local backup không thay snapshot PostgreSQL/Storage của Supabase. Xác minh coverage cho mỗi store được candidate sử dụng; không đưa credentials hoặc links ký chứa bí mật vào hồ sơ review. Đừng đụng production checkpoint để minh họa dry run.
4. **Rollback:** ghi known-good SHA, schema/flags/config tương thích, restore target, cách xác thực sau rollback và owner quyết định. Tập dượt restore trên môi trường cô lập; thất bại, chưa chứng minh được restore hoặc không có ngưỡng rollback thì chặn release. Thay đổi không thể đảo ngược cần quyết định riêng, không tự chạy destructive rollback.
5. **Production smoke:** chuẩn bị test account và public fixture, expected result, call/cost ceiling, time window, abort criteria và kiểm chứng exact deployed SHA. Trước khi thực hiện cần owner duyệt đúng scope và budget. README green, flag config và local/CI pass không phải `PRODUCTION VERIFIED`. Không đổi Cloudflare, Render, EC2, Supabase hoặc flags ngoài phạm vi được duyệt.

Liên quan: [REVIEW-PROTOCOL.md](REVIEW-PROTOCOL.md), [TEST-STRATEGY.md](TEST-STRATEGY.md), [DECISION-LOG.md](DECISION-LOG.md) và [Round 2 OWNER-DECISIONS](../round2/OWNER-DECISIONS.md).
