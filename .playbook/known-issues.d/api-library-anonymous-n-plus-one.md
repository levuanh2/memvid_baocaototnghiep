# Library read made one anonymous-owner query per document

**Symptom (2026-12-10):** on a disposable local PostgreSQL 16 database,
`GET /api/library` executed 212 SQL statements for a 200-document user.
The document stage alone executed 201 statements. At 170 ms per production
round trip, this implies roughly 34 seconds of database latency for that stage.

**Root cause:** `all_rows()` converted every `Document` with `_row()`; `_row()`
called `anonymous_user_id()` for each row. That function cached a found user ID,
but an absent anonymous account was queried again on every call. The existing
batch tests stubbed the repository, so they did not observe the SQL count.

**Fix:** `all_rows()` looks up the anonymous ID once and passes it to each
conversion. The `None` value still means no anonymous user. The output for all
documents is unchanged. The real PostgreSQL regression uses 0, 10, 50 and 200
documents and asserts the count stays bounded at 13 for nonempty libraries.
The same test checks response shape and the opt-in profiler's stage output.

**Prevention:** when a row conversion calls a repository function, test SQL
statement count against growing row counts, including the missing-row case.
See `docs/perf/API_PROFILE_LIBRARY.md` for the five-run before/after medians.
