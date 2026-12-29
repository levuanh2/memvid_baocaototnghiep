# Handoff: StudyMap Adaptive Modular RAG

## Bàn giao hiện hành · 20/12/2026, 18:28 ICT

**Claude Duet lead**, DOT Business giữ implementation được giao; Personal Dot review độc lập. [Quyết định điều phối](https://github.com/levuanh2/memvid_baocaototnghiep/pull/320#issuecomment-7885032420). Integration `261cae80113f46e0c5419900fea1bb750e8bcf50` gồm #339/#344/#346; `main` `dd3427e120c80552851236fbe23e99a039761371`. Chưa release hoặc triển khai.

| Hạng mục | Phạm vi xác nhận |
|---|---|
| #348 upload-only | `bdd12439` trên `dd3427e`, CI 12 job xanh, 2 Docker skip; Draft. Chưa có bằng chứng image/rollback riêng. |
| #349 pilot | [E0–E7](https://github.com/levuanh2/memvid_baocaototnghiep/pull/349#issuecomment-7884410706); 1.5B, nhãn AI, E7 chỉ PRE_REVIEW, 7B ngoài phạm vi. |
| #350 candidate | `3379e4d7`, CI exact xanh trong phạm vi cấu hình; không chứng minh Guided worker, admission trước traffic hay rollback. |
| #351 drain | `5cde1faa` tại review DRAIN-PD-004; chưa có kết luận release. |
| #334 / #337 | #334 `cfe3cda` đã có CI exact; chờ review đúng head. #337 `c79ba92f` có CI và advisory sync; phạm vi result coverage đã ghi riêng, RG-11 chưa đóng. |

Lead ghi định hướng cho candidate: auth bắt buộc, HITL tắt, evidence gate bật cùng #337, ưu tiên phương án forward-only với RG-07. Đây là tiêu chí chuẩn bị, không phải đã bật cấu hình hay owner duyệt phát hành. Không dùng image `dd3427e` như rollback hợp lệ khi chưa có chứng minh tương thích. Không main/deploy/EC2/paid API/GPU. Xem [queue](TASK-QUEUE.md) và [khung quyết định M5](M5-RELEASE-PACKET.md).

### Hồ sơ lịch sử: bàn giao 18/12 giữ nguyên bên dưới

## Final Delivery Sprint · handoff hiện hành (18/12/2026, 22:32 ICT)

Deadline **19/12/2026 23:59 ICT**. DOT Business giữ lead, Master SPEC, adaptive core/adapters, integration và exact candidate. Personal Dot giữ independent review; không tự duyệt hoặc tự merge.

- **Integration:** `261cae80113f46e0c5419900fea1bb750e8bcf50` sau [#346](https://github.com/levuanh2/memvid_baocaototnghiep/pull/346), [exact push CI 14/14](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/50264189510), cả Docker Build và Compose thực thi, không Deploy. #339 test-only tại `27f74248`; #344 harness tại `c454650`. `main` vẫn `dd3427e`. Fetch refs trước mọi thao tác.
- **Claude Duet:** [#344](https://github.com/levuanh2/memvid_baocaototnghiep/pull/344) tích hợp hồ sơ và harness. Hai lượt cô lập với MiniLM/FAISS/Postgres thật đạt kiểm tra truy xuất/phân quyền trong phạm vi đã thử; upload không ready do thiếu generator, verdict tổng không đạt. Không phải candidate image hay benchmark. Stock smoke cũ exit 2 do bốn thư viện Python lệch và chưa chấp nhận provenance image; parser sửa sau không đổi verdict. [#330 rollback](https://github.com/levuanh2/memvid_baocaototnghiep/pull/330#issuecomment-7831883379): giữ hai image `dd3427e` đang chạy trên EC2 hiện tại theo owner, không sao chép. Đây chưa phải fallback đủ điều kiện. Kiểm thử storage split cô lập trên `c454650` ↔ `dd3427e`, gate-on/off tách riêng; chưa quyết flag hoặc candidate. [#345](https://github.com/levuanh2/memvid_baocaototnghiep/pull/345) Draft `48d9a7c`: [CI 9 pass / 5 lọc](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/50295365829), Docker Build và Compose đều chạy cho diff image-only; [review độc lập](https://github.com/levuanh2/memvid_baocaototnghiep/pull/345#pullrequestreview-6410846557) xác nhận lock Python và CI, không duyệt merge/release. Build và Compose dùng hai lần build khác nhau. [Việc tiếp #330](https://github.com/levuanh2/memvid_baocaototnghiep/pull/330#issuecomment-7841784249): một image ứng viên bất biến, ghi platform/inventory; trên chính image đó xác nhận upload kết thúc và tài liệu ready, truy vấn có phân quyền, đọc dữ liệu cũ sau restore với công cụ PostgreSQL đặt ngoài app image. #338 off; #325/#335 là design/fixtures, anonymous tắt.
- **DOT HOCSINH:** #341/#342 có trên nhánh thử, chưa production, không yêu cầu upload lại. Đã tích hợp #339 test-only. [#333](https://github.com/levuanh2/memvid_baocaototnghiep/pull/333) Draft `2e17c4c` có 7 ca synthetic legacy SSE/poll/cache đạt trên `1693e66`, CI 7 chạy/7 lọc; không suy ra adaptive serving, không tự đưa Draft vào tích hợp.
- **DOT Anh:** #329/#340/#343 đã tích hợp. Test owner-poll giữ thứ tự citations đã vào #339; không có locator carrier hoặc API v2 wiring. #336 vẫn là fixture Draft; named Chromium/Firefox 3/3 mỗi trình duyệt, named WebKit chưa chạy; không bật renderer.
- **DOT Le Le:** #331/#332 tích hợp tooling; [ca cutoff quan sát synthetic](https://github.com/levuanh2/memvid_baocaototnghiep/pull/332#issuecomment-7827478484) đang chờ. E.2–E.3 chỉ lấy bất định chênh lệch theo cặp từ `paired_summary.json` đã review: join query ID 1:1, khóa cụm nguồn và nhóm liên thông đa tài liệu; nếu thiếu cụm chỉ ghi phân tích có điều kiện trên corpus nếu protocol cho phép. Không thay bằng CI riêng từng arm hay zip theo thứ tự. 156 câu chưa được người thật chấm độc lập; AI không thay nhãn người. E6/E7 và benchmark thật **NOT RUN/PENDING**.
- **DOT Business:** #313 Draft `da36e5c` đo offline 33/33, exact CI 7 chạy/7 lọc và review độc lập giới hạn test, trên base `1693e66`; chưa adaptive serving và không merge vào Round 3. M1 và packet M5 vẫn thiếu candidate, bằng chứng indexed-read trên đúng candidate, restore đọc index cũ và rollback tương thích. Nếu đưa #342 vào candidate, phải xác minh deploy ID/commit frontend đúng trên Render và fallback giữ được hoặc độ lệch FE/BE đã thử; webhook 2xx không chứng minh live.

**Production NO-GO / real-model benchmark NOT RUN.** Không main/deploy/paid API/destructive operations. Owner duyệt exact candidate trước mọi production action.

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
