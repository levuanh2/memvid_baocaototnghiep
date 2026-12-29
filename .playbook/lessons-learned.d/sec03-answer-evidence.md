# Check the entry before counting a cache hit

A partition and a current epoch identify candidate answers. To decide whether
one may be reused, keep the original server retrieval record and check every
document against the caller's current grant. Display citations and evaluation
provenance can be partial. Never reconstruct the record from either.

Test equal keys with different grants, revocation during the judge, and a
follower that receives a leader's receipt. Assert the rejected candidate does
not increment hit counters. Keep authorization I/O outside the L1 lock and
repeat the freshness check after that I/O.
