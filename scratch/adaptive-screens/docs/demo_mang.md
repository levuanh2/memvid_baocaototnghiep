# Tài liệu demo: Mạng máy tính (TÀI LIỆU GIẢ, chỉ dùng để chụp ảnh minh chứng)

## Giao thức TCP
TCP là giao thức hướng kết nối. Trước khi truyền dữ liệu, hai bên thực hiện bắt tay ba bước. TCP bảo đảm dữ liệu đến đúng thứ tự, có cơ chế xác nhận (ACK), truyền lại gói bị mất và kiểm soát tắc nghẽn. Vì vậy TCP tin cậy nhưng có độ trễ cao hơn.

## Giao thức UDP
UDP là giao thức không kết nối. UDP gửi gói tin đi mà không cần bắt tay, không xác nhận và không truyền lại gói bị mất. UDP nhanh và nhẹ, phù hợp cho gọi video, trò chơi trực tuyến và truyền phát trực tiếp, nơi độ trễ thấp quan trọng hơn việc mất vài gói.

## Mô hình OSI
Mô hình OSI có bảy tầng: vật lý, liên kết dữ liệu, mạng, giao vận, phiên, trình diễn và ứng dụng. TCP và UDP thuộc tầng giao vận.
