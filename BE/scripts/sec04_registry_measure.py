"""SEC-04 S3/S4: time one S2 registry read on a disposable database (manual, never in CI).

Creates a fresh `mig_*_test` database next to TEST_DATABASE_URL's server (guarded by the
migration guard's test mode), migrates it to head, inserts N synthetic documents (all
private, then 1% public at generation 1) and times `SQL` + `project_rows` the way
`read_public_registry` runs them. Drops the database at the end. Prints JSON.

    TEST_DATABASE_URL=postgresql://postgres:postgres@localhost:5432/studymap_test \
        python -m scripts.sec04_registry_measure --documents 10000 --repeat 30
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
import uuid
from pathlib import Path

BE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BE_ROOT))

import sqlalchemy as sa  # noqa: E402


def _time(eng, project_rows, sql, repeat):
    out, snap = [], None
    for _ in range(repeat):
        t0 = time.perf_counter()
        with eng.connect() as c:
            snap = project_rows(c.execute(sa.text(sql)).mappings())
        out.append((time.perf_counter() - t0) * 1000)
    out.sort()
    return {"p50_ms": round(statistics.median(out), 2), "p95_ms": round(out[int(0.95 * (len(out) - 1))], 2),
            "max_ms": round(out[-1], 2), "generation": snap.generation, "public": len(snap.documents)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--documents", type=int, default=10000)
    ap.add_argument("--repeat", type=int, default=30)
    args = ap.parse_args(argv)

    from app.domains.documents.public_registry import SQL, project_rows
    from shared.migration_guard import CHE_DO_TEST, chuan_hoa_driver, kiem_tra_dich
    from tests._owner_db import owner_url
    from tests.test_review_item_archive_migration import _fresh_database, _run_on

    source = owner_url()
    kiem_tra_dich(source, CHE_DO_TEST)
    owner_engine = sa.create_engine(chuan_hoa_driver(source), poolclass=sa.pool.NullPool)
    with owner_engine.connect().execution_options(isolation_level="AUTOCOMMIT") as owner:
        kiem_tra_dich(source, CHE_DO_TEST,
                      live_db_name=owner.execute(sa.text("SELECT current_database()")).scalar_one())
        with _fresh_database(owner) as url:
            kiem_tra_dich(url, CHE_DO_TEST)
            r = _run_on(url, "alembic", "upgrade", "head")
            if r.returncode:
                print(r.stdout + r.stderr, file=sys.stderr)
                return 1
            eng = sa.create_engine(chuan_hoa_driver(url), poolclass=sa.pool.NullPool)
            try:
                uid = str(uuid.uuid4())
                with eng.begin() as c:
                    c.execute(sa.text("INSERT INTO users(id,full_name,email,password_hash) "
                                      "VALUES(:u,'synthetic',:e,'x')"), {"u": uid, "e": uid + "@example.invalid"})
                    c.execute(sa.text(
                        "INSERT INTO documents(id,user_id,title,file_type,file_path,status,metadata_json) "
                        "SELECT gen_random_uuid(), :u, 'synthetic-' || g || '.txt', 'txt', 'fixture', 'completed', "
                        "jsonb_build_object('source_stem', 'synthetic-' || g) FROM generate_series(1, :n) g"),
                        {"u": uid, "n": args.documents})
                    c.execute(sa.text("ANALYZE documents"))
                result = {"documents": args.documents, "repeat": args.repeat,
                          "all_private": _time(eng, project_rows, SQL, args.repeat)}
                with eng.begin() as c:
                    # Synthetic owner transaction on the disposable database only.
                    c.execute(sa.text(
                        "UPDATE documents SET visibility='public', visibility_revision=1 WHERE id IN "
                        "(SELECT id FROM documents ORDER BY id LIMIT :k)"), {"k": max(1, args.documents // 100)})
                    c.execute(sa.text("UPDATE public_catalog_generation SET generation=1 WHERE singleton=1"))
                result["one_percent_public"] = _time(eng, project_rows, SQL, args.repeat)
            finally:
                eng.dispose()
    owner_engine.dispose()
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
