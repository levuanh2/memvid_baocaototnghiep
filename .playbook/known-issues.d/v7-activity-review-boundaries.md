# V7 activity and review boundaries

- Query parameters present with an empty value are invalid, even when the same parameter may be omitted for a default. Check `is None`, not truthiness.
- Calendar and weekly date arithmetic can overflow at years 0001 and 9999 after applying timezone offsets. Convert these cases to HTTP 400.
- The current map pipelines persist terminal jobs in `jobs.sqlite` and `guided_mindmap_jobs`; reading only PostgreSQL `jobs` misses user events.
- SQLAlchemy datetime columns may arrive naive from SQLite. Normalize to aware UTC before filtering, sorting, and serializing.
- Review items belonging to soft-deleted documents must be excluded from queue, calendar, and due alerts.
