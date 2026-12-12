# 10 — Baseline evaluation

- **SHA:** `dd3427e120c80552851236fbe23e99a039761371` · **Ngày:** 2026-12-11 · **Tác giả:** Claude
- Nghiên cứu tham chiếu: RAGAs [7], RAGChecker [6]; định nghĩa P@K/R@K/MRR/nDCG theo [01](01-LITERATURE-REVIEW.md).
- **Nguyên tắc:** không có số nào trong tài liệu này được ước lượng. Số nào không đo được thì ghi "không chạy" kèm lý do.

## 1. Harness hiện có (`BE/evaluation/`)

| Khả năng | Có? | Bằng chứng |
|---|---|---|
| Dataset đóng băng có hash (dataset/split/annotation/corpus) | ✓ | `evaluation/dataset.py:154-326` |
| Ground truth chunk theo từng biểu diễn index (qrels R0/R1/R2) | ✓ | `evaluation/evidence.py`, `representation_qrels.jsonl` (273 dòng) |
| Precision@K, Recall@K, MRR, nDCG@K | ✓ | `evaluation/metrics.py:9-31` |
| Loại câu không có chunk vàng khỏi trung bình truy hồi | ✓ | `metrics.py:9-21`, `runner.py:100-113` |
| Bootstrap CI 95% và paired bootstrap | ✓ | `metrics.py:45-63` |
| Answer correctness, faithfulness (LLM judge 0–1–2) | ✓ | `evaluation/judge.py:85-246` |
| Chấm từ chối (câu không trả lời được) | ✓ | `judge.py:112`, `--tu-choi` |
| Citation precision/completeness từ **nhãn người** | ✓ (hàm) | `evaluation/quality_metrics.py:6-17` |
| Trace theo truy vấn, manifest tái lập, sức khoẻ index | ✓ | `trace.py`, `reproducibility.py`, `suc_khoe_index.py` |
| Retrieval F1 | ✗ (tính được từ P/R) | — |
| Chạy graph production thật | **✗** | `adapters.py:124` là pipeline riêng (INV-05) |

Dữ liệu (`reports/evaluation/`) **không nằm trong git**. Bộ `corpus_v1` có 55 truy vấn, 3 tài liệu đủ điều kiện, 89 đoạn bằng chứng, 77 nhãn trích dẫn. Bộ test có 30 truy vấn, trong đó 25 có chunk vàng.

## 2. Kết quả đã có (tháng 8/2026, cấu hình KHÁC production)

Nguồn: `docs/KET_QUA_THUC_NGHIEM.md` §3 và §3d. Stack lúc đó:
- embedding `BAAI/bge-m3` local;
- reranker `bge-reranker-v2-m3` local;
- sinh câu trả lời bằng `qwen2.5:7b-instruct` (Ollama);
- n = 25.

| Nấc | recall@6 | MRR | nDCG@6 | **F1@6 (tính mới, cùng lần chạy)** | đúng (0–2) | trung thành (0–2) |
|---|---|---|---|---|---|---|
| E0 BM25 | 0.837 | 0.747 | 0.733 | 0.291 [0.246–0.338] | 1.880 | 1.720 |
| E1 FAISS | 0.697 | 0.673 | 0.638 | 0.247 [0.189–0.298] | 1.640 | 1.680 |
| E2 hybrid RRF | 0.783 | 0.821 | 0.765 | 0.276 [0.226–0.327] | 1.640 | 1.720 |
| E3 + rerank | **0.903** | **0.920** | **0.892** | **0.319** [0.276–0.366] | 1.800 | 1.840 |
| E4–E7 | = E3 | = E3 | 0.893 | 0.319 | 1.72–1.80 | 1.80–1.84 |

