# Dataset v2 quality audit / annotation guide

Dataset thật: **NOT RUN**. `reports/evaluation/datasets/corpus_v2` không có required package trong checkout. Không tạo dataset 300 câu cạnh tranh với Claude. Không báo đã chuẩn bị đủ 150 mẫu thật.

Validator độc lập: `BE/evaluation/independent_qa/dataset_audit.py`, tests corruption controls: `BE/tests/test_codex_dataset_audit.py`.

## Kiểm tra tự động

- ID thiếu/trùng; câu trùng sau Unicode NFC/case/punctuation normalization; near-duplicate token Jaccard >=0.85 cần review, không tự loại.
- Document split / duplicate-group / cùng raw hash không băng qua dev/test; relevant docs và span phải tồn tại, ở đúng query/split.
- Corpus provenance chỉ public/self_made/synthetic và license có khai báo; từ chối đường dẫn tuyệt đối, traversal hoặc production `/app`.
- Answerable cần answer/docs/spans; insufficient-evidence không mang gold answer/evidence; ambiguous cần rationale; multi_doc phải có evidence cho mọi relevant doc.
- Span text hash; citation span thuộc đúng query; supported claim không được thiếu span.
- Human label cần human_verified + final status + reviewer_id + reviewed_at trên query/span/citation; không tự chứng thực reviewer là người.
- Số câu=300 và chuẩn bị >=150 pending-human-review khi chưa review xong; category counts được báo, một category duy nhất là review warning.

CLI gọi thêm schema validation repository và frozen hash preflight khi dataset frozen. Candidate dataset không bị biến thành frozen vì validator pass. Status chỉ SUCCESS nếu số lượng, integrity và review đã đủ; heuristic warnings / pending labels làm PARTIAL; lỗi dữ liệu làm INVALID; thiếu package là NOT RUN. CLI exit nonzero với mọi trạng thái ngoài SUCCESS.

```bash
PYTHONPATH=BE python -m evaluation.independent_qa.dataset_audit reports/evaluation/datasets/corpus_v2
```

Giới hạn: hash đúng không chứng minh offset canonical đúng; repository freeze/coordinate bridge phải kiểm điều đó. Heuristic không đo semantic near-duplicate, Vietnamese naturalness, unsupported gold answer hoặc human reviewer identity. Không dùng corpus v1 không có trong checkout để suy v2 đã đạt.

## Human annotation protocol đề xuất

1. Claude export >=150 candidate thực tế cùng stable query_id, source hash, canonical offsets, claim/span IDs. Nhãn vẫn `pending_human_review` / `candidate`.
2. Annotator A kiểm query rõ nghĩa, answerability, answer, evidence và tiếng Việt trên các mẫu được giao; không xem route/model prediction khi gán gold.
3. Annotator B đánh độc lập ít nhất một mẫu stratified đã đăng ký trước, bao gồm unanswerable, multi-doc, contradiction và topic summary. Không sao chép nhãn A.
4. Adjudicator ghi quyết định và lý do khi bất đồng; giữ cả hai raw labels, reviewer identity và timestamp. AI draft không mang tên human reviewer.
5. Báo agreement cho answerability bằng Cohen's kappa và raw agreement kèm n; gold span agreement bằng overlap/IoU với tolerance đăng ký trước. Mất cân bằng lớp có thể làm kappa khó đọc nên báo confusion table.
6. Chỉ freeze sau provenance/signoff thật. Giữ dev/test document-disjoint; tuning chỉ dev; không sửa gold test sau khi xem lỗi model mà không tạo dataset version mới.

Mốc “150 mẫu” hiện là yêu cầu chưa được đáp ứng bằng dữ liệu thật, không phải kết quả validator fixture.
