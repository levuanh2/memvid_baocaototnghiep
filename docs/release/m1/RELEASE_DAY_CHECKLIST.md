# M1 ingress release day: exact steps and rollback

Status: **prepared, nothing executed.** Lead: Claude Duet. Reviewer: Personal Dot. Every
command below is run by the owner (Anh), or by someone the owner gives that access to for this
release. No agent has AWS, EC2, Cloudflare or GHCR package access in this project.

Owner decision on record (2026-12-22): the three steps below may be done **only after Personal
Dot approves the exact head of #365**. If #365 changes after that approval, or a step differs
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

Nothing restarts here: containers read the env file only when `deploy.sh` runs `compose up`.

```bash
# On EC2
sudo cp -a /opt/memvid/env/.env "/opt/memvid/env/.env.bak-$(date -u +%Y%m%dT%H%MZ)"
CF4="$(curl -fsS https://www.cloudflare.com/ips-v4)"; CF6="$(curl -fsS https://www.cloudflare.com/ips-v6)"
printf '%s\n%s\n' "$CF4" "$CF6" | grep -cE '^[0-9a-f:.]+/[0-9]+$'   # every line must be a CIDR
TP="$(printf '%s\n%s\n' "$CF4" "$CF6" | paste -sd, -),172.31.250.2/32"
IP="$(printf '%s\n%s\n' "$CF4" "$CF6" | paste -sd' ' -)"
sudo sed -i -e '/^TRUSTED_PROXY_CIDRS=/d' -e '/^INGRESS_TRUSTED_PROXIES=/d' /opt/memvid/env/.env
printf 'TRUSTED_PROXY_CIDRS=%s\nINGRESS_TRUSTED_PROXIES=%s\n' "$TP" "$IP" | sudo tee -a /opt/memvid/env/.env >/dev/null
grep -E '^(TRUSTED_PROXY_CIDRS|INGRESS_TRUSTED_PROXIES)=' /opt/memvid/env/.env
```

Pass: both lines present; `TRUSTED_PROXY_CIDRS` ends with `172.31.250.2/32`.
The release commit's `deploy.sh` refuses to start if either is missing or wrong (`validate_env`).

Rollback: `sudo cp -a /opt/memvid/env/.env.bak-<stamp> /opt/memvid/env/.env`. Before the merge
this changes nothing running. After the merge, restoring it makes the next deploy stop at
`validate_env` before any container changes.

## 2. EC2 pulls the backend image from GHCR (owner; optional for the first release)

The image job pushes `ghcr.io/<owner>/memvid-backend:<sha>` only when the repository variable
`MEMVID_USE_REGISTRY` is `1`; the deploy then pulls it by digest and refuses it unless its
revision label is the deployed commit. With the variable unset, EC2 builds the image itself as
today. I suggest leaving it unset for the first release and turning it on for the next one, so
the first release changes one thing (the ingress).

```bash
# 2a. Owner: a classic token with read:packages only, used once on EC2 (not kept in history)
#     GitHub > Settings > Developer settings > Personal access tokens > read:packages
# On EC2
read -rs GHCR_TOKEN && printf '%s' "$GHCR_TOKEN" | sudo docker login ghcr.io -u levuanh2 --password-stdin; unset GHCR_TOKEN
# 2b. Owner: repository variable (Settings > Secrets and variables > Actions > Variables)
#     MEMVID_USE_REGISTRY = 1
# 2c. After the next deploy, on EC2 (fact F5)
docker image inspect "memvid-backend:$(git -C /opt/memvid/app rev-parse HEAD)" \
  --format '{{index .Config.Labels "org.opencontainers.image.revision"}} {{json .RepoDigests}}'
```

Pass: the label equals the deployed commit and RepoDigests names `ghcr.io/levuanh2/memvid-backend@sha256:…`.

Rollback: delete the variable (deploys build on EC2 again); `sudo docker logout ghcr.io`;
revoke the token. If the pull fails, `deploy.sh` stops at step 4, before the backup gate,
migrations or any restart.

## 3. First cutover of port 8080 to the ingress (happens inside the deploy)

This is the deploy of the release commit, after the owner's yes to merge to `main`. Pick a
quiet time: the old backend still publishes 8080 and does not know the marker, so expect a short
window of refused connections while `compose up -d` replaces it and the ingress binds 8080
(`depends_on: backend`). `deploy.sh` recognises this first rollout by the missing ingress
container and logs `no ingress container running yet (first rollout)`.

Watch from a laptop during the deploy (one line per second):

```bash
while sleep 1; do printf '%s ' "$(date -u +%T)"; curl -s -o /dev/null -m 3 -w '%{http_code}' \
  -D - https://api.studymap.space/health | tr -d '\r' | grep -iE '^(x-upstream|retry-after)' | tr '\n' ' '; echo; done
```

Expect in the `deploy.sh` log (GitHub Actions, deploy job): marker set, `compose up -d`,
`reopen criteria met`, `ingress forwarding to the replacement again`, then `health.sh` passes.

After the deploy:

```bash
# Laptop: forwarded by the ingress
curl -sI https://api.studymap.space/health | grep -iE '^(HTTP|server|x-upstream)'   # 200, cloudflare, x-upstream: backend
# EC2: only the ingress publishes 8080
docker ps --format '{{.Names}} {{.Ports}}' | grep -E 'memvid_(backend|ingress)'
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

## HOLD, ABORT and reopen during the deploy

| What the log says | State | Owner choice |
|---|---|---|
| `withdrawal not observed at the ingress` | old backend running, marker kept, nothing restarted | find why the ingress did not close; `sudo rm /opt/memvid/data/prestop/pre_stop` resumes the old backend |
| backup gate, migration or schema check failed | old containers running, no restart | fix forward; no downgrade |
| `reopen criteria not met within 300s` | replacement running, marker kept, ingress answers 503 | ABORT: deploy a fixed commit. Or REOPEN by hand after the check below |
| `marker removed but the ingress is not forwarding` | marker gone, ingress 503 | check `docker logs memvid_ingress` and `/ready` |

Reopen by hand (owner only, recorded in the release notes):

```bash
cd /opt/memvid/app && docker compose -f docker-compose.prod.yml --env-file /opt/memvid/env/.env \
  exec -T backend python -I -c 'import urllib.request as u,json
for p in ("/ready","/health"):
    try: r=u.urlopen("http://127.0.0.1:8080"+p,timeout=3); print(p,r.status,r.read()[:200])
    except Exception as e: print(p,getattr(e,"code",None),getattr(e,"read",lambda:b"")()[:200])'
# Only if /ready is 503 with reason pre_stop alone and /health is 200 on the deployed commit:
sudo rm /opt/memvid/data/prestop/pre_stop
```

## Rollback of the cutover

Forward only (RG-07): no rollback below the first release. Before the merge, the lead prepares
an "ingress off" commit on top of the release commit that removes the `ingress` service and
publishes `8080:8080` on the backend again, with CI green, so it can go to `main` on the
owner's yes like any deploy. Data, schema and the env file are untouched by either commit; the
extra env lines are ignored without the ingress.

## Not part of the three approved steps (needs its own yes)

- Security group: allow inbound 8080 only from the Cloudflare ranges (fact F2, no direct
  bypass). Until then a client that reaches EC2:8080 directly still counts under its own
  address in the login limit (scratch phase A3, forged headers ignored), but it skips
  Cloudflare's own protections.
- Any Cloudflare or Render setting.