**F1@6** được tính lại hôm nay từ `reports/evaluation/results/retrieval_results.csv`, trên các run `*_R1` có recall khớp đúng bảng đã công bố. Script nằm ở scratchpad của phiên, dùng `bootstrap_ci` của harness với seed 20260811. Định nghĩa: mỗi câu lấy trung bình điều hoà của P@6 và R@6, sau đó lấy trung bình trên 25 câu có chunk vàng. F1@6 thấp vì mỗi câu chỉ có 1–2 chunk vàng, nên P@6 bị chặn trên khoảng 0.17–0.33. Không so được F1@6 này với **answer F1** (token overlap với `gold_answer`), vốn chưa được cài đặt.

Paired bootstrap trong `KET_QUA_THUC_NGHIEM.md` §3d: không cặp nấc nào có CI chênh lệch "đúng" tách khỏi 0 ở n = 25.

### Vì sao không dùng được bảng này làm baseline production
- Production dùng **FPT Vietnamese_Embedding**, FPT rerank và gpt-oss-120b. Bảng dùng bge-m3 local và qwen 7B.
- Production chạy **Memory Tree trước**. Bảng ghi Memory Tree "hit 0/30" vì kho cây không chứa corpus nghiên cứu (§3b của tài liệu đó). Vậy đường chính của production **chưa từng được đo**.
- NLI, CRAG, HITL OFF trên production. Bảng đo cả bốn nấc đó.

## 3. Chạy lại hôm nay trên SHA hiện tại

| Thử | Kết quả | Lý do |
|---|---|---|
| E0 BM25 trên `R1_structure`, sinh bằng Ollama local (không provider trả phí; log ghi `Active providers: ['ollama']`) | **Không hợp lệ.** 30/30 câu lỗi `ModuleNotFoundError: No module named 'langchain_classic'`, nhưng runner vẫn ghi `aggregate_metrics.json` toàn 0 và **thoát mã 0** | Môi trường Python local thiếu `langchain-classic` (đã ghi ở `docs/BENCHMARK.md`). Không cài vì cài package là tải về, cần owner đồng ý |
| E1–E3 | **Không chạy** | `BAAI/bge-m3` và `bge-reranker-v2-m3` không còn trong cache HuggingFace của máy; cấu hình cấm thay model khác (`PHASE_4C_COMMANDS.md` §2) |
| Đường production (FPT embedding/rerank, gpt-oss-120b) | **Không chạy** | API trả phí; brief cấm |
| Memory Tree trên corpus nghiên cứu | **Không chạy** | Chưa có cây cho 3 tài liệu corpus; dựng cây cần LLM |

Bản ghi lần chạy hỏng (để đối chiếu, không dùng làm số): `manifest.json` ghi `git_commit=dd3427e1…`, `dataset_hash=0abdf63c…`. Hash này **khác** `dataset_hash=7e9fe96f…` ghi trong `KET_QUA_THUC_NGHIEM.md`. Review Codex chỉ ra: manifest của chính các run R1 dùng cho bảng công bố cũng đã ghi `0abdf63c…`, nên lệch nằm giữa *tài liệu công bố* và *run đã lưu trữ*, chưa chứng minh dataset bị sửa sau đó. Thư mục dataset có `_backup-20260825-125527/`; cần đối chiếu từng manifest trước khi so số mới với số cũ (EVAL-05).

## 4. Findings

