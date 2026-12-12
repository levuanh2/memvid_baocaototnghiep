# Progress / handoff

> Cập nhật quyền: kết nối đã đăng được review COMMENT #6314644052 trên PR #299. Các ghi nhận 403 dưới đây mô tả lần bàn giao trước; xem HANDOFF-UPDATE.md cho trạng thái mới.

Ngày 2026-12-13, Asia/Saigon. Base `62673b2d1c5c4196e164e45b7d53291328bc8e33`. Owner: Codex Business. Worktree `codex-qa`, branch `codex/mr-r3-independent-qa`; review branches ở detached worktrees riêng.

FILES: chỉ `BE/evaluation/independent_qa/**`, `BE/tests/test_codex_*.py`, `BE/tests/_codex_offline.py`, `BE/tests/fixtures/codex_evidence_acceptance.json`, `docs/research/modular-rag/round3/codex-independent/**`, hai playbook .d entries tên riêng `codex-mr-r3-independent-qa.md`.
DO NOT TOUCH: implementation files Claude, production stores, integration/main refs, deployment flags/protection.

## Đã hoàn thành trong phạm vi offline

- Fetch repo, open PRs, đọc Round 1/2 artifacts và metadata #285–#297; integration vẫn exact Round 2 SHA khi tạo nhánh.
- Venv riêng, cài requirements, protobuf generation thành công. Python 3.12.16 / torch 2.5.1+cpu; không model weights download. Resolver trả pymupdf4llm 2.0 không có import module, nên local verification dùng 0.3.4; requirements repo không sửa.
- Targeted Round 2: 128 passed. New independent QA: 88 passed, 6 strict xfails sau khi thêm network-denial và candidate-manifest controls; final selection được ghi trong evidence.
- Oracle L2/IP/cosine đối chiếu FAISS thật, 11 static fixtures + snapshot race; benchmark 11 repeat.
- Dataset validator + corruption controls; HITL graph 5×3 + OFF; cache races; scope/prompt control-plane; SQLite restore drills; numerical metrics; mutation controls.
- Review #298/#299 exact SHA; phát hiện P1 PR299-EVAL-AUTH. Spec Round 4 provisional, chưa triển khai router/verifier.
- Không có conflict file production: chỉ file mới. Không tự merge/approve QA.

## Reproduce

Từ root repo (venv có `BE/requirements.txt`; không cần model weights cho new QA):

```bash
cd BE
python scripts/build_proto.py
python -m pytest -q tests/test_codex_*.py
python -m pytest -q --runxfail tests/test_codex_scoped_oracle.py tests/test_codex_races.py tests/test_codex_security_hitl.py tests/test_codex_checkpoint_metrics.py
```

Lệnh `--runxfail` cố ý đỏ tại known failures; dùng để inspect reproduction, không official PASS. Mỗi strict-xfail có mã finding và phải chuyển thành regression pass sau fix, không xóa assertion.

```bash
PYTHONPATH=BE python -m evaluation.independent_qa.scoped_oracle --repeats 11
PYTHONPATH=BE python -m evaluation.independent_qa.dataset_audit reports/evaluation/datasets/corpus_v2
```

Lệnh dataset hiện exit 2 / NOT RUN vì thiếu dữ liệu thật. Không dùng validator fixture làm benchmark hoàn thành.

## Chưa hoàn thành / bàn giao

Xem BLOCKERS: full suite bị auto-review chặn, không final PASS; PostgreSQL/Redis multiworker chưa chạy local; dataset/human review/model benchmark chưa có; implementation acceptance chưa chạy; GitHub write thiếu quyền; PR chưa tạo và Claude chưa xác nhận nhận review. Các status trong executive summary/readiness là trạng thái thực tế, không tuyên bố cả mission đã hoàn thành.

Không có continuous monitoring sau phiên này. Trước task tiếp: fetch lại, kiểm open PR/head/base và file ownership; nếu SHA đổi thì review delta, không dùng verdict cũ. Giữ mọi production restrictions trong owner brief.
