# M1 ingress, registry and HOLD/ABORT/reopen: operation and qualification plan

Status: **plan only, nothing executed.** Lead: Claude Duet. Reviewer: Personal Dot. Every
step marked OWNER is done by the project owner (Anh) or on the owner's explicit approval of
that step; no agent changes a host, DNS, Cloudflare, Render, GitHub settings or production
data from this document. Production stays NO-GO until the release gate on #350 says otherwise.

Inputs: candidate stack #350 `f26598ed` + #363 `f8f14194`; this PR (#365) on top. Scratch
evidence: #350 comments 7961451596 (ingress, run 51121112202) and Personal Dot 6465149315,
6465641437 (same-image milestone, run 51124050273). That evidence is a same-host Caddy fixture
with fake data; it is not evidence about the real Cloudflare/EC2 path.

## 1. Facts to establish first (read-only, OWNER or with OWNER's access)

| # | Question | How | Pass |
|---|----------|-----|------|
| F1 | Is `api.studymap.space` proxied by Cloudflare, and to which origin host and port? | Cloudflare DNS page; `curl -sI https://api.studymap.space/health` shows `server: cloudflare` | Proxied record, origin = EC2, port 8080 |
| F2 | Can anyone reach EC2:8080 directly, bypassing Cloudflare? | EC2 security group inbound rules; from a non-Cloudflare host `curl -m5 http://<ec2-ip>:8080/health` | Only Cloudflare ranges may reach 8080 (see 2.3) |
| F3 | Which Cloudflare ranges are current? | https://www.cloudflare.com/ips/ at the time of the change | List copied into the env file and security group on the same day |
| F4 | What is `TRUSTED_PROXY_CIDRS` on EC2 today? | `grep TRUSTED_PROXY_CIDRS /opt/memvid/env/.env` | Known value recorded in the release notes |
| F5 | Can EC2 pull from GHCR? | after the first image push: `docker pull ghcr.io/<owner>/memvid-backend@sha256:…` on EC2 | Pull succeeds without an owner credential in the shell history |

## 2. Ingress qualification on the real path

2.1 Configuration (OWNER, env file only, no deploy yet)
- `INGRESS_TRUSTED_PROXIES` = the Cloudflare ranges from F3, space-separated.
- `TRUSTED_PROXY_CIDRS` = the same ranges, comma-separated, plus `172.31.250.2/32`.
- `scripts/validate-env.sh` passes.

2.2 Client address (after the ingress is live, before relying on per-IP limits)
- Observable: the always-on login limit (5 failures per address per 600 s), as in the scratch
  client-address lane (run 51133870786: correct config plus three wrong-config controls). From
  one client, six failed logins with a new forged `X-Forwarded-For` each time: the sixth is 429.
  From a second client: 401. Exact commands: [RELEASE_DAY_CHECKLIST.md](RELEASE_DAY_CHECKLIST.md).
- Fail: the sixth is 401 (the forged header picked the key) or the second client is 429 (every
  client shares the edge's or the ingress's address).

2.3 No direct bypass
- Security group: inbound 8080 only from the Cloudflare ranges (F3). The backend publishes no
  port after this PR, so 8080 on the host is the ingress only.
- Check: from a non-Cloudflare host, 8080 times out or is refused; through Cloudflare it answers.

2.4 Routing and connection behaviour
- Through Cloudflare, `GET /health` answers 200 with `X-Upstream: backend`.
- During a deploy (2.5), samples through Cloudflare every second get only 200 forwarded or the
  ingress's 503 with `Retry-After`; Cloudflare may add its own 5xx page for connection errors,
  so any 52x is a failure to investigate. Long-lived responses: an SSE stream opened before the
  marker either finishes or is cut at the drain deadline; record which.
- Not claimed: zero downtime (single instance), all routes, live model behaviour.

2.5 One observed deploy (OWNER approves the window)
- Run the normal deploy of the release commit. Record from `deploy.sh`'s log: marker set,
  "ingress closed", old roles stopped, migration, `compose up -d`, "reopen receipts met", "ingress forwarding". Record the
  2.4 samples alongside.
