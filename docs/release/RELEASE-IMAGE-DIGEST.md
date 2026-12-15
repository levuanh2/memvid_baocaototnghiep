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

1. **Build once in CI.** A new job `release-image` in `.github/workflows/deploy.yml`
   runs only when the Actions variable `RELEASE_IMAGE_PUSH` is `true` and the same
   main/push/success gate as deploy passes (it re-runs `scripts/deploy_gate.sh`). It builds
   `BE/Dockerfile` from the verified SHA with the OCI label
   `org.opencontainers.image.revision=<SHA>`, pushes it to the private GHCR package
   `ghcr.io/levuanh2/memvid-backend:sha-<SHA>`, reads back the immutable
   `ghcr.io/levuanh2/memvid-backend@sha256:<digest>`, and keeps a `release-image.json`
   record (sha, image, tag, run id) as a 90-day workflow artifact. The job has no SSH
   or server secret; only it gets `packages: write`.
2. **Deploy uses the digest.** The deploy job passes the digest as the second argument of
   `scripts/deploy_remote.sh`, which sets `MEMVID_RELEASE_IMAGE` for `scripts/deploy.sh`.
   Step 4 then `docker pull`s that digest, refuses it unless its revision label equals
   the deployed SHA, and runs migration, verification and `compose up -d --no-build`
   in that exact image. The ledger line gains ` image=<repo@sha256:digest>`.
3. **Rollback restarts the recorded digest.** `scripts/rollback.sh` looks up the newest
   successful ledger line for the target SHA. If it carries an image, rollback pulls and
   revision-checks that digest and starts it with `--no-build`. If not, it rebuilds from
   source as before and logs that this is not the image that ran.
4. **No fallback.** Only `ghcr.io/levuanh2/memvid-backend@sha256:<64 lowercase hex>` is
   accepted (no tags, no other repository). A failed pull, a missing or wrong revision
   label, or a failed or cancelled `release-image` job stops the deploy before
   migration; it never falls back to building on the host. Only `use_release_image`
   sets `MEMVID_BACKEND_IMAGE`; an inherited value is dropped and one in the env file
   is refused.
5. **Off by default.** With `RELEASE_IMAGE_PUSH` unset the job is skipped and deploy
   behaves as today (host build; the compose services now tag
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
- It does not touch `main`, branch protection, production secrets, the host or any
  registry. It makes no production RTO/RPO claim.

## Owner steps before enabling (not done by Claude)

1. Review and merge this PR through the normal integ → main path.
2. Decide the GHCR package visibility (private is assumed) and that package versions are
   **not deleted** (deleting one breaks rollback to it). Optionally restrict who can
   delete versions.
3. On the EC2 host, log Docker in to `ghcr.io` with a token that can **only read**
   packages (`read:packages`), owned by the owner. Never reuse a write token.
4. Set the repository Actions variable `RELEASE_IMAGE_PUSH=true`. From the next main
   deploy on, images are pushed and digests ledgered.
5. Rehearse once on a non-production host: deploy digest A, deploy digest B, roll back
   to A, and confirm `docker inspect` shows A's digest running.

## Tests

`scripts/tests/test_deploy_pinning.sh` scenarios `I` (shimmed docker, no network):
invalid references refused before pull; pull failure, revision mismatch and missing
label stop before migration with no host build; a valid digest is pulled, migrated,
started with `--no-build` and ledgered; rollback restarts a ledgered digest, rebuilds
(with a warning) when none is recorded, and refuses on mismatch or pull failure; the
remote wrapper forwards a digest and refuses a tag; inherited and env-file
`MEMVID_BACKEND_IMAGE` values are ignored or refused.
`scripts/tests/test_deploy_guard_mutations.sh` adds nine mutations (digest-only regex,
revision check, pull fallback, build on the image path, image not ledgered, rollback
ignoring the image, env reset, env-file refusal, wrapper check); each makes the harness
fail.
