"""XB-6 (V9.3 final QA), review round 2: the backend is the authoritative save boundary for a map's
appearance (PATCH /mindmaps/<id>/appearance). Equivalent hex colours must be stored as one value
(upper case, like the frontend ColorField and every preset), whatever case the request carries:
an older lower-case record sent back unchanged by the editor, or a direct PATCH."""
from __future__ import annotations

from services.mindmap.appearance import sanitize_appearance_payload

from tests.test_mindmap_appearance_patch_api import _protect, _rec, _wire_store  # noqa: F401  (fixtures below)
from tests.test_mindmap_appearance_patch_api import be  # noqa: F401


def _payload(hex_value):
    return {
        "version": 2, "preset": "study",
        "overrides": {
            "canvas": {"background": hex_value},
            "node": {"root": {"fill": hex_value, "textColor": hex_value, "borderColor": hex_value}, "branch": {}, "leaf": {}},
            "connector": {"colorMode": "fixed", "fixedColor": hex_value},
        },
    }


def test_sanitizer_stores_one_canonical_case():
    lower = sanitize_appearance_payload(_payload("#a1b2c3"))
    upper = sanitize_appearance_payload(_payload("#A1B2C3"))
    assert lower == upper
    o = lower["overrides"]
    assert o["canvas"]["background"] == "#A1B2C3"
    assert o["node"]["root"] == {"fill": "#A1B2C3", "textColor": "#A1B2C3", "borderColor": "#A1B2C3"}
    assert o["connector"]["fixedColor"] == "#A1B2C3"
    assert sanitize_appearance_payload(_payload("dark"))["overrides"]["canvas"]["background"] == "dark"


def test_patch_with_lower_case_colours_is_saved_upper_case(be, client, monkeypatch):  # noqa: F811
    _protect(be, monkeypatch, "userA")
    store = _wire_store(monkeypatch, be, _rec("m1"))
    resp = client.patch("/mindmaps/m1/appearance", json={"appearance": _payload("#a1b2c3")})
    assert resp.status_code == 200, resp.get_json()
    saved = store.records["m1"]["appearance"]["overrides"]
    assert saved["node"]["root"]["fill"] == "#A1B2C3"
    assert saved["connector"]["fixedColor"] == "#A1B2C3"
    assert saved["canvas"]["background"] == "#A1B2C3"
