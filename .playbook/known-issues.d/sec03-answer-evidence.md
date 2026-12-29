# SEC03-PD-001 · Typed answer hit eligibility

The first draft partitioned entries by verified grant but accepted answers
without checking which documents the generator read. This was a synthetic
contract finding on the disabled path. No disclosure was established.

The follow-up captures checked retrieval identities before filtering and binds
them to the generated payload and versioned partition. L1 and semantic hits
require the lookup grant and a live document decision. The graph and followers
accept only their own lookup receipt. Public and Memory Tree answers lack the
required proof. A process with a different ephemeral seal key also misses.

Run `python -B -m pytest -q tests/test_sec03_typed_cache.py` from BE. Keep the
positive hits and the missing, changed, unavailable and post-judgment cases
together. A blanket bypass would mask a broken cache.
