## The restore drill must run on production's PostgreSQL major version (V9.6 closeout)

The owner decided on 2026-12-06 not to create a hosted test project. GATE-1 then rests on the
drill in CI.

**The gap:** that drill (`tests/test_pg_restore_drill_live.py`) ran only against the PostgreSQL
16 service on port 5432, with the runner's pg_dump 16. Production is PostgreSQL 17, and
pg_dump 16 refuses a 17 server, so a "green drill" said nothing about restoring a production
dump.

**The fix:** the backend integration job now also runs the drill against the PostgreSQL 17
service on port 5433, with client 17 from PGDG. The step fails if:
- the server or pg_dump is not 17;
- any drill test skips.

Its junit is uploaded next to `backend-junit.xml`.

**Lesson:** "the drill passed" only means something if it ran on the same major version as
the thing it claims to protect. Check both the client and the server version.

This does **not** make GATE-1 PASS: no hosted test project exists, and that limit is recorded
for the owner to accept separately.