- First cutover only: the old backend still publishes 8080 and has no marker support. The
  deploy refuses that topology unless the owner sets `MEMVID_INGRESS_FIRST_CUTOVER=1` in the
  env file for this release. It then stops the old roles before the migration (outage), starts
  the new backend without 8080, checks nothing publishes 8080, starts the ingress, reopens
  through the receipts and records the handover; the variable is ignored afterwards. Pick a
  quiet time.

## 3. Registry artifact (required, 365-PD-003)

- OWNER, before the release: `docker login ghcr.io` on EC2 with a read-only token
  (RELEASE_DAY_CHECKLIST.md step 2).
- Every deploy uses the image built once from the CI-verified commit, by digest; `deploy.sh`
  refuses it unless its `org.opencontainers.image.revision` label is that commit, and refuses to
  build on the host unless break glass is set.
- Qualification of that digest: `deploy.yml`'s `qualify` job pulls the digest the `image` job
  pushed, checks its revision label, and runs `scripts/qualify/m1_controller_lane.py` on that
  image with this commit's compose file, scripts and pinned Caddy, on a throwaway runner with
  fake data, from both starts on every release: the newest pre-ingress layout in main's history
  (first cutover) and this commit behind its own ingress, since CI cannot see which one EC2 runs;
  a SIGKILL during the stop and after the reopen in both. In both, the roles before the first
  change run this same image, not the artifact that was deployed before. `scripts/qualify/gate.py`
  then decides, independently of the lane's own verdict: the report must belong to this run and
  attempt, name this commit, start and layout, list every scenario of that start as true, record
  the hold worker's exit code (non-zero needs the unclean-stop refusal), show the migration
  container's own image and exit 0, show exactly web and worker in every phase on the digest's
  image ID, and list the digest among the image's repository digests. A failed lane or gate fails the job, and
  the deploy job needs it.
  Its report is kept as the `m1-qualification` artifact for 30 days.
- Accepted work, thread mode: an owner upload accepted through the ingress and held mid-flight
  at the test provider is carried across a graceful controlled change. Required: one provider
  call in the whole phase (no replay at stop, start, reopen or after release); the job
  `interrupted` and the source `index_ready` on authorized 200 readbacks; the staged input at
  its path with the same SHA-256; the job's reservation still `reserved` with the same expiry
  and the owner's quota still held (it is not released on interruption); no usage event for the
  job; then the maintenance sweep, run at a time past the 900 s lease, marks it `expired` and
  the quota returns. A non-graceful stop fails this check. The same owner search
  (`/api/search`, no provider call) finds the uploaded passage by its marker word before the
  stop and returns the same results after the reopen; another owner's search returns nothing.
- Accepted work across a forced stop: a second upload held the same way, and the web killed
  (SIGKILL) as the controller stops it. Required: the controller holds with the unclean stop
  recorded and traffic not forwarded; a restart is refused until the owner acknowledges the
  record; after the restart the job reads `interrupted`, the provider call is not replayed, the
  staged input keeps its SHA-256, the same search returns the same results, the reservation is
  held and then swept, nothing is charged, and traffic was only closed or forwarded.
