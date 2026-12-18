# Release image by digest (draft proposal)

Status: **DRAFT, not merged, not enabled.** Prepared 2026-12-15 on the owner's request
("Chuẩn bị pipeline"). Nothing here deploys, pushes an image or changes production until
the owner merges it and then turns it on (steps below). Production stays NO-GO.

## Problem

Today `scripts/deploy.sh` and `scripts/rollback.sh` run `compose build` on the EC2 host.
The ledger `/opt/memvid/deployments.log` records only the git SHA. The base image
(`python:3.11-slim`) and most Python dependencies are unpinned, so a rollback to an old
SHA rebuilds *different bytes* from the ones that ran. See
`docs/release/m1/ARTIFACT-INVENTORY.md` (PR #330).

## What this change does

1. **Trusted event gate (PD-014).** A job `release-gate` in `.github/workflows/deploy.yml`
   runs only when the Actions variable `RELEASE_IMAGE_PUSH` is `true`. It has no
   permissions, no checkout and runs no repository script: the event, repository, head
   repository, workflow path and current-main checks are code in the workflow definition
   itself. It outputs `deploy`, `skip` (main advanced) or fails with `reject`.
2. **Build once, in a read-only job; publish in a separate job (PD-014).**
   - `release-build` (`contents: read` only, no registry permission, no token, runs no
     repository script) runs only on the gate's `deploy` decision. It checks out the
     verified SHA, builds `BE/Dockerfile` with the OCI label
     `org.opencontainers.image.revision=<SHA>`, `docker save`s the image, records the
     tarball's sha256 and the image id, and uploads the tarball with a
     `build-record.json` (sha, image id, tarball sha256, run id, attempt) as a 1-day
     workflow artifact.
   - `release-publish` (`packages: write` only) runs on its own runner after a
     successful build. It has no checkout, no `docker build` and runs no repository
     code. It downloads that artifact and, **before logging in**, verifies the tarball
     sha256, that the build record names the same SHA, image id, tarball sha256 and
     workflow run, and after `docker load` that the image id and revision label match.
     Only then it logs in to GHCR, pushes `ghcr.io/levuanh2/memvid-backend:sha-<SHA>`,
     logs out, reads back the immutable `ghcr.io/levuanh2/memvid-backend@sha256:<digest>`
     and keeps a `release-image.json` record as a 90-day workflow artifact.
   - Remaining limit: the checksum and image id that publish checks come from the build
     job's outputs within the same workflow run, so they prove the artifact was not
     changed between jobs, not how it was built. A signed build attestation would be
     stronger and is not part of this PR. A digest proves identity only.
3. **Deploy uses the digest.** The deploy job passes the digest as the second argument of
   `scripts/deploy_remote.sh`, which sets `MEMVID_RELEASE_IMAGE` for `scripts/deploy.sh`.
   Step 4 `docker pull`s that digest and refuses it unless its revision label equals the
   deployed SHA; migration, verification and `compose up -d --no-build` run in that exact
   image. With the lane on, the deploy job refuses to run without a valid digest, and it
   stops if any release job failed or was cancelled.
4. **Success means observed (PD-013).** Before the success ledger line
   (` image=<repo@sha256:digest>`), deploy and rollback observe that both long-running
   roles, `memvid_backend` and `memvid_mindmap_worker`, are running and running the
   pulled image's id. A role on another image, a stopped worker or a missing container
   refuses the success record, even with healthy web. This is an identity check, not
   M1's pre-traffic readiness policy.
5. **Two separate rollback lanes (PD-012).** The newest successful ledger line decides:
   - **Release-image lane** (it records an image): the host HEAD must equal that line's
     SHA; the target must have a recorded image; both the target digest and the deployed
     digest are pulled and revision-checked **before any database access**; the archive
     preflight runs in the deployed digest, never in a local tag; the target starts with
     `--no-build`. No recorded target image, any pull or label failure, or break glass
     refuses before the database is read. Unreadable or malformed archive facts stop a
     digest rollback (the legacy lane's continue-if-archive-aware rule is not carried
     over). There is no rebuild fallback.
   - **Legacy lane** (no image recorded): unchanged; the target is rebuilt from source,
     which is not the image that ran, and the log says so.
6. **No fallback.** Only `ghcr.io/levuanh2/memvid-backend@sha256:<64 lowercase hex>` is
   accepted (no tags, no other repository). Only `use_release_image` sets
   `MEMVID_BACKEND_IMAGE`; an inherited value is dropped and one in the env file is
   refused.
7. **Off by default.** With `RELEASE_IMAGE_PUSH` unset all three release jobs are skipped and
   deploy behaves as today (host build; the compose services now tag
   `memvid-backend:server-build` / `memvid-mindmap-worker:server-build`).

## What this does NOT do (Dot Business, #330 comment 7731745829)

- It does **not** retroactively qualify the first release's rollback. Releases deployed
  before this is enabled have no retrievable image; a SHA or a build-log digest alone is
  not retrievable bytes. Cross-version rollback stays BLOCKED until a trusted prior
  release record exists. An alternative route is a separately reviewed supported
  recovery strategy.
- It keeps the two artifact gaps separate: this closes "image bytes are not kept"; it does
  not pin the base image or lock Python dependencies (`BE/Dockerfile`,
  `BE/requirements.txt` are unchanged). That is a follow-up.
- A digest proves identity only. It does not prove prior successful traffic, both-role
  readiness or compatible recovery, and the first image this lane produces is not by
  itself a fallback. When that evidence is missing, the answer is STOP.
- First-cutover recovery is a separate gate (#330: recovery decision and store coverage,
  comment 7733192112).
- It does not touch `main`, branch protection, production secrets, the host or any
  registry. It makes no production RTO/RPO claim.

## Order of steps before any enablement (not done by Claude)

These are for the owner to decide. Nothing in this PR is a request to merge, to change
production settings or to release, and the list is not a permission.

1. Independent review of the final head (Personal Dot) and scope review (Dot Business).
2. **An end-to-end rehearsal in isolation first**, before any request to merge to main or
   to change production settings: a disposable registry package or namespace and a
   non-production host, deploy digest A, deploy digest B, roll back to A, and observe
   both roles running A's image id. Not after the next production push.
3. Only then, the owner decides whether to merge through integ to main.
4. Package policy: GHCR visibility (private assumed) and that package versions are
   **never deleted** (deleting one breaks rollback to it).
5. Host access: Docker on the host logged in to `ghcr.io` with a read-only
   (`read:packages`) token owned by the owner. Never a write token.
6. Last, set the Actions variable `RELEASE_IMAGE_PUSH=true`.

## Tests

`scripts/tests/test_deploy_pinning.sh` (shimmed docker and git, no network or registry):

- **I, deploy:** invalid references are refused before pull. A failed pull, a wrong or
  missing label stop before migration with no host build. A valid digest is pulled,
  migrated, started with `--no-build`, observed on both roles and ledgered. A worker or
  backend on another image id, stopped, or absent refuses the success line.
- **I, rollback:** the legacy lane rebuilds with a warning. On the release-image lane a
  missing target image, a failed pull or wrong label of either digest, a HEAD off the
  ledger and break glass all refuse before the database preflight. The preflight runs in
  the deployed digest. Unknown or malformed facts stop a digest rollback. A worker or
  backend on another image id, or either one absent, refuses the success line.
- **I, wrapper and env:** the remote wrapper forwards a digest and refuses a tag. An
  inherited `MEMVID_BACKEND_IMAGE` is ignored and one in the env file is refused.
- **W:** the trusted gate block, extracted from `deploy.yml`, deploys only the verified
  current-main SHA, skips when main advanced and rejects every provenance mismatch. A
  structure check proves the gate job has no permissions or checkout; `release-build` has
  `contents: read` only and no token, login or push; `release-publish` has
  `packages: write` only, no checkout, build or repository code, and verifies checksum,
  lineage, image id and label before login and push; deploy needs all three jobs and
  cannot fall back.

`scripts/tests/test_deploy_guard_mutations.sh` (now also copies `.github/workflows`) adds
31 mutations for these guards; each makes the harness fail.
