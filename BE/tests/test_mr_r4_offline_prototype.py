"""Expose the pure evaluation prototype suite to the backend CI entry point."""
from pathlib import Path
import subprocess
import sys


def test_round4_offline_prototype_suite():
    backend = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "evaluation",
         "-p", "test_round4*.py", "-q"],
        cwd=backend,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
