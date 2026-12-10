# A client cache needs a scope, a write rule and a late-answer rule, or it leaks (2026-12-10)

- Scope the cache to the credential, checked on every access (not only on logout): another tab
  can switch accounts without this tab's logout code running.
- A write must do two things: stop in-flight reads from storing (generation bump) and outdate what
  is stored. "Stale but shown" suits edits; a delete must forget, or the removed item flashes back
  as a card that opens "not found".
- Keep the imperative API honest: a call still goes to the network; only `peek` reads the cache.
  Existing callers and tests that expect fresh answers keep working.
- A page that edits its list locally must ignore a refresh that started before the edit
  (`cacheGeneration()` before/after), or the refresh undoes the edit.
- Loading belongs to the block that needs the data. A page-level `loading` gate makes the slowest
  request the speed of the whole page, and its error hides blocks that loaded fine.
- Lazy pages behind an auth gate serialize three waits (session, chunk, data). Start the chunk and
  the data during the restore; keep the private data in memory until the gate opens.
- Vitest keeps module state per file: a module-level cache needs a global `afterEach` reset
  (`src/test/resetApiCache.js`) or one test's answers appear in the next.
