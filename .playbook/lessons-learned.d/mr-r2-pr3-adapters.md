# PR-3: project only after the legacy node completes

Legacy query evidence remains authoritative while the PR-2 contract is introduced. A graph projection hook must read the node's final lists and never feed its result back into retrieval, rerank, NLI, or generation decisions. The flag-off path returns the node output unchanged, and an absent route-authorized scope suppresses projection.

An early adapter version projected an empty `memory` evidence set on a Memory Tree miss. That value survived until later nodes and concealed a missing FAISS hook in a negative-control test. Restrict Memory Tree projection to completed hits; project after each later node that changes the lists. The regression test disables the retrieval hook and confirms parity fails.

The contract rejects mismatched parallel lists and out-of-scope stems. Projection failures are diagnostic only: keep the legacy result, write `evidence_set=None`, and log a stage/type or scope count without the question or chunk text. Checkpoint tests should exercise both an in-memory saver and the repository SQLite saver, plus HITL resume and old checkpoints with no new fields.
