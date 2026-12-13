"""Route-level single-flight must not bypass a compiled graph's HITL gate."""
import pytest

from tests._codex_offline import codex_offline_network  # noqa: F401


@pytest.mark.parametrize("warm", [True, False], ids=["warm-cache", "waiting-follower"])
@pytest.mark.parametrize("review_required", [True, False], ids=["review-required", "reuse-permitted"])
def test_singleflight_cannot_publish_before_review(client, monkeypatch, warm, review_required):
    import app.main as main
    from tests.test_single_flight import FakeRedis
    from tests._qg_build import base_env
    base_env(monkeypatch, HITL_ENABLED="1" if review_required else "0")
    monkeypatch.setenv("SINGLE_FLIGHT_ENABLED", "1")
    monkeypatch.setenv("SINGLE_FLIGHT_WAIT_SECONDS", "1")
    monkeypatch.setattr(main, "_get_session_history_safe", lambda *a, **k: [])
    redis = FakeRedis()
    monkeypatch.setattr(main._redis_client, "get_redis", lambda: redis)
    final = []
    monkeypatch.setattr(main, "_finalize_from_cache", lambda *a, **k: final.append(a))
    answer = {"payload": {"answer": "synthetic unreviewed cached answer"}, "status": 200}
    values = iter([answer] if warm else [None, answer])
    reads = []

    def lookup(key):
        reads.append(key)
        return next(values)

    monkeypatch.setattr(main, "_get_cached_query", lookup)
    if not warm:
        key = main.llm_cache.single_flight_key("synthetic factual question", ["a"], None, None, False, "synthetic-A")
        redis.store[key] = "synthetic-leader"
        monkeypatch.setattr(main.time, "sleep", lambda seconds: None)
    result = main._single_flight_try("synthetic-job", "synthetic factual question", ["a"], False,
                                     None, None, "synthetic-session", user_id="synthetic-A",
                                     enforce_owner=True, cache_scope="synthetic-A")
    if review_required:
        assert result.get("served") is False and final == []
        assert reads == []
    else:
        # Prove the same fixture reaches answer reuse when review is not required.
        assert result.get("served") is True
        assert len(reads) == (1 if warm else 2)
        assert len(final) == 1 and final[0][3] == answer
