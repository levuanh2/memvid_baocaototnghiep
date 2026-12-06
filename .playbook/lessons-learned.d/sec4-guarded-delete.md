## A deletion runbook step is code: give it a tested script mode (V9.4 SEC-4, 2026-12-03)

The V9.3 SEC-4 runbook had the operator paste a Python loop that printed keys and then call
`storage.delete(key)` by hand, with the in-flight, grace-period and revalidation checks done by eye.
None of it was tested, and a typo deletes the wrong user's file. `doi_soat_object_storage --delete`
now re-reads Storage and the DB in the same run and refuses unless the label is a UUID with exactly
one unreferenced object, no documents row, no pending/running job and Storage `created_at` > 24 h;
dry run by default, `--yes` deletes, then re-lists. Prevention: when a runbook says "check X, then
delete", put X in a pure function with a test per refusal, and keep keys out of every output.

## SEC-4 guarded delete: review findings (V9.4, Codex on #251)

First version planned once and deleted later (a reference created in between was not seen),
counted label uniqueness only among orphans (a label shared with a referenced object passed),
echoed non-UUID arguments (an operator pasting a key printed the user id and file name), checked
only the Postgres `jobs` table (guided ledger and legacy `jobs.sqlite` were a manual step), and
let a repeated label double-count DELETED. Now: per-label re-check right before delete, uniqueness
over all objects, positional message for bad arguments, all three job stores read (fail closed),
duplicates rejected. Regression: 5 new cases in `BE/tests/test_storage_guarded_delete.py`.
Prevention: a delete tool re-reads every guard right before the destructive call, and every
"never prints X" claim gets a test that feeds X in as input, not only as stored data.
