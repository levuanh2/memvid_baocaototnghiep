## Evidence gate turned a terminal INVALID_SCOPE / 403 into 200 (SI-PD-001, Round 3 #311)

**Symptom:** found by an independent review of #311 at `5b690bcf` on the refreshed base
(integ `5eae7956`, with #319). When the graph had already rejected a request as INVALID_SCOPE
(CheckSources, or #319's retrieval-evidence scope check in RetrieveFAISS), the public evidence
decision re-derived a verdict from the emptied state, read "no evidence" and returned
INSUFFICIENT_EVIDENCE with status 200. This is a status-contract regression. No answer text
or citation was published, because the rejected state holds none.

**Root cause:** `evidence_gate.evaluate_query_state` judged the state only by its retrieved
evidence. A scope rejection empties `retrieved_chunks` on purpose, so the gate could not tell
"rejected" from "nothing found". INSUFFICIENT outranks nothing in that path, so it won.

**Fix:** `terminal_scope_rejection(state, payload)` (true when `runtime_path == "invalid_scope"`
or the payload carries `scope_status == "INVALID_SCOPE"`). `evaluate_query_state` returns
INVALID_SCOPE first when it holds, before any evidence is read. An ordinary empty retrieval
has neither marker and stays a separate 200 outcome.

**Tests:** `BE/tests/test_mr_r3_evidence_gate_terminal_scope.py`, in both flag modes: the
gate verdict, Finalize and the stored job result, `_query_delivery_result`, and the route
contract `/query` → `/query-status`, `/query-stream` and `/api/jobs/<id>` with auth on. They also check that no
answer, citation, snippet or foreign stem is published and that nothing enters the cache or
history. With the fix reverted, three of them fail.

**Limit:** with auth off and a public scope, nothing is enforced, so a retriever that ignored
`selected_sources` would still be served when the gate is off. That limit is unchanged and
recorded in the Round 3 ledger.
