# M1 stock build + authenticated smoke in one isolated GitHub runner (design only)

Answers comments 7784632790, 7784739031 and 7790438094 and review 6379809708 on #330, 2026-12-16/17. **This is a design, not a run.**
No workflow file was edited or dispatched. Nothing was uploaded to a registry or as an Actions
artifact. No model weights were fetched. Draft #338 stays off; `main` and Deploy are untouched.
M1 stays BLOCKED, production NO-GO, cross-version rollback BLOCKED.

## Acceptance line

A run of this design earns **exact candidate credit** only when all three hold. Each is judged
on its own observation:

1. **One shared image, two separately verified role configurations.** Every tested role
   container's image ID equals the single build record. The roles do not share a configuration:
   web and worker run different commands and queues. So each role gets its own receipt
   (`docker inspect` command, entrypoint, environment names, queue mode), checked against that
   role's expected values from the recorded Compose blob and posture.
2. **Authenticated upload and actual indexed source retrieval.** The upload verdict of
   `m1_upload_executor_rehearsal.py` passes, and the owner's own query retrieves the synthetic
   source from a nonempty index, while the other user does not. Upload `ready` alone is not
   retrieval.
3. **Separate eligible rollback and restore evidence.** This design produces none. Restore
   evidence stays in the accepted rehearsals. An eligible prior deployed fallback is its own
   gate (§4).

A run that meets 1 but not 2 is reported as "stock smoke passed, retrieval not proved", never
as candidate credit. Unchanged packaging files say nothing about application or reader
compatibility. That needs the rollback compatibility harness on the exact refs.

## 1. What exists today (record)

**The stock recipe builds on an ordinary GitHub runner.** Push CI run
[49791282636](https://github.com/levuanh2/memvid_baocaototnghiep/actions/runs/49791282636), job
`Docker Build Test`:
- Tree: `integ/modular-rag` at exact `fd8ee08820a95d96e0b4d893dbf92d6be34fc80d`, tree
  `b37a33003ce2760eb90dfbcdfb24537ed1e15bc1`.
- Recipe: `docker build -t memvid-backend -f BE/Dockerfile ./BE`, unchanged, no push, no
  production secrets. It finished with success at 12:02:44Z, and `Docker Compose Run Test`
  passed in the same run.
- The two jobs are separate. `Docker Compose Run Test` runs on its own runner with
  `docker compose up -d --build`. That rebuilds from the default Compose file rather than
  reusing the Docker Build Test image, and it checks only `/health`. Neither job proves
  authenticated upload or retrieval on one image.
- Log records:
  - base `python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34`
    (resolved from the tag);
  - backend config `sha256:73ae25a6b7f802917ca99d7cd33286d65f6d45184b79591980cd3b044720591e`;
  - manifest list `sha256:01cf96aaa6bfe6d38a511b4887fbc5eeb2e33b1ba2279b9767d4f42dc5c0e2ca`.
- Installed set: 150 packages, copied from the log to
  `evidence/ci-stock-build-fd8ee088-installed.txt`.

**It was ephemeral.** The image went away with the runner. The run's artifacts are only the junit
report, `frontend-dist` and Playwright fixtures. No smoke ran against that image ID. On PRs the
job runs only when shared paths change (`.github/**`, compose files, root `*.yml`,
`alembic/**`), so #330 skips it.

**Builds of one commit drift.** Compared with the surrogate image's pip freeze
(`evidence/upload-executor-image-fd8ee088-pip-freeze.txt`), five versions differ. Names were
normalized to lower case with `-` in both lists.

| Package | CI stock build (12:00Z) | Surrogate |
| --- | --- | --- |
| google-auth | 2.63.7 | 2.63.6 |
| langsmith | 0.17.0 | 0.16.12 |
| multidict | 7.3.0 | 7.2.1 |
| tqdm | 4.70.2 | 4.70.1 |
| urllib3 | 2.8.1 | 2.8.0 |

The surrogate's builder layers came from an earlier build of identical requirements (see
`UPLOAD-EXECUTOR-REHEARSAL.md`). The cause is the unpinned file, not a recipe change: only 2 of
54 requirement lines pin a version (`torch==2.5.1+cpu`, `transformers==5.18.0`), and none
carries a hash. So "the stock candidate" names one image only once that image is kept by
digest.

**Stock build in this sandbox: not repeated.** One unchanged attempt failed at
`pip install -r requirements.txt` (`CERTIFICATE_VERIFY_FAILED`; egress is a TLS-inspecting
proxy). The runtime `apt-get` step completed.

## 2. Pinned inputs: present and missing

