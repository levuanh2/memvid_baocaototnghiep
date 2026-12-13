# CACHE-E6 — Confirm the cache snapshot at handoff

A cache candidate belongs to the index version and epoch observed for its lookup.
A valid cached value alone is insufficient if the snapshot can no longer be
confirmed. Keep the Round 3 generation-qualified keys and confirm the version
again before returning a Redis L2 answer or retrieval candidate. Treat a changed
or unavailable snapshot as a miss and do not count the discarded candidate as
a hit.

This is a cache API boundary check, not a Redis/database transaction or an
end-to-end requirement that all publication and invalidation operations be
linearizable. It does not change the L1 path, writer or TTL behavior, HITL policy,
or feature defaults. Local FakeRedis tests cover exact, accent-insensitive,
semantic, judged, and retrieval candidates with present, changed, and
unavailable snapshots.
