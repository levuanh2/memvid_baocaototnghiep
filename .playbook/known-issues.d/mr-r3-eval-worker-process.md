# Round 3 — serving and evaluation shared process configuration

- **Root cause:** The offline runner and graph adapter applied experiment settings to
  process-wide environment and settings. A lock inside evaluation cannot isolate an
  independently served request or another application caller.
- **Fix:** The public CLI and Python API launch a fresh worker per evaluation. The worker
  receives an allowlist of OS values, a loopback Ollama endpoint, the offline model
  cache, and private home/data/temp directories. Project dotenv and ambient production
  credentials are not loaded. It uses its own copies of manifest-listed index artifacts.
  The supervisor alone records success, after the worker exits cleanly and reports a
  complete result. The worker stages aggregates in private scratch. After a clean exit,
  the supervisor promotes complete files and atomically publishes SUCCESS as the group
  commit marker; readers should continue to require that marker. Timeout, Ctrl-C,
  POSIX CLI SIGTERM, worker failure and missing completion do not produce official metrics.
  The OS cannot guarantee cleanup if the supervisor is killed without signal handlers
  (for example SIGKILL). On Windows failure cleanup targets the direct worker.
- **Regression:** `BE/tests/test_evaluation_process_isolation.py` covers simultaneous
  workers with different seeds, stable serving-side config, no inherited sensitive
  settings, CLI preflight, index copying, and failure outcomes.
- **Worker exit follow-up:** The supervisor signals the owned POSIX process group
  on success, nonzero exit, timeout, or cancellation, before reaping its direct worker
  and before promoting outputs. POSIX requires wait-without-reap support and the API
  caller must not reap children behind the supervisor. This does not supervise
  processes outside the group or reap grandchildren directly.
- **Compatibility:** Use a loopback Ollama endpoint and a local model cache. The
  historical `--allow-paid-provider` argument is recognized but refused by this runner.
  `--timeout` sets a positive worker runtime limit in seconds (default: 7200).
- **Limit:** Process isolation is not a general-purpose network or filesystem sandbox.
  Run trusted repo code and frozen artifacts in an egress-controlled environment.
