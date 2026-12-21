# Tóm tắt cho PPT · Adaptive Modular RAG (FAST/QUALITY)

Nguồn số liệu duy nhất: [`adaptive_benchmark.csv`](https://github.com/levuanh2/memvid_baocaototnghiep/blob/f58af23e5ca6e10191238450a29c89df755bc587/tools/studymap_ai150/adaptive-e2e3-v1/adaptive_benchmark.csv) tại commit `f58af23e5ca6e10191238450a29c89df755bc587` (ADP-03, Dot Business). SHA-256 CSV `d23c2b55e34aee7723deb002aec8b3f8266a1f338aa2b84fe90507b8be32e1b4`, [manifest](https://github.com/levuanh2/memvid_baocaototnghiep/blob/f58af23e5ca6e10191238450a29c89df755bc587/tools/studymap_ai150/adaptive-e2e3-v1/benchmark_manifest.json). Router: [#357](https://github.com/levuanh2/memvid_baocaototnghiep/pull/357), policy `adaptive-e2e3-v1`.

**Trạng thái:** thực nghiệm thăm dò. Nhãn AI, không blind, 0 người duyệt; 150 câu test đã dùng ở #349. Không phải R7 chính thức. Review độc lập ADP-06 đang chờ. Cờ tắt mặc định, chưa bật production.

## 1. Vấn đề của RAG ban đầu

Mỗi câu hỏi đi cùng một pipeline cố định, nên chỉ có hai lựa chọn:

- **Luôn rerank (E3):** truy xuất tốt nhất nhưng chậm. Trên CPU, thời gian truy xuất trung vị 5,85 s, p95 20,44 s, và mỗi câu tốn một lượt gọi reranker.
- **Không rerank (E2):** nhanh (trung vị 98,8 ms) nhưng Recall@6 thấp hơn 1,5 điểm và MRR thấp hơn 0,055.

Câu tra cứu đơn giản (định nghĩa, số liệu) không cần trả giá như câu so sánh hay giải thích.

## 2. Vì sao LangChain, LangGraph và Modular RAG

- **LangGraph:** pipeline hỏi đáp là một đồ thị `StateGraph` có node rõ ràng (CheckSources, CacheLookup, RetrieveFAISS, RerankDocuments, ContextBuilder, GenerateAnswer, Finalize). Thêm một node chọn profile mà không viết lại pipeline. State đi theo từng request, nên quyết định không ảnh hưởng request khác.
- **LangChain:** chuẩn hóa tài liệu, retriever và tích hợp ensemble BM25 + dense.
- **Modular RAG:** retriever, reranker, kiểm chứng bằng chứng và sinh câu trả lời là các module thay được. Adaptive chỉ bật hoặc tắt module reranker theo từng câu, giữ nguyên phần còn lại.

## 3. Cơ chế tự chọn FAST/QUALITY

Node `SelectRetrievalProfile` chạy sau kiểm tra quyền truy cập và trước mọi cache, truy xuất hay gọi model. Đầu vào duy nhất là nội dung câu hỏi, qua bộ phân tích tiếng Việt của #313. Không dùng nhãn đúng, đáp án hay kết quả test.

- **FAST (E2):** câu định nghĩa, sự kiện, số liệu, công thức trong một ý.
- **QUALITY (E3):** so sánh, giải thích, tóm tắt, nhiều ý, nhiều tài liệu, mơ hồ, follow-up chưa rõ. Không chắc thì chọn QUALITY.
- Hai profile dùng **cùng** candidate pool và cùng top-k; FAST chỉ bỏ bước gọi reranker.
- Mỗi request có trace an toàn: route, lý do, reranker có chạy không, fallback, cache, độ trễ. Cache hit hay lỗi reranker không bao giờ bị đếm là FAST.

## 4. Bảng so sánh (123 câu có nhãn / 150 câu xử lý, CPU, cùng phiên)

| Cấu hình | Recall@6 | Precision@6 | MRR | nDCG@6 | Hit@6 | p50 | p95 | Gọi rerank |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Fixed E2 | 88,67% | 24,93% | 0,8740 | 0,8401 | 95,93% | 98,8 ms | 342 ms | 0 |
| Fixed E3 | 90,19% | 26,42% | 0,9289 | 0,8892 | 98,37% | 5,850 s | 20,44 s | 150 |
| **Adaptive** | **90,19%** | **26,42%** | **0,9289** | 0,8867 | **98,37%** | 5,583 s | 19,69 s | **120** |

Adaptive định tuyến 30 câu FAST và 120 câu QUALITY. Cả 150 câu chạy xong ở mọi cấu hình, không lỗi, không câu rỗng. p50/p95 là thời gian các bước truy xuất đo offline, không gồm nạp model và không phải độ trễ API.

## 5. Đánh đổi chất lượng và tốc độ

- So với E3: Recall@6, Precision@6, MRR và Hit@6 **bằng nhau**; nDCG@6 thấp hơn **0,0025**. Vì thứ hạng của 120 câu QUALITY trùng E3, chênh lệch này đến từ thứ tự trong top-6 ở các câu FAST.
- Gọi reranker ít hơn **20%** (120 so với 150). p50 nhanh hơn 267 ms (4,6%), p95 nhanh hơn 750 ms (3,7%).
- So với E2: Recall@6 cao hơn 1,5 điểm, MRR cao hơn 0,055, nDCG@6 cao hơn 0,047, đổi lại chậm hơn nhiều.
- Tốc độ chỉ cải thiện ít vì policy v1 thận trọng, chỉ đưa 1/5 số câu sang FAST, nên trung vị vẫn rơi vào câu QUALITY. Kết quả được công bố đúng như đo, không chỉnh policy theo dữ liệu test.

## 6. Vì sao không dùng cố định E3

- E3 trả cùng mức chất lượng truy xuất như Adaptive trong lượt này nhưng gọi reranker cho **mọi** câu. Adaptive bỏ được 20% lượt gọi mà không giảm Recall hay MRR.
- Production dùng reranker qua API của nhà cung cấp, nên mỗi lượt rerank là một lượt gọi API tính vào hạn mức. Bỏ lượt không cần thiết giảm tải và rủi ro chạm hạn mức. (Lượt đo này dùng reranker BGE offline, không đo chi phí API.)
- Router tách quyết định khỏi pipeline, nên có thể chỉnh policy sau này (trên tập dev mới) để đưa thêm câu sang FAST mà không sửa graph.

## 7. Hạn chế của thực nghiệm

- Thăm dò: nhãn do AI, không blind, không người chấm; 150 câu test đã dùng ở #349, nên không phải đánh giá held-out. Chưa phải R7 chính thức.
- Corpus nhỏ: 5 tài liệu giả định, 39 đoạn.
- Đo trên CPU với BGE-M3 và BGE-reranker-v2-m3 offline, khác cấu hình production (embedding Vietnamese_Embedding và reranker qua FPT). Không ghép số giữa hai môi trường.
- Chỉ đo truy xuất, không đo chất lượng câu trả lời. Độ trễ không gồm nạp model, sinh câu trả lời hay mạng.
- Chưa có review độc lập ADP-06 cho lượt đo này. Tính năng đang tắt, chưa chạy với người dùng thật.
- Ảnh giao diện StudyMap thật cho FAST/QUALITY chưa chụp; hiện chỉ có bằng chứng graph với provider giả ([#359](https://github.com/levuanh2/memvid_baocaototnghiep/pull/359)).

## 8. Lời thuyết trình (30–45 giây)

> "Trước đây mọi câu hỏi đều đi qua reranker, nên câu đơn giản cũng phải chờ như câu phức tạp. Em thêm vào đồ thị LangGraph một bước tự chọn đường truy xuất cho từng câu: câu tra cứu đơn giản đi đường FAST, bỏ reranker; câu cần so sánh, giải thích đi đường QUALITY, có reranker. Trên 150 câu thử nghiệm, Adaptive giữ nguyên Recall@6 90,19% và MRR 0,929 như khi luôn rerank, nhưng gọi reranker ít hơn 20%. Tốc độ mới nhanh hơn khoảng 5% vì luật hiện tại còn thận trọng. Đây là thực nghiệm thăm dò với nhãn AI; bước tiếp theo là đánh giá trên tập độc lập có người chấm."

## 9. Năm câu hỏi phản biện

1. **Adaptive chỉ nhanh hơn 4,6%, có đáng không?**
   Lượt này cho thấy bỏ được 20% lượt rerank mà không mất Recall hay MRR. Mức tăng tốc nhỏ vì luật v1 chỉ đưa 20% câu sang FAST. Lợi ích chính là giảm lượt gọi reranker; tăng tốc sẽ lớn hơn nếu sau này chỉnh luật trên tập dev mới.
2. **Router có học từ dữ liệu test không?**
   Không. Luật là quy tắc tất định dựa trên nội dung câu hỏi, khóa SHA trước khi đo. Không dùng nhãn đúng hay kết quả test. Tuy nhiên tập test đã được xem ở #349, nên kết quả được ghi là thăm dò.
3. **Nếu router chọn sai thì sao?**
   Chọn nhầm sang FAST chỉ mất bước rerank, câu vẫn được truy xuất từ cùng pool. Khi không chắc, router chọn QUALITY. Trong lượt này nDCG@6 chỉ giảm 0,0025.
4. **Reranker lỗi hay cache trả kết quả thì có bị tính là FAST không?**
   Không. Trace ghi riêng route đã chọn và điều thực sự xảy ra (`outcome`, `fallback_reason`). Benchmark giữ đủ 150 câu trong mẫu số, không answer cache, ba cấu hình đo độc lập.
5. **Số liệu này có áp dụng cho production không?**
   Chưa. Production dùng embedding và reranker khác (qua FPT), corpus thật lớn hơn, và tính năng vẫn tắt. Kết quả chỉ chứng minh cơ chế và xu hướng trong điều kiện offline có kiểm soát.

## 10. Hình minh chứng

| Hình | Trạng thái | Link |
|---|---|---|
| 01_FAST_QUERY, 02_FAST_TRACE, 03_QUALITY_QUERY, 04_QUALITY_TRACE | Ảnh giao diện StudyMap thật **chưa chụp**. Có bằng chứng graph với provider giả, ghi rõ không phải ảnh sản phẩm | [#359](https://github.com/levuanh2/memvid_baocaototnghiep/pull/359) |
| 05_ADAPTIVE_ARCHITECTURE.svg | Có | [defense_evidence/05_ADAPTIVE_ARCHITECTURE.svg](defense_evidence/05_ADAPTIVE_ARCHITECTURE.svg) |
| 06_RECALL_COMPARISON, 07_LATENCY_COMPARISON, 08_ROUTING_DISTRIBUTION | Chờ DOT Le Le dựng từ CSV ở commit `f58af23e` (ADP-04) | — |
