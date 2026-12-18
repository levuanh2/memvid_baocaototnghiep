# Blockers

Chỉ ghi những việc đang chặn một mốc nghiệm thu hoặc một kết luận nghiên cứu. Công việc độc lập vẫn tiếp tục trên nhánh riêng. [TASK-QUEUE.md](TASK-QUEUE.md) là nguồn trạng thái công việc; [RELEASE-GATES.md](RELEASE-GATES.md) quy định điều kiện release.

| ID | Đang chặn | Việc cần làm để bỏ chặn |
| --- | --- | --- |
| **BLK-R7-HUMAN · P1** | Kết luận về routing trên toàn corpus, claim support hoặc citation quality dựa trên human labels. | Hoàn tất gói ưu tiên 156 câu qua review của người thật; ghi phiên bản annotation, nguồn gốc nhãn và adjudication. Giữ 15 multi-document rows thiếu scope độc lập ngoài phép so sánh cùng điều kiện cho đến khi có scope đã xác minh. |
| **BLK-R7-MODELS · P1** | Kết luận định lượng về chất lượng sinh, độ trễ model và chi phí giữa các nhánh thử nghiệm. | Chạy phép so sánh đồng điều kiện với model/index/dataset pins và môi trường đã kiểm tra. Kết quả real-model chưa có bằng chứng hợp lệ được ghi `NOT RUN`; thử nghiệm fixtures và chuẩn bị harness không bị chặn. |

## Round 3 đóng trong phạm vi baseline

`9918580a12f42c095ad89358e33b65ac34862681`, [exact push CI](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49133309018) 14/14. SI-PD-001 đã đóng trong #311 và #319 scoped regressions vẫn pass theo CI; không suy rộng ra release, Redis atomicity, history hoặc semantic correctness. [#322](https://github.com/levuanh2/memvid_baocaototnghiep/pull/322) docs closeout riêng. Xem [TASK-QUEUE](TASK-QUEUE.md) cho P0 public scope, diagnostics, fixtures, citation forms/XB-4, và research dependencies.
