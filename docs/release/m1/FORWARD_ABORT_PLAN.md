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
- **No traffic path after a failure.** On the first cutover `hold_after_failure` finds no ingress
  container until the ingress starts, so Cloudflare reaches nothing on 8080 (users see
  Cloudflare's origin error) until the state is recovered.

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
| A4a | New backend or worker started, ingress not yet started, then a failure | `unknown` (a role runs without 8080, no handover) | none: deploy, restart and rollback all refuse this state | **BLOCKED**: needs a scripted path back to `down` through the controller |
| A4b | Ingress started, handover not recorded (health, reopen or forwarding failed) | `unknown` (ingress without handover) | checklist: Interrupted first cutover, by hand | **BLOCKED**: the hand-written handover is not rehearsed; it is the only path |
| A4c | Reopened and forwarding, handover recorded, receipt write failed | `ingress`, `records_pending` present | checklist: Records pending, deploy the same commit again | write failure proven to return to HOLD; **recovery BLOCKED** (no rehearsal) |
| A5 | Released, receipts written; a defect found later | `ingress` | fix forward by deploy; `restart.sh` only when its own checks pass (last receipt, running image, checkout and topology `ingress` agree); data back only through `restore.sh`, held until reconciled | restart and restore lanes proven on scratch |

`restart.sh` is never the recovery for A2 to A4c: it refuses unless the last receipt, the running
backend and the checkout agree and the topology is `ingress`, and the first deploy writes its
receipt only at the end.

## Rehearsals needed before the release

On a disposable host with fake data, through the selected forward path only, keeping HOLD and
incident records and their provenance, with no manual bypass and no fabricated receipt: one
rehearsal per BLOCKED row above (A2, A3, A4a, A4b, A4c), each ending in a correct released state
or a documented refusal. A4a also needs the scripted path first. Until then the first release
is not ready.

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
