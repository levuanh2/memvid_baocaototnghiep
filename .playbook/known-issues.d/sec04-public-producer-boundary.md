# SEC-04: producer trust and all-source binding (S6B-BND-PD-002)

The prior dedicated transport fixture handed the trusted factory the full WSGI
environ. It was not connected to an actual producer and did not claim
capability isolation. Before adding public reads, narrow the factory argument
to validated scalar request values, and require the concrete public-projection
producer on its explicit paths. The legacy HTTP producer inventory stays
fail-closed: there is no fallback to a mixed index, stored job result, signed
file, cache or arbitrary Flask handler.

Catalog membership, pagination counts and a keyword rank depend on more than
displayed chunks. Lease the complete selected document dependency set from
the same authoritative generation; refuse empty-document evidence rather than
synthesize a chunk. A fixed 403 by itself is not a non-invocation oracle.

Local joined regression: an HTTP read completed before the post-write DB ACK;
the initial test read the ledger too early and saw outstanding state. The
corrected test observes the actual ACK ledger within its test deadline. It does
not treat elapsed time or a successful HTTP read as handoff/receipt evidence.
No production gate or deployment authorized.
