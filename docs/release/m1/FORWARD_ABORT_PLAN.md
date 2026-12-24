# M1 first release: forward-abort plan

Status: **prepared, nothing executed; recovery after a failed first cutover is BLOCKED** until
the rehearsals below exist. Lead: Claude Duet. Reviewer: Personal Dot. Companion to
[RELEASE_DAY_CHECKLIST.md](RELEASE_DAY_CHECKLIST.md), which holds the commands.

The first M1 release has no earlier image this controller may roll back to: production runs
`main` at `dd3427e1`, which has no ingress service, and `rollback.sh` refuses any commit without
it, break glass included (owner decision RG-07, 2026-12-20: first release forward only until a
known-good release with the publication contract exists). The stopped `dd3427e1` containers are
not an eligible rollback either, whatever the migration files say. This page lists every point
at which the first deploy can stop, the host state there, the controller path that applies, and
whether that path is proven. It changes no decision.

## What is known, and what must be checked before the deploy

- **Candidate migration tree.** A full local tree comparison (`git diff --quiet dd3427e1 57cc007c
  -- BE/alembic`, no file-count cap) shows `BE/alembic` byte-identical between `main` and the
  release candidate. That is a fact about the two trees only. It does not show which revision
  the live database is at, what `run_migrations` will do there, or the live schema.
- **Preflight, owner, before the merge (read only).** Record the live database's
  `alembic_version`, the result of `python -m scripts.verify_db_schema --moi-truong production`
  against it, the running image digest and the cutoffs of the signed backup. Expect the live
  revision to equal the candidate head. **If any of these is unknown or differs, stop**: this
  plan does not apply, and the release waits for a new review.
- **Order of the first deploy** (`scripts/deploy.sh`, `scripts/_lib.sh`): pull by digest, backup
  gate, authorized first cutover from topology `legacy`, old roles stopped, 8080 seen free,
  migration and read-only schema check, new backend and worker started without 8080, ingress
  started, `health.sh`, reopen receipts, ingress seen forwarding, handover record, receipts.
- **After a failure the outage shape is not promised.** Once the old roles have stopped and
  before the handover is recorded, `hold_after_failure` logs the first cutover as held only when
  the ingress answers its own 503, or when the topology reads `interrupted` (or no ingress
  container and both old roles stopped) and nothing answers on 8080; otherwise it records an
  incident. A
  partial stop or an unreadable container can leave a legacy role running, and an unconfirmed
  HOLD is an incident, not a verified closed state. What users see is what the host shows at the
  time, read as the checklist's Incident check says, not what this page expects.

## Stop points

"Proven" means a test or scratch lane shows that path ending in a correct state. Refusals with
nothing changed are proven by the pinning harness (`test_deploy_pinning.sh`, run 51464470226 on
`57cc007c`); recoveries after the old roles stop are not yet.

| # | Where it stops | Topology `ingress_topology` reports | Applicable path | Status |
|---|---|---|---|---|
| A0 | Before the merge | `legacy` | undo checklist steps 1 and 2 | no change to production |
| A1 | Pull, backup gate, or first cutover not authorized | `legacy`, `dd3427e1` serving | fix the cause, deploy again | refusal proven (harness) |
| A2 | Stop not graceful, `compose stop` failed, Docker or a container unreadable | `unknown`, or `down` with an unclean-stop record | checklist: Unclean stop or Incident, then the authorized first cutover again only once topology reads `down` | refusal proven; **recovery BLOCKED** (no rehearsal) |
| A3 | Migration or schema check failed | `down`, marker present, schema as `verify_db_schema` then reports | deploy a fixed commit (topology `down`, first cutover still authorized); no downgrade | refusal proven; **recovery BLOCKED** (no rehearsal); unchanged schema is not promised |
| A4a | New backend or worker started, ingress not yet started, then a failure | `interrupted` (controller's first-cutover record, marker, no handover, no backend on 8080) | `deploy.sh` again, same or fixed commit, first cutover still authorized: it resumes the cutover (graceful stop of the replacement roles, migration, backend, ingress, reopen receipts, handover); restart and rollback refuse | controller path proven in the harness, with its refusals; **recovery BLOCKED** (no rehearsal on a disposable host) |
| A4b | Ingress started, handover not recorded (health, reopen or forwarding failed) | `interrupted` (as A4a, the ingress running and holding its 503) | as A4a; the resume also stops the ingress before the migration and starts it again only once nothing else publishes 8080. Writing the handover by hand stays a manual bypass | controller path proven in the harness, with its refusals; **recovery BLOCKED** (no rehearsal on a disposable host) |
| A4c | Reopened and forwarding, handover recorded, receipt write failed | `ingress`, `records_pending` present | checklist: Records pending, deploy the same commit again | write failure proven to return to HOLD; **recovery BLOCKED** (no rehearsal) |
| A5 | Released, receipts written; a defect found later | `ingress` | fix forward by deploy; `restart.sh` only when its own checks pass (last receipt, running image, checkout and topology `ingress` agree); data back only through `restore.sh`, held until reconciled | restart and restore lanes proven on scratch |

`restart.sh` is never the recovery for A2 to A4c: it refuses unless the last receipt, the running
backend and the checkout agree and the topology is `ingress`, and the first deploy writes its
receipt only at the end.

## Rehearsals needed before the release

On a disposable host with fake data, through the selected forward path only, with no manual
bypass and no fabricated receipt: one rehearsal per BLOCKED row above (A2, A3, A4a, A4b, A4c).
A recovery passes only when it ends released: valid final release receipts, the handover
written by the controller, stop and incident records reconciled with their provenance kept, and
traffic held until the reopen receipts are met. Expected refusals of unsafe states are recorded
as negative evidence, separately; a refusal never closes a recovery row. A4a and A4b now have a
controller path (topology `interrupted`, resumed only by an authorized `deploy.sh`); the harness
shows each ending released with controller-written handover and receipts, which is not a
rehearsal. Until every row passes on a disposable host, the first release is not ready.

## Outage

- **Normal run:** from the stop at A2 to the reopen at the end of A4: the stop grace period, the
  migration step, container start and `health.sh`. Estimated, not measured on the host.
- **After a failure at A2 to A4c:** unbounded, until a verified fix is deployed. There is no
  automatic way back.
- **Stop threshold:** before the deploy the owner sets the longest outage they accept and who
  decides when it is reached. Reaching it does not open a rollback; it means stop changing the
  host, keep the HOLD, and decide with the reviewer.
- **Forward-only exposure** has to be accepted by the owner explicitly, with this page in front of
  them, as part of the release yes.

## Not covered

Cloudflare, Render, EC2 security group, the signed backup for the selected release, the official
CI on the release candidate, and a real restore of PostgreSQL or Storage. Each still needs the
owner, as the checklist says.
