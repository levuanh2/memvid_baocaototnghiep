# StudyMap · Đánh giá truy xuất trên 150 câu Test

AI-labelled exploratory · human_reviewer_count=0 · blind=false. Không phải R7 chính thức.

Truy xuất trên cả 150 câu, chấm 123 câu có bằng chứng. Loại 27 câu có trạng thái khác. Không ánh xạ được 0 câu. Bị từ chối 0 câu.
Cả năm tài liệu Test đều được tìm kiếm. Chia 39 đoạn, mỗi đoạn tối đa 90 từ tách theo khoảng trắng. Trích dẫn khớp UTF-16. Nhãn đoạn suy ra theo giao khác khoảng trắng, không phải nhãn đoạn chấm trực tiếp.

Phiên bản unique-credit-original-ranks-v2. Độ trễ cộng thời gian từng bước cho 150 câu, không tính nạp model, tạo index hay ghi tệp. Đo trên CPU dùng chung, có tải nền. Không suy ra độ trễ phục vụ thực tế.

| Nhánh | Trạng thái | Recall@6 | Precision@6 | MRR@6 | nDCG@6 | Hit@6 | Top-1 | p50 ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| E0 BM25 | MEASURED | 0.8707 | 0.2439 | 0.8919 | 0.8428 | 0.9756 | 104 | 0.3421 | 6.3761 |
| E1 BGE-M3 FAISS | NOT_RUN | — | — | — | — | — | — | — | — |
| E2 Hybrid RRF | NOT_RUN | — | — | — | — | — | — | — | — |
| E3 BGE reranker | NOT_RUN | — | — | — | — | — | — | — | — |
| E4 NLI | NOT_RUN | — | — | — | — | — | — | — | — |
| E5 CRAG | NOT_RUN | — | — | — | — | — | — | — | — |
| E6 Memory Tree | NOT_RUN | — | — | — | — | — | — | — | — |
| E7 PRE_REVIEW | NOT_RUN | — | — | — | — | — | — | — | — |

## Chênh lệch cùng tập câu

| Cặp | n | Δ Recall | Δ MRR | Δ nDCG | Δ p50 ms |
|---|---:|---:|---:|---:|---:|
Chưa đủ hai nhánh đã đo để so sánh.

## Giới hạn

E0 đo khớp từ. E1 tìm gần nghĩa. E2 kết hợp hai danh sách bằng RRF. E3 xếp lại cùng pool E2. E4 kiểm tra mâu thuẫn giữa các đoạn. E5 cần viết lại truy vấn cục bộ khi điểm thấp. E6 cần cây ghi nhớ độc lập. E7 chỉ xét PRE_REVIEW, không đo tác dụng người duyệt.
Không diễn giải ô trống thành điểm 0. Không suy hiệu quả nhân quả hay chất lượng câu trả lời từ phép đo truy xuất.

## Diễn giải trên tập đã đo

Không chọn kiến trúc triển khai chỉ dựa trên tập Test gắn nhãn AI. Cần khóa lựa chọn trên Dev và đối chiếu cả chi phí lẫn chất lượng câu trả lời.
