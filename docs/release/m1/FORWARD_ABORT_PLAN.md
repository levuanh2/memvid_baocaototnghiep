# M1 first release: forward-abort plan

Status: **prepared, nothing executed.** Lead: Claude Duet. Reviewer: Personal Dot. Companion to
[RELEASE_DAY_CHECKLIST.md](RELEASE_DAY_CHECKLIST.md), which holds the commands.

The first M1 release has no earlier image that this controller may roll back to: production runs
`main` at `dd3427e1`, which has no ingress service, and `rollback.sh` refuses any commit without
it, break glass included (owner decision RG-07, 2026-12-20: first release forward only until a
known-good release with the publication contract exists). This page says, for each point at which
the first deploy can stop, what state the host is in, how long users are affected, what the
owner does, and which scratch evidence covers it. It does not change any decision.

## Facts this plan rests on (checked against the repository, 2026-12-24)

- **No schema change.** `BE/alembic` is byte-identical between `dd3427e1` (`main`) and the
  release candidate `57cc007c` (#365 head): the same migration files, so the migration step of
  the first deploy applies nothing new and the database schema stays the one `dd3427e1` uses.
  SEC-04 S1 and S2 (`documents.visibility`, `visibility_revision`, the catalog generation) are on
  `integ/modular-rag`, not in this release. A candidate that brings in any migration voids this
  fact and this plan must be redone.
- **Order of the first deploy** (`scripts/deploy.sh`, `scripts/_lib.sh`): pull by digest, backup
  gate, authorized first cutover from topology `legacy`, old roles stopped gracefully, 8080 seen
  free, migration and read-only schema check, new backend and worker started without 8080,
  ingress started, `health.sh`, reopen receipts, ingress seen forwarding, handover recorded.
- **On a failure after the old roles stop**, `hold_after_failure` leaves no traffic path: on the
  first cutover the ingress container does not exist yet, so Cloudflare reaches nothing on 8080
  (users see Cloudflare's origin error, not the ingress 503) until a fix is deployed or the
  authorized first cutover is rerun.

## Abort points

| # | Where it stops | Host state | User impact | Owner action | Evidence |
|---|---|---|---|---|---|
| A0 | Before the merge to `main` (steps 1 and 2 of the checklist) | nothing changed | none | undo steps 1 and 2 as the checklist says | n/a |
| A1 | Pull, backup gate, or first cutover not authorized | nothing changed, `dd3427e1` serving | none | fix the cause, rerun | deploy pinning harness (`test_deploy_pinning.sh`), 68 guard mutations |
| A2 | Withdrawal or stop: `old roles not seen stopped`, `compose stop returned`, unknown topology | HOLD or INCIDENT; nothing migrated; old containers stopped or partly stopped | outage from the stop | read the incident, then the checklist's Unclean stop or Incident steps; rerun the authorized first cutover | M1 lane hard-kill and interrupted-stop scenarios (#365) |
| A3 | Migration or schema check fails | old roles stopped, no ingress, schema unchanged (no new migration; a failed DDL rolls back) | outage until A3 is resolved | fix forward with a new commit, or rerun once the cause is fixed; no downgrade | schema lane, 18 scenarios (run 51464486682 on `57cc007c`) |
| A4 | New backend or worker fails `health.sh`, or reopen receipts not met | new roles may have started and may have written data; ingress holds its 503 | outage until fixed | fix forward; `scripts/restart.sh` once the cause is fixed | restore lane, 31 checks (run 51464479206); reopen receipts in the M1 lane |
| A5 | After reopen: a defect found in production | new release serving | depends on the defect | fix forward through the same controller; if data must go back, `scripts/restore.sh` ends held until the owner reconciles | restore lane, reconcile report, id floor (35 tests) |

## Longest expected outage

From the stop at A2 to the reopen at the end of A4. In a normal run this is the stop grace period
plus the migration (no new migration here) plus container start and `health.sh`. On a failure at
A2 to A4 the outage lasts until the owner deploys a fix or reruns; there is no automatic way back.
Pick a quiet time, as the checklist says, and have the owner at the console for the whole deploy.

## Decision for the owner (not taken by this page)

Because the schema does not change, the stopped `dd3427e1` containers could technically serve
again after a failure at **A2 or A3**, before any new role has started: the database and the data
directory are then still the ones `dd3427e1` wrote. This is a rollback to `dd3427e1`, which RG-07
excludes, so it is **not** part of this plan and no script does it. If the owner wants it as a
last resort for A2 and A3 only, that is a new decision; it would need its own scripted path
through the controller, scratch evidence, and Personal Dot's review before the release. After A4
has started a new role, it stays excluded: the new code may have written data that `dd3427e1`
was never tested against.

## Not covered

Cloudflare, Render, EC2 security group, the signed backup for the selected release, and a real
restore of PostgreSQL or Storage. Each still needs the owner, as the checklist says.
