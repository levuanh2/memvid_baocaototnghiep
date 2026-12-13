# Retrieval metric version 2 — EVAL-DUP-01

Evaluation-only fix; không thay production app hoặc graph implementation.

Semantics: relevant ID chỉ nhận credit ở occurrence đầu trong top-K; duplicate vẫn chiếm slot, không compact rank. Precision = unique hits/K; recall = unique hits/unique gold; MRR = first relevant rank; DCG chỉ credit occurrence đầu ở rank gốc; nDCG dùng binary unique-gold ideal; F1 per-query = harmonic của corrected P/R. Macro F1 vẫn là mean per-query F1, không đổi thành harmonic of means.

`[7,7,7]`, gold `{7}`, K=3: P=1/3, R=1, MRR=1, nDCG=1, F1=1/2. Với `[9,7,7,8]`, gold `{7,8}`, K=4: credit ở rank 2 và 4, không phải 2 và 3.

Default `RETRIEVAL_METRIC_VERSION=unique-credit-original-ranks-v2`. Replay lịch sử bằng keyword `metric_version=LEGACY_RETRIEVAL_METRIC_VERSION` (`occurrence-credit-v1`). Các ranking không trùng ID giữ nguyên số đo. Không sửa artifacts benchmark cũ.

New manifests ghi `retrieval_metric_version`. Aggregator gắn version vào retrieval CSV, ablation CSV và per-run aggregate metadata; manifest cũ thiếu version được gắn v1. Aggregator xuất từng run riêng, không pool versions; từ chối version lạ hoặc row khai báo version khác manifest. F1 kiểm tra nhất quán version kể cả row không có gold (không đưa row đó vào điểm). Downstream analysis phải group theo version và run identity; không gọi v1/v2 là cùng metric semantics.

PR này cần Claude/agy review độc lập, không tự approve/merge. Dataset/model benchmark thật không được chạy trong thay đổi này.
