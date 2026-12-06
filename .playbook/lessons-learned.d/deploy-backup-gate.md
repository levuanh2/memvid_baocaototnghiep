## A new scenario inserted mid-way through another one empties its log (V9.5 Phase D)

Adding the backup-gate scenarios to `test_deploy_pinning.sh` right after scenario A's first
`pass` put a `reset_controls` before A's owner-URL assertions; they then grepped an empty-ish
log and passed vacuously. `test_deploy_guard_mutations.sh` caught it (`owner-url-not-passed
escaped the harness`). Rule: new scenarios go after the last assertion of the previous one, and
every new guard gets its own mutation (`backup-gate-ignored`).

## A backup gate must check content, not labels (V9.5, #255)
The first gate (6ead15c) passed its own fixture, which was made of `PGDMP fake dump bytes`, an
empty Storage manifest and `tar bytes`. In other words it only checked JSON fields and checksums
the operator supplied. Codex found three gaps:
- **Fabricated content:** passed.
- **Wrong project:** a real dump of another project passed. The report's `source` was never compared with the deploy's ref.
- **Age window:** artifacts were dated against `created_utc - 24 h`, so they could be ~48 h old.
**Fix:**
- PGDMP magic, size and table count; dump `source` bound to `db.<ref>` or `postgres.<ref>`.
- Full `storage_backup.verify` and at least one object.
- gzip decompressed to the end, because `tarfile` alone accepted a truncated file whose sidecar matched. The tests caught this.
- Every artifact must be younger than 24 h from now.
- 27 tests.
**Prevention:** build the test fixture from realistic artifacts. A fixture of placeholders proves the gate accepts placeholders. Residual risk: an operator with root fabricating a consistent set needs signed provenance (owner decision).

## Two tools that share a file format need one test that uses both (V9.5, #255 round 2)

The gate parsed the drill report's `source` as a URL with a user name. The drill actually writes
`sanitize(url)`, which is `host:port/db` with no scheme and no user. So the gate would refuse
every genuine production backup: fail-closed, but a deploy outage (Codex round 2 P1).

The gate's tests passed because their fixture was hand-written in the format the gate expected.
On a pooler URL the sanitized `source` cannot name the project anyway: every project in a region
shares the pooler host.

**Fix:**
- The drill writes `source_ref`, from host `db.<ref>` or pooler user `postgres.<ref>` on
  `*.pooler.supabase.com`. It never includes a secret.
- The gate compares `source_ref` with the deploy's ref.
- The gate tests build the report with the drill's own `sanitize()` and `source_ref()`.

**Prevention:** when one tool reads what another writes, the reader's test fixture comes from the
writer's code, never from a copy of the format typed by hand.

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
