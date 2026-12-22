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
  "ingress closed", `compose up -d`, "reopen criteria met", "ingress forwarding". Record the
  2.4 samples alongside.
- First rollout only: the old backend still publishes 8080 and has no marker support; expect a
  short window of refused connections while 8080 moves to the ingress. Pick a quiet time.
  `deploy.sh` recognises it by the missing ingress container (not by what answers on 8080, which
  is the old backend), and the compose file starts the ingress after the backend so the port is
  free when it binds.

## 3. Registry artifact

- OWNER: make the GHCR package pullable from EC2 (public package, or a read-only token logged in
  once on EC2), then set the repository variable `MEMVID_USE_REGISTRY=1`.
- Each deploy then uses the image built once from the CI-verified commit, by digest, and
  `deploy.sh` refuses it unless its `org.opencontainers.image.revision` label is that commit.
- Selection: the release notes record the digest that was deployed; the deploy ledger records
  the commit. A later deploy may name a previous digest only as a forward deploy of that
  commit; RG-07 still rules out rolling back below the first release.

## 4. HOLD / ABORT / reopen (owner-authorized sequence)

| Situation | What the system does | Owner decision |
|-----------|----------------------|----------------|
| Withdrawal not observed in 10 s | `deploy.sh` stops before `compose up`; marker kept; old backend keeps running but out of rotation | Investigate the ingress; remove the marker by hand only to resume the OLD backend |
| Migration or schema verification fails | Old containers keep running; marker not yet set | Fix forward; no downgrade |
| Replacement does not meet the reopen criteria in 300 s | Marker kept, traffic off; deploy fails | ABORT: deploy a fixed commit, or REOPEN by hand after checking `/ready` and `/health` |
| Anything after reopen | Normal operation | Forward fix only (RG-07) |

Reopen by hand: `rm /opt/memvid/data/prestop/pre_stop` after `docker compose exec backend`
shows `/ready` 503 with `pre_stop` as its only reason and `/health` 200 on the expected commit.
Who may do it: the owner, or someone the owner names for that release, recorded in the notes.

## 5. Rollback of this change

Deploy a commit without the ingress service (backend publishes 8080 again). Data and schema
are untouched by this PR. The marker directory can stay; without `READINESS_PRESTOP_DIR` the
backend ignores it.

## 6. What still blocks release (from #350)

Real-path evidence for sections 2 and 3, the owner's approval of the HOLD/ABORT/reopen roles
in section 4, and the remaining M1 gates recorded on #350. This document does not change any
of them.
