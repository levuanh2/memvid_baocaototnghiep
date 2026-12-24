# StudyMap AI · Thử nghiệm truy xuất ngoại tuyến


> Checkpoint E0–E2: bộ chạy truy xuất thăm dò riêng, không tương đương runner production/R7. E0 giữ công thức BM25 độc lập, E2 dùng RRF của bộ chạy này. E3–E7 chưa có số công bố tại checkpoint. Không dùng các nhánh mở rộng như kết quả đã nghiệm thu.

Hồ sơ độc lập trên integration 261cae80113f46e0c5419900fea1bb750e8bcf50.
AI-labelled exploratory, human_reviewer_count=0, blind=false.
Không dùng cho R7 chính thức hoặc nhập vào luồng duyệt của con người.

Dùng Python 3.12 trên CPU, thư mục riêng ngoài Git với quyền 0700.
Không đưa thư mục chạy, tệp đầu vào, model hoặc log lên Git. Tạo thư mục
đầu ra mới cho mỗi phiên. Dùng đúng StudyMap_228_AI.json có SHA-256
khớp INPUT. Gói ZIP chỉ để so sánh độc lập. Không thực thi mã trong ZIP.

Từ gốc repo, đặt PYTHONPATH=BE, STUDYMAP_MODELS trỏ tới thư mục trọng số
đã kiểm độc lập, HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1,
HF_HUB_DISABLE_TELEMETRY=1 và TOKENIZERS_PARALLELISM=false.
Dùng numpy 1.26.4, faiss-cpu 1.10.0, onnxruntime 1.21.0, torch 2.7.1+cpu,
transformers 4.52.4, tokenizers 0.21.4, safetensors 0.5.3 và matplotlib.
Tải trước các tệp được liệt kê trong PINS của neural.py từ đúng repo
Hugging Face và commit trong REVISIONS. Mỗi khóa có dạng số thư mục
và đường dẫn tương đối trên repo. Không dùng mã tùy chỉnh hoặc pickle.
Không cần trọng số để chạy E0.

~~~sh
umask 077
mkdir "$PRIVATE/run"
export PYTHONPATH=BE
tool=tools/studymap_ai150
python -B -m unittest discover -s "$tool"
python -B "$tool/benchmark.py" "$PRIVATE/StudyMap_228_AI.json" "$PRIVATE/run" E0
# Chạy lại cùng lệnh lần lượt cho E1, E2, E3, E4 khi đã có phụ thuộc.
python -B "$tool/report.py" "$PRIVATE/StudyMap_228_AI.json" "$PRIVATE/run" "$PRIVATE/aggregates"
~~~

Chỉ kiểm tra và xuất bản tệp tổng hợp đã rà soát. Các tệp .part chứa
kết quả riêng theo câu để tiếp tục nếu gián đoạn. Chỉ tiếp tục cùng phiên
khi còn tin cậy toàn bộ thư mục. Không dùng dữ liệu không rõ nguồn.

### Ràng buộc checkpoint riêng (v2)

Dùng thư mục chạy **mới** khi chuyển từ checkpoint v1. Kết quả tổng hợp
cũ không chứa pool và không phải trạng thái để resume; các hàng `.part`
cũ không được nhập. Công cụ v2 khóa digest đầu vào, mã nguồn, phiên bản
runtime và pin model. E2–E4 còn khóa SHA-256 tệp predecessor đã kiểm
toàn bộ dòng và digest của các pool theo đúng thứ tự. Khi dùng lại hàng
nó kiểm khóa, dạng dữ liệu, số đoạn, thứ hạng và tính lại metric từ
qrels cố định; hàng cũ, lỗi hoặc từ pool khác làm dừng lượt chạy. Đây
là biện pháp chống dùng nhầm checkpoint trong thư mục riêng đáng tin,
không phải chữ ký hoặc chứng thực độc lập. Chỉ công bố số liệu tổng
hợp; receipt từng lượt, rank/pool và hàng `.part` giữ ngoài Git.


Cùng 150 câu, 39 đoạn, năm nguồn Test. Scope không lọc theo primary
hoặc bằng chứng. Nhãn đoạn dựa trên giao ký tự khác khoảng trắng,
không phải qrels chấm trực tiếp. BM25 theo công thức của gói đối chiếu.
E1 dùng embedding câu BGE-M3 chuẩn hóa L2 và FAISS IndexFlatIP.
E2 dùng RRF đều trọng số, hằng số 60, tối đa 20 ứng viên mỗi nhánh.
E3 xếp lại chính pool E2. E4 dùng ProductionEvaluationAdapter.nli_filter
với bộ dự đoán cục bộ, tối đa ba cặp hai chiều, ngưỡng 0,6. Không gắn
nhãn tên nguồn vào model. Dùng evaluation.metrics.retrieval_metrics
v2 và K=6. Đây là bộ chạy riêng cho truy xuất, không suy ra kết quả
sinh câu trả lời. Độ trễ tích lũy các bước thực đo cho từng câu.

### Mở rộng E5–E7

Chỉ sau khi E0–E4 đã đủ. Chạy extended.py với cùng hai đường dẫn và
lần lượt E5, E6, E7. Không dùng benchmark.py cho ba nhánh này.
Đặt LLAMA_COMPLETION trỏ tới llama-completion của ggml-org/llama.cpp
b13526 Ubuntu x64 CPU. SHA-256 gói chính thức là
517848f4ca9a4cee721bbfda48c410cc899716a2832d7dfb4edb7f57fdddde96.
Dùng hai phần qwen2.5-7b-instruct-q4_k_m-0000{1,2}-of-00002.gguf từ
repo và revision trong extended.QWEN, đặt dưới STUDYMAP_MODELS.
Không bật máy chủ hoặc gửi yêu cầu bên ngoài. Tắt mọi log có nội dung.

policies.py chỉ nạp các hàm đã chọn từ mã BE khớp digest. Không gọi
backend hoặc kho dữ liệu production. E5 dùng grade_documents và prompt
_SYS của dự án, tối đa hai lần viết lại. E6 dựng cây riêng document/section
trong bộ nhớ từ văn bản nguồn với tóm tắt cục bộ. Dùng find_memory_candidates,
IndexFlatL2 và chính sách chưa hiệu chỉnh. Không đo bước sinh câu trả lời.
E7 lưu hàng chờ bằng chứng trước duyệt trong thư mục riêng, kế thừa
xếp hạng E6. Không thực hiện thao tác người duyệt hoặc đo hiệu quả HITL.
