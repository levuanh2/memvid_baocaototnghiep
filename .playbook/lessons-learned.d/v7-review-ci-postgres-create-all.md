# V7 review CI regression and prevention

- Initialize timestamps before branching when both new and replacement records consume them. A direct `_persist` test now exercises the first-plan path and checks a timezone-aware due date.
- Migrations after the ORM's current schema must tolerate a database created by `create_all` then stamped at an older revision. Use `ADD COLUMN IF NOT EXISTS` and Alembic `if_not_exists=True` for new tables/indexes, following earlier migrations. Keep the backfill predicate so reruns do not replace populated due dates.
- The review history guard compares its historical fields explicitly; the new scheduling columns are outside that tuple, so the due-date backfill can run without relaxing the guard. PostgreSQL integration and verifier tests remain the final gate.
