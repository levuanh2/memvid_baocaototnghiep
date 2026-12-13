# Blockers

Chỉ ghi những việc đang chặn một mốc nghiệm thu hoặc một kết luận nghiên cứu. Công việc độc lập vẫn tiếp tục trên nhánh riêng. [TASK-QUEUE.md](TASK-QUEUE.md) là nguồn trạng thái công việc; [RELEASE-GATES.md](RELEASE-GATES.md) quy định điều kiện release.

| ID | Đang chặn | Việc cần làm để bỏ chặn |
| --- | --- | --- |
| **BLK-R3-311 · P0** | Merge [#311](https://github.com/levuanh2/memvid_baocaototnghiep/pull/311) và nghiệm thu kỹ thuật Round 3. | Chủ nhánh đồng bộ với integration mới nhất và bảo toàn verdict `INVALID_SCOPE`/403 qua publication; reviewer khác tác giả xác minh trên head mới. |
| **BLK-R3-FINAL · P0** | Công bố mọi mục kỹ thuật Round 3 đã được nghiệm thu, và đồng bộ #313 với baseline đã nghiệm thu. | Sau khi #311 đạt review rồi được tích hợp hợp lệ, xác minh exact push CI và chạy full regression trên **final integration SHA**; ghi `ROUND3-FINAL-ACCEPTANCE.md`. |
| **BLK-R7-HUMAN · P1** | Kết luận về routing trên toàn corpus, claim support hoặc citation quality dựa trên human labels. | Hoàn tất gói ưu tiên 156 câu qua review của người thật; ghi phiên bản annotation, nguồn gốc nhãn và adjudication. Giữ 15 multi-document rows thiếu scope độc lập ngoài phép so sánh cùng điều kiện cho đến khi có scope đã xác minh. |
| **BLK-R7-MODELS · P1** | Kết luận định lượng về chất lượng sinh, độ trễ model và chi phí giữa các nhánh thử nghiệm. | Chạy phép so sánh đồng điều kiện với model/index/dataset pins và môi trường đã kiểm tra. Kết quả real-model chưa có bằng chứng hợp lệ được ghi `NOT RUN`; thử nghiệm fixtures và chuẩn bị harness không bị chặn. |

## BLK-R3-311: giữ nguyên lỗi authorization qua publication

- Hiện trạng xác minh: #311 head `5b690bcfad84ad7465a72672f4daa4ff298e8f1d`. [PR CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49119129525) hoàn tất: 12 job xanh, 2 Docker job bị skip; `CI / required` xanh. Đây là CI của PR, không phải full push CI của cây chứa #311 và #319.
- #318 head `610bdc7f7c56dbdce9f3ce882af2f2ba582ec896` là ancestor của head #311; chỉ merge vào feature. #319 đã vào `integ/modular-rag` tại `5eae795607ee0c4b841f2a98002d19f55b21fe3b`. Git merge-tree hai SHA, common ancestor `38edf6193ee841821096518ff61c82ae814bfb4c`, tạo cây `169fa9eff820642c1a19e4298e597b7a955d9a5c` không có textual conflict. `BE/app/graphs/query_graph.py` là đường dẫn cùng thay đổi; vẫn có xung đột hành vi.
- Đọc source cho thấy #319 trả `INVALID_SCOPE`/403 và xóa evidence sau khi phát hiện ngoài scope. Khi #311 chỉ đánh giá lại evidence đã bị xóa, nó có thể diễn giải thành `INSUFFICIENT_EVIDENCE`/200. Đây là kết luận tĩnh về cây kết hợp, không phải binding của một runtime reproduction đã chạy.
- Sửa theo contract: kết quả authorization do server ghi phải thắng verdict suy từ evidence rỗng, kể cả sau Finalize và lúc đọc job. Phân biệt lỗi 403 của endpoint khi request phải bị từ chối với mã 403 bên trong `result.status` của giao thức job: `POST /query` có thể vẫn trả 202 và polling vẫn là HTTP 200. Payload công khai phải giữ `INVALID_SCOPE`/403 của kết quả và chỉ chứa thông báo cố định; không expose nội dung chưa được duyệt. Không đổi giao thức chỉ để test nhìn thấy HTTP 403 ở mọi endpoint.
- Điều kiện đóng: checklist trong [HANDOFF.md](HANDOFF.md#packet-cho-claude-va-reviewer-311); chạy trên **head đã đồng bộ** và có exact-head independent review. Giữ các giới hạn đã ghi ở [Evidence Publication Contract](https://github.com/levuanh2/memvid_baocaototnghiep/blob/5b690bcfad84ad7465a72672f4daa4ff298e8f1d/docs/research/modular-rag/round3/EVIDENCE-PUBLICATION-CONTRACT.md), nhất là checkpoint nội bộ và replay lịch sử; không biến merge thành phép bật production flag.

## #319: integrated, không mở lại hai finding chỉ vì #311 chưa xong

[#319](https://github.com/levuanh2/memvid_baocaototnghiep/pull/319) head `583a5bc99e7080c1d71948394aa4b6513a2f351a`, merge `5eae795607ee0c4b841f2a98002d19f55b21fe3b`. [Exact integration push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49120194233) **14/14 xanh**, gồm `CI / required`; không có job deployment trong run đó. Hai regression `CACHE-RACE-01` và `EVIDENCE-CONSUMER-01` cùng negative controls được ghi trong [XFAIL Closure](../round3/XFAIL-CLOSURE.md). Kết quả đó áp dụng cho implementation #319 trên integration, không giải quyết tương tác publication #311. Kiểm tra lại assertion khi hai thay đổi cùng nằm trên final SHA. Cache vẫn có giới hạn về thời điểm xác nhận freshness và các thao tác đồng thời, chưa có bằng chứng linearizability với Redis.

## Nghiên cứu tiếp tục trong lúc bị chặn

[Giao thức nghiên cứu](RESEARCH-PROTOCOL.md) yêu cầu freeze candidate test đã commit trước qualified evaluation; để claim blinded confirmatory cần nguồn/câu hỏi mới và custody độc lập, ngăn dùng gold evidence/answer để suy scope, và tách human annotation khỏi nhãn AI/provisional. So sánh hợp lệ đã nêu cho development là **80/135 so với 69/135 của v0 trên cùng corrected subset**. Không trình bày **95/150** là router accuracy độc lập trên toàn dataset. Chưa có câu trả lời về chất lượng RAG thực tế từ số liệu router hoặc synthetic fixtures.
