# Handoff: StudyMap Adaptive Modular RAG

## Final Delivery Sprint · handoff hiện hành (15/12/2026, ICT)

Deadline **19/12/2026 23:59 ICT**. DOT Business giữ vai trò lead, Master SPEC, adaptive core/adapters, integration và final candidate. Claude tạm hết quota; khi quay lại hỗ trợ senior review/blocker đã bàn giao, không lấy lại lane đang chạy. Personal Dot giữ independent review, security/research validity và final acceptance, không tham gia viết phần mình sẽ review.

- **Integration hiện tại:** `4a7605c3ae0cf93f0e2b3bf4f51d765da7e4baaa`, [push CI 14/14](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49509478550), không Deploy. `main` `dd3427e120c80552851236fbe23e99a039761371`. Fetch lại refs trước khi thao tác.
- **DOT HOCSINH:** Security & Release Engineer; nhận [#330](https://github.com/levuanh2/memvid_baocaototnghiep/pull/330) stable review baseline `3f9924da`, làm code/test isolated cho authenticated-only admission và tách data recovery khỏi code rollback. Giữ owner PR/branch rõ ràng, không force push. [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325) `936f6d7e` và [#335](https://github.com/levuanh2/memvid_baocaototnghiep/pull/335) `5af43a19` chỉ mở rộng thiết kế/fixture theo review gates, anonymous vẫn tắt; không wiring. [#338](https://github.com/levuanh2/memvid_baocaototnghiep/pull/338) `b3253703` giữ Draft/off, chỉ scope note và đề xuất/fixture phi triển khai. Personal Dot M1-PD-012–014 còn mở ở baseline. HOCSINH nhận parity legacy POSITIVE SSE như lane dự phòng sau #330; không nhận frontend R6. Handoff #320 7733350033 chỉ là bản trước khi sprint được owner cập nhật; nhiệm vụ code hiện hành ở [#330](https://github.com/levuanh2/memvid_baocaototnghiep/pull/330#issuecomment-7733516743).
- **DOT Anh:** [#329](https://github.com/levuanh2/memvid_baocaototnghiep/pull/329) `e9af4d3c`, 99 synthetic, exact CI và advisory; chốt gate hoặc bàn giao lead, không tự merge. Sau đó nhận backend structured citations; không phụ trách JavaScript rendering.
- **DOT Le Le:** [#331](https://github.com/levuanh2/memvid_baocaototnghiep/pull/331)/[#332](https://github.com/levuanh2/memvid_baocaototnghiep/pull/332) validator/manifest, chuẩn bị rater packet và environment/analysis; không mở held-out, tạo nhãn người, hoặc chạy benchmark thật khi chưa có exact lock. Annotator B còn PENDING.
- **DOT Business:** [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313) adapter cô lập và [#336](https://github.com/levuanh2/memvid_baocaototnghiep/pull/336) frontend/plain-text gate; dùng Codex khi đường truy cập đã xác minh. Kiểm tra CI exact merge SHA trên integration sau mỗi merge được phép. Hàng title cũ trong phần dưới được giữ như historical baseline.

Mỗi lane báo: PR, exact head và base, tests đã chạy thật, loại review, CI, giới hạn, blocker, owner tiếp theo. **Production NO-GO / real-model benchmark NOT RUN**. Không main/deploy/paid API/destructive operations; owner phải duyệt exact release candidate.

GitHub là nguồn trạng thái dùng chung. Tài liệu này chuyển giao việc và bằng chứng, không xác nhận đã gửi lời mời, reviewer đang khả dụng, hay review đã hoàn tất. Dot Business giữ queue và cập nhật mốc exact SHA. Dot cá nhân có thể nhận independent review khi có kênh và quyền xác minh; Claude Duet giữ việc trên feature #311 cho đến khi có bàn giao rõ. Nếu không thể gửi trực tiếp qua kênh được cấp quyền, owner có thể chuyển tiếp packet sau khi PR và SHA cụ thể đã được ghi.

## Điểm bắt đầu · Owner decisions e2e

- **Round 3 kỹ thuật:** `9918580a12f42c095ad89358e33b65ac34862681`, [exact push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018) 14/14, không deploy. [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322) là closeout docs, exact head `d407a6a51f8d70c6dc20ffb045995012b5eb7f3e` tại snapshot; không dùng advisory làm formal approval.
- **Round 4 offline:** [Draft #313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313) `399124e4d720b545cffae11b6f7161bde1ae5382`, sync review pass và required CI xanh. R4-03 được tiếp tục theo dependency, không trộn vào R3, không activation. Mỗi delta yêu cầu exact SHA/base/CI và review độc lập.
- **Cổng rủi ro:** owner NO-GO production. Public authorization before release, fixed logging, freshness, citation strict xfails, XB-4 và rendering đưa vào [TASK-QUEUE](TASK-QUEUE.md); exact source/positive defensive fixtures only. Không khởi động lại Round 3.
- **Research:** 78+78 human review, owner dự kiến Annotator A, B chưa xác nhận. Không tune candidate test; fresh custody nếu cần blinded. Chuẩn bị model miễn phí đã pin, dùng isolated local/cloud hoặc lệnh tái lập; real-model **NOT RUN**. Xem [RESEARCH-PROTOCOL](RESEARCH-PROTOCOL.md).


## Packet review Master Spec

Sau khi mở PR SPEC, điền **PR URL, exact head/base SHA, link [MASTER-SPEC.md](MASTER-SPEC.md) tại commit được review**, diff, lệnh/kiểm tra tài liệu đã chạy, bằng chứng, giới hạn và các câu hỏi dưới đây vào review request trên GitHub. Không ghi SHA của commit vào chính nội dung đang tạo SHA đó. Khi có head mới, gửi delta và xin lại verdict cho phần bị ảnh hưởng.

- **Dot cá nhân** (nếu kênh liên hệ được xác minh): đối chiếu scope, stable evidence identity, exact SHA/CI và điều kiện độc lập của review; phản biện phần nghiên cứu, đặc biệt split/proxy, provenance, các claim cần model thật và 156 human reviews. Kiểm tra quy trình có chặn merge khi có vấn đề P0/P1 chưa đóng không.
- **Claude Duet hoặc reviewer kỹ thuật khác tác giả** (nếu đã xác nhận có thể review): phản biện AS-IS/TO-BE, giới hạn quyền của Router, boundaries LangGraph, fallback/deadline, cơ chế evidence publication, migration/rollback; chỉ ra phần cần thiết kế lại trước thử nghiệm hoặc phần có thể rút gọn. Tách review SPEC khỏi review #311.
- **Verdict cần thấy:** `APPROVE`, `REQUEST_CHANGES` hoặc `BLOCKED` trên exact head, kèm severity, file/vị trí, bằng chứng quan sát, kết quả mong đợi, sửa đề xuất và tiêu chí chấp nhận. Cần xác nhận identity và quyền review trước khi tính vào merge gate; comment kỹ thuật và self-review không thay formal independent approval theo branch policy.

## Tiếp tục khi chờ review

Dot Business ưu tiên các mục READY không phụ thuộc verdict mới: kiểm tra evidence #319, chuẩn hóa manifest, hoàn thiện annotation packet, và củng cố fixtures/budget trên nhánh #313 riêng. Ghi trạng thái tại [TASK-QUEUE.md](TASK-QUEUE.md) và [PROGRESS.md](PROGRESS.md). Tách hai mốc: Round 3 engineering acceptance trên final integration SHA, và research acceptance có human annotations/model evidence theo [RESEARCH-PROTOCOL.md](RESEARCH-PROTOCOL.md). Khi không thể nối phiên hoặc công cụ không còn khả dụng, để lại exact SHA, lần kiểm tra cuối, blocker và việc cụ thể có thể làm tiếp, thay vì tuyên bố công việc vẫn chạy. Không merge main, bật flag production hoặc deploy từ packet này.
