# StudyMap · Đánh giá truy xuất trên 150 câu Test


> Checkpoint E0–E2: bộ chạy truy xuất thăm dò riêng, không tương đương runner production/R7. E0 giữ công thức BM25 độc lập, E2 dùng RRF của bộ chạy này. E3–E7 chưa có số công bố tại checkpoint. Không dùng các nhánh mở rộng như kết quả đã nghiệm thu.

AI-labelled exploratory · human_reviewer_count=0 · blind=false. Không phải R7 chính thức.

Truy xuất trên cả 150 câu, chấm 123 câu có bằng chứng. Loại 27 câu có trạng thái khác. Không ánh xạ được 0 câu. Bị từ chối 0 câu.
Cả năm tài liệu Test đều được tìm kiếm. Chia 39 đoạn, mỗi đoạn tối đa 90 từ tách theo khoảng trắng. Trích dẫn khớp UTF-16. Nhãn đoạn suy ra theo giao khác khoảng trắng, không phải nhãn đoạn chấm trực tiếp.

Phiên bản unique-credit-original-ranks-v2. Độ trễ cộng thời gian từng bước cho 150 câu, không tính nạp model, tạo index hay ghi tệp. Đo trên CPU dùng chung, có tải nền. Không suy ra độ trễ phục vụ thực tế.

| Nhánh | Trạng thái | Recall@6 | Precision@6 | MRR@6 | nDCG@6 | Hit@6 | Top-1 | p50 ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| E0 BM25 | MEASURED | 0.8707 | 0.2439 | 0.8919 | 0.8428 | 0.9756 | 104 | 1.7745 | 20.2346 |
| E1 BGE-M3 FAISS | MEASURED | 0.8757 | 0.2493 | 0.8504 | 0.8208 | 0.9675 | 97 | 226.6661 | 636.5870 |
| E2 Hybrid RRF | MEASURED | 0.8867 | 0.2493 | 0.8740 | 0.8401 | 0.9593 | 99 | 227.1942 | 638.9014 |
| E3 BGE reranker | NOT_RUN | — | — | — | — | — | — | — | — |
| E4 NLI | NOT_RUN | — | — | — | — | — | — | — | — |
| E5 CRAG | NOT_RUN | — | — | — | — | — | — | — | — |
| E6 Memory Tree | NOT_RUN | — | — | — | — | — | — | — | — |
| E7 PRE_REVIEW | NOT_RUN | — | — | — | — | — | — | — | — |

## Chênh lệch cùng tập câu

| Cặp | n | Δ Recall | Δ MRR | Δ nDCG | Δ p50 ms |
|---|---:|---:|---:|---:|---:|
| E1 − E0 | 123 | +0.0051 | -0.0415 | -0.0221 | +224.8916 |
| E2 − E1 | 123 | +0.0110 | +0.0236 | +0.0194 | +0.5282 |

## Giới hạn

E0 đo khớp từ. E1 tìm gần nghĩa. E2 kết hợp hai danh sách bằng RRF. E3 xếp lại cùng pool E2. E4 kiểm tra mâu thuẫn giữa các đoạn. E5 cần viết lại truy vấn cục bộ khi điểm thấp. E6 cần cây ghi nhớ độc lập. E7 chỉ xét PRE_REVIEW, không đo tác dụng người duyệt.
Không diễn giải ô trống thành điểm 0. Không suy hiệu quả nhân quả hay chất lượng câu trả lời từ phép đo truy xuất.

## Diễn giải trên tập đã đo

- E1 − E0 có 1 chỉ số tăng, 2 giảm và 0 không thay đổi trong ba chỉ số truy xuất.
- E2 − E1 có 3 chỉ số tăng, 0 giảm và 0 không thay đổi trong ba chỉ số truy xuất.
Không chọn kiến trúc triển khai chỉ dựa trên tập Test gắn nhãn AI. Cần khóa lựa chọn trên Dev và đối chiếu cả chi phí lẫn chất lượng câu trả lời.
