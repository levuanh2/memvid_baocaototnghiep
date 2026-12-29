from uuid import uuid4

import pytest

from app.application.quiz_dispatch import SectionLac, _map_scope
from app.domains.studymap import repository
from app.domains.quiz.generator import build_prompt


def test_map_scope_uses_stored_topic_and_chunks(monkeypatch):
    map_id, node_id = str(uuid4()), str(uuid4())
    graph = dict(user_id="u", document_id="d", status="completed", nodes=[
        dict(node_id=node_id, title="Khóa ngoại", chunk_ids=["c"]),
    ])
    monkeypatch.setattr(repository, "get_map", lambda key: graph if key == map_id else None)
    scope = dict(map_id=map_id, node_id=node_id, topic="other", chunk_ids=["foreign"])
    conf = _map_scope("d", "u", scope)
    assert conf["chunk_ids"] == ["c"]
    assert conf["scope"]["node_id"] == node_id
    assert "Khóa ngoại" in build_prompt("context", conf)
    for doc, user, selection in [
        ("d", "u", dict(scope, node_id=str(uuid4()))),
        ("d", "u", dict(scope, map_id="bad")),
        ("d", "u", dict(scope, section_ids=["another"])),
        ("d2", "u", scope),
        ("d", "u2", scope),
    ]:
        with pytest.raises(SectionLac):
            _map_scope(doc, user, selection)
    graph["nodes"][0]["chunk_ids"] = []
    with pytest.raises(SectionLac):
        _map_scope("d", "u", scope)
