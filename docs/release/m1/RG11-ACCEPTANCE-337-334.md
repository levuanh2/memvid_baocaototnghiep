# RG-11 acceptance slice: #337 composed with the #334 writer

Asked by Dot Business on #330 (comment 7715269676). Isolated, synthetic data only. This is
evidence for review, **not release authority**: no merge, no deploy, no flag change outside the
tests, no production data, and **no claim about cross-version rollback** (still BLOCKED until a
trusted prior release record exists).

## What was tested (exact inputs, M1-PD-004)

Every input is resolvable on GitHub and bound in `evidence/rg11-acceptance-337-334-binding.json`.

| Input | Ref |
|---|---|
| Base | `integ/modular-rag` `3d8e1b7ea7d2422350ac218ca1142865387badd6` |
| Writer (#334, pinned) | `790139a01939e8ca10a0e19c1baf7e0cfb2ef8cc` |
| Guard (#337) | `0944fa4bda8586ee55163ce76d56d060bfe14d17` |
| Composed app commit | `f82f3c6c71636f187a1533d897cad5572028ac75` |
| **Composed app tree** | **`a1feacaf192bb14a40a63edafc633a48548e6e66`** |
| Overlay commit (adds only the two test files below) | `544358c7b7bc5216c4701b8cd625e004b84783ae`, tree `a41d97262f0f07b7ff86333a4b53f761ab140aa1` |
| Test-only branch (never merged, no CI trigger) | `claude/m1-rg11-composed-337-334` at the overlay commit |
| Overlay source | #330 `72e187ae782059bd70355b7fbdcb0413a9f3872c` |

Recipe: `BE/scripts/m1_compose_candidate.sh BASE WRITER GUARD OVERLAY_SOURCE NEW_DIR` (fixed
author, committer, dates and messages). Running it twice gave the same commit ids; anyone with
the four source commits gets the same ids. The overlay files are byte-equal to #330's
(`_m1_release.py` blob `6408b813`, sha256 `8130ae83…2ab03`;
`test_m1_stored_publication_acceptance.py` blob `11cc3ff4`, sha256 `662635b2…a217`).

Both deltas are in the shared `BE/app/main.py` (+12/-4 against the base): the #337 line in
`_query_delivery_result` (`if "_publication" not in result and not _evidence_gate_on(): return
public`) and the three #334 lines in export ownership. Apart from `main.py` the composed tree only
adds #337's and #334's own tests.

The in-process tests ran from a clean checkout of the overlay commit (no untracked files before
or after). The reader harness ran on the composed app commit and now records the candidate and
known-good trees and its own sha256 and git blob in each report (`inputs`). The first run of
this slice used an unpushed commit with the same tree (`603c9adc`) and files outside the tree;
its reports are replaced by these.

## Results on the composed tree

### 1. Protected stored publication metadata (in-process, real SQLite job store)

`BE/tests/test_m1_stored_publication_acceptance.py`. Each check seeds a fake owner-scoped
query job whose result carries `_publication` (contract `evidence-publication-v2`, a proof
whose scope and data version are not current) and a marker string W. The read is only through
the fixed candidate contract, `GET /query-status/<id>`, with `RAG_EVIDENCE_GATE=0` set inside
the test and `USE_SQLITE_JOBS=1`.

| Check | Composed tree | `integ` base (#330 head) |
|---|---|---|
| Protected record read with the gate off | withheld: HTTP 200, `result.status` 403, `evidence_status` `INVALID_SCOPE`, no W, no `_publication` | **served raw (RG-11)**, strict xfail |
| Same after supported writes (`update_job` progress / current node / status, `cleanup_terminal_jobs`, `_run_jobs_maintenance`) | `_publication` kept byte-equal in the store; read withheld | served raw, strict xfail |
| Same after capture and restore (`scripts/backup.sh`, then `restore.sh --yes` on a `make_data_host` copy) | `_publication` kept byte-equal; a job made after the capture is gone; `PRAGMA integrity_check` ok; read withheld | served raw, strict xfail |
| Control: supported writes keep the metadata in the store | pass | pass |
| Legitimate read: legacy record with no `_publication`, gate off | served | served |
| Legitimate read: protected record whose proof is current (scope check and data version stubbed as current) | served, metadata stripped | served |
| Denial: other user on `/query-status` and timeline | 404 | 404 |
| Denial: no identity on both | 401 | 401 |

The withheld check requires the exact fixed block below; a negative test shows that a missing,
empty or different result fails it. Legitimate reads compare the whole public result.

```
{"status": "done", "result": {"payload": {"error": "Không thể xác minh phạm vi tài liệu cho câu hỏi này.",
  "evidence_status": "INVALID_SCOPE"}, "status": 403}, "error": null, "usage": null}
```

On the overlay tree: 15 passed (`--runxfail`), these 10 plus #337's and #334's own tests
(JUnit in `evidence/rg11-acceptance-337-334-inprocess-junit.xml`). On #330's `integ` base: 7
passed and the 3 RG-11 checks are strict xfails.

A missing, unchanged or legacy tag is never treated as provenance here: the only "served"
cases are a record with no publication metadata at all (the legacy contract) and one whose
proof is made current by stubs. The prior failure was not reproduced on real data; the W marker
is synthetic.

### 2. Timeline (`/jobs/<id>/timeline`)

A separate log-event projection, so it is checked on its own:

- Owner-scoped: other user 404, no identity 401 (same `_load_owned_job` check as the job).
- Output keys are exactly `job_id, job_type, status, progress, events, totals`. It never
  includes the job result.
- Events are `{node, status, duration_ms, ts, metadata}`. Events logged with an answer,
  a question, a nested payload and `_publication` in their metadata came back with only keys
  from `app/log_privacy` (flags, numbers, codes, `error_class`); no W and no `_publication`.

Not verified: metadata written by every real graph node, and any other log consumer. Those stay
with the timeline's own gate.

### 3. Reader harness, same SHA on both sides (mock writer)

`scripts/m1_rollback_reader.py --candidate compose --known-good compose --writer-graphs mock`
with `RAG_EVIDENCE_GATE` off and on. Each reader gets its own Postgres clone and data copy; the
RG-11 rows force the gate off on their own copies.

| Gate | Result | RG-11 | Rows | Reader DB writes |
|---|---|---|---|---|
| off | `pass` | `closed` (2 of 2 compatible) | 18 compatible, 5 denied as expected | none |
| on | `pass` | `closed` | 18 compatible, 5 denied as expected | none |

Coverage complete (document, query job, mind map, export job and PDF, second user, withheld
probe). New authorized export works: submit 202, status done, owner download by token and by
bearer 200 PDF (57,500 bytes); other user status 404 and download 401; anonymous download 401.
On the same harness, `790139a` alone gave `violation` with RG-11 open
(`REHEARSAL-790139a.md`).

Evidence: `evidence/rg11-acceptance-337-334-gate-{off,on}.json`; their sha256 values are in the
binding record.

Same SHA on both sides means this shows the composed candidate reads its own data correctly. It
says nothing about rolling back to an earlier release.

## Follow-up for this PR

When #337 (or an equivalent) lands in `integ/modular-rag`, the three `RG11` strict xfails in
`test_m1_stored_publication_acceptance.py` turn into failures and are removed in one push,
together with the #334 xfails.

Self-review only. Independent review by Personal Dot is still needed; M1 stays BLOCKED on
RG-01 and on the missing trusted prior release.
