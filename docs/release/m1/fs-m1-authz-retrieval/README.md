# Báo cáo thử truy xuất thật có phân quyền, StudyMap (18/12/2026)

## Kết luận
Trên index thật (model all-MiniLM-L6-v2, FAISS thật, Postgres thật), mọi ca phân quyền đều đạt trong 2 lượt chạy độc lập (real1, real2). Chỉ một kiểm tra chưa đạt: upload không lên trạng thái sẵn sàng, vì bước dựng cây nhớ cần model sinh mà máy thử không có. Anh chọn giữ kết quả như vậy (18/12, 12:45).

## Phạm vi
- Repo levuanh2/memvid_baocaototnghiep, mã tại fd8ee088. BE/app, BE/shared và BE/requirements.txt giống hệt integ/modular-rag 1693e663 và 27f74248.
- Việc này nằm ở hàng FS-M1 trong TASK-QUEUE (Master SPEC, d1d5fcac), giao cho Claude Duet trên #330, không phải việc của Dot Business.
- Chạy trên máy thử riêng, trong một namespace mạng chỉ có loopback, HF offline. Không đụng production, không push, không comment GitHub. Dữ liệu và người dùng đều là giả.
- Theo D5: model miễn phí chạy local, 0 chi phí API, không thuê GPU, không dùng EC2 production.

## Cách chạy
Mỗi lượt dựng Postgres 16 mới, chạy migration alembic head, rồi chạy gunicorn app.main:app với AUTH_PROTECT_APP_APIS=true. Hai người dùng giả đăng ký qua /auth/register, mỗi người upload 1 file .txt. Một tiến trình kiểm tra riêng đọc trực tiếp document_chunks, index.json và FAISS để đối chiếu với kết quả từ API.

## Kết quả (real1 và real2 giống nhau)
| Ca | Nội dung | Kết quả |
|---|---|---|
| c1 | Chủ tìm trong tài liệu của mình | Đạt: trả đúng đoạn đã kiểm độc lập trong DB |
| c2 | Chủ tìm toàn cục | Đạt: chỉ ra tài liệu của mình |
| c3 | Chủ tìm cụm từ của người khác | Đạt: không ra tài liệu người khác |
| c3b | Người kia tìm toàn cục | Đạt: chỉ ra tài liệu của họ |
| c4 | Tìm trong tài liệu của người khác | Đạt: 404 |
| c5 | Ẩn danh, cả hai route | Đạt: 401 |
| c5b | Token sai, cả hai route | Đạt: 401 |
| c6 | Tài liệu công khai | Không áp dụng: code chưa có khái niệm công khai (SEC-04 mới là thiết kế) |
| c7 | Riêng nhánh vector, lọc theo tài liệu | Đạt: lọc D1 ra D1, lọc D2 không ra D1 |
| c8 | Xoá rồi tìm lại | Đạt: xoá 200, sau đó không còn D1 |

Kiểm tra index: embeddings thật 384 chiều, FAISS ntotal 2, mỗi tài liệu 1 đoạn có embedding_id trong index.json.

Lượt đối chứng ctl4 (SKIP_MODEL_LOAD=1, không model) cho kết quả trượt ở mọi ca cần tìm ra, như dự kiến. Điều đó cho thấy bộ thử phát hiện được index rỗng.

## Điểm cần lưu ý
1. Upload kết thúc ở trạng thái lỗi: EmbedAndIndex xong, rồi BuildMemoryTree gọi model sinh và lỗi, vì không có Ollama. ErrorHandler đặt tài liệu thành failed.
2. Tài liệu failed vẫn tìm thấy được bởi chủ của nó, vì lookup_by_embedding_ids chỉ loại status 'deleted'. Đây là trạng thái và kết quả tìm không khớp nhau, không phải lộ quyền. Nên quyết định có loại tài liệu failed khỏi kết quả tìm hay không.

## Giới hạn
- Chạy từ mã nguồn, không phải bản phát hành hay image.
- MiniLM không phải model production.
- Tìm kiếm là hybrid, nên một kết quả qua route chưa chứng minh riêng nhánh vector; nhánh vector được thử riêng ở c7.
- Lọc theo chủ diễn ra sau bước truy xuất.
- Chưa thử khi tắt auth. Chỉ 1 tiến trình, mỗi tài liệu 1 đoạn.

## File đi kèm
harness/: các script (run.sh, client.py, verify.py, evaluate.py, mkcfg.py, lo_up.py). evidence/: verdict, verify, client và delete của real1, real2, verdict và verify của ctl4, cùng pip freeze của môi trường thử. Các đường dẫn /home/user/w/... trong script là của máy thử. Không file nào chứa token hay mật khẩu thật.
