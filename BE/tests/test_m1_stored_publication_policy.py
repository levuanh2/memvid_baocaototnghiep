"""Isolated positive and fail-closed checks for the patched common egress helper."""
import ast
from pathlib import Path
from typing import Optional
import unittest

SOURCE = Path(__file__).resolve().parents[1] / "app" / "main.py"
CONTRACT = "evidence-publication-v2"


class StoredReadTest(unittest.TestCase):
    def run_policy(self, stored, *, gate=False, allowed=True, live="1", fixed=False):
        g = dict(Optional=Optional, _PUBLICATION_CONTRACT=CONTRACT,
                 _evidence_gate_on=lambda: gate,
                 _query_public_block=lambda reason: {"blocked": reason},
                 _is_fixed_unproved_outcome=lambda _: fixed,
                 _live_scope_ok=lambda proof, user: allowed,
                 _gate_live_data_version=lambda scope: live)
        node = next(n for n in ast.parse(SOURCE.read_text()).body
                    if isinstance(n, ast.FunctionDef) and n.name == "_query_delivery_result")
        exec(compile(ast.Module(body=[node], type_ignores=[]), str(SOURCE), "exec"), g)
        return g[node.name](stored, "fixture-account")

    def test_legacy_read_preserved_when_gate_is_off(self):
        row = {"payload": {"answer": "legacy fixture"}, "status": 200}
        self.assertEqual(self.run_policy(row), row)
        self.assertEqual(self.run_policy(row, gate=True), {"blocked": "UNVERIFIED"})

    def test_checked_read_with_current_proof_remains_available(self):
        public = {"payload": {"answer": "fixture", "evidence_status": "VERIFIED_PROVENANCE",
                              "answer_render_mode": "checked_plaintext_v2"}, "status": 200}
        row = {**public, "_publication": {"contract": CONTRACT, "proof": {
            "cache_scope": "fixture-account", "version": "1"}}}
        for gate in (False, True):
            with self.subTest(gate=gate):
                self.assertEqual(self.run_policy(row, gate=gate), public)
                self.assertEqual(self.run_policy(row, gate=gate, allowed=False), {"blocked": "INVALID_SCOPE"})
                self.assertEqual(self.run_policy(row, gate=gate, live="2"), {"blocked": "STALE_EVIDENCE"})

    def test_unknown_publication_metadata_never_promotes_a_record(self):
        for meta in (None, {}, {"contract": "unknown"}):
            with self.subTest(meta=meta):
                row = {"payload": {}, "_publication": meta}
                self.assertEqual(self.run_policy(row), {"blocked": "UNVERIFIED"})

    def test_fixed_notice_is_still_available_without_proof(self):
        row = {"payload": {"evidence_status": "UNVERIFIED"}, "status": 200}
        stored = {**row, "_publication": {"contract": CONTRACT}}
        self.assertEqual(self.run_policy(stored, fixed=True), row)
        self.assertEqual(self.run_policy(stored, fixed=False), {"blocked": "UNVERIFIED"})
