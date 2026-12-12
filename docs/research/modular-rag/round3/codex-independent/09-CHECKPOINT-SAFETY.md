# Checkpoint / SQLite safety

Không truy cập production checkpoint. Số 309 MB / nhiều free pages là báo cáo lịch sử Round 2, không phải số đo mới.

Baseline `test_checkpoint_lifecycle_report.py` đã qua trên exact base: pending/historical interrupts, unknown ages, schema differences, read-only refusal, missing WAL SHM không ghi bên cạnh nguồn. Independent tests thêm:

| Drill | Bằng chứng |
|---|---|
| Active WAL vs immutable | Schema/row chỉ trong WAL không thấy qua immutable; `_open_readonly` temp-copy đọc được |
| Backup consistency | Writer giữ một uncommitted row; backup từ reader độc lập chỉ chứa committed rows |
| VACUUM INTO + restore local | DB synthetic; output integrity_check=ok, pending row và completed row giữ nguyên |
| Corrupt source | Read từ chối; SHA256 source không đổi |

Backup/VACUUM drills là thao tác trên SQLite fixture do test tự tạo. Chúng không phê duyệt VACUUM production, không chứng minh retention policy cho mọi LangGraph schema. Test lifecycle của repo mới là phần kiểm ngữ nghĩa checkpoint; fixture table ở drill chỉ kiểm SQLite transaction/restore.

`mode=ro` không cấm SQLite tạo SHM cho WAL reader. `immutable=1` bỏ WAL nên có thể bỏ cả schema/rows mới nhất. Không dùng immutable cho active-WAL snapshot mới nhất. Copy DB/WAL khi writer đang chạy có thể không atomic: report approximate, không gọi đó là verified backup. DB online backup cần một read transaction/snapshot nhất quán; maintenance production vẫn phải có review riêng, backup có kiểm chứng và restore drill.

Chưa chạy mới: real checkpoint restart + duplicate resume, retention với concurrent writes, simulated corruption ở từng LangGraph payload codec, checkpoint lifecycle implementation Round 3 chưa có. Không xóa, checkpoint WAL, VACUUM hoặc thay sidecar của production.
