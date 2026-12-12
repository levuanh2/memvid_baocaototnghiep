# Bài giảng Cấu trúc dữ liệu và giải thuật - Chương 4: Bảng băm

Ghi chú nguồn: Đây là tài liệu tổng hợp (synthetic) do AI soạn để đánh giá hệ thống hỏi đáp, dùng cho học phần Cấu trúc dữ liệu và giải thuật của Học viện Công nghệ Sông Hàn (giả định).

## 1. Khái niệm bảng băm

Bảng băm là cấu trúc dữ liệu lưu các cặp khóa và giá trị, dùng hàm băm để ánh xạ mỗi khóa tới một chỉ số trong mảng.

Hàm băm tốt cần tính nhanh và phân bố các khóa đều trên các ô của bảng.

Một hàm băm đơn giản cho khóa nguyên là h(k) = k mod m, trong đó m là số ô của bảng và thường được chọn là số nguyên tố.

## 2. Va chạm

Va chạm xảy ra khi hai khóa khác nhau được hàm băm ánh xạ vào cùng một ô.

Có hai nhóm kỹ thuật chính để xử lý va chạm: nối chuỗi và địa chỉ mở.

## 3. Nối chuỗi

Trong kỹ thuật nối chuỗi, mỗi ô của bảng trỏ tới một danh sách liên kết chứa mọi khóa có cùng giá trị băm.

Nối chuỗi vẫn hoạt động khi số khóa lớn hơn số ô, nhưng các danh sách dài làm thao tác tìm kiếm chậm đi.

## 4. Địa chỉ mở

Trong kỹ thuật địa chỉ mở, mọi khóa được lưu trực tiếp trong mảng; khi ô bị chiếm, thuật toán dò tìm ô trống tiếp theo theo một dãy dò.

Dò tuyến tính thử lần lượt các ô h(k), h(k)+1, h(k)+2 theo modulo m.

Dò tuyến tính dễ tạo hiện tượng gom cụm sơ cấp, khi các ô đã chiếm nối thành từng đoạn dài làm tăng số lần dò.

Dò bậc hai dùng các bước nhảy 1, 4, 9 để giảm gom cụm sơ cấp; băm kép dùng hàm băm thứ hai để tính bước nhảy.

Khi xóa khóa trong bảng địa chỉ mở, ô bị xóa được đánh dấu là đã xóa thay vì để trống, để không làm đứt dãy dò của các khóa khác.

## 5. Hệ số tải và băm lại

Hệ số tải được tính bằng α = n/m, trong đó n là số khóa đang lưu và m là số ô.

Trong học phần này, khi hệ số tải vượt quá 0,75, bảng được tăng kích thước lên khoảng gấp đôi và mọi khóa được băm lại.

Phải băm lại toàn bộ khóa vì giá trị k mod m thay đổi khi m thay đổi.

## 6. Độ phức tạp

| Thao tác | Trung bình | Xấu nhất |
|---|---|---|
| Tìm kiếm | O(1) | O(n) |
| Chèn | O(1) | O(n) |
| Xóa | O(1) | O(n) |

Trường hợp xấu nhất O(n) xảy ra khi phần lớn các khóa rơi vào cùng một ô hoặc cùng một cụm.

## 7. Ví dụ minh họa

Cho bảng có m = 11 ô, hàm băm h(k) = k mod 11 và lần lượt chèn các khóa 22, 1, 13, 11, 24, 33.

Với nối chuỗi, ô 0 chứa chuỗi 22, 11, 33; ô 1 chứa 1; ô 2 chứa 13, 24.

Với dò tuyến tính, các khóa được đặt như sau: 22 ở ô 0, 1 ở ô 1, 13 ở ô 2, 11 ở ô 3, 24 ở ô 4 và 33 ở ô 5.

Quy trình chèn một khóa bằng dò tuyến tính gồm ba bước: tính chỉ số h(k), nếu ô đang bị chiếm thì tăng chỉ số thêm 1 theo modulo m, lặp lại cho đến khi gặp ô trống rồi đặt khóa vào ô đó.

## 8. Tài liệu học tập

Giáo trình chính của chương là cuốn Cấu trúc dữ liệu và giải thuật, mã xếp giá 005.73 SH-CTDL tại Thư viện Trung tâm.

Sinh viên được mượn giáo trình này tối đa 7 ngày.

## 9. Đánh giá học phần

Điểm học phần gồm bài thực hành 30%, kiểm tra giữa kỳ 20% và thi cuối kỳ 50%.

Bài thực hành số 4 về bảng băm được nộp trên hệ thống chấm tự động SHcode trước 23h59 ngày thứ Chủ nhật của tuần thứ 9.
