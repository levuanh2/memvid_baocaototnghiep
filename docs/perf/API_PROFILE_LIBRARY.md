# API library and progress profile

Measured on 2026-12-10 against a disposable local PostgreSQL 16 database on loopback (port 55432), migrated to the branch's Alembic head. Synthetic data had one user and 0, 10, 50, or 200 completed documents; no quiz, mastery, review, or generation artifacts. The fixture forces an anonymous-owner lookup miss to exercise the failure mode regardless of other test data. The Flask test client called each endpoint five times per variant. Values are the median PostgreSQL statement count / median wall time in milliseconds. The baseline functions were loaded from commit `bc67fb7` into isolated modules against the same database and user. Each library sample invalidated the short document cache, so these are cold-cache figures. The profiler's SQLAlchemy event counts PostgreSQL statements but never logs SQL or parameters. SQLite summary and mind-map reads are included in stage milliseconds but excluded from the SQL count. Times include local Python processing, PostgreSQL, and loopback transport; baseline and patched variants ran alternately in one process.

| Documents | Endpoint | Stage | Before: queries / ms | After: queries / ms |
| ---: | --- | --- | ---: | ---: |
| 0 | library | auth | 0 / 0.0 | 0 / 0.0 |
| 0 | library | documents | 1 / 4.0 | 1 / 3.7 |
| 0 | library | summaries | 0 / 2.3 | 0 / 1.9 |
| 0 | library | mindmaps | 0 / 1.9 | 0 / 1.5 |
| 0 | library | ai_counts | 3 / 8.3 | 3 / 7.4 |
| 0 | library | languages | 0 / 0.0 | 0 / 0.0 |
| 0 | library | knowledge | 6 / 10.9 | 6 / 9.6 |
| 0 | library | collections | 1 / 4.4 | 1 / 4.7 |
| 0 | library | total | 11 / 32.7 | 11 / 29.6 |
| 0 | overview | auth | 0 / 0.0 | 0 / 0.0 |
| 0 | overview | overview | 7 / 13.8 | 4 / 11.7 |
| 0 | overview | total | 7 / 14.0 | 4 / 11.9 |
| 0 | concepts | auth | 0 / 0.0 | 0 / 0.0 |
| 0 | concepts | concepts | 1 / 3.8 | 1 / 3.9 |
| 0 | concepts | total | 1 / 4.0 | 1 / 4.1 |
| 0 | attempts | auth | 0 / 0.0 | 0 / 0.0 |
| 0 | attempts | attempts | 1 / 4.6 | 1 / 3.9 |
| 0 | attempts | total | 1 / 4.9 | 1 / 4.1 |
| 0 | weekly | auth | 0 / 0.0 | 0 / 0.0 |
| 0 | weekly | activity | 5 / 12.5 | 4 / 10.6 |
| 0 | weekly | total | 5 / 12.8 | 4 / 11.0 |
| 10 | library | auth | 0 / 0.0 | 0 / 0.0 |
| 10 | library | documents | 11 / 37.2 | 2 / 7.7 |
| 10 | library | summaries | 0 / 2.0 | 0 / 2.0 |
| 10 | library | mindmaps | 0 / 1.5 | 0 / 1.5 |
| 10 | library | ai_counts | 3 / 7.3 | 3 / 7.9 |
| 10 | library | languages | 1 / 4.1 | 1 / 4.1 |
| 10 | library | knowledge | 6 / 9.5 | 6 / 10.3 |
| 10 | library | collections | 1 / 4.2 | 1 / 3.5 |
| 10 | library | total | 22 / 69.2 | 13 / 38.5 |
| 10 | overview | auth | 0 / 0.0 | 0 / 0.0 |
| 10 | overview | overview | 7 / 12.5 | 4 / 9.9 |
| 10 | overview | total | 7 / 12.7 | 4 / 10.1 |
| 10 | concepts | auth | 0 / 0.0 | 0 / 0.0 |
| 10 | concepts | concepts | 1 / 4.5 | 1 / 4.0 |
| 10 | concepts | total | 1 / 4.7 | 1 / 4.1 |
| 10 | attempts | auth | 0 / 0.0 | 0 / 0.0 |
| 10 | attempts | attempts | 1 / 4.0 | 1 / 4.1 |
| 10 | attempts | total | 1 / 4.2 | 1 / 4.6 |
| 10 | weekly | auth | 0 / 0.0 | 0 / 0.0 |
| 10 | weekly | activity | 5 / 11.8 | 4 / 11.1 |
| 10 | weekly | total | 5 / 12.1 | 4 / 11.4 |
| 50 | library | auth | 0 / 0.0 | 0 / 0.0 |
| 50 | library | documents | 51 / 160.5 | 2 / 9.0 |
| 50 | library | summaries | 0 / 2.1 | 0 / 1.9 |
| 50 | library | mindmaps | 0 / 1.6 | 0 / 1.6 |
| 50 | library | ai_counts | 3 / 7.2 | 3 / 7.8 |
| 50 | library | languages | 1 / 4.0 | 1 / 4.7 |
| 50 | library | knowledge | 6 / 10.0 | 6 / 11.3 |
| 50 | library | collections | 1 / 3.7 | 1 / 3.8 |
| 50 | library | total | 62 / 193.0 | 13 / 43.6 |
| 50 | overview | auth | 0 / 0.0 | 0 / 0.0 |
| 50 | overview | overview | 7 / 13.1 | 4 / 10.7 |
| 50 | overview | total | 7 / 13.4 | 4 / 11.0 |
| 50 | concepts | auth | 0 / 0.0 | 0 / 0.0 |
| 50 | concepts | concepts | 1 / 3.9 | 1 / 4.3 |
| 50 | concepts | total | 1 / 4.2 | 1 / 4.5 |
| 50 | attempts | auth | 0 / 0.0 | 0 / 0.0 |
| 50 | attempts | attempts | 1 / 4.2 | 1 / 4.0 |
| 50 | attempts | total | 1 / 4.4 | 1 / 4.2 |
| 50 | weekly | auth | 0 / 0.0 | 0 / 0.0 |
| 50 | weekly | activity | 5 / 13.4 | 4 / 11.7 |
| 50 | weekly | total | 5 / 13.6 | 4 / 12.0 |
| 200 | library | auth | 0 / 0.0 | 0 / 0.0 |
| 200 | library | documents | 201 / 681.5 | 2 / 13.2 |
| 200 | library | summaries | 0 / 2.0 | 0 / 2.0 |
| 200 | library | mindmaps | 0 / 1.5 | 0 / 1.6 |
| 200 | library | ai_counts | 3 / 7.1 | 3 / 7.3 |
| 200 | library | languages | 1 / 6.1 | 1 / 6.5 |
| 200 | library | knowledge | 6 / 9.6 | 6 / 8.9 |
| 200 | library | collections | 1 / 3.6 | 1 / 4.6 |
| 200 | library | total | 212 / 721.3 | 13 / 53.7 |
| 200 | overview | auth | 0 / 0.0 | 0 / 0.0 |
| 200 | overview | overview | 7 / 19.9 | 4 / 11.1 |
| 200 | overview | total | 7 / 20.2 | 4 / 11.4 |
| 200 | concepts | auth | 0 / 0.0 | 0 / 0.0 |
| 200 | concepts | concepts | 1 / 4.3 | 1 / 3.4 |
| 200 | concepts | total | 1 / 4.5 | 1 / 3.6 |
| 200 | attempts | auth | 0 / 0.0 | 0 / 0.0 |
| 200 | attempts | attempts | 1 / 3.6 | 1 / 4.0 |
| 200 | attempts | total | 1 / 3.8 | 1 / 4.2 |
| 200 | weekly | auth | 0 / 0.0 | 0 / 0.0 |
| 200 | weekly | activity | 5 / 19.5 | 4 / 15.4 |
| 200 | weekly | total | 5 / 19.8 | 4 / 15.7 |

