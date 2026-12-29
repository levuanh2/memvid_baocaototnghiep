# SEC03-PD-002 · Active membership at typed answer lookup

The first entry verifier used owned_stems, which can read a process-local TTL
snapshot. Its separate ownership check includes soft-deleted rows. A deleted
row can still veto reuse by another owner but cannot prove active membership.

The typed answer callback now asks PostgreSQL for membership and ownership in
one statement. Each stem needs one active row. Protected grants must also own
all rows for each stem, including deleted aliases. Unavailable or ambiguous
evidence misses. The existing registry cache and flag-off callers are unchanged.

Run tests/test_sec03_typed_cache.py with disposable PostgreSQL. The membership
cases keep an old registry snapshot and the answer epoch fixed while changing
the committed document rows. This was a synthetic contract finding.
