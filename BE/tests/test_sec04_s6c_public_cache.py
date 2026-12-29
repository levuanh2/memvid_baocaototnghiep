"""Public exact-answer cache qualification only; synthetic text, actual PG/boundary."""
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock
import concurrent.futures
import json
import os
import signal
import socket
import subprocess
import sys

import sqlalchemy as sa

from app.domains.documents.public_publication import PublicPublication
from app.transport.public_generation import PublicGenerationQualifier, PublicGenerationRequest
from tests.test_sec04_s6b_publication import db
from tests.test_sec04_s6b_generated_result import fixture_sources
from tests.test_sec04_s6b_gunicorn_boundary import APP, CONFIG, eventually, request


def test_default_off_and_explicit_opt_in(db):
    engine, (one, two, private) = db
    fixture_sources(engine, one, two, private)
    service = PublicPublication(engine, enabled=True)
    service.publish(one)
    req = PublicGenerationRequest("onlyone", (one,), 1)
    generate = Mock(return_value="fixture")
    disabled = PublicGenerationQualifier(service, generate, cache_enabled=True)
    assert disabled(req) is None and disabled._cache is None
    generate.assert_not_called()
    default = PublicGenerationQualifier(service, generate, enabled=True)
    assert default(req) == default(req)
    assert generate.call_count == 2 and default._cache is None
    enabled = PublicGenerationQualifier(
        service, generate, enabled=True, cache_enabled=True, generator_policy_id="fixture-v1")
    assert enabled(req) == enabled(req)
    assert generate.call_count == 3


def test_cache_ownership_request_identity_and_exact_provenance(db):
    engine, (one, two, private) = db
    _, ids = fixture_sources(engine, one, two, private)
    service = PublicPublication(engine, enabled=True)
    service.publish(one)
    manifest = service.publish(two)
    req = PublicGenerationRequest("onlyone", tuple(sorted((one, two))), 1)
    gen = Mock(return_value="fixture")
    qualifier = PublicGenerationQualifier(
        service, gen, enabled=True, cache_enabled=True, generator_policy_id="fixture-v1")
    initial = qualifier(req)
    assert initial is not None and {r.chunk_id for r in initial.all_sources} == ids[one] | ids[two]
    assert qualifier(req) == initial and gen.call_count == 1
    (key,) = qualifier._cache._entries
    assert key.namespace == "sec04.public.answer.v1"
    assert key.generation == manifest.generation and key.manifest_sha256 == manifest.manifest_sha256
    assert key.request == req and len(key.context_ids) == 1
    # Even a legacy key that embeds the public namespace cannot be used
    # as the typed key. The graph regression independently checks bypass.
    for legacy in ("public", "userA", key.namespace, json.dumps({"cache_scope": key.namespace})):
        assert legacy != key and legacy not in qualifier._cache._entries
    assert qualifier(PublicGenerationRequest("onlyone", (one,), 1)) is not None
    assert qualifier(replace(req, top_k=2)) is not None
    assert qualifier(replace(req, question="ONLYONE")) is not None
    assert gen.call_count == 4
    assert qualifier(PublicGenerationRequest("onlyone", (private,), 1)) is None
    assert qualifier(replace(req, question="absent")) is None
    assert gen.call_count == 4
    # Separate generator/configuration instance cannot reuse the first's answer.
    other = Mock(return_value="different fixture")
    isolated = PublicGenerationQualifier(
        service, other, enabled=True, cache_enabled=True, generator_policy_id="fixture-v1")
    assert b"different fixture" in b"".join(isolated(req).units)
    other.assert_called_once()


def test_generation_change_refuses_old_entry_and_republish_is_new(db):
    engine, (one, two, private) = db
    fixture_sources(engine, one, two, private)
    service = PublicPublication(engine, enabled=True)
    service.publish(one)
    old = service.publish(two)
    gen = Mock(side_effect=["old scoped", "old single", "current single", "republished scoped"])
    q = PublicGenerationQualifier(
        service, gen, enabled=True, cache_enabled=True, generator_policy_id="fixture-v1")
    both = PublicGenerationRequest("onlyone", tuple(sorted((one, two))), 1)
    single = PublicGenerationRequest("onlyone", (one,), 1)
    assert b"old scoped" in b"".join(q(both).units)
    assert b"old single" in b"".join(q(single).units)
    assert q(both).scope.generation == old.generation and gen.call_count == 2
    service.begin_withdrawal(two)
    assert q(both) is None  # immediately refused at withdrawing generation
    current = service.finish_withdrawal(two)
    assert current is not None
    assert q(both) is None and gen.call_count == 2
    fresh = q(single)
    assert fresh.scope.generation == current.generation and fresh.manifest_sha256 == current.manifest_sha256
    assert b"current single" in b"".join(fresh.units) and gen.call_count == 3
    assert q(single) == fresh and gen.call_count == 3
    republished = service.publish(two)
    new = q(both)
    assert new.scope.generation == republished.generation and b"republished scoped" in b"".join(new.units)
    assert q(both) == new and gen.call_count == 4


