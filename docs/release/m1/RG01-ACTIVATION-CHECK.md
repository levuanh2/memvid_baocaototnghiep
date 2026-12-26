# RG-01 candidate-only activation check (both guarded roles)

Asked by Dot Business on #330 (comment 7721176693). Test evidence only, on the composed
candidate, in an isolated namespace with a throwaway database. Activation here means that the
web role and the mindmap-worker role each start through the guarded entrypoint prototype, each
running process shows the required posture, each is live, and each stops cleanly.
**HTTP liveness never passes activation on its own:** a role whose posture evidence is missing
or wrong fails, even when `/health` answers 200.

This record is separate from restore-to-cutoff and from code-only rollback reading
candidate-written state; it says nothing about either. It names no earlier release revision as
a fallback, and says nothing about production state, the production image or deployment wiring.

## Inputs

| Input | Identity |
|---|---|
| App | composed commit `f82f3c6c71636f187a1533d897cad5572028ac75`, tree `a1feacaf192bb14a40a63edafc633a48548e6e66` (see `RG11-ACCEPTANCE-337-334.md`); clean detached worktree |
| Wrapper | commit `747f81bb9938a4a43b67ae2e597221828e82ab29`; `guarded_entry.py` blob `795f5663`, `posture.py` blob `e3959130`, copied byte for byte and checked by `git hash-object` |
| Check script | `BE/scripts/m1_rg01_activation_check.py`, sha256 `42dd6e8e…27eefac` |
| Expected identities | `evidence/rg01-activation-f82f3c6c-expected.json`, computed separately from git (commit, tree, wrapper blobs and their sha256) and from the two script files |
| Harness reused | `BE/scripts/m1_rg01_worker_smoke.py`, sha256 `7fabe48b…93dc6c` (isolation attestation, identity binding, throwaway Postgres) |

## Isolation

Same harness as `RG01-WORKER-SMOKE.md`, attested before anything is checked out or started:
only `lo` in `/proc/self/net/dev`, and connects to 1.1.1.1:443 and 8.8.8.8:53 both fail with
`ENETUNREACH`. Fresh PostgreSQL 16.15 on `127.0.0.1`, database `m1_rg01_worker_test`, migrated
by the candidate's own Alembic to `20261208_v7_preferences`, stopped at the end. Child
environments are built from scratch (14 keys, no inherited secrets, no `DATABASE_URL`, a
throwaway `AUTH_SECRET`). Control: outside the namespace the check refused to start and
checked out nothing (`evidence/rg01-activation-refused-not-isolated.json`).

## Identity binding (RG01-BIZ-001)

The verdict does not trust the report's own identity record. `evaluate(report, expected)` takes
a separately supplied expected-identity file and compares app commit, app tree, wrapper commit,
each wrapper file's blob and sha256, and both script sha256s. A missing, extra or different value
fails `identity_matches_expected`; a malformed or incomplete expected file fails too. A clean
worktree is now its own check and no longer stands for identity. A live run whose inputs differ
from the expected file stops before any database or child starts. A run with a wrong expected
tree stopped with exit 1 and left its work directory empty. To check a committed report alone:

    python BE/scripts/m1_rg01_activation_check.py --verify evidence/rg01-activation-f82f3c6c.json \
        --expected evidence/rg01-activation-f82f3c6c-expected.json

That gives `pass`. The same report with every identity field removed gives `fail` with all six
fields listed. Earlier reports (from `8efb602` and `2408bc5b`) give `fail` against this
expected file, because earlier scripts produced them.

## How posture evidence is taken

For each role, after the exec, the check reads the running process itself:
`/proc/PID/environ` (the `PROCESS_ROLE`, `AUTH_PROTECT_APP_APIS` and `HITL_ENABLED` it really
has) and `/proc/PID/cmdline`. It records the wrapper's own `posture.assess` over that
environment, a mirror of the same rule, whether the process was launched as
`guarded_entry.py ROLE`, and whether its image equals the wrapper's `plan_entry` for that
environment. One pure function, `evaluate_activation`, decides each scenario. For each role it
needs: posture evidence present, posture clean by both the wrapper and the mirror, launch through
the wrapper, liveness, and exit 0 on SIGTERM. Web also needs an unauthenticated
`/list-indexed` 401.

