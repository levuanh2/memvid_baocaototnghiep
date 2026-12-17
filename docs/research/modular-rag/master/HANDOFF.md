# Handoff: StudyMap Adaptive Modular RAG

## Final Delivery Sprint · handoff hiện hành (17/12/2026, 16:58 ICT)

Deadline **19/12/2026 23:59 ICT**. Bản này supersede phân công 15/12. DOT Business giữ lead, Master SPEC, adaptive core/adapters, integration và exact candidate. Personal Dot giữ independent review; không tự duyệt hay tự merge.

- **Integration:** `fd8ee08820a95d96e0b4d893dbf92d6be34fc80d` sau #340; [exact push CI 14/14](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49791282636), không Deploy. `main` vẫn `dd3427e120c80552851236fbe23e99a039761371`. Fetch lại refs trước khi thao tác.
- **Claude Duet:** [#330](https://github.com/levuanh2/memvid_baocaototnghiep/pull/330) Draft. [Diễn tập image gốc](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49997575616/job/154115781302): upload đăng nhập dùng thread qua, web và Guided worker chạy cùng image, dọn sạch; tổng verdict exit 2, bốn package Python lệch bản đối chiếu. Chưa có indexed retrieval, cấu hình release đã xác minh, image ứng viên được chọn hoặc rollback đủ điều kiện. [Bản ghi các khoảng trống](https://github.com/levuanh2/memvid_baocaototnghiep/pull/330#pullrequestreview-6388964135) và [API thử retrieval được xác định từ mã nguồn](https://github.com/levuanh2/memvid_baocaototnghiep/pull/330#issuecomment-7800019062) không phải kết quả kiểm thử release. #338 vẫn off; #325/#335 design/fixture, anonymous vẫn tắt.
- **DOT HOCSINH:** [#341](https://github.com/levuanh2/memvid_baocaototnghiep/pull/341) đã tích hợp, [push CI 14/14](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49760968582), chưa deploy. Đã xác minh owner status trả usage mới của đúng job trong ca ghi trạng thái nguồn lỗi. [#342](https://github.com/levuanh2/memvid_baocaototnghiep/pull/342) Ready, CI + advisory, chờ người tích hợp độc lập; không tự merge. Không cần upload lại.
- **DOT Anh:** #329/#340 đã tích hợp. [#343](https://github.com/levuanh2/memvid_baocaototnghiep/pull/343) `a2749246` Ready, test-only, chưa merge; [CI lần 3](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49899601629/attempts/3) đã thực sự chạy integration/E2E và qua required. Xác minh lại base nếu #342 vào trước. #336 named Unicode spec Chromium/Firefox 3/3, WebKit spec chưa chạy; chưa wire hoặc bật renderer.
- **DOT Le Le:** #331 và #332 đã tích hợp, chỉ tooling. Gói 156 câu chưa có vòng chấm độc lập do người thật hoàn thành; không tính đối chiếu AI là nhãn người. E6/real-model benchmark **NOT RUN**.
- **DOT Business:** [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313) Draft `4c6c78d9`, [exact composed CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49833249055) và scoped advisory, fake providers. [#333](https://github.com/levuanh2/memvid_baocaototnghiep/pull/333#pullrequestreview-6372687564) `96975121` là test-only legacy SSE/poll; không adaptive runtime hoặc serving.

Mỗi lane báo PR, exact head/base, test thực chạy, loại review, CI, giới hạn, blocker và owner tiếp theo. **Production NO-GO / real-model benchmark NOT RUN**. Không main/deploy/paid API/destructive operations. Owner duyệt exact candidate trước mọi production action.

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
