# M1: every store restored to one cutoff, read through the app before admission

Asked on #330 (7762895308): bring back the common cutoff and an application read as their own
evidence, separate from the still-missing rollback image and config identity. Earlier lanes
restored each store to its own cutoff (`STORE-INVENTORY.md`, offline first-cutover contract) or
restored PostgreSQL alone (`RG12-DB-RESTORE-REHEARSAL.md`). Here PostgreSQL, the EC2 data
directory and an object-store stand-in are captured at **one** declared cutoff, restored into
fresh targets, and admitted only if every store is back at that cutoff and the app reads it.

This is test evidence on synthetic data and disposable targets only. It is not release
approval, not a rollback qualification and no RTO/RPO claim. It does not run or change
`deploy.sh`, `rollback.sh`, `docker-compose.prod.yml` or any production configuration, and it
reads no production data.

## What stands in for what

| Store | Here | Capture and restore |
| --- | --- | --- |
| PostgreSQL (app schema, `alembic upgrade head`) | loopback cluster from `initdb`, not hosted PostgreSQL | `pg_dump --format=custom`, `pg_restore --single-transaction --exit-on-error` into a fresh `_test` database |
| EC2 data directory (`memory/jobs.sqlite`, `memory/conversations.sqlite`, `memory/checkpoints.sqlite`, `index/`, `input_docs/`) | throwaway tree | the unchanged `scripts/backup.sh` and `scripts/restore.sh`, into a fresh data directory |
| Supabase Storage | **a local directory stand-in**, labelled in the record; not Supabase evidence | tar.gz of the directory, extracted into a fresh one |

The app's own code writes the data (`users_store.create_user`, `documents.repository.create`,
`jobs_store.create_job`, `conversation.store`), and the app's own Flask routes read it back:
`GET /api/documents`, `GET /api/jobs/<id>` and `GET /conversations/<id>/messages`, with a
bearer token from `make_token` and `AUTH_PROTECT_APP_APIS=true`. Each app call runs in a fresh
process bound to the database and data directory it is meant to touch. No container runs.

## The cutoff

1. The source is migrated and one synthetic user is created. Round 0 captures the data
   directory alone (the stale archive used by a control below).
2. Marker A is written to every store.
3. **Cutoff.** The harness is the only writer and none runs until the last capture ends. That
   is a claim, so it is checked: the cutoff record holds a content fingerprint of every store
   (every row of every `public` table; the logical dump of each SQLite file and the bytes of
   every other file; the stand-in's files), and each receipt holds the store's fingerprint at
   the end of its own capture, with the cutoff id and the archive's SHA-256.
4. Marker B is written to every store after every capture. Round 2 then opens a new cutoff,
   and marker W is written to PostgreSQL before its capture (a write the cutoff did not stop).

## Admission

Decided from raw observations by `tests/_m1_common_cutoff.py`, in two phases:

1. **Receipts, before anything is restored.** Every required store has a receipt for that
   store; every receipt names this cutoff; the store did not move between the cutoff and the
   end of its capture; each archive still has its recorded SHA-256. Any failure refuses
   admission, and nothing is restored. Every identity (the cutoff id, each fingerprint, each
   recorded and each observed archive SHA-256) must be present and well formed on both sides
   before it is compared: an absent, null, blank or malformed value refuses, even when both
   sides hold the same non-value (Personal Dot 6367338569).
2. **Restored targets.** Each fresh target's fingerprint equals the cutoff's, the
   authenticated reads show A and not B on all three routes, and the anonymous read is 401.

Only an admitted re-entry writes a ledger line.

## Outcomes (`evidence/common-cutoff-restore.json`)

| Scenario | What differs | Restored | Result |
| --- | --- | --- | --- |
| common_cutoff_admitted | nothing | yes, fresh targets | admitted; every store at the cutoff; documents list A only, job A 200 and B 404, conversation A has its message and B none, anonymous 401; one ledger line |
| neg_missing_receipt | no object-store receipt | no | refused: `receipt_missing:object_standin` |
| neg_stale_archive | data-directory archive from round 0 | no | refused: `cutoff_mismatch:data_dir` |
| neg_write_during_capture | W committed after the round 2 cutoff, before its PostgreSQL capture | no | refused: `capture_moved:postgres` |
| neg_archive_changed | stand-in archive cut short after its receipt | no | refused: `archive_changed:object_standin` |
| neg_write_after_restore | B written to the restored targets before admission | yes, fresh targets | refused: `restored_not_at_cutoff` for PostgreSQL and the data directory, and `b_absent` on all three routes |

Each control is refused for exactly its own reasons. The source still holds A, B and W at the
end; nothing was deleted to make a case pass. The two restores used two different fresh
databases, neither of them the source.

## Contract

`BE/tests/test_m1_common_cutoff_contract.py` (171 offline cases) re-decides every recorded
scenario from its raw observations, checks the ledger, the three distinct cutoffs and the
fresh targets, and checks that any single change to the admitted re-entry refuses it: a
missing, relabelled or other-cutoff receipt, a moved store, a changed archive, a restored
store off the cutoff or not restored, and each read losing A, showing B, failing or answering
anonymously. For every store, an absent, null, blank, short, long, non-hex, uppercase, prefixed or
numeric archive identity on both sides, or on the observed side only, refuses before restore;
the same holds for fingerprints and the cutoff id; a restored target without a real
fingerprint is not at the cutoff. The real-hash admitted case and the real-hash mismatch
control are kept. The record is bound by SHA-256 to exactly the two harness files (`tests/_m1_common_cutoff.py`
and `tests/test_m1_common_cutoff_restore.py`, both required, no others), so a harness change
needs a new recorded run (`M1_COMMON_CUTOFF_REPORT=<path>` on the live test, as a non-root user).

## Kept separate: code-only rollback and the missing rollback image and config

This lane is recovery evidence only. Code-only rollback is still `ROLLBACK-HARNESS.md` and
`REHEARSAL-790139a.md`. Cross-version rollback stays **BLOCKED**: `ARTIFACT-INVENTORY.md`
lists what is missing (images pullable by digest, the exact runtime configuration of both
roles, evidence both roles were ready, compatibility evidence). Nothing here supplies or
substitutes any of it.

## Not covered

- Supabase Storage itself, hosted PostgreSQL (roles, poolers, managed owners), containers,
  compose and the two-role binding (covered for PostgreSQL alone in the RG-12 lane).
- A cutoff under live traffic: quiescing real writers needs the stop-and-verify step of the
  RG-12 lifecycle lane, which this lane does not repeat.
- The checkpoints bind-mount WAL gap (M1-RB-01, strict xfail in the restore rehearsal),
  container-local worker checkpoints, Redis and in-process state.
- RTO/RPO, the real deploy and restore runbooks, and any production data.
