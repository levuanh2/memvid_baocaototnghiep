# TEST-STRATEGY — StudyMap Adaptive Modular RAG

Tài liệu này quy định bằng chứng để chấp nhận thay đổi. Kế thừa fixture, oracle và hồ sơ Round 1–3 (#284, #285–#297, #298–#319). Tái sử dụng kết quả cũ khi contract và các dependency liên quan không đổi; không mở lại audit toàn bộ. [REVIEW-PROTOCOL.md](REVIEW-PROTOCOL.md) quy định cách ra verdict; [RELEASE-GATES.md](RELEASE-GATES.md) quy định điều kiện phát hành.

## Phạm vi và thứ tự kiểm thử

Viết invariant, kiểm thử chấp nhận và giới hạn trước khi sửa. Chạy các lớp nhỏ trước, mở rộng tới entry point thực của tính năng trong môi trường cô lập, rồi mới chạy full regression và exact integration CI. Không lấy một mock thành bằng chứng thay cho integration. Khi test yêu cầu PostgreSQL, Redis hoặc checkpoint thật, dùng dịch vụ local tạm, namespace riêng và dữ liệu synthetic. Không kế thừa secrets hay kết nối hosted; khóa egress cho regression và ghi rõ lớp cách ly thực sự đã xác minh.

| Lớp | Tối thiểu phải chứng minh |
|---|---|
| Unit | Quy tắc xác định cho tiếng Việt, dùng fallback rõ ràng; metric, source ID, trạng thái, lỗi và redaction có input hợp lệ, rỗng, thiếu và sai kiểu. |
| Contract | Schema, serialization và phiên bản của AuthorizedScope, EvidenceSet, RouteDecision, citation, budget, status và cache epoch. Dùng fixture thay thế cho module và kiểm tra điều kiện biên; không tự mở rộng quyền. |
| Integration | Query graph và adapter thực với PostgreSQL, Redis, FAISS, checkpoint hoặc HTTP local khi liên quan. Kiểm tra migration, lỗi dependency, cleanup và tương thích phiên bản. Ghi rõ khi chỉ chạy bằng fake. |
| Regression | Giữ assertion gốc hoặc ghi rõ contract thay thế đã review. Cần cả ca hợp lệ vận hành được và ca từ chối đúng. XFAIL phải strict, có finding ID, phạm vi, owner và điều kiện bỏ; strict XPASS cần đối chiếu implementation trước khi đổi marker. |
| Mutation | Dùng các biến thể vô hại của fixture, bộ kiểm thử hoặc kết quả giả để chứng minh assertion có khả năng phát hiện sai. Ví dụ đổi nhãn kết quả thành công/thất bại hoặc so duplicate metric với oracle độc lập. Không dựng lại bản dễ bị khai thác hoặc gỡ guard trên runtime để thử vượt kiểm soát. |
| Adversarial phòng thủ | Dùng trạng thái synthetic không hợp lệ, bất nhất hoặc không xác định và kiểm chứng từ chối an toàn tại contract. Không tạo payload/chuỗi thao tác tái hiện khai thác, không thử trên hệ thống thật, không đưa secrets hay nội dung riêng tư vào fixture và log. |
| Concurrency | Đồng bộ có kiểm soát bằng fake clock/barrier ở fixture sạch: hủy, hết budget, đọc cache hợp lệ, revalidation của snapshot, HITL pause/resume và callback đúng một lần. Phân biệt một tiến trình, nhiều worker và Redis thật; không suy ra tính nguyên tử từ kiểm tra trước/sau ghi hoặc smoke tuần tự. |
| Evaluation | Kiểm chứng graph adapter, process isolation, lỗi authorization khiến run không hợp lệ, provenance, multi-document evidence, output schema và tương thích metric version. Không xuất aggregate chính thức nếu run invalid. |
| End-to-end | Backend và browser trên fixture: HTTP, SSE, polling, query history, HITL, export và accessibility theo phạm vi. Bao phủ luồng thường, lỗi và rollback UI; không gọi model trả phí. |
| Benchmark | Tách latency của router khỏi end-to-end và time to first visible content. Đo p50/p95, provider calls/tokens, timeout/failure, cache hit và chi phí kiểm chứng; ghi warm/cold, kích thước, sample count và máy. Dùng paired comparisons/CI khi phù hợp. Synthetic chỉ chứng minh behavior hoặc overhead đo được, không chứng minh chất lượng model hay production latency. |
| Production smoke | Chỉ chuẩn bị checklist read-only để owner duyệt và thực hiện sau release cụ thể: xác nhận exact release SHA, route/auth, readiness, log đã redacted, backup/signed manifest đúng SHA và điều kiện dừng/rollback. Không tự deploy, bật flag, chạy smoke trên production hay ghi dữ liệu thật. |

## Acceptance tập trung cho Round 3

### #311 / #318 — Phân phối câu trả lời

- Scope không hợp lệ phải giữ `INVALID_SCOPE` và mã 403. Không đổi thành `INSUFFICIENT_EVIDENCE`, trả thành công, hoặc tiếp tục publish. Khi HTTP có thể biểu thị lỗi trực tiếp, kiểm tra **HTTP 403 thực**. Nếu giao thức đã bắt đầu SSE thì không thể đổi header: event kết thúc phải giữ `INVALID_SCOPE`/403 và không có generated token. Với polling/job API, ghi riêng HTTP envelope và mã kết quả cuối; chỉ chấp nhận envelope khác 403 nếu client contract đã review cho phép và không che mất lỗi.
- Kiểm tra cả Hybrid, Memory Tree, hit/miss cache, single-flight, HITL preview/resume, SSE, polling và conversation persistence. Khi authorization không hợp lệ, không generate từ evidence đó, không stream, không publish, không persist và không cache. Kiểm tra cả rejection và luồng hợp lệ có proof để tránh pass vì tất cả đều bị khóa.
- Tách authorization, provenance, độ đủ/độ mới của evidence, citation hợp lệ và semantic claim support. Chỉ chứng minh provenance thì không gắn nhãn câu trả lời đúng. Cover không đủ evidence, evidence cũ và lỗi gate riêng; không tự suy diễn rằng buffer có thể thu hồi token đã gửi trước đó.
- Đính kèm kết quả raw HTTP/protocol đã redacted, các counter synthetic và exact tested SHA. CI xanh, tài liệu cũ hay test chỉ kiểm payload không đủ để đóng finding xuyên qua mọi đường phân phối.

### #319 — Hai finding đã tích hợp, phạm vi cần giữ

- `CACHE-RACE-01`: giữ contract công khai có epoch-bearing key và làm rõ contract riêng của purge/legacy key. Chứng minh kết quả hiện hành có thể hit, snapshot không còn hiện hành không được dùng, và quá trình có thể repopulate hợp lệ. Đọc kết quả #308/#316 trước khi thêm test trùng. Không gắn nhãn linearizable hay atomic nếu chưa có thiết kế, chứng minh và dữ liệu tương ứng.
- `EVIDENCE-CONSUMER-01`: kiểm chứng hai assertion gốc của #319 cùng các hồi quy cho protected retrieval, no-generate/no-cache và positive control. Scope-output check hoạt động độc lập với cờ projection; test unit vẫn giữ nonfatal/redacted projection contract. Gate-off public behavior, source identity ở mức stem và dữ liệu cache/HITL lịch sử là phạm vi riêng, không suy ra đã được làm sạch hoặc xác minh lại.
- [Exact push CI #319](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49120194233) đã qua 14 job trên merge `5eae795607ee0c4b841f2a98002d19f55b21fe3b`. [Hồ sơ closure](https://github.com/levuanh2/memvid_baocaototnghiep/blob/5eae795607ee0c4b841f2a98002d19f55b21fe3b/docs/research/modular-rag/round3/XFAIL-CLOSURE.md) ghi các test trên cây tác giả và trial gate riêng. Không gán số test từ những cây đó cho exact integration hoặc dùng kết quả #319 để đóng #311.

## Tiêu chí theo round

- **R4:** kiểm thử thay module và dispatch chỉ áp dụng cho A/B/D. G là kết quả kết thúc, không phải route: đánh giá evidence thành công trong phạm vi đã cấp nhưng không đủ evidence thì trả G và không gọi generator. Scope không hợp lệ, lỗi, timeout và cancellation giữ các kết quả định kiểu riêng; router nhận scope đã cấp và không đổi budget/quyền. Shadow chạy A đúng một lần, không gọi thêm provider/retriever, không chạy tuyến dự đoán và chỉ ghi metadata. Fake-clock budget, deadline, cancellation và fallback cần đi qua entry point. Shadow agreement là chẩn đoán phát triển, không phải kết quả nhân quả.
- **R5–R6:** test multi-doc/multi-hop và comparison chỉ trong scope, ghi provenance per-document. Kiểm tra citation mapping và claim support độc lập, bao cả contradiction, abstention, và “thiếu căn cứ”.
- **R7:** pin Corpus v2 (150 dev, 150 previously committed document-disjoint candidate test; 156 ưu tiên human review) cùng annotation version. Không tune trên candidate test, suy scope từ gold answer, hoặc coi AI-drafted là human-validated. Candidate đã commit chỉ cho qualified evaluation sau review/freeze; blinded confirmatory cần nguồn/câu hỏi mới, custody tách nhóm tune và digest khóa trước mở. Unit thống kê theo cụm/connected component nguồn; ít cụm thì chỉ kết luận trên corpus. Ghi metric v1 cho historical replay, v2 cho thí nghiệm mới. Đo retrieval, generation, routing và performance theo [RESEARCH-PROTOCOL.md](RESEARCH-PROTOCOL.md); giữ bất biến giữa các experimental arm.
- **R8:** full backend/frontend, CI security, migration PostgreSQL/Redis, browser E2E, accessibility, export, backup/restore signed, rollback và smoke plan. Release run và production verification cần đúng SHA, quyền và owner sign-off.

## Mẫu kết quả và điều kiện dùng lại

Mỗi run ghi head SHA, base SHA, integrated/candidate SHA khi có, branch/ref, command, môi trường, flags, cách ly, loại dependency và log/artifact link. Benchmark thêm dataset/corpus/split hash, annotation version, model/embedding/index identity, metric version, seed và config. Ghi số pass/fail/skip/xfail/XPASS riêng, exit code, lý do và thời điểm UTC.

Nhãn: **PASS**, **FAIL**, **BLOCKED**, **NOT RUN**, **HISTORICAL**. Mỗi kết luận gắn với phạm vi và exact SHA thật sự đã chạy. Không cộng kết quả từ nhiều run thành “full suite”, lấy run cũ thay cho head mới, hoặc coi skipped là success. Giữ artifact cũ bất biến và đánh dấu superseded bằng liên kết. Final acceptance yêu cầu full regression và exact integration CI trên cùng cây cuối, independent review và các giới hạn còn lại được ghi rõ.
