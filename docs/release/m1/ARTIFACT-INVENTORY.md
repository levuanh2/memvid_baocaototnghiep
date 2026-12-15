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
| Protected-reader compatibility | Cannot be assessed: there is no older image to run against the current schema and data contract. |

**Missing dependency.** A prior release recorded as an immutable image digest plus its
configuration, with a ledger entry that shows it was deployed and healthy, and that can be
pulled into a disposable environment. Rebuilding an old SHA does not give the image that ran,
for the reasons in (a).

**Who can clear it.** Only the owner can export a ledger entry or an image from the production
host. Going forward, (a) produces such records for every release, so the first release built
that way becomes the first eligible rollback target.

## What this means for the gates

- The disposable compatibility protocol needs a real pair: the candidate image and an eligible
  prior image. Neither exists, so it was not run, and no substitute was named.
- The RG-12 lanes in this directory stay test evidence for a locally adjusted build. They show
  ordering and binding on throwaway stacks, not the behaviour of `deploy.sh`, `rollback.sh` or
  `restore.sh`, and not an eligible rollback.
