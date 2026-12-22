# Tóm tắt cho PPT · Adaptive Modular RAG (FAST/QUALITY)

Nguồn số liệu duy nhất: [`adaptive_benchmark.csv`](https://github.com/levuanh2/memvid_baocaototnghiep/blob/f58af23e5ca6e10191238450a29c89df755bc587/tools/studymap_ai150/adaptive-e2e3-v1/adaptive_benchmark.csv) tại commit `f58af23e5ca6e10191238450a29c89df755bc587` (ADP-03, Dot Business). SHA-256 CSV `d23c2b55e34aee7723deb002aec8b3f8266a1f338aa2b84fe90507b8be32e1b4`, [manifest](https://github.com/levuanh2/memvid_baocaototnghiep/blob/f58af23e5ca6e10191238450a29c89df755bc587/tools/studymap_ai150/adaptive-e2e3-v1/benchmark_manifest.json). Router: [#357](https://github.com/levuanh2/memvid_baocaototnghiep/pull/357), policy `adaptive-e2e3-v1`. Cách đọc thời gian và số truy vấn qua rerank theo [đính chính LATENCY-ERRATUM-v1](https://github.com/levuanh2/memvid_baocaototnghiep/blob/3dd21811db54a3171fb15376395c340fda7f3eef/tools/studymap_ai150/adaptive-e2e3-v1/LATENCY-ERRATUM-v1.md).

**Trạng thái:** thực nghiệm thăm dò. Nhãn AI, không blind, 0 người duyệt; 150 câu test đã dùng ở #349. Không phải R7 chính thức. Personal Dot đã review độc lập phần tổng hợp và SHA ([ADP-06](https://github.com/levuanh2/memvid_baocaototnghiep/pull/349#pullrequestreview-6436679598), [đính chính](https://github.com/levuanh2/memvid_baocaototnghiep/pull/349#pullrequestreview-6437010322)); đây là review tĩnh, không phải chạy lại model. Cờ tắt mặc định, chưa bật production.

## 1. Vấn đề của RAG ban đầu

Mỗi câu hỏi đi cùng một pipeline cố định, nên chỉ có hai lựa chọn:

- **Luôn rerank (E3):** truy xuất tốt nhất trong ba cấu hình nhưng chậm. Thời gian trôi qua mỗi truy vấn trên CPU: trung vị 5,85 s, p95 20,44 s, và mọi truy vấn đều đi qua bước rerank.
- **Không rerank (E2):** nhanh (trung vị 98,8 ms) nhưng Recall@6 thấp hơn 1,5 điểm và MRR thấp hơn 0,055.

Câu tra cứu đơn giản (định nghĩa, số liệu) không cần trả giá như câu so sánh hay giải thích.

## 2. Vì sao LangChain, LangGraph và Modular RAG

- **LangGraph:** pipeline hỏi đáp là một đồ thị `StateGraph` có node rõ ràng (CheckSources, CacheLookup, RetrieveFAISS, RerankDocuments, ContextBuilder, GenerateAnswer, Finalize). Thêm một node chọn profile mà không viết lại pipeline. State đi theo từng request, nên quyết định không ảnh hưởng request khác.
- **LangChain:** chuẩn hóa tài liệu, retriever và tích hợp ensemble BM25 + dense.
- **Modular RAG:** retriever, reranker, kiểm chứng bằng chứng và sinh câu trả lời là các module thay được. Adaptive chỉ bật hoặc tắt module reranker theo từng câu, giữ nguyên phần còn lại.

## 3. Cơ chế tự chọn FAST/QUALITY

Node `SelectRetrievalProfile` chạy sau kiểm tra quyền truy cập và trước mọi cache, truy xuất hay gọi model. Luật quyết định dựa trên nội dung câu hỏi, qua bộ phân tích tiếng Việt của #313. Khi chạy trong app, `query_graph.py` truyền thêm số tài liệu trong phạm vi được phép; số này được ghi vào trace nhưng luật v1 không dùng để quyết định. Trong benchmark, số này để `None`. Không dùng nhãn đúng, đáp án hay kết quả test.

- **FAST (E2):** câu định nghĩa, sự kiện, số liệu, công thức trong một ý.
- **QUALITY (E3):** so sánh, giải thích, tóm tắt, nhiều ý, nhiều tài liệu, mơ hồ, follow-up chưa rõ. Không chắc thì chọn QUALITY.
- Hai profile dùng **cùng** candidate pool và cùng top-k; FAST chỉ bỏ bước gọi reranker.
- Mỗi request có trace an toàn: route, lý do, reranker có chạy không, fallback, cache, độ trễ. Cache hit hay lỗi reranker không bao giờ bị đếm là FAST.

## 4. Bảng so sánh (123 câu đủ điều kiện chấm truy xuất / 150 câu đã chạy, CPU, cùng phiên)

| Cấu hình | Recall@6 | Precision@6 | MRR | nDCG@6 | Hit@6 | p50 | p95 | Truy vấn qua rerank |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Fixed E2 | 88,67% | 24,93% | 0,8740 | 0,8401 | 95,93% | 98,8 ms | 342 ms | 0/150 |
| Fixed E3 | 90,19% | 26,42% | 0,9289 | 0,8892 | 98,37% | 5,850 s | 20,44 s | 150/150 |
| **Adaptive** | **90,19%** | **26,42%** | **0,9289** | 0,8867 | **98,37%** | 5,583 s | 19,69 s | **120/150** |

Adaptive định tuyến 30 câu FAST và 120 câu QUALITY. Cả 150 câu chạy xong ở mọi cấu hình, không lỗi, không câu rỗng. p50/p95 là thời gian trôi qua của mỗi cấu hình trên CPU, 150 truy vấn, tính riêng cho từng cấu hình; không gồm nạp model/tạo index, không có lượt làm nóng reranker riêng, không phải độ trễ đầu cuối. Cột cuối đếm số truy vấn đi qua bước rerank, không phải số lần gọi mạng hay số batch của model.

## 5. Đánh đổi chất lượng và tốc độ

- So với E3: Recall@6, Precision@6, MRR và Hit@6 tổng **bằng nhau**; nDCG@6 thấp hơn **0,0025**. Vì thứ hạng của 120 câu QUALITY trùng E3, chênh lệch nDCG đến từ kết quả top-6 của nhóm FAST; số tổng hợp chưa phân biệt được do đổi đoạn, đổi vị trí hay cả hai. Không suy ra hai cấu hình có chất lượng tương đương nói chung.
- Ít hơn **20%** số truy vấn đi qua bước rerank (120 so với 150). p50 của Adaptive thấp hơn p50 của E3 là 267 ms (4,6%), p95 thấp hơn 750 ms (3,7%); đây là hiệu của phân vị từng cấu hình, không phải phân vị của chênh lệch từng câu.
- So với E2: Recall@6 cao hơn 1,5 điểm, MRR cao hơn 0,055, nDCG@6 cao hơn 0,047, đổi lại chậm hơn nhiều.
- Policy v1 thận trọng: chỉ 30/150 câu sang FAST. Mức giảm p50/p95 đo được nhỏ; lượt này không đo được nếu đưa thêm câu sang FAST thì sản phẩm nhanh hơn bao nhiêu. Kết quả được công bố đúng như đo, không chỉnh policy theo dữ liệu test.

## 6. Vì sao không dùng cố định E3

- Trong lượt này E3 và Adaptive có Recall@6 và MRR tổng bằng nhau, nDCG@6 của Adaptive thấp hơn 0,0025, nhưng E3 đưa **mọi** truy vấn qua bước rerank. Adaptive đưa ít hơn 20% truy vấn qua bước đó.
- Theo lần kiểm tra cấu hình gần nhất, production dùng reranker qua API của nhà cung cấp. Lượt đo offline này dùng reranker BGE trên CPU, nên **không** chứng minh số lần gọi hay chi phí API trong production; nó chỉ cho thấy cơ chế có thể bỏ bước rerank cho một phần câu hỏi.
- Router tách quyết định khỏi pipeline, nên có thể đổi policy sau này (chỉnh trên tập dev mới, đo lại) mà không sửa graph.

## 7. Hạn chế của thực nghiệm

- Thăm dò: nhãn do AI, không blind, không người chấm; 150 câu test đã dùng ở #349, nên không phải đánh giá held-out. Chưa phải R7 chính thức.
- Corpus nhỏ: 5 tài liệu giả định, 39 đoạn.
- Đo trên CPU với BGE-M3 và BGE-reranker-v2-m3 offline, khác cấu hình production (embedding Vietnamese_Embedding và reranker qua FPT). Không ghép số giữa hai môi trường.
- Chỉ đo truy xuất, không đo chất lượng câu trả lời. Độ trễ không gồm nạp model, sinh câu trả lời hay mạng.
- Review ADP-06 là review tĩnh phần tổng hợp và SHA, không chạy lại model hay đọc dữ liệu từng câu. Tính năng đang tắt, chưa chạy với người dùng thật.
- Slide 01 và 03 dùng ảnh lượt 2 (máy CI tạm, tài liệu giả, gate bật, chờ cây tóm tắt dựng xong mới hỏi). Ảnh 03 còn ý thêm không có trong tài liệu, nên chỉ minh họa định tuyến QUALITY, không minh chứng độ chính xác. Lượt 1 giữ làm biên nhận: trước khi chờ, câu FAST bị trả `STALE_EVIDENCE`; sau khi chờ cây tóm tắt dựng xong thì không, theo quan sát trong hai lượt chụp này. Nguyên nhân đang điều tra riêng ở #320.

## 8. Lời thuyết trình (30–45 giây)

> "Trước đây mọi câu hỏi đều đi qua reranker, nên câu đơn giản cũng phải chờ như câu phức tạp. Em thêm vào đồ thị LangGraph một bước tự chọn đường truy xuất cho từng câu: câu tra cứu đơn giản đi đường FAST, bỏ reranker; câu cần so sánh, giải thích đi đường QUALITY, có reranker. Trên 150 câu thử nghiệm, Adaptive có Recall@6 90,19% và MRR 0,929 bằng khi luôn rerank, nDCG thấp hơn rất ít, và có ít hơn 20% câu phải qua bước rerank. Thời gian trung vị giảm khoảng 5% trên CPU. Đây là thực nghiệm thăm dò với nhãn AI; bước tiếp theo là đánh giá trên tập độc lập có người chấm."

## 9. Năm câu hỏi phản biện

1. **Adaptive chỉ nhanh hơn 4,6%, có đáng không?**
   Lượt này cho thấy 20% truy vấn bỏ được bước rerank mà Recall@6 và MRR tổng không đổi, nDCG@6 giảm 0,0025. Mức giảm thời gian đo được nhỏ. Muốn biết đổi luật thì nhanh hơn bao nhiêu phải chỉnh trên tập dev mới và đo lại, lượt này chưa trả lời được.
2. **Router có học từ dữ liệu test không?**
   Không. Luật là quy tắc tất định dựa trên nội dung câu hỏi (benchmark để số tài liệu là `None`), khóa SHA trước khi đo. Không dùng nhãn đúng hay kết quả test. Tuy nhiên tập test đã được xem ở #349, nên kết quả được ghi là thăm dò.
3. **Nếu router chọn sai thì sao?**
   Chọn nhầm sang FAST chỉ mất bước rerank, câu vẫn được truy xuất từ cùng pool. Khi không chắc, router chọn QUALITY. Trong lượt này nDCG@6 chỉ giảm 0,0025.
4. **Reranker lỗi hay cache trả kết quả thì có bị tính là FAST không?**
   Không. Trace ghi riêng route đã chọn và điều thực sự xảy ra (`outcome`, `fallback_reason`). Benchmark giữ đủ 150 câu trong mẫu số, không answer cache, ba cấu hình đo độc lập.
5. **Số liệu này có áp dụng cho production không?**
   Chưa. Production dùng embedding và reranker khác (qua FPT), corpus thật lớn hơn, và tính năng vẫn tắt. Kết quả chỉ chứng minh cơ chế và xu hướng trong điều kiện offline có kiểm soát.

## 10. Hình minh chứng

| Hình | Trạng thái | Link |
|---|---|---|
| 01_FAST_QUERY, 03_QUALITY_QUERY | Giao diện thật, máy CI tạm, tài liệu giả, `RAG_EVIDENCE_GATE=1` (lượt 2). Chú thích: 01 là câu FAST bỏ qua rerank; 03 là câu QUALITY có rerank, chỉ minh họa định tuyến, không minh họa độ chính xác | [01](defense_evidence/r2/01_FAST_QUERY.png), [03](defense_evidence/r2/03_QUALITY_QUERY.png); lượt 1: [01](defense_evidence/01_FAST_QUERY.png), [03](defense_evidence/03_QUALITY_QUERY.png) |
| 02_FAST_TRACE, 04_QUALITY_TRACE | Trang vết của hai request khác, `RAG_EVIDENCE_GATE=0`. Chú thích: dữ liệu giả, số ms không phải độ trễ sản phẩm | [02](defense_evidence/02_FAST_TRACE.png), [04](defense_evidence/04_QUALITY_TRACE.png) |
| 05_ADAPTIVE_ARCHITECTURE.svg | Có | [defense_evidence/05_ADAPTIVE_ARCHITECTURE.svg](defense_evidence/05_ADAPTIVE_ARCHITECTURE.svg) |
| 06_RECALL_COMPARISON, 07_LATENCY_COMPARISON, 08_ROUTING_DISTRIBUTION | DOT Le Le đã dựng từ CSV (ADP-04); chú thích Hình 07 và 08 đã theo đính chính ở `3dd21811` | [06](https://github.com/levuanh2/memvid_baocaototnghiep/blob/3dd21811db54a3171fb15376395c340fda7f3eef/tools/studymap_ai150/adaptive-e2e3-v1/06_recall.svg), [07](https://github.com/levuanh2/memvid_baocaototnghiep/blob/3dd21811db54a3171fb15376395c340fda7f3eef/tools/studymap_ai150/adaptive-e2e3-v1/07_latency.svg), [08](https://github.com/levuanh2/memvid_baocaototnghiep/blob/3dd21811db54a3171fb15376395c340fda7f3eef/tools/studymap_ai150/adaptive-e2e3-v1/08_routing.svg), [báo cáo](https://github.com/levuanh2/memvid_baocaototnghiep/blob/3dd21811db54a3171fb15376395c340fda7f3eef/tools/studymap_ai150/adaptive-e2e3-v1/adaptive_report_vi.md) |
