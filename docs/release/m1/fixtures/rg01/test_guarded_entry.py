import contextlib
import io
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock

from guarded_entry import main


def env(role):
    return {"PROCESS_ROLE": role, "AUTH_PROTECT_APP_APIS": "true", "HITL_ENABLED": "off"}


class GuardedEntryTest(unittest.TestCase):
    def test_web_command_preserves_production_shape_without_shell(self):
        start = Mock()
        self.assertEqual(main(["web"], env("web"), start), 0)
        start.assert_called_once_with(sys.executable, (
            sys.executable, "-m", "gunicorn", "-w", "1", "-k", "gthread", "--threads", "4",
            "-b", "0.0.0.0:8080", "--timeout", "300", "app.main:app"), env("web"))

    def test_worker_override_uses_worker_module(self):
        start = Mock()
        self.assertEqual(main(["mindmap-worker"], env("mindmap-worker"), start), 0)
        start.assert_called_once_with(sys.executable, (
            sys.executable, "-m", "app.jobs.guided_worker"), env("mindmap-worker"))

    def test_invalid_posture_does_not_exec(self):
        for role in ("web", "mindmap-worker"):
            for key, value in (("PROCESS_ROLE", "unknown"), ("AUTH_PROTECT_APP_APIS", ""),
                               ("AUTH_PROTECT_APP_APIS", "false"), ("HITL_ENABLED", ""),
                               ("HITL_ENABLED", "on")):
                with self.subTest(role=role, key=key, value=value):
                    e = dict(env(role), **{key: value})
                    start = Mock()
                    with contextlib.redirect_stderr(io.StringIO()):
                        self.assertEqual(main([role], e, start), 2)
                    start.assert_not_called()

    def test_numeric_web_options_are_bounded(self):
        for key, value in (("PORT", "65536"), ("PORT", "-1"), ("GUNICORN_THREADS", "0"),
                           ("GUNICORN_TIMEOUT", "60000")):
            with self.subTest(key=key, value=value):
                start = Mock()
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(main(["web"], dict(env("web"), **{key: value}), start), 2)
                start.assert_not_called()

    def test_cli_bad_config_refuses_before_loading_app_for_both_roles(self):
        script = str(Path(__file__).with_name("guarded_entry.py"))
        for role in ("web", "mindmap-worker"):
            with self.subTest(role=role):
                p = subprocess.run([sys.executable, script, role], env={"PROCESS_ROLE": role},
                                   capture_output=True, text=True, timeout=3)
                self.assertEqual(p.returncode, 2)
                self.assertIn("AUTH_NOT_EXPLICITLY_ON", p.stderr)
                self.assertIn("HITL_NOT_EXPLICITLY_OFF", p.stderr)