| Input | At `fd8ee088` | Needed for |
| --- | --- | --- |
| Git tree | Present (commit + tree hash) | both |
| Recipe | Present (`BE/Dockerfile` blob `492953090c12…`, unchanged) | both |
| Compose file | Present (`docker-compose.prod.yml` blob `703a8a2ddc3c…`) | both |
| Base image | **Missing**: tag only; the resolved digest is recorded per build | reproducible rebuild |
| Python dependencies | **Missing**: 2 of 54 lines pinned, no hashes; `--extra-index-url` for the CPU torch wheel | reproducible rebuild |
| Debian packages | **Missing**: `apt-get install` of current `trixie`; no snapshot date | reproducible rebuild |
| BuildKit frontend | Present (`docker/dockerfile:1` resolved to a digest in the log) | recorded |
| Embedding and reranker weights | **Missing**: not in the image; `hf_cache` volume (see §5) | positive retrieval |

## 3. The job: one reviewed stock build and an authenticated smoke on that image ID

One job on one fresh `ubuntu-latest` runner. Nothing leaves the runner except the job log.

1. **Pin the tree.** Check out the reviewed SHA. Record the commit, `git rev-parse HEAD^{tree}`
   and the blob hashes of `BE/Dockerfile`, `BE/requirements.txt` and `docker-compose.prod.yml`.
   Refuse if the Dockerfile blob differs from the reviewed one.
2. **Build once, unchanged.** Run
   `docker build --iidfile iid --label org.opencontainers.image.revision=<sha> -f BE/Dockerfile ./BE`.
   Record the image ID, the base digest that `FROM` resolved to, and the frontend digest. Both
   roles run from this one ID. Production Compose builds `backend` and `mindmap-worker`
   separately, so its two roles are not guaranteed to share an ID; record that as a
   difference, not a pass.
3. **Package receipt.** Run `docker run --rm --network none <id> pip freeze --all` and
   `dpkg-query -W` inside the image. Record their sha256 and compare against the reviewed list.
   Any difference is reported, not hidden.
