# V7 collection count test double

The collection list route gained an archived document count. Its existing route test replaced `liet_ke` with a test double but left the new `dem_luu_tru` function real. Without `TEST_DATABASE_URL`, the route returned 500 while the implementation itself was valid. The fixture now replaces both functions and a regression test covers the response.

Root cause: the test double mocked only the repository methods used before the V7 response change.

Prevention: when a route gains another repository call, update the same fixture's method list in that change and run the route test without a database.

The first V7 review implementation remembered only the most recent `Idempotency-Key` on an item. A retry of an older request after another review could advance spacing again. It now stores immutable receipts in `review_actions`, unique by user and key. Root cause: the item row held mutable state but no history of accepted requests. Prevention: store replay results in a separate receipt table whenever a mutation needs durable idempotency.
