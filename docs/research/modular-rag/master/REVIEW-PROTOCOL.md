# REVIEW-PROTOCOL — StudyMap Adaptive Modular RAG

GitHub là shared source of truth. Mọi verdict gắn với một diff và exact SHA. Protocol áp dụng cho Master SPEC, code, test, kết quả nghiên cứu và release candidate. Không mở lại toàn bộ Round 1–2 khi có bằng chứng vẫn hợp lệ; làm delta review theo tác động thật.

## Vai trò và bàn giao

| Vai trò | Trách nhiệm |
|---|---|
| Dot Business, primary | Chốt spec và acceptance, phân công, triển khai, self-review, ghi CI và handoff. Không tự nhận independent approval hoặc tự chấp nhận release risk. |
| Dot cá nhân, independent | Review thiết kế và PR, kiểm chứng correctness, security invariant, phương pháp nghiên cứu và exact CI. Không mặc định cùng sửa code; nếu nhận implementation, dùng task/branch riêng và reviewer khác. |
| Claude Duet, senior reviewer | Review hướng kiến trúc, module quan trọng và security/compatibility, hỗ trợ integration. Giữ task Round 3 đang phụ trách cho đến khi bàn giao rõ ràng. |
| Codex, execution | Triển khai và chạy test ở phạm vi được phân công khi tool khả dụng. Reviewer độc lập không phải tác giả hoặc người đã viết/sửa diff đang review. |
| Owner | Quyết định chi phí, production, quyền truy cập, thao tác phá hủy/dữ liệu thật và release risk; phê duyệt release cụ thể. |

Một lượt fresh-context có thể tăng chất lượng self-review nhưng không mặc nhiên là independent approval. Khi không thể gọi trực tiếp Dot cá nhân hoặc Claude, ghi review request và handoff có thể chuyển tiếp; trạng thái là “chưa xác nhận đã giao/được nhận” cho tới khi có bằng chứng. Không mượn quyền hay danh tính của reviewer khác.

## Luồng review

1. **Author self-review:** đối chiếu spec/acceptance, read toàn bộ diff, kiểm test có thật sự đi qua entry point, không chỉ kiểm mock. Kiểm quyền truy cập, tenant isolation, cache/HITL, stale evidence, citation, race, provider calls, compatibility, dependency và benchmark overclaim. Chạy kiểm thử được phép theo [TEST-STRATEGY.md](TEST-STRATEGY.md), ghi giới hạn.
2. **Gửi yêu cầu:** PR URL; exact head và base SHA; link spec; expected behavior; test commands và evidence; known limitations; security invariants; câu hỏi cần reviewer trả lời. Với thay đổi phụ thuộc PR khác, pin cả SHA phụ thuộc/merge tree và nêu thứ tự tích hợp.
3. **Independent review:** xác nhận reviewer độc lập, đọc diff từ exact base, chọn subset test hoặc kiểm tra artifact phù hợp. Thay đổi authorization, publication, crypto/backup, checkpoint, cache/HITL, data boundary hay quyền truy cập cần security review trong phạm vi thực bị ảnh hưởng. Kết luận nghiên cứu cần reviewer phương pháp và bằng chứng riêng.
4. **Finding:** ghi severity, file/line/SHA, expected và observed, bằng chứng static hoặc fixture phòng thủ đã redacted, đề xuất sửa và acceptance test. Không đính kèm hướng dẫn khai thác, baseline dễ bị khai thác phải chạy lại, secrets hay log thô. Nếu bằng chứng không đủ, ghi điều còn thiếu và dùng `BLOCKED`.
5. **Author xử lý, reviewer delta-review:** so head mới với head đã review và base hiện hành. Chỉ giữ phần verdict có thể truy được tới diff/module không thay đổi; đọc lại conflict resolution, behavior, hợp đồng và affected tests. Không dùng approval/CI trên SHA cũ thay cho exact head mới. Rebase, merge-up hoặc đổi dependency cần ghi lại SHA và phạm vi xác nhận.
6. **Kiểm tra rồi tích hợp:** gate đủ khi tài liệu, independent technical verdict, các formal review được repository yêu cầu và required CI đều hợp lệ trên exact head; không có P0/P1 mở hoặc blocker release chưa được xử lý. Tích hợp theo branch protection và quyền đã cho. Kiểm lại CI, diff hợp nhất và full regression trên exact integrated SHA trước acceptance. Xanh ở trial hoặc PR merge ref không thay cho CI tại commit push lên integration.

