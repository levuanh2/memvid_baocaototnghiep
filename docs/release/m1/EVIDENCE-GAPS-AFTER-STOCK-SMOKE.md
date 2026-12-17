# M1 evidence still missing after the phase-one stock smoke

Docs only, read-only. Written 2026-12-17 at the reviewer's request (PR #330 comment 7798606654,
review 6386894765), after the one label-triggered run. Nothing here was run, built, fetched or
changed. No dependency, workflow, production or settings change. M1 stays **NO-GO**; benchmark
NOT RUN; cross-version rollback stays BLOCKED.

## What the phase-one run does credit

Run 49997575616, attempt 1, job 154115781302 (head `1f7498b`, candidate `fd8ee088`, tree
`b37a3300`), exit 2 by design:

- Thread mode on the exact stock build from `fd8ee088`, image `sha256:7b57e900…`, used by both
  `backend` and `mindmap-worker`. Authenticated synthetic upload and status for the owner,
  other user and anonymous refused per route, Guided heartbeat. All 14 smoke checks true;
  teardown observed clean independently.
- `retrieval_proved: false`. Fake providers; upload `ready` is not retrieval.
- Stock comparison **not established**: four Python version differences, base provenance not
  accepted on that run, OS packages hashed only.

That receipt stays as it is. Commit `2dfc3cc` changes how a later receipt reads a declared
`# syntax=` frontend. It does not change the historical receipt, has not been shown on the
hosted builder, and no relabel is planned only to change how a receipt reads.

The phase-one run does not show any of the three items below. Each one is separate, and
closing one does not close another.

## 1. Locked dependencies and build provenance (rebuild equivalence)

**Observed.**

- Run 49997575616 built 150 Python packages, the same count as the reviewed list of 150, with
  no packages added or removed. Four versions differ: `langgraph` 1.3.3→1.3.4,
  `langgraph-checkpoint` 4.4.0→4.4.1, `markdown-it-py` 4.3.0→4.4.0, `typer` 0.29.3→0.29.4.
  `requirements.txt` resolves at build time, so a rebuild of the same tree is not reproducible
  against the reviewed inventory (also RG-05).
- Base `python:3.11-slim` was resolved by this build to `sha256:70328419…`. That is a mutable
  tag recorded once, not a pin, and not compared with the base of the reviewed build.
- The candidate Dockerfile declares `# syntax=docker/dockerfile:1`. buildx records that
  frontend as a provenance material (checked locally with buildx v0.39.1). It is not pinned.
- Reviewer log observation (comment 7799371976): the first stock build (job 153399393569) and
  this run log the same resolved Python base and pip 26.3.1, and normalized Debian package
  download records match 72/72. These are log observations, not an installed-OS equality check
  and not a retroactive pass.

**Missing.**

- A named, platform-specific artifact set for the candidate: the installer version (pip), every
  direct and transitive Python package with version and hash, and the source of the CPU Torch
  wheels. This should be one complete lock, not four ad-hoc pins that leave the rest floating.
- The platform, plus the `FROM` and syntax-frontend references pinned by digest in the recipe
  itself.
- An independent comparison of a rebuild against that record, from the build's own outputs and
  not from inspecting a mutable tag.

**Who can clear it.** Changing the candidate's dependencies or Dockerfile is a candidate
change. It is not part of #330, which keeps `fd8ee088` unchanged. Dot Business can propose the
lock format. Anh decides whether the release recipe adopts it. See `ARTIFACT-INVENTORY.md` (a).

## 2. An eligible rollback target and rollback compatibility

**Observed.** See `ARTIFACT-INVENTORY.md` (b) and `STAGING-VERIFICATION-PLAN.md`:

- No release-identical image exists, because images are built on the production host.
- No retrievable prior two-role image set exists with its runtime configuration and readiness
  evidence. The deployment ledger holds SHAs, and `rollback.sh` rebuilds.
- The `dd3427e1` deploy log has local build digests only.
- The compatibility protocol has not been run for any candidate.

**Missing.**

- The selected release candidate (exact ref).
- A prior deployed release that can be retrieved: both images pullable by digest, the exact
  Compose revision and both roles' environment posture (secrets excluded), and evidence that
  both roles were ready.
- Compatibility evidence of that prior set against the candidate's schema and data contract,
  including the publication contract (RG-07).

`main`, `dd3427e1` and `bc67fb7b` are not substitutes, and no rollback target is inferred from
history.

**Who can clear it.** Dot Business selects the candidate. Only the owner can export an image or
a ledger entry from the production host. Until then the first release built under item 1
becomes the first eligible target.

## 3. Positive authorized indexed retrieval

**Observed.** Both the thread smoke and the surrogate rehearsals ran with fake providers. No
vector was written, and a same-owner query found nothing. `SKIP_MODEL_LOAD=1` skips FAISS by
design. `STOCK-CI-SMOKE-DESIGN.md` §5 lists the local model inputs. Nothing was fetched.

**Missing.**

- A separate, approved lane (not this thread smoke, not production) with pinned model weights,
  revision and file hashes (for example `BAAI/bge-m3`, or `all-MiniLM-L6-v2` with
  `LATE_CHUNKING=0`). Reranker and NLI are off for a retrieval-only check.
- A normal authenticated route that returns the retrieved source IDs. It is not identified yet;
  the fake-mode probe saw only `answer`.
- The check itself: the owner retrieves their synthetic source, and the other user and
  anonymous do not.

**Who can clear it.** Anh decides whether to fetch weights and where to run. Under D5 that means
free local models only, no paid API and not the production EC2. The route identification can
be done read-only first.

## Not claimed

Release, rollback, production readiness, RTO/RPO, production queue mode or topology, and
base or OS equivalence. Self-review only; independent review is required before any of this
counts.
