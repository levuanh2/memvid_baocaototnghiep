# Test features that derive data from history on a restored production copy

Features that derive rows from existing data (notifications, activity, backfills) look fine
on CI and fixture databases, which start empty. A restored copy of the latest production dump
in a throwaway local Postgres found a notification flood in minutes.

How (2026-12-08):
- decrypt the release backup dump locally; restore only `public` into a Postgres 17 container
  bound to 127.0.0.1, database name ending in `_test`;
- migrate with `SKIP_DOTENV=1`, only `TEST_DATABASE_URL` set (the guard refuses a test target
  equal to `DATABASE_URL`);
- smoke the API through the Flask test client with `DATABASE_URL` pointed at the container;
- remove the container and the decrypted dump afterwards.
