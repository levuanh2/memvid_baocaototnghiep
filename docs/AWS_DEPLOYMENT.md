# AWS EC2 Production Deployment

Runbook for the `docker-compose.prod.yml` stack: **backend only**
(Flask/Gunicorn monolith, unchanged app code). Supabase Postgres + Storage
kept external, FPT AI + Gemini kept external. No Ollama, no local
embedding/reranker, no Redis, no worker.

**Frontend stays permanently on Render Static Site**, deployed and
configured there — out of scope for this document and this compose file.
The only thing that ties the two together is CORS on the backend side and
`VITE_API_BASE`/`VITE_API_URL` on the Render side (see CORS, below).

Background/reasoning lives in `AWS_DEPLOYMENT_PLAN.md` at the repo root —
written for the earlier backend+frontend-on-EC2 design and not fully
updated for this backend-only split; treat it as historical context, this
document is the current operational how-to.

## Directory structure

```
/opt/memvid/
├── app/                                 # git clone of this repo
│   ├── docker-compose.prod.yml
│   └── scripts/*.sh
├── env/
│   └── .env                             # copied from .env.example.aws, filled
│                                         # in, chmod 600 — never in git
├── data/
│   ├── index/                           # FAISS index files
│   ├── memory/                          # jobs/logs/conversations/users sqlite
│   │   └── checkpoints.sqlite           # LangGraph HITL checkpointer —
│   │                                    # scripts/deploy.sh (via
│   │                                    # ensure_data_layout in _lib.sh)
│   │                                    # creates this as an empty FILE
│   │                                    # automatically if it's missing, and
│   │                                    # self-heals if Docker previously
│   │                                    # auto-created it as an empty
│   │                                    # directory — no manual step needed
│   └── input_docs/                      # staged uploads (durable copy is in
│                                         # Supabase Storage; this is scratch)
└── backups/                             # created by scripts/backup.sh
```

Not bind-mounted, and deliberately so: `/tmp` inside the backend container.
Werkzeug's transient upload spooling is correctly ephemeral there — it never
needs to survive a restart.

## Ingress (M1, L-M1-5a)

`docker-compose.prod.yml` puts a reverse proxy (`ingress`, Caddy pinned by digest,
`deploy/ingress/Caddyfile`) in front of the backend. It is the only published port, still
`8080`, so Cloudflare's origin does not change. The backend is reachable only on the compose
network. The proxy checks backend `/ready` every 250 ms and forwards only while it is 200;
otherwise every client gets the proxy's own 503 with `Retry-After: 5` (no `X-Upstream`).

The controller (`scripts/_lib.sh`, used by `deploy.sh`, `restart.sh`, `stop.sh` and
`rollback.sh`, all under the deploy lock) has three states: OPEN (no marker, proxy forwarding),
HOLD (marker `/opt/memvid/data/prestop/pre_stop` present, proxy seen answering its own 503) and
INCIDENT (`/opt/memvid/data/prestop/incident`: a HOLD could not be confirmed). Two more records
outlive a run and make every later deploy, restart and rollback refuse until the owner
reconciles them: `unclean_stop` (a role that did not end by its own graceful exit) and
`records_pending` (a run stopped after reopening traffic, before its records). A third,
`stop_intent`, is written before the roles are stopped and checked by the next run if the stop
never finished. The backend
mounts the marker directory read-only; startup never clears the marker.

A deploy, in order:
1. pulls the image CI built from the commit, by digest, and refuses it unless its revision
   label is the commit (building on the host is break glass only);
2. checks the pre-migration backup;
3. reads the topology from a complete container observation; a Docker or container query that
   fails, a proxy container without the handover record (an interrupted first cutover), a
   stopped proxy, unclear ports or the legacy layout without the owner's authorization stop the
   deploy with nothing changed. With the proxy owning 8080 it sets the marker and waits for the
   proxy's own 503 (`Retry-After: 5`, its JSON error, no `X-Upstream`) within
   `MEMVID_WITHDRAW_TIMEOUT_SEC` (10 s); if that is not seen, the HOLD cannot be confirmed and an
   INCIDENT is recorded (the old roles are still running, nothing is stopped or migrated);
4. stops the old backend and worker and requires each to be stopped by its own graceful exit
   (code 0); a role still running or killed stops the deploy before the migration;
