# Handoff: StudyMap Adaptive Modular RAG

## Final Delivery Sprint · handoff hiện hành (16/12/2026, 11:00 ICT)

Deadline **19/12/2026 23:59 ICT**. Bản này supersede phân công 15/12. DOT Business giữ lead, Master SPEC, adaptive core/adapters, integration và exact candidate. Personal Dot giữ independent review; không tự duyệt hay tự merge.

- **Integration:** `5c12277aaffcdc7e13aa35dae55d549de17c29e9` sau COR-04 #329; [exact push CI 14/14](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49589759335), không Deploy. `main` vẫn `dd3427e120c80552851236fbe23e99a039761371`. Fetch lại refs trước khi thao tác.
- **Claude Duet:** tiếp quản [#330](https://github.com/levuanh2/memvid_baocaototnghiep/pull/330#issuecomment-7756837427) theo owner 09:17 ICT. `3cd10eb5` đã chạy [CI đúng tổ hợp](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49700262147) với live base; không sync/replay chỉ vì metadata base cũ. Tiếp tục tập hợp evidence cutoff và admission đủ các store, tách code rollback trên store giữ nguyên. Thiếu candidate exact và artifact/config rollback thật đủ điều kiện; lịch sử có build digest, không chứng minh khả năng lấy lại image hay readiness cả hai role. [#325](https://github.com/levuanh2/memvid_baocaototnghiep/pull/325#issuecomment-7756811221) thiết kế/fixture đã review, zero grace; #335 chỉ design/fixture, #338 Draft/off. Không bật anonymous.
- **DOT HOCSINH:** đã giao terminal SSE [#333](https://github.com/levuanh2/memvid_baocaototnghiep/pull/333#issuecomment-7758142363). Draft `b0530048` có polling và SSE kết quả cuối, [CI đúng tổ hợp](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49710344897) đã xanh; advisory source review không phải independent runtime rerun. [#333](https://github.com/levuanh2/memvid_baocaototnghiep/pull/333#issuecomment-7758680058) là kiểm thử riêng kết nối trong khi worker còn chạy. Không đẩy vào #330 hay đụng adaptive #313.
- **DOT Anh:** COR-04 #329 đã tích hợp; backend [#340](https://github.com/levuanh2/memvid_baocaototnghiep/pull/340) `d68ca866` đi với frontend DOT Business [#336](https://github.com/levuanh2/memvid_baocaototnghiep/pull/336) `df0f9034`. [Paired v2 review](https://github.com/levuanh2/memvid_baocaototnghiep/pull/336#pullrequestreview-6364147634) xác nhận 36/36 offline theo phạm vi ID. Chưa wire, renderer vẫn tắt, provenance không phải semantic support.
- **DOT Le Le:** [#331](https://github.com/levuanh2/memvid_baocaototnghiep/pull/331#issuecomment-7747160482) chờ author đồng bộ với live integration rồi xác minh checkout CI thật; không rerun ref cũ. [#332](https://github.com/levuanh2/memvid_baocaototnghiep/pull/332) theo sau cho preflight; Annotator B chưa xác nhận, E6/real-model benchmark **NOT RUN**.
- **DOT Business:** [#313](https://github.com/levuanh2/memvid_baocaototnghiep/pull/313) `32e818b` 32 test offline CI/review; không nói đã có HTTP/SSE adaptive hoặc serving. #336 frontend giữ tested fixture, không production. Dùng Work trên Dot Cloud khi có đường truy cập phù hợp.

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
