## Test the invariant, not the path that used to reach it (V9.5 SEC-3, 2026-12-05)

The json-mode serde tests asserted `dumps_typed(...) == "json"` first; when the library stopped
writing json mode every such test either failed on that precondition or silently tested msgpack
instead, and a real regression (legacy json rows revived differently on 4.x) stayed hidden. When a
security test needs a legacy input, store the legacy bytes as a fixture generated on the old pins
and load them explicitly. When a library upgrade "loses" state, reproduce the stored identifiers
with the old rule before assuming the cause.
