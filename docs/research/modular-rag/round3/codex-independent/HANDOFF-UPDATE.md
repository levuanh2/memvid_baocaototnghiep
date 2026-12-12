> Continuation supersedes historical status below: see 10-PR-REVIEW-LEDGER.md and reports 16–18. PR301 stays Draft; PR302 is a separate versioned metric fix.

# Cập nhật bàn giao sau kiểm tra quyền

Ngày 2026-12-13 (Asia/Saigon). Người dùng yêu cầu kiểm tra lại quyền sau cấu hình kết nối.

- GitHub ghi review đã hoạt động. Review COMMENT ID 6314644052: https://github.com/levuanh2/memvid_baocaototnghiep/pull/299#pullrequestreview-6314644052 .
- Advisory verdict vẫn REQUEST_CHANGES ở exact head f961f59a7a58af037b6187f77235503e79646e24. GitHub từ chối blocking review với 422 vì kết nối dùng tài khoản tác giả; đây không còn là lỗi 403 thiếu quyền.
- Integration vẫn 62673b2d1c5c4196e164e45b7d53291328bc8e33; #298/#299 chưa merge khi kiểm tra.
- PR #300 scoped FAISS đã xuất hiện tại f421d5b21fa0d8bf4df3c5011a678fb783b6fdcf. Đã kiểm tra danh sách file: không trùng file QA mới. Chưa review/accept implementation này; strict-xfail RET-01 trên baseline chưa được dùng để nghiệm thu #300.
- Đưa bộ QA lên branch riêng và PR draft target integ/modular-rag. Hồ sơ 403, archive/patch cũ và test evidence được giữ như lịch sử thời điểm trước, không phải trạng thái quyền hiện tại.
- Full-suite safety, dataset/model thực tế, acceptance implementation và reviewer độc lập vẫn là blockers. Không chạy lại full suite bị chặn, không merge/deploy.