def test_projection_error_and_bad_manifest_never_fall_back_to_cache(db):
    engine, (one, two, private) = db
    fixture_sources(engine, one, two, private)
    service = PublicPublication(engine, enabled=True)
    service.publish(one)
    projection = service.current_projection()
    source = Mock()
    source.current_projection.side_effect = [projection, OSError("synthetic failure"),
        (*projection[:2], replace(projection[2], manifest_sha256="0"*64)), projection]
    gen = Mock(return_value="fixture")
    q = PublicGenerationQualifier(
        source, gen, enabled=True, cache_enabled=True, generator_policy_id="fixture-v1")
    req = PublicGenerationRequest("onlyone", (one,), 1)
    positive = q(req)
    assert positive is not None
    assert q(req) is None and q(req) is None
    assert q(req) == positive and gen.call_count == 1


def test_invalid_generation_never_cached_and_store_bounded(db):
    engine, (one, two, private) = db
    fixture_sources(engine, one, two, private)
    service = PublicPublication(engine, enabled=True)
    service.publish(one)
    gen = Mock(side_effect=[None, RuntimeError("fixture failed"), "fixture"])
    q = PublicGenerationQualifier(
        service, gen, enabled=True, cache_enabled=True, generator_policy_id="fixture-v1")
    req = PublicGenerationRequest("onlyone", (one,), 1)
    assert q(req) is None and q(req) is None and not q._cache._entries
    assert q(req) == q(req) and gen.call_count == 3
    gen.side_effect = None
    gen.return_value = "fixture"
    for top in range(2, 35):
        assert q(replace(req, top_k=top)) is not None
    assert len(q._cache._entries) == 32
    calls = gen.call_count
    assert q(req) is not None and gen.call_count == calls + 1


_CACHE_FACTORY = """
def factory(service):
    import json
    from app.transport.public_generation import PublicGenerationQualifier, PublicGenerationRequest
    def generate(question, rows):
        with (control / "generations").open("a") as f:
            f.write("generated\\n")
        return "cached fixture"
    qualifier = PublicGenerationQualifier(
        service, generate, enabled=True, cache_enabled=True, generator_policy_id="fixture-v1")
    def reply(request):
        selected = ((os.environ["SEC04_CACHE_SURVIVOR"],)
                    if (control / "current-control").exists()
                    else tuple(json.loads(os.environ["SEC04_CACHE_DOCS"])))
        result = qualifier(PublicGenerationRequest("onlyone", selected, 1))
        if result is not None and (control / "pause-cached").exists() and not (control / "current-control").exists():
            partial = control / "cached-carrier.tmp"
            partial.write_text(json.dumps({
                "generation": result.scope.generation, "manifest": result.manifest_sha256,
                "ids": sorted(str(r.chunk_id) for r in result.all_sources),
                "body": json.loads(b"".join(result.units)),
            }))
            partial.replace(control / "cached-carrier")
            deadline = time.monotonic() + 20
            while not (control / "release-cache").exists() and time.monotonic() < deadline:
                time.sleep(.02)
            if not (control / "release-cache").exists():
                raise RuntimeError("fixture deadline")
        return result
    return reply
"""


