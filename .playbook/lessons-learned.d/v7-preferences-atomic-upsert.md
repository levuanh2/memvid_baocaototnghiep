# V7 preferences: atomic partial writes

- A partial preferences PUT should update only supplied columns. An upsert on the preference primary key serializes simultaneous first writes without locking an unrelated account row or replacing the other request's fields.
- Validate strings for database-forbidden bytes before writing; the API should return its documented 400 instead of letting a driver error become 500.
- Test a removed owner as an actual FK failure, and exercise scheduling and role grants against disposable PostgreSQL because mocks and SQLite do not enforce PostgreSQL locks, triggers, or column privileges.
