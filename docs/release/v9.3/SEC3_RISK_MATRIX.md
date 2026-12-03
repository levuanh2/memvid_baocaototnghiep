# SEC-3: Python dependency advisories, risk matrix

Audit 2026-12-03, `pip-audit` on `BE/requirements.txt` at integ `65d0dae` (raw output kept in the
private QA folder, `remediation/sec3/pip-audit.json`). 16 advisory ids in 7 LangChain/LangGraph
packages; rows 13–15 are aliases of one vulnerability (CVE-2026-48776), so 14 distinct issues. Exploit details are deliberately left out of this public document.

Why no upgrade in V9.3: every fix needs `langgraph` 1.x / `langgraph-checkpoint` 3.x+ / LangChain 1.x
(major versions). `requirements.txt` pins 0.2.x / 0.3.x because the 1.x line pulls in `ormsgpack`,
whose binary is blocked by Windows Application Control on the development machine. Major upgrades
are tested on a separate experimental branch (Draft PR, CI only) and are never merged into integ
without the owner's separate approval.

Reachability legend: **R** reachable from user-controlled input · **N** the affected API is not
used by the app · **P** post-compromise only (attacker already writes the app's files or database).

| # | Package (exact) | Advisory | Sev. | Path | Affected API | Used by app? | Reach | Mitigation in V9.3 | Patched | Compat. impact of patch |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | langgraph-checkpoint 2.0.21 | CVE-2025-64439 / GHSA-wwqv-p2pp-99h5 | High | direct pin; via langgraph | `JsonPlusSerializer` json-mode load (constructor revival) | Yes: SqliteSaver for ingest, mind-map, query, summary graphs; `get_state` on `/query` and `/query-resume` | **R** (treated as reachable: user text reaches graph state; json fallback not ruled out) | **#243**: `HardenedJsonPlusSerializer` revives only an allowlist of value types (json and msgpack paths); regression tests in `test_checkpoint_serde_hardening.py` | 3.0.0 | Major; needs langgraph 1.x + ormsgpack |
| 2 | langgraph-checkpoint 2.0.21 | CVE-2026-27794 / GHSA-mhr3-j7m5-c7c9 | High | as above | `BaseCache` pickle | No (no cache policy configured) | N | none needed | 4.0.0 | Major |
| 3 | langgraph-checkpoint 2.0.21 | CVE-2026-48775 / GHSA-fjqc-hq36-qh5p | Med | as above | checkpoint data modified at rest | Checkpoints file on the app volume | P | volume access limited to the app host; #243 narrows what a tampered row can do | 4.1.1 | Major |
| 4 | langgraph-checkpoint-sqlite 2.0.10 | CVE-2025-8709 / GHSA-4h97-wpxp-3757 | High | direct pin | `SqliteStore` filter SQL | No (`SqliteSaver` only, no store) | N | none needed | 2.0.11 | Minor; dependency set not verified locally (tested on the experimental branch) |
| 5 | langgraph-checkpoint-sqlite 2.0.10 | CVE-2025-64104 / GHSA-7p73-8jqx-23r8 | High | direct pin | `SqliteStore` key filter | No | N | none needed | 2.0.11 | as #4 |
| 6 | langgraph-checkpoint-sqlite 2.0.10 | CVE-2026-71433 / GHSA-47pj-3jcm-6whg | Med | direct pin | store namespace `LIKE` | No | N | none needed | 3.1.1 | Major |
| 7 | langgraph-checkpoint-sqlite 2.0.10 | CVE-2025-67644 / GHSA-9rwj-6rc7-p77c | Med | direct pin | `list()` metadata filter keys | Saver used; app passes no filter built from user input | N | none needed | 3.0.1 | Major |
| 8 | langchain 0.3.30 | CVE-2026-55443 / GHSA-gr75-jv2w-4656 | Med | direct | agent file-search middleware path confinement | No | N | none needed | 1.3.9 | Major (LangChain 1.x) |
| 9 | langchain-core 0.3.86 | CVE-2026-34070 / GHSA-qh6h-p6c9-ff54 | Med | via langchain | `load_prompt` path traversal | No | N | none needed | 1.2.22 | Major |
| 10 | langchain-core 0.3.86 | CVE-2026-26013 / GHSA-2g6r-c272-w58r | Med | via langchain | image URL fetch in OpenAI chat token counting | No (no OpenAI chat model, no `get_num_tokens` on images) | N | none needed | 1.2.11 | Major |
| 11 | langchain-text-splitters 0.3.11 | CVE-2026-41481 / GHSA-fv5p-p927-qmxr | Med | direct | `split_text_from_url` SSRF | No (uses `RecursiveCharacterTextSplitter`, `SemanticChunker`) | N | none needed | 1.1.2 | Major |
| 12 | langgraph 0.2.76 | CVE-2026-28277 / GHSA-g48c-2wqr-h844 | Med | direct | msgpack load of tampered checkpoint | Checkpoints file | P | as #3 | 1.0.10 | Major + ormsgpack |
| 13 | langgraph 0.2.76 | CVE-2026-48776 (PYSEC-2026-2194) | Med | direct | SDK client URL path | No | N | none needed | 0.3.15 (SDK) | — |
| 14 | langgraph-sdk 0.1.74 | GHSA-w39p-vh2g-g8g5 (PYSEC-2026-2194) | Med | via langgraph | SDK client URL path | No (SDK never imported) | N | none needed | 0.3.15 | Minor |
| 15 | langgraph-sdk 0.1.74 | PYSEC-2026-2575 | Med | via langgraph | as #14 | No | N | none needed | 0.3.15 | Minor |
| 16 | langgraph-sdk 0.1.74 | GHSA-fvww-7h3r-vfhp (PYSEC-2026-4240) | Med | via langgraph | server auth decorator actions | No (no LangGraph server) | N | none needed | 0.4.4 | Minor |

Severity is the advisory's own rating where given; "Med" where the advisory gives none.

## Related finding (not an advisory)

`FAISS.load_local(..., allow_dangerous_deserialization=True)` in
`BE/app/domains/vectorstore/persistence.py:331` and `store.py:415` unpickles the vector index from
the app volume / the private Storage `index/` prefix. Not reachable from user input; it is a
post-compromise risk of the same class as #3/#12 (write access to Storage or the volume is needed).
Mitigation: Storage secret key only on the app host; index prefix not writable by users. Tracked
for V9.4 (signed index manifest or a non-pickle format).

## Decision

- **#1 is the only reachable serious finding. It is a V9.3 blocker until #243 is merged.** After the
  merge it is mitigated, not fixed; the real fix is the major upgrade.
- **Production note:** `main` carries the same unhardened checkpointer. The mitigation reaches
  production only through the owner-approved release merge.
- #2, #4–#11, #13–#16: **not reachable**. Risk accepted for V9.3, time-limited: **expires
  2027-03-31** or at the V9.4 release, whichever is first. Re-run `pip-audit` before each release;
  a new advisory or a code change that starts using any listed API ends the acceptance.
- #3, #12 and the FAISS item: **post-compromise only**. Accepted on the same terms.
- Owner of the acceptance: the project owner. Re-check: next release candidate.

## Experimental upgrade branch

`exp/v93-sec3-major-upgrade`: `langgraph` 1.x, `langgraph-checkpoint` / `-sqlite` latest,
LangChain 1.x. Draft PR, CI (Linux) only; never merged into integ without separate approval.
Expected compatibility work: import moves in LangChain 1.x, the `ormsgpack` serializer, checkpoint
schema, and the Windows Application Control exception for development.
