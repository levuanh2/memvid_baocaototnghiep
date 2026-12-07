# V7 activity and review fixes

- Store the source document ID when creating a study-map job so both success and failure can resolve a useful FE route. Resolve IDs only against the requesting user's live documents.
- Notification deduplication needs dialect-specific `ON CONFLICT`: PostgreSQL accepts the named constraint; SQLite needs the unique column pair.
- Canonicalize UUID path parameters before comparing them with stored idempotency receipts.
- Every newly migrated table needs role coverage: column decisions, RLS table counts, and seed rows.
- Add route tests for empty and boundary date values, plus a real SQLite execution test for dialect-specific inserts.
