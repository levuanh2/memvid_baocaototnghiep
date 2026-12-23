"""Affirmative pure D3 scope contract; legacy/runtime xfails remain open."""
import unittest

from app.domains.auth.sec04_public_scope import (
    PublicScope, RegistryRow, ScopeDenied, check_public_selection,
    public_evidence_violations, resolve_public_scope,
)


class Registry:
    def __init__(self, *rows):
        self.rows = rows

    def read(self):
        yield from self.rows


class Broken:
    def read(self):
        yield RegistryRow("handbook", "public")
        raise RuntimeError("synthetic registry interruption")


class PublicScopeContract(unittest.TestCase):
    def setUp(self):
        self.registry = Registry(RegistryRow("handbook", "public"),
                                 RegistryRow("notes", "private"),
                                 RegistryRow("unknown", None),
                                 RegistryRow("implicit", "PUBLIC"))

    def test_nothing_picked_only_enumerated_public(self):
        s = resolve_public_scope(self.registry)
        self.assertEqual(s.source_stems, frozenset({"handbook"}))
        self.assertTrue(s.allows("handbook"))
        self.assertFalse(s.allows("notes"))
        self.assertFalse(s.allows("unknown"))

    def test_empty_or_partial_registry_read_empty_scope(self):
        for registry in (Registry(), Broken()):
            s = resolve_public_scope(registry)
            self.assertEqual(s.source_stems, frozenset())
            self.assertFalse(s.allows("handbook"))

    def test_missing_scope_fails_closed(self):
        with self.assertRaisesRegex(ScopeDenied, "scope_missing"):
            check_public_selection(None, ["handbook"])

    def test_selected_source_must_be_enumerated(self):
        s = resolve_public_scope(self.registry, picked=["handbook"])
        check_public_selection(s, ["handbook"])
        with self.assertRaisesRegex(ScopeDenied, "scope_expanded_to_corpus"):
            check_public_selection(s, [])
        with self.assertRaisesRegex(ScopeDenied, "scope_source_outside"):
            check_public_selection(s, ["notes"])
        with self.assertRaisesRegex(ScopeDenied, "forbidden_source"):
            resolve_public_scope(self.registry, picked=["notes"])

    def test_evidence_matches_authorized_membership(self):
        s = resolve_public_scope(self.registry)
        self.assertEqual(public_evidence_violations(s, ["handbook", "notes"]), 1)
        self.assertEqual(public_evidence_violations(None, ["handbook"]), 1)

    def test_registry_duplicate_conflicting_visibility_denied(self):
        for rows in (
            [RegistryRow("handbook", "public"), RegistryRow("handbook", "private")],
            [RegistryRow("handbook", "private"), RegistryRow("handbook", "public")],
        ):
            self.assertEqual(resolve_public_scope(Registry(*rows)).source_stems,
                             frozenset())

    def test_empty_scope_and_empty_selection_returns_empty_grant(self):
        s = resolve_public_scope(Registry())
        self.assertIsInstance(s, PublicScope)
        with self.assertRaisesRegex(ScopeDenied, "scope_empty"):
            check_public_selection(s, [])

    def test_registry_malformed_row_discards_partial_grant(self):
        self.assertEqual(resolve_public_scope(Registry(
            RegistryRow("handbook", "public"), {}
        )).source_stems, frozenset())

    def test_no_alias_authorization(self):
        s = resolve_public_scope(self.registry)
        self.assertFalse(s.allows("handbook_20261224_000000"))
        self.assertFalse(s.allows("other/handbook"))

    def test_no_direct_scope_construction(self):
        with self.assertRaisesRegex(ScopeDenied, "unverified_scope"):
            PublicScope(frozenset({"handbook"}))