## Launch observation (M1-PD-006)

The verdict no longer takes the recorded launch summary at its word. For each role it
recomputes the launch from what was observed:
- the launch argv must be `python <wrapper_entry> ROLE`, where `wrapper_entry` is the path of
  the wrapper copied from the expected blobs;
- the exec image read from `/proc/PID/cmdline` must equal the wrapper's plan, rebuilt from the
  role, the observed posture and the observed `PORT`, `GUNICORN_THREADS` and
  `GUNICORN_TIMEOUT` (no plan when posture is bad, as the wrapper refuses);
- the launched PID must equal the observed PID, and its parent must be the supervising harness.

A missing, null, empty or mismatched observation fails `launched_via_guard`. So does a
recorded summary (`via_guarded_entry`, `exec_matches_wrapper_plan`, `same_pid`) that disagrees
with the recomputed facts, even when the summary says true. In the committed report, setting
`exec_cmdline` to null for either role makes the candidate fail.

## Results (`evidence/rg01-activation-f82f3c6c.json`, result `pass`, exit 0)

| Scenario | Web `/health` | Anonymous `/list-indexed` | Worker | Activation | Failed checks |
|---|---|---|---|---|---|
| `candidate`: both roles through the wrapper | 200 | 401 | heartbeat advancing | **pass** | none |
| `web_bypass_auth_unset`: gunicorn started directly, auth unset | 200 | **200** | heartbeat advancing | **fail** | web posture, web launch, anonymous denial |
| `web_bypass_posture_set`: gunicorn started directly, posture set | 200 | 401 | heartbeat advancing | **fail** | web launch |
| `worker_absent`: web through the wrapper, no worker | 200 | 401 | none | **fail** | every worker check |

In every scenario both roles stopped with exit 0 on SIGTERM. No job row was touched, and no
database connection was left at the end. The report-level verdict passes only if
the candidate passes and each negative fails on exactly its expected checks while web `/health`
is still 200.

`BE/tests/test_m1_rg01_activation_contract.py` feeds the pure functions 61 invented role records (34 of them launch
observations, 17 for each role), 31 invented reports (16 of them with a missing or wrong identity field) and 7 missing or
malformed expected-identity inputs that must fail, a report that names only a clean worktree,
and six posture-mirror cases. In every failing role
record, web `/health` stays 200. Examples: posture evidence missing or dropped, a posture key
missing, posture taken from the harness instead of the process, the wrapper verdict missing or
non-empty, auth false or unset, HITL on, a wrong role label, a launch without the wrapper, an
image that differs from the wrapper plan, anonymous access allowed, an unclean stop, a role
absent, and no advancing heartbeat. One complete record and one complete report pass.

## Findings for the gate owners (no change made)

- `/ready` answered 200 in all four scenarios, including with auth unset and with no worker
  running. Today neither liveness nor readiness shows posture or worker presence, so neither
  can stand in for this check. This matches the RG-01 readiness proposal already in
  `patches/M1-RG01-RG02-readiness-posture.patch`, which is still not applied.
- With auth unset, the candidate served `/list-indexed` to an anonymous caller (200) while
  `/health` was 200. A wrapper bypass is therefore not only a missing record: it changes what
  callers can read.
- `setproctitle` is not installed in the test environment, so gunicorn keeps its argv and the
  image check is exact. An image that installs it would change `/proc/PID/cmdline` for the web
  master, and this check would then fail closed (`launched_via_guard` false).

## Not covered

The production image, the Compose command, deployment, a real job through the worker, owner
reads through the web role, restore-to-cutoff, code-only or cross-version rollback, and any
earlier release revision. RG-01 stays open, cross-version rollback stays blocked, and
production stays NO-GO.

Self-review only; independent review still needed.
