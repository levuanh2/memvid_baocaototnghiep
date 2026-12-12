# Round 3 PR-R3-08 — calibration harness review fixes (PR #309 review, 2026-12-12)

- **Symptoms (independent review, all P2, no test data leaked):**
  1. A scores file covering 80 of 100 dev items, with human labels, gave `CALIBRATED` and
     `deployable: true` (`missing_scores: 20` was reported but ignored).
  2. `--lexical-baseline > out.json` wrote a file `json.load` rejects: the app import printed
     `Active providers: [...]` on stdout. The same import loaded `BE/.env`.
  3. The held-out path guard checked only `path.name`: a symlink `items.jsonl -> test.jsonl`, a
     `test/` directory, `held-out`, `tests`, `testing` all passed (the row `split` filter still
     dropped the rows, but the doc claimed a stronger guard).
  4. Identity forms `d_1024`, `1024d`, `dim-1024`, `1024-dim`, `dimension=1024` were accepted.
- **Root cause:** each guard tested one spelling, not the property (coverage of the dev set;
  stdout is the report channel; any path component; any dimension spelling).
- **Fix:** `BE/evaluation/scripts/memory_tree_calibration.py`: `build_report` refuses when any
  dev item has no score row; the app import runs under `redirect_stdout(sys.stderr)` with
  `SKIP_DOTENV=1`/`SKIP_MODEL_LOAD=1` set unless already set; `_refuse_held_out_path` checks every
  component of the path as given and after `resolve()`, with a wider name regex;
  `parse_identity` checks every `/`-segment against `_DIMENSION_LIKE`.
- **Regression:** `BE/tests/test_mr_r3_memory_tree_calibration.py` (36 new tests, among them a
  fresh-process test that `--lexical-baseline` stdout parses as JSON, symlink and directory
  cases, partial-score refusal, and the dimension forms).
- **Prevention:** a CLI whose stdout is a report must keep every import's prints off stdout and
  must have a test that parses stdout in a fresh process. A coverage count that is reported but
  not enforced is not a guard. Note for tests: pytest's `tmp_path` is named `test_<name>0`, which
  the path guard refuses by design; the tests use a neutral `tmp_path_factory.mktemp("cal")`.
