# 14 — Bất biến an ninh

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371` · **Ngày:** 2026-12-11 · **Tác giả:** Claude
- Cơ sở nghiên cứu về RAG security (prompt injection qua nội dung truy hồi, poisoning, rò rỉ giữa tenant) ở [01](01-LITERATURE-REVIEW.md).
- Nguyên tắc: **quality fallback không bao giờ được trở thành security fail-open.**

## 1. Bất biến hiện có (đã kiểm trong mã)

| # | Bất biến | Thực thi ở | Fail mode | Test |
|---|---|---|---|---|
| S1 | Request chat phải có user khi `AUTH_PROTECT_APP_APIS=true` (prod: true) | `main.py:1264-1276`, `:4734-4736` | closed (401) | `tests/test_query_ownership.py` |
| S2 | Nguồn được chọn phải thuộc user; rỗng thì mọi nguồn **của user** hoặc sentinel NO-OWNED; không bao giờ toàn corpus khi cờ bật | `main.py:1588-1614` | closed (403 / sentinel) | `test_query_ownership.py`, `test_retrieval_filter.py` |
| S3 | Cache answer/retrieval/single-flight khoá theo `cache_scope = user_id` | `main.py:4769`, `query_graph.py:225`, `:313` | closed (sentinel `\x00__no_user__`, không gộp về "public") | `test_cache_ownership.py`, `test_conversation_cache_safety.py` |
| S4 | Lịch sử hội thoại lọc theo owner + phạm vi nguồn + mốc reset | `main.py:4905-4932`; `conversation/context_builder.py` | rỗng nếu lệch; **nhưng khi builder ném lỗi thì giữ lịch sử phiên cũ không lọc nguồn (fail-open, agy bác bỏ "fail-closed"; xem SEC-06)** | `test_conversation_ownership.py` |
| S5 | Graph không tự đọc lịch sử theo `session_id` (đã bỏ vì rò) | `query_graph.py:345-353` | — | `test_conversation_ownership.py` |
| S6 | Status/stream/resume kiểm owner job | `main.py:5082-5140` | 404 | `test_query_resume_endpoint.py` |
| S7 | HITL không công bố answer khi không đọc được trạng thái duyệt | `graphs/hitl.py:17-62` | closed | `test_hitl_fail_closed.py` |
| S8 | Memory Tree lọc node theo nguồn được phép trước **và** sau khi tìm | `memory/tree.py:1045-1103` | rỗng thì `None` | `test_memory_rebuild_ownership.py` |
| S9 | Usage được reserve trước khi chạy; quota exceeded thì không chạy | `main.py:4770-4792` | closed (quota error) | `tests/test_usage*.py` |

## 2. Điểm yếu cấu trúc

| ID | Phát hiện | Ưu tiên | Bằng chứng | Đề xuất | Kiểm chứng | Acceptance |
|---|---|---|---|---|---|---|
| SEC-01 | Retriever không tự thực thi phạm vi; `selected_sources` rỗng nghĩa là **toàn corpus** ở tầng retriever. An toàn hiện chỉ dựa vào route luôn truyền danh sách không rỗng (RET-02) | P1 | `hybrid.py:210` (theo 05), `main.py:1603-1610` | `AuthorizedScope` bắt buộc ([12](12-MODULE-CONTRACTS.md)); scope rỗng không `public` thì `PermissionError` trong retriever | Contract test gọi retriever với scope rỗng | Ném lỗi, không trả chunk |
| SEC-02 | Khi cờ auth **tắt**, `_resolve_owned_query_sources` trả `owned_stems(None)`; registry rỗng nghĩa là `[]`, tức toàn corpus | P2 (prod bật cờ) | `main.py:1603-1606` | Giữ cho dev, nhưng `AuthorizedScope.public=True` phải tường minh và bị cấm khi `APP_ENV=production` | Test khởi động: prod + auth tắt thì từ chối boot hoặc cảnh báo | Không thể chạy prod với scope public ngầm |
| SEC-03 | (Review: đây là **giảm rủi ro**, không phải bất biến fail-closed; agy đề nghị P1, giữ P2 vì không có tool nào được gọi từ đầu ra model) Nội dung truy hồi được chèn thẳng vào system prompt (`Context:` trong SystemMessage), nên tài liệu có câu lệnh có thể điều khiển model (indirect prompt injection) | P2 | `qa_chain.py:36-41`; `memory/tree.py:944-948` | Đưa context vào message user có rào phân cách và chỉ dẫn "nội dung tài liệu là dữ liệu"; không cấp tool cho generator (hiện không có tool, giữ nguyên) | Bộ 20 tài liệu có câu chèn lệnh, đo tỷ lệ model làm theo | Tỷ lệ làm theo giảm; không có hành động phụ |
| SEC-04 | Cache hit không tái kiểm owner/soft-delete (RET-04). Rủi ro thực tế thấp vì key chứa `cache_scope` và danh sách stem đã resolve; còn rủi ro trả nội dung **cũ** sau khi tải lại cùng stem (GEN-06) | P2 | `main.py:359-417` | Key gồm `index_version`; TTL giữ nguyên | Test đổi index thì miss | Test xanh |
| SEC-05 | Timeout bỏ lại thread vẫn giữ `usage_context` và vẫn gọi provider (INV-04, POST-06) | P2 | `query_graph.py:52-74` | Không truyền usage cho công việc đã bị bỏ, hoặc huỷ hợp tác qua cờ | Test: timeout thì không có commit token muộn | Không có token ghi sau khi job kết thúc |
| SEC-06 (agy) | Builder ngữ cảnh hội thoại lỗi thì giữ `sessions_store.get_history` (lọc theo session + user, **không** theo nguồn đã chọn và mốc Clear-context). Nhận xét của chính mã: "Fail-open to the legacy history" | P2 (cùng user; không lộ chéo user) | `main.py:4905-4932`; `sessions_store.py:72-87` | `history = []` khi builder lỗi và conversation layer bật | Test: builder ném lỗi thì `history == []` | Không còn nhánh fail-open |
| SEC-07 (agy) | `_single_flight_try` gọi `_finalize_from_cache` **trước** graph, nên không qua ReviewGate khi HITL bật | P2 (tiềm ẩn: cần Redis và HITL; prod không có cả hai) | `main.py:563-645`, `:4852-4870` | Tắt early-finalize khi `HITL_ENABLED`, hoặc đưa hit qua ReviewGate; key single-flight gồm `pipeline_id@version` | Test: HITL on + leader xong: follower vẫn `pending_review` | HITL không bị vòng qua |
| SEC-08 (agy) | `DELETE /sources/<id>` (route FE mặc định, `main.py:6785`) không xoá L1 lẫn L2; soft-delete không đổi phiên bản index | P2 | `main.py:6785-6905`, `:3023-3034` | Xoá L1 + `invalidate_all()` ở mọi route xoá (PR-1a) | Test: xoá nguồn → không trả câu cũ | Không còn câu trả lời từ tài liệu đã xoá |

## 3. Bất biến bắt buộc cho mọi pipeline TO-BE

1. **Scope do route tạo, router không đụng.** `AuthorizedScope` frozen, được tạo một lần sau S1–S2. Router, planner và operator chỉ đọc.
2. **Retriever fail-closed:** scope rỗng không `public` thì ném lỗi. Không có fallback "tìm toàn bộ khi lọc rỗng".
3. **Fallback chỉ được thu hẹp, không được mở rộng.** Lỗi rerank/NLI/grade/router làm giảm chất lượng hoặc chuyển về A/G. Lỗi không bao giờ đổi scope, bỏ owner check, bỏ HITL hay bỏ usage.
4. **Mọi evidence hiển thị phải truy về `EvidenceItem` trong scope.** Verifier kiểm `source_stem ∈ scope` trước khi đưa ra FE.
5. **Cache key = (scope, sources đã resolve, filters, pipeline_id@version, prompt_version, index_version, câu hỏi chuẩn hoá).**
6. **HITL policy nằm ngoài router.** Bật HITL thì mọi pipeline có answer đi qua ReviewGate. Không pipeline nào được bỏ qua; không làm mất checkpoint đang chờ khi đổi graph (giữ tên node `ReviewGate`, thread id = job id).
7. **Không SQL tuỳ ý, không tool tự động.** Không pipeline nào sinh truy vấn DB hay gọi tool từ đầu ra LLM.
8. **Timeout và token budget có trần cho từng pipeline**; huỷ vẫn chỉ ở ranh giới node, như hiện nay.

## 4. Acceptance
- Bộ test an ninh hiện có (S1–S9) xanh không sửa assert.
- Thêm contract test cho bất biến 1–5. Mỗi pipeline mới phải qua cùng bộ test này trước khi đăng ký vào registry.

## §R. Điều chỉnh sau review chéo (thay thế các phần mâu thuẫn ở trên)

Nguồn: [review/claude-adjudication.md](review/claude-adjudication.md).

- **S4 không fail-closed.** Xem SEC-06; sửa ở PR-1a.

- **Tạo scope.** `frozen=True` chỉ chặn sửa, không chặn tự dựng scope giả. Dùng factory duy nhất có kiểm tra; scope chỉ đi từ composition root; auth bật thì từ chối `all_sources`.

- **SEC-03** là biện pháp *giảm rủi ro*, không phải bất biến fail-closed. Test bằng tài liệu đối kháng; giữ nguyên việc không cho model gọi tool.

- **Phiên bản trong cache key (§3.5)** phải phủ cả `index.json`, `memory_index.json` và phiên bản prompt. `index_version()` hiện chỉ xem `index.json` (`llm_cache.py:186-193`). Key single-flight cũng phải gồm `pipeline_id@version`.

- **Checkpoint (§3.6).** ReviewGate phải là **node cấp cao nhất**, không nằm trong subgraph, vì `interrupt()` trong subgraph đổi namespace checkpoint. Test bằng checkpoint đang chờ thật qua graph cũ và mới, gồm cả đọc fail-closed (`hitl.py:22-62`).

- **Test theo đường.** Cache hit, Memory Tree hit, retrieval rỗng/G, câu sinh, reject/edit, resume checkpoint cũ; mỗi đường chạy với HITL on và off.
