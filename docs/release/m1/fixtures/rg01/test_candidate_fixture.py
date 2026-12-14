from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

PATHS = ("activate", "rollback", "restore")
ENV = {
    f"{prefix}_{key}": value
    for prefix, role in (("WEB", "web"), ("MINDMAP_WORKER", "mindmap-worker"))
    for key, value in (("PROCESS_ROLE", role), ("AUTH_PROTECT_APP_APIS", "true"),
                       ("HITL_ENABLED", "0"))
}
SCRIPT = Path(__file__).with_name("candidate_fixture.py")


def exercise(path, env, *flags):
    with TemporaryDirectory() as tmp:
        p = subprocess.run([sys.executable, str(SCRIPT), path, tmp, *flags],
                           env=env, capture_output=True, text=True, timeout=10)
        files = {f.name: f.read_text() for f in Path(tmp).iterdir()}
    return p.returncode, files, p.stderr


class ProcessBoundaryTest(unittest.TestCase):
    def test_both_roles_run_before_success(self):
        for path in PATHS:
            with self.subTest(path=path):
                rc, files, error = exercise(path, ENV)
                self.assertEqual(rc, 0, error)
                self.assertEqual(files, {"web": "web", "mindmap-worker": "mindmap-worker",
                                         "successful": path})

    def test_invalid_role_posture_starts_neither_process_even_when_live(self):
        for path in PATHS:
            for prefix in ("WEB", "MINDMAP_WORKER"):
                for key, value, reason in (
                    ("AUTH_PROTECT_APP_APIS", None, "AUTH_NOT_EXPLICITLY_ON"),
                    ("AUTH_PROTECT_APP_APIS", "false", "AUTH_NOT_EXPLICITLY_ON"),
                    ("HITL_ENABLED", "unknown", "HITL_NOT_EXPLICITLY_OFF"),
                    ("HITL_ENABLED", "true", "HITL_NOT_EXPLICITLY_OFF"),
                    ("PROCESS_ROLE", "other", "ROLE_UNVERIFIED"),
                ):
                    with self.subTest(path=path, role=prefix, key=key, value=value):
                        env = dict(ENV)
                        if value is None:
                            del env[f"{prefix}_{key}"]
                        else:
                            env[f"{prefix}_{key}"] = value
                        rc, files, error = exercise(path, env)
                        self.assertEqual((rc, files), (2, {}), error)
                        self.assertIn(reason, error)

    def test_valid_but_not_live_starts_without_recording_success(self):
        for path in PATHS:
            with self.subTest(path=path):
                rc, files, error = exercise(path, ENV, "--not-live")
                self.assertEqual(rc, 3, error)
                self.assertEqual(files, {"web": "web", "mindmap-worker": "mindmap-worker"})
                self.assertIn("NOT_LIVE", error)
