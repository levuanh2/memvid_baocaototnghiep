"""Live proof of pg_restore_drill's session-bound restore guard (Codex V9.5 phase A).

Runs against the PostgreSQL that `TEST_DATABASE_URL` names (CI: the backend integration job's
throwaway service, superuser). It creates three synthetic `drill_*_test` databases, proves the
guard aborts the restore transaction before any write when the server, database, cluster id or
emptiness differs from what was checked, and drops the databases again.
Skips without TEST_DATABASE_URL; when the URL is set, missing psql/pg_dump is a failure.
"""
import os
import secrets
import shutil
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest

from scripts import pg_restore_drill as d

BASE = (os.getenv("TEST_DATABASE_URL") or "").replace("+psycopg2", "").replace("+psycopg", "")
ENV = {"ALEMBIC_PRODUCTION_HOST": "aws-1-ap-southeast-1.pooler.supabase.com",
       "ALEMBIC_PRODUCTION_DB": "postgres"}
WRITE = "create table public.must_not_exist(x int);\n"


def _url(db: str) -> str:
    u = urlsplit(BASE)
    return urlunsplit((u.scheme, u.netloc, "/" + db, "", ""))


@pytest.fixture
def cluster():
    if not BASE:
        pytest.skip("needs TEST_DATABASE_URL (a disposable PostgreSQL)")
    for tool in ("psql", "pg_dump", "pg_restore"):
        assert shutil.which(tool), f"{tool} not on PATH: the live drill proof cannot run"
    import psycopg
    admin = psycopg.connect(BASE, autocommit=True)
    is_super = admin.execute("select rolsuper from pg_roles where rolname = current_user").fetchone()[0]
    if not is_super:
        admin.close()
        pytest.skip("needs a superuser URL to create scratch databases and read pg_control_system")
    tag = secrets.token_hex(3)
    names = {k: f"drill_{k}_{tag}_test" for k in ("src", "dst", "other")}
    for n in names.values():
        admin.execute(f'create database "{n}"')
    sysid = str(admin.execute("select system_identifier from pg_control_system()").fetchone()[0])
    with psycopg.connect(_url(names["src"]), autocommit=True) as c:
        c.execute("create table public.items(id int primary key, v text)")
        c.execute("insert into public.items select g, 'row ' || g from generate_series(1, 25) g")
    try:
        yield names, sysid
    finally:
        for n in names.values():
            admin.execute(f'drop database if exists "{n}" with (force)')
        admin.close()


def _tables(db: str) -> dict:
    return d.target_state(_url(db))["tables"]


def _psql_with_guard(tmp_path, connect_db: str, checked_db: str, cluster_id: str) -> None:
    guard, write = tmp_path / "guard.sql", tmp_path / "write.sql"
    guard.write_text(d.binding_guard_sql(cluster_id, checked_db), encoding="utf-8")
    write.write_text(WRITE, encoding="utf-8")
    dsn, child = d.libpq(_url(connect_db))
    d._run(["psql", "--no-psqlrc", "--quiet", "--set=ON_ERROR_STOP=1", "--single-transaction",
            f"--file={guard}", f"--file={write}", f"--dbname={dsn}"], child)


def test_live_drill_restores_into_the_approved_empty_target(cluster, tmp_path):
    names, sysid = cluster
    dump_file = tmp_path / "x.dump"
    src = d.dump(_url(names["src"]), dump_file, "")
    d.restore(_url(names["dst"]), dump_file, "", ENV, src["identity"], sysid)
    assert d.compare(src, d.target_state(_url(names["dst"]))) == []
    assert _tables(names["dst"]) == {"items": 25}
    assert [p.name for p in tmp_path.iterdir()] == ["x.dump"]  # private work dir removed


def test_live_guard_stops_a_restore_whose_connection_reaches_another_database(cluster, tmp_path,
                                                                              monkeypatch):
    """The server/database behind the address changes after the checks (Codex V9.5 P1)."""
    names, sysid = cluster
    dump_file = tmp_path / "x.dump"
    src = d.dump(_url(names["src"]), dump_file, "")
    real_run = d._run

    def swapped(argv, child):
        if Path(argv[0]).stem == "psql":  # only the writing session goes elsewhere
            argv = [a.replace(f"/{names['dst']}", f"/{names['other']}") if a.startswith("--dbname=")
                    else a for a in argv]
        return real_run(argv, child)
    monkeypatch.setattr(d, "_run", swapped)
    with pytest.raises(RuntimeError, match="drill guard"):
        d.restore(_url(names["dst"]), dump_file, "", ENV, src["identity"], sysid)
    assert _tables(names["other"]) == {} and _tables(names["dst"]) == {}


@pytest.mark.parametrize("case", ["wrong cluster id", "other database", "not empty"])
def test_live_guard_aborts_before_any_write(cluster, tmp_path, case):
    names, sysid = cluster
    connect, checked, cid = names["dst"], names["dst"], sysid
    if case == "wrong cluster id":
        cid = "1"
    elif case == "other database":
        connect = names["other"]
    else:
        connect = checked = names["src"]  # holds public.items
    before = _tables(connect)
    with pytest.raises(RuntimeError, match="drill guard"):
        _psql_with_guard(tmp_path, connect, checked, cid)
    assert _tables(connect) == before and "must_not_exist" not in _tables(connect)


def test_live_guard_lets_the_checked_empty_target_through(cluster, tmp_path):
    names, sysid = cluster
    _psql_with_guard(tmp_path, names["dst"], names["dst"], sysid)
    assert _tables(names["dst"]) == {"must_not_exist": 0}
