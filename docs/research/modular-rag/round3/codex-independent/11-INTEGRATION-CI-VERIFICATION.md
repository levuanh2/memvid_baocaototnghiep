# Integration CI verification

Exact final Round 2 merge SHA `62673b2d1c5c4196e164e45b7d53291328bc8e33`: GitHub Actions list với head_sha này trả **0 workflow runs** lúc kiểm tra. `ci.yml` trên base push chỉ main; pull_request có integ/modular-rag. Không suy run trên PR HEAD tương đương run trực tiếp trên final merged SHA.

| Evidence | Thực tế | Không được suy ra |
|---|---|---|
| #295 run 48998568661, head `22a9680a…` | Backend unit/integration và E2E success | Không phải final merged SHA #297 |
| #297 run 49002494697, head `c4ac5205…` | Security/static, path detection, deploy tests, required gate success | Backend integration / FE / E2E đều path-skipped |
| #298 run 49007235414 | PR CI in progress lúc snapshot | Chưa có merged push CI |
| #299 run 49007237442 | PR CI in progress lúc snapshot | Chưa có acceptance độc lập cho auth eval bug |

Tệp evidence GitHub lưu ID, head SHA, event, status/conclusion và job-level skips. Kết luận trước đó “CI #297 xanh” vẫn đúng về workflow conclusion, nhưng không phải chứng minh full backend đã chạy ở lần đó.

PR #298 là fix đang được Claude thực hiện cho integration push gate. Đã review code và deploy negative controls; QA không sửa trùng workflow. Sau merge cần fetch exact new integrated SHA, đọc push run event/sha và tất cả required job outcomes; backend phải có PostgreSQL, generated proto, auth/ownership, HITL, export; FE contracts và browser/E2E phải thực chạy. Skip trên full-run ref là lỗi gate.

Full local backend **BLOCKED** do auto-review từ chối vì risk external Supabase source chưa được xác định, không có final result xác minh. Không thay branch protection, không continue-on-error mới, không deploy từ integ. Chưa có quyền tạo PR để đưa QA suite vào CI.
