# Backend gthread concurrency

With one Gunicorn sync worker, parallel browser requests queue even if the
browser sends them together. Use one `gthread` process with four request threads;
do not add worker processes because HITL resume metadata and quiz dedupe live in
process memory. An SSE stream holds a request thread, so cap concurrent streams
and let excess clients use status polling.

Request threads also expose previously hidden shared-state races: a shared
SQLite connection must be locked for the entire SQL operation, a FAISS/BM25
retriever must use one stable snapshot per retrieval, and lazy cache singletons
must publish consistently. See `docs/perf/BACKEND_THREAD_AUDIT.md`.
