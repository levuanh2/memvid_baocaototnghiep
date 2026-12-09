# Threading a single web process

Audit module state before enabling Gunicorn threads. A lock around SQLite
connection creation alone is insufficient if later reads use the shared
connection outside the lock. Hold one lock across connection lookup and SQL.

When a cache refresh reads outside its lock, use a generation counter so an
in-flight old read cannot repopulate the cache after a mutation invalidates it.
Limit long-lived SSE streams to preserve request capacity and verify the
frontend's polling fallback for capacity responses.
