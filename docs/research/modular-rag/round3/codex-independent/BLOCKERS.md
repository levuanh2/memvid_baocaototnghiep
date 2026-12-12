# Blockers

> Cập nhật quyền: kết nối đã đăng được review COMMENT #6314644052 trên PR #299. Các ghi nhận 403 dưới đây mô tả lần bàn giao trước; xem HANDOFF-UPDATE.md cho trạng thái mới.

1. **GitHub write permissions:** `add_comment_to_issue` #284, `add_review_to_pr` #299 tại exact SHA và `create_blob` cho QA đều trả 403 `Resource not accessible by integration`. Git push dry-run không có credentials. Không tạo branch rỗng/PR giả, không claim đã báo Claude. Cần kết nối có quyền write vào repo hoặc owner áp dụng patch và chuyển review.
2. **Full-suite safety:** auto-review từ chối thao tác thu kết quả full backend vì phát hiện truy cập Supabase project chưa xác định có nguy cơ đọc private source bằng ambient credential. Không có final full-run outcome xác minh. Không retry hoặc bypass; independent tests chuyển sang fixture socket-denial, không full-suite claim. Cần tách và chứng minh local/synthetic services trước một lần full run khác; không cấp phép production bằng suy diễn.
3. **Runtime implementations:** scoped FAISS, Redis epoch, evidence gate consumers, checkpoint lifecycle mới và full HITL race matrix còn chờ implementation Claude. Đã thực hiện oracle/negative controls thay vì viết implementation cạnh tranh.
4. **Research artifacts:** dataset v2, frozen corpus/index, cached model identity/weights và benchmark outputs của Claude không có trong workspace. Không tạo dataset/model bản thứ hai. 150 actual human-review samples chưa được cung cấp.
5. **Review #299:** inherited auth policy làm graph evaluation trả rỗng; cần tác giả sửa, Codex review exact new SHA. Không nới security check để làm test xanh.
6. **Independent reviewer:** QA do Codex viết cần Claude/reviewer khác; tác giả không approve hoặc merge.

Không có Herdr-managed environment (`HERDR_ENV` không bằng 1, không herdr binary); đã thử precondition. Không giả định Claude vắng mặt: branches/PR #298/#299 xuất hiện trong GitHub khi đang làm. GitHub là kênh bàn giao dự kiến nhưng quyền ghi bị chặn.
