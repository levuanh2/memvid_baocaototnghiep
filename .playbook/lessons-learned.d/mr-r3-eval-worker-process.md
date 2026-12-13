# Isolate the runner at its public entry point

A private adapter and a mutex cannot shield serving threads against process-level
configuration changes. Run each evaluation in its own process, bootstrap that process
from a minimal allowlist, and make the parent own the terminal success record. Regression
tests should observe two live workers and the unmodified caller, not only compare
configuration after both evaluations have returned.
