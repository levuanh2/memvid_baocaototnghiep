# A purge is not a fence, and a projection is not a gate

- An invalidation that only deletes keys can be undone by any write already in flight.
  Move the version first, then delete; keep the delete as defence in depth.
- A write must read the versions it will be checked against BEFORE its slow step. "Use the
  live value when the key has none" silently turns a stale write into a current one.
- Reporting a violation (a projection that returns `evidence_set=None`) does not stop the
  consumer that runs next. Put the check where the data is consumed, and make it hold
  with every feature flag off.
- When adding a defensive check, prove it accepts everything the correct component
  produces (here: the retriever's own visibility rule) so it cannot change behaviour for
  correct inputs, and keep positive controls beside the rejection tests.
- Close a strict xfail only with a negative control: the test must fail with the fix
  reverted, for the reason the xfail named.
