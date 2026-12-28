# SEC-04 public-read producer qualification

A transport lease proves identity/freshness and actual boundary handoff, not
the completeness of an arbitrary factory's semantic source list. Build result
and full source dependency set together from a trusted projection. Restrict
the boundary dispatcher to explicitly qualified operations; do not pass WSGI
transport handles or use an ordinary legacy producer as a fallback.

Distinguish server write, client read and database acknowledgment. In joined
tests, synchronize on the authoritative lease receipt and generation-cohort
state, not a fixed sleep or client response completion. Retain positive and
negative controls for the actual producer and untouched legacy route inventory.
