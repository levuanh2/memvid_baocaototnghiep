# M1 ingress release day: exact steps and rollback

Status: **prepared, nothing executed.** Lead: Claude Duet. Reviewer: Personal Dot. Every
command below is run by the owner (Anh), or by someone the owner gives that access to for this
release. No agent has AWS, EC2, Cloudflare or GHCR package access in this project.

Owner decision on record (2026-12-22): the three steps below may be done **only after Personal
Dot approves the exact head of #365**. Steps 1 and 2 are needed before the merge. If #365 changes after that approval, or a step differs
from this page, the owner is asked again. Merging to `main` is a production deploy
(`deploy.yml`) and needs its own yes. Companion page: [INGRESS_OPERATION_PLAN.md](INGRESS_OPERATION_PLAN.md).

Scratch evidence behind these steps (fake data, same host, not the real Cloudflare/EC2 path):
ingress withdrawal and reopen (#350 run 51121112202, Personal Dot 6465149315), same-image
milestone (run 51124050273, Personal Dot 6465641437), client address behind this Caddyfile with
four controls (scratch run 51133870786).

## 0. Before anything (read only)

```bash
# On a laptop
curl -sI https://api.studymap.space/health | grep -iE '^(HTTP|server|cf-ray)'
# Expect: HTTP 200, server: cloudflare. If not proxied by Cloudflare, stop: TRUSTED_PROXY_CIDRS
# below would trust the wrong peer.

# On EC2
grep -E '^(TRUSTED_PROXY_CIDRS|INGRESS_TRUSTED_PROXIES)=' /opt/memvid/env/.env
docker ps --format '{{.Names}} {{.Ports}}' | grep -E 'memvid_(backend|ingress)'
# Record both outputs in the release notes (fact F4).
```

## 1. EC2 env file (owner, before the merge to main)

Nothing restarts here: containers read the env file only when a deploy runs.

```bash
# On EC2
sudo cp -a /opt/memvid/env/.env "/opt/memvid/env/.env.bak-$(date -u +%Y%m%dT%H%MZ)"
CF4="$(curl -fsS https://www.cloudflare.com/ips-v4)"; CF6="$(curl -fsS https://www.cloudflare.com/ips-v6)"
printf '%s\n%s\n' "$CF4" "$CF6" | grep -cE '^[0-9a-f:.]+/[0-9]+$'   # every line must be a CIDR
TP="$(printf '%s\n%s\n' "$CF4" "$CF6" | paste -sd, -),172.31.250.2/32"
IP="$(printf '%s\n%s\n' "$CF4" "$CF6" | paste -sd' ' -)"
sudo sed -i -e '/^TRUSTED_PROXY_CIDRS=/d' -e '/^INGRESS_TRUSTED_PROXIES=/d' -e '/^MEMVID_INGRESS_FIRST_CUTOVER=/d' /opt/memvid/env/.env
printf 'TRUSTED_PROXY_CIDRS=%s\nINGRESS_TRUSTED_PROXIES=%s\nMEMVID_INGRESS_FIRST_CUTOVER=1\n' "$TP" "$IP" \
  | sudo tee -a /opt/memvid/env/.env >/dev/null
grep -E '^(TRUSTED_PROXY_CIDRS|INGRESS_TRUSTED_PROXIES|MEMVID_INGRESS_FIRST_CUTOVER)=' /opt/memvid/env/.env
```

Pass: three lines present; `TRUSTED_PROXY_CIDRS` ends with `172.31.250.2/32`. The release
commit's `deploy.sh` refuses to start if the first two are missing or wrong (`validate_env`), and
refuses to touch the old backend on 8080 without the third.

Rollback: `sudo cp -a /opt/memvid/env/.env.bak-<stamp> /opt/memvid/env/.env`. Before the merge
this changes nothing running. After the merge, the deploy then stops before anything changes.

## 2. EC2 pulls the backend image from GHCR (owner, required, before the merge)

Every deploy now runs the image CI built once from the commit, pulled by digest; the host refuses
to build it (break glass only). Without this login the first deploy stops at the pull, before
any withdrawal, migration or restart.

```bash
# Owner: a classic token with read:packages only (GitHub > Settings > Developer settings)
# On EC2, once (the token is not kept in shell history)
read -rs GHCR_TOKEN && printf '%s' "$GHCR_TOKEN" | sudo docker login ghcr.io -u levuanh2 --password-stdin; unset GHCR_TOKEN
# After the deploy
tail -1 /opt/memvid/deploy-receipts.log   # <time> <commit> deploy ref=ghcr.io/levuanh2/memvid-backend@sha256:… image=sha256:…
```

Rollback: `sudo docker logout ghcr.io` and revoke the token. Deploys then stop at the pull.

## 3. First cutover of port 8080 to the ingress (inside the deploy)

This is the deploy of the release commit, after the owner's yes to merge to `main`. It is an
outage from the moment the old backend stops until the gate reopens, migration included. Pick a
quiet time. The `deploy.sh` log shows, in order: backup gate, `authorized first cutover from
topology 'legacy'`, old roles stopped, 8080 free, migration and schema check, backend started
without 8080, ingress started, `health.sh`, `reopen receipts met`, `ingress forwarding to the
replacement again`, `8080 now belongs to the ingress`.

Watch from a laptop during the deploy (one line per second):

```bash
while sleep 1; do printf '%s ' "$(date -u +%T)"; curl -s -o /dev/null -m 3 -w '%{http_code}' \
  -D - https://api.studymap.space/health | tr -d '\r' | grep -iE '^(x-upstream|retry-after)' | tr '\n' ' '; echo; done
```

After the deploy:

```bash
# Laptop: forwarded by the ingress
curl -sI https://api.studymap.space/health | grep -iE '^(HTTP|server|x-upstream)'   # 200, cloudflare, x-upstream: backend
# EC2: only the ingress publishes 8080; the handover is recorded; remove the one-time line
docker ps --format '{{.Names}} {{.Ports}}' | grep -E 'memvid_(backend|ingress)'
ls -l /opt/memvid/data/prestop/ingress_owns_8080
sudo sed -i '/^MEMVID_INGRESS_FIRST_CUTOVER=/d' /opt/memvid/env/.env
```

Client address check on the real path (same method as the scratch lane). Six failed logins from
one laptop with made-up addresses; the sixth must be 429. Then one from a phone on mobile data
must be 401. This blocks login from that laptop's address for 10 minutes.

```bash
for i in 1 2 3 4 5 6; do curl -s -o /dev/null -w '%{http_code}\n' -H 'Content-Type: application/json' \
  -H "X-Forwarded-For: 203.0.113.$i" -d "{\"email\":\"probe-$i@example.invalid\",\"password\":\"x\"}" \
  https://api.studymap.space/auth/login; done      # expect 401 x5 then 429, despite a new forged header each time
```

If the sixth is not 429, or the phone also gets 429, the client address is wrong: every user
would share one limit. Treat it as a failed release (rollback below).

## HOLD, ABORT and reopen

**Two cases.** The "owner choice" column below is for an **established ingress**: a release
through this controller is already recorded (`ingress_owns_8080` present, last receipt written,
topology `ingress`). On the **first cutover**, once the old roles have stopped, there is no
supported recovery yet: every such row is **BLOCKED** (FORWARD_ABORT_PLAN.md, A2 to A4c). Then do
not run `scripts/restart.sh` (it refuses before a release receipt exists anyway), do not write the
handover record by hand, and keep the HOLD while the owner decides with the reviewer.

| What the log says | State | Owner choice (established ingress; first cutover: see above) |
|---|---|---|
| `first cutover is not authorized`, `topology … is not one this controller may change` | nothing changed, old backend serving | fix the cause, rerun |
| `withdrawal not observed`, then `INCIDENT recorded` | marker present, old roles still running, nothing stopped or migrated | check the ingress (below) |
| `old roles not seen stopped by a graceful exit` | HOLD (INCIDENT on the first cutover), nothing migrated, recorded in `unclean_stop` | Unclean stop (below), then `scripts/restart.sh`; first cutover: BLOCKED |
| `stopped with exit code … and was never reconciled`, `is absent and was never reconciled`, `an earlier stop did not end cleanly`, `an unclean stop is recorded` | nothing changed; every run refuses until reconciled | Unclean stop (below) |
| `compose stop returned …` | HOLD, nothing migrated | check Docker, then `scripts/restart.sh`; first cutover: BLOCKED |
| `records were not all written` | nothing changed; every run refuses | Records pending (below) |
| `topology 'unknown'` with the ingress running and no `ingress_owns_8080` | nothing changed | not the controller's own interrupted cutover: BLOCKED (Interrupted first cutover, below) |
| `topology: interrupted` (restart, stop, restore, rollback refuse) | nothing changed | only `deploy.sh`, cutover still authorized, resumes it; BLOCKED until rehearsed (Interrupted first cutover, below) |
| backup gate refused | nothing changed | fix the backup, rerun |
| migration or schema check failed | HOLD: old roles stopped, ingress 503 (first cutover: no ingress yet, nothing answers on 8080) | fix forward; no downgrade; first cutover: BLOCKED |
| `reopen receipts not met` or `not forwarding` | HOLD confirmed, marker present | deploy a fixed commit, or `scripts/restart.sh` once the cause is fixed; first cutover: BLOCKED |
| `INCIDENT recorded` | HOLD not confirmed; every later deploy, restart and rollback refuses | check the host (below), remove the incident file, then `scripts/restart.sh`; first cutover: BLOCKED |

Incident check (owner only, recorded in the release notes):

```bash
cat /opt/memvid/data/prestop/incident
docker ps -a --format '{{.Names}} {{.Status}} {{.Ports}}' | grep memvid_
curl -s -D - -m 3 http://127.0.0.1:8080/health | head -5
# established ingress only, when the state is understood (first cutover: BLOCKED, stop here):
sudo rm /opt/memvid/data/prestop/incident && cd /opt/memvid/app && sudo scripts/restart.sh
```

Unclean stop (owner only): a role did not end by its own graceful exit, or a role was absent, or
a stop was interrupted and a role it stopped did not exit 0. Each line of the file is time, role,
that stop (`<container id>@<time it finished>`, or `absent:<role>`), what was seen. A
reconciliation names that one stop, so a later stop of the same container is checked again. This step does not repair anything: it records
what was in flight, so the owner decides with the facts. Nothing here is automatic.

```bash
cat /opt/memvid/data/prestop/unclean_stop
docker logs --tail 200 memvid_mindmap_worker      # or memvid_backend, as the line says
```

What restarting the roles does with work that was in flight, from the code at this head:
- Guided mindmap jobs held by that worker stay `running` until a worker runs again; the next
  worker claims a `running` job only once its lease (15 minutes from its last heartbeat) has
  expired (`claim_next_job`, `BE/app/domains/jobs/guided_store.py`). With every role stopped
  nothing changes, so there is nothing to wait for.
- Backend jobs (ingest, chat, upload) with `QUEUE_ENABLED=false` are all marked `interrupted`
  when the backend starts (`reconcile_interrupted`, `BE/app/jobs/queue.py`), except sends whose
  outcome is still unknown, which the send recovery settles during normal service; staged inputs
  stay, and the document asks the user to upload again.
- Not established here: that every staged input, usage reservation and checkpoint of an unclean
  stop is settled. That accounting is still open for the release (365-PD-001/003), so an unclean
  stop on release day is a reason to stop and investigate, not to clear the file.

Read-only list of what was in flight, for the release notes (ID12 = first 12 characters of the
container id from the file):

```bash
cd /opt/memvid/app && sudo docker compose -f docker-compose.prod.yml --env-file /opt/memvid/env/.env \
  run --rm --no-deps backend python -c "import sys; sys.path.insert(0, '/app'); from sqlalchemy import text; \
from app.domains.jobs import guided_store as g; c = g._get_engine().connect(); \
print(c.execute(text(\"SELECT job_id, status, lease_owner, lease_expires_at FROM guided_mindmap_jobs \
WHERE status = 'running'\")).fetchall())"
```

Only when the owner accepts that state, record the decision in the release notes, then mark
those containers reconciled and go on (an `absent:<role>` line is used once). The restart below
is for an established ingress only; on the first cutover this is BLOCKED:

```bash
awk '{print $3}' /opt/memvid/data/prestop/unclean_stop | sudo tee -a /opt/memvid/data/prestop/reconciled_stops
sudo rm /opt/memvid/data/prestop/unclean_stop && sudo scripts/restart.sh
```

Records pending (owner only): a run reopened traffic and was stopped before it wrote the handover,
the ledger and the receipt. The file holds time, commit, image ID and the registry reference. On the first cutover the
redeploy below is the candidate path but is not rehearsed: BLOCKED (FORWARD_ABORT_PLAN.md, A4c).

```bash
cat /opt/memvid/data/prestop/records_pending
tail -n 3 /opt/memvid/deploy-receipts.log; tail -n 3 /opt/memvid/deployments.log
docker inspect --format '{{.Name}} {{.Image}} {{.State.Status}}' memvid_backend memvid_mindmap_worker
# When the running image is the pending one: remove the file and deploy that same commit again
# with the same registry reference, which writes every record through the controller.
read -r _ SHA _ REF </opt/memvid/data/prestop/records_pending; REF="${REF#ref=}"; echo "$SHA $REF"
sudo rm /opt/memvid/data/prestop/records_pending && cd /opt/memvid/app \
  && sudo MEMVID_BACKEND_IMAGE="$REF" scripts/deploy.sh "$SHA"
```

Interrupted first cutover (owner only): the cutover stopped after the legacy backend's stop and
before `ingress_owns_8080` was written. When the controller's own record
`/opt/memvid/data/prestop/first_cutover_started` and the marker are present and no backend
publishes 8080, the topology reads `interrupted` and only `scripts/deploy.sh` (same or fixed
commit, `MEMVID_INGRESS_FIRST_CUTOVER=1` still set) acts on it: it resumes the cutover through the
controller. **BLOCKED for the release until rehearsed on a disposable host** (FORWARD_ABORT_PLAN.md,
A4a and A4b). Any other state with an ingress and no handover reads `unknown`: keep the HOLD,
record what `docker ps -a` and the files under `/opt/memvid/data/prestop/` show, and decide with
the reviewer. Writing the handover or the intent record by hand, or stopping containers by hand
to rerun, is a manual bypass of the controller and not a recovery path.

The marker itself is never deleted by hand: `restart.sh` and `deploy.sh` reopen only after the
receipts (both roles running the selected image, a heartbeat from that worker container in the last 15 s, `/ready` 503 with
`pre_stop` only, `/health` 200 on the commit, then the ingress seen forwarding).

### Restore

`scripts/restore.sh <archive> --yes` restores the EC2 data directory (index, chunk text, input
files, the SQLite stores) from a `scripts/backup.sh` archive through the controller, and ends
**held**: the roles run on the restored data, the ingress keeps answering its own 503, and
`/opt/memvid/restore-awaiting-owner` (outside the data directory) names the archive and its
sha256, the previous data (`/opt/memvid/data.pre-restore-<stamp>`), the archive's controller
state set aside, and the reconciliation report `/opt/memvid/restore-reconcile-<stamp>.json`.
Deploy, restart, rollback and another restore refuse while that file exists.

The report is read-only (`BE/scripts/restore_reconcile.py`): every PostgreSQL document gets
`index_metadata_present` (every chunk id is a key of the restored `index.json`; metadata
membership only, not proof that vectors, text or the document agree: check with a read), `retry_required` (PostgreSQL has chunks
the restored index lacks, typically accepted after the archive was taken), `deleted` or
`no_chunks`. The
owner:

1. reads the report; no document may be left without a disposition;
2. decides each `retry_required` document: an upload again by its owner, or an index rebuild
   from PostgreSQL (`python -m scripts.dung_lai_index_tu_postgres`, a separate step with its own
   yes); PostgreSQL and Storage are not restored by this script and keep their own cutoffs
   (docs/release/v9.5/BACKUP_RUNBOOK.md);
3. does not reopen unless the report says `clean: true`: no `retry_required` document, no
   `id_reuse_rows` and no `duplicate_id_rows`. A `retry_required` document is settled through
   the application while traffic is held, never by deleting rows: its owner's delete
   (`DELETE /api/documents/<id>`, a soft delete; the report then says `deleted`), after which it
   can be uploaded again once traffic reopens. New chunk ids start above every id PostgreSQL
   holds (`store._next_chunk_id`, #365), so the deleted document's ids are never handed out
   again; `index_only_reuse_rows` shows how many the numbering before #365 would have reused
   (scratch runs 51393013024 and 51394128432: a document uploaded again was credited to the old
   one). An index rebuild from PostgreSQL is a separate step with its own yes. After any change
   the report is run again (`docker exec memvid_backend python -m scripts.restore_reconcile`);
4. removes `/opt/memvid/restore-awaiting-owner`, then runs `scripts/restart.sh`, which reopens.

The floor only stops new reuse: ids that two rows already carry (`duplicate_id_rows`) stay wrong
until they are settled, and the report is not clean while any remain. The same report and the
same settling come after EVERY actual swap, a failed restore's recovery included, before any
reopen; with the roles stopped the report runs from a throwaway container on the index mounted
read-only (`docker run --rm --env-file /opt/memvid/env/.env -v /opt/memvid/data/index:/app/index:ro
<recorded image> python -m scripts.restore_reconcile`).

If the record says `FAILED during the swap` and the data directory is missing, the previous data
is at the path it names and the restored copy is kept in the staging directory it names: move
the previous data back to `/opt/memvid/data` (or the restored copy, after reconciling), remove
the record, then `scripts/restart.sh`. `FAILED after the swap` also records an incident: handle
it as above, then remove both files.

## Rollback of the cutover

Forward only (RG-07). `rollback.sh` refuses any commit without the ingress service, break glass
included, so 8080 is never handed back to the backend. A problem after the release is fixed by
a new commit through the same controller. What happens at each point where the first deploy can
stop, and the longest outage: [FORWARD_ABORT_PLAN.md](FORWARD_ABORT_PLAN.md).

## Not part of the three approved steps (needs its own yes)

- Security group: allow inbound 8080 only from the Cloudflare ranges (fact F2, no direct
  bypass). Until then a client that reaches EC2:8080 directly still counts under its own
  address in the login limit (scratch phase A3, forged headers ignored), but it skips
  Cloudflare's own protections.
- Any Cloudflare or Render setting.
