# A shallow clone cannot prove that a path was never committed (Round 3, review of PR #307)

The first baseline record said `reports/evaluation/` and `corpus_v1` were never committed, based on `git log --all -- reports/evaluation`. The local clone was shallow (`git rev-parse --is-shallow-repository` = `true`), so the root commit `b18c795`, which holds 77 paths under that directory, was not in it. The review found them in a full mirror.

- Before any "never in git" or "first appeared in" claim, check `git rev-parse --is-shallow-repository` and run `git fetch --unshallow` (or use a full mirror of all remote refs) first.
- Say which refs were searched and how many. A local clone may hold only a few refs.
- A path that `.gitignore` excludes today may still be in history. Check history, not the ignore file.
