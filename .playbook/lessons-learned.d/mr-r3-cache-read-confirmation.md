# Cache candidates are not cache hits until their snapshot is accepted

Check freshness at the boundary that returns the result, not only when choosing
its key. Route all successful answer lookup modes through the same final check.
Keep the positive hit controls as well as rejection checks so unconditional
cache misses cannot pass. Name the boundary verified by those tests; an
application-level check is not an atomic compare-and-write guarantee.