## Severity, verdict và GitHub

- **P0:** rủi ro nghiêm trọng cho dữ liệu/quyền, phạm vi rộng hoặc thao tác phá hủy ngoài kiểm soát. Dừng tích hợp và báo owner.
- **P1:** sai authorization, dữ liệu có thể không còn trong scope, publish sai, regression nghiêm trọng, sai CI/release gate. Chặn merge tới khi sửa và review lại.
- **P2:** lỗi hoặc giới hạn có phạm vi rõ, chưa cần chặn theo reviewer và policy. Ghi owner, điều kiện đóng, ETA/phụ thuộc nếu có; yêu cầu owner nếu muốn chấp nhận rủi ro release. Không dùng P2 để hạ cấp một blocker.
- **P3:** đề xuất nhỏ/cải thiện tài liệu, không thay đổi điều kiện an toàn.
- **Verdict:** `APPROVE`, `REQUEST_CHANGES`, `BLOCKED`. Ghi exact head/base, thời điểm, reviewer, bằng chứng và step tiếp theo. Không suy ra approval từ CI xanh, im lặng hay phản hồi của chính tác giả.

Nếu GitHub từ chối formal review do dùng cùng tài khoản, người reviewer độc lập có thể ghi **technical verdict bằng COMMENT** với SHA và link rồi cập nhật ledger. COMMENT không phải GitHub approval hoặc blocking request. Nếu branch protection yêu cầu formal approval, dùng reviewer/tài khoản được phép; không bypass, không giảm gate và không tự approve PR mình viết. Tác giả và người sửa diff không được đóng vai independent approver cho diff đó.

## Các review gate Round 3 cần giữ

- **#311 / #318:** giữ BLOCKED tới khi exact head chứng minh `INVALID_SCOPE`/403 xuyên suốt client-visible publication và không generate/stream/persist/cache evidence ngoài scope. Điều tra HTTP thực và SSE/polling terminal status riêng, rồi đọc đủ HITL, cache/single-flight, Memory Tree và Hybrid. Test gate riêng không thay cho test entry point. Phối hợp Claude là người phụ trách; không giành branch. CI xanh không đóng finding.
- **#319:** xác nhận assertion gốc CACHE-RACE-01 và EVIDENCE-CONSUMER-01 có regression thực, positive controls và evidence exact tree. Duy trì projection contract trong test unit và protected scope-output check trong graph. Ghi rõ xfail cũ đã retire vì contract mới nào; không tuyên bố Redis linearizability, semantic correctness, immutable document provenance hoặc revalidation/purge của cache và HITL lịch sử khi chưa kiểm chứng.
- **Artifact cũ:** số liệu/trial gate/partial suite của cây trước là historical evidence. Không sửa artifacts đã chốt nội dung, không chuyển một technical verdict/comment cũ sang SHA mới và không nhập số từ nhiều cây. Reference exact SHA/run, đánh dấu superseded, giải thích điều kiện sử dụng lại. Tái đánh giá authorized scope, provenance và TTL/manifest của một artifact trước khi dùng để phân phối hoặc phát hành.

## Ngoại lệ và nhật ký

Nếu công cụ/reviewer/CI thiếu quyền, job bị skip, queue pending hoặc fixture không sẵn, ghi `BLOCKED`/`NOT RUN` và lý do. Làm tiếp việc độc lập có scope hợp lệ; không coi ngoại lệ là quyền deploy, dùng paid provider, đổi dữ liệu thật, force push, sửa production hay vượt signed backup gate. Chỉ yêu cầu owner quyết định khi vượt quyền, cần chấp nhận release risk hoặc không thể tự gỡ thiếu quyền.

Ledger tối thiểu: task/PR và spec, reviewer thực tế, head/base/integrated SHA, link verdict và loại formal/COMMENT, required run và kết quả từng job, findings/disposition, limitations, owner/next step. Sau merge giữ bằng chứng cũ và bổ sung exact integration outcome, không ghi đè. Release phải có owner phê duyệt riêng theo [RELEASE-GATES.md](RELEASE-GATES.md).