| ID | Phát hiện | Ưu tiên | Bằng chứng | Đề xuất | Kiểm chứng | Acceptance |
|---|---|---|---|---|---|---|
| EVAL-01 | Runner nuốt lỗi từng câu, vẫn tổng hợp toàn 0 và thoát 0. Một run hỏng trông như baseline thật | P1 | Lần chạy §3; `BE/evaluation/runner.py:108-113` bắt mọi exception, ghi `trace.error` rồi vẫn tính metric trên `final_evidence_ids=[]` | Runner trả mã ≠ 0 và không ghi aggregate khi có câu `error`; aggregate ghi `n_errors` | Test: adapter ném lỗi → `run()` raise | Test xanh; không còn run toàn 0 mà exit 0 |
| EVAL-02 | Quan sát môi trường (không phải lỗi repo đã xác minh): máy dev của Claude thiếu `langchain_classic` và model cache, nên không tái lập được | P1 | §3; `docs/BENCHMARK.md` | Lockfile riêng cho evaluation + lệnh preflight kiểm model/dep trước khi chạy | Preflight trên máy sạch | Preflight báo thiếu trước khi chạy |
| EVAL-03 | Harness không chạy graph production (INV-05) | P1 | `adapters.py:124-212` | Adapter `GraphEvaluationAdapter` gọi `build_query_graph` với stub provider cố định | Parity test với pipeline cũ trên E0–E3 | Cùng `final_evidence_ids` |
| EVAL-04 | Benchmark đã công bố có **0/30** lượt trúng Memory Tree (`KET_QUA_THUC_NGHIEM.md:120`), nên đường được prod thử đầu tiên chưa được đo *trong benchmark này* | P0 (cho luận văn) | `KET_QUA_THUC_NGHIEM.md` §3b | Dựng cây cho corpus nghiên cứu trong **namespace riêng** (không chung kho app), thêm nấc "M: Memory Tree mặc định như production" | Run có `memory_tree.hit > 0` | Có số cho đường production |
| EVAL-05 | Lệch provenance **ngay trong kết quả đã lưu trữ**: tài liệu công bố hash `7e9fe96f…` (`KET_QUA_THUC_NGHIEM.md:19`), nhưng manifest của các run R1 dùng cho bảng (vd E0 `56558e6543cd`) ghi `0abdf63c…`. Chưa chứng minh dataset bị sửa sau đó | P1 (nâng theo review Codex) | §3 | Ghi lại lịch sử thay đổi dataset; đóng băng lại thành `corpus_v1.1` nếu đã sửa | So `dataset_manifest.json` với bản backup | Mỗi bảng số gắn đúng một hash |
| EVAL-06 | n = 25, 3 tài liệu: CI chênh lệch paired của answer correctness đều vắt qua 0 (`KET_QUA_THUC_NGHIEM.md:211-225`). 300 câu là **mục tiêu**, cỡ mẫu thật phải do power analysis quyết | P1 | §2 | Benchmark 300 câu ([16](16-EXPERIMENTAL-DESIGN.md)) | Power analysis trên paired diff | CI chênh lệch đủ hẹp để kết luận ở các nấc chính |

## 5. Đề xuất benchmark 300 câu (tóm tắt; chi tiết ở 16)

| Loại | dev | test | Ghi chú |
|---|---|---|---|
| Định nghĩa | 20 | 20 | |
| So sánh (trong một tài liệu) | 15 | 15 | |
| Multi-hop | 15 | 15 | ≥ 2 đoạn vàng bắt buộc |
| Tóm tắt / ý chính | 15 | 15 | Đo Memory Tree |
| Follow-up (đa lượt) | 15 | 15 | Kèm lượt trước cố định |
| Không có bằng chứng | 15 | 15 | Đo từ chối, 3 nhóm hành vi |
| Mâu thuẫn | 10 | 10 | Cặp đoạn mâu thuẫn có nhãn |
| Số liệu | 15 | 15 | |
| Bảng biểu | 10 | 10 | Cần tài liệu có bảng |
| Cross-document | 20 | 20 | ≥ 2 tài liệu |
| **Tổng** | **150** | **150** | Tách theo **tài liệu** để tránh rò |

Nguồn tài liệu: chỉ tài liệu công khai hợp pháp tiếng Việt hoặc tổng hợp. **Không** dùng tài liệu riêng tư trên production khi chưa có quyền.

## 6. Verified / Inferences / Unknowns
- **Verified:** số ở §2 (đối chiếu file kết quả lưu sẵn); F1@6 tính hôm nay; lỗi lần chạy §3.
- **Inferences:** bảng tháng 8 không đại diện cho production (do khác stack và khác đường chạy).
- **Unknowns:** chất lượng thật của đường production. Cần owner chọn cách đo ([00](00-EXECUTIVE-SUMMARY.md) §Quyết định).
