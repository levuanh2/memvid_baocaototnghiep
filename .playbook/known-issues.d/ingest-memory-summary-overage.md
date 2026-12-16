UPLOAD-PD-001. A metered memory summary can close an upload reservation after the
chunk index is valid. The next memory stage needs to observe that closure.
The generic ingest error handler can otherwise replace index_ready with error.
