# RG-01 disposable packaging: runner availability and plan

Asked by Dot Business on #330 (comment 7724473476). **Status: NOT RUN.** This runner cannot
build the candidate's own image faithfully, so no image was built and nothing was activated.
The earlier source/process rehearsal was not rerun as a substitute, and the normal CI Docker
job (dev Compose) is not counted.

## What this runner has (2026-12-15 ~05:20Z)

| Item | Finding |
|---|---|
| Docker | Engine 29.10.1 client and daemon installed; no daemon was running. A daemon started locally on this cloud computer worked (overlayfs, cgroup v1, root). |
| Compose | v5.8.1 plugin |
| Registry pull | `python:3.11-slim` pulled, digest `sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34` |
| PyPI | reachable |
| Debian package mirror (`deb.debian.org`) | refused by this session's network policy |
| PyTorch CPU wheel index (`download.pytorch.org`) | refused by this session's network policy |

`BE/Dockerfile` at the candidate installs `tesseract-ocr`, `tesseract-ocr-vie` and `curl` with
apt in the runtime stage. Its `requirements.txt` pins `torch==2.5.1+cpu` from the PyTorch CPU
index. Neither source is reachable here. Swapping in another torch build, skipping the apt
layer, or copying a host virtualenv would produce a different artifact, so none of these
counts as the candidate image. No other route to those hosts was tried.

## Candidate-only packaging plan (for a runner that can build it)

1. **Immutable input.** `git archive` of composed commit `f82f3c6c` (tree `a1feacaf`), `BE/`
   only, with the repository's `BE/Dockerfile` unchanged. Record the BE subtree id, the base
   image digest resolved during the build, the final image id and digest, and `pip freeze` from
   the image.
2. **Guard binding, test-only.** A second image `FROM` the candidate image by digest. It adds
   only `guarded_entry.py` and `posture.py` from wrapper commit `747f81bb`, checked against
   blobs `795f5663` / `e3959130`, at a fixed path. Each role runs as
   `python <path>/guarded_entry.py ROLE` (`web`, `mindmap-worker`). Nothing in the repository's
   deployment workflow or production Compose changes.
3. **Disposable private network.** `docker network create --internal`, so no route out and no
   published ports. A PostgreSQL container on that network only, with data on tmpfs and a
   database whose name ends in `_test`, migrated by the candidate image itself. App data on
   tmpfs. Environment built from scratch: no `.env`, no production credential, config or host,
   and a throwaway `AUTH_SECRET`.
4. **No ingress until posture is shown.** Health and the unauthenticated `/list-indexed`
   probe come from a client container on the same internal network, and only after both roles'
   posture evidence is read from the running containers (`docker inspect` for the image digest,
   entrypoint and environment, plus each container's `/proc/1/environ` and `/proc/1/cmdline`).
5. **Verdict.** The same pure `evaluate_activation` rules (posture present and clean, launch
   rebuilt from observations, liveness separate, anonymous denied, clean stop). Expected
   identities include the image digest. Negatives: web started with the image's default `CMD`
   (bypassing the guard), auth unset, and no worker. Each must fail while `/health` is 200.
6. **Clean up.** Remove the containers, network, volumes and both images afterwards.
   Restore-to-cutoff and code-only or cross-version rollback stay separate records and NO-GO.

## Second attempt after both hosts were allowed (2026-12-15 ~05:40Z)

Both hosts now answer over HTTPS from the runner itself (Debian `Release` file 200, PyTorch CPU
index 200). The unchanged `BE/Dockerfile` from `git archive f82f3c6c:BE` was then built with
`docker build --network host` and the runner's proxy passed as build args. **Still NOT RUN:**
no image was produced.

| Stage | Result |
|---|---|
| Runtime `apt-get update` | Fails. The base image's Debian sources use plain `http://deb.debian.org`, and the runner's proxy only accepts HTTPS CONNECT, so every index fetch gets `405 Method Not Allowed`. |
| Builder `pip install -r requirements.txt` (built alone with `--target builder`) | Fails. Inside the build container pip does not trust the runner proxy's certificate (`CERTIFICATE_VERIFY_FAILED: self-signed certificate in certificate chain`), for PyPI and the PyTorch index alike. |

Getting past either needs a build-time change: rewriting the apt sources to HTTPS, or adding
the proxy's CA to the build. Both change what the image is built from or how, which Dot
Business ruled out (#330 comment 7724669566), so neither was tried and no substitute image was
made. The local daemon was stopped afterwards.

## Locally adjusted candidate build (2026-12-15 ~06:02Z)

Anh, the owner, gave full authority to adjust the build and report back (main chat,
2026-12-15T05:54:59Z), and allowed `download-r2.pytorch.org`, where the torch wheel is served.
The image was built from the same verified context with a separate build file,
[`packaging/Dockerfile.local-adjusted`](packaging/Dockerfile.local-adjusted) (diff in
`packaging/Dockerfile.local-adjusted.diff`). The committed `BE/Dockerfile` is unchanged.

- The two changes: pip and apt trust the runner's own proxy CA bundle through a BuildKit secret
  mount, so TLS verification stays on and the CA is not written into the image; and apt reads the
  Debian indexes over https for the install step only, with the original sources restored.
- Image `m1-candidate-f82f3c6c:local-adjusted-a`, id (OCI index digest)
  `sha256:55643cfd6aac7e05369d4d959a2718679c0f91cfffc0284174aa6f92fe33eb06`, not pushed.
- torch `2.5.1+cpu`, tesseract 5.5.0, 150 packages in the
  [pip freeze](packaging/rg01-local-adjusted-f82f3c6c-pip-freeze.txt). Most requirements are
  unpinned, so the versions drift slightly from the venv the activation check used.
- Full identity record: [`packaging/rg01-local-adjusted-build-f82f3c6c.json`](packaging/rg01-local-adjusted-build-f82f3c6c.json).

**This is a locally adjusted candidate build, not the reproducible release artifact and not
release approval.** The GitHub-hosted Docker Build Test job only runs on pushes to main or
integ, or on a PR into them, and keeps no image or digest, so there is no hosted path that gives
an exact `f82f3c6` artifact without a new PR or a workflow change. The container rehearsal on
this image is in `RG01-CONTAINER-REHEARSAL.md`.


Either a pre-authorized build runner whose normal network reaches the Debian mirror over plain HTTP
and the PyTorch CPU index with a trusted certificate chain, for the build only (the runtime network
stays internal), or a reviewer decision that an HTTPS apt source or a build-only CA is acceptable
for the nonprod wrapper build, or an already-built candidate image with a known
digest from a trusted builder. Until then RG-01 packaging evidence is open.
