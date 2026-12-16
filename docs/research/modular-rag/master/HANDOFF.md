# Handoff: StudyMap Adaptive Modular RAG

## Final Delivery Sprint · handoff hiện hành (16/12/2026, 21:28 ICT)

Deadline **19/12/2026 23:59 ICT**. Bản này supersede phân công 15/12. DOT Business giữ lead, Master SPEC, adaptive core/adapters, integration và exact candidate. Personal Dot giữ independent review; không tự duyệt hay tự merge.

- **Integration:** `fd8ee08820a95d96e0b4d893dbf92d6be34fc80d` sau #340; [exact push CI 14/14](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49791282636), không Deploy. `main` vẫn `dd3427e120c80552851236fbe23e99a039761371`. Fetch lại refs trước khi thao tác.
- **Claude Duet:** [#330](https://github.com/levuanh2/memvid_baocaototnghiep/pull/330#issuecomment-7773667620) thêm staging upload smoke vào `75085c2`: ghi mode và kiểm executor ingest với synthetic upload; Guided heartbeat là kiểm tra riêng. Kế hoạch chưa chạy. M1 thiếu bộ ảnh+cấu hình ứng viên và rollback hai role đủ điều kiện, kiểm thử trên đúng candidate và quyết định owner. #325/#335 chỉ design/fixture, #338 Draft/off, không bật anonymous.
- **DOT HOCSINH:** [#341](https://github.com/levuanh2/memvid_baocaototnghiep/pull/341) đã vào integration, [push CI 14/14](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49760968582), chưa deploy. Follow-up đã giao: xác minh tín hiệu quota mới của cùng job trong owner status khi ghi trạng thái nguồn lỗi. Không mở PR hoặc sửa frontend theo số usage cũ. Handoff #333 vẫn test-only.
- **DOT Anh:** #329 và [#340](https://github.com/levuanh2/memvid_baocaototnghiep/pull/340) đã vào integration. [#336](https://github.com/levuanh2/memvid_baocaototnghiep/pull/336) `7300d50` đồng bộ live base, giữ nguyên 12 blob. [Replay độc lập](https://github.com/levuanh2/memvid_baocaototnghiep/pull/336#pullrequestreview-6372188627) xác nhận 27/27 ca Python→Node; [CI mới](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49813852881) tách khỏi replay. Không dây vào app, renderer vẫn tắt, provenance không chứng minh semantic support.
- **DOT Le Le:** #331 và #332 đã tích hợp, chỉ tooling. Gói 156 câu chưa có vòng chấm độc lập do người thật hoàn thành; không tính đối chiếu AI là nhãn người. E6/real-model benchmark **NOT RUN**.
- **DOT Business:** [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313) `32e818b` vẫn Draft, 32 ca offline có fake providers. [#333](https://github.com/levuanh2/memvid_baocaototnghiep/pull/333#pullrequestreview-6372687564) `9697512` thêm assertions về citation/provenance/usage trên luồng legacy, CI + review theo đúng tổ hợp; observer thuộc test, không phải hook runtime. Chưa có HTTP/SSE adaptive hoặc serving.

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
