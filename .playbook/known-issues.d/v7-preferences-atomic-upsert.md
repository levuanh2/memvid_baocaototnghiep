# V7 preferences first-write race and invalid input (2026-12-08)

- **Symptom:** the first preferences PUT locked the `users` row before creating a preferences row. The runtime role may update preferences but has no reason to lock the account row; concurrent first writes needed an atomic merge. A deleted user could raise an unhandled database error. PostgreSQL also rejects NUL in text after validation.
- **Root cause:** the implementation used `SELECT ... FOR UPDATE` on `users` plus ORM `get/add`, and validation checked type and length but not NUL.
- **Fix:** use dialect-specific `INSERT ... ON CONFLICT (user_id) DO UPDATE` for changed columns; leave an empty change set read-only. Return 401 for a missing owner FK and 400 for NUL.
- **Regression:** SQLite route tests cover ownership, trimmed length, invalid payloads, NUL, missing users, and empty updates. PostgreSQL tests cover concurrent first PUTs, reschedule ownership and status guards, timezone boundaries, and runtime role grants.
