# M1 code-only rollback: static compatibility (HARNESS VALIDATION ONLY)

This run checks that the tool works on two real commits. It is not candidate evidence: Dot Business has not named the candidate or the known-good release. The known-good side here is `main` at the time of writing, which is not assumed to be deployed.

- Candidate: `3d8e1b7ea7d2422350ac218ca1142865387badd6`
- Known-good: `dd3427e120c80552851236fbe23e99a039761371`

## Alembic

- Known-good heads: ['20261208_v7_preferences']
- Candidate heads: ['20261208_v7_preferences']
- Revisions only in candidate: none
- Revisions only in known-good: none

## Build and deploy inputs

No difference.

`BE/requirements.txt` uses ranges and there is no lock file: a rollback rebuild resolves dependency versions again, so even an unchanged file does not guarantee the libraries that ran before.

## Local store DDL in app code

No difference.

## On-disk artifact names in app code

No difference.

## Cache and contract constants

Only in candidate:
- `BE/app/main.py: _PUBLICATION_CONTRACT = "evidence-publication-v2"`

## App code changed

 26 files changed, 5149 insertions(+), 621 deletions(-)