5. migrates and verifies the schema;
6. starts the replacement roles (they start held by the marker) and runs `health.sh`;
7. reopens only on every receipt: web and worker are running the selected image, the new
   worker container itself (its id is in the heartbeat's worker id) has heartbeated since it
   started and within the last 15 s, `/ready` is 503 with `pre_stop` as its only reason and
   `/health` is 200 on the commit (`MEMVID_REOPEN_TIMEOUT_SEC`, 300 s); then it removes the
   marker and must see the proxy forwarding (`MEMVID_FORWARD_TIMEOUT_SEC`, 10 s);
8. records the first-cutover handover, the commit in the ledger and the running artifact in
   `/opt/memvid/deploy-receipts.log`. The controller stays armed until these are written: a
   write that fails after the reopen re-closes traffic to a HOLD.

Any failure after the marker is set puts the marker back and confirms the HOLD, or records an INCIDENT,
which stops every later deploy, restart and rollback until the owner checks the host and removes
that file. There is one instance: clients get 503 + Retry-After from step 3 until step 7, which
includes the migration. This is not zero downtime.

`restart.sh` (no arguments) restarts both roles through steps 3, 4, 6 and 7, and only when the
last receipt, the running backend's commit and image, and the checkout all agree. `stop.sh` runs
steps 3 and 4 and leaves the HOLD; `restart.sh` brings the roles back. Reopening after a HOLD is
done by `restart.sh` or a deploy, never by deleting the marker by hand.

Client address: the backend's TCP peer is the proxy (fixed `172.31.250.2`). Set
`TRUSTED_PROXY_CIDRS` to the Cloudflare ranges plus `172.31.250.2/32`, and
`INGRESS_TRUSTED_PROXIES` to the Cloudflare ranges (space-separated) so the proxy extends
X-Forwarded-For instead of replacing it. Check it with the login-limit method in
docs/release/m1/RELEASE_DAY_CHECKLIST.md before relying on the per-IP limits.

First cutover: the old backend publishes 8080 itself and knows no marker. The deploy refuses
that topology unless the owner has put `MEMVID_INGRESS_FIRST_CUTOVER=1` in the env file for
this one release. Then it stops the old roles before the migration, starts the new backend
without 8080, checks that nothing publishes 8080, starts the proxy, reopens through the same
receipts and records `/opt/memvid/data/prestop/ingress_owns_8080`; after that the variable is
ignored and only the routine path applies. Expect the outage of steps 3 to 7.

## Registry image (M1)

`.github/workflows/deploy.yml` builds the backend image once from the CI-verified commit,
labels it with that commit (`org.opencontainers.image.revision`) and pushes it to
`ghcr.io/<owner>/memvid-backend`; the deploy job runs only after that job succeeded and passes
the image by digest. The EC2 host must be logged in to `ghcr.io` with a read-only token before
the first release. A rollback uses the digest recorded for its target in
`/opt/memvid/deploy-receipts.log`.

## Network

Before M1 the backend container published `8080` directly to the host; with M1 the
`ingress` service publishes it instead (see "Ingress" above). The
Render frontend (and any browser) talks to it cross-origin, directly on
that port.

This changes what the EC2 security group needs, compared to any earlier
plan that assumed nginx/Certbot on this box: **open the backend's port
(8080, or whatever it's fronted by) to the internet; 80/443 aren't used by
this compose file at all.**

**TLS is out of scope for this compose file.** Backend-on-Render-frontend
means the browser calls the EC2 backend directly and cross-origin — if that
call is `https://`, plain `http://backend-ip:8080` will fail with a
mixed-content error from the Render page. If HTTPS is needed in front of
the backend, it has to be added outside this compose file — an AWS ALB with
an ACM certificate is the standard fit for "one EC2 instance, no ECS/K8s."
That's a separate, deliberate infrastructure decision, not something this
runbook implements.

## Environment variables

Template: `.env.example.aws` at the repo root. Copy it to `/opt/memvid/env/.env`,
fill in real values, `chmod 600`. The template only includes what this
backend-only deployment actually needs: Supabase, FPT AI, Gemini, auth,
gunicorn, CORS. Render-only, dev/test-only, and (now) frontend-build-only
variables are intentionally omitted — `VITE_API_BASE` in particular is
Render's concern now, not this file's.

`scripts/deploy.sh` validates every variable in `_lib.sh`'s `REQUIRED_ENV_VARS`
list is present and non-empty **before** it builds anything — a missing
secret fails the deploy immediately instead of failing partway through a
build or, worse, after the container is already up. Run the same check on
its own with `scripts/validate-env.sh`.

Two things worth double-checking before first boot:

- `OLLAMA_HOST` must be an **empty string**, not merely unset — `llm_factory`
  only drops Ollama from the provider chain when this is literally blank.
- `ALEMBIC_PRODUCTION_HOST` / `ALEMBIC_PRODUCTION_DB` must name the real
  Supabase host/db exactly — the migration guard refuses to run against
  production otherwise (fails closed, by design).

## CORS (the piece that actually connects Render to EC2)

Since frontend and backend are on different origins now, `CORS_ORIGINS`
matters more than it used to — this is a real cross-origin browser call,
not same-origin-behind-nginx. Set it to the exact Render frontend URL once
known (e.g. `https://studymap-web.onrender.com`); `*` is the current
default but is the weaker posture of the two.

On the Render side (not this repo's concern to deploy, but relevant to get
right): `VITE_API_BASE` (or `VITE_API_URL` — `FE/src/utils/api.js` accepts
either) must be set to this backend's public origin, with **no** `/api`
suffix — `apiUrl()` builds requests as `base + path` against the Flask
app's bare routes (e.g. `/health`, `/query`) directly, it does not expect
or use an `/api/` prefix. Nothing about this changed with the frontend move
— there was never an nginx path-rewrite the frontend code actually depended
on.

## Deployment

First-time setup, once per server — just enough for `deploy.sh` to take over
from here (it creates every data directory and file itself):

```bash
sudo mkdir -p /opt/memvid/env
sudo chown "$USER":"$USER" /opt/memvid
cp /opt/memvid/app/.env.example.aws /opt/memvid/env/.env
# edit /opt/memvid/env/.env with real values
chmod 600 /opt/memvid/env/.env
```

Every normal deploy (first time and every update) — from `/opt/memvid/app`,
using the exact 40-character `main` commit SHA whose CI run passed:

```bash
scripts/deploy.sh <ci-verified-main-sha>
```

`deploy.sh` derives the GitHub owner/repository from `origin` and verifies
through GitHub's public API that the exact SHA has a successful `ci.yml` run
for a push to `main`; it fails closed if evidence is absent or unreachable.
Both deploy and rollback also take a non-blocking host lock at
`${MEMVID_LOCK_FILE:-/opt/memvid/deploy.lock}`, so a competing operation
fails fast instead of racing the checkout or Compose stack.

`deploy.sh` runs, in this exact order, and stops at the first failure:

1. **Validate environment** — every required variable present and non-empty.
2. **Ensure data layout** — creates every bind-mounted directory/file that's
   missing (including `checkpoints.sqlite`, as an empty file, self-healing
   if Docker previously auto-created it as a directory).
3. **Pin code** — verifies CI evidence, fetches `origin/main`, proves the SHA
   is on current main, and resets to it. It refuses any modified, untracked or
   git-ignored file under `BE` or in `docker-compose.prod.yml`
   (`git status --ignored`), even with `MEMVID_FORCE_RESET=1`, because
   `BE/Dockerfile` copies the whole `BE` context into the image. Remove such
   files on the host; `scripts/deploy_preflight.sh` lists them. Main is fetched/rechecked again immediately
   before migration and immediately before activation.
4. **Build** the backend image.
5. **Migrate** — `python -m scripts.run_migrations --moi-truong production`
   runs as part of every deploy, not as a separate manual step. This is the
   repo's only sanctioned production migration entry point (see Migrations,
   below) — **never** call bare `alembic upgrade head` against production,
   it bypasses the safety checks below and fails closed on
   `TEST_DATABASE_URL chưa đặt` instead. Safe to re-run: it no-ops when the
   schema is already current.
6. **Start** the backend (`compose up -d`).
7. **Health check** — `scripts/health.sh`; the deploy fails (non-zero exit)
   if the backend is unhealthy.

## GitHub Actions auto-deploy

### Before merging Round 8.4A: run the EC2 preflight (read-only)

The pinned deploy was tested with a mocked server and mocked Docker only. The
first real run is the first deploy after merge. It stops, and leaves the
running release untouched, if the host lacks any requirement. A hotfix would
then not ship either. On the EC2 host, before merging:

```bash
curl -fsSL https://raw.githubusercontent.com/levuanh2/memvid_baocaototnghiep/fix/studymap-v4-round8-4-deploy-safety/scripts/deploy_preflight.sh \
  | MEMVID_APP_DIR=/opt/memvid/app bash
```

It changes nothing. It checks `flock`, `curl`, `python3`, `git`,
`docker compose`, the env file, write access for `/opt/memvid/deploy.lock` and
`/opt/memvid/deployments.log`, a clean checkout with no untracked files under
`BE/`, and that `api.github.com` is reachable. Fix every `FAIL` first, then
watch the first deploy's log. After merge, run the same check as
`bash scripts/deploy_preflight.sh`.

`.github/workflows/deploy.yml` runs the pinned flow above automatically:
triggered by the completion of the `CI` workflow, gated to only fire when
that CI run passed, was for a push (not a PR), and was on `main`. On a
green run it validates repository/workflow identity, compares the run SHA to
remote main, and skips successfully if main has advanced. Otherwise it streams
the verified `scripts/deploy_remote.sh` over SSH and deploys that exact SHA.
Only explicit supersession branches may return 75; unrelated child status 75
is normalized to failure 70. A genuine 75 restores the previous checkout.

The two Render Blueprint services use `autoDeployTrigger: checksPass`.
Render counts GitHub conclusions `success`, `neutral`, and `skipped` as
passing; any failure or zero detected checks blocks deployment. On PRs, path
filters can skip **Frontend Tests/Build**, **Backend Unit/Integration**, **E2E
Critical Flows**, and **Docker Build** (with **Docker Compose Run** cascading);
all are forced active on `main`. **CI / required** aggregates the active
required jobs and fails on a failure or cancellation.

Render pins nothing to a workflow-run SHA: it deploys the newest main commit
whose checks passed. After merge, a human must verify Blueprint sync and that
**both studymap-web and studymap-api → Settings → Auto-Deploy** show **After CI
Checks Pass**. Also verify the workspace **Overlapping Deploy Policy**; choose
**Override** if latest-only activation is required. Render's **Wait** policy
allows an older running deploy to finish, skips intermediates, then runs the
newest. See https://render.com/docs/deploys#handling-overlapping-deploys.
Repository automation cannot verify these live dashboard settings.

### When CI is red: flaky check or emergency hotfix

Operational rules: rollback accepts only exact SHAs already in the deployment
ledger, which **starts empty**: until the first pinned deploy is recorded, every
rollback is a break-glass rollback. `MEMVID_BREAK_GLASS=1` together with
`MEMVID_BREAK_GLASS_REASON="<why>"` is the single human override. Normal pinned
deploys also require outbound access from EC2 to `api.github.com` to verify
the SHA's successful CI run. If GitHub is unavailable, deployment stops unless
an operator explicitly chooses break glass.

Since 8.4A, EC2 deploy requires the whole `CI` workflow to succeed, while
Render `checksPass` requires every GitHub check on the main commit to pass.
Track B adds the blocking **Fixture Smoke** job, so one flaky UI test blocks
both backend and frontend deployment.

Normal remedy: open **GitHub → Actions → the failed CI run → Re-run failed
jobs**. Per GitHub's `workflow_run` event documentation, `completed` occurs
again when the re-run attempt completes; once it is green, `deploy.yml` applies
the same gate and SHA pinning, and Render picks up the commit after all checks
are green.

Emergency bypass (human operator only; make an explicit, logged decision):

```bash
# Backend, after SSH to EC2
cd /opt/memvid/app && git fetch origin main
MEMVID_BREAK_GLASS=1 MEMVID_BREAK_GLASS_REASON="incident-123 hotfix while CI flaky" \
  ./scripts/deploy.sh <full-current-main-sha>
```

The pinned backend path still refuses a SHA other than current `origin/main`.
The same `MEMVID_BREAK_GLASS=1` flag is the only escape hatch for an unpinned
deploy, unverifiable pinned CI evidence, or an unledgered rollback. It refuses
to run without a reason, writes a `break-glass-attempt` line (user, reason)
BEFORE changing anything, then `break-glass` on success or `break-glass-failed`
on failure. Only `deploy`, `rollback` and successful `break-glass` lines make a
SHA eligible for a normal rollback. The ledger is an audit aid, not a security
boundary against the deploy user, who can edit it and can use break glass.
For frontend, use **Render → studymap-web → Manual Deploy → latest commit**.
Both actions bypass CI and must be followed by a normal green CI run.

**Required GitHub Secrets** (Settings → Secrets and variables → Actions):

| Secret | Value |
|---|---|
| `EC2_HOST` | the server's IP or hostname |
| `EC2_USER` | `ubuntu` |
| `EC2_SSH_KEY` | the private key matching a public key already in that user's `~/.ssh/authorized_keys` on the server |
| `EC2_KNOWN_HOSTS` | the server's SSH host key, pinned — see below |

**`EC2_KNOWN_HOSTS` — generate ONCE, by hand, not by the workflow.** The
workflow deliberately never queries the server for its own host key at
runtime (that would mean trusting whatever key is presented at deploy
time, which is exactly what host-key pinning exists to avoid). Run this
yourself, from a machine you trust, before the first deploy:

```bash
ssh-keyscan -H <EC2_HOST> > known_hosts_ec2.txt
cat known_hosts_ec2.txt
```

Paste the full contents of `known_hosts_ec2.txt` (usually 1–3 lines, one
per host key algorithm) as the value of the `EC2_KNOWN_HOSTS` secret,
verbatim — the workflow writes it to `~/.ssh/known_hosts` as-is and connects
with `StrictHostKeyChecking=yes`, so a mismatch (server key rotated,
instance rebuilt) fails the deploy loudly rather than silently trusting a
new key. If the server's host key ever changes on purpose, re-run
`ssh-keyscan` and update the secret — that's the only time this needs
touching again.

## Migrations

`BE/scripts/run_migrations.py` is the repo's only sanctioned way to run
Alembic against a real database — `deploy.sh` calls it, nothing here calls
bare `alembic` directly. It exists because of a real incident
(`BE/shared/migration_guard.py`'s docstring: 2026-09-05, a bare Alembic
invocation outside pytest silently targeted production and wiped a column's
contents on 22 rows). The guard is fail-closed by design:

- Default target is **test**, and it requires `TEST_DATABASE_URL` — there is
  no fallback to `DATABASE_URL`. Production is reached only by explicitly
  passing `--moi-truong production` **and** having `ALEMBIC_ALLOW_PRODUCTION=1`
  set for that one invocation.
- Even then, `ALEMBIC_PRODUCTION_HOST`/`ALEMBIC_PRODUCTION_DB` (from
  `.env`) must name the real target exactly, and the check runs a second
  time against the *live* connection's `current_database()` — a connection
  string can lie (pooler routing, `PGDATABASE` overrides); the server it
  actually reaches cannot.
- `BE/alembic/env.py` enforces the same check independently, so it holds
  even if something ever calls Alembic a different way.

`deploy.sh` passes `ALEMBIC_ALLOW_PRODUCTION=1` only to that one
`compose run` (via `-e`), never as a line in `.env` — the same shape
`render.yaml`'s `buildCommand` uses. A standing `ALEMBIC_ALLOW_PRODUCTION=1`
in the env file would make the "does the caller actually mean production"
check permanently true, which defeats the point of it.

## Rollback

```bash
scripts/rollback.sh <full-ledgered-sha>
```

M1: the first ingress release is forward-only (RG-07). A target whose tree has no `ingress`
service is refused before any checkout, break glass included. Other targets roll back through
the ingress controller (withdraw, stop, start, receipts, reopen; no migration) on the image
digest recorded for their earlier deploy; a target with no such record is refused before
checkout, break glass included (there is no local build). The first ingress release therefore
has no rollback target.

Requires an exact full commit SHA already recorded in
`${MEMVID_DEPLOY_LEDGER:-/opt/memvid/deployments.log}`; arbitrary tags and
branches are refused. Nothing is inherited: a SHA becomes eligible only when
this ledger recorded it as deployed, so the release running before Round 8.4A
(and any never-recorded SHA) needs `MEMVID_BREAK_GLASS=1` plus
`MEMVID_BREAK_GLASS_REASON`. Rollback takes the same host lock as deploy,
refuses modified, untracked or git-ignored files under `BE/`, resolves
`<sha>^{commit}`, checks out that
exact SHA detached, exports `APP_BUILD_SHA`, rebuilds/restarts, health-checks,
and only then appends `<utc> <sha> <rollback|break-glass>`.

The detached HEAD never leaks into the next pinned deploy: `scripts/deploy.sh`
checks out the requested CI-verified main SHA before building, regardless of
what ref it finds. Running `deploy.sh <ci-verified-main-sha>` after a rollback
is the normal way back to the approved code.

Track A exports `APP_BUILD_SHA` during deploy and rollback. Track B consumes
it in `docker-compose.prod.yml` and exposes it as the `/health` `revision`;
both PRs are required before runtime provenance is visible.

Rollback only reverts backend code/images. A migration that ran forward
before the rollback is not automatically reversed — check `alembic history`
if the rollback target predates a schema change. It also has nothing to do
with the frontend — that's a separate rollback on Render if ever needed.

## Backup

```bash
scripts/backup.sh
```

Archives `/opt/memvid/data` (index, memory/sqlite, checkpoints, input_docs) into
`/opt/memvid/backups/memvid-data-<timestamp>.tar.gz` plus a `.sha256` file. The stack may
keep running: every `*.sqlite` file is copied with SQLite's online backup API (consistent,
includes rows still in the `-wal` file) instead of being tarred raw, and each snapshot must
pass `PRAGMA integrity_check`. Needs `python3` on the host (already a deploy prerequisite).

