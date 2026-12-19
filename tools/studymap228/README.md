# StudyMap 228 · Bàn giao cho Dot Le Le

**TASK** Nối bản duyệt có AI hỗ trợ với runner trong BE/evaluation trên nhánh integ/modular-rag. Giữ luồng tự chấm độc lập hiện có.

**OWNER** Dot Le Le được đề nghị tiếp nhận. Hãy xác nhận trên PR trước khi làm tiếp.

**FILES** Công cụ prepare.py tách giao diện và dữ liệu tại máy người chấm. Bản HTML đầu vào chỉ có giao diện và bộ câu hỏi nhúng. Kết quả người dùng nằm trong bộ nhớ trình duyệt và bản “Sao lưu JSON”. Không thể lấy tiến độ chấm từ HTML.

Từ thư mục này, chạy Python 3.11 với file StudyMap_228_import.html gốc và đường dẫn mới ngoài Git.

```sh
python prepare.py --private-local-confirmed /private/StudyMap_228_import.html /private/SM228-new
```

Đầu ra gồm mẫu StudyMap_228_import.html.in đã bỏ dữ liệu nhúng và packet.json cho gói StudyMap_R7_E0_E7. File packet vẫn chứa câu hỏi riêng. Giữ nguyên trình duyệt và đường dẫn đang chấm, sao lưu JSON trước khi chuyển bản. Mẫu .in không mở trực tiếp.

**DO NOT TOUCH** Không đẩy dữ liệu, nhãn, trace hoặc khóa cá nhân lên Git. Không sửa điều kiện freeze_dataset, tạo khóa lùi ngày, gán nhãn AI thành nhãn người hoặc đưa dữ liệu vào production.

**ACCEPTANCE CRITERIA**

1. Hỗ trợ riêng StudyMap-228-assisted-v1 với blind=false. origin là đề xuất AI. Chỉ nhận final có done=true, skip=false, đúng reviewer_id và review_mode=human_review_of_ai. Không dùng origin làm lượt tự chấm. Kiểm tra ID, nguồn, split, digest, trích dẫn UTF-16, quyết định, lý do và khóa từng tập. Giữ reject trong kiểm toán.
2. Giao diện gốc cho mở Test khi có origin. Chặn đường này cho phiên mới, kể cả khôi phục. Với phiên đã xem Test trước khi khóa, ghi nhận nghiên cứu thăm dò và không tuyên bố mù. Tách chế độ này khỏi profile hai lượt.
3. Kiểm tra dữ liệu giả trước, sau đó smoke test với mô hình cục bộ. Chỉ chạy Dev khi có JSON hợp lệ và thống nhất phạm vi truy xuất độc lập với bằng chứng. Không dùng nhãn để chọn tài liệu. Ghi rõ điều kiện còn thiếu của R7 chính thức.
4. Khi đủ điều kiện, chốt cấu hình sau 78 Dev và trước 150 Test. Báo mẫu số, Recall@6, MRR, nDCG@6, độ trễ, số lần NLI loại đoạn, CRAG viết lại và Memory Tree fallback. Chỉ dùng run SUCCESS đã kiểm tra phiên bản metric. E7 trước người duyệt phải ghi PRE_REVIEW. Không suy ra hiệu quả riêng LangChain hay LangGraph từ E0–E7.
5. Phản hồi tại PR với commit, kiểm thử, trạng thái và điểm còn vướng. Không công bố số liệu giả lập.

### Trước khi tách dữ liệu

Tạo sẵn thư mục cha riêng trên ổ cục bộ, ngoài Git. Trên Windows dùng
Properties → Security → Advanced và icacls để kiểm tra cả quyền kế thừa.
Chỉ xác nhận --private-local-confirmed khi tài khoản của bạn và quản trị
hệ thống tin cậy có quyền, thư mục không chia sẻ, không do tổ chức quản lý,
không đồng bộ hay sao lưu lên mạng. Nếu chưa rõ thì dừng. Python 3.11
trên Windows không bảo đảm ACL bằng mode 0700. Công cụ chỉ phát hiện
một số đường dẫn đồng bộ, không xác minh được mọi ACL hay ổ mạng ánh xạ.
Linux yêu cầu thư mục cha của chính bạn với quyền 0700 và renameat2.
Hai tệp được ghi vào cùng thư mục tạm rồi đổi tên một lần, không ghi đè.
Nếu máy dừng đột ngột, giữ riêng mọi thư mục .sm228- còn sót, chỉ dùng
thư mục đích hoàn chỉnh và không sửa HTML gốc hoặc bản sao lưu JSON.