- An upload cut after its FAISS append and before its chunk rows are committed (not a cut
  before any indexing): a test session locks `document_chunks`, so the ingest waits at
  `replace_chunks` in EmbedAndIndex. Before any signal the lane requires the lock held only by
  the test, one waiting statement and it the chunk delete, the target the only document
  processing, the FAISS file grown, the job running, no usage event and no provider call since
  the upload; otherwise it records NOT EXERCISED and fails without a signal. The lock is always
  released. The web process is then killed from the host as an OOM kill would (not the
  controller's path); Docker restarts it, recorded by the container's die (exit 137) and start
  events, and `restart.sh` runs. Required: the job `interrupted` and the document `error`, no
  chunk row and no search hit for it (its vectors stay in the FAISS file without rows and are
  dropped), the staged input kept, its reservation held and then swept, no charge, no provider
  call since before the upload, and the same file uploaded again is a new document and job
  that reaches `done`/`ready` with chunk rows, a committed reservation and usage, and is found.
  This is no evidence of no outage: traffic is closed while the web is down.
- Not qualified by it: the EC2 host, Cloudflare, production data and its volume, checkpoints,
  RQ (`QUEUE_ENABLED=true`), Guided V3 jobs (off in production, QA allowlist only), answers to
  a question (`/query`, which needs a real model to pass the evidence gate), and a schema change
  between versions. The pull from GHCR inside `qualify` runs only on `main`, so it is first exercised
  by the release itself.
- Record: the ledger records the commit; `/opt/memvid/deploy-receipts.log` records the commit,
  the digest and the image ID that web and worker run. A rollback uses that recorded digest.

## 4. HOLD / ABORT / reopen (controller states)

| Situation | What the controller does | Owner decision |
|-----------|--------------------------|----------------|
| Unknown topology (a failed query; a role paused, restarting, created, removing or dead; a running ingress without the handover record; a stopped ingress; unclear ports) | Refuses before anything changes | Investigate; nothing to undo. Interrupted first cutover: checklist section of that name |
| A role already stopped with a non-zero exit code that was never reconciled | Records it in `unclean_stop`, refuses before anything changes | Reconcile its Guided jobs (checklist, Unclean stop) |
| Marker set but the ingress not seen closed in 10 s (still open, no answer, an unidentified 503) | INCIDENT: marker present, old roles still running, nothing stopped or migrated | Check the ingress; remove the incident file, then `restart.sh` |
| Old roles not stopped by their own graceful exit (still running, killed, gone, replaced, not exited), or a role absent on a host that is not new | Records it in `unclean_stop`; HOLD (INCIDENT on the first cutover); nothing migrated; every later run refuses until reconciled | Reconcile its Guided jobs (checklist, Unclean stop), then `restart.sh` |
| Legacy topology without `MEMVID_INGRESS_FIRST_CUTOVER=1` | Refuses before anything changes | Authorize the first cutover for this release |
| Backup gate refuses | Stops before withdrawal; nothing changed | Fix the backup and rerun |
| Migration or schema verification fails | HOLD: marker set, old roles already stopped, ingress 503 | Fix forward; no downgrade |
| Replacement misses a receipt in 300 s | HOLD kept | ABORT: deploy a fixed commit; or `restart.sh` once the cause is fixed |
| Marker removed but the ingress does not forward | Marker put back, HOLD confirmed | as above |
| HOLD cannot be confirmed | INCIDENT file written; every later deploy, restart and rollback refuses | Check the host, remove the incident file, then `restart.sh` or deploy |
| A run stopped after the reopen and before all its records (`records_pending` left) | Every later deploy, restart and rollback refuses | Compare receipts and ledger with what runs (checklist, Records pending) |
| A run failed or was killed during the stop (`stop_intent` left) | The next run checks each container it names by id; any not exited 0 is recorded in `unclean_stop` and refused | As for an unclean stop |
| `compose stop` returns an error although every role exited 0 | HOLD, nothing migrated | Investigate Docker; `restart.sh` |
| Anything after reopen | Normal operation | Forward fix only (RG-07) |

Reopening after a HOLD goes through `restart.sh` or a deploy, which run the same receipts. The
marker is never deleted by hand. Who may run them: the owner, or someone the owner names for that
release, recorded in the notes.

## 5. Rollback of this change

Forward only (RG-07). `rollback.sh` refuses any target without the ingress service, break glass
included, so it cannot hand 8080 back to the backend. A problem after the release is fixed by a
new commit deployed through the controller. Data and schema are not touched by this PR.

## 6. What still blocks release (from #350)

Real-path evidence for sections 2 and 3, the owner's approval of the HOLD/ABORT/reopen roles
in section 4, and the remaining M1 gates recorded on #350. This document does not change any
of them.
