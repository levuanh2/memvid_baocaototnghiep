# M1 no-publish staging verification plan (two-role image and configuration)

Answer to Dot Business comment 7766171016 on #330, 2026-12-16. **This is a plan, not a run.**
Nothing in it has been executed. It pushes to no registry, uses no production host, data,
configuration or secret, and is no permission to merge, deploy or enable anything. Draft
#338 stays off. M1 stays BLOCKED and cross-version rollback stays BLOCKED.

Kept separate from the accepted isolated recovery evidence (`COMMON-CUTOFF-RESTORE.md` and the
RG-12 rehearsals): that work shows recovery of the stores, this plan is about the image and
configuration records.

## Inventory recheck (2026-12-16, read-only)

Repeated the repository-scoped checks of `ARTIFACT-INVENTORY.md`. Nothing new exists.

| Checked | Result |
| --- | --- |
| Releases and tags | None. |
| Deployments | Newest is `dd3427e1` (2026-12-10, `production` and `main - studymap-web`), then `bc67fb7b` and `085d1eb4`. No payload records an image, digest or configuration. |
| Deploy workflow runs | Newest is run 48609444260 (`dd3427e1`, 2026-12-10). No deploy since. |
| Actions artifacts | `backend-junit-report`, `frontend-dist`, `playwright-fixture-*`. No image, build record or release-image record. |
| Container registry | Account-level packages are outside this session's repository scope, so not checked. Nothing on `main` pushes to one; #338's publish job is a draft and off. |

So neither record can be identified:

- **Candidate two-role record.** Does not exist. No image of a reviewed candidate has ever
  been built by a pinned recipe and kept. The only candidate image ever built is the locally
  adjusted test build `sha256:55643cfd…` (`RG01-PACKAGING-AVAILABILITY.md`), which is not
  eligible.
- **Eligible rollback record.** Cannot be retrieved from here. The `dd3427e1` deploy log
  names local build digests for both roles, but the images were never pushed, and the
  runtime configuration and worker readiness were not recorded.

**Who can provide them.**

| Missing | Who | How |
| --- | --- | --- |
| The `dd3427e1` backend and worker images, if still on the host | Anh (owner, host access) | `docker image inspect` and `docker save` of the two local digests on the production host, plus the ledger line and the Compose file revision. Without them, there is no prior release to qualify. |
| The runtime configuration those images ran with | Anh | The effective Compose configuration and both roles' environment keys with secrets removed. |
| A retrievable record for future releases | Anh decides; Dot Business and Personal Dot review | #338 (draft, off): build once, publish by digest, deploy and roll back by digest. The first release built that way is the first that can become an eligible rollback target. |
| A reproducible recipe | Anh decides | Base image pinned by digest and Python dependencies locked. Not in #338; a follow-up. |

## The plan (if no artifact can be provided)

Goal: show, before anything is published, that a reviewed candidate can be turned into a
**two-role image and configuration record** that is complete and checkable, and that the
#338 deploy and rollback lanes behave on such records. The output is staging evidence about
the mechanism. It does not make any release eligible as a rollback target.

### Ground rules

- A disposable machine with Docker that is not the production host, with no production
  secrets, and egress limited to package and base-image hosts.
- Synthetic data only, loopback `_test` PostgreSQL, a throwaway data directory and the
  labelled local object-store stand-in, as in the accepted rehearsals.
- No `docker login`, no push, no registry of any kind. Images move only as `docker save`
  tarballs on that machine.
- Two staging SHAs chosen by Anh or the reviewers, called **P** (older) and **C** (the
  candidate), both reviewed `integ/modular-rag` heads. `main`, `dd3427e1` and `bc67fb7b` are
  not used as P, because a rebuild of an old SHA is not the image that ran.
- Every step writes a JSON receipt with the hashes of the harness that wrote it.

### Steps

1. **Build each SHA once with the #338 recipe.** For P and C: build `BE/Dockerfile` with the
   `org.opencontainers.image.revision` label, `docker save`, record image id, tarball
   sha256, SHA and builder, the same fields as #338's `build-record.json`. Build each SHA a
   second time and record whether the image id matches. Today it is expected not to match
   (unpinned base, unlocked dependencies); that result is evidence for the follow-up, not a
   failure to hide.
2. **Record both roles' configuration.** At each SHA: the git blob hash of
   `docker-compose.prod.yml`, the output of `docker compose config` with secrets replaced by
   key names, and for `memvid_backend` and `memvid_mindmap_worker` the image id, entrypoint,
   command and the environment posture that matters to M1 (`AUTH_PROTECT_APP_APIS` and
   whether the RG-01 wrapper is the entrypoint). A record is complete only when every field
   is present for both roles.
3. **Load and check identity.** On a fresh Docker state, `docker load` each tarball and refuse
   unless the tarball sha256, image id and revision label match the record. This is the same
   check #338's publish job makes before login, run without any login.
4. **Both roles ready, before traffic.** Start C's two roles on an internal network with no
   published ports. Pass only when the backend health check passes, the worker heartbeat
   advances (RG-01 worker smoke), both containers run the recorded image id, and anonymous
   requests to protected routes get 401. Web healthy with a missing or stopped worker is a
   failure.
5. **Deploy and roll back on records.** On the staging stack: start P, write marker A, deploy
   C, write marker B, roll back to P. After each step observe both roles on the recorded
   image id. Then run the existing reader compatibility harness
   (`ROLLBACK-COMPAT-HARNESS-VALIDATION.md`, `ROLLBACK-READER-HARNESS-VALIDATION.md`) with P's
   image against data written by C. Any read difference is a STOP and is recorded.
6. **Negative controls.** Each must refuse and write no success line: a tarball with one byte
   changed, a record naming another SHA, a worker on another image id, a stopped worker, a
   missing configuration field, and a rollback target with no record.
7. **What #338 still cannot show here.** Its deploy and rollback scripts accept only
   `ghcr.io/levuanh2/memvid-backend@sha256:…`, and `docker pull` needs a registry. Without
   publishing, steps 3 to 6 show the records and the checks, not the pull and read-back. The
   pull path needs Anh's separate decision on a disposable registry package, as in
   `docs/release/RELEASE-IMAGE-DIGEST.md` (#338), step 2.

### Stop conditions

Stop and record the reason, without retrying around it, when: a build needs a host the
machine cannot reach; any identity check fails; either role is not ready; a read difference
appears; or a step would need a login, a push, a production host or a real secret.

### What a pass would and would not mean

- **Would mean:** a candidate can be described by a complete two-role image and
  configuration record; tampered or incomplete records are refused; both roles are ready
  before traffic; and deploy and rollback between two staged records keep both roles on the
  recorded images.
- **Would not mean:** that any production release is a rollback target; that the images are
  retrievable from a registry; that the build is reproducible; any production RTO or RPO; or
  M1 GO. Cross-version rollback for the first release stays BLOCKED until a real prior
  release record exists or a separately reviewed recovery strategy replaces it.
