# RUNBOOK · adaptive-e2e3-v2

Máy cần: Linux x86-64 CPU, Python 3.12, khoảng 6 GB RAM trống, không dùng GPU, không gọi API.

1. Chuẩn bị (ngoài Git, quyền 0700)
   - `StudyMap_228_AI.json` có SHA-256 `c3d0881d12a383bb494c8d7c19f59ba355f386bb0f60a8e3043f728e43981e30`.
   - Thư mục mô hình theo `PINS` của `../neural.py`: `0/` = BAAI/bge-m3 @5617a9f6 (`onnx/model.onnx`,
     `onnx/model.onnx_data`, `onnx/Constant_7_attr__value`, `tokenizer.json`), `1/` = BAAI/bge-reranker-v2-m3
     @953dc6f6 (`config.json`, `model.safetensors`, `tokenizer.json`, `tokenizer_config.json`,
     `special_tokens_map.json`). Tải đúng revision và kiểm SHA-256; runner tự kiểm lại.
   - Một checkout `integ/modular-rag` làm `POLICY_ROOT` (cần `BE/app/domains/retrieval/adaptive_profile.py`,
     `BE/evaluation/round4_shadow.py`, `BE/evaluation/metrics.py`; runner kiểm SHA-256).
   - Môi trường ảo với `requirements.txt` (torch lấy từ index CPU của PyTorch).

2. Kiểm tra nhanh trên dữ liệu bịa với mô hình thật (6 câu, 1 lần lặp, không báo số):

   ```sh
   MODELS=/private/models POLICY_ROOT=/path/to/integ bash smoke.sh
   ```

   Phải in `SMOKE_OK`. Lỗi ở bước này thì báo trên PR, không chạy tiếp.

3. Chạy một lệnh, từ thư mục này:

   ```sh
   INPUT=/private/StudyMap_228_AI.json PRIVATE=/private/run-v2 MODELS=/private/models \
   POLICY_ROOT=/path/to/integ bash run_all.sh
   ```

   Thứ tự: kiểm thử → lượt chất lượng → phân tích, mô phỏng, bootstrap → đo lặp độ trễ
   (150 × 3 × 5 = 2.250 lượt) → phân tích độ trễ → biểu đồ, Excel → manifest → kiểm tra độc lập.
   Bị ngắt thì chạy lại đúng lệnh: hàng đã xong giữ nguyên, khóa trùng làm dừng lượt chạy. Một lần lặp độ trễ
   dang dở của phiên trước bị bỏ (ghi trong `sessions.jsonl`) và chạy lại dưới mã lặp mới, để mỗi lần lặp chỉ
   thuộc một phiên. Khóa chạy gồm SHA-256 mã v2 và v1, pin mô hình, phiên bản thư viện, CPU và số luồng; đổi bất
   kỳ thứ nào thì runner từ chối tiếp tục và cần thư mục `PRIVATE` mới.

   Nếu bước công bố cuối bị ngắt: giữ nguyên thư mục `stage.*` và biên nhận `stage.*.verification.json`, rồi chạy lại
   đúng dòng `RESUME_PUBLISH` mà `run_all.sh` đã in (cùng biên nhận, cùng stage), sau đó
   `python release.py --check .` phải in `PUBLICATION_COMPLETE`. Không chạy lại cả `run_all.sh` cho việc này: lần chạy mới
   tạo stage mới và biên nhận mới, còn tệp đã chép từ lần trước sẽ bị từ chối nếu khác hash.

4. Luồng CPU: mặc định như v1 (ONNX Runtime 6, torch 6, FAISS 1). Trên máy ít nhân hơn có thể đặt
   `ORT_THREADS`, `TORCH_THREADS`; giá trị dùng thật được ghi vào `environment.json` và mục
   `differences_from_v1` của manifest. Không chạy benchmark khác cùng lúc.

5. Không đưa lên Git: thư mục `PRIVATE`, tệp đầu vào, trọng số, log có nội dung câu hỏi.
   `verify_results.py --input` quét `results/` để chắc không có câu hỏi hay đoạn văn bản tài liệu.
