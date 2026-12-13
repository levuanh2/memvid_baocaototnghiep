# Claude phân xử review chéo (Round 1)

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371`
- **Ngày:** 2026-12-11
- **Nguồn review:**
  - [codex-review-of-claude.md](codex-review-of-claude.md): Codex review 02, 04, 07–10;
  - [codex-review-of-claude-11-17.md](codex-review-of-claude-11-17.md): Codex review 11–17;
  - [agy-review.md](agy-review.md): agy review 03, 05, 06, 11–17;
  - Claude review 03, 05, 06: tóm tắt ở §3.
- **Quy tắc:**
  - Finding mới về an ninh hoặc đúng đắn chỉ được nhận sau khi Claude tự đọc lại mã (cột "Kiểm lại").
  - Finding về nghiên cứu được nhận nếu trích dẫn khớp REFERENCES.

## 1. Review của Codex về 02/04/07–10

| Mục | Phán quyết | Áp vào |
|---|---|---|
| INV-01, GEN-01: "đường chính" thành "đường thử đầu tiên"; liệt kê điều kiện rơi xuống hybrid | Nhận | 02, 07, 00 |
| INV-03, GEN-01: có `evidence_chunk_ids`, thiếu bằng chứng hiển thị | Nhận | 02, 07, 00 |
| INV-04: tính token muộn vào usage chưa chứng minh | Nhận | 02, 00 |
| QU-02: rewrite thoát sớm khi context rỗng; timeout provider vẫn áp | Nhận | 04 |
| QU-03: P0 hạ P1; đã có định tuyến trong Memory Tree | Nhận | 04, 00 |
| QU-06: chỉ khi có lịch sử | Nhận | 04 |
| GEN-03: hạ thành giả thuyết, P2 (0/30 trúng Memory Tree) | Nhận | 07 |
| GEN-05: dòng Finalize ở 02 sai | Nhận | 02 |
| EVAL-02: quan sát môi trường; EVAL-04: giới hạn trong benchmark; EVAL-06: power analysis | Nhận | 10 |
| EVAL-05: lệch giữa tài liệu công bố và manifest đã lưu, nâng P1 | Nhận | 10, 00 |
| Rubric 09: registry/pipeline-as-data/song song là mục tiêu dự án, không phải định nghĩa trong [2]; 17 node; failure isolation và security hạ PARTIAL | Nhận | 09, 00 |
| `USE_LC_VECTOR_STORE` = 1 do env loader | Nhận, **đã kiểm lại read-only trên EC2** bằng chính loader: đổi đúng 4 cờ `USE_LC_*` | 08, 00; 03/05 do Codex sửa |
| Gemini chỉ dự phòng khi dựng model hỏng (`llm_factory.py:818-873`) | Nhận, đã đọc mã | 02, 08, 00 |
| Evaluate/FeedbackLoop: node nối, logic tắt | Nhận | 08 |
| Sai đường dẫn test CRAG, `config.py:218` | Nhận | 02, 08 |

## 2. Review về 11–17 (Codex + agy)

| Mục | Phán quyết | Áp vào |
|---|---|---|
| Kiến trúc quá lớn cho Round 2 (2 registry, 9 kiểu) | Nhận. Round 2 chỉ còn `AuthorizedScope` / `EvidenceItem` / `EvidenceSet`; registry hoãn tới khi có pipeline thứ hai | 11 §R, 17 |
| `public=True` + scope rỗng mâu thuẫn bất biến "item ∈ scope" | Nhận. Dùng cờ tường minh `all_sources`, factory duy nhất, cấm public khi auth bật | 12 §R, 14 §R, 17 |
| `chunk_id` không bền | Nhận, đổi tên `legacy_embedding_id` | 12 §R, 17 |
| `LegacyMemoryTreeAdapter` trả answer, không phải EvidenceSet; grader/rewrite khác filter | Nhận | 12 §R, 17 |
| `evidence_set` không có trong `QueryState` nên bị LangGraph bỏ | Nhận (cả Codex và agy), đã đọc `state.py` | 12 §R, 17 |
| Router "< 1 ms" và "giảm độ trễ" chưa đo; đặc trưng chưa định nghĩa | Nhận; độ trễ là giả thuyết | 13 §R |
| F (corrective) chạy **sau** GenerateAnswer làm gấp đôi lượt sinh | Nhận. Chấm điểm trước khi sinh theo [4]; `verify.partial` chỉ gắn caveat hoặc từ chối | 13 §R |
| `is_summary` đứng trước `compare` | Nhận | 13 §R |
| Trích Self-RAG [5] cho kiểm chứng sau sinh | Nhận. Thay bằng ALCE [21] / RAGChecker [6]; không đồng nhất Memory Tree với RAPTOR [16] | 11 §R, 13 §R |
| Ladder 16 không "một thành phần mỗi nấc" | Nhận. M4→M5 là so sánh toàn hệ thống; thêm tương phản cô lập | 16 §R |
| Trích dẫn metric: span P/R/nDCG theo BEIR [22], Context Relevance theo RAGAS [7], chẩn đoán claim theo [6], citation NLI theo [21] | Nhận | 16 §R |
| Nhãn người ≥ 150 mẫu (ARES [23]) | Nhận như mục tiêu; owner quyết nguồn nhãn | 16 §R |
| VerificationStage cho mọi đường là yêu cầu Round 4, không phải Round 2–3 | Nhận | 13 §R |
| Cache key phải gồm phiên bản Memory Tree index; `index_version()` chỉ xem `index.json` | Nhận, đã đọc `llm_cache.py:186-193` | 14 §R, 17 PR-1a |
| PR-4: graph chưa có seam chọn chế độ retrieval và provider; L1 và checkpointer không được cô lập khi eval | Nhận | 17 PR-4a/b |
| Acceptance "không P0/P1 mở" quá rộng; golden output đổi có chủ đích | Nhận | 17 |
| agy: roadmap đặt hợp đồng trước các lỗi P0/P1 | **Nhận một phần**. Các lỗi đã kiểm lại vào PR-1a. F-01 (embedding tiếng Việt) và F-03 (tách từ BM25) là **giả thuyết chất lượng** cần đo, không phải lỗi; chúng vào ladder 16, không vào PR-1a | 15 §R, 17 |
| agy: chỉ 3 route + legacy | **Nhận một phần**. 13 vốn chỉ làm A/B/D/G ở Round 4; C/E/F hoãn tới khi 16 chứng minh nhu cầu | 13 §R |

## 3. Finding an ninh/đúng đắn mới của agy (Claude kiểm lại mã)

| Finding | Kiểm lại | Mức | Đưa vào |
|---|---|---|---|
| S4 fail-open: builder lỗi thì giữ lịch sử phiên cũ (`main.py:4905-4932`) | **Đúng**. Nhận xét trong mã ghi "Fail-open to the legacy history". Lịch sử cũ lọc theo user + session, không lọc theo nguồn | P2 (cùng user) | 14 SEC-06, 17 PR-1a |
| `DELETE /sources/<id>` không invalidate | **Đúng**. `invalidate_all` chỉ có ở `main.py:5646`; `delete_source_v2` (`:6785`) không có | P2 | 14 SEC-08, 17 PR-1a |
| Single-flight bỏ qua HITL | **Đúng về mã** (`main.py:563-645` không kiểm HITL). Prod không có Redis lẫn HITL nên tiềm ẩn | P2 tiềm ẩn | 14 SEC-07 |
| Probe `encode(["dimension_check"])` mỗi query | **Đúng** (`tree.py:724-728`, gọi từ `_load_memory_index`, mà hàm này chạy mỗi query ở `:1037`). Với FPT đây là lời gọi API | P1 | 00, 17 PR-1a; Codex cập nhật IDX-07 |
| Rerank lỗi trả điểm 0.0 và báo `applied` | **Đúng** (`rerank.py:332-336`). Thứ tự vẫn giữ theo hybrid; trace sai. CRAG tắt nên ảnh hưởng tới grading là tiềm ẩn | P2 | 17 PR-1a; Codex cập nhật 06 |
| GenerateAnswer nối thô chunk khi context rỗng (`query_graph.py:643-645`) | **Đúng**. Chỉ xảy ra khi chunk đầu > 5000 ký tự, trong khi chunk_size là 1200 nên hiếm | Giữ P2 (không nâng P1) | Codex cập nhật POST-03 |
| RewriteQuery không reset `retrieved_chunk_ids` ở nhánh thường | **Đúng**. CRAG tắt nên tiềm ẩn | P3 | Codex cập nhật 06 |
| `node_context` không có trong `QueryState` nên bị bỏ | **Đúng** (grep `state.py` không có) | P3 (tiêm chết; không phải lỗ hổng) | 11 §R |
| Late chunking mặc định bật ở mã | Đúng ở mã; prod `LATE_CHUNKING=0` | Đề xuất đổi mặc định là quyết định owner | Codex 03 |
| `AUTH_PROTECT_APP_APIS` mặc định false: nâng P0/P1 | **Không nâng**. Prod bật; đây là rủi ro cấu hình. Đề xuất startup guard ở Round 3 | P2 | 14 SEC-02 |

## 4. Review của Claude về 03/05/06 (Codex đã xử lý)

- **Nhận:**
  - POST-01 nâng P0;
  - Ensemble ENABLED;
  - tách RET-04;
  - RET-06 (Memory Tree không ngưỡng);
  - RET-01, RET-02, POST-02, IDX-06, IDX-07.
    > **Correction (2026-12-12): IDX-06 is WITHDRAWN.** Owner decision in the Round 3 brief: do not rebuild the index. Round 2 (`round2/INDEX-INTEGRITY.md`) found that "460 metadata vs 459 vectors" was a counting error: `index.json` has 459 numeric chunk ids plus the `__meta__` key, and FAISS has 459 vectors. Accepting IDX-06 here no longer stands, and the proposed repair of production index entries/vectors is not to be done. RET-01 scoped retrieval was fixed without a rebuild: see `round3/SCOPED-RETRIEVAL-BENCHMARK.md`. RET-01, RET-02, POST-02 and IDX-07 in the same line are not affected. The original text is kept unchanged above as history.
- **Nhận có điều kiện:** hệ quả của POST-07 chỉ đúng khi FPT trả điểm trong khoảng 0–1 và rerank thành công.
- **Codex bác:** "CRAG không bao giờ kích hoạt với FPT". Codex có lý, vì hợp đồng điểm chưa được xác minh. Claude chấp nhận bác bỏ.