def test_cached_carrier_real_boundary_withdrawal_after_hit(db, tmp_path):
    engine, (one, two, private) = db
    _, ids = fixture_sources(engine, one, two, private)
    svc = PublicPublication(engine, enabled=True, boundary_enabled=True)
    svc.publish(one)
    old = svc.publish(two)
    # One worker: the second request must hit exactly the warmed in-process cache.
    begin, end = CONFIG.index("def factory(service):"), CONFIG.index("hooks = ")
    config = CONFIG[:begin] + _CACHE_FACTORY + CONFIG[end:]
    config = config.replace("lease = super().grant(**kwargs)", """lease = super().grant(**kwargs)
        if (control / "pause-cached").exists() and not (control / "current-control").exists():
            (control / "cache-grant").write_text(str(kwargs["generation"]) + ":" + str(lease is None))""")
    (tmp_path / "gunicorn_cfg.py").write_text(config)
    (tmp_path / "candidate.py").write_text(APP)
    (tmp_path / "resume").touch()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    env = dict(os.environ, SEC04_FIXTURE_DIR=str(tmp_path),
               SEC04_FIXTURE_DB=engine.url.render_as_string(hide_password=False),
               SEC04_CACHE_DOCS=json.dumps(sorted((one, two))), SEC04_CACHE_SURVIVOR=one,
               PYTHONPATH=str(Path(__file__).resolve().parents[1]))
    with (tmp_path / "server.log").open("wb") as log:
        proc = subprocess.Popen([sys.executable, "-m", "gunicorn", "-c", str(tmp_path / "gunicorn_cfg.py"),
            "--chdir", str(tmp_path), "-b", f"127.0.0.1:{port}", "-w", "1",
            "-k", "gthread", "--threads", "2", "--timeout", "25", "candidate:app"],
            env=env, stdout=log, stderr=log, start_new_session=True)
        try:
            def active(generation):
                with engine.begin() as conn:
                    return conn.execute(sa.text("SELECT acknowledged_generation FROM public_serving_workers WHERE reaped_at IS NULL")).scalars().all() == [generation]
            def leases(generation):
                with engine.begin() as conn:
                    return sorted((str(d), status) for d, status in conn.execute(sa.text(
                        "SELECT document_id,state FROM public_generation_leases WHERE generation=:g"
                    ), {"g": generation}).all())
            eventually(lambda: active(old.generation))
            status, body = request(port)
            assert status == 200 and json.loads(body)["answer"] == "cached fixture"
            eventually(lambda: leases(old.generation) == sorted([(one, "acked"), (two, "acked")]))
            (tmp_path / "pause-cached").touch()
            with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
                job = pool.submit(request, port)
                try:
                    eventually(lambda: (tmp_path / "cached-carrier").exists())
                    assert json.loads((tmp_path / "cached-carrier").read_text()) == {
                        "generation": old.generation, "manifest": old.manifest_sha256,
                        "ids": sorted(str(cid) for cid in ids[one] | ids[two]), "body": json.loads(body)}
                    assert (tmp_path / "generations").read_text().splitlines() == ["generated"]
                    marked = svc.begin_withdrawal(two)
                    eventually(lambda: active(marked.generation))
                    current = svc.finish_withdrawal(two)
                    assert current is not None
                finally:
                    (tmp_path / "release-cache").touch()
                assert job.result(timeout=20) == (403, b"")
            assert (tmp_path / "cache-grant").read_text() == f"{old.generation}:True"
            assert leases(old.generation) == sorted([(one, "acked"), (two, "acked")])
            assert request(port) == (403, b"")
            assert (tmp_path / "generations").read_text().splitlines() == ["generated"]
            (tmp_path / "current-control").touch()
            assert request(port)[0] == 200
            eventually(lambda: leases(current.generation) == [(one, "acked")])
            assert (tmp_path / "generations").read_text().splitlines() == ["generated", "generated"]
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait(timeout=5)


def test_generator_policy_change_same_manifest(db):
    engine, (one, two, private) = db
    fixture_sources(engine, one, two, private)
    service = PublicPublication(engine, enabled=True)
    service.publish(one)
    req = PublicGenerationRequest("onlyone", (one,), 1)
    gen = Mock(side_effect=["first", "second"])
    q = PublicGenerationQualifier(service, gen, enabled=True, cache_enabled=True)
    q.generator_policy_id = "v1"
    first = q(req)
    assert first is not None and q(req) == first and gen.call_count == 1
    q.generator_policy_id = "v2"
    assert b"second" in b"".join(q(req).units)
    assert gen.call_count == 2
    q.generator_policy_id = "v1"
    assert q(req) == first and gen.call_count == 2


def test_missing_generator_policy_bypasses_both_operations(db):
    engine, (one, two, private) = db
    fixture_sources(engine, one, two, private)
    service = PublicPublication(engine, enabled=True)
    service.publish(one)
    req = PublicGenerationRequest("onlyone", (one,), 1)
    gen = Mock(return_value="fresh")
    q = PublicGenerationQualifier(service, gen, enabled=True, cache_enabled=True)
    spy = Mock(wraps=q._cache)
    q._cache = spy
    for policy in (None, " ", 1):
        if policy is not None:
            q.generator_policy_id = policy
        assert q(req) is not None and q(req) is not None
    spy.get.assert_not_called()
    spy.put.assert_not_called()
    assert gen.call_count == 6
