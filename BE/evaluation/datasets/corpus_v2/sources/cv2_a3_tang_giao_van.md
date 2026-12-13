# Bài giảng Mạng máy tính - Chương 3: Tầng giao vận (TCP và UDP)

Ghi chú nguồn: Đây là tài liệu tổng hợp (synthetic) do AI soạn để đánh giá hệ thống hỏi đáp, dùng cho học phần Mạng máy tính của Khoa Công nghệ Thông tin, Trường Đại học Hòa Lâm (giả định).

## 1. Vai trò của tầng giao vận

Tầng giao vận cung cấp kênh truyền logic giữa các tiến trình chạy trên hai máy khác nhau, trong khi tầng mạng chỉ chuyển gói tin giữa các máy.

Hai giao thức giao vận phổ biến nhất trên Internet là TCP và UDP.

## 2. Cổng và ghép kênh

Số hiệu cổng là một số nguyên 16 bit, có giá trị từ 0 đến 65535.

Các cổng từ 0 đến 1023 được gọi là cổng thông dụng và thường dành cho các dịch vụ chuẩn.

Ghép kênh là việc gom dữ liệu từ nhiều socket ở máy gửi; phân kênh là việc chuyển đoạn dữ liệu nhận được đến đúng socket dựa trên số hiệu cổng.

Một số ví dụ: DNS dùng UDP cổng 53, HTTP dùng TCP cổng 80, HTTPS dùng TCP cổng 443 và SSH dùng TCP cổng 22.

## 3. Giao thức UDP

UDP là giao thức không hướng kết nối, không bảo đảm thứ tự và không truyền lại gói bị mất.

Phần đầu UDP chỉ dài 8 byte, gồm cổng nguồn, cổng đích, độ dài và giá trị kiểm tra.

UDP phù hợp với ứng dụng cần độ trễ thấp và chấp nhận mất một phần dữ liệu, chẳng hạn truyền thoại hoặc truy vấn DNS ngắn.

## 4. Giao thức TCP

TCP là giao thức hướng kết nối, cung cấp truyền dữ liệu tin cậy, đúng thứ tự và có kiểm soát luồng.

Phần đầu TCP dài tối thiểu 20 byte khi không có trường tùy chọn.

Thiết lập kết nối TCP dùng bắt tay ba bước: máy khách gửi SYN, máy chủ trả lời SYN-ACK, sau đó máy khách gửi ACK.

Bắt tay ba bước giúp hai bên thống nhất số thứ tự ban đầu và xác nhận rằng cả hai chiều truyền đều hoạt động.

Đóng kết nối TCP thường gồm bốn bước, vì mỗi chiều truyền được đóng độc lập bằng một cặp FIN và ACK.

## 5. Kiểm soát luồng

Kiểm soát luồng ngăn máy gửi làm tràn bộ đệm của máy nhận.

Máy nhận thông báo kích thước cửa sổ nhận trong mỗi đoạn ACK, và máy gửi không được gửi lượng dữ liệu chưa xác nhận vượt quá cửa sổ này.

## 6. Kiểm soát tắc nghẽn

Kiểm soát tắc nghẽn bảo vệ mạng khỏi quá tải, khác với kiểm soát luồng vốn chỉ bảo vệ máy nhận.

Trong giai đoạn khởi động chậm, cửa sổ tắc nghẽn tăng gấp đôi sau mỗi thời gian khứ hồi cho đến khi chạm ngưỡng ssthresh.

Sau khi vượt ngưỡng ssthresh, TCP chuyển sang giai đoạn tránh tắc nghẽn và chỉ tăng cửa sổ thêm khoảng một MSS sau mỗi thời gian khứ hồi.

Khi nhận được ba ACK trùng lặp, máy gửi truyền lại ngay đoạn bị nghi mất mà không chờ hết thời gian chờ; cơ chế này gọi là truyền lại nhanh.

## 7. So sánh TCP và UDP

| Tiêu chí | TCP | UDP |
|---|---|---|
| Kết nối | Hướng kết nối | Không kết nối |
| Độ tin cậy | Có xác nhận và truyền lại | Không bảo đảm |
| Thứ tự | Bảo đảm đúng thứ tự | Không bảo đảm |
| Phần đầu | Tối thiểu 20 byte | 8 byte |
| Ứng dụng tiêu biểu | Web, thư điện tử, SSH | DNS, truyền thoại, trò chơi trực tuyến |

## 8. Bài thực hành

Trong bài thực hành số 3, sinh viên dùng Wireshark bắt gói tin khi truy cập một trang web và xác định ba gói của quá trình bắt tay ba bước.

Quy trình thực hành gồm bốn bước: mở Wireshark và chọn giao diện mạng, đặt bộ lọc tcp.port == 80, truy cập trang web thử nghiệm, sau đó dừng bắt gói và đánh dấu các gói SYN, SYN-ACK, ACK.

Báo cáo thực hành nộp trên hệ thống học tập trực tuyến trong vòng 7 ngày sau buổi thực hành.

## 9. Đánh giá học phần

Điểm học phần Mạng máy tính gồm chuyên cần 10%, bài thực hành 20%, kiểm tra giữa kỳ 20% và thi cuối kỳ 50%.

Sinh viên vắng quá 20% số buổi thực hành không được dự thi cuối kỳ.
