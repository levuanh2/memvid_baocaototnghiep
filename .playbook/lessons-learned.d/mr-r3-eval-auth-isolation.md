# An error status scored as a miss is a fake measurement (Round 3, EVAL-GRAPH-AUTH-01)

The graph evaluation adapter read only `retrieved_chunk_ids` from the graph's final state. When the
graph refused the request (403 auth) or crashed (500), the ids were empty, so the run looked like
bad retrieval and its aggregates were published as official numbers.

- An adapter that wraps a pipeline with its own status codes must check them first and raise on any
  non-success state. "No evidence" is only a result when the pipeline says it succeeded.
- Do not switch a security policy off for one caller by editing `os.environ`: other threads read the
  same env. Inject the policy into the instance (`build_query_graph(auth_required=...)`).
- Every isolation test needs a concurrency control: a production-style instance that must still
  enforce the policy while the isolated one runs.
