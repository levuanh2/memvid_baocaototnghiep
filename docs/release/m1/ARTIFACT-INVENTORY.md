# M1 release and rollback artifact inventory

Answer to Dot Business comment 7730228615 on #330. Read-only inventory on 2026-12-15 of what
exists and is reachable from this repository. Nothing was built, pushed, deployed or changed,
and no production host, configuration or secret was read.

**Result: neither artifact exists in a form that can be checked. The compatibility protocol was
not run.** Release stays NO-GO and cross-version rollback stays BLOCKED.

## (a) A release-identical artifact and its pre-traffic, both-role configuration

| Checked | What it shows |
| --- | --- |
| GitHub releases and tags | None. |
| GitHub deployment records | 304 records, all for `main` (environments `production`, `main - studymap-web`, `main - studymap-api`). Each has an empty payload and links to a workflow run; none records an image id, a digest or a configuration. |
| `.github/workflows/deploy.yml` | Copies `scripts/deploy_remote.sh` to the EC2 host over SSH with a commit SHA. No image is built in CI and none is pushed to a registry. |
| `scripts/deploy.sh`, `scripts/rollback.sh` | Both run `compose build` on the host. The image is made on the production host at deploy time, from source. |
| `BE/Dockerfile` | `FROM python:3.11-slim` with no digest, and `pip install --upgrade pip`. Two builds of one commit can give different images. |
| `docker-compose.prod.yml` | `build:` for the services, no `image:` pin; `8080:8080` published (RG-12 finding). |
| Actions artifacts | Test reports, a frontend bundle and Playwright reports. No backend image. |
| Container registry | Not reachable from this session (account-level packages are outside the repository scope). Nothing in the workflows pushes to one. |
| Images on this runner | `m1-candidate-f82f3c6c:local-adjusted-a`, the RG-01 wrapper and the synthetic RG-12 target. All are locally adjusted test builds, not release artifacts, and are not eligible. |

**Missing dependency.** A build step that turns a reviewed candidate commit into an immutable
image (base image pinned by digest, dependencies locked), records its digest together with the
exact compose file and both roles' environment posture, and is the thing that is later deployed.
Today the only place an image comes into being is the production host.

**Who can clear it.** Anh, as owner, decides whether the release pipeline should build and
record images that way. Dot Business can propose the workflow and the record format for review.
It changes the production pipeline, so it is out of scope for this thread.

## (b) An independently eligible known-good image and configuration

| Checked | What it shows |
| --- | --- |
| `scripts/rollback.sh` | Rolls back only to a SHA in the host's deployment ledger (`/opt/memvid/deployments.log` by default), then rebuilds it with `compose build`. The ledger holds SHAs, not images or digests. |
| The deployment ledger | On the production host. Not read: no production access in this task. |
| GitHub deployment records | Name `main` commits but no image, digest or configuration. Under the brief, a historical `main` SHA is not an eligible fallback by inference. |
| Historical deploy log for `dd3427e1` (Actions run 48609444260, job 149377425854, 2026-12-10) | Read-only, 2026-12-16, after Dot Business comment 7759797111. BuildKit on the host logged locally exported manifest digests for both roles (backend `sha256:d3a8375a…`, worker `sha256:3cd1be27…`), resolved the base image by digest at build time, and wrote `dd3427e1` to the ledger. Compose reported `memvid_backend` healthy; `memvid_mindmap_worker` only "Started", and `scripts/health.sh` checks the backend alone. These are local build outputs: nothing was pushed, so the digests do not show that either image is still retrievable. The image config digests in the log are not the runtime or Compose configuration that ran. |
| Protected-reader compatibility | Cannot be assessed: no older image has been verified retrievable to run against the current schema and data contract. |

**Missing dependency.** Digest strings for an old release are not what is missing: the
`dd3427e1` deploy log has local ones. What is missing is a **retrievable, immutable two-role
artifact set** for a prior release, that is:

1. the backend and worker images, pullable by digest into a disposable environment;
2. the exact runtime configuration they ran with (Compose file revision and both roles'
   environment posture, secrets excluded);
3. evidence that both roles were ready on that deployment, not only the backend's health;
4. compatibility evidence of those images against the current schema and data contract.

Rebuilding an old SHA does not give the images that ran, for the reasons in (a).

**Who can clear it.** Only the owner can export a ledger entry or an image from the production
host. Going forward, (a) produces such records for every release, so the first release built
that way becomes the first eligible rollback target.

## Update 2026-12-16: stock build in CI was ephemeral

- **Stock build in CI.** Push CI run 49791282636 built the unchanged `BE/Dockerfile` at exact
  `fd8ee088` (`Docker Build Test`, success 12:02:44Z, no push). It logged:
  - base `python:3.11-slim@sha256:7032841967d0…`;
  - backend config `sha256:73ae25a6b7f8…`.
- **Not kept.** The image was not retained: there is no image artifact or registry copy, and no
  smoke ran on it. So it is not a release-identical artifact.
- **Drift.** Its installed set (`evidence/ci-stock-build-fd8ee088-installed.txt`) differs from
  the surrogate's in 5 package versions, from the same unpinned requirements file.
- **Sandbox.** The unchanged recipe does not build in this sandbox: pip fails against the
  TLS-inspecting proxy.
- **Next.** The design for one kept-by-digest stock build plus smoke is `STOCK-CI-SMOKE-DESIGN.md`.
  It is not run and needs Anh's decisions.

## What this means for the gates

- The disposable compatibility protocol needs a real pair: the candidate image and an eligible
  prior image. Neither exists, so it was not run, and no substitute was named.
- The RG-12 lanes in this directory stay test evidence for a locally adjusted build. They show
  ordering and binding on throwaway stacks, not the behaviour of `deploy.sh`, `rollback.sh` or
  `restore.sh`, and not an eligible rollback.

Recheck on 2026-12-16 (Dot Business comment 7766171016): nothing new exists. See
`STAGING-VERIFICATION-PLAN.md` for who can provide each record and a no-publish staging plan.
