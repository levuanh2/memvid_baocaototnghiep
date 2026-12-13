# Version metric semantics at the run boundary

Deduplicating a ranking by compacting it changes later MRR/nDCG positions. Give one
credit per relevant ID while preserving slots. A correctness fix must also expose
its metric version in run manifests and exports, retain an explicit legacy replay
path and avoid rewriting archived measurements. Test export labels and old bytes.
