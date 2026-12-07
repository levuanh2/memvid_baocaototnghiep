# V7 CI migration and URL coverage

- When adding an Alembic revision, search migration tests for hardcoded head IDs. Keep downgrade targets tied to the revision whose behavior the test exercises; a relative `-1` changes meaning when a new head appears.
- Test the new revision's downgrade directly against a fresh PostgreSQL test database, including removal of its tables and columns and a successful re-upgrade.
- After intentionally adding routes, run `python -m tests.test_url_map_snapshot --ghi-lai`, inspect the diff for only intended rules, and update the explicit count in the snapshot test.