It does **not** back up Postgres or Supabase Storage. On the Supabase **Free plan** (the
current production plan) nothing backs them up automatically: no daily backup, no PITR.
Before any release that runs migrations, take a logical Postgres backup yourself
(`pg_dump --format=custom` as the table owner over the session pooler) and export the Storage
bucket; see `docs/release/v9.3/GATE1_HOSTED_TEST_PLAN.md` §5.

Run on a cron schedule per your retention needs — nothing here schedules it
automatically.

## Restore

```bash
scripts/restore.sh /opt/memvid/backups/memvid-data-<timestamp>.tar.gz
```

Destructive — stops the stack, moves the current `data/` dir aside (kept as
`data.pre-restore-<timestamp>`, not deleted), puts the archive's `data/` in place, restarts.
Prompts for confirmation unless run with a trailing `--yes`.

Fail-closed: **before** the stack is stopped the archive must match its `.sha256` (when
present), be a readable `.tar.gz` whose members all sit under `data/`, contain
`memory/checkpoints.sqlite`, extract completely into a staging directory, and every SQLite
file in it must pass `PRAGMA integrity_check`. Any failure leaves the running stack and its
data untouched. Scenarios: `scripts/tests/test_backup_restore.sh` (CI job "Deploy script
tests").

## Updating

Same as Deployment — `scripts/deploy.sh` is the update path (sync, build,
migrate, up, health-check). No separate "update" script; a fresh deploy of
the same running version is a no-op beyond the git sync finding nothing new.

## Health check

```bash
scripts/health.sh
```

Checks the backend's `/health` (from inside the container) and exits
non-zero on failure. `compose ps` output is printed either way.

External uptime monitoring should hit the backend's public URL directly
(`http://<host>:8080/health`, or through whatever fronts it if you've added
an ALB). Frontend uptime is Render's own concern now, not this instance's.

## Troubleshooting

- **Backend won't start:** `scripts/logs.sh backend`.
- **Backend healthy per Docker but app is broken:** `/health` only reports
  `query_graph_ready`/`ingest_graph_ready`, not whether AI providers are
  reachable — check `scripts/logs.sh backend` for FPT AI/Gemini call errors.
- **Browser blocks the API call from the Render page (mixed content /
  CORS):** two separate things to check — (1) if the Render page is
  `https://` and the backend URL is plain `http://`, the browser blocks it
  before CORS is even evaluated; the backend needs to be behind something
  that terminates TLS (see Network, above). (2) If it's a CORS error
  specifically (not mixed content), confirm `CORS_ORIGINS` in
  `/opt/memvid/env/.env` actually names the Render frontend's exact origin
  (or is still `*` during initial testing).
- **HITL pause/resume not surviving a restart:** `deploy.sh` creates
  `/opt/memvid/data/memory/checkpoints.sqlite` automatically, but if it was
  ever created by hand or by an older deploy, confirm it's actually a file,
  not a directory: `docker compose exec backend ls -la /app/checkpoints.sqlite`.
  If it's a directory, `scripts/deploy.sh` (via `ensure_data_layout`) fixes
  it automatically on the next run, but only if the directory is empty —
  a non-empty one makes the script stop and ask a human to look, rather
  than guess.
- **Uploads failing / index not restoring after a redeploy:** check
  `SUPABASE_URL`/`SUPABASE_SECRET_KEY` are actually set — a known-issues
  entry in this repo flagged these as possibly unset on Render at one point;
  confirm they're genuinely populated in `/opt/memvid/env/.env` before
  assuming the app is broken.
