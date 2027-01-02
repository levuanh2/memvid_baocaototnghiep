# Kiểm tra thăm dò BM25 độc lập trên StudyMap-228-AI-review

**Đã tái lập BM25 độc lập; đây không phải E0 chạy cùng các nhánh khác hay kết quả R7 chính thức.** Nhãn do AI duyệt từ đề xuất đã có, `human_reviewer_count=0`, `blind=false`, `locked=false`, không có biên bản khóa trước đánh giá. Không dùng số này để kết luận chất lượng câu trả lời, từ chối đúng, hiệu quả học tập hoặc tác động riêng của mô-đun.

## Kết quả đã đối soát

| Dev | Test | Test tính điểm | Tài liệu Test | Đoạn Test | Recall@6 | Precision@6 | MRR@6 | nDCG@6 | Hit Rate@6 | Hạng 1 |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 78 | 150 | 123 | 5 | 39 | 87,07% | 24,39% | 0,8919 | 0,8428 | 97,56% (120/123) | 104/123 |

- Dev chỉ là phần dữ liệu đã gắn nhãn, không có điểm BM25 báo ở đây. Truy xuất đủ 150 câu Test, tính trung bình trên 116 câu có thể trả lời và 7 câu trả lời được một phần. 27 câu còn lại không thuộc tập chấm truy xuất này; 15 trong số đó vẫn có trích đoạn. Không coi các trường hợp bị loại là 27 kết quả từ chối đúng hay 27 câu mặc định không có bằng chứng.
- Chạy nguyên bản mã `check.py` trong ZIP trên Python 3.12.16, không gọi mạng, model hay API; CSV tổng hợp và JSON chi tiết khớp từng byte với gói nhận được. Mã tái lập ở thư mục này thực hiện lại truy xuất và đối chiếu bằng chứng; tính điểm với `BE/evaluation/metrics.py` nguyên bản, `unique-credit-original-ranks-v2`. JSON chi tiết chỉ dùng để kiểm tra cục bộ, không công bố.
- Các câu trong cùng tài liệu không phải quan sát độc lập. Chỉ có năm tài liệu Test giả định. Không phát hiện trùng toàn văn tài liệu hoặc trùng câu hỏi Dev–Test sau chuẩn hóa so khớp; đối chiếu đó không chứng minh độc lập ngữ nghĩa hay độc lập khi tạo/chấm nhãn.

## Phương pháp và điểm cần lưu ý

Truy xuất cùng năm tài liệu Test cho mọi câu, không chọn trước tài liệu theo nhãn. Văn bản chia liên tiếp 90 từ tách theo khoảng trắng, không chồng lấn. BM25 dùng chuẩn hóa NFC, casefold, token theo biểu thức chính quy `\w+`, từ truy vấn trùng chỉ tính một lần, `k1=1.5`, `b=0.75`. Giữ ứng viên có điểm dương, tối đa 20, đồng điểm ưu tiên thứ tự đoạn gốc; chấm tại K=6. Recall chia cho toàn bộ số đoạn chuẩn; Precision chia cố định cho 6. MRR dùng nghịch đảo hạng trúng đầu tiên; nDCG dùng độ liên quan nhị phân và thứ hạng gốc, không cấp điểm thêm cho đoạn lặp.

Chỉ ánh xạ bằng chứng sau khi đã xếp hạng. Từng trích đoạn khớp văn bản nguồn theo offset UTF-16 và đúng split. Hợp các đoạn cùng tài liệu mà phần giao chứa ít nhất một ký tự không phải khoảng trắng; không tự chuyển sang tài liệu khác, ghép theo tiêu đề, hay dùng truy xuất để sinh nhãn. Đây là kiểm tra vị trí, không phải xác nhận bằng chứng đủ ý. Trong 314 trích đoạn của nhóm tính điểm, 21 trích dẫn nằm ngoài tài liệu chính của câu nhưng vẫn trong Test, 51 không nằm trọn trong một đoạn 90 từ. Có 8 câu với hơn 6 đoạn chuẩn nên Recall@6 trung bình tối đa khoảng 98,90% với quy tắc này. Kiểm tra độ nhạy (giữ nguyên xếp hạng và 123 câu chấm): tăng ngưỡng giao lên 10 ký tự không phải khoảng trắng cho Recall@6 87,52%, MRR 0,8858, nDCG 0,8409. Không thay đổi quy tắc chính dựa trên chênh lệch này. Không đo latency trong lượt tái lập này.

So với runner dự án: [adapter gọi `HybridRetriever`](https://github.com/levuanh2/memvid_baocaototnghiep/blob/261cae80113f46e0c5419900fea1bb750e8bcf50/BE/evaluation/adapters.py#L23-L54); [đường BM25 trong ứng dụng dùng BM25Okapi và sắp xếp cả chunk có điểm 0](https://github.com/levuanh2/memvid_baocaototnghiep/blob/261cae80113f46e0c5419900fea1bb750e8bcf50/BE/app/domains/retrieval/hybrid.py#L380-L414). Vì vậy cần chạy lại matched E0 theo cấu hình của runner, không chuyển trực tiếp bảng trên sang E0.

## Chạy lại

Dùng checkout có scorer khớp SHA-256 trong manifest và Python 3.11 trở lên (đã kiểm trên 3.12.16), không cần gói bổ sung. Giữ file đầu vào riêng tư ngoài Git và dùng một thư mục đầu ra chưa tồn tại:

```sh
python3 -B tools/studymap_ai_bm25/replay.py \
  --input /duong-dan-rieng/StudyMap_228_AI.json \
  --output-dir /duong-dan-rieng/bm25-ai-replay
python3 -B -m unittest discover -s tools/studymap_ai_bm25 -v
```

CLI kiểm tra SHA-256 đầu vào trước khi đọc JSON, từ chối scorer khác bản và chỉ ghi tổng hợp CSV, JSON và manifest. Không ghi câu hỏi, nội dung tài liệu, nhãn hay kết quả từng câu. So riêng với E0 cùng điều kiện khi runner dự án chạy đủ các nhánh; không dùng bảng này để lấp E1–E7 hoặc E7 hậu duyệt.

