# Profile query count at the request boundary

- A lookup that caches only positive results can become an N+1 when the row is
  absent. Pass invariant context into a batch row converter once per batch.
- On a 170 ms remote database path, a few milliseconds of local SQL work are
  less important than avoidable sequential statements. Overview's four
  independent aggregates use one scalar-subquery SELECT; weekly activity
  reuses documents already read in the same session.
- Measure cold-cache 0/10/50/200-document fixtures on disposable PostgreSQL,
  five calls per point. Compare both query count and wall time. Keep all
  profiling opt-in, request-local, and free of SQL text and user data.
- Protect JSON compatibility with route-level shape assertions and a benchmark
  comparison against the baseline implementation, not just a helper unit test.
