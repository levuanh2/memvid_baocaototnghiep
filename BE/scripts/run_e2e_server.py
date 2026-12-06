#!/usr/bin/env python3
"""Deterministic backend for Playwright E2E (FE/e2e/**).

Boots the REAL Flask app (real routes, real DB models, real auth, real job
polling loop) but swaps the two things that would otherwise call a live
model provider — QUERY_GRAPH and MINDMAP_GRAPH — for mock objects mirroring
the ones `BE/tests/conftest.py` uses for the pytest `client` fixture. Ingest
is ALSO faked, but not the way conftest.py fakes it (see `_fast_ingest`'s
own docstring in `main()` below for why a real-browser flow needs a
different fake than a pytest-fixture flow does here).

Two modes. Default: the mocks above. `E2E_REAL_GRAPHS=1` (task63, V9.3 Task 4): the REAL
graphs and ingest run, and only the model calls are replaced by the offline fake
(`E2E_FAKE_LLM`, `llm_factory.fake_reply`); still loopback `*_test` database only in V9.3.

This is deliberately NOT `app.main:app` run directly under gunicorn (that
would use the real graphs and try to reach FPT/Ollama). It is the one place
CI runs a real, network-bound HTTP server against a browser, so it must be
100% offline and 100% deterministic — no live provider, no live Supabase, no
production credentials.

ponytail: duplicates conftest.py's mock classes instead of importing pytest
fixtures into a non-test runtime (importing pytest machinery here would be
backwards — fixtures are pytest-only by design). If the two ever drift, the
Playwright suite and the pytest `client`-fixture suite would test different
mock behavior; keep them in sync by hand until that actually bites.

Env knobs (all optional, sane CI defaults applied here so this also runs
locally with just `python BE/scripts/run_e2e_server.py`):
  PORT                              default 8080
  E2E_FORCE_FAIL_MARKER             default "__E2E_FORCE_FAIL__" — any
                                     generate-mindmap/-summary request whose
                                     prompt/instruction contains this string
                                     is deterministically failed, to exercise
                                     FE/src/utils/jobPoller.js's "failed"
                                     terminal-state handling (see PR #36).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

BE_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BE_ROOT))

# ---------------------------------------------------------------------------
# Env MUST be set before `app.main` (and anything it imports) runs, exactly
# like conftest.py's `client` fixture does — llm_factory.PROVIDERS and
# guided_store.use_postgres() are both computed at import/call time from env.
# ---------------------------------------------------------------------------
os.environ.setdefault("SKIP_MODEL_LOAD", "1")
os.environ.setdefault("MEMVID_DISABLE_LC_DEFAULTS", "1")
os.environ.setdefault("USE_SQLITE_JOBS", "0")
os.environ.setdefault("AUTH_PROTECT_APP_APIS", "false")
os.environ.setdefault("CONVERSATION_CONTEXT_ENABLED", "false")
os.environ.setdefault("OLLAMA_HOST", "http://127.0.0.1:11434")
# Guided Mind Map V3: scoped ON for this ephemeral E2E process only — this
# script never writes a real .env file, so the project-wide default (false,
# per CLAUDE.md constraints) is untouched. `sqlite` backend routes Guided
# jobs through the same MINDMAP_GRAPH mock below instead of requiring a
# separate Postgres-backed worker + heartbeat.
os.environ.setdefault("GUIDED_MINDMAP_V3_ENABLED", "true")
os.environ.setdefault("GUIDED_JOB_STORE_BACKEND", "sqlite")
# Task63 (F1): E2E_REAL_GRAPHS=1 keeps the real query/mind-map graphs and the real ingest,
# so their database writes run (as studymap_app on the test project). The only fake is
# the model itself, at the llm_factory seam (E2E_FAKE_LLM), which refuses to start
# beside a real provider key. No network model, no cost.
E2E_REAL_GRAPHS = os.environ.get("E2E_REAL_GRAPHS", "").strip() == "1"
# Same ephemeral Postgres the rest of CI already uses (backend-integration-and-smoke).
os.environ.setdefault("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/studymap_test")
# Empty, not popped: `load_dotenv` (run when the app is imported) fills every variable
# that is ABSENT, so a pop let `BE/.env` put the real provider and bucket keys back on a
# developer's machine. An empty string is present and stays empty (see tests/conftest.py).
for _name in ("GEMINI_API_KEY", "GROQ_API_KEY", "FPT_AI_API_KEY", "COHERE_API_KEY",
              "SUPABASE_URL", "SUPABASE_SECRET_KEY"):
    os.environ[_name] = ""
# Playwright hands the whole shell environment to this server, so a DATABASE_URL left in
# the shell wins over the default above. E2E writes accounts, documents and attempts:
# only a local database named *_test may receive them (Codex task39 191-1). No password
# is printed.
from urllib.parse import urlsplit
_db = urlsplit(os.environ["DATABASE_URL"])
_db_name = _db.path.lstrip("/")
if _db.hostname not in {"localhost", "127.0.0.1", "::1"} or not _db_name.endswith("_test"):
    # Integration of #187 + #191: one refusal contract (exit 2, "DỪNG", no password).
    print(f"DỪNG: run_e2e_server refusing DATABASE_URL (host={_db.hostname}, "
          f"database={_db_name}): E2E needs a local database whose name ends in _test",
          file=sys.stderr)
    raise SystemExit(2)
# No .env (integration of #187 + #191: the provider and bucket keys above are emptied,
# and .env is skipped as well): popping a variable makes it "missing", which is exactly when
# load_project_env(override=False) in app.main fills it from BE/.env, bringing back a
# developer's real store paths or provider keys (Codex task39 191-2). CI has no .env.
os.environ["SKIP_DOTENV"] = "1"
# Integration of #199 onto integ (V9.3 Task 4): the strict local-only rules above stay, so
# E2E_REAL_GRAPHS runs only against a loopback *_test database here; the hosted-test branch
# of e2e_database_problems is refused by kiem_tra_dich below until GATE-1 is approved.
if E2E_REAL_GRAPHS:
    # Codex task63 recheck P0: real graphs and ingest write through the real repositories,
    # so the database is checked before the app is imported. Loopback *_test, or the
    # hosted TEST project as studymap_app with E2E_HOSTED_TEST=1 + expected/denied refs.
    from shared.e2e_guard import e2e_database_problems  # noqa: E402

    _problems = e2e_database_problems(os.environ)
    if _problems:
        for _p in _problems:
            print(f"DỪNG: run_e2e_server (E2E_REAL_GRAPHS): {_p}", file=sys.stderr)
        raise SystemExit(2)
    os.environ["E2E_FAKE_LLM"] = "1"
    os.environ["E2E_PROCESS"] = "run_e2e_server"
    os.environ["RERANK_BACKEND"] = "identity"   # local, offline; an inherited value is replaced
os.environ.setdefault("QUEUE_ENABLED", "")

# Only a disposable database: the same test-target rule as migrations (loopback or CI
# host, name ending in `_test`, no query parameter that moves the target). Checked before
# the app is imported, so a hosted DATABASE_URL left in the shell never gets a connection.
# Redis and Ollama: kept only when local (the setdefault above cannot replace a remote
# OLLAMA_HOST already in the shell).
from shared.migration_guard import (  # noqa: E402
    CHE_DO_TEST, MigrationTargetRejected, kiem_tra_dich, local_service_or_blank)

local_service_or_blank("REDIS_URL")
local_service_or_blank("OLLAMA_HOST", fallback="http://127.0.0.1:11434")
local_service_or_blank("LLM_GATEWAY_ADDR")
local_service_or_blank("MINDMAP_SERVICE_ADDR")

try:
    kiem_tra_dich(os.environ["DATABASE_URL"], CHE_DO_TEST, env={})
except MigrationTargetRejected as _exc:
    print(f"DỪNG: run_e2e_server only runs against a disposable database: {_exc}",
          file=sys.stderr)
    raise SystemExit(2)

import tempfile
# Every start gets new, empty stores (issue 19, 2026-11-17). A DATA_DIR from the caller
# is only the PARENT of a fresh directory, never reused as is; every store path is set
# inside it, overriding the shell and any .env, so a second local run cannot see the
# first run's maps, and nothing can point this server at real data. Without MEMORY_DIR
# the map and summary stores fell back to BE/memory/ in the checkout.
data_dir = tempfile.mkdtemp(prefix="memvid_e2e_", dir=os.environ.get("DATA_DIR") or None)
os.environ["DATA_DIR"] = data_dir
for _name, _sub in (("MEMORY_DIR", "memory"), ("INDEX_DIR", "index"),
                    ("MD_DIR", "cleaned_md"), ("INPUT_DOCS_DIR", "input_docs")):
    os.environ[_name] = str(Path(data_dir) / _sub)
for _name in ("MINDMAPS_DB_PATH", "SUMMARIES_DB_PATH", "CONVERSATIONS_DB_PATH",
              "JOBS_DB_PATH", "LOG_DB_PATH", "USAGE_DB_PATH"):
    os.environ.pop(_name, None)   # file overrides: each store then derives from the above

FORCE_FAIL_MARKER = os.environ.get("E2E_FORCE_FAIL_MARKER", "__E2E_FORCE_FAIL__")
# E2E_PRACTICE_AI_STUB defaults off. When enabled it replaces only the
# practice question generator/LLM boundary; routes and persistence remain real.
# E2E_SHORT_ANSWER_GRADING_STUB behaves the same way for short-answer grading.
# Answers containing E2E_SHORT_ANSWER_FAIL_MARKER make that LLM call fail.


class MockQueryGraph:
    def invoke(self, state, config=None, **_kwargs):
        return {"payload": {"answer": "mock answer"}, "status_code": 200}


class MockMindmapGraph:
    """Deterministic stand-in for the real LangGraph mindmap pipeline.

    Mirrors conftest.py's `_MockMindmapGraph`, plus one addition: a request
    whose text contains FORCE_FAIL_MARKER is failed on purpose, so the E2E
    suite can drive the poller's "failed" terminal state (protects PR #36 —
    FE/src/utils/jobPoller.js recognizing "failed" and stopping polling)
    without needing a real model to actually fail.
    """

    def invoke(self, state, config=None, **_kwargs):
        from app.domains.jobs.jobs_store import update_job

        job_id = state.get("job_id")
        # Guided V3 requests carry the instruction nested at
        # mm_input.generation_intent.instruction (see
        # app/application/mindmap_generation.py's graph.invoke state shape),
        # not as a top-level state["instruction"]/state["generation_intent"] —
        # reading only the top level here meant the marker was never found in
        # a real guided job's state and this branch never fired.
        generation_intent = (state.get("mm_input") or {}).get("generation_intent") or {}
        text_blob = " ".join(str(v or "") for v in (
            state.get("q"), state.get("instruction"), state.get("generation_intent"),
            generation_intent.get("instruction"),
        ))
        if FORCE_FAIL_MARKER in text_blob:
            if job_id:
                try:
                    update_job(job_id, status="failed", progress=40,
                               error="E2E deterministic forced failure")
                except Exception:
                    pass
            return {"result": None, "status_code": 500, "error": "E2E deterministic forced failure"}

        import time as _time
        record = {
            "id": f"e2e-map-{job_id or 'sync'}-{_time.time_ns()}",
            "schema_version": 2,
            # Suffixed with the job id so distinct submissions in the same
            # E2E run produce visibly distinct titles (A/B map-switching spec
            # asserts on this text — a fixed title would make A and B
            # indistinguishable in the library list).
            "title": f"E2E mock mindmap {(job_id or 'sync')[-8:]}",
            "nodes": [{"id": "root", "parent": None, "kind": "root", "title": "E2E mock mindmap"}],
            "relations": [],
            "sources": state.get("source_names") or [],
            "content_hash": state.get("content_hash") or "",
            "created_at": "2026-01-01T00:00:00Z",
            "generator": {"pipeline": "mock", "model": "mock", "elapsed_sec": 0.0,
                          "degraded": False, "missing": []},
        }
        # A real graph's AssemblePersist node writes the record to
        # mindmap_store (SQLite) before marking the job done — GET /mindmaps
        # (SidebarRight's library list) reads from THAT store, not from the
        # job row. Skipping this made the FE's post-done `fetchMindMaps()`
        # silently drop the just-created map back out of the list.
        try:
            from app.domains.mindmap import store as mindmap_store
            mindmap_store.save_record(record, user_id=state.get("user_id"))
        except Exception as exc:
            print(f"[run_e2e_server] mindmap_store.save_record failed: {exc}", flush=True)
        if job_id:
            try:
                update_job(job_id, status="done", progress=100,
                           current_node="AssemblePersist", result=record)
            except Exception:
                pass
        return {"result": record, "status_code": 200}


# What this process stubbed, and how often the grading stub ran (read by
# GET /__e2e__/stubs). One process, threads only: a dict is enough.
E2E_STUBS = {"e2e_server": True, "diagnostic_ai_stub": False,
             "short_answer_grading_stub": False, "grade_calls": 0,
             "grading_dispatches": 0, "graded_questions": []}


def main() -> None:
    import app.main as be_main  # noqa: E402  (env must be set first, see above)

    if not E2E_REAL_GRAPHS:
        be_main.QUERY_GRAPH = MockQueryGraph()
        be_main.MINDMAP_GRAPH = MockMindmapGraph()

    if os.environ.get("E2E_PRACTICE_AI_STUB", "").strip().lower() in {
        "1", "true", "yes", "on",
    }:
        from app.domains.quiz import generator as quiz_generator

        real_generate_questions = quiz_generator.generate_questions

        def _deterministic_practice_questions(context, config, **kwargs):
            if config.get("quiz_type") != "practice":
                return real_generate_questions(context, config, **kwargs)

            count = int(config.get("question_count") or 5)
            allowed = config.get("question_types") or ["multiple_choice"]
            question_type = "multiple_choice" if "multiple_choice" in allowed else allowed[0]
            questions = []
            for index in range(count):
                number = index + 1
                question = {
                    "question_text": f"E2E practice question {number}?",
                    "question_type": question_type,
                    "correct_answer": f"Correct {number}",
                    "explanation": f"Deterministic practice explanation {number}.",
                    "difficulty": config.get("difficulty") or "easy",
                    "concept_tags": ["e2e-practice"],
                    "chunk_refs": ["c0"],
                }
                if question_type == "multiple_choice":
                    question["options"] = [
                        f"Correct {number}", f"Wrong {number}",
                        f"Distractor {number}", f"Alternative {number}",
                    ]
                elif question_type == "true_false":
                    question["correct_answer"] = "true"
                questions.append(question)
            return questions, None, 1

        quiz_generator.generate_questions = _deterministic_practice_questions
        print("[run_e2e_server] deterministic practice AI stub enabled", flush=True)

    # Test-only identity: a spec that needs the stubs checks this first, so Playwright
    # reusing some other server on the port (a dev backend with real provider keys)
    # fails the spec instead of calling a real model.
    @be_main.app.get("/__e2e__/stubs")
    def _e2e_stubs():
        from flask import jsonify
        return jsonify(E2E_STUBS)

    if os.environ.get("E2E_DIAGNOSTIC_AI_STUB", "").strip().lower() in {
        "1", "true", "yes", "on",
    }:
        # Diagnostic quizzes with one multiple-choice and one short-answer question, no
        # model: the grading-recovery spec (quiz-grading-recovery.spec.js) needs a quiz
        # whose grading runs in a background job, deterministically.
        from app.domains.quiz import generator as quiz_generator

        inner_generate_questions = quiz_generator.generate_questions

        def _deterministic_diagnostic_questions(context, config, **kwargs):
            base = {"explanation": "E2E diagnostic explanation.",
                    "difficulty": config.get("difficulty") or "easy",
                    "concept_tags": ["e2e-diagnostic"], "chunk_refs": ["c0"]}
            if config.get("quiz_type") == "practice":
                # Practice on the weak topic: one choice + one short answer, so the
                # practice-regrade spec grades a short answer inside the submit request.
                return [
                    {**base, "question_text": "E2E practice choice?",
                     "question_type": "multiple_choice", "correct_answer": "Correct",
                     "options": ["Correct", "Wrong", "Distractor", "Alternative"]},
                    {**base, "question_text": "E2E practice short answer?",
                     "question_type": "short_answer",
                     "correct_answer": "A practice model answer."},
                ], None, 1
            questions = [
                {**base, "question_text": "E2E diagnostic choice?",
                 "question_type": "multiple_choice", "correct_answer": "Correct",
                 "options": ["Correct", "Wrong", "Distractor", "Alternative"]},
                {**base, "question_text": "E2E diagnostic short answer?",
                 "question_type": "short_answer",
                 "correct_answer": "A deterministic model answer."},
            ]
            if int(config.get("question_count") or 2) >= 3:
                # A second short answer: the provisional-regrade spec proves that only
                # the answer the model failed on is sent to it again.
                questions.append({**base, "question_text": "E2E diagnostic short answer 2?",
                                  "question_type": "short_answer",
                                  "correct_answer": "A second model answer."})
            return questions, None, 1

        quiz_generator.generate_questions = _deterministic_diagnostic_questions

        # `_fast_ingest` below writes only the FAISS index, not the `document_chunks`
        # rows a quiz is built from; seed one real row (FKs point at it) on first use.
        from app.domains.quiz import repository as quiz_repository
        inner_chunks_for_scope = quiz_repository.chunks_for_scope

        def _chunks_with_seed(document_id, section_ids=None, *, limit=200):
            chunks = inner_chunks_for_scope(document_id, section_ids, limit=limit)
            if chunks or section_ids:
                return chunks
            from app.db.models import DocumentChunk
            from app.db import session_scope
            from sqlalchemy.dialects.postgresql import insert
            # Idempotent under concurrent jobs: the loser of the race inserts nothing
            # (unique (document_id, chunk_index)); an unknown document still fails (FK).
            with session_scope() as s:
                s.execute(insert(DocumentChunk).values(
                    document_id=str(document_id), chunk_index=0,
                    text="E2E diagnostic source text.", heading="E2E",
                ).on_conflict_do_nothing(index_elements=["document_id", "chunk_index"]))
            return inner_chunks_for_scope(document_id, section_ids, limit=limit)

        quiz_repository.chunks_for_scope = _chunks_with_seed
        E2E_STUBS["diagnostic_ai_stub"] = True
        print("[run_e2e_server] deterministic diagnostic AI stub enabled", flush=True)

    if os.environ.get("E2E_SHORT_ANSWER_GRADING_STUB", "").strip().lower() in {
        "1", "true", "yes", "on",
    }:
        import json
        import time
        from app.domains.attempts import grading as attempt_grading

        real_grade_short_answer = attempt_grading.grade_short_answer
        delay = float(os.environ.get("E2E_SHORT_ANSWER_GRADING_DELAY_SEC", "5"))
        crash_marker = os.environ.get(
            "E2E_GRADING_CRASH_MARKER", "__E2E_GRADE_CRASH__")
        fail_marker = os.environ.get(
            "E2E_SHORT_ANSWER_FAIL_MARKER", "__E2E_GRADE_FAIL__")
        # Fails the model call the first time an answer is graded, succeeds after: a
        # provider outage that ends. Keyed by the answer text, process-local.
        fail_once_marker = "__E2E_GRADE_FAIL_ONCE__"
        failed_once = set()

        def _deterministic_short_answer_grade(**kwargs):
            E2E_STUBS["grade_calls"] += 1
            E2E_STUBS["graded_questions"].append(str(kwargs.get("question") or ""))
            answer = str(kwargs.get("user_answer") or "")

            def _ask(_prompt, **_ask_kwargs):
                time.sleep(delay)
                if fail_marker in answer:
                    raise RuntimeError("E2E deterministic short-answer grading failure")
                if fail_once_marker in answer and answer not in failed_once:
                    failed_once.add(answer)
                    raise RuntimeError("E2E short-answer grading failure (first time only)")
                return json.dumps({
                    "verdict": "correct",
                    "feedback": "E2E deterministic short-answer feedback.",
                    "missing_points": [],
                })

            # The fail marker only fails the model call, which grading survives (the
            # answer stays ungraded). The crash marker fails the grading job itself, as a
            # dead worker would: the attempt is left submitted and ungraded ("stalled").
            if crash_marker in str(kwargs.get("user_answer") or ""):
                time.sleep(delay)
                raise RuntimeError("E2E deterministic grading job crash")
            call_kwargs = {**kwargs, "ask": _ask}
            return real_grade_short_answer(**call_kwargs)

        attempt_grading.grade_short_answer = _deterministic_short_answer_grade

        # Counted where the submit route hands a job over (synchronous, before its
        # response), so "nothing regraded" cannot pass while a job is still queued.
        inner_dispatch_grading = be_main._dispatch_grading

        def _counted_dispatch_grading(*args, **kwargs):
            E2E_STUBS["grading_dispatches"] += 1
            return inner_dispatch_grading(*args, **kwargs)

        be_main._dispatch_grading = _counted_dispatch_grading
        E2E_STUBS["short_answer_grading_stub"] = True
        print("[run_e2e_server] deterministic short-answer grading stub enabled", flush=True)

    def _fast_ingest(source_id: str, file_path: str, filename: str):
        """Deterministic stand-in for the real INGEST_GRAPH.

        First attempt here just flipped documents.status to index_ready —
        that made the source appear in DocumentList (Postgres-backed) but
        stay permanently invisible in SidebarLeft, because SidebarLeft's
        fetchSourcesFromBackend calls GET /list-indexed, which reads the
        RETRIEVAL index (chunks in INDEX_META_JSON_PATH / chunk_text_store),
        never documents.status.

        Second attempt let the REAL INGEST_GRAPH run — but
        vectorstore/store.py's own `_skip_faiss_in_ci()` intentionally makes
        `append_to_index(..., embeddings=None)` a no-op whenever
        SKIP_MODEL_LOAD=1 and no FPT key is set (exactly this job's env):
        "embedding qua HTTP không nạp gì... nếu áp thì... index vẫn không
        bao giờ được ghi ở đúng nơi cần nó nhất" — i.e. this CI-mode skip is
        deliberate for the pytest suite (which never needs a real index —
        it drives the API directly, not the SidebarLeft UI), and it silently
        made every E2E upload permanently unselectable in the real browser.

        Fix: call `append_to_index` directly with EXPLICIT fake embeddings
        (not None) — that one condition (`embeddings is None`) is exactly
        what the CI-skip checks, so passing a real (if fake) vector bypasses
        it and writes a genuine FAISS index + index.json + chunk_text_store,
        deterministically and near-instantly (no model, no network).
        """
        from shared.source_id import canonical_source_stem
        stem = canonical_source_stem(filename)
        try:
            text = Path(file_path).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            text = filename
        chunks = [p.strip() for p in text.split("\n\n") if p.strip()] or [text or filename]

        import numpy as np
        from app.domains.vectorstore import store as vector_store
        vector_store.append_to_index(
            chunks, source_name=stem,
            custom_metadata=[{"source_stem": stem, "heading_path": stem} for _ in chunks],
            embeddings=np.zeros((len(chunks), 8), dtype="float32"),
        )
        be_main._update_source_status(
            source_id, "index_ready", progress=1.0,
            capabilities={"chunk_query": True},
        )

    if not E2E_REAL_GRAPHS:
        be_main._trigger_background_ingest = (
            lambda sid, fp, fn, usage_context_data=None: _fast_ingest(sid, fp, fn)
        )
    Path(be_main.INPUT_DIR).mkdir(parents=True, exist_ok=True)

    port = int(os.environ.get("PORT", "8080"))
    mode = "real graphs, fake model" if E2E_REAL_GRAPHS else "mocked graphs"
    print(f"[run_e2e_server] listening on 0.0.0.0:{port} (SKIP_MODEL_LOAD=1, {mode})", flush=True)
    be_main.app.run(host="0.0.0.0", port=port, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
