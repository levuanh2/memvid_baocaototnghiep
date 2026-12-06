## Storage restore: trust the backup's own identity, encode every key segment (V9.5, #254)

Codex review of #254 found three real gaps, all fixed with tests:
- **Deny ref from the caller:** `--deny-ref` was only checked against `--expect-ref`. A mistyped deny ref with URL and expect-ref both on production allowed an upload into an empty production bucket. Now the denied project is the backup's own `summary.json` `project_ref`, and the target must differ from it.
- **Key traversal:** `quote(key)` keeps `/`, so `../otherbucket/x` was normalised by `requests` into another bucket. Now `object_url()` refuses empty, `.`, `..`, control and backslash segments and encodes each segment with `safe=""`. Unsafe keys in a listing are counted as failed and never fetched.
- **Verify read only the manifest rows:** a `.partial` run or a manifest with a dropped row verified clean, and restore uploaded the subset. Now verify also requires a final name, `status: complete`, 0 failed, and listed = stored = rows with matching bytes.

**Prevention:** a safety check that compares two caller-supplied values protects against typos of one, not of both. Bind to identity recorded by the tool itself.

## A restore target needs identity from outside the request (V9.5, #254 round 2)

Binding `--deny-ref` to the backup's own `summary.json` closed one mislabel: production restored
onto itself. It left another open. Take a backup of test project A, set `--deny-ref A`, and
point the target at production B: every label check passed (Codex round 2 P1). Every value
checked came from the caller or from a file the caller controls.

**Fix:** `APPROVED_TEST_REFS` in `storage_backup.py`, changed only through a reviewed PR and
empty as shipped. Every restore is refused until the owner adds a free test project. Tests set
it with monkeypatch, and one test asserts the shipped set is empty.

**Prevention:** a destructive tool's target check must compare against something the caller
cannot supply on the same command line.
