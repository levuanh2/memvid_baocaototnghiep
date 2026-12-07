# V7 review CI failures on PostgreSQL

- First-time review-plan generation raised `UnboundLocalError` because `_persist` assigned `now` only while replacing an existing plan, then used it for each new review item's `due_at`.
- The V7 Alembic migration unconditionally added review columns and created tables/indexes. PostgreSQL integration tests use `create_all`, stamp an older revision, and then upgrade; the first duplicate column stopped migration before trigger and schema verifiers could run.
