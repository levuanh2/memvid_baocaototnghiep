# Keep active membership and ownership in one snapshot

A cached list of active documents can outlive a database transaction in a
different worker. A fresh all-owner list answers a different question. At a
reuse boundary, decide both facts from a single statement and normalize legacy
titles and anonymous owners within that decision.

Keep separate tests for deletion of the only active row and a foreign deleted
row alongside an active one. Verify an ordinary hit first, then require a miss
without a hit increment while the old registry view is still present.
