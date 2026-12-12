# 16 — Thiết kế thực nghiệm

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371` · **Ngày:** 2026-12-11 · **Tác giả:** Claude
- Cơ sở:
  - RAGAs [7] (faithfulness, answer relevance, context precision/recall);
  - RAGChecker [6] (claim-level precision/recall, tách lỗi retriever và generator);
  - BEIR/nDCG/MRR và ALCE (citation precision/recall) ở [01](01-LITERATURE-REVIEW.md).
- Tái dùng `BE/evaluation/`. Không xây framework mới.

## 1. Câu hỏi nghiên cứu

| RQ | Câu hỏi | Đo bằng |
|---|---|---|
| RQ1 | Đường Memory Tree mặc định (A) so với hybrid + rerank (B) khác nhau thế nào theo loại câu hỏi? | correctness, faithfulness, citation, độ trễ, theo nhóm |
| RQ2 | Router xác định có cải thiện so với A mà không tăng độ trễ? | paired bootstrap A so với Router |
| RQ3 | Pipeline chuyên biệt (C, E) có giúp nhóm câu của nó không? | recall bằng chứng theo nhóm; correctness |
| RQ4 | VerificationStage + abstain (G) giảm trả lời không có căn cứ ở mức nào, với tỷ lệ từ chối nhầm bao nhiêu? | 3 nhóm hành vi từ chối; false-abstain |
| RQ5 | Chi phí: số lời gọi LLM, token, p50/p95 theo pipeline | trace |

## 2. Dữ liệu

- **Benchmark 300 câu** (phân bố ở [10](10-BASELINE-EVALUATION.md) §5): 150 dev, 150 held-out test.
  - Tách theo **tài liệu**: không tài liệu nào xuất hiện ở cả hai phần.
  - Đóng băng bằng `evaluation/dataset.py freeze`.
- **Corpus:** tài liệu tiếng Việt công khai hợp pháp (giáo trình mở, văn bản pháp luật công khai, tài liệu kỹ thuật mã nguồn mở), cộng tài liệu tổng hợp cho các nhóm bảng biểu và mâu thuẫn. **Không** dùng tài liệu người dùng production.
- **Nhãn:** chunk vàng theo span (đã có quy trình span → qrels R0/R1/R2), `gold_answer`, `gold_status` (`answerable/insufficient_evidence/ambiguous`), claim support cho citation.
- `corpus_v1` hiện có (30 test / 25 có vàng) giữ làm **bộ hồi quy**, không gộp vào 300.

## 3. Cấu hình so sánh (ablation công bằng)

Mọi cấu hình dùng **cùng** index, cùng embedding, cùng generator, cùng seed, cùng `top_k` cuối và cùng ngân sách context. Chỉ đổi một thành phần mỗi nấc.

| Nấc | Mô tả |
|---|---|
| M0 | BM25 |
| M1 | Dense |
| M2 | Hybrid (ensemble như prod) |
| M3 | M2 + rerank (= đường B) |
| M4 | **A: Memory Tree mặc định → M3 khi miss** (như production) |
| M5 | Router v1 (A/B/D/G) |
| M6 | M5 + C/E |
| M7 | M6 + VerificationStage có điểm + F |

Về độ công bằng:
- M4 phải có cây dựng cho đúng corpus benchmark, trong namespace riêng (EVAL-04).
- So sánh chính là **M4 so với M5**, vì production hiện là M4.
- Stack: chạy **hai** stack nếu owner duyệt.
  - Stack local miễn phí (bge-m3 + reranker local + qwen2.5 7B) để so tương đối.
  - Stack production (FPT + gpt-oss-120b) chỉ trên phần test, để báo con số tuyệt đối.

  Không trộn số hai stack trong cùng một bảng.

## 4. Chỉ số

| Lớp | Chỉ số | Có sẵn? |
|---|---|---|
| Retrieval | P@K, R@K, MRR, nDCG@K (chỉ câu có vàng), F1@K | ✓ (F1 cần thêm 3 dòng) |
| Context | context precision/recall theo RAGAs (dùng nhãn span thay judge) | Một phần |
| Answer | correctness, faithfulness (judge 0–1–2, khác họ model với generator) | ✓ |
| Từ chối | sạch / rút lại / trả lời hẳn; false-abstain trên câu có đáp án | ✓ (`--tu-choi`) + thêm false-abstain |
| Citation | citation precision, completeness, unsupported-claim rate | ✓ hàm; cần nhãn người |
| Chi phí | số lời gọi LLM, token, p50/p95 từng node | ✓ (`flush_llm_count`, trace) |

**Không nhầm retrieval F1 với answer F1.** Answer F1 (token overlap với `gold_answer`) chỉ báo cáo cho nhóm định nghĩa/số liệu ngắn, có ghi chú hạn chế với câu dài tiếng Việt.

## 5. Thống kê
- Bootstrap CI 95% (2000 mẫu, seed 20260811) cho từng chỉ số; paired bootstrap (5000) cho các so sánh chính. Có sẵn trong `evaluation/metrics.py`.
- Khai báo trước (pre-register) các so sánh chính: M4 với M5; M3 với M4 theo nhóm. Các so sánh khác là thăm dò.
- Báo cáo theo nhóm câu, không chỉ trung bình chung.
- Judge: chạy lại 2 lần để đo độ ổn định; 10% mẫu chấm tay để đo đồng thuận với judge (Cohen's κ).

## 6. Mối đe doạ tính hợp lệ
- Judge cùng họ với generator, gây thiên vị (đã ghi ở KET_QUA §3d). Phải dùng judge khác họ.
- Corpus công khai khác phân bố tài liệu thật của người dùng.
- Rò rỉ dev/test qua tài liệu: tách theo tài liệu.
- Ollama không tất định tuyệt đối (KET_QUA §3d mục 3): báo độ lệch giữa các lần chạy.
- Harness nuốt lỗi (EVAL-01): phải sửa trước khi chạy bất kỳ số nào mới.

## §R. Điều chỉnh sau review chéo (thay thế các phần mâu thuẫn ở trên)

Nguồn: [review/claude-adjudication.md](review/claude-adjudication.md).

- **Ladder không phải "một thành phần mỗi nấc".** M3→M4 đổi cả lựa chọn Memory Tree lẫn prompt trả lời (`memory/tree.py:849-942` so với `qa_chain.py:34-63`). M4→M5, M5→M6, M6→M7 đều gộp nhiều thay đổi. Gọi M4→M5 là **so sánh toàn hệ thống**. Muốn kết luận nhân quả theo thành phần thì thêm tương phản cô lập:

- M3 → M3_prompt (chỉ đổi prompt);
- M4a (Memory Tree làm bằng chứng, cùng prompt QA);
- M4b (thêm abstain);
- M5_router (chỉ router);
- C, E, F từng cái một, so với baseline **cùng ngân sách compute**.

- **Mỗi stack có index và cây riêng, đóng băng bằng manifest.** "Cùng index, embedding, generator" chỉ đúng *trong* một stack (local bge hoặc FPT). Kết quả giữa hai stack để ở hai bảng riêng.

- **Thống kê.** Đăng ký trước outcome chính, thang và biên non-inferiority, các tương phản nhóm, power hoặc minimum detectable effect. 150 câu test chia 10 nhóm chỉ còn 10–20 câu mỗi nhóm, nên báo CI nhóm rộng và không kết luận theo nhóm.

- **Nhãn người.** Mục tiêu ≥ 150 mẫu để hiệu chỉnh judge (ARES [23]), thay vì 10%. Cần quy tắc lấy mẫu và phân xử bất đồng.

- **Trích dẫn metric.**
- P@K, R@K, nDCG@K theo span gốc: BEIR [22].
- Context Relevance (không cần tham chiếu): RAGAS [7].
- Chẩn đoán mức claim (noise sensitivity, hallucination, context utilization): RAGChecker [6].
- Citation recall/precision bằng NLI: ALCE [21]. Chỉ số này khác tỷ lệ nhãn người trong `quality_metrics.py`.

- **Baseline bổ sung.** Embedding tiếng Việt (VN-MTEB [33]) và BM25 có tách từ tiếng Việt (giả thuyết của dự án; chưa có tài liệu trong REFERENCES làm căn cứ). UIT-ViQuAD [34] dùng được làm nguồn câu hỏi đọc hiểu công khai, không phải căn cứ cho tách từ.