At the documented 170 ms production database round trip, the SQL-count component of the 200-document library request falls from approximately **36.0 s** (212 × 170 ms) to **2.2 s** (13 × 170 ms). Overview falls from 1.19 s to 0.68 s; weekly from 0.85 s to 0.68 s. These are latency estimates from statement count, not measured production times. Connections, server processing, SQLite summary and mind-map reads, and response serialization can add time.

## Findings and changes

- **Library N+1:** `all_rows()` called `anonymous_user_id()` from `_row()` once per document. When the anonymous account was absent, the lookup of that absent row was repeated for every document. `all_rows()` now resolves the anonymous ID once and passes it into each row conversion. The document response and anonymous-owner semantics remain the same.
- **Progress overview:** four independent scalar aggregates (document count, completed graded count, mean percentage, review-plan count) now share one SQL statement. The grouped quiz and attempt counts and concept query retain their predicates and output.
- **Weekly progress:** activity already loaded the user's documents, then `terminal_jobs()` loaded them again. It now passes those rows into `terminal_jobs()`, saving one statement without changing the transaction scope. The activity queries load only the document, quiz, and attempt columns used to build events.
- **Other routes:** concepts and attempts each issue one SQL statement in this fixture. Their ORM queries now load only response fields, avoiding submit fingerprints and grading claim columns in the 200-attempt history. The library still has six sequential knowledge statements and three AI-count statements; those are constant with document count. No extra light library variant was added because the measured N+1 and overview/weekly round trips gave a direct fix while the current consumers rely on the full shape.

## Profiling

Set `API_PROFILE_ENABLED=1` on a local backend and call the endpoints. The logger `app.api_profile` emits one line per stage and total with only endpoint or stage name, a random request ID, milliseconds, and statement count. The counter is request-local under concurrent threads and does not include SQL text, bind values, tokens, email, document content, or titles. It is off by default. The library stages are auth, documents, summaries, mindmaps, AI counts, languages, knowledge, and collections. The progress routes expose auth and their service stage.

Reproduce the synthetic benchmark locally with a disposable `*_test` PostgreSQL database and `TEST_DATABASE_URL` set:

```powershell
cd BE
python -m scripts.setup_test_db
$env:API_PROFILE_BENCHMARK = '1'
python -m pytest -q -s tests/test_api_profile.py
```

The benchmark flag loads baseline code via `git show bc67fb7:...`. Without that flag, the test still asserts bounded query counts and response shape. No production database or migration was used.

## How much of this reaches production (unverified)

The library N+1 only happens while the anonymous system account is **absent**: a found ID is
cached in-process. Whether production has that account was not checked (no SQL against
production in this task). `all_rows()` also keeps a short in-process cache of document rows, so
only cache misses pay the per-row cost. The 212 → 13 figure is therefore the worst case. The
overview (7 → 4) and weekly (5 → 4) savings apply on every request.

Measure on production after deploy with `API_PROFILE_ENABLED=1` on one instance for a short
window: the log lines carry stage, milliseconds and statement count only.