**Topology owner: the existing harness.** Steps 4 to 7 are not separate workflow steps. The
exact existing harness, `BE/scripts/m1_upload_executor_rehearsal.py`, takes the image ID and
creates everything itself: the `--internal` network, PostgreSQL by digest with a tmpfs `_test`
database, migrations, and both roles from that one image. The workflow only builds the image,
then calls the harness once. It never starts services or roles itself. (Review 7794556255 on
#330.)

4. **Phase-one lane: thread mode only.** Run the harness with `--queue-mode thread`
   (`QUEUE_ENABLED=false`, no Redis) and fake providers. The receipt says that thread mode ran
   and that this is not a statement about production. RQ mode is not in phase one: the
   harness's RQ mode starts a `redis-server` installed on the host, not a Redis container by
   digest. That is follow-up A.
5. **Authenticated smoke.** Call the harness with `--candidate-ref <image id>`
   `--postgres-ref postgres:16@sha256:…`. Use its existing verdict: the exact refusal route
   set, HTTP 200 owner reads, the other user and anonymous refused on every route, and the
   executor's own log lines. No new pass rules.
6. **Per-role image check, and what it does not cover.** Before cleanup, the existing harness
   runs `docker inspect` on each running role container (backend, Guided worker, and the RQ
   worker when requested). It fails on an image-ID mismatch or a stopped container. It records
   the image ID, command and args, running state, published ports, networks, and the env key
   names it passed in. So phase one does cover "every role runs the one built image". It does
   not cover the second half of criterion 1. The actual effective safe configuration of each
   role is not compared with independently pinned expected values: command, authentication,
   queue and mount policy. Env key names alone are not that receipt. That is follow-up C.
   (Correction from review 6384888444 on #330.)
7. **Retrieval: not proved.** Upload `ready` is never counted as retrieval. With fake
   providers the receipt states `retrieval_proved: false`. The phase-one verdict is "stock
   smoke passed in thread mode, retrieval not proved". It is never a plain pass, and never
   candidate credit. Positive indexed retrieval is follow-up B.
8. **Receipt.** Print one JSON object to the job log with: commit, tree, blob hashes, base
   digest, image ID, package-receipt hashes, harness sha256, queue mode, run and job ids, and
   the harness verdicts. Include the harness's per-role image IDs. Add effective-configuration verdicts only once follow-up C exists. A rerun
   prints its own receipt. Nothing is uploaded.

**Follow-ups, each with its own harness or route acceptance, and each a separate decision for
Anh.** None of them can run through the exact existing harness.

- **A. RQ with a Redis container pinned by digest.** This needs a harness change, because the
  current RQ mode uses host `redis-server`. It also needs its own contract tests and review,
  and a pinned `redis` digest.
- **B. Positive indexed retrieval.** This needs pinned model weights (§5) and a route that
  returns retrieved source IDs, which is still unknown. It also needs a check that the owner
  retrieves the synthetic source and the other user does not. Fetching weights waits for Anh.
- **C. Effective role configuration receipt.** This needs a harness change. It compares each
  running role's actual effective configuration with independently pinned expected values for
  command, authentication, queue and mounts, read from `docker inspect` before teardown. It
  needs a synthetic wrong-role negative control that must fail, and no secret values in logs.
  It also needs its own contract tests and review.

**What this needs that does not exist.** A job like this cannot be added without a workflow
change: the existing `Docker Build Test` builds but keeps no ID and runs no smoke. Adding it is
Anh's decision. It needs no secret, no registry login and no artifact.

## 4. Three separate gates: preserve, reproduce, prior deployed fallback

Each gate is passed on its own evidence, and none of them is proved today:

1. **Preserve one build.** The exact tested image is kept by digest.
2. **Reproducible rebuild.** The same tree rebuilds to the same image.
3. **Eligible prior deployed fallback.** A two-role image set that actually ran in
   production, with its configuration and readiness, can be retrieved.

Passing one says nothing about the other two. The details of each follow.

- **Preserve one build** (for later qualification): keep the exact image from step 2 by
  digest. §3 alone keeps nothing. Retention needs a place, and that is an owner decision:
  - **Actions artifact** (`docker save`, compressed). This repository is **public**, so any
    signed-in GitHub user could download it. Retention is set per artifact (up to the repo's
    limit).
  - **Private container package** (registry). This is what #338 does, and it stays off.
  - **Size to plan for:** the surrogate image is 2,886,160,524 bytes uncompressed. The stock
    image was not measured, and the compressed size is unknown.
  - **Cost:** storage pricing and free quota should be read from the account's GitHub billing
    page before deciding. Nothing here assumes approval.
- **Reproducible rebuild**: needs a digest-pinned base in `BE/Dockerfile`, a hash-locked
  requirements file that includes the `torch==2.5.1+cpu` wheel, and a dated Debian snapshot
  for the `apt-get` step. A pass is two clean builds giving the same image ID. Today a second
  build is expected to differ, as §1 shows.

- **Eligible prior deployed fallback**: needs the image set that ran, retrieved by digest with
  its configuration and readiness evidence (`ARTIFACT-INVENTORY.md` (b)). No historical `main`
  build, `dd3427e1` or `bc67fb7b` rebuild is reused for this. Retaining or rebuilding a
  candidate does not make it a prior deployed fallback. The first image kept by digest that is
  later deployed is the first that could become one.

## 5. Retrieval input inventory (nothing fetched)

At `fd8ee088`, with `SKIP_MODEL_LOAD=1` the vector store skips FAISS by design. A positive
retrieval run needs `SKIP_MODEL_LOAD` unset, no FPT key, and these local inputs on
`hf_cache` with `HF_HUB_OFFLINE=1`:

| Input | Default at `fd8ee088` | How to avoid or pin |
| --- | --- | --- |
| Embedding, late chunking on (default) | `BAAI/bge-m3` | Pin a hub revision and the sha256 of each file |
| Embedding, `LATE_CHUNKING=0` | `sentence-transformers/all-MiniLM-L6-v2` | Smallest option; pin revision and hashes |
| Reranker (`RERANK_BACKEND=cross_encoder`) | `BAAI/bge-reranker-v2-m3` | `RERANK_BACKEND=none` for a retrieval-only check |
| NLI check (`NLI_ENABLED=1`) | `MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli` | `NLI_ENABLED=0` for a retrieval-only check |
| Answer LLM | none without provider keys | Not needed if the gate reads retrieved source IDs, not the answer |

Still unknown, not checked: file sizes and licenses for the pinned revisions; whether a
normal authenticated route returns the retrieved source IDs with a real index. The earlier
fake-mode probe saw only `answer` in the payload. A gate that requires the synthetic marker's
own source to be retrieved by its owner, and not by the other user, needs that route identified
first. Fetching weights or starting a real-model run waits for Anh.

## 6. Single missing prerequisite and the allowed next action

- **Missing prerequisite:** a job that builds the unchanged recipe *and* runs the phase-one
  smoke (§3, thread mode, retrieval not proved) on that image ID in the same runner.
  - This sandbox cannot build the unchanged recipe (pip behind a TLS-inspecting proxy).
  - The existing `Docker Build Test` builds it but runs no smoke and keeps no ID.
  - So the prerequisite is Anh's approval of a new non-publishing CI job. That is a workflow
    change, which this thread does not make or dispatch.
- **Allowed next action now:** review this design and push it as documentation. Checkout and
  artifact access are not the blocker: the stock build log and its tree were read directly.
- **For criterion 2 (retrieval):** pinned model weights (§5). Fetching them also waits for Anh.

## 7. Decisions only Anh can make

1. Whether to add a new CI job as in §3. It is a workflow change, but it needs no secret,
   registry or artifact.
2. Whether to keep one candidate image and where (§4): visibility (public Actions artifact
   vs. private package), retention days and size. The cost is from the billing page.
3. Whether to pin the base digest and lock Python and Debian dependencies (§4).
4. Whether to fetch pinned model weights for one retrieval run, or let positive retrieval
   wait for staging (§5).
5. Production queue mode (host env file, not read) and an eligible prior two-role image for
   rollback. Both stay with Anh.