### Adapter ngoại tuyến cho StudyMap-228-assisted-v1

Chạy từ thư mục này trên Linux với PYTHONPATH=../../BE python -B -m unittest
hoặc trên PowerShell với $env:PYTHONPATH='../../BE' rồi python -B -m unittest.
Chỉ dùng dữ liệu tổng hợp. test_assisted.py mô tả hợp đồng đã chuẩn hóa,
chưa phải bộ đọc trực tiếp bản sao lưu của trình duyệt.

- Gọi assisted.load_candidates cho cả mở và khôi phục trước khi đọc nội dung.
  Truyền toàn bộ ID được tham chiếu và hàm đọc một ID. Không tin split, origin,
  trạng thái khóa hay lịch sử do bản sao lưu tự khai. Không ghi localStorage.
  Lịch sử mặc định unknown, giữ exposed nếu từng xem trước khóa. Khóa mới
  không thay đổi lịch sử. Chưa kết nối vào giao diện HTML hiện hành.
- assisted.review nhận một split đầy đủ và các đầu vào tin cậy tách biệt.
  Bên gọi phải xác thực biên nhận, danh tính, thời gian, khóa cấu hình Dev,
  digest gói, nguồn và scope độc lập trước khi truyền vào. verified chỉ là
  trường tự khai bị từ chối trong batch, receipt và freeze. Không có biên
  nhận thực đã xác thực thì dừng.
  digest dùng SHA-256 JSON UTF-8 sắp khóa, không khoảng trắng ngoài chuỗi.
- Manifest chỉ chứa metadata, origin_digest và scope chốt trước khi xem nhãn.
  documents chỉ chứa nguồn cùng split, đơn vị nguồn đúng văn bản đã duyệt,
  canonical record và chunk đã căn chỉnh chính xác. Khoảng UTF-16 tính từ 0,
  không gồm điểm cuối, trong một đơn vị nguồn. Không tìm gần đúng.
  Chỉ dùng retrieval_scope để lấy tài liệu. Giữ riêng accepted, excluded
  và biên nhận để kiểm toán. Không ghi nội dung hoặc digest vào log.
  Adapter chỉ hỗ trợ câu trả lời có bằng chứng, không tạo nhãn, khóa hoặc giờ.
  Chưa tích hợp runner hay xác minh schema thật. Không dùng cho R7 chính thức.

### Xác thực bắt buộc trước khi mở hoặc duyệt

Ứng dụng tin cậy cấp hàm verifier(payload: bytes) -> bool độc lập với
bản sao lưu. Chỉ nhận đúng True. Thiếu hàm, lỗi hoặc kết quả khác đều
chặn. Chưa có bộ xác thực thật từ bên giữ biên nhận. Hàm synthetic_only
trong kiểm thử chỉ dành cho dữ liệu giả. Không dùng nó ở ứng dụng.

Payload là JSON UTF-8 với sort_keys=True, ensure_ascii=False,
separators=(',', ':') và allow_nan=False. Bên giữ biên nhận phải kiểm tra
toàn bộ yêu cầu với sổ gốc độc lập và từ chối khi thiếu bằng chứng.

- Chung gồm profile, operation, manifest (digest), dataset_digest, history
  và freeze. Đối chiếu nguồn dữ liệu gốc, scope đã duyệt, người duyệt,
  bằng chứng tiếp xúc và thời gian thật. Không nhận lịch sử thấp hơn mức
  đã ghi nhận. Không lấy danh tính hoặc hàm xác thực từ bản sao lưu.
- admit có candidates là danh sách cặp ID và split theo thứ tự mở.
  Kiểm tra từng cặp với manifest gốc, kể cả khi khôi phục. Truyền
  dataset_digest từ nguồn đã xác thực vào load_candidates.
- review có split, batch và documents (hai digest), reviewer và toàn bộ
  receipt. Kiểm tra đúng phiên, tập, hash, thời điểm khóa scope, khóa tập
  và quyết định người duyệt. Chỉ chấp nhận một bản đã khóa bất biến.
- Với Test, đối chiếu freeze với cấu hình và digest đã chốt, dev_receipt
  gốc cho đủ 78 Dev, manifest, dataset_digest, dev_locked và frozen_at
  theo thứ tự thực. Từ chối cấu hình thay đổi, khóa hồi tố, biên nhận
  hết hiệu lực hoặc khác phiên. Không dùng nhật ký do bản sao lưu tự khai.

prepare() cũng yêu cầu private_local_confirmed=True. Kiểm tra ACL thực tế
và đồng bộ trên máy Windows vẫn cần người dùng thực hiện tại máy.
